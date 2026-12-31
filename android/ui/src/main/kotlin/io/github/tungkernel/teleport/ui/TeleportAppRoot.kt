package io.github.tungkernel.teleport.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Snackbar
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.tungkernel.teleport.app.PairingPrompt
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.ui.components.EmptyState
import io.github.tungkernel.teleport.ui.components.IncomingOfferDialog
import io.github.tungkernel.teleport.ui.components.PairingDialog
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.screens.ChatScreen
import io.github.tungkernel.teleport.ui.screens.DeviceInfoScreen
import io.github.tungkernel.teleport.ui.screens.DiscoverScreen
import io.github.tungkernel.teleport.ui.screens.HomeScreen
import io.github.tungkernel.teleport.ui.screens.OnboardingScreen
import io.github.tungkernel.teleport.ui.screens.QrScanPayload
import io.github.tungkernel.teleport.ui.screens.QrScanScreen
import io.github.tungkernel.teleport.ui.screens.SettingsScreen
import io.github.tungkernel.teleport.ui.screens.WebGuestScreen
import io.github.tungkernel.teleport.ui.screens.connectDirectUri
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.theme.TeleportTheme
import kotlinx.coroutines.delay
import java.util.Locale

/** Trang phụ chồng lên trang chính/chat; lưu dạng chuỗi để `rememberSaveable` giữ qua xoay màn hình. */
private object Page {
    const val DISCOVER = "discover"
    const val QR_SCAN = "qr_scan"
    const val WEB_GUEST = "web_guest"
    const val SETTINGS = "settings"
    const val INFO = "info"
    const val SECTION_PREFIX = "section:"

    fun isFullScreen(page: String): Boolean =
        page == DISCOVER || page == QR_SCAN || page == WEB_GUEST || page == SETTINGS || page.startsWith(SECTION_PREFIX)
}

/**
 * Gốc điều hướng của ZCL Teleport Android: màn chào đầu (lần đầu mở), trang chính danh sách máy,
 * chat, Tìm máy mới, Cài đặt, Thông tin máy, hộp ghép đôi và hộp lời mời nhận file nổi.
 */
@Composable
fun TeleportAppRoot(
    host: TeleportAppHost,
    onRequestNotificationPermission: () -> Unit = {},
) {
    val settings by host.settings.collectAsStateWithLifecycle()
    val startupError by host.startupError.collectAsStateWithLifecycle()
    val notice by host.noticeMessage.collectAsStateWithLifecycle()
    val copy = remember(settings.language) { copyForLanguage(settings.language) }
    val snackbarHostState = remember { SnackbarHostState() }

    LaunchedEffect(notice) {
        val msg = notice
        if (!msg.isNullOrBlank()) {
            snackbarHostState.showSnackbar(msg)
            host.consumeNotice()
        }
    }

    TeleportTheme(themeMode = settings.themeMode, accentColor = settings.accentColor) {
        val t = Teleport.tokens
        Surface(
            modifier = Modifier.fillMaxSize(),
            color = t.surface,
            contentColor = t.text,
        ) {
            Box(modifier = Modifier.fillMaxSize()) {
                val failure = startupError
                when {
                    failure != null ->
                        StartupErrorScreen(
                            failure = failure,
                            copy = copy,
                            onRecover = { host.recoverFromStartupError() },
                        )
                    !settings.onboardingCompleted ->
                        OnboardingScreen(
                            settings = settings,
                            suggestedDeviceName = host.suggestedDeviceName(),
                            copy = copy,
                            onSelectLanguage = { lang -> host.updateSettings { it.copy(language = lang) } },
                            onComplete = { name ->
                                host.completeOnboarding(name)
                                onRequestNotificationPermission()
                            },
                        )
                    else -> ActiveSession(host = host, copy = copy)
                }
                StyledSnackbarHost(
                    hostState = snackbarHostState,
                    modifier = Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 76.dp),
                )
            }
        }
    }
}

@Composable
private fun StyledSnackbarHost(
    hostState: SnackbarHostState,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    SnackbarHost(hostState = hostState, modifier = modifier) { data ->
        Surface(
            shape = RoundedCornerShape(TeleportDimens.MobileRadiusCard),
            color = t.surfaceRaised,
            contentColor = t.text,
            border = BorderStroke(TeleportDimens.Hairline, t.borderStrong),
            shadowElevation = 4.dp,
            modifier = Modifier.padding(horizontal = 16.dp),
        ) {
            Snackbar(
                snackbarData = data,
                containerColor = t.surfaceRaised,
                contentColor = t.text,
                actionColor = t.accentText,
            )
        }
    }
}

@Composable
private fun ActiveSession(
    host: TeleportAppHost,
    copy: UiCopy,
) {
    val settings by host.settings.collectAsStateWithLifecycle()
    val peers by host.peers.collectAsStateWithLifecycle()
    val discovered by host.discoveredPeers.collectAsStateWithLifecycle()
    val pairingPrompt by host.pairingPrompt.collectAsStateWithLifecycle()
    val pendingShare by host.pendingShare.collectAsStateWithLifecycle()
    val selectedPeerId by host.selectedPeerId.collectAsStateWithLifecycle()
    var pages by rememberSaveable { mutableStateOf(listOf<String>()) }
    var pendingSearchPeerId by remember { mutableStateOf<String?>(null) }

    fun push(page: String) {
        pages = pages.filterNot { it == page } + page
    }

    fun pop() {
        pages = pages.dropLast(1)
    }

    val activePeer = selectedPeerId?.let { id -> peers.firstOrNull { it.deviceId == id } }
    LaunchedEffect(pendingShare) {
        if (pendingShare != null) pages = emptyList()
    }
    LaunchedEffect(activePeer == null) {
        if (activePeer == null) pages = pages.filterNot { it == Page.INFO }
    }
    BackHandler(enabled = pages.isNotEmpty() || activePeer != null) {
        if (pages.isNotEmpty()) pop() else host.selectPeer(null)
    }

    val osById = remember(peers, discovered) { mergeKnownPeerOs(peers, discovered) }
    val topPage = pages.lastOrNull()
    SessionViewport(
        host = host,
        copy = copy,
        peers = peers,
        discovered = discovered,
        osById = osById,
        activePeer = activePeer,
        topPage = topPage,
        pendingSearchPeerId = pendingSearchPeerId,
        onConsumeSearch = { pendingSearchPeerId = null },
        onPush = ::push,
        onPop = ::pop,
        onClearInfo = { pages = pages.filterNot { it == Page.INFO } },
        onJumpToChatSearch = {
            pages = pages.filterNot { it == Page.INFO || Page.isFullScreen(it) }
            pendingSearchPeerId = activePeer?.deviceId
        },
        onOpenPeerInfoFromSettings = { peer ->
            host.selectPeer(peer.deviceId)
            pages = listOf(Page.INFO)
        },
    )
    SessionModals(host, pairingPrompt, activePeer?.deviceId, topPage, osById, settings, copy) { id ->
        pages = emptyList()
        host.selectPeer(id)
    }
}

@Composable
private fun SessionModals(
    host: TeleportAppHost,
    pairingPrompt: PairingPrompt?,
    activePeerId: String?,
    topPage: String?,
    osById: Map<String, String>,
    settings: io.github.tungkernel.teleport.app.AppSettings,
    copy: UiCopy,
    onNavigateToPeer: (String) -> Unit,
) {
    val transfers by host.transfers.collectAsStateWithLifecycle()
    PairingOverlay(host = host, pairingPrompt = pairingPrompt, copy = copy)
    if (pairingPrompt == null) {
        IncomingOfferOverlay(host, transfers, activePeerId, topPage, osById, settings, copy, onNavigateToPeer)
    }
}

private fun mergeKnownPeerOs(
    peers: List<PeerStatus>,
    discovered: List<DiscoveredDevice>,
): Map<String, String> =
    buildMap {
        for (d in discovered) {
            if (d.os.isNotBlank()) put(d.deviceId, d.os)
        }
        for (p in peers) {
            val os = p.os
            if (!os.isNullOrBlank()) put(p.deviceId, os)
        }
    }

@Composable
private fun IncomingOfferOverlay(
    host: TeleportAppHost,
    transfers: List<TransferSnapshot>,
    activePeerId: String?,
    topPage: String?,
    osById: Map<String, String>,
    settings: io.github.tungkernel.teleport.app.AppSettings,
    copy: UiCopy,
    onNavigateToPeer: (String) -> Unit,
) {
    val viewingChatDirectly = activePeerId != null && topPage == null
    val pendingOffer =
        transfers.firstOrNull { tx ->
            tx.direction == Direction.RECEIVE &&
                tx.status == TransferStatus.WAITING &&
                !(viewingChatDirectly && tx.peerDeviceId == activePeerId)
        } ?: return
    IncomingOfferDialog(
        offer = pendingOffer,
        peerOs = osById[pendingOffer.peerDeviceId],
        settings = settings,
        copy = copy,
        onAccept = { always ->
            host.acceptTransfer(
                transferId = pendingOffer.transferId,
                alwaysAcceptPeerId = if (always) pendingOffer.peerDeviceId else null,
            )
            onNavigateToPeer(pendingOffer.peerDeviceId)
        },
        onReject = { host.rejectTransfer(pendingOffer.transferId) },
        onChangeFolder = { uri -> host.setReceiveTreeUri(uri, copy) },
        onOpenChat = { onNavigateToPeer(pendingOffer.peerDeviceId) },
    )
}

@Composable
private fun SessionViewport(
    host: TeleportAppHost,
    copy: UiCopy,
    peers: List<PeerStatus>,
    discovered: List<DiscoveredDevice>,
    osById: Map<String, String>,
    activePeer: PeerStatus?,
    topPage: String?,
    pendingSearchPeerId: String?,
    onConsumeSearch: () -> Unit,
    onPush: (String) -> Unit,
    onPop: () -> Unit,
    onClearInfo: () -> Unit,
    onJumpToChatSearch: () -> Unit,
    onOpenPeerInfoFromSettings: (PeerStatus) -> Unit,
) {
    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        val mode = layoutModeFor(maxWidth.value.toInt())
        val pageModifier = Modifier.fillMaxSize()
        when {
            topPage != null && Page.isFullScreen(topPage) ->
                FullScreenPage(
                    page = topPage,
                    host = host,
                    copy = copy,
                    peers = peers,
                    discovered = discovered,
                    wide = mode != LayoutMode.COMPACT,
                    modifier = pageModifier,
                    onBack = onPop,
                    onOpenQrScan = { onPush(Page.QR_SCAN) },
                    onOpenSection = { onPush(Page.SECTION_PREFIX + it) },
                    onOpenPeerInfo = onOpenPeerInfoFromSettings,
                )
            mode == LayoutMode.COMPACT ->
                CompactSessionPane(
                    host = host,
                    copy = copy,
                    osById = osById,
                    activePeer = activePeer,
                    showInfo = topPage == Page.INFO,
                    pendingSearchPeerId = pendingSearchPeerId,
                    onConsumeSearch = onConsumeSearch,
                    modifier = pageModifier,
                    onPush = onPush,
                    onPop = onPop,
                    onClearInfo = onClearInfo,
                    onJumpToChatSearch = onJumpToChatSearch,
                )
            else ->
                WideSessionPanes(
                    mode = mode,
                    host = host,
                    copy = copy,
                    osById = osById,
                    activePeer = activePeer,
                    showInfo = topPage == Page.INFO,
                    pendingSearchPeerId = pendingSearchPeerId,
                    onConsumeSearch = onConsumeSearch,
                    modifier = pageModifier,
                    onPush = onPush,
                    onPop = onPop,
                    onClearInfo = onClearInfo,
                    onJumpToChatSearch = onJumpToChatSearch,
                )
        }
    }
}

@Composable
private fun CompactSessionPane(
    host: TeleportAppHost,
    copy: UiCopy,
    osById: Map<String, String>,
    activePeer: PeerStatus?,
    showInfo: Boolean,
    pendingSearchPeerId: String?,
    onConsumeSearch: () -> Unit,
    modifier: Modifier,
    onPush: (String) -> Unit,
    onPop: () -> Unit,
    onClearInfo: () -> Unit,
    onJumpToChatSearch: () -> Unit,
) {
    when {
        activePeer != null && showInfo ->
            InfoPane(
                host = host,
                peer = activePeer,
                os = osById[activePeer.deviceId],
                copy = copy,
                modifier = modifier,
                onBack = onPop,
                onClearInfo = onClearInfo,
                onJumpToChatSearch = onJumpToChatSearch,
            )
        activePeer != null ->
            ChatPane(
                host = host,
                peer = activePeer,
                os = osById[activePeer.deviceId],
                copy = copy,
                openSearchRequested = pendingSearchPeerId == activePeer.deviceId,
                onConsumeSearch = onConsumeSearch,
                modifier = modifier,
                showBack = true,
                onPush = onPush,
            )
        else -> HomePane(host, osById, copy, sidebar = false, modifier = modifier, onPush = onPush)
    }
}

@Composable
private fun WideSessionPanes(
    mode: LayoutMode,
    host: TeleportAppHost,
    copy: UiCopy,
    osById: Map<String, String>,
    activePeer: PeerStatus?,
    showInfo: Boolean,
    pendingSearchPeerId: String?,
    onConsumeSearch: () -> Unit,
    modifier: Modifier,
    onPush: (String) -> Unit,
    onPop: () -> Unit,
    onClearInfo: () -> Unit,
    onJumpToChatSearch: () -> Unit,
) {
    Row(modifier = modifier) {
        HomePane(host, osById, copy, sidebar = true, modifier = Modifier.width(SIDEBAR_WIDTH).fillMaxHeight(), onPush)
        VerticalDivider(color = Teleport.tokens.border)
        Box(modifier = Modifier.weight(1f).fillMaxHeight()) {
            when {
                activePeer == null -> SelectDevicePlaceholder(copy)
                mode == LayoutMode.TWO_PANE && showInfo ->
                    InfoPane(
                        host,
                        activePeer,
                        osById[activePeer.deviceId],
                        copy,
                        Modifier.fillMaxSize(),
                        onPop,
                        onClearInfo,
                        onJumpToChatSearch,
                    )
                else ->
                    ChatPane(
                        host = host,
                        peer = activePeer,
                        os = osById[activePeer.deviceId],
                        copy = copy,
                        openSearchRequested = pendingSearchPeerId == activePeer.deviceId,
                        onConsumeSearch = onConsumeSearch,
                        modifier = Modifier.fillMaxSize(),
                        showBack = false,
                        onPush = onPush,
                    )
            }
        }
        if (mode == LayoutMode.THREE_PANE && activePeer != null) {
            VerticalDivider(color = Teleport.tokens.border)
            val infoMod = Modifier.width(INFO_WIDTH).fillMaxHeight()
            InfoPane(
                host = host,
                peer = activePeer,
                os = osById[activePeer.deviceId],
                copy = copy,
                modifier = infoMod,
                onBack = null,
                onClearInfo = onClearInfo,
                onJumpToChatSearch = onJumpToChatSearch,
            )
        }
    }
}

@Composable
private fun HomePane(
    host: TeleportAppHost,
    osById: Map<String, String>,
    copy: UiCopy,
    sidebar: Boolean,
    modifier: Modifier,
    onPush: (String) -> Unit,
) {
    val settings by host.settings.collectAsStateWithLifecycle()
    val peers by host.peers.collectAsStateWithLifecycle()
    val messages by host.chatMessages.collectAsStateWithLifecycle()
    val transfers by host.transfers.collectAsStateWithLifecycle()
    val unreadByPeer by host.unreadByPeer.collectAsStateWithLifecycle()
    val localEndpoints by host.localEndpointsFlow.collectAsStateWithLifecycle()
    val pendingShare by host.pendingShare.collectAsStateWithLifecycle()
    val selectedPeerId by host.selectedPeerId.collectAsStateWithLifecycle()
    val webGuestSession by host.webGuestSession.collectAsStateWithLifecycle()
    HomeScreen(
        peers = peers,
        osById = osById,
        messages = messages,
        transfers = transfers,
        unreadByPeer = unreadByPeer,
        selectedPeerId = if (sidebar) selectedPeerId else null,
        pendingShare = pendingShare,
        deviceName = settings.deviceName,
        stealth = settings.stealth,
        language = settings.language,
        localEndpoints = localEndpoints,
        activeTransfers = transfers.count { hasActiveTransfer(listOf(it)) },
        copy = copy,
        sidebar = sidebar,
        modifier = modifier,
        pinnedPeerIds = settings.pinnedPeerIds,
        nicknames = settings.peerNicknames,
        onSelectPeer = { peer -> openPeer(peer, pendingShare != null, host, copy) },
        onSendShareToPeers = { ids -> host.sendPendingShareToPeers(ids) },
        onOpenPeerInfo = { peer ->
            host.selectPeer(peer.deviceId)
            onPush(Page.INFO)
        },
        onConnectPeer = { peer -> connectKnownPeer(peer, host) },
        onUnpairPeer = { peer -> host.unpair(peer.deviceId) },
        onCancelShare = { host.clearPendingShare() },
        onPairNew = { onPush(Page.DISCOVER) },
        onOpenSettings = { onPush(Page.SETTINGS) },
        onCopiedAddress = { addr -> host.showNotice(String.format(Locale.US, copy.copiedAddressTemplate, addr)) },
        webGuestRunning = webGuestSession != null,
        onOpenWebGuest = { onPush(Page.WEB_GUEST) },
        onShareToWebGuest = {
            host.sharePendingToWebGuest()
            onPush(Page.WEB_GUEST)
        },
    )
}

@Composable
private fun ChatPane(
    host: TeleportAppHost,
    peer: PeerStatus,
    os: String?,
    copy: UiCopy,
    openSearchRequested: Boolean,
    onConsumeSearch: () -> Unit,
    modifier: Modifier,
    showBack: Boolean,
    onPush: (String) -> Unit,
) {
    val settings by host.settings.collectAsStateWithLifecycle()
    val chatMessages by host.chatMessages.collectAsStateWithLifecycle()
    val transfers by host.transfers.collectAsStateWithLifecycle()
    val sentImageUris by host.sentImageUris.collectAsStateWithLifecycle()
    val peerMessages = remember(chatMessages, peer.deviceId) { filterMessagesForPeer(chatMessages, peer.deviceId) }
    val peerTransfers = remember(transfers, peer.deviceId) { filterTransfersForPeer(transfers, peer.deviceId) }
    ChatScreen(
        peer = peer,
        os = os,
        messages = peerMessages,
        transfers = peerTransfers,
        sentImageUris = sentImageUris,
        settings = settings,
        copy = copy,
        displayName = displayNameForPeer(peer, settings.peerNicknames),
        openSearchRequested = openSearchRequested,
        onConsumeSearch = onConsumeSearch,
        modifier = modifier,
        onBack = if (showBack) ({ host.selectPeer(null) }) else null,
        onOpenInfo = { onPush(Page.INFO) },
        onSendChat = { host.sendChat(peer.deviceId, it) },
        onDeleteChat = { host.deleteChatMessage(it) },
        onDeleteTransfer = { host.deleteTransfer(it) },
        onDeleteTransferItem = { txId, idx, loc -> host.deleteTransferItem(txId, idx, loc) },
        onSendUris = { host.sendUris(peer.deviceId, it) },
        onSendTreeUri = { host.sendTreeUri(peer.deviceId, it) },
        onCreateCameraTarget = { host.createCameraPhotoTarget() },
        onCameraError = { host.showNotice(copy.cameraCaptureError) },
        onCameraPermissionDenied = { host.showNotice(copy.cameraPermissionDeniedNotice) },
        onPushClipboard = { host.pushClipboardTo(peer.deviceId, copy) },
        onAcceptTransfer = { txId, always ->
            host.acceptTransfer(txId, if (always) peer.deviceId else null)
        },
        onRejectTransfer = { host.rejectTransfer(it) },
        onCancelTransfer = { host.cancelTransfer(it) },
        onPauseTransfer = { host.pauseTransfer(it) },
        onResumeTransfer = { host.resumeTransfer(it) },
        onResendTransfer = { host.resendTransfer(it, peer.deviceId) },
        canResendTransfer = { host.canResend(it) },
        onOpenExportedFile = { host.openExportedFile(it, copy) },
        onShareExportedFile = { host.shareExportedFile(it, copy) },
        onChangeReceiveFolder = { host.setReceiveTreeUri(it, copy) },
        onReconnect = { host.reconnectPeer(peer, copy) },
        onConnectByIp = { ip, port -> host.connectPeer(peer.deviceId, listOf(ip), port) },
        onInvalidAddress = { host.showNotice(copy.invalidAddressError) },
        onCopiedText = { host.showNotice(copy.copiedMessageNotice) },
        onClipboardEmpty = { host.showNotice(copy.clipboardEmptyNotice) },
    )
}

@Composable
private fun InfoPane(
    host: TeleportAppHost,
    peer: PeerStatus,
    os: String?,
    copy: UiCopy,
    modifier: Modifier,
    onBack: (() -> Unit)?,
    onClearInfo: () -> Unit,
    onJumpToChatSearch: () -> Unit,
) {
    val settings by host.settings.collectAsStateWithLifecycle()
    val allTransfers by host.transfers.collectAsStateWithLifecycle()
    val allMessages by host.chatMessages.collectAsStateWithLifecycle()
    val peerTransfers =
        remember(allTransfers, peer.deviceId) {
            allTransfers.filter { it.peerDeviceId == peer.deviceId }
        }
    val peerMessages =
        remember(allMessages, peer.deviceId) {
            allMessages.filter { it.peerDeviceId == peer.deviceId }
        }
    DeviceInfoScreen(
        peer = peer,
        os = os,
        autoAcceptEnabled = peer.deviceId in settings.autoAcceptPeerIds,
        pinned = peer.deviceId in settings.pinnedPeerIds,
        nickname = settings.peerNicknames[peer.deviceId].orEmpty(),
        clipboardSyncEnabled = peer.deviceId in settings.clipboardPeerIds,
        peerReceiveTreeUri = settings.peerReceiveTreeUris[peer.deviceId],
        peerTransfers = peerTransfers,
        peerMessages = peerMessages,
        copy = copy,
        modifier = modifier,
        onBack = onBack,
        onSearchInChat = onJumpToChatSearch,
        onToggleAutoAccept = { on -> host.setPeerAutoAccept(peer.deviceId, on) },
        onTogglePin = { on -> host.togglePinPeer(peer.deviceId, on) },
        onSaveNickname = { name -> host.setPeerNickname(peer.deviceId, name, copy) },
        onToggleClipboardSync = { on -> host.setPeerClipboardSync(peer.deviceId, on) },
        onSelectPeerFolder = { uri -> host.setPeerReceiveTreeUri(peer.deviceId, uri, copy) },
        onOpenExportedFile = { exp -> host.openExportedFile(exp, copy) },
        onShareExportedFile = { exp -> host.shareExportedFile(exp, copy) },
        onDeleteTransferItem = { txId, idx, loc -> host.deleteTransferItem(txId, idx, loc) },
        onReconnect = { host.reconnectPeer(peer, copy) },
        onConnectByIp = { ip, port -> host.connectPeer(peer.deviceId, listOf(ip), port) },
        onInvalidAddress = { host.showNotice(copy.invalidAddressError) },
        onClearHistory = { host.clearHistoryForPeer(peer.deviceId, copy) },
        onCopiedValue = { v -> host.showNotice(String.format(Locale.US, copy.copiedTextTemplate, v)) },
        onUnpair = {
            onClearInfo()
            host.unpair(peer.deviceId)
            host.selectPeer(null)
        },
    )
}

@Composable
private fun PairingOverlay(
    host: TeleportAppHost,
    pairingPrompt: PairingPrompt?,
    copy: UiCopy,
) {
    var confirmedPrompt by remember { mutableStateOf<PairingPrompt?>(null) }
    val pairingInProgress by host.pairingInProgress.collectAsStateWithLifecycle()
    val waiting = confirmedPrompt
    if (pairingPrompt != null) {
        PairingDialog(
            prompt = pairingPrompt,
            waitingForPeer = false,
            copy = copy,
            onConfirm = {
                confirmedPrompt = pairingPrompt
                host.confirmPairing()
            },
            onReject = { host.rejectPairing() },
        )
    } else if (waiting != null) {
        PairingDialog(
            prompt = waiting,
            waitingForPeer = true,
            copy = copy,
            onConfirm = {},
            onReject = { confirmedPrompt = null },
        )
    }
    LaunchedEffect(waiting, pairingInProgress) {
        val prompt = waiting ?: return@LaunchedEffect
        if (!pairingInProgress) {
            confirmedPrompt = null
            return@LaunchedEffect
        }
        val left = prompt.expiresAtMs - System.currentTimeMillis()
        if (left > 0) delay(left)
        if (confirmedPrompt === prompt) confirmedPrompt = null
    }
    LaunchedEffect(pairingPrompt) {
        if (pairingPrompt != null && pairingPrompt.peerDeviceId != confirmedPrompt?.peerDeviceId) {
            confirmedPrompt = null
        }
    }
}

private val SIDEBAR_WIDTH = 340.dp
private val INFO_WIDTH = 320.dp

@Composable
private fun FullScreenPage(
    page: String,
    host: TeleportAppHost,
    copy: UiCopy,
    peers: List<PeerStatus>,
    discovered: List<DiscoveredDevice>,
    wide: Boolean,
    modifier: Modifier,
    onBack: () -> Unit,
    onOpenQrScan: () -> Unit,
    onOpenSection: (String) -> Unit,
    onOpenPeerInfo: (PeerStatus) -> Unit,
) {
    when (page) {
        Page.DISCOVER -> DiscoverPagePane(host, copy, peers, discovered, modifier, onBack, onOpenQrScan)
        Page.QR_SCAN ->
            QrScanScreen(
                copy = copy,
                modifier = modifier,
                onBack = onBack,
                onDetected = { payload ->
                    onBack()
                    when (payload) {
                        is QrScanPayload.TeleportPeer ->
                            host.pairWith(listOf(payload.endpoint.ip), payload.endpoint.port, copy)
                        is QrScanPayload.WebGuestUrl -> host.openWebGuestUrl(payload.url, copy)
                        is QrScanPayload.DirectLink -> host.connectDirectUri(payload.uri)
                    }
                },
            )
        Page.WEB_GUEST -> WebGuestPagePane(host, copy, wide, modifier, onBack)
        else -> SettingsPagePane(page, host, copy, peers, wide, modifier, onBack, onOpenSection, onOpenPeerInfo)
    }
}

@Composable
private fun WebGuestPagePane(
    host: TeleportAppHost,
    copy: UiCopy,
    wide: Boolean,
    modifier: Modifier,
    onBack: () -> Unit,
) {
    val settings by host.settings.collectAsStateWithLifecycle()
    val session by host.webGuestSession.collectAsStateWithLifecycle()
    WebGuestScreen(
        session = session,
        language = settings.language,
        wide = wide,
        modifier = modifier,
        onBack = onBack,
        onStart = { scope -> host.startWebGuestSession(scope = scope) },
        onRestartWith = { scope, oneShot ->
            val current = session
            host.restartWebGuestSession(
                scope = scope,
                oneShot = oneShot,
                autoAccept = current?.autoAccept ?: true,
                inactivityTimeoutSec = current?.inactivityTimeoutSec ?: 1800L,
                preferredIp = current?.localIp,
            )
        },
        onStop = { host.stopWebGuest() },
        onShareUris = { uris, peerId -> host.shareUrisToWebGuest(uris, peerId) },
        onShareFolder = { uri, peerId -> host.shareFolderTreeToWebGuest(uri, peerId) },
        onRemoveShared = { id -> host.removeWebGuestSharedFile(id) },
        onSendText = { text, peerId -> host.sendWebGuestText(text, peerId) },
        onResolveApproval = { uid, ok -> host.resolveWebGuestUploadRequest(uid, ok) },
        onCancelUpload = { uid -> host.cancelWebGuestUpload(uid) },
        onSelectIp = { ip -> host.updateWebGuestDisplayIp(ip) },
        onExtend = { host.extendWebGuestSession() },
        onUpdateAutoAccept = { on -> host.updateWebGuestAutoAccept(on) },
        onUpdateTimeout = { sec -> host.updateWebGuestTimeout(sec) },
        onOpenReceived = { item -> host.openWebGuestReceivedFile(item, copy) },
        onShareReceived = { item -> host.shareWebGuestReceivedFile(item, copy) },
        onCopiedNotice = { value -> host.showNotice(String.format(Locale.US, copy.copiedTextTemplate, value)) },
    )
}

@Composable
private fun DiscoverPagePane(
    host: TeleportAppHost,
    copy: UiCopy,
    peers: List<PeerStatus>,
    discovered: List<DiscoveredDevice>,
    modifier: Modifier,
    onBack: () -> Unit,
    onOpenQrScan: () -> Unit,
) {
    val settings by host.settings.collectAsStateWithLifecycle()
    val localEndpoints by host.localEndpointsFlow.collectAsStateWithLifecycle()
    val waitingForPairing by host.waitingForPairing.collectAsStateWithLifecycle()
    var invalidTick by remember { mutableIntStateOf(0) }
    LaunchedEffect(invalidTick) {
        if (invalidTick > 0) host.showNotice(copy.invalidAddressError)
    }
    DiscoverScreen(
        discovered = discovered,
        pairedIds = peers.map { it.deviceId }.toSet(),
        localEndpoints = localEndpoints,
        stealthEnabled = settings.stealth,
        waitingForPairing = waitingForPairing,
        listMode = settings.discoverListMode,
        copy = copy,
        modifier = modifier,
        onBack = onBack,
        onStartRadar = { host.startRadar() },
        onStopRadar = { host.stopRadar() },
        onRescan = {
            host.stopRadar()
            host.startRadar()
        },
        onSetListMode = { list -> host.updateSettings { it.copy(discoverListMode = list) } },
        onSetWaitingForPairing = { host.setWaitingForPairing(it) },
        onPairDiscovered = { d -> host.pairWith(d.addresses, d.port, copy) },
        onOpenPaired = { d ->
            onBack()
            host.selectPeer(d.deviceId)
        },
        onPairManual = { ip, port -> host.pairWith(listOf(ip), port, copy) },
        onInvalidManualAddress = { invalidTick += 1 },
        onCopiedAddress = { addr ->
            host.showNotice(String.format(Locale.US, copy.copiedAddressTemplate, addr))
        },
        onOpenQrScan = onOpenQrScan,
    )
}

@Composable
private fun SettingsPagePane(
    page: String,
    host: TeleportAppHost,
    copy: UiCopy,
    peers: List<PeerStatus>,
    wide: Boolean,
    modifier: Modifier,
    onBack: () -> Unit,
    onOpenSection: (String) -> Unit,
    onOpenPeerInfo: (PeerStatus) -> Unit,
) {
    val settings by host.settings.collectAsStateWithLifecycle()
    val localEndpoints by host.localEndpointsFlow.collectAsStateWithLifecycle()
    val transfers by host.transfers.collectAsStateWithLifecycle()
    val pendingReceives =
        remember(transfers) {
            transfers.filter { it.direction == Direction.RECEIVE && it.status == TransferStatus.RECONNECTING }
        }
    val stagingBytes by host.stagingBytesFlow.collectAsStateWithLifecycle()
    SettingsScreen(
        section = page.removePrefix(Page.SECTION_PREFIX).takeIf { page.startsWith(Page.SECTION_PREFIX) },
        wide = wide,
        settings = settings,
        peers = peers,
        pendingReceives = pendingReceives,
        stagingBytes = stagingBytes,
        shortFingerprint = host.shortFingerprint(),
        localEndpoints = localEndpoints,
        copy = copy,
        modifier = modifier,
        onBack = onBack,
        onOpenSection = onOpenSection,
        onSaveName = { name -> host.updateSettings(copy) { it.copy(deviceName = name) } },
        onToggleVisible = { on -> host.updateSettings { it.copy(visible = on) } },
        onToggleStealth = { on -> host.updateSettings { it.copy(stealth = on) } },
        onToggleBackgroundListen = { on -> host.updateSettings { it.copy(backgroundListen = on) } },
        onToggleSubfolderPerTransfer = { on -> host.updateSettings { it.copy(subfolderPerTransfer = on) } },
        onToggleAutoAccept = { on -> host.updateSettings { it.copy(autoAccept = on) } },
        onToggleDeltaSync = { on -> host.updateSettings { it.copy(deltaSyncEnabled = on) } },
        onSelectAcceptTimeout = { sec -> host.updateSettings { it.copy(acceptTimeoutSec = sec) } },
        onSelectSpeedLimit = { limit -> host.updateSettings { it.copy(speedLimitBytesPerSec = limit) } },
        onSelectRetentionDays = { days -> host.updateSettings { it.copy(tempRetentionDays = days) } },
        onDiscardPendingReceives = { host.discardAllPendingReceives() },
        onSelectFolderUri = { uri -> host.setReceiveTreeUri(uri, copy) },
        onSelectTheme = { mode -> host.updateSettings { it.copy(themeMode = mode) } },
        onSelectAccent = { accent -> host.updateSettings { it.copy(accentColor = accent) } },
        onSelectLanguage = { lang -> host.updateSettings { it.copy(language = lang) } },
        onOpenPeerInfo = onOpenPeerInfo,
        onUnpair = { id -> host.unpair(id) },
        onClearAllHistory = { host.clearAllHistory(copy) },
        onListSavedReceipts = { host.listSavedReceipts() },
        onVerifySavedReceipt = { file -> host.verifySavedReceipt(file) },
        onVerifyExternalReceipt = { uri -> host.verifyExternalReceipt(uri) },
        onExportDiagnosticLog = { uri -> host.exportDiagnosticLog(uri, copy) },
        onOpenIssues = { host.openIssuesPage(copy) },
        onOpenBatterySettings = { host.openBatteryOptimizationSettings() },
        onCopiedValue = { v -> host.showNotice(String.format(Locale.US, copy.copiedTextTemplate, v)) },
    )
}

@Composable
private fun SelectDevicePlaceholder(copy: UiCopy) {
    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        EmptyState(title = copy.appTitle, body = copy.selectDeviceHint)
    }
}

private fun openPeer(
    peer: PeerStatus,
    sharing: Boolean,
    host: TeleportAppHost,
    copy: UiCopy,
) {
    if (sharing) {
        host.sendPendingShareToPeer(peer, copy)
    } else {
        host.selectPeer(peer.deviceId)
    }
}

private fun connectKnownPeer(
    peer: PeerStatus,
    host: TeleportAppHost,
) {
    val addr = peer.address
    val port = peer.port
    if (addr != null && port != null) {
        host.connectPeer(peer.deviceId, listOf(addr), port)
    }
}

@Composable
private fun StartupErrorScreen(
    failure: StartupFailure,
    copy: UiCopy,
    onRecover: () -> Unit,
) {
    val t = Teleport.tokens
    val body =
        when (failure.kind) {
            StartupErrorKind.IDENTITY_CORRUPT -> copy.startupIdentityErrorBody
            StartupErrorKind.TRUST_STORE_CORRUPT -> copy.startupTrustErrorBody
            StartupErrorKind.GENERIC -> String.format(copy.startupGenericErrorBody, failure.detail)
        }
    val actionLabel =
        if (failure.kind == StartupErrorKind.GENERIC) copy.startupRetryAction else copy.startupResetAction
    Column(
        modifier = Modifier.fillMaxSize().safeDrawingPadding().padding(24.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Text(text = copy.startupErrorTitle, style = MaterialTheme.typography.titleLarge, color = t.danger)
        Spacer(modifier = Modifier.height(12.dp))
        Text(text = body, style = MaterialTheme.typography.bodyMedium, color = t.text)
        Spacer(modifier = Modifier.height(20.dp))
        PrimaryButton(text = actionLabel, onClick = onRecover)
    }
}
