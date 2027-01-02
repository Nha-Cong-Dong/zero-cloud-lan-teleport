import SwiftUI
import TeleportApp
import TeleportCore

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
            headerSection(palette: palette, copy: copy)
            if !offer.files.isEmpty {
                filesPreviewCard(palette: palette)
            }
            actionButtons(palette: palette, copy: copy)
        }
        .padding(TeleportDimens.spacing24)
        .background(palette.surface.ignoresSafeArea())
        .presentationDetents([.medium, .large])
    }

    private func headerSection(palette: TeleportPalette, copy: AppCopy) -> some View {
        VStack(spacing: TeleportDimens.spacing12) {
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
        }
    }

    private func filesPreviewCard(palette: TeleportPalette) -> some View {
        let previewEntries = Array(offer.files.prefix(4))
        return VStack(alignment: .leading, spacing: TeleportDimens.spacing8) {
            ForEach(Array(previewEntries.enumerated()), id: \.offset) { _, entry in
                offerFileRow(entry: entry, palette: palette)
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

    private func offerFileRow(entry: OfferFileEntry, palette: TeleportPalette) -> some View {
        HStack(spacing: TeleportDimens.spacing8) {
            FileTypeBadge(fileName: entry.displayPath, palette: palette)
            VStack(alignment: .leading, spacing: 2) {
                Text(entry.displayPath)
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

    private func actionButtons(palette: TeleportPalette, copy: AppCopy) -> some View {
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
}
