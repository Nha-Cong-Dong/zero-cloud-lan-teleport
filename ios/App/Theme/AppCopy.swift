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
    public var pair: String { isVi ? "Ghép đôi" : "Pair" }
    public var unpair: String { isVi ? "Hủy ghép đôi" : "Unpair" }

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
    public var incomingOfferTitle: String { isVi ? "Lời mời nhận file" : "Incoming file offer" }
    public var acceptFiles: String { isVi ? "Nhận file" : "Accept files" }
    public func incomingOfferMessage(name: String, count: Int, sizeText: String) -> String {
        if isVi {
            return "\(name) muốn gửi \(count) file (\(sizeText))."
        }
        return "\(name) wants to send \(count) file(s) (\(sizeText))."
    }

    // MARK: - Danh sách thiết bị
    public var thisDeviceBadge: String { isVi ? "Máy này" : "This device" }
    public var visibleSubtitle: String { isVi ? "Đang hiện trong mạng nội bộ" : "Visible on local network" }
    public var hiddenSubtitle: String { isVi ? "Đang ẩn với máy lạ" : "Hidden from unknown devices" }
    public var trustedDevicesTitle: String { isVi ? "Máy tin cậy" : "Trusted devices" }
    public var findNewDevices: String { isVi ? "Tìm máy mới" : "Find new devices" }
    public var noPairedDevicesTitle: String { isVi ? "Chưa có máy nào được ghép đôi" : "No paired devices yet" }
    public var noPairedDevicesBody: String {
        isVi
            ? "Chạm Tìm máy mới để ghép đôi nhanh với máy tính hoặc điện thoại trong cùng Wi-Fi."
            : "Tap Find new devices to pair quickly with a computer or phone on the same Wi-Fi."
    }
    public var online: String { isVi ? "Trực tuyến" : "Online" }
    public var offline: String { isVi ? "Ngoại tuyến" : "Offline" }
    public var localAddressesTitle: String { isVi ? "Địa chỉ máy này" : "This device address" }
    public var localAddressesSection: String { isVi ? "Địa chỉ mạng nội bộ" : "Local network addresses" }
    public var noLocalAddress: String { isVi ? "Chưa có địa chỉ Wi-Fi nội bộ" : "No local Wi-Fi address" }
    public var securityDetailsSection: String { isVi ? "Chi tiết bảo mật" : "Security details" }
    public var shortPinLabel: String { isVi ? "Pin ngắn" : "Short PIN" }
    public var deviceIdLabel: String { isVi ? "Mã thiết bị" : "Device ID" }

    // MARK: - Radar & QR
    public var allowIncomingPairing: String {
        isVi ? "Cho phép máy khác ghép đôi tới máy này" : "Allow other devices to pair with this device"
    }
    public var devicesOnLanSection: String { isVi ? "Thiết bị trong mạng nội bộ" : "Devices on local network" }
    public var scanningBonjourHint: String {
        isVi
            ? "Đang quét qua Bonjour (_teleport._tcp)... Nếu không thấy máy kia, hãy quét mã QR hoặc dùng Kết nối bằng IP ở góc trên."
            : "Scanning via Bonjour (_teleport._tcp)... If the other device does not appear, scan a QR code or use Connect by IP above."
    }
    public var connectByIpTitle: String { isVi ? "Kết nối bằng IP" : "Connect by IP" }
    public var connectByIpPlaceholder: String {
        isVi ? "192.168.1.10 hoặc 192.168.1.10:47474" : "192.168.1.10 or 192.168.1.10:47474"
    }
    public var connectByIpMessage: String {
        isVi
            ? "Nhập địa chỉ IPv4 (và cổng nếu khác 47474) của máy cần ghép đôi."
            : "Enter the IPv4 address (and port if not 47474) of the device to pair with."
    }
    public var scanQrTitle: String { isVi ? "Quét mã QR ghép đôi" : "Scan pairing QR code" }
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

    // MARK: - Ghép đôi
    public var confirmPairingTitle: String { isVi ? "Xác nhận ghép đôi" : "Confirm pairing" }
    public func confirmPairingBody(name: String, osLabel: String) -> String {
        if isVi {
            return "Kiểm tra mã 6 chữ số bên dưới có khớp hoàn toàn với màn hình của \(name) (\(osLabel)) hay không."
        }
        return "Verify that the 6-digit code below matches the screen on \(name) (\(osLabel))."
    }
    public func shortPinCountdown(pin: String, seconds: Int) -> String {
        isVi ? "Pin ngắn: \(pin) · Còn \(seconds) giây" : "Short PIN: \(pin) · \(seconds)s left"
    }
    public var confirmTrustButton: String { isVi ? "Khớp mã, tin cậy" : "Codes match, trust" }

    // MARK: - Trò chuyện & Truyền file
    public func statusPrefix(_ onlineNow: Bool) -> String {
        if isVi {
            return onlineNow ? "Trạng thái: Trực tuyến" : "Trạng thái: Ngoại tuyến"
        }
        return onlineNow ? "Status: Online" : "Status: Offline"
    }
    public func unpairConfirmTitle(_ name: String) -> String {
        isVi ? "Hủy ghép đôi với \(name)?" : "Unpair from \(name)?"
    }
    public var chooseFiles: String { isVi ? "Chọn file từ Tệp (Files)" : "Choose files" }
    public var chooseFolder: String { isVi ? "Chọn thư mục" : "Choose folder" }
    public var choosePhotosVideos: String { isVi ? "Chọn ảnh hoặc video" : "Choose photos or videos" }
    public var messagePlaceholder: String { isVi ? "Nhập tin nhắn..." : "Type a message..." }
    public func fileCountLabel(_ count: Int, singleName: String?) -> String {
        if count == 1 {
            return singleName ?? (isVi ? "File" : "File")
        }
        return isVi ? "\(count) file" : "\(count) files"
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

    // MARK: - Cài đặt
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
    public var visibleToggle: String { isVi ? "Cho máy chưa ghép đôi thấy máy này" : "Visible to unpaired devices" }
    public var stealthToggle: String { isVi ? "Ẩn tên thật khi quảng bá mạng" : "Hide real name when advertising" }
    public var subfolderToggle: String { isVi ? "Tạo thư mục con cho mỗi lượt nhận" : "Create subfolder per transfer" }
    public var currentPortLabel: String { isVi ? "Cổng mạng hiện tại" : "Current network port" }
    public var portClosed: String { isVi ? "Chưa mở" : "Not open" }
    public var saveFolderLabel: String { isVi ? "Thư mục lưu file" : "Save folder" }
    public var saveFolderValue: String { isVi ? "Tệp > ZCL Teleport" : "Files > ZCL Teleport" }
    public var cleanPartialsButton: String { isVi ? "Dọn file nhận dở" : "Clean incomplete files" }
    public var exportDiagButton: String { isVi ? "Sao chép thông tin chẩn đoán" : "Copy diagnostic summary" }
    public var diagCopiedBanner: String {
        isVi ? "Đã sao chép thông tin chẩn đoán an toàn vào bộ nhớ tạm." : "Copied safe diagnostic summary to clipboard."
    }
}
