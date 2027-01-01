import SwiftUI
import TeleportApp
import TeleportNet
import UIKit

/// Màn hình Chia sẻ qua trình duyệt (Web Guest) đồng bộ với `WebGuestScreen.kt` (Android) và `web_guest_page.py` (Desktop).
/// Giữ sáng màn hình khi phiên đang mở và nhắc rõ người dùng giữ ứng dụng ở tiền cảnh.
public struct WebGuestView: View {
    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme

    @State private var server: WebGuestServer?
    @State private var isRunning: Bool = false
    @State private var port: UInt16 = 0
    @State private var pin: String = ""
    @State private var mode: WebGuestMode = .both
    @State private var oneShot: Bool = false
    @State private var selectedIPIndex: Int = 0
    @State private var sharedFiles: [WebGuestSharedFile] = []
    @State private var showFileImporter: Bool = false
    @State private var showLargeQr: Bool = false
    @State private var errorMessage: String?

    public init() {}

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = viewModel.copy
        let addrs = viewModel.localAddresses
        let currentIP = addrs.indices.contains(selectedIPIndex) ? addrs[selectedIPIndex] : addrs.first
        let urlString: String? = (isRunning && port > 0 && currentIP != nil) ? "http://\(currentIP!):\(port)" : nil

        NavigationStack {
            ScrollView {
                VStack(spacing: TeleportDimens.spacing16) {
                    // Công tắc bật/tắt phiên
                    VStack(alignment: .leading, spacing: TeleportDimens.spacing8) {
                        Toggle(
                            copy.webGuestEnableToggle,
                            isOn: Binding(
                                get: { isRunning },
                                set: { enabled in toggleServer(enabled) }
                            )
                        )
                        .font(TeleportTypography.bodySemibold)
                        .tint(palette.accentStrong)

                        Text(isRunning ? copy.webGuestKeepOpenNotice : copy.webGuestSubtitle)
                            .font(TeleportTypography.caption)
                            .foregroundColor(isRunning ? palette.warning : palette.textMuted)
                    }
                    .padding(TeleportDimens.spacing16)
                    .background(cardBackground(palette))

                    if let errorMessage {
                        Text(errorMessage)
                            .font(TeleportTypography.caption)
                            .foregroundColor(palette.danger)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }

                    // QR truy cập + PIN 6 số khi đang bật
                    if let urlString {
                        VStack(spacing: TeleportDimens.spacing12) {
                            if let qr = QrCodeRenderer.render(urlString) {
                                Button {
                                    showLargeQr = true
                                } label: {
                                    Image(uiImage: qr)
                                        .interpolation(.none)
                                        .resizable()
                                        .scaledToFit()
                                        .frame(width: 190, height: 190)
                                        .padding(TeleportDimens.spacing12)
                                        .background(
                                            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                                                .fill(Color.white)
                                        )
                                }
                                .buttonStyle(.plain)
                                .accessibilityLabel(copy.webGuestTitle)
                            }

                            VStack(spacing: 4) {
                                Text(copy.webGuestPinLabel)
                                    .font(TeleportTypography.labelSmall)
                                    .foregroundColor(palette.textMuted)
                                Text("\(pin.prefix(3)) \(pin.suffix(3))")
                                    .font(TeleportTypography.pairingCode)
                                    .foregroundColor(palette.text)
                            }

                            HStack {
                                Text(urlString)
                                    .font(TeleportTypography.monoCaption)
                                    .foregroundColor(palette.text)
                                Spacer()
                                Button {
                                    UIPasteboard.general.string = urlString
                                    viewModel.statusBanner = copy.copied
                                } label: {
                                    TeleportIconView(.copy, size: 18)
                                        .foregroundColor(palette.accentStrong)
                                }
                                .accessibilityLabel(copy.copyText)
                            }
                            .padding(TeleportDimens.spacing12)
                            .background(
                                RoundedRectangle(cornerRadius: TeleportDimens.radiusControl, style: .continuous)
                                    .fill(palette.surface)
                            )

                            if addrs.count > 1 {
                                Picker(copy.localAddressesSection, selection: $selectedIPIndex) {
                                    ForEach(Array(addrs.enumerated()), id: \.offset) { idx, ip in
                                        Text(ip).tag(idx)
                                    }
                                }
                                .pickerStyle(.segmented)
                            }
                        }
                        .padding(TeleportDimens.spacing16)
                        .background(cardBackground(palette))
                    }

                    // Tùy chọn quyền phiên & 1 lượt
                    VStack(alignment: .leading, spacing: TeleportDimens.spacing12) {
                        Text(copy.webGuestModeLabel)
                            .font(TeleportTypography.bodyMedium)
                            .foregroundColor(palette.text)
                        Picker(copy.webGuestModeLabel, selection: $mode) {
                            Text(copy.webGuestModeBoth).tag(WebGuestMode.both)
                            Text(copy.webGuestModeReceiveOnly).tag(WebGuestMode.receiveOnly)
                            Text(copy.webGuestModeSendOnly).tag(WebGuestMode.sendOnly)
                            Text(copy.webGuestModeDropOnly).tag(WebGuestMode.dropOnly)
                        }
                        .pickerStyle(.menu)
                        .onChange(of: mode) { newMode in
                            Task { await server?.configure(mode: newMode, oneShot: oneShot) }
                        }

                        Toggle(copy.webGuestOneShot, isOn: $oneShot)
                            .font(TeleportTypography.body)
                            .tint(palette.accentStrong)
                            .onChange(of: oneShot) { newVal in
                                Task { await server?.configure(mode: mode, oneShot: newVal) }
                            }
                    }
                    .padding(TeleportDimens.spacing16)
                    .background(cardBackground(palette))

                    // Danh sách tệp đang chia sẻ cho khách
                    VStack(alignment: .leading, spacing: TeleportDimens.spacing12) {
                        HStack {
                            Text(copy.webGuestSharedFilesSection)
                                .font(TeleportTypography.section)
                                .foregroundColor(palette.text)
                            Spacer()
                            Button {
                                showFileImporter = true
                            } label: {
                                HStack(spacing: 4) {
                                    TeleportIconView(.add, size: 16)
                                    Text(copy.chooseFiles)
                                        .font(TeleportTypography.caption)
                                }
                                .foregroundColor(palette.accentText)
                            }
                        }

                        if sharedFiles.isEmpty {
                            SecondaryActionButton(copy.webGuestAddFiles, icon: .attach, palette: palette) {
                                showFileImporter = true
                            }
                        } else {
                            ForEach(sharedFiles) { file in
                                HStack(spacing: TeleportDimens.spacing8) {
                                    FileTypeBadge(fileName: file.name, palette: palette)
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(file.name)
                                            .font(TeleportTypography.caption)
                                            .foregroundColor(palette.text)
                                            .lineLimit(1)
                                        Text(ByteFormatter.format(file.size))
                                            .font(TeleportTypography.labelSmall)
                                            .foregroundColor(palette.textMuted)
                                    }
                                    Spacer()
                                    Button {
                                        Task {
                                            await server?.removeSharedFile(id: file.id)
                                            sharedFiles.removeAll { $0.id == file.id }
                                        }
                                    } label: {
                                        TeleportIconView(.delete, size: 18)
                                            .foregroundColor(palette.danger)
                                    }
                                    .accessibilityLabel(copy.delete)
                                }
                            }
                        }
                    }
                    .padding(TeleportDimens.spacing16)
                    .background(cardBackground(palette))
                }
                .padding(TeleportDimens.spacing16)
            }
            .background(palette.surface.ignoresSafeArea())
            .navigationTitle(copy.webGuestTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(copy.done) {
                        stopServerAndDismiss()
                    }
                }
            }
            .fileImporter(
                isPresented: $showFileImporter,
                allowedContentTypes: [.item],
                allowsMultipleSelection: true
            ) { result in
                if case let .success(urls) = result {
                    let copied = copyToTemporaryForSharing(urls)
                    Task {
                        let srv = ensureServer()
                        await srv.addSharedFiles(copied)
                        let updated = await srv.sharedFiles
                        await MainActor.run { sharedFiles = updated }
                    }
                }
            }
            .sheet(isPresented: $showLargeQr) {
                if let urlString, let qr = QrCodeRenderer.render(urlString, scale: 14) {
                    VStack(spacing: TeleportDimens.spacing16) {
                        Image(uiImage: qr)
                            .interpolation(.none)
                            .resizable()
                            .scaledToFit()
                            .padding(TeleportDimens.spacing24)
                            .background(Color.white)
                            .clipShape(RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusBlock, style: .continuous))
                        Text(urlString)
                            .font(TeleportTypography.monoCaption)
                        Button(copy.close) { showLargeQr = false }
                    }
                    .padding(TeleportDimens.spacing24)
                }
            }
        }
        .onDisappear {
            Task { await server?.stop() }
            UIApplication.shared.isIdleTimerDisabled = false
        }
    }

    private func ensureServer() -> WebGuestServer {
        if let server { return server }
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        let receiveDir = docs.appendingPathComponent("ZCL Teleport", isDirectory: true)
        let created = WebGuestServer(receiveDirectory: receiveDir)
        server = created
        return created
    }

    private func toggleServer(_ enabled: Bool) {
        let srv = ensureServer()
        if enabled {
            errorMessage = nil
            Task {
                await srv.configure(mode: mode, oneShot: oneShot)
                do {
                    let result = try await srv.start()
                    await MainActor.run {
                        port = result.port
                        pin = result.pin
                        isRunning = true
                        UIApplication.shared.isIdleTimerDisabled = true
                    }
                } catch {
                    await MainActor.run {
                        errorMessage = error.localizedDescription
                        isRunning = false
                    }
                }
            }
        } else {
            Task {
                await srv.stop()
                await MainActor.run {
                    isRunning = false
                    port = 0
                    UIApplication.shared.isIdleTimerDisabled = false
                }
            }
        }
    }

    private func stopServerAndDismiss() {
        Task { await server?.stop() }
        UIApplication.shared.isIdleTimerDisabled = false
        dismiss()
    }

    private func copyToTemporaryForSharing(_ urls: [URL]) -> [URL] {
        var out: [URL] = []
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("WebGuestShared", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        for url in urls {
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            let dest = dir.appendingPathComponent(url.lastPathComponent)
            try? FileManager.default.removeItem(at: dest)
            if (try? FileManager.default.copyItem(at: url, to: dest)) != nil {
                out.append(dest)
            }
        }
        return out
    }

    private func cardBackground(_ palette: TeleportPalette) -> some View {
        RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
            .fill(palette.surfaceRaised)
            .overlay(
                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                    .stroke(palette.border, lineWidth: TeleportDimens.hairline)
            )
    }
}
