import SwiftUI
import TeleportApp
import TeleportTrust
import UIKit

/// Màn hình chính thích ứng: `NavigationSplitView` trên iPad (2 cột) và `NavigationStack` trên iPhone.
/// Đồng bộ với `HomeScreen.kt` (Android) và `home.py` (Desktop).
public struct DeviceListView: View {
    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.horizontalSizeClass) private var sizeClass

    @State private var showRadar = false
    @State private var showSettings = false
    @State private var showLocalAddresses = false
    @State private var showMyQr = false
    @State private var searchText = ""
    @State private var selectedShareDeviceIds: Set<String> = []
    @State private var infoDevice: TrustedDevice?

    public init() {}

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = viewModel.copy

        Group {
            if sizeClass == .regular {
                NavigationSplitView {
                    listContent(palette: palette, copy: copy, isSplitView: true)
                } detail: {
                    if let selectedId = viewModel.selectedDeviceId,
                       let device = viewModel.trustedDevices.first(where: { $0.deviceId == selectedId }) {
                        ChatView(device: device)
                            .id(device.deviceId)
                    } else {
                        VStack(spacing: TeleportDimens.spacing12) {
                            TeleportIconView(.arrowSwap, size: 36)
                                .foregroundColor(palette.textMuted)
                            Text(copy.selectDevicePlaceholder)
                                .font(TeleportTypography.body)
                                .foregroundColor(palette.textMuted)
                                .multilineTextAlignment(.center)
                        }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .background(palette.surface.ignoresSafeArea())
                    }
                }
            } else {
                NavigationStack {
                    listContent(palette: palette, copy: copy, isSplitView: false)
                }
            }
        }
        .sheet(isPresented: $showRadar) {
            RadarView()
                .environmentObject(viewModel)
        }
        .sheet(isPresented: $showSettings) {
            SettingsView()
                .environmentObject(viewModel)
        }
        .sheet(isPresented: $showLocalAddresses) {
            localAddressesSheet(palette: palette, copy: copy)
        }
        .sheet(isPresented: $showMyQr) {
            QrDisplaySheet()
                .environmentObject(viewModel)
        }
        .sheet(item: $infoDevice) { dev in
            NavigationStack {
                DeviceInfoView(device: dev)
                    .environmentObject(viewModel)
            }
        }
    }

    private func listContent(palette: TeleportPalette, copy: AppCopy, isSplitView: Bool) -> some View {
        let devices = viewModel.sortedTrustedDevices(filter: searchText)
        let inShareMode = !viewModel.pendingShareURLs.isEmpty

        return ScrollView {
            VStack(spacing: TeleportDimens.spacing16) {
                if let banner = viewModel.statusBanner {
                    statusBannerView(banner, palette: palette, copy: copy)
                }

                if inShareMode {
                    shareModeBanner(palette: palette, copy: copy)
                }

                if viewModel.trustedDevices.count >= 5 {
                    searchField(palette: palette, copy: copy)
                }

                // Danh sách máy tin cậy
                VStack(alignment: .leading, spacing: TeleportDimens.spacing12) {
                    HStack {
                        Text(copy.trustedDevicesTitle)
                            .font(TeleportTypography.section)
                            .foregroundColor(palette.text)
                        Spacer()
                        Button {
                            showRadar = true
                        } label: {
                            HStack(spacing: 4) {
                                TeleportIconView(.add, size: 16)
                                Text(copy.findNewDevices)
                                    .font(TeleportTypography.caption)
                            }
                            .foregroundColor(palette.accentText)
                            .padding(.horizontal, TeleportDimens.spacing12)
                            .padding(.vertical, 6)
                            .background(
                                Capsule().fill(palette.accentSubtle)
                            )
                        }
                        .accessibilityLabel(copy.findNewDevices)
                    }

                    if devices.isEmpty {
                        emptyDevicesCard(palette: palette, copy: copy)
                    } else {
                        ForEach(devices) { device in
                            if inShareMode {
                                shareSelectableRow(device: device, palette: palette, copy: copy)
                            } else if isSplitView {
                                Button {
                                    viewModel.selectedDeviceId = device.deviceId
                                } label: {
                                    deviceRow(
                                        device: device,
                                        palette: palette,
                                        copy: copy,
                                        isSelected: viewModel.selectedDeviceId == device.deviceId
                                    )
                                }
                                .buttonStyle(.plain)
                                .contextMenu { peerContextMenu(device: device, copy: copy) }
                            } else {
                                NavigationLink {
                                    ChatView(device: device)
                                } label: {
                                    deviceRow(device: device, palette: palette, copy: copy, isSelected: false)
                                }
                                .buttonStyle(.plain)
                                .contextMenu { peerContextMenu(device: device, copy: copy) }
                            }
                        }
                    }
                }

                // Thẻ "Máy này" ở chân trang (ẩn IP thô trên mặt tiền — chạm mở sheet IP + QR + Web Guest)
                thisDeviceCard(palette: palette, copy: copy)
            }
            .padding(TeleportDimens.spacing16)
        }
        .background(palette.surface.ignoresSafeArea())
        .navigationTitle(copy.appName)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                HStack(spacing: TeleportDimens.spacing12) {
                    Button {
                        viewModel.showWebGuest = true
                    } label: {
                        TeleportIconView(.globe, size: 20)
                            .foregroundColor(palette.text)
                    }
                    .accessibilityLabel(copy.webGuestTitle)

                    Button {
                        showRadar = true
                    } label: {
                        TeleportIconView(.add, size: 20)
                            .foregroundColor(palette.text)
                    }
                    .accessibilityLabel(copy.findNewDevices)

                    Button {
                        showSettings = true
                    } label: {
                        TeleportIconView(.settings, size: 20)
                            .foregroundColor(palette.text)
                    }
                    .accessibilityLabel(copy.settingsTitle)
                }
            }
        }
    }

    private func searchField(palette: TeleportPalette, copy: AppCopy) -> some View {
        HStack(spacing: TeleportDimens.spacing8) {
            TeleportIconView(.search, size: 18)
                .foregroundColor(palette.textMuted)
            TextField(copy.filterDevicesPlaceholder, text: $searchText)
                .font(TeleportTypography.body)
                .foregroundColor(palette.text)
            if !searchText.isEmpty {
                Button {
                    searchText = ""
                } label: {
                    TeleportIconView(.dismiss, size: 16)
                        .foregroundColor(palette.textMuted)
                }
                .accessibilityLabel(copy.close)
            }
        }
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
    }

    private func shareModeBanner(palette: TeleportPalette, copy: AppCopy) -> some View {
        VStack(alignment: .leading, spacing: TeleportDimens.spacing12) {
            HStack {
                TeleportIconView(.shareAndroid, size: 18)
                    .foregroundColor(palette.accentStrong)
                Text("\(copy.shareModeBannerTitle) (\(viewModel.pendingShareURLs.count))")
                    .font(TeleportTypography.bodyMedium)
                    .foregroundColor(palette.text)
                Spacer()
                Button(copy.cancel) {
                    selectedShareDeviceIds.removeAll()
                    viewModel.clearPendingShare()
                }
                .font(TeleportTypography.caption)
                .foregroundColor(palette.danger)
            }
            if !selectedShareDeviceIds.isEmpty {
                PrimaryActionButton(
                    copy.shareModeSendCount(selectedShareDeviceIds.count),
                    icon: .arrowUpload,
                    palette: palette
                ) {
                    let targets = Array(selectedShareDeviceIds)
                    selectedShareDeviceIds.removeAll()
                    viewModel.sendPendingShare(to: targets)
                }
            }
        }
        .padding(TeleportDimens.spacing12)
        .background(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                .fill(palette.accentSubtle)
        )
        .overlay(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                .stroke(palette.accentStrong, lineWidth: TeleportDimens.hairline)
        )
    }

    private func shareSelectableRow(device: TrustedDevice, palette: TeleportPalette, copy: AppCopy) -> some View {
        let isPicked = selectedShareDeviceIds.contains(device.deviceId)
        return Button {
            if isPicked {
                selectedShareDeviceIds.remove(device.deviceId)
            } else {
                selectedShareDeviceIds.insert(device.deviceId)
            }
        } label: {
            HStack(spacing: TeleportDimens.spacing12) {
                TeleportIconView(isPicked ? .checkmarkCircle : .add, size: 22)
                    .foregroundColor(isPicked ? palette.accentStrong : palette.textMuted)
                deviceRow(device: device, palette: palette, copy: copy, isSelected: isPicked)
            }
        }
        .buttonStyle(.plain)
    }

    private func statusBannerView(_ text: String, palette: TeleportPalette, copy: AppCopy) -> some View {
        HStack(spacing: TeleportDimens.spacing8) {
            TeleportIconView(.info, size: 18)
                .foregroundColor(palette.accentStrong)
            Text(text)
                .font(TeleportTypography.caption)
                .foregroundColor(palette.text)
            Spacer()
            Button {
                viewModel.statusBanner = nil
            } label: {
                TeleportIconView(.dismiss, size: 16)
                    .foregroundColor(palette.textMuted)
            }
            .accessibilityLabel(copy.close)
        }
        .padding(TeleportDimens.spacing12)
        .background(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusInner, style: .continuous)
                .fill(palette.surfaceRaised)
        )
        .overlay(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusInner, style: .continuous)
                .stroke(palette.border, lineWidth: TeleportDimens.hairline)
        )
    }

    private func thisDeviceCard(palette: TeleportPalette, copy: AppCopy) -> some View {
        let visibilityText: String = switch viewModel.settings.visibilityMode {
        case .everyone: copy.visibleSubtitle
        case .trustedOnly: copy.trustedOnlySubtitle
        case .stealth: copy.stealthSubtitle
        }

        return Button {
            showLocalAddresses = true
        } label: {
            HStack(spacing: TeleportDimens.spacing12) {
                ZStack {
                    Circle()
                        .fill(palette.accentSubtle)
                        .frame(width: TeleportDimens.avatarSmall, height: TeleportDimens.avatarSmall)
                    TeleportIconView(.phone, size: 20)
                        .foregroundColor(palette.accentStrong)
                }
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: TeleportDimens.spacing8) {
                        Text(viewModel.settings.deviceName)
                            .font(TeleportTypography.bodySemibold)
                            .foregroundColor(palette.text)
                        Text(copy.thisDeviceBadge)
                            .font(TeleportTypography.labelSmall)
                            .foregroundColor(palette.accentText)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 2)
                            .background(Capsule().fill(palette.accentSubtle))
                    }
                    Text(visibilityText)
                        .font(TeleportTypography.labelSmall)
                        .foregroundColor(palette.textMuted)
                }
                Spacer()
                TeleportIconView(.qrCode, size: 18)
                    .foregroundColor(palette.textMuted)
            }
            .padding(TeleportDimens.spacing12)
            .background(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                    .fill(palette.surfaceRaised)
            )
            .overlay(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                    .stroke(palette.border, lineWidth: TeleportDimens.hairline)
            )
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(viewModel.settings.deviceName), \(visibilityText)")
    }

    private func deviceRow(
        device: TrustedDevice,
        palette: TeleportPalette,
        copy: AppCopy,
        isSelected: Bool
    ) -> some View {
        let isOnline = viewModel.connectedDeviceIds.contains(device.deviceId)
        return HStack(spacing: TeleportDimens.spacing12) {
            ZStack {
                Circle()
                    .fill(isOnline ? palette.accentSubtle : palette.selected)
                    .frame(width: TeleportDimens.avatarSmall, height: TeleportDimens.avatarSmall)
                TeleportIconView(ByteFormatter.osIcon(device.os), size: 20)
                    .foregroundColor(isOnline ? palette.accentStrong : palette.offline)
            }
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 6) {
                    Text(device.displayName)
                        .font(TeleportTypography.bodySemibold)
                        .foregroundColor(palette.text)
                        .lineLimit(1)
                    if device.pinned {
                        TeleportIconView(.checkmarkCircle, size: 14)
                            .foregroundColor(palette.accentStrong)
                    }
                }
                HStack(spacing: TeleportDimens.spacing8) {
                    StatusBadge(
                        isOnline: isOnline,
                        label: isOnline ? copy.online : copy.offline,
                        palette: palette
                    )
                    Text("· \(ByteFormatter.osLabel(device.os))")
                        .font(TeleportTypography.labelSmall)
                        .foregroundColor(palette.textMuted)
                }
            }
            Spacer()
            if viewModel.hasActiveTransfer(deviceId: device.deviceId) {
                TeleportIconView(.arrowSync, size: 18)
                    .foregroundColor(palette.accentStrong)
            }
        }
        .padding(TeleportDimens.spacing12)
        .background(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                .fill(isSelected ? palette.selected : palette.surfaceRaised)
        )
        .overlay(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                .stroke(isSelected ? palette.accentStrong : palette.border, lineWidth: TeleportDimens.hairline)
        )
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder
    private func peerContextMenu(device: TrustedDevice, copy: AppCopy) -> some View {
        Button {
            viewModel.updateDevice(device.deviceId) { $0.pinned.toggle() }
        } label: {
            Text(device.pinned ? copy.unpinDevice : copy.pinDevice)
        }
        Button {
            infoDevice = device
        } label: {
            Text(copy.deviceInfo)
        }
        Button {
            viewModel.reconnect(deviceId: device.deviceId)
        } label: {
            Text(copy.reconnectDevice)
        }
        Button(role: .destructive) {
            viewModel.unpair(deviceId: device.deviceId)
        } label: {
            Text(copy.unpair)
        }
    }

    private func emptyDevicesCard(palette: TeleportPalette, copy: AppCopy) -> some View {
        VStack(spacing: TeleportDimens.spacing12) {
            TeleportIconView(.arrowSwap, size: 32)
                .foregroundColor(palette.accentStrong)
            Text(copy.noPairedDevicesTitle)
                .font(TeleportTypography.section)
                .foregroundColor(palette.text)
            Text(copy.noPairedDevicesBody)
                .font(TeleportTypography.caption)
                .foregroundColor(palette.textMuted)
                .multilineTextAlignment(.center)
            PrimaryActionButton(copy.findNewDevices, icon: .add, palette: palette, fullWidth: false) {
                showRadar = true
            }
        }
        .frame(maxWidth: .infinity)
        .padding(TeleportDimens.spacing24)
        .background(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusBlock, style: .continuous)
                .fill(palette.surfaceRaised)
        )
        .overlay(
            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusBlock, style: .continuous)
                .stroke(palette.border, lineWidth: TeleportDimens.hairline)
        )
    }

    private func localAddressesSheet(palette: TeleportPalette, copy: AppCopy) -> some View {
        NavigationStack {
            List {
                Section(copy.localAddressesSection) {
                    if viewModel.localAddresses.isEmpty {
                        Text(copy.noLocalAddress)
                            .foregroundColor(palette.textMuted)
                    } else {
                        ForEach(viewModel.localAddresses, id: \.self) { ip in
                            let endpoint = viewModel.boundPort > 0 ? "\(ip):\(viewModel.boundPort)" : ip
                            HStack {
                                Text(endpoint)
                                    .font(TeleportTypography.monoCaption)
                                Spacer()
                                Button {
                                    UIPasteboard.general.string = endpoint
                                    viewModel.statusBanner = copy.copied
                                } label: {
                                    TeleportIconView(.copy, size: 18)
                                        .foregroundColor(palette.accentStrong)
                                }
                                .accessibilityLabel(copy.copyText)
                            }
                        }
                    }
                }
                Section {
                    Button {
                        showLocalAddresses = false
                        showMyQr = true
                    } label: {
                        HStack {
                            TeleportIconView(.qrCode, size: 18)
                            Text(copy.showMyQrButton)
                        }
                    }
                    Button {
                        showLocalAddresses = false
                        viewModel.showWebGuest = true
                    } label: {
                        HStack {
                            TeleportIconView(.globe, size: 18)
                            Text(copy.webGuestTitle)
                        }
                    }
                }
                Section(copy.securityDetailsSection) {
                    HStack {
                        Text(copy.shortPinLabel)
                        Spacer()
                        Text(viewModel.localShortPin).font(TeleportTypography.monoCaption)
                    }
                    HStack {
                        Text(copy.deviceIdLabel)
                        Spacer()
                        Text(String(viewModel.localDeviceId.prefix(12))).font(TeleportTypography.monoCaption)
                    }
                }
            }
            .navigationTitle(copy.localAddressesTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(copy.done) { showLocalAddresses = false }
                }
            }
        }
        .presentationDetents([.medium, .large])
    }
}
