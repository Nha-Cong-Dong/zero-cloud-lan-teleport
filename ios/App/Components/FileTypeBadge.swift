import SwiftUI

/// Thẻ nhận diện loại tệp đồng bộ với Desktop (`chat_bubbles_transfer.py`) và Android (`FileTypeBadgeIcon`).
public struct FileTypeBadge: View {
    public let fileName: String
    public let palette: TeleportPalette

    public init(fileName: String, palette: TeleportPalette) {
        self.fileName = fileName
        self.palette = palette
    }

    private var ext: String {
        (fileName as NSString).pathExtension.lowercased()
    }

    private var badgeInfo: (code: String?, icon: TeleportIcon, tint: Color, bg: Color) {
        switch ext {
        case "doc", "docx", "odt", "rtf":
            return ("W", .document, palette.accentText, palette.accentSubtle)
        case "xls", "xlsx", "ods", "csv":
            return ("X", .document, palette.success, palette.successBg)
        case "ppt", "pptx", "odp", "key":
            return ("P", .document, palette.warning, palette.warningBg)
        case "pdf":
            return ("PDF", .documentPdf, palette.danger, palette.dangerBg)
        case "txt", "md", "log":
            return ("TXT", .document, palette.textMuted, palette.selected)
        case "swift", "py", "kt", "js", "ts", "json", "yaml", "yml", "xml", "html", "css", "sh":
            return ("</>", .document, palette.accentText, palette.accentSubtle)
        case "zip", "rar", "7z", "tar", "gz", "xz":
            return (nil, .folderZip, palette.warning, palette.warningBg)
        case "jpg", "jpeg", "png", "gif", "webp", "heic", "heif":
            return (nil, .image, palette.accentStrong, palette.accentSubtle)
        case "mp4", "mov", "mkv", "avi", "webm", "m4v":
            return (nil, .video, palette.accentStrong, palette.accentSubtle)
        case "mp3", "wav", "flac", "aac", "m4a", "ogg":
            return (nil, .musicNote2, palette.accentStrong, palette.accentSubtle)
        default:
            return (nil, .document, palette.textMuted, palette.selected)
        }
    }

    public var body: some View {
        let info = badgeInfo
        ZStack {
            RoundedRectangle(cornerRadius: TeleportDimens.radiusControl, style: .continuous)
                .fill(info.bg)
                .frame(width: 38, height: 38)
            if let code = info.code {
                Text(code)
                    .font(.system(size: code.count >= 3 ? 10 : 13, weight: .bold, design: .rounded))
                    .foregroundColor(info.tint)
            } else {
                TeleportIconView(info.icon, size: 18)
                    .foregroundColor(info.tint)
            }
        }
        .accessibilityHidden(true)
    }
}
