import Foundation

public enum ClipboardError: Error, Equatable, Sendable {
    case emptyContent
    case tooLarge
    case invalidPNG
    case invalidDimensions
    case invalidPixelFormat
}

/// Lõi xử lý đồng bộ bộ nhớ tạm (`ClipboardCore`, sans-IO thuần) khớp đặc tả `protocol.md` mục 3.3
/// và bộ vector `tests/vectors/protocol_v1/clipboard_fp.json`.
public enum ClipboardCore {
    /// Giới hạn cục bộ cho payload đơn giản.
    public static let maxTextBytes = 256 * 1024
    public static let maxImageBytes = 16 * 1024 * 1024

    /// Hằng số giao thức trên dây (`clipboard_fp.json`).
    public static let protocolMaxTextBytes = 1_048_576
    public static let protocolMaxPngBytes = 10_485_760
    public static let maxClipMessageSize = 786_432
    public static let pngFragmentBytes = 524_288
    public static let maxImageSide = 8192

    private static let pngSignature = Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
    private static let imageFingerprintPrefix = Data("teleport-image-v1\0".utf8)
    private static let sensitivePresenceFormats: Set<String> = [
        "excludeclipboardcontentfrommonitorprocessing",
        "org.nspasteboard.concealedtype",
        "x-kde-passwordmanagerhint",
    ]
    private static let sensitiveDwordZeroFormats: Set<String> = [
        "canincludeinclipboardhistory",
        "canuploadtocloudclipboard",
    ]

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

    /// Chuẩn hóa chuỗi mã điểm Unicode (gồm cả cặp surrogate UTF-16 và surrogate lẻ) theo `protocol.md` mục 3.3.
    public static func normalizeText(codepoints: [UInt32]) -> String {
        var scalars: [UnicodeScalar] = []
        scalars.reserveCapacity(codepoints.count)
        var i = 0
        while i < codepoints.count {
            let cp = codepoints[i]
            if cp >= 0xD800 && cp <= 0xDBFF,
               i + 1 < codepoints.count,
               codepoints[i + 1] >= 0xDC00 && codepoints[i + 1] <= 0xDFFF {
                let combined = 0x10000 + ((cp - 0xD800) << 10) + (codepoints[i + 1] - 0xDC00)
                if let scalar = UnicodeScalar(combined) {
                    scalars.append(scalar)
                }
                i += 2
                continue
            }
            if cp >= 0xD800 && cp <= 0xDFFF {
                scalars.append(UnicodeScalar(0xFFFD)!)
                i += 1
                continue
            }
            if let scalar = UnicodeScalar(cp) {
                scalars.append(scalar)
            } else {
                scalars.append(UnicodeScalar(0xFFFD)!)
            }
            i += 1
        }
        return normalizeText(String(String.UnicodeScalarView(scalars)))
    }

    /// Chuẩn hóa `\r\n` -> `\n`, giữ nguyên `\r` đơn lẻ (không lũy đẳng với `\r\r\n`).
    public static func normalizeText(_ text: String) -> String {
        var out: [UnicodeScalar] = []
        let scalars = Array(text.unicodeScalars)
        out.reserveCapacity(scalars.count)
        var i = 0
        while i < scalars.count {
            if scalars[i].value == 0x0D, i + 1 < scalars.count, scalars[i + 1].value == 0x0A {
                out.append(UnicodeScalar(0x0A)!)
                i += 2
            } else {
                out.append(scalars[i])
                i += 1
            }
        }
        return String(String.UnicodeScalarView(out))
    }

    /// SHA-256 hex của văn bản sau chuẩn hóa UTF-8 (khớp `text_fingerprints` trong `clipboard_fp.json`).
    public static func textFingerprint(_ text: String) -> String {
        TeleportCrypto.sha256Hex(Data(normalizeText(text).utf8))
    }

    /// Fingerprint ảnh theo dữ liệu pixel thô (khớp `image_fingerprint` trong `clipboard_fp.json`).
    public static func imageFingerprint(
        width: Int,
        height: Int,
        pixelFormat: String,
        pixels: Data
    ) throws -> String {
        guard width >= 1, width <= maxImageSide, height >= 1, height <= maxImageSide else {
            throw ClipboardError.invalidDimensions
        }
        guard !pixelFormat.isEmpty,
              pixelFormat.utf8.allSatisfy({ $0 < 128 && $0 != 0 }) else {
            throw ClipboardError.invalidPixelFormat
        }
        var payload = Data(capacity: imageFingerprintPrefix.count + 8 + pixelFormat.utf8.count + 1 + pixels.count)
        payload.append(imageFingerprintPrefix)
        var wBE = UInt32(width).bigEndian
        var hBE = UInt32(height).bigEndian
        withUnsafeBytes(of: &wBE) { payload.append(contentsOf: $0) }
        withUnsafeBytes(of: &hBE) { payload.append(contentsOf: $0) }
        payload.append(contentsOf: pixelFormat.utf8)
        payload.append(0)
        payload.append(pixels)
        return TeleportCrypto.sha256Hex(payload)
    }

    /// Chia clip văn bản thành các message `clipboard` vừa khung 768 KiB.
    public static func splitTextClip(clipId: String, text: String) throws -> [TeleportMessage] {
        let normalized = normalizeText(text)
        let raw = Data(normalized.utf8)
        guard !raw.isEmpty else { throw ClipboardError.emptyContent }
        guard raw.count <= protocolMaxTextBytes else { throw ClipboardError.tooLarge }
        let sha = TeleportCrypto.sha256Hex(raw)
        let budget = maxClipMessageSize - 1024
        var pieces: [String] = []
        var currentScalars: [UnicodeScalar] = []
        var currentCost = 0
        for scalar in normalized.unicodeScalars {
            let cost = jsonEncodedScalarCost(scalar)
            if !currentScalars.isEmpty && currentCost + cost > budget {
                pieces.append(String(String.UnicodeScalarView(currentScalars)))
                currentScalars.removeAll(keepingCapacity: true)
                currentCost = 0
            }
            currentScalars.append(scalar)
            currentCost += cost
        }
        if !currentScalars.isEmpty {
            pieces.append(String(String.UnicodeScalarView(currentScalars)))
        }
        let totalCount = Int64(pieces.count)
        return pieces.enumerated().map { idx, piece in
            TeleportMessage.clipboard(
                clipId: clipId,
                kind: "text",
                sha256: sha,
                total: Int64(raw.count),
                index: Int64(idx),
                count: totalCount,
                data: piece
            )
        }
    }

    /// Chia clip ảnh PNG thành các message `clipboard` (mỗi mảnh tối đa 512 KiB thô).
    public static func splitPngClip(clipId: String, pngData: Data) throws -> [TeleportMessage] {
        guard !pngData.isEmpty else { throw ClipboardError.emptyContent }
        guard pngData.count <= protocolMaxPngBytes else { throw ClipboardError.tooLarge }
        guard pngData.prefix(pngSignature.count) == pngSignature else {
            throw ClipboardError.invalidPNG
        }
        let sha = TeleportCrypto.sha256Hex(pngData)
        var pieces: [String] = []
        var offset = pngData.startIndex
        while offset < pngData.endIndex {
            let end = min(offset + pngFragmentBytes, pngData.endIndex)
            pieces.append(TeleportCrypto.strictBase64Encode(Data(pngData[offset..<end])))
            offset = end
        }
        let totalCount = Int64(pieces.count)
        return pieces.enumerated().map { idx, piece in
            TeleportMessage.clipboard(
                clipId: clipId,
                kind: "image/png",
                sha256: sha,
                total: Int64(pngData.count),
                index: Int64(idx),
                count: totalCount,
                data: piece
            )
        }
    }

    /// Kiểm tra định dạng nhạy cảm từ trình quản lý mật khẩu (không đồng bộ ra LAN).
    public static func isSensitive(formats: [String], dwordValues: [String: Data]) -> Bool {
        var dwordNames: [String] = []
        for name in formats {
            let root = normalizedFormatRoot(name)
            if sensitivePresenceFormats.contains(root) {
                return true
            }
            if sensitiveDwordZeroFormats.contains(root) {
                dwordNames.append(name)
            }
        }
        for name in dwordNames {
            guard let raw = dwordValues[name], raw.count >= 4 else {
                return true
            }
            let b = raw.startIndex
            let value = UInt32(raw[b])
                | (UInt32(raw[b + 1]) << 8)
                | (UInt32(raw[b + 2]) << 16)
                | (UInt32(raw[b + 3]) << 24)
            if value == 0 {
                return true
            }
        }
        return false
    }

    private static func normalizedFormatRoot(_ name: String) -> String {
        let folded = name.lowercased()
        let prefix = "application/x-qt-"
        let marker = "-mime;value=\""
        if folded.hasPrefix(prefix), folded.hasSuffix("\""),
           let range = folded.range(of: marker) {
            let inner = folded[range.upperBound..<folded.index(before: folded.endIndex)]
            return String(inner)
        }
        return folded
    }

    private static func jsonEncodedScalarCost(_ scalar: UnicodeScalar) -> Int {
        let v = scalar.value
        if v == 0x22 || v == 0x5C || v == 0x08 || v == 0x0C || v == 0x0A || v == 0x0D || v == 0x09 {
            return 2
        }
        if v < 0x20 {
            return 6
        }
        return scalar.utf8.count
    }
}
