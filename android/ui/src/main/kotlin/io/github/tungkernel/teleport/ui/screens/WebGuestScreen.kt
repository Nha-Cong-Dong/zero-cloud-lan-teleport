package io.github.tungkernel.teleport.ui.screens

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.WebGuestSessionState
import io.github.tungkernel.teleport.app.WebGuestTimelineItem
import io.github.tungkernel.teleport.net.WebGuestScope
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.WebGuestCopy
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.ImagePreviewDialog
import io.github.tungkernel.teleport.ui.components.PageTopBar
import io.github.tungkernel.teleport.ui.components.PhotoBatchAlbumDialog
import io.github.tungkernel.teleport.ui.components.PreviewImageItem
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.copyForLanguage
import io.github.tungkernel.teleport.ui.needsSeparator
import io.github.tungkernel.teleport.ui.separatorText
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.webGuestCopyFor
import java.util.Locale

private val WIDE_PANEL_WIDTH = 336.dp

/**
 * Màn hình Chia sẻ qua trình duyệt đầy đủ trên Android — đồng bộ bố cục chat/file 2 chiều,
 * bảng QR/PIN/IP/đếm ngược, duyệt nhận và tùy chọn phiên với `WebGuestPage` bản Desktop.
 */
@Composable
fun WebGuestScreen(
    session: WebGuestSessionState?,
    language: String,
    wide: Boolean,
    modifier: Modifier = Modifier,
    onBack: () -> Unit,
    onStart: (WebGuestScope) -> Unit,
    onRestartWith: (WebGuestScope, Boolean) -> Unit,
    onStop: () -> Unit,
    onShareUris: (List<Uri>, String?) -> Unit,
    onShareFolder: (Uri, String?) -> Unit,
    onRemoveShared: (String) -> Unit,
    onSendText: (String, String?) -> Unit,
    onResolveApproval: (String, Boolean) -> Unit,
    onCancelUpload: (String) -> Unit,
    onSelectIp: (String) -> Unit,
    onExtend: () -> Unit,
    onUpdateAutoAccept: (Boolean) -> Unit,
    onUpdateTimeout: (Long) -> Unit,
    onOpenReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onShareReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onCopiedNotice: (String) -> Unit,
) {
    val wgCopy = remember(language) { webGuestCopyFor(language) }
    val uiCopy = remember(language) { copyForLanguage(language) }
    val t = Teleport.tokens
    var selectedPeerId by rememberSaveable { mutableStateOf<String?>(null) }
    var showQrCardMobile by rememberSaveable { mutableStateOf(true) }
    var showQrZoom by remember { mutableStateOf(false) }
    var showOptions by remember { mutableStateOf(false) }

    val pickFilesLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
            if (uris.isNotEmpty()) onShareUris(uris, selectedPeerId)
        }
    val pickFolderLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onShareFolder(uri, selectedPeerId)
        }

    Column(modifier = modifier.fillMaxSize().background(t.surface)) {
        WebGuestTopBar(
            session = session,
            wide = wide,
            wgCopy = wgCopy,
            onBack = onBack,
            onToggleMobileQr = { showQrCardMobile = !showQrCardMobile },
            onOpenOptions = { showOptions = true },
        )
        HorizontalDivider(color = t.border)
        if (session == null) {
            WebGuestInactiveScreen(wgCopy = wgCopy, onStart = onStart, modifier = Modifier.weight(1f))
        } else {
            WebGuestActiveContent(
                session = session, wgCopy = wgCopy, uiCopy = uiCopy, wide = wide, showQrCardMobile = showQrCardMobile,
                selectedPeerId = selectedPeerId, onSelectPeer = { selectedPeerId = it },
                onPickFiles = { pickFilesLauncher.launch(arrayOf("*/*")) },
                onPickFolder = { pickFolderLauncher.launch(null) },
                onRemoveShared = onRemoveShared, onSendText = { onSendText(it, selectedPeerId) },
                onResolveApproval = onResolveApproval, onCancelUpload = onCancelUpload,
                onSelectIp = onSelectIp, onExtend = onExtend, onEnlargeQr = { showQrZoom = true },
                onOpenOptions = { showOptions = true }, onStop = onStop,
                onOpenReceived = onOpenReceived, onShareReceived = onShareReceived,
                onCopiedNotice = onCopiedNotice, modifier = Modifier.weight(1f).fillMaxWidth(),
            )
        }
    }

    if (session != null) {
        WebGuestModals(
            session = session, wgCopy = wgCopy, showQrZoom = showQrZoom, showOptions = showOptions,
            onDismissQr = { showQrZoom = false }, onDismissOptions = { showOptions = false },
            onApplyScopeOrOneShot = { s, o ->
                showOptions = false
                onRestartWith(s, o)
            },
            onUpdateAutoAccept = onUpdateAutoAccept, onUpdateTimeout = onUpdateTimeout,
        )
    }
}

@Composable
private fun WebGuestModals(
    session: WebGuestSessionState,
    wgCopy: WebGuestCopy,
    showQrZoom: Boolean,
    showOptions: Boolean,
    onDismissQr: () -> Unit,
    onDismissOptions: () -> Unit,
    onApplyScopeOrOneShot: (WebGuestScope, Boolean) -> Unit,
    onUpdateAutoAccept: (Boolean) -> Unit,
    onUpdateTimeout: (Long) -> Unit,
) {
    if (showQrZoom) WebGuestQrZoomDialog(session = session, wgCopy = wgCopy, onDismiss = onDismissQr)
    if (showOptions) {
        WebGuestOptionsSheet(
            session = session,
            wgCopy = wgCopy,
            onApplyScopeOrOneShot = onApplyScopeOrOneShot,
            onUpdateAutoAccept = onUpdateAutoAccept,
            onUpdateTimeout = onUpdateTimeout,
            onDismiss = onDismissOptions,
        )
    }
}

@Composable
private fun WebGuestTopBar(
    session: WebGuestSessionState?,
    wide: Boolean,
    wgCopy: WebGuestCopy,
    onBack: () -> Unit,
    onToggleMobileQr: () -> Unit,
    onOpenOptions: () -> Unit,
) {
    val onlineCount = session?.peers?.count { it.online } ?: 0
    val subtitle =
        when {
            session == null -> null
            onlineCount > 0 -> String.format(Locale.US, wgCopy.connectedCountTemplate, onlineCount)
            else -> wgCopy.waitingClientsLabel
        }
    PageTopBar(
        title = wgCopy.title,
        subtitle = subtitle,
        onBack = onBack,
        backLabel = wgCopy.backLabel,
        actions = {
            if (session != null) {
                if (!wide) {
                    IconAction(
                        icon = R.drawable.ic_qr_code,
                        contentDescription = wgCopy.showQrLabel,
                        onClick = onToggleMobileQr,
                    )
                }
                IconAction(
                    icon = R.drawable.ic_settings,
                    contentDescription = wgCopy.optionsLabel,
                    onClick = onOpenOptions,
                )
            }
        },
    )
}

@Composable
private fun WebGuestActiveContent(
    session: WebGuestSessionState,
    wgCopy: WebGuestCopy,
    uiCopy: UiCopy,
    wide: Boolean,
    showQrCardMobile: Boolean,
    selectedPeerId: String?,
    onSelectPeer: (String?) -> Unit,
    onPickFiles: () -> Unit,
    onPickFolder: () -> Unit,
    onRemoveShared: (String) -> Unit,
    onSendText: (String) -> Unit,
    onResolveApproval: (String, Boolean) -> Unit,
    onCancelUpload: (String) -> Unit,
    onSelectIp: (String) -> Unit,
    onExtend: () -> Unit,
    onEnlargeQr: () -> Unit,
    onOpenOptions: () -> Unit,
    onStop: () -> Unit,
    onOpenReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onShareReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onCopiedNotice: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    val panel: @Composable () -> Unit = {
        WebGuestSessionPanel(
            session = session,
            wgCopy = wgCopy,
            onCopiedNotice = onCopiedNotice,
            onEnlargeQr = onEnlargeQr,
            onSelectIp = onSelectIp,
            onExtend = onExtend,
            onOpenOptions = onOpenOptions,
            onStop = onStop,
        )
    }
    val conversation: @Composable (Modifier) -> Unit = { convMod ->
        WebGuestConversationPane(
            session = session,
            wgCopy = wgCopy,
            uiCopy = uiCopy,
            selectedPeerId = selectedPeerId,
            onSelectPeer = onSelectPeer,
            onPickFiles = onPickFiles,
            onPickFolder = onPickFolder,
            onRemoveShared = onRemoveShared,
            onSendText = onSendText,
            onResolveApproval = onResolveApproval,
            onCancelUpload = onCancelUpload,
            onOpenReceived = onOpenReceived,
            onShareReceived = onShareReceived,
            onCopiedNotice = onCopiedNotice,
            modifier = convMod,
        )
    }
    if (wide) {
        Row(modifier = modifier) {
            conversation(Modifier.weight(1f).fillMaxHeight())
            VerticalDivider(color = t.border)
            Box(
                modifier =
                    Modifier
                        .width(WIDE_PANEL_WIDTH)
                        .fillMaxHeight()
                        .verticalScroll(rememberScrollState())
                        .padding(14.dp),
            ) {
                panel()
            }
        }
    } else {
        Column(modifier = modifier) {
            if (showQrCardMobile) {
                Box(modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) { panel() }
            }
            conversation(Modifier.weight(1f).fillMaxWidth())
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun WebGuestInactiveScreen(
    wgCopy: WebGuestCopy,
    onStart: (WebGuestScope) -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    var chosenScope by rememberSaveable { mutableStateOf(WebGuestScope.BOTH) }
    Column(
        modifier =
            modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(
            painter = painterResource(R.drawable.ic_globe),
            contentDescription = null,
            tint = t.accentStrong,
            modifier = Modifier.size(48.dp),
        )
        Spacer(Modifier.size(16.dp))
        Text(
            text = wgCopy.subtitleInactive,
            style = MaterialTheme.typography.bodyMedium,
            color = t.textMuted,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.size(16.dp))
        FlowRow(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            listOf(
                WebGuestScope.BOTH to wgCopy.scopeBoth,
                WebGuestScope.RECEIVE_ONLY to wgCopy.scopeReceiveOnly,
                WebGuestScope.SEND_ONLY to wgCopy.scopeSendOnly,
                WebGuestScope.DROP_ONLY to wgCopy.scopeDropOnly,
            ).forEach { (sc, lbl) ->
                FilterChip(
                    selected = chosenScope == sc,
                    onClick = { chosenScope = sc },
                    label = { Text(lbl) },
                )
            }
        }
        Spacer(Modifier.size(20.dp))
        PrimaryButton(
            text = wgCopy.startButton,
            onClick = { onStart(chosenScope) },
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

@Composable
private fun WebGuestConversationPane(
    session: WebGuestSessionState,
    wgCopy: WebGuestCopy,
    uiCopy: UiCopy,
    selectedPeerId: String?,
    onSelectPeer: (String?) -> Unit,
    onPickFiles: () -> Unit,
    onPickFolder: () -> Unit,
    onRemoveShared: (String) -> Unit,
    onSendText: (String) -> Unit,
    onResolveApproval: (String, Boolean) -> Unit,
    onCancelUpload: (String) -> Unit,
    onOpenReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onShareReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onCopiedNotice: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    val clipboard = LocalClipboardManager.current
    val listState = rememberLazyListState()
    var previewRequest by remember { mutableStateOf<WebGuestPhotoPreviewRequest?>(null) }

    val visibleTimeline =
        remember(session.timeline, selectedPeerId) {
            val pid = selectedPeerId ?: return@remember session.timeline
            session.timeline.filter { it.peerId == null || it.peerId == pid }
        }
    val callbacks =
        rememberWebGuestCallbacks(
            clipboard = clipboard,
            onRemoveShared = onRemoveShared,
            onOpenReceived = onOpenReceived,
            onShareReceived = onShareReceived,
            onResolveApproval = onResolveApproval,
            onCopiedNotice = onCopiedNotice,
            onPreviewPhotos = { req -> previewRequest = req },
        )
    WebGuestAutoScrollEffect(visibleTimeline, selectedPeerId, listState)

    Column(modifier = modifier.imePadding()) {
        if (session.peers.isNotEmpty()) {
            WebGuestPeerFilterBar(session.peers, selectedPeerId, wgCopy, onSelectPeer)
            HorizontalDivider(color = t.border)
        }
        WebGuestTransferBar(session.activeTransfers, wgCopy, onCancelUpload)
        WebGuestTimelineBody(
            items = visibleTimeline,
            scope = session.scope,
            listState = listState,
            wgCopy = wgCopy,
            uiCopy = uiCopy,
            callbacks = callbacks,
            modifier = Modifier.weight(1f).fillMaxWidth(),
        )
        HorizontalDivider(color = t.border)
        WebGuestComposerBar(
            canShareFiles = session.scope.allowsDownload,
            wgCopy = wgCopy,
            onPickFiles = onPickFiles,
            onPickFolder = onPickFolder,
            onSendText = onSendText,
        )
    }

    previewRequest?.let { req ->
        WebGuestPhotoPreviewOverlay(
            request = req,
            visibleTimeline = visibleTimeline,
            uiCopy = uiCopy,
            callbacks = callbacks,
            onDismiss = { previewRequest = null },
            onUpdateRequest = { previewRequest = it },
        )
    }
}

@Composable
private fun rememberWebGuestCallbacks(
    clipboard: androidx.compose.ui.platform.ClipboardManager,
    onRemoveShared: (String) -> Unit,
    onOpenReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onShareReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onResolveApproval: (String, Boolean) -> Unit,
    onCopiedNotice: (String) -> Unit,
    onPreviewPhotos: (WebGuestPhotoPreviewRequest) -> Unit,
): WebGuestTimelineCallbacks =
    remember(onRemoveShared, onOpenReceived, onShareReceived, onResolveApproval, onCopiedNotice) {
        WebGuestTimelineCallbacks(
            onCopyText = { text ->
                clipboard.setText(AnnotatedString(text))
                onCopiedNotice(text.take(COPY_PREVIEW_LEN))
            },
            onRemoveShared = onRemoveShared,
            onOpenReceived = onOpenReceived,
            onShareReceived = onShareReceived,
            onResolveApproval = onResolveApproval,
            onPreviewPhotos = onPreviewPhotos,
        )
    }

@Composable
private fun WebGuestPhotoPreviewOverlay(
    request: WebGuestPhotoPreviewRequest,
    visibleTimeline: List<WebGuestTimelineItem>,
    uiCopy: UiCopy,
    callbacks: WebGuestTimelineCallbacks,
    onDismiss: () -> Unit,
    onUpdateRequest: (WebGuestPhotoPreviewRequest?) -> Unit,
) {
    val findReceived: (PreviewImageItem) -> WebGuestTimelineItem.ReceivedFile? = { item ->
        visibleTimeline
            .filterIsInstance<WebGuestTimelineItem.ReceivedFile>()
            .firstOrNull { it.id == item.transferId || it.location == item.uriString }
    }
    val onOpen: (PreviewImageItem) -> Unit = { item -> findReceived(item)?.let(callbacks.onOpenReceived) }
    val onShare: (PreviewImageItem) -> Unit = { item -> findReceived(item)?.let(callbacks.onShareReceived) }
    val onDelete: ((PreviewImageItem) -> Unit)? =
        if (request.isShared) {
            { item ->
                if (item.transferId.isNotBlank()) callbacks.onRemoveShared(item.transferId)
                val remaining = request.items.filterNot { it.transferId == item.transferId }
                if (remaining.isEmpty()) {
                    onDismiss()
                } else {
                    onUpdateRequest(
                        request.copy(
                            items = remaining,
                            startIndex = request.startIndex.coerceIn(0, remaining.lastIndex),
                        ),
                    )
                }
            }
        } else {
            null
        }
    if (request.openAsAlbum && request.items.size >= 2) {
        PhotoBatchAlbumDialog(
            items = request.items,
            subtitle = request.subtitle,
            copy = uiCopy,
            onDismiss = onDismiss,
            onOpenExternal = onOpen,
            onShare = onShare,
            onDeleteItem = onDelete,
        )
    } else {
        ImagePreviewDialog(
            items = request.items,
            initialIndex = request.startIndex.coerceIn(0, request.items.lastIndex),
            copy = uiCopy,
            onDismiss = onDismiss,
            onOpenExternal = onOpen,
            onShare = onShare,
            onDelete = onDelete,
        )
    }
}

@Composable
private fun WebGuestPeerFilterBar(
    peers: List<io.github.tungkernel.teleport.net.WebGuestPeerInfo>,
    selectedPeerId: String?,
    wgCopy: WebGuestCopy,
    onSelectPeer: (String?) -> Unit,
) {
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState())
                .padding(horizontal = 12.dp, vertical = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        FilterChip(
            selected = selectedPeerId == null,
            onClick = { onSelectPeer(null) },
            label = { Text(wgCopy.allBrowsersChip) },
        )
        peers.forEach { peer ->
            FilterChip(
                selected = selectedPeerId == peer.id,
                onClick = { onSelectPeer(peer.id) },
                label = { Text(peer.name) },
            )
        }
    }
}

@Composable
private fun WebGuestTimelineBody(
    items: List<WebGuestTimelineItem>,
    scope: WebGuestScope,
    listState: androidx.compose.foundation.lazy.LazyListState,
    wgCopy: WebGuestCopy,
    uiCopy: UiCopy,
    callbacks: WebGuestTimelineCallbacks,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    if (items.isEmpty()) {
        Box(modifier = modifier.padding(24.dp), contentAlignment = Alignment.Center) {
            val emptyText =
                when (scope) {
                    WebGuestScope.SEND_ONLY -> wgCopy.emptySendOnlyHint
                    WebGuestScope.DROP_ONLY -> wgCopy.emptyDropOnlyHint
                    else -> wgCopy.emptyTimelineHint
                }
            Text(
                text = emptyText,
                style = MaterialTheme.typography.bodyMedium,
                color = t.textMuted,
                textAlign = TextAlign.Center,
            )
        }
        return
    }
    val rows = remember(items, uiCopy) { buildWebGuestTimelineRows(items, uiCopy) }
    val reversedRows = remember(rows) { rows.asReversed() }
    LazyColumn(
        state = listState,
        reverseLayout = true,
        modifier = modifier,
        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp, Alignment.Top),
    ) {
        items(reversedRows, key = { it.key }) { row ->
            WebGuestDisplayRowContent(
                row = row,
                wgCopy = wgCopy,
                callbacks = callbacks,
            )
        }
    }
}

@Composable
private fun WebGuestAutoScrollEffect(
    visibleTimeline: List<WebGuestTimelineItem>,
    selectedPeerId: String?,
    listState: androidx.compose.foundation.lazy.LazyListState,
) {
    var prevLastId by remember(selectedPeerId) { mutableStateOf(visibleTimeline.lastOrNull()?.id) }
    LaunchedEffect(visibleTimeline.lastOrNull()?.id, visibleTimeline.size) {
        val lastId = visibleTimeline.lastOrNull()?.id
        if (lastId != null && lastId != prevLastId && listState.firstVisibleItemIndex <= 1) {
            listState.animateScrollToItem(0)
        }
        prevLastId = lastId
    }
}

@Composable
private fun WebGuestDisplayRowContent(
    row: WebGuestDisplayRow,
    wgCopy: WebGuestCopy,
    callbacks: WebGuestTimelineCallbacks,
) {
    val t = Teleport.tokens
    Column {
        if (row.separator != null) {
            Text(
                text = row.separator,
                style = MaterialTheme.typography.bodySmall,
                color = t.textMuted,
                modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp),
                textAlign = TextAlign.Center,
            )
        }
        when (val entry = row.entry) {
            is WebGuestRowEntry.Single -> WebGuestTimelineRow(entry.item, wgCopy, callbacks)
            is WebGuestRowEntry.SharedPhotos ->
                WebGuestSharedPhotoGroupRow(
                    items = entry.items,
                    wgCopy = wgCopy,
                    onRemoveAll = { ids -> ids.forEach(callbacks.onRemoveShared) },
                    onPreviewPhotos = callbacks.onPreviewPhotos,
                )
            is WebGuestRowEntry.ReceivedPhotos ->
                WebGuestReceivedPhotoGroupRow(
                    items = entry.items,
                    wgCopy = wgCopy,
                    onOpen = callbacks.onOpenReceived,
                    onShare = callbacks.onShareReceived,
                    onPreviewPhotos = callbacks.onPreviewPhotos,
                )
        }
    }
}

private const val SHARED_PHOTO_GROUP_WINDOW_MS = 5_000L
private const val RECEIVED_PHOTO_GROUP_WINDOW_MS = 30_000L

private sealed interface WebGuestRowEntry {
    val key: String
    val timestampMs: Long

    data class Single(val item: WebGuestTimelineItem) : WebGuestRowEntry {
        override val key: String = item.id
        override val timestampMs: Long = item.timestampMs
    }

    data class SharedPhotos(val items: List<WebGuestTimelineItem.SharedItem>) : WebGuestRowEntry {
        override val key: String = "sp:${items.first().id}"
        override val timestampMs: Long = items.first().timestampMs
    }

    data class ReceivedPhotos(val items: List<WebGuestTimelineItem.ReceivedFile>) : WebGuestRowEntry {
        override val key: String = "rp:${items.first().id}"
        override val timestampMs: Long = items.first().timestampMs
    }
}

private data class WebGuestDisplayRow(
    val entry: WebGuestRowEntry,
    val separator: String?,
) {
    val key: String get() = entry.key
}

private fun isSharedPhotoEntry(item: WebGuestTimelineItem): Boolean = item is WebGuestTimelineItem.SharedItem

private fun isReceivedPhotoEntry(item: WebGuestTimelineItem): Boolean = item is WebGuestTimelineItem.ReceivedFile

private fun buildWebGuestTimelineRows(
    items: List<WebGuestTimelineItem>,
    uiCopy: UiCopy,
): List<WebGuestDisplayRow> {
    val entries = groupWebGuestPhotoEntries(items)
    val nowMs = System.currentTimeMillis()
    var prevTs: Long? = null
    return entries.map { entry ->
        val ts = entry.timestampMs
        val sep =
            if (ts > 0L && needsSeparator(prevTs, ts)) {
                separatorText(ts, nowMs, uiCopy).ifBlank { null }
            } else {
                null
            }
        if (ts > 0L) prevTs = ts
        WebGuestDisplayRow(entry, sep)
    }
}

private fun collectSharedPhotoRun(
    items: List<WebGuestTimelineItem>,
    start: Int,
): List<WebGuestTimelineItem.SharedItem> {
    val first = items[start] as WebGuestTimelineItem.SharedItem
    val run = mutableListOf(first)
    var j = start + 1
    while (j < items.size && isSharedPhotoEntry(items[j])) {
        val next = items[j] as WebGuestTimelineItem.SharedItem
        if (kotlin.math.abs(next.timestampMs - run.last().timestampMs) > SHARED_PHOTO_GROUP_WINDOW_MS) break
        run.add(next)
        j++
    }
    return run
}

private fun collectReceivedPhotoRun(
    items: List<WebGuestTimelineItem>,
    start: Int,
): List<WebGuestTimelineItem.ReceivedFile> {
    val first = items[start] as WebGuestTimelineItem.ReceivedFile
    val run = mutableListOf(first)
    var j = start + 1
    while (j < items.size && isReceivedPhotoEntry(items[j])) {
        val next = items[j] as WebGuestTimelineItem.ReceivedFile
        if (kotlin.math.abs(next.timestampMs - run.last().timestampMs) > RECEIVED_PHOTO_GROUP_WINDOW_MS) break
        run.add(next)
        j++
    }
    return run
}

private fun groupWebGuestPhotoEntries(items: List<WebGuestTimelineItem>): List<WebGuestRowEntry> {
    val out = mutableListOf<WebGuestRowEntry>()
    var idx = 0
    while (idx < items.size) {
        val cur = items[idx]
        when {
            isSharedPhotoEntry(cur) -> {
                val run = collectSharedPhotoRun(items, idx)
                out.add(if (run.size >= 2) WebGuestRowEntry.SharedPhotos(run) else WebGuestRowEntry.Single(cur))
                idx += run.size
            }
            isReceivedPhotoEntry(cur) -> {
                val run = collectReceivedPhotoRun(items, idx)
                out.add(if (run.size >= 2) WebGuestRowEntry.ReceivedPhotos(run) else WebGuestRowEntry.Single(cur))
                idx += run.size
            }
            else -> {
                out.add(WebGuestRowEntry.Single(cur))
                idx++
            }
        }
    }
    return out
}

@Composable
private fun WebGuestComposerBar(
    canShareFiles: Boolean,
    wgCopy: WebGuestCopy,
    onPickFiles: () -> Unit,
    onPickFolder: () -> Unit,
    onSendText: (String) -> Unit,
) {
    val t = Teleport.tokens
    var draft by rememberSaveable { mutableStateOf("") }
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .background(t.surface)
                .navigationBarsPadding()
                .padding(horizontal = 8.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        if (canShareFiles) {
            IconAction(icon = R.drawable.ic_attach, contentDescription = wgCopy.pickFilesDesc, onClick = onPickFiles)
            IconAction(icon = R.drawable.ic_folder, contentDescription = wgCopy.pickFolderDesc, onClick = onPickFolder)
        }
        Surface(
            modifier = Modifier.weight(1f),
            shape = RoundedCornerShape(20.dp),
            color = t.surfaceRaised,
            border = BorderStroke(1.dp, t.border),
        ) {
            Box(
                modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                contentAlignment = Alignment.CenterStart,
            ) {
                if (draft.isEmpty()) {
                    Text(
                        text = wgCopy.messagePlaceholder,
                        style = MaterialTheme.typography.bodyMedium,
                        color = t.textMuted,
                    )
                }
                BasicTextField(
                    value = draft,
                    onValueChange = { draft = it },
                    textStyle = MaterialTheme.typography.bodyMedium.copy(color = t.text),
                    cursorBrush = SolidColor(t.accentStrong),
                    maxLines = 4,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
        PrimaryButton(
            text = wgCopy.sendButton,
            enabled = draft.isNotBlank(),
            onClick = {
                val clean = draft.trim()
                if (clean.isNotEmpty()) {
                    onSendText(clean)
                    draft = ""
                }
            },
        )
    }
}

private const val COPY_PREVIEW_LEN = 32
