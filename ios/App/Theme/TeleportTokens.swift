import SwiftUI
import TeleportApp

/// 24 token màu đồng bộ 1:1 với `src/teleport/ui/theme.py` (Desktop) và `TeleportTokens.kt` (Android).
/// Được khóa tự động bởi `tests/packaging/test_ios_design_parity.py`.
public enum TeleportTokens {
    public struct HexPair: Sendable, Equatable {
        public let light: UInt32
        public let dark: UInt32

        public init(_ light: UInt32, _ dark: UInt32) {
            self.light = light
            self.dark = dark
        }

        public func color(isDark: Bool) -> Color {
            Color(hex: isDark ? dark : light)
        }
    }

    public struct AccentTokenSet: Sendable, Equatable {
        public let accent: HexPair
        public let accentHover: HexPair
        public let accentPressed: HexPair
        public let accentText: HexPair
        public let accentStrong: HexPair
        public let accentSubtle: HexPair
        public let bubbleOut: HexPair
    }

    // 17 token trung tính (Sáng, Tối) — khớp `_TOKENS` trong `src/teleport/ui/theme.py`
    public static let neutralTokens: [(String, HexPair)] = [
        ("surface", HexPair(0xFAF7F2, 0x1B1A14)),
        ("surface_raised", HexPair(0xFFFFFF, 0x2A2820)),
        ("sidebar", HexPair(0xF4EFEA, 0x15140F)),
        ("selected", HexPair(0xE8E0D5, 0x3B392E)),
        ("border", HexPair(0xE6DFD5, 0x4D4A3D)),
        ("border_strong", HexPair(0x786958, 0xA8A294)),
        ("text", HexPair(0x241E1A, 0xF8F6F0)),
        ("text_muted", HexPair(0x665B4E, 0xD4CFC3)),
        ("bubble_in", HexPair(0xFFFFFF, 0x323027)),
        ("track", HexPair(0xE8E0D5, 0x3F3D32)),
        ("offline", HexPair(0x75685B, 0xAEA89A)),
        ("success", HexPair(0x1B6E4E, 0x8AE5C3)),
        ("success_bg", HexPair(0xE5F8F0, 0x1B3027)),
        ("warning", HexPair(0x8A5A00, 0xF4CB80)),
        ("warning_bg", HexPair(0xFBEFD5, 0x352B17)),
        ("danger", HexPair(0xB5384D, 0xFDAAB3)),
        ("danger_bg", HexPair(0xFDECEE, 0x3A2125)),
    ]

    // 6 bộ màu nhấn × 7 token — khớp `_ACCENTS` trong `src/teleport/ui/theme.py`
    public static let accentTokens: [(AppAccent, AccentTokenSet)] = [
        (
            .mint,
            AccentTokenSet(
                accent: HexPair(0xBFEBD9, 0x2B5A4A),
                accentHover: HexPair(0xAEE3CD, 0x25503F),
                accentPressed: HexPair(0x9DDBC1, 0x204636),
                accentText: HexPair(0x0B5E47, 0xA8EBD0),
                accentStrong: HexPair(0x1E7F61, 0x5CC9A0),
                accentSubtle: HexPair(0xD9F2E6, 0x21443A),
                bubbleOut: HexPair(0xD9F2E6, 0x21443A)
            )
        ),
        (
            .ocean,
            AccentTokenSet(
                accent: HexPair(0xC7DFF7, 0x24476A),
                accentHover: HexPair(0xB5D3F2, 0x1F3E5D),
                accentPressed: HexPair(0xA3C7ED, 0x1A3550),
                accentText: HexPair(0x0B4F86, 0xADD3F8),
                accentStrong: HexPair(0x1F6FB2, 0x6AAEEB),
                accentSubtle: HexPair(0xDDEBF9, 0x1F3A55),
                bubbleOut: HexPair(0xDDEBF9, 0x1F3A55)
            )
        ),
        (
            .violet,
            AccentTokenSet(
                accent: HexPair(0xDCD3F5, 0x43356E),
                accentHover: HexPair(0xCFC3F0, 0x3B2F61),
                accentPressed: HexPair(0xC2B3EB, 0x332854),
                accentText: HexPair(0x4B2E91, 0xD4C6FA),
                accentStrong: HexPair(0x6A4BC4, 0xA68CF0),
                accentSubtle: HexPair(0xEAE4F9, 0x352A55),
                bubbleOut: HexPair(0xEAE4F9, 0x352A55)
            )
        ),
        (
            .rose,
            AccentTokenSet(
                accent: HexPair(0xF6CFD8, 0x6A2A3D),
                accentHover: HexPair(0xF1BDCA, 0x5E2536),
                accentPressed: HexPair(0xECABBC, 0x52202F),
                accentText: HexPair(0x8A1F43, 0xF9BFCF),
                accentStrong: HexPair(0xB23A62, 0xEE7D9E),
                accentSubtle: HexPair(0xFAE1E7, 0x4F2330),
                bubbleOut: HexPair(0xFAE1E7, 0x4F2330)
            )
        ),
        (
            .amber,
            AccentTokenSet(
                accent: HexPair(0xF6DFB0, 0x5C4417),
                accentHover: HexPair(0xF1D398, 0x503B14),
                accentPressed: HexPair(0xECC780, 0x443211),
                accentText: HexPair(0x6B4300, 0xF7D490),
                accentStrong: HexPair(0x9A6200, 0xE0A845),
                accentSubtle: HexPair(0xFAEBCB, 0x45361A),
                bubbleOut: HexPair(0xFAEBCB, 0x45361A)
            )
        ),
        (
            .graphite,
            AccentTokenSet(
                accent: HexPair(0xDED8CE, 0x5C564A),
                accentHover: HexPair(0xD3CCC0, 0x514B40),
                accentPressed: HexPair(0xC8C0B2, 0x454036),
                accentText: HexPair(0x3A342C, 0xFAF8F2),
                accentStrong: HexPair(0x5E564B, 0xECE7DA),
                accentSubtle: HexPair(0xECE7DF, 0x433F35),
                bubbleOut: HexPair(0xECE7DF, 0x433F35)
            )
        ),
    ]

    public static func neutral(_ key: String) -> HexPair {
        neutralTokens.first { $0.0 == key }?.1 ?? HexPair(0xFAF7F2, 0x1B1A14)
    }

    public static func accentSet(for accent: AppAccent) -> AccentTokenSet {
        accentTokens.first { $0.0 == accent }?.1 ?? accentTokens.last!.1
    }
}
