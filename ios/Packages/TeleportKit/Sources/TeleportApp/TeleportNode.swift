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
    let urls: [URL]
    let entries: [OfferFileEntry]
    let totalBytes: Int64
    var accepted: Bool
}

private struct IncomingTransferState: Sendable {
    let transferId: String
    let deviceId: String
    let deviceName: String
    let files: [OfferFileEntry]
    let totalBytes: Int64
    let subfolderName: String?
    var completedFileIndices: Set<Int>
}

/// Nút mạng trung tâm của ZCL Teleport iOS: điều phối Listener, Bonjour, kết nối điều khiển,
/// ghép đôi 6 số, nhắn tin `chat_text`, hàng đợi ngoại tuyến, `pause-v1`, `resume` và `stream-v1`.
public actor TeleportNode {
    public static let appVersion = "1.1.0"
    public static let supportedCapabilities: [String] = [
        TeleportCapabilities.streamV1,
        TeleportCapabilities.pauseV1,
    ]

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
    private var peerCapabilities: [String: Set<String>] = [:]
    private var discoveredById: [String: DiscoveredServiceRecord] = [:]

    private var queuedTextsByDevice: [String: [QueuedText]] = [:]
    private var queuedOutgoingTransfersByDevice: [String: [OutgoingTransferState]] = [:]
    private var activeOutgoingTransfers: [String: OutgoingTransferState] = [:]
    private var outgoingResumeBitfields: [String: [Int: Bitfield]] = [:]
    private var outgoingResumeSeq: [String: Int] = [:]

    private var activeIncomingTransfers: [String: IncomingTransferState] = [:]
    private var resumeSeqByDevice: [String: Int] = [:]

    private var pausedTransfers: Set<String> = []
    private var activeSendTasks: [String: Task<Void, Never>] = [:]
    private var activeDataConnections: [String: TeleportConnection] = [:]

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
        self.trustStore = TrustStore(fileURL: configDirectory.appendingPathComponent("trusted.json"))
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
        let settings = settingsStore.load()
        let newListener = TeleportListener(secIdentity: secId, trustStore: trustStore)
        let port = try await newListener.start(
            preferredPort: settings.preferredPort,
            bonjourDeviceId: settings.visible ? identity.deviceId : nil,
            bonjourName: settings.visible ? settings.deviceName : nil,
            stealth: settings.stealth
        ) { [weak self] conn in
            await self?.handleIncomingConnection(conn)
        }
        self.listener = newListener
        self.boundPort = port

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
        for task in activeSendTasks.values {
            task.cancel()
        }
        activeSendTasks.removeAll()
        for conn in activeDataConnections.values {
            await conn.close()
        }
        activeDataConnections.removeAll()
        for conn in controlLinks.values {
            await conn.close()
        }
        controlLinks.removeAll()
        peerCapabilities.removeAll()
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

    public func unpair(deviceId: String) async throws {
        _ = try trustStore.remove(deviceId: deviceId)
        queuedTextsByDevice.removeValue(forKey: deviceId)
        queuedOutgoingTransfersByDevice.removeValue(forKey: deviceId)
        peerCapabilities.removeValue(forKey: deviceId)
        if let conn = controlLinks.removeValue(forKey: deviceId) {
            await conn.close()
        }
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
    }

    public func sendFiles(to deviceId: String, urls: [URL]) async throws {
        let collected = try collectOutgoingFiles(from: urls)
        guard !collected.urls.isEmpty else { return }

        let transferId = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        let outgoing = OutgoingTransferState(
            transferId: transferId,
            deviceId: deviceId,
            urls: collected.urls,
            entries: collected.entries,
            totalBytes: collected.totalBytes,
            accepted: false
        )

        if let conn = controlLinks[deviceId] {
            activeOutgoingTransfers[transferId] = outgoing
            let chatItem = ChatItem(
                deviceId: deviceId,
                isOutgoing: true,
                transferId: transferId,
                fileNames: collected.entries.map(\.relPath),
                totalBytes: collected.totalBytes,
                status: .pendingOffer
            )
            await chatHistory.append(chatItem)
            emit(.chatUpdated(deviceId: deviceId))
            try await conn.sendMessage(
                .offer(transferId: transferId, files: collected.entries, totalBytes: collected.totalBytes)
            )
        } else {
            var list = queuedOutgoingTransfersByDevice[deviceId] ?? []
            list.append(outgoing)
            queuedOutgoingTransfersByDevice[deviceId] = list
            let chatItem = ChatItem(
                deviceId: deviceId,
                isOutgoing: true,
                transferId: transferId,
                fileNames: collected.entries.map(\.relPath),
                totalBytes: collected.totalBytes,
                status: .queued
            )
            await chatHistory.append(chatItem)
            emit(.chatUpdated(deviceId: deviceId))
        }
    }

    public func respondToOffer(transferId: String, accept: Bool) async {
        guard let pending = activeIncomingTransfers[transferId],
              let conn = controlLinks[pending.deviceId] else {
            return
        }
        if accept {
            await chatHistory.updateTransfer(deviceId: pending.deviceId, transferId: transferId) {
                $0.status = .transferring
            }
            emit(.chatUpdated(deviceId: pending.deviceId))
            try? await conn.sendMessage(.accept(transferId: transferId))
            await sendResumeForPendingFiles(incoming: pending, connection: conn)
        } else {
            activeIncomingTransfers.removeValue(forKey: transferId)
            await chatHistory.updateTransfer(deviceId: pending.deviceId, transferId: transferId) {
                $0.status = .rejected
            }
            emit(.chatUpdated(deviceId: pending.deviceId))
            try? await conn.sendMessage(.reject(transferId: transferId, reason: "rejected"))
        }
    }

    /// Tạm dừng thủ công một lượt truyền đang chạy (`pause-v1`).
    public func pauseTransfer(transferId: String, deviceId: String) async {
        guard activeOutgoingTransfers[transferId] != nil || activeIncomingTransfers[transferId] != nil else {
            return
        }
        pausedTransfers.insert(transferId)
        activeSendTasks.removeValue(forKey: transferId)?.cancel()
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
        activeSendTasks.removeValue(forKey: transferId)?.cancel()
        if let dataConn = activeDataConnections.removeValue(forKey: transferId) {
            await dataConn.close()
        }
        activeOutgoingTransfers.removeValue(forKey: transferId)
        activeIncomingTransfers.removeValue(forKey: transferId)
        if var queued = queuedOutgoingTransfersByDevice[deviceId] {
            queued.removeAll { $0.transferId == transferId }
            queuedOutgoingTransfersByDevice[deviceId] = queued
        }
        await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
            $0.status = .cancelled
            $0.speedBytesPerSec = 0
        }
        emit(.chatUpdated(deviceId: deviceId))
        if let ctrl = controlLinks[deviceId] {
            try? await ctrl.sendMessage(.cancel(transferId: transferId, reason: "user_cancelled"))
        }
        emit(.transferStateChanged(isActive: !activeOutgoingTransfers.isEmpty || !activeIncomingTransfers.isEmpty))
    }

    /// Gửi cùng một danh sách tệp tới nhiều máy tin cậy (đồng bộ luồng Share Sheet nhiều máy).
    public func sendFilesToMultiple(deviceIds: [String], urls: [URL]) async {
        for deviceId in deviceIds {
            try? await sendFiles(to: deviceId, urls: urls)
        }
    }

    /// Xóa một tin nhắn/mục lịch sử cụ thể.
    public func deleteChatItem(deviceId: String, itemId: String) async {
        await chatHistory.deleteItem(deviceId: deviceId, itemId: itemId)
        emit(.chatUpdated(deviceId: deviceId))
    }

    /// Xóa toàn bộ lịch sử trò chuyện của một máy.
    public func clearHistory(deviceId: String) async {
        await chatHistory.clear(deviceId: deviceId)
        emit(.chatUpdated(deviceId: deviceId))
    }

    /// Xóa toàn bộ lịch sử trò chuyện của mọi máy.
    public func clearAllHistory() async {
        await chatHistory.clearAll()
        emit(.stateChanged)
    }

    /// Thử kết nối lại với máy tin cậy theo địa chỉ gần nhất hoặc bản ghi Bonjour hiện tại.
    public func reconnect(deviceId: String) async {
        guard let trusted = trustStore.device(forId: deviceId) else { return }
        if let rec = discoveredById[deviceId], let firstIP = rec.addresses.first {
            await ensureControlConnection(for: trusted, host: firstIP, port: rec.port)
            return
        }
        if let addr = trusted.lastAddress {
            let parts = addr.split(separator: ":")
            if parts.count == 2, let port = UInt16(parts[1]) {
                await ensureControlConnection(for: trusted, host: String(parts[0]), port: port)
            }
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
                            files: outgoing.entries,
                            totalBytes: outgoing.totalBytes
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

    // MARK: - Thu thập tệp & thư mục đệ quy

    private func collectOutgoingFiles(from urls: [URL]) throws -> (urls: [URL], entries: [OfferFileEntry], totalBytes: Int64) {
        var flatURLs: [URL] = []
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
                let cleanName = Filenames.sanitizeComponent(url.lastPathComponent)
                entries.append(OfferFileEntry(fileIndex: flatURLs.count, relPath: cleanName, size: size))
                flatURLs.append(url)
                totalBytes += size
            } else {
                let rootName = Filenames.sanitizeComponent(url.lastPathComponent)
                let basePath = url.standardizedFileURL.path
                guard let enumerator = fm.enumerator(
                    at: url,
                    includingPropertiesForKeys: [.isRegularFileKey, .fileSizeKey],
                    options: [.skipsHiddenFiles]
                ) else { continue }
                let allObjects = enumerator.allObjects.compactMap { $0 as? URL }
                for child in allObjects.sorted(by: { $0.path < $1.path }) {
                    let values = try? child.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey])
                    guard values?.isRegularFile == true else { continue }
                    let childPath = child.standardizedFileURL.path
                    var relative = childPath
                    if relative.hasPrefix(basePath) {
                        relative = String(relative.dropFirst(basePath.count))
                    }
                    relative = relative.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
                    let combined = relative.isEmpty ? "\(rootName)/\(child.lastPathComponent)" : "\(rootName)/\(relative)"
                    let cleanRel = (try? Filenames.sanitizeRelativePath(combined)) ?? Filenames.sanitizeComponent(child.lastPathComponent)
                    let size = Int64(values?.fileSize ?? 0)
                    entries.append(OfferFileEntry(fileIndex: flatURLs.count, relPath: cleanRel, size: size))
                    flatURLs.append(child)
                    totalBytes += size
                }
            }
        }
        return (flatURLs, entries, totalBytes)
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
            guard case let .hello(proto, peerId, _, _, _, caps) = serverHello,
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
            try? trustStore.updateDevice(peer.deviceId) { $0.lastAddress = "\(host):\(port)" }
            registerControlLink(deviceId: peer.deviceId, connection: conn, isOutbound: true)
        } catch {
            // Sẽ thử lại ở chu kỳ khám phá kế tiếp.
        }
    }

    private func handleIncomingConnection(_ conn: TeleportConnection) async {
        let settings = settingsStore.load()
        let peerCert = await conn.peerCertificate

        // Máy đang ẩn và không ở chế độ chờ ghép đôi -> đóng ngay kết nối ẩn danh.
        if peerCert == nil && !settings.visible && !waitingForPairMode {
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
            guard case let .hello(proto, peerId, _, _, peerOS, caps) = peerHello,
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
            case let .pairRequest(reqId, reqName, certPem):
                guard peerCert == nil else {
                    await conn.close()
                    return
                }
                do {
                    let trusted = try await pairing.handleIncoming(
                        connection: conn,
                        peerHelloOS: peerOS,
                        pairRequest: (reqId, reqName, certPem)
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
            Task { await existing.close() }
        }
        controlLinks[deviceId] = connection
        emit(.stateChanged)

        Task {
            await self.flushOfflineQueues(for: deviceId, connection: connection)
            await self.runControlLoop(deviceId: deviceId, connection: connection)
        }
    }

    private func runControlLoop(deviceId: String, connection: TeleportConnection) async {
        defer {
            Task {
                await connection.close()
                await self.detachControlLink(deviceId: deviceId)
            }
        }
        while true {
            do {
                let msg = try await connection.receiveMessage(
                    maxSize: Framing.maxMessageSize,
                    timeout: KeepalivePolicy.pingIntervalSeconds + KeepalivePolicy.pongTimeoutSeconds
                )
                await handleControlMessage(msg, from: deviceId, connection: connection)
            } catch {
                break
            }
        }
    }

    private func detachControlLink(deviceId: String) {
        controlLinks.removeValue(forKey: deviceId)
        emit(.stateChanged)
    }

    private func handleControlMessage(_ msg: TeleportMessage, from deviceId: String, connection: TeleportConnection) async {
        switch msg {
        case let .ping(seq):
            try? await connection.sendMessage(.pong(seq: seq))

        case .pong:
            break

        case let .chatText(msgId, text):
            let item = ChatItem(id: msgId, deviceId: deviceId, isOutgoing: false, text: text)
            await chatHistory.append(item)
            emit(.chatUpdated(deviceId: deviceId))

        case let .offer(transferId, files, totalBytes):
            let devName = trustStore.device(forId: deviceId)?.name ?? deviceId
            let autoAccept = trustStore.device(forId: deviceId)?.autoAccept ?? false
            let settings = settingsStore.load()
            let subfolder = settings.createSubfolderPerTransfer
                ? DiskActor.makeTransferSubfolderName(deviceName: devName)
                : nil

            let item = ChatItem(
                deviceId: deviceId,
                isOutgoing: false,
                transferId: transferId,
                fileNames: files.map(\.relPath),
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
                completedFileIndices: []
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
            }

        case let .accept(transferId):
            if var outgoing = activeOutgoingTransfers[transferId] {
                outgoing.accepted = true
                activeOutgoingTransfers[transferId] = outgoing
            }
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .transferring
            }
            emit(.chatUpdated(deviceId: deviceId))
            launchOutgoingTransferTask(transferId: transferId, deviceId: deviceId, controlConn: connection)

        case let .resume(transferId, fileIndex, seq, bitfieldB64):
            guard let outgoing = activeOutgoingTransfers[transferId],
                  let entry = outgoing.entries.first(where: { $0.fileIndex == fileIndex }),
                  let bfBytes = TeleportCrypto.strictBase64Decode(bitfieldB64),
                  let blockCount = try? Blocks.blockCount(fileSize: entry.size),
                  let bf = try? Bitfield(blockCount: blockCount, bytes: bfBytes) else {
                return
            }
            var map = outgoingResumeBitfields[transferId] ?? [:]
            map[fileIndex] = bf
            outgoingResumeBitfields[transferId] = map
            outgoingResumeSeq[transferId] = max(outgoingResumeSeq[transferId] ?? 0, seq)
            if outgoing.accepted && activeSendTasks[transferId] == nil && !pausedTransfers.contains(transferId) {
                launchOutgoingTransferTask(transferId: transferId, deviceId: deviceId, controlConn: connection)
            }

        case let .transferPause(transferId):
            pausedTransfers.insert(transferId)
            activeSendTasks.removeValue(forKey: transferId)?.cancel()
            if let dataConn = activeDataConnections.removeValue(forKey: transferId) {
                await dataConn.close()
            }
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .paused
                $0.speedBytesPerSec = 0
            }
            emit(.chatUpdated(deviceId: deviceId))

        case let .transferResume(transferId):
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

        case let .reject(transferId, _):
            cleanupOutgoingTransfer(transferId: transferId)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .rejected
            }
            emit(.chatUpdated(deviceId: deviceId))

        case let .cancel(transferId, _):
            cleanupOutgoingTransfer(transferId: transferId)
            activeIncomingTransfers.removeValue(forKey: transferId)
            pausedTransfers.remove(transferId)
            if let dataConn = activeDataConnections.removeValue(forKey: transferId) {
                await dataConn.close()
            }
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .cancelled
            }
            emit(.chatUpdated(deviceId: deviceId))

        default:
            break
        }
    }

    // MARK: - Gửi tệp (stream-v1 & fallback data_open + resume)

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
              let discovered = discoveredById[deviceId],
              let host = discovered.addresses.first,
              let secId = try? identityStore.makeSecIdentity(for: identity) else {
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
                    host: host,
                    port: discovered.port,
                    secId: secId,
                    peerFingerprint: peer.fingerprint,
                    controlConn: controlConn
                )
            } else {
                try await sendViaPerFileConnections(
                    outgoing: outgoing,
                    host: host,
                    port: discovered.port,
                    secId: secId,
                    peerFingerprint: peer.fingerprint,
                    controlConn: controlConn
                )
            }

            guard !pausedTransfers.contains(transferId) else { return }
            cleanupOutgoingTransfer(transferId: transferId)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .completed
            }
            emit(.chatUpdated(deviceId: deviceId))
        } catch is CancellationError {
            // Đã tạm dừng hoặc hủy có chủ đích.
        } catch {
            guard !pausedTransfers.contains(transferId) else { return }
            cleanupOutgoingTransfer(transferId: transferId)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .failed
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
        let seq = outgoingResumeSeq[outgoing.transferId] ?? 1
        try await dataConn.sendMessage(
            .dataStreamOpen(transferId: outgoing.transferId, streamId: 0, seq: seq),
            maxSize: Framing.maxPairingMessageSize
        )

        var sentTotal: Int64 = 0
        let startedAt = Date()

        for (fileIndex, url) in outgoing.urls.enumerated() {
            try Task.checkCancellation()
            let accessed = url.startAccessingSecurityScopedResource()
            defer { if accessed { url.stopAccessingSecurityScopedResource() } }

            let fileSize = outgoing.entries[fileIndex].size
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
                }

                sentTotal += Int64(chunk.count)
                let elapsed = max(0.1, Date().timeIntervalSince(startedAt))
                await chatHistory.updateTransfer(deviceId: outgoing.deviceId, transferId: outgoing.transferId) {
                    $0.transferredBytes = sentTotal
                    $0.speedBytesPerSec = Double(sentTotal) / elapsed
                }
                emit(.chatUpdated(deviceId: outgoing.deviceId))
            }

            try await controlConn.sendMessage(
                .complete(transferId: outgoing.transferId, fileIndex: fileIndex, merkleRoot: merkle.rootHex())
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
        let startedAt = Date()

        for (fileIndex, url) in outgoing.urls.enumerated() {
            try Task.checkCancellation()
            let accessed = url.startAccessingSecurityScopedResource()
            defer { if accessed { url.stopAccessingSecurityScopedResource() } }

            let fileSize = outgoing.entries[fileIndex].size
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
            try await dataConn.sendMessage(
                .dataOpen(transferId: outgoing.transferId, fileIndex: fileIndex, role: "sender"),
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
                }

                sentTotal += Int64(chunk.count)
                let elapsed = max(0.1, Date().timeIntervalSince(startedAt))
                await chatHistory.updateTransfer(deviceId: outgoing.deviceId, transferId: outgoing.transferId) {
                    $0.transferredBytes = sentTotal
                    $0.speedBytesPerSec = Double(sentTotal) / elapsed
                }
                emit(.chatUpdated(deviceId: outgoing.deviceId))
            }

            try await controlConn.sendMessage(
                .complete(transferId: outgoing.transferId, fileIndex: fileIndex, merkleRoot: merkle.rootHex())
            )
        }
    }

    // MARK: - Nhận tệp (stream-v1 & data_open + resume + verified)

    private func sendResumeForPendingFiles(incoming: IncomingTransferState, connection: TeleportConnection) async {
        for entry in incoming.files where !incoming.completedFileIndices.contains(entry.fileIndex) {
            guard let (_, _, bf) = try? await disk.prepareReceiveSession(
                transferId: incoming.transferId,
                fileIndex: entry.fileIndex,
                relPath: entry.relPath,
                fileSize: entry.size
            ) else { continue }
            let nextSeq = (resumeSeqByDevice[incoming.deviceId] ?? 0) + 1
            resumeSeqByDevice[incoming.deviceId] = nextSeq
            let bfB64 = TeleportCrypto.strictBase64Encode(bf.bytes)
            try? await connection.sendMessage(
                .resume(transferId: incoming.transferId, fileIndex: entry.fileIndex, seq: nextSeq, bitfieldB64: bfB64)
            )
        }
    }

    private func handleIncomingStreamConnection(
        _ conn: TeleportConnection,
        deviceId: String,
        transferId: String
    ) async {
        beginTransferActivity()
        activeDataConnections[transferId] = conn
        defer {
            activeDataConnections.removeValue(forKey: transferId)
            endTransferActivity()
            Task { await conn.close() }
        }
        guard var incoming = activeIncomingTransfers[transferId] else { return }
        let fileSizes = incoming.files.map(\.size)

        do {
            var sessions: [Int: (partURL: URL, stateURL: URL, bitfield: Bitfield)] = [:]
            var receivedBytes: Int64 = 0
            for entry in incoming.files where !incoming.completedFileIndices.contains(entry.fileIndex) {
                let s = try await disk.prepareReceiveSession(
                    transferId: transferId,
                    fileIndex: entry.fileIndex,
                    relPath: entry.relPath,
                    fileSize: entry.size
                )
                sessions[entry.fileIndex] = s
                receivedBytes += min(entry.size, Int64(s.bitfield.completedCount) * Int64(Blocks.blockSize))
            }

            // Hoàn tất ngay tệp 0 byte nếu có.
            for entry in incoming.files where entry.size == 0 && !incoming.completedFileIndices.contains(entry.fileIndex) {
                if let s = sessions.removeValue(forKey: entry.fileIndex) {
                    try await finalizeReceivedFile(
                        incoming: &incoming,
                        entry: entry,
                        partURL: s.partURL,
                        stateURL: s.stateURL
                    )
                }
            }

            let startedAt = Date()
            while incoming.completedFileIndices.count < incoming.files.count {
                if pausedTransfers.contains(transferId) { return }
                let headerData = try await conn.receiveExact(Blocks.streamBlockHeaderSize)
                let sHeader = try Blocks.decodeStreamHeader(headerData)
                try Blocks.checkStreamBlock(sHeader, fileSizes: fileSizes)
                let fIdx = Int(sHeader.fileIndex)
                guard var session = sessions[fIdx],
                      let entry = incoming.files.first(where: { $0.fileIndex == fIdx }) else {
                    continue
                }
                let payload = try await conn.receiveExact(Int(sHeader.length))
                let singleHeader = BlockHeader(index: sHeader.blockIndex, length: sHeader.length, sha256: sHeader.sha256)
                try await disk.writeBlock(
                    partURL: session.partURL,
                    stateURL: session.stateURL,
                    transferId: transferId,
                    fileIndex: fIdx,
                    relPath: entry.relPath,
                    fileSize: entry.size,
                    header: singleHeader,
                    payload: payload,
                    bitfield: &session.bitfield
                )
                sessions[fIdx] = session

                receivedBytes += Int64(payload.count)
                let elapsed = max(0.1, Date().timeIntervalSince(startedAt))
                await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                    $0.transferredBytes = receivedBytes
                    $0.speedBytesPerSec = Double(receivedBytes) / elapsed
                }
                emit(.chatUpdated(deviceId: deviceId))

                if session.bitfield.isComplete {
                    sessions.removeValue(forKey: fIdx)
                    try await finalizeReceivedFile(
                        incoming: &incoming,
                        entry: entry,
                        partURL: session.partURL,
                        stateURL: session.stateURL
                    )
                }
            }

            activeIncomingTransfers.removeValue(forKey: transferId)
        } catch {
            guard !pausedTransfers.contains(transferId) else { return }
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .failed
            }
            emit(.chatUpdated(deviceId: deviceId))
        }
    }

    private func handleIncomingDataConnection(
        _ conn: TeleportConnection,
        deviceId: String,
        transferId: String,
        fileIndex: Int
    ) async {
        beginTransferActivity()
        activeDataConnections[transferId] = conn
        defer {
            activeDataConnections.removeValue(forKey: transferId)
            endTransferActivity()
            Task { await conn.close() }
        }
        guard var incoming = activeIncomingTransfers[transferId],
              let entry = incoming.files.first(where: { $0.fileIndex == fileIndex }) else {
            return
        }

        do {
            var (partURL, stateURL, bitfield) = try await disk.prepareReceiveSession(
                transferId: transferId,
                fileIndex: fileIndex,
                relPath: entry.relPath,
                fileSize: entry.size
            )
            let startedAt = Date()
            var receivedBytes: Int64 = min(entry.size, Int64(bitfield.completedCount) * Int64(Blocks.blockSize))

            while !bitfield.isComplete {
                if pausedTransfers.contains(transferId) { return }
                let headerData = try await conn.receiveExact(Blocks.blockHeaderSize)
                let header = try Blocks.decodeHeader(headerData)
                try Blocks.checkBlock(header, fileSize: entry.size)
                let payload = try await conn.receiveExact(Int(header.length))
                try await disk.writeBlock(
                    partURL: partURL,
                    stateURL: stateURL,
                    transferId: transferId,
                    fileIndex: fileIndex,
                    relPath: entry.relPath,
                    fileSize: entry.size,
                    header: header,
                    payload: payload,
                    bitfield: &bitfield
                )
                receivedBytes += Int64(payload.count)
                let elapsed = max(0.1, Date().timeIntervalSince(startedAt))
                await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                    $0.transferredBytes = receivedBytes
                    $0.speedBytesPerSec = Double(receivedBytes) / elapsed
                }
                emit(.chatUpdated(deviceId: deviceId))
            }

            try await finalizeReceivedFile(
                incoming: &incoming,
                entry: entry,
                partURL: partURL,
                stateURL: stateURL
            )
            if incoming.completedFileIndices.count >= incoming.files.count {
                activeIncomingTransfers.removeValue(forKey: transferId)
            } else {
                activeIncomingTransfers[transferId] = incoming
            }
        } catch {
            guard !pausedTransfers.contains(transferId) else { return }
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .failed
            }
            emit(.chatUpdated(deviceId: deviceId))
        }
    }

    private func finalizeReceivedFile(
        incoming: inout IncomingTransferState,
        entry: OfferFileEntry,
        partURL: URL,
        stateURL: URL
    ) async throws {
        let merkleHex = try await disk.computeMerkleRoot(for: partURL, fileSize: entry.size)
        let savedURL = try await disk.verifyAndFinalize(
            partURL: partURL,
            stateURL: stateURL,
            relPath: entry.relPath,
            fileSize: entry.size,
            expectedMerkleRootHex: merkleHex,
            subfolderName: incoming.subfolderName
        )
        incoming.completedFileIndices.insert(entry.fileIndex)
        activeIncomingTransfers[incoming.transferId] = incoming

        if let ctrl = controlLinks[incoming.deviceId] {
            try? await ctrl.sendMessage(.verified(transferId: incoming.transferId, fileIndex: entry.fileIndex))
        }

        let isAllDone = incoming.completedFileIndices.count >= incoming.files.count
        await chatHistory.updateTransfer(deviceId: incoming.deviceId, transferId: incoming.transferId) {
            $0.savedFilePaths.append(savedURL.path)
            if isAllDone {
                $0.status = .completed
            }
        }
        emit(.chatUpdated(deviceId: incoming.deviceId))
    }

    private func cleanupOutgoingTransfer(transferId: String) {
        activeOutgoingTransfers.removeValue(forKey: transferId)
        outgoingResumeBitfields.removeValue(forKey: transferId)
        outgoingResumeSeq.removeValue(forKey: transferId)
        activeSendTasks.removeValue(forKey: transferId)?.cancel()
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
