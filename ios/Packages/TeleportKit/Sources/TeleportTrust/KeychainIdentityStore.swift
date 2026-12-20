import CryptoKit
import Foundation
import Security
import TeleportCore

/// Lưu trữ danh tính thiết bị (khóa riêng P-256 trong Keychain + chứng chỉ PEM cục bộ)
/// và dựng `SecIdentity` cho tầng `TeleportNet` (`Network.framework`).
public final class IdentityStore: @unchecked Sendable {
    private let directoryURL: URL
    private let serviceTag: String
    private let useKeychain: Bool

    public init(
        directoryURL: URL,
        serviceTag: String = "io.github.tungkernel.teleport.identity",
        useKeychain: Bool = true
    ) {
        self.directoryURL = directoryURL
        self.serviceTag = serviceTag
        self.useKeychain = useKeychain
    }

    private var certFileURL: URL { directoryURL.appendingPathComponent("identity.crt.pem") }
    private var keyFileURL: URL { directoryURL.appendingPathComponent("identity.key.raw") }
    private var trustedFileURL: URL { directoryURL.appendingPathComponent("trusted.json") }

    /// Tải danh tính hiện có hoặc sinh mới (nếu chưa tồn tại và chưa có `trusted.json`).
    /// Nếu mất một nửa hoặc hỏng, báo lỗi rõ ràng — không bao giờ tự tạo lại âm thầm.
    public func loadOrCreate() throws -> DeviceIdentity {
        try FileManager.default.createDirectory(at: directoryURL, withIntermediateDirectories: true)

        let hasCert = FileManager.default.fileExists(atPath: certFileURL.path)
        let loadedKey = try loadPrivateKey()

        if hasCert || loadedKey != nil {
            guard hasCert, let privateKey = loadedKey else {
                throw IdentityError.corruptedIdentityStore(
                    "Danh tính thiết bị bị thiếu một nửa (chứng chỉ hoặc khóa riêng). Không tự tạo mới để tránh hỏng ghép đôi."
                )
            }
            let pem = try String(contentsOf: certFileURL, encoding: .utf8)
            let verified = try PeerCertificateVerifier.verify(pem: pem)
            guard verified.publicKeyUncompressed == privateKey.publicKey.x963Representation else {
                throw IdentityError.keyCertificateMismatch
            }
            return DeviceIdentity(
                deviceId: verified.deviceId,
                privateKey: privateKey,
                certificateDER: verified.certificateDER,
                certificatePEM: verified.certificatePEM
            )
        }

        // Kiểm tra: nếu `trusted.json` đã tồn tại và có thiết bị nhưng danh tính biến mất -> lỗi.
        if FileManager.default.fileExists(atPath: trustedFileURL.path) {
            let store = TrustStore(fileURL: trustedFileURL)
            let existing = (try? store.allDevices()) ?? []
            if !existing.isEmpty {
                throw IdentityError.corruptedIdentityStore(
                    "Mất danh tính thiết bị trong khi danh sách máy tin cậy vẫn còn dữ liệu."
                )
            }
        }

        let identity = try DeviceIdentity.generate()
        try save(identity)
        return identity
    }

    /// Dựng `SecIdentity` bằng cách nạp cặp khóa + chứng chỉ vào Keychain với cùng `applicationLabel`.
    public func makeSecIdentity(for identity: DeviceIdentity) throws -> SecIdentity {
        guard let secCert = SecCertificateCreateWithData(nil, identity.certificateDER as CFData) else {
            throw IdentityError.invalidCertificate("Không tạo được SecCertificate từ DER")
        }

        // Chuyển khóa P256 của CryptoKit sang SecKey.
        let keyAttrs: [String: Any] = [
            kSecAttrKeyType as String: kSecAttrKeyTypeECSECPrimeRandom,
            kSecAttrKeyClass as String: kSecAttrKeyClassPrivate,
            kSecAttrKeySizeInBits as String: 256,
        ]
        var cfError: Unmanaged<CFError>?
        guard let secKey = SecKeyCreateWithData(
            identity.privateKey.x963Representation as CFData,
            keyAttrs as CFDictionary,
            &cfError
        ) else {
            throw IdentityError.corruptedIdentityStore("Không chuyển được khóa riêng sang SecKey")
        }

        let label = Data("teleport-tls-\(identity.deviceId)".utf8)

        // Xóa bản cũ (nếu có) trước khi thêm bản hiện tại để tránh trùng lặp.
        let deleteKeyQuery: [String: Any] = [
            kSecClass as String: kSecClassKey,
            kSecAttrApplicationLabel as String: label,
        ]
        SecItemDelete(deleteKeyQuery as CFDictionary)

        let deleteCertQuery: [String: Any] = [
            kSecClass as String: kSecClassCertificate,
            kSecAttrLabel as String: "teleport-tls-\(identity.deviceId)",
        ]
        SecItemDelete(deleteCertQuery as CFDictionary)

        let addKeyQuery: [String: Any] = [
            kSecClass as String: kSecClassKey,
            kSecValueRef as String: secKey,
            kSecAttrApplicationLabel as String: label,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        SecItemAdd(addKeyQuery as CFDictionary, nil)

        let addCertQuery: [String: Any] = [
            kSecClass as String: kSecClassCertificate,
            kSecValueRef as String: secCert,
            kSecAttrLabel as String: "teleport-tls-\(identity.deviceId)",
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        SecItemAdd(addCertQuery as CFDictionary, nil)

        let identityQuery: [String: Any] = [
            kSecClass as String: kSecClassIdentity,
            kSecAttrLabel as String: "teleport-tls-\(identity.deviceId)",
            kSecReturnRef as String: true,
        ]
        var result: CFTypeRef?
        let status = SecItemCopyMatching(identityQuery as CFDictionary, &result)
        guard status == errSecSuccess, let ref = result else {
            throw IdentityError.corruptedIdentityStore("Không lấy được SecIdentity từ Keychain (status=\(status))")
        }
        // swiftlint:disable:next force_cast
        return (ref as! SecIdentity)
    }

    private func save(_ identity: DeviceIdentity) throws {
        try Data(identity.certificatePEM.utf8).write(to: certFileURL, options: .atomic)
        try savePrivateKey(identity.privateKey)
    }

    private func savePrivateKey(_ key: P256.Signing.PrivateKey) throws {
        let raw = key.rawRepresentation
        if useKeychain {
            let deleteQuery: [String: Any] = [
                kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: serviceTag,
                kSecAttrAccount as String: "private-key",
            ]
            SecItemDelete(deleteQuery as CFDictionary)
            let addQuery: [String: Any] = [
                kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: serviceTag,
                kSecAttrAccount as String: "private-key",
                kSecValueData as String: raw,
                kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
            ]
            let status = SecItemAdd(addQuery as CFDictionary, nil)
            if status == errSecSuccess {
                return
            }
        }
        // Fallback cục bộ cho môi trường test CLI không có Keychain entitlement.
        try raw.write(to: keyFileURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }

    private func loadPrivateKey() throws -> P256.Signing.PrivateKey? {
        if useKeychain {
            let query: [String: Any] = [
                kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: serviceTag,
                kSecAttrAccount as String: "private-key",
                kSecReturnData as String: true,
            ]
            var item: CFTypeRef?
            let status = SecItemCopyMatching(query as CFDictionary, &item)
            if status == errSecSuccess, let data = item as? Data {
                return try P256.Signing.PrivateKey(rawRepresentation: data)
            }
        }
        if FileManager.default.fileExists(atPath: keyFileURL.path) {
            let data = try Data(contentsOf: keyFileURL)
            return try P256.Signing.PrivateKey(rawRepresentation: data)
        }
        return nil
    }
}
