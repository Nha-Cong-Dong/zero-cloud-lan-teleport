import SwiftUI
import TeleportApp

/// Sheet lời mời nhận tệp toàn cục (chỉ bật khi người dùng không đang mở đúng luồng chat của máy gửi).
/// Hỗ trợ Từ chối / Nhận / Luôn nhận từ máy này (khớp `IncomingOfferDialog.kt` và `offer.py`).
public struct IncomingOfferSheet: View {
    public let offer: IncomingOfferPrompt

    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.colorScheme) private var colorScheme

    public init(offer: IncomingOfferPrompt) {
        self.offer = offer
    }

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = viewModel.copy

        VStack(spacing: TeleportDimens.spacing16) {
            ZStack {
                Circle()
                    .fill(palette.accentSubtle)
                    .frame(width: TeleportDimens.avatarLarge, height: TeleportDimens.avatarLarge)
                TeleportIconView(.arrowDownload, size: 26)
                    .foregroundColor(palette.accentStrong)
            }
            .accessibilityHidden(true)

            Text(copy.incomingOfferTitle)
                .font(TeleportTypography.title)
                .foregroundColor(palette.text)

            Text(
                copy.incomingOfferMessage(
                    name: offer.deviceName,
                    count: offer.files.count,
                    sizeText: ByteFormatter.format(offer.totalBytes)
                )
            )
            .font(TeleportTypography.body)
            .foregroundColor(palette.textMuted)
            .multilineTextAlignment(.center)

            if !offer.files.isEmpty {
                VStack(alignment: .leading, spacing: TeleportDimens.spacing8) {
                    ForEach(Array(offer.files.prefix(4).enumerated()), id: \.offset) { _, entry in
                        HStack(spacing: TeleportDimens.spacing8) {
                            FileTypeBadge(fileName: entry.path, palette: palette)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(entry.path)
                                    .font(TeleportTypography.caption)
                                    .foregroundColor(palette.text)
                                    .lineLimit(1)
                                Text(ByteFormatter.format(entry.size))
                                    .font(TeleportTypography.labelSmall)
                                    .foregroundColor(palette.textMuted)
                            }
                            Spacer()
                        }
                    }
                    if offer.files.count > 4 {
                        Text("+\(offer.files.count - 4)")
                            .font(TeleportTypography.labelSmall)
                            .foregroundColor(palette.textMuted)
                    }
                }
                .padding(TeleportDimens.spacing12)
                .background(
                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusInner, style: .continuous)
                        .fill(palette.surfaceRaised)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusInner, style: .continuous)
                        .stroke(palette.border, lineWidth: TeleportDimens.hairline)
                )
            }

            VStack(spacing: TeleportDimens.spacing8) {
                PrimaryActionButton(copy.acceptFiles, icon: .checkmark, palette: palette) {
                    viewModel.respondOffer(transferId: offer.transferId, accept: true)
                }
                SecondaryActionButton(copy.alwaysAcceptFromDevice, icon: .shieldCheckmark, palette: palette) {
                    viewModel.respondOffer(
                        transferId: offer.transferId,
                        accept: true,
                        alwaysAcceptDeviceId: offer.deviceId
                    )
                }
                SecondaryActionButton(copy.reject, icon: .dismiss, palette: palette, isDestructive: true) {
                    viewModel.respondOffer(transferId: offer.transferId, accept: false)
                }
            }
        }
        .padding(TeleportDimens.spacing24)
        .background(palette.surface.ignoresSafeArea())
        .presentationDetents([.medium, .large])
    }
}
