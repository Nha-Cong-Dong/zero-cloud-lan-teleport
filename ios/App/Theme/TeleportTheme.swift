import SwiftUI
import TeleportApp

/// Hệ màu Sáng (nền kem ấm) & Tối (#141416) kèm 6 màu nhấn đồng bộ với bản Desktop.
public struct TeleportPalette: Sendable {
    public let bgCanvas: Color
    public let bgSurface: Color
    public let bgElevated: Color
    public let border: Color
    public let textPrimary: Color
    public let textSecondary: Color
    public let textMuted: Color
    public let accent: Color
    public let accentSoft: Color
    public let success: Color
    public let warning: Color
    public let danger: Color

    public static func forScheme(_ scheme: ColorScheme, accent: AppAccent) -> TeleportPalette {
        let accentColor = color(for: accent, isDark: scheme == .dark)
        if scheme == .dark {
            return TeleportPalette(
                bgCanvas: Color(hex: 0x141416),
                bgSurface: Color(hex: 0x1C1D20),
                bgElevated: Color(hex: 0x25262B),
                border: Color(hex: 0x2F3137),
                textPrimary: Color(hex: 0xF4F4F5),
                textSecondary: Color(hex: 0xB2B5BD),
                textMuted: Color(hex: 0x7A7E87),
                accent: accentColor,
                accentSoft: accentColor.opacity(0.18),
                success: Color(hex: 0x34D399),
                warning: Color(hex: 0xFBBF24),
                danger: Color(hex: 0xF87171)
            )
        } else {
            return TeleportPalette(
                bgCanvas: Color(hex: 0xFBF9F5),
                bgSurface: Color(hex: 0xFFFFFF),
                bgElevated: Color(hex: 0xF3EFE8),
                border: Color(hex: 0xE6E0D6),
                textPrimary: Color(hex: 0x1A1B1E),
                textSecondary: Color(hex: 0x575B64),
                textMuted: Color(hex: 0x8A8E98),
                accent: accentColor,
                accentSoft: accentColor.opacity(0.14),
                success: Color(hex: 0x0F9D76),
                warning: Color(hex: 0xD97706),
                danger: Color(hex: 0xDC2626)
            )
        }
    }

    public static func color(for accent: AppAccent, isDark: Bool) -> Color {
        switch accent {
        case .mint: return Color(hex: isDark ? 0x34D399 : 0x0F9D76)
        case .ocean: return Color(hex: isDark ? 0x38BDF8 : 0x0284C7)
        case .violet: return Color(hex: isDark ? 0xA78BFA : 0x6D28D9)
        case .rose: return Color(hex: isDark ? 0xFB7185 : 0xE11D48)
        case .amber: return Color(hex: isDark ? 0xFBBF24 : 0xD97706)
        case .graphite: return Color(hex: isDark ? 0x94A3B8 : 0x475569)
        }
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
}
