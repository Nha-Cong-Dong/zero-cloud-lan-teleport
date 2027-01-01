import SwiftUI
import TeleportApp

/// Màn chào đầu lần chạy đầu tiên, đồng bộ với `OnboardingScreen.kt` (Android) và `first_run.py` (Desktop).
public struct OnboardingView: View {
    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.colorScheme) private var colorScheme

    @State private var deviceName: String = ""
    @State private var language: AppLanguage = .system

    public init() {}

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = AppCopy(language: language)

        ScrollView {
            VStack(spacing: TeleportDimens.spacing24) {
                Spacer(minLength: TeleportDimens.spacing24)

                ZStack {
                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusBlock, style: .continuous)
                        .fill(palette.accentSubtle)
                        .frame(width: 76, height: 76)
                    TeleportIconView(.arrowSwap, size: 36)
                        .foregroundColor(palette.accentStrong)
                }
                .accessibilityHidden(true)

                VStack(spacing: TeleportDimens.spacing8) {
                    Text(copy.onboardingTitle)
                        .font(TeleportTypography.title)
                        .foregroundColor(palette.text)
                        .multilineTextAlignment(.center)
                    Text(copy.onboardingSubtitle)
                        .font(TeleportTypography.body)
                        .foregroundColor(palette.textMuted)
                        .multilineTextAlignment(.center)
                }
                .padding(.horizontal, TeleportDimens.spacing16)

                VStack(alignment: .leading, spacing: TeleportDimens.spacing16) {
                    VStack(alignment: .leading, spacing: TeleportDimens.spacing8) {
                        Text(copy.deviceNameField)
                            .font(TeleportTypography.bodyMedium)
                            .foregroundColor(palette.text)
                        TextField(copy.deviceNameField, text: $deviceName)
                            .font(TeleportTypography.body)
                            .padding(TeleportDimens.spacing12)
                            .background(
                                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                                    .fill(palette.surfaceRaised)
                            )
                            .overlay(
                                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusControl, style: .continuous)
                                    .stroke(palette.border, lineWidth: TeleportDimens.hairline)
                            )
                        Text(copy.deviceNameNote)
                            .font(TeleportTypography.labelSmall)
                            .foregroundColor(palette.textMuted)
                    }

                    VStack(alignment: .leading, spacing: TeleportDimens.spacing8) {
                        Text(copy.languageField)
                            .font(TeleportTypography.bodyMedium)
                            .foregroundColor(palette.text)
                        Picker(copy.languageField, selection: $language) {
                            Text(copy.followSystem).tag(AppLanguage.system)
                            Text("Tiếng Việt").tag(AppLanguage.vi)
                            Text("English").tag(AppLanguage.en)
                        }
                        .pickerStyle(.segmented)
                    }
                }
                .padding(TeleportDimens.spacing16)
                .background(
                    RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                        .fill(palette.surfaceRaised)
                        .overlay(
                            RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                                .stroke(palette.border, lineWidth: TeleportDimens.hairline)
                        )
                )

                Text(copy.onboardingNotifyNote)
                    .font(TeleportTypography.caption)
                    .foregroundColor(palette.textMuted)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, TeleportDimens.spacing16)

                PrimaryActionButton(
                    copy.onboardingStartButton,
                    icon: .checkmark,
                    palette: palette,
                    isDisabled: deviceName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                ) {
                    viewModel.completeOnboarding(deviceName: deviceName, language: language)
                }
            }
            .padding(TeleportDimens.spacing24)
            .frame(maxWidth: 520)
            .frame(maxWidth: .infinity)
        }
        .background(palette.surface.ignoresSafeArea())
        .onAppear {
            deviceName = viewModel.settings.deviceName
            language = viewModel.settings.language
        }
    }
}
