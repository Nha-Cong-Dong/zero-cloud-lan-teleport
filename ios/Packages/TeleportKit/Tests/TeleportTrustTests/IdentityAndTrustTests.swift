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

    func testTrustStoreAtomicPersistence() throws {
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

        let reloaded = TrustStore(fileURL: storeURL)
        XCTAssertTrue(reloaded.isTrusted(fingerprint: peer.fingerprint))
        XCTAssertEqual(reloaded.device(forId: peer.deviceId)?.name, "MayTinh")

        try reloaded.remove(deviceId: peer.deviceId)
        XCTAssertFalse(reloaded.isTrusted(fingerprint: peer.fingerprint))
    }
}
