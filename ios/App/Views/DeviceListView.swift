import SwiftUI
import TeleportApp
import TeleportTrust

struct DeviceListView: View {
    @EnvironmentObject private var vm: AppViewModel
    @Environment(\.colorScheme) private var colorScheme
    @State private var showIPSheet = false
    @State private var showRadar = false
    @State private var showSettings = false

    private var palette: TeleportPalette {
        TeleportPalette.forScheme(colorScheme, accent: vm.settings.accent)
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 16) {
                    if let banner = vm.statusBanner {
                        HStack(spacing: 10) {
                            Image(systemName: "info.circle")
                                .foregroundStyle(palette.accent)
                            Text(banner)
                                .font(.footnote)
                                .foregroundStyle(palette.textPrimary)
                            Spacer()
                            Button {
                                vm.statusBanner = nil
                            } label: {
                                Image(systemName: "xmark")
                                    .font(.caption)
                                    .foregroundStyle(palette.textMuted)
                            }
                        }
                        .padding(12)
                        .background(palette.bgSurface, in: RoundedRectangle(cornerRadius: 12))
                        .overlay(RoundedRectangle(cornerRadius: 12).stroke(palette.border, lineWidth: 1))
                    }

                    thisDeviceCard

                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            Text("Máy tin cậy")
                                .font(.headline)
                                .foregroundStyle(palette.textPrimary)
                            Spacer()
                            Button {
                                showRadar = true
                            } label: {
                                Label("Tìm máy mới", systemImage: "dot.radiowaves.left.and.right")
                                    .font(.subheadline.weight(.medium))
                            }
                            .tint(palette.accent)
                        }

                        if vm.trustedDevices.isEmpty {
                            emptyDevicesCard
                        } else {
                            ForEach(vm.trustedDevices) { device in
                                NavigationLink {
                                    ChatView(device: device)
                                } label: {
                                    deviceRow(device)
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    }
                }
                .padding(16)
            }
            .background(palette.bgCanvas.ignoresSafeArea())
            .navigationTitle("ZCL Teleport")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        showSettings = true
                    } label: {
                        Image(systemName: "gearshape")
                            .foregroundStyle(palette.textPrimary)
                    }
                }
            }
            .sheet(isPresented: $showIPSheet) {
                localAddressesSheet
            }
            .sheet(isPresented: $showRadar) {
                RadarView()
                    .environmentObject(vm)
            }
            .sheet(isPresented: $showSettings) {
                SettingsView()
                    .environmentObject(vm)
            }
        }
        .tint(palette.accent)
    }

    private var thisDeviceCard: some View {
        Button {
            showIPSheet = true
        } label: {
            HStack(spacing: 14) {
                ZStack {
                    RoundedRectangle(cornerRadius: 12)
                        .fill(palette.accentSoft)
                        .frame(width: 44, height: 44)
                    Image(systemName: "iphone")
                        .font(.system(size: 20, weight: .medium))
                        .foregroundStyle(palette.accent)
                }

                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 6) {
                        Text(vm.settings.deviceName)
                            .font(.headline)
                            .foregroundStyle(palette.textPrimary)
                        Text("Máy này")
                            .font(.caption2.weight(.semibold))
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(palette.accentSoft, in: Capsule())
                            .foregroundStyle(palette.accent)
                    }
                    Text(vm.settings.visible ? "Đang hiện trong mạng nội bộ" : "Đang ẩn với máy lạ")
                        .font(.caption)
                        .foregroundStyle(palette.textSecondary)
                }

                Spacer()

                Image(systemName: "network")
                    .foregroundStyle(palette.textMuted)
            }
            .padding(14)
            .background(palette.bgSurface, in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).stroke(palette.border, lineWidth: 1))
        }
        .buttonStyle(.plain)
    }

    private var emptyDevicesCard: some View {
        VStack(spacing: 12) {
            Image(systemName: "laptopcomputer.and.iphone")
                .font(.system(size: 32, weight: .light))
                .foregroundStyle(palette.textMuted)
            Text("Chưa có máy nào được ghép đôi")
                .font(.subheadline.weight(.medium))
                .foregroundStyle(palette.textPrimary)
            Text("Chạm Tìm máy mới để ghép đôi nhanh với máy tính hoặc điện thoại trong cùng Wi-Fi.")
                .font(.caption)
                .foregroundStyle(palette.textSecondary)
                .multilineTextAlignment(.center)
            Button("Tìm máy mới") {
                showRadar = true
            }
            .buttonStyle(.borderedProminent)
            .tint(palette.accent)
        }
        .frame(maxWidth: .infinity)
        .padding(24)
        .background(palette.bgSurface, in: RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).stroke(palette.border, lineWidth: 1))
    }

    private func deviceRow(_ device: TrustedDevice) -> some View {
        let isOnline = vm.connectedDeviceIds.contains(device.deviceId)
        return HStack(spacing: 12) {
            ZStack(alignment: .bottomTrailing) {
                RoundedRectangle(cornerRadius: 12)
                    .fill(palette.bgElevated)
                    .frame(width: 44, height: 44)
                Image(systemName: ByteFormatter.osSymbol(device.os))
                    .font(.system(size: 19, weight: .medium))
                    .foregroundStyle(palette.textPrimary)
                    .frame(width: 44, height: 44)
                Circle()
                    .fill(isOnline ? palette.success : palette.textMuted)
                    .frame(width: 10, height: 10)
                    .overlay(Circle().stroke(palette.bgSurface, lineWidth: 2))
            }

            VStack(alignment: .leading, spacing: 2) {
                Text(device.nickname?.isEmpty == false ? device.nickname! : device.name)
                    .font(.body.weight(.medium))
                    .foregroundStyle(palette.textPrimary)
                Text("\(ByteFormatter.osLabel(device.os)) · \(isOnline ? "Trực tuyến" : "Ngoại tuyến")")
                    .font(.caption)
                    .foregroundStyle(isOnline ? palette.success : palette.textSecondary)
            }

            Spacer()

            Image(systemName: "chevron.right")
                .font(.caption.weight(.semibold))
                .foregroundStyle(palette.textMuted)
        }
        .padding(12)
        .background(palette.bgSurface, in: RoundedRectangle(cornerRadius: 14))
        .overlay(RoundedRectangle(cornerRadius: 14).stroke(palette.border, lineWidth: 1))
    }

    private var localAddressesSheet: some View {
        NavigationStack {
            List {
                Section("Địa chỉ mạng nội bộ") {
                    if vm.localAddresses.isEmpty {
                        Text("Chưa có địa chỉ Wi-Fi nội bộ")
                            .foregroundStyle(.secondary)
                    } else {
                        ForEach(vm.localAddresses, id: \.self) { ip in
                            let endpoint = vm.boundPort > 0 ? "\(ip):\(vm.boundPort)" : ip
                            HStack {
                                Text(endpoint)
                                    .font(.system(.body, design: .monospaced))
                                Spacer()
                                Button {
                                    UIPasteboard.general.string = endpoint
                                } label: {
                                    Image(systemName: "doc.on.doc")
                                }
                            }
                        }
                    }
                }
                Section("Chi tiết bảo mật") {
                    LabeledContent("Pin ngắn", value: vm.localShortPin)
                    LabeledContent("Mã thiết bị", value: String(vm.localDeviceId.prefix(12)))
                }
            }
            .navigationTitle("Địa chỉ máy này")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Xong") { showIPSheet = false }
                }
            }
        }
        .presentationDetents([.medium])
    }
}
