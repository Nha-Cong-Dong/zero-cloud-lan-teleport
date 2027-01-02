import AVFoundation
import AVKit
import SwiftUI
import UIKit

/// Hỗ trợ nhận diện tệp ảnh/video và sinh ảnh thu nhỏ có cache trong bộ nhớ.
public enum MediaFileHelper {
    public static let imageExtensions: Set<String> = ["jpg", "jpeg", "png", "heic", "heif", "gif", "webp"]
    public static let videoExtensions: Set<String> = ["mp4", "mov", "m4v", "mkv", "webm"]

    public static func isImage(_ path: String) -> Bool {
        imageExtensions.contains((path as NSString).pathExtension.lowercased())
    }

    public static func isVideo(_ path: String) -> Bool {
        videoExtensions.contains((path as NSString).pathExtension.lowercased())
    }

    public static func isMedia(_ path: String) -> Bool {
        isImage(path) || isVideo(path)
    }

    public static func generateThumbnail(for url: URL, maxDimension: CGFloat = 320) -> UIImage? {
        if isVideo(url.path) {
            let asset = AVURLAsset(url: url)
            let gen = AVAssetImageGenerator(asset: asset)
            gen.appliesPreferredTrackTransform = true
            gen.maximumSize = CGSize(width: maxDimension, height: maxDimension)
            let time = CMTime(seconds: 0.2, preferredTimescale: 600)
            if let cg = try? gen.copyCGImage(at: time, actualTime: nil) {
                return UIImage(cgImage: cg)
            }
            return nil
        }
        guard let image = UIImage(contentsOfFile: url.path) else { return nil }
        let ratio = min(maxDimension / max(image.size.width, 1), maxDimension / max(image.size.height, 1), 1)
        let target = CGSize(width: image.size.width * ratio, height: image.size.height * ratio)
        let renderer = UIGraphicsImageRenderer(size: target)
        return renderer.image { _ in
            image.draw(in: CGRect(origin: .zero, size: target))
        }
    }
}

/// Ô ảnh/video thu nhỏ có huy hiệu phát video (khớp `VideoPlayBadge` của Desktop/Android).
public struct MediaThumbnailView: View {
    public let url: URL
    public let palette: TeleportPalette
    @State private var thumbnail: UIImage?

    public init(url: URL, palette: TeleportPalette) {
        self.url = url
        self.palette = palette
    }

    public var body: some View {
        ZStack {
            Rectangle()
                .fill(palette.selected)
            if let thumbnail {
                Image(uiImage: thumbnail)
                    .resizable()
                    .scaledToFill()
            } else {
                TeleportIconView(MediaFileHelper.isVideo(url.path) ? .video : .image, size: 22)
                    .foregroundColor(palette.textMuted)
            }
            if MediaFileHelper.isVideo(url.path) {
                Circle()
                    .fill(Color.black.opacity(0.65))
                    .frame(width: 34, height: 34)
                    .overlay(
                        Circle().stroke(Color.white.opacity(0.85), lineWidth: 1.5)
                    )
                    .overlay(
                        TeleportIconView(.play, size: 16)
                            .foregroundColor(.white)
                    )
            }
        }
        .clipped()
        .task(id: url) {
            let targetURL = url
            let img = await Task.detached(priority: .utility) {
                MediaFileHelper.generateThumbnail(for: targetURL)
            }.value
            await MainActor.run {
                thumbnail = img
            }
        }
    }
}

/// Trang phát video giữ `AVPlayer` trong `@State` để không tạo lại mỗi lần `body` dựng lại và tự dọn khi đóng.
private struct VideoPlayerPageView: View {
    let url: URL
    let isActive: Bool

    @State private var player: AVPlayer?

    var body: some View {
        Group {
            if let player {
                VideoPlayer(player: player)
            } else {
                Color.black
            }
        }
        .onAppear {
            if player == nil {
                player = AVPlayer(url: url)
            }
        }
        .onChange(of: isActive) { active in
            if active {
                if player == nil {
                    player = AVPlayer(url: url)
                }
            } else {
                player?.pause()
            }
        }
        .onDisappear {
            player?.pause()
            player?.replaceCurrentItem(with: nil)
            player = nil
        }
    }
}

/// Trình xem ảnh/video toàn màn hình vuốt ngang toàn cuộc trò chuyện, phóng to hai ngón, chia sẻ & lưu Ảnh.
public struct MediaViewerView: View {
    public let urls: [URL]
    @State public var currentIndex: Int

    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @State private var showShareSheet = false
    @State private var zoomScale: CGFloat = 1.0

    public init(urls: [URL], initialIndex: Int) {
        self.urls = urls
        self._currentIndex = State(initialValue: min(max(0, initialIndex), max(0, urls.count - 1)))
    }

    public var body: some View {
        let copy = viewModel.copy
        NavigationStack {
            ZStack {
                Color.black.ignoresSafeArea()
                TabView(selection: $currentIndex) {
                    ForEach(Array(urls.enumerated()), id: \.offset) { idx, url in
                        Group {
                            if MediaFileHelper.isVideo(url.path) {
                                VideoPlayerPageView(url: url, isActive: currentIndex == idx)
                            } else if let img = UIImage(contentsOfFile: url.path) {
                                Image(uiImage: img)
                                    .resizable()
                                    .scaledToFit()
                                    .scaleEffect(zoomScale)
                                    .gesture(
                                        MagnificationGesture()
                                            .onChanged { value in
                                                zoomScale = min(max(value, 1.0), 4.0)
                                            }
                                            .onEnded { _ in
                                                if zoomScale < 1.1 { zoomScale = 1.0 }
                                            }
                                    )
                                    .onTapGesture(count: 2) {
                                        withAnimation { zoomScale = zoomScale > 1.0 ? 1.0 : 2.2 }
                                    }
                            }
                        }
                        .tag(idx)
                    }
                }
                .tabViewStyle(.page(indexDisplayMode: .automatic))
            }
            .navigationTitle(urls.indices.contains(currentIndex) ? urls[currentIndex].lastPathComponent : "")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarBackground(.visible, for: .navigationBar)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(copy.close) { dismiss() }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    HStack(spacing: TeleportDimens.spacing12) {
                        Button {
                            if urls.indices.contains(currentIndex) {
                                viewModel.saveMediaFilesToPhotosIfApplicable([urls[currentIndex].path])
                                viewModel.statusBanner = copy.savedToPhotosNotice
                            }
                        } label: {
                            TeleportIconView(.arrowDownload, size: 20)
                        }
                        .accessibilityLabel(copy.save)

                        Button {
                            showShareSheet = true
                        } label: {
                            TeleportIconView(.shareAndroid, size: 20)
                        }
                        .accessibilityLabel(copy.share)
                    }
                }
            }
            .sheet(isPresented: $showShareSheet) {
                if urls.indices.contains(currentIndex) {
                    ActivityShareSheet(items: [urls[currentIndex]])
                }
            }
        }
    }
}
