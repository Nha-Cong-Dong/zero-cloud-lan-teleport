import QuickLook
import SwiftUI
import UIKit

/// Mở tệp tài liệu đã nhận bằng QuickLook hệ thống iOS (`QLPreviewController`).
public struct QuickLookPreview: UIViewControllerRepresentable {
    public let urls: [URL]
    public var initialIndex: Int = 0

    public init(urls: [URL], initialIndex: Int = 0) {
        self.urls = urls
        self.initialIndex = initialIndex
    }

    public func makeCoordinator() -> Coordinator {
        Coordinator(urls: urls)
    }

    public func makeUIViewController(context: Context) -> UINavigationController {
        let controller = QLPreviewController()
        controller.dataSource = context.coordinator
        controller.currentPreviewItemIndex = min(max(0, initialIndex), max(0, urls.count - 1))
        return UINavigationController(rootViewController: controller)
    }

    public func updateUIViewController(_ uiViewController: UINavigationController, context: Context) {
        context.coordinator.urls = urls
    }

    public final class Coordinator: NSObject, QLPreviewControllerDataSource {
        public var urls: [URL]

        public init(urls: [URL]) {
            self.urls = urls
        }

        public func numberOfPreviewItems(in controller: QLPreviewController) -> Int {
            urls.count
        }

        public func previewController(_ controller: QLPreviewController, previewItemAt index: Int) -> QLPreviewItem {
            urls[index] as NSURL
        }
    }
}

/// Share Sheet hệ thống cho tệp đã nhận.
public struct ActivityShareSheet: UIViewControllerRepresentable {
    public let items: [Any]

    public init(items: [Any]) {
        self.items = items
    }

    public func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }

    public func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}
