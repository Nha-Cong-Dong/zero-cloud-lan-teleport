import Foundation

public enum FramingError: Error, Equatable, Sendable {
    case invalidHeaderLength
    case messageTooLarge(length: Int, maxSize: Int)
    case invalidUTF8
    case utf8BOMNotAllowed
    case invalidJSON
    case rootMustBeObject
    case maxDepthExceeded(maxDepth: Int)
}

/// Đóng khung JSON trên dây của giao thức Teleport: `[uint32 big-endian][UTF-8 JSON]`.
public enum Framing {
    public static let headerSize = 4
    public static let maxMessageSize = 1_048_576
    public static let maxPairingMessageSize = 16_384
    public static let maxJSONDepth = 64

    /// Đọc độ dài 4 byte big-endian và kiểm tra giới hạn kích thước trước khi đọc thân.
    public static func decodeHeader(_ header: Data, maxSize: Int = maxMessageSize) throws -> Int {
        guard header.count == headerSize else {
            throw FramingError.invalidHeaderLength
        }
        let length = (Int(header[header.startIndex]) << 24)
            | (Int(header[header.startIndex + 1]) << 16)
            | (Int(header[header.startIndex + 2]) << 8)
            | Int(header[header.startIndex + 3])
        if length <= 0 || length > maxSize {
            throw FramingError.messageTooLarge(length: length, maxSize: maxSize)
        }
        return length
    }

    /// Mã hóa đối tượng JSON thành khung `[uint32 big-endian][UTF-8 JSON]`.
    public static func encodeFrame(_ object: [String: Any], maxSize: Int = maxMessageSize) throws -> Data {
        let body = try JSONSerialization.data(
            withJSONObject: object,
            options: [.sortedKeys, .withoutEscapingSlashes]
        )
        guard body.count <= maxSize else {
            throw FramingError.messageTooLarge(length: body.count, maxSize: maxSize)
        }
        var frame = Data(capacity: headerSize + body.count)
        let len = UInt32(body.count).bigEndian
        withUnsafeBytes(of: len) { frame.append(contentsOf: $0) }
        frame.append(body)
        return frame
    }

    /// Giải mã thân UTF-8 JSON chặt: cấm UTF-8 BOM, kiểm tra độ sâu lồng tối đa 64 cấp,
    /// và bắt buộc gốc JSON là một object `{...}`.
    public static func decodeBody(_ body: Data, maxSize: Int = maxMessageSize) throws -> [String: Any] {
        guard !body.isEmpty, body.count <= maxSize else {
            throw FramingError.messageTooLarge(length: body.count, maxSize: maxSize)
        }
        // Cấm UTF-8 BOM (EF BB BF).
        if body.count >= 3,
           body[body.startIndex] == 0xEF,
           body[body.startIndex + 1] == 0xBB,
           body[body.startIndex + 2] == 0xBF {
            throw FramingError.utf8BOMNotAllowed
        }
        // Kiểm tra UTF-8 hợp lệ nghiêm ngặt (String(data:encoding:) có thể cho qua một số ca, dùng UTF8 decoding).
        guard validateStrictUTF8(body) else {
            throw FramingError.invalidUTF8
        }
        try checkJSONDepth(body, maxDepth: maxJSONDepth)
        let parsed: Any
        do {
            parsed = try JSONSerialization.jsonObject(with: body, options: [])
        } catch {
            throw FramingError.invalidJSON
        }
        guard let dict = parsed as? [String: Any] else {
            throw FramingError.rootMustBeObject
        }
        return dict
    }

    /// Kiểm tra độ sâu lồng tối đa của cấu trúc JSON mà không cần đệ quy sâu trên stack.
    public static func checkJSONDepth(_ data: Data, maxDepth: Int = maxJSONDepth) throws {
        var depth = 0
        var inString = false
        var escaped = false
        for byte in data {
            if inString {
                if escaped {
                    escaped = false
                } else if byte == 0x5C { // '\'
                    escaped = true
                } else if byte == 0x22 { // '"'
                    inString = false
                }
                continue
            }
            switch byte {
            case 0x22: // '"'
                inString = true
            case 0x7B, 0x5B: // '{', '['
                depth += 1
                if depth > maxDepth {
                    throw FramingError.maxDepthExceeded(maxDepth: maxDepth)
                }
            case 0x7D, 0x5D: // '}', ']'
                depth = max(0, depth - 1)
            default:
                break
            }
        }
    }

    private static func validateStrictUTF8(_ data: Data) -> Bool {
        var iterator = data.makeIterator()
        var decoder = UTF8()
        while true {
            switch decoder.decode(&iterator) {
            case .scalarValue:
                continue
            case .emptyInput:
                return true
            case .error:
                return false
            }
        }
    }
}
