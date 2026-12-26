import SwiftUI
import TeleportApp

struct PairingSheet: View {
    let prompt: PairingPrompt

    @EnvironmentObject private var vm: AppViewModel
    @Environment(\.colorScheme) private var colorScheme
    @State private var remainingSeconds: Int = 60

    private let timer = Timer.publish(every: 1, on: .main, in: .common).autoconnect()

    private var copy: AppCopy { vm.copy }
    private var palette: TeleportPalette {
        TeleportPalette.forScheme(colorScheme, accent: vm.settings.accent)
    }

    var body: some View {
        VStack(spacing: 20) {
            Image(systemName: "lock.shield")
                .font(.system(size: 36, weight: .regular))
                .foregroundStyle(palette.accent)

            Text(copy.confirmPairingTitle)
                .font(.title3.weight(.semibold))
                .foregroundStyle(palette.textPrimary)

            Text(copy.confirmPairingBody(name: prompt.peerName, osLabel: ByteFormatter.osLabel(prompt.peerOS)))
                .font(.subheadline)
                .foregroundStyle(palette.textSecondary)
                .multilineTextAlignment(.center)

            Text(prompt.formattedCode)
                .font(.system(size: 38, weight: .bold, design: .monospaced))
                .tracking(4)
                .foregroundStyle(palette.textPrimary)
                .padding(.vertical, 14)
                .padding(.horizontal, 28)
                .background(palette.bgElevated, in: RoundedRectangle(cornerRadius: 16))

            Text(copy.shortPinCountdown(pin: prompt.peerShortPin, seconds: remainingSeconds))
                .font(.caption)
                .foregroundStyle(palette.textMuted)

            HStack(spacing: 12) {
                Button(copy.reject, role: .cancel) {
                    vm.respondPairing(accepted: false)
                }
                .buttonStyle(.bordered)
                .frame(maxWidth: .infinity)

                Button(copy.confirmTrustButton) {
                    vm.respondPairing(accepted: true)
                }
                .buttonStyle(.borderedProminent)
                .tint(palette.accent)
                .frame(maxWidth: .infinity)
            }
            .padding(.top, 6)
        }
        .padding(24)
        .background(palette.bgCanvas.ignoresSafeArea())
        .interactiveDismissDisabled()
        .onReceive(timer) { _ in
            remainingSeconds = max(0, Int(prompt.expiresAt.timeIntervalSinceNow.rounded(.up)))
        }
        .presentationDetents([.medium])
    }
}
