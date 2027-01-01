import SwiftUI

/// Huy hiệu trạng thái luôn kèm chữ đi cùng chấm màu (đạt chuẩn WCAG AA N12).
public struct StatusBadge: View {
    public let isOnline: Bool
    public let label: String
    public let palette: TeleportPalette

    public init(isOnline: Bool, label: String, palette: TeleportPalette) {
        self.isOnline = isOnline
        self.label = label
        self.palette = palette
    }

    public var body: some View {
        HStack(spacing: 6) {
            Circle()
                .fill(isOnline ? palette.success : palette.offline)
                .frame(width: 8, height: 8)
                .accessibilityHidden(true)
            Text(label)
                .font(TeleportTypography.labelSmall)
                .foregroundColor(isOnline ? palette.success : palette.textMuted)
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel(label)
    }
}
