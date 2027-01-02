import Foundation
import TeleportCore
import XCTest

final class ProtocolVectorsTests: XCTestCase {
    private func vectorURL(_ filename: String) -> URL {
        // ios/Packages/TeleportKit/Tests/TeleportCoreTests/ProtocolVectorsTests.swift
        // -> lên 6 cấp về gốc repo -> tests/vectors/protocol_v1/<filename>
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

    // MARK: - 1. framing.json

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

    // MARK: - 2. blocks.json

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

        let validHeaders = try XCTUnwrap(root["valid_headers"] as? [[String: Any]])
        for item in validHeaders {
            let hex = try XCTUnwrap(item["header_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(hex))
            let header = try Blocks.decodeHeader(data)
            XCTAssertEqual(Int(header.index), try XCTUnwrap(item["index"] as? Int))
            XCTAssertEqual(Int(header.length), try XCTUnwrap(item["length"] as? Int))
            XCTAssertEqual(TeleportCrypto.hexEncode(header.sha256), try XCTUnwrap(item["sha256_hex"] as? String))
            let fileSize = (item["file_size"] as? NSNumber)?.int64Value ?? 0
            try Blocks.checkBlock(header, fileSize: fileSize)
            XCTAssertEqual(try Blocks.encodeHeader(header), data)
        }

        let invalidHeaders = try XCTUnwrap(root["invalid_headers"] as? [[String: Any]])
        for item in invalidHeaders {
            let hex = try XCTUnwrap(item["header_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(hex))
            XCTAssertThrowsError(try Blocks.decodeHeader(data))
        }

        let checkBlockErrors = try XCTUnwrap(root["check_block_errors"] as? [[String: Any]])
        for item in checkBlockErrors {
            let hex = try XCTUnwrap(item["header_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(hex))
            let header = try Blocks.decodeHeader(data)
            let fileSize = (item["file_size"] as? NSNumber)?.int64Value ?? 0
            XCTAssertThrowsError(try Blocks.checkBlock(header, fileSize: fileSize))
        }

        let validStream = try XCTUnwrap(root["valid_stream_headers"] as? [[String: Any]])
        for item in validStream {
            let hex = try XCTUnwrap(item["header_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(hex))
            let header = try Blocks.decodeStreamHeader(data)
            XCTAssertEqual(Int(header.fileIndex), try XCTUnwrap(item["file_index"] as? Int))
            XCTAssertEqual(Int(header.blockIndex), try XCTUnwrap(item["index"] as? Int))
            XCTAssertEqual(Int(header.length), try XCTUnwrap(item["length"] as? Int))
            let fileSizes = (try XCTUnwrap(item["file_sizes"] as? [NSNumber])).map(\.int64Value)
            try Blocks.checkStreamBlock(header, fileSizes: fileSizes)
            XCTAssertEqual(try Blocks.encodeStreamHeader(header), data)
        }

        let invalidStream = try XCTUnwrap(root["invalid_stream_headers"] as? [[String: Any]])
        for item in invalidStream {
            let hex = try XCTUnwrap(item["header_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(hex))
            XCTAssertThrowsError(try Blocks.decodeStreamHeader(data))
        }

        let checkStreamErrors = try XCTUnwrap(root["check_stream_block_errors"] as? [[String: Any]])
        for item in checkStreamErrors {
            let hex = try XCTUnwrap(item["header_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(hex))
            let header = try Blocks.decodeStreamHeader(data)
            let fileSizes = (try XCTUnwrap(item["file_sizes"] as? [NSNumber])).map(\.int64Value)
            XCTAssertThrowsError(try Blocks.checkStreamBlock(header, fileSizes: fileSizes))
        }

        let validSwarm = try XCTUnwrap(root["valid_swarm_headers"] as? [[String: Any]])
        for item in validSwarm {
            let hex = try XCTUnwrap(item["header_hex"] as? String)
            let data = try XCTUnwrap(TeleportCrypto.hexDecode(hex))
            let header = try Blocks.decodeStreamHeader(data, expectedType: Blocks.swarmBlockType)
            XCTAssertEqual(try Blocks.encodeStreamHeader(header, type: Blocks.swarmBlockType), data)
        }
    }

    // MARK: - 3. merkle.json

    func testMerkleVectors() throws {
        let root = try loadJSON("merkle.json")
        let emptyExpected = try XCTUnwrap(root["empty_root_hex"] as? String)
        XCTAssertEqual(MerkleStream.emptyRootHex, emptyExpected)
        let cases = try XCTUnwrap(root["cases"] as? [[String: Any]])
        for item in cases {
            let leavesHex = try XCTUnwrap(item["leaves_hex"] as? [String])
            let expected = try XCTUnwrap(item["root_hex"] as? String)
            let leaves = try leavesHex.map { try XCTUnwrap(TeleportCrypto.hexDecode($0)) }
            let actual = TeleportCrypto.hexEncode(try MerkleStream.merkleRoot(leaves: leaves))
            XCTAssertEqual(actual, expected)
        }
    }

    // MARK: - 4. bitfield.json

    func testBitfieldVectors() throws {
        let root = try loadJSON("bitfield.json")
        let valid = try XCTUnwrap(root["valid"] as? [[String: Any]])
        for item in valid {
            let name = try XCTUnwrap(item["name"] as? String)
            let n = try XCTUnwrap(item["n"] as? Int)
            let setBits = try XCTUnwrap(item["set_bits"] as? [Int])
            let missing = try XCTUnwrap(item["missing"] as? [Int])
            let expectedB64 = try XCTUnwrap(item["base64"] as? String)
            let expectedBytesHex = try XCTUnwrap(item["bytes_hex"] as? String)
            let expectedAllSet = try XCTUnwrap(item["all_set"] as? Bool)

            var bf = try Bitfield(blockCount: n)
            for idx in setBits {
                try bf.set(idx)
            }
            XCTAssertEqual(TeleportCrypto.hexEncode(bf.bytes), expectedBytesHex, name)
            XCTAssertEqual(TeleportCrypto.strictBase64Encode(bf.bytes), expectedB64, name)
            XCTAssertEqual(bf.missingIndices(), missing, name)
            XCTAssertEqual(bf.isComplete, expectedAllSet, name)

            let decodedBytes = try XCTUnwrap(TeleportCrypto.strictBase64Decode(expectedB64), name)
            let restored = try Bitfield(blockCount: n, bytes: decodedBytes)
            XCTAssertEqual(restored, bf, name)
        }

        let invalid = try XCTUnwrap(root["invalid"] as? [[String: Any]])
        for item in invalid {
            let name = try XCTUnwrap(item["name"] as? String)
            let n = try XCTUnwrap(item["n"] as? Int)
            let b64 = try XCTUnwrap(item["base64"] as? String)
            if let raw = TeleportCrypto.strictBase64Decode(b64) {
                XCTAssertThrowsError(try Bitfield(blockCount: n, bytes: raw), name)
            }
        }
    }

    // MARK: - 5. pairing_code.json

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

        let swappedRoles = try PairingCode.computeCode(fpInitiator: fpB, fpResponder: fpA, nonceInitiator: nA, nonceResponder: nB)
        XCTAssertEqual(swappedRoles, vec["swapped_roles_code"] as? String)

        let swappedNonces = try PairingCode.computeCode(fpInitiator: fpA, fpResponder: fpB, nonceInitiator: nB, nonceResponder: nA)
        XCTAssertEqual(swappedNonces, vec["swapped_nonces_code"] as? String)

        let payload = try PairingCode.proofPayload(fpInitiator: fpA, fpResponder: fpB, nonceInitiator: nA, commitment: commitment)
        XCTAssertEqual(TeleportCrypto.hexEncode(payload), vec["proof_payload_hex"] as? String)

        // Kiểm tra thêm bộ x509_pairing_proof trong pairing_code.json.
        let x509Vec = try XCTUnwrap(root["x509_pairing_proof"] as? [String: Any])
        let xFpA = try XCTUnwrap(x509Vec["initiator_fingerprint"] as? String)
        let xFpB = try XCTUnwrap(x509Vec["responder_fingerprint"] as? String)
        let xNa = try XCTUnwrap(TeleportCrypto.hexDecode(try XCTUnwrap(x509Vec["nonce_initiator_hex"] as? String)))
        let xNb = try XCTUnwrap(TeleportCrypto.hexDecode(try XCTUnwrap(x509Vec["nonce_responder_hex"] as? String)))
        let xCommit = try PairingCode.makeCommitment(fpResponder: xFpB, nonce: xNb)
        XCTAssertEqual(xCommit, x509Vec["commitment_hex"] as? String)
        XCTAssertEqual(
            try PairingCode.computeCode(fpInitiator: xFpA, fpResponder: xFpB, nonceInitiator: xNa, nonceResponder: xNb),
            x509Vec["code"] as? String
        )
        let xPayload = try PairingCode.proofPayload(fpInitiator: xFpA, fpResponder: xFpB, nonceInitiator: xNa, commitment: xCommit)
        XCTAssertEqual(TeleportCrypto.hexEncode(xPayload), x509Vec["proof_payload_hex"] as? String)
    }

    // MARK: - 6. discovery_txt.json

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

        let parseValid = try XCTUnwrap(root["parse_service_valid"] as? [[String: Any]])
        for item in parseValid {
            let txt = convertTxtMap(try XCTUnwrap(item["txt"] as? [String: Any]))
            let parsed = DiscoveryCore.parseService(
                serviceName: try XCTUnwrap(item["service_name"] as? String),
                port: try XCTUnwrap(item["port"] as? Int),
                addresses: try XCTUnwrap(item["addresses"] as? [String]),
                txt: txt
            )
            let expected = try XCTUnwrap(item["expected"] as? [String: Any])
            XCTAssertEqual(parsed?.deviceId, expected["device_id"] as? String)
            XCTAssertEqual(parsed?.name, expected["name"] as? String)
            XCTAssertEqual(parsed?.os, expected["os"] as? String)
            XCTAssertEqual(parsed?.port, UInt16(try XCTUnwrap(expected["port"] as? Int)))
            XCTAssertEqual(parsed?.addresses, expected["addresses"] as? [String])
        }

        let parseInvalid = try XCTUnwrap(root["parse_service_invalid"] as? [[String: Any]])
        for item in parseInvalid {
            let name = try XCTUnwrap(item["name"] as? String)
            let txt = convertTxtMap(try XCTUnwrap(item["txt"] as? [String: Any]))
            let parsed = DiscoveryCore.parseService(
                serviceName: try XCTUnwrap(item["service_name"] as? String),
                port: try XCTUnwrap(item["port"] as? Int),
                addresses: try XCTUnwrap(item["addresses"] as? [String]),
                txt: txt
            )
            XCTAssertNil(parsed, "Expected invalid service to be rejected: \(name)")
        }

        let truncCases = try XCTUnwrap(root["truncate_txt_name"] as? [[String: Any]])
        for item in truncCases {
            let input = try XCTUnwrap(item["input"] as? String)
            let expected = try XCTUnwrap(item["expected"] as? String)
            XCTAssertEqual(DiscoveryCore.truncateUTF8(input, maxBytes: DiscoveryCore.txtNameMaxBytes), expected)
        }
    }

    // MARK: - 7. filenames.json

    func testFilenamesVectors() throws {
        let root = try loadJSON("filenames.json")

        let deviceCases = try XCTUnwrap(root["is_device_name"] as? [[String: Any]])
        for item in deviceCases {
            let input = try XCTUnwrap(item["input"] as? String)
            let expected = try XCTUnwrap(item["expected"] as? Bool)
            XCTAssertEqual(Filenames.isDeviceName(input), expected, input)
        }

        let sanitizeCases = try XCTUnwrap(root["sanitize_filename"] as? [[String: Any]])
        for item in sanitizeCases {
            let input = try XCTUnwrap(item["input"] as? String)
            let expected = try XCTUnwrap(item["expected"] as? String)
            XCTAssertEqual(Filenames.sanitizeFilename(input), expected, input)
        }

        let relCases = try XCTUnwrap(root["sanitize_rel_path"] as? [[String: Any]])
        for item in relCases {
            let input = try XCTUnwrap(item["input"] as? String)
            let expected = try XCTUnwrap(item["expected"] as? String)
            let maxDepth = try XCTUnwrap(item["max_depth"] as? Int)
            XCTAssertEqual(Filenames.sanitizeRelPath(input, maxDepth: maxDepth), expected, input)
        }

        let fitCases = try XCTUnwrap(root["fit_and_fallback"] as? [[String: Any]])
        for item in fitCases {
            let input = try XCTUnwrap(item["input"] as? String)
            if let maxBytes = item["max_bytes"] as? Int, let expectedFit = item["fit"] as? String {
                XCTAssertEqual(try Filenames.fitFilename(input, maxBytes: maxBytes), expectedFit)
            }
            if let expectedFallback = item["fallback"] as? String {
                XCTAssertEqual(try Filenames.fallbackFilename(input), expectedFallback)
            }
        }

        let dedupeNames = try XCTUnwrap(root["dedupe_offer_names"] as? [String: Any])
        XCTAssertEqual(
            Filenames.dedupeOfferNames(try XCTUnwrap(dedupeNames["input"] as? [String])),
            try XCTUnwrap(dedupeNames["expected"] as? [String])
        )

        let dedupePaths = try XCTUnwrap(root["dedupe_offer_paths"] as? [String: Any])
        XCTAssertEqual(
            Filenames.dedupeOfferPaths(try XCTUnwrap(dedupePaths["input"] as? [String])),
            try XCTUnwrap(dedupePaths["expected"] as? [String])
        )

        let outValid = try XCTUnwrap(root["prepare_outgoing_valid"] as? [[String: Any]])
        for item in outValid {
            let expected = try XCTUnwrap(item["expected"] as? String)
            if let name = item["name"] as? String {
                XCTAssertEqual(try Filenames.prepareOutgoingName(name), expected)
            } else if let rel = item["rel_path"] as? String {
                XCTAssertEqual(try Filenames.prepareOutgoingRelPath(rel), expected)
            }
        }

        let outInvalid = try XCTUnwrap(root["prepare_outgoing_invalid"] as? [[String: Any]])
        for item in outInvalid {
            let input = try XCTUnwrap(item["input"] as? String)
            let kind = try XCTUnwrap(item["kind"] as? String)
            if kind == "name" {
                XCTAssertThrowsError(try Filenames.prepareOutgoingName(input))
            } else {
                XCTAssertThrowsError(try Filenames.prepareOutgoingRelPath(input))
            }
        }

        XCTAssertEqual(try Filenames.sanitizeRelativePath("photos/2026/a.jpg"), "photos/2026/a.jpg")
        XCTAssertThrowsError(try Filenames.sanitizeRelativePath("../secret.txt"))
        XCTAssertThrowsError(try Filenames.sanitizeRelativePath("/etc/passwd"))
        XCTAssertEqual(Filenames.sanitizeComponent("CON.txt"), "_CON.txt")
        XCTAssertEqual(Filenames.deduplicateName("a.txt", existing: ["a.txt", "a (1).txt"]), "a (2).txt")
    }

    // MARK: - 8. messages.json (đủ valid, invalid, wrong_connection_kind + strictInt64 + OfferAssembler)

    func testMessagesVectors() throws {
        let root = try loadJSON("messages.json")

        let valid = try XCTUnwrap(root["valid"] as? [[String: Any]])
        for item in valid {
            let name = try XCTUnwrap(item["name"] as? String)
            let expectedType = try XCTUnwrap(item["type"] as? String)
            let dict = try XCTUnwrap(item["dict"] as? [String: Any])
            let wireHex = try XCTUnwrap(item["wire_hex"] as? String)

            // 1. Giải mã trực tiếp từ byte trên dây `wire_hex`.
            let wire = try XCTUnwrap(TeleportCrypto.hexDecode(wireHex), name)
            let bodyLen = try Framing.decodeHeader(Data(wire.prefix(Framing.headerSize)))
            XCTAssertEqual(Framing.headerSize + bodyLen, wire.count, name)
            let bodyDict = try Framing.decodeBody(Data(wire.dropFirst(Framing.headerSize)))
            let msgFromWire = try TeleportMessage.fromDictionary(bodyDict)
            XCTAssertEqual(msgFromWire.typeName, expectedType, name)

            // 2. Giải mã từ `dict` và kiểm tra vòng lặp `toDictionary -> fromDictionary`.
            let msgFromDict = try TeleportMessage.fromDictionary(dict)
            XCTAssertEqual(msgFromWire, msgFromDict, name)
            let roundTripped = try TeleportMessage.fromDictionary(msgFromDict.toDictionary())
            XCTAssertEqual(roundTripped, msgFromDict, name)

            // 3. Kiểm tra luật loại kết nối (`connection_kind` / `has_client_cert`).
            if let kindRaw = item["connection_kind"] as? String,
               let kind = ConnectionKind(rawValue: kindRaw) {
                let hasCert = item["has_client_cert"] as? Bool
                try TeleportMessage.checkConnectionKind(msgFromDict, kind: kind, hasClientCert: hasCert)
            }
        }

        let invalid = try XCTUnwrap(root["invalid"] as? [[String: Any]])
        for item in invalid {
            let name = try XCTUnwrap(item["name"] as? String)
            let expectedError = try XCTUnwrap(item["error"] as? String)
            let dict = try XCTUnwrap(item["dict"] as? [String: Any])
            do {
                _ = try TeleportMessage.fromDictionary(dict)
                XCTFail("Expected error \(expectedError) for \(name)")
            } catch let err as MessageError {
                if expectedError == "UnknownMessageType" {
                    if case .unknownType = err {
                        // Đạt
                    } else {
                        XCTFail("Expected unknownType for \(name), got \(err)")
                    }
                } else {
                    if case .unknownType = err {
                        XCTFail("Expected MessageError (not unknownType) for \(name)")
                    }
                }
            }
        }

        let wrongKind = try XCTUnwrap(root["wrong_connection_kind"] as? [[String: Any]])
        for item in wrongKind {
            let name = try XCTUnwrap(item["name"] as? String)
            let dict = try XCTUnwrap(item["dict"] as? [String: Any])
            let msg = try TeleportMessage.fromDictionary(dict)
            let kindRaw = (item["connection_kind"] as? String) ?? "opening"
            let kind = try XCTUnwrap(ConnectionKind(rawValue: kindRaw))
            let hasCert = item["has_client_cert"] as? Bool
            XCTAssertThrowsError(
                try TeleportMessage.checkConnectionKind(msg, kind: kind, hasClientCert: hasCert),
                "Expected wrong_connection_kind error for \(name)"
            )
        }

        // Kiểm tra hồi quy strictInt64: từ chối số thực 1.0, Bool và bảo toàn số nguyên 2^53 - 1.
        let floatPing = try Framing.decodeBody(Data(#"{"type":"ping","t":1.0}"#.utf8))
        XCTAssertThrowsError(try TeleportMessage.fromDictionary(floatPing))
        let maxSafePing = try Framing.decodeBody(Data(#"{"type":"ping","t":9007199254740991}"#.utf8))
        XCTAssertEqual(try TeleportMessage.fromDictionary(maxSafePing), .ping(t: 9_007_199_254_740_991))

        // Kiểm tra OfferAssembler lắp ráp offer chia mảnh.
        var assembler = OfferAssembler()
        let tid = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
        let header = TeleportMessage.offer(
            transferId: tid,
            blockSize: Blocks.blockSize,
            files: [],
            totalFiles: 2,
            manifestChunks: 2
        )
        XCTAssertNil(try assembler.feed(header))
        let c0 = TeleportMessage.offerChunk(transferId: tid, chunkIndex: 0, files: [OfferFileEntry(name: "a.txt", size: 1, mtime: 0)])
        XCTAssertNil(try assembler.feed(c0))
        let c1 = TeleportMessage.offerChunk(transferId: tid, chunkIndex: 1, files: [OfferFileEntry(name: "b.txt", size: 2, mtime: 0)])
        let complete = try assembler.feed(c1)
        if case let .offer(assembledTid, bs, files, _, _, tf, mc) = complete {
            XCTAssertEqual(assembledTid, tid)
            XCTAssertEqual(bs, Blocks.blockSize)
            XCTAssertEqual(files.count, 2)
            XCTAssertNil(tf)
            XCTAssertNil(mc)
        } else {
            XCTFail("OfferAssembler failed to produce complete offer")
        }
    }

    // MARK: - 9. clipboard_fp.json

    func testClipboardVectors() throws {
        let root = try loadJSON("clipboard_fp.json")

        let normCases = try XCTUnwrap(root["normalize_text"] as? [[String: Any]])
        for item in normCases {
            let name = try XCTUnwrap(item["name"] as? String)
            let codepoints = (try XCTUnwrap(item["input_codepoints"] as? [NSNumber])).map(\.uint32Value)
            let expected = try XCTUnwrap(item["expected"] as? String)
            XCTAssertEqual(ClipboardCore.normalizeText(codepoints: codepoints), expected, name)
        }

        let textFps = try XCTUnwrap(root["text_fingerprints"] as? [[String: Any]])
        for item in textFps {
            let text = try XCTUnwrap(item["text"] as? String)
            let expected = try XCTUnwrap(item["sha256"] as? String)
            XCTAssertEqual(ClipboardCore.textFingerprint(text), expected)
        }

        let imgFp = try XCTUnwrap(root["image_fingerprint"] as? [String: Any])
        let pixels = try XCTUnwrap(TeleportCrypto.hexDecode(try XCTUnwrap(imgFp["pixels_hex"] as? String)))
        let computedImg = try ClipboardCore.imageFingerprint(
            width: try XCTUnwrap(imgFp["width"] as? Int),
            height: try XCTUnwrap(imgFp["height"] as? Int),
            pixelFormat: try XCTUnwrap(imgFp["pixel_format"] as? String),
            pixels: pixels
        )
        XCTAssertEqual(computedImg, imgFp["sha256"] as? String)

        let sensitiveCases = try XCTUnwrap(root["is_sensitive"] as? [[String: Any]])
        for item in sensitiveCases {
            let name = try XCTUnwrap(item["name"] as? String)
            let formats = try XCTUnwrap(item["formats"] as? [String])
            let expected = try XCTUnwrap(item["expected"] as? Bool)
            let rawDwords = (item["dword_values_hex"] as? [String: String]) ?? [:]
            var dwordValues: [String: Data] = [:]
            for (k, v) in rawDwords {
                if let decoded = TeleportCrypto.hexDecode(v) {
                    dwordValues[k] = decoded
                }
            }
            XCTAssertEqual(ClipboardCore.isSensitive(formats: formats, dwordValues: dwordValues), expected, name)
        }

        let splitCases = try XCTUnwrap(root["split_clip"] as? [[String: Any]])
        for item in splitCases {
            let name = try XCTUnwrap(item["name"] as? String)
            let clipId = try XCTUnwrap(item["clip_id"] as? String)
            let kind = try XCTUnwrap(item["kind"] as? String)
            let expectedChunks = try XCTUnwrap(item["chunks"] as? [[String: Any]])
            let actual: [TeleportMessage]
            if kind == "text" {
                actual = try ClipboardCore.splitTextClip(clipId: clipId, text: try XCTUnwrap(item["text"] as? String))
            } else {
                let pngData = try XCTUnwrap(TeleportCrypto.strictBase64Decode(try XCTUnwrap(item["png_base64"] as? String)))
                actual = try ClipboardCore.splitPngClip(clipId: clipId, pngData: pngData)
            }
            XCTAssertEqual(actual.count, expectedChunks.count, name)
            for (msg, expDict) in zip(actual, expectedChunks) {
                let expMsg = try TeleportMessage.fromDictionary(expDict)
                XCTAssertEqual(msg, expMsg, name)
            }
        }
    }

    // MARK: - 10. receipts.json

    func testReceiptsAndDeltaVectors() throws {
        let root = try loadJSON("receipts.json")

        let receiptVec = try XCTUnwrap(root["receipt"] as? [String: Any])
        let encodedUtf8 = try XCTUnwrap(receiptVec["encoded_json_utf8"] as? String)
        let expectedCanonicalHex = try XCTUnwrap(receiptVec["canonical_payload_hex"] as? String)
        let decoded = try SignedTransferReceipt.decode(from: Data(encodedUtf8.utf8))
        let canonical = try decoded.payload.canonicalPayloadBytes()
        XCTAssertEqual(TeleportCrypto.hexEncode(canonical), expectedCanonicalHex)

        let deltaVec = try XCTUnwrap(root["delta"] as? [String: Any])
        let sampleCases = try XCTUnwrap(deltaVec["sample_block_indices"] as? [[String: Any]])
        for item in sampleCases {
            let total = try XCTUnwrap(item["total_blocks"] as? Int)
            let expected = try XCTUnwrap(item["expected"] as? [Int])
            XCTAssertEqual(DeltaCore.sampleBlockIndices(totalBlocks: total), expected)
        }

        let batchCases = try XCTUnwrap(deltaVec["remaining_batches"] as? [[String: Any]])
        for item in batchCases {
            let total = try XCTUnwrap(item["total_blocks"] as? Int)
            let probed = try XCTUnwrap(item["probed"] as? [Int])
            let batchSize = try XCTUnwrap(item["batch_size"] as? Int)
            let expected = try XCTUnwrap(item["expected"] as? [[Int]])
            XCTAssertEqual(DeltaCore.remainingBatches(totalBlocks: total, probed: probed, batchSize: batchSize), expected)
        }

        let lookupCases = try XCTUnwrap(deltaVec["delta_lookup_key"] as? [[String: Any]])
        for item in lookupCases {
            let name = try XCTUnwrap(item["name"] as? String)
            let rel = try XCTUnwrap(item["rel_path"] as? String)
            let expected = try XCTUnwrap(item["expected"] as? String)
            XCTAssertEqual(DeltaCore.deltaLookupKey(name: name, relPath: rel), expected)
        }
    }

    private func convertTxtMap(_ raw: [String: Any]) -> [String: String?] {
        var out: [String: String?] = [:]
        for (k, v) in raw {
            if v is NSNull {
                out[k] = nil
            } else if let str = v as? String {
                out[k] = str
            }
        }
        return out
    }
}
