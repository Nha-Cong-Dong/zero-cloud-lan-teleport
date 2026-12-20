import SwiftUI
import TeleportApp

struct SettingsView: View {
    @EnvironmentObject private var vm: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @State private var draft: AppSettings = AppSettings()

    var body: some View {
        NavigationStack {
            Form {
                Section("Chung") {
                    TextField("Tên thiết bị", text: $draft.deviceName)
                    Picker("Ngôn ngữ", selection: $draft.language) {
                        Text("Theo hệ thống").tag(AppLanguage.system)
                        Text("Tiếng Việt").tag(AppLanguage.vi)
                        Text("English").tag(AppLanguage.en)
                    }
                    Text("Tên này hiện với mọi máy trong cùng mạng, kể cả máy lạ chưa ghép đôi. Nếu không muốn lộ tên mình, hãy đặt tên khác.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                Section("Giao diện") {
                    Picker("Chế độ màu", selection: $draft.themeMode) {
                        Text("Theo hệ thống").tag(AppThemeMode.system)
                        Text("Sáng").tag(AppThemeMode.light)
                        Text("Tối").tag(AppThemeMode.dark)
                    }
                    Picker("Màu nhấn", selection: $draft.accent) {
                        ForEach(AppAccent.allCases, id: \.self) { accent in
                            Text(TeleportPalette.accentLabel(accent)).tag(accent)
                        }
                    }
                }

                Section("Thiết bị & Riêng tư") {
                    Toggle("Cho máy chưa ghép đôi thấy máy này", isOn: $draft.visible)
                    Toggle("Ẩn tên thật khi quảng bá mạng", isOn: $draft.stealth)
                }

                Section("Nâng cao") {
                    LabeledContent("Cổng mạng hiện tại", value: vm.boundPort > 0 ? "\(vm.boundPort)" : "Chưa mở")
                    LabeledContent("Thư mục lưu tệp", value: "Tệp > ZCL Teleport")
                    Button("Dọn tệp nhận dở") {
                        vm.cleanOrphanPartials()
                    }
                }
            }
            .navigationTitle("Cài đặt")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Hủy") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Lưu") {
                        vm.saveSettings(draft)
                        dismiss()
                    }
                }
            }
            .onAppear {
                draft = vm.settings
            }
        }
    }
}
