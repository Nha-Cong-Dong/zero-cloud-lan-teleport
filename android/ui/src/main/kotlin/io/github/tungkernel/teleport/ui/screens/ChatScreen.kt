package io.github.tungkernel.teleport.ui.screens

import android.Manifest
import android.content.pm.PackageManager
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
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
import io.github.tungkernel.teleport.ui.components.CompactImageThumb
import io.github.tungkernel.teleport.ui.components.ConnectByIpDialog
import io.github.tungkernel.teleport.ui.components.DeviceAvatar
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.ImagePreviewDialog
import io.github.tungkernel.teleport.ui.components.ImageThumbStrip
import io.github.tungkernel.teleport.ui.components.NoticeBanner
import io.github.tungkernel.teleport.ui.components.PageTopBar
import io.github.tungkernel.teleport.ui.components.PreviewImageItem
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.StagedAttachment
import io.github.tungkernel.teleport.ui.components.TakePictureWithGrantContract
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
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File
import java.util.Locale

internal fun collectChatImageGallery(
    transfers: List<TransferSnapshot>,
    sentImageUris: Map<String, List<String>>,
): List<PreviewImageItem> {
    val gallery = ArrayList<PreviewImageItem>()
    for (snapshot in transfers.sortedBy { it.timestampMs }) {
        val exportedImages =
            snapshot.exportedFiles
                .filter {
                    it.location.startsWith(CONTENT_URI_PREFIX) && fileKindFor(it.displayName, 1) == FileKind.IMAGE
                }
                .map { PreviewImageItem(it.location, it.displayName, it, snapshot.transferId) }
        if (exportedImages.isNotEmpty()) {
            gallery.addAll(exportedImages)
            continue
        }
        val sentUris = sentImageUris[snapshot.transferId].orEmpty()
        sentUris.forEachIndexed { idx, uri ->
            val name = snapshot.files.getOrNull(idx)?.name ?: snapshot.currentFileName
            if (uri.startsWith(CONTENT_URI_PREFIX) && fileKindFor(name, 1) == FileKind.IMAGE) {
                gallery.add(PreviewImageItem(uri, name, null, snapshot.transferId))
            }
        }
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
    var inputText by rememberSaveable(peer.deviceId) { mutableStateOf("") }
    var stagedAttachments by remember(peer.deviceId) { mutableStateOf<List<StagedAttachment>>(emptyList()) }
    var searchOpen by rememberSaveable(peer.deviceId) { mutableStateOf(false) }
    var searchQuery by rememberSaveable(peer.deviceId) { mutableStateOf("") }
    var showConnectIp by remember { mutableStateOf(false) }
    var filesSheetSnapshot by remember { mutableStateOf<TransferSnapshot?>(null) }
    var previewImage by remember { mutableStateOf<PreviewImageItem?>(null) }
    val folderLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onChangeReceiveFolder(uri)
        }
    LaunchedEffect(openSearchRequested) {
        if (openSearchRequested) {
            searchOpen = true
            onConsumeSearch()
        }
    }
    ChatScreenScaffold(
        peer, displayName, peer.os ?: os, !peer.online && peer.address != null && peer.port != null,
        messages, transfers, sentImageUris, inputText, stagedAttachments, searchOpen, searchQuery,
        settings, copy, modifier, onBack,
        onToggleSearch = {
            searchOpen = !searchOpen
            if (!searchOpen) searchQuery = ""
        },
        onSearchQueryChange = { searchQuery = it },
        onCloseSearch = { searchOpen = false.also { searchQuery = "" } },
        onInputChange = { inputText = it },
        onSendAction = {
            val result = flushComposerBatch(stagedAttachments, inputText, onSendUris, onSendTreeUri, onSendChat)
            stagedAttachments = result.first
            inputText = result.second
        },
        onStageUris = { uris, img -> stagedAttachments = appendStagedUris(context, stagedAttachments, uris, img) },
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
        onOpenInfo, onCopiedText, onClipboardEmpty,
    )
    ChatOverlays(
        peer, transfers, sentImageUris, filesSheetSnapshot, previewImage, showConnectIp, settings.language, copy,
        onDismissFilesSheet = { filesSheetSnapshot = null },
        onPreviewImage = { previewImage = it.also { filesSheetSnapshot = null } },
        onDismissPreview = { previewImage = null },
        onDismissConnectIp = { showConnectIp = false },
        onOpenExportedFile, onShareExportedFile, onConnectByIp, onInvalidAddress,
    )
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

private fun appendStagedUris(
    context: android.content.Context,
    current: List<StagedAttachment>,
    uris: List<Uri>,
    forceImage: Boolean,
): List<StagedAttachment> {
    val existing = current.mapTo(mutableSetOf()) { it.uri.toString() }
    val additions =
        uris.filter { existing.add(it.toString()) }
            .map { resolveStagedAttachment(context, it, forceImage = forceImage) }
    return if (additions.isEmpty()) current else current + additions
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
    onCopiedText: () -> Unit,
    onClipboardEmpty: () -> Unit,
) {
    Column(modifier = modifier.background(Teleport.tokens.surface).imePadding()) {
        ChatScreenTopBar(peer, displayName, os, copy, onBack, onToggleSearch, onOpenInfo)
        if (searchOpen) {
            ChatSearchBar(searchQuery, copy.searchChatHint, copy.closeLabel, onSearchQueryChange, onCloseSearch)
        }
        ChatTimeline(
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
            onCopiedText = onCopiedText,
        )
        if (!peer.online) {
            OfflineNoticeBanner(canReconnect, copy, onReconnect, onOpenConnectIp)
        }
        ChatComposer(
            text = inputText,
            stagedAttachments = stagedAttachments,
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
    PageTopBar(
        title = displayName,
        subtitle = presenceLine(peer.online, os, null, copy),
        onBack = onBack,
        backLabel = copy.backLabel,
        leading = { DeviceAvatar(os = os, online = peer.online) },
        actions = {
            IconAction(icon = R.drawable.ic_search, contentDescription = copy.searchChatHint, onClick = onToggleSearch)
            IconAction(icon = R.drawable.ic_info, contentDescription = copy.deviceInfoLabel, onClick = onOpenInfo)
        },
    )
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
    onConnectByIp: (String, Int) -> Unit,
    onInvalidAddress: () -> Unit,
) {
    filesSheetSnapshot?.let { snap ->
        TransferFilesSheet(
            snapshot = snap,
            language = language,
            copy = copy,
            onDismiss = onDismissFilesSheet,
            onOpenFile = onOpenExportedFile,
            onShareFile = onShareExportedFile,
            onPreviewImage = onPreviewImage,
        )
    }
    previewImage?.let { img ->
        val gallery = remember(transfers, sentImageUris) { collectChatImageGallery(transfers, sentImageUris) }
        val items = if (gallery.isNotEmpty()) gallery else listOf(img)
        val initialIndex = remember(items, img) { findGalleryStartIndex(items, img) }
        ImagePreviewDialog(
            items = items,
            initialIndex = initialIndex,
            copy = copy,
            onDismiss = onDismissPreview,
            onOpenExternal = { current ->
                val exp = current.exported ?: ExportedFile(current.displayName, current.displayName, current.uriString)
                onOpenExportedFile(exp)
            },
            onShare = { current ->
                val exp = current.exported ?: ExportedFile(current.displayName, current.displayName, current.uriString)
                onShareExportedFile(exp)
            },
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
            val shape = RoundedCornerShape(TeleportDimens.RadiusControl)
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

@Composable
private fun ChatTimeline(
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
    onCopiedText: () -> Unit,
) {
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
    val listState = rememberLazyListState()
    val coroutineScope = rememberCoroutineScope()
    val isNearBottom by remember(timeline.size) {
        derivedStateOf {
            val lastIdx = listState.layoutInfo.visibleItemsInfo.lastOrNull()?.index ?: 0
            lastIdx >= (timeline.lastIndex - 1).coerceAtLeast(0)
        }
    }
    val unseenBelow = rememberAutoScrollState(timeline, listState, isNearBottom)
    ChatTimelineList(
        timeline = timeline,
        listState = listState,
        isNearBottom = isNearBottom,
        unseenCount = unseenBelow.intValue,
        nowMs = nowMs,
        estimator = estimator,
        sentImageUris = sentImageUris,
        settings = settings,
        copy = copy,
        modifier = modifier,
        onScrollBottom = {
            unseenBelow.intValue = 0
            coroutineScope.launch { listState.animateScrollToItem(timeline.lastIndex) }
        },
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
        onCopiedText = onCopiedText,
    )
}

@Composable
private fun ChatTimelineList(
    timeline: List<ChatTimelineItem>,
    listState: androidx.compose.foundation.lazy.LazyListState,
    isNearBottom: Boolean,
    unseenCount: Int,
    nowMs: Long,
    estimator: TransferRateEstimator,
    sentImageUris: Map<String, List<String>>,
    settings: AppSettings,
    copy: UiCopy,
    modifier: Modifier,
    onScrollBottom: () -> Unit,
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
    onCopiedText: () -> Unit,
) {
    BoxWithConstraints(modifier = modifier.fillMaxSize()) {
        val bubbleMax = maxWidth * BUBBLE_WIDTH_RATIO
        LazyColumn(
            state = listState,
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            itemsIndexed(timeline, key = { _, item -> item.key }) { index, item ->
                TimelineRow(
                    item, timeline.getOrNull(index - 1)?.timestampMs, nowMs, estimator, sentImageUris,
                    settings, copy, bubbleMax, onAccept, onReject, onCancel, onPause, onResume, onResend, canResend,
                    onOpenFile, onShareFile, onViewAllFiles, onPreviewImage, onChangeFolder, onCopiedText,
                )
            }
        }
        if (!isNearBottom && timeline.size > 3) {
            ScrollToBottomPill(
                unseenCount = unseenCount,
                label = copy.scrollToBottomLabel,
                modifier = Modifier.align(Alignment.BottomEnd).padding(16.dp),
                onClick = onScrollBottom,
            )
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
    var prevSize by remember { mutableIntStateOf(0) }
    LaunchedEffect(timeline.lastOrNull()?.key, timeline.size) {
        val lastItem = timeline.lastOrNull()
        val isOwn = isOutgoingTimelineItem(lastItem)
        if (prevSize == 0 || isNearBottom || isOwn) {
            listState.animateScrollToItem(timeline.lastIndex)
            unseenBelow.intValue = 0
        } else if (timeline.size > prevSize) {
            unseenBelow.intValue += (timeline.size - prevSize)
        }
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
    item: ChatTimelineItem,
    prevMs: Long?,
    nowMs: Long,
    estimator: TransferRateEstimator,
    sentImageUris: Map<String, List<String>>,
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
    onCopiedText: () -> Unit,
) {
    Column {
        if (item.timestampMs > 0L && needsSeparator(prevMs?.takeIf { it > 0L }, item.timestampMs)) {
            Text(
                text = separatorText(item.timestampMs, nowMs, copy),
                style = MaterialTheme.typography.bodySmall,
                color = Teleport.tokens.textMuted,
                modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp),
                textAlign = TextAlign.Center,
            )
        }
        when (item) {
            is ChatTimelineItem.Message -> TextBubble(item.entry, maxWidth, copy, onCopiedText)
            is ChatTimelineItem.Transfer -> {
                val s = item.snapshot
                val active = s.status == TransferStatus.TRANSFERRING
                val rate = if (active) estimator.update(s.transferId, s.completedBytes, nowMs) else 0.0
                val eta = if (active) estimator.etaSeconds(s.transferId, s.totalBytes - s.completedBytes) else null
                TransferBubble(
                    snapshot = s,
                    sentImageUris = sentImageUris[s.transferId].orEmpty(),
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
                )
            }
        }
    }
}

private const val TICK_MS = 1000L
private const val BUBBLE_WIDTH_RATIO = 0.84f
private val URL_REGEX = Regex("""https?://[^\s<>()]+""")

/** Hình bong bóng: bo `RADIUS_BUBBLE`, góc đuôi `RADIUS_BUBBLE_TAIL` (dưới phải tin gửi, dưới trái tin nhận). */
private fun bubbleShape(outgoing: Boolean): RoundedCornerShape {
    val r = TeleportDimens.RadiusBubble
    val tail = TeleportDimens.RadiusBubbleTail
    return if (outgoing) {
        RoundedCornerShape(topStart = r, topEnd = r, bottomEnd = tail, bottomStart = r)
    } else {
        RoundedCornerShape(topStart = r, topEnd = r, bottomEnd = r, bottomStart = tail)
    }
}

private const val MAX_COLLAPSED_MESSAGE_LINES = 12

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun TextBubble(
    entry: ChatEntry,
    maxWidth: Dp,
    copy: UiCopy,
    onCopied: () -> Unit,
) {
    val t = Teleport.tokens
    val clipboard = LocalClipboardManager.current
    val shape = bubbleShape(entry.outgoing)
    var expanded by remember(entry.msgId) { mutableStateOf(false) }
    var hasOverflow by remember(entry.msgId) { mutableStateOf(false) }
    val copyAction = {
        clipboard.setText(AnnotatedString(entry.text))
        onCopied()
    }
    Box(
        modifier = Modifier.fillMaxWidth(),
        contentAlignment = if (entry.outgoing) Alignment.CenterEnd else Alignment.CenterStart,
    ) {
        Column(
            modifier =
                Modifier
                    .widthIn(max = maxWidth)
                    .clip(shape)
                    .background(if (entry.outgoing) t.bubbleOut else t.bubbleIn)
                    .then(if (entry.outgoing) Modifier else Modifier.border(TeleportDimens.Hairline, t.border, shape))
                    .combinedClickable(onClickLabel = copy.copyLabel, onLongClick = copyAction, onClick = {})
                    .padding(horizontal = 14.dp, vertical = 10.dp),
        ) {
            LinkableMessageText(
                text = entry.text,
                maxLines = if (expanded) Int.MAX_VALUE else MAX_COLLAPSED_MESSAGE_LINES,
                onOverflowDetected = { hasOverflow = true },
            )
            if (hasOverflow || expanded) {
                Text(
                    text = if (expanded) copy.showLessLabel else copy.showMoreLabel,
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = t.accentText,
                    modifier =
                        Modifier
                            .padding(top = 6.dp)
                            .clip(RoundedCornerShape(TeleportDimens.RadiusControl))
                            .clickable(role = Role.Button) { expanded = !expanded }
                            .padding(vertical = 2.dp),
                )
            }
            Spacer(Modifier.height(4.dp))
            TextBubbleFooter(
                timestampMs = entry.timestampMs,
                queuedLabel = if (entry.status == ChatEntry.STATUS_QUEUED) copy.msgQueuedLabel else null,
                copyLabel = copy.copyLabel,
                onCopy = copyAction,
            )
        }
    }
}

@Composable
private fun LinkableMessageText(
    text: String,
    maxLines: Int = Int.MAX_VALUE,
    onOverflowDetected: () -> Unit = {},
) {
    val t = Teleport.tokens
    val annotated = remember(text, t.accentText) { buildLinkAnnotatedString(text, t.accentText) }
    Text(
        text = annotated,
        style = MaterialTheme.typography.bodyLarge,
        color = t.text,
        maxLines = maxLines,
        overflow = TextOverflow.Ellipsis,
        onTextLayout = { layout ->
            if (layout.hasVisualOverflow) onOverflowDetected()
        },
    )
}

private fun buildLinkAnnotatedString(
    text: String,
    linkColor: androidx.compose.ui.graphics.Color,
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
private fun TextBubbleFooter(
    timestampMs: Long,
    queuedLabel: String?,
    copyLabel: String,
    onCopy: () -> Unit,
) {
    val t = Teleport.tokens
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        if (timestampMs > 0L) {
            Text(text = clockText(timestampMs), style = MaterialTheme.typography.labelSmall, color = t.textMuted)
        }
        if (!queuedLabel.isNullOrBlank()) {
            ToneText(text = "· $queuedLabel", tone = Tone.WARNING, style = MaterialTheme.typography.labelSmall)
        }
        Box(
            modifier =
                Modifier
                    .size(28.dp)
                    .clip(CircleShape)
                    .clickable(role = Role.Button, onClick = onCopy),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(R.drawable.ic_copy),
                contentDescription = copyLabel,
                tint = t.textMuted,
                modifier = Modifier.size(16.dp),
            )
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
) {
    val t = Teleport.tokens
    val outgoing = snapshot.direction == Direction.SEND
    val offer = !outgoing && snapshot.status == TransferStatus.WAITING
    val shape = bubbleShape(outgoing)
    val bg = if (outgoing) t.bubbleOut else t.bubbleIn
    val borderColor =
        when {
            offer -> t.accentStrong
            outgoing -> bg
            else -> t.border
        }
    val borderWidth = if (offer) TeleportDimens.PrimaryBorder else TeleportDimens.Hairline
    val tone = statusTone(snapshot.status)
    val singleImagePreview = resolveSingleImagePreview(snapshot, sentImageUris)
    val multiImagePreviews = resolveMultiImagePreviews(snapshot, sentImageUris)

    val isDone = snapshot.status == TransferStatus.COMPLETED

    Box(
        modifier = Modifier.fillMaxWidth(),
        contentAlignment = if (outgoing) Alignment.CenterEnd else Alignment.CenterStart,
    ) {
        Column(
            modifier =
                Modifier
                    .widthIn(min = 216.dp, max = maxWidth)
                    .clip(shape)
                    .background(bg)
                    .border(borderWidth, borderColor, shape)
                    .padding(10.dp),
        ) {
            TransferBubbleHeader(
                snapshot, settings.language, offer, copy, singleImagePreview,
                onPreviewImage, onPause, onResume, onCancel,
            )
            if (multiImagePreviews.size >= 2) {
                Spacer(Modifier.height(7.dp))
                ImageThumbStrip(
                    uriStrings = multiImagePreviews.map { it.uriString },
                    onClickIndex = { idx -> multiImagePreviews.getOrNull(idx)?.let(onPreviewImage) },
                )
            }
            if (showsProgressBar(snapshot.status)) {
                Spacer(Modifier.height(7.dp))
                TransferBubbleProgress(snapshot, tone)
            }
            if (!isDone) {
                Spacer(Modifier.height(5.dp))
                TransferBubbleStatus(snapshot, tone, rate, eta, settings, copy)
            }
            if (snapshot.totalFiles > 1 && multiImagePreviews.size < 2) {
                MultiFileSummaryLine(snapshot, copy)
            }
            TransferBubbleActions(
                snapshot, outgoing, offer, canResend, settings, copy,
                onAccept, onReject, onResend, onOpenFile, onShareFile, onViewAllFiles, onChangeFolder,
            )
        }
    }
}

@Composable
private fun MultiFileSummaryLine(
    snapshot: TransferSnapshot,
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
        ToneText(
            text = summaryLine,
            tone = Tone.MUTED,
            style = MaterialTheme.typography.bodySmall,
            maxLines = 1,
        )
    }
}

private fun resolveSingleImagePreview(
    snapshot: TransferSnapshot,
    sentImageUris: List<String>,
): PreviewImageItem? {
    if (snapshot.totalFiles != 1) {
        return null
    }
    if (fileKindFor(snapshot.currentFileName, 1) != FileKind.IMAGE) {
        return null
    }
    val exported = snapshot.exportedFiles.firstOrNull { it.location.startsWith(CONTENT_URI_PREFIX) }
    if (exported != null) {
        return PreviewImageItem(exported.location, exported.displayName, exported, snapshot.transferId)
    }
    val sentUri = sentImageUris.firstOrNull { it.startsWith(CONTENT_URI_PREFIX) }
    if (sentUri != null) {
        return PreviewImageItem(sentUri, snapshot.currentFileName, null, snapshot.transferId)
    }
    return null
}

private fun resolveMultiImagePreviews(
    snapshot: TransferSnapshot,
    sentImageUris: List<String>,
): List<PreviewImageItem> {
    if (snapshot.totalFiles <= 1) {
        return emptyList()
    }
    val exportedImages =
        snapshot.exportedFiles
            .filter {
                it.location.startsWith(CONTENT_URI_PREFIX) && fileKindFor(it.displayName, 1) == FileKind.IMAGE
            }
            .map { PreviewImageItem(it.location, it.displayName, it, snapshot.transferId) }
    if (exportedImages.size >= 2) {
        return exportedImages
    }
    val sentImages =
        sentImageUris.mapIndexedNotNull { idx, uri ->
            val name = snapshot.files.getOrNull(idx)?.name ?: snapshot.currentFileName
            val isImg = uri.startsWith(CONTENT_URI_PREFIX) && fileKindFor(name, 1) == FileKind.IMAGE
            if (isImg) PreviewImageItem(uri, name, null, snapshot.transferId) else null
        }
    return if (sentImages.size >= 2) sentImages else emptyList()
}

@Composable
private fun TransferBubbleHeader(
    snapshot: TransferSnapshot,
    language: String,
    offer: Boolean,
    copy: UiCopy,
    singleImagePreview: PreviewImageItem?,
    onPreviewImage: (PreviewImageItem) -> Unit,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onCancel: () -> Unit,
) {
    val t = Teleport.tokens
    val kind = fileKindFor(snapshot.currentFileName, snapshot.totalFiles)
    val title =
        if (snapshot.totalFiles > 1) {
            formatFileCount(copy, snapshot.totalFiles)
        } else {
            shortenMiddle(snapshot.currentFileName)
        }
    val sizeText = formatByteSize(snapshot.totalBytes, language)
    val subtitleText =
        if (snapshot.timestampMs > 0L) "$sizeText · ${clockText(snapshot.timestampMs)}" else sizeText
    Row(verticalAlignment = Alignment.CenterVertically) {
        TransferHeaderLeading(kind, singleImagePreview, onPreviewImage)
        Spacer(Modifier.width(10.dp))
        Column(modifier = Modifier.weight(1f, fill = false)) {
            Text(
                text = title,
                style = MaterialTheme.typography.bodyLarge,
                fontWeight = FontWeight.SemiBold,
                color = t.text,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            ToneText(
                text = subtitleText,
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
            )
        }
        if (snapshot.status == TransferStatus.TRANSFERRING && !offer) {
            IconAction(R.drawable.ic_pause, copy.pauseLabel, onClick = onPause)
        } else if (snapshot.status == TransferStatus.PAUSED && !offer) {
            IconAction(R.drawable.ic_play, copy.resumeLabel, onClick = onResume)
        }
        if (hasActiveTransfer(listOf(snapshot)) && !offer) {
            IconAction(R.drawable.ic_dismiss, copy.cancelTransferLabel, onClick = onCancel)
        }
    }
}

@Composable
private fun TransferHeaderLeading(
    kind: FileKind,
    singleImagePreview: PreviewImageItem?,
    onPreviewImage: (PreviewImageItem) -> Unit,
) {
    if (singleImagePreview != null) {
        CompactImageThumb(
            uriString = singleImagePreview.uriString,
            size = 52.dp,
            onClick = { onPreviewImage(singleImagePreview) },
        )
    } else {
        Icon(
            painter = painterResource(kind.icon),
            contentDescription = null,
            tint = Teleport.tokens.text,
            modifier = Modifier.size(20.dp),
        )
    }
}

@Composable
private fun TransferBubbleProgress(
    snapshot: TransferSnapshot,
    tone: Tone,
) {
    val t = Teleport.tokens
    val ratio =
        if (snapshot.totalBytes > 0L) {
            (snapshot.completedBytes.toFloat() / snapshot.totalBytes).coerceIn(0f, 1f)
        } else {
            0f
        }
    LinearProgressIndicator(
        progress = { ratio },
        modifier = Modifier.fillMaxWidth().height(TeleportDimens.ProgressHeight).clip(RoundedCornerShape(2.dp)),
        color = if (tone == Tone.DANGER) t.danger else t.accentStrong,
        trackColor = t.track,
        gapSize = 0.dp,
        drawStopIndicator = {},
    )
}

@Composable
private fun TransferBubbleStatus(
    snapshot: TransferSnapshot,
    tone: Tone,
    rate: Double,
    eta: Long?,
    settings: AppSettings,
    copy: UiCopy,
) {
    ToneText(
        text = transferStatusLine(copy, snapshot, settings.language),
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
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: () -> Unit,
    onChangeFolder: () -> Unit,
) {
    if (offer) {
        OfferBubbleControls(snapshot.transferId, settings, copy, onChangeFolder, onReject, onAccept)
        return
    }
    val openableFiles = snapshot.exportedFiles.filter { it.location.startsWith(CONTENT_URI_PREFIX) }
    val showMulti = snapshot.totalFiles > 1 && (snapshot.files.isNotEmpty() || openableFiles.isNotEmpty())
    val showResend = outgoing && canResend && isResendableStatus(snapshot.status)
    when {
        showMulti -> {
            MultiFilesActionButton(snapshot.totalFiles, copy, onViewAllFiles)
            if (showResend) {
                Spacer(Modifier.height(6.dp))
                BubbleActionChip(text = copy.resendLabel, icon = R.drawable.ic_arrow_clockwise, onClick = onResend)
            }
        }
        !outgoing && snapshot.status == TransferStatus.COMPLETED && openableFiles.isNotEmpty() ->
            SingleFileDoneButtons(openableFiles.first(), copy, onOpenFile, onShareFile)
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

@Composable
private fun MultiFilesActionButton(
    totalFiles: Int,
    copy: UiCopy,
    onViewAllFiles: () -> Unit,
) {
    Spacer(Modifier.height(7.dp))
    BubbleActionChip(
        text = String.format(Locale.US, copy.viewAllFilesTemplate, totalFiles),
        icon = R.drawable.ic_folder_open,
        onClick = onViewAllFiles,
    )
}

@Composable
private fun SingleFileDoneButtons(
    file: ExportedFile,
    copy: UiCopy,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
) {
    Spacer(Modifier.height(7.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        BubbleActionChip(
            text = copy.openFileLabel,
            icon = R.drawable.ic_folder_open,
            onClick = { onOpenFile(file) },
        )
        BubbleActionChip(
            text = copy.shareLabel,
            icon = R.drawable.ic_share_android,
            onClick = { onShareFile(file) },
        )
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
    val context = LocalContext.current
    var pendingCameraTarget by remember { mutableStateOf<Pair<File, Uri>?>(null) }
    val cameraLauncher =
        rememberLauncherForActivityResult(TakePictureWithGrantContract()) { captured ->
            val target = pendingCameraTarget
            pendingCameraTarget = null
            if (captured && target != null && target.first.isFile && target.first.length() > 0L) {
                onStageUris(listOf(target.second), true)
            } else if (target != null) {
                runCatching { target.first.delete() }
            }
        }
    val startCameraCapture = {
        val target = onCreateCameraTarget()
        if (target == null) {
            onCameraError()
        } else {
            pendingCameraTarget = target
            runCatching { cameraLauncher.launch(target.second) }.onFailure {
                pendingCameraTarget = null
                runCatching { target.first.delete() }
                onCameraError()
            }
        }
    }
    val cameraPermissionLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) startCameraCapture() else onCameraPermissionDenied()
        }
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
        launchCamera = {
            val hasPerm =
                ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                    PackageManager.PERMISSION_GRANTED
            if (hasPerm) startCameraCapture() else cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
        },
        launchPhotos = {
            photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo))
        },
        launchFiles = { filePicker.launch(arrayOf("*/*")) },
        launchFolder = { folderPicker.launch(null) },
    )
}

@Composable
private fun ChatComposer(
    text: String,
    stagedAttachments: List<StagedAttachment>,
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
        HorizontalDivider(color = t.border)
        AttachmentStagingTray(
            items = stagedAttachments,
            copy = copy,
            onAddMore = { showAttachSheet = true },
            onRemove = onRemoveStaged,
        )
        ComposerBarRow(
            text = text,
            hasStaged = stagedAttachments.isNotEmpty(),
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

@Composable
private fun ComposerBarRow(
    text: String,
    hasStaged: Boolean,
    copy: UiCopy,
    enabled: Boolean,
    onOpenAttach: () -> Unit,
    onTextChange: (String) -> Unit,
    onSend: () -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 6.dp, vertical = 8.dp),
        verticalAlignment = Alignment.Bottom,
    ) {
        IconAction(
            icon = R.drawable.ic_add,
            contentDescription = copy.attachLabel,
            onClick = onOpenAttach,
            enabled = enabled,
        )
        ComposerTextField(
            text = text,
            hint = copy.messageHint,
            enabled = enabled,
            onTextChange = onTextChange,
            modifier = Modifier.weight(1f).padding(horizontal = 4.dp),
        )
        PrimaryButton(
            text = copy.sendLabel,
            onClick = onSend,
            enabled = enabled && (text.isNotBlank() || hasStaged),
            modifier = Modifier.padding(start = 4.dp, end = 4.dp),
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
    val shape = RoundedCornerShape(TeleportDimens.RadiusControl)
    BasicTextField(
        value = text,
        onValueChange = onTextChange,
        enabled = enabled,
        maxLines = 5,
        textStyle = MaterialTheme.typography.bodyLarge.copy(color = t.text),
        cursorBrush = SolidColor(t.accentStrong),
        modifier =
            modifier
                .heightIn(min = 44.dp)
                .clip(shape)
                .background(t.surfaceRaised)
                .border(TeleportDimens.Hairline, t.borderStrong, shape)
                .padding(horizontal = 12.dp, vertical = 11.dp),
        decorationBox = { inner ->
            Box {
                if (text.isEmpty()) {
                    Text(text = hint, style = MaterialTheme.typography.bodyLarge, color = t.textMuted)
                }
                inner()
            }
        },
    )
}
