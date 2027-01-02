import Foundation
import Network
import Security
import TeleportCore
import TeleportTrust

public enum TeleportNetError: Error, Sendable {
    case connectionFailed(String)
    case addressInUse(UInt16)
    case timeout
    case eof
    case identityMismatch
    case rejected
    case invalidEndpoint
}

/// Kết nối TLS 1.3 bất đồng bộ bọc `NWConnection` cho khung JSON và khối dữ liệu nhị phân.
/// Mọi thao tác đọc được tuần tự hóa trong actor để tránh chồng byte do actor reentrancy,
/// đồng thời hỗ trợ gom đủ `count` byte và hủy `NWConnection` sạch khi hết giờ hoặc bị cancel.
public actor TeleportConnection {
    private let connection: NWConnection
    private let queue: DispatchQueue
    public let peerCertificate: VerifiedPeerCertificate?
    public let remoteAddress: String

    private var isClosed: Bool = false
    private var isReading: Bool = false
    private var readWaiters: [CheckedContinuation<Void, Error>] = []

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
        try await acquireReadLock()
        defer { releaseReadLock() }

        let deadline = Date().addingTimeInterval(timeout)
        let header = try await receiveExactLocked(Framing.headerSize, deadline: deadline)
        let length = try Framing.decodeHeader(header, maxSize: maxSize)
        let body = try await receiveExactLocked(length, deadline: deadline)
        let dict = try Framing.decodeBody(body, maxSize: maxSize)
        return try TeleportMessage.fromDictionary(dict)
    }

    public func sendRaw(_ data: Data, timeout: TimeInterval = KeepalivePolicy.dataIdleTimeoutSeconds) async throws {
        guard !isClosed else { throw TeleportNetError.eof }
        let box = CancellableContinuationBox<Void>()
        let nwConn = self.connection
        let q = self.queue

        do {
            try await withTaskCancellationHandler {
                try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Void, Error>) in
                    guard box.install(cont) else {
                        nwConn.cancel()
                        return
                    }
                    let timer = DispatchWorkItem {
                        if box.resume(throwing: TeleportNetError.timeout) {
                            nwConn.cancel()
                        }
                    }
                    box.setTimer(timer)
                    q.asyncAfter(deadline: .now() + max(0.1, timeout), execute: timer)

                    nwConn.send(content: data, completion: .contentProcessed { error in
                        if let error {
                            _ = box.resume(throwing: TeleportNetError.connectionFailed(error.localizedDescription))
                        } else {
                            _ = box.resume(returning: ())
                        }
                    })
                }
            } onCancel: {
                if box.cancelAndResume(throwing: CancellationError()) {
                    nwConn.cancel()
                }
            }
        } catch {
            if error is CancellationError || (error as? TeleportNetError) != nil {
                markClosedInternal()
            }
            throw error
        }
    }

    public func receiveExact(_ count: Int, timeout: TimeInterval = KeepalivePolicy.dataIdleTimeoutSeconds) async throws -> Data {
        try await acquireReadLock()
        defer { releaseReadLock() }
        let deadline = Date().addingTimeInterval(timeout)
        return try await receiveExactLocked(count, deadline: deadline)
    }

    public func close() {
        markClosedInternal()
        connection.cancel()
    }

    // MARK: - Tuần tự hóa thao tác đọc & vòng gom byte

    private func acquireReadLock() async throws {
        while isReading {
            if isClosed { throw TeleportNetError.eof }
            try Task.checkCancellation()
            try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Void, Error>) in
                if self.isClosed {
                    cont.resume(throwing: TeleportNetError.eof)
                } else {
                    self.readWaiters.append(cont)
                }
            }
        }
        if isClosed { throw TeleportNetError.eof }
        try Task.checkCancellation()
        isReading = true
    }

    private func releaseReadLock() {
        isReading = false
        if !readWaiters.isEmpty {
            let next = readWaiters.removeFirst()
            if isClosed {
                next.resume(throwing: TeleportNetError.eof)
            } else {
                next.resume()
            }
        }
    }

    private func markClosedInternal() {
        isClosed = true
        let waiters = readWaiters
        readWaiters.removeAll()
        for waiter in waiters {
            waiter.resume(throwing: TeleportNetError.eof)
        }
    }

    private func receiveExactLocked(_ count: Int, deadline: Date) async throws -> Data {
        guard !isClosed else { throw TeleportNetError.eof }
        if count == 0 { return Data() }

        var collected = Data()
        collected.reserveCapacity(count)

        while collected.count < count {
            try Task.checkCancellation()
            let remainingTime = deadline.timeIntervalSinceNow
            guard remainingTime > 0 else {
                close()
                throw TeleportNetError.timeout
            }
            let remainingBytes = count - collected.count
            let (chunk, isComplete) = try await receiveChunk(maxLength: remainingBytes, timeout: remainingTime)
            if !chunk.isEmpty {
                collected.append(chunk)
            }
            if collected.count < count {
                if isComplete {
                    // Kênh đã kết thúc (FIN/EOF) nhưng vẫn chưa đủ `count` byte yêu cầu.
                    throw TeleportNetError.eof
                }
                if chunk.isEmpty {
                    // Không nhận thêm byte dù chưa có lỗi; thoát tránh vòng lặp vô hạn.
                    throw TeleportNetError.eof
                }
            }
        }
        return collected
    }

    private func receiveChunk(maxLength: Int, timeout: TimeInterval) async throws -> (data: Data, isComplete: Bool) {
        guard !isClosed else { throw TeleportNetError.eof }
        let box = CancellableContinuationBox<(Data, Bool)>()
        let nwConn = self.connection
        let q = self.queue

        do {
            return try await withTaskCancellationHandler {
                try await withCheckedThrowingContinuation { (cont: CheckedContinuation<(Data, Bool), Error>) in
                    guard box.install(cont) else {
                        nwConn.cancel()
                        return
                    }
                    let timer = DispatchWorkItem {
                        if box.resume(throwing: TeleportNetError.timeout) {
                            nwConn.cancel()
                        }
                    }
                    box.setTimer(timer)
                    q.asyncAfter(deadline: .now() + max(0.005, timeout), execute: timer)

                    nwConn.receive(minimumIncompleteLength: 1, maximumLength: maxLength) { data, _, isComplete, error in
                        if let error {
                            _ = box.resume(throwing: TeleportNetError.connectionFailed(error.localizedDescription))
                            return
                        }
                        let chunk = data ?? Data()
                        if isComplete && chunk.isEmpty {
                            _ = box.resume(throwing: TeleportNetError.eof)
                            return
                        }
                        _ = box.resume(returning: (chunk, isComplete))
                    }
                }
            } onCancel: {
                if box.cancelAndResume(throwing: CancellationError()) {
                    nwConn.cancel()
                }
            }
        } catch {
            if error is CancellationError {
                markClosedInternal()
            } else if case TeleportNetError.timeout = error {
                markClosedInternal()
            }
            throw error
        }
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
        let box = CancellableContinuationBox<Void>()

        try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Void, Error>) in
                guard box.install(cont) else {
                    nwConn.cancel()
                    return
                }
                let timer = DispatchWorkItem {
                    if box.resume(throwing: TeleportNetError.timeout) {
                        nwConn.stateUpdateHandler = nil
                        nwConn.cancel()
                    }
                }
                box.setTimer(timer)
                queue.asyncAfter(deadline: .now() + max(0.1, timeout), execute: timer)

                nwConn.stateUpdateHandler = { state in
                    switch state {
                    case .ready:
                        nwConn.stateUpdateHandler = nil
                        _ = box.resume(returning: ())
                    case let .failed(error):
                        nwConn.stateUpdateHandler = nil
                        if capture.mismatchDetected {
                            _ = box.resume(throwing: TeleportNetError.identityMismatch)
                        } else {
                            _ = box.resume(throwing: TeleportNetError.connectionFailed(error.localizedDescription))
                        }
                    case .cancelled:
                        nwConn.stateUpdateHandler = nil
                        _ = box.resume(throwing: TeleportNetError.eof)
                    default:
                        break
                    }
                }
                nwConn.start(queue: queue)
            }
        } onCancel: {
            if box.cancelAndResume(throwing: CancellationError()) {
                nwConn.stateUpdateHandler = nil
                nwConn.cancel()
            }
        }

        // Lấy chứng chỉ từ metadata của chính kết nối (hoặc từ capture riêng của kết nối này).
        let peerCert: VerifiedPeerCertificate?
        if case let .valid(metaCert) = TLSConfiguration.extractPeerCertificate(from: nwConn) {
            peerCert = metaCert
        } else {
            peerCert = capture.certificate
        }

        return TeleportConnection(
            connection: nwConn,
            queue: queue,
            peerCertificate: peerCert,
            remoteAddress: host
        )
    }
}
