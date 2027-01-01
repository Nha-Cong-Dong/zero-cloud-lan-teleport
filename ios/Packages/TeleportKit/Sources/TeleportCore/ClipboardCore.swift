import Foundation

/// Lõi xử lý đồng bộ bộ nhớ tạm (`ClipboardCore`, sans-IO thuần) khớp đặc tả giao thức.
public enum ClipboardCore {
    /// Giới hạn tối đa một mục bộ nhớ tạm văn bản (256 KiB) và ảnh (16 MiB).
    public static let maxTextBytes = 256 * 1024
    public static let maxImageBytes = 16 * 1024 * 1024

    public enum PayloadKind: String, Codable, Sendable {
        case text = "text/plain"
        case png = "image/png"
    }

    public struct ClipboardPayload: Codable, Equatable, Sendable {
        public let id: String
        public let kind: PayloadKind
        public let data: Data
        public let timestamp: TimeInterval

        public init(
            id: String = UUID().uuidString,
            kind: PayloadKind,
            data: Data,
            timestamp: TimeInterval = Date().timeIntervalSince1970
        ) {
            self.id = id
            self.kind = kind
            self.data = data
            self.timestamp = timestamp
        }
    }

    public static func validate(_ payload: ClipboardPayload) -> Bool {
        guard !payload.data.isEmpty else { return false }
        switch payload.kind {
        case .text:
            return payload.data.count <= maxTextBytes
        case .png:
            return payload.data.count <= maxImageBytes
        }
    }
}
