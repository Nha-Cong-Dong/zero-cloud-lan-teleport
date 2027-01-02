import Foundation
import TeleportApp

/// Bảng chuỗi song ngữ Việt / Anh đồng bộ với Desktop và Android cho bản iOS.
public struct AppCopy: Sendable {
    public let isVi: Bool

    public init(language: AppLanguage) {
        self.isVi = Self.resolveIsVietnamese(language)
    }

    public static func resolveIsVietnamese(_ language: AppLanguage) -> Bool {
        switch language {
        case .vi: return true
        case .en: return false
        case .system:
            let preferred = Locale.preferredLanguages.first?.lowercased() ?? "vi"
            return preferred.hasPrefix("vi")
        }
    }

    // MARK: - Chung
    public var appName: String { "ZCL Teleport" }
    public var cancel: String { isVi ? "Hủy" : "Cancel" }
    public var close: String { isVi ? "Đóng" : "Close" }
    public var done: String { isVi ? "Xong" : "Done" }
    public var save: String { isVi ? "Lưu" : "Save" }
    public var accept: String { isVi ? "Nhận" : "Accept" }
    public var reject: String { isVi ? "Từ chối" : "Decline" }
    public var pause: String { isVi ? "Tạm dừng" : "Pause" }
    public var resume: String { isVi ? "Tiếp tục" : "Resume" }
    public var retry: String { isVi ? "Gửi lại" : "Retry" }
    public var copyText: String { isVi ? "Sao chép" : "Copy" }
    public var copied: String { isVi ? "Đã sao chép" : "Copied" }
    public var delete: String { isVi ? "Xóa" : "Delete" }
    public var share: String { isVi ? "Chia sẻ" : "Share" }
    public var open: String { isVi ? "Mở" : "Open" }
    public var pair: String { isVi ? "Ghép đôi" : "Pair" }
    public var unpair: String { isVi ? "Hủy ghép đôi" : "Unpair" }
    public var send: String { isVi ? "Gửi" : "Send" }
    public var search: String { isVi ? "Tìm kiếm" : "Search" }

    // MARK: - Chào đầu (Onboarding)
    public var onboardingTitle: String { isVi ? "Chào mừng đến với ZCL Teleport" : "Welcome to ZCL Teleport" }
    public var onboardingSubtitle: String {
        isVi
            ? "Gửi tệp, ảnh và tin nhắn trực tiếp trong mạng Wi-Fi nội bộ, không qua máy chủ ngoài."
            : "Send files, photos, and messages directly over local Wi-Fi with no cloud servers."
    }
    public var onboardingStartButton: String { isVi ? "Bắt đầu sử dụng" : "Get started" }
    public var onboardingNotifyNote: String {
        isVi
            ? "Cho phép thông báo để nhận lời mời truyền tệp kịp thời khi chuyển ứng dụng."
            : "Allow notifications to receive incoming transfer requests promptly."
    }

    // MARK: - Khởi động & Lời mời
    public var startupFailedTitle: String { isVi ? "Không thể khởi động ZCL Teleport" : "Unable to start ZCL Teleport" }
    public var storageUnavailable: String {
        isVi ? "Không truy cập được thư mục lưu trữ cục bộ của iOS." : "Cannot access local iOS storage directories."
    }
    public func identityError(_ detail: String) -> String {
        isVi ? "Lỗi danh tính thiết bị: \(detail)" : "Device identity error: \(detail)"
    }
    public func portBindError(_ detail: String) -> String {
        isVi ? "Không mở được cổng mạng nội bộ: \(detail)" : "Could not open local network port: \(detail)"
    }
    public func settingsSaveError(_ detail: String) -> String {
        isVi ? "Không lưu được cài đặt: \(detail)" : "Could not save settings: \(detail)"
    }
    public func pairedSuccess(_ name: String) -> String {
        isVi ? "Đã ghép đôi thành công với \(name)." : "Successfully paired with \(name)."
    }
    public func pairedFailure(_ detail: String) -> String {
        isVi ? "Ghép đôi không thành công: \(detail)" : "Pairing failed: \(detail)"
    }
    public func cleanedPartials(_ count: Int) -> String {
        if count > 0 {
            return isVi ? "Đã dọn \(count) thư mục nhận dở." : "Cleaned \(count) incomplete transfer folder(s)."
        }
        return isVi ? "Không có file nhận dở nào." : "No incomplete transfers to clean."
    }
    public var incomingOfferTitle: String { isVi ? "Lời mời nhận tệp" : "Incoming file offer" }
    public var acceptFiles: String { isVi ? "Nhận tệp" : "Accept files" }
    public var alwaysAcceptFromDevice: String { isVi ? "Luôn nhận từ máy này" : "Always accept from this device" }
    public func incomingOfferMessage(name: String, count: Int, sizeText: String) -> String {
        if isVi {
            return "\(name) muốn gửi \(count) tệp (\(sizeText))."
        }
        return "\(name) wants to send \(count) file(s) (\(sizeText))."
    }

    // MARK: - Danh sách thiết bị & Share Sheet
    public var thisDeviceBadge: String { isVi ? "Máy này" : "This device" }
    public var visibleSubtitle: String { isVi ? "Mọi máy trong mạng đều thấy" : "Visible to everyone on LAN" }
    public var trustedOnlySubtitle: String { isVi ? "Chỉ máy đã ghép đôi thấy" : "Visible to trusted devices only" }
    public var stealthSubtitle: String { isVi ? "Đang ẩn hoàn toàn" : "Completely hidden (stealth)" }
    public var trustedDevicesTitle: String { isVi ? "Máy tin cậy" : "Trusted devices" }
    public var findNewDevices: String { isVi ? "Tìm máy mới" : "Find new devices" }
    public var filterDevicesPlaceholder: String { isVi ? "Lọc theo tên máy..." : "Filter devices..." }
    public var selectDevicePlaceholder: String {
        isVi ? "Chọn một thiết bị để bắt đầu trò chuyện và gửi tệp." : "Select a device to chat and transfer files."
    }
    public var noPairedDevicesTitle: String { isVi ? "Chưa có máy nào được ghép đôi" : "No paired devices yet" }
    public var noPairedDevicesBody: String {
        isVi
            ? "Chạm Tìm máy mới để ghép đôi nhanh với máy tính hoặc điện thoại trong cùng Wi-Fi."
            : "Tap Find new devices to pair quickly with a computer or phone on the same Wi-Fi."
    }
    public var online: String { isVi ? "Trực tuyến" : "Online" }
    public var offline: String { isVi ? "Ngoại tuyến" : "Offline" }
    public var pinDevice: String { isVi ? "Ghim lên đầu" : "Pin to top" }
    public var unpinDevice: String { isVi ? "Bỏ ghim" : "Unpin" }
    public var deviceInfo: String { isVi ? "Thông tin máy" : "Device info" }
    public var reconnectDevice: String { isVi ? "Kết nối lại" : "Reconnect" }
    public var localAddressesTitle: String { isVi ? "Địa chỉ máy này" : "This device address" }
    public var localAddressesSection: String { isVi ? "Địa chỉ mạng nội bộ" : "Local network addresses" }
    public var noLocalAddress: String { isVi ? "Chưa có địa chỉ Wi-Fi nội bộ" : "No local Wi-Fi address" }
    public var securityDetailsSection: String { isVi ? "Chi tiết bảo mật" : "Security details" }
    public var shortPinLabel: String { isVi ? "Pin ngắn" : "Short PIN" }
    public var deviceIdLabel: String { isVi ? "Mã thiết bị" : "Device ID" }
    public var showMyQrButton: String { isVi ? "Mã QR của máy này" : "My pairing QR code" }
    public var shareModeBannerTitle: String { isVi ? "Chọn máy để gửi tệp đã chia sẻ" : "Select devices for shared files" }
    public func shareModeSendCount(_ count: Int) -> String {
        isVi ? "Gửi tới \(count) máy" : "Send to \(count) device(s)"
    }

    // MARK: - Radar & QR
    public var radarMode: String { isVi ? "Radar" : "Radar" }
    public var listMode: String { isVi ? "Danh sách" : "List" }
    public var allowIncomingPairing: String {
        isVi ? "Chờ ghép đôi (cho máy khác kết nối vào)" : "Wait for pairing (allow incoming)"
    }
    public var devicesOnLanSection: String { isVi ? "Thiết bị trong mạng nội bộ" : "Devices on local network" }
    public var scanningBonjourHint: String {
        isVi
            ? "Đang quét qua Bonjour (_teleport._tcp)... Nếu không thấy máy kia, hãy quét mã QR hoặc dùng Nhập IP ở phía trên."
            : "Scanning via Bonjour (_teleport._tcp)... If the other device does not appear, scan a QR code or enter its IP above."
    }
    public var connectByIpTitle: String { isVi ? "Nhập IP thủ công" : "Connect by IP" }
    public var connectByIpPlaceholder: String {
        isVi ? "192.168.1.10 hoặc 192.168.1.10:47474" : "192.168.1.10 or 192.168.1.10:47474"
    }
    public var connectByIpMessage: String {
        isVi
            ? "Nhập địa chỉ IPv4 (và cổng nếu khác 47474) của máy cần ghép đôi."
            : "Enter the IPv4 address (and port if not 47474) of the device to pair with."
    }
    public var scanQrTitle: String { isVi ? "Quét mã QR" : "Scan QR code" }
    public var myQrTitle: String { isVi ? "Mã QR của máy này" : "This device QR code" }
    public var myQrHint: String {
        isVi
            ? "Dùng máy tính hoặc điện thoại khác mở ZCL Teleport và quét mã này để ghép đôi trực tiếp."
            : "Scan this code from ZCL Teleport on another device to pair directly."
    }
    public var scanQrHint: String {
        isVi
            ? "Đưa mã QR từ ZCL Teleport trên máy kia vào khung để kết nối nhanh."
            : "Point the camera at a ZCL Teleport QR code on the other device."
    }
    public var qrInvalidMessage: String {
        isVi ? "Mã QR không phải địa chỉ ZCL Teleport hợp lệ." : "QR code is not a valid ZCL Teleport address."
    }
    public var cameraUnavailable: String {
        isVi ? "Không mở được máy ảnh. Hãy cấp quyền Máy ảnh trong Cài đặt iOS." : "Camera unavailable. Enable Camera permission in iOS Settings."
    }

    // MARK: - Ghép đôi (chống giả mã)
    public var confirmPairingTitle: String { isVi ? "Xác nhận ghép đôi" : "Confirm pairing" }
    public var pairingAntiSpoofWarning: String {
        isVi
            ? "Chỉ bấm Trùng khớp khi 6 chữ số trên giống hệt màn hình máy kia."
            : "Only tap Codes match if the 6 digits above are identical on the other screen."
    }
    public func pairingPeerLine(name: String, osLabel: String, deviceId: String) -> String {
        "(\(name)) · \(osLabel) · \(String(deviceId.prefix(8)))"
    }
    public func shortPinCountdown(pin: String, seconds: Int) -> String {
        isVi ? "Pin ngắn: \(pin) · Còn \(seconds) giây" : "Short PIN: \(pin) · \(seconds)s left"
    }
    public var codesDoNotMatch: String { isVi ? "Không trùng" : "Do not match" }
    public var confirmTrustButton: String { isVi ? "Trùng khớp" : "Codes match" }

    // MARK: - Trò chuyện & Truyền tệp
    public func statusPrefix(_ onlineNow: Bool) -> String {
        if isVi {
            return onlineNow ? "Trạng thái: Trực tuyến" : "Trạng thái: Ngoại tuyến"
        }
        return onlineNow ? "Status: Online" : "Status: Offline"
    }
    public func unpairConfirmTitle(_ name: String) -> String {
        isVi ? "Hủy ghép đôi với \(name)?" : "Unpair from \(name)?"
    }
    public var chooseFiles: String { isVi ? "Chọn tệp" : "Choose files" }
    public var chooseFolder: String { isVi ? "Chọn thư mục" : "Choose folder" }
    public var choosePhotosVideos: String { isVi ? "Ảnh & Video" : "Photos & Videos" }
    public var takePhoto: String { isVi ? "Chụp ảnh" : "Take photo" }
    public var sendClipboard: String { isVi ? "Dán & gửi bộ nhớ tạm" : "Paste & send clipboard" }
    public var messagePlaceholder: String { isVi ? "Nhập tin nhắn..." : "Type a message..." }
    public var searchMessagesPlaceholder: String { isVi ? "Tìm trong cuộc trò chuyện..." : "Search in conversation..." }
    public var jumpToLatest: String { isVi ? "Tin mới" : "Latest" }
    public var pendingAttachmentsLabel: String { isVi ? "Tệp chờ gửi" : "Pending files" }
    public var offlineBannerText: String {
        isVi
            ? "Thiết bị đang ngoại tuyến. Tin nhắn và tệp sẽ tự gửi khi máy trực tuyến trở lại."
            : "Device is offline. Messages and files will send automatically when back online."
    }
    public var savedToPhotosNotice: String { isVi ? "Đã lưu vào thư viện Ảnh." : "Saved to Photos library." }
    public var clipboardSentNotice: String { isVi ? "Đã gửi nội dung bộ nhớ tạm." : "Clipboard content sent." }
    public var clipboardEmptyNotice: String { isVi ? "Bộ nhớ tạm đang trống." : "Clipboard is empty." }
    public var clipboardDisabledNotice: String {
        isVi
            ? "Hãy bật Đồng bộ bộ nhớ tạm trong Thông tin máy trước."
            : "Enable Clipboard sync in Device info first."
    }
    public func fileCountLabel(_ count: Int, singleName: String?) -> String {
        if count == 1 {
            return singleName ?? (isVi ? "Tệp" : "File")
        }
        return isVi ? "\(count) tệp" : "\(count) files"
    }
    public func transferStatusLabel(_ status: TransferStatus) -> String {
        switch status {
        case .queued: return isVi ? "Đang chờ máy kia trực tuyến" : "Queued until peer is online"
        case .pendingOffer: return isVi ? "Đang chờ xác nhận" : "Waiting for confirmation"
        case .transferring: return isVi ? "Đang truyền" : "Transferring"
        case .paused: return isVi ? "Đang tạm dừng" : "Paused"
        case .completed: return isVi ? "Đã lưu vào Tệp > ZCL Teleport" : "Saved to Files > ZCL Teleport"
        case .rejected: return isVi ? "Đã từ chối" : "Declined"
        case .cancelled: return isVi ? "Đã hủy" : "Cancelled"
        case .failed: return isVi ? "Truyền không thành công" : "Transfer failed"
        }
    }

    // MARK: - Thông tin máy (DeviceInfo)
    public var nicknameLabel: String { isVi ? "Biệt danh cục bộ" : "Local nickname" }
    public var nicknamePlaceholder: String { isVi ? "Để trống để dùng tên gốc" : "Leave empty for original name" }
    public var autoAcceptPeerToggle: String { isVi ? "Tự động nhận tệp từ máy này" : "Auto-accept files from this device" }
    public var clipboardSyncToggle: String { isVi ? "Đồng bộ bộ nhớ tạm 2 chiều" : "Two-way clipboard sync" }
    public var sharedMediaTitle: String { isVi ? "Ảnh & tệp đã chia sẻ" : "Shared media & files" }
    public var tabMedia: String { isVi ? "Ảnh/Video" : "Photos/Videos" }
    public var tabDocuments: String { isVi ? "Tài liệu" : "Documents" }
    public var tabLinks: String { isVi ? "Liên kết" : "Links" }
    public var noSharedItems: String { isVi ? "Chưa có mục nào được chia sẻ." : "No shared items yet." }
    public var clearChatHistory: String { isVi ? "Xóa lịch sử trò chuyện" : "Clear chat history" }
    public var clearAllHistory: String { isVi ? "Xóa toàn bộ lịch sử truyền nhận" : "Clear all transfer history" }
    public var clearHistoryConfirm: String {
        isVi ? "Thao tác này chỉ xóa lịch sử trong ứng dụng, không xóa tệp đã lưu." : "This clears in-app history only; saved files remain intact."
    }
    public var fingerprintLabel: String { isVi ? "Dấu vân tay chứng chỉ" : "Certificate fingerprint" }
    public var lastAddressLabel: String { isVi ? "Địa chỉ gần nhất" : "Last known address" }

    // MARK: - Web Guest
    public var webGuestTitle: String { isVi ? "Chia sẻ qua trình duyệt" : "Share via browser" }
    public var webGuestSubtitle: String {
        isVi
            ? "Mở trang web nội bộ để máy khác gửi và nhận tệp không cần cài ứng dụng."
            : "Host a local web page so other devices can exchange files without installing the app."
    }
    public var webGuestEnableToggle: String { isVi ? "Bật phiên chia sẻ trình duyệt" : "Enable browser sharing session" }
    public var webGuestKeepOpenNotice: String {
        isVi
            ? "Giữ ZCL Teleport mở trên màn hình để khách truy cập ổn định. Màn hình sẽ tự giữ sáng."
            : "Keep ZCL Teleport open on screen for guests to connect. Screen stays awake."
    }
    public var webGuestPinLabel: String { isVi ? "Mã PIN 6 số" : "6-digit PIN" }
    public var webGuestModeLabel: String { isVi ? "Quyền phiên" : "Session permission" }
    public var webGuestModeBoth: String { isVi ? "Gửi và nhận" : "Send & receive" }
    public var webGuestModeReceiveOnly: String { isVi ? "Chỉ nhận từ khách" : "Receive only" }
    public var webGuestModeSendOnly: String { isVi ? "Chỉ gửi cho khách" : "Send only" }
    public var webGuestModeDropOnly: String { isVi ? "Hộp thả tệp" : "Drop box only" }
    public var webGuestOneShot: String { isVi ? "Tự đóng sau 1 lượt" : "Close after one transfer" }
    public var webGuestAddFiles: String { isVi ? "Thêm tệp chia sẻ cho khách" : "Add files for guests" }
    public var webGuestSharedFilesSection: String { isVi ? "Tệp đang chia sẻ" : "Shared files" }

    // MARK: - Biên lai ký số
    public var receiptsTitle: String { isVi ? "Biên lai ký số" : "Signed receipts" }
    public var receiptVerified: String { isVi ? "Chữ ký hợp lệ" : "Signature valid" }
    public var receiptInvalid: String { isVi ? "Chữ ký không hợp lệ" : "Invalid signature" }
    public var receiptMissingDigest: String { isVi ? "Chưa có biên nhận" : "No receipt recorded" }
    public var receiptDiskMatched: String { isVi ? "Tệp trên đĩa nguyên vẹn" : "Files on disk intact" }
    public var receiptDiskModified: String { isVi ? "Tệp trên đĩa đã thay đổi hoặc bị xóa" : "Files on disk modified or missing" }
    public var noReceiptsYet: String { isVi ? "Chưa có biên lai truyền tệp nào." : "No transfer receipts yet." }
    public var shareImportGroupUnavailable: String {
        isVi
            ? "Không truy cập được vùng chia sẻ dùng chung (App Group) của ZCL Teleport."
            : "Unable to access the ZCL Teleport shared App Group container."
    }
    public var shareImportInvalidManifest: String {
        isVi
            ? "Liên kết chia sẻ không hợp lệ hoặc tệp tạm không còn tồn tại."
            : "Invalid share link or staged files are no longer available."
    }

    // MARK: - Cài đặt (4 mục chuẩn)
    public var settingsTitle: String { isVi ? "Cài đặt" : "Settings" }
    public var sectionGeneral: String { isVi ? "Chung" : "General" }
    public var sectionAppearance: String { isVi ? "Giao diện" : "Appearance" }
    public var sectionPrivacy: String { isVi ? "Thiết bị & Riêng tư" : "Devices & Privacy" }
    public var sectionAdvanced: String { isVi ? "Nâng cao" : "Advanced" }
    public var deviceNameField: String { isVi ? "Tên thiết bị" : "Device name" }
    public var languageField: String { isVi ? "Ngôn ngữ" : "Language" }
    public var followSystem: String { isVi ? "Theo hệ thống" : "System default" }
    public var deviceNameNote: String {
        isVi
            ? "Tên này hiện với mọi máy trong cùng mạng, kể cả máy lạ chưa ghép đôi. Nếu không muốn lộ tên mình, hãy đặt tên khác."
            : "This name is shown to other devices on the same network, including unpaired ones."
    }
    public var themeModeField: String { isVi ? "Chế độ màu" : "Theme" }
    public var themeLight: String { isVi ? "Sáng" : "Light" }
    public var themeDark: String { isVi ? "Tối" : "Dark" }
    public var accentField: String { isVi ? "Màu nhấn" : "Accent color" }
    public var visibilityField: String { isVi ? "Hiển thị trong mạng" : "Network visibility" }
    public var visibilityEveryone: String { isVi ? "Mọi người trong mạng" : "Everyone on LAN" }
    public var visibilityTrustedOnly: String { isVi ? "Chỉ máy đã ghép đôi" : "Trusted devices only" }
    public var visibilityStealth: String { isVi ? "Ẩn hoàn toàn" : "Hidden (stealth)" }
    public var subfolderToggle: String { isVi ? "Tạo thư mục con cho mỗi lượt nhận" : "Create subfolder per transfer" }
    public var autoSavePhotosToggle: String { isVi ? "Tự lưu ảnh/video nhận được vào Ảnh" : "Auto-save received media to Photos" }
    public var autoAcceptAllToggle: String { isVi ? "Tự động nhận mọi lượt từ máy tin cậy" : "Auto-accept all from trusted devices" }
    public var acceptTimeoutLabel: String { isVi ? "Thời hạn chờ xác nhận" : "Offer timeout" }
    public var speedLimitLabel: String { isVi ? "Giới hạn tốc độ gửi" : "Upload speed limit" }
    public var unlimitedLabel: String { isVi ? "Không giới hạn" : "Unlimited" }
    public var tempRetentionLabel: String { isVi ? "Giữ tệp tạm nhận dở" : "Keep incomplete temp files" }
    public func daysValue(_ days: Int) -> String { isVi ? "\(days) ngày" : "\(days) day(s)" }
    public func secondsValue(_ sec: Int) -> String { isVi ? "\(sec) giây" : "\(sec)s" }
    public var currentPortLabel: String { isVi ? "Cổng mạng hiện tại" : "Current network port" }
    public var portClosed: String { isVi ? "Chưa mở" : "Not open" }
    public var saveFolderLabel: String { isVi ? "Thư mục lưu tệp" : "Save folder" }
    public var saveFolderValue: String { isVi ? "Tệp > ZCL Teleport" : "Files > ZCL Teleport" }
    public var cleanPartialsButton: String { isVi ? "Dọn tệp nhận dở" : "Clean incomplete files" }
    public var exportDiagButton: String { isVi ? "Sao chép thông tin chẩn đoán" : "Copy diagnostic summary" }
    public var diagCopiedBanner: String {
        isVi ? "Đã sao chép thông tin chẩn đoán an toàn vào bộ nhớ tạm." : "Copied safe diagnostic summary to clipboard."
    }
    public var licenseFooter: String { "ZCL Teleport · GPL-3.0-or-later" }
}
