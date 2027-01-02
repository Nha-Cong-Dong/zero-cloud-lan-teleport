import CryptoKit
import Foundation
import Security
import TeleportCore

/// Lưu trữ danh tính thiết bị (khóa riêng P-256 trong Keychain + chứng chỉ PEM cục bộ)
/// và dựng `SecIdentity` cho tầng `TeleportNet` (`Network.framework`).
/// Không bao giờ lưu khóa riêng dạng rõ (`identity.key.raw`) xuống đĩa và không tự ghi đè danh tính hỏng.
public final class IdentityStore: @unchecked Sendable {
    private let directoryURL: URL
    private let serviceTag: String
    private let useKeychain: Bool
    private let lock = NSLock()
    private var inMemoryKey: P256.Signing.PrivateKey?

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
    private var legacyKeyFileURL: URL { directoryURL.appendingPathComponent("identity.key.raw") }
    private var trustedFileURL: URL { directoryURL.appendingPathComponent("trusted.json") }

    /// Tải danh tính hiện có hoặc sinh mới (chỉ khi chưa có chứng chỉ, chưa có khóa và chưa có `trusted.json` có thiết bị).
    /// Nếu thiếu một nửa, hỏng, hoặc `trusted.json` hỏng/còn dữ liệu -> ném lỗi rõ ràng, KHÔNG tự tạo mới.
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
            let pem: String
            do {
                pem = try String(contentsOf: certFileURL, encoding: .utf8)
            } catch {
                throw IdentityError.corruptedIdentityStore("Không đọc được tệp chứng chỉ danh tính: \(error.localizedDescription)")
            }
            let verified: VerifiedPeerCertificate
            do {
                verified = try PeerCertificateVerifier.verify(pem: pem)
            } catch {
                throw IdentityError.corruptedIdentityStore("Chứng chỉ danh tính bị hỏng: \(error)")
            }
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

        // Nếu `trusted.json` đã tồn tại: bắt buộc đọc nghiêm ngặt, hỏng hoặc còn thiết bị -> lỗi.
        if FileManager.default.fileExists(atPath: trustedFileURL.path) {
            let store: TrustStore
            do {
                store = try TrustStore(strictFileURL: trustedFileURL)
            } catch {
                throw IdentityError.corruptedIdentityStore(
                    "Danh sách máy tin cậy (trusted.json) bị hỏng hoặc không đọc được. Không tự tạo danh tính mới."
                )
            }
            let existing = try store.allDevices()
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

    /// Dựng `SecIdentity` bằng cách nạp chứng chỉ và khóa riêng vào Keychain theo đúng
    /// chuẩn SHA-1 public key hash (`kSecAttrPublicKeyHash` <-> `kSecAttrApplicationLabel`)
    /// và kiểm tra `OSStatus` cho mọi lời gọi Keychain.
    public func makeSecIdentity(for identity: DeviceIdentity) throws -> SecIdentity {
        guard let secCert = SecCertificateCreateWithData(nil, identity.certificateDER as CFData) else {
            throw IdentityError.invalidCertificate("Không tạo được SecCertificate từ DER")
        }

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
            let detail = cfError?.takeRetainedValue().localizedDescription ?? "unknown"
            throw IdentityError.corruptedIdentityStore("Không chuyển được khóa riêng sang SecKey: \(detail)")
        }

        // Tính SHA-1 chuẩn của khóa công khai không nén (khớp `kSecAttrPublicKeyHash` của X.509/Security).
        let computedPubKeyHash = Data(Insecure.SHA1.hash(data: identity.privateKey.publicKey.x963Representation))
        let certLabel = "teleport-tls-\(identity.deviceId)"
        let keyTag = Data("\(serviceTag).tls-key.\(identity.deviceId)".utf8)

        // Dọn các mục cũ (gồm cả nhãn sai định dạng của bản cũ nếu có) và kiểm tra OSStatus.
        try deleteKeychainItem([
            kSecClass as String: kSecClassKey,
            kSecAttrApplicationTag as String: keyTag,
        ])
        try deleteKeychainItem([
            kSecClass as String: kSecClassKey,
            kSecAttrApplicationLabel as String: computedPubKeyHash,
        ])
        try deleteKeychainItem([
            kSecClass as String: kSecClassKey,
            kSecAttrApplicationLabel as String: Data(certLabel.utf8),
        ])
        try deleteKeychainItem([
            kSecClass as String: kSecClassCertificate,
            kSecAttrLabel as String: certLabel,
        ])
        try deleteKeychainItem([
            kSecClass as String: kSecClassCertificate,
            kSecAttrPublicKeyHash as String: computedPubKeyHash,
        ])

        // 1. Nạp chứng chỉ trước để Security framework tính chính xác `kSecAttrPublicKeyHash`.
        let addCertQuery: [String: Any] = [
            kSecClass as String: kSecClassCertificate,
            kSecValueRef as String: secCert,
            kSecAttrLabel as String: certLabel,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        let addCertStatus = SecItemAdd(addCertQuery as CFDictionary, nil)
        guard addCertStatus == errSecSuccess || addCertStatus == errSecDuplicateItem else {
            throw IdentityError.corruptedIdentityStore("Không nạp được chứng chỉ vào Keychain (status=\(addCertStatus))")
        }

        // 2. Đọc lại `kSecAttrPublicKeyHash` thực tế từ chứng chỉ vừa nạp (fallback về SHA-1 đã tính).
        let certAttrsQuery: [String: Any] = [
            kSecClass as String: kSecClassCertificate,
            kSecAttrLabel as String: certLabel,
            kSecReturnAttributes as String: true,
        ]
        var certAttrsResult: CFTypeRef?
        let certAttrsStatus = SecItemCopyMatching(certAttrsQuery as CFDictionary, &certAttrsResult)
        let effectivePubKeyHash: Data
        if certAttrsStatus == errSecSuccess,
           let attrs = certAttrsResult as? [String: Any],
           let hashData = attrs[kSecAttrPublicKeyHash as String] as? Data,
           !hashData.isEmpty {
            effectivePubKeyHash = hashData
        } else {
            effectivePubKeyHash = computedPubKeyHash
        }

        // 3. Nạp khóa riêng với `kSecAttrApplicationLabel` khớp chính xác `kSecAttrPublicKeyHash`.
        let addKeyQuery: [String: Any] = [
            kSecClass as String: kSecClassKey,
            kSecValueRef as String: secKey,
            kSecAttrApplicationLabel as String: effectivePubKeyHash,
            kSecAttrApplicationTag as String: keyTag,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        let addKeyStatus = SecItemAdd(addKeyQuery as CFDictionary, nil)
        guard addKeyStatus == errSecSuccess || addKeyStatus == errSecDuplicateItem else {
            throw IdentityError.corruptedIdentityStore("Không nạp được khóa riêng vào Keychain (status=\(addKeyStatus))")
        }

        // 4. Truy xuất `SecIdentity` đã được Security framework ghép cặp tự động theo public key hash.
        let identityByHashQuery: [String: Any] = [
            kSecClass as String: kSecClassIdentity,
            kSecAttrPublicKeyHash as String: effectivePubKeyHash,
            kSecReturnRef as String: true,
        ]
        var result: CFTypeRef?
        var status = SecItemCopyMatching(identityByHashQuery as CFDictionary, &result)
        if status == errSecItemNotFound {
            let identityByLabelQuery: [String: Any] = [
                kSecClass as String: kSecClassIdentity,
                kSecAttrLabel as String: certLabel,
                kSecReturnRef as String: true,
            ]
            status = SecItemCopyMatching(identityByLabelQuery as CFDictionary, &result)
        }
        guard status == errSecSuccess,
              let ref = result,
              CFGetTypeID(ref) == SecIdentityGetTypeID() else {
            throw IdentityError.corruptedIdentityStore("Không lấy được SecIdentity từ Keychain (status=\(status))")
        }
        // swiftlint:disable:next force_cast
        return (ref as! SecIdentity)
    }

    private func deleteKeychainItem(_ query: [String: Any]) throws {
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw IdentityError.corruptedIdentityStore("Lỗi xóa mục Keychain cũ (status=\(status))")
        }
    }

    private func save(_ identity: DeviceIdentity) throws {
        // Lưu khóa riêng trước để tránh để lại tệp chứng chỉ mồ côi nếu Keychain lỗi.
        try savePrivateKey(identity.privateKey)
        try Data(identity.certificatePEM.utf8).write(
            to: certFileURL,
            options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication]
        )
    }

    private func savePrivateKey(_ key: P256.Signing.PrivateKey) throws {
        let raw = key.rawRepresentation
        guard useKeychain else {
            lock.lock()
            inMemoryKey = key
            lock.unlock()
            return
        }

        let deleteQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: serviceTag,
            kSecAttrAccount as String: "private-key",
        ]
        try deleteKeychainItem(deleteQuery)

        let addQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: serviceTag,
            kSecAttrAccount as String: "private-key",
            kSecValueData as String: raw,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        let status = SecItemAdd(addQuery as CFDictionary, nil)
        guard status == errSecSuccess else {
            throw IdentityError.corruptedIdentityStore(
                "Không lưu được khóa danh tính vào Keychain (status=\(status)). Từ chối lưu khóa dạng rõ xuống đĩa."
            )
        }
    }

    private func loadPrivateKey() throws -> P256.Signing.PrivateKey? {
        guard useKeychain else {
            lock.lock()
            defer { lock.unlock() }
            return inMemoryKey
        }

        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: serviceTag,
            kSecAttrAccount as String: "private-key",
            kSecReturnData as String: true,
        ]
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        switch status {
        case errSecSuccess:
            guard let data = item as? Data else {
                throw IdentityError.corruptedIdentityStore("Dữ liệu khóa danh tính trong Keychain không hợp lệ.")
            }
            // Dọn tệp khóa dạng rõ sót lại từ phiên bản cũ (nếu có) sau khi xác nhận khóa đã nằm an toàn trong Keychain.
            if FileManager.default.fileExists(atPath: legacyKeyFileURL.path) {
                try? FileManager.default.removeItem(at: legacyKeyFileURL)
            }
            do {
                return try P256.Signing.PrivateKey(rawRepresentation: data)
            } catch {
                throw IdentityError.corruptedIdentityStore("Khóa danh tính trong Keychain bị hỏng: \(error.localizedDescription)")
            }

        case errSecItemNotFound:
            // Nếu có tệp khóa cũ từ bản trước, di trú an toàn vào Keychain rồi xóa bản dạng rõ trên đĩa.
            if FileManager.default.fileExists(atPath: legacyKeyFileURL.path) {
                let rawData: Data
                do {
                    rawData = try Data(contentsOf: legacyKeyFileURL)
                } catch {
                    throw IdentityError.corruptedIdentityStore("Không đọc được tệp khóa cũ để di trú vào Keychain.")
                }
                let migrated: P256.Signing.PrivateKey
                do {
                    migrated = try P256.Signing.PrivateKey(rawRepresentation: rawData)
                } catch {
                    throw IdentityError.corruptedIdentityStore("Tệp khóa danh tính cũ bị hỏng.")
                }
                try savePrivateKey(migrated)
                try? FileManager.default.removeItem(at: legacyKeyFileURL)
                return migrated
            }
            return nil

        default:
            throw IdentityError.corruptedIdentityStore("Không thể truy cập khóa danh tính trong Keychain (status=\(status)).")
        }
    }
}
