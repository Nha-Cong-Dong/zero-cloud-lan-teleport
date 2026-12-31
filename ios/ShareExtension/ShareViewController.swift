import Foundation
import UIKit
import UniformTypeIdentifiers

/// iOS Share Extension cho ZCL Teleport (GPL-3.0-or-later).
/// Sao chép trực tiếp tệp/ảnh/văn bản vào kho chia sẻ (App Group hoặc thư mục tạm dự phòng
/// cho bản sideload unsigned .ipa) và chuyển sang ứng dụng chính qua `zclteleport://share-import`.
final class ShareViewController: UIViewController {
    private static let appGroupId = "group.io.github.tungkernel.teleport.ios"
    private var started = false

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        guard !started else { return }
        started = true
        Task {
            await handleSharedItems()
        }
    }

    private func sharedStagingDirectory() -> URL {
        let base = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: Self.appGroupId)
            ?? FileManager.default.temporaryDirectory
        let dir = base.appendingPathComponent("PendingShare", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    private func handleSharedItems() async {
        guard let items = extensionContext?.inputItems as? [NSExtensionItem] else {
            finishExtension()
            return
        }

        let stagingDir = sharedStagingDirectory()
        var stagedPaths: [String] = []

        for item in items {
            for provider in item.attachments ?? [] {
                if let url = await copyAttachment(provider: provider, to: stagingDir) {
                    stagedPaths.append(url.path)
                }
            }
        }

        if !stagedPaths.isEmpty {
            let manifestURL = stagingDir.appendingPathComponent("pending_share.json")
            if let data = try? JSONSerialization.data(withJSONObject: ["files": stagedPaths], options: []) {
                try? data.write(to: manifestURL, options: .atomic)
            }
            openHostApp(manifestPath: manifestURL.path)
        }
        finishExtension()
    }

    private func copyAttachment(provider: NSItemProvider, to stagingDir: URL) async -> URL? {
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
        return nil
    }

    private func copyFileRepresentation(provider: NSItemProvider, typeId: String, to stagingDir: URL) async -> URL? {
        await withCheckedContinuation { continuation in
            provider.loadFileRepresentation(forTypeIdentifier: typeId) { url, _ in
                guard let src = url else {
                    continuation.resume(returning: nil)
                    return
                }
                let safeName = src.lastPathComponent.isEmpty ? UUID().uuidString : src.lastPathComponent
                let dest = stagingDir.appendingPathComponent("\(UUID().uuidString.prefix(8))_\(safeName)")
                do {
                    try FileManager.default.copyItem(at: src, to: dest)
                    continuation.resume(returning: dest)
                } catch {
                    continuation.resume(returning: nil)
                }
            }
        }
    }

    private func saveTextItem(provider: NSItemProvider, typeId: String, prefix: String, to stagingDir: URL) async -> URL? {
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
                let dest = stagingDir.appendingPathComponent("\(prefix)_\(UUID().uuidString.prefix(8)).txt")
                do {
                    try content.write(to: dest, atomically: true, encoding: .utf8)
                    continuation.resume(returning: dest)
                } catch {
                    continuation.resume(returning: nil)
                }
            }
        }
    }

    @MainActor
    private func openHostApp(manifestPath: String) {
        var components = URLComponents()
        components.scheme = "zclteleport"
        components.host = "share-import"
        components.queryItems = [URLQueryItem(name: "manifest", value: manifestPath)]
        guard let url = components.url else { return }

        // Tương thích APPLICATION_EXTENSION_API_ONLY = YES
        let selector = NSSelectorFromString("openURL:")
        var responder: UIResponder? = self
        while let current = responder {
            if current.responds(to: selector) {
                _ = current.perform(selector, with: url)
                return
            }
            responder = current.next
        }
        extensionContext?.open(url, completionHandler: nil)
    }

    @MainActor
    private func finishExtension() {
        extensionContext?.completeRequest(returningItems: nil, completionHandler: nil)
    }
}
