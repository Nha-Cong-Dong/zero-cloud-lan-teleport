import Foundation
import Network
import TeleportCore
import TeleportTrust

public enum TeleportNetError: Error, Sendable {
    case connectionFailed(String)
    case timeout
    case eof
    case identityMismatch
    case rejected
    case invalidEndpoint
}

/// Kết nối TLS 1.3 bất đồng bộ bọc `NWConnection` cho khung JSON và khối dữ liệu nhị phân.
public actor TeleportConnection {
    private let connection: NWConnection
    private let queue: DispatchQueue
    public let peerCertificate: VerifiedPeerCertificate?
    public let remoteAddress: String
    private var isClosed: Bool = false

    public init(
        connection: NWConnection,
        queue: DispatchQueue,
        peerCertificate: VerifiedPeerCertificate?,
        remoteAddress: String
    ) {
        self.connection = connection
        self.queue = queue
        self.peerCertificate = peerCertificate
        self.remoteAddress = remoteAddress
    }

    public func sendMessage(_ message: TeleportMessage, maxSize: Int = Framing.maxMessageSize) async throws {
        let frame = try Framing.encodeFrame(message.toDictionary(), maxSize: maxSize)
        try await sendRaw(frame)
    }

    public func receiveMessage(
        maxSize: Int = Framing.maxMessageSize,
        timeout: TimeInterval = KeepalivePolicy.handshakeTimeoutSeconds
    ) async throws -> TeleportMessage {
        let header = try await receiveExact(Framing.headerSize, timeout: timeout)
        let length = try Framing.decodeHeader(header, maxSize: maxSize)
        let body = try await receiveExact(length, timeout: timeout)
        let dict = try Framing.decodeBody(body, maxSize: maxSize)
        return try TeleportMessage.fromDictionary(dict)
    }

    public func sendRaw(_ data: Data) async throws {
        guard !isClosed else { throw TeleportNetError.eof }
        try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Void, Error>) in
            connection.send(content: data, completion: .contentProcessed { error in
                if let error {
                    cont.resume(throwing: TeleportNetError.connectionFailed(error.localizedDescription))
                } else {
                    cont.resume()
                }
            })
        }
    }

    public func receiveExact(_ count: Int, timeout: TimeInterval = KeepalivePolicy.dataIdleTimeoutSeconds) async throws -> Data {
        guard !isClosed else { throw TeleportNetError.eof }
        if count == 0 { return Data() }

        return try await withThrowingTaskGroup(of: Data.self) { group in
            group.addTask {
                try await self.receiveExactInner(count)
            }
            group.addTask {
                try await Task.sleep(nanoseconds: UInt64(timeout * 1_000_000_000))
                throw TeleportNetError.timeout
            }
            guard let first = try await group.next() else {
                throw TeleportNetError.eof
            }
            group.cancelAll()
            return first
        }
    }

    private func receiveExactInner(_ count: Int) async throws -> Data {
        try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Data, Error>) in
            connection.receive(minimumIncompleteLength: count, maximumLength: count) { data, _, isComplete, error in
                if let error {
                    cont.resume(throwing: TeleportNetError.connectionFailed(error.localizedDescription))
                    return
                }
                guard let data, data.count == count else {
                    if isComplete {
                        cont.resume(throwing: TeleportNetError.eof)
                    } else {
                        cont.resume(throwing: TeleportNetError.eof)
                    }
                    return
                }
                cont.resume(returning: data)
            }
        }
    }

    public func close() {
        guard !isClosed else { return }
        isClosed = true
        connection.cancel()
    }

    // MARK: - Mở kết nối ra (Client)

    public static func openTrusted(
        host: String,
        port: UInt16,
        secIdentity: SecIdentity,
        expectedFingerprint: String,
        timeout: TimeInterval = KeepalivePolicy.handshakeTimeoutSeconds
    ) async throws -> TeleportConnection {
        guard let nwPort = NWEndpoint.Port(rawValue: port) else {
            throw TeleportNetError.invalidEndpoint
        }
        let capture = PeerCertificateCapture()
        let allowLoopback = host == "127.0.0.1" || host == "localhost"
        let params = TLSConfiguration.trustedClientParameters(
            secIdentity: secIdentity,
            expectedFingerprint: expectedFingerprint,
            capture: capture,
            allowLoopback: allowLoopback
        )
        return try await connect(host: host, port: nwPort, parameters: params, capture: capture, timeout: timeout)
    }

    public static func openPairing(
        host: String,
        port: UInt16,
        timeout: TimeInterval = KeepalivePolicy.handshakeTimeoutSeconds
    ) async throws -> TeleportConnection {
        guard let nwPort = NWEndpoint.Port(rawValue: port) else {
            throw TeleportNetError.invalidEndpoint
        }
        let capture = PeerCertificateCapture()
        let allowLoopback = host == "127.0.0.1" || host == "localhost"
        let params = TLSConfiguration.pairingClientParameters(capture: capture, allowLoopback: allowLoopback)
        return try await connect(host: host, port: nwPort, parameters: params, capture: capture, timeout: timeout)
    }

    private static func connect(
        host: String,
        port: NWEndpoint.Port,
        parameters: NWParameters,
        capture: PeerCertificateCapture,
        timeout: TimeInterval
    ) async throws -> TeleportConnection {
        let queue = DispatchQueue(label: "io.github.tungkernel.teleport.conn.\(UUID().uuidString)")
        let nwConn = NWConnection(host: NWEndpoint.Host(host), port: port, using: parameters)

        try await withThrowingTaskGroup(of: Void.self) { group in
            group.addTask {
                try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Void, Error>) in
                    var resumed = false
                    nwConn.stateUpdateHandler = { state in
                        guard !resumed else { return }
                        switch state {
                        case .ready:
                            resumed = true
                            nwConn.stateUpdateHandler = nil
                            cont.resume()
                        case let .failed(error):
                            resumed = true
                            nwConn.stateUpdateHandler = nil
                            if capture.mismatchDetected {
                                cont.resume(throwing: TeleportNetError.identityMismatch)
                            } else {
                                cont.resume(throwing: TeleportNetError.connectionFailed(error.localizedDescription))
                            }
                        case .cancelled:
                            resumed = true
                            nwConn.stateUpdateHandler = nil
                            cont.resume(throwing: TeleportNetError.eof)
                        default:
                            break
                        }
                    }
                    nwConn.start(queue: queue)
                }
            }
            group.addTask {
                try await Task.sleep(nanoseconds: UInt64(timeout * 1_000_000_000))
                nwConn.cancel()
                throw TeleportNetError.timeout
            }
            try await group.next()
            group.cancelAll()
        }

        return TeleportConnection(
            connection: nwConn,
            queue: queue,
            peerCertificate: capture.certificate,
            remoteAddress: host
        )
    }
}
