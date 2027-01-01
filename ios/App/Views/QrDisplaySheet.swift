import CoreImage
import CoreImage.CIFilterBuiltins
import SwiftUI
import UIKit

/// Sinh ảnh mã QR sắc nét không bị mờ (nearest-neighbor) bằng `CoreImage` có sẵn của iOS.
public enum QrCodeRenderer {
    public static func render(_ text: String, scale: CGFloat = 10) -> UIImage? {
        let context = CIContext()
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(text.utf8)
        filter.correctionLevel = "M"
        guard let outputImage = filter.outputImage else { return nil }
        let transformed = outputImage.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        guard let cgImage = context.createCGImage(transformed, from: transformed.extent) else { return nil }
        return UIImage(cgImage: cgImage)
    }
}

/// Sheet hiển thị mã QR ghép đôi của chính máy iOS (`teleport://<ip>:<port>`).
public struct QrDisplaySheet: View {
    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme

    @State private var selectedIndex: Int = 0

    public init() {}

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = viewModel.copy
        let addrs = viewModel.localAddresses
        let activeIP = addrs.indices.contains(selectedIndex) ? addrs[selectedIndex] : addrs.first
        let uri: String? = if let ip = activeIP, viewModel.boundPort > 0 {
            "teleport://\(ip):\(viewModel.boundPort)"
        } else {
            nil
        }

        NavigationStack {
            ScrollView {
                VStack(spacing: TeleportDimens.spacing16) {
                    if let uri, let qrImage = QrCodeRenderer.render(uri) {
                        Image(uiImage: qrImage)
                            .interpolation(.none)
                            .resizable()
                            .scaledToFit()
                            .frame(width: 240, height: 240)
                            .padding(TeleportDimens.spacing16)
                            .background(
                                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                                    .fill(Color.white)
                            )
                            .overlay(
                                RoundedRectangle(cornerRadius: TeleportDimens.mobileRadiusCard, style: .continuous)
                                    .stroke(palette.border, lineWidth: TeleportDimens.hairline)
                            )
                            .accessibilityLabel(copy.myQrTitle)

                        Text(uri)
                            .font(TeleportTypography.monoCaption)
                            .foregroundColor(palette.text)
                            .padding(.horizontal, TeleportDimens.spacing12)
                            .padding(.vertical, TeleportDimens.spacing8)
                            .background(
                                RoundedRectangle(cornerRadius: TeleportDimens.radiusControl, style: .continuous)
                                    .fill(palette.surfaceRaised)
                            )

                        if addrs.count > 1 {
                            Picker(copy.localAddressesSection, selection: $selectedIndex) {
                                ForEach(Array(addrs.enumerated()), id: \.offset) { idx, ip in
                                    Text(ip).tag(idx)
                                }
                            }
                            .pickerStyle(.segmented)
                        }

                        SecondaryActionButton(copy.copyText, icon: .copy, palette: palette) {
                            UIPasteboard.general.string = uri
                            viewModel.statusBanner = copy.copied
                        }
                    } else {
                        Text(copy.noLocalAddress)
                            .font(TeleportTypography.body)
                            .foregroundColor(palette.textMuted)
                            .padding(.vertical, TeleportDimens.spacing32)
                    }

                    Text(copy.myQrHint)
                        .font(TeleportTypography.caption)
                        .foregroundColor(palette.textMuted)
                        .multilineTextAlignment(.center)
                }
                .padding(TeleportDimens.spacing24)
            }
            .background(palette.surface.ignoresSafeArea())
            .navigationTitle(copy.myQrTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(copy.done) { dismiss() }
                }
            }
        }
        .onAppear {
            if !viewModel.waitingForPairing {
                viewModel.toggleWaitingForPairing(true)
            }
        }
    }
}
