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
        savedFilePaths: [String] = []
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
    }
}

public actor ChatHistoryStore {
    private let fileURL: URL
    private var itemsByDevice: [String: [ChatItem]] = [:]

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

    public func updateTransfer(
        deviceId: String,
        transferId: String,
        mutate: (inout ChatItem) -> Void
    ) {
        guard var list = itemsByDevice[deviceId],
              let idx = list.firstIndex(where: { $0.transferId == transferId }) else {
            return
        }
        mutate(&list[idx])
        itemsByDevice[deviceId] = list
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
