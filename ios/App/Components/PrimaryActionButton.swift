import SwiftUI

/// Nút hành động chính đạt chuẩn tương phản WCAG AA của Desktop & Android:
/// nền `accent`, chữ `accentText`, viền `2pt` màu `accentStrong`, vùng chạm ≥ 48pt.
public struct PrimaryActionButton: View {
    public let title: String
    public var icon: TeleportIcon?
    public let palette: TeleportPalette
    public var isDisabled: Bool = false
    public var fullWidth: Bool = true
    public let action: () -> Void

    public init(
        _ title: String,
        icon: TeleportIcon? = nil,
        palette: TeleportPalette,
        isDisabled: Bool = false,
        fullWidth: Bool = true,
        action: @escaping () -> Void
    ) {
        self.title = title
        self.icon = icon
        self.palette = palette
        self.isDisabled = isDisabled
        self.fullWidth = fullWidth
        self.action = action
    }

    public var body: some View {
        Button(action: action) {
            HStack(spacing: TeleportDimens.spacing8) {
                if let icon {
                    TeleportIconView(icon, size: 18)
                }
                Text(title)
                    .font(TeleportTypography.bodySemibold)
            }
            .foregroundColor(isDisabled ? palette.textMuted : palette.accentText)
            .frame(maxWidth: fullWidth ? .infinity : nil, minHeight: TeleportDimens.touchTarget)
            .padding(.horizontal, TeleportDimens.spacing16)
            .background(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                    .fill(isDisabled ? palette.selected : palette.accent)
            )
            .overlay(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                    .stroke(
                        isDisabled ? palette.border : palette.accentStrong,
                        lineWidth: TeleportDimens.primaryBorder
                    )
            )
        }
        .buttonStyle(.plain)
        .disabled(isDisabled)
        .accessibilityLabel(title)
    }
}

/// Nút phụ chuẩn với viền `borderStrong` và vùng chạm ≥ 48pt.
public struct SecondaryActionButton: View {
    public let title: String
    public var icon: TeleportIcon?
    public let palette: TeleportPalette
    public var isDestructive: Bool = false
    public var fullWidth: Bool = true
    public let action: () -> Void

    public init(
        _ title: String,
        icon: TeleportIcon? = nil,
        palette: TeleportPalette,
        isDestructive: Bool = false,
        fullWidth: Bool = true,
        action: @escaping () -> Void
    ) {
        self.title = title
        self.icon = icon
        self.palette = palette
        self.isDestructive = isDestructive
        self.fullWidth = fullWidth
        self.action = action
    }

    public var body: some View {
        Button(action: action) {
            HStack(spacing: TeleportDimens.spacing8) {
                if let icon {
                    TeleportIconView(icon, size: 18)
                }
                Text(title)
                    .font(TeleportTypography.bodyMedium)
            }
            .foregroundColor(isDestructive ? palette.danger : palette.text)
            .frame(maxWidth: fullWidth ? .infinity : nil, minHeight: TeleportDimens.touchTarget)
            .padding(.horizontal, TeleportDimens.spacing16)
            .background(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                    .fill(isDestructive ? palette.dangerBg : palette.surfaceRaised)
            )
            .overlay(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                    .stroke(
                        isDestructive ? palette.danger : palette.border,
                        lineWidth: TeleportDimens.hairline
                    )
            )
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
    }
}
