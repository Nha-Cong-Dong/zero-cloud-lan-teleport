import SwiftUI

/// Đúng 46 biểu tượng Fluent UI nét đơn sinh tự động từ `tools/ios_icons.py`
/// (nguồn duy nhất: `src/teleport/ui/assets/icons/*_20_regular.svg`).
public enum TeleportIcon: String, CaseIterable, Sendable {
    case add = "ic_add"
    case arrowClockwise = "ic_arrow_clockwise"
    case arrowDown = "ic_arrow_down"
    case arrowDownload = "ic_arrow_download"
    case arrowSwap = "ic_arrow_swap"
    case arrowSync = "ic_arrow_sync"
    case arrowUpload = "ic_arrow_upload"
    case attach = "ic_attach"
    case checkmark = "ic_checkmark"
    case checkmarkCircle = "ic_checkmark_circle"
    case chevronLeft = "ic_chevron_left"
    case clipboardPaste = "ic_clipboard_paste"
    case cloudOff = "ic_cloud_off"
    case color = "ic_color"
    case copy = "ic_copy"
    case delete = "ic_delete"
    case desktop = "ic_desktop"
    case dismiss = "ic_dismiss"
    case document = "ic_document"
    case documentPdf = "ic_document_pdf"
    case errorCircle = "ic_error_circle"
    case eyeOff = "ic_eye_off"
    case folder = "ic_folder"
    case folderOpen = "ic_folder_open"
    case folderZip = "ic_folder_zip"
    case globe = "ic_globe"
    case image = "ic_image"
    case info = "ic_info"
    case laptop = "ic_laptop"
    case linkDismiss = "ic_link_dismiss"
    case lockClosed = "ic_lock_closed"
    case moreHorizontal = "ic_more_horizontal"
    case musicNote2 = "ic_music_note_2"
    case pause = "ic_pause"
    case pauseCircle = "ic_pause_circle"
    case phone = "ic_phone"
    case play = "ic_play"
    case plugDisconnected = "ic_plug_disconnected"
    case qrCode = "ic_qr_code"
    case search = "ic_search"
    case settings = "ic_settings"
    case shareAndroid = "ic_share_android"
    case shieldCheckmark = "ic_shield_checkmark"
    case video = "ic_video"
    case warning = "ic_warning"
    case wrench = "ic_wrench"
}

public struct TeleportIconView: View {
    public let icon: TeleportIcon
    public var size: CGFloat = 20

    public init(_ icon: TeleportIcon, size: CGFloat = 20) {
        self.icon = icon
        self.size = size
    }

    public var body: some View {
        Image(icon.rawValue)
            .renderingMode(.template)
            .resizable()
            .scaledToFit()
            .frame(width: size, height: size)
    }
}
