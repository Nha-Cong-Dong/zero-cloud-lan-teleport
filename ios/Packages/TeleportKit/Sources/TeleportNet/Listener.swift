import Foundation
import Network
import Security
import TeleportCore
import TeleportTrust

/// Bộ lắng nghe một cổng TCP + TLS 1.3 (mặc định `47474`, tự chọn cổng trống nếu bận)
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

        let capture = PeerCertificateCapture()
        let params = TLSConfiguration.serverParameters(
            secIdentity: secIdentity,
            trustStore: trustStore,
            capture: capture
        )

        let nwListener: NWListener
        if preferredPort > 0, let nwPort = NWEndpoint.Port(rawValue: preferredPort),
           let l = try? NWListener(using: params, on: nwPort) {
            nwListener = l
        } else {
            nwListener = try NWListener(using: params)
        }

        if let deviceId = bonjourDeviceId, let name = bonjourName {
            let txt = DiscoveryCore.buildTxt(deviceId: deviceId, name: name, os: "ios", stealth: stealth)
            var record = NWTXTRecord()
            for (k, v) in txt {
                record[k] = v
            }
            nwListener.service = NWListener.Service(
                name: deviceId,
                type: DiscoveryCore.serviceType,
                domain: "local.",
                txtRecord: record
            )
        }

        nwListener.newConnectionHandler = { [weak self] nwConn in
            guard let self else {
                nwConn.cancel()
                return
            }
            Task {
                await self.handleIncoming(nwConn, capture: capture, onConnection: onConnection)
            }
        }

        let port: UInt16 = try await withCheckedThrowingContinuation { cont in
            var resumed = false
            nwListener.stateUpdateHandler = { state in
                guard !resumed else { return }
                switch state {
                case .ready:
                    resumed = true
                    nwListener.stateUpdateHandler = nil
                    cont.resume(returning: nwListener.port?.rawValue ?? 0)
                case let .failed(err):
                    resumed = true
                    nwListener.stateUpdateHandler = nil
                    cont.resume(throwing: TeleportNetError.connectionFailed(err.localizedDescription))
                case .cancelled:
                    resumed = true
                    nwListener.stateUpdateHandler = nil
                    cont.resume(throwing: TeleportNetError.eof)
                default:
                    break
                }
            }
            nwListener.start(queue: queue)
        }

        self.listener = nwListener
        self.boundPort = port
        return port
    }

    public func stop() {
        listener?.cancel()
        listener = nil
        boundPort = 0
    }

    private func handleIncoming(
        _ nwConn: NWConnection,
        capture: PeerCertificateCapture,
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

        // Kiểm tra lại chứng chỉ đồng bộ ngay sau bắt tay (tránh cửa sổ race sau unpair).
        let cert = capture.certificate
        if let cert, !trustStore.isTrusted(fingerprint: cert.fingerprint) {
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
        await withTaskGroup(of: Bool.self) { group in
            group.addTask {
                await withCheckedContinuation { cont in
                    var resumed = false
                    conn.stateUpdateHandler = { state in
                        guard !resumed else { return }
                        switch state {
                        case .ready:
                            resumed = true
                            conn.stateUpdateHandler = nil
                            cont.resume(returning: true)
                        case .failed, .cancelled:
                            resumed = true
                            conn.stateUpdateHandler = nil
                            cont.resume(returning: false)
                        default:
                            break
                        }
                    }
                    conn.start(queue: queue)
                }
            }
            group.addTask {
                try? await Task.sleep(nanoseconds: UInt64(timeout * 1_000_000_000))
                conn.cancel()
                return false
            }
            let result = await group.next() ?? false
            group.cancelAll()
            return result
        }
    }

    private func extractIP(from endpoint: NWEndpoint) -> String {
        switch endpoint {
        case let .hostPort(host, _):
            return "\(host)"
        default:
            return "unknown"
        }
    }
}
