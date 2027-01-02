import Foundation
import Photos
import SwiftUI
import TeleportApp
import TeleportCore
import TeleportNet
import TeleportTrust
import UIKit
import UserNotifications

/// Delegate thông báo cục bộ cho phép hiển thị banner khi ứng dụng ở tiền cảnh
/// và xử lý trực tiếp hai nút thao tác Nhận / Từ chối trên thông báo.
private final class TeleportNotificationDelegate: NSObject, UNUserNotificationCenterDelegate, @unchecked Sendable {
    private weak var viewModel: AppViewModel?

    init(viewModel: AppViewModel) {
        self.viewModel = viewModel
        super.init()
    }

    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification,
        withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void
    ) {
        completionHandler([.banner, .sound, .list])
    }

    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse,
        withCompletionHandler completionHandler: @escaping () -> Void
    ) {
        let transferId = response.notification.request.content.userInfo["transfer_id"] as? String
        let actionId = response.actionIdentifier
        if let transferId {
            Task { @MainActor [weak self] in
                guard let vm = self?.viewModel else { return }
                if actionId == "ACCEPT_OFFER" {
                    vm.respondOffer(transferId: transferId, accept: true)
                } else if actionId == "DECLINE_OFFER" {
                    vm.respondOffer(transferId: transferId, accept: false)
                }
            }
        }
        completionHandler()
    }
}

@MainActor
public final class AppViewModel: ObservableObject {
    private static let appGroupId = "group.io.github.tungkernel.teleport.ios"
    private static let savedPhotosDefaultsKey = "io.github.tungkernel.teleport.savedToPhotosPaths"
    private static let maxTrackedSavedPhotos = 2000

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
    private var notificationDelegate: TeleportNotificationDelegate?
    private var savedToPhotosPaths: Set<String> = []

    public init() {
        loadSavedPhotosTracker()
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
            pruneStalePendingShareFiles()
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
            // Tự động nhận nếu người dùng bật toàn cục hoặc riêng cho máy gửi.
            let peerAuto = trustedDevices.first(where: { $0.deviceId == offer.deviceId })?.autoAccept ?? false
            if settings.autoAcceptAll || peerAuto {
                respondOffer(transferId: offer.transferId, accept: true)
            } else {
                activeIncomingOffer = offer
                scheduleOfferNotificationIfNeeded(offer)
            }
        case let .incomingOfferExpired(transferId):
            if activeIncomingOffer?.transferId == transferId {
                activeIncomingOffer = nil
            }
            UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: ["offer-\(transferId)"])
        case let .chatUpdated(deviceId):
            if let node {
                let items = await node.chatHistory.items(for: deviceId)
                chatItemsByDevice[deviceId] = items
                if settings.autoSaveMediaToPhotos {
                    let unsavedPaths = items
                        .filter { !$0.isOutgoing && $0.status == .completed && !$0.savedFilePaths.isEmpty }
                        .flatMap(\.savedFilePaths)
                        .filter { !savedToPhotosPaths.contains($0) }
                    if !unsavedPaths.isEmpty {
                        saveMediaFilesToPhotosIfApplicable(unsavedPaths, deduplicate: true)
                    }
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

    /// Sắp xếp thiết bị tin cậy khớp Android: ghim -> đang truyền/chờ -> trực tuyến -> hoạt động gần nhất.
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
        let manifestToRemove = pendingShareManifestURL
        pendingShareURLs = []
        pendingShareManifestURL = nil
        if let manifestToRemove {
            try? FileManager.default.removeItem(at: manifestToRemove)
        }
        Task {
            // Giao `cleanupSourcesWhenDone: true` để TeleportNode tự dọn bản sao tạm trong PendingShare sau khi gửi xong.
            await node?.sendFilesToMultiple(deviceIds: deviceIds, urls: urls, cleanupSourcesWhenDone: true)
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
        UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: ["offer-\(transferId)"])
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
                Task {
                    try? await node?.sendFiles(to: deviceId, urls: [tmp], cleanupSourcesWhenDone: true)
                }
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

    // MARK: - Share Extension URL Import (chặt trong App Group PendingShare, chống đọc file ngoài vùng)

    public func handleIncomingURL(_ url: URL) {
        guard url.scheme?.lowercased() == "zclteleport" else { return }
        let host = url.host?.lowercased() ?? ""
        guard host == "share-import" || host == "share" else { return }

        guard let container = FileManager.default.containerURL(
            forSecurityApplicationGroupIdentifier: Self.appGroupId
        ) else {
            statusBanner = copy.shareImportGroupUnavailable
            return
        }

        let pendingDir = container
            .appendingPathComponent("PendingShare", isDirectory: true)
            .resolvingSymlinksInPath()
            .standardizedFileURL

        let components = URLComponents(url: url, resolvingAgainstBaseURL: false)
        let manifestName: String
        if let rawManifest = components?.queryItems?.first(where: { $0.name == "manifest" })?.value {
            guard Self.isSafeManifestFilename(rawManifest) else {
                statusBanner = copy.shareImportInvalidManifest
                return
            }
            manifestName = rawManifest
        } else {
            manifestName = "pending_share.json"
        }

        let manifestCandidate = pendingDir.appendingPathComponent(manifestName)
        guard !Self.isSymbolicLink(manifestCandidate) else {
            statusBanner = copy.shareImportInvalidManifest
            return
        }
        let manifestURL = manifestCandidate.resolvingSymlinksInPath().standardizedFileURL
        guard Self.isStrictlyInside(url: manifestURL, directory: pendingDir) else {
            statusBanner = copy.shareImportInvalidManifest
            return
        }

        guard let data = try? Data(contentsOf: manifestURL),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let entries = obj["files"] as? [String] else {
            statusBanner = copy.shareImportInvalidManifest
            return
        }

        var safeURLs: [URL] = []
        for entry in entries {
            guard !entry.isEmpty, !entry.contains("..") else { continue }
            let candidate: URL
            if entry.contains("/") || entry.contains("\\") {
                candidate = URL(fileURLWithPath: entry)
            } else {
                candidate = pendingDir.appendingPathComponent(entry)
            }
            guard !Self.isSymbolicLink(candidate) else { continue }
            let resolved = candidate.resolvingSymlinksInPath().standardizedFileURL
            guard Self.isStrictlyInside(url: resolved, directory: pendingDir),
                  FileManager.default.fileExists(atPath: resolved.path) else {
                continue
            }
            safeURLs.append(resolved)
        }

        guard !safeURLs.isEmpty else {
            statusBanner = copy.shareImportInvalidManifest
            return
        }
        pendingShareManifestURL = manifestURL
        pendingShareURLs = safeURLs
    }

    private static func isSafeManifestFilename(_ name: String) -> Bool {
        guard !name.isEmpty,
              name.count <= 128,
              name.hasSuffix(".json"),
              !name.hasPrefix("."),
              !name.contains("/"),
              !name.contains("\\"),
              !name.contains(".."),
              URL(fileURLWithPath: name).lastPathComponent == name else {
            return false
        }
        return name.utf8.allSatisfy { b in
            (b >= 48 && b <= 57) || (b >= 65 && b <= 90) || (b >= 97 && b <= 122) || b == 45 || b == 95 || b == 46
        }
    }

    private static func isStrictlyInside(url: URL, directory: URL) -> Bool {
        let dirPath = directory.standardizedFileURL.path
        let prefix = dirPath.hasSuffix("/") ? dirPath : dirPath + "/"
        let targetPath = url.standardizedFileURL.path
        return targetPath.hasPrefix(prefix) && targetPath != dirPath
    }

    private static func isSymbolicLink(_ url: URL) -> Bool {
        (try? url.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink) == true
    }

    private func pruneStalePendingShareFiles() {
        guard let container = FileManager.default.containerURL(
            forSecurityApplicationGroupIdentifier: Self.appGroupId
        ) else { return }
        let pendingDir = container.appendingPathComponent("PendingShare", isDirectory: true)
        guard let entries = try? FileManager.default.contentsOfDirectory(
            at: pendingDir,
            includingPropertiesForKeys: [.contentModificationDateKey]
        ) else { return }
        let cutoff = Date().addingTimeInterval(-86_400)
        for item in entries {
            let values = try? item.resourceValues(forKeys: [.contentModificationDateKey])
            if let modified = values?.contentModificationDate, modified < cutoff {
                try? FileManager.default.removeItem(at: item)
            }
        }
    }

    // MARK: - Ảnh & Thông báo cục bộ (tránh lưu trùng vào thư viện Ảnh)

    public func saveMediaFilesToPhotosIfApplicable(_ paths: [String], deduplicate: Bool = false) {
        let imageExts: Set<String> = ["jpg", "jpeg", "png", "heic", "heif", "gif", "webp"]
        let videoExts: Set<String> = ["mp4", "mov", "m4v"]
        let filteredPaths = paths.filter { path in
            let ext = (path as NSString).pathExtension.lowercased()
            guard imageExts.contains(ext) || videoExts.contains(ext) else { return false }
            if deduplicate && savedToPhotosPaths.contains(path) { return false }
            return FileManager.default.fileExists(atPath: path)
        }
        guard !filteredPaths.isEmpty else { return }

        if deduplicate {
            for p in filteredPaths {
                savedToPhotosPaths.insert(p)
            }
            persistSavedPhotosTracker()
        }

        let mediaURLs = filteredPaths.map { URL(fileURLWithPath: $0) }
        PHPhotoLibrary.requestAuthorization(for: .addOnly) { [weak self] status in
            guard status == .authorized || status == .limited else {
                if deduplicate {
                    Task { @MainActor in
                        self?.revertSavedPhotoPaths(filteredPaths)
                    }
                }
                return
            }
            PHPhotoLibrary.shared().performChanges({
                for url in mediaURLs {
                    if videoExts.contains(url.pathExtension.lowercased()) {
                        PHAssetChangeRequest.creationRequestForAssetFromVideo(atFileURL: url)
                    } else {
                        PHAssetChangeRequest.creationRequestForAssetFromImage(atFileURL: url)
                    }
                }
            }, completionHandler: { [weak self] success, _ in
                if !success && deduplicate {
                    Task { @MainActor in
                        self?.revertSavedPhotoPaths(filteredPaths)
                    }
                }
            })
        }
    }

    private func revertSavedPhotoPaths(_ paths: [String]) {
        for p in paths {
            savedToPhotosPaths.remove(p)
        }
        persistSavedPhotosTracker()
    }

    private func loadSavedPhotosTracker() {
        if let list = UserDefaults.standard.stringArray(forKey: Self.savedPhotosDefaultsKey) {
            savedToPhotosPaths = Set(list)
        }
    }

    private func persistSavedPhotosTracker() {
        var arr = Array(savedToPhotosPaths)
        if arr.count > Self.maxTrackedSavedPhotos {
            arr = Array(arr.suffix(Self.maxTrackedSavedPhotos))
            savedToPhotosPaths = Set(arr)
        }
        UserDefaults.standard.set(arr, forKey: Self.savedPhotosDefaultsKey)
    }

    private func registerNotificationCategories() {
        let delegate = TeleportNotificationDelegate(viewModel: self)
        self.notificationDelegate = delegate
        UNUserNotificationCenter.current().delegate = delegate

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
        // Chỉ bỏ qua thông báo khi người dùng đang mở đúng cuộc trò chuyện với máy gửi ở tiền cảnh.
        if UIApplication.shared.applicationState == .active && activeChatDeviceId == offer.deviceId {
            return
        }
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
