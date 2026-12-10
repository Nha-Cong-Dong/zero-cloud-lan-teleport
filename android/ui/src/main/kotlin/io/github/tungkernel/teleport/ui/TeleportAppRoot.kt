package io.github.tungkernel.teleport.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.PairingPrompt
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.ui.components.PairingDialog
import io.github.tungkernel.teleport.ui.screens.ChatScreen
import io.github.tungkernel.teleport.ui.screens.DeviceListScreen
import io.github.tungkernel.teleport.ui.screens.RadarScreen
import io.github.tungkernel.teleport.ui.screens.SettingsScreen
import io.github.tungkernel.teleport.ui.theme.TeleportTheme

private enum class MainTab {
    DEVICES,
    RADAR,
    SETTINGS,
}

/** Gốc điều hướng ứng dụng Compose Material 3 cho ZCL Teleport Android. */
@Composable
fun TeleportAppRoot(host: TeleportAppHost) {
    val settings by host.settings.collectAsState()
    val peers by host.peers.collectAsState()
    val discovered by host.discoveredPeers.collectAsState()
    val chatMessages by host.chatMessages.collectAsState()
    val transfers by host.transfers.collectAsState()
    val pairingPrompt by host.pairingPrompt.collectAsState()
    val pendingShare by host.pendingShare.collectAsState()
    val selectedPeerId by host.selectedPeerId.collectAsState()
    val notice by host.noticeMessage.collectAsState()
    val startupError by host.startupError.collectAsState()
    val copy = remember(settings.language) { copyForLanguage(settings.language) }
    val snackbarHostState = remember { SnackbarHostState() }
    var currentTab by rememberSaveable { mutableStateOf(MainTab.DEVICES) }

    LaunchedEffect(notice) {
        val msg = notice
        if (!msg.isNullOrBlank()) {
            snackbarHostState.showSnackbar(msg)
            host.consumeNotice()
        }
    }

    TeleportTheme(themeMode = settings.themeMode, accentColor = settings.accentColor) {
        val failure = startupError
        if (failure != null) {
            StartupErrorScreen(
                failure = failure,
                copy = copy,
                onRecover = { host.recoverFromStartupError() },
            )
        } else {
            ActiveSessionContent(
                selectedPeerId = selectedPeerId,
                peers = peers,
                discovered = discovered,
                chatMessages = chatMessages,
                transfers = transfers,
                pendingShare = pendingShare,
                settings = settings,
                pairingPrompt = pairingPrompt,
                currentTab = currentTab,
                onSelectTab = { currentTab = it },
                host = host,
                copy = copy,
                snackbarHostState = snackbarHostState,
            )
        }
    }
}

@Composable
private fun ActiveSessionContent(
    selectedPeerId: String?,
    peers: List<PeerStatus>,
    discovered: List<DiscoveredDevice>,
    chatMessages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    pendingShare: PendingShare?,
    settings: AppSettings,
    pairingPrompt: PairingPrompt?,
    currentTab: MainTab,
    onSelectTab: (MainTab) -> Unit,
    host: TeleportAppHost,
    copy: UiCopy,
    snackbarHostState: SnackbarHostState,
) {
    val activePeer = selectedPeerId?.let { id -> peers.firstOrNull { it.deviceId == id } }
    BackHandler(enabled = activePeer != null) {
        host.selectPeer(null)
    }
    if (activePeer != null) {
        PeerChatRoute(
            host = host,
            peer = activePeer,
            messages = filterMessagesForPeer(chatMessages, activePeer.deviceId),
            transfers = filterTransfersForPeer(transfers, activePeer.deviceId),
            language = settings.language,
            copy = copy,
            snackbarHostState = snackbarHostState,
        )
    } else {
        MainTabsRoute(
            currentTab = currentTab,
            onSelectTab = onSelectTab,
            host = host,
            copy = copy,
            peers = peers,
            discovered = discovered,
            pendingShare = pendingShare,
            settings = settings,
            snackbarHostState = snackbarHostState,
        )
    }
    pairingPrompt?.let { activePrompt ->
        PairingDialog(
            prompt = activePrompt,
            copy = copy,
            onConfirm = { host.confirmPairing() },
            onReject = { host.rejectPairing() },
        )
    }
}

@Composable
private fun MainTabsRoute(
    currentTab: MainTab,
    onSelectTab: (MainTab) -> Unit,
    host: TeleportAppHost,
    copy: UiCopy,
    peers: List<PeerStatus>,
    discovered: List<DiscoveredDevice>,
    pendingShare: PendingShare?,
    settings: AppSettings,
    snackbarHostState: SnackbarHostState,
) {
    MainTabsScaffold(
        currentTab = currentTab,
        onSelectTab = onSelectTab,
        copy = copy,
        snackbarHostState = snackbarHostState,
    ) { innerModifier ->
        TabScreenContent(
            tab = currentTab,
            host = host,
            copy = copy,
            modifier = innerModifier,
            peers = peers,
            discovered = discovered,
            pendingShare = pendingShare,
            settings = settings,
            snackbarHostState = snackbarHostState,
        )
    }
}

@Composable
private fun PeerChatRoute(
    host: TeleportAppHost,
    peer: PeerStatus,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    language: String,
    copy: UiCopy,
    snackbarHostState: SnackbarHostState,
) {
    ChatScreen(
        peer = peer,
        messages = messages,
        transfers = transfers,
        language = language,
        copy = copy,
        snackbarHostState = snackbarHostState,
        onBack = { host.selectPeer(null) },
        onSendChat = { host.sendChat(peer.deviceId, it) },
        onSendUris = { host.sendUris(peer.deviceId, it) },
        onSendTreeUri = { host.sendTreeUri(peer.deviceId, it) },
        onAcceptTransfer = { host.acceptTransfer(it) },
        onRejectTransfer = { host.rejectTransfer(it) },
        onCancelTransfer = { host.cancelTransfer(it) },
        onOpenExportedFile = { host.openExportedFile(it, copy) },
        onReconnect = { host.reconnectPeer(peer, copy) },
        onUnpair = { host.unpair(peer.deviceId) },
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MainTabsScaffold(
    currentTab: MainTab,
    onSelectTab: (MainTab) -> Unit,
    copy: UiCopy,
    snackbarHostState: SnackbarHostState,
    content: @Composable (Modifier) -> Unit,
) {
    Scaffold(
        topBar = { TopAppBar(title = { Text(text = copy.appTitle) }) },
        snackbarHost = { SnackbarHost(hostState = snackbarHostState) },
        bottomBar = {
            NavigationBar {
                NavigationBarItem(
                    selected = currentTab == MainTab.DEVICES,
                    onClick = { onSelectTab(MainTab.DEVICES) },
                    icon = { Icon(painter = painterResource(id = R.drawable.ic_devices), contentDescription = null) },
                    label = { Text(text = copy.tabDevices) },
                )
                NavigationBarItem(
                    selected = currentTab == MainTab.RADAR,
                    onClick = { onSelectTab(MainTab.RADAR) },
                    icon = { Icon(painter = painterResource(id = R.drawable.ic_radar), contentDescription = null) },
                    label = { Text(text = copy.tabRadar) },
                )
                NavigationBarItem(
                    selected = currentTab == MainTab.SETTINGS,
                    onClick = { onSelectTab(MainTab.SETTINGS) },
                    icon = { Icon(painter = painterResource(id = R.drawable.ic_settings), contentDescription = null) },
                    label = { Text(text = copy.tabSettings) },
                )
            }
        },
    ) { padding ->
        Box(modifier = Modifier.fillMaxSize().padding(padding)) {
            content(Modifier.fillMaxSize())
        }
    }
}

@Composable
private fun TabScreenContent(
    tab: MainTab,
    host: TeleportAppHost,
    copy: UiCopy,
    modifier: Modifier,
    peers: List<io.github.tungkernel.teleport.app.PeerStatus>,
    discovered: List<io.github.tungkernel.teleport.core.DiscoveredDevice>,
    pendingShare: PendingShare?,
    settings: io.github.tungkernel.teleport.app.AppSettings,
    snackbarHostState: SnackbarHostState,
) {
    var invalidAddrTick by remember { mutableStateOf(0) }
    LaunchedEffect(invalidAddrTick) {
        if (invalidAddrTick > 0) {
            snackbarHostState.showSnackbar(copy.invalidAddressError)
        }
    }
    Box(modifier = modifier) {
        when (tab) {
            MainTab.DEVICES ->
                DeviceListScreen(
                    peers = peers,
                    pendingShare = pendingShare,
                    copy = copy,
                    onSelectPeer = { peer -> handleSelectPeer(peer, pendingShare, host, copy) },
                    onConnectPeer = { peer -> handleConnectPeer(peer, host) },
                    onCancelShare = { host.clearPendingShare() },
                )
            MainTab.RADAR ->
                RadarScreen(
                    discovered = discovered,
                    localEndpoints = host.localEndpoints(),
                    copy = copy,
                    onStartRadar = { host.startRadar() },
                    onStopRadar = { host.stopRadar() },
                    onPairDiscovered = { d -> host.pairWith(d.addresses, d.port, copy) },
                    onPairManual = { ip, port -> host.pairWith(listOf(ip), port, copy) },
                    onInvalidManualAddress = { invalidAddrTick += 1 },
                )
            MainTab.SETTINGS ->
                SettingsScreen(
                    settings = settings,
                    shortFingerprint = host.shortFingerprint(),
                    localEndpoints = host.localEndpoints(),
                    copy = copy,
                    onSaveName = { name -> host.updateSettings(copy) { it.copy(deviceName = name) } },
                    onToggleStealth = { on -> host.updateSettings { it.copy(stealth = on) } },
                    onToggleBackgroundListen = { on -> host.updateSettings { it.copy(backgroundListen = on) } },
                    onToggleAutoAccept = { on -> host.updateSettings { it.copy(autoAccept = on) } },
                    onSelectAcceptTimeout = { sec -> host.updateSettings { it.copy(acceptTimeoutSec = sec) } },
                    onSelectSpeedLimit = { limit -> host.updateSettings { it.copy(speedLimitBytesPerSec = limit) } },
                    onSelectFolderUri = { uri -> host.setReceiveTreeUri(uri, copy) },
                    onSelectTheme = { mode -> host.updateSettings { it.copy(themeMode = mode) } },
                    onSelectAccent = { accent -> host.updateSettings { it.copy(accentColor = accent) } },
                    onSelectLanguage = { lang -> host.updateSettings { it.copy(language = lang) } },
                )
        }
    }
}

private fun handleSelectPeer(
    peer: io.github.tungkernel.teleport.app.PeerStatus,
    pendingShare: PendingShare?,
    host: TeleportAppHost,
    copy: UiCopy,
) {
    if (pendingShare == null) {
        host.selectPeer(peer.deviceId)
    } else {
        host.sendPendingShareToPeer(peer, copy)
    }
}

private fun handleConnectPeer(
    peer: io.github.tungkernel.teleport.app.PeerStatus,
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
    val body =
        when (failure.kind) {
            StartupErrorKind.IDENTITY_CORRUPT -> copy.startupIdentityErrorBody
            StartupErrorKind.TRUST_STORE_CORRUPT -> copy.startupTrustErrorBody
            StartupErrorKind.GENERIC -> String.format(copy.startupGenericErrorBody, failure.detail)
        }
    val actionLabel =
        if (failure.kind == StartupErrorKind.GENERIC) {
            copy.startupRetryAction
        } else {
            copy.startupResetAction
        }
    Scaffold { padding ->
        Column(
            modifier = Modifier.fillMaxSize().padding(padding).padding(24.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.Start,
        ) {
            Text(
                text = copy.startupErrorTitle,
                style = MaterialTheme.typography.headlineSmall,
                color = MaterialTheme.colorScheme.error,
            )
            Spacer(modifier = Modifier.height(12.dp))
            Text(
                text = body,
                style = MaterialTheme.typography.bodyMedium,
            )
            Spacer(modifier = Modifier.height(20.dp))
            Button(onClick = onRecover) {
                Text(text = actionLabel)
            }
        }
    }
}
