import Foundation
import Network
import Security
import TeleportCore
import TeleportTrust

/// Bộ lắng nghe một cổng TCP + TLS 1.3 (mặc định `47474`, tự chọn cổng trống nếu gặp `EADDRINUSE`)
/// kiêm quảng bá dịch vụ Bonjour `_teleport._tcp.`.
public actor TeleportListener {
    public static let defaultPort: UInt16 = 47474

    private let secIdentity: SecIdentity
    private let trustStore: TrustStore
    private let queue = DispatchQueue(label: "io.github.tungkernel.teleport.listener")
    private var listener: NWListener?
    private var admission = AdmissionGate()
    public private(set) var boundPort: UInt16 = 0

    public init(secIdentity: SecIdentity, trustStore: TrustStore) {
        self.secIdentity = secIdentity
        self.trustStore = trustStore
    }

    public func start(
        preferredPort: UInt16 = defaultPort,
        bonjourDeviceId: String?,
        bonjourName: String?,
        stealth: Bool = false,
        onConnection: @escaping @Sendable (TeleportConnection) async -> Void
    ) async throws -> UInt16 {
        stop()

        let bonjourService: NWListener.Service?
        if let deviceId = bonjourDeviceId, let name = bonjourName {
            let txt = DiscoveryCore.buildTxt(deviceId: deviceId, name: name, os: "ios", stealth: stealth)
            var record = NWTXTRecord()
            for (k, v) in txt {
                record[k] = v
            }
            bonjourService = NWListener.Service(
                name: deviceId,
                type: DiscoveryCore.serviceType,
                domain: "local.",
                txtRecord: record
            )
        } else {
            bonjourService = nil
        }

        // Nếu cổng ưa thích bận bất đồng bộ (`EADDRINUSE`), tự động chuyển sang cổng trống do hệ điều hành chọn.
        let started: (NWListener, UInt16)
        if preferredPort > 0 {
            do {
                started = try await startListener(
                    port: preferredPort,
                    bonjourService: bonjourService,
                    onConnection: onConnection
                )
            } catch TeleportNetError.addressInUse {
                started = try await startListener(
                    port: nil,
                    bonjourService: bonjourService,
                    onConnection: onConnection
                )
            }
        } else {
            started = try await startListener(
                port: nil,
                bonjourService: bonjourService,
                onConnection: onConnection
            )
        }

        self.listener = started.0
        self.boundPort = started.1
        return started.1
    }

    public func stop() {
        listener?.cancel()
        listener = nil
        boundPort = 0
    }

    private func startListener(
        port: UInt16?,
        bonjourService: NWListener.Service?,
        onConnection: @escaping @Sendable (TeleportConnection) async -> Void
    ) async throws -> (NWListener, UInt16) {
        let params = TLSConfiguration.serverParameters(
            secIdentity: secIdentity,
            trustStore: trustStore
        )

        let nwListener: NWListener
        if let port, let nwPort = NWEndpoint.Port(rawValue: port) {
            nwListener = try NWListener(using: params, on: nwPort)
        } else {
            nwListener = try NWListener(using: params)
        }

        if let bonjourService {
            nwListener.service = bonjourService
        }

        nwListener.newConnectionHandler = { [weak self] nwConn in
            guard let self else {
                nwConn.cancel()
                return
            }
            Task {
                await self.handleIncoming(nwConn, onConnection: onConnection)
            }
        }

        let listenerQueue = self.queue
        let actualPort: UInt16 = try await withCheckedThrowingContinuation { cont in
            let once = OnceThrowingContinuation<UInt16>(cont)
            nwListener.stateUpdateHandler = { state in
                switch state {
                case .ready:
                    let resolvedPort = nwListener.port?.rawValue ?? 0
                    if once.resume(returning: resolvedPort) {
                        nwListener.stateUpdateHandler = { postState in
                            if case .failed = postState {
                                nwListener.cancel()
                            }
                        }
                    }
                case let .waiting(err):
                    if Self.isAddressInUse(err) {
                        nwListener.stateUpdateHandler = nil
                        nwListener.cancel()
                        _ = once.resume(throwing: TeleportNetError.addressInUse(port ?? 0))
                    }
                case let .failed(err):
                    nwListener.stateUpdateHandler = nil
                    nwListener.cancel()
                    if Self.isAddressInUse(err) {
                        _ = once.resume(throwing: TeleportNetError.addressInUse(port ?? 0))
                    } else {
                        _ = once.resume(throwing: TeleportNetError.connectionFailed(err.localizedDescription))
                    }
                case .cancelled:
                    nwListener.stateUpdateHandler = nil
                    _ = once.resume(throwing: TeleportNetError.eof)
                default:
                    break
                }
            }
            nwListener.start(queue: listenerQueue)
        }

        return (nwListener, actualPort)
    }

    private static func isAddressInUse(_ error: NWError) -> Bool {
        if case .posix(.EADDRINUSE) = error {
            return true
        }
        return false
    }

    private func handleIncoming(
        _ nwConn: NWConnection,
        onConnection: @escaping @Sendable (TeleportConnection) async -> Void
    ) async {
        let remoteIP = extractIP(from: nwConn.endpoint)
        guard admission.tryAcquireInFlight(ip: remoteIP) else {
            nwConn.cancel()
            return
        }

        let connQueue = DispatchQueue(label: "io.github.tungkernel.teleport.in.\(UUID().uuidString)")
        let ready = await waitForReady(nwConn, queue: connQueue, timeout: KeepalivePolicy.handshakeTimeoutSeconds)
        admission.releaseInFlight(ip: remoteIP)

        guard ready else {
            nwConn.cancel()
            return
        }

        // Trích chứng chỉ lá trực tiếp từ metadata TLS của chính kết nối `nwConn` này
        // và kiểm tra đồng bộ lại với `trustStore` ngay trước khi bàn giao (không có trạng thái chia sẻ).
        let cert: VerifiedPeerCertificate?
        switch TLSConfiguration.extractPeerCertificate(from: nwConn) {
        case .none:
            cert = nil
        case let .valid(verified):
            guard trustStore.isTrusted(fingerprint: verified.fingerprint) else {
                nwConn.cancel()
                return
            }
            cert = verified
        case .invalid:
            nwConn.cancel()
            return
        }

        let wrapped = TeleportConnection(
            connection: nwConn,
            queue: connQueue,
            peerCertificate: cert,
            remoteAddress: remoteIP
        )
        await onConnection(wrapped)
    }

    private func waitForReady(_ conn: NWConnection, queue: DispatchQueue, timeout: TimeInterval) async -> Bool {
        let box = CancellableContinuationBox<Bool>()
        do {
            return try await withTaskCancellationHandler {
                try await withCheckedThrowingContinuation { cont in
                    guard box.install(cont) else {
                        conn.cancel()
                        return
                    }
                    let timer = DispatchWorkItem {
                        if box.resume(returning: false) {
                            conn.stateUpdateHandler = nil
                            conn.cancel()
                        }
                    }
                    box.setTimer(timer)
                    queue.asyncAfter(deadline: .now() + max(0.1, timeout), execute: timer)

                    conn.stateUpdateHandler = { state in
                        switch state {
                        case .ready:
                            conn.stateUpdateHandler = nil
                            _ = box.resume(returning: true)
                        case .failed, .cancelled:
                            conn.stateUpdateHandler = nil
                            _ = box.resume(returning: false)
                        default:
                            break
                        }
                    }
                    conn.start(queue: queue)
                }
            } onCancel: {
                if box.cancelAndResume(throwing: CancellationError()) {
                    conn.stateUpdateHandler = nil
                    conn.cancel()
                }
            }
        } catch {
            return false
        }
    }

    private func extractIP(from endpoint: NWEndpoint) -> String {
        switch endpoint {
        case let .hostPort(host, _):
            let raw = "\(host)"
            return raw.split(separator: "%", maxSplits: 1).first.map(String.init) ?? raw
        default:
            return "unknown"
        }
    }
}
