import SwiftUI
import TeleportApp
import TeleportTrust
import UIKit

/// Màn hình Thông tin thiết bị đồng bộ 1:1 với `DeviceInfoScreen.kt` (Android):
/// Hồ sơ, tùy chỉnh riêng từng máy (biệt danh, ghim, tự nhận, clipboard), thư viện 3 tab và chi tiết bảo mật.
public struct DeviceInfoView: View {
    public let device: TrustedDevice

    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme

    @State private var nicknameInput: String = ""
    @State private var selectedTab: Int = 0
    @State private var showSecurityDetails: Bool = false
    @State private var showClearHistoryConfirm: Bool = false
    @State private var showUnpairConfirm: Bool = false
    @State private var previewMediaIndex: Int?
    @State private var quickLookURL: URL?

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
        let items = viewModel.chatItemsByDevice[dev.deviceId] ?? []

        let allSavedURLs = items.flatMap(\.savedFilePaths)
            .map { URL(fileURLWithPath: $0) }
            .filter { FileManager.default.fileExists(atPath: $0.path) }
        let mediaURLs = allSavedURLs.filter { MediaFileHelper.isMedia($0.path) }
        let docURLs = allSavedURLs.filter { !MediaFileHelper.isMedia($0.path) }
        let links = extractLinks(from: items)

        ScrollView {
            VStack(spacing: TeleportDimens.spacing16) {
                // Hồ sơ thiết bị
                VStack(spacing: TeleportDimens.spacing8) {
                    ZStack {
                        Circle()
                            .fill(palette.accentSubtle)
                            .frame(width: 68, height: 68)
                        TeleportIconView(ByteFormatter.osIcon(dev.os), size: 30)
                            .foregroundColor(palette.accentStrong)
                    }
                    Text(dev.displayName)
                        .font(TeleportTypography.title)
                        .foregroundColor(palette.text)
                    if dev.displayName != dev.name {
                        Text(dev.name)
                            .font(TeleportTypography.caption)
                            .foregroundColor(palette.textMuted)
                    }
                    HStack(spacing: TeleportDimens.spacing8) {
                        StatusBadge(
                            isOnline: isOnline,
                            label: isOnline ? copy.online : copy.offline,
                            palette: palette
                        )
                        Text("· \(ByteFormatter.osLabel(dev.os))")
                            .font(TeleportTypography.labelSmall)
                            .foregroundColor(palette.textMuted)
                    }
                }
                .frame(maxWidth: .infinity)
                .padding(TeleportDimens.spacing16)
                .background(cardBackground(palette))

                // Tùy chỉnh riêng từng máy
                VStack(alignment: .leading, spacing: TeleportDimens.spacing12) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(copy.nicknameLabel)
                            .font(TeleportTypography.caption)
                            .foregroundColor(palette.textMuted)
                        HStack(spacing: TeleportDimens.spacing8) {
                            TextField(copy.nicknamePlaceholder, text: $nicknameInput)
                                .font(TeleportTypography.body)
                                .padding(10)
                                .background(
                                    RoundedRectangle(cornerRadius: TeleportDimens.radiusControl, style: .continuous)
                                        .fill(palette.surface)
                                )
                                .overlay(
                                    RoundedRectangle(cornerRadius: TeleportDimens.radiusControl, style: .continuous)
                                        .stroke(palette.border, lineWidth: TeleportDimens.hairline)
                                )
                            SecondaryActionButton(copy.save, palette: palette, fullWidth: false) {
                                let trimmed = nicknameInput.trimmingCharacters(in: .whitespacesAndNewlines)
                                viewModel.updateDevice(dev.deviceId) {
                                    $0.nickname = trimmed.isEmpty ? nil : trimmed
                                }
                            }
                        }
                    }

                    Divider()

                    Toggle(
                        copy.pinDevice,
                        isOn: Binding(
                            get: { dev.pinned },
                            set: { val in viewModel.updateDevice(dev.deviceId) { $0.pinned = val } }
                        )
                    )
                    .tint(palette.accentStrong)

                    Toggle(
                        copy.autoAcceptPeerToggle,
                        isOn: Binding(
                            get: { dev.autoAccept },
                            set: { val in viewModel.updateDevice(dev.deviceId) { $0.autoAccept = val } }
                        )
                    )
                    .tint(palette.accentStrong)

                    Toggle(
                        copy.clipboardSyncToggle,
                        isOn: Binding(
                            get: { dev.clipboardSync },
                            set: { val in viewModel.updateDevice(dev.deviceId) { $0.clipboardSync = val } }
                        )
                    )
                    .tint(palette.accentStrong)
                }
                .font(TeleportTypography.body)
                .foregroundColor(palette.text)
                .padding(TeleportDimens.spacing16)
                .background(cardBackground(palette))

                // Ảnh & tệp đã chia sẻ (3 tab: Ảnh/Video 4 cột, Tài liệu, Liên kết)
                VStack(alignment: .leading, spacing: TeleportDimens.spacing12) {
                    Text(copy.sharedMediaTitle)
                        .font(TeleportTypography.section)
                        .foregroundColor(palette.text)

                    Picker("", selection: $selectedTab) {
                        Text("\(copy.tabMedia) (\(mediaURLs.count))").tag(0)
                        Text("\(copy.tabDocuments) (\(docURLs.count))").tag(1)
                        Text("\(copy.tabLinks) (\(links.count))").tag(2)
                    }
                    .pickerStyle(.segmented)

                    if selectedTab == 0 {
                        if mediaURLs.isEmpty {
                            emptySharedLabel(copy.noSharedItems, palette: palette)
                        } else {
                            LazyVGrid(
                                columns: Array(repeating: GridItem(.flexible(), spacing: 4), count: 4),
                                spacing: 4
                            ) {
                                ForEach(Array(mediaURLs.enumerated()), id: \.offset) { idx, url in
                                    Button {
                                        previewMediaIndex = idx
                                    } label: {
                                        MediaThumbnailView(url: url, palette: palette)
                                            .aspectRatio(1, contentMode: .fill)
                                            .clipShape(
                                                RoundedRectangle(
                                                    cornerRadius: TeleportDimens.radiusControl,
                                                    style: .continuous
                                                )
                                            )
                                    }
                                    .buttonStyle(.plain)
                                }
                            }
                        }
                    } else if selectedTab == 1 {
                        if docURLs.isEmpty {
                            emptySharedLabel(copy.noSharedItems, palette: palette)
                        } else {
                            ForEach(docURLs, id: \.self) { url in
                                Button {
                                    quickLookURL = url
                                } label: {
                                    HStack(spacing: TeleportDimens.spacing12) {
                                        FileTypeBadge(fileName: url.lastPathComponent, palette: palette)
                                        Text(url.lastPathComponent)
                                            .font(TeleportTypography.caption)
                                            .foregroundColor(palette.text)
                                            .lineLimit(1)
                                        Spacer()
                                    }
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    } else {
                        if links.isEmpty {
                            emptySharedLabel(copy.noSharedItems, palette: palette)
                        } else {
                            ForEach(links, id: \.self) { link in
                                HStack {
                                    Text(link)
                                        .font(TeleportTypography.caption)
                                        .foregroundColor(palette.accentText)
                                        .lineLimit(1)
                                    Spacer()
                                    Button {
                                        UIPasteboard.general.string = link
                                        viewModel.statusBanner = copy.copied
                                    } label: {
                                        TeleportIconView(.copy, size: 16)
                                            .foregroundColor(palette.textMuted)
                                    }
                                }
                            }
                        }
                    }
                }
                .padding(TeleportDimens.spacing16)
                .background(cardBackground(palette))

                // Chi tiết bảo mật (thu gọn)
                DisclosureGroup(isExpanded: $showSecurityDetails) {
                    VStack(alignment: .leading, spacing: TeleportDimens.spacing8) {
                        securityRow(copy.deviceIdLabel, value: dev.deviceId, palette: palette)
                        securityRow(copy.fingerprintLabel, value: dev.fingerprint, palette: palette)
                        if let addr = dev.lastAddress {
                            securityRow(copy.lastAddressLabel, value: addr, palette: palette)
                        }
                    }
                    .padding(.top, TeleportDimens.spacing8)
                } label: {
                    HStack(spacing: TeleportDimens.spacing8) {
                        TeleportIconView(.lockClosed, size: 18)
                            .foregroundColor(palette.accentStrong)
                        Text(copy.securityDetailsSection)
                            .font(TeleportTypography.bodyMedium)
                            .foregroundColor(palette.text)
                    }
                }
                .padding(TeleportDimens.spacing16)
                .background(cardBackground(palette))

                // Hành động dọn dẹp / hủy ghép đôi
                VStack(spacing: TeleportDimens.spacing8) {
                    SecondaryActionButton(copy.clearChatHistory, icon: .delete, palette: palette) {
                        showClearHistoryConfirm = true
                    }
                    SecondaryActionButton(
                        copy.unpair,
                        icon: .linkDismiss,
                        palette: palette,
                        isDestructive: true
                    ) {
                        showUnpairConfirm = true
                    }
                }
            }
            .padding(TeleportDimens.spacing16)
        }
        .background(palette.surface.ignoresSafeArea())
        .navigationTitle(copy.deviceInfo)
        .navigationBarTitleDisplayMode(.inline)
        .onAppear {
            nicknameInput = liveDevice.nickname ?? ""
        }
        .confirmationDialog(copy.clearChatHistory, isPresented: $showClearHistoryConfirm, titleVisibility: .visible) {
            Button(copy.delete, role: .destructive) {
                viewModel.clearHistory(deviceId: dev.deviceId)
            }
        } message: {
            Text(copy.clearHistoryConfirm)
        }
        .confirmationDialog(copy.unpairConfirmTitle(dev.displayName), isPresented: $showUnpairConfirm, titleVisibility: .visible) {
            Button(copy.unpair, role: .destructive) {
                viewModel.unpair(deviceId: dev.deviceId)
                dismiss()
            }
        }
        .fullScreenCover(
            isPresented: Binding(
                get: { previewMediaIndex != nil },
                set: { if !$0 { previewMediaIndex = nil } }
            )
        ) {
            if let idx = previewMediaIndex {
                MediaViewerView(urls: mediaURLs, initialIndex: idx)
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
    }

    private func cardBackground(_ palette: TeleportPalette) -> some View {
        RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
            .fill(palette.surfaceRaised)
            .overlay(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                    .stroke(palette.border, lineWidth: TeleportDimens.hairline)
            )
    }

    private func emptySharedLabel(_ text: String, palette: TeleportPalette) -> some View {
        Text(text)
            .font(TeleportTypography.caption)
            .foregroundColor(palette.textMuted)
            .frame(maxWidth: .infinity, alignment: .center)
            .padding(.vertical, TeleportDimens.spacing16)
    }

    private func securityRow(_ label: String, value: String, palette: TeleportPalette) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label)
                .font(TeleportTypography.labelSmall)
                .foregroundColor(palette.textMuted)
            Text(value)
                .font(TeleportTypography.monoCaption)
                .foregroundColor(palette.text)
                .textSelection(.enabled)
        }
    }

    private func extractLinks(from items: [ChatItem]) -> [String] {
        guard let detector = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.link.rawValue) else {
            return []
        }
        var found: [String] = []
        for item in items {
            guard let text = item.text, !text.isEmpty else { continue }
            let range = NSRange(text.startIndex..<text.endIndex, in: text)
            for match in detector.matches(in: text, options: [], range: range) {
                if let url = match.url?.absoluteString, !found.contains(url) {
                    found.append(url)
                }
            }
        }
        return found
    }
}
