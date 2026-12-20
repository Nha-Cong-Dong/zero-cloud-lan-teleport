import Foundation
import Network
import Security
import TeleportCore
import TeleportTrust

/// Hộp đồng bộ luồng để lưu chứng chỉ peer trích được từ `sec_protocol_options_set_verify_block`.
public final class PeerCertificateCapture: @unchecked Sendable {
    private let lock = NSLock()
    private var _certificate: VerifiedPeerCertificate?
    private var _mismatchDetected: Bool = false

    public init() {}

    public var certificate: VerifiedPeerCertificate? {
        lock.lock()
        defer { lock.unlock() }
        return _certificate
    }

    public var mismatchDetected: Bool {
        lock.lock()
        defer { lock.unlock() }
        return _mismatchDetected
    }

    public func set(_ cert: VerifiedPeerCertificate) {
        lock.lock()
        defer { lock.unlock() }
        _certificate = cert
    }

    public func markMismatch() {
        lock.lock()
        defer { lock.unlock() }
        _mismatchDetected = true
    }
}

/// Cấu hình `NWParameters` TLS 1.3 + mTLS cho 3 loại kết nối của ZCL Teleport.
public enum TLSConfiguration {
    private static let verifyQueue = DispatchQueue(
        label: "io.github.tungkernel.teleport.tls-verify",
        qos: .userInitiated
    )

    /// Tham số TLS 1.3 cho Server (`CERT_OPTIONAL`, không session tickets, bỏ kiểm ngày hiệu lực).
    public static func serverParameters(
        secIdentity: SecIdentity,
        trustStore: TrustStore,
        capture: PeerCertificateCapture
    ) -> NWParameters {
        let tlsOptions = NWProtocolTLS.Options()
        let secOpts = tlsOptions.securityProtocolOptions

        sec_protocol_options_set_min_tls_protocol_version(secOpts, .TLSv13)
        sec_protocol_options_set_max_tls_protocol_version(secOpts, .TLSv13)
        sec_protocol_options_set_tls_tickets_enabled(secOpts, false)
        sec_protocol_options_set_peer_authentication_required(secOpts, false)
        sec_protocol_options_set_peer_authentication_optional(secOpts, true)

        if let secId = sec_identity_create(secIdentity) {
            sec_protocol_options_set_local_identity(secOpts, secId)
        }

        sec_protocol_options_set_verify_block(secOpts, { _, secTrust, complete in
            let trust = sec_trust_copy_ref(secTrust).takeRetainedValue()
            guard let leafDER = extractLeafCertificateDER(from: trust) else {
                // Client không gửi chứng chỉ -> kết nối ẩn danh (chỉ được phép cho ghép đôi).
                complete(true)
                return
            }
            guard let verified = try? PeerCertificateVerifier.verify(der: leafDER),
                  trustStore.isTrusted(fingerprint: verified.fingerprint) else {
                complete(false)
                return
            }
            capture.set(verified)
            complete(true)
        }, verifyQueue)

        let tcpOptions = NWProtocolTCP.Options()
        tcpOptions.noDelay = true
        let params = NWParameters(tls: tlsOptions, tcp: tcpOptions)
        params.allowLocalEndpointReuse = true
        return params
    }

    /// Tham số TLS 1.3 cho Client kết nối điều khiển & dữ liệu: ghim duy nhất fingerprint đã lưu.
    public static func trustedClientParameters(
        secIdentity: SecIdentity,
        expectedFingerprint: String,
        capture: PeerCertificateCapture,
        allowLoopback: Bool = false
    ) -> NWParameters {
        let tlsOptions = NWProtocolTLS.Options()
        let secOpts = tlsOptions.securityProtocolOptions

        sec_protocol_options_set_min_tls_protocol_version(secOpts, .TLSv13)
        sec_protocol_options_set_max_tls_protocol_version(secOpts, .TLSv13)
        sec_protocol_options_set_tls_tickets_enabled(secOpts, false)

        if let secId = sec_identity_create(secIdentity) {
            sec_protocol_options_set_local_identity(secOpts, secId)
        }

        sec_protocol_options_set_verify_block(secOpts, { _, secTrust, complete in
            let trust = sec_trust_copy_ref(secTrust).takeRetainedValue()
            guard let leafDER = extractLeafCertificateDER(from: trust),
                  let verified = try? PeerCertificateVerifier.verify(der: leafDER) else {
                capture.markMismatch()
                complete(false)
                return
            }
            guard TeleportCrypto.constantTimeEqual(verified.fingerprint, expectedFingerprint) else {
                capture.markMismatch()
                complete(false)
                return
            }
            capture.set(verified)
            complete(true)
        }, verifyQueue)

        let tcpOptions = NWProtocolTCP.Options()
        tcpOptions.noDelay = true
        let params = NWParameters(tls: tlsOptions, tcp: tcpOptions)
        if !allowLoopback {
            params.prohibitedInterfaceTypes = [.cellular]
        }
        return params
    }

    /// Tham số TLS 1.3 cho Client ghép đôi: ẩn danh, trích chứng chỉ server để xác thực bằng mã 6 số.
    public static func pairingClientParameters(
        capture: PeerCertificateCapture,
        allowLoopback: Bool = false
    ) -> NWParameters {
        let tlsOptions = NWProtocolTLS.Options()
        let secOpts = tlsOptions.securityProtocolOptions

        sec_protocol_options_set_min_tls_protocol_version(secOpts, .TLSv13)
        sec_protocol_options_set_max_tls_protocol_version(secOpts, .TLSv13)
        sec_protocol_options_set_tls_tickets_enabled(secOpts, false)

        sec_protocol_options_set_verify_block(secOpts, { _, secTrust, complete in
            let trust = sec_trust_copy_ref(secTrust).takeRetainedValue()
            guard let leafDER = extractLeafCertificateDER(from: trust),
                  let verified = try? PeerCertificateVerifier.verify(der: leafDER) else {
                complete(false)
                return
            }
            capture.set(verified)
            complete(true)
        }, verifyQueue)

        let tcpOptions = NWProtocolTCP.Options()
        tcpOptions.noDelay = true
        let params = NWParameters(tls: tlsOptions, tcp: tcpOptions)
        if !allowLoopback {
            params.prohibitedInterfaceTypes = [.cellular]
        }
        return params
    }

    private static func extractLeafCertificateDER(from trust: SecTrust) -> Data? {
        guard let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate],
              let leaf = chain.first else {
            return nil
        }
        return SecCertificateCopyData(leaf) as Data
    }
}
