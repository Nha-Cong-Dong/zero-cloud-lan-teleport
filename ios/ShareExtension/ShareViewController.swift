import Foundation
import UIKit
import UniformTypeIdentifiers

/// Share Extension nhận tệp, ảnh, video hoặc văn bản từ Share Sheet của iOS
/// rồi chuyển về ứng dụng chính qua App Group (hoặc pasteboard dự phòng khi build unsigned).
final class ShareViewController: UIViewController {
    private static let appGroupId = "group.io.github.tungkernel.teleport"
    private static let inboxFolderName = "ShareInbox"

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        Task { [weak self] in
            await self?.processIncomingItems()
        }
    }

    @MainActor
    private func processIncomingItems() async {
        let items = (extensionContext?.inputItems as? [NSExtensionItem]) ?? []
        let providers = items.flatMap { $0.attachments ?? [] }

        let inboxDir = prepareInboxDirectory()
        var stagedCount = 0
        var sharedTextParts: [String] = []

        for provider in providers {
            if provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier),
               let url = await loadFileURL(from: provider, typeId: UTType.fileURL.identifier) {
                if stageFile(url, into: inboxDir) {
                    stagedCount += 1
                }
            } else if provider.hasItemConformingToTypeIdentifier(UTType.item.identifier),
                      let url = await loadFileURL(from: provider, typeId: UTType.item.identifier) {
                if stageFile(url, into: inboxDir) {
                    stagedCount += 1
                }
            } else if provider.hasItemConformingToTypeIdentifier(UTType.url.identifier),
                      let url = await loadURL(from: provider) {
                sharedTextParts.append(url.absoluteString)
            } else if provider.hasItemConformingToTypeIdentifier(UTType.plainText.identifier),
                      let text = await loadText(from: provider) {
                sharedTextParts.append(text)
            }
        }

        if !sharedTextParts.isEmpty {
            let combined = sharedTextParts.joined(separator: "\n")
            if let inboxDir {
                let textFile = inboxDir.appendingPathComponent("shared-text.txt")
                try? combined.write(to: textFile, atomically: true, encoding: .utf8)
            } else {
                UIPasteboard.general.string = combined
            }
        }

        var components = URLComponents()
        components.scheme = "zclteleport"
        components.host = "share"
        components.queryItems = [
            URLQueryItem(name: "files", value: String(stagedCount)),
            URLQueryItem(name: "text", value: sharedTextParts.isEmpty ? "0" : "1"),
        ]
        if let targetURL = components.url {
            openHostApp(url: targetURL)
        }
        extensionContext?.completeRequest(returningItems: nil, completionHandler: nil)
    }

    private func prepareInboxDirectory() -> URL? {
        guard let container = FileManager.default.containerURL(
            forSecurityApplicationGroupIdentifier: Self.appGroupId
        ) else {
            return nil
        }
        let inbox = container.appendingPathComponent(Self.inboxFolderName, isDirectory: true)
        try? FileManager.default.createDirectory(at: inbox, withIntermediateDirectories: true)
        return inbox
    }

    private func stageFile(_ sourceURL: URL, into inboxDir: URL?) -> Bool {
        guard let inboxDir else { return false }
        let fm = FileManager.default
        let baseName = sourceURL.lastPathComponent.isEmpty ? UUID().uuidString : sourceURL.lastPathComponent
        var destURL = inboxDir.appendingPathComponent(baseName)
        if fm.fileExists(atPath: destURL.path) {
            destURL = inboxDir.appendingPathComponent("\(UUID().uuidString)-\(baseName)")
        }
        do {
            try fm.copyItem(at: sourceURL, to: destURL)
            return true
        } catch {
            return false
        }
    }

    private func loadFileURL(from provider: NSItemProvider, typeId: String) async -> URL? {
        await withCheckedContinuation { continuation in
            provider.loadFileRepresentation(forTypeIdentifier: typeId) { url, _ in
                guard let url else {
                    continuation.resume(returning: nil)
                    return
                }
                // Bản sao tạm vì URL từ loadFileRepresentation bị xóa ngay sau khi closure trả về.
                let tempCopy = FileManager.default.temporaryDirectory
                    .appendingPathComponent(UUID().uuidString)
                    .appendingPathComponent(url.lastPathComponent)
                try? FileManager.default.createDirectory(
                    at: tempCopy.deletingLastPathComponent(),
                    withIntermediateDirectories: true
                )
                if (try? FileManager.default.copyItem(at: url, to: tempCopy)) != nil {
                    continuation.resume(returning: tempCopy)
                } else {
                    continuation.resume(returning: nil)
                }
            }
        }
    }

    private func loadURL(from provider: NSItemProvider) async -> URL? {
        await withCheckedContinuation { continuation in
            provider.loadItem(forTypeIdentifier: UTType.url.identifier, options: nil) { item, _ in
                continuation.resume(returning: item as? URL)
            }
        }
    }

    private func loadText(from provider: NSItemProvider) async -> String? {
        await withCheckedContinuation { continuation in
            provider.loadItem(forTypeIdentifier: UTType.plainText.identifier, options: nil) { item, _ in
                continuation.resume(returning: item as? String)
            }
        }
    }

    @MainActor
    private func openHostApp(url: URL) {
        var responder: UIResponder? = self
        let selector = sel_registerName("openURL:")
        while let current = responder {
            if current.responds(to: selector) {
                current.perform(selector, with: url)
                return
            }
            responder = current.next
        }
    }
}
