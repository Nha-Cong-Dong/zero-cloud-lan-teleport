import PhotosUI
import SwiftUI
import TeleportApp
import TeleportTrust
import UniformTypeIdentifiers

struct ChatView: View {
    let device: TrustedDevice

    @EnvironmentObject private var vm: AppViewModel
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dismiss) private var dismiss

    @State private var draftText = ""
    @State private var showFileImporter = false
    @State private var showFolderImporter = false
    @State private var selectedPhotos: [PhotosPickerItem] = []
    @State private var showUnpairConfirm = false

    private var copy: AppCopy { vm.copy }
    private var palette: TeleportPalette {
        TeleportPalette.forScheme(colorScheme, accent: vm.settings.accent)
    }

    private var items: [ChatItem] {
        vm.chatItemsByDevice[device.deviceId] ?? []
    }

    private var isOnline: Bool {
        vm.connectedDeviceIds.contains(device.deviceId)
    }

    var body: some View {
        VStack(spacing: 0) {
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 10) {
                        ForEach(items) { item in
                            bubble(for: item)
                                .id(item.id)
                        }
                    }
                    .padding(14)
                }
                .onChange(of: items.count) { _ in
                    if let last = items.last {
                        withAnimation {
                            proxy.scrollTo(last.id, anchor: .bottom)
                        }
                    }
                }
            }

            Divider()

            composerBar
        }
        .background(palette.bgCanvas.ignoresSafeArea())
        .navigationTitle(device.nickname?.isEmpty == false ? device.nickname! : device.name)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    Text(copy.statusPrefix(isOnline))
                    Button(copy.unpair, role: .destructive) {
                        showUnpairConfirm = true
                    }
                } label: {
                    Image(systemName: "ellipsis.circle")
                }
            }
        }
        .fileImporter(
            isPresented: $showFileImporter,
            allowedContentTypes: [.item],
            allowsMultipleSelection: true
        ) { result in
            if case let .success(urls) = result, !urls.isEmpty {
                vm.sendFiles(urls, to: device.deviceId)
            }
        }
        .fileImporter(
            isPresented: $showFolderImporter,
            allowedContentTypes: [.folder],
            allowsMultipleSelection: false
        ) { result in
            if case let .success(urls) = result, !urls.isEmpty {
                vm.sendFiles(urls, to: device.deviceId)
            }
        }
        .onChange(of: selectedPhotos) { newItems in
            guard !newItems.isEmpty else { return }
            Task {
                var tempURLs: [URL] = []
                for item in newItems {
                    if let data = try? await item.loadTransferable(type: Data.self) {
                        let tmp = FileManager.default.temporaryDirectory
                            .appendingPathComponent("photo_\(UUID().uuidString.prefix(8)).jpg")
                        try? data.write(to: tmp, options: .atomic)
                        tempURLs.append(tmp)
                    }
                }
                if !tempURLs.isEmpty {
                    vm.sendFiles(tempURLs, to: device.deviceId)
                }
                selectedPhotos = []
            }
        }
        .confirmationDialog(
            copy.unpairConfirmTitle(device.name),
            isPresented: $showUnpairConfirm,
            titleVisibility: .visible
        ) {
            Button(copy.unpair, role: .destructive) {
                vm.unpair(deviceId: device.deviceId)
                dismiss()
            }
            Button(copy.close, role: .cancel) {}
        }
    }

    private var composerBar: some View {
        HStack(spacing: 10) {
            Menu {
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
                PhotosPicker(selection: $selectedPhotos, maxSelectionCount: 20, matching: .any(of: [.images, .videos])) {
                    Label(copy.choosePhotosVideos, systemImage: "photo.on.rectangle")
                }
            } label: {
                Image(systemName: "plus.circle")
                    .font(.system(size: 24, weight: .regular))
                    .foregroundStyle(palette.accent)
            }

            TextField(copy.messagePlaceholder, text: $draftText, axis: .vertical)
                .lineLimit(1...4)
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .background(palette.bgSurface, in: RoundedRectangle(cornerRadius: 18))
                .overlay(RoundedRectangle(cornerRadius: 18).stroke(palette.border, lineWidth: 1))

            Button {
                let text = draftText
                draftText = ""
                vm.sendText(text, to: device.deviceId)
            } label: {
                Image(systemName: "arrow.up.circle.fill")
                    .font(.system(size: 28))
                    .foregroundStyle(draftText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? palette.textMuted : palette.accent)
            }
            .disabled(draftText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(palette.bgCanvas)
    }

    @ViewBuilder
    private func bubble(for item: ChatItem) -> some View {
        HStack {
            if item.isOutgoing { Spacer(minLength: 48) }

            VStack(alignment: .leading, spacing: 6) {
                if let text = item.text {
                    Text(text)
                        .font(.body)
                        .foregroundStyle(item.isOutgoing ? Color.white : palette.textPrimary)
                } else {
                    transferCard(item)
                }
            }
            .padding(12)
            .background(
                item.isOutgoing ? palette.accent : palette.bgSurface,
                in: RoundedRectangle(cornerRadius: 16)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 16)
                    .stroke(item.isOutgoing ? Color.clear : palette.border, lineWidth: 1)
            )

            if !item.isOutgoing { Spacer(minLength: 48) }
        }
    }

    private func transferCard(_ item: ChatItem) -> some View {
        let fg: Color = item.isOutgoing ? .white : palette.textPrimary
        let sub: Color = item.isOutgoing ? .white.opacity(0.85) : palette.textSecondary
        let progress = item.totalBytes > 0 ? min(1.0, Double(item.transferredBytes) / Double(item.totalBytes)) : 0

        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Image(systemName: "doc")
                    .foregroundStyle(fg)
                Text(copy.fileCountLabel(item.fileNames.count, singleName: item.fileNames.first))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(fg)
                    .lineLimit(1)
            }
            Text(ByteFormatter.format(item.totalBytes))
                .font(.caption)
                .foregroundStyle(sub)

            if item.status == .transferring {
                ProgressView(value: progress)
                    .tint(item.isOutgoing ? .white : palette.accent)
                HStack(spacing: 10) {
                    if item.speedBytesPerSec > 0 {
                        Text(ByteFormatter.speed(item.speedBytesPerSec))
                            .font(.caption2)
                            .foregroundStyle(sub)
                    }
                    Spacer()
                    if let tid = item.transferId {
                        Button(copy.pause) {
                            vm.pauseTransfer(tid, deviceId: device.deviceId)
                        }
                        .font(.caption.weight(.medium))
                        .foregroundStyle(fg)
                    }
                }
            } else if item.status == .paused, let tid = item.transferId {
                ProgressView(value: progress)
                    .tint(sub)
                HStack(spacing: 10) {
                    Text(copy.transferStatusLabel(.paused))
                        .font(.caption2)
                        .foregroundStyle(sub)
                    Spacer()
                    Button(copy.resume) {
                        vm.resumeTransfer(tid, deviceId: device.deviceId)
                    }
                    .font(.caption.weight(.medium))
                    .foregroundStyle(fg)
                }
            } else if item.status == .pendingOffer, !item.isOutgoing, let tid = item.transferId {
                HStack(spacing: 8) {
                    Button(copy.accept) {
                        vm.respondOffer(transferId: tid, accept: true)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
                    Button(copy.reject) {
                        vm.respondOffer(transferId: tid, accept: false)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
            } else if let status = item.status {
                Text(copy.transferStatusLabel(status))
                    .font(.caption2)
                    .foregroundStyle(sub)
            }
        }
    }
}
