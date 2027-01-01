import SwiftUI
import TeleportApp

/// Hộp xác nhận ghép đôi 6 chữ số tuân thủ bố cục chống giả mã của Desktop (`pairing.py`) & Android (`PairingDialog.kt`):
/// Mã 6 số cỡ `2.6×` tách 2 cụm 3 số đứng TRƯỚC mọi chuỗi do máy kia gửi.
public struct PairingSheet: View {
    public let prompt: PairingPrompt

    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.colorScheme) private var colorScheme
    @State private var secondsRemaining: Int = 60

    private let timer = Timer.publish(every: 1, on: .main, in: .common).autoconnect()

    public init(prompt: PairingPrompt) {
        self.prompt = prompt
    }

    private var formattedCode: String {
        let digits = prompt.formattedCode.filter { $0.isNumber }
        if digits.count == 6 {
            return "\(digits.prefix(3)) \(digits.suffix(3))"
        }
        return prompt.formattedCode
    }

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = viewModel.copy

        VStack(spacing: TeleportDimens.spacing16) {
            HStack(spacing: TeleportDimens.spacing8) {
                TeleportIconView(.shieldCheckmark, size: 22)
                    .foregroundColor(palette.accentStrong)
                Text(copy.confirmPairingTitle)
                    .font(TeleportTypography.title)
                    .foregroundColor(palette.text)
            }

            // 1. Mã 6 chữ số đứng đầu, cỡ 2.6× tách 2 nhóm 3 số
            Text(formattedCode)
                .font(TeleportTypography.pairingCode)
                .tracking(4)
                .foregroundColor(palette.text)
                .padding(.vertical, TeleportDimens.spacing16)
                .frame(maxWidth: .infinity)
                .background(
                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusInner, style: .continuous)
                        .fill(palette.surfaceRaised)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusInner, style: .continuous)
                        .stroke(palette.accentStrong, lineWidth: TeleportDimens.primaryBorder)
                )
                .accessibilityLabel(formattedCode)

            // 2. Cảnh báo chống giả mã
            Text(copy.pairingAntiSpoofWarning)
                .font(TeleportTypography.caption)
                .foregroundColor(palette.warning)
                .multilineTextAlignment(.center)
                .padding(.horizontal, TeleportDimens.spacing12)
                .padding(.vertical, TeleportDimens.spacing8)
                .frame(maxWidth: .infinity)
                .background(
                    RoundedRectangle(cornerRadius: TeleportDimens.radiusControl, style: .continuous)
                        .fill(palette.warningBg)
                )

            // 3. Thông tin máy kia trong ngoặc + OS + mã định danh ngắn
            Text(
                copy.pairingPeerLine(
                    name: prompt.peerName,
                    osLabel: ByteFormatter.osLabel(prompt.peerOS),
                    deviceId: prompt.peerDeviceId
                )
            )
            .font(TeleportTypography.bodyMedium)
            .foregroundColor(palette.text)
            .multilineTextAlignment(.center)

            // 4. Đếm ngược 60s
            Text(copy.shortPinCountdown(pin: prompt.peerShortPin, seconds: secondsRemaining))
                .font(TeleportTypography.labelSmall)
                .foregroundColor(palette.textMuted)

            // 5. Nút an toàn bên trái (Không trùng), nút chính bên phải (Trùng khớp)
            HStack(spacing: TeleportDimens.spacing12) {
                SecondaryActionButton(copy.codesDoNotMatch, icon: .dismiss, palette: palette, isDestructive: true) {
                    viewModel.respondPairing(accepted: false)
                }
                PrimaryActionButton(copy.confirmTrustButton, icon: .checkmark, palette: palette) {
                    viewModel.respondPairing(accepted: true)
                }
            }
        }
        .padding(TeleportDimens.spacing24)
        .background(palette.surface.ignoresSafeArea())
        .presentationDetents([.medium, .large])
        .interactiveDismissDisabled()
        .onAppear {
            secondsRemaining = max(0, Int(prompt.expiresAt.timeIntervalSinceNow))
        }
        .onReceive(timer) { _ in
            secondsRemaining = max(0, Int(prompt.expiresAt.timeIntervalSinceNow))
        }
    }
}
