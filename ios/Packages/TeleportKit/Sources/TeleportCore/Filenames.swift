import Foundation

public enum FilenameError: Error, Equatable, Sendable {
    case emptyPath
    case invalidSegment
    case pathTraversal
}

/// Làm sạch tên tệp, đường dẫn tương đối (`rel_path`) và khử trùng tên an toàn đa nền tảng.
public enum Filenames {
    public static let maxComponentBytes = 200
    public static let maxPathSegments = 64

    private static let reservedWindowsNames: Set<String> = [
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    ]

    private static let forbiddenChars: Set<Character> = ["/", "\\", ":", "*", "?", "\"", "<", ">", "|"]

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

    public static func sanitizeComponent(_ name: String) -> String {
        var scalars: [UnicodeScalar] = []
        for scalar in name.unicodeScalars {
            let v = scalar.value
            // Loại bỏ ký tự điều khiển C0/C1 và ký tự Bidi override/isolate.
            if v < 0x20 || v == 0x7F || (v >= 0x80 && v <= 0x9F) { continue }
            if (v >= 0x202A && v <= 0x202E) || (v >= 0x2066 && v <= 0x2069) || v == 0x200E || v == 0x200F {
                continue
            }
            if forbiddenChars.contains(Character(scalar)) {
                scalars.append("_")
            } else {
                scalars.append(scalar)
            }
        }
        var result = String(String.UnicodeScalarView(scalars))
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "."))
        if result.isEmpty {
            result = "file"
        }
        let stem = result.split(separator: ".", maxSplits: 1).first.map(String.init) ?? result
        if reservedWindowsNames.contains(stem.uppercased()) {
            result = "_\(result)"
        }
        if result.utf8.count > maxComponentBytes {
            result = DiscoveryCore.truncateUTF8(result, maxBytes: maxComponentBytes)
        }
        return result
    }

    /// Khử trùng tên tệp theo kiểu `photo.jpg` -> `photo (1).jpg`, `photo (2).jpg`.
    public static func deduplicateName(_ name: String, existing: Set<String>) -> String {
        if !existing.contains(name) { return name }
        let url = URL(fileURLWithPath: name)
        let ext = url.pathExtension
        let stem = ext.isEmpty ? name : String(name.dropLast(ext.count + 1))
        var counter = 1
        while true {
            let candidate = ext.isEmpty ? "\(stem) (\(counter))" : "\(stem) (\(counter)).\(ext)"
            if !existing.contains(candidate) {
                return candidate
            }
            counter += 1
        }
    }
}
