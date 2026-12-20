import SwiftUI
import TeleportApp
import TeleportCore

struct RadarView: View {
    @EnvironmentObject private var vm: AppViewModel
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dismiss) private var dismiss

    @State private var showManualIP = false
    @State private var manualEndpoint = ""

    private var palette: TeleportPalette {
        TeleportPalette.forScheme(colorScheme, accent: vm.settings.accent)
    }

    private var unpairedDiscovered: [DiscoveredServiceRecord] {
        let trustedIds = Set(vm.trustedDevices.map(\.deviceId))
        return vm.discoveredDevices.filter { !trustedIds.contains($0.deviceId) }
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 20) {
                    radarRings

                    Toggle("Cho phép máy khác ghép đôi tới máy này", isOn: Binding(
                        get: { vm.waitingForPairing },
                        set: { vm.toggleWaitingForPairing($0) }
                    ))
                    .padding(14)
                    .background(palette.bgSurface, in: RoundedRectangle(cornerRadius: 14))
                    .overlay(RoundedRectangle(cornerRadius: 14).stroke(palette.border, lineWidth: 1))

                    VStack(alignment: .leading, spacing: 10) {
                        Text("Thiết bị trong mạng nội bộ")
                            .font(.headline)
                            .foregroundStyle(palette.textPrimary)

                        if unpairedDiscovered.isEmpty {
                            Text("Đang quét qua Bonjour (_teleport._tcp)... Nếu không thấy máy kia, hãy dùng nút Kết nối bằng IP ở góc trên.")
                                .font(.caption)
                                .foregroundStyle(palette.textSecondary)
                                .padding(14)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .background(palette.bgSurface, in: RoundedRectangle(cornerRadius: 14))
                        } else {
                            ForEach(unpairedDiscovered, id: \.deviceId) { rec in
                                HStack(spacing: 12) {
                                    Image(systemName: ByteFormatter.osSymbol(rec.os))
                                        .font(.title3)
                                        .foregroundStyle(palette.accent)
                                        .frame(width: 36, height: 36)
                                        .background(palette.accentSoft, in: RoundedRectangle(cornerRadius: 10))
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(rec.name)
                                            .font(.body.weight(.medium))
                                            .foregroundStyle(palette.textPrimary)
                                        Text(ByteFormatter.osLabel(rec.os))
                                            .font(.caption)
                                            .foregroundStyle(palette.textSecondary)
                                    }
                                    Spacer()
                                    Button("Ghép đôi") {
                                        if let ip = rec.addresses.first {
                                            vm.pairWith(host: ip, port: rec.port)
                                        }
                                    }
                                    .buttonStyle(.borderedProminent)
                                    .controlSize(.small)
                                }
                                .padding(12)
                                .background(palette.bgSurface, in: RoundedRectangle(cornerRadius: 14))
                                .overlay(RoundedRectangle(cornerRadius: 14).stroke(palette.border, lineWidth: 1))
                            }
                        }
                    }
                }
                .padding(16)
            }
            .background(palette.bgCanvas.ignoresSafeArea())
            .navigationTitle("Tìm máy mới")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Đóng") { dismiss() }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        showManualIP = true
                    } label: {
                        Image(systemName: "globe")
                    }
                }
            }
            .alert("Kết nối bằng IP", isPresented: $showManualIP) {
                TextField("192.168.1.10 hoặc 192.168.1.10:47474", text: $manualEndpoint)
                    .keyboardType(.numbersAndPunctuation)
                Button("Hủy", role: .cancel) {}
                Button("Ghép đôi") {
                    connectManualEndpoint()
                }
            } message: {
                Text("Nhập địa chỉ IPv4 (và cổng nếu khác 47474) của máy cần ghép đôi.")
            }
        }
        .tint(palette.accent)
    }

    private var radarRings: some View {
        ZStack {
            Circle()
                .stroke(palette.accent.opacity(0.18), lineWidth: 1.5)
                .frame(width: 170, height: 170)
            Circle()
                .stroke(palette.accent.opacity(0.32), lineWidth: 1.5)
                .frame(width: 116, height: 116)
            Circle()
                .fill(palette.accentSoft)
                .frame(width: 62, height: 62)
            Image(systemName: "dot.radiowaves.left.and.right")
                .font(.system(size: 24, weight: .medium))
                .foregroundStyle(palette.accent)
        }
        .padding(.vertical, 8)
    }

    private func connectManualEndpoint() {
        let trimmed = manualEndpoint.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        let parts = trimmed.split(separator: ":", maxSplits: 1)
        let host = String(parts[0])
        let port: UInt16 = parts.count == 2 ? (UInt16(parts[1]) ?? 47474) : 47474
        vm.pairWith(host: host, port: port)
    }
}
