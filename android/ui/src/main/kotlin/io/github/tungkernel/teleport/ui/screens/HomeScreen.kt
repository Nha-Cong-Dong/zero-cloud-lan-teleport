package io.github.tungkernel.teleport.ui.screens

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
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
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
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
import io.github.tungkernel.teleport.ui.formatPercent
import io.github.tungkernel.teleport.ui.formatShareItemsCount
import io.github.tungkernel.teleport.ui.hasActiveTransfer
import io.github.tungkernel.teleport.ui.presenceLine
import io.github.tungkernel.teleport.ui.sortPeersForHome
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.transferStatusLabel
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
    onSelectPeer: (PeerStatus) -> Unit,
    onOpenPeerInfo: (PeerStatus) -> Unit,
    onConnectPeer: (PeerStatus) -> Unit,
    onUnpairPeer: (PeerStatus) -> Unit,
    onCancelShare: () -> Unit,
    onPairNew: () -> Unit,
    onOpenSettings: () -> Unit,
    onCopiedAddress: (String) -> Unit,
) {
    val t = Teleport.tokens
    val sortedPeers = remember(peers, messages, transfers) { sortPeersForHome(peers, messages, transfers) }
    var quickActionPeer by remember { mutableStateOf<PeerStatus?>(null) }
    var unpairTarget by remember { mutableStateOf<PeerStatus?>(null) }
    var showThisDeviceSheet by remember { mutableStateOf(false) }
    Column(modifier = modifier.background(if (sidebar) t.sidebar else t.surface)) {
        HomeHeader(copy = copy, onPairNew = onPairNew, onOpenSettings = onOpenSettings)
        HomeTopBanners(localEndpoints.isNotEmpty(), pendingShare, copy, onCancelShare)
        HomePeerList(
            sortedPeers, osById, messages, transfers, unreadByPeer, selectedPeerId, language, copy,
            Modifier.weight(1f).fillMaxWidth(), onSelectPeer, { quickActionPeer = it }, onConnectPeer, onPairNew,
        )
        HorizontalDivider(color = t.border)
        ThisDeviceCard(deviceName, stealth, activeTransfers, copy) { showThisDeviceSheet = true }
    }
    if (showThisDeviceSheet) {
        ThisDeviceAddressSheet(deviceName, localEndpoints, copy, { showThisDeviceSheet = false }, onCopiedAddress) {
            showThisDeviceSheet = false
            onOpenSettings()
        }
    }
    HomePeerOverlays(
        quickActionPeer, unpairTarget, copy, { quickActionPeer = null }, onSelectPeer, onConnectPeer, onOpenPeerInfo,
        { unpairTarget = it }, { unpairTarget = null },
        onConfirmUnpair = { target ->
            unpairTarget = null
            onUnpairPeer(target)
        },
    )
}

@Composable
private fun HomePeerList(
    sortedPeers: List<PeerStatus>,
    osById: Map<String, String>,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    unreadByPeer: Map<String, Int>,
    selectedPeerId: String?,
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
        verticalArrangement = Arrangement.spacedBy(4.dp),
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
                os = peer.os ?: osById[peer.deviceId],
                peerTransfers = transfers.filter { it.peerDeviceId == peer.deviceId },
                latestMessage = messages.lastOrNull { it.peerDeviceId == peer.deviceId },
                unreadCount = unreadByPeer[peer.deviceId] ?: 0,
                language = language,
                selected = peer.deviceId == selectedPeerId,
                copy = copy,
                onOpen = { onSelectPeer(peer) },
                onLongPress = { onLongPressPeer(peer) },
                onConnect = { onConnectPeer(peer) },
            )
        }
    }
}

@Composable
private fun HomeTopBanners(
    hasLocalEndpoint: Boolean,
    pendingShare: PendingShare?,
    copy: UiCopy,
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
        val summary =
            when (pendingShare) {
                is PendingShare.Text -> pendingShare.text.take(SHARE_PREVIEW_CHARS)
                is PendingShare.Files -> formatShareItemsCount(copy, pendingShare.uris.size)
            }
        NoticeBanner(
            text = "${copy.shareBannerTitle} ($summary). ${copy.shareBannerHint}",
            tone = Tone.ACCENT,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
            action = { QuietButton(text = copy.cancelLabel, onClick = onCancelShare) },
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
    onPairNew: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val t = Teleport.tokens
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
                    .clip(RoundedCornerShape(TeleportDimens.RadiusCard))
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
        if (waitingOffer == null && activeTx == null && latestMessage != null) {
            latestMessage.text.replace('\n', ' ').take(PREVIEW_MSG_CHARS)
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
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(TeleportDimens.RadiusBlock))
                .background(if (selected) t.selected else Color.Transparent)
                .combinedClickable(role = Role.Button, onClick = onOpen, onLongClick = onLongPress)
                .heightIn(min = 70.dp)
                .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        DeviceAvatar(os = os, online = peer.online)
        Spacer(Modifier.width(14.dp))
        Column(modifier = Modifier.weight(1f)) {
            PeerRowTitleLine(name = peer.name, lastTimestampMs = meta.lastTimestampMs)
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
        PeerRowTrailing(peer = peer, badgeCount = meta.badgeCount, copy = copy, onConnect = onConnect)
    }
}

@Composable
private fun PeerRowTitleLine(
    name: String,
    lastTimestampMs: Long,
) {
    val t = Teleport.tokens
    Row(verticalAlignment = Alignment.CenterVertically) {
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
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .background(t.sidebar)
                .clickable(role = Role.Button, onClick = onClick)
                .navigationBarsPadding()
                .padding(horizontal = 16.dp, vertical = 14.dp),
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
    copy: UiCopy,
    onDismiss: () -> Unit,
    onCopiedAddress: (String) -> Unit,
    onOpenSettings: () -> Unit,
) {
    val t = Teleport.tokens
    val clipboard = LocalClipboardManager.current
    val defaultPortSuffix = ":${TeleportClient.DEFAULT_PORT}"
    val displayList = localEndpoints.map { it.removeSuffix(defaultPortSuffix) }
    val primary = displayList.firstOrNull()
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .navigationBarsPadding()
                    .padding(horizontal = 20.dp, vertical = 6.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text(text = deviceName, style = MaterialTheme.typography.titleMedium, color = t.text)
            ToneText(text = copy.localEndpointLabel, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
            Text(
                text = displayList.joinToString("\n").ifEmpty { copy.localEndpointEmpty },
                style = MaterialTheme.typography.bodyLarge,
                fontFamily = FontFamily.Monospace,
                color = if (primary != null) t.accentText else t.textMuted,
            )
            Spacer(Modifier.height(4.dp))
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                if (primary != null) {
                    PrimaryButton(
                        text = copy.copyAddressLabel,
                        icon = R.drawable.ic_copy,
                        onClick = {
                            clipboard.setText(AnnotatedString(primary))
                            onCopiedAddress(primary)
                            onDismiss()
                        },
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
            Spacer(Modifier.height(12.dp))
        }
    }
}
