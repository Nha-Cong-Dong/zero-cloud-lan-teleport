import SwiftUI
import TeleportApp
import TeleportCore
import TeleportTrust
import UIKit

private enum ReceiptVerificationState: Equatable {
    case verified
    case invalid
    case missingDigest
}

private enum DiskCheckState: Equatable {
    case notApplicable
    case intact
    case modified
}

private struct ReceiptDisplayEntry: Identifiable {
    let id: String
    let receipt: TransferReceipt?
    let peerName: String
    let fileNames: [String]
    let totalBytes: Int64
    let completedAt: TimeInterval
    let expectedHashHex: String?
    let verificationState: ReceiptVerificationState
    let savedFilePaths: [String]
    let fileMerkleRoots: [String: String]
}

/// Trình xem và kiểm chứng biên lai truyền tệp đồng bộ với `ReceiptViewerSheet.kt` (Android) & `receipt_dialog.py` (Desktop).
/// Đối chiếu trực tiếp với `expectedDigestHex`, chữ ký ECDSA P-256 và Merkle root thực tế trên đĩa — không tự so với chính mình.
public struct ReceiptViewerSheet: View {
    @EnvironmentObject private var viewModel: AppViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme

    @State private var diskCheckByTransferId: [String: DiskCheckState] = [:]

    public init() {}

    private var entries: [ReceiptDisplayEntry] {
        let localPubKey = viewModel.node?.identity.publicKeyUncompressed
        var list: [ReceiptDisplayEntry] = []

        for dev in viewModel.trustedDevices {
            let items = viewModel.chatItemsByDevice[dev.deviceId] ?? []
            for item in items where item.status == .completed && !item.fileNames.isEmpty {
                let tid = item.transferId ?? item.id
                guard let storedExpectedHash = item.expectedDigestHex, !storedExpectedHash.isEmpty else {
                    list.append(
                        ReceiptDisplayEntry(
                            id: tid,
                            receipt: nil,
                            peerName: dev.displayName,
                            fileNames: item.fileNames,
                            totalBytes: item.totalBytes,
                            completedAt: item.timestamp,
                            expectedHashHex: nil,
                            verificationState: .missingDigest,
                            savedFilePaths: item.savedFilePaths,
                            fileMerkleRoots: item.fileMerkleRoots
                        )
                    )
                    continue
                }

                let receipt = TransferReceipt(
                    transferId: tid,
                    peerDeviceId: dev.deviceId,
                    peerName: dev.displayName,
                    isOutgoing: item.isOutgoing,
                    fileNames: item.fileNames,
                    totalBytes: item.totalBytes,
                    completedAt: item.timestamp,
                    contentDigestHex: storedExpectedHash,
                    fileMerkleRoots: item.fileMerkleRoots,
                    signatureHex: item.receiptSignatureHex
                )

                var isValid = receipt.isCanonicalDigestValid
                if isValid, let sigHex = item.receiptSignatureHex {
                    if let pubKey = localPubKey,
                       let sigData = TeleportCrypto.hexDecode(sigHex) {
                        let sigPayload = TransferReceipt.localSignaturePayload(
                            transferId: tid,
                            peerDeviceId: dev.deviceId,
                            fileNames: item.fileNames,
                            totalBytes: item.totalBytes,
                            fileMerkleRoots: item.fileMerkleRoots
                        )
                        isValid = PeerCertificateVerifier.verifyP1363Signature(
                            payload: sigPayload,
                            signature: sigData,
                            publicKeyUncompressed: pubKey
                        )
                    } else {
                        isValid = false
                    }
                }

                list.append(
                    ReceiptDisplayEntry(
                        id: tid,
                        receipt: receipt,
                        peerName: dev.displayName,
                        fileNames: item.fileNames,
                        totalBytes: item.totalBytes,
                        completedAt: item.timestamp,
                        expectedHashHex: storedExpectedHash,
                        verificationState: isValid ? .verified : .invalid,
                        savedFilePaths: item.savedFilePaths,
                        fileMerkleRoots: item.fileMerkleRoots
                    )
                )
            }
        }
        return list.sorted { $0.completedAt > $1.completedAt }
    }

    public var body: some View {
        let palette = TeleportPalette.forScheme(colorScheme, accent: viewModel.settings.accent)
        let copy = viewModel.copy
        let allEntries = entries

        NavigationStack {
            Group {
                if allEntries.isEmpty {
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
                    List(allEntries) { entry in
                        let diskState = diskCheckByTransferId[entry.id] ?? .notApplicable
                        let isFullyValid = entry.verificationState == .verified && diskState != .modified

                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(entry.peerName)
                                    .font(TeleportTypography.bodySemibold)
                                    .foregroundColor(palette.text)
                                Spacer()
                                statusPill(
                                    state: entry.verificationState,
                                    diskState: diskState,
                                    isFullyValid: isFullyValid,
                                    palette: palette,
                                    copy: copy
                                )
                            }

                            Text(copy.fileCountLabel(entry.fileNames.count, singleName: entry.fileNames.first))
                                .font(TeleportTypography.caption)
                                .foregroundColor(palette.text)
                                .lineLimit(1)

                            if let expectedHash = entry.expectedHashHex {
                                Text("\(ByteFormatter.format(entry.totalBytes)) · SHA-256: \(String(expectedHash.prefix(16)))…")
                                    .font(TeleportTypography.monoCaption)
                                    .foregroundColor(palette.textMuted)
                            } else {
                                Text(ByteFormatter.format(entry.totalBytes))
                                    .font(TeleportTypography.monoCaption)
                                    .foregroundColor(palette.textMuted)
                            }

                            if diskState == .intact {
                                Text(copy.receiptDiskMatched)
                                    .font(TeleportTypography.labelSmall)
                                    .foregroundColor(palette.success)
                            } else if diskState == .modified {
                                Text(copy.receiptDiskModified)
                                    .font(TeleportTypography.labelSmall)
                                    .foregroundColor(palette.danger)
                            }
                        }
                        .padding(.vertical, 4)
                        .contextMenu {
                            if let expectedHash = entry.expectedHashHex {
                                Button {
                                    UIPasteboard.general.string = expectedHash
                                    viewModel.statusBanner = copy.copied
                                } label: {
                                    Text(copy.copyText)
                                }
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
            .task {
                await verifySavedFilesOnDisk(entries: allEntries)
            }
        }
    }

    @ViewBuilder
    private func statusPill(
        state: ReceiptVerificationState,
        diskState: DiskCheckState,
        isFullyValid: Bool,
        palette: TeleportPalette,
        copy: AppCopy
    ) -> some View {
        switch state {
        case .verified:
            HStack(spacing: 4) {
                TeleportIconView(isFullyValid ? .checkmarkCircle : .errorCircle, size: 14)
                Text(isFullyValid ? copy.receiptVerified : copy.receiptInvalid)
                    .font(TeleportTypography.labelSmall)
            }
            .foregroundColor(isFullyValid ? palette.success : palette.danger)

        case .invalid:
            HStack(spacing: 4) {
                TeleportIconView(.errorCircle, size: 14)
                Text(copy.receiptInvalid)
                    .font(TeleportTypography.labelSmall)
            }
            .foregroundColor(palette.danger)

        case .missingDigest:
            HStack(spacing: 4) {
                TeleportIconView(.warning, size: 14)
                Text(copy.receiptMissingDigest)
                    .font(TeleportTypography.labelSmall)
            }
            .foregroundColor(palette.warning)
        }
    }

    private func verifySavedFilesOnDisk(entries: [ReceiptDisplayEntry]) async {
        guard let disk = viewModel.node?.disk else { return }
        var results: [String: DiskCheckState] = [:]

        for entry in entries {
            guard !entry.savedFilePaths.isEmpty, !entry.fileMerkleRoots.isEmpty else {
                continue
            }
            var allMatched = true
            var checkedAny = false

            for (idx, savedPath) in entry.savedFilePaths.enumerated() {
                let expectedRoot: String?
                if idx < entry.fileNames.count, let direct = entry.fileMerkleRoots[entry.fileNames[idx]] {
                    expectedRoot = direct
                } else {
                    let baseName = URL(fileURLWithPath: savedPath).lastPathComponent
                    expectedRoot = entry.fileMerkleRoots.first(where: {
                        URL(fileURLWithPath: $0.key).lastPathComponent == baseName
                    })?.value
                }
                guard let expectedRoot else { continue }
                checkedAny = true

                guard FileManager.default.fileExists(atPath: savedPath),
                      let attrs = try? FileManager.default.attributesOfItem(atPath: savedPath),
                      let actualSize = (attrs[.size] as? NSNumber)?.int64Value else {
                    allMatched = false
                    break
                }
                let url = URL(fileURLWithPath: savedPath)
                if let computed = try? await disk.computeMerkleRoot(for: url, fileSize: actualSize),
                   TeleportCrypto.constantTimeEqual(computed, expectedRoot.lowercased()) {
                    continue
                } else {
                    allMatched = false
                    break
                }
            }

            if checkedAny {
                results[entry.id] = allMatched ? .intact : .modified
            }
        }
        diskCheckByTransferId = results
    }
}
