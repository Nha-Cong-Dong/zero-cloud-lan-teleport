import SwiftUI
import TeleportApp
import TeleportCore
import UIKit

/// Trình xem và kiểm chứng biên lai truyền tệp đồng bộ với `ReceiptViewerSheet.kt` (Android) & `receipt_dialog.py` (Desktop).
public struct ReceiptViewerSheet: View {
    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme

    public init() {}

    private var receipts: [TransferReceipt] {
        var list: [TransferReceipt] = []
        for dev in viewModel.trustedDevices {
            let items = viewModel.chatItemsByDevice[dev.deviceId] ?? []
            for item in items where item.status == .completed && !item.fileNames.isEmpty {
                let tid = item.transferId ?? item.id
                let digest = TransferReceipt.computeDigestHex(
                    transferId: tid,
                    peerDeviceId: dev.deviceId,
                    fileNames: item.fileNames,
                    totalBytes: item.totalBytes
                )
                list.append(
                    TransferReceipt(
                        transferId: tid,
                        peerDeviceId: dev.deviceId,
                        peerName: dev.displayName,
                        isOutgoing: item.isOutgoing,
                        fileNames: item.fileNames,
                        totalBytes: item.totalBytes,
                        completedAt: item.timestamp,
                        contentDigestHex: digest
                    )
                )
            }
        }
        return list.sorted { $0.completedAt > $1.completedAt }
    }

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = viewModel.copy
        let allReceipts = receipts

        NavigationStack {
            Group {
                if allReceipts.isEmpty {
                    VStack(spacing: TeleportDimens.spacing12) {
                        TeleportIconView(.shieldCheckmark, size: 32)
                            .foregroundColor(palette.textMuted)
                        Text(copy.noReceiptsYet)
                            .font(TeleportTypography.body)
                            .foregroundColor(palette.textMuted)
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(palette.surface.ignoresSafeArea())
                } else {
                    List(allReceipts) { receipt in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(receipt.peerName)
                                    .font(TeleportTypography.bodySemibold)
                                    .foregroundColor(palette.text)
                                Spacer()
                                HStack(spacing: 4) {
                                    TeleportIconView(
                                        receipt.isCanonicalDigestValid ? .checkmarkCircle : .errorCircle,
                                        size: 14
                                    )
                                    Text(receipt.isCanonicalDigestValid ? copy.receiptVerified : copy.receiptInvalid)
                                        .font(TeleportTypography.labelSmall)
                                }
                                .foregroundColor(receipt.isCanonicalDigestValid ? palette.success : palette.danger)
                            }

                            Text(copy.fileCountLabel(receipt.fileNames.count, singleName: receipt.fileNames.first))
                                .font(TeleportTypography.caption)
                                .foregroundColor(palette.text)
                                .lineLimit(1)

                            Text("\(ByteFormatter.format(receipt.totalBytes)) · SHA-256: \(String(receipt.contentDigestHex.prefix(16)))…")
                                .font(TeleportTypography.monoCaption)
                                .foregroundColor(palette.textMuted)
                        }
                        .padding(.vertical, 4)
                        .contextMenu {
                            Button {
                                UIPasteboard.general.string = receipt.contentDigestHex
                                viewModel.statusBanner = copy.copied
                            } label: {
                                Text(copy.copyText)
                            }
                        }
                    }
                }
            }
            .navigationTitle(copy.receiptsTitle)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(copy.done) { dismiss() }
                }
            }
        }
    }
}
