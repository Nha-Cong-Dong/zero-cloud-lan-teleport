import Foundation
import SwiftUI
import TeleportApp
import TeleportCore
import TeleportNet
import TeleportTrust
import UIKit

@MainActor
public final class AppViewModel: ObservableObject {
    @Published public var settings: AppSettings = AppSettings()
    @Published public var trustedDevices: [TrustedDevice] = []
    @Published public var connectedDeviceIds: Set<String> = []
    @Published public var discoveredDevices: [DiscoveredServiceRecord] = []
    @Published public var localAddresses: [String] = []
    @Published public var boundPort: UInt16 = 0
    @Published public var activePairingPrompt: PairingPrompt?
    @Published public var activeIncomingOffer: IncomingOfferPrompt?
    @Published public var waitingForPairing: Bool = false
    @Published public var statusBanner: String?
    @Published public var startupError: String?
    @Published public var chatItemsByDevice: [String: [ChatItem]] = [:]

    public private(set) var node: TeleportNode?
    private var eventTask: Task<Void, Never>?
    private var backgroundTaskId: UIBackgroundTaskIdentifier = .invalid

    public init() {
        setupNode()
    }

    private func setupNode() {
        let fm = FileManager.default
        guard let appSupport = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask).first,
              let caches = fm.urls(for: .cachesDirectory, in: .userDomainMask).first,
              let documents = fm.urls(for: .documentDirectory, in: .userDomainMask).first else {
            startupError = "Không truy cập được thư mục lưu trữ cục bộ của iOS."
            return
        }
        let configDir = appSupport.appendingPathComponent("ZCLTeleport", isDirectory: true)
        do {
            let created = try TeleportNode(
                configDirectory: configDir,
                cachesDirectory: caches,
                documentsDirectory: documents,
                defaultDeviceName: UIDevice.current.name
            )
            self.node = created
            self.settings = created.settingsStore.load()
            self.localAddresses = LANInterfaces.localIPv4Addresses()
            startNode()
        } catch {
            startupError = "Lỗi danh tính thiết bị: \(error.localizedDescription)"
        }
    }

    public func startNode() {
        guard let node else { return }
        eventTask?.cancel()
        eventTask = Task {
            let stream = await node.events()
            for await event in stream {
                await self.handle(event: event)
            }
        }
        Task {
            do {
                try await node.start()
                await refreshSnapshot()
            } catch {
                self.statusBanner = "Không mở được cổng mạng nội bộ: \(error.localizedDescription)"
            }
        }
    }

    public func handleScenePhase(_ phase: ScenePhase) {
        switch phase {
        case .active:
            endBackgroundTaskIfNeeded()
            localAddresses = LANInterfaces.localIPv4Addresses()
            if boundPort == 0 {
                startNode()
            }
        case .background:
            // Xin quỹ thời gian nền ngắn của iOS để hoàn tất lượt truyền hoặc đóng gọn mDNS.
            backgroundTaskId = UIApplication.shared.beginBackgroundTask(withName: "ZCLTeleportCleanup") { [weak self] in
                Task { @MainActor in
                    await self?.node?.stop()
                    self?.endBackgroundTaskIfNeeded()
                }
            }
        default:
            break
        }
    }

    private func endBackgroundTaskIfNeeded() {
        if backgroundTaskId != .invalid {
            UIApplication.shared.endBackgroundTask(backgroundTaskId)
            backgroundTaskId = .invalid
        }
    }

    private func handle(event: NodeEvent) async {
        switch event {
        case .stateChanged:
            await refreshSnapshot()
        case let .discoveredChanged(records):
            discoveredDevices = records
            localAddresses = LANInterfaces.localIPv4Addresses()
        case let .pairingPrompt(prompt):
            activePairingPrompt = prompt
        case let .pairingFinished(result):
            activePairingPrompt = nil
            switch result {
            case let .success(dev):
                statusBanner = "Đã ghép đôi thành công với \(dev.name)."
                await refreshSnapshot()
            case let .failure(err):
                statusBanner = "Ghép đôi không thành công: \(err.localizedDescription)"
            }
        case let .incomingOffer(offer):
            activeIncomingOffer = offer
        case let .chatUpdated(deviceId):
            if let node {
                chatItemsByDevice[deviceId] = await node.chatHistory.items(for: deviceId)
            }
        case let .transferStateChanged(isActive):
            UIApplication.shared.isIdleTimerDisabled = isActive
        }
    }

    public func refreshSnapshot() async {
        guard let node else { return }
        boundPort = await node.boundPort
        localAddresses = LANInterfaces.localIPv4Addresses()
        trustedDevices = (try? node.trustStore.allDevices()) ?? []
        var connected: Set<String> = []
        for dev in trustedDevices {
            if await node.isConnected(deviceId: dev.deviceId) {
                connected.insert(dev.deviceId)
            }
            chatItemsByDevice[dev.deviceId] = await node.chatHistory.items(for: dev.deviceId)
        }
        connectedDeviceIds = connected
    }

    // MARK: - Hành động từ UI

    public func saveSettings(_ updated: AppSettings) {
        guard let node else { return }
        settings = updated
        do {
            try node.settingsStore.save(updated)
            Task {
                try? await node.start()
                await refreshSnapshot()
            }
        } catch {
            statusBanner = "Không lưu được cài đặt: \(error.localizedDescription)"
        }
    }

    public func toggleWaitingForPairing(_ enabled: Bool) {
        waitingForPairing = enabled
        Task { await node?.setWaitingForPairing(enabled) }
    }

    public func pairWith(host: String, port: UInt16) {
        Task { await node?.pairWith(host: host, port: port) }
    }

    public func respondPairing(accepted: Bool) {
        guard let prompt = activePairingPrompt else { return }
        Task { await node?.pairing.submitUserDecision(sessionId: prompt.id, accepted: accepted) }
    }

    public func unpair(deviceId: String) {
        Task {
            try? await node?.unpair(deviceId: deviceId)
            await refreshSnapshot()
        }
    }

    public func sendText(_ text: String, to deviceId: String) {
        Task { try? await node?.sendChatText(to: deviceId, text: text) }
    }

    public func sendFiles(_ urls: [URL], to deviceId: String) {
        Task { try? await node?.sendFiles(to: deviceId, urls: urls) }
    }

    public func respondOffer(transferId: String, accept: Bool) {
        activeIncomingOffer = nil
        Task { await node?.respondToOffer(transferId: transferId, accept: accept) }
    }

    public func cleanOrphanPartials() {
        Task {
            let count = await node?.disk.cleanOrphanPartials() ?? 0
            statusBanner = count > 0 ? "Đã dọn \(count) thư mục nhận dở." : "Không có tệp nhận dở nào."
        }
    }

    public var preferredColorScheme: ColorScheme? {
        switch settings.themeMode {
        case .system: return nil
        case .light: return .light
        case .dark: return .dark
        }
    }

    public var localShortPin: String {
        node?.identity.shortPin ?? "---"
    }

    public var localDeviceId: String {
        node?.identity.deviceId ?? "---"
    }
}
