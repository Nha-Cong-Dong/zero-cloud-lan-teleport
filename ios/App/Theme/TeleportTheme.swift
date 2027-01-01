import SwiftUI
import TeleportApp

/// Bảng màu 24 token đồng bộ 1:1 với bản Desktop (`src/teleport/ui/theme.py`)
/// và bản Android (`TeleportTokens.kt`).
public struct TeleportPalette: Sendable {
    // 17 token trung tính chuẩn
    public let surface: Color
    public let surfaceRaised: Color
    public let sidebar: Color
    public let selected: Color
    public let border: Color
    public let borderStrong: Color
    public let text: Color
    public let textMuted: Color
    public let bubbleIn: Color
    public let track: Color
    public let offline: Color
    public let success: Color
    public let successBg: Color
    public let warning: Color
    public let warningBg: Color
    public let danger: Color
    public let dangerBg: Color

    // 7 token màu nhấn chuẩn
    public let accent: Color
    public let accentHover: Color
    public let accentPressed: Color
    public let accentText: Color
    public let accentStrong: Color
    public let accentSubtle: Color
    public let bubbleOut: Color

    // Alias tương thích cho các view đang nâng cấp dần
    public var bgCanvas: Color { surface }
    public var bgSurface: Color { surfaceRaised }
    public var bgElevated: Color { sidebar }
    public var textPrimary: Color { text }
    public var textSecondary: Color { textMuted }
    public var accentSoft: Color { accentSubtle }

    public static func forScheme(_ scheme: ColorScheme, accent: AppAccent) -> TeleportPalette {
        let isDark = scheme == .dark
        let set = TeleportTokens.accentSet(for: accent)
        return TeleportPalette(
            surface: TeleportTokens.neutral("surface").color(isDark: isDark),
            surfaceRaised: TeleportTokens.neutral("surface_raised").color(isDark: isDark),
            sidebar: TeleportTokens.neutral("sidebar").color(isDark: isDark),
            selected: TeleportTokens.neutral("selected").color(isDark: isDark),
            border: TeleportTokens.neutral("border").color(isDark: isDark),
            borderStrong: TeleportTokens.neutral("border_strong").color(isDark: isDark),
            text: TeleportTokens.neutral("text").color(isDark: isDark),
            textMuted: TeleportTokens.neutral("text_muted").color(isDark: isDark),
            bubbleIn: TeleportTokens.neutral("bubble_in").color(isDark: isDark),
            track: TeleportTokens.neutral("track").color(isDark: isDark),
            offline: TeleportTokens.neutral("offline").color(isDark: isDark),
            success: TeleportTokens.neutral("success").color(isDark: isDark),
            successBg: TeleportTokens.neutral("success_bg").color(isDark: isDark),
            warning: TeleportTokens.neutral("warning").color(isDark: isDark),
            warningBg: TeleportTokens.neutral("warning_bg").color(isDark: isDark),
            danger: TeleportTokens.neutral("danger").color(isDark: isDark),
            dangerBg: TeleportTokens.neutral("danger_bg").color(isDark: isDark),
            accent: set.accent.color(isDark: isDark),
            accentHover: set.accentHover.color(isDark: isDark),
            accentPressed: set.accentPressed.color(isDark: isDark),
            accentText: set.accentText.color(isDark: isDark),
            accentStrong: set.accentStrong.color(isDark: isDark),
            accentSubtle: set.accentSubtle.color(isDark: isDark),
            bubbleOut: set.bubbleOut.color(isDark: isDark)
        )
    }

    /// Màu swatch hiển thị cho bộ màu nhấn (`accent_strong`, đạt ≥ 3:1 trên nền).
    public static func color(for accent: AppAccent, isDark: Bool) -> Color {
        TeleportTokens.accentSet(for: accent).accentStrong.color(isDark: isDark)
    }

    public static func accentLabel(_ accent: AppAccent, language: AppLanguage = .system) -> String {
        let isVi = AppCopy.resolveIsVietnamese(language)
        switch accent {
        case .mint: return isVi ? "Bạc hà" : "Mint"
        case .ocean: return isVi ? "Đại dương" : "Ocean"
        case .violet: return isVi ? "Tím" : "Violet"
        case .rose: return isVi ? "Hồng" : "Rose"
        case .amber: return isVi ? "Hổ phách" : "Amber"
        case .graphite: return isVi ? "Than chì" : "Graphite"
        }
    }
}

public extension Color {
    init(hex: UInt32, alpha: Double = 1.0) {
        let r = Double((hex >> 16) & 0xFF) / 255.0
        let g = Double((hex >> 8) & 0xFF) / 255.0
        let b = Double(hex & 0xFF) / 255.0
        self.init(.sRGB, red: r, green: g, blue: b, opacity: alpha)
    }
}

public enum ByteFormatter {
    public static func format(_ bytes: Int64) -> String {
        let d = Double(bytes)
        if bytes < 1024 {
            return "\(bytes) B"
        } else if bytes < 1_048_576 {
            return String(format: "%.1f KB", d / 1024.0).replacingOccurrences(of: ".", with: ",")
        } else if bytes < 1_073_741_824 {
            return String(format: "%.1f MB", d / 1_048_576.0).replacingOccurrences(of: ".", with: ",")
        } else {
            return String(format: "%.2f GB", d / 1_073_741_824.0).replacingOccurrences(of: ".", with: ",")
        }
    }

    public static func speed(_ bytesPerSec: Double) -> String {
        "\(format(Int64(max(0, bytesPerSec))))/s"
    }

    public static func eta(_ seconds: Double, isVietnamese: Bool = true) -> String {
        let s = max(0, Int(seconds.rounded()))
        if s < 60 {
            return isVietnamese ? "còn \(s) giây" : "\(s)s left"
        }
        let m = s / 60
        let rem = s % 60
        if m < 60 {
            return isVietnamese ? "còn \(m)p \(rem)s" : "\(m)m \(rem)s left"
        }
        let h = m / 60
        let remM = m % 60
        return isVietnamese ? "còn \(h)g \(remM)p" : "\(h)h \(remM)m left"
    }

    public static func osLabel(_ os: String) -> String {
        switch os.lowercased() {
        case "windows": return "Windows"
        case "macos": return "macOS"
        case "linux": return "Linux"
        case "android": return "Android"
        case "ios": return "iOS"
        default: return os
        }
    }

    public static func osSymbol(_ os: String) -> String {
        switch os.lowercased() {
        case "android", "ios": return "iphone"
        default: return "desktopcomputer"
        }
    }

    public static func osIcon(_ os: String) -> TeleportIcon {
        switch os.lowercased() {
        case "android", "ios": return .phone
        case "macos": return .laptop
        default: return .desktop
        }
    }
}
