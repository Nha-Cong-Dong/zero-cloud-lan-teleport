package io.github.tungkernel.teleport.ui.screens

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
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
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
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
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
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
import androidx.compose.ui.draw.rotate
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
import androidx.core.content.ContextCompat
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferNoteKey
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.ui.ChatTimelineItem
import io.github.tungkernel.teleport.ui.FileKind
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.TransferRateEstimator
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.activeTransferDetail
import io.github.tungkernel.teleport.ui.clockText
import io.github.tungkernel.teleport.ui.components.AttachPickerSheet
import io.github.tungkernel.teleport.ui.components.AttachmentStagingTray
import io.github.tungkernel.teleport.ui.components.BubbleActionChip
import io.github.tungkernel.teleport.ui.components.BubbleIconAction
import io.github.tungkernel.teleport.ui.components.CleanMixedGridBubble
import io.github.tungkernel.teleport.ui.components.CleanPhotoBubble
import io.github.tungkernel.teleport.ui.components.CleanSingleFileBubble
import io.github.tungkernel.teleport.ui.components.CompactImageThumb
import io.github.tungkernel.teleport.ui.components.ConnectByIpDialog
import io.github.tungkernel.teleport.ui.components.DeviceAvatar
import io.github.tungkernel.teleport.ui.components.FileTypeBadgeIcon
import io.github.tungkernel.teleport.ui.components.GridTileItem
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.ImageMediaGrid
import io.github.tungkernel.teleport.ui.components.ImagePreviewDialog
import io.github.tungkernel.teleport.ui.components.NoticeBanner
import io.github.tungkernel.teleport.ui.components.PhotoBatchAlbumDialog
import io.github.tungkernel.teleport.ui.components.PhotoTransferOverlay
import io.github.tungkernel.teleport.ui.components.PreviewImageItem
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.StagedAttachment
import io.github.tungkernel.teleport.ui.components.TakePictureWithGrantContract
import io.github.tungkernel.teleport.ui.components.ThumbnailCache
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.components.TransferFilesSheet
import io.github.tungkernel.teleport.ui.components.extractClipboardPayload
import io.github.tungkernel.teleport.ui.components.resolveStagedAttachment
import io.github.tungkernel.teleport.ui.components.resolveStagedTree
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.filterChatTimeline
import io.github.tungkernel.teleport.ui.formatByteSize
import io.github.tungkernel.teleport.ui.formatFileCount
import io.github.tungkernel.teleport.ui.formatSafTreeLabel
import io.github.tungkernel.teleport.ui.hasActiveTransfer
import io.github.tungkernel.teleport.ui.mergeChatTimeline
import io.github.tungkernel.teleport.ui.needsSeparator
import io.github.tungkernel.teleport.ui.presenceLine
import io.github.tungkernel.teleport.ui.separatorText
import io.github.tungkernel.teleport.ui.shortenMiddle
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.transferStatusLine
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.Calendar
import java.util.Locale

private fun resolveFileIndexForExported(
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

private fun isVisualMediaKind(name: String): Boolean {
    val kind = fileKindFor(name, 1)
    if (kind == FileKind.VIDEO) return true
    if (kind != FileKind.IMAGE) return false
    val dot = name.lastIndexOf('.')
    val ext = if (dot >= 0) name.substring(dot + 1).lowercase(Locale.ROOT) else ""
    return ext in DECODABLE_IMAGE_EXT
}

private fun resolveSnapshotVisualMedia(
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
private fun bubbleShape(outgoing: Boolean): RoundedCornerShape {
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

private fun fullTimestampLabel(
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

/**
 * Thẻ một lượt truyền: biểu tượng theo loại file, thumbnail xem trước ảnh, tóm tắt nhiều file mở được danh sách,
 * thanh tiến độ, trạng thái có tông, lời mời nhận có “Đổi…” và “Luôn nhận từ thiết bị này”, giờ gửi/nhận.
 */
@Composable
private fun TransferBubble(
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

private val ERROR_TRANSFER_STATUSES =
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

private fun isTransferDeletable(status: TransferStatus): Boolean =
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

private fun isPreviewableUri(uri: String): Boolean = uri.startsWith(CONTENT_URI_PREFIX) || uri.startsWith("file://")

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

private const val CONTENT_URI_PREFIX = "content://"

private fun statusTone(status: TransferStatus): Tone =
    when (status) {
        TransferStatus.COMPLETED -> Tone.SUCCESS
        TransferStatus.FAILED -> Tone.DANGER
        TransferStatus.REJECTED, TransferStatus.CANCELLED -> Tone.MUTED
        TransferStatus.SAVING, TransferStatus.RECONNECTING, TransferStatus.PAUSED -> Tone.WARNING
        else -> Tone.ACCENT
    }

/**
 * Ô soạn trên Android: nút Ảnh/Video nhanh (Photo Picker), nút đính kèm (tệp/thư mục), nút dán từ bộ nhớ tạm,
 * ô nhập nhiều dòng và nút Gửi. Đệm `navigationBarsPadding()` trên nền thanh để tràn mép sạch.
 */
private class ChatAttachLaunchers(
    val launchCamera: () -> Unit,
    val launchPhotos: () -> Unit,
    val launchFiles: () -> Unit,
    val launchFolder: () -> Unit,
)

@Composable
private fun rememberChatAttachLaunchers(
    onStageUris: (List<Uri>, Boolean) -> Unit,
    onStageTreeUri: (Uri) -> Unit,
    onCreateCameraTarget: () -> Pair<File, Uri>?,
    onCameraError: () -> Unit,
    onCameraPermissionDenied: () -> Unit,
): ChatAttachLaunchers {
    val launchCamera =
        rememberCameraCaptureLauncher(
            onStagePhoto = { uri -> onStageUris(listOf(uri), true) },
            onCreateCameraTarget = onCreateCameraTarget,
            onCameraError = onCameraError,
            onCameraPermissionDenied = onCameraPermissionDenied,
        )
    val photoPicker =
        rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia()) { uris ->
            if (uris.isNotEmpty()) onStageUris(uris, false)
        }
    val filePicker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
            if (uris.isNotEmpty()) onStageUris(uris, false)
        }
    val folderPicker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onStageTreeUri(uri)
        }
    return ChatAttachLaunchers(
        launchCamera = launchCamera,
        launchPhotos = {
            photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo))
        },
        launchFiles = { filePicker.launch(arrayOf("*/*")) },
        launchFolder = { folderPicker.launch(null) },
    )
}

@Composable
private fun rememberCameraCaptureLauncher(
    onStagePhoto: (Uri) -> Unit,
    onCreateCameraTarget: () -> Pair<File, Uri>?,
    onCameraError: () -> Unit,
    onCameraPermissionDenied: () -> Unit,
): () -> Unit {
    val context = LocalContext.current
    var pendingCameraPath by rememberSaveable { mutableStateOf<String?>(null) }
    var pendingCameraUri by rememberSaveable { mutableStateOf<String?>(null) }
    val cameraLauncher =
        rememberLauncherForActivityResult(TakePictureWithGrantContract()) { captured ->
            val file = pendingCameraPath?.let(::File)
            val uri = pendingCameraUri?.let(Uri::parse)
            pendingCameraPath = null
            pendingCameraUri = null
            if (captured && file != null && uri != null && file.isFile && file.length() > 0L) {
                onStagePhoto(uri)
            } else if (file != null) {
                runCatching { file.delete() }
            }
        }
    val startCameraCapture = {
        val target = onCreateCameraTarget()
        if (target == null) {
            onCameraError()
        } else {
            pendingCameraPath = target.first.absolutePath
            pendingCameraUri = target.second.toString()
            runCatching { cameraLauncher.launch(target.second) }.onFailure {
                pendingCameraPath = null
                pendingCameraUri = null
                runCatching { target.first.delete() }
                onCameraError()
            }
        }
    }
    val permissionLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) startCameraCapture() else onCameraPermissionDenied()
        }
    return {
        val hasPerm =
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                PackageManager.PERMISSION_GRANTED
        if (hasPerm) startCameraCapture() else permissionLauncher.launch(Manifest.permission.CAMERA)
    }
}

@Composable
private fun ChatComposer(
    text: String,
    stagedAttachments: List<StagedAttachment>,
    accentColor: String,
    copy: UiCopy,
    enabled: Boolean,
    onTextChange: (String) -> Unit,
    onSend: () -> Unit,
    onStageUris: (List<Uri>, Boolean) -> Unit,
    onRemoveStaged: (Uri) -> Unit,
    onStageTreeUri: (Uri) -> Unit,
    onCreateCameraTarget: () -> Pair<File, Uri>?,
    onCameraError: () -> Unit,
    onCameraPermissionDenied: () -> Unit,
    onPushClipboard: () -> Unit,
    onClipboardEmpty: () -> Unit,
) {
    val t = Teleport.tokens
    val context = LocalContext.current
    var showAttachSheet by remember { mutableStateOf(false) }
    val launchers =
        rememberChatAttachLaunchers(
            onStageUris = onStageUris,
            onStageTreeUri = onStageTreeUri,
            onCreateCameraTarget = onCreateCameraTarget,
            onCameraError = onCameraError,
            onCameraPermissionDenied = onCameraPermissionDenied,
        )
    val pasteClipboard = {
        val payload = extractClipboardPayload(context)
        when {
            payload.uris.isNotEmpty() -> onStageUris(payload.uris, false)
            payload.text.isNotBlank() -> onTextChange(if (text.isBlank()) payload.text else "$text\n${payload.text}")
            else -> onClipboardEmpty()
        }
    }
    Column(modifier = Modifier.fillMaxWidth().background(t.surface).navigationBarsPadding()) {
        AttachmentStagingTray(
            items = stagedAttachments,
            copy = copy,
            onAddMore = { showAttachSheet = true },
            onRemove = onRemoveStaged,
        )
        ComposerBarRow(
            text = text,
            hasStaged = stagedAttachments.isNotEmpty(),
            accentColor = accentColor,
            copy = copy,
            enabled = enabled,
            onOpenAttach = { showAttachSheet = true },
            onTextChange = onTextChange,
            onSend = onSend,
        )
    }
    if (showAttachSheet) {
        AttachPickerSheet(
            copy = copy,
            onDismiss = { showAttachSheet = false },
            onTakePhoto = launchers.launchCamera,
            onPickPhotos = launchers.launchPhotos,
            onPickFiles = launchers.launchFiles,
            onPickFolder = launchers.launchFolder,
            onPasteClipboard = pasteClipboard,
            onPushClipboard = onPushClipboard,
        )
    }
}

private val COMPOSER_PILL_SHAPE = RoundedCornerShape(26.dp)

@Composable
private fun ComposerBarRow(
    text: String,
    hasStaged: Boolean,
    accentColor: String,
    copy: UiCopy,
    enabled: Boolean,
    onOpenAttach: () -> Unit,
    onTextChange: (String) -> Unit,
    onSend: () -> Unit,
) {
    val t = Teleport.tokens
    val canSend = enabled && (text.isNotBlank() || hasStaged)
    Box(modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp)) {
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .clip(COMPOSER_PILL_SHAPE)
                    .background(t.surfaceRaised)
                    .border(TeleportDimens.Hairline, t.border, COMPOSER_PILL_SHAPE)
                    .padding(horizontal = 6.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            ComposerAttachButton(copy.attachLabel, enabled, onOpenAttach)
            ComposerTextField(
                text = text,
                hint = copy.messageHint,
                enabled = enabled,
                onTextChange = onTextChange,
                modifier = Modifier.weight(1f),
            )
            ComposerSendCircleButton(copy.sendLabel, canSend, accentColor, onSend)
        }
    }
}

@Composable
private fun ComposerAttachButton(
    contentDescription: String,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    Box(
        modifier =
            Modifier
                .size(36.dp)
                .clip(CircleShape)
                .clickable(enabled = enabled, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            painter = painterResource(R.drawable.ic_add),
            contentDescription = contentDescription,
            tint = t.textMuted,
            modifier = Modifier.size(20.dp),
        )
    }
}

@Composable
private fun ComposerSendCircleButton(
    contentDescription: String,
    canSend: Boolean,
    accentColor: String,
    onSend: () -> Unit,
) {
    val t = Teleport.tokens
    val warmMono = t.isDark && accentColor == AppSettings.ACCENT_GRAPHITE
    val sendBg =
        if (!canSend) {
            t.selected
        } else if (warmMono) {
            t.text
        } else {
            t.accentStrong
        }
    val sendTint =
        if (!canSend) {
            t.textMuted
        } else if (warmMono) {
            t.surface
        } else {
            t.surfaceRaised
        }
    Box(
        modifier =
            Modifier
                .size(34.dp)
                .clip(CircleShape)
                .background(sendBg)
                .clickable(enabled = canSend, role = Role.Button, onClick = onSend),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            painter = painterResource(R.drawable.ic_arrow_down),
            contentDescription = contentDescription,
            tint = sendTint,
            modifier = Modifier.size(18.dp).rotate(180f),
        )
    }
}

@Composable
private fun ComposerTextField(
    text: String,
    hint: String,
    enabled: Boolean,
    onTextChange: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    BasicTextField(
        value = text,
        onValueChange = onTextChange,
        enabled = enabled,
        maxLines = 5,
        textStyle = MaterialTheme.typography.bodyLarge.copy(color = t.text),
        cursorBrush = SolidColor(t.accentStrong),
        modifier = modifier.heightIn(min = 38.dp).padding(horizontal = 8.dp, vertical = 9.dp),
        decorationBox = { inner ->
            Box(contentAlignment = Alignment.CenterStart) {
                if (text.isEmpty()) {
                    Text(text = hint, style = MaterialTheme.typography.bodyLarge, color = t.textMuted)
                }
                inner()
            }
        },
    )
}

private const val LIGHT_DANGER_HEX = 0xFFB5384DL
private const val LIGHT_SUCCESS_HEX = 0xFF1B6E4EL
