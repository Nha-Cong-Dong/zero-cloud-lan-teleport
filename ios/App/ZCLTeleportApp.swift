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
                    VStack(spacing: 16) {
                        Image(systemName: "exclamationmark.triangle")
                            .font(.system(size: 40, weight: .regular))
                            .foregroundStyle(.red)
                        Text(viewModel.copy.startupFailedTitle)
                            .font(.headline)
                        Text(error)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                            .multilineTextAlignment(.center)
                            .padding(.horizontal)
                    }
                    .padding()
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
            .alert(
                viewModel.copy.incomingOfferTitle,
                isPresented: Binding(
                    get: { viewModel.activeIncomingOffer != nil },
                    set: { if !$0 { viewModel.activeIncomingOffer = nil } }
                ),
                presenting: viewModel.activeIncomingOffer
            ) { offer in
                Button(viewModel.copy.reject, role: .cancel) {
                    viewModel.respondOffer(transferId: offer.transferId, accept: false)
                }
                Button(viewModel.copy.acceptFiles) {
                    viewModel.respondOffer(transferId: offer.transferId, accept: true)
                }
            } message: { offer in
                Text(
                    viewModel.copy.incomingOfferMessage(
                        name: offer.deviceName,
                        count: offer.files.count,
                        sizeText: ByteFormatter.format(offer.totalBytes)
                    )
                )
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
