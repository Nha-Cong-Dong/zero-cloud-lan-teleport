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
            expectedMerkleRootHex: expectedRoot,
            subfolderName: DiskActor.makeTransferSubfolderName(deviceName: "Laptop")
        )
        XCTAssertEqual(try Data(contentsOf: finalURL), payload)
        XCTAssertEqual(finalURL.lastPathComponent, "hello.txt")
        XCTAssertTrue(finalURL.path.contains("Laptop ("))
    }

    func testSettingsStorePersistence() throws {
        let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: base) }

        let url = base.appendingPathComponent("settings.json")
        let store = SettingsStore(fileURL: url, defaultDeviceName: "iPhone Test")
        var settings = store.load()
        XCTAssertEqual(settings.deviceName, "iPhone Test")
        XCTAssertEqual(settings.accent, .graphite)
        XCTAssertEqual(settings.visibilityMode, .everyone)

        settings.deviceName = "iPhone 16"
        settings.accent = .ocean
        settings.createSubfolderPerTransfer = true
        settings.visibilityMode = .trustedOnly
        settings.autoAcceptAll = true
        settings.tempRetentionDays = 14
        try store.save(settings)

        let reloaded = SettingsStore(fileURL: url)
        XCTAssertEqual(reloaded.load().deviceName, "iPhone 16")
        XCTAssertEqual(reloaded.load().accent, .ocean)
        XCTAssertTrue(reloaded.load().createSubfolderPerTransfer)
        XCTAssertEqual(reloaded.load().visibilityMode, .trustedOnly)
        XCTAssertTrue(reloaded.load().autoAcceptAll)
        XCTAssertEqual(reloaded.load().tempRetentionDays, 14)

        // Kiểm tra tương thích ngược mã màu nhấn cũ ("sky" -> .ocean).
        let legacyJSON = Data(#""sky""#.utf8)
        let decodedLegacy = try JSONDecoder().decode(AppAccent.self, from: legacyJSON)
        XCTAssertEqual(decodedLegacy, .ocean)
    }

    func testClipboardCoreAndReceiptsCore() async {
        let validText = ClipboardCore.ClipboardPayload(kind: .text, data: Data("hello".utf8))
        XCTAssertTrue(ClipboardCore.validate(validText))
        let emptyPayload = ClipboardCore.ClipboardPayload(kind: .text, data: Data())
        XCTAssertFalse(ClipboardCore.validate(emptyPayload))

        let digest = TransferReceipt.computeDigestHex(
            transferId: "tx-1",
            peerDeviceId: "dev-1",
            fileNames: ["b.txt", "a.txt"],
            totalBytes: 1234
        )
        let receipt = TransferReceipt(
            transferId: "tx-1",
            peerDeviceId: "dev-1",
            peerName: "Desktop",
            isOutgoing: false,
            fileNames: ["a.txt", "b.txt"],
            totalBytes: 1234,
            completedAt: 1000,
            contentDigestHex: digest
        )
        XCTAssertTrue(receipt.isCanonicalDigestValid)

        let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: base) }
        let history = ChatHistoryStore(fileURL: base.appendingPathComponent("history.json"))
        let item1 = ChatItem(id: "m1", deviceId: "dev-1", isOutgoing: true, text: "hi")
        let item2 = ChatItem(id: "m2", deviceId: "dev-1", isOutgoing: false, text: "yo")
        await history.append(item1)
        await history.append(item2)
        await history.deleteItem(deviceId: "dev-1", itemId: "m1")
        let remaining = await history.items(for: "dev-1")
        XCTAssertEqual(remaining.map(\.id), ["m2"])
        await history.clearAll()
        let empty = await history.items(for: "dev-1")
        XCTAssertTrue(empty.isEmpty)
    }
}
