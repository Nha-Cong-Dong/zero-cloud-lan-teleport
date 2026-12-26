import AVFoundation
import SwiftUI
import UIKit

/// Phân tích chuỗi QR thành `(host, port)` cho ZCL Teleport (`teleport://ip:port` hoặc `ip:port`).
public enum TeleportQrParser {
    public static func parseEndpoint(raw: String) -> (host: String, port: UInt16)? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        var body = trimmed
        if body.lowercased().hasPrefix("teleport://") {
            body = String(body.dropFirst("teleport://".count))
            if let slashIdx = body.firstIndex(of: "/") {
                body = String(body[..<slashIdx])
            }
            if let qIdx = body.firstIndex(of: "?") {
                body = String(body[..<qIdx])
            }
        }
        let parts = body.split(separator: ":", maxSplits: 1)
        guard let hostPart = parts.first, !hostPart.isEmpty else { return nil }
        let host = String(hostPart)
        guard isValidIPv4(host) else { return nil }
        let port: UInt16
        if parts.count == 2 {
            guard let parsed = UInt16(parts[1]), parsed > 0 else { return nil }
            port = parsed
        } else {
            port = 47474
        }
        return (host, port)
    }

    private static func isValidIPv4(_ host: String) -> Bool {
        let octets = host.split(separator: ".", omittingEmptySubsequences: false)
        guard octets.count == 4 else { return false }
        return octets.allSatisfy { UInt8($0) != nil }
    }
}

struct QrScannerView: View {
    @EnvironmentObject private var vm: AppViewModel
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dismiss) private var dismiss

    let onScanned: (String, UInt16) -> Void

    @State private var errorMessage: String?

    private var copy: AppCopy { vm.copy }
    private var palette: TeleportPalette {
        TeleportPalette.forScheme(colorScheme, accent: vm.settings.accent)
    }

    var body: some View {
        NavigationStack {
            ZStack {
                QrCameraPreview { code in
                    if let endpoint = TeleportQrParser.parseEndpoint(raw: code) {
                        onScanned(endpoint.host, endpoint.port)
                        dismiss()
                    } else {
                        errorMessage = copy.qrInvalidMessage
                    }
                } onCameraError: {
                    errorMessage = copy.cameraUnavailable
                }
                .ignoresSafeArea()

                VStack {
                    Spacer()
                    RoundedRectangle(cornerRadius: 20)
                        .stroke(palette.accent, lineWidth: 2.5)
                        .frame(width: 240, height: 240)
                    Spacer()
                    VStack(spacing: 6) {
                        Text(errorMessage ?? copy.scanQrHint)
                            .font(.footnote)
                            .foregroundStyle(.white)
                            .multilineTextAlignment(.center)
                    }
                    .padding(.horizontal, 20)
                    .padding(.vertical, 12)
                    .background(Color.black.opacity(0.68), in: RoundedRectangle(cornerRadius: 14))
                    .padding(.bottom, 28)
                    .padding(.horizontal, 20)
                }
            }
            .navigationTitle(copy.scanQrTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(copy.close) { dismiss() }
                }
            }
        }
    }
}

private struct QrCameraPreview: UIViewControllerRepresentable {
    let onCode: (String) -> Void
    let onCameraError: () -> Void

    func makeUIViewController(context: Context) -> QrScannerViewController {
        let vc = QrScannerViewController()
        vc.onCode = onCode
        vc.onCameraError = onCameraError
        return vc
    }

    func updateUIViewController(_ uiViewController: QrScannerViewController, context: Context) {}
}

private final class QrScannerViewController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
    var onCode: ((String) -> Void)?
    var onCameraError: (() -> Void)?

    private let session = AVCaptureSession()
    private var previewLayer: AVCaptureVideoPreviewLayer?
    private var hasDeliveredCode = false

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        configureSession()
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        previewLayer?.frame = view.bounds
    }

    override func viewWillDisappear(_ animated: Bool) {
        super.viewWillDisappear(animated)
        if session.isRunning {
            DispatchQueue.global(qos: .userInitiated).async { [session] in
                session.stopRunning()
            }
        }
    }

    private func configureSession() {
        guard let device = AVCaptureDevice.default(for: .video),
              let input = try? AVCaptureDeviceInput(device: device),
              session.canAddInput(input) else {
            DispatchQueue.main.async { [weak self] in self?.onCameraError?() }
            return
        }
        session.addInput(input)

        let output = AVCaptureMetadataOutput()
        guard session.canAddOutput(output) else {
            DispatchQueue.main.async { [weak self] in self?.onCameraError?() }
            return
        }
        session.addOutput(output)
        output.setMetadataObjectsDelegate(self, queue: DispatchQueue.main)
        output.metadataObjectTypes = [.qr]

        let layer = AVCaptureVideoPreviewLayer(session: session)
        layer.videoGravity = .resizeAspectFill
        layer.frame = view.bounds
        view.layer.addSublayer(layer)
        previewLayer = layer

        DispatchQueue.global(qos: .userInitiated).async { [session] in
            session.startRunning()
        }
    }

    func metadataOutput(
        _ output: AVCaptureMetadataOutput,
        didOutput metadataObjects: [AVMetadataObject],
        from connection: AVCaptureConnection
    ) {
        guard !hasDeliveredCode,
              let first = metadataObjects.first as? AVMetadataMachineReadableCodeObject,
              let value = first.stringValue else {
            return
        }
        hasDeliveredCode = true
        onCode?(value)
    }
}
