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
import io.github.tungkernel.teleport.ui.components.PageTopBar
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
        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp, Alignment.CenterHorizontally),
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

    val visibleTimeline =
        remember(session.timeline, selectedPeerId) {
            val pid = selectedPeerId ?: return@remember session.timeline
            session.timeline.filter { it.peerId == null || it.peerId == pid }
        }
    LaunchedEffect(visibleTimeline.size) {
        if (visibleTimeline.isNotEmpty()) listState.animateScrollToItem(visibleTimeline.lastIndex)
    }

    Column(modifier = modifier.imePadding()) {
        if (session.peers.isNotEmpty()) {
            WebGuestPeerFilterBar(session.peers, selectedPeerId, wgCopy, onSelectPeer)
            HorizontalDivider(color = t.border)
        }
        WebGuestTransferBar(session.activeTransfers, wgCopy, onCancelUpload)
        WebGuestTimelineBody(
            items = visibleTimeline, scope = session.scope, listState = listState, wgCopy = wgCopy, uiCopy = uiCopy,
            onCopyText = { text ->
                clipboard.setText(AnnotatedString(text))
                onCopiedNotice(text.take(COPY_PREVIEW_LEN))
            },
            onRemoveShared = onRemoveShared, onOpenReceived = onOpenReceived,
            onShareReceived = onShareReceived, onResolveApproval = onResolveApproval,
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
    onCopyText: (String) -> Unit,
    onRemoveShared: (String) -> Unit,
    onOpenReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onShareReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onResolveApproval: (String, Boolean) -> Unit,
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
    LazyColumn(
        state = listState,
        modifier = modifier,
        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        items(rows, key = { it.first.id }) { (item, separator) ->
            Column {
                if (separator != null) {
                    Text(
                        text = separator,
                        style = MaterialTheme.typography.bodySmall,
                        color = t.textMuted,
                        modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp),
                        textAlign = TextAlign.Center,
                    )
                }
                WebGuestTimelineRow(
                    item = item,
                    wgCopy = wgCopy,
                    onCopyText = onCopyText,
                    onRemoveShared = onRemoveShared,
                    onOpenReceived = onOpenReceived,
                    onShareReceived = onShareReceived,
                    onResolveApproval = onResolveApproval,
                )
            }
        }
    }
}

private fun buildWebGuestTimelineRows(
    items: List<WebGuestTimelineItem>,
    uiCopy: UiCopy,
): List<Pair<WebGuestTimelineItem, String?>> {
    val nowMs = System.currentTimeMillis()
    var prevTs: Long? = null
    return items.map { item ->
        val ts = item.timestampMs
        val sep =
            if (ts > 0L && needsSeparator(prevTs, ts)) {
                separatorText(ts, nowMs, uiCopy).ifBlank { null }
            } else {
                null
            }
        if (ts > 0L) prevTs = ts
        item to sep
    }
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
