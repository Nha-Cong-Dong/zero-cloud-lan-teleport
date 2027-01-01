import SwiftUI

/// Thanh tiến độ chuẩn cao `4pt` dùng token `track` và `accentStrong` (≥ 3:1).
public struct ProgressTrackBar: View {
    public let progress: Double
    public let palette: TeleportPalette
    public var tint: Color?

    public init(progress: Double, palette: TeleportPalette, tint: Color? = nil) {
        self.progress = min(1.0, max(0.0, progress))
        self.palette = palette
        self.tint = tint
    }

    public var body: some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule()
                    .fill(palette.track)
                Capsule()
                    .fill(tint ?? palette.accentStrong)
                    .frame(width: geo.size.width * progress)
            }
        }
        .frame(height: TeleportDimens.progressHeight)
        .accessibilityValue("\(Int((progress * 100).rounded()))%")
    }
}
