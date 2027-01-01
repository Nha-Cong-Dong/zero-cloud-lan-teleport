import SwiftUI
import TeleportApp

@main
struct ZCLTeleportApp: App {
    @StateObject private var viewModel = AppViewModel()
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            Group {
                if let error = viewModel.startupError {
                    VStack(spacing: TeleportDimens.spacing16) {
                        TeleportIconView(.warning, size: 40)
                            .foregroundColor(.red)
                        Text(viewModel.copy.startupFailedTitle)
                            .font(TeleportTypography.section)
                        Text(error)
                            .font(TeleportTypography.caption)
                            .foregroundStyle(.secondary)
                            .multilineTextAlignment(.center)
                            .padding(.horizontal)
                    }
                    .padding()
                } else if viewModel.needsOnboarding {
                    OnboardingView()
                        .environmentObject(viewModel)
                } else {
                    DeviceListView()
                        .environmentObject(viewModel)
                }
            }
            .preferredColorScheme(viewModel.preferredColorScheme)
            .sheet(item: $viewModel.activePairingPrompt) { prompt in
                PairingSheet(prompt: prompt)
                    .environmentObject(viewModel)
            }
            .sheet(
                item: Binding<IncomingOfferPrompt?>(
                    get: {
                        guard let offer = viewModel.activeIncomingOffer else { return nil }
                        // Nếu người dùng đang mở trực tiếp cuộc trò chuyện với máy gửi, hiện inline trong ChatView
                        return viewModel.activeChatDeviceId == offer.deviceId ? nil : offer
                    },
                    set: { if $0 == nil { viewModel.activeIncomingOffer = nil } }
                )
            ) { offer in
                IncomingOfferSheet(offer: offer)
                    .environmentObject(viewModel)
            }
            .sheet(isPresented: $viewModel.showWebGuest) {
                WebGuestView()
                    .environmentObject(viewModel)
            }
            .onChange(of: scenePhase) { newPhase in
                viewModel.handleScenePhase(newPhase)
            }
            .onOpenURL { url in
                viewModel.handleIncomingURL(url)
            }
        }
    }
}
