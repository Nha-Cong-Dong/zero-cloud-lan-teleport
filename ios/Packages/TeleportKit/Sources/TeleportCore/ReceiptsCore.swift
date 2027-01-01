import CryptoKit
import Foundation

/// Lõi biên lai truyền tệp ký số (`ReceiptsCore`, sans-IO thuần).
/// Lưu bằng chứng toàn vẹn (transferId, deviceId, danh sách file, tổng dung lượng, Merkle root, SHA-256)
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

    public init(
        transferId: String,
        peerDeviceId: String,
        peerName: String,
        isOutgoing: Bool,
        fileNames: [String],
        totalBytes: Int64,
        completedAt: TimeInterval,
        contentDigestHex: String
    ) {
        self.transferId = transferId
        self.peerDeviceId = peerDeviceId
        self.peerName = peerName
        self.isOutgoing = isOutgoing
        self.fileNames = fileNames
        self.totalBytes = totalBytes
        self.completedAt = completedAt
        self.contentDigestHex = contentDigestHex
    }

    /// Tính hàm băm chuẩn tắc (canonical digest) để đối chiếu biên lai giữa hai đầu.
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

    public var isCanonicalDigestValid: Bool {
        let expected = Self.computeDigestHex(
            transferId: transferId,
            peerDeviceId: peerDeviceId,
            fileNames: fileNames,
            totalBytes: totalBytes
        )
        return expected == contentDigestHex.lowercased()
    }
}
