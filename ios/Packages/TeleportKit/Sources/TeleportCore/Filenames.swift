import Foundation

public enum FilenameError: Error, Equatable, Sendable {
    case emptyPath
    case invalidSegment
    case pathTraversal
    case invalidMaxBytes
    case forbiddenCharacter
}

/// Làm sạch tên tệp, đường dẫn tương đối (`rel_path`) và khử trùng tên an toàn đa nền tảng
/// (khớp `docs/technical/protocol.md` mục 3.3, 4.4 và `tests/vectors/protocol_v1/filenames.json`).
public enum Filenames {
    public static let maxNameBytes = 255
    public static let maxComponentBytes = 255
    public static let maxPathDepth = 32
    public static let maxPathSegments = 64
    public static let fallbackName = "file"
    public static let fallbackMaxBytes = 64
    public static let maxExtensionBytes = 32
    public static let tempDirName = ".teleport"

    private static let droppedScalars: Set<UInt32> = [
        0x2028, 0x2029,
        0x200B, 0xFEFF, 0x2060,
        0x061C, 0x200E, 0x200F,
        0x202A, 0x202B, 0x202C, 0x202D, 0x202E,
        0x2066, 0x2067, 0x2068, 0x2069,
    ]

    private static let windowsForbiddenScalars: Set<UInt32> = [
        0x3C, // <
        0x3E, // >
        0x3A, // :
        0x22, // "
        0x7C, // |
        0x3F, // ?
        0x2A, // *
    ]

    private static let reservedBaseNames: Set<String> = [
        "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
    ]

    private static let reservedPortDigits: Set<UInt32> = [
        0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, // 0-9
        0x00B9, 0x00B2, 0x00B3, // ¹ ² ³
    ]

    public static func isDeviceName(_ name: String) -> Bool {
        let beforeDot = name.split(separator: ".", maxSplits: 1, omittingEmptySubsequences: false).first.map(String.init) ?? name
        let stem = beforeDot.trimmingCharacters(in: CharacterSet(charactersIn: " ")).uppercased()
        if reservedBaseNames.contains(stem) {
            return true
        }
        if stem.hasPrefix("COM") || stem.hasPrefix("LPT") {
            let suffix = stem.dropFirst(3)
            let scalars = Array(suffix.unicodeScalars)
            if scalars.count == 1, reservedPortDigits.contains(scalars[0].value) {
                return true
            }
        }
        return false
    }

    private static func isReserved(_ name: String) -> Bool {
        if name.lowercased() == tempDirName {
            return true
        }
        return isDeviceName(name)
    }

    /// Làm sạch một tên tệp nhận được từ máy khác; luôn biến đổi thành tên hợp lệ, không bao giờ từ chối.
    public static func sanitizeFilename(_ name: String) -> String {
        var scalars: [UnicodeScalar] = []
        scalars.reserveCapacity(name.unicodeScalars.count)
        for scalar in name.unicodeScalars {
            let v = scalar.value
            if v <= 0x1F || (v >= 0x7F && v <= 0x9F) || droppedScalars.contains(v) {
                continue
            }
            scalars.append(scalar)
        }
        var kept = String(String.UnicodeScalarView(scalars)).precomposedStringWithCanonicalMapping

        // Chỉ giữ phần sau dấu `/` hoặc `\` cuối cùng.
        if let lastSep = kept.lastIndex(where: { $0 == "/" || $0 == "\\" }) {
            kept = String(kept[kept.index(after: lastSep)...])
        }

        // Bỏ tiền tố ổ đĩa Windows dạng `C:`.
        let bytes = Array(kept.utf8)
        if bytes.count >= 2,
           ((bytes[0] >= 65 && bytes[0] <= 90) || (bytes[0] >= 97 && bytes[0] <= 122)),
           bytes[1] == 58 {
            kept = String(kept.dropFirst(2))
        }

        // Thay ký tự cấm trên Windows bằng `_`.
        var cleanScalars: [UnicodeScalar] = []
        cleanScalars.reserveCapacity(kept.unicodeScalars.count)
        for scalar in kept.unicodeScalars {
            if windowsForbiddenScalars.contains(scalar.value) {
                cleanScalars.append(UnicodeScalar(0x5F)!) // '_'
            } else {
                cleanScalars.append(scalar)
            }
        }
        kept = String(String.UnicodeScalarView(cleanScalars))
        kept = (try? fitRaw(kept, maxBytes: maxNameBytes)) ?? DiscoveryCore.truncateUTF8(kept, maxBytes: maxNameBytes)
        kept = stripTrailingDotsAndSpaces(kept)

        if kept.isEmpty {
            return fallbackName
        }
        if isReserved(kept) {
            let prefixed = "_\(kept)"
            kept = (try? fitRaw(prefixed, maxBytes: maxNameBytes)) ?? DiscoveryCore.truncateUTF8(prefixed, maxBytes: maxNameBytes)
            kept = stripTrailingDotsAndSpaces(kept)
        }
        return kept.isEmpty ? fallbackName : kept
    }

    public static func sanitizeComponent(_ name: String) -> String {
        sanitizeFilename(name)
    }

    /// Làm sạch đường dẫn tương đối theo quy tắc mềm của bên nhận (`filenames.json["sanitize_rel_path"]`).
    public static func sanitizeRelPath(_ path: String, maxDepth: Int = maxPathDepth) -> String {
        let normalized = path.replacingOccurrences(of: "\\", with: "/")
        let rawSegments = normalized.split(separator: "/", omittingEmptySubsequences: false)
        var cleanSegments: [String] = []
        for raw in rawSegments {
            let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            if trimmed.isEmpty || trimmed == "." || trimmed == ".." {
                continue
            }
            let clean = sanitizeFilename(trimmed)
            if !clean.isEmpty {
                cleanSegments.append(clean)
            }
        }
        if cleanSegments.isEmpty {
            return fallbackName
        }
        if cleanSegments.count > maxDepth {
            if maxDepth > 1 {
                cleanSegments = Array(cleanSegments.prefix(maxDepth - 1)) + [cleanSegments.last!]
            } else {
                cleanSegments = [cleanSegments.last!]
            }
        }
        return cleanSegments.joined(separator: "/")
    }

    /// Kiểm tra và làm sạch đường dẫn tương đối chặt (từ chối tuyệt đối hoặc `..`).
    public static func sanitizeRelativePath(_ raw: String) throws -> String {
        guard !raw.isEmpty else { throw FilenameError.emptyPath }
        if raw.hasPrefix("/") || raw.hasPrefix("\\") {
            throw FilenameError.pathTraversal
        }
        let normalized = raw.replacingOccurrences(of: "\\", with: "/")
        let rawSegments = normalized.split(separator: "/", omittingEmptySubsequences: false)
        guard !rawSegments.isEmpty, rawSegments.count <= maxPathSegments else {
            throw FilenameError.invalidSegment
        }
        var clean: [String] = []
        clean.reserveCapacity(rawSegments.count)
        for segSub in rawSegments {
            let seg = String(segSub)
            if seg.isEmpty || seg == "." || seg == ".." {
                throw FilenameError.pathTraversal
            }
            let sanitized = sanitizeComponent(seg)
            if sanitized.isEmpty || sanitized == "." || sanitized == ".." {
                throw FilenameError.invalidSegment
            }
            clean.append(sanitized)
        }
        return clean.joined(separator: "/")
    }

    /// Cắt tên đã làm sạch còn <= `maxBytes` byte UTF-8 (giữ đuôi ngắn và ổn định qua `sanitizeFilename`).
    public static func fitFilename(_ name: String, maxBytes: Int = maxNameBytes) throws -> String {
        guard maxBytes >= 1, maxBytes <= maxNameBytes else {
            throw FilenameError.invalidMaxBytes
        }
        var fitted = sanitizeFilename(name)
        for _ in 0..<8 {
            if fitted.utf8.count <= maxBytes {
                return fitted
            }
            fitted = sanitizeFilename(try fitRaw(fitted, maxBytes: maxBytes))
        }
        throw FilenameError.invalidMaxBytes
    }

    /// Tên dự phòng thuần ASCII <= `min(maxBytes, 64)` byte khi hệ tệp từ chối tên gốc.
    public static func fallbackFilename(_ name: String, maxBytes: Int = fallbackMaxBytes) throws -> String {
        guard maxBytes >= 1, maxBytes <= maxNameBytes else {
            throw FilenameError.invalidMaxBytes
        }
        let sanitized = sanitizeFilename(name)
        var asciiScalars: [UnicodeScalar] = []
        asciiScalars.reserveCapacity(sanitized.unicodeScalars.count)
        for scalar in sanitized.unicodeScalars {
            if scalar.value < 128 {
                asciiScalars.append(scalar)
            } else {
                asciiScalars.append(UnicodeScalar(0x5F)!)
            }
        }
        let asciiOnly = String(String.UnicodeScalarView(asciiScalars))
        return try fitFilename(asciiOnly, maxBytes: min(maxBytes, fallbackMaxBytes))
    }

    /// Chuẩn bị tên tệp bên gửi (từ chối rỗng hoặc ký tự điều khiển Cc, cắt vừa 255 byte UTF-8).
    public static func prepareOutgoingName(_ name: String) throws -> String {
        guard !name.isEmpty else { throw FilenameError.emptyPath }
        for scalar in name.unicodeScalars {
            let v = scalar.value
            if v <= 0x1F || (v >= 0x7F && v <= 0x9F) {
                throw FilenameError.forbiddenCharacter
            }
        }
        return try fitRaw(name, maxBytes: maxNameBytes)
    }

    /// Chuẩn bị đường dẫn tương đối bên gửi (phân tách bằng `/`, từ chối `..`).
    public static func prepareOutgoingRelPath(_ relPath: String, maxDepth: Int = maxPathDepth) throws -> String {
        if relPath.isEmpty { return "" }
        let normalized = relPath.replacingOccurrences(of: "\\", with: "/")
        let rawSegments = normalized.split(separator: "/", omittingEmptySubsequences: false)
        var out: [String] = []
        for raw in rawSegments {
            let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            if trimmed.isEmpty || trimmed == "." { continue }
            if trimmed == ".." { throw FilenameError.pathTraversal }
            out.append(try prepareOutgoingName(trimmed))
        }
        if out.count > maxDepth {
            if maxDepth > 1 {
                out = Array(out.prefix(maxDepth - 1)) + [out.last!]
            } else {
                out = [out.last!]
            }
        }
        return out.joined(separator: "/")
    }

    public static func dedupeKey(_ name: String) -> String {
        name.precomposedStringWithCanonicalMapping.lowercased().precomposedStringWithCanonicalMapping
    }

    public static func numbered(_ name: String, _ n: Int, maxBytes: Int = maxNameBytes) throws -> String {
        guard n >= 1, maxBytes >= 1, maxBytes <= maxNameBytes else {
            throw FilenameError.invalidMaxBytes
        }
        return try fitRaw(sanitizeFilename(name), maxBytes: maxBytes, suffix: " (\(n))")
    }

    /// Làm sạch và khử trùng danh sách tên trong cùng một `offer` (không phân biệt hoa thường).
    public static func dedupeOfferNames(_ names: [String]) -> [String] {
        let cleaned = names.map { sanitizeFilename($0) }
        let keys = cleaned.map { dedupeKey($0) }
        var taken = Set(keys)
        var seen = Set<String>()
        var nextCounter: [String: Int] = [:]
        var result: [String] = []
        result.reserveCapacity(cleaned.count)

        for (name, key) in zip(cleaned, keys) {
            if seen.insert(key).inserted {
                result.append(name)
                continue
            }
            var n = nextCounter[key, default: 1]
            while true {
                let candidate = (try? numbered(name, n)) ?? "\(name) (\(n))"
                n += 1
                let candKey = dedupeKey(candidate)
                if taken.insert(candKey).inserted {
                    nextCounter[key] = n
                    result.append(candidate)
                    break
                }
            }
        }
        return result
    }

    /// Làm sạch và khử trùng danh sách đường dẫn tương đối trong cùng một `offer`.
    public static func dedupeOfferPaths(_ paths: [String]) -> [String] {
        let cleaned = paths.map { p in
            (p.contains("/") || p.contains("\\")) ? sanitizeRelPath(p) : sanitizeFilename(p)
        }
        let keys = cleaned.map { dedupeKey($0) }
        var taken = Set(keys)
        var seen = Set<String>()
        var nextCounter: [String: Int] = [:]
        var result: [String] = []
        result.reserveCapacity(cleaned.count)

        for (path, key) in zip(cleaned, keys) {
            if seen.insert(key).inserted {
                result.append(path)
                continue
            }
            let prefix: String
            let baseName: String
            if let slash = path.lastIndex(of: "/") {
                prefix = String(path[...slash])
                baseName = String(path[path.index(after: slash)...])
            } else {
                prefix = ""
                baseName = path
            }
            var n = nextCounter[key, default: 1]
            while true {
                let candBase = (try? numbered(baseName, n)) ?? "\(baseName) (\(n))"
                let candidate = prefix + candBase
                n += 1
                let candKey = dedupeKey(candidate)
                if taken.insert(candKey).inserted {
                    nextCounter[key] = n
                    result.append(candidate)
                    break
                }
            }
        }
        return result
    }

    /// Khử trùng tên tệp so với tập tên đã có trong thư mục (không phân biệt hoa thường trên APFS).
    public static func deduplicateName(_ name: String, existing: Set<String>) -> String {
        let existingKeys = Set(existing.map { dedupeKey($0) })
        if !existingKeys.contains(dedupeKey(name)) { return name }
        var counter = 1
        while true {
            let candidate = (try? fitRaw(name, maxBytes: maxNameBytes, suffix: " (\(counter))"))
                ?? "\(name) (\(counter))"
            if !existingKeys.contains(dedupeKey(candidate)) {
                return candidate
            }
            counter += 1
        }
    }

    // MARK: - Nội bộ

    private static func stripTrailingDotsAndSpaces(_ text: String) -> String {
        var s = text
        while let last = s.last, last == "." || last == " " {
            s.removeLast()
        }
        return s
    }

    private static func splitExt(_ name: String) -> (stem: String, ext: String) {
        let leadingDots = name.prefix(while: { $0 == "." }).count
        guard let lastDot = name.lastIndex(of: ".") else {
            return (name, "")
        }
        let dotOffset = name.distance(from: name.startIndex, to: lastDot)
        if dotOffset <= leadingDots {
            return (name, "")
        }
        let ext = String(name[lastDot...])
        if ext.utf8.count > maxExtensionBytes {
            return (name, "")
        }
        return (String(name[..<lastDot]), ext)
    }

    private static func fitRaw(_ name: String, maxBytes: Int, suffix: String = "") throws -> String {
        let (stem, ext) = splitExt(name)
        if name.utf8.count + suffix.utf8.count <= maxBytes {
            return stem + suffix + ext
        }
        let pairs: [(String, String)] = [(stem, ext), (name, "")]
        for (head, tail) in pairs {
            let budget = maxBytes - suffix.utf8.count - tail.utf8.count
            if budget <= 0 { continue }
            let cut = DiscoveryCore.truncateUTF8(head, maxBytes: budget)
            if !cut.isEmpty {
                return cut + suffix + tail
            }
        }
        throw FilenameError.invalidMaxBytes
    }
}
