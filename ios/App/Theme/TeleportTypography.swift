import SwiftUI

/// Thang chữ đồng bộ với Desktop (`theme.py`) và Android (`TeleportType.kt`).
/// Tiêu đề dùng `Bricolage Grotesque` (SIL OFL 1.1); thân chữ dùng font hệ thống SF Pro.
public enum TeleportTypography {
    public static let accentFontFamily = "Bricolage Grotesque"
    public static let bodySize: CGFloat = 15
    public static let captionSize: CGFloat = 14
    public static let labelSmallSize: CGFloat = 12
    public static let sectionSize: CGFloat = 19
    public static let titleSize: CGFloat = 23
    public static let headlineLargeSize: CGFloat = 28
    public static let codeFontScale: CGFloat = 2.6

    public static var headlineLarge: Font {
        .custom(accentFontFamily, size: headlineLargeSize, relativeTo: .largeTitle).weight(.bold)
    }

    public static var title: Font {
        .custom(accentFontFamily, size: titleSize, relativeTo: .title2).weight(.bold)
    }

    public static var section: Font {
        .custom(accentFontFamily, size: sectionSize, relativeTo: .headline).weight(.medium)
    }

    public static var body: Font {
        .system(size: bodySize, weight: .regular, design: .default)
    }

    public static var bodyMedium: Font {
        .system(size: bodySize, weight: .medium, design: .default)
    }

    public static var bodySemibold: Font {
        .system(size: bodySize, weight: .semibold, design: .default)
    }

    public static var caption: Font {
        .system(size: captionSize, weight: .regular, design: .default)
    }

    public static var labelSmall: Font {
        .system(size: labelSmallSize, weight: .medium, design: .default)
    }

    /// Cỡ chữ cho mã ghép đôi 6 số (`2.6×` cỡ thân, đơn cách, chia 2 cụm 3 chữ số).
    public static var pairingCode: Font {
        .system(size: bodySize * codeFontScale, weight: .bold, design: .monospaced)
    }

    public static var monoCaption: Font {
        .system(size: captionSize, weight: .regular, design: .monospaced)
    }
}
