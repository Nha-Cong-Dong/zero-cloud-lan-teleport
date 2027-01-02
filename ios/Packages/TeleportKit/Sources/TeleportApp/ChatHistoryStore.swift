import Foundation

public enum TransferDirection: String, Codable, Sendable {
    case outgoing
    case incoming
}

public enum TransferStatus: String, Codable, Sendable {
    case queued
    case pendingOffer
    case transferring
    case paused
    case completed
    case rejected
    case cancelled
    case failed
}

public struct ChatItem: Codable, Equatable, Identifiable, Sendable {
    public let id: String
    public let deviceId: String
    public let timestamp: TimeInterval
    public let isOutgoing: Bool
    public var text: String?
    public var transferId: String?
    public var fileNames: [String]
    public var totalBytes: Int64
    public var transferredBytes: Int64
    public var speedBytesPerSec: Double
    public var status: TransferStatus?
    public var savedFilePaths: [String]
    /// Merkle root đã xác minh cho từng tệp (khóa là đường dẫn hiển thị hoặc chỉ số) để kiểm chứng biên lai thật.
    public var fileMerkleRoots: [String: String]
    /// Hàm băm biên nhận kỳ vọng ghi nhận tại thời điểm hoàn tất lượt truyền.
    public var expectedDigestHex: String?
    /// Chữ ký ECDSA P-256 (128 hex) của khóa danh tính cục bộ trên payload biên lai.
    public var receiptSignatureHex: String?

    public init(
        id: String = UUID().uuidString,
        deviceId: String,
        timestamp: TimeInterval = Date().timeIntervalSince1970,
        isOutgoing: Bool,
        text: String? = nil,
        transferId: String? = nil,
        fileNames: [String] = [],
        totalBytes: Int64 = 0,
        transferredBytes: Int64 = 0,
        speedBytesPerSec: Double = 0,
        status: TransferStatus? = nil,
        savedFilePaths: [String] = [],
        fileMerkleRoots: [String: String] = [:],
        expectedDigestHex: String? = nil,
        receiptSignatureHex: String? = nil
    ) {
        self.id = id
        self.deviceId = deviceId
        self.timestamp = timestamp
        self.isOutgoing = isOutgoing
        self.text = text
        self.transferId = transferId
        self.fileNames = fileNames
        self.totalBytes = totalBytes
        self.transferredBytes = transferredBytes
        self.speedBytesPerSec = speedBytesPerSec
        self.status = status
        self.savedFilePaths = savedFilePaths
        self.fileMerkleRoots = fileMerkleRoots
        self.expectedDigestHex = expectedDigestHex
        self.receiptSignatureHex = receiptSignatureHex
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        deviceId = try c.decode(String.self, forKey: .deviceId)
        timestamp = try c.decode(TimeInterval.self, forKey: .timestamp)
        isOutgoing = try c.decode(Bool.self, forKey: .isOutgoing)
        text = try c.decodeIfPresent(String.self, forKey: .text)
        transferId = try c.decodeIfPresent(String.self, forKey: .transferId)
        fileNames = try c.decodeIfPresent([String].self, forKey: .fileNames) ?? []
        totalBytes = try c.decodeIfPresent(Int64.self, forKey: .totalBytes) ?? 0
        transferredBytes = try c.decodeIfPresent(Int64.self, forKey: .transferredBytes) ?? 0
        speedBytesPerSec = try c.decodeIfPresent(Double.self, forKey: .speedBytesPerSec) ?? 0
        status = try c.decodeIfPresent(TransferStatus.self, forKey: .status)
        savedFilePaths = try c.decodeIfPresent([String].self, forKey: .savedFilePaths) ?? []
        fileMerkleRoots = try c.decodeIfPresent([String: String].self, forKey: .fileMerkleRoots) ?? [:]
        expectedDigestHex = try c.decodeIfPresent(String.self, forKey: .expectedDigestHex)
        receiptSignatureHex = try c.decodeIfPresent(String.self, forKey: .receiptSignatureHex)
    }
}

public actor ChatHistoryStore {
    private let fileURL: URL
    private var itemsByDevice: [String: [ChatItem]] = [:]
    private var dirty: Bool = false

    public init(fileURL: URL) {
        self.fileURL = fileURL
        if let data = try? Data(contentsOf: fileURL),
           let decoded = try? JSONDecoder().decode([String: [ChatItem]].self, from: data) {
            self.itemsByDevice = decoded
        }
    }

    public func items(for deviceId: String) -> [ChatItem] {
        itemsByDevice[deviceId] ?? []
    }

    public func append(_ item: ChatItem) {
        var list = itemsByDevice[item.deviceId] ?? []
        list.append(item)
        if list.count > 500 {
            list.removeFirst(list.count - 500)
        }
        itemsByDevice[item.deviceId] = list
        persist()
    }

    /// Cập nhật mục truyền tệp; đặt `persist = false` cho các nhịp cập nhật tiến độ liên tục để tiết lưu ghi đĩa.
    public func updateTransfer(
        deviceId: String,
        transferId: String,
        persist shouldPersist: Bool = true,
        mutate: (inout ChatItem) -> Void
    ) {
        guard var list = itemsByDevice[deviceId],
              let idx = list.firstIndex(where: { $0.transferId == transferId }) else {
            return
        }
        mutate(&list[idx])
        itemsByDevice[deviceId] = list
        if shouldPersist {
            persist()
        } else {
            dirty = true
        }
    }

    public func flush() {
        guard dirty else { return }
        persist()
    }

    public func deleteItem(deviceId: String, itemId: String) {
        guard var list = itemsByDevice[deviceId] else { return }
        list.removeAll { $0.id == itemId }
        itemsByDevice[deviceId] = list
        persist()
    }

    public func clear(deviceId: String) {
        itemsByDevice.removeValue(forKey: deviceId)
        persist()
    }

    public func clearAll() {
        itemsByDevice.removeAll()
        persist()
    }

    private func persist() {
        dirty = false
        try? FileManager.default.createDirectory(
            at: fileURL.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        let encoder = JSONEncoder()
        if let data = try? encoder.encode(itemsByDevice) {
            try? data.write(to: fileURL, options: .atomic)
        }
    }
}
