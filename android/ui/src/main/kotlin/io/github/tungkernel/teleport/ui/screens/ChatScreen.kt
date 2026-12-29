package io.github.tungkernel.teleport.ui.screens

import android.content.Context
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.ui.ChatTimelineItem
import io.github.tungkernel.teleport.ui.FileKind
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.TransferRateEstimator
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.clockText
import io.github.tungkernel.teleport.ui.components.ConnectByIpDialog
import io.github.tungkernel.teleport.ui.components.DeviceAvatar
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.ImagePreviewDialog
import io.github.tungkernel.teleport.ui.components.NoticeBanner
import io.github.tungkernel.teleport.ui.components.PhotoBatchAlbumDialog
import io.github.tungkernel.teleport.ui.components.PreviewImageItem
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.StagedAttachment
import io.github.tungkernel.teleport.ui.components.ThumbnailCache
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.components.TransferFilesSheet
import io.github.tungkernel.teleport.ui.components.resolveStagedAttachment
import io.github.tungkernel.teleport.ui.components.resolveStagedTree
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.filterChatTimeline
import io.github.tungkernel.teleport.ui.formatByteSize
import io.github.tungkernel.teleport.ui.hasActiveTransfer
import io.github.tungkernel.teleport.ui.mergeChatTimeline
import io.github.tungkernel.teleport.ui.needsSeparator
import io.github.tungkernel.teleport.ui.presenceLine
import io.github.tungkernel.teleport.ui.separatorText
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.Calendar
import java.util.Locale

internal fun resolveFileIndexForExported(
    snapshot: TransferSnapshot,
    exp: ExportedFile,
    fallbackIndex: Int,
): Int {
    if (snapshot.files.isEmpty()) return fallbackIndex
    val stripped = exp.relPath.substringAfter('/', exp.relPath)
    val idx =
        snapshot.files.indexOfFirst {
            it.relPath == exp.relPath ||
                it.relPath == stripped ||
                exp.relPath.endsWith("/${it.relPath}") ||
                it.name == exp.displayName
        }
    return if (idx >= 0) idx else fallbackIndex
}

private val DECODABLE_IMAGE_EXT = setOf("jpg", "jpeg", "png", "webp", "gif", "bmp", "heic", "heif", "avif")

internal fun isVisualMediaKind(name: String): Boolean {
    val kind = fileKindFor(name, 1)
    if (kind == FileKind.VIDEO) return true
    if (kind != FileKind.IMAGE) return false
    val dot = name.lastIndexOf('.')
    val ext = if (dot >= 0) name.substring(dot + 1).lowercase(Locale.ROOT) else ""
    return ext in DECODABLE_IMAGE_EXT
}

internal fun resolveSnapshotVisualMedia(
    snapshot: TransferSnapshot,
    liveSentUris: List<String>,
    indexedDiskUris: Map<Int, String>,
): List<PreviewImageItem> {
    val exportedMedia =
        snapshot.exportedFiles.mapIndexedNotNull { idx, exp ->
            if (!isPreviewableUri(exp.location) || !isVisualMediaKind(exp.displayName)) return@mapIndexedNotNull null
            val fileIdx = resolveFileIndexForExported(snapshot, exp, idx)
            PreviewImageItem(
                exp.location,
                exp.displayName,
                exp,
                snapshot.transferId,
                fileIdx,
                isVideo = fileKindFor(exp.displayName, 1) == FileKind.VIDEO,
            )
        }
    if (exportedMedia.isNotEmpty()) return exportedMedia
    val indexedSource: List<Pair<Int, String>> =
        if (liveSentUris.isNotEmpty()) {
            liveSentUris.mapIndexed { idx, uri -> idx to uri }
        } else {
            indexedDiskUris.toSortedMap().entries.map { it.key to it.value }
        }
    return indexedSource.mapNotNull { (origIdx, uri) ->
        val name = snapshot.files.getOrNull(origIdx)?.name ?: snapshot.currentFileName
        if (!isPreviewableUri(uri) || !isVisualMediaKind(name)) return@mapNotNull null
        PreviewImageItem(
            uri,
            name,
            null,
            snapshot.transferId,
            origIdx,
            isVideo = fileKindFor(name, 1) == FileKind.VIDEO,
        )
    }
}

internal fun collectChatImageGallery(
    transfers: List<TransferSnapshot>,
    sentImageUris: Map<String, List<String>>,
): List<PreviewImageItem> {
    val gallery = ArrayList<PreviewImageItem>()
    for (snapshot in transfers.sortedBy { it.timestampMs }) {
        val liveSent = sentImageUris[snapshot.transferId].orEmpty()
        val diskMap =
            if (liveSent.isEmpty()) {
                ThumbnailCache.getCachedTransferThumbnailsIndexedSync(snapshot.transferId)
            } else {
                emptyMap()
            }
        gallery.addAll(resolveSnapshotVisualMedia(snapshot, liveSent, diskMap))
    }
    return gallery
}

internal fun findGalleryStartIndex(
    gallery: List<PreviewImageItem>,
    target: PreviewImageItem,
): Int {
    val exact =
        gallery.indexOfFirst {
            it.transferId == target.transferId && it.uriString == target.uriString
        }
    if (exact >= 0) {
        return exact
    }
    val byUri = gallery.indexOfFirst { it.uriString == target.uriString }
    return if (byUri >= 0) byUri else 0
}

/** Cuộc trò chuyện với một máy đã ghép đôi: tin nhắn `chat_text`, truyền file/ảnh, tìm kiếm và gửi nhanh clipboard. */
@Composable
fun ChatScreen(
    peer: PeerStatus,
    os: String?,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    sentImageUris: Map<String, List<String>>,
    settings: AppSettings,
    copy: UiCopy,
    displayName: String = peer.name,
    openSearchRequested: Boolean = false,
    onConsumeSearch: () -> Unit = {},
    modifier: Modifier = Modifier,
    onBack: (() -> Unit)?,
    onOpenInfo: () -> Unit,
    onSendChat: (String) -> Unit,
    onDeleteChat: (String) -> Unit = {},
    onDeleteTransfer: (String) -> Unit = {},
    onDeleteTransferItem: (String, Int, String?) -> Unit = { _, _, _ -> },
    onSendUris: (List<Uri>) -> Unit,
    onSendTreeUri: (Uri) -> Unit,
    onCreateCameraTarget: () -> Pair<File, Uri>? = { null },
    onCameraError: () -> Unit = {},
    onCameraPermissionDenied: () -> Unit = {},
    onPushClipboard: () -> Unit = {},
    onAcceptTransfer: (transferId: String, alwaysAcceptFromPeer: Boolean) -> Unit,
    onRejectTransfer: (String) -> Unit,
    onCancelTransfer: (String) -> Unit,
    onPauseTransfer: (String) -> Unit = {},
    onResumeTransfer: (String) -> Unit = {},
    onResendTransfer: (String) -> Unit,
    canResendTransfer: (String) -> Boolean,
    onOpenExportedFile: (ExportedFile) -> Unit,
    onShareExportedFile: (ExportedFile) -> Unit,
    onChangeReceiveFolder: (Uri) -> Unit,
    onReconnect: () -> Unit,
    onConnectByIp: (ip: String, port: Int) -> Unit,
    onInvalidAddress: () -> Unit,
    onCopiedText: () -> Unit,
    onClipboardEmpty: () -> Unit,
) {
    val context = LocalContext.current
    val stagingScope = rememberCoroutineScope()
    var inputText by rememberSaveable(peer.deviceId) { mutableStateOf("") }
    var stagedAttachments by remember(peer.deviceId) { mutableStateOf<List<StagedAttachment>>(emptyList()) }
    var searchOpen by rememberSaveable(peer.deviceId) { mutableStateOf(false) }
    var searchQuery by rememberSaveable(peer.deviceId) { mutableStateOf("") }
    var showConnectIp by remember { mutableStateOf(false) }
    var filesSheetSnapshot by remember { mutableStateOf<TransferSnapshot?>(null) }
    var previewImage by remember { mutableStateOf<PreviewImageItem?>(null) }
    val folderLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { it?.let(onChangeReceiveFolder) }
    LaunchedEffect(openSearchRequested) {
        if (openSearchRequested) searchOpen = true.also { onConsumeSearch() }
    }
    ChatScreenScaffold(
        peer, displayName, peer.os ?: os, !peer.online && peer.address != null && peer.port != null,
        messages, transfers, sentImageUris, inputText, stagedAttachments, searchOpen, searchQuery,
        settings, copy, modifier, onBack,
        onToggleSearch = { searchOpen = (!searchOpen).also { if (!it) searchQuery = "" } },
        onSearchQueryChange = { searchQuery = it },
        onCloseSearch = { searchOpen = false.also { searchQuery = "" } },
        onInputChange = { inputText = it },
        onSendAction = {
            val res = flushComposerBatch(stagedAttachments, inputText, onSendUris, onSendTreeUri, onSendChat)
            stagedAttachments = res.first
            inputText = res.second
        },
        onStageUris = { u, img ->
            stageUrisAsync(stagingScope, context, stagedAttachments, u, img) { stagedAttachments = it }
        },
        onRemoveStaged = { target -> stagedAttachments = stagedAttachments.filterNot { it.uri == target } },
        onStageTreeUri = { uri -> stagedAttachments = appendStagedTree(stagedAttachments, uri) },
        onCreateCameraTarget, onCameraError, onCameraPermissionDenied, onPushClipboard,
        onAcceptTransfer, onRejectTransfer, onCancelTransfer, onPauseTransfer, onResumeTransfer,
        onResendTransfer, canResendTransfer, onOpenExportedFile, onShareExportedFile,
        onViewAllFiles = { filesSheetSnapshot = it },
        onPreviewImage = { previewImage = it },
        onChangeFolder = { folderLauncher.launch(null) },
        onReconnect,
        onOpenConnectIp = { showConnectIp = true },
        onOpenInfo, onDeleteChat, onDeleteTransfer, onCopiedText, onClipboardEmpty,
    )
    ChatOverlays(
        peer, transfers, sentImageUris, filesSheetSnapshot, previewImage, showConnectIp, settings.language, copy,
        onDismissFilesSheet = { filesSheetSnapshot = null },
        onPreviewImage = { previewImage = it.also { filesSheetSnapshot = null } },
        onDismissPreview = { previewImage = null },
        onDismissConnectIp = { showConnectIp = false },
        onOpenExportedFile, onShareExportedFile, onDeleteTransferItem, onConnectByIp, onInvalidAddress,
    )
}

private fun stageUrisAsync(
    scope: CoroutineScope,
    context: Context,
    current: List<StagedAttachment>,
    uris: List<Uri>,
    forceImage: Boolean,
    onMerged: (List<StagedAttachment>) -> Unit,
) {
    val existing = current.mapTo(mutableSetOf()) { it.uri.toString() }
    val newUris = uris.filter { existing.add(it.toString()) }
    if (newUris.isEmpty()) return
    scope.launch {
        val additions =
            withContext(Dispatchers.IO) {
                newUris.map { resolveStagedAttachment(context, it, forceImage = forceImage) }
            }
        onMerged(mergeStagedUris(current, additions))
    }
}

private fun flushComposerBatch(
    staged: List<StagedAttachment>,
    text: String,
    onSendUris: (List<Uri>) -> Unit,
    onSendTreeUri: (Uri) -> Unit,
    onSendChat: (String) -> Unit,
): Pair<List<StagedAttachment>, String> {
    val fileUris = staged.filterNot { it.isTree }.map { it.uri }
    if (fileUris.isNotEmpty()) {
        onSendUris(fileUris)
    }
    staged.filter { it.isTree }.forEach { onSendTreeUri(it.uri) }
    val nextText = if (text.isNotBlank()) "".also { onSendChat(text) } else text
    return emptyList<StagedAttachment>() to nextText
}

private fun mergeStagedUris(
    current: List<StagedAttachment>,
    additions: List<StagedAttachment>,
): List<StagedAttachment> {
    val existing = current.mapTo(mutableSetOf()) { it.uri.toString() }
    val unique = additions.filter { existing.add(it.uri.toString()) }
    return if (unique.isEmpty()) current else current + unique
}

private fun appendStagedTree(
    current: List<StagedAttachment>,
    uri: Uri,
): List<StagedAttachment> {
    if (current.any { it.uri == uri }) return current
    return current + resolveStagedTree(uri)
}

@Composable
private fun ChatScreenScaffold(
    peer: PeerStatus,
    displayName: String,
    os: String?,
    canReconnect: Boolean,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    sentImageUris: Map<String, List<String>>,
    inputText: String,
    stagedAttachments: List<StagedAttachment>,
    searchOpen: Boolean,
    searchQuery: String,
    settings: AppSettings,
    copy: UiCopy,
    modifier: Modifier,
    onBack: (() -> Unit)?,
    onToggleSearch: () -> Unit,
    onSearchQueryChange: (String) -> Unit,
    onCloseSearch: () -> Unit,
    onInputChange: (String) -> Unit,
    onSendAction: () -> Unit,
    onStageUris: (List<Uri>, Boolean) -> Unit,
    onRemoveStaged: (Uri) -> Unit,
    onStageTreeUri: (Uri) -> Unit,
    onCreateCameraTarget: () -> Pair<File, Uri>?,
    onCameraError: () -> Unit,
    onCameraPermissionDenied: () -> Unit,
    onPushClipboard: () -> Unit,
    onAcceptTransfer: (String, Boolean) -> Unit,
    onRejectTransfer: (String) -> Unit,
    onCancelTransfer: (String) -> Unit,
    onPauseTransfer: (String) -> Unit,
    onResumeTransfer: (String) -> Unit,
    onResendTransfer: (String) -> Unit,
    canResendTransfer: (String) -> Boolean,
    onOpenExportedFile: (ExportedFile) -> Unit,
    onShareExportedFile: (ExportedFile) -> Unit,
    onViewAllFiles: (TransferSnapshot) -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onChangeFolder: () -> Unit,
    onReconnect: () -> Unit,
    onOpenConnectIp: () -> Unit,
    onOpenInfo: () -> Unit,
    onDeleteChat: (String) -> Unit,
    onDeleteTransfer: (String) -> Unit,
    onCopiedText: () -> Unit,
    onClipboardEmpty: () -> Unit,
) {
    Column(modifier = modifier.background(Teleport.tokens.surface).imePadding()) {
        ChatScreenTopBar(peer, displayName, os, copy, onBack, onToggleSearch, onOpenInfo)
        if (searchOpen) {
            ChatSearchBar(searchQuery, copy.searchChatHint, copy.closeLabel, onSearchQueryChange, onCloseSearch)
        }
        key(peer.deviceId) {
            ChatTimeline(
                peerOs = os,
                messages = messages,
                transfers = transfers,
                sentImageUris = sentImageUris,
                searchQuery = searchQuery,
                settings = settings,
                copy = copy,
                modifier = Modifier.weight(1f),
                onAccept = onAcceptTransfer,
                onReject = onRejectTransfer,
                onCancel = onCancelTransfer,
                onPause = onPauseTransfer,
                onResume = onResumeTransfer,
                onResend = onResendTransfer,
                canResend = canResendTransfer,
                onOpenFile = onOpenExportedFile,
                onShareFile = onShareExportedFile,
                onViewAllFiles = onViewAllFiles,
                onPreviewImage = onPreviewImage,
                onChangeFolder = onChangeFolder,
                onDeleteChat = onDeleteChat,
                onDeleteTransfer = onDeleteTransfer,
                onCopiedText = onCopiedText,
            )
        }
        if (!peer.online) {
            OfflineNoticeBanner(canReconnect, copy, onReconnect, onOpenConnectIp)
        }
        ChatComposer(
            text = inputText,
            stagedAttachments = stagedAttachments,
            accentColor = settings.accentColor,
            copy = copy,
            enabled = true,
            onTextChange = onInputChange,
            onSend = onSendAction,
            onStageUris = onStageUris,
            onRemoveStaged = onRemoveStaged,
            onStageTreeUri = onStageTreeUri,
            onCreateCameraTarget = onCreateCameraTarget,
            onCameraError = onCameraError,
            onCameraPermissionDenied = onCameraPermissionDenied,
            onPushClipboard = onPushClipboard,
            onClipboardEmpty = onClipboardEmpty,
        )
    }
}

@Composable
private fun ChatScreenTopBar(
    peer: PeerStatus,
    displayName: String,
    os: String?,
    copy: UiCopy,
    onBack: (() -> Unit)?,
    onToggleSearch: () -> Unit,
    onOpenInfo: () -> Unit,
) {
    val t = Teleport.tokens
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .background(t.surface)
                .statusBarsPadding()
                .padding(horizontal = 8.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (onBack != null) {
            IconAction(icon = R.drawable.ic_chevron_left, contentDescription = copy.backLabel, onClick = onBack)
        }
        DeviceAvatar(os = os, online = peer.online, size = 34.dp)
        Spacer(Modifier.width(10.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = displayName,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                color = t.text,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = presenceLine(peer.online, os, null, copy),
                style = MaterialTheme.typography.labelSmall,
                color = t.textMuted,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        IconAction(icon = R.drawable.ic_search, contentDescription = copy.searchChatHint, onClick = onToggleSearch)
        IconAction(icon = R.drawable.ic_info, contentDescription = copy.deviceInfoLabel, onClick = onOpenInfo)
    }
}

@Composable
private fun ChatOverlays(
    peer: PeerStatus,
    transfers: List<TransferSnapshot>,
    sentImageUris: Map<String, List<String>>,
    filesSheetSnapshot: TransferSnapshot?,
    previewImage: PreviewImageItem?,
    showConnectIp: Boolean,
    language: String,
    copy: UiCopy,
    onDismissFilesSheet: () -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onDismissPreview: () -> Unit,
    onDismissConnectIp: () -> Unit,
    onOpenExportedFile: (ExportedFile) -> Unit,
    onShareExportedFile: (ExportedFile) -> Unit,
    onDeleteTransferItem: (String, Int, String?) -> Unit,
    onConnectByIp: (String, Int) -> Unit,
    onInvalidAddress: () -> Unit,
) {
    filesSheetSnapshot?.let { snap ->
        val liveSnap = transfers.firstOrNull { it.transferId == snap.transferId }
        if (liveSnap == null) {
            LaunchedEffect(snap.transferId) { onDismissFilesSheet() }
        } else {
            val deletable = isTransferDeletable(liveSnap.status)
            val sheetSentUris =
                sentImageUris[liveSnap.transferId].orEmpty().ifEmpty {
                    ThumbnailCache.getCachedTransferThumbnailsSync(liveSnap.transferId)
                }
            TransferFilesSheet(
                snapshot = liveSnap,
                language = language,
                copy = copy,
                onDismiss = onDismissFilesSheet,
                onOpenFile = onOpenExportedFile,
                onShareFile = onShareExportedFile,
                onPreviewImage = onPreviewImage,
                onDeleteFile =
                    if (deletable) {
                        { idx, loc -> onDeleteTransferItem(liveSnap.transferId, idx, loc) }
                    } else {
                        null
                    },
                sentUris = sheetSentUris,
            )
        }
    }
    previewImage?.let { img ->
        ChatPreviewOverlayHost(
            img = img,
            transfers = transfers,
            sentImageUris = sentImageUris,
            language = language,
            copy = copy,
            onDismiss = onDismissPreview,
            onOpenExportedFile = onOpenExportedFile,
            onShareExportedFile = onShareExportedFile,
            onDeleteTransferItem = onDeleteTransferItem,
        )
    }
    if (showConnectIp) {
        val initial =
            if (!peer.address.isNullOrBlank() && peer.port != null) {
                "${peer.address}:${peer.port}"
            } else {
                peer.address.orEmpty()
            }
        ConnectByIpDialog(
            peerName = peer.name,
            initialAddress = initial,
            copy = copy,
            onDismiss = onDismissConnectIp,
            onConnect = onConnectByIp,
            onInvalidAddress = onInvalidAddress,
        )
    }
}

@Composable
private fun ChatPreviewOverlayHost(
    img: PreviewImageItem,
    transfers: List<TransferSnapshot>,
    sentImageUris: Map<String, List<String>>,
    language: String,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenExportedFile: (ExportedFile) -> Unit,
    onShareExportedFile: (ExportedFile) -> Unit,
    onDeleteTransferItem: (String, Int, String?) -> Unit,
) {
    val gallery = remember(transfers, sentImageUris) { collectChatImageGallery(transfers, sentImageUris) }
    val batchItems =
        remember(gallery, img) {
            if (img.openAsAlbum && img.transferId.isNotBlank()) {
                gallery.filter { it.transferId == img.transferId }
            } else {
                emptyList()
            }
        }
    val onOpenCurrent: (PreviewImageItem) -> Unit = { current ->
        val exp = current.exported ?: ExportedFile(current.displayName, current.displayName, current.uriString)
        onOpenExportedFile(exp)
    }
    val onShareCurrent: (PreviewImageItem) -> Unit = { current ->
        val exp = current.exported ?: ExportedFile(current.displayName, current.displayName, current.uriString)
        onShareExportedFile(exp)
    }
    val deleteFromOverlay: (PreviewImageItem, Int) -> Unit = { current, currentCount ->
        if (current.transferId.isNotBlank()) {
            onDeleteTransferItem(current.transferId, current.indexInTransfer, current.uriString)
            if (currentCount <= 1) onDismiss()
        }
    }
    if (batchItems.size >= 2) {
        val snap = transfers.firstOrNull { it.transferId == img.transferId }
        val subtitle = snap?.let { formatByteSize(it.totalBytes, language) }.orEmpty()
        PhotoBatchAlbumDialog(
            items = batchItems,
            subtitle = subtitle,
            copy = copy,
            onDismiss = onDismiss,
            onOpenExternal = onOpenCurrent,
            onShare = onShareCurrent,
            onDeleteItem = { item -> deleteFromOverlay(item, batchItems.size) },
        )
    } else {
        if (gallery.isEmpty() && img.openAsAlbum) {
            LaunchedEffect(img.transferId) { onDismiss() }
            return
        }
        val items = if (gallery.isNotEmpty()) gallery else listOf(img)
        val initialIndex = remember(items, img) { findGalleryStartIndex(items, img) }
        ImagePreviewDialog(
            items = items,
            initialIndex = initialIndex,
            copy = copy,
            onDismiss = onDismiss,
            onOpenExternal = onOpenCurrent,
            onShare = onShareCurrent,
            onDelete = { item -> deleteFromOverlay(item, items.size) },
        )
    }
}

@Composable
private fun ChatSearchBar(
    query: String,
    hint: String,
    closeLabel: String,
    onQueryChange: (String) -> Unit,
    onClose: () -> Unit,
) {
    val t = Teleport.tokens
    val focusRequester = remember { FocusRequester() }
    LaunchedEffect(Unit) { focusRequester.requestFocus() }
    Column(modifier = Modifier.fillMaxWidth().background(t.sidebar)) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val shape = RoundedCornerShape(TeleportDimens.MobileRadiusPill)
            BasicTextField(
                value = query,
                onValueChange = onQueryChange,
                singleLine = true,
                textStyle = MaterialTheme.typography.bodyMedium.copy(color = t.text),
                cursorBrush = SolidColor(t.accentStrong),
                modifier =
                    Modifier
                        .weight(1f)
                        .heightIn(min = 40.dp)
                        .focusRequester(focusRequester)
                        .clip(shape)
                        .background(t.surfaceRaised)
                        .border(TeleportDimens.Hairline, t.borderStrong, shape)
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                decorationBox = { inner ->
                    Box {
                        if (query.isEmpty()) {
                            Text(text = hint, style = MaterialTheme.typography.bodyMedium, color = t.textMuted)
                        }
                        inner()
                    }
                },
            )
            Spacer(Modifier.width(4.dp))
            IconAction(icon = R.drawable.ic_dismiss, contentDescription = closeLabel, onClick = onClose)
        }
        HorizontalDivider(color = t.border)
    }
}

@Composable
private fun OfflineNoticeBanner(
    canReconnect: Boolean,
    copy: UiCopy,
    onReconnect: () -> Unit,
    onConnectByIp: () -> Unit,
) {
    NoticeBanner(
        text = copy.queuedOfflineHint,
        tone = Tone.WARNING,
        icon = R.drawable.ic_plug_disconnected,
        modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
        action = {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (canReconnect) {
                    QuietButton(text = copy.reconnectLabel, onClick = onReconnect)
                } else {
                    QuietButton(text = copy.connectByIpLabel.trimEnd('…'), onClick = onConnectByIp)
                }
            }
        },
    )
}

private const val DAY_BUCKET_MS = 86_400_000L

private data class TimelineDisplayRow(
    val item: ChatTimelineItem,
    val separator: String?,
)

private fun buildTimelineDisplayRows(
    timeline: List<ChatTimelineItem>,
    nowMs: Long,
    copy: UiCopy,
): List<TimelineDisplayRow> {
    var prevTs: Long? = null
    return timeline.map { item ->
        val ts = item.timestampMs
        val sep =
            if (ts > 0L && needsSeparator(prevTs, ts)) {
                separatorText(ts, nowMs, copy)
            } else {
                null
            }
        if (ts > 0L) prevTs = ts
        TimelineDisplayRow(item = item, separator = sep)
    }
}

private const val CONTENT_TYPE_TEXT_IN = 0
private const val CONTENT_TYPE_TEXT_OUT = 1
private const val CONTENT_TYPE_TRANSFER_IN = 2
private const val CONTENT_TYPE_TRANSFER_OUT = 3

private fun timelineContentType(item: ChatTimelineItem): Int =
    when (item) {
        is ChatTimelineItem.Message -> if (item.entry.outgoing) CONTENT_TYPE_TEXT_OUT else CONTENT_TYPE_TEXT_IN
        is ChatTimelineItem.Transfer ->
            if (item.snapshot.direction == Direction.SEND) CONTENT_TYPE_TRANSFER_OUT else CONTENT_TYPE_TRANSFER_IN
    }

@Composable
private fun ChatTimeline(
    peerOs: String?,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    sentImageUris: Map<String, List<String>>,
    searchQuery: String,
    settings: AppSettings,
    copy: UiCopy,
    modifier: Modifier,
    onAccept: (String, Boolean) -> Unit,
    onReject: (String) -> Unit,
    onCancel: (String) -> Unit,
    onPause: (String) -> Unit,
    onResume: (String) -> Unit,
    onResend: (String) -> Unit,
    canResend: (String) -> Boolean,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: (TransferSnapshot) -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onChangeFolder: () -> Unit,
    onDeleteChat: (String) -> Unit,
    onDeleteTransfer: (String) -> Unit,
    onCopiedText: () -> Unit,
) {
    val context = LocalContext.current
    var thumbIndexReady by remember { mutableStateOf(ThumbnailCache.isIndexLoaded) }
    LaunchedEffect(Unit) {
        if (!ThumbnailCache.isIndexLoaded) {
            ThumbnailCache.preloadTransferIndex(context)
            thumbIndexReady = true
        }
    }
    val fullTimeline = remember(messages, transfers) { mergeChatTimeline(messages, transfers) }
    val timeline = remember(fullTimeline, searchQuery) { filterChatTimeline(fullTimeline, searchQuery) }
    if (timeline.isEmpty()) {
        val hint = if (searchQuery.isNotBlank()) copy.searchNoResults else copy.chatEmptyHint
        Box(modifier = modifier.fillMaxSize().padding(32.dp), contentAlignment = Alignment.Center) {
            ToneText(text = hint, tone = Tone.MUTED, textAlign = TextAlign.Center)
        }
        return
    }
    val estimator = remember { TransferRateEstimator() }
    val nowMs = rememberTransferTick(transfers, estimator)
    val dayBucket = nowMs / DAY_BUCKET_MS
    val displayRows = remember(timeline, dayBucket, copy) { buildTimelineDisplayRows(timeline, nowMs, copy) }
    val reversedRows = remember(displayRows) { displayRows.asReversed() }
    val listState = rememberLazyListState()
    Box(modifier = modifier.fillMaxSize()) {
        ChatTimelineList(
            peerOs = peerOs,
            rows = reversedRows,
            listState = listState,
            nowMs = nowMs,
            estimator = estimator,
            sentImageUris = sentImageUris,
            thumbIndexReady = thumbIndexReady,
            settings = settings,
            copy = copy,
            onAccept = onAccept,
            onReject = onReject,
            onCancel = onCancel,
            onPause = onPause,
            onResume = onResume,
            onResend = onResend,
            canResend = canResend,
            onOpenFile = onOpenFile,
            onShareFile = onShareFile,
            onViewAllFiles = onViewAllFiles,
            onPreviewImage = onPreviewImage,
            onChangeFolder = onChangeFolder,
            onDeleteChat = onDeleteChat,
            onDeleteTransfer = onDeleteTransfer,
            onCopiedText = onCopiedText,
        )
        ChatScrollOverlay(
            timeline = timeline,
            listState = listState,
            label = copy.scrollToBottomLabel,
            modifier = Modifier.align(Alignment.BottomEnd),
        )
    }
}

@Composable
private fun ChatScrollOverlay(
    timeline: List<ChatTimelineItem>,
    listState: androidx.compose.foundation.lazy.LazyListState,
    label: String,
    modifier: Modifier = Modifier,
) {
    val coroutineScope = rememberCoroutineScope()
    val isNearBottom by remember {
        derivedStateOf {
            listState.firstVisibleItemIndex <= 1
        }
    }
    val unseenBelow = rememberAutoScrollState(timeline, listState, isNearBottom)
    if (!isNearBottom && timeline.size > 3) {
        ScrollToBottomPill(
            unseenCount = unseenBelow.intValue,
            label = label,
            modifier = modifier.padding(16.dp),
            onClick = {
                unseenBelow.intValue = 0
                coroutineScope.launch { listState.animateScrollToItem(0) }
            },
        )
    }
}

@Composable
private fun ChatTimelineList(
    peerOs: String?,
    rows: List<TimelineDisplayRow>,
    listState: androidx.compose.foundation.lazy.LazyListState,
    nowMs: Long,
    estimator: TransferRateEstimator,
    sentImageUris: Map<String, List<String>>,
    thumbIndexReady: Boolean,
    settings: AppSettings,
    copy: UiCopy,
    onAccept: (String, Boolean) -> Unit,
    onReject: (String) -> Unit,
    onCancel: (String) -> Unit,
    onPause: (String) -> Unit,
    onResume: (String) -> Unit,
    onResend: (String) -> Unit,
    canResend: (String) -> Boolean,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: (TransferSnapshot) -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onChangeFolder: () -> Unit,
    onDeleteChat: (String) -> Unit,
    onDeleteTransfer: (String) -> Unit,
    onCopiedText: () -> Unit,
) {
    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        val bubbleMax = maxWidth * BUBBLE_WIDTH_RATIO
        LazyColumn(
            state = listState,
            reverseLayout = true,
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(horizontal = 14.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp, Alignment.Top),
        ) {
            items(
                items = rows,
                key = { row -> row.item.key },
                contentType = { row -> timelineContentType(row.item) },
            ) { row ->
                val itemNowMs =
                    if (row.item is ChatTimelineItem.Transfer && hasActiveTransfer(listOf(row.item.snapshot))) {
                        nowMs
                    } else {
                        0L
                    }
                TimelineRow(
                    peerOs, row, itemNowMs, estimator, sentImageUris, thumbIndexReady,
                    settings, copy, bubbleMax, onAccept, onReject, onCancel, onPause, onResume, onResend, canResend,
                    onOpenFile, onShareFile, onViewAllFiles, onPreviewImage, onChangeFolder,
                    onDeleteChat, onDeleteTransfer, onCopiedText,
                )
            }
        }
    }
}

@Composable
private fun rememberTransferTick(
    transfers: List<TransferSnapshot>,
    estimator: TransferRateEstimator,
): Long {
    var nowMs by remember { mutableLongStateOf(System.currentTimeMillis()) }
    val anyActive = hasActiveTransfer(transfers)
    LaunchedEffect(anyActive) {
        while (anyActive) {
            delay(TICK_MS)
            nowMs = System.currentTimeMillis()
        }
    }
    LaunchedEffect(transfers) {
        nowMs = System.currentTimeMillis()
        estimator.retain(transfers.filter { hasActiveTransfer(listOf(it)) }.map { it.transferId }.toSet())
    }
    return nowMs
}

@Composable
private fun rememberAutoScrollState(
    timeline: List<ChatTimelineItem>,
    listState: androidx.compose.foundation.lazy.LazyListState,
    isNearBottom: Boolean,
): androidx.compose.runtime.MutableIntState {
    val unseenBelow = remember { mutableIntStateOf(0) }
    var prevLastKey by remember { mutableStateOf(timeline.lastOrNull()?.key) }
    var prevSize by remember { mutableIntStateOf(timeline.size) }
    LaunchedEffect(timeline.lastOrNull()?.key, timeline.size) {
        val lastItem = timeline.lastOrNull()
        val lastKey = lastItem?.key
        val hasNewBottomItem = lastKey != null && lastKey != prevLastKey && timeline.size >= prevSize
        if (hasNewBottomItem) {
            val isOwn = isOutgoingTimelineItem(lastItem)
            if (isNearBottom || isOwn) {
                listState.animateScrollToItem(0)
                unseenBelow.intValue = 0
            } else if (timeline.size > prevSize) {
                unseenBelow.intValue += (timeline.size - prevSize)
            }
        }
        prevLastKey = lastKey
        prevSize = timeline.size
    }
    LaunchedEffect(isNearBottom) {
        if (isNearBottom) unseenBelow.intValue = 0
    }
    return unseenBelow
}

private fun isOutgoingTimelineItem(item: ChatTimelineItem?): Boolean =
    when (item) {
        is ChatTimelineItem.Message -> item.entry.outgoing
        is ChatTimelineItem.Transfer -> item.snapshot.direction == Direction.SEND
        null -> false
    }

@Composable
private fun ScrollToBottomPill(
    unseenCount: Int,
    label: String,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    val borderCol = if (unseenCount > 0) t.accentStrong else t.borderStrong
    Surface(
        onClick = onClick,
        modifier = modifier,
        shape = CircleShape,
        color = if (unseenCount > 0) t.accent else t.surfaceRaised,
        contentColor = if (unseenCount > 0) t.accentText else t.text,
        border = androidx.compose.foundation.BorderStroke(1.dp, borderCol),
        shadowElevation = 2.dp,
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(
                painter = painterResource(R.drawable.ic_arrow_down),
                contentDescription = label,
                modifier = Modifier.size(16.dp),
            )
            if (unseenCount > 0) {
                Spacer(Modifier.width(6.dp))
                Text(
                    text = "$label ($unseenCount)",
                    style = MaterialTheme.typography.labelMedium,
                )
            }
        }
    }
}

@Composable
private fun TimelineRow(
    peerOs: String?,
    row: TimelineDisplayRow,
    nowMs: Long,
    estimator: TransferRateEstimator,
    sentImageUris: Map<String, List<String>>,
    thumbIndexReady: Boolean,
    settings: AppSettings,
    copy: UiCopy,
    maxWidth: Dp,
    onAccept: (String, Boolean) -> Unit,
    onReject: (String) -> Unit,
    onCancel: (String) -> Unit,
    onPause: (String) -> Unit,
    onResume: (String) -> Unit,
    onResend: (String) -> Unit,
    canResend: (String) -> Boolean,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: (TransferSnapshot) -> Unit,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onChangeFolder: () -> Unit,
    onDeleteChat: (String) -> Unit,
    onDeleteTransfer: (String) -> Unit,
    onCopiedText: () -> Unit,
) {
    val item = row.item
    Column {
        if (row.separator != null) {
            Text(
                text = row.separator,
                style = MaterialTheme.typography.bodySmall,
                color = Teleport.tokens.textMuted,
                modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp),
                textAlign = TextAlign.Center,
            )
        }
        when (item) {
            is ChatTimelineItem.Message ->
                TextBubble(
                    entry = item.entry,
                    peerOs = peerOs,
                    accentColor = settings.accentColor,
                    maxWidth = maxWidth,
                    copy = copy,
                    onDelete = { onDeleteChat(item.entry.msgId) },
                    onCopied = onCopiedText,
                )
            is ChatTimelineItem.Transfer -> {
                val s = item.snapshot
                val active = s.status == TransferStatus.TRANSFERRING
                val rate = if (active) estimator.update(s.transferId, s.completedBytes, nowMs) else 0.0
                val eta = if (active) estimator.etaSeconds(s.transferId, s.totalBytes - s.completedBytes) else null
                TransferBubble(
                    snapshot = s,
                    sentImageUris = sentImageUris[s.transferId].orEmpty(),
                    thumbIndexReady = thumbIndexReady,
                    rate = rate,
                    eta = eta,
                    settings = settings,
                    copy = copy,
                    maxWidth = maxWidth,
                    canResend = canResend(s.transferId),
                    onAccept = { always -> onAccept(s.transferId, always) },
                    onReject = { onReject(s.transferId) },
                    onCancel = { onCancel(s.transferId) },
                    onPause = { onPause(s.transferId) },
                    onResume = { onResume(s.transferId) },
                    onResend = { onResend(s.transferId) },
                    onOpenFile = onOpenFile,
                    onShareFile = onShareFile,
                    onViewAllFiles = { onViewAllFiles(s) },
                    onPreviewImage = onPreviewImage,
                    onChangeFolder = onChangeFolder,
                    onDeleteTransfer = { onDeleteTransfer(s.transferId) },
                )
            }
        }
    }
}

private const val TICK_MS = 1000L
private const val BUBBLE_WIDTH_RATIO = 0.84f
private val URL_REGEX = Regex("""https?://[^\s<>()]+""")

/** Hình bong bóng truyền file bo mềm hiện đại (20 dp, đuôi 8 dp), đồng bộ với bong bóng tin nhắn dạng viên thuốc. */
internal fun bubbleShape(outgoing: Boolean): RoundedCornerShape {
    val r = TeleportDimens.MobileRadiusBubble
    val tail = TeleportDimens.MobileRadiusBubbleTail
    return if (outgoing) {
        RoundedCornerShape(topStart = r, topEnd = r, bottomEnd = tail, bottomStart = r)
    } else {
        RoundedCornerShape(topStart = r, topEnd = r, bottomEnd = r, bottomStart = tail)
    }
}

private const val MAX_COLLAPSED_MESSAGE_LINES = 12
private val PILL_BUBBLE_SHAPE = RoundedCornerShape(20.dp)

private data class TextBubblePalette(
    val bg: Color,
    val text: Color,
    val link: Color,
    val showBorder: Boolean,
)

@Composable
private fun resolveTextBubblePalette(
    outgoing: Boolean,
    accentColor: String,
): TextBubblePalette {
    val t = Teleport.tokens
    val warmMonoOut = outgoing && t.isDark && accentColor == AppSettings.ACCENT_GRAPHITE
    return TextBubblePalette(
        bg =
            when {
                warmMonoOut -> t.text
                outgoing -> t.bubbleOut
                else -> t.bubbleIn
            },
        text = if (warmMonoOut) t.surface else t.text,
        link = if (warmMonoOut) t.surface.copy(alpha = 0.78f) else t.accentText,
        showBorder = !outgoing && !t.isDark,
    )
}

internal fun fullTimestampLabel(
    timestampMs: Long,
    isEn: Boolean,
): String {
    if (timestampMs <= 0L) return ""
    val cal = Calendar.getInstance().apply { timeInMillis = timestampMs }
    val clock = clockText(timestampMs)
    val day = cal.get(Calendar.DAY_OF_MONTH)
    val month = cal.get(Calendar.MONTH) + 1
    val year = cal.get(Calendar.YEAR)
    return if (isEn) "$clock · $day/$month/$year" else "$clock · $day Tháng $month, $year"
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun TextBubble(
    entry: ChatEntry,
    peerOs: String?,
    accentColor: String,
    maxWidth: Dp,
    copy: UiCopy,
    onDelete: () -> Unit,
    onCopied: () -> Unit,
) {
    val clipboard = LocalClipboardManager.current
    val palette = resolveTextBubblePalette(entry.outgoing, accentColor)
    var showMeta by remember(entry.msgId) { mutableStateOf(false) }
    var showMenu by remember(entry.msgId) { mutableStateOf(false) }
    val copyAction = {
        clipboard.setText(AnnotatedString(entry.text))
        onCopied()
    }
    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = if (entry.outgoing) Alignment.End else Alignment.Start,
    ) {
        Row(
            verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (!entry.outgoing) {
                DeviceAvatar(os = peerOs, online = null, size = 28.dp)
            }
            Box {
                TextBubbleBody(
                    entry = entry,
                    palette = palette,
                    maxWidth = if (entry.outgoing) maxWidth else maxWidth - 36.dp,
                    copy = copy,
                    onTap = { showMeta = !showMeta },
                    onLongPress = { showMenu = true },
                )
                if (showMenu) {
                    MessageContextMenu(
                        expanded = true,
                        copy = copy,
                        onDismiss = { showMenu = false },
                        onCopy = {
                            showMenu = false
                            copyAction()
                        },
                        onDelete = {
                            showMenu = false
                            onDelete()
                        },
                    )
                }
            }
        }
        val queuedLabel = if (entry.status == ChatEntry.STATUS_QUEUED) copy.msgQueuedLabel else null
        if (showMeta || !queuedLabel.isNullOrBlank()) {
            TextBubbleMetaRow(
                outgoing = entry.outgoing,
                timestampText = fullTimestampLabel(entry.timestampMs, copy.isEnglish),
                queuedLabel = queuedLabel,
            )
        }
    }
}

@Composable
private fun MessageContextMenu(
    expanded: Boolean,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onCopy: () -> Unit,
    onDelete: () -> Unit,
) {
    val t = Teleport.tokens
    DropdownMenu(
        expanded = expanded,
        onDismissRequest = onDismiss,
        shape = RoundedCornerShape(TeleportDimens.MobileRadiusInner),
        containerColor = t.surfaceRaised,
        border = BorderStroke(TeleportDimens.Hairline, t.border),
        shadowElevation = 6.dp,
    ) {
        DropdownMenuItem(
            text = { Text(text = copy.copyLabel, style = MaterialTheme.typography.bodyMedium, color = t.text) },
            leadingIcon = {
                Icon(
                    painter = painterResource(R.drawable.ic_copy),
                    contentDescription = null,
                    tint = t.text,
                    modifier = Modifier.size(18.dp),
                )
            },
            onClick = onCopy,
        )
        HorizontalDivider(color = t.border, modifier = Modifier.padding(horizontal = 12.dp))
        DropdownMenuItem(
            text = {
                Text(text = copy.deleteMessageLabel, style = MaterialTheme.typography.bodyMedium, color = t.danger)
            },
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

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun TextBubbleBody(
    entry: ChatEntry,
    palette: TextBubblePalette,
    maxWidth: Dp,
    copy: UiCopy,
    onTap: () -> Unit,
    onLongPress: () -> Unit,
) {
    val t = Teleport.tokens
    var expanded by remember(entry.msgId) { mutableStateOf(false) }
    var hasOverflow by remember(entry.msgId) { mutableStateOf(false) }
    val interaction = remember { MutableInteractionSource() }
    Column(
        modifier =
            Modifier
                .widthIn(max = maxWidth)
                .background(palette.bg, PILL_BUBBLE_SHAPE)
                .then(
                    if (palette.showBorder) {
                        Modifier.border(TeleportDimens.Hairline, t.border, PILL_BUBBLE_SHAPE)
                    } else {
                        Modifier
                    },
                )
                .combinedClickable(
                    interactionSource = interaction,
                    indication = null,
                    onClickLabel = copy.copyLabel,
                    onLongClick = onLongPress,
                    onClick = onTap,
                )
                .padding(horizontal = 15.dp, vertical = 9.dp),
    ) {
        LinkableMessageText(
            text = entry.text,
            textColor = palette.text,
            linkColor = palette.link,
            maxLines = if (expanded) Int.MAX_VALUE else MAX_COLLAPSED_MESSAGE_LINES,
            onOverflowDetected = { hasOverflow = true },
        )
        if (hasOverflow || expanded) {
            Text(
                text = if (expanded) copy.showLessLabel else copy.showMoreLabel,
                style = MaterialTheme.typography.labelMedium,
                fontWeight = FontWeight.SemiBold,
                color = palette.link,
                modifier =
                    Modifier
                        .padding(top = 4.dp)
                        .clickable(role = Role.Button) { expanded = !expanded },
            )
        }
    }
}

@Composable
private fun LinkableMessageText(
    text: String,
    textColor: Color = Teleport.tokens.text,
    linkColor: Color = Teleport.tokens.accentText,
    maxLines: Int = Int.MAX_VALUE,
    onOverflowDetected: () -> Unit = {},
) {
    val hasUrl =
        remember(text) {
            text.contains("http://", ignoreCase = true) || text.contains("https://", ignoreCase = true)
        }
    if (!hasUrl) {
        Text(
            text = text,
            style = MaterialTheme.typography.bodyLarge,
            color = textColor,
            maxLines = maxLines,
            overflow = TextOverflow.Ellipsis,
            onTextLayout = { layout ->
                if (layout.hasVisualOverflow) onOverflowDetected()
            },
        )
        return
    }
    val annotated = remember(text, linkColor) { buildLinkAnnotatedString(text, linkColor) }
    Text(
        text = annotated,
        style = MaterialTheme.typography.bodyLarge,
        color = textColor,
        maxLines = maxLines,
        overflow = TextOverflow.Ellipsis,
        onTextLayout = { layout ->
            if (layout.hasVisualOverflow) onOverflowDetected()
        },
    )
}

private fun buildLinkAnnotatedString(
    text: String,
    linkColor: Color,
): AnnotatedString =
    buildAnnotatedString {
        append(text)
        val linkStyle =
            TextLinkStyles(
                style = SpanStyle(color = linkColor, textDecoration = TextDecoration.Underline),
            )
        for (match in URL_REGEX.findAll(text)) {
            addLink(
                url = LinkAnnotation.Url(url = match.value, styles = linkStyle),
                start = match.range.first,
                end = match.range.last + 1,
            )
        }
    }

@Composable
private fun TextBubbleMetaRow(
    outgoing: Boolean,
    timestampText: String,
    queuedLabel: String?,
) {
    val t = Teleport.tokens
    Row(
        modifier = Modifier.padding(start = if (outgoing) 0.dp else 36.dp, top = 3.dp, end = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        if (timestampText.isNotBlank()) {
            Text(text = timestampText, style = MaterialTheme.typography.labelSmall, color = t.textMuted)
        }
        if (!queuedLabel.isNullOrBlank()) {
            ToneText(text = queuedLabel, tone = Tone.WARNING, style = MaterialTheme.typography.labelSmall)
        }
    }
}

