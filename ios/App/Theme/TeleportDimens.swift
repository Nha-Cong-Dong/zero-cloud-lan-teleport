import CoreGraphics

/// Thang khoảng cách và bo góc đồng bộ với `src/teleport/ui/theme.py` và `TeleportDimens.kt`.
public enum TeleportDimens {
    // Thang khoảng cách chuẩn (`SPACING` trong theme.py)
    public static let spacing4: CGFloat = 4
    public static let spacing8: CGFloat = 8
    public static let spacing12: CGFloat = 12
    public static let spacing16: CGFloat = 16
    public static let spacing24: CGFloat = 24
    public static let spacing32: CGFloat = 32

    // 5 hằng bo góc chuẩn Desktop (`RADIUS_*` trong theme.py)
    public static let radiusControl: CGFloat = 10
    public static let radiusCard: CGFloat = 12
    public static let radiusBlock: CGFloat = 16
    public static let radiusBubble: CGFloat = 18
    public static let radiusBubbleTail: CGFloat = 6

    // Bo góc cảm ứng di động bổ sung (khớp Android `TeleportDimens.kt`)
    public static let mobileRadiusThumb: CGFloat = 12
    public static let mobileRadiusControl: CGFloat = 14
    public static let mobileRadiusInner: CGFloat = 16
    public static let mobileRadiusCard: CGFloat = 20
    public static let mobileRadiusBubble: CGFloat = 20
    public static let mobileRadiusBubbleTail: CGFloat = 8
    public static let mobileRadiusBlock: CGFloat = 22
    public static let mobileRadiusDialog: CGFloat = 26
    public static let mobileRadiusSheet: CGFloat = 28
    public static let mobileRadiusPill: CGFloat = 999

    // Kích thước cảm ứng & đường viền (WCAG AA)
    public static let touchTarget: CGFloat = 48
    public static let avatarSmall: CGFloat = 40
    public static let avatarLarge: CGFloat = 56
    public static let primaryBorder: CGFloat = 2
    public static let hairline: CGFloat = 1
    public static let progressHeight: CGFloat = 4
}
