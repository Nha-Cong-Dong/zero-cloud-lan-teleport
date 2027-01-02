import Foundation
import TeleportCore
import TeleportNet
import TeleportTrust

public struct IncomingOfferPrompt: Equatable, Identifiable, Sendable {
    public var id: String { transferId }
    public let transferId: String
    public let deviceId: String
    public let deviceName: String
    public let files: [OfferFileEntry]
    public let totalBytes: Int64
}

public enum NodeEvent: Sendable {
    case stateChanged
    case discoveredChanged([DiscoveredServiceRecord])
    case pairingPrompt(PairingPrompt)
    case pairingFinished(Result<TrustedDevice, Error>)
    case incomingOffer(IncomingOfferPrompt)
    case incomingOfferExpired(transferId: String)
    case chatUpdated(deviceId: String)
    case transferStateChanged(isActive: Bool)
}

private struct QueuedText: Sendable {
    let msgId: String
    let text: String
}

private struct OutgoingTransferState: Sendable {
    let transferId: String
    let deviceId: String
    let urls: [URL?]
    let entries: [OfferFileEntry]
    let totalBytes: Int64
    var accepted: Bool
    var allFilesSent: Bool = false
    var sentCompleteRoots: [Int: String] = [:]
    var verifiedFileIndices: Set<Int> = []
    let cleanupSourcesWhenDone: Bool
}

private struct ReadyPartFile: Sendable {
    let partURL: URL
    let stateURL: URL
}

private struct IncomingTransferState: Sendable {
    let transferId: String
    let deviceId: String
    let deviceName: String
    let files: [OfferFileEntry]
    let totalBytes: Int64
    let subfolderName: String?
    var accepted: Bool = false
    var readyPartFiles: [Int: ReadyPartFile] = [:]
    var receivedCompleteRoots: [Int: String] = [:]
    var completedFileIndices: Set<Int> = []
    var verifiedMerkleRoots: [String: String] = [:]
}

/// Nút mạng trung tâm của ZCL Teleport iOS: điều phối Listener, Bonjour, kết nối điều khiển,
/// ghép đôi 6 số, nhắn tin `chat_text`, hàng đợi ngoại tuyến, `pause-v1`, `resume`, `stream-v1`,
/// xác minh Merkle qua `complete`/`verified`, kiểm quyền theo `deviceId` và áp dụng đủ cài đặt.
public actor TeleportNode {
    /// Phiên bản ứng dụng đồng bộ từ `SettingsStore.appVersion` (`Bundle.main` với fallback `"1.2.0"`).
    public static var appVersion: String {
        SettingsStore.appVersion
    }

    public static let supportedCapabilities: [String] = [
        TeleportCapabilities.streamV1,
        TeleportCapabilities.pauseV1,
    ]

    private static let historyPersistIntervalSeconds: TimeInterval = 2.5
    private static let uiProgressEmitIntervalSeconds: TimeInterval = 0.25
    private static let outgoingVerifyTimeoutSeconds: TimeInterval = 60

    public nonisolated let identity: DeviceIdentity
    public nonisolated let trustStore: TrustStore
    public nonisolated let settingsStore: SettingsStore
    public nonisolated let chatHistory: ChatHistoryStore
    public nonisolated let disk: DiskActor
    public nonisolated let pairing: PairingService

    private let identityStore: IdentityStore
    private var listener: TeleportListener?
    private let bonjour = BonjourDiscovery()

    private var controlLinks: [String: TeleportConnection] = [:]
    private var controlLinkEndpoints: [String: (host: String, port: UInt16)] = [:]
    private var keepaliveTasks: [String: Task<Void, Never>] = [:]
    private var offerAssemblersByDevice: [String: OfferAssembler] = [:]
    private var peerCapabilities: [String: Set<String>] = [:]
    private var discoveredById: [String: DiscoveredServiceRecord] = [:]

    private var queuedTextsByDevice: [String: [QueuedText]] = [:]
    private var queuedOutgoingTransfersByDevice: [String: [OutgoingTransferState]] = [:]
    private var activeOutgoingTransfers: [String: OutgoingTransferState] = [:]
    private var outgoingResumeBitfields: [String: [Int: Bitfield]] = [:]
    private var outgoingResumeSeq: [String: Int64] = [:]
    private var outgoingVerifyTimeoutTasks: [String: Task<Void, Never>] = [:]

    private var activeIncomingTransfers: [String: IncomingTransferState] = [:]
    private var offerTimeoutTasks: [String: Task<Void, Never>] = [:]
    private var resumeSeqByDevice: [String: Int64] = [:]

    private var pausedTransfers: Set<String> = []
    private var activeSendTasks: [String: Task<Void, Never>] = [:]
    private var activeDataConnections: [String: TeleportConnection] = [:]

    /// Đếm tham chiếu tệp tạm Share Extension để chỉ xóa khi mọi lượt gửi dùng tệp đó đã xong/hủy.
    private var ephemeralSourceRefCounts: [URL: Int] = [:]

    private var waitingForPairMode: Bool = false
    private var activeTransferCount: Int = 0

    private var eventContinuations: [UUID: AsyncStream<NodeEvent>.Continuation] = [:]
    public private(set) var boundPort: UInt16 = 0

    public init(
        configDirectory: URL,
        cachesDirectory: URL,
        documentsDirectory: URL,
        defaultDeviceName: String = "iPhone"
    ) throws {
        self.identityStore = IdentityStore(directoryURL: configDirectory)
        self.identity = try identityStore.loadOrCreate()
        // Đọc nghiêm ngặt `trusted.json`: nếu tệp hỏng sẽ báo lỗi rõ ràng thay vì chạy với danh sách rỗng.
        self.trustStore = try TrustStore(strictFileURL: configDirectory.appendingPathComponent("trusted.json"))
        self.settingsStore = SettingsStore(
            fileURL: configDirectory.appendingPathComponent("settings.json"),
            defaultDeviceName: defaultDeviceName
        )
        self.chatHistory = ChatHistoryStore(fileURL: configDirectory.appendingPathComponent("history.json"))
        self.disk = DiskActor(
            stagingRootURL: cachesDirectory.appendingPathComponent(".teleport", isDirectory: true),
            receiveRootURL: documentsDirectory.appendingPathComponent("ZCL Teleport", isDirectory: true)
        )
        self.pairing = PairingService(identity: identity, trustStore: trustStore)
    }

    public func events() -> AsyncStream<NodeEvent> {
        let id = UUID()
        return AsyncStream { continuation in
            self.eventContinuations[id] = continuation
            continuation.onTermination = { [weak self] _ in
                Task { await self?.removeContinuation(id) }
            }
        }
    }

    private func removeContinuation(_ id: UUID) {
        eventContinuations.removeValue(forKey: id)
    }

    private func emit(_ event: NodeEvent) {
        for cont in eventContinuations.values {
            cont.yield(event)
        }
    }

    // MARK: - Vòng đời Node

    public func start() async throws {
        let secId = try identityStore.makeSecIdentity(for: identity)
        var settings = settingsStore.load()

        // Áp dụng cài đặt giữ tệp tạm `tempRetentionDays` khi khởi động.
        let activeIds = Set(activeIncomingTransfers.keys)
        _ = await disk.cleanExpiredPartials(retentionDays: settings.tempRetentionDays, excluding: activeIds)

        let newListener = TeleportListener(secIdentity: secId, trustStore: trustStore)
        let shouldAdvertiseBonjour = settings.visible && !settings.stealth
        let port = try await newListener.start(
            preferredPort: settings.preferredPort,
            bonjourDeviceId: shouldAdvertiseBonjour ? identity.deviceId : nil,
            bonjourName: shouldAdvertiseBonjour ? settings.deviceName : nil,
            stealth: settings.stealth
        ) { [weak self] conn in
            await self?.handleIncomingConnection(conn)
        }
        self.listener = newListener
        self.boundPort = port

        // Nếu cổng ưa thích bận và hệ điều hành chọn cổng khác, lưu lại cổng thực tế vào settings.json.
        if port > 0 && port != settings.preferredPort {
            settings.preferredPort = port
            try? settingsStore.save(settings)
        }

        await bonjour.startBrowsing(localDeviceId: identity.deviceId) { [weak self] records in
            Task { await self?.handleDiscoveredUpdate(records) }
        }
        emit(.stateChanged)
    }

    public func stop() async {
        await bonjour.stopBrowsing()
        await listener?.stop()
        listener = nil
        boundPort = 0

        for task in keepaliveTasks.values { task.cancel() }
        keepaliveTasks.removeAll()
        for task in activeSendTasks.values { task.cancel() }
        activeSendTasks.removeAll()
        for task in outgoingVerifyTimeoutTasks.values { task.cancel() }
        outgoingVerifyTimeoutTasks.removeAll()
        for task in offerTimeoutTasks.values { task.cancel() }
        offerTimeoutTasks.removeAll()
        for conn in activeDataConnections.values { await conn.close() }
        activeDataConnections.removeAll()
        for conn in controlLinks.values { await conn.close() }
        controlLinks.removeAll()
        controlLinkEndpoints.removeAll()
        offerAssemblersByDevice.removeAll()
        peerCapabilities.removeAll()
        await chatHistory.flush()
        emit(.stateChanged)
    }

    public func setWaitingForPairing(_ enabled: Bool) {
        waitingForPairMode = enabled
        emit(.stateChanged)
    }

    public func isConnected(deviceId: String) -> Bool {
        controlLinks[deviceId] != nil
    }

    public func discoveredDevices() -> [DiscoveredServiceRecord] {
        Array(discoveredById.values)
    }

    /// Xuất bản tóm tắt chẩn đoán an toàn (không chứa tên tệp, đường dẫn hay khóa bí mật).
    public func diagnosticSummary() -> String {
        let settings = settingsStore.load()
        let trustedCount = (try? trustStore.allDevices().count) ?? 0
        let lines = [
            "ZCL Teleport iOS \(Self.appVersion)",
            "protocol: \(DiscoveryCore.protocolVersion)",
            "capabilities: \(Self.supportedCapabilities.joined(separator: ", "))",
            "device_id: \(String(identity.deviceId.prefix(12)))...",
            "port: \(boundPort)",
            "visible: \(settings.visible), stealth: \(settings.stealth)",
            "trusted_devices: \(trustedCount), connected: \(controlLinks.count), discovered: \(discoveredById.count)",
            "active_transfers: \(activeTransferCount), paused: \(pausedTransfers.count)",
        ]
        return lines.joined(separator: "\n")
    }

    // MARK: - Ghép đôi & Hủy ghép đôi

    public func pairWith(host: String, port: UInt16) async {
        let settings = settingsStore.load()
        do {
            let trusted = try await pairing.initiate(
                host: host,
                port: port,
                localName: settings.deviceName,
                appVersion: Self.appVersion
            ) { [weak self] prompt in
                Task { await self?.emit(.pairingPrompt(prompt)) }
            }
            emit(.pairingFinished(.success(trusted)))
            emit(.stateChanged)
            await ensureControlConnection(for: trusted, host: host, port: port)
        } catch {
            emit(.pairingFinished(.failure(error)))
        }
    }

    /// Hủy ghép đôi: xóa tin cậy đồng thời hủy sạch mọi task truyền và đóng mọi kết nối điều khiển/dữ liệu liên quan.
    public func unpair(deviceId: String) async throws {
        _ = try trustStore.remove(deviceId: deviceId)

        // Dọn hàng đợi ngoại tuyến.
        queuedTextsByDevice.removeValue(forKey: deviceId)
        if let queuedTransfers = queuedOutgoingTransfersByDevice.removeValue(forKey: deviceId) {
            for item in queuedTransfers where item.cleanupSourcesWhenDone {
                releaseEphemeralSources(item.urls)
            }
        }

        // Hủy mọi lượt gửi đang chạy của máy bị hủy ghép đôi.
        let outgoingIds = activeOutgoingTransfers.values
            .filter { $0.deviceId == deviceId }
            .map(\.transferId)
        for tid in outgoingIds {
            pausedTransfers.remove(tid)
            if let dataConn = activeDataConnections.removeValue(forKey: tid) {
                await dataConn.close()
            }
            cleanupOutgoingTransfer(transferId: tid)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: tid) {
                $0.status = .cancelled
                $0.speedBytesPerSec = 0
            }
        }

        // Hủy mọi lượt nhận đang chạy hoặc đang chờ xác nhận của máy bị hủy ghép đôi.
        let incomingIds = activeIncomingTransfers.values
            .filter { $0.deviceId == deviceId }
            .map(\.transferId)
        for tid in incomingIds {
            pausedTransfers.remove(tid)
            offerTimeoutTasks.removeValue(forKey: tid)?.cancel()
            activeIncomingTransfers.removeValue(forKey: tid)
            if let dataConn = activeDataConnections.removeValue(forKey: tid) {
                await dataConn.close()
            }
            await disk.cleanTransferStaging(transferId: tid)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: tid) {
                $0.status = .cancelled
                $0.speedBytesPerSec = 0
            }
        }

        // Đóng kết nối điều khiển, hủy keepalive và dọn bộ lắp ráp offer của máy đó.
        keepaliveTasks.removeValue(forKey: deviceId)?.cancel()
        offerAssemblersByDevice.removeValue(forKey: deviceId)
        resumeSeqByDevice.removeValue(forKey: deviceId)
        peerCapabilities.removeValue(forKey: deviceId)
        controlLinkEndpoints.removeValue(forKey: deviceId)
        if let conn = controlLinks.removeValue(forKey: deviceId) {
            await conn.close()
        }

        emit(.transferStateChanged(isActive: !activeOutgoingTransfers.isEmpty || !activeIncomingTransfers.isEmpty))

        // Dựng lại listener TLS mới để vô hiệu hóa hoàn toàn mọi phiên cũ.
        if listener != nil {
            try await start()
        } else {
            emit(.stateChanged)
        }
    }

    // MARK: - Nhắn tin, Gửi tệp/thư mục & Hàng đợi ngoại tuyến

    public func sendChatText(to deviceId: String, text: String) async throws {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        let msgId = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        let item = ChatItem(id: msgId, deviceId: deviceId, isOutgoing: true, text: trimmed)
        await chatHistory.append(item)
        emit(.chatUpdated(deviceId: deviceId))

        if let conn = controlLinks[deviceId] {
            do {
                try await conn.sendMessage(.chatText(msgId: msgId, text: trimmed))
                return
            } catch {
                // Rớt kết nối ngay lúc gửi -> đẩy sang hàng đợi ngoại tuyến để tự gửi lại.
            }
        }
        var queue = queuedTextsByDevice[deviceId] ?? []
        queue.append(QueuedText(msgId: msgId, text: trimmed))
        queuedTextsByDevice[deviceId] = queue
        Task { await self.reconnect(deviceId: deviceId) }
    }

    public func sendFiles(
        to deviceId: String,
        urls: [URL],
        cleanupSourcesWhenDone: Bool = false
    ) async throws {
        let collected = try collectOutgoingFiles(from: urls)
        guard !collected.entries.isEmpty else { return }

        if cleanupSourcesWhenDone {
            retainEphemeralSources(collected.urls)
        }

        let transferId = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        let outgoing = OutgoingTransferState(
            transferId: transferId,
            deviceId: deviceId,
            urls: collected.urls,
            entries: collected.entries,
            totalBytes: collected.totalBytes,
            accepted: false,
            cleanupSourcesWhenDone: cleanupSourcesWhenDone
        )

        if let conn = controlLinks[deviceId] {
            activeOutgoingTransfers[transferId] = outgoing
            let chatItem = ChatItem(
                deviceId: deviceId,
                isOutgoing: true,
                transferId: transferId,
                fileNames: collected.entries.map(\.displayPath),
                totalBytes: collected.totalBytes,
                status: .pendingOffer
            )
            await chatHistory.append(chatItem)
            emit(.chatUpdated(deviceId: deviceId))
            do {
                try await conn.sendMessage(
                    .offer(
                        transferId: transferId,
                        blockSize: Blocks.blockSize,
                        files: collected.entries
                    )
                )
            } catch {
                activeOutgoingTransfers.removeValue(forKey: transferId)
                var list = queuedOutgoingTransfersByDevice[deviceId] ?? []
                list.append(outgoing)
                queuedOutgoingTransfersByDevice[deviceId] = list
                await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                    $0.status = .queued
                }
                emit(.chatUpdated(deviceId: deviceId))
            }
        } else {
            var list = queuedOutgoingTransfersByDevice[deviceId] ?? []
            list.append(outgoing)
            queuedOutgoingTransfersByDevice[deviceId] = list
            let chatItem = ChatItem(
                deviceId: deviceId,
                isOutgoing: true,
                transferId: transferId,
                fileNames: collected.entries.map(\.displayPath),
                totalBytes: collected.totalBytes,
                status: .queued
            )
            await chatHistory.append(chatItem)
            emit(.chatUpdated(deviceId: deviceId))
            // Chủ động kết nối lại ngay (hỗ trợ cả máy ghép qua IP/QR có `lastAddress`).
            Task { await self.reconnect(deviceId: deviceId) }
        }
    }

    public func respondToOffer(transferId: String, accept: Bool) async {
        offerTimeoutTasks.removeValue(forKey: transferId)?.cancel()
        guard var pending = activeIncomingTransfers[transferId],
              let conn = controlLinks[pending.deviceId] else {
            return
        }
        if accept {
            pending.accepted = true
            activeIncomingTransfers[transferId] = pending
            await chatHistory.updateTransfer(deviceId: pending.deviceId, transferId: transferId) {
                $0.status = .transferring
            }
            emit(.chatUpdated(deviceId: pending.deviceId))
            try? await conn.sendMessage(.accept(transferId: transferId))
            await sendResumeForPendingFiles(incoming: pending, connection: conn)
        } else {
            activeIncomingTransfers.removeValue(forKey: transferId)
            await disk.cleanTransferStaging(transferId: transferId)
            await chatHistory.updateTransfer(deviceId: pending.deviceId, transferId: transferId) {
                $0.status = .rejected
            }
            emit(.chatUpdated(deviceId: pending.deviceId))
            try? await conn.sendMessage(.reject(transferId: transferId, reason: "user"))
        }
    }

    /// Tạm dừng thủ công một lượt truyền đang chạy (`pause-v1`).
    public func pauseTransfer(transferId: String, deviceId: String) async {
        let ownsOutgoing = activeOutgoingTransfers[transferId]?.deviceId == deviceId
        let ownsIncoming = activeIncomingTransfers[transferId]?.deviceId == deviceId
        guard ownsOutgoing || ownsIncoming else { return }

        pausedTransfers.insert(transferId)
        activeSendTasks.removeValue(forKey: transferId)?.cancel()
        outgoingVerifyTimeoutTasks.removeValue(forKey: transferId)?.cancel()
        if let dataConn = activeDataConnections.removeValue(forKey: transferId) {
            await dataConn.close()
        }
        await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
            $0.status = .paused
            $0.speedBytesPerSec = 0
        }
        emit(.chatUpdated(deviceId: deviceId))

        if peerCapabilities[deviceId]?.contains(TeleportCapabilities.pauseV1) == true,
           let ctrl = controlLinks[deviceId] {
            try? await ctrl.sendMessage(.transferPause(transferId: transferId))
        }
    }

    /// Tiếp tục một lượt truyền đang tạm dừng (`pause-v1`).
    public func resumeTransfer(transferId: String, deviceId: String) async {
        let ownsOutgoing = activeOutgoingTransfers[transferId]?.deviceId == deviceId
        let ownsIncoming = activeIncomingTransfers[transferId]?.deviceId == deviceId
        guard ownsOutgoing || ownsIncoming else { return }
        guard pausedTransfers.remove(transferId) != nil else { return }

        await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
            $0.status = .transferring
        }
        emit(.chatUpdated(deviceId: deviceId))

        guard let ctrl = controlLinks[deviceId] else { return }
        if peerCapabilities[deviceId]?.contains(TeleportCapabilities.pauseV1) == true {
            try? await ctrl.sendMessage(.transferResume(transferId: transferId))
        }
        if let incoming = activeIncomingTransfers[transferId] {
            await sendResumeForPendingFiles(incoming: incoming, connection: ctrl)
        } else if activeOutgoingTransfers[transferId] != nil {
            launchOutgoingTransferTask(transferId: transferId, deviceId: deviceId, controlConn: ctrl)
        }
    }

    /// Hủy một lượt truyền đang chạy, đang tạm dừng hoặc đang chờ xác nhận.
    public func cancelTransfer(transferId: String, deviceId: String) async {
        pausedTransfers.remove(transferId)
        offerTimeoutTasks.removeValue(forKey: transferId)?.cancel()
        activeSendTasks.removeValue(forKey: transferId)?.cancel()
        outgoingVerifyTimeoutTasks.removeValue(forKey: transferId)?.cancel()
        if let dataConn = activeDataConnections.removeValue(forKey: transferId) {
            await dataConn.close()
        }
        if activeOutgoingTransfers[transferId]?.deviceId == deviceId {
            cleanupOutgoingTransfer(transferId: transferId)
        }
        if activeIncomingTransfers[transferId]?.deviceId == deviceId {
            activeIncomingTransfers.removeValue(forKey: transferId)
            await disk.cleanTransferStaging(transferId: transferId)
        }
        if var queued = queuedOutgoingTransfersByDevice[deviceId] {
            let removed = queued.filter { $0.transferId == transferId }
            for item in removed where item.cleanupSourcesWhenDone {
                releaseEphemeralSources(item.urls)
            }
            queued.removeAll { $0.transferId == transferId }
            queuedOutgoingTransfersByDevice[deviceId] = queued
        }
        await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
            $0.status = .cancelled
            $0.speedBytesPerSec = 0
        }
        emit(.chatUpdated(deviceId: deviceId))
        if let ctrl = controlLinks[deviceId] {
            try? await ctrl.sendMessage(.cancel(transferId: transferId, reason: "user"))
        }
        emit(.transferStateChanged(isActive: !activeOutgoingTransfers.isEmpty || !activeIncomingTransfers.isEmpty))
    }

    /// Gửi cùng một danh sách tệp tới nhiều máy tin cậy (đồng bộ luồng Share Sheet nhiều máy).
    public func sendFilesToMultiple(
        deviceIds: [String],
        urls: [URL],
        cleanupSourcesWhenDone: Bool = false
    ) async {
        for deviceId in deviceIds {
            try? await sendFiles(to: deviceId, urls: urls, cleanupSourcesWhenDone: cleanupSourcesWhenDone)
        }
    }

    public func deleteChatItem(deviceId: String, itemId: String) async {
        await chatHistory.deleteItem(deviceId: deviceId, itemId: itemId)
        emit(.chatUpdated(deviceId: deviceId))
    }

    public func clearHistory(deviceId: String) async {
        await chatHistory.clear(deviceId: deviceId)
        emit(.chatUpdated(deviceId: deviceId))
    }

    public func clearAllHistory() async {
        await chatHistory.clearAll()
        emit(.stateChanged)
    }

    /// Thử kết nối lại với máy tin cậy theo địa chỉ gần nhất hoặc bản ghi Bonjour hiện tại.
    public func reconnect(deviceId: String) async {
        guard let trusted = trustStore.device(forId: deviceId) else { return }
        if let rec = discoveredById[deviceId], let firstIP = rec.addresses.first {
            await ensureControlConnection(for: trusted, host: firstIP, port: rec.port)
            if controlLinks[deviceId] != nil { return }
        }
        if let (host, port) = Self.parseHostPort(trusted.lastAddress) {
            await ensureControlConnection(for: trusted, host: host, port: port)
        }
    }

    private func flushOfflineQueues(for deviceId: String, connection: TeleportConnection) async {
        if let texts = queuedTextsByDevice.removeValue(forKey: deviceId) {
            for item in texts {
                do {
                    try await connection.sendMessage(.chatText(msgId: item.msgId, text: item.text))
                } catch {
                    var remaining = queuedTextsByDevice[deviceId] ?? []
                    remaining.append(item)
                    queuedTextsByDevice[deviceId] = remaining
                }
            }
        }
        if let queuedTransfers = queuedOutgoingTransfersByDevice.removeValue(forKey: deviceId) {
            for outgoing in queuedTransfers {
                activeOutgoingTransfers[outgoing.transferId] = outgoing
                await chatHistory.updateTransfer(deviceId: deviceId, transferId: outgoing.transferId) {
                    $0.status = .pendingOffer
                }
                emit(.chatUpdated(deviceId: deviceId))
                do {
                    try await connection.sendMessage(
                        .offer(
                            transferId: outgoing.transferId,
                            blockSize: Blocks.blockSize,
                            files: outgoing.entries
                        )
                    )
                } catch {
                    activeOutgoingTransfers.removeValue(forKey: outgoing.transferId)
                    var remaining = queuedOutgoingTransfersByDevice[deviceId] ?? []
                    remaining.append(outgoing)
                    queuedOutgoingTransfersByDevice[deviceId] = remaining
                }
            }
        }
    }

    // MARK: - Thu thập tệp & thư mục đệ quy (khớp `OfferFileEntry`: `name`, `size`, `mtime`, `rel_path`, `is_dir`)

    private func collectOutgoingFiles(from urls: [URL]) throws -> (urls: [URL?], entries: [OfferFileEntry], totalBytes: Int64) {
        var flatURLs: [URL?] = []
        var entries: [OfferFileEntry] = []
        var totalBytes: Int64 = 0
        let fm = FileManager.default

        for url in urls {
            let accessed = url.startAccessingSecurityScopedResource()
            defer { if accessed { url.stopAccessingSecurityScopedResource() } }

            var isDir: ObjCBool = false
            guard fm.fileExists(atPath: url.path, isDirectory: &isDir) else { continue }
            if !isDir.boolValue {
                let attrs = try fm.attributesOfItem(atPath: url.path)
                let size = (attrs[.size] as? NSNumber)?.int64Value ?? 0
                let mtimeMs = Self.extractMtimeMillis(attrs[.modificationDate] as? Date)
                let outName = (try? Filenames.prepareOutgoingName(url.lastPathComponent))
                    ?? Filenames.sanitizeComponent(url.lastPathComponent)
                entries.append(OfferFileEntry(name: outName, size: size, mtime: mtimeMs, relPath: "", isDir: false))
                flatURLs.append(url)
                totalBytes += size
            } else {
                let rootName = (try? Filenames.prepareOutgoingName(url.lastPathComponent))
                    ?? Filenames.sanitizeComponent(url.lastPathComponent)
                let basePath = url.standardizedFileURL.path
                guard let enumerator = fm.enumerator(
                    at: url,
                    includingPropertiesForKeys: [.isRegularFileKey, .isDirectoryKey, .fileSizeKey, .contentModificationDateKey],
                    options: [.skipsHiddenFiles]
                ) else { continue }
                let allObjects = enumerator.allObjects.compactMap { $0 as? URL }
                var childCount = 0
                for child in allObjects.sorted(by: { $0.path < $1.path }) {
                    let values = try? child.resourceValues(forKeys: [.isRegularFileKey, .isDirectoryKey, .fileSizeKey, .contentModificationDateKey])
                    let childPath = child.standardizedFileURL.path
                    var relative = childPath
                    if relative.hasPrefix(basePath) {
                        relative = String(relative.dropFirst(basePath.count))
                    }
                    relative = relative.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
                    let combined = relative.isEmpty ? "\(rootName)/\(child.lastPathComponent)" : "\(rootName)/\(relative)"
                    let outName = (try? Filenames.prepareOutgoingName(child.lastPathComponent))
                        ?? Filenames.sanitizeComponent(child.lastPathComponent)
                    let outRel = (try? Filenames.prepareOutgoingRelPath(combined))
                        ?? Filenames.sanitizeRelPath(combined)
                    let mtimeMs = Self.extractMtimeMillis(values?.contentModificationDate)

                    if values?.isRegularFile == true {
                        let size = Int64(values?.fileSize ?? 0)
                        entries.append(OfferFileEntry(name: outName, size: size, mtime: mtimeMs, relPath: outRel, isDir: false))
                        flatURLs.append(child)
                        totalBytes += size
                        childCount += 1
                    } else if values?.isDirectory == true {
                        // Chỉ ghi mục `is_dir: true` nếu thư mục con rỗng.
                        let subItems = (try? fm.contentsOfDirectory(atPath: child.path)) ?? []
                        if subItems.isEmpty {
                            entries.append(OfferFileEntry(name: outName, size: 0, mtime: mtimeMs, relPath: outRel, isDir: true))
                            flatURLs.append(nil)
                            childCount += 1
                        }
                    }
                }
                if childCount == 0 {
                    // Thư mục gốc rỗng -> gửi một entry `is_dir: true`.
                    let attrs = try? fm.attributesOfItem(atPath: url.path)
                    let mtimeMs = Self.extractMtimeMillis(attrs?[.modificationDate] as? Date)
                    entries.append(OfferFileEntry(name: rootName, size: 0, mtime: mtimeMs, relPath: rootName, isDir: true))
                    flatURLs.append(nil)
                }
            }
        }
        return (flatURLs, entries, totalBytes)
    }

    private static func extractMtimeMillis(_ date: Date?) -> Int64 {
        guard let date else { return 0 }
        let ms = Int64(date.timeIntervalSince1970 * 1000.0)
        return max(0, min(ms, TeleportMessage.maxSafeInteger))
    }

    // MARK: - Xử lý kết nối đến & vòng đọc điều khiển

    private func handleDiscoveredUpdate(_ records: [DiscoveredServiceRecord]) async {
        var next: [String: DiscoveredServiceRecord] = [:]
        for rec in records {
            next[rec.deviceId] = rec
            if let trusted = trustStore.device(forId: rec.deviceId),
               controlLinks[trusted.deviceId] == nil,
               let firstIP = rec.addresses.first {
                await ensureControlConnection(for: trusted, host: firstIP, port: rec.port)
            }
        }
        discoveredById = next
        emit(.discoveredChanged(records))
    }

    private func ensureControlConnection(for peer: TrustedDevice, host: String, port: UInt16) async {
        guard controlLinks[peer.deviceId] == nil else { return }
        guard let secId = try? identityStore.makeSecIdentity(for: identity) else { return }
        do {
            let conn = try await TeleportConnection.openTrusted(
                host: host,
                port: port,
                secIdentity: secId,
                expectedFingerprint: peer.fingerprint
            )
            let serverHello = try await conn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
            guard case let .hello(proto, peerId, peerName, _, peerOS, caps) = serverHello,
                  proto == DiscoveryCore.protocolVersion,
                  peerId == peer.deviceId else {
                await conn.close()
                return
            }
            peerCapabilities[peer.deviceId] = Set(caps)
            let settings = settingsStore.load()
            try await conn.sendMessage(
                .hello(
                    protocolVersion: DiscoveryCore.protocolVersion,
                    deviceId: identity.deviceId,
                    name: settings.deviceName,
                    appVersion: Self.appVersion,
                    os: "ios",
                    capabilities: Self.supportedCapabilities
                ),
                maxSize: Framing.maxPairingMessageSize
            )
            try await conn.sendMessage(.controlOpen, maxSize: Framing.maxPairingMessageSize)
            try? trustStore.updateDevice(peer.deviceId) {
                $0.lastAddress = "\(host):\(port)"
                $0.name = peerName
                $0.os = peerOS
            }
            controlLinkEndpoints[peer.deviceId] = (host, port)
            registerControlLink(deviceId: peer.deviceId, connection: conn, isOutbound: true)
        } catch {
            // Sẽ thử lại ở chu kỳ khám phá hoặc khi người dùng thao tác.
        }
    }

    private func handleIncomingConnection(_ conn: TeleportConnection) async {
        let settings = settingsStore.load()
        let peerCert = await conn.peerCertificate

        // Máy đang ẩn và không ở chế độ chờ ghép đôi -> đóng ngay kết nối ẩn danh.
        if peerCert == nil && (!settings.visible || settings.stealth) && !waitingForPairMode {
            await conn.close()
            return
        }

        do {
            try await conn.sendMessage(
                .hello(
                    protocolVersion: DiscoveryCore.protocolVersion,
                    deviceId: identity.deviceId,
                    name: settings.deviceName,
                    appVersion: Self.appVersion,
                    os: "ios",
                    capabilities: Self.supportedCapabilities
                ),
                maxSize: Framing.maxPairingMessageSize
            )

            let peerHello = try await conn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
            guard case let .hello(proto, peerId, peerName, _, peerOS, caps) = peerHello,
                  proto == DiscoveryCore.protocolVersion else {
                await conn.close()
                return
            }

            if let cert = peerCert, cert.deviceId != peerId {
                await conn.close()
                return
            }

            let firstMsg = try await conn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
            switch firstMsg {
            case let .pairRequest(certPem):
                guard peerCert == nil else {
                    await conn.close()
                    return
                }
                do {
                    let trusted = try await pairing.handleIncoming(
                        connection: conn,
                        peerHelloId: peerId,
                        peerHelloName: peerName,
                        peerHelloOS: peerOS,
                        certPem: certPem
                    ) { [weak self] prompt in
                        Task { await self?.emit(.pairingPrompt(prompt)) }
                    }
                    emit(.pairingFinished(.success(trusted)))
                    emit(.stateChanged)
                } catch {
                    emit(.pairingFinished(.failure(error)))
                }
                await conn.close()

            case .controlOpen:
                guard let cert = peerCert, trustStore.isTrusted(fingerprint: cert.fingerprint) else {
                    await conn.close()
                    return
                }
                peerCapabilities[cert.deviceId] = Set(caps)
                try? trustStore.updateDevice(cert.deviceId) {
                    $0.name = peerName
                    $0.os = peerOS
                }
                registerControlLink(deviceId: cert.deviceId, connection: conn, isOutbound: false)

            case let .dataOpen(transferId, fileIndex, _):
                guard let cert = peerCert, trustStore.isTrusted(fingerprint: cert.fingerprint) else {
                    await conn.close()
                    return
                }
                await handleIncomingDataConnection(conn, deviceId: cert.deviceId, transferId: transferId, fileIndex: fileIndex)

            case let .dataStreamOpen(transferId, _, _):
                guard let cert = peerCert, trustStore.isTrusted(fingerprint: cert.fingerprint) else {
                    await conn.close()
                    return
                }
                await handleIncomingStreamConnection(conn, deviceId: cert.deviceId, transferId: transferId)

            default:
                await conn.close()
            }
        } catch {
            await conn.close()
        }
    }

    private func registerControlLink(deviceId: String, connection: TeleportConnection, isOutbound: Bool) {
        if let existing = controlLinks[deviceId] {
            let preferOut = LinkConflictResolver.preferOutbound(localDeviceId: identity.deviceId, peerDeviceId: deviceId)
            if (isOutbound && !preferOut) || (!isOutbound && preferOut) {
                Task { await connection.close() }
                return
            }
            keepaliveTasks.removeValue(forKey: deviceId)?.cancel()
            Task { await existing.close() }
        }
        controlLinks[deviceId] = connection
        offerAssemblersByDevice[deviceId] = OfferAssembler()
        emit(.stateChanged)

        // Vòng gửi ping keepalive định kỳ mỗi 10 giây (protocol.md mục 2.3).
        let pingTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: UInt64(KeepalivePolicy.pingIntervalSeconds * 1_000_000_000))
                guard !Task.isCancelled, let self else { break }
                let stillActive = await self.isCurrentControlLink(deviceId: deviceId, connection: connection)
                guard stillActive else { break }
                let nowMs = max(0, Int64(Date().timeIntervalSince1970 * 1000.0))
                do {
                    try await connection.sendMessage(.ping(t: nowMs))
                } catch {
                    break
                }
            }
        }
        keepaliveTasks[deviceId] = pingTask

        Task {
            await self.flushOfflineQueues(for: deviceId, connection: connection)
            await self.runControlLoop(deviceId: deviceId, connection: connection)
        }
    }

    private func isCurrentControlLink(deviceId: String, connection: TeleportConnection) -> Bool {
        guard let current = controlLinks[deviceId] else { return false }
        return current === connection
    }

    private func runControlLoop(deviceId: String, connection: TeleportConnection) async {
        defer {
            Task {
                await connection.close()
                await self.detachControlLink(deviceId: deviceId, connection: connection)
            }
        }
        while true {
            do {
                let msg = try await connection.receiveMessage(
                    maxSize: Framing.maxMessageSize,
                    timeout: KeepalivePolicy.controlDeadTimeoutSeconds
                )
                await handleControlMessage(msg, from: deviceId, connection: connection)
            } catch MessageError.unknownType {
                // Bỏ qua nhẹ nhàng message type mới hơn từ bản cao hơn (không cắt kết nối điều khiển).
                continue
            } catch {
                break
            }
        }
    }

    /// Chỉ gỡ link khỏi bảng nếu `connection` vẫn chính là link hiện tại (tránh xóa nhầm link mới hơn).
    private func detachControlLink(deviceId: String, connection: TeleportConnection) {
        guard let current = controlLinks[deviceId], current === connection else {
            return
        }
        controlLinks.removeValue(forKey: deviceId)
        keepaliveTasks.removeValue(forKey: deviceId)?.cancel()
        offerAssemblersByDevice.removeValue(forKey: deviceId)
        emit(.stateChanged)
    }

    private func handleControlMessage(_ msg: TeleportMessage, from deviceId: String, connection: TeleportConnection) async {
        switch msg {
        case let .ping(t):
            try? await connection.sendMessage(.pong(t: t))

        case .pong:
            break

        case let .chatText(msgId, text):
            let item = ChatItem(id: msgId, deviceId: deviceId, isOutgoing: false, text: text)
            await chatHistory.append(item)
            emit(.chatUpdated(deviceId: deviceId))

        case .offer, .offerChunk:
            var assembler = offerAssemblersByDevice[deviceId] ?? OfferAssembler()
            let assembled: TeleportMessage?
            do {
                assembled = try assembler.feed(msg)
                offerAssemblersByDevice[deviceId] = assembler
            } catch {
                offerAssemblersByDevice[deviceId] = OfferAssembler()
                await connection.close()
                return
            }
            guard case let .offer(transferId, _, files, _, _, _, _) = assembled else {
                return
            }
            await handleAssembledOffer(transferId: transferId, files: files, from: deviceId)

        case let .accept(transferId, _, _):
            // Kiểm tra quyền sở hữu lượt truyền trước khi hành động.
            guard var outgoing = activeOutgoingTransfers[transferId],
                  outgoing.deviceId == deviceId else {
                return
            }
            outgoing.accepted = true
            activeOutgoingTransfers[transferId] = outgoing
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .transferring
            }
            emit(.chatUpdated(deviceId: deviceId))
            launchOutgoingTransferTask(transferId: transferId, deviceId: deviceId, controlConn: connection)

        case let .resume(transferId, fileIndex, seq, bitfieldB64, _):
            // Kiểm tra quyền sở hữu lượt truyền.
            guard let outgoing = activeOutgoingTransfers[transferId],
                  outgoing.deviceId == deviceId,
                  fileIndex >= 0,
                  fileIndex < outgoing.entries.count else {
                return
            }
            let entry = outgoing.entries[fileIndex]
            guard let bfBytes = TeleportCrypto.strictBase64Decode(bitfieldB64),
                  let blockCount = try? Blocks.blockCount(fileSize: entry.size),
                  let bf = try? Bitfield(blockCount: blockCount, bytes: bfBytes) else {
                return
            }
            var map = outgoingResumeBitfields[transferId] ?? [:]
            map[fileIndex] = bf
            outgoingResumeBitfields[transferId] = map
            outgoingResumeSeq[transferId] = max(outgoingResumeSeq[transferId] ?? 0, seq)

            // Nếu bên nhận báo đã đủ mọi khối cho file này và ta đã từng gửi complete -> gửi lại complete (mục 6.3).
            if bf.isComplete, let root = outgoing.sentCompleteRoots[fileIndex] {
                try? await connection.sendMessage(
                    .complete(transferId: transferId, fileIndex: fileIndex, merkleRoot: root)
                )
                return
            }
            if activeSendTasks[transferId] == nil && !pausedTransfers.contains(transferId) {
                var updated = outgoing
                updated.accepted = true
                activeOutgoingTransfers[transferId] = updated
                launchOutgoingTransferTask(transferId: transferId, deviceId: deviceId, controlConn: connection)
            }

        case let .complete(transferId, fileIndex, merkleRoot):
            // Kiểm tra quyền sở hữu lượt nhận.
            guard var incoming = activeIncomingTransfers[transferId],
                  incoming.deviceId == deviceId,
                  fileIndex >= 0,
                  fileIndex < incoming.files.count else {
                return
            }
            if incoming.completedFileIndices.contains(fileIndex) {
                // Gửi lại `verified` cho file đã xác minh xong (tính lũy đẳng, protocol.md mục 6.3).
                try? await connection.sendMessage(.verified(transferId: transferId, fileIndex: fileIndex))
                return
            }
            incoming.receivedCompleteRoots[fileIndex] = merkleRoot
            activeIncomingTransfers[transferId] = incoming
            await tryFinalizeReadyFile(transferId: transferId, fileIndex: fileIndex)

        case let .verified(transferId, fileIndex):
            // Kiểm tra quyền sở hữu lượt gửi; chỉ hoàn tất khi MỌI tệp đã nhận được `verified`.
            guard var outgoing = activeOutgoingTransfers[transferId],
                  outgoing.deviceId == deviceId,
                  fileIndex >= 0,
                  fileIndex < outgoing.entries.count else {
                return
            }
            outgoing.verifiedFileIndices.insert(fileIndex)
            activeOutgoingTransfers[transferId] = outgoing
            await checkOutgoingCompletion(transferId: transferId)

        case let .transferPause(transferId):
            let ownsOutgoing = activeOutgoingTransfers[transferId]?.deviceId == deviceId
            let ownsIncoming = activeIncomingTransfers[transferId]?.deviceId == deviceId
            guard ownsOutgoing || ownsIncoming else { return }

            pausedTransfers.insert(transferId)
            activeSendTasks.removeValue(forKey: transferId)?.cancel()
            outgoingVerifyTimeoutTasks.removeValue(forKey: transferId)?.cancel()
            if let dataConn = activeDataConnections.removeValue(forKey: transferId) {
                await dataConn.close()
            }
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .paused
                $0.speedBytesPerSec = 0
            }
            emit(.chatUpdated(deviceId: deviceId))

        case let .transferResume(transferId):
            let ownsOutgoing = activeOutgoingTransfers[transferId]?.deviceId == deviceId
            let ownsIncoming = activeIncomingTransfers[transferId]?.deviceId == deviceId
            guard ownsOutgoing || ownsIncoming else { return }

            pausedTransfers.remove(transferId)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .transferring
            }
            emit(.chatUpdated(deviceId: deviceId))
            if let incoming = activeIncomingTransfers[transferId] {
                await sendResumeForPendingFiles(incoming: incoming, connection: connection)
            } else if activeOutgoingTransfers[transferId] != nil {
                launchOutgoingTransferTask(transferId: transferId, deviceId: deviceId, controlConn: connection)
            }

        case let .reject(transferId, _, _, _, _, _):
            guard activeOutgoingTransfers[transferId]?.deviceId == deviceId else { return }
            cleanupOutgoingTransfer(transferId: transferId)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .rejected
                $0.speedBytesPerSec = 0
            }
            emit(.chatUpdated(deviceId: deviceId))
            emit(.transferStateChanged(isActive: !activeOutgoingTransfers.isEmpty || !activeIncomingTransfers.isEmpty))

        case let .cancel(transferId, _):
            let ownsOutgoing = activeOutgoingTransfers[transferId]?.deviceId == deviceId
            let ownsIncoming = activeIncomingTransfers[transferId]?.deviceId == deviceId
            guard ownsOutgoing || ownsIncoming else { return }

            pausedTransfers.remove(transferId)
            offerTimeoutTasks.removeValue(forKey: transferId)?.cancel()
            if let dataConn = activeDataConnections.removeValue(forKey: transferId) {
                await dataConn.close()
            }
            if ownsOutgoing {
                cleanupOutgoingTransfer(transferId: transferId)
            }
            if ownsIncoming {
                activeIncomingTransfers.removeValue(forKey: transferId)
                await disk.cleanTransferStaging(transferId: transferId)
            }
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .cancelled
                $0.speedBytesPerSec = 0
            }
            emit(.chatUpdated(deviceId: deviceId))
            emit(.transferStateChanged(isActive: !activeOutgoingTransfers.isEmpty || !activeIncomingTransfers.isEmpty))

        default:
            break
        }
    }

    private func handleAssembledOffer(transferId: String, files: [OfferFileEntry], from deviceId: String) async {
        // Bỏ qua offer trùng lặp cho lượt đang chờ hoặc đang nhận.
        if let existing = activeIncomingTransfers[transferId] {
            if existing.deviceId == deviceId && existing.accepted, let ctrl = controlLinks[deviceId] {
                try? await ctrl.sendMessage(.accept(transferId: transferId))
            }
            return
        }

        let devName = trustStore.device(forId: deviceId)?.name ?? deviceId
        let settings = settingsStore.load()
        let peerAuto = trustStore.device(forId: deviceId)?.autoAccept ?? false
        let autoAccept = settings.autoAcceptAll || peerAuto
        let totalBytes = files.reduce(Int64(0)) { $0 + $1.size }
        let subfolder = settings.createSubfolderPerTransfer
            ? DiskActor.makeTransferSubfolderName(deviceName: devName)
            : nil

        let item = ChatItem(
            deviceId: deviceId,
            isOutgoing: false,
            transferId: transferId,
            fileNames: files.map(\.displayPath),
            totalBytes: totalBytes,
            status: autoAccept ? .transferring : .pendingOffer
        )
        await chatHistory.append(item)
        emit(.chatUpdated(deviceId: deviceId))

        activeIncomingTransfers[transferId] = IncomingTransferState(
            transferId: transferId,
            deviceId: deviceId,
            deviceName: devName,
            files: files,
            totalBytes: totalBytes,
            subfolderName: subfolder,
            accepted: autoAccept
        )

        if autoAccept {
            await respondToOffer(transferId: transferId, accept: true)
        } else {
            emit(.incomingOffer(IncomingOfferPrompt(
                transferId: transferId,
                deviceId: deviceId,
                deviceName: devName,
                files: files,
                totalBytes: totalBytes
            )))
            // Áp dụng cài đặt `acceptTimeoutSec`: tự từ chối nếu quá thời hạn chờ xác nhận.
            let timeoutSec = max(10, settings.acceptTimeoutSec)
            offerTimeoutTasks[transferId]?.cancel()
            offerTimeoutTasks[transferId] = Task { [weak self] in
                try? await Task.sleep(nanoseconds: UInt64(timeoutSec) * 1_000_000_000)
                guard !Task.isCancelled, let self else { return }
                await self.expirePendingOfferIfUnanswered(transferId: transferId)
            }
        }
    }

    private func expirePendingOfferIfUnanswered(transferId: String) async {
        offerTimeoutTasks.removeValue(forKey: transferId)
        guard let pending = activeIncomingTransfers[transferId], !pending.accepted else {
            return
        }
        await respondToOffer(transferId: transferId, accept: false)
        emit(.incomingOfferExpired(transferId: transferId))
    }

    // MARK: - Gửi tệp (stream-v1 & fallback data_open + resume + chờ verified)

    private func launchOutgoingTransferTask(
        transferId: String,
        deviceId: String,
        controlConn: TeleportConnection
    ) {
        activeSendTasks[transferId]?.cancel()
        let task: Task<Void, Never> = Task { [weak self] in
            guard let self else { return }
            await self.runOutgoingTransfer(transferId: transferId, to: deviceId, controlConn: controlConn)
        }
        activeSendTasks[transferId] = task
    }

    private func runOutgoingTransfer(
        transferId: String,
        to deviceId: String,
        controlConn: TeleportConnection
    ) async {
        guard let outgoing = activeOutgoingTransfers[transferId],
              let peer = trustStore.device(forId: deviceId),
              let endpoint = resolvePeerEndpoint(for: deviceId, peer: peer),
              let secId = try? identityStore.makeSecIdentity(for: identity) else {
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .failed
                $0.speedBytesPerSec = 0
            }
            cleanupOutgoingTransfer(transferId: transferId)
            emit(.chatUpdated(deviceId: deviceId))
            return
        }

        beginTransferActivity()
        defer {
            activeSendTasks.removeValue(forKey: transferId)
            endTransferActivity()
        }

        let useStreamV1 = peerCapabilities[deviceId]?.contains(TeleportCapabilities.streamV1) == true
        do {
            if useStreamV1 {
                try await sendViaPersistentStream(
                    outgoing: outgoing,
                    host: endpoint.host,
                    port: endpoint.port,
                    secId: secId,
                    peerFingerprint: peer.fingerprint,
                    controlConn: controlConn
                )
            } else {
                try await sendViaPerFileConnections(
                    outgoing: outgoing,
                    host: endpoint.host,
                    port: endpoint.port,
                    secId: secId,
                    peerFingerprint: peer.fingerprint,
                    controlConn: controlConn
                )
            }

            guard !pausedTransfers.contains(transferId) else { return }
            await chatHistory.flush()

            // Không chuyển sang `.completed` ngay: đánh dấu đã gửi xong và chờ `.verified` cho từng tệp từ bên nhận.
            if var current = activeOutgoingTransfers[transferId] {
                current.allFilesSent = true
                activeOutgoingTransfers[transferId] = current
            }
            await checkOutgoingCompletion(transferId: transferId)

            // Nếu vẫn còn tệp chưa nhận `.verified`, đặt hẹn giờ chờ xác nhận (60 giây).
            if activeOutgoingTransfers[transferId] != nil {
                scheduleOutgoingVerifyTimeout(transferId: transferId, deviceId: deviceId)
            }
        } catch is CancellationError {
            await chatHistory.flush()
        } catch {
            guard !pausedTransfers.contains(transferId) else { return }
            cleanupOutgoingTransfer(transferId: transferId)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .failed
                $0.speedBytesPerSec = 0
            }
            emit(.chatUpdated(deviceId: deviceId))
        }
    }

    private func sendViaPersistentStream(
        outgoing: OutgoingTransferState,
        host: String,
        port: UInt16,
        secId: SecIdentity,
        peerFingerprint: String,
        controlConn: TeleportConnection
    ) async throws {
        let dataConn = try await TeleportConnection.openTrusted(
            host: host,
            port: port,
            secIdentity: secId,
            expectedFingerprint: peerFingerprint
        )
        activeDataConnections[outgoing.transferId] = dataConn
        defer {
            activeDataConnections.removeValue(forKey: outgoing.transferId)
            Task { await dataConn.close() }
        }

        _ = try await dataConn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
        let settings = settingsStore.load()
        try await dataConn.sendMessage(
            .hello(
                protocolVersion: DiscoveryCore.protocolVersion,
                deviceId: identity.deviceId,
                name: settings.deviceName,
                appVersion: Self.appVersion,
                os: "ios",
                capabilities: Self.supportedCapabilities
            ),
            maxSize: Framing.maxPairingMessageSize
        )
        let seq = max(Int64(1), outgoingResumeSeq[outgoing.transferId] ?? 1)
        try await dataConn.sendMessage(
            .dataStreamOpen(transferId: outgoing.transferId, streamId: 0, seq: seq),
            maxSize: Framing.maxPairingMessageSize
        )

        var sentTotal: Int64 = 0
        var wireSentBytes: Int64 = 0
        let startedAt = Date()
        var lastEmit = Date.distantPast
        var lastPersist = Date.distantPast

        for (fileIndex, entry) in outgoing.entries.enumerated() {
            try Task.checkCancellation()

            if entry.isDir || entry.size == 0 {
                let emptyRoot = MerkleStream.emptyRootHex
                recordSentCompleteRoot(transferId: outgoing.transferId, fileIndex: fileIndex, rootHex: emptyRoot)
                try await controlConn.sendMessage(
                    .complete(transferId: outgoing.transferId, fileIndex: fileIndex, merkleRoot: emptyRoot)
                )
                continue
            }

            guard let url = outgoing.urls[fileIndex] else {
                throw DiskError.fileNotFound
            }
            let accessed = url.startAccessingSecurityScopedResource()
            defer { if accessed { url.stopAccessingSecurityScopedResource() } }

            let fileSize = entry.size
            let blockCount = try Blocks.blockCount(fileSize: fileSize)
            let resumeBf = outgoingResumeBitfields[outgoing.transferId]?[fileIndex]
            var merkle = MerkleStream()

            for idx in 0..<blockCount {
                try Task.checkCancellation()
                let (chunk, hash) = try await disk.readBlock(from: url, blockIndex: idx, fileSize: fileSize)
                try merkle.feed(hash)

                if resumeBf?.has(idx) != true {
                    let header = StreamBlockHeader(
                        fileIndex: UInt32(fileIndex),
                        blockIndex: UInt32(idx),
                        length: UInt32(chunk.count),
                        sha256: hash
                    )
                    let headerBytes = try Blocks.encodeStreamHeader(header)
                    var frame = Data(capacity: headerBytes.count + chunk.count)
                    frame.append(headerBytes)
                    frame.append(chunk)
                    try await dataConn.sendRaw(frame)
                    wireSentBytes += Int64(chunk.count)
                    try await applySpeedLimitIfNeeded(sentBytes: wireSentBytes, startedAt: startedAt)
                }

                sentTotal += Int64(chunk.count)
                let now = Date()
                let shouldPersist = now.timeIntervalSince(lastPersist) >= Self.historyPersistIntervalSeconds
                let shouldEmit = shouldPersist || now.timeIntervalSince(lastEmit) >= Self.uiProgressEmitIntervalSeconds
                if shouldEmit {
                    let elapsed = max(0.1, now.timeIntervalSince(startedAt))
                    await chatHistory.updateTransfer(
                        deviceId: outgoing.deviceId,
                        transferId: outgoing.transferId,
                        persist: shouldPersist
                    ) {
                        $0.transferredBytes = sentTotal
                        $0.speedBytesPerSec = Double(sentTotal) / elapsed
                    }
                    emit(.chatUpdated(deviceId: outgoing.deviceId))
                    lastEmit = now
                    if shouldPersist { lastPersist = now }
                }
            }

            let rootHex = merkle.rootHex()
            recordSentCompleteRoot(transferId: outgoing.transferId, fileIndex: fileIndex, rootHex: rootHex)
            try await controlConn.sendMessage(
                .complete(transferId: outgoing.transferId, fileIndex: fileIndex, merkleRoot: rootHex)
            )
        }
    }

    private func sendViaPerFileConnections(
        outgoing: OutgoingTransferState,
        host: String,
        port: UInt16,
        secId: SecIdentity,
        peerFingerprint: String,
        controlConn: TeleportConnection
    ) async throws {
        var sentTotal: Int64 = 0
        var wireSentBytes: Int64 = 0
        let startedAt = Date()
        var lastEmit = Date.distantPast
        var lastPersist = Date.distantPast

        for (fileIndex, entry) in outgoing.entries.enumerated() {
            try Task.checkCancellation()

            if entry.isDir || entry.size == 0 {
                let emptyRoot = MerkleStream.emptyRootHex
                recordSentCompleteRoot(transferId: outgoing.transferId, fileIndex: fileIndex, rootHex: emptyRoot)
                try await controlConn.sendMessage(
                    .complete(transferId: outgoing.transferId, fileIndex: fileIndex, merkleRoot: emptyRoot)
                )
                continue
            }

            guard let url = outgoing.urls[fileIndex] else {
                throw DiskError.fileNotFound
            }
            let accessed = url.startAccessingSecurityScopedResource()
            defer { if accessed { url.stopAccessingSecurityScopedResource() } }

            let fileSize = entry.size
            let blockCount = try Blocks.blockCount(fileSize: fileSize)
            let resumeBf = outgoingResumeBitfields[outgoing.transferId]?[fileIndex]

            let dataConn = try await TeleportConnection.openTrusted(
                host: host,
                port: port,
                secIdentity: secId,
                expectedFingerprint: peerFingerprint
            )
            activeDataConnections[outgoing.transferId] = dataConn
            defer {
                activeDataConnections.removeValue(forKey: outgoing.transferId)
                Task { await dataConn.close() }
            }

            _ = try await dataConn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
            let settings = settingsStore.load()
            try await dataConn.sendMessage(
                .hello(
                    protocolVersion: DiscoveryCore.protocolVersion,
                    deviceId: identity.deviceId,
                    name: settings.deviceName,
                    appVersion: Self.appVersion,
                    os: "ios",
                    capabilities: Self.supportedCapabilities
                ),
                maxSize: Framing.maxPairingMessageSize
            )
            let resumeSeq = max(Int64(1), outgoingResumeSeq[outgoing.transferId] ?? 1)
            try await dataConn.sendMessage(
                .dataOpen(transferId: outgoing.transferId, fileIndex: fileIndex, resumeSeq: resumeSeq),
                maxSize: Framing.maxPairingMessageSize
            )

            var merkle = MerkleStream()
            for idx in 0..<blockCount {
                try Task.checkCancellation()
                let (chunk, hash) = try await disk.readBlock(from: url, blockIndex: idx, fileSize: fileSize)
                try merkle.feed(hash)

                if resumeBf?.has(idx) != true {
                    let header = BlockHeader(index: UInt32(idx), length: UInt32(chunk.count), sha256: hash)
                    let headerBytes = try Blocks.encodeHeader(header)
                    var frame = Data(capacity: headerBytes.count + chunk.count)
                    frame.append(headerBytes)
                    frame.append(chunk)
                    try await dataConn.sendRaw(frame)
                    wireSentBytes += Int64(chunk.count)
                    try await applySpeedLimitIfNeeded(sentBytes: wireSentBytes, startedAt: startedAt)
                }

                sentTotal += Int64(chunk.count)
                let now = Date()
                let shouldPersist = now.timeIntervalSince(lastPersist) >= Self.historyPersistIntervalSeconds
                let shouldEmit = shouldPersist || now.timeIntervalSince(lastEmit) >= Self.uiProgressEmitIntervalSeconds
                if shouldEmit {
                    let elapsed = max(0.1, now.timeIntervalSince(startedAt))
                    await chatHistory.updateTransfer(
                        deviceId: outgoing.deviceId,
                        transferId: outgoing.transferId,
                        persist: shouldPersist
                    ) {
                        $0.transferredBytes = sentTotal
                        $0.speedBytesPerSec = Double(sentTotal) / elapsed
                    }
                    emit(.chatUpdated(deviceId: outgoing.deviceId))
                    lastEmit = now
                    if shouldPersist { lastPersist = now }
                }
            }

            let rootHex = merkle.rootHex()
            recordSentCompleteRoot(transferId: outgoing.transferId, fileIndex: fileIndex, rootHex: rootHex)
            try await controlConn.sendMessage(
                .complete(transferId: outgoing.transferId, fileIndex: fileIndex, merkleRoot: rootHex)
            )
        }
    }

    private func recordSentCompleteRoot(transferId: String, fileIndex: Int, rootHex: String) {
        guard var current = activeOutgoingTransfers[transferId] else { return }
        current.sentCompleteRoots[fileIndex] = rootHex
        activeOutgoingTransfers[transferId] = current
    }

    private func checkOutgoingCompletion(transferId: String) async {
        guard let outgoing = activeOutgoingTransfers[transferId],
              outgoing.verifiedFileIndices.count >= outgoing.entries.count else {
            return
        }

        var rootsByPath: [String: String] = [:]
        for (idx, entry) in outgoing.entries.enumerated() {
            if let root = outgoing.sentCompleteRoots[idx] {
                rootsByPath[entry.displayPath] = root
            }
        }
        let fileNames = outgoing.entries.map(\.displayPath)
        let receiptDigest = TransferReceipt.computeDigestHex(
            transferId: outgoing.transferId,
            peerDeviceId: outgoing.deviceId,
            fileNames: fileNames,
            totalBytes: outgoing.totalBytes,
            fileMerkleRoots: rootsByPath
        )
        let sigPayload = TransferReceipt.localSignaturePayload(
            transferId: outgoing.transferId,
            peerDeviceId: outgoing.deviceId,
            fileNames: fileNames,
            totalBytes: outgoing.totalBytes,
            fileMerkleRoots: rootsByPath
        )
        let sigHex = (try? identity.signP1363(sigPayload)).map { TeleportCrypto.hexEncode($0) }

        cleanupOutgoingTransfer(transferId: transferId)
        await chatHistory.updateTransfer(deviceId: outgoing.deviceId, transferId: transferId) {
            $0.status = .completed
            $0.transferredBytes = outgoing.totalBytes
            $0.speedBytesPerSec = 0
            $0.fileMerkleRoots = rootsByPath
            $0.expectedDigestHex = receiptDigest
            $0.receiptSignatureHex = sigHex
        }
        emit(.chatUpdated(deviceId: outgoing.deviceId))
        emit(.transferStateChanged(isActive: !activeOutgoingTransfers.isEmpty || !activeIncomingTransfers.isEmpty))
    }

    private func scheduleOutgoingVerifyTimeout(transferId: String, deviceId: String) {
        outgoingVerifyTimeoutTasks[transferId]?.cancel()
        outgoingVerifyTimeoutTasks[transferId] = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(Self.outgoingVerifyTimeoutSeconds * 1_000_000_000))
            guard !Task.isCancelled, let self else { return }
            await self.handleOutgoingVerifyTimeout(transferId: transferId, deviceId: deviceId)
        }
    }

    private func handleOutgoingVerifyTimeout(transferId: String, deviceId: String) async {
        outgoingVerifyTimeoutTasks.removeValue(forKey: transferId)
        guard activeOutgoingTransfers[transferId]?.deviceId == deviceId,
              !pausedTransfers.contains(transferId) else {
            return
        }
        cleanupOutgoingTransfer(transferId: transferId)
        await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
            $0.status = .failed
            $0.speedBytesPerSec = 0
        }
        emit(.chatUpdated(deviceId: deviceId))
        emit(.transferStateChanged(isActive: !activeOutgoingTransfers.isEmpty || !activeIncomingTransfers.isEmpty))
    }

    private func applySpeedLimitIfNeeded(sentBytes: Int64, startedAt: Date) async throws {
        let limit = settingsStore.load().speedLimitBps
        guard limit > 0, sentBytes > 0 else { return }
        let expectedElapsed = Double(sentBytes) / Double(limit)
        let actualElapsed = Date().timeIntervalSince(startedAt)
        let delay = expectedElapsed - actualElapsed
        if delay > 0.005 {
            try await Task.sleep(nanoseconds: UInt64(min(delay, 2.0) * 1_000_000_000))
        }
    }

    // MARK: - Nhận tệp (stream-v1 & data_open + chờ `complete` + đối chiếu Merkle + gửi `verified`)

    private func sendResumeForPendingFiles(incoming: IncomingTransferState, connection: TeleportConnection) async {
        for (fileIndex, entry) in incoming.files.enumerated() where !incoming.completedFileIndices.contains(fileIndex) {
            if entry.isDir || entry.size == 0 {
                // Đánh dấu sẵn sàng; chỉ hoàn tất sau khi nhận `.complete` từ bên gửi.
                if !entry.isDir,
                   let (partURL, stateURL, _) = try? await disk.prepareReceiveSession(
                       transferId: incoming.transferId,
                       fileIndex: fileIndex,
                       relPath: entry.displayPath,
                       fileSize: 0
                   ),
                   var current = activeIncomingTransfers[incoming.transferId] {
                    current.readyPartFiles[fileIndex] = ReadyPartFile(partURL: partURL, stateURL: stateURL)
                    activeIncomingTransfers[incoming.transferId] = current
                }
                await tryFinalizeReadyFile(transferId: incoming.transferId, fileIndex: fileIndex)
                continue
            }

            guard let (_, _, bf) = try? await disk.prepareReceiveSession(
                transferId: incoming.transferId,
                fileIndex: fileIndex,
                relPath: entry.displayPath,
                fileSize: entry.size
            ) else { continue }
            let nextSeq = (resumeSeqByDevice[incoming.deviceId] ?? 0) + 1
            resumeSeqByDevice[incoming.deviceId] = nextSeq
            let bfB64 = TeleportCrypto.strictBase64Encode(bf.bytes)
            try? await connection.sendMessage(
                .resume(transferId: incoming.transferId, fileIndex: fileIndex, seq: nextSeq, bitfieldB64: bfB64)
            )
        }
    }

    private func handleIncomingStreamConnection(
        _ conn: TeleportConnection,
        deviceId: String,
        transferId: String
    ) async {
        // Kiểm quyền sở hữu lượt nhận: ngăn máy tin cậy B bơm khối vào lượt của máy A.
        guard let initialIncoming = activeIncomingTransfers[transferId],
              initialIncoming.deviceId == deviceId else {
            await conn.close()
            return
        }

        beginTransferActivity()
        activeDataConnections[transferId] = conn
        defer {
            activeDataConnections.removeValue(forKey: transferId)
            endTransferActivity()
            Task { await conn.close() }
        }

        let fileSizes = initialIncoming.files.map(\.size)
        var sessions: [Int: (partURL: URL, stateURL: URL, bitfield: Bitfield, blocksSinceFlush: Int)] = [:]

        do {
            var receivedBytes: Int64 = 0
            for (fileIndex, entry) in initialIncoming.files.enumerated() where !initialIncoming.completedFileIndices.contains(fileIndex) {
                if entry.isDir {
                    await tryFinalizeReadyFile(transferId: transferId, fileIndex: fileIndex)
                    continue
                }
                let s = try await disk.prepareReceiveSession(
                    transferId: transferId,
                    fileIndex: fileIndex,
                    relPath: entry.displayPath,
                    fileSize: entry.size
                )
                if s.bitfield.isComplete {
                    markPartReady(transferId: transferId, fileIndex: fileIndex, partURL: s.partURL, stateURL: s.stateURL)
                    await tryFinalizeReadyFile(transferId: transferId, fileIndex: fileIndex)
                } else {
                    sessions[fileIndex] = (s.partURL, s.stateURL, s.bitfield, 0)
                }
                receivedBytes += min(entry.size, Int64(s.bitfield.completedCount) * Int64(Blocks.blockSize))
            }

            let startedAt = Date()
            var lastEmit = Date.distantPast
            var lastPersist = Date.distantPast

            while !sessions.isEmpty {
                if pausedTransfers.contains(transferId) {
                    await flushAllPendingSessions(sessions, transferId: transferId, files: initialIncoming.files)
                    await chatHistory.flush()
                    return
                }
                let headerData = try await conn.receiveExact(Blocks.streamBlockHeaderSize)
                let sHeader = try Blocks.decodeStreamHeader(headerData)
                try Blocks.checkStreamBlock(sHeader, fileSizes: fileSizes)
                let fIdx = Int(sHeader.fileIndex)
                guard var session = sessions[fIdx],
                      fIdx >= 0,
                      fIdx < initialIncoming.files.count else {
                    continue
                }
                let entry = initialIncoming.files[fIdx]
                let payload = try await conn.receiveExact(Int(sHeader.length))
                let singleHeader = BlockHeader(index: sHeader.blockIndex, length: sHeader.length, sha256: sHeader.sha256)
                session.blocksSinceFlush += 1
                let shouldFlushState = session.blocksSinceFlush >= DiskActor.stateSyncIntervalBlocks
                try await disk.writeBlock(
                    partURL: session.partURL,
                    stateURL: session.stateURL,
                    transferId: transferId,
                    fileIndex: fIdx,
                    relPath: entry.displayPath,
                    fileSize: entry.size,
                    header: singleHeader,
                    payload: payload,
                    bitfield: &session.bitfield,
                    flushState: shouldFlushState
                )
                if shouldFlushState || session.bitfield.isComplete {
                    session.blocksSinceFlush = 0
                }
                sessions[fIdx] = session

                receivedBytes += Int64(payload.count)
                let now = Date()
                let shouldPersist = now.timeIntervalSince(lastPersist) >= Self.historyPersistIntervalSeconds
                let shouldEmit = shouldPersist || now.timeIntervalSince(lastEmit) >= Self.uiProgressEmitIntervalSeconds
                if shouldEmit {
                    let elapsed = max(0.1, now.timeIntervalSince(startedAt))
                    await chatHistory.updateTransfer(
                        deviceId: deviceId,
                        transferId: transferId,
                        persist: shouldPersist
                    ) {
                        $0.transferredBytes = receivedBytes
                        $0.speedBytesPerSec = Double(receivedBytes) / elapsed
                    }
                    emit(.chatUpdated(deviceId: deviceId))
                    lastEmit = now
                    if shouldPersist { lastPersist = now }
                }

                if session.bitfield.isComplete {
                    sessions.removeValue(forKey: fIdx)
                    markPartReady(transferId: transferId, fileIndex: fIdx, partURL: session.partURL, stateURL: session.stateURL)
                    await tryFinalizeReadyFile(transferId: transferId, fileIndex: fIdx)
                }
            }
            await chatHistory.flush()
        } catch {
            await flushAllPendingSessions(sessions, transferId: transferId, files: initialIncoming.files)
            await chatHistory.flush()
            guard !pausedTransfers.contains(transferId) else { return }
            if activeIncomingTransfers[transferId] != nil {
                await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                    $0.status = .failed
                    $0.speedBytesPerSec = 0
                }
                emit(.chatUpdated(deviceId: deviceId))
            }
        }
    }

    private func handleIncomingDataConnection(
        _ conn: TeleportConnection,
        deviceId: String,
        transferId: String,
        fileIndex: Int
    ) async {
        // Kiểm quyền sở hữu lượt nhận.
        guard let initialIncoming = activeIncomingTransfers[transferId],
              initialIncoming.deviceId == deviceId,
              fileIndex >= 0,
              fileIndex < initialIncoming.files.count else {
            await conn.close()
            return
        }
        let entry = initialIncoming.files[fileIndex]

        beginTransferActivity()
        activeDataConnections[transferId] = conn
        defer {
            activeDataConnections.removeValue(forKey: transferId)
            endTransferActivity()
            Task { await conn.close() }
        }

        var stateURLForFlush: URL?
        var bitfieldForFlush: Bitfield?
        var blocksSinceFlush = 0

        do {
            var (partURL, stateURL, bitfield) = try await disk.prepareReceiveSession(
                transferId: transferId,
                fileIndex: fileIndex,
                relPath: entry.displayPath,
                fileSize: entry.size
            )
            stateURLForFlush = stateURL
            bitfieldForFlush = bitfield

            let startedAt = Date()
            var receivedBytes: Int64 = min(entry.size, Int64(bitfield.completedCount) * Int64(Blocks.blockSize))
            var lastEmit = Date.distantPast
            var lastPersist = Date.distantPast

            while !bitfield.isComplete {
                if pausedTransfers.contains(transferId) {
                    try? await disk.flushResumeState(
                        stateURL: stateURL,
                        transferId: transferId,
                        fileIndex: fileIndex,
                        relPath: entry.displayPath,
                        fileSize: entry.size,
                        bitfield: bitfield
                    )
                    await chatHistory.flush()
                    return
                }
                let headerData = try await conn.receiveExact(Blocks.blockHeaderSize)
                let header = try Blocks.decodeHeader(headerData)
                try Blocks.checkBlock(header, fileSize: entry.size)
                let payload = try await conn.receiveExact(Int(header.length))
                blocksSinceFlush += 1
                let shouldFlushState = blocksSinceFlush >= DiskActor.stateSyncIntervalBlocks
                try await disk.writeBlock(
                    partURL: partURL,
                    stateURL: stateURL,
                    transferId: transferId,
                    fileIndex: fileIndex,
                    relPath: entry.displayPath,
                    fileSize: entry.size,
                    header: header,
                    payload: payload,
                    bitfield: &bitfield,
                    flushState: shouldFlushState
                )
                bitfieldForFlush = bitfield
                if shouldFlushState || bitfield.isComplete {
                    blocksSinceFlush = 0
                }

                receivedBytes += Int64(payload.count)
                let now = Date()
                let shouldPersist = now.timeIntervalSince(lastPersist) >= Self.historyPersistIntervalSeconds
                let shouldEmit = shouldPersist || now.timeIntervalSince(lastEmit) >= Self.uiProgressEmitIntervalSeconds
                if shouldEmit {
                    let elapsed = max(0.1, now.timeIntervalSince(startedAt))
                    await chatHistory.updateTransfer(
                        deviceId: deviceId,
                        transferId: transferId,
                        persist: shouldPersist
                    ) {
                        $0.transferredBytes = receivedBytes
                        $0.speedBytesPerSec = Double(receivedBytes) / elapsed
                    }
                    emit(.chatUpdated(deviceId: deviceId))
                    lastEmit = now
                    if shouldPersist { lastPersist = now }
                }
            }

            await chatHistory.flush()
            markPartReady(transferId: transferId, fileIndex: fileIndex, partURL: partURL, stateURL: stateURL)
            await tryFinalizeReadyFile(transferId: transferId, fileIndex: fileIndex)
        } catch {
            if let sURL = stateURLForFlush, let bf = bitfieldForFlush, blocksSinceFlush > 0 {
                try? await disk.flushResumeState(
                    stateURL: sURL,
                    transferId: transferId,
                    fileIndex: fileIndex,
                    relPath: entry.displayPath,
                    fileSize: entry.size,
                    bitfield: bf
                )
            }
            await chatHistory.flush()
            guard !pausedTransfers.contains(transferId) else { return }
            if activeIncomingTransfers[transferId] != nil {
                await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                    $0.status = .failed
                    $0.speedBytesPerSec = 0
                }
                emit(.chatUpdated(deviceId: deviceId))
            }
        }
    }

    private func flushAllPendingSessions(
        _ sessions: [Int: (partURL: URL, stateURL: URL, bitfield: Bitfield, blocksSinceFlush: Int)],
        transferId: String,
        files: [OfferFileEntry]
    ) async {
        for (idx, session) in sessions where session.blocksSinceFlush > 0 && idx >= 0 && idx < files.count {
            let entry = files[idx]
            try? await disk.flushResumeState(
                stateURL: session.stateURL,
                transferId: transferId,
                fileIndex: idx,
                relPath: entry.displayPath,
                fileSize: entry.size,
                bitfield: session.bitfield
            )
        }
    }

    private func markPartReady(transferId: String, fileIndex: Int, partURL: URL, stateURL: URL) {
        guard var incoming = activeIncomingTransfers[transferId] else { return }
        incoming.readyPartFiles[fileIndex] = ReadyPartFile(partURL: partURL, stateURL: stateURL)
        activeIncomingTransfers[transferId] = incoming
    }

    /// Chỉ xác minh Merkle root và hoàn tất tệp khi ĐÃ ĐỦ CẢ HAI: mọi khối trên đĩa VÀ `complete.merkle_root` từ bên gửi.
    private func tryFinalizeReadyFile(transferId: String, fileIndex: Int) async {
        guard var incoming = activeIncomingTransfers[transferId],
              fileIndex >= 0,
              fileIndex < incoming.files.count,
              !incoming.completedFileIndices.contains(fileIndex),
              let expectedRoot = incoming.receivedCompleteRoots[fileIndex] else {
            return
        }

        let entry = incoming.files[fileIndex]
        let savedPath: String?

        do {
            if entry.isDir {
                guard TeleportCrypto.constantTimeEqual(MerkleStream.emptyRootHex, expectedRoot.lowercased()) else {
                    throw DiskError.merkleRootMismatch
                }
                _ = try await disk.createEmptyDirectory(relPath: entry.displayPath, subfolderName: incoming.subfolderName)
                savedPath = nil
            } else {
                guard let ready = incoming.readyPartFiles[fileIndex] else {
                    // Đã nhận `complete` nhưng khối cuối chưa tới xong -> chờ kết nối dữ liệu hoàn tất.
                    return
                }
                let finalURL = try await disk.verifyAndFinalize(
                    partURL: ready.partURL,
                    stateURL: ready.stateURL,
                    relPath: entry.displayPath,
                    fileSize: entry.size,
                    expectedMerkleRootHex: expectedRoot,
                    subfolderName: incoming.subfolderName
                )
                savedPath = finalURL.path
            }
        } catch {
            // Sai Merkle root hoặc lỗi đĩa -> hủy lượt và báo lỗi rõ ràng, KHÔNG đổi tên tệp hỏng.
            activeIncomingTransfers.removeValue(forKey: transferId)
            pausedTransfers.remove(transferId)
            if let dataConn = activeDataConnections.removeValue(forKey: transferId) {
                await dataConn.close()
            }
            await disk.cleanTransferStaging(transferId: transferId)
            if let ctrl = controlLinks[incoming.deviceId] {
                try? await ctrl.sendMessage(.cancel(transferId: transferId, reason: "error"))
            }
            await chatHistory.updateTransfer(deviceId: incoming.deviceId, transferId: transferId) {
                $0.status = .failed
                $0.speedBytesPerSec = 0
            }
            emit(.chatUpdated(deviceId: incoming.deviceId))
            emit(.transferStateChanged(isActive: !activeOutgoingTransfers.isEmpty || !activeIncomingTransfers.isEmpty))
            return
        }

        incoming.readyPartFiles.removeValue(forKey: fileIndex)
        incoming.completedFileIndices.insert(fileIndex)
        incoming.verifiedMerkleRoots[entry.displayPath] = expectedRoot.lowercased()
        let isAllDone = incoming.completedFileIndices.count >= incoming.files.count

        if isAllDone {
            activeIncomingTransfers.removeValue(forKey: transferId)
        } else {
            activeIncomingTransfers[transferId] = incoming
        }

        if let ctrl = controlLinks[incoming.deviceId] {
            try? await ctrl.sendMessage(.verified(transferId: transferId, fileIndex: fileIndex))
        }

        if isAllDone {
            let fileNames = incoming.files.map(\.displayPath)
            let receiptDigest = TransferReceipt.computeDigestHex(
                transferId: transferId,
                peerDeviceId: incoming.deviceId,
                fileNames: fileNames,
                totalBytes: incoming.totalBytes,
                fileMerkleRoots: incoming.verifiedMerkleRoots
            )
            let sigPayload = TransferReceipt.localSignaturePayload(
                transferId: transferId,
                peerDeviceId: incoming.deviceId,
                fileNames: fileNames,
                totalBytes: incoming.totalBytes,
                fileMerkleRoots: incoming.verifiedMerkleRoots
            )
            let sigHex = (try? identity.signP1363(sigPayload)).map { TeleportCrypto.hexEncode($0) }

            await chatHistory.updateTransfer(deviceId: incoming.deviceId, transferId: transferId) {
                if let path = savedPath {
                    $0.savedFilePaths.append(path)
                }
                $0.transferredBytes = incoming.totalBytes
                $0.speedBytesPerSec = 0
                $0.status = .completed
                $0.fileMerkleRoots = incoming.verifiedMerkleRoots
                $0.expectedDigestHex = receiptDigest
                $0.receiptSignatureHex = sigHex
            }
            emit(.transferStateChanged(isActive: !activeOutgoingTransfers.isEmpty || !activeIncomingTransfers.isEmpty))
        } else if let path = savedPath {
            await chatHistory.updateTransfer(deviceId: incoming.deviceId, transferId: transferId) {
                $0.savedFilePaths.append(path)
            }
        }
        emit(.chatUpdated(deviceId: incoming.deviceId))
    }

    // MARK: - Tiện ích nội bộ

    private func resolvePeerEndpoint(for deviceId: String, peer: TrustedDevice) -> (host: String, port: UInt16)? {
        if let active = controlLinkEndpoints[deviceId] {
            return active
        }
        if let saved = Self.parseHostPort(peer.lastAddress) {
            return saved
        }
        if let discovered = discoveredById[deviceId], let firstIP = discovered.addresses.first {
            return (firstIP, discovered.port)
        }
        return nil
    }

    private static func parseHostPort(_ raw: String?) -> (host: String, port: UInt16)? {
        guard let raw, !raw.isEmpty else { return nil }
        let parts = raw.split(separator: ":", maxSplits: 1)
        guard parts.count == 2, let port = UInt16(parts[1]), port > 0 else { return nil }
        let host = String(parts[0])
        guard !host.isEmpty else { return nil }
        return (host, port)
    }

    private func cleanupOutgoingTransfer(transferId: String) {
        outgoingVerifyTimeoutTasks.removeValue(forKey: transferId)?.cancel()
        if let removed = activeOutgoingTransfers.removeValue(forKey: transferId),
           removed.cleanupSourcesWhenDone {
            releaseEphemeralSources(removed.urls)
        }
        outgoingResumeBitfields.removeValue(forKey: transferId)
        outgoingResumeSeq.removeValue(forKey: transferId)
        activeSendTasks.removeValue(forKey: transferId)?.cancel()
    }

    private func retainEphemeralSources(_ urls: [URL?]) {
        for case let url? in urls {
            ephemeralSourceRefCounts[url, default: 0] += 1
        }
    }

    private func releaseEphemeralSources(_ urls: [URL?]) {
        for case let url? in urls {
            guard let count = ephemeralSourceRefCounts[url] else { continue }
            if count <= 1 {
                ephemeralSourceRefCounts.removeValue(forKey: url)
                try? FileManager.default.removeItem(at: url)
            } else {
                ephemeralSourceRefCounts[url] = count - 1
            }
        }
    }

    private func beginTransferActivity() {
        activeTransferCount += 1
        if activeTransferCount == 1 {
            emit(.transferStateChanged(isActive: true))
        }
    }

    private func endTransferActivity() {
        activeTransferCount = max(0, activeTransferCount - 1)
        if activeTransferCount == 0 {
            emit(.transferStateChanged(isActive: false))
        }
    }
}
