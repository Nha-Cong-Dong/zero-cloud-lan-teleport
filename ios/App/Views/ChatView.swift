import PhotosUI
import SwiftUI
import TeleportApp
import TeleportTrust
import UIKit
import UniformTypeIdentifiers

/// Tải ảnh/video từ `PhotosPicker` bằng `FileRepresentation` để giữ nguyên đuôi gốc (`.heic`/`.jpg`/`.png`/`.mov`/`.mp4`)
/// và không nạp toàn bộ video lớn vào RAM.
private struct PickedMediaFile: Transferable {
    let url: URL

    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(importedContentType: .item) { received in
            let ext = received.file.pathExtension.isEmpty ? "bin" : received.file.pathExtension
            let dest = FileManager.default.temporaryDirectory
                .appendingPathComponent("media_\(UUID().uuidString.prefix(8)).\(ext)")
            try FileManager.default.copyItem(at: received.file, to: dest)
            return Self(url: dest)
        }
    }
}

/// Luồng trò chuyện và truyền tệp đồng bộ với `ChatScreen.kt` (Android) và `chat.py` (Desktop).
public struct ChatView: View {
    public let device: TrustedDevice

    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dismiss) private var dismiss

    @State private var draftText: String = ""
    @State private var pendingAttachments: [URL] = []
    @State private var showSearchBar: Bool = false
    @State private var searchQuery: String = ""
    @State private var showFileImporter: Bool = false
    @State private var showFolderImporter: Bool = false
    @State private var showPhotosPicker: Bool = false
    @State private var showCameraPicker: Bool = false
    @State private var selectedPhotoItems: [PhotosPickerItem] = []
    @State private var showDeviceInfo: Bool = false
    @State private var showUnpairConfirm: Bool = false
    @State private var quickLookURL: URL?
    @State private var mediaViewerIndex: Int?
    @State private var showJumpToLatest: Bool = false

    public init(device: TrustedDevice) {
        self.device = device
    }

    private var liveDevice: TrustedDevice {
        viewModel.trustedDevices.first(where: { $0.deviceId == device.deviceId }) ?? device
    }

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = viewModel.copy
        let dev = liveDevice
        let isOnline = viewModel.connectedDeviceIds.contains(dev.deviceId)
        let allItems = viewModel.chatItemsByDevice[dev.deviceId] ?? []
        let filteredItems = filterItems(allItems, query: searchQuery)
        let allMediaURLs = collectMediaURLs(from: allItems)

        VStack(spacing: 0) {
            if showSearchBar {
                searchBar(palette: palette, copy: copy)
            }

            if !isOnline {
                offlineBanner(palette: palette, copy: copy, deviceId: dev.deviceId)
            }

            // Lời mời nhận tệp đến trực tiếp trong luồng chat khi đang mở đúng máy gửi
            if let offer = viewModel.activeIncomingOffer, offer.deviceId == dev.deviceId {
                inlineOfferCard(offer: offer, palette: palette, copy: copy)
                    .padding(.horizontal, TeleportDimens.spacing12)
                    .padding(.top, TeleportDimens.spacing8)
            }

            // Danh sách tin nhắn & thẻ truyền tệp
            ScrollViewReader { proxy in
                ZStack(alignment: .bottomTrailing) {
                    ScrollView {
                        LazyVStack(spacing: TeleportDimens.spacing12) {
                            ForEach(filteredItems) { item in
                                chatRow(
                                    item: item,
                                    palette: palette,
                                    copy: copy,
                                    allMediaURLs: allMediaURLs,
                                    deviceId: dev.deviceId
                                )
                                .id(item.id)
                            }
                            Color.clear
                                .frame(height: 1)
                                .id("CHAT_BOTTOM")
                                .onAppear { showJumpToLatest = false }
                                .onDisappear { showJumpToLatest = filteredItems.count > 4 }
                        }
                        .padding(TeleportDimens.spacing12)
                    }
                    .onChange(of: allItems.count) { _ in
                        withAnimation { proxy.scrollTo("CHAT_BOTTOM", anchor: .bottom) }
                    }
                    .onAppear {
                        proxy.scrollTo("CHAT_BOTTOM", anchor: .bottom)
                    }

                    if showJumpToLatest {
                        Button {
                            withAnimation { proxy.scrollTo("CHAT_BOTTOM", anchor: .bottom) }
                        } label: {
                            HStack(spacing: 6) {
                                TeleportIconView(.arrowDown, size: 14)
                                Text(copy.jumpToLatest)
                                    .font(TeleportTypography.labelSmall)
                            }
                            .foregroundColor(palette.accentText)
                            .padding(.horizontal, TeleportDimens.spacing12)
                            .padding(.vertical, 8)
                            .background(Capsule().fill(palette.accent))
                            .overlay(Capsule().stroke(palette.accentStrong, lineWidth: TeleportDimens.hairline))
                        }
                        .padding(TeleportDimens.spacing12)
                        .accessibilityLabel(copy.jumpToLatest)
                    }
                }
            }

            // Khay xếp chờ đính kèm trước khi gửi
            if !pendingAttachments.isEmpty {
                pendingAttachmentsTray(palette: palette, copy: copy)
            }

            Divider()

            // Thanh nhập liệu
            composerBar(palette: palette, copy: copy, deviceId: dev.deviceId)
        }
        .background(palette.surface.ignoresSafeArea())
        .navigationTitle(dev.displayName)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                HStack(spacing: TeleportDimens.spacing12) {
                    Button {
                        withAnimation {
                            showSearchBar.toggle()
                            if !showSearchBar { searchQuery = "" }
                        }
                    } label: {
                        TeleportIconView(.search, size: 20)
                            .foregroundColor(palette.text)
                    }
                    .accessibilityLabel(copy.search)

                    Button {
                        showDeviceInfo = true
                    } label: {
                        TeleportIconView(.info, size: 20)
                            .foregroundColor(palette.text)
                    }
                    .accessibilityLabel(copy.deviceInfo)
                }
            }
        }
        .onAppear {
            viewModel.activeChatDeviceId = dev.deviceId
        }
        .onDisappear {
            if viewModel.activeChatDeviceId == dev.deviceId {
                viewModel.activeChatDeviceId = nil
            }
        }
        .sheet(isPresented: $showDeviceInfo) {
            NavigationStack {
                DeviceInfoView(device: dev)
                    .environmentObject(viewModel)
            }
        }
        .sheet(isPresented: $showCameraPicker) {
            CameraPicker { url in
                pendingAttachments.append(url)
            }
        }
        .fileImporter(
            isPresented: $showFileImporter,
            allowedContentTypes: [.item],
            allowsMultipleSelection: true
        ) { result in
            if case let .success(urls) = result {
                pendingAttachments.append(contentsOf: urls)
            }
        }
        .fileImporter(
            isPresented: $showFolderImporter,
            allowedContentTypes: [.folder],
            allowsMultipleSelection: false
        ) { result in
            if case let .success(urls) = result {
                pendingAttachments.append(contentsOf: urls)
            }
        }
        .photosPicker(
            isPresented: $showPhotosPicker,
            selection: $selectedPhotoItems,
            maxSelectionCount: 20,
            matching: .any(of: [.images, .videos])
        )
        .onChange(of: selectedPhotoItems) { newItems in
            guard !newItems.isEmpty else { return }
            let picked = newItems
            selectedPhotoItems = []
            Task {
                var urls: [URL] = []
                for item in picked {
                    if let media = try? await item.loadTransferable(type: PickedMediaFile.self) {
                        urls.append(media.url)
                    }
                }
                if !urls.isEmpty {
                    await MainActor.run {
                        pendingAttachments.append(contentsOf: urls)
                    }
                }
            }
        }
        .fullScreenCover(
            isPresented: Binding(
                get: { mediaViewerIndex != nil },
                set: { if !$0 { mediaViewerIndex = nil } }
            )
        ) {
            if let idx = mediaViewerIndex {
                MediaViewerView(urls: allMediaURLs, initialIndex: idx)
                    .environmentObject(viewModel)
            }
        }
        .sheet(
            isPresented: Binding(
                get: { quickLookURL != nil },
                set: { if !$0 { quickLookURL = nil } }
            )
        ) {
            if let url = quickLookURL {
                QuickLookPreview(urls: [url])
            }
        }
        .confirmationDialog(copy.unpairConfirmTitle(dev.displayName), isPresented: $showUnpairConfirm, titleVisibility: .visible) {
            Button(copy.unpair, role: .destructive) {
                viewModel.unpair(deviceId: dev.deviceId)
                dismiss()
            }
        }
    }

    // MARK: - Subviews

    private func searchBar(palette: TeleportPalette, copy: AppCopy) -> some View {
        HStack(spacing: TeleportDimens.spacing8) {
            TeleportIconView(.search, size: 16)
                .foregroundColor(palette.textMuted)
            TextField(copy.searchMessagesPlaceholder, text: $searchQuery)
                .font(TeleportTypography.caption)
                .foregroundColor(palette.text)
            if !searchQuery.isEmpty {
                Button { searchQuery = "" } label: {
                    TeleportIconView(.dismiss, size: 14)
                        .foregroundColor(palette.textMuted)
                }
            }
        }
        .padding(.horizontal, TeleportDimens.spacing12)
        .padding(.vertical, TeleportDimens.spacing8)
        .background(palette.sidebar)
        .overlay(alignment: .bottom) { Divider() }
    }

    private func offlineBanner(palette: TeleportPalette, copy: AppCopy, deviceId: String) -> some View {
        HStack(spacing: TeleportDimens.spacing8) {
            TeleportIconView(.plugDisconnected, size: 16)
                .foregroundColor(palette.warning)
            Text(copy.offlineBannerText)
                .font(TeleportTypography.labelSmall)
                .foregroundColor(palette.text)
            Spacer()
            Button(copy.reconnectDevice) {
                viewModel.reconnect(deviceId: deviceId)
            }
            .font(TeleportTypography.labelSmall)
            .foregroundColor(palette.accentText)
        }
        .padding(.horizontal, TeleportDimens.spacing12)
        .padding(.vertical, TeleportDimens.spacing8)
        .background(palette.warningBg)
    }

    private func inlineOfferCard(offer: IncomingOfferPrompt, palette: TeleportPalette, copy: AppCopy) -> some View {
        VStack(alignment: .leading, spacing: TeleportDimens.spacing8) {
            HStack(spacing: TeleportDimens.spacing8) {
                TeleportIconView(.arrowDownload, size: 18)
                    .foregroundColor(palette.accentStrong)
                Text(
                    copy.incomingOfferMessage(
                        name: offer.deviceName,
                        count: offer.files.count,
                        sizeText: ByteFormatter.format(offer.totalBytes)
                    )
                )
                .font(TeleportTypography.caption)
                .foregroundColor(palette.text)
            }
            HStack(spacing: TeleportDimens.spacing8) {
                SecondaryActionButton(copy.reject, palette: palette, isDestructive: true) {
                    viewModel.respondOffer(transferId: offer.transferId, accept: false)
                }
                PrimaryActionButton(copy.accept, palette: palette) {
                    viewModel.respondOffer(transferId: offer.transferId, accept: true)
                }
            }
            Button(copy.alwaysAcceptFromDevice) {
                viewModel.respondOffer(
                    transferId: offer.transferId,
                    accept: true,
                    alwaysAcceptDeviceId: offer.deviceId
                )
            }
            .font(TeleportTypography.labelSmall)
            .foregroundColor(palette.accentText)
        }
        .padding(TeleportDimens.spacing12)
        .background(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                .fill(palette.surfaceRaised)
        )
        .overlay(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                .stroke(palette.accentStrong, lineWidth: TeleportDimens.hairline)
        )
    }

    @ViewBuilder
    private func chatRow(
        item: ChatItem,
        palette: TeleportPalette,
        copy: AppCopy,
        allMediaURLs: [URL],
        deviceId: String
    ) -> some View {
        HStack {
            if item.isOutgoing { Spacer(minLength: 44) }
            if let text = item.text, !text.isEmpty {
                Text(text)
                    .font(TeleportTypography.body)
                    .foregroundColor(palette.text)
                    .padding(.horizontal, TeleportDimens.spacing12)
                    .padding(.vertical, 10)
                    .background(
                        RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusBubble, style: .continuous)
                            .fill(item.isOutgoing ? palette.bubbleOut : palette.bubbleIn)
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusBubble, style: .continuous)
                            .stroke(palette.border, lineWidth: item.isOutgoing ? 0 : TeleportDimens.hairline)
                    )
                    .contextMenu {
                        Button {
                            UIPasteboard.general.string = text
                            viewModel.statusBanner = copy.copied
                        } label: {
                            Text(copy.copyText)
                        }
                        Button(role: .destructive) {
                            viewModel.deleteChatItem(deviceId: deviceId, itemId: item.id)
                        } label: {
                            Text(copy.delete)
                        }
                    }
            } else {
                transferBubble(
                    item: item,
                    palette: palette,
                    copy: copy,
                    allMediaURLs: allMediaURLs,
                    deviceId: deviceId
                )
            }
            if !item.isOutgoing { Spacer(minLength: 44) }
        }
    }

    private func transferBubble(
        item: ChatItem,
        palette: TeleportPalette,
        copy: AppCopy,
        allMediaURLs: [URL],
        deviceId: String
    ) -> some View {
        let savedURLs = item.savedFilePaths
            .map { URL(fileURLWithPath: $0) }
            .filter { FileManager.default.fileExists(atPath: $0.path) }
        let mediaURLs = savedURLs.filter { MediaFileHelper.isMedia($0.path) }
        let docURLs = savedURLs.filter { !MediaFileHelper.isMedia($0.path) }
        let ratio = item.totalBytes > 0 ? Double(item.transferredBytes) / Double(item.totalBytes) : 0
        let remainingBytes = max(0, item.totalBytes - item.transferredBytes)
        let etaText: String? = (item.status == .transferring && item.speedBytesPerSec > 0)
            ? ByteFormatter.eta(Double(remainingBytes) / item.speedBytesPerSec, isVietnamese: copy.isVi)
            : nil

        return VStack(alignment: .leading, spacing: TeleportDimens.spacing8) {
            // Lưới ảnh/video thu nhỏ nếu tệp đã lưu có ảnh/video
            if !mediaURLs.isEmpty {
                let cols = mediaURLs.count == 1 ? 1 : 2
                LazyVGrid(
                    columns: Array(repeating: GridItem(.flexible(), spacing: 4), count: cols),
                    spacing: 4
                ) {
                    ForEach(mediaURLs.prefix(4), id: \.self) { url in
                        Button {
                            if let idx = allMediaURLs.firstIndex(of: url) {
                                mediaViewerIndex = idx
                            }
                        } label: {
                            MediaThumbnailView(url: url, palette: palette)
                                .frame(height: cols == 1 ? 180 : 100)
                                .clipShape(
                                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusThumb, style: .continuous)
                                )
                        }
                        .buttonStyle(.plain)
                    }
                }
            }

            // Thẻ tiêu đề tệp + biểu tượng loại file
            HStack(spacing: TeleportDimens.spacing8) {
                FileTypeBadge(fileName: item.fileNames.first ?? "file", palette: palette)
                VStack(alignment: .leading, spacing: 2) {
                    Text(copy.fileCountLabel(item.fileNames.count, singleName: item.fileNames.first))
                        .font(TeleportTypography.bodyMedium)
                        .foregroundColor(palette.text)
                        .lineLimit(1)
                    Text(ByteFormatter.format(item.totalBytes))
                        .font(TeleportTypography.labelSmall)
                        .foregroundColor(palette.textMuted)
                }
                Spacer(minLength: 0)
            }

            if item.status == .transferring || item.status == .paused {
                ProgressTrackBar(progress: ratio, palette: palette)
                HStack {
                    if item.speedBytesPerSec > 0 {
                        Text(ByteFormatter.speed(item.speedBytesPerSec))
                            .font(TeleportTypography.labelSmall)
                            .foregroundColor(palette.textMuted)
                    }
                    if let etaText {
                        Text("· \(etaText)")
                            .font(TeleportTypography.labelSmall)
                            .foregroundColor(palette.textMuted)
                    }
                    Spacer()
                    Text("\(Int((ratio * 100).rounded()))%")
                        .font(TeleportTypography.labelSmall)
                        .foregroundColor(palette.textMuted)
                }
            }

            if let status = item.status {
                Text(copy.transferStatusLabel(status))
                    .font(TeleportTypography.labelSmall)
                    .foregroundColor(statusColor(status, palette: palette))
            }

            // Nút điều khiển lượt truyền: Tạm dừng / Tiếp tục / Hủy
            if let tid = item.transferId,
               item.status == .transferring || item.status == .paused || item.status == .pendingOffer || item.status == .queued {
                HStack(spacing: TeleportDimens.spacing8) {
                    if item.status == .transferring {
                        Button(copy.pause) {
                            viewModel.pauseTransfer(tid, deviceId: deviceId)
                        }
                        .font(TeleportTypography.labelSmall)
                        .foregroundColor(palette.accentText)
                    } else if item.status == .paused {
                        Button(copy.resume) {
                            viewModel.resumeTransfer(tid, deviceId: deviceId)
                        }
                        .font(TeleportTypography.labelSmall)
                        .foregroundColor(palette.accentText)
                    }
                    Button(copy.cancel) {
                        viewModel.cancelTransfer(tid, deviceId: deviceId)
                    }
                    .font(TeleportTypography.labelSmall)
                    .foregroundColor(palette.danger)
                }
            }

            // Nút mở nhanh tài liệu đã nhận bằng QuickLook
            if let firstDoc = docURLs.first {
                Button {
                    quickLookURL = firstDoc
                } label: {
                    HStack(spacing: 6) {
                        TeleportIconView(.folderOpen, size: 14)
                        Text(copy.open)
                            .font(TeleportTypography.labelSmall)
                    }
                    .foregroundColor(palette.accentText)
                }
            }
        }
        .padding(TeleportDimens.spacing12)
        .frame(maxWidth: 290, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                .fill(item.isOutgoing ? palette.bubbleOut : palette.bubbleIn)
        )
        .overlay(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                .stroke(palette.border, lineWidth: TeleportDimens.hairline)
        )
        .contextMenu {
            if let first = savedURLs.first {
                Button {
                    quickLookURL = first
                } label: {
                    Text(copy.open)
                }
            }
            Button(role: .destructive) {
                viewModel.deleteChatItem(deviceId: deviceId, itemId: item.id)
            } label: {
                Text(copy.delete)
            }
        }
    }

    private func pendingAttachmentsTray(palette: TeleportPalette, copy: AppCopy) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text("\(copy.pendingAttachmentsLabel) (\(pendingAttachments.count))")
                    .font(TeleportTypography.labelSmall)
                    .foregroundColor(palette.textMuted)
                Spacer()
                Button(copy.cancel) {
                    pendingAttachments.removeAll()
                }
                .font(TeleportTypography.labelSmall)
                .foregroundColor(palette.danger)
            }
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: TeleportDimens.spacing8) {
                    ForEach(Array(pendingAttachments.enumerated()), id: \.offset) { idx, url in
                        HStack(spacing: 6) {
                            Text(url.lastPathComponent)
                                .font(TeleportTypography.labelSmall)
                                .foregroundColor(palette.text)
                                .lineLimit(1)
                            Button {
                                pendingAttachments.remove(at: idx)
                            } label: {
                                TeleportIconView(.dismiss, size: 12)
                                    .foregroundColor(palette.textMuted)
                            }
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)
                        .background(
                            Capsule().fill(palette.surfaceRaised)
                        )
                        .overlay(Capsule().stroke(palette.border, lineWidth: TeleportDimens.hairline))
                    }
                }
            }
        }
        .padding(.horizontal, TeleportDimens.spacing12)
        .padding(.vertical, TeleportDimens.spacing8)
        .background(palette.sidebar)
    }

    private func composerBar(palette: TeleportPalette, copy: AppCopy, deviceId: String) -> some View {
        let canSend = !draftText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !pendingAttachments.isEmpty

        return HStack(alignment: .bottom, spacing: TeleportDimens.spacing8) {
            Menu {
                Button {
                    showPhotosPicker = true
                } label: {
                    Label(copy.choosePhotosVideos, systemImage: "photo.on.rectangle")
                }
                Button {
                    showFileImporter = true
                } label: {
                    Label(copy.chooseFiles, systemImage: "doc")
                }
                Button {
                    showFolderImporter = true
                } label: {
                    Label(copy.chooseFolder, systemImage: "folder")
                }
                Button {
                    showCameraPicker = true
                } label: {
                    Label(copy.takePhoto, systemImage: "camera")
                }
                Button {
                    viewModel.sendClipboard(to: deviceId)
                } label: {
                    Label(copy.sendClipboard, systemImage: "doc.on.clipboard")
                }
            } label: {
                ZStack {
                    Circle()
                        .fill(palette.surfaceRaised)
                        .frame(width: 40, height: 40)
                        .overlay(Circle().stroke(palette.border, lineWidth: TeleportDimens.hairline))
                    TeleportIconView(.add, size: 20)
                        .foregroundColor(palette.text)
                }
            }
            .accessibilityLabel(copy.chooseFiles)

            TextField(copy.messagePlaceholder, text: $draftText, axis: .vertical)
                .font(TeleportTypography.body)
                .lineLimit(1...4)
                .padding(.horizontal, TeleportDimens.spacing12)
                .padding(.vertical, 10)
                .background(
                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                        .fill(palette.surfaceRaised)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                        .stroke(palette.border, lineWidth: TeleportDimens.hairline)
                )

            Button {
                let text = draftText.trimmingCharacters(in: .whitespacesAndNewlines)
                if !text.isEmpty {
                    draftText = ""
                    viewModel.sendText(text, to: deviceId)
                }
                if !pendingAttachments.isEmpty {
                    let urls = pendingAttachments
                    pendingAttachments = []
                    viewModel.sendFiles(urls, to: deviceId)
                }
            } label: {
                ZStack {
                    Circle()
                        .fill(canSend ? palette.accent : palette.selected)
                        .frame(width: 40, height: 40)
                        .overlay(
                            Circle().stroke(
                                canSend ? palette.accentStrong : palette.border,
                                lineWidth: canSend ? TeleportDimens.primaryBorder : TeleportDimens.hairline
                            )
                        )
                    TeleportIconView(.arrowUpload, size: 18)
                        .foregroundColor(canSend ? palette.accentText : palette.textMuted)
                }
            }
            .disabled(!canSend)
            .accessibilityLabel(copy.send)
        }
        .padding(.horizontal, TeleportDimens.spacing12)
        .padding(.vertical, TeleportDimens.spacing8)
        .background(palette.sidebar)
    }

    // MARK: - Helpers

    private func filterItems(_ items: [ChatItem], query: String) -> [ChatItem] {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !q.isEmpty else { return items }
        return items.filter { item in
            if let text = item.text, text.lowercased().contains(q) { return true }
            return item.fileNames.contains { $0.lowercased().contains(q) }
        }
    }

    private func collectMediaURLs(from items: [ChatItem]) -> [URL] {
        items.flatMap(\.savedFilePaths)
            .map { URL(fileURLWithPath: $0) }
            .filter { FileManager.default.fileExists(atPath: $0.path) && MediaFileHelper.isMedia($0.path) }
    }

    private func statusColor(_ status: TransferStatus, palette: TeleportPalette) -> Color {
        switch status {
        case .completed: return palette.success
        case .failed, .rejected, .cancelled: return palette.danger
        case .paused, .queued, .pendingOffer: return palette.warning
        case .transferring: return palette.accentText
        }
    }
}
