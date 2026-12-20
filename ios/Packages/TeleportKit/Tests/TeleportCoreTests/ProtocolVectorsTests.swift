import Foundation
import TeleportCore
import XCTest

final class ProtocolVectorsTests: XCTestCase {
    private func vectorURL(_ filename: String) -> URL {
        // ios/Packages/TeleportKit/Tests/TeleportCoreTests/ProtocolVectorsTests.swift
        // -> lên 5 cấp về gốc repo -> tests/vectors/protocol_v1/<filename>
        let fileURL = URL(fileURLWithPath: #filePath)
        let repoRoot = fileURL
            .deletingLastPathComponent() // TeleportCoreTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // TeleportKit
            .deletingLastPathComponent() // Packages
            .deletingLastPathComponent() // ios
            .deletingLastPathComponent() // repo root
        return repoRoot
            .appendingPathComponent("tests")
            .appendingPathComponent("vectors")
            .appendingPathComponent("protocol_v1")
            .appendingPathComponent(filename)
    }

    private func loadJSON(_ filename: String) throws -> [String: Any] {
        let data = try Data(contentsOf: vectorURL(filename))
        let obj = try JSONSerialization.jsonObject(with: data)
        return try XCTUnwrap(obj as? [String: Any])
    }

    func testFramingVectors() throws {
        let root = try loadJSON("framing.json")
        let valid = try XCTUnwrap(root["valid"] as? [[String: Any]])
        for item in valid {
            let name = try XCTUnwrap(item["name"] as? String)
            let wireHex = try XCTUnwrap(item["wire_hex"] as? String)
            let wire = try XCTUnwrap(TeleportCrypto.hexDecode(wireHex))
            let expectedCount = (item["objs"] as? [[String: Any]])?.count ?? 1
            var offset = wire.startIndex
            var decodedCount = 0
            while offset < wire.endIndex {
                let headerEnd = offset + Framing.headerSize
                XCTAssertLessThanOrEqual(headerEnd, wire.endIndex, "Truncated header for \(name)")
                let len = try Framing.decodeHeader(Data(wire[offset..<headerEnd]))
                let bodyEnd = headerEnd + len
                XCTAssertLessThanOrEqual(bodyEnd, wire.endIndex, "Truncated body for \(name)")
                let decoded = try Framing.decodeBody(Data(wire[headerEnd..<bodyEnd]))
                XCTAssertNotNil(decoded, "Decode failed for \(name)")
                offset = bodyEnd
                decodedCount += 1
            }
            XCTAssertEqual(decodedCount, expectedCount, "Frame count mismatch for \(name)")
        }

        let invalidHeaders = try XCTUnwrap(root["invalid_headers"] as? [[String: Any]])
        for item in invalidHeaders {
            let headerHex = try XCTUnwrap(item["header_hex"] as? String)
            let maxSize = try XCTUnwrap(item["max_size"] as? Int)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(headerHex))
            XCTAssertThrowsError(try Framing.decodeHeader(data, maxSize: maxSize))
        }

        let invalidBodies = try XCTUnwrap(root["invalid_bodies"] as? [[String: Any]])
        for item in invalidBodies {
            let bodyHex = try XCTUnwrap(item["body_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(bodyHex))
            XCTAssertThrowsError(try Framing.decodeBody(data))
        }
    }

    func testBlocksVectors() throws {
        let root = try loadJSON("blocks.json")
        let metrics = try XCTUnwrap(root["metrics"] as? [[String: Any]])
        for m in metrics {
            let size = (m["size"] as? NSNumber)?.int64Value ?? 0
            let expectedCount = try XCTUnwrap(m["block_count"] as? Int)
            XCTAssertEqual(try Blocks.blockCount(fileSize: size), expectedCount)
            if let index = m["index"] as? Int, let expectedLen = m["block_length"] as? Int {
                XCTAssertEqual(try Blocks.blockLength(fileSize: size, index: index), expectedLen)
            }
        }

        let invalidHeaders = try XCTUnwrap(root["invalid_headers"] as? [[String: Any]])
        for item in invalidHeaders {
            let hex = try XCTUnwrap(item["header_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(hex))
            XCTAssertThrowsError(try Blocks.decodeHeader(data))
        }

        let invalidStream = try XCTUnwrap(root["invalid_stream_headers"] as? [[String: Any]])
        for item in invalidStream {
            let hex = try XCTUnwrap(item["header_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(hex))
            XCTAssertThrowsError(try Blocks.decodeStreamHeader(data))
        }
    }

    func testMerkleVectors() throws {
        let root = try loadJSON("merkle.json")
        if let cases = root["cases"] as? [[String: Any]] {
            for item in cases {
                let leavesHex = try XCTUnwrap(item["leaves_hex"] as? [String])
                let expected = try XCTUnwrap(item["root_hex"] as? String)
                let leaves = try leavesHex.map { try XCTUnwrap(TeleportCrypto.hexDecode($0)) }
                let actual = TeleportCrypto.hexEncode(try MerkleStream.merkleRoot(leaves: leaves))
                XCTAssertEqual(actual, expected)
            }
        }
    }

    func testBitfieldVectors() throws {
        let bf = try Bitfield(blockCount: 10)
        XCTAssertEqual(bf.bytes.count, 2)
        var mutable = bf
        try mutable.set(0)
        try mutable.set(9)
        XCTAssertTrue(mutable.has(0))
        XCTAssertTrue(mutable.has(9))
        XCTAssertFalse(mutable.has(1))
        XCTAssertEqual(mutable.bytes, Data([0x80, 0x40]))
        // Bit thừa cuối khác 0 phải bị từ chối.
        XCTAssertThrowsError(try Bitfield(blockCount: 10, bytes: Data([0x00, 0x01])))
    }

    func testPairingCodeVectors() throws {
        let root = try loadJSON("pairing_code.json")
        let vec = try XCTUnwrap(root["protocol_doc_vector"] as? [String: Any])
        let fpA = try XCTUnwrap(vec["fp_initiator"] as? String)
        let fpB = try XCTUnwrap(vec["fp_responder"] as? String)
        let nA = try XCTUnwrap(TeleportCrypto.hexDecode(try XCTUnwrap(vec["nonce_initiator_hex"] as? String)))
        let nB = try XCTUnwrap(TeleportCrypto.hexDecode(try XCTUnwrap(vec["nonce_responder_hex"] as? String)))

        let commitment = try PairingCode.makeCommitment(fpResponder: fpB, nonce: nB)
        XCTAssertEqual(commitment, vec["commitment_hex"] as? String)
        XCTAssertTrue(try PairingCode.checkCommitment(fpResponder: fpB, nonce: nB, commitment: commitment))

        let code = try PairingCode.computeCode(fpInitiator: fpA, fpResponder: fpB, nonceInitiator: nA, nonceResponder: nB)
        XCTAssertEqual(code, vec["code"] as? String)
        XCTAssertEqual(try PairingCode.formatCode(code), vec["formatted_code"] as? String)

        let payload = try PairingCode.proofPayload(fpInitiator: fpA, fpResponder: fpB, nonceInitiator: nA, commitment: commitment)
        XCTAssertEqual(TeleportCrypto.hexEncode(payload), vec["proof_payload_hex"] as? String)
    }

    func testDiscoveryVectors() throws {
        let root = try loadJSON("discovery_txt.json")
        let buildCases = try XCTUnwrap(root["build_txt"] as? [[String: Any]])
        for item in buildCases {
            let txt = DiscoveryCore.buildTxt(
                deviceId: try XCTUnwrap(item["device_id"] as? String),
                name: try XCTUnwrap(item["name"] as? String),
                os: try XCTUnwrap(item["os"] as? String),
                stealth: try XCTUnwrap(item["stealth"] as? Bool)
            )
            XCTAssertEqual(txt, item["txt"] as? [String: String])
        }

        let filterCases = try XCTUnwrap(root["filter_addresses"] as? [[String: Any]])
        for item in filterCases {
            let input = try XCTUnwrap(item["input"] as? [String])
            let lanOnly = (item["lan_only"] as? Bool) ?? true
            let expected = try XCTUnwrap(item["expected"] as? [String])
            XCTAssertEqual(DiscoveryCore.filterAddresses(input, lanOnly: lanOnly), expected)
        }
    }

    func testFilenamesSanitization() throws {
        XCTAssertEqual(try Filenames.sanitizeRelativePath("photos/2026/a.jpg"), "photos/2026/a.jpg")
        XCTAssertThrowsError(try Filenames.sanitizeRelativePath("../secret.txt"))
        XCTAssertThrowsError(try Filenames.sanitizeRelativePath("/etc/passwd"))
        XCTAssertEqual(Filenames.sanitizeComponent("CON.txt"), "_CON.txt")
        XCTAssertEqual(Filenames.deduplicateName("a.txt", existing: ["a.txt", "a (1).txt"]), "a (2).txt")
    }
}
