import SwiftUI
import TeleportApp

struct SettingsView: View {
    @EnvironmentObject private var vm: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @State private var draft: AppSettings = AppSettings()

    private var copy: AppCopy { AppCopy(language: draft.language) }

    var body: some View {
        NavigationStack {
            Form {
                Section(copy.sectionGeneral) {
                    TextField(copy.deviceNameField, text: $draft.deviceName)
                    Picker(copy.languageField, selection: $draft.language) {
                        Text(copy.followSystem).tag(AppLanguage.system)
                        Text("Tiếng Việt").tag(AppLanguage.vi)
                        Text("English").tag(AppLanguage.en)
                    }
                    Toggle(copy.subfolderToggle, isOn: $draft.createSubfolderPerTransfer)
                    Text(copy.deviceNameNote)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                Section(copy.sectionAppearance) {
                    Picker(copy.themeModeField, selection: $draft.themeMode) {
                        Text(copy.followSystem).tag(AppThemeMode.system)
                        Text(copy.themeLight).tag(AppThemeMode.light)
                        Text(copy.themeDark).tag(AppThemeMode.dark)
                    }
                    Picker(copy.accentField, selection: $draft.accent) {
                        ForEach(AppAccent.allCases, id: \.self) { accent in
                            Text(TeleportPalette.accentLabel(accent, language: draft.language)).tag(accent)
                        }
                    }
                }

                Section(copy.sectionPrivacy) {
                    Toggle(copy.visibleToggle, isOn: $draft.visible)
                    Toggle(copy.stealthToggle, isOn: $draft.stealth)
                }

                Section(copy.sectionAdvanced) {
                    LabeledContent(copy.currentPortLabel, value: vm.boundPort > 0 ? "\(vm.boundPort)" : copy.portClosed)
                    LabeledContent(copy.saveFolderLabel, value: copy.saveFolderValue)
                    Button(copy.cleanPartialsButton) {
                        vm.cleanOrphanPartials()
                    }
                    Button(copy.exportDiagButton) {
                        vm.copyDiagnosticSummary()
                    }
                }
            }
            .navigationTitle(copy.settingsTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(copy.cancel) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(copy.save) {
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
