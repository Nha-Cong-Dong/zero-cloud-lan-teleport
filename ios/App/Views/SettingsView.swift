import SwiftUI
import TeleportApp
import UIKit

/// Màn hình Cài đặt đúng 4 mục đồng nhất Desktop (`settings_sections.py`) & Android (`SettingsScreen.kt`):
/// 1. Chung · 2. Giao diện · 3. Thiết bị & Riêng tư · 4. Nâng cao.
public struct SettingsView: View {
    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme

    @State private var draft: AppSettings = AppSettings()
    @State private var showClearAllConfirm = false
    @State private var showReceipts = false

    public init() {}

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: draft.accent)
        let copy = AppCopy(language: draft.language)

        NavigationStack {
            Form {
                // 1. Chung
                Section {
                    TextField(copy.deviceNameField, text: $draft.deviceName)
                        .font(TeleportTypography.body)
                    HStack {
                        Text(copy.saveFolderLabel)
                        Spacer()
                        Text(copy.saveFolderValue)
                            .foregroundColor(palette.textMuted)
                    }
                    Toggle(copy.subfolderToggle, isOn: $draft.createSubfolderPerTransfer)
                    Toggle(copy.autoSavePhotosToggle, isOn: $draft.autoSaveMediaToPhotos)
                } header: {
                    Text(copy.sectionGeneral)
                } footer: {
                    Text(copy.deviceNameNote)
                }

                // 2. Giao diện
                Section(copy.sectionAppearance) {
                    Picker(copy.themeModeField, selection: $draft.themeMode) {
                        Text(copy.followSystem).tag(AppThemeMode.system)
                        Text(copy.themeLight).tag(AppThemeMode.light)
                        Text(copy.themeDark).tag(AppThemeMode.dark)
                    }

                    VStack(alignment: .leading, spacing: TeleportDimens.spacing8) {
                        Text(copy.accentField)
                            .font(TeleportTypography.caption)
                            .foregroundColor(palette.textMuted)
                        HStack(spacing: TeleportDimens.spacing12) {
                            ForEach(AppAccent.allCases, id: \.self) { accent in
                                let swatch = TeleportPalette.color(for: accent, isDark: colorScheme == .dark)
                                let isSelected = draft.accent == accent
                                Button {
                                    draft.accent = accent
                                } label: {
                                    Circle()
                                        .fill(swatch)
                                        .frame(width: 30, height: 30)
                                        .overlay(
                                            Circle().stroke(
                                                isSelected ? palette.text : Color.clear,
                                                lineWidth: 2.5
                                            )
                                            .padding(-3)
                                        )
                                }
                                .buttonStyle(.plain)
                                .accessibilityLabel(TeleportPalette.accentLabel(accent, language: draft.language))
                                .accessibilityAddTraits(isSelected ? .isSelected : [])
                            }
                        }
                        .padding(.vertical, 4)
                    }

                    Picker(copy.languageField, selection: $draft.language) {
                        Text(copy.followSystem).tag(AppLanguage.system)
                        Text("Tiếng Việt").tag(AppLanguage.vi)
                        Text("English").tag(AppLanguage.en)
                    }
                }

                // 3. Thiết bị & Riêng tư
                Section(copy.sectionPrivacy) {
                    Picker(
                        copy.visibilityField,
                        selection: Binding(
                            get: { draft.visibilityMode },
                            set: { draft.visibilityMode = $0 }
                        )
                    ) {
                        Text(copy.visibilityEveryone).tag(VisibilityMode.everyone)
                        Text(copy.visibilityTrustedOnly).tag(VisibilityMode.trustedOnly)
                        Text(copy.visibilityStealth).tag(VisibilityMode.stealth)
                    }

                    ForEach(viewModel.trustedDevices) { dev in
                        NavigationLink {
                            DeviceInfoView(device: dev)
                                .environmentObject(viewModel)
                        } label: {
                            HStack {
                                TeleportIconView(ByteFormatter.osIcon(dev.os), size: 18)
                                    .foregroundColor(palette.accentStrong)
                                Text(dev.displayName)
                                Spacer()
                                if dev.autoAccept {
                                    TeleportIconView(.checkmarkCircle, size: 14)
                                        .foregroundColor(palette.success)
                                }
                            }
                        }
                    }

                    Button(role: .destructive) {
                        showClearAllConfirm = true
                    } label: {
                        Text(copy.clearAllHistory)
                    }
                }

                // 4. Nâng cao
                Section {
                    Toggle(copy.autoAcceptAllToggle, isOn: $draft.autoAcceptAll)

                    Stepper(
                        "\(copy.acceptTimeoutLabel): \(copy.secondsValue(draft.acceptTimeoutSec))",
                        value: $draft.acceptTimeoutSec,
                        in: 10...600,
                        step: 10
                    )

                    Picker(copy.speedLimitLabel, selection: $draft.speedLimitBps) {
                        Text(copy.unlimitedLabel).tag(Int64(0))
                        Text("5 MB/s").tag(Int64(5 * 1_048_576))
                        Text("20 MB/s").tag(Int64(20 * 1_048_576))
                        Text("50 MB/s").tag(Int64(50 * 1_048_576))
                        Text("100 MB/s").tag(Int64(100 * 1_048_576))
                    }

                    Stepper(
                        "\(copy.tempRetentionLabel): \(copy.daysValue(draft.tempRetentionDays))",
                        value: $draft.tempRetentionDays,
                        in: 1...90
                    )

                    Button(copy.cleanPartialsButton) {
                        viewModel.cleanOrphanPartials()
                    }

                    Button(copy.receiptsTitle) {
                        showReceipts = true
                    }

                    Button(copy.exportDiagButton) {
                        viewModel.copyDiagnosticSummary()
                    }

                    HStack {
                        Text(copy.currentPortLabel)
                        Spacer()
                        Text(viewModel.boundPort > 0 ? "\(viewModel.boundPort)" : copy.portClosed)
                            .font(TeleportTypography.monoCaption)
                            .foregroundColor(palette.textMuted)
                    }

                    Button {
                        UIPasteboard.general.string = viewModel.localFingerprint
                        viewModel.statusBanner = copy.copied
                    } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(copy.fingerprintLabel)
                                .foregroundColor(palette.text)
                            Text(String(viewModel.localFingerprint.prefix(24)) + "…")
                                .font(TeleportTypography.monoCaption)
                                .foregroundColor(palette.textMuted)
                        }
                    }
                } header: {
                    Text(copy.sectionAdvanced)
                } footer: {
                    Text(copy.licenseFooter)
                }
            }
            .tint(palette.accentStrong)
            .navigationTitle(copy.settingsTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(copy.cancel) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(copy.save) {
                        viewModel.saveSettings(draft)
                        dismiss()
                    }
                }
            }
            .confirmationDialog(copy.clearAllHistory, isPresented: $showClearAllConfirm, titleVisibility: .visible) {
                Button(copy.delete, role: .destructive) {
                    viewModel.clearAllHistory()
                }
            } message: {
                Text(copy.clearHistoryConfirm)
            }
            .sheet(isPresented: $showReceipts) {
                ReceiptViewerSheet()
                    .environmentObject(viewModel)
            }
        }
        .onAppear {
            draft = viewModel.settings
        }
    }
}
