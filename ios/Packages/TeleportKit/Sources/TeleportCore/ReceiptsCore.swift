import CryptoKit
import Foundation

public enum ReceiptError: Error, Equatable, Sendable {
    case invalidJSON
    case unsupportedSchema(String)
    case invalidField(String)
    case sizeMismatch
}

/// Lõi biên lai truyền tệp ký số (`ReceiptsCore`, sans-IO thuần).
/// Lưu bằng chứng toàn vẹn (transferId, deviceId, danh sách file, tổng dung lượng, Merkle root từng tệp, chữ ký)
/// để người dùng kiểm chứng trực tiếp trong `ReceiptViewerSheet`.
public struct TransferReceipt: Codable, Equatable, Identifiable, Sendable {
    public var id: String { transferId }
    public let transferId: String
    public let peerDeviceId: String
    public let peerName: String
    public let isOutgoing: Bool
    public let fileNames: [String]
    public let totalBytes: Int64
    public let completedAt: TimeInterval
    public let contentDigestHex: String
    public let fileMerkleRoots: [String: String]
    public let signatureHex: String?

    public init(
        transferId: String,
        peerDeviceId: String,
        peerName: String,
        isOutgoing: Bool,
        fileNames: [String],
        totalBytes: Int64,
        completedAt: TimeInterval,
        contentDigestHex: String,
        fileMerkleRoots: [String: String] = [:],
        signatureHex: String? = nil
    ) {
        self.transferId = transferId
        self.peerDeviceId = peerDeviceId
        self.peerName = peerName
        self.isOutgoing = isOutgoing
        self.fileNames = fileNames
        self.totalBytes = totalBytes
        self.completedAt = completedAt
        self.contentDigestHex = contentDigestHex
        self.fileMerkleRoots = fileMerkleRoots
        self.signatureHex = signatureHex
    }

    /// Tính hàm băm chuẩn tắc (canonical digest) cơ bản để tương thích ngược.
    public static func computeDigestHex(
        transferId: String,
        peerDeviceId: String,
        fileNames: [String],
        totalBytes: Int64
    ) -> String {
        let canonical = "\(transferId)|\(peerDeviceId)|\(fileNames.sorted().joined(separator: ","))|\(totalBytes)"
        let digest = SHA256.hash(data: Data(canonical.utf8))
        return digest.map { String(format: "%02x", $0) }.joined()
    }

    /// Tính hàm băm chuẩn tắc ràng buộc cả danh sách Merkle root từng tệp đã xác minh.
    public static func computeDigestHex(
        transferId: String,
        peerDeviceId: String,
        fileNames: [String],
        totalBytes: Int64,
        fileMerkleRoots: [String: String]
    ) -> String {
        if fileMerkleRoots.isEmpty {
            return computeDigestHex(
                transferId: transferId,
                peerDeviceId: peerDeviceId,
                fileNames: fileNames,
                totalBytes: totalBytes
            )
        }
        let sortedRoots = fileMerkleRoots.keys.sorted().map { key in
            "\(key)=\(fileMerkleRoots[key, default: ""].lowercased())"
        }.joined(separator: ";")
        let canonical = "v2|\(transferId)|\(peerDeviceId)|\(fileNames.sorted().joined(separator: ","))|\(totalBytes)|\(sortedRoots)"
        let digest = SHA256.hash(data: Data(canonical.utf8))
        return digest.map { String(format: "%02x", $0) }.joined()
    }

    /// Payload byte dùng để ký ECDSA P-256 cho biên lai cục bộ.
    public static func localSignaturePayload(
        transferId: String,
        peerDeviceId: String,
        fileNames: [String],
        totalBytes: Int64,
        fileMerkleRoots: [String: String]
    ) -> Data {
        let digest = computeDigestHex(
            transferId: transferId,
            peerDeviceId: peerDeviceId,
            fileNames: fileNames,
            totalBytes: totalBytes,
            fileMerkleRoots: fileMerkleRoots
        )
        return Data("teleport-local-receipt-v1\n\(digest)".utf8)
    }

    /// Đối chiếu `contentDigestHex` đã lưu với hàm băm chuẩn tắc tính lại từ siêu dữ liệu + Merkle root.
    public var isCanonicalDigestValid: Bool {
        guard TeleportCrypto.isLowercaseHex(contentDigestHex.lowercased(), exactLength: 64) else {
            return false
        }
        let expected = Self.computeDigestHex(
            transferId: transferId,
            peerDeviceId: peerDeviceId,
            fileNames: fileNames,
            totalBytes: totalBytes,
            fileMerkleRoots: fileMerkleRoots
        )
        return TeleportCrypto.constantTimeEqual(expected, contentDigestHex.lowercased())
    }
}

// MARK: - Biên lai ký số giao thức v1 (`teleport-receipt-v1`, khớp `tests/vectors/protocol_v1/receipts.json`)

public struct SignedReceiptFile: Equatable, Sendable {
    public let name: String
    public let size: Int64
    public let merkleRoot: String

    public init(name: String, size: Int64, merkleRoot: String) {
        self.name = name
        self.size = size
        self.merkleRoot = merkleRoot
    }
}

public struct SignedReceiptPayload: Equatable, Sendable {
    public static let schemaName = "teleport-receipt-v1"

    public let schema: String
    public let transferId: String
    public let direction: String
    public let completedAt: String
    public let signerDeviceId: String
    public let signerFingerprint: String
    public let peerDeviceId: String
    public let peerName: String
    public let totalBytes: Int64
    public let files: [SignedReceiptFile]

    public init(
        schema: String = SignedReceiptPayload.schemaName,
        transferId: String,
        direction: String,
        completedAt: String,
        signerDeviceId: String,
        signerFingerprint: String,
        peerDeviceId: String,
        peerName: String,
        totalBytes: Int64,
        files: [SignedReceiptFile]
    ) {
        self.schema = schema
        self.transferId = transferId
        self.direction = direction
        self.completedAt = completedAt
        self.signerDeviceId = signerDeviceId
        self.signerFingerprint = signerFingerprint
        self.peerDeviceId = peerDeviceId
        self.peerName = peerName
        self.totalBytes = totalBytes
        self.files = files
    }

    /// Chuỗi byte chuẩn tắc đầu vào cho chữ ký ECDSA P-256 (khớp `canonical_payload_hex` trong `receipts.json`).
    public func canonicalPayloadBytes() throws -> Data {
        let dict: [String: Any] = [
            "schema": schema,
            "transfer_id": transferId,
            "direction": direction,
            "completed_at": completedAt,
            "signer_device_id": signerDeviceId,
            "signer_fingerprint": signerFingerprint,
            "peer_device_id": peerDeviceId,
            "peer_name": peerName,
            "total_bytes": totalBytes,
            "files": files.map { f -> [String: Any] in
                [
                    "name": f.name,
                    "size": f.size,
                    "merkle_root": f.merkleRoot,
                ]
            },
        ]
        let body = try JSONSerialization.data(
            withJSONObject: dict,
            options: [.sortedKeys, .withoutEscapingSlashes]
        )
        var out = Data("\(SignedReceiptPayload.schemaName)\n".utf8)
        out.append(body)
        return out
    }
}

public struct SignedTransferReceipt: Equatable, Sendable {
    public let payload: SignedReceiptPayload
    public let signerCertPem: String
    public let signatureHex: String

    public init(payload: SignedReceiptPayload, signerCertPem: String, signatureHex: String) {
        self.payload = payload
        self.signerCertPem = signerCertPem
        self.signatureHex = signatureHex
    }

    public static func decode(from data: Data) throws -> SignedTransferReceipt {
        guard let rawObj = try? JSONSerialization.jsonObject(with: data, options: []),
              let doc = rawObj as? [String: Any] else {
            throw ReceiptError.invalidJSON
        }
        guard let schema = doc["schema"] as? String else {
            throw ReceiptError.invalidField("schema")
        }
        guard schema == SignedReceiptPayload.schemaName else {
            throw ReceiptError.unsupportedSchema(schema)
        }
        guard let transferId = doc["transfer_id"] as? String,
              TeleportCrypto.isLowercaseHex(transferId, exactLength: 32) else {
            throw ReceiptError.invalidField("transfer_id")
        }
        guard let direction = doc["direction"] as? String,
              direction == "send" || direction == "receive" else {
            throw ReceiptError.invalidField("direction")
        }
        guard let completedAt = doc["completed_at"] as? String, !completedAt.isEmpty else {
            throw ReceiptError.invalidField("completed_at")
        }
        guard let signerDeviceId = doc["signer_device_id"] as? String,
              TeleportCrypto.isLowercaseHex(signerDeviceId, exactLength: 32) else {
            throw ReceiptError.invalidField("signer_device_id")
        }
        guard let signerFp = doc["signer_fingerprint"] as? String,
              TeleportCrypto.isLowercaseHex(signerFp, exactLength: 64) else {
            throw ReceiptError.invalidField("signer_fingerprint")
        }
        guard let peerDeviceId = doc["peer_device_id"] as? String,
              TeleportCrypto.isLowercaseHex(peerDeviceId, exactLength: 32) else {
            throw ReceiptError.invalidField("peer_device_id")
        }
        guard let peerName = doc["peer_name"] as? String, !peerName.isEmpty else {
            throw ReceiptError.invalidField("peer_name")
        }
        let totalBytes = try TeleportMessage.strictInt64(doc, "total_bytes")
        guard totalBytes >= 0 else {
            throw ReceiptError.invalidField("total_bytes")
        }
        guard let rawFiles = doc["files"] as? [[String: Any]] else {
            throw ReceiptError.invalidField("files")
        }
        var files: [SignedReceiptFile] = []
        files.reserveCapacity(rawFiles.count)
        var sumBytes: Int64 = 0
        for item in rawFiles {
            guard let name = item["name"] as? String, !name.isEmpty, !name.contains("\\") else {
                throw ReceiptError.invalidField("files.name")
            }
            let size = try TeleportMessage.strictInt64(item, "size")
            guard size >= 0 else { throw ReceiptError.invalidField("files.size") }
            guard let root = item["merkle_root"] as? String,
                  TeleportCrypto.isLowercaseHex(root, exactLength: 64) else {
                throw ReceiptError.invalidField("files.merkle_root")
            }
            sumBytes += size
            files.append(SignedReceiptFile(name: name, size: size, merkleRoot: root))
        }
        guard sumBytes == totalBytes else {
            throw ReceiptError.sizeMismatch
        }
        guard let certPem = doc["signer_cert_pem"] as? String, !certPem.isEmpty else {
            throw ReceiptError.invalidField("signer_cert_pem")
        }
        guard let sigHex = doc["signature_hex"] as? String,
              TeleportCrypto.isLowercaseHex(sigHex, exactLength: 128) else {
            throw ReceiptError.invalidField("signature_hex")
        }
        let payload = SignedReceiptPayload(
            schema: schema,
            transferId: transferId,
            direction: direction,
            completedAt: completedAt,
            signerDeviceId: signerDeviceId,
            signerFingerprint: signerFp,
            peerDeviceId: peerDeviceId,
            peerName: peerName,
            totalBytes: totalBytes,
            files: files
        )
        return SignedTransferReceipt(payload: payload, signerCertPem: certPem, signatureHex: sigHex)
    }
}

// MARK: - Lõi Smart Delta (sans-IO, khớp `tests/vectors/protocol_v1/receipts.json["delta"]`)

public enum DeltaCore {
    public static let deltaBatchSize = 128
    public static let deltaSampleThreshold = 4

    public static func sampleBlockIndices(totalBlocks: Int) -> [Int] {
        guard totalBlocks > 0 else { return [] }
        if totalBlocks <= deltaSampleThreshold {
            return Array(0..<totalBlocks)
        }
        let last = totalBlocks - 1
        var out: [Int] = []
        out.reserveCapacity(deltaSampleThreshold)
        for i in 0..<deltaSampleThreshold {
            let idx = (i * last) / (deltaSampleThreshold - 1)
            if out.last != idx {
                out.append(idx)
            }
        }
        return out
    }

    public static func remainingBatches(
        totalBlocks: Int,
        probed: [Int],
        batchSize: Int = deltaBatchSize
    ) -> [[Int]] {
        guard totalBlocks > 0, batchSize > 0 else { return [] }
        let probedSet = Set(probed)
        var remaining: [Int] = []
        remaining.reserveCapacity(max(0, totalBlocks - probedSet.count))
        for i in 0..<totalBlocks where !probedSet.contains(i) {
            remaining.append(i)
        }
        var batches: [[Int]] = []
        var offset = 0
        while offset < remaining.count {
            let end = min(offset + batchSize, remaining.count)
            batches.append(Array(remaining[offset..<end]))
            offset = end
        }
        return batches
    }

    public static func deltaLookupKey(name: String, relPath: String) -> String {
        if !relPath.isEmpty {
            return Filenames.sanitizeRelPath(relPath)
        }
        return Filenames.sanitizeFilename(name)
    }
}
