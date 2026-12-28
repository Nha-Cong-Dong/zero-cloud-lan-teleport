package io.github.tungkernel.teleport.ui.screens

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.ui.PendingShare
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.clockText
import io.github.tungkernel.teleport.ui.components.DeviceAvatar
import io.github.tungkernel.teleport.ui.components.EmptyState
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.NoticeBanner
import io.github.tungkernel.teleport.ui.components.PeerQuickActionsSheet
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.displayNameForPeer
import io.github.tungkernel.teleport.ui.formatPercent
import io.github.tungkernel.teleport.ui.formatShareItemsCount
import io.github.tungkernel.teleport.ui.hasActiveTransfer
import io.github.tungkernel.teleport.ui.peerLatestPreviewLine
import io.github.tungkernel.teleport.ui.presenceLine
import io.github.tungkernel.teleport.ui.sortPeersForHome
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.theme.TeleportSheetShape
import io.github.tungkernel.teleport.ui.transferStatusLabel
import io.github.tungkernel.teleport.ui.webGuestCopyFor
import java.util.Locale

/**
 * Trang chính, cùng bố cục với thanh bên của bản máy tính: logo + tên ứng dụng, danh sách máy đã ghép đôi
 * sắp xếp theo hoạt động (chờ nhận/đang truyền → trực tuyến → gần nhất), nút “Ghép đôi máy mới” và thẻ “Máy này”.
 */
@Composable
fun HomeScreen(
    peers: List<PeerStatus>,
    osById: Map<String, String>,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    unreadByPeer: Map<String, Int>,
    selectedPeerId: String?,
    pendingShare: PendingShare?,
    deviceName: String,
    stealth: Boolean,
    language: String,
    localEndpoints: List<String>,
    activeTransfers: Int,
    copy: UiCopy,
    sidebar: Boolean,
    modifier: Modifier = Modifier,
    pinnedPeerIds: Set<String> = emptySet(),
    nicknames: Map<String, String> = emptyMap(),
    onSelectPeer: (PeerStatus) -> Unit,
    onSendShareToPeers: (List<String>) -> Unit = {},
    onOpenPeerInfo: (PeerStatus) -> Unit,
    onConnectPeer: (PeerStatus) -> Unit,
    onUnpairPeer: (PeerStatus) -> Unit,
    onCancelShare: () -> Unit,
    onPairNew: () -> Unit,
    onOpenSettings: () -> Unit,
    onCopiedAddress: (String) -> Unit,
    webGuestRunning: Boolean = false,
    onOpenWebGuest: () -> Unit = {},
    onShareToWebGuest: () -> Unit = {},
) {
    val t = Teleport.tokens
    val state = rememberHomeScreenState(pendingShare)
    val sortedPeers =
        remember(peers, messages, transfers, pinnedPeerIds, nicknames, state.filterQuery) {
            filterAndSortHomePeers(peers, messages, transfers, pinnedPeerIds, nicknames, state.filterQuery)
        }
    Column(modifier = modifier.background(if (sidebar) t.sidebar else t.surface)) {
        HomeHeader(
            copy = copy,
            language = language,
            webGuestRunning = webGuestRunning,
            onPairNew = onPairNew,
            onOpenWebGuest = onOpenWebGuest,
            onOpenSettings = onOpenSettings,
        )
        HomeTopBanners(
            hasLocalEndpoint = localEndpoints.isNotEmpty(),
            pendingShare = pendingShare,
            canMultiSelect = pendingShare != null && peers.size >= 2,
            multiSelectMode = state.multiSelectMode,
            selectedCount = state.multiSelectIds.size,
            language = language,
            copy = copy,
            onToggleMultiSelect = { state.toggleMultiSelect() },
            onConfirmMultiSend = {
                if (state.multiSelectIds.isNotEmpty()) onSendShareToPeers(state.multiSelectIds.toList())
            },
            onShareToWebGuest = onShareToWebGuest,
            onCancelShare = onCancelShare,
        )
        if (peers.size >= MIN_PEERS_FOR_FILTER) {
            HomeFilterField(state.filterQuery, copy.filterDevicesHint) { state.filterQuery = it }
        }
        HomePeerList(
            sortedPeers, osById, messages, transfers, unreadByPeer, selectedPeerId, pinnedPeerIds, nicknames,
            state.multiSelectMode, state.multiSelectIds, language, copy, Modifier.weight(1f).fillMaxWidth(),
            onSelectPeer = { peer ->
                if (state.multiSelectMode) state.togglePeerSelection(peer.deviceId) else onSelectPeer(peer)
            },
            onLongPressPeer = { state.quickActionPeer = it },
            onConnectPeer = onConnectPeer,
            onPairNew = onPairNew,
        )
        ThisDeviceCard(deviceName, stealth, activeTransfers, copy) { state.showThisDeviceSheet = true }
    }
    HomeScreenOverlays(
        state, deviceName, localEndpoints, peers, transfers, copy,
        onCopiedAddress, onOpenSettings, onSelectPeer, onConnectPeer, onOpenPeerInfo, onUnpairPeer,
    )
}

private class HomeScreenState {
    var filterQuery by mutableStateOf("")
    var multiSelectIds by mutableStateOf(emptySet<String>())
    var multiSelectMode by mutableStateOf(false)
    var quickActionPeer by mutableStateOf<PeerStatus?>(null)
    var unpairTarget by mutableStateOf<PeerStatus?>(null)
    var showThisDeviceSheet by mutableStateOf(false)

    fun toggleMultiSelect() {
        multiSelectMode = !multiSelectMode
        if (!multiSelectMode) multiSelectIds = emptySet()
    }

    fun togglePeerSelection(deviceId: String) {
        multiSelectIds = toggleMultiSelectId(multiSelectIds, deviceId)
    }
}

@Composable
private fun rememberHomeScreenState(pendingShare: PendingShare?): HomeScreenState =
    remember(pendingShare) { HomeScreenState() }

@Composable
private fun HomeScreenOverlays(
    state: HomeScreenState,
    deviceName: String,
    localEndpoints: List<String>,
    peers: List<PeerStatus>,
    transfers: List<TransferSnapshot>,
    copy: UiCopy,
    onCopiedAddress: (String) -> Unit,
    onOpenSettings: () -> Unit,
    onSelectPeer: (PeerStatus) -> Unit,
    onConnectPeer: (PeerStatus) -> Unit,
    onOpenPeerInfo: (PeerStatus) -> Unit,
    onUnpairPeer: (PeerStatus) -> Unit,
) {
    if (state.showThisDeviceSheet) {
        val activeQueue =
            transfers.filter {
                it.status == TransferStatus.TRANSFERRING ||
                    it.status == TransferStatus.PAUSED ||
                    it.status == TransferStatus.QUEUED
            }
        ThisDeviceAddressSheet(
            deviceName = deviceName,
            localEndpoints = localEndpoints,
            activeQueue = activeQueue,
            peers = peers,
            copy = copy,
            onDismiss = { state.showThisDeviceSheet = false },
            onCopiedAddress = onCopiedAddress,
            onOpenSettings = {
                state.showThisDeviceSheet = false
                onOpenSettings()
            },
            onSelectPeer = { peer ->
                state.showThisDeviceSheet = false
                onSelectPeer(peer)
            },
        )
    }
    HomePeerOverlays(
        state.quickActionPeer, state.unpairTarget, copy, { state.quickActionPeer = null }, onSelectPeer,
        onConnectPeer, onOpenPeerInfo, { state.unpairTarget = it }, { state.unpairTarget = null },
        onConfirmUnpair = { target ->
            state.unpairTarget = null
            onUnpairPeer(target)
        },
    )
}

private fun toggleMultiSelectId(
    current: Set<String>,
    deviceId: String,
): Set<String> = if (deviceId in current) current - deviceId else current + deviceId

private fun filterAndSortHomePeers(
    peers: List<PeerStatus>,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    pinnedPeerIds: Set<String>,
    nicknames: Map<String, String>,
    query: String,
): List<PeerStatus> {
    val base = sortPeersForHome(peers, messages, transfers, pinnedPeerIds, nicknames)
    val q = query.trim().lowercase(Locale.ROOT)
    if (q.isEmpty()) return base
    return base.filter { p ->
        displayNameForPeer(p, nicknames).lowercase(Locale.ROOT).contains(q) ||
            p.name.lowercase(Locale.ROOT).contains(q)
    }
}

private const val MIN_PEERS_FOR_FILTER = 5

@Composable
private fun HomeFilterField(
    query: String,
    hint: String,
    onQueryChange: (String) -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusPill)
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 4.dp)
                .clip(shape)
                .background(t.surfaceRaised)
                .border(TeleportDimens.Hairline, t.borderStrong, shape)
                .padding(horizontal = 10.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            painter = painterResource(R.drawable.ic_search),
            contentDescription = null,
            tint = t.textMuted,
            modifier = Modifier.size(16.dp),
        )
        Spacer(Modifier.width(8.dp))
        BasicTextField(
            value = query,
            onValueChange = onQueryChange,
            singleLine = true,
            textStyle = MaterialTheme.typography.bodyMedium.copy(color = t.text),
            cursorBrush = SolidColor(t.accentStrong),
            modifier = Modifier.weight(1f),
            decorationBox = { inner ->
                if (query.isEmpty()) {
                    Text(text = hint, style = MaterialTheme.typography.bodyMedium, color = t.textMuted)
                }
                inner()
            },
        )
    }
}

@Composable
private fun HomePeerList(
    sortedPeers: List<PeerStatus>,
    osById: Map<String, String>,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    unreadByPeer: Map<String, Int>,
    selectedPeerId: String?,
    pinnedPeerIds: Set<String>,
    nicknames: Map<String, String>,
    multiSelectMode: Boolean,
    multiSelectIds: Set<String>,
    language: String,
    copy: UiCopy,
    modifier: Modifier,
    onSelectPeer: (PeerStatus) -> Unit,
    onLongPressPeer: (PeerStatus) -> Unit,
    onConnectPeer: (PeerStatus) -> Unit,
    onPairNew: () -> Unit,
) {
    LazyColumn(
        modifier = modifier,
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        if (sortedPeers.isEmpty()) {
            item {
                EmptyState(
                    title = copy.noDevicesTitle,
                    body = copy.noDevicesHint,
                    icon = R.drawable.ic_phone,
                    action = { PrimaryButton(copy.pairNewDeviceLabel, onPairNew, icon = R.drawable.ic_add) },
                )
            }
        }
        items(sortedPeers, key = { it.deviceId }) { peer ->
            PeerRow(
                peer = peer,
                displayName = displayNameForPeer(peer, nicknames),
                pinned = peer.deviceId in pinnedPeerIds,
                multiSelectMode = multiSelectMode,
                multiSelected = peer.deviceId in multiSelectIds,
                os = peer.os ?: osById[peer.deviceId],
                peerTransfers = transfers.filter { it.peerDeviceId == peer.deviceId },
                latestMessage = messages.filter { it.peerDeviceId == peer.deviceId }.maxByOrNull { it.timestampMs },
                unreadCount = unreadByPeer[peer.deviceId] ?: 0,
                language = language,
                selected = peer.deviceId == selectedPeerId,
                copy = copy,
                onOpen = { onSelectPeer(peer) },
                onLongPress = { onLongPressPeer(peer) },
                onConnect = { onConnectPeer(peer) },
            )
        }
        if (sortedPeers.size in 1..2 && !multiSelectMode) {
            item(key = "home_quick_actions") {
                HomeQuickActionsCard(
                    copy = copy,
                    onPairNew = onPairNew,
                )
            }
        }
    }
}

@Composable
private fun HomeQuickActionsCard(
    copy: UiCopy,
    onPairNew: () -> Unit,
) {
    Spacer(Modifier.height(12.dp))
    SecondaryButton(
        text = copy.pairNewDeviceLabel,
        icon = R.drawable.ic_add,
        onClick = onPairNew,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp),
    )
}

@Composable
private fun HomeTopBanners(
    hasLocalEndpoint: Boolean,
    pendingShare: PendingShare?,
    canMultiSelect: Boolean,
    multiSelectMode: Boolean,
    selectedCount: Int,
    language: String,
    copy: UiCopy,
    onToggleMultiSelect: () -> Unit,
    onConfirmMultiSend: () -> Unit,
    onShareToWebGuest: () -> Unit,
    onCancelShare: () -> Unit,
) {
    if (!hasLocalEndpoint) {
        NoticeBanner(
            text = copy.noWifiBanner,
            tone = Tone.WARNING,
            icon = R.drawable.ic_cloud_off,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
        )
    }
    if (pendingShare != null) {
        val wgCopy = remember(language) { webGuestCopyFor(language) }
        val summary =
            when (pendingShare) {
                is PendingShare.Text -> pendingShare.text.take(SHARE_PREVIEW_CHARS)
                is PendingShare.Files -> formatShareItemsCount(copy, pendingShare.uris.size)
            }
        NoticeBanner(
            text = "${copy.shareBannerTitle} ($summary). ${copy.shareBannerHint}",
            tone = Tone.ACCENT,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
            action = {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (canMultiSelect && !multiSelectMode) {
                        QuietButton(text = copy.multiSendStartLabel, onClick = onToggleMultiSelect)
                    } else if (multiSelectMode && selectedCount > 0) {
                        PrimaryButton(
                            text = String.format(Locale.US, copy.multiSendConfirmTemplate, selectedCount),
                            onClick = onConfirmMultiSend,
                        )
                    }
                    QuietButton(text = wgCopy.shareToBrowserAction, onClick = onShareToWebGuest)
                    QuietButton(text = copy.cancelLabel, onClick = onCancelShare)
                }
            },
        )
    }
}

@Composable
private fun HomePeerOverlays(
    quickActionPeer: PeerStatus?,
    unpairTarget: PeerStatus?,
    copy: UiCopy,
    onDismissQuick: () -> Unit,
    onSelectPeer: (PeerStatus) -> Unit,
    onConnectPeer: (PeerStatus) -> Unit,
    onOpenPeerInfo: (PeerStatus) -> Unit,
    onRequestUnpair: (PeerStatus) -> Unit,
    onDismissUnpair: () -> Unit,
    onConfirmUnpair: (PeerStatus) -> Unit,
) {
    quickActionPeer?.let { target ->
        PeerQuickActionsSheet(
            peer = target,
            copy = copy,
            onDismiss = onDismissQuick,
            onOpenChat = { onSelectPeer(target) },
            onReconnect = { onConnectPeer(target) },
            onOpenInfo = { onOpenPeerInfo(target) },
            onRequestUnpair = { onRequestUnpair(target) },
        )
    }
    unpairTarget?.let { target ->
        UnpairConfirmDialog(
            copy = copy,
            peerName = target.name,
            onDismiss = onDismissUnpair,
            onConfirm = { onConfirmUnpair(target) },
        )
    }
}

private const val SHARE_PREVIEW_CHARS = 48
private const val PREVIEW_MSG_CHARS = 40
private val LOGO_BACKGROUND = Color(0xFF141416)

@Composable
private fun HomeHeader(
    copy: UiCopy,
    language: String,
    webGuestRunning: Boolean,
    onPairNew: () -> Unit,
    onOpenWebGuest: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val t = Teleport.tokens
    val wgCopy = remember(language) { webGuestCopyFor(language) }
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .statusBarsPadding()
                .heightIn(min = 64.dp)
                .padding(start = 16.dp, end = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier =
                Modifier
                    .size(36.dp)
                    .clip(RoundedCornerShape(TeleportDimens.MobileRadiusThumb))
                    .background(LOGO_BACKGROUND),
            contentAlignment = Alignment.Center,
        ) {
            Image(
                painter = painterResource(R.drawable.ic_launcher_foreground),
                contentDescription = null,
                modifier = Modifier.size(36.dp),
            )
        }
        Spacer(Modifier.width(12.dp))
        Text(
            text = copy.appTitle,
            style = MaterialTheme.typography.titleLarge,
            color = t.text,
            modifier = Modifier.weight(1f),
        )
        Box(contentAlignment = Alignment.TopEnd) {
            IconAction(
                icon = R.drawable.ic_globe,
                contentDescription = wgCopy.title,
                tint = if (webGuestRunning) t.accent else t.textMuted,
                onClick = onOpenWebGuest,
            )
            if (webGuestRunning) {
                Box(
                    modifier =
                        Modifier
                            .padding(top = 8.dp, end = 8.dp)
                            .size(8.dp)
                            .clip(CircleShape)
                            .background(t.success),
                )
            }
        }
        IconAction(icon = R.drawable.ic_add, contentDescription = copy.pairNewDeviceLabel, onClick = onPairNew)
        IconAction(icon = R.drawable.ic_settings, contentDescription = copy.settingsTitle, onClick = onOpenSettings)
    }
}

private data class PeerRowMeta(
    val subtitle: String,
    val tone: Tone,
    val previewLine: String?,
    val lastTimestampMs: Long,
    val badgeCount: Int,
)

private fun buildPeerRowMeta(
    peer: PeerStatus,
    os: String?,
    peerTransfers: List<TransferSnapshot>,
    latestMessage: ChatEntry?,
    unreadCount: Int,
    language: String,
    copy: UiCopy,
): PeerRowMeta {
    val waitingOffer =
        peerTransfers.firstOrNull { it.direction == Direction.RECEIVE && it.status == TransferStatus.WAITING }
    val activeTx = peerTransfers.firstOrNull { hasActiveTransfer(listOf(it)) }
    val (subtitle, tone) =
        when {
            waitingOffer != null -> copy.peerWaitingOfferHint to Tone.ACCENT
            activeTx != null -> activePeerSubtitle(activeTx, language, copy) to Tone.ACCENT
            else -> presenceLine(peer.online, os, null, copy) to Tone.MUTED
        }
    val preview =
        if (waitingOffer == null && activeTx == null) {
            peerLatestPreviewLine(peerTransfers, latestMessage, copy, PREVIEW_MSG_CHARS)
        } else {
            null
        }
    val lastTs = maxOf(latestMessage?.timestampMs ?: 0L, peerTransfers.maxOfOrNull { it.timestampMs } ?: 0L)
    val badge = unreadCount + if (waitingOffer != null) 1 else 0
    return PeerRowMeta(subtitle, tone, preview, lastTs, badge)
}

private fun activePeerSubtitle(
    tx: TransferSnapshot,
    language: String,
    copy: UiCopy,
): String {
    val base = transferStatusLabel(copy, tx.direction, tx.status)
    return if (tx.status == TransferStatus.TRANSFERRING && tx.totalBytes > 0L) {
        "$base · ${formatPercent(tx.completedBytes, tx.totalBytes, language)}"
    } else {
        base
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun PeerRow(
    peer: PeerStatus,
    displayName: String,
    pinned: Boolean,
    multiSelectMode: Boolean,
    multiSelected: Boolean,
    os: String?,
    peerTransfers: List<TransferSnapshot>,
    latestMessage: ChatEntry?,
    unreadCount: Int,
    language: String,
    selected: Boolean,
    copy: UiCopy,
    onOpen: () -> Unit,
    onLongPress: () -> Unit,
    onConnect: () -> Unit,
) {
    val t = Teleport.tokens
    val meta = buildPeerRowMeta(peer, os, peerTransfers, latestMessage, unreadCount, language, copy)
    val rowShape = RoundedCornerShape(TeleportDimens.MobileRadiusCard)
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(rowShape)
                .background(if (selected || multiSelected) t.selected else t.surfaceRaised)
                .border(
                    TeleportDimens.Hairline,
                    if (selected || multiSelected) t.borderStrong else t.border,
                    rowShape,
                )
                .combinedClickable(role = Role.Button, onClick = onOpen, onLongClick = onLongPress)
                .heightIn(min = 72.dp)
                .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (multiSelectMode) {
            Checkbox(
                checked = multiSelected,
                onCheckedChange = null,
                colors =
                    CheckboxDefaults.colors(
                        checkedColor = t.accentStrong,
                        checkmarkColor = t.surfaceRaised,
                        uncheckedColor = t.borderStrong,
                    ),
            )
            Spacer(Modifier.width(6.dp))
        }
        DeviceAvatar(os = os, online = peer.online)
        Spacer(Modifier.width(14.dp))
        Column(modifier = Modifier.weight(1f)) {
            PeerRowTitleLine(name = displayName, pinned = pinned, lastTimestampMs = meta.lastTimestampMs)
            ToneText(
                text = meta.subtitle,
                tone = meta.tone,
                style = MaterialTheme.typography.bodySmall,
                fontWeight = if (meta.tone == Tone.ACCENT) FontWeight.Medium else null,
                maxLines = 1,
            )
            meta.previewLine?.let { preview ->
                ToneText(text = preview, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall, maxLines = 1)
            }
        }
        if (!multiSelectMode) {
            PeerRowTrailing(peer = peer, badgeCount = meta.badgeCount, copy = copy, onConnect = onConnect)
        }
    }
}

@Composable
private fun PeerRowTitleLine(
    name: String,
    pinned: Boolean,
    lastTimestampMs: Long,
) {
    val t = Teleport.tokens
    Row(verticalAlignment = Alignment.CenterVertically) {
        if (pinned) {
            Icon(
                painter = painterResource(R.drawable.ic_checkmark_circle),
                contentDescription = null,
                tint = t.accentText,
                modifier = Modifier.size(14.dp),
            )
            Spacer(Modifier.width(4.dp))
        }
        Text(
            text = name,
            style = MaterialTheme.typography.bodyLarge,
            fontWeight = FontWeight.SemiBold,
            color = t.text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        if (lastTimestampMs > 0L) {
            Spacer(Modifier.width(8.dp))
            ToneText(
                text = clockText(lastTimestampMs),
                tone = Tone.MUTED,
                style = MaterialTheme.typography.labelSmall,
            )
        }
    }
}

@Composable
private fun PeerRowTrailing(
    peer: PeerStatus,
    badgeCount: Int,
    copy: UiCopy,
    onConnect: () -> Unit,
) {
    val t = Teleport.tokens
    if (badgeCount > 0) {
        Spacer(Modifier.width(8.dp))
        Box(
            modifier = Modifier.size(24.dp).clip(CircleShape).background(t.accentStrong),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = if (badgeCount > 9) "9+" else badgeCount.toString(),
                style = MaterialTheme.typography.labelSmall,
                fontWeight = FontWeight.Bold,
                color = t.surfaceRaised,
            )
        }
    } else if (!peer.online && peer.address != null && peer.port != null) {
        QuietButton(text = copy.connectLabel, onClick = onConnect)
    }
}

@Composable
private fun ThisDeviceCard(
    deviceName: String,
    stealth: Boolean,
    activeTransfers: Int,
    copy: UiCopy,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    val (statusText, statusTone, dotColor) =
        when {
            activeTransfers > 0 ->
                Triple(
                    String.format(Locale.US, copy.transfersActiveTemplate, activeTransfers),
                    Tone.ACCENT,
                    t.accentStrong,
                )
            stealth -> Triple(copy.statusHiddenLabel, Tone.WARNING, t.warning)
            else -> Triple(copy.statusReadyLabel, Tone.SUCCESS, t.success)
        }
    val cardShape = RoundedCornerShape(TeleportDimens.MobileRadiusBlock)
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 12.dp, vertical = 10.dp)
                .clip(cardShape)
                .background(t.surfaceRaised)
                .border(TeleportDimens.Hairline, t.border, cardShape)
                .clickable(role = Role.Button, onClick = onClick)
                .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        DeviceAvatar(os = "android", size = TeleportDimens.AvatarLarge, highlighted = true)
        Spacer(Modifier.width(14.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = deviceName,
                style = MaterialTheme.typography.titleMedium,
                color = t.text,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(8.dp).clip(CircleShape).background(dotColor))
                Spacer(Modifier.width(6.dp))
                ToneText(
                    text = statusText,
                    tone = statusTone,
                    style = MaterialTheme.typography.bodySmall,
                    fontWeight = FontWeight.Medium,
                    maxLines = 1,
                )
            }
        }
        IconAction(
            icon = R.drawable.ic_info,
            contentDescription = copy.thisDeviceInfoTitle,
            onClick = onClick,
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ThisDeviceAddressSheet(
    deviceName: String,
    localEndpoints: List<String>,
    activeQueue: List<TransferSnapshot>,
    peers: List<PeerStatus>,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onCopiedAddress: (String) -> Unit,
    onOpenSettings: () -> Unit,
    onSelectPeer: (PeerStatus) -> Unit,
) {
    val t = Teleport.tokens
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        shape = TeleportSheetShape,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        ThisDeviceAddressSheetBody(
            deviceName = deviceName,
            localEndpoints = localEndpoints,
            activeQueue = activeQueue,
            peers = peers,
            copy = copy,
            onDismiss = onDismiss,
            onCopiedAddress = onCopiedAddress,
            onOpenSettings = onOpenSettings,
            onSelectPeer = onSelectPeer,
        )
    }
}

@Composable
private fun ThisDeviceAddressSheetBody(
    deviceName: String,
    localEndpoints: List<String>,
    activeQueue: List<TransferSnapshot>,
    peers: List<PeerStatus>,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onCopiedAddress: (String) -> Unit,
    onOpenSettings: () -> Unit,
    onSelectPeer: (PeerStatus) -> Unit,
) {
    val t = Teleport.tokens
    val clipboard = LocalClipboardManager.current
    val defaultPortSuffix = ":${TeleportClient.DEFAULT_PORT}"
    val displayList = localEndpoints.map { it.removeSuffix(defaultPortSuffix) }
    val primary = displayList.firstOrNull()
    val primaryRawEndpoint = localEndpoints.firstOrNull()
    val isEn = copy.settingsTitle == "Settings"
    Column(
        modifier = Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 20.dp, vertical = 6.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(text = deviceName, style = MaterialTheme.typography.titleMedium, color = t.text)
        if (activeQueue.isNotEmpty()) {
            ActiveTransferQueueBox(
                queue = activeQueue,
                peers = peers,
                isEn = isEn,
                onSelectPeer = onSelectPeer,
            )
        }
        if (primaryRawEndpoint != null) {
            PairingQrBox(
                endpoint = primaryRawEndpoint,
                contentDescription = copy.thisDeviceInfoTitle,
                modifier = Modifier.align(Alignment.CenterHorizontally),
            )
            ToneText(
                text =
                    if (isEn) {
                        "Scan this code on another device to connect and pair quickly."
                    } else {
                        "Quét mã này trên máy khác để kết nối và ghép đôi nhanh."
                    },
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.align(Alignment.CenterHorizontally),
            )
        }
        ToneText(text = copy.localEndpointLabel, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
        ThisDeviceAddressList(displayList, copy) { endpoint ->
            clipboard.setText(AnnotatedString(endpoint))
            onCopiedAddress(endpoint)
        }
        ThisDeviceSheetFooter(
            primary = primary,
            copy = copy,
            onCopyPrimary = {
                if (primary != null) {
                    clipboard.setText(AnnotatedString(primary))
                    onCopiedAddress(primary)
                    onDismiss()
                }
            },
            onOpenSettings = onOpenSettings,
        )
        Spacer(Modifier.height(12.dp))
    }
}

@Composable
private fun ThisDeviceSheetFooter(
    primary: String?,
    copy: UiCopy,
    onCopyPrimary: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        if (primary != null) {
            PrimaryButton(
                text = copy.copyAddressLabel,
                icon = R.drawable.ic_copy,
                onClick = onCopyPrimary,
                modifier = Modifier.weight(1f),
            )
        }
        SecondaryButton(
            text = copy.settingsTitle,
            icon = R.drawable.ic_settings,
            onClick = onOpenSettings,
            modifier = Modifier.weight(1f),
        )
    }
}

@Composable
private fun ThisDeviceAddressList(
    displayList: List<String>,
    copy: UiCopy,
    onCopyEndpoint: (String) -> Unit,
) {
    val t = Teleport.tokens
    if (displayList.isEmpty()) {
        Text(
            text = copy.localEndpointEmpty,
            style = MaterialTheme.typography.bodyLarge,
            fontFamily = FontFamily.Monospace,
            color = t.textMuted,
        )
        return
    }
    val showRowCopy = displayList.size > 1
    for (endpoint in displayList) {
        Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = endpoint,
                style = MaterialTheme.typography.bodyLarge,
                fontFamily = FontFamily.Monospace,
                color = t.accentText,
                modifier = Modifier.weight(1f),
            )
            if (showRowCopy) {
                IconAction(
                    icon = R.drawable.ic_copy,
                    contentDescription = copy.copyAddressLabel,
                    onClick = { onCopyEndpoint(endpoint) },
                )
            }
        }
    }
}

@Composable
private fun ActiveTransferQueueBox(
    queue: List<TransferSnapshot>,
    peers: List<PeerStatus>,
    isEn: Boolean,
    onSelectPeer: (PeerStatus) -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusInner)
    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(shape)
                .background(t.surface)
                .border(TeleportDimens.Hairline, t.border, shape)
                .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        ToneText(
            text = if (isEn) "Active transfers (${queue.size})" else "Đang truyền (${queue.size} lượt)",
            tone = Tone.ACCENT,
            style = MaterialTheme.typography.labelLarge,
        )
        for (item in queue.take(4)) {
            val peer = peers.firstOrNull { it.deviceId == item.peerDeviceId }
            val pct =
                if (item.totalBytes > 0L) {
                    ((item.completedBytes * 100L) / item.totalBytes).toInt().coerceIn(0, 100)
                } else {
                    0
                }
            Row(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(TeleportDimens.MobileRadiusThumb))
                        .clickable(enabled = peer != null, role = Role.Button) { peer?.let(onSelectPeer) }
                        .padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = "${peer?.name ?: item.peerDeviceId.take(6)} · ${item.currentFileName}",
                    style = MaterialTheme.typography.bodySmall,
                    color = t.text,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                Spacer(Modifier.width(8.dp))
                ToneText(
                    text = "$pct%",
                    tone = Tone.MUTED,
                    style = MaterialTheme.typography.labelSmall,
                )
            }
        }
    }
}
