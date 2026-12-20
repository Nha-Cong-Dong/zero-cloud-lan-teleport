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

/// Nút mạng trung tâm của ZCL Teleport iOS: điều phối Listener, Bonjour, kết nối điều khiển,
/// ghép đôi 6 số, nhắn tin `chat_text` và truyền/nhận tệp theo từng khối 1 MiB.
public actor TeleportNode {
    public static let appVersion = "1.0.0"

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
    private var discoveredById: [String: DiscoveredServiceRecord] = [:]
    private var pendingOutgoingFiles: [String: [URL]] = [:]
    private var pendingIncomingOffers: [String: (deviceId: String, files: [OfferFileEntry], totalBytes: Int64)] = [:]
    private var waitingForPairMode: Bool = false
    private var activeTransferCount: Int = 0

    private var eventContinuations: [UUID: AsyncStream<NodeEvent>.Continuation] = [:]
    public private(set) var boundPort: UInt16 = 0

    public init(configDirectory: URL, cachesDirectory: URL, documentsDirectory: URL, defaultDeviceName: String = "iPhone") throws {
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
        for conn in controlLinks.values {
            await conn.close()
        }
        controlLinks.removeAll()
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

    // MARK: - Nhắn tin & Gửi tệp

    public func sendChatText(to deviceId: String, text: String) async throws {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        let msgId = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        let item = ChatItem(id: msgId, deviceId: deviceId, isOutgoing: true, text: trimmed)
        await chatHistory.append(item)
        emit(.chatUpdated(deviceId: deviceId))

        if let conn = controlLinks[deviceId] {
            try await conn.sendMessage(.chatText(msgId: msgId, text: trimmed))
        }
    }

    public func sendFiles(to deviceId: String, urls: [URL]) async throws {
        guard !urls.isEmpty, let conn = controlLinks[deviceId] else { return }
        let transferId = UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        var entries: [OfferFileEntry] = []
        var totalBytes: Int64 = 0

        for (index, url) in urls.enumerated() {
            let attrs = try FileManager.default.attributesOfItem(atPath: url.path)
            let size = (attrs[.size] as? NSNumber)?.int64Value ?? 0
            let cleanName = Filenames.sanitizeComponent(url.lastPathComponent)
            entries.append(OfferFileEntry(fileIndex: index, relPath: cleanName, size: size))
            totalBytes += size
        }

        pendingOutgoingFiles[transferId] = urls
        let chatItem = ChatItem(
            deviceId: deviceId,
            isOutgoing: true,
            transferId: transferId,
            fileNames: entries.map(\.relPath),
            totalBytes: totalBytes,
            status: .pendingOffer
        )
        await chatHistory.append(chatItem)
        emit(.chatUpdated(deviceId: deviceId))

        try await conn.sendMessage(.offer(transferId: transferId, files: entries, totalBytes: totalBytes))
    }

    public func respondToOffer(transferId: String, accept: Bool) async {
        guard let pending = pendingIncomingOffers.removeValue(forKey: transferId),
              let conn = controlLinks[pending.deviceId] else {
            return
        }
        if accept {
            await chatHistory.updateTransfer(deviceId: pending.deviceId, transferId: transferId) {
                $0.status = .transferring
            }
            emit(.chatUpdated(deviceId: pending.deviceId))
            try? await conn.sendMessage(.accept(transferId: transferId))
        } else {
            await chatHistory.updateTransfer(deviceId: pending.deviceId, transferId: transferId) {
                $0.status = .rejected
            }
            emit(.chatUpdated(deviceId: pending.deviceId))
            try? await conn.sendMessage(.reject(transferId: transferId, reason: "rejected"))
        }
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
            guard case let .hello(proto, peerId, _, _, _, _) = serverHello,
                  proto == DiscoveryCore.protocolVersion,
                  peerId == peer.deviceId else {
                await conn.close()
                return
            }
            let settings = settingsStore.load()
            try await conn.sendMessage(
                .hello(
                    protocolVersion: DiscoveryCore.protocolVersion,
                    deviceId: identity.deviceId,
                    name: settings.deviceName,
                    appVersion: Self.appVersion,
                    os: "ios",
                    capabilities: []
                ),
                maxSize: Framing.maxPairingMessageSize
            )
            try await conn.sendMessage(.controlOpen, maxSize: Framing.maxPairingMessageSize)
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
                    capabilities: []
                ),
                maxSize: Framing.maxPairingMessageSize
            )

            let peerHello = try await conn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
            guard case let .hello(proto, peerId, _, _, peerOS, _) = peerHello,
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
                registerControlLink(deviceId: cert.deviceId, connection: conn, isOutbound: false)

            case let .dataOpen(transferId, fileIndex, _):
                guard let cert = peerCert, trustStore.isTrusted(fingerprint: cert.fingerprint) else {
                    await conn.close()
                    return
                }
                await handleIncomingDataConnection(conn, deviceId: cert.deviceId, transferId: transferId, fileIndex: fileIndex)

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
            await runControlLoop(deviceId: deviceId, connection: connection)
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
            pendingIncomingOffers[transferId] = (deviceId, files, totalBytes)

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
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .transferring
            }
            emit(.chatUpdated(deviceId: deviceId))
            await startSendingFiles(transferId: transferId, to: deviceId, controlConn: connection)

        case let .reject(transferId, _):
            pendingOutgoingFiles.removeValue(forKey: transferId)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .rejected
            }
            emit(.chatUpdated(deviceId: deviceId))

        case let .cancel(transferId, _):
            pendingOutgoingFiles.removeValue(forKey: transferId)
            pendingIncomingOffers.removeValue(forKey: transferId)
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .cancelled
            }
            emit(.chatUpdated(deviceId: deviceId))

        default:
            break
        }
    }

    private func startSendingFiles(transferId: String, to deviceId: String, controlConn: TeleportConnection) async {
        guard let urls = pendingOutgoingFiles.removeValue(forKey: transferId),
              let peer = trustStore.device(forId: deviceId),
              let discovered = discoveredById[deviceId],
              let host = discovered.addresses.first,
              let secId = try? identityStore.makeSecIdentity(for: identity) else {
            return
        }

        beginTransferActivity()
        defer { endTransferActivity() }

        var sentTotal: Int64 = 0
        let startedAt = Date()

        do {
            for (fileIndex, url) in urls.enumerated() {
                let accessed = url.startAccessingSecurityScopedResource()
                defer { if accessed { url.stopAccessingSecurityScopedResource() } }

                let attrs = try FileManager.default.attributesOfItem(atPath: url.path)
                let fileSize = (attrs[.size] as? NSNumber)?.int64Value ?? 0
                let blockCount = try Blocks.blockCount(fileSize: fileSize)

                let dataConn = try await TeleportConnection.openTrusted(
                    host: host,
                    port: discovered.port,
                    secIdentity: secId,
                    expectedFingerprint: peer.fingerprint
                )
                defer { Task { await dataConn.close() } }

                _ = try await dataConn.receiveMessage(maxSize: Framing.maxPairingMessageSize)
                let settings = settingsStore.load()
                try await dataConn.sendMessage(
                    .hello(
                        protocolVersion: DiscoveryCore.protocolVersion,
                        deviceId: identity.deviceId,
                        name: settings.deviceName,
                        appVersion: Self.appVersion,
                        os: "ios",
                        capabilities: []
                    ),
                    maxSize: Framing.maxPairingMessageSize
                )
                try await dataConn.sendMessage(
                    .dataOpen(transferId: transferId, fileIndex: fileIndex, role: "sender"),
                    maxSize: Framing.maxPairingMessageSize
                )

                var merkle = MerkleStream()
                for idx in 0..<blockCount {
                    let (chunk, hash) = try await disk.readBlock(from: url, blockIndex: idx, fileSize: fileSize)
                    try merkle.feed(hash)
                    let header = BlockHeader(index: UInt32(idx), length: UInt32(chunk.count), sha256: hash)
                    let headerBytes = try Blocks.encodeHeader(header)
                    var frame = Data(capacity: headerBytes.count + chunk.count)
                    frame.append(headerBytes)
                    frame.append(chunk)
                    try await dataConn.sendRaw(frame)

                    sentTotal += Int64(chunk.count)
                    let elapsed = max(0.1, Date().timeIntervalSince(startedAt))
                    let speed = Double(sentTotal) / elapsed
                    await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                        $0.transferredBytes = sentTotal
                        $0.speedBytesPerSec = speed
                    }
                    emit(.chatUpdated(deviceId: deviceId))
                }

                try await controlConn.sendMessage(
                    .complete(transferId: transferId, fileIndex: fileIndex, merkleRoot: merkle.rootHex())
                )
            }

            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .completed
            }
            emit(.chatUpdated(deviceId: deviceId))
        } catch {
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
        defer {
            endTransferActivity()
            Task { await conn.close() }
        }
        guard let offer = pendingIncomingOffers[transferId],
              let entry = offer.files.first(where: { $0.fileIndex == fileIndex }) else {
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
            var receivedBytes: Int64 = Int64(bitfield.completedCount) * Int64(Blocks.blockSize)

            while !bitfield.isComplete {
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

            let merkleHex = try await disk.computeMerkleRoot(for: partURL, fileSize: entry.size)
            let savedURL = try await disk.verifyAndFinalize(
                partURL: partURL,
                stateURL: stateURL,
                relPath: entry.relPath,
                fileSize: entry.size,
                expectedMerkleRootHex: merkleHex
            )

            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.savedFilePaths.append(savedURL.path)
                if $0.savedFilePaths.count >= offer.files.count {
                    $0.status = .completed
                }
            }
            emit(.chatUpdated(deviceId: deviceId))
        } catch {
            await chatHistory.updateTransfer(deviceId: deviceId, transferId: transferId) {
                $0.status = .failed
            }
            emit(.chatUpdated(deviceId: deviceId))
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
