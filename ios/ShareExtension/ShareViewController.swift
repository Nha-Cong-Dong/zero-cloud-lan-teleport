import Foundation
import ObjectiveC.runtime
import UIKit
import UniformTypeIdentifiers

/// iOS Share Extension cho ZCL Teleport (GPL-3.0-or-later).
/// Sao chép tệp/ảnh/video/tài liệu (`UTType.data`)/văn bản vào kho App Group dùng chung (`PendingShare`),
/// ghi manifest chỉ chứa tên tệp thuần và mở ứng dụng chính tương thích iOS 16–18+.
final class ShareViewController: UIViewController {
    private static let appGroupId = "group.io.github.tungkernel.teleport.ios"
    private var started = false
    private var finished = false

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        guard !started else { return }
        started = true
        Task {
            await handleSharedItems()
        }
    }

    private func sharedStagingDirectory() -> URL? {
        guard let base = FileManager.default.containerURL(
            forSecurityApplicationGroupIdentifier: Self.appGroupId
        ) else {
            return nil
        }
        let dir = base.appendingPathComponent("PendingShare", isDirectory: true)
        do {
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            return dir
        } catch {
            return nil
        }
    }

    private func handleSharedItems() async {
        guard let items = extensionContext?.inputItems as? [NSExtensionItem] else {
            finishExtension()
            return
        }

        // Không fallback lặng lẽ về `temporaryDirectory` vì app chính không thể đọc sandbox riêng của extension.
        guard let stagingDir = sharedStagingDirectory() else {
            await presentErrorAndCancel(
                title: "Không thể chia sẻ sang ZCL Teleport",
                message: "Không truy cập được vùng chia sẻ dùng chung (App Group) của ứng dụng. Vui lòng kiểm tra cấu hình cài đặt."
            )
            return
        }

        var stagedFileNames: [String] = []
        for item in items {
            for provider in item.attachments ?? [] {
                if let fileName = await copyAttachment(provider: provider, to: stagingDir) {
                    stagedFileNames.append(fileName)
                }
            }
        }

        guard !stagedFileNames.isEmpty else {
            await presentErrorAndCancel(
                title: "Không có tệp hợp lệ",
                message: "Định dạng nội dung này chưa được hỗ trợ để chia sẻ qua ZCL Teleport."
            )
            return
        }

        let manifestName = "share_\(UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(12).lowercased()).json"
        let manifestURL = stagingDir.appendingPathComponent(manifestName)
        do {
            let data = try JSONSerialization.data(withJSONObject: ["files": stagedFileNames], options: [])
            try data.write(to: manifestURL, options: .atomic)
        } catch {
            await presentErrorAndCancel(
                title: "Không lưu được danh sách chia sẻ",
                message: "Không thể ghi tệp tạm để chuyển sang ứng dụng chính."
            )
            return
        }

        openHostAppAndFinish(manifestName: manifestName)
    }

    private func copyAttachment(provider: NSItemProvider, to stagingDir: URL) async -> String? {
        if provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) {
            return await copyFileRepresentation(provider: provider, typeId: UTType.fileURL.identifier, to: stagingDir)
        }
        if provider.hasItemConformingToTypeIdentifier(UTType.image.identifier) {
            return await copyFileRepresentation(provider: provider, typeId: UTType.image.identifier, to: stagingDir)
        }
        if provider.hasItemConformingToTypeIdentifier(UTType.movie.identifier) {
            return await copyFileRepresentation(provider: provider, typeId: UTType.movie.identifier, to: stagingDir)
        }
        if provider.hasItemConformingToTypeIdentifier(UTType.url.identifier) {
            return await saveTextItem(provider: provider, typeId: UTType.url.identifier, prefix: "link", to: stagingDir)
        }
        if provider.hasItemConformingToTypeIdentifier(UTType.plainText.identifier) {
            return await saveTextItem(provider: provider, typeId: UTType.plainText.identifier, prefix: "text", to: stagingDir)
        }
        // Hỗ trợ tài liệu tổng quát: PDF, ZIP, Office, âm thanh và mọi tệp nhị phân chuẩn `UTType.data`.
        if provider.hasItemConformingToTypeIdentifier(UTType.data.identifier) {
            return await copyFileRepresentation(provider: provider, typeId: UTType.data.identifier, to: stagingDir)
        }
        return nil
    }

    private func copyFileRepresentation(provider: NSItemProvider, typeId: String, to stagingDir: URL) async -> String? {
        await withCheckedContinuation { continuation in
            provider.loadFileRepresentation(forTypeIdentifier: typeId) { url, _ in
                guard let src = url else {
                    continuation.resume(returning: nil)
                    return
                }
                let rawName = src.lastPathComponent.isEmpty ? "file.bin" : src.lastPathComponent
                let cleanName = Self.sanitizeBaseName(rawName)
                let stagedName = "\(UUID().uuidString.prefix(8))_\(cleanName)"
                let dest = stagingDir.appendingPathComponent(stagedName)
                do {
                    try FileManager.default.copyItem(at: src, to: dest)
                    continuation.resume(returning: stagedName)
                } catch {
                    continuation.resume(returning: nil)
                }
            }
        }
    }

    private func saveTextItem(provider: NSItemProvider, typeId: String, prefix: String, to stagingDir: URL) async -> String? {
        await withCheckedContinuation { continuation in
            provider.loadItem(forTypeIdentifier: typeId, options: nil) { item, _ in
                let text: String?
                if let url = item as? URL {
                    text = url.absoluteString
                } else if let str = item as? String {
                    text = str
                } else {
                    text = nil
                }
                guard let content = text, !content.isEmpty else {
                    continuation.resume(returning: nil)
                    return
                }
                let stagedName = "\(prefix)_\(UUID().uuidString.prefix(8)).txt"
                let dest = stagingDir.appendingPathComponent(stagedName)
                do {
                    try content.write(to: dest, atomically: true, encoding: .utf8)
                    continuation.resume(returning: stagedName)
                } catch {
                    continuation.resume(returning: nil)
                }
            }
        }
    }

    private static func sanitizeBaseName(_ raw: String) -> String {
        let base = URL(fileURLWithPath: raw).lastPathComponent
        let replaced = base
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "\\", with: "_")
            .replacingOccurrences(of: "..", with: "_")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return replaced.isEmpty ? "file.bin" : replaced
    }

    /// Mở ứng dụng chính bằng `open(_:options:completionHandler:)` tương thích iOS 18 và `APPLICATION_EXTENSION_API_ONLY = YES`,
    /// chỉ gọi `completeRequest` bên trong completion handler để không cắt ngang yêu cầu mở app.
    @MainActor
    private func openHostAppAndFinish(manifestName: String) {
        var components = URLComponents()
        components.scheme = "zclteleport"
        components.host = "share-import"
        components.queryItems = [URLQueryItem(name: "manifest", value: manifestName)]
        guard let url = components.url else {
            finishExtension()
            return
        }

        // Phòng trường hợp hiếm completion handler không được gọi -> tự hoàn tất sau 2,5 giây.
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) { [weak self] in
            self?.finishExtension()
        }

        typealias OpenURLWithOptionsIMP = @convention(c) (
            AnyObject,
            Selector,
            NSURL,
            NSDictionary,
            (@convention(block) (Bool) -> Void)?
        ) -> Void

        let openWithOptionsSelector = NSSelectorFromString("openURL:options:completionHandler:")
        var responder: UIResponder? = self
        while let current = responder {
            if current.responds(to: openWithOptionsSelector),
               let imp = class_getMethodImplementation(type(of: current), openWithOptionsSelector) {
                let openFunc = unsafeBitCast(imp, to: OpenURLWithOptionsIMP.self)
                openFunc(current, openWithOptionsSelector, url as NSURL, NSDictionary()) { [weak self] _ in
                    DispatchQueue.main.async {
                        self?.finishExtension()
                    }
                }
                return
            }
            responder = current.next
        }

        if let context = extensionContext {
            context.open(url) { [weak self] _ in
                DispatchQueue.main.async {
                    self?.finishExtension()
                }
            }
        } else {
            finishExtension()
        }
    }

    @MainActor
    private func presentErrorAndCancel(title: String, message: String) async {
        await withCheckedContinuation { (cont: CheckedContinuation<Void, Never>) in
            let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: "Đóng", style: .default) { _ in
                cont.resume()
            })
            present(alert, animated: true)
        }
        guard !finished else { return }
        finished = true
        let err = NSError(
            domain: "io.github.tungkernel.teleport.ios.ShareExtension",
            code: 1,
            userInfo: [NSLocalizedDescriptionKey: message]
        )
        extensionContext?.cancelRequest(withError: err)
    }

    @MainActor
    private func finishExtension() {
        guard !finished else { return }
        finished = true
        extensionContext?.completeRequest(returningItems: nil, completionHandler: nil)
    }
}
