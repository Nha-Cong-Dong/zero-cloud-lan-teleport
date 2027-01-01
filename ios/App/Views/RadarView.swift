import SwiftUI
import TeleportApp
import TeleportNet

/// Màn hình Tìm máy mới: vòng radar đồng tâm / danh sách, Quét QR, Mã QR của tôi, Nhập IP và Web Guest.
public struct RadarView: View {
    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @State private var showManualIP = false
    @State private var showQrScanner = false
    @State private var showMyQr = false
    @State private var isListMode = false
    @State private var manualInput = ""
    @State private var pulse = false

    public init() {}

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = viewModel.copy
        let trustedIds = Set(viewModel.trustedDevices.map(\.deviceId))
        let candidates = viewModel.discoveredDevices.filter {
            $0.deviceId != viewModel.localDeviceId && !trustedIds.contains($0.deviceId)
        }

        NavigationStack {
            ScrollView {
                VStack(spacing: TeleportDimens.spacing16) {
                    // Chọn chế độ Radar / Danh sách
                    Picker("", selection: $isListMode) {
                        Text(copy.radarMode).tag(false)
                        Text(copy.listMode).tag(true)
                    }
                    .pickerStyle(.segmented)

                    if !isListMode {
                        radarRings(palette: palette)
                            .padding(.vertical, TeleportDimens.spacing8)
                    }

                    // Thanh tác vụ nhanh đồng bộ Android (`DiscoverScreen.kt`)
                    LazyVGrid(
                        columns: [GridItem(.flexible()), GridItem(.flexible())],
                        spacing: TeleportDimens.spacing8
                    ) {
                        quickActionTile(title: copy.scanQrTitle, icon: .qrCode, palette: palette) {
                            showQrScanner = true
                        }
                        quickActionTile(title: copy.myQrTitle, icon: .shareAndroid, palette: palette) {
                            showMyQr = true
                        }
                        quickActionTile(title: copy.connectByIpTitle, icon: .globe, palette: palette) {
                            showManualIP = true
                        }
                        quickActionTile(title: copy.webGuestTitle, icon: .arrowSwap, palette: palette) {
                            dismiss()
                            viewModel.showWebGuest = true
                        }
                    }

                    // Công tắc Chờ ghép đôi (cho phép máy khác kết nối vào ngay cả khi đang ẩn)
                    Toggle(
                        isOn: Binding(
                            get: { viewModel.waitingForPairing },
                            set: { viewModel.toggleWaitingForPairing($0) }
                        )
                    ) {
                        Text(copy.allowIncomingPairing)
                            .font(TeleportTypography.caption)
                            .foregroundColor(palette.text)
                    }
                    .tint(palette.accentStrong)
                    .padding(TeleportDimens.spacing12)
                    .background(
                        RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusInner, style: .continuous)
                            .fill(palette.surfaceRaised)
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusInner, style: .continuous)
                            .stroke(palette.border, lineWidth: TeleportDimens.hairline)
                    )

                    // Danh sách máy lạ phát hiện qua Bonjour
                    VStack(alignment: .leading, spacing: TeleportDimens.spacing12) {
                        Text(copy.devicesOnLanSection)
                            .font(TeleportTypography.section)
                            .foregroundColor(palette.text)

                        if candidates.isEmpty {
                            Text(copy.scanningBonjourHint)
                                .font(TeleportTypography.caption)
                                .foregroundColor(palette.textMuted)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(TeleportDimens.spacing16)
                                .background(
                                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                                        .fill(palette.surfaceRaised)
                                )
                                .overlay(
                                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                                        .stroke(palette.border, lineWidth: TeleportDimens.hairline)
                                )
                        } else {
                            ForEach(candidates, id: \.deviceId) { rec in
                                candidateRow(rec, palette: palette, copy: copy)
                            }
                        }
                    }
                }
                .padding(TeleportDimens.spacing16)
            }
            .background(palette.surface.ignoresSafeArea())
            .navigationTitle(copy.findNewDevices)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(copy.close) { dismiss() }
                }
            }
            .sheet(isPresented: $showQrScanner) {
                QrScannerView { host, port in
                    viewModel.pairWith(host: host, port: port)
                    dismiss()
                }
                .environmentObject(viewModel)
            }
            .sheet(isPresented: $showMyQr) {
                QrDisplaySheet()
                    .environmentObject(viewModel)
            }
            .alert(copy.connectByIpTitle, isPresented: $showManualIP) {
                TextField(copy.connectByIpPlaceholder, text: $manualInput)
                    .keyboardType(.URL)
                Button(copy.cancel, role: .cancel) {}
                Button(copy.pair) {
                    let parsed = parseHostPort(manualInput)
                    if let (host, port) = parsed {
                        viewModel.pairWith(host: host, port: port)
                        dismiss()
                    }
                }
            } message: {
                Text(copy.connectByIpMessage)
            }
        }
        .onAppear {
            if !reduceMotion {
                withAnimation(.easeInOut(duration: 2.0).repeatForever(autoreverses: true)) {
                    pulse = true
                }
            }
        }
    }

    private func quickActionTile(
        title: String,
        icon: TeleportIcon,
        palette: TeleportPalette,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            HStack(spacing: TeleportDimens.spacing8) {
                TeleportIconView(icon, size: 18)
                    .foregroundColor(palette.accentStrong)
                Text(title)
                    .font(TeleportTypography.caption)
                    .foregroundColor(palette.text)
                    .lineLimit(1)
                Spacer(minLength: 0)
            }
            .padding(TeleportDimens.spacing12)
            .frame(minHeight: TeleportDimens.touchTarget)
            .background(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                    .fill(palette.surfaceRaised)
            )
            .overlay(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                    .stroke(palette.border, lineWidth: TeleportDimens.hairline)
            )
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
    }

    private func candidateRow(
        _ rec: DiscoveredServiceRecord,
        palette: TeleportPalette,
        copy: AppCopy
    ) -> some View {
        HStack(spacing: TeleportDimens.spacing12) {
            ZStack {
                Circle()
                    .fill(palette.accentSubtle)
                    .frame(width: TeleportDimens.avatarSmall, height: TeleportDimens.avatarSmall)
                TeleportIconView(ByteFormatter.osIcon(rec.os), size: 20)
                    .foregroundColor(palette.accentStrong)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text(rec.name)
                    .font(TeleportTypography.bodyMedium)
                    .foregroundColor(palette.text)
                Text("\(ByteFormatter.osLabel(rec.os)) · \(rec.addresses.first ?? ""):\(rec.port)")
                    .font(TeleportTypography.labelSmall)
                    .foregroundColor(palette.textMuted)
            }
            Spacer()
            PrimaryActionButton(copy.pair, palette: palette, fullWidth: false) {
                if let ip = rec.addresses.first {
                    viewModel.pairWith(host: ip, port: rec.port)
                    dismiss()
                }
            }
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

    private func radarRings(palette: TeleportPalette) -> some View {
        ZStack {
            Circle()
                .stroke(palette.accentStrong.opacity(pulse ? 0.12 : 0.25), lineWidth: 1.5)
                .frame(width: 150, height: 150)
                .scaleEffect(pulse ? 1.04 : 0.96)
            Circle()
                .stroke(palette.accentStrong.opacity(0.35), lineWidth: 1.5)
                .frame(width: 100, height: 100)
            Circle()
                .fill(palette.accentSubtle)
                .frame(width: 56, height: 56)
            TeleportIconView(.arrowSync, size: 24)
                .foregroundColor(palette.accentStrong)
        }
        .accessibilityHidden(true)
    }

    private func parseHostPort(_ raw: String) -> (String, UInt16)? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        if let idx = trimmed.lastIndex(of: ":") {
            let host = String(trimmed[..<idx])
            let portStr = String(trimmed[trimmed.index(after: idx)...])
            guard !host.isEmpty, let port = UInt16(portStr) else { return nil }
            return (host, port)
        }
        return (trimmed, 47474)
    }
}
