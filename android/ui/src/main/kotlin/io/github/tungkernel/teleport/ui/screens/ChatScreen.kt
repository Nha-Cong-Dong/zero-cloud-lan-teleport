package io.github.tungkernel.teleport.ui.screens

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
import androidx.compose.foundation.text.ClickableText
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
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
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
import io.github.tungkernel.teleport.ui.components.ConnectByIpDialog
import io.github.tungkernel.teleport.ui.components.DeviceAvatar
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.ImagePreviewDialog
import io.github.tungkernel.teleport.ui.components.InlineImageThumbnail
import io.github.tungkernel.teleport.ui.components.NoticeBanner
import io.github.tungkernel.teleport.ui.components.PageTopBar
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.components.TransferFilesSheet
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
import java.util.Locale

private data class PreviewImageState(
    val uriString: String,
    val displayName: String,
    val exported: ExportedFile?,
)

/** Cuộc trò chuyện với một máy đã ghép đôi: tin nhắn `chat_text`, truyền file/ảnh, tìm kiếm và gửi nhanh clipboard. */
@Composable
fun ChatScreen(
    peer: PeerStatus,
    os: String?,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    sentImageUris: Map<String, String>,
    settings: AppSettings,
    copy: UiCopy,
    initialSearchOpen: Boolean = false,
    modifier: Modifier = Modifier,
    onBack: (() -> Unit)?,
    onOpenInfo: () -> Unit,
    onSendChat: (String) -> Unit,
    onSendUris: (List<Uri>) -> Unit,
    onSendTreeUri: (Uri) -> Unit,
    onAcceptTransfer: (transferId: String, alwaysAcceptFromPeer: Boolean) -> Unit,
    onRejectTransfer: (String) -> Unit,
    onCancelTransfer: (String) -> Unit,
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
    var inputText by rememberSaveable(peer.deviceId) { mutableStateOf("") }
    var searchOpen by rememberSaveable(peer.deviceId) { mutableStateOf(initialSearchOpen) }
    var searchQuery by rememberSaveable(peer.deviceId) { mutableStateOf("") }
    var showConnectIp by remember { mutableStateOf(false) }
    var filesSheetSnapshot by remember { mutableStateOf<TransferSnapshot?>(null) }
    var previewImage by remember { mutableStateOf<PreviewImageState?>(null) }
    val folderLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onChangeReceiveFolder(uri)
        }
    LaunchedEffect(initialSearchOpen) { if (initialSearchOpen) searchOpen = true }
    ChatScreenScaffold(
        peer, peer.os ?: os, !peer.online && peer.address != null && peer.port != null,
        messages, transfers, sentImageUris, inputText, searchOpen, searchQuery, settings, copy, modifier,
        onBack,
        onToggleSearch = {
            searchOpen = !searchOpen
            if (!searchOpen) searchQuery = ""
        },
        onSearchQueryChange = { searchQuery = it },
        onCloseSearch = {
            searchOpen = false
            searchQuery = ""
        },
        onInputChange = { inputText = it },
        onSendChat = {
            if (inputText.isNotBlank()) {
                onSendChat(inputText)
                inputText = ""
            }
        },
        onSendUris, onSendTreeUri, onAcceptTransfer, onRejectTransfer, onCancelTransfer,
        onResendTransfer, canResendTransfer, onOpenExportedFile, onShareExportedFile,
        onViewAllFiles = { filesSheetSnapshot = it },
        onPreviewImage = { previewImage = it },
        onChangeFolder = { folderLauncher.launch(null) },
        onReconnect,
        onOpenConnectIp = { showConnectIp = true },
        onOpenInfo, onCopiedText, onClipboardEmpty,
    )
    ChatOverlays(
        peer, filesSheetSnapshot, previewImage, showConnectIp, settings.language, copy,
        onDismissFilesSheet = { filesSheetSnapshot = null },
        onDismissPreview = { previewImage = null },
        onDismissConnectIp = { showConnectIp = false },
        onOpenExportedFile, onShareExportedFile, onConnectByIp, onInvalidAddress,
    )
}

@Composable
private fun ChatScreenScaffold(
    peer: PeerStatus,
    os: String?,
    canReconnect: Boolean,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    sentImageUris: Map<String, String>,
    inputText: String,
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
    onSendChat: () -> Unit,
    onSendUris: (List<Uri>) -> Unit,
    onSendTreeUri: (Uri) -> Unit,
    onAcceptTransfer: (String, Boolean) -> Unit,
    onRejectTransfer: (String) -> Unit,
    onCancelTransfer: (String) -> Unit,
    onResendTransfer: (String) -> Unit,
    canResendTransfer: (String) -> Boolean,
    onOpenExportedFile: (ExportedFile) -> Unit,
    onShareExportedFile: (ExportedFile) -> Unit,
    onViewAllFiles: (TransferSnapshot) -> Unit,
    onPreviewImage: (PreviewImageState) -> Unit,
    onChangeFolder: () -> Unit,
    onReconnect: () -> Unit,
    onOpenConnectIp: () -> Unit,
    onOpenInfo: () -> Unit,
    onCopiedText: () -> Unit,
    onClipboardEmpty: () -> Unit,
) {
    Column(modifier = modifier.background(Teleport.tokens.surface).imePadding()) {
        ChatScreenTopBar(peer, os, canReconnect, copy, onBack, onToggleSearch, onReconnect, onOpenInfo)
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
            OfflineNoticeBanner(canReconnect, peer.lastConnectError, copy, onReconnect, onOpenConnectIp)
        }
        ChatComposer(
            inputText,
            copy,
            peer.online,
            onInputChange,
            onSendChat,
            onSendUris,
            onSendTreeUri,
            onClipboardEmpty,
        )
    }
}

@Composable
private fun ChatScreenTopBar(
    peer: PeerStatus,
    os: String?,
    canReconnect: Boolean,
    copy: UiCopy,
    onBack: (() -> Unit)?,
    onToggleSearch: () -> Unit,
    onReconnect: () -> Unit,
    onOpenInfo: () -> Unit,
) {
    PageTopBar(
        title = peer.name,
        subtitle = presenceLine(peer.online, os, peer.address, copy),
        onBack = onBack,
        backLabel = copy.backLabel,
        leading = { DeviceAvatar(os = os, online = peer.online) },
        actions = {
            IconAction(icon = R.drawable.ic_search, contentDescription = copy.searchChatHint, onClick = onToggleSearch)
            if (canReconnect) {
                IconAction(
                    icon = R.drawable.ic_arrow_clockwise,
                    contentDescription = copy.reconnectLabel,
                    onClick = onReconnect,
                )
            }
            IconAction(icon = R.drawable.ic_info, contentDescription = copy.deviceInfoLabel, onClick = onOpenInfo)
        },
    )
}

@Composable
private fun ChatOverlays(
    peer: PeerStatus,
    filesSheetSnapshot: TransferSnapshot?,
    previewImage: PreviewImageState?,
    showConnectIp: Boolean,
    language: String,
    copy: UiCopy,
    onDismissFilesSheet: () -> Unit,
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
        )
    }
    previewImage?.let { img ->
        val fallbackExport = img.exported ?: ExportedFile(img.displayName, img.displayName, img.uriString)
        ImagePreviewDialog(
            uriString = img.uriString,
            displayName = img.displayName,
            copy = copy,
            onDismiss = onDismissPreview,
            onOpenExternal = { onOpenExportedFile(fallbackExport) },
            onShare = { onShareExportedFile(fallbackExport) },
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
    lastError: String?,
    copy: UiCopy,
    onReconnect: () -> Unit,
    onConnectByIp: () -> Unit,
) {
    val message =
        if (!lastError.isNullOrBlank()) {
            "${copy.offlineComposerNotice} ($lastError)"
        } else {
            copy.offlineComposerNotice
        }
    NoticeBanner(
        text = message,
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
    sentImageUris: Map<String, String>,
    searchQuery: String,
    settings: AppSettings,
    copy: UiCopy,
    modifier: Modifier,
    onAccept: (String, Boolean) -> Unit,
    onReject: (String) -> Unit,
    onCancel: (String) -> Unit,
    onResend: (String) -> Unit,
    canResend: (String) -> Boolean,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: (TransferSnapshot) -> Unit,
    onPreviewImage: (PreviewImageState) -> Unit,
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
    sentImageUris: Map<String, String>,
    settings: AppSettings,
    copy: UiCopy,
    modifier: Modifier,
    onScrollBottom: () -> Unit,
    onAccept: (String, Boolean) -> Unit,
    onReject: (String) -> Unit,
    onCancel: (String) -> Unit,
    onResend: (String) -> Unit,
    canResend: (String) -> Boolean,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: (TransferSnapshot) -> Unit,
    onPreviewImage: (PreviewImageState) -> Unit,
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
                    settings, copy, bubbleMax, onAccept, onReject, onCancel, onResend, canResend,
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
    sentImageUris: Map<String, String>,
    settings: AppSettings,
    copy: UiCopy,
    maxWidth: Dp,
    onAccept: (String, Boolean) -> Unit,
    onReject: (String) -> Unit,
    onCancel: (String) -> Unit,
    onResend: (String) -> Unit,
    canResend: (String) -> Boolean,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: (TransferSnapshot) -> Unit,
    onPreviewImage: (PreviewImageState) -> Unit,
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
                    sentImageUri = sentImageUris[s.transferId],
                    rate = rate,
                    eta = eta,
                    settings = settings,
                    copy = copy,
                    maxWidth = maxWidth,
                    canResend = canResend(s.transferId),
                    onAccept = { always -> onAccept(s.transferId, always) },
                    onReject = { onReject(s.transferId) },
                    onCancel = { onCancel(s.transferId) },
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
            LinkableMessageText(text = entry.text)
            Spacer(Modifier.height(4.dp))
            TextBubbleFooter(timestampMs = entry.timestampMs, copyLabel = copy.copyLabel, onCopy = copyAction)
        }
    }
}

@Suppress("DEPRECATION")
@Composable
private fun LinkableMessageText(text: String) {
    val t = Teleport.tokens
    val uriHandler = LocalUriHandler.current
    val annotated = remember(text, t.accentText) { buildLinkAnnotatedString(text, t.accentText) }
    val hasLinks = remember(annotated) { annotated.getStringAnnotations("URL", 0, annotated.length).isNotEmpty() }
    if (hasLinks) {
        ClickableText(
            text = annotated,
            style = MaterialTheme.typography.bodyLarge.copy(color = t.text),
            onClick = { offset ->
                val url = annotated.getStringAnnotations("URL", offset, offset).firstOrNull()?.item
                if (url != null) runCatching { uriHandler.openUri(url) }
            },
        )
    } else {
        Text(text = text, style = MaterialTheme.typography.bodyLarge, color = t.text)
    }
}

private fun buildLinkAnnotatedString(
    text: String,
    linkColor: androidx.compose.ui.graphics.Color,
): AnnotatedString =
    buildAnnotatedString {
        append(text)
        for (match in URL_REGEX.findAll(text)) {
            addStyle(
                style = SpanStyle(color = linkColor, textDecoration = TextDecoration.Underline),
                start = match.range.first,
                end = match.range.last + 1,
            )
            addStringAnnotation(
                tag = "URL",
                annotation = match.value,
                start = match.range.first,
                end = match.range.last + 1,
            )
        }
    }

@Composable
private fun TextBubbleFooter(
    timestampMs: Long,
    copyLabel: String,
    onCopy: () -> Unit,
) {
    val t = Teleport.tokens
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (timestampMs > 0L) {
            Text(text = clockText(timestampMs), style = MaterialTheme.typography.labelSmall, color = t.textMuted)
        }
        Icon(
            painter = painterResource(R.drawable.ic_copy),
            contentDescription = copyLabel,
            tint = t.textMuted,
            modifier =
                Modifier
                    .size(16.dp)
                    .clip(RoundedCornerShape(4.dp))
                    .clickable(role = Role.Button, onClick = onCopy),
        )
    }
}

/**
 * Thẻ một lượt truyền: biểu tượng theo loại file, thumbnail xem trước ảnh, tóm tắt nhiều file mở được danh sách,
 * thanh tiến độ, trạng thái có tông, lời mời nhận có “Đổi…” và “Luôn nhận từ thiết bị này”, giờ gửi/nhận.
 */
@Composable
private fun TransferBubble(
    snapshot: TransferSnapshot,
    sentImageUri: String?,
    rate: Double,
    eta: Long?,
    settings: AppSettings,
    copy: UiCopy,
    maxWidth: Dp,
    canResend: Boolean,
    onAccept: (alwaysAcceptFromPeer: Boolean) -> Unit,
    onReject: () -> Unit,
    onCancel: () -> Unit,
    onResend: () -> Unit,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onViewAllFiles: () -> Unit,
    onPreviewImage: (PreviewImageState) -> Unit,
    onChangeFolder: () -> Unit,
) {
    val t = Teleport.tokens
    val outgoing = snapshot.direction == Direction.SEND
    val offer = !outgoing && snapshot.status == TransferStatus.WAITING
    val shape = bubbleShape(outgoing)
    val bg = if (outgoing) t.bubbleOut else t.bubbleIn
    val borderColor =
        if (offer) {
            t.accentStrong
        } else if (outgoing) {
            bg
        } else {
            t.border
        }
    val borderWidth = if (offer) TeleportDimens.PrimaryBorder else TeleportDimens.Hairline
    val tone = statusTone(snapshot.status)
    val singleImagePreview = resolveSingleImagePreview(snapshot, sentImageUri)

    Box(
        modifier = Modifier.fillMaxWidth(),
        contentAlignment = if (outgoing) Alignment.CenterEnd else Alignment.CenterStart,
    ) {
        Column(
            modifier =
                Modifier
                    .widthIn(max = maxWidth)
                    .fillMaxWidth()
                    .clip(shape)
                    .background(bg)
                    .border(borderWidth, borderColor, shape)
                    .padding(14.dp),
        ) {
            singleImagePreview?.let { img ->
                InlineImageThumbnail(uriString = img.uriString, onClick = { onPreviewImage(img) })
                Spacer(Modifier.height(10.dp))
            }
            TransferBubbleHeader(snapshot, settings.language, offer, copy, onCancel)
            Spacer(Modifier.height(10.dp))
            TransferBubbleProgress(snapshot, tone)
            Spacer(Modifier.height(8.dp))
            TransferBubbleStatus(snapshot, tone, rate, eta, settings, copy)
            TransferBubbleActions(
                snapshot, outgoing, offer, canResend, settings, copy,
                onAccept, onReject, onResend, onOpenFile, onShareFile, onViewAllFiles, onChangeFolder,
            )
            if (snapshot.timestampMs > 0L) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = clockText(snapshot.timestampMs),
                    style = MaterialTheme.typography.labelSmall,
                    color = t.textMuted,
                    modifier = Modifier.align(Alignment.End),
                )
            }
        }
    }
}

private fun resolveSingleImagePreview(
    snapshot: TransferSnapshot,
    sentImageUri: String?,
): PreviewImageState? {
    if (snapshot.totalFiles != 1) {
        return null
    }
    if (fileKindFor(snapshot.currentFileName, 1) != FileKind.IMAGE) {
        return null
    }
    val exported = snapshot.exportedFiles.firstOrNull { it.location.startsWith(CONTENT_URI_PREFIX) }
    if (exported != null) {
        return PreviewImageState(exported.location, exported.displayName, exported)
    }
    if (!sentImageUri.isNullOrBlank() && sentImageUri.startsWith(CONTENT_URI_PREFIX)) {
        return PreviewImageState(sentImageUri, snapshot.currentFileName, null)
    }
    return null
}

@Composable
private fun TransferBubbleHeader(
    snapshot: TransferSnapshot,
    language: String,
    offer: Boolean,
    copy: UiCopy,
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
    Row(verticalAlignment = Alignment.Top) {
        Icon(
            painter = painterResource(kind.icon),
            contentDescription = null,
            tint = t.text,
            modifier = Modifier.size(20.dp),
        )
        Spacer(Modifier.width(10.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.bodyLarge,
                fontWeight = FontWeight.SemiBold,
                color = t.text,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            ToneText(
                text = formatByteSize(snapshot.totalBytes, language),
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
            )
        }
        if (hasActiveTransfer(listOf(snapshot)) && !offer) {
            IconAction(
                icon = R.drawable.ic_dismiss,
                contentDescription = copy.cancelTransferLabel,
                onClick = onCancel,
            )
        }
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
    if (snapshot.totalFiles > 1) {
        val summaryLine =
            if (snapshot.files.isNotEmpty()) {
                val preview = snapshot.files.take(2).joinToString(" · ") { shortenMiddle(it.name, maxChars = 18) }
                val extra = snapshot.totalFiles - 2
                if (extra > 0) "$preview (${String.format(Locale.US, copy.moreFilesTemplate, extra)})" else preview
            } else {
                shortenMiddle(snapshot.currentFileName)
            }
        if (summaryLine.isNotBlank()) {
            Spacer(Modifier.height(2.dp))
            ToneText(
                text = summaryLine,
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
                maxLines = 2,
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
        showMulti -> MultiFilesActionButton(snapshot.totalFiles, copy, onViewAllFiles)
        !outgoing && snapshot.status == TransferStatus.COMPLETED && openableFiles.isNotEmpty() ->
            SingleFileDoneButtons(openableFiles.first(), copy, onOpenFile, onShareFile)
        !outgoing && snapshot.statusNoteKey == TransferNoteKey.DISK_FULL -> {
            Spacer(Modifier.height(10.dp))
            SecondaryButton(text = copy.chooseFolderLabel, icon = R.drawable.ic_folder, onClick = onChangeFolder)
        }
        showResend -> {
            Spacer(Modifier.height(10.dp))
            SecondaryButton(text = copy.resendLabel, icon = R.drawable.ic_arrow_clockwise, onClick = onResend)
        }
    }
}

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
    Spacer(Modifier.height(6.dp))
    val folder = formatSafTreeLabel(settings.receiveTreeUri) ?: copy.defaultFolderValue
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        ToneText(
            text = String.format(Locale.US, copy.saveToTemplate, folder),
            tone = Tone.MUTED,
            style = MaterialTheme.typography.bodySmall,
            maxLines = 2,
            modifier = Modifier.weight(1f),
        )
        QuietButton(text = copy.chooseFolderLabel, onClick = onChangeFolder)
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
        Text(text = copy.alwaysAcceptFromPeerLabel, style = MaterialTheme.typography.bodySmall, color = t.text)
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
    Spacer(Modifier.height(10.dp))
    SecondaryButton(
        text = String.format(Locale.US, copy.viewAllFilesTemplate, totalFiles),
        icon = R.drawable.ic_folder_open,
        onClick = onViewAllFiles,
        modifier = Modifier.fillMaxWidth(),
    )
}

@Composable
private fun SingleFileDoneButtons(
    file: ExportedFile,
    copy: UiCopy,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
) {
    Spacer(Modifier.height(10.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
        SecondaryButton(
            text = copy.openFileLabel,
            icon = R.drawable.ic_folder_open,
            onClick = { onOpenFile(file) },
            modifier = Modifier.weight(1f),
        )
        SecondaryButton(
            text = copy.shareLabel,
            icon = R.drawable.ic_share_android,
            onClick = { onShareFile(file) },
            modifier = Modifier.weight(1f),
        )
    }
}

private const val CONTENT_URI_PREFIX = "content://"

private fun statusTone(status: TransferStatus): Tone =
    when (status) {
        TransferStatus.COMPLETED -> Tone.SUCCESS
        TransferStatus.FAILED -> Tone.DANGER
        TransferStatus.REJECTED, TransferStatus.CANCELLED -> Tone.MUTED
        TransferStatus.SAVING, TransferStatus.RECONNECTING -> Tone.WARNING
        else -> Tone.ACCENT
    }

/**
 * Ô soạn trên Android: nút Ảnh/Video nhanh (Photo Picker), nút đính kèm (tệp/thư mục), nút dán từ bộ nhớ tạm,
 * ô nhập nhiều dòng và nút Gửi. Đệm `navigationBarsPadding()` trên nền thanh để tràn mép sạch.
 */
@Composable
private fun ChatComposer(
    text: String,
    copy: UiCopy,
    enabled: Boolean,
    onTextChange: (String) -> Unit,
    onSend: () -> Unit,
    onSendUris: (List<Uri>) -> Unit,
    onSendTreeUri: (Uri) -> Unit,
    onClipboardEmpty: () -> Unit,
) {
    val t = Teleport.tokens
    val clipboard = LocalClipboardManager.current
    var showAttachSheet by remember { mutableStateOf(false) }
    val photoPicker =
        rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia()) { uris ->
            if (uris.isNotEmpty()) onSendUris(uris)
        }
    val filePicker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
            if (uris.isNotEmpty()) onSendUris(uris)
        }
    val folderPicker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onSendTreeUri(uri)
        }
    val launchPhotos = {
        photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo))
    }
    Column(modifier = Modifier.fillMaxWidth().background(t.surface).navigationBarsPadding()) {
        HorizontalDivider(color = t.border)
        ComposerBarRow(
            text = text,
            copy = copy,
            enabled = enabled,
            onPickPhotos = launchPhotos,
            onOpenAttach = { showAttachSheet = true },
            onPaste = {
                val clip = clipboard.getText()?.text?.trim().orEmpty()
                if (clip.isEmpty()) onClipboardEmpty() else onTextChange(if (text.isBlank()) clip else "$text\n$clip")
            },
            onTextChange = onTextChange,
            onSend = onSend,
        )
    }
    if (showAttachSheet) {
        AttachPickerSheet(
            copy = copy,
            onDismiss = { showAttachSheet = false },
            onPickPhotos = launchPhotos,
            onPickFiles = { filePicker.launch(arrayOf("*/*")) },
            onPickFolder = { folderPicker.launch(null) },
        )
    }
}

@Composable
private fun ComposerBarRow(
    text: String,
    copy: UiCopy,
    enabled: Boolean,
    onPickPhotos: () -> Unit,
    onOpenAttach: () -> Unit,
    onPaste: () -> Unit,
    onTextChange: (String) -> Unit,
    onSend: () -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 8.dp),
        verticalAlignment = Alignment.Bottom,
    ) {
        IconAction(
            icon = R.drawable.ic_image,
            contentDescription = copy.attachPhotosLabel,
            onClick = onPickPhotos,
            enabled = enabled,
        )
        IconAction(
            icon = R.drawable.ic_attach,
            contentDescription = copy.attachLabel,
            onClick = onOpenAttach,
            enabled = enabled,
        )
        IconAction(
            icon = R.drawable.ic_clipboard_paste,
            contentDescription = copy.pasteClipboardLabel,
            onClick = onPaste,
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
            enabled = enabled && text.isNotBlank(),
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
