import Foundation
import TeleportCore
import TeleportTrust
import XCTest

final class IdentityAndTrustTests: XCTestCase {
    func testGenerateVerifyAndSignProof() throws {
        let initiator = try DeviceIdentity.generate()
        let responder = try DeviceIdentity.generate()

        let verifiedA = try PeerCertificateVerifier.verify(pem: initiator.certificatePEM)
        XCTAssertEqual(verifiedA.deviceId, initiator.deviceId)
        XCTAssertEqual(verifiedA.fingerprint, initiator.fingerprint)

        let nA = Data((0..<32).map { UInt8($0) })
        let nB = Data((32..<64).map { UInt8($0) })
        let commitment = try PairingCode.makeCommitment(fpResponder: responder.fingerprint, nonce: nB)
        let payload = try PairingCode.proofPayload(
            fpInitiator: initiator.fingerprint,
            fpResponder: responder.fingerprint,
            nonceInitiator: nA,
            commitment: commitment
        )
        let sig = try initiator.signP1363(payload)
        XCTAssertEqual(sig.count, PairingCode.proofSignatureSize)
        XCTAssertTrue(
            PeerCertificateVerifier.verifyP1363Signature(
                payload: payload,
                signature: sig,
                publicKeyUncompressed: verifiedA.publicKeyUncompressed
            )
        )
    }

    func testTrustStoreAtomicPersistenceAndStrictCorruptFailure() throws {
        let tmpDir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: tmpDir) }

        let peer = try DeviceIdentity.generate()
        let storeURL = tmpDir.appendingPathComponent("trusted.json")
        let store = TrustStore(fileURL: storeURL)
        let trusted = TrustedDevice(
            deviceId: peer.deviceId,
            name: "MayTinh",
            fingerprint: peer.fingerprint,
            certPem: peer.certificatePEM,
            os: "windows"
        )
        try store.add(trusted)
        XCTAssertTrue(store.isTrusted(fingerprint: peer.fingerprint))

        let reloaded = try TrustStore(strictFileURL: storeURL)
        XCTAssertTrue(reloaded.isTrusted(fingerprint: peer.fingerprint))
        XCTAssertEqual(reloaded.device(forId: peer.deviceId)?.name, "MayTinh")

        try reloaded.remove(deviceId: peer.deviceId)
        XCTAssertFalse(reloaded.isTrusted(fingerprint: peer.fingerprint))

        // Tệp trusted.json hỏng phải ném lỗi ở chế độ nghiêm ngặt, không được im lặng trả rỗng.
        try Data("{not valid json".utf8).write(to: storeURL, options: .atomic)
        XCTAssertThrowsError(try TrustStore(strictFileURL: storeURL))
    }

    func testIdentityStoreNeverWritesPlaintextKeyAndRejectsCorruptTrustStore() throws {
        let tmpDir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: tmpDir) }
        try FileManager.default.createDirectory(at: tmpDir, withIntermediateDirectories: true)

        // Khi trusted.json bị hỏng và danh tính chưa có -> bắt buộc báo lỗi, không tự tạo danh tính mới.
        let trustedURL = tmpDir.appendingPathComponent("trusted.json")
        try Data("{corrupt".utf8).write(to: trustedURL, options: .atomic)
        let corruptStore = IdentityStore(directoryURL: tmpDir, useKeychain: false)
        XCTAssertThrowsError(try corruptStore.loadOrCreate())

        // Tạo danh tính sạch (chế độ test không Keychain) vẫn tuyệt đối không ghi tệp identity.key.raw ra đĩa.
        try FileManager.default.removeItem(at: trustedURL)
        let store = IdentityStore(directoryURL: tmpDir, useKeychain: false)
        _ = try store.loadOrCreate()
        let rawKeyURL = tmpDir.appendingPathComponent("identity.key.raw")
        XCTAssertFalse(FileManager.default.fileExists(atPath: rawKeyURL.path))
    }
}
