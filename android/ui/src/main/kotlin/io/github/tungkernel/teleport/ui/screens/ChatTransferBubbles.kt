package io.github.tungkernel.teleport.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.TransferNoteKey
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.ui.FileKind
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.activeTransferDetail
import io.github.tungkernel.teleport.ui.components.BubbleActionChip
import io.github.tungkernel.teleport.ui.components.BubbleIconAction
import io.github.tungkernel.teleport.ui.components.CleanMixedGridBubble
import io.github.tungkernel.teleport.ui.components.CleanPhotoBubble
import io.github.tungkernel.teleport.ui.components.CleanSingleFileBubble
import io.github.tungkernel.teleport.ui.components.CompactImageThumb
import io.github.tungkernel.teleport.ui.components.FileTypeBadgeIcon
import io.github.tungkernel.teleport.ui.components.GridTileItem
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.ImageMediaGrid
import io.github.tungkernel.teleport.ui.components.PhotoTransferOverlay
import io.github.tungkernel.teleport.ui.components.PreviewImageItem
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.ThumbnailCache
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.formatByteSize
import io.github.tungkernel.teleport.ui.formatFileCount
import io.github.tungkernel.teleport.ui.formatSafTreeLabel
import io.github.tungkernel.teleport.ui.hasActiveTransfer
import io.github.tungkernel.teleport.ui.shortenMiddle
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.transferStatusLine
import java.util.Locale

/**
 * Thẻ một lượt truyền: biểu tượng theo loại file, thumbnail xem trước ảnh, tóm tắt nhiều file mở được danh sách,
 * thanh tiến độ, trạng thái có tông, lời mời nhận có “Đổi…” và “Luôn nhận từ thiết bị này”, giờ gửi/nhận.
 */
@Composable
internal fun TransferBubble(
    snapshot: TransferSnapshot,
    sentImageUris: List<String>,
    thumbIndexReady: Boolean,
    rate: Double,
    eta: Long?,
    settings: AppSettings,
    copy: UiCopy,
    maxWidth: Dp,
    canResend: Boolean,
    onAccept: (alwaysAcceptFromPeer: Boolean) -> Unit,
    onReject: () -> Unit,
    onCancel: () -> Unit,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onResend: () -> Unit,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: () -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onChangeFolder: () -> Unit,
    onDeleteTransfer: () -> Unit,
) {
    val outgoing = snapshot.direction == Direction.SEND
    val mediaState = rememberTransferMediaState(snapshot, sentImageUris, thumbIndexReady)
    val singleImagePreview = mediaState.single
    val multiImagePreviews = mediaState.multi
    val isDone = snapshot.status == TransferStatus.COMPLETED
    val canCleanPhoto =
        !(!outgoing && snapshot.status == TransferStatus.WAITING) &&
            snapshot.status !in ERROR_TRANSFER_STATUSES
    val mixedGridEntries =
        remember(snapshot.transferId, snapshot.totalFiles, snapshot.files, snapshot.exportedFiles, multiImagePreviews) {
            resolveMixedGridEntries(snapshot, multiImagePreviews)
        }
    val showCleanGrid = mixedGridEntries.size >= 2
    val singleFileCard =
        remember(
            snapshot.transferId,
            snapshot.totalFiles,
            snapshot.files,
            snapshot.exportedFiles,
            singleImagePreview,
            settings.language,
        ) {
            resolveSingleFileCard(snapshot, singleImagePreview, settings.language)
        }
    if (canCleanPhoto && (singleImagePreview != null || showCleanGrid || singleFileCard != null)) {
        val progressLabel =
            if (snapshot.status == TransferStatus.TRANSFERRING) {
                activeTransferDetail(snapshot, rate, eta, copy, settings.language)
            } else {
                transferStatusLine(copy, snapshot, settings.language)
            }
        val overlay =
            if (!isDone) {
                buildPhotoTransferOverlay(snapshot, progressLabel, onPause, onResume, onCancel)
            } else {
                null
            }
        CleanPhotoTransferRow(
            snapshot, outgoing, isDone, singleImagePreview, singleFileCard, mixedGridEntries, overlay,
            copy, onOpenFile, onShareFile, onViewAllFiles, onPreviewImage, onDeleteTransfer,
        )
        return
    }

    TransferBubbleCard(
        snapshot, outgoing, singleImagePreview, multiImagePreviews,
        rate, eta, settings, copy, maxWidth, canResend,
        onAccept, onReject, onCancel, onPause, onResume, onResend,
        onOpenFile, onShareFile, onViewAllFiles, onPreviewImage, onChangeFolder, onDeleteTransfer,
    )
}

private data class TransferMediaState(
    val single: PreviewImageItem?,
    val multi: List<PreviewImageItem>,
)

@Composable
private fun rememberTransferMediaState(
    snapshot: TransferSnapshot,
    sentImageUris: List<String>,
    thumbIndexReady: Boolean,
): TransferMediaState {
    val cachedUris =
        remember(snapshot.transferId, sentImageUris, thumbIndexReady) {
            sentImageUris.ifEmpty { ThumbnailCache.getCachedTransferThumbnailsSync(snapshot.transferId) }
        }
    val indexedDiskUris =
        remember(snapshot.transferId, sentImageUris, thumbIndexReady) {
            if (sentImageUris.isEmpty()) {
                ThumbnailCache.getCachedTransferThumbnailsIndexedSync(snapshot.transferId)
            } else {
                emptyMap()
            }
        }
    val single =
        remember(
            snapshot.transferId,
            snapshot.totalFiles,
            snapshot.currentFileName,
            snapshot.exportedFiles,
            cachedUris,
        ) {
            resolveSingleImagePreview(snapshot, cachedUris)
        }
    val multi =
        remember(
            snapshot.transferId,
            snapshot.totalFiles,
            snapshot.files,
            snapshot.exportedFiles,
            sentImageUris,
            indexedDiskUris,
        ) {
            resolveMultiImagePreviews(snapshot, sentImageUris, indexedDiskUris)
        }
    return TransferMediaState(single, multi)
}

private data class SideActionState(
    val showMulti: Boolean,
    val firstFile: ExportedFile?,
) {
    val visible: Boolean get() = showMulti || firstFile != null
}

private fun resolveSideActionState(
    snapshot: TransferSnapshot,
    outgoing: Boolean,
    offer: Boolean,
    isDone: Boolean,
): SideActionState {
    if (offer) return SideActionState(false, null)
    val openable = snapshot.exportedFiles.filter { it.location.startsWith(CONTENT_URI_PREFIX) }
    val hasDetail =
        snapshot.totalFiles >= 1 &&
            (snapshot.files.isNotEmpty() || openable.isNotEmpty() || snapshot.currentFileName.isNotBlank())
    val singleFile = if (snapshot.totalFiles == 1 && !outgoing && isDone) openable.firstOrNull() else null
    return SideActionState(hasDetail, singleFile)
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun TransferBubbleCard(
    snapshot: TransferSnapshot,
    outgoing: Boolean,
    singleImagePreview: PreviewImageItem?,
    multiImagePreviews: List<PreviewImageItem>,
    rate: Double,
    eta: Long?,
    settings: AppSettings,
    copy: UiCopy,
    maxWidth: Dp,
    canResend: Boolean,
    onAccept: (alwaysAcceptFromPeer: Boolean) -> Unit,
    onReject: () -> Unit,
    onCancel: () -> Unit,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onResend: () -> Unit,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: () -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onChangeFolder: () -> Unit,
    onDeleteTransfer: () -> Unit,
) {
    val offer = !outgoing && snapshot.status == TransferStatus.WAITING
    val style =
        resolveBubbleVisuals(outgoing, offer, snapshot.status in ERROR_TRANSFER_STATUSES, settings.accentColor)
    val tone = statusTone(snapshot.status)
    val isDone = snapshot.status == TransferStatus.COMPLETED
    val canDelete = isTransferDeletable(snapshot.status)
    val hasGrid = multiImagePreviews.isNotEmpty()
    val side = resolveSideActionState(snapshot, outgoing, offer, isDone)
    var showTimestamp by remember(snapshot.transferId) { mutableStateOf(false) }
    var showMenu by remember(snapshot.transferId) { mutableStateOf(false) }
    val timestampLabel =
        remember(snapshot.timestampMs, copy.settingsTitle) {
            fullTimestampLabel(snapshot.timestampMs, copy.isEnglish)
        }

    val sideIcons: @Composable () -> Unit = {
        TransferSideIcons(
            snapshot.totalFiles,
            side.firstFile,
            side.showMulti,
            copy,
            onOpenFile,
            onShareFile,
            onViewAllFiles,
        )
    }

    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = if (outgoing) Alignment.End else Alignment.Start,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (outgoing && side.visible) sideIcons()
            Box {
                TransferBubbleSurface(
                    snapshot, outgoing, offer, isDone, hasGrid, style, tone, singleImagePreview, multiImagePreviews,
                    rate, eta, settings, copy, if (side.visible) maxWidth - 44.dp else maxWidth, canResend,
                    onLongPress = { if (canDelete) showMenu = true else showTimestamp = !showTimestamp },
                    onAccept, onReject, onCancel, onPause, onResume, onResend, onPreviewImage, onChangeFolder,
                )
                if (showMenu && canDelete) {
                    TransferContextMenu(
                        timestampLabel = timestampLabel,
                        deleteLabel = if (singleImagePreview != null) copy.deletePhotoLabel else copy.deleteFileLabel,
                        onDismiss = { showMenu = false },
                        onDelete = { showMenu = false.also { onDeleteTransfer() } },
                    )
                }
            }
            if (!outgoing && side.visible) sideIcons()
        }
        if (showTimestamp) TransferBubbleTimestamp(snapshot.timestampMs, copy.isEnglish)
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun TransferBubbleSurface(
    snapshot: TransferSnapshot,
    outgoing: Boolean,
    offer: Boolean,
    isDone: Boolean,
    hasGrid: Boolean,
    style: BubbleVisuals,
    tone: Tone,
    singleImagePreview: PreviewImageItem?,
    multiImagePreviews: List<PreviewImageItem>,
    rate: Double,
    eta: Long?,
    settings: AppSettings,
    copy: UiCopy,
    maxWidth: Dp,
    canResend: Boolean,
    onLongPress: () -> Unit,
    onAccept: (Boolean) -> Unit,
    onReject: () -> Unit,
    onCancel: () -> Unit,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onResend: () -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onChangeFolder: () -> Unit,
) {
    val interaction = remember { MutableInteractionSource() }
    Column(
        modifier =
            Modifier
                .widthIn(min = if (isDone) 0.dp else 200.dp, max = maxWidth)
                .background(style.bg, style.shape)
                .border(style.borderWidth, style.borderColor, style.shape)
                .combinedClickable(
                    interactionSource = interaction,
                    indication = null,
                    onClick = {},
                    onLongClick = onLongPress,
                )
                .padding(if (hasGrid) 8.dp else 10.dp),
    ) {
        val inlineSize = hasGrid || (isDone && snapshot.totalFiles > 1)
        TransferBubbleHeader(
            snapshot, settings.language, offer, inlineSize, style.invertedText, copy, singleImagePreview,
            onPreviewImage, onPause, onResume, onCancel,
        )
        if (hasGrid) {
            Spacer(Modifier.height(6.dp))
            val gridUris = remember(multiImagePreviews) { multiImagePreviews.map { it.uriString } }
            ImageMediaGrid(
                uriStrings = gridUris,
                totalPhotoCount = countVisualMediaInBatch(snapshot, multiImagePreviews.size),
                onClickIndex = { idx -> multiImagePreviews.getOrNull(idx)?.let(onPreviewImage) },
            )
        }
        if (showsProgressBar(snapshot.status)) {
            Spacer(Modifier.height(7.dp))
            TransferBubbleProgress(snapshot, tone, style.invertedText)
        }
        if (!isDone) {
            Spacer(Modifier.height(5.dp))
            TransferBubbleStatus(snapshot, tone, style.invertedText, rate, eta, settings, copy)
        }
        if (offer && snapshot.totalFiles > 1 && !hasGrid) MultiFileSummaryLine(snapshot, style.invertedText, copy)
        if (!isDone || offer || canResend) {
            TransferBubbleActions(
                snapshot, outgoing, offer, canResend, settings, copy,
                onAccept, onReject, onResend, onChangeFolder,
            )
        }
    }
}

@Composable
private fun TransferSideIcons(
    totalFiles: Int,
    firstFile: ExportedFile?,
    multi: Boolean,
    copy: UiCopy,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: () -> Unit,
) {
    val detailDesc =
        if (totalFiles <= 1) {
            copy.fileDetailsLabel
        } else {
            String.format(Locale.US, copy.viewAllFilesTemplate, totalFiles)
        }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        if (firstFile != null && totalFiles <= 1) {
            BubbleIconAction(
                icon = R.drawable.ic_folder_open,
                contentDescription = copy.openFileLabel,
                onClick = { onOpenFile(firstFile) },
            )
            BubbleIconAction(
                icon = R.drawable.ic_share_android,
                contentDescription = copy.shareLabel,
                onClick = { onShareFile(firstFile) },
            )
        }
        if (multi) {
            BubbleIconAction(
                icon = R.drawable.ic_more_horizontal,
                contentDescription = detailDesc,
                onClick = onViewAllFiles,
            )
        }
    }
}

@Composable
private fun TransferBubbleTimestamp(
    timestampMs: Long,
    isEn: Boolean,
) {
    val ts = fullTimestampLabel(timestampMs, isEn)
    if (ts.isNotBlank()) {
        ToneText(
            text = ts,
            tone = Tone.MUTED,
            style = MaterialTheme.typography.labelSmall,
            modifier = Modifier.padding(top = 3.dp, start = 6.dp, end = 6.dp),
        )
    }
}

private data class BubbleVisuals(
    val shape: RoundedCornerShape,
    val bg: Color,
    val borderColor: Color,
    val borderWidth: Dp,
    val invertedText: Boolean = false,
)

@Composable
private fun resolveBubbleVisuals(
    outgoing: Boolean,
    offer: Boolean,
    isError: Boolean,
    accentColor: String,
): BubbleVisuals {
    val t = Teleport.tokens
    val warmMonoOut = outgoing && !isError && t.isDark && accentColor == AppSettings.ACCENT_GRAPHITE
    val bg =
        when {
            isError -> t.dangerBg
            warmMonoOut -> t.text
            outgoing -> t.bubbleOut
            else -> t.bubbleIn
        }
    val borderColor =
        when {
            offer -> t.accentStrong
            isError -> t.danger
            outgoing -> bg
            else -> t.border
        }
    val borderWidth = if (offer || isError) TeleportDimens.PrimaryBorder else TeleportDimens.Hairline
    return BubbleVisuals(bubbleShape(outgoing), bg, borderColor, borderWidth, invertedText = warmMonoOut)
}

internal val ERROR_TRANSFER_STATUSES =
    setOf(TransferStatus.FAILED, TransferStatus.CANCELLED, TransferStatus.REJECTED)

@Composable
private fun MultiFileSummaryLine(
    snapshot: TransferSnapshot,
    invertedText: Boolean,
    copy: UiCopy,
) {
    val summaryLine =
        if (snapshot.files.isNotEmpty()) {
            val preview = snapshot.files.take(2).joinToString(" · ") { shortenMiddle(it.name, maxChars = 18) }
            val extra = snapshot.totalFiles - 2
            if (extra > 0) "$preview (${String.format(Locale.US, copy.moreFilesTemplate, extra)})" else preview
        } else {
            shortenMiddle(snapshot.currentFileName)
        }
    if (summaryLine.isNotBlank()) {
        Spacer(Modifier.height(4.dp))
        if (invertedText) {
            Text(
                text = summaryLine,
                color = Teleport.tokens.surface.copy(alpha = 0.72f),
                style = MaterialTheme.typography.bodySmall,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        } else {
            ToneText(
                text = summaryLine,
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
                maxLines = 1,
            )
        }
    }
}

private sealed interface MixedGridEntry {
    val tile: GridTileItem

    data class Media(
        val preview: PreviewImageItem,
    ) : MixedGridEntry {
        override val tile: GridTileItem = GridTileItem.Media(preview.uriString, preview.isVideo)
    }

    data class FileItem(
        val fileName: String,
        val exported: ExportedFile?,
    ) : MixedGridEntry {
        override val tile: GridTileItem = GridTileItem.FileCard(fileName)
    }
}

private fun resolveMixedGridEntries(
    snapshot: TransferSnapshot,
    multiImagePreviews: List<PreviewImageItem>,
): List<MixedGridEntry> {
    if (snapshot.totalFiles <= 1) {
        return emptyList()
    }
    if (snapshot.files.isEmpty()) {
        return if (multiImagePreviews.size >= 2) {
            multiImagePreviews.map { MixedGridEntry.Media(it) }
        } else {
            emptyList()
        }
    }
    val mediaByIndex = multiImagePreviews.associateBy { it.indexInTransfer }
    val exportedByRel =
        buildMap {
            for (exp in snapshot.exportedFiles) {
                put(exp.relPath, exp)
                val stripped = exp.relPath.substringAfter('/', "")
                if (stripped.isNotEmpty()) putIfAbsent(stripped, exp)
                putIfAbsent(exp.displayName, exp)
            }
        }
    return snapshot.files.mapIndexed { idx, f ->
        val media = mediaByIndex[idx]
        if (media != null) {
            MixedGridEntry.Media(media)
        } else {
            val baseName = f.name.substringAfterLast('/')
            val exp = exportedByRel[f.name] ?: exportedByRel[baseName] ?: snapshot.exportedFiles.getOrNull(idx)
            MixedGridEntry.FileItem(baseName, exp)
        }
    }
}

internal fun isTransferDeletable(status: TransferStatus): Boolean =
    status == TransferStatus.COMPLETED || status in ERROR_TRANSFER_STATUSES

@Composable
private fun TransferContextMenu(
    timestampLabel: String,
    deleteLabel: String,
    onDismiss: () -> Unit,
    onDelete: () -> Unit,
) {
    val t = Teleport.tokens
    DropdownMenu(
        expanded = true,
        onDismissRequest = onDismiss,
        shape = RoundedCornerShape(TeleportDimens.MobileRadiusInner),
        containerColor = t.surfaceRaised,
        border = BorderStroke(TeleportDimens.Hairline, t.border),
        shadowElevation = 6.dp,
    ) {
        if (timestampLabel.isNotBlank()) {
            DropdownMenuItem(
                text = {
                    Text(
                        text = timestampLabel,
                        style = MaterialTheme.typography.labelSmall,
                        color = t.textMuted,
                    )
                },
                enabled = false,
                onClick = {},
            )
            HorizontalDivider(color = t.border, modifier = Modifier.padding(horizontal = 12.dp))
        }
        DropdownMenuItem(
            text = { Text(text = deleteLabel, style = MaterialTheme.typography.bodyMedium, color = t.danger) },
            leadingIcon = {
                Icon(
                    painter = painterResource(R.drawable.ic_delete),
                    contentDescription = null,
                    tint = t.danger,
                    modifier = Modifier.size(18.dp),
                )
            },
            onClick = onDelete,
        )
    }
}

private fun resolveSingleFileCard(
    snapshot: TransferSnapshot,
    singleImagePreview: PreviewImageItem?,
    language: String,
): Pair<String, String>? {
    if (snapshot.totalFiles != 1 || singleImagePreview != null) return null
    val name =
        snapshot.files.firstOrNull()?.name?.substringAfterLast('/')
            ?: snapshot.exportedFiles.firstOrNull()?.displayName
            ?: snapshot.currentFileName.substringAfterLast('/')
    if (name.isBlank() || isVisualMediaKind(name)) return null
    return name to formatByteSize(snapshot.totalBytes, language)
}

@Composable
private fun CleanPhotoTransferRow(
    snapshot: TransferSnapshot,
    outgoing: Boolean,
    isDone: Boolean,
    singleImagePreview: PreviewImageItem?,
    singleFileCard: Pair<String, String>?,
    mixedGridEntries: List<MixedGridEntry>,
    progressOverlay: PhotoTransferOverlay?,
    copy: UiCopy,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: () -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onDeleteTransfer: () -> Unit,
) {
    val timestampLabel =
        remember(snapshot.timestampMs, copy.settingsTitle) {
            fullTimestampLabel(snapshot.timestampMs, copy.isEnglish)
        }
    val canDelete = isTransferDeletable(snapshot.status)
    Box(
        modifier = Modifier.fillMaxWidth(),
        contentAlignment = if (outgoing) Alignment.CenterEnd else Alignment.CenterStart,
    ) {
        when {
            singleImagePreview != null ->
                CleanSinglePhotoWithMenu(
                    snapshot, outgoing, isDone, singleImagePreview, timestampLabel, canDelete,
                    progressOverlay, copy, onOpenFile, onShareFile, onViewAllFiles, onPreviewImage, onDeleteTransfer,
                )
            singleFileCard != null ->
                CleanSingleFileWithMenu(
                    snapshot, outgoing, isDone, singleFileCard.first, singleFileCard.second, timestampLabel,
                    canDelete, progressOverlay, copy, onOpenFile, onShareFile, onViewAllFiles, onDeleteTransfer,
                )
            else ->
                CleanGridPhotoWithMenu(
                    snapshot, outgoing, isDone, mixedGridEntries, timestampLabel, canDelete,
                    progressOverlay, copy, onOpenFile, onShareFile, onViewAllFiles, onPreviewImage, onDeleteTransfer,
                )
        }
    }
}

@Composable
private fun CleanSinglePhotoWithMenu(
    snapshot: TransferSnapshot,
    outgoing: Boolean,
    isDone: Boolean,
    preview: PreviewImageItem,
    timestampLabel: String,
    canDelete: Boolean,
    progressOverlay: PhotoTransferOverlay?,
    copy: UiCopy,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: () -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onDeleteTransfer: () -> Unit,
) {
    var showMenu by remember(snapshot.transferId) { mutableStateOf(false) }
    val side = resolveSideActionState(snapshot, outgoing, offer = false, isDone = isDone)
    val sideIcons: @Composable () -> Unit = {
        TransferSideIcons(
            snapshot.totalFiles,
            side.firstFile,
            side.showMulti,
            copy,
            onOpenFile,
            onShareFile,
            onViewAllFiles,
        )
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        if (outgoing && side.visible) sideIcons()
        Box {
            CleanPhotoBubble(
                uriString = preview.uriString,
                timestampLabel = timestampLabel,
                isVideo = preview.isVideo,
                onClick = {
                    if (preview.isVideo) {
                        val exp = preview.exported
                        if (exp != null) {
                            onOpenFile(exp)
                        } else {
                            onViewAllFiles()
                        }
                    } else {
                        onPreviewImage(preview)
                    }
                },
                progressOverlay = progressOverlay,
                onLongClick = if (canDelete) ({ showMenu = true }) else null,
            )
            if (showMenu && canDelete) {
                TransferContextMenu(
                    timestampLabel = timestampLabel,
                    deleteLabel = if (preview.isVideo) copy.deleteFileLabel else copy.deletePhotoLabel,
                    onDismiss = { showMenu = false },
                    onDelete = { showMenu = false.also { onDeleteTransfer() } },
                )
            }
        }
        if (!outgoing && side.visible) sideIcons()
    }
}

@Composable
private fun CleanSingleFileWithMenu(
    snapshot: TransferSnapshot,
    outgoing: Boolean,
    isDone: Boolean,
    fileName: String,
    sizeLabel: String,
    timestampLabel: String,
    canDelete: Boolean,
    progressOverlay: PhotoTransferOverlay?,
    copy: UiCopy,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: () -> Unit,
    onDeleteTransfer: () -> Unit,
) {
    var showMenu by remember(snapshot.transferId) { mutableStateOf(false) }
    val side = resolveSideActionState(snapshot, outgoing, offer = false, isDone = isDone)
    val sideIcons: @Composable () -> Unit = {
        TransferSideIcons(
            snapshot.totalFiles,
            side.firstFile,
            side.showMulti,
            copy,
            onOpenFile,
            onShareFile,
            onViewAllFiles,
        )
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        if (outgoing && side.visible) sideIcons()
        Box {
            CleanSingleFileBubble(
                fileName = fileName,
                sizeLabel = sizeLabel,
                timestampLabel = timestampLabel,
                onClick = {
                    val exp = side.firstFile
                    if (exp != null) {
                        onOpenFile(exp)
                    } else {
                        onViewAllFiles()
                    }
                },
                progressOverlay = progressOverlay,
                onLongClick = if (canDelete) ({ showMenu = true }) else null,
            )
            if (showMenu && canDelete) {
                TransferContextMenu(
                    timestampLabel = timestampLabel,
                    deleteLabel = copy.deleteFileLabel,
                    onDismiss = { showMenu = false },
                    onDelete = { showMenu = false.also { onDeleteTransfer() } },
                )
            }
        }
        if (!outgoing && side.visible) sideIcons()
    }
}

@Composable
private fun CleanGridPhotoWithMenu(
    snapshot: TransferSnapshot,
    outgoing: Boolean,
    isDone: Boolean,
    mixedGridEntries: List<MixedGridEntry>,
    timestampLabel: String,
    canDelete: Boolean,
    progressOverlay: PhotoTransferOverlay?,
    copy: UiCopy,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: () -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onDeleteTransfer: () -> Unit,
) {
    var showMenu by remember(snapshot.transferId) { mutableStateOf(false) }
    val tiles = remember(mixedGridEntries) { mixedGridEntries.map { it.tile } }
    val hasFileCards = remember(mixedGridEntries) { mixedGridEntries.any { it is MixedGridEntry.FileItem } }
    val side = resolveSideActionState(snapshot, outgoing, offer = false, isDone = isDone)
    val sideIcons: @Composable () -> Unit = {
        TransferSideIcons(
            snapshot.totalFiles,
            side.firstFile,
            side.showMulti,
            copy,
            onOpenFile,
            onShareFile,
            onViewAllFiles,
        )
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        if (outgoing && side.visible) sideIcons()
        Box {
            CleanMixedGridBubble(
                tiles = tiles,
                totalItemCount = snapshot.totalFiles,
                timestampLabel = timestampLabel,
                onClickIndex = { idx ->
                    val overflowMixed =
                        hasFileCards &&
                            idx == MAX_THUMB_STRIP_COUNT - 1 &&
                            snapshot.totalFiles > MAX_THUMB_STRIP_COUNT
                    handleMixedGridTileClick(
                        entry = if (overflowMixed) null else mixedGridEntries.getOrNull(idx),
                        onOpenFile = onOpenFile,
                        onPreviewImage = onPreviewImage,
                        onViewAllFiles = onViewAllFiles,
                    )
                },
                progressOverlay = progressOverlay,
                onLongClick = if (canDelete) ({ showMenu = true }) else null,
            )
            if (showMenu && canDelete) {
                TransferContextMenu(
                    timestampLabel = timestampLabel,
                    deleteLabel = copy.deletePhotoBatchLabel,
                    onDismiss = { showMenu = false },
                    onDelete = { showMenu = false.also { onDeleteTransfer() } },
                )
            }
        }
        if (!outgoing && side.visible) sideIcons()
    }
}

private fun handleMixedGridTileClick(
    entry: MixedGridEntry?,
    onOpenFile: (ExportedFile) -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onViewAllFiles: () -> Unit,
) {
    when (entry) {
        is MixedGridEntry.Media -> onPreviewImage(entry.preview.copy(openAsAlbum = true))
        is MixedGridEntry.FileItem -> {
            val exp = entry.exported
            if (exp != null && exp.location.startsWith(CONTENT_URI_PREFIX)) {
                onOpenFile(exp)
            } else {
                onViewAllFiles()
            }
        }
        null -> onViewAllFiles()
    }
}

private const val MAX_THUMB_STRIP_COUNT = 4

private fun buildPhotoTransferOverlay(
    snapshot: TransferSnapshot,
    label: String,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onCancel: () -> Unit,
): PhotoTransferOverlay {
    val ratio =
        if (snapshot.totalBytes > 0L) {
            (snapshot.completedBytes.toFloat() / snapshot.totalBytes).coerceIn(0f, 1f)
        } else {
            0f
        }
    val isPaused = snapshot.status == TransferStatus.PAUSED
    val canPauseResume = snapshot.status == TransferStatus.TRANSFERRING || isPaused
    return PhotoTransferOverlay(
        fraction = ratio,
        label = label,
        isPaused = isPaused,
        canPauseResume = canPauseResume,
        onPause = onPause,
        onResume = onResume,
        onCancel = onCancel,
    )
}

private fun resolveSingleImagePreview(
    snapshot: TransferSnapshot,
    sentImageUris: List<String>,
): PreviewImageItem? {
    if (snapshot.totalFiles != 1) {
        return null
    }
    val kind = fileKindFor(snapshot.currentFileName, 1)
    if (kind != FileKind.IMAGE && kind != FileKind.VIDEO) {
        return null
    }
    val isVideo = kind == FileKind.VIDEO
    val exported = snapshot.exportedFiles.firstOrNull { isPreviewableUri(it.location) }
    if (exported != null) {
        return PreviewImageItem(
            exported.location,
            exported.displayName,
            exported,
            snapshot.transferId,
            0,
            isVideo = isVideo,
        )
    }
    val sentUri = sentImageUris.firstOrNull { isPreviewableUri(it) }
    if (sentUri != null) {
        return PreviewImageItem(sentUri, snapshot.currentFileName, null, snapshot.transferId, 0, isVideo = isVideo)
    }
    if (isVideo) {
        return PreviewImageItem("", snapshot.currentFileName, null, snapshot.transferId, 0, isVideo = true)
    }
    return null
}

internal fun isPreviewableUri(uri: String): Boolean = uri.startsWith(CONTENT_URI_PREFIX) || uri.startsWith("file://")

private fun countVisualMediaInBatch(
    snapshot: TransferSnapshot,
    resolvedCount: Int,
): Int =
    if (snapshot.files.isNotEmpty()) {
        snapshot.files.count { isVisualMediaKind(it.name) }.coerceAtLeast(resolvedCount)
    } else {
        resolvedCount
    }

private fun resolveMultiImagePreviews(
    snapshot: TransferSnapshot,
    liveSentUris: List<String>,
    indexedDiskUris: Map<Int, String> = emptyMap(),
): List<PreviewImageItem> =
    if (snapshot.totalFiles <= 1) {
        emptyList()
    } else {
        resolveSnapshotVisualMedia(snapshot, liveSentUris, indexedDiskUris)
    }

@Composable
private fun TransferBubbleHeader(
    snapshot: TransferSnapshot,
    language: String,
    offer: Boolean,
    inlineSize: Boolean,
    invertedText: Boolean,
    copy: UiCopy,
    singleImagePreview: PreviewImageItem?,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onCancel: () -> Unit,
) {
    val t = Teleport.tokens
    val fg = if (invertedText) t.surface else t.text
    val muted = if (invertedText) t.surface.copy(alpha = 0.68f) else t.textMuted
    val title =
        remember(snapshot.currentFileName, snapshot.totalFiles, copy) {
            if (snapshot.totalFiles > 1) {
                formatFileCount(copy, snapshot.totalFiles)
            } else {
                shortenMiddle(snapshot.currentFileName)
            }
        }
    val sizeText = remember(snapshot.totalBytes, language) { formatByteSize(snapshot.totalBytes, language) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        TransferHeaderLeading(
            fileName = if (snapshot.totalFiles == 1) snapshot.currentFileName else "",
            singleImagePreview = singleImagePreview,
            iconTint = fg,
            onPreviewImage = onPreviewImage,
        )
        Spacer(Modifier.width(8.dp))
        if (inlineSize) {
            Text(
                text = title,
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.SemiBold,
                color = fg,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.width(8.dp))
            Text(text = sizeText, style = MaterialTheme.typography.bodySmall, color = muted)
        } else {
            Column(modifier = Modifier.weight(1f, fill = false)) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.bodyLarge,
                    fontWeight = FontWeight.SemiBold,
                    color = fg,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(text = sizeText, style = MaterialTheme.typography.bodySmall, color = muted)
            }
        }
        if (snapshot.status == TransferStatus.TRANSFERRING && !offer) {
            IconAction(R.drawable.ic_pause, copy.pauseLabel, onClick = onPause, tint = fg)
        } else if (snapshot.status == TransferStatus.PAUSED && !offer) {
            IconAction(R.drawable.ic_play, copy.resumeLabel, onClick = onResume, tint = fg)
        }
        if (hasActiveTransfer(listOf(snapshot)) && !offer) {
            IconAction(R.drawable.ic_dismiss, copy.cancelTransferLabel, onClick = onCancel, tint = fg)
        }
    }
}

@Composable
private fun TransferHeaderLeading(
    fileName: String,
    singleImagePreview: PreviewImageItem?,
    iconTint: Color,
    onPreviewImage: (PreviewImageItem) -> Unit,
) {
    if (singleImagePreview != null) {
        CompactImageThumb(
            uriString = singleImagePreview.uriString,
            size = 52.dp,
            isVideo = singleImagePreview.isVideo,
            onClick = { onPreviewImage(singleImagePreview) },
        )
    } else {
        FileTypeBadgeIcon(
            fileName = fileName,
            isDir = false,
            tint = iconTint,
            size = 24.dp,
        )
    }
}

@Composable
private fun TransferBubbleProgress(
    snapshot: TransferSnapshot,
    tone: Tone,
    invertedText: Boolean,
) {
    val t = Teleport.tokens
    val ratio =
        if (snapshot.totalBytes > 0L) {
            (snapshot.completedBytes.toFloat() / snapshot.totalBytes).coerceIn(0f, 1f)
        } else {
            0f
        }
    val barColor =
        when {
            tone == Tone.DANGER -> if (invertedText) Color(LIGHT_DANGER_HEX) else t.danger
            invertedText -> t.surface
            else -> t.accentStrong
        }
    val trackColor = if (invertedText) t.surface.copy(alpha = 0.18f) else t.track
    LinearProgressIndicator(
        progress = { ratio },
        modifier = Modifier.fillMaxWidth().height(TeleportDimens.ProgressHeight).clip(RoundedCornerShape(2.dp)),
        color = barColor,
        trackColor = trackColor,
        gapSize = 0.dp,
        drawStopIndicator = {},
    )
}

@Composable
private fun TransferBubbleStatus(
    snapshot: TransferSnapshot,
    tone: Tone,
    invertedText: Boolean,
    rate: Double,
    eta: Long?,
    settings: AppSettings,
    copy: UiCopy,
) {
    val statusText = transferStatusLine(copy, snapshot, settings.language)
    if (invertedText) {
        val t = Teleport.tokens
        val fg =
            when (tone) {
                Tone.DANGER -> Color(LIGHT_DANGER_HEX)
                Tone.SUCCESS -> Color(LIGHT_SUCCESS_HEX)
                else -> t.surface
            }
        Text(
            text = statusText,
            color = fg,
            fontWeight = FontWeight.SemiBold,
            style = MaterialTheme.typography.bodyMedium,
        )
        if (snapshot.status == TransferStatus.TRANSFERRING) {
            Text(
                text = activeTransferDetail(snapshot, rate, eta, copy, settings.language),
                color = t.surface.copy(alpha = 0.72f),
                style = MaterialTheme.typography.bodySmall,
            )
        }
    } else {
        ToneText(
            text = statusText,
            tone = tone,
            fontWeight = FontWeight.SemiBold,
            style = MaterialTheme.typography.bodyMedium,
        )
        if (snapshot.status == TransferStatus.TRANSFERRING) {
            ToneText(
                text = activeTransferDetail(snapshot, rate, eta, copy, settings.language),
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
            )
        }
    }
}

@Composable
private fun TransferBubbleActions(
    snapshot: TransferSnapshot,
    outgoing: Boolean,
    offer: Boolean,
    canResend: Boolean,
    settings: AppSettings,
    copy: UiCopy,
    onAccept: (Boolean) -> Unit,
    onReject: () -> Unit,
    onResend: () -> Unit,
    onChangeFolder: () -> Unit,
) {
    if (offer) {
        OfferBubbleControls(snapshot.transferId, settings, copy, onChangeFolder, onReject, onAccept)
        return
    }
    val showResend = outgoing && canResend && isResendableStatus(snapshot.status)
    when {
        !outgoing && snapshot.statusNoteKey == TransferNoteKey.DISK_FULL -> {
            Spacer(Modifier.height(7.dp))
            BubbleActionChip(text = copy.chooseFolderLabel, icon = R.drawable.ic_folder, onClick = onChangeFolder)
        }
        showResend -> {
            Spacer(Modifier.height(7.dp))
            BubbleActionChip(text = copy.resendLabel, icon = R.drawable.ic_arrow_clockwise, onClick = onResend)
        }
    }
}

private fun showsProgressBar(status: TransferStatus): Boolean =
    status == TransferStatus.QUEUED ||
        status == TransferStatus.TRANSFERRING ||
        status == TransferStatus.PAUSED ||
        status == TransferStatus.VERIFYING ||
        status == TransferStatus.SAVING ||
        status == TransferStatus.RECONNECTING

private fun isResendableStatus(status: TransferStatus): Boolean =
    status == TransferStatus.FAILED || status == TransferStatus.CANCELLED || status == TransferStatus.REJECTED

@Composable
private fun OfferBubbleControls(
    transferId: String,
    settings: AppSettings,
    copy: UiCopy,
    onChangeFolder: () -> Unit,
    onReject: () -> Unit,
    onAccept: (Boolean) -> Unit,
) {
    val t = Teleport.tokens
    var alwaysAccept by remember(transferId) { mutableStateOf(false) }
    val customFolder = formatSafTreeLabel(settings.receiveTreeUri)
    Spacer(Modifier.height(6.dp))
    if (customFolder != null) {
        Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            ToneText(
                text = String.format(Locale.US, copy.saveToTemplate, customFolder),
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
                maxLines = 1,
                modifier = Modifier.weight(1f),
            )
            QuietButton(text = copy.chooseFolderLabel, onClick = onChangeFolder)
        }
    }
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .clickable(role = Role.Checkbox) { alwaysAccept = !alwaysAccept }
                .padding(vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(
            checked = alwaysAccept,
            onCheckedChange = null,
            colors =
                CheckboxDefaults.colors(
                    checkedColor = t.accentStrong,
                    checkmarkColor = t.surfaceRaised,
                    uncheckedColor = t.borderStrong,
                ),
        )
        Spacer(Modifier.width(6.dp))
        Text(
            text = copy.alwaysAcceptFromPeerLabel,
            style = MaterialTheme.typography.bodySmall,
            color = t.text,
            modifier = Modifier.weight(1f),
        )
        if (customFolder == null) {
            QuietButton(text = copy.chooseFolderLabel, onClick = onChangeFolder)
        }
    }
    Spacer(Modifier.height(10.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
        SecondaryButton(text = copy.rejectLabel, onClick = onReject, modifier = Modifier.weight(1f))
        PrimaryButton(text = copy.acceptLabel, onClick = { onAccept(alwaysAccept) }, modifier = Modifier.weight(1f))
    }
}

internal const val CONTENT_URI_PREFIX = "content://"

private fun statusTone(status: TransferStatus): Tone =
    when (status) {
        TransferStatus.COMPLETED -> Tone.SUCCESS
        TransferStatus.FAILED -> Tone.DANGER
        TransferStatus.REJECTED, TransferStatus.CANCELLED -> Tone.MUTED
        TransferStatus.SAVING, TransferStatus.RECONNECTING, TransferStatus.PAUSED -> Tone.WARNING
        else -> Tone.ACCENT
    }

