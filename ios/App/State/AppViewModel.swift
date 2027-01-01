import Foundation
import Photos
import SwiftUI
import TeleportApp
import TeleportCore
import TeleportNet
import TeleportTrust
import UIKit
import UserNotifications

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

    // Điều hướng, Share Extension & luồng mới (M2–M5)
    @Published public var selectedDeviceId: String?
    @Published public var activeChatDeviceId: String?
    @Published public var pendingShareURLs: [URL] = []
    @Published public var showWebGuest: Bool = false

    public private(set) var node: TeleportNode?
    private var eventTask: Task<Void, Never>?
    private var backgroundTaskId: UIBackgroundTaskIdentifier = .invalid
    private var pendingShareManifestURL: URL?

    public init() {
        setupNode()
    }

    public var copy: AppCopy {
        AppCopy(language: settings.language)
    }

    public var needsOnboarding: Bool {
        !settings.onboardingCompleted
    }

    private func setupNode() {
        let fm = FileManager.default
        guard let appSupport = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask).first,
              let caches = fm.urls(for: .cachesDirectory, in: .userDomainMask).first,
              let documents = fm.urls(for: .documentDirectory, in: .userDomainMask).first else {
            startupError = copy.storageUnavailable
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
            registerNotificationCategories()
            startNode()
        } catch {
            startupError = copy.identityError(error.localizedDescription)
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
                self.statusBanner = self.copy.portBindError(error.localizedDescription)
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
                statusBanner = copy.pairedSuccess(dev.displayName)
                await refreshSnapshot()
            case let .failure(err):
                statusBanner = copy.pairedFailure(err.localizedDescription)
            }
        case let .incomingOffer(offer):
            // Tự động nhận nếu người dùng bật toàn cục hoặc riêng cho máy gửi
            let peerAuto = trustedDevices.first(where: { $0.deviceId == offer.deviceId })?.autoAccept ?? false
            if settings.autoAcceptAll || peerAuto {
                respondOffer(transferId: offer.transferId, accept: true)
            } else {
                activeIncomingOffer = offer
                scheduleOfferNotificationIfNeeded(offer)
            }
        case let .chatUpdated(deviceId):
            if let node {
                let items = await node.chatHistory.items(for: deviceId)
                chatItemsByDevice[deviceId] = items
                if settings.autoSaveMediaToPhotos,
                   let latest = items.last,
                   !latest.isOutgoing,
                   latest.status == .completed,
                   !latest.savedFilePaths.isEmpty {
                    saveMediaFilesToPhotosIfApplicable(latest.savedFilePaths)
                }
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

    /// Sắp xếp thiết bị tin cậy khớp Android: ghim → đang truyền/chờ → trực tuyến → hoạt động gần nhất.
    public func sortedTrustedDevices(filter: String = "") -> [TrustedDevice] {
        let query = filter.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let filtered = query.isEmpty ? trustedDevices : trustedDevices.filter {
            $0.displayName.lowercased().contains(query) || $0.name.lowercased().contains(query)
        }
        return filtered.sorted { lhs, rhs in
            if lhs.pinned != rhs.pinned { return lhs.pinned }
            let lhsActive = hasActiveTransfer(deviceId: lhs.deviceId)
            let rhsActive = hasActiveTransfer(deviceId: rhs.deviceId)
            if lhsActive != rhsActive { return lhsActive }
            let lhsOnline = connectedDeviceIds.contains(lhs.deviceId)
            let rhsOnline = connectedDeviceIds.contains(rhs.deviceId)
            if lhsOnline != rhsOnline { return lhsOnline }
            let lhsTs = chatItemsByDevice[lhs.deviceId]?.last?.timestamp ?? lhs.pairedAt
            let rhsTs = chatItemsByDevice[rhs.deviceId]?.last?.timestamp ?? rhs.pairedAt
            if lhsTs != rhsTs { return lhsTs > rhsTs }
            return lhs.displayName.localizedCaseInsensitiveCompare(rhs.displayName) == .orderedAscending
        }
    }

    public func hasActiveTransfer(deviceId: String) -> Bool {
        if activeIncomingOffer?.deviceId == deviceId { return true }
        return chatItemsByDevice[deviceId]?.contains(where: {
            $0.status == .transferring || $0.status == .pendingOffer || $0.status == .paused
        }) ?? false
    }

    // MARK: - Onboarding & Cài đặt

    public func completeOnboarding(deviceName: String, language: AppLanguage) {
        var updated = settings
        let trimmed = deviceName.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty {
            updated.deviceName = trimmed
        }
        updated.language = language
        updated.onboardingCompleted = true
        saveSettings(updated)
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge]) { _, _ in }
    }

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
            statusBanner = copy.settingsSaveError(error.localizedDescription)
        }
    }

    // MARK: - Thiết bị & Ghép đôi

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
            if selectedDeviceId == deviceId { selectedDeviceId = nil }
            await refreshSnapshot()
        }
    }

    public func updateDevice(_ deviceId: String, mutate: @escaping @Sendable (inout TrustedDevice) -> Void) {
        guard let node else { return }
        try? node.trustStore.updateDevice(deviceId, mutate: mutate)
        Task { await refreshSnapshot() }
    }

    public func reconnect(deviceId: String) {
        Task {
            await node?.reconnect(deviceId: deviceId)
            await refreshSnapshot()
        }
    }

    // MARK: - Nhắn tin, Truyền tệp & Lịch sử

    public func sendText(_ text: String, to deviceId: String) {
        Task { try? await node?.sendChatText(to: deviceId, text: text) }
    }

    public func sendFiles(_ urls: [URL], to deviceId: String) {
        Task { try? await node?.sendFiles(to: deviceId, urls: urls) }
    }

    public func sendPendingShare(to deviceIds: [String]) {
        guard !deviceIds.isEmpty, !pendingShareURLs.isEmpty else { return }
        let urls = pendingShareURLs
        clearPendingShare(deleteFiles: false)
        Task {
            await node?.sendFilesToMultiple(deviceIds: deviceIds, urls: urls)
            statusBanner = copy.shareModeSendCount(deviceIds.count)
        }
    }

    public func clearPendingShare(deleteFiles: Bool = true) {
        if deleteFiles {
            for url in pendingShareURLs {
                try? FileManager.default.removeItem(at: url)
            }
            if let manifest = pendingShareManifestURL {
                try? FileManager.default.removeItem(at: manifest)
            }
        }
        pendingShareURLs = []
        pendingShareManifestURL = nil
    }

    public func respondOffer(transferId: String, accept: Bool, alwaysAcceptDeviceId: String? = nil) {
        if let devId = alwaysAcceptDeviceId, accept {
            updateDevice(devId) { $0.autoAccept = true }
        }
        if activeIncomingOffer?.transferId == transferId {
            activeIncomingOffer = nil
        }
        Task { await node?.respondToOffer(transferId: transferId, accept: accept) }
    }

    public func pauseTransfer(_ transferId: String, deviceId: String) {
        Task { await node?.pauseTransfer(transferId: transferId, deviceId: deviceId) }
    }

    public func resumeTransfer(_ transferId: String, deviceId: String) {
        Task { await node?.resumeTransfer(transferId: transferId, deviceId: deviceId) }
    }

    public func cancelTransfer(_ transferId: String, deviceId: String) {
        Task { await node?.cancelTransfer(transferId: transferId, deviceId: deviceId) }
    }

    public func deleteChatItem(deviceId: String, itemId: String) {
        Task { await node?.deleteChatItem(deviceId: deviceId, itemId: itemId) }
    }

    public func clearHistory(deviceId: String) {
        Task { await node?.clearHistory(deviceId: deviceId) }
    }

    public func clearAllHistory() {
        Task {
            await node?.clearAllHistory()
            await refreshSnapshot()
        }
    }

    public func sendClipboard(to deviceId: String) {
        let peerEnabled = trustedDevices.first(where: { $0.deviceId == deviceId })?.clipboardSync ?? false
        guard peerEnabled else {
            statusBanner = copy.clipboardDisabledNotice
            return
        }
        if let text = UIPasteboard.general.string, !text.isEmpty {
            sendText(text, to: deviceId)
            statusBanner = copy.clipboardSentNotice
            return
        }
        if let image = UIPasteboard.general.image, let data = image.pngData() {
            let tmp = FileManager.default.temporaryDirectory
                .appendingPathComponent("clipboard_\(Int(Date().timeIntervalSince1970)).png")
            if (try? data.write(to: tmp, options: .atomic)) != nil {
                sendFiles([tmp], to: deviceId)
                statusBanner = copy.clipboardSentNotice
                return
            }
        }
        statusBanner = copy.clipboardEmptyNotice
    }

    public func cleanOrphanPartials() {
        Task {
            let count = await node?.disk.cleanOrphanPartials() ?? 0
            statusBanner = copy.cleanedPartials(count)
        }
    }

    public func copyDiagnosticSummary() {
        Task {
            guard let summary = await node?.diagnosticSummary() else { return }
            UIPasteboard.general.string = summary
            statusBanner = copy.diagCopiedBanner
        }
    }

    // MARK: - Share Extension URL Import

    public func handleIncomingURL(_ url: URL) {
        guard url.scheme == "zclteleport" else { return }
        let host = url.host?.lowercased() ?? ""
        guard host == "share-import" || host == "share" else { return }
        let components = URLComponents(url: url, resolvingAgainstBaseURL: false)

        if let manifestPath = components?.queryItems?.first(where: { $0.name == "manifest" })?.value {
            let manifestURL = URL(fileURLWithPath: manifestPath)
            if let data = try? Data(contentsOf: manifestURL),
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let paths = obj["files"] as? [String] {
                let urls = paths.map { URL(fileURLWithPath: $0) }.filter {
                    FileManager.default.fileExists(atPath: $0.path)
                }
                if !urls.isEmpty {
                    pendingShareManifestURL = manifestURL
                    pendingShareURLs = urls
                    return
                }
            }
        }

        // Fallback cho sideload không có App Group: đọc từ App Group mặc định nếu tồn tại
        if let container = FileManager.default.containerURL(
            forSecurityApplicationGroupIdentifier: "group.io.github.tungkernel.teleport.ios"
        ) {
            let manifestURL = container
                .appendingPathComponent("PendingShare", isDirectory: true)
                .appendingPathComponent("pending_share.json")
            if let data = try? Data(contentsOf: manifestURL),
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let paths = obj["files"] as? [String] {
                let urls = paths.map { URL(fileURLWithPath: $0) }.filter {
                    FileManager.default.fileExists(atPath: $0.path)
                }
                if !urls.isEmpty {
                    pendingShareManifestURL = manifestURL
                    pendingShareURLs = urls
                    return
                }
            }
        }
    }

    // MARK: - Ảnh & Thông báo cục bộ

    public func saveMediaFilesToPhotosIfApplicable(_ paths: [String]) {
        let imageExts: Set<String> = ["jpg", "jpeg", "png", "heic", "heif", "gif", "webp"]
        let videoExts: Set<String> = ["mp4", "mov", "m4v"]
        let mediaURLs = paths.map { URL(fileURLWithPath: $0) }.filter { url in
            let ext = url.pathExtension.lowercased()
            return imageExts.contains(ext) || videoExts.contains(ext)
        }
        guard !mediaURLs.isEmpty else { return }
        PHPhotoLibrary.requestAuthorization(for: .addOnly) { status in
            guard status == .authorized || status == .limited else { return }
            PHPhotoLibrary.shared().performChanges {
                for url in mediaURLs {
                    if videoExts.contains(url.pathExtension.lowercased()) {
                        PHAssetChangeRequest.creationRequestForAssetFromVideo(atFileURL: url)
                    } else {
                        PHAssetChangeRequest.creationRequestForAssetFromImage(atFileURL: url)
                    }
                }
            }
        }
    }

    private func registerNotificationCategories() {
        let acceptAction = UNNotificationAction(
            identifier: "ACCEPT_OFFER",
            title: copy.accept,
            options: [.foreground]
        )
        let declineAction = UNNotificationAction(
            identifier: "DECLINE_OFFER",
            title: copy.reject,
            options: [.destructive]
        )
        let offerCategory = UNNotificationCategory(
            identifier: "INCOMING_OFFER",
            actions: [acceptAction, declineAction],
            intentIdentifiers: [],
            options: []
        )
        UNUserNotificationCenter.current().setNotificationCategories([offerCategory])
    }

    private func scheduleOfferNotificationIfNeeded(_ offer: IncomingOfferPrompt) {
        guard UIApplication.shared.applicationState != .active else { return }
        let content = UNMutableNotificationContent()
        content.title = copy.incomingOfferTitle
        content.body = copy.incomingOfferMessage(
            name: offer.deviceName,
            count: offer.files.count,
            sizeText: ByteFormatter.format(offer.totalBytes)
        )
        content.sound = .default
        content.categoryIdentifier = "INCOMING_OFFER"
        content.userInfo = ["transfer_id": offer.transferId]
        let req = UNNotificationRequest(
            identifier: "offer-\(offer.transferId)",
            content: content,
            trigger: nil
        )
        UNUserNotificationCenter.current().add(req)
    }

    // MARK: - Thuộc tính hỗ trợ UI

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

    public var localFingerprint: String {
        node?.identity.fingerprint ?? "---"
    }

    public var primaryPairingUri: String? {
        guard boundPort > 0, let ip = localAddresses.first else { return nil }
        return "teleport://\(ip):\(boundPort)"
    }
}
