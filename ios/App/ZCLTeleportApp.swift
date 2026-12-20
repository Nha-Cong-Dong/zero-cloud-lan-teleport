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
                        Text("Không thể khởi động ZCL Teleport")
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
                "Lời mời nhận tệp",
                isPresented: Binding(
                    get: { viewModel.activeIncomingOffer != nil },
                    set: { if !$0 { viewModel.activeIncomingOffer = nil } }
                ),
                presenting: viewModel.activeIncomingOffer
            ) { offer in
                Button("Từ chối", role: .cancel) {
                    viewModel.respondOffer(transferId: offer.transferId, accept: false)
                }
                Button("Nhận tệp") {
                    viewModel.respondOffer(transferId: offer.transferId, accept: true)
                }
            } message: { offer in
                Text("\(offer.deviceName) muốn gửi \(offer.files.count) tệp (\(ByteFormatter.format(offer.totalBytes))).")
            }
            .onChange(of: scenePhase) { newPhase in
                viewModel.handleScenePhase(newPhase)
            }
        }
    }
}
