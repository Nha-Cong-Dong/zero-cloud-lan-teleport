import CryptoKit
import Foundation
import SwiftASN1
import TeleportCore
import X509

public enum IdentityError: Error, Equatable, Sendable {
    case invalidPEM
    case invalidCertificate(String)
    case invalidSignature
    case keyCertificateMismatch
    case corruptedIdentityStore(String)
}

public struct VerifiedPeerCertificate: Equatable, Sendable {
    public let deviceId: String
    public let fingerprint: String
    public let certificateDER: Data
    public let certificatePEM: String
    public let publicKeyUncompressed: Data

    public init(
        deviceId: String,
        fingerprint: String,
        certificateDER: Data,
        certificatePEM: String,
        publicKeyUncompressed: Data
    ) {
        self.deviceId = deviceId
        self.fingerprint = fingerprint
        self.certificateDER = certificateDER
        self.certificatePEM = certificatePEM
        self.publicKeyUncompressed = publicKeyUncompressed
    }
}

/// Danh tính thiết bị ZCL Teleport (ECDSA P-256 + chứng chỉ X.509 v3 tự ký năm 9999).
public struct DeviceIdentity: Sendable {
    public let deviceId: String
    public let privateKey: P256.Signing.PrivateKey
    public let certificateDER: Data
    public let certificatePEM: String
    public let fingerprint: String

    /// Khóa công khai ECDSA P-256 dạng không nén (`04 || x || y`, 65 byte) để xác thực chữ ký biên lai.
    public var publicKeyUncompressed: Data {
        privateKey.publicKey.x963Representation
    }

    public var shortPin: String {
        let prefix = fingerprint.prefix(16).uppercased()
        var groups: [String] = []
        var idx = prefix.startIndex
        while idx < prefix.endIndex {
            let next = prefix.index(idx, offsetBy: 2, limitedBy: prefix.endIndex) ?? prefix.endIndex
            groups.append(String(prefix[idx..<next]))
            idx = next
        }
        return groups.joined(separator: ":")
    }

    public init(
        deviceId: String,
        privateKey: P256.Signing.PrivateKey,
        certificateDER: Data,
        certificatePEM: String
    ) {
        self.deviceId = deviceId
        self.privateKey = privateKey
        self.certificateDER = certificateDER
        self.certificatePEM = certificatePEM
        self.fingerprint = TeleportCrypto.sha256Hex(certificateDER)
    }

    /// Sinh danh tính mới với `device_id` 32 hex ngẫu nhiên và chứng chỉ hiệu lực 2000-01-01 -> 9999-12-31.
    public static func generate(deviceId: String? = nil) throws -> DeviceIdentity {
        let id = deviceId ?? UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased()
        guard TeleportCrypto.isLowercaseHex(id, exactLength: 32) else {
            throw IdentityError.invalidCertificate("device_id không hợp lệ")
        }
        let privateKey = P256.Signing.PrivateKey()
        let certKey = Certificate.PrivateKey(privateKey)
        let subject = try DistinguishedName {
            CommonName("teleport-\(id)")
        }

        var serialBytes = [UInt8](repeating: 0, count: 16)
        for i in 0..<16 { serialBytes[i] = UInt8.random(in: 0...255) }
        serialBytes[0] &= 0x7F
        if serialBytes[0] == 0 { serialBytes[0] = 1 }

        let notBefore = Date(timeIntervalSince1970: 946_684_800) // 2000-01-01T00:00:00Z
        let notAfter = Date(timeIntervalSince1970: 253_402_300_799) // 9999-12-31T23:59:59Z

        let cert = try Certificate(
            version: .v3,
            serialNumber: Certificate.SerialNumber(bytes: serialBytes),
            publicKey: certKey.publicKey,
            notValidBefore: notBefore,
            notValidAfter: notAfter,
            issuer: subject,
            subject: subject,
            signatureAlgorithm: .ecdsaWithSHA256,
            extensions: Certificate.Extensions(),
            issuerPrivateKey: certKey
        )

        var serializer = DER.Serializer()
        try cert.serialize(into: &serializer)
        let der = Data(serializer.serializedBytes)
        let pem = try cert.serializeAsPEM().pemString + "\n"
        return DeviceIdentity(deviceId: id, privateKey: privateKey, certificateDER: der, certificatePEM: pem)
    }

    /// Ký payload bằng khóa danh tính, trả về chữ ký 64 byte IEEE P1363 (`r || s`).
    public func signP1363(_ payload: Data) throws -> Data {
        let sig = try privateKey.signature(for: payload)
        return sig.rawRepresentation
    }
}

/// Kiểm tra chặt chứng chỉ X.509 v3 của peer theo protocol.md mục 1 & 5.
public enum PeerCertificateVerifier {
    public static let maxPEMLength = 8192
    private static let netscapeCertTypeOID: ASN1ObjectIdentifier = [2, 16, 840, 1, 113730, 1, 1]

    public static func verify(pem: String) throws -> VerifiedPeerCertificate {
        guard pem.utf8.count <= maxPEMLength,
              pem.utf8.allSatisfy({ $0 < 128 }) else {
            throw IdentityError.invalidPEM
        }
        let beginMarker = "-----BEGIN CERTIFICATE-----"
        let endMarker = "-----END CERTIFICATE-----"
        guard pem.components(separatedBy: beginMarker).count == 2,
              pem.components(separatedBy: endMarker).count == 2 else {
            throw IdentityError.invalidPEM
        }
        let cert: Certificate
        do {
            cert = try Certificate(pemEncoded: pem)
        } catch {
            throw IdentityError.invalidCertificate("Không phân tích được PEM: \(error)")
        }
        var serializer = DER.Serializer()
        do {
            try cert.serialize(into: &serializer)
        } catch {
            throw IdentityError.invalidCertificate("Không chuyển được sang DER")
        }
        return try verifyParsed(cert, der: Data(serializer.serializedBytes), pem: pem)
    }

    public static func verify(der: Data) throws -> VerifiedPeerCertificate {
        guard der.count <= maxPEMLength else {
            throw IdentityError.invalidCertificate("Chứng chỉ DER quá lớn")
        }
        let cert: Certificate
        do {
            cert = try Certificate(derEncoded: Array(der))
        } catch {
            throw IdentityError.invalidCertificate("Không phân tích được DER: \(error)")
        }
        let pem: String
        do {
            pem = try cert.serializeAsPEM().pemString + "\n"
        } catch {
            throw IdentityError.invalidCertificate("Không chuyển được sang PEM")
        }
        return try verifyParsed(cert, der: der, pem: pem)
    }

    /// Xác thực chữ ký 64 byte IEEE P1363 bằng khóa công khai P-256.
    public static func verifyP1363Signature(
        payload: Data,
        signature: Data,
        publicKeyUncompressed: Data
    ) -> Bool {
        guard signature.count == PairingCode.proofSignatureSize else { return false }
        guard let pubKey = try? P256.Signing.PublicKey(x963Representation: publicKeyUncompressed),
              let ecdsaSig = try? P256.Signing.ECDSASignature(rawRepresentation: signature) else {
            return false
        }
        return pubKey.isValidSignature(ecdsaSig, for: payload)
    }

    private static func verifyParsed(
        _ cert: Certificate,
        der: Data,
        pem: String
    ) throws -> VerifiedPeerCertificate {
        guard cert.version == .v3 else {
            throw IdentityError.invalidCertificate("Chứng chỉ phải là X.509 v3")
        }
        guard cert.issuer == cert.subject else {
            throw IdentityError.invalidCertificate("Chứng chỉ phải tự ký (issuer == subject)")
        }
        guard cert.signatureAlgorithm == .ecdsaWithSHA256 else {
            throw IdentityError.invalidCertificate("Thuật toán chữ ký phải là ECDSA-SHA256")
        }
        // Kiểm tra đúng 1 CN dạng `teleport-<32 hex thường>`.
        let commonNames = cert.subject.flatMap { rdn in
            rdn.compactMap { attr -> String? in
                guard attr.type == .RDNAttributeType.commonName else { return nil }
                return String(attr.value)
            }
        }
        guard commonNames.count == 1,
              let cn = commonNames.first,
              cn.hasPrefix("teleport-") else {
            throw IdentityError.invalidCertificate("CN không hợp lệ")
        }
        let deviceId = String(cn.dropFirst("teleport-".count))
        guard TeleportCrypto.isLowercaseHex(deviceId, exactLength: 32) else {
            throw IdentityError.invalidCertificate("device_id trong CN không hợp lệ")
        }

        // Từ chối mọi dấu hiệu CA: BasicConstraints CA=true, KeyUsage keyCertSign/cRLSign, Netscape Cert Type.
        if let basicConstraints = try? cert.extensions.basicConstraints {
            if case .isCertificateAuthority = basicConstraints {
                throw IdentityError.invalidCertificate("Từ chối chứng chỉ CA")
            }
        }
        if let keyUsage = try? cert.extensions.keyUsage {
            if keyUsage.keyCertSign || keyUsage.cRLSign {
                throw IdentityError.invalidCertificate("Từ chối KeyUsage keyCertSign/cRLSign")
            }
        }
        if cert.extensions[oid: netscapeCertTypeOID] != nil {
            throw IdentityError.invalidCertificate("Từ chối Netscape Cert Type extension")
        }

        // Kiểm tra khóa ECDSA P-256 và xác thực chữ ký tự ký.
        guard let p256PublicKey = P256.Signing.PublicKey(cert.publicKey) else {
            throw IdentityError.invalidCertificate("Khóa công khai không phải ECDSA P-256")
        }
        guard cert.publicKey.isValidSignature(cert.signature, for: cert) else {
            throw IdentityError.invalidCertificate("Chữ ký tự ký của chứng chỉ không hợp lệ")
        }

        return VerifiedPeerCertificate(
            deviceId: deviceId,
            fingerprint: TeleportCrypto.sha256Hex(der),
            certificateDER: der,
            certificatePEM: pem,
            publicKeyUncompressed: p256PublicKey.x963Representation
        )
    }
}
