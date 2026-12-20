import CryptoKit
import Foundation

/// Tiện ích hex, SHA-256 và Base64 chuẩn RFC 4648 (yêu cầu đệm `=` và bit đệm bằng 0).
public enum TeleportCrypto {
    public static func sha256(_ data: Data) -> Data {
        Data(SHA256.hash(data: data))
    }

    public static func sha256Hex(_ data: Data) -> String {
        hexEncode(sha256(data))
    }

    public static func hexEncode(_ data: Data) -> String {
        let table: [UInt8] = Array("0123456789abcdef".utf8)
        var out = [UInt8]()
        out.reserveCapacity(data.count * 2)
        for byte in data {
            out.append(table[Int(byte >> 4)])
            out.append(table[Int(byte & 0x0F)])
        }
        return String(decoding: out, as: UTF8.self)
    }

    public static func hexDecode(_ hex: String) -> Data? {
        let bytes = Array(hex.utf8)
        guard bytes.count % 2 == 0 else { return nil }
        var out = Data(capacity: bytes.count / 2)
        var i = 0
        while i < bytes.count {
            guard let hi = nibble(bytes[i]), let lo = nibble(bytes[i + 1]) else {
                return nil
            }
            out.append((hi << 4) | lo)
            i += 2
        }
        return out
    }

    public static func isLowercaseHex(_ value: String, exactLength: Int) -> Bool {
        guard value.utf8.count == exactLength else { return false }
        for b in value.utf8 {
            let isDigit = b >= 48 && b <= 57
            let isLowerHex = b >= 97 && b <= 102
            if !isDigit && !isLowerHex { return false }
        }
        return true
    }

    /// So sánh hằng thời gian để chống tấn công kênh phụ thời gian.
    public static func constantTimeEqual(_ lhs: Data, _ rhs: Data) -> Bool {
        guard lhs.count == rhs.count else { return false }
        var diff: UInt8 = 0
        for (a, b) in zip(lhs, rhs) {
            diff |= (a ^ b)
        }
        return diff == 0
    }

    public static func constantTimeEqual(_ lhs: String, _ rhs: String) -> Bool {
        constantTimeEqual(Data(lhs.utf8), Data(rhs.utf8))
    }

    /// Giải mã Base64 chuẩn RFC 4648 chặt: từ chối khoảng trắng, thiếu dấu đệm `=`,
    /// ký tự ngoài bảng hoặc bit đệm khác 0 (non-canonical base64).
    public static func strictBase64Decode(_ input: String) -> Data? {
        let bytes = Array(input.utf8)
        if bytes.isEmpty { return Data() }
        guard bytes.count % 4 == 0 else { return nil }
        for b in bytes {
            let valid = (b >= 65 && b <= 90) || (b >= 97 && b <= 122) || (b >= 48 && b <= 57)
                || b == 43 || b == 47 || b == 61
            if !valid { return nil }
        }
        guard let decoded = Data(base64Encoded: input) else { return nil }
        // Kiểm tra tính chính tắc (canonical): mã hóa ngược lại phải khớp tuyệt đối.
        guard decoded.base64EncodedString() == input else { return nil }
        return decoded
    }

    public static func strictBase64Encode(_ data: Data) -> String {
        data.base64EncodedString()
    }

    private static func nibble(_ byte: UInt8) -> UInt8? {
        switch byte {
        case 48...57: return byte - 48
        case 97...102: return byte - 87
        case 65...70: return byte - 55
        default: return nil
        }
    }
}
