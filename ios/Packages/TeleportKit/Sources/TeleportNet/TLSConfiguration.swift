import Foundation
import Network
import Security
import TeleportCore
import TeleportTrust

/// Kết quả trích chứng chỉ lá trực tiếp từ metadata TLS của từng `NWConnection`.
public enum ExtractedPeerCertificate: Equatable, Sendable {
    /// Kết nối ẩn danh (peer không gửi chứng chỉ).
    case none
    /// Peer gửi chứng chỉ X.509 v3 hợp lệ của ZCL Teleport.
    case valid(VerifiedPeerCertificate)
    /// Peer gửi chứng chỉ nhưng hỏng hoặc không đạt chuẩn X.509 của ZCL Teleport.
    case invalid
}

/// Hộp đồng bộ luồng chỉ dùng riêng cho MỘT kết nối đi ra (client) để theo dõi lỗi lệch danh tính.
/// Tuyệt đối không dùng chung giữa nhiều kết nối trên `NWListener`.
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

    /// Trích chứng chỉ lá DER trực tiếp từ `NWProtocolTLS.Metadata` của chính từng `NWConnection`
    /// sau khi bắt tay TLS hoàn tất (an toàn tuyệt đối khi nhiều kết nối đến đồng thời).
    public static func extractPeerCertificate(from connection: NWConnection) -> ExtractedPeerCertificate {
        guard let metadata = connection.metadata(definition: NWProtocolTLS.definition) as? NWProtocolTLS.Metadata else {
            return .none
        }
        let secMeta = metadata.securityProtocolMetadata
        let leafDERBox = LockedBox<Data?>(nil)
        _ = sec_protocol_metadata_access_peer_certificate_chain(secMeta) { secCert in
            leafDERBox.withLock { current in
                guard current == nil else { return }
                let certRef = sec_certificate_copy_ref(secCert).takeRetainedValue()
                current = SecCertificateCopyData(certRef) as Data
            }
        }
        guard let leafDER = leafDERBox.get() else {
            return .none
        }
        guard let verified = try? PeerCertificateVerifier.verify(der: leafDER) else {
            return .invalid
        }
        return .valid(verified)
    }

    /// Tham số TLS 1.3 cho Server (`CERT_OPTIONAL`, không session tickets, bỏ kiểm ngày hiệu lực).
    /// Không dùng chung trạng thái bắt chứng chỉ nào giữa các kết nối; chứng chỉ từng peer được đọc
    /// trực tiếp từ `NWProtocolTLS.Metadata` của chính `NWConnection` đó sau bắt tay.
    public static func serverParameters(
        secIdentity: SecIdentity,
        trustStore: TrustStore
    ) -> NWParameters {
        let tlsOptions = NWProtocolTLS.Options()
        let secOpts = tlsOptions.securityProtocolOptions

        sec_protocol_options_set_min_tls_protocol_version(secOpts, .TLSv13)
        sec_protocol_options_set_max_tls_protocol_version(secOpts, .TLSv13)
        sec_protocol_options_set_tls_tickets_enabled(secOpts, false)
        sec_protocol_options_set_peer_authentication_required(secOpts, false)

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
