import Foundation
import TeleportApp
import TeleportCore
import XCTest

final class TeleportAppTests: XCTestCase {
    func testDiskActorBlockWriteVerifyAndDeduplicate() async throws {
        let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: base) }

        let staging = base.appendingPathComponent("staging")
        let receive = base.appendingPathComponent("receive")
        let disk = DiskActor(stagingRootURL: staging, receiveRootURL: receive)

        let payload = Data("Xin chao ZCL Teleport iOS!".utf8)
        let hash = TeleportCrypto.sha256(payload)
        let expectedRoot = TeleportCrypto.hexEncode(try MerkleStream.merkleRoot(leaves: [hash]))

        var (partURL, stateURL, bitfield) = try await disk.prepareReceiveSession(
            transferId: "tx1",
            fileIndex: 0,
            relPath: "docs/hello.txt",
            fileSize: Int64(payload.count)
        )
        let header = BlockHeader(index: 0, length: UInt32(payload.count), sha256: hash)
        try await disk.writeBlock(
            partURL: partURL,
            stateURL: stateURL,
            transferId: "tx1",
            fileIndex: 0,
            relPath: "docs/hello.txt",
            fileSize: Int64(payload.count),
            header: header,
            payload: payload,
            bitfield: &bitfield
        )
        XCTAssertTrue(bitfield.isComplete)

        let finalURL = try await disk.verifyAndFinalize(
            partURL: partURL,
            stateURL: stateURL,
            relPath: "docs/hello.txt",
            fileSize: Int64(payload.count),
            expectedMerkleRootHex: expectedRoot
        )
        XCTAssertEqual(try Data(contentsOf: finalURL), payload)
        XCTAssertEqual(finalURL.lastPathComponent, "hello.txt")
    }

    func testSettingsStorePersistence() throws {
        let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: base) }

        let url = base.appendingPathComponent("settings.json")
        let store = SettingsStore(fileURL: url, defaultDeviceName: "iPhone Test")
        var settings = store.load()
        XCTAssertEqual(settings.deviceName, "iPhone Test")
        XCTAssertEqual(settings.accent, .mint)

        settings.deviceName = "iPhone 16"
        settings.accent = .sky
        try store.save(settings)

        let reloaded = SettingsStore(fileURL: url)
        XCTAssertEqual(reloaded.load().deviceName, "iPhone 16")
        XCTAssertEqual(reloaded.load().accent, .sky)
    }
}
