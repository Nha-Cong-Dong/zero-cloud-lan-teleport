package io.github.tungkernel.teleport.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import io.github.tungkernel.teleport.app.AndroidDeltaBasisOpener
import io.github.tungkernel.teleport.app.AndroidDirectWifiDriver
import io.github.tungkernel.teleport.app.AndroidTransferWakeGuard
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.AppSettingsStore
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.PairingPrompt
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TeleportNode
import io.github.tungkernel.teleport.app.TeleportNodeConfig
import io.github.tungkernel.teleport.app.TeleportService
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.app.WebGuestController
import io.github.tungkernel.teleport.app.WebGuestSessionState
import io.github.tungkernel.teleport.app.guessMimeType
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.net.AndroidNsdDiscovery
import io.github.tungkernel.teleport.net.AndroidWifiSocketBinder
import io.github.tungkernel.teleport.net.listLocalLanIpv4Addresses
import io.github.tungkernel.teleport.trust.AndroidKeyStoreWrapper
import io.github.tungkernel.teleport.trust.IdentityError
import io.github.tungkernel.teleport.trust.TrustStoreError
import io.github.tungkernel.teleport.ui.components.ThumbnailCache
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean

/** Phân loại lỗi khởi tạo nút mạng để màn hình khôi phục hiển thị hướng xử lý phù hợp. */
enum class StartupErrorKind {
    IDENTITY_CORRUPT,
    TRUST_STORE_CORRUPT,
    GENERIC,
}

/** Trạng thái lỗi khởi tạo nút mạng khi chứng chỉ, khóa hoặc `trusted.json` bị hỏng. */
data class StartupFailure(
    val kind: StartupErrorKind,
    val detail: String,
)

/** Giữ vòng đời [TeleportNode], Foreground Service và thao tác bất đồng bộ cho giao diện Compose. */
class TeleportAppHost private constructor(
    internal val appContext: Context,
) {
    internal val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private val configDir = File(appContext.filesDir, CONFIG_SUBDIR).apply { mkdirs() }
    private val stagingDir = File(appContext.filesDir, STAGING_SUBDIR).apply { mkdirs() }
    private val webGuestDir = File(appContext.filesDir, WEB_GUEST_SUBDIR).apply { mkdirs() }
    internal val webGuestController =
        WebGuestController(
            receiveDir = webGuestDir,
            deviceNameProvider = { _settings.value.deviceName },
            lanHostProvider = {
                listLocalLanIpv4Addresses().firstOrNull() ?: "127.0.0.1"
            },
            lanHostsProvider = { listLocalLanIpv4Addresses() },
            stagingDir = File(stagingDir, "web_guest_part"),
            exporterProvider = { resolvePeerExporter(appContext, _settings.value, null) },
            wakeGuard = AndroidTransferWakeGuard(appContext),
            themeProvider = { _settings.value.themeMode },
            accentProvider = { _settings.value.accentColor },
            fontBytesProvider = { loadBundledWebFontBytes(appContext) },
            onRunningChanged = { running ->
                foregroundService.setWebGuestRunning(running)
                foregroundService.sync(_transfers.value)
            },
        )
    val webGuestSession: StateFlow<WebGuestSessionState?> = webGuestController.session
    private val collectorJobs = mutableListOf<Job>()

    private val _settings =
        MutableStateFlow(
            runCatching { AppSettingsStore.load(configDir) }.getOrDefault(AppSettings()),
        )
    val settings: StateFlow<AppSettings> = _settings.asStateFlow()

    private val _peers = MutableStateFlow<List<PeerStatus>>(emptyList())
    val peers: StateFlow<List<PeerStatus>> = _peers.asStateFlow()

    private val _discoveredPeers = MutableStateFlow<List<DiscoveredDevice>>(emptyList())
    val discoveredPeers: StateFlow<List<DiscoveredDevice>> = _discoveredPeers.asStateFlow()

    private val _chatMessages = MutableStateFlow<List<ChatEntry>>(emptyList())
    val chatMessages: StateFlow<List<ChatEntry>> = _chatMessages.asStateFlow()

    private val _transfers = MutableStateFlow<List<TransferSnapshot>>(emptyList())
    val transfers: StateFlow<List<TransferSnapshot>> = _transfers.asStateFlow()

    private val _pairingPrompt = MutableStateFlow<PairingPrompt?>(null)
    val pairingPrompt: StateFlow<PairingPrompt?> = _pairingPrompt.asStateFlow()

    private val _pairingInProgress = MutableStateFlow(false)
    val pairingInProgress: StateFlow<Boolean> = _pairingInProgress.asStateFlow()

    private val _stagingBytesFlow = MutableStateFlow(0L)
    val stagingBytesFlow: StateFlow<Long> = _stagingBytesFlow.asStateFlow()

    private val _waitingForPairing = MutableStateFlow(false)
    val waitingForPairing: StateFlow<Boolean> = _waitingForPairing.asStateFlow()

    private val _localEndpointsFlow = MutableStateFlow<List<String>>(emptyList())
    val localEndpointsFlow: StateFlow<List<String>> = _localEndpointsFlow.asStateFlow()

    private val _unreadByPeer = MutableStateFlow<Map<String, Int>>(emptyMap())
    val unreadByPeer: StateFlow<Map<String, Int>> = _unreadByPeer.asStateFlow()

    private val _sentImageUris = MutableStateFlow<Map<String, List<String>>>(emptyMap())
    val sentImageUris: StateFlow<Map<String, List<String>>> = _sentImageUris.asStateFlow()

    private val _startupError = MutableStateFlow<StartupFailure?>(null)
    val startupError: StateFlow<StartupFailure?> = _startupError.asStateFlow()

    private val _pendingShare = MutableStateFlow<PendingShare?>(null)
    val pendingShare: StateFlow<PendingShare?> = _pendingShare.asStateFlow()

    private val _selectedPeerId = MutableStateFlow<String?>(null)
    val selectedPeerId: StateFlow<String?> = _selectedPeerId.asStateFlow()

    private val _noticeMessage = MutableStateFlow<String?>(null)
    val noticeMessage: StateFlow<String?> = _noticeMessage.asStateFlow()

    private val isForeground = AtomicBoolean(true)
    private val resendUrisByTransfer = ConcurrentHashMap<String, List<Uri>>()
    private val resendTreeByTransfer = ConcurrentHashMap<String, Uri>()
    private val alerts =
        HostAlertDispatcher(
            appContext = appContext,
            isForeground = { isForeground.get() },
            selectedPeerId = { _selectedPeerId.value },
            currentSettings = { _settings.value },
            currentPeers = { _peers.value },
            onIncrementUnread = { peerId ->
                val cur = _unreadByPeer.value
                _unreadByPeer.value = cur + (peerId to ((cur[peerId] ?: 0) + 1))
            },
        )

    @Volatile
    private var activeNode: TeleportNode? = null

    val nodeOrNull: TeleportNode?
        get() = activeNode

    val node: TeleportNode
        get() = activeNode ?: error("Nút mạng chưa sẵn sàng")

    @Volatile
    private var started = false

    @Volatile
    private var lastLanIps: List<String> = emptyList()

    private val foregroundService =
        HostForegroundController(
            appContext = appContext,
            isNodeStarted = { started },
            currentSettings = { _settings.value },
        )

    init {
        initNode()
        registerLanNetworkCallback(appContext, ::refreshLocalEndpoints)
        if (_settings.value.onboardingCompleted) {
            ensureStarted()
        }
    }

    fun setForeground(foreground: Boolean) {
        isForeground.set(foreground)
        if (foreground) {
            foregroundService.setTaskRemoved(false)
            activeNode?.setTaskRemoved(false)
            activeNode?.setForegroundDiscovery(true)
            foregroundService.sync(_transfers.value)
            refreshLocalEndpoints()
            TeleportService.cancelPairingNotification(appContext)
            _selectedPeerId.value?.let { clearUnreadForPeer(it) }
        } else {
            activeNode?.setForegroundDiscovery(false)
        }
    }

    fun shortFingerprint(): String = activeNode?.identity?.shortFingerprint.orEmpty()

    fun selectPeer(deviceId: String?) {
        _selectedPeerId.value = deviceId
        if (deviceId != null) {
            clearUnreadForPeer(deviceId)
        }
    }

    private fun clearUnreadForPeer(deviceId: String) {
        val current = _unreadByPeer.value
        if (deviceId in current) {
            _unreadByPeer.value = current - deviceId
        }
        TeleportService.cancelPeerChatNotification(appContext, deviceId)
    }

    fun consumeNotice() {
        _noticeMessage.value = null
    }

    fun showNotice(message: String) {
        _noticeMessage.value = message
    }

    fun localEndpoints(): List<String> {
        val port = activeNode?.listeningPort ?: return emptyList()
        return listLocalLanIpv4Addresses().map { ip -> "$ip:$port" }
    }

    fun refreshLocalEndpoints() {
        val ips = listLocalLanIpv4Addresses()
        val prevIps = lastLanIps
        lastLanIps = ips
        val port = activeNode?.listeningPort
        _localEndpointsFlow.value = if (port != null) ips.map { ip -> "$ip:$port" } else emptyList()
        activeNode?.onLanNetworkChanged(
            available = ips.isNotEmpty(),
            endpointsChanged = ips != prevIps,
        )
    }

    fun onIncomingShare(intent: Intent?) {
        val parsed = ShareIntentParser.parse(intent) ?: return
        _pendingShare.value = parsed
        _selectedPeerId.value = null
    }

    fun clearPendingShare() {
        _pendingShare.value = null
    }

    internal fun postNotice(message: String) {
        _noticeMessage.value = message
    }

    internal fun consumePendingShare(): PendingShare? {
        val current = _pendingShare.value ?: return null
        _pendingShare.value = null
        return current
    }

    internal fun updateStagingBytes(bytes: Long) {
        _stagingBytesFlow.value = bytes
    }

    internal fun clearSelectedPeerIf(deviceId: String) {
        if (_selectedPeerId.value == deviceId) {
            _selectedPeerId.value = null
        }
    }

    internal fun launchNodeAction(block: suspend (TeleportNode) -> Unit) {
        val currentNode = activeNode ?: return
        scope.launch { runActionSafely { block(currentNode) } }
    }

    fun sendPendingShareTo(peerDeviceId: String) {
        val share = _pendingShare.value ?: return
        val currentNode = activeNode ?: return
        _pendingShare.value = null
        _selectedPeerId.value = peerDeviceId
        scope.launch {
            runActionSafely {
                dispatchShare(currentNode, peerDeviceId, share)
            }
        }
    }

    fun sendPendingShareToPeer(
        peer: PeerStatus,
        copy: UiCopy,
    ) {
        if (peer.online) {
            sendPendingShareTo(peer.deviceId)
            return
        }
        val share = _pendingShare.value ?: return
        val addr = peer.address
        val port = peer.port
        if (addr == null || port == null) {
            _noticeMessage.value = copy.peerOfflineError
            return
        }
        val currentNode = activeNode ?: return
        _noticeMessage.value = copy.connectingToPeerMsg
        scope.launch {
            val connected =
                runCatching {
                    currentNode.connectPeer(peer.deviceId, listOf(addr), port)
                }.isSuccess
            if (!connected) {
                _noticeMessage.value = copy.peerOfflineError
                return@launch
            }
            if (_pendingShare.compareAndSet(share, null)) {
                _selectedPeerId.value = peer.deviceId
                runActionSafely {
                    dispatchShare(currentNode, peer.deviceId, share)
                }
            }
        }
    }

    private suspend fun dispatchShare(
        currentNode: TeleportNode,
        peerDeviceId: String,
        share: PendingShare,
    ) {
        when (share) {
            is PendingShare.Text -> {
                val trimmed = share.text.trim()
                if (trimmed.isNotEmpty()) {
                    currentNode.sendChatText(peerDeviceId, trimmed)
                }
            }
            is PendingShare.Files -> {
                val sources = ShareIntentParser.buildSendSources(appContext, share.uris)
                if (sources.isNotEmpty()) {
                    val txId = currentNode.sendFiles(peerDeviceId, sources)
                    recordOutgoingUris(txId, share.uris)
                }
            }
        }
    }

    fun deleteChatMessage(msgId: String) {
        activeNode?.deleteChatMessage(msgId)
    }

    fun deleteTransfer(transferId: String) {
        activeNode?.deleteTransfer(transferId)
        resendUrisByTransfer.remove(transferId)
        resendTreeByTransfer.remove(transferId)
        _sentImageUris.value = _sentImageUris.value - transferId
        scope.launch { ThumbnailCache.removeTransferThumbnails(appContext, transferId) }
    }

    fun deleteTransferItem(
        transferId: String,
        itemIndex: Int,
        location: String? = null,
    ) {
        activeNode?.deleteTransferItem(transferId, itemIndex, location)
        val curSent = _sentImageUris.value[transferId]
        if (curSent != null) {
            val dropIdx =
                when {
                    !location.isNullOrBlank() -> curSent.indexOfFirst { it == location }
                    itemIndex in curSent.indices -> itemIndex
                    else -> -1
                }
            val nextSent = if (dropIdx >= 0) curSent.filterIndexed { i, _ -> i != dropIdx } else curSent
            _sentImageUris.value =
                if (nextSent.isEmpty()) {
                    _sentImageUris.value - transferId
                } else {
                    _sentImageUris.value + (transferId to nextSent)
                }
        }
        scope.launch {
            val remaining = ThumbnailCache.removeTransferThumbnailAt(appContext, transferId, itemIndex, location)
            if (curSent == null && remaining.isNotEmpty()) {
                _sentImageUris.value = _sentImageUris.value + (transferId to remaining)
            }
        }
    }

    fun sendChat(
        peerDeviceId: String,
        text: String,
    ) {
        val currentNode = activeNode ?: return
        val trimmed = text.trim()
        if (trimmed.isEmpty()) {
            return
        }
        scope.launch {
            runActionSafely {
                currentNode.sendChatText(peerDeviceId, trimmed)
            }
        }
    }

    fun sendUris(
        peerDeviceId: String,
        uris: List<Uri>,
    ) {
        val currentNode = activeNode ?: return
        if (uris.isEmpty()) {
            return
        }
        scope.launch {
            runActionSafely {
                val sources = ShareIntentParser.buildSendSources(appContext, uris)
                val txId = currentNode.sendFiles(peerDeviceId, sources)
                recordOutgoingUris(txId, uris)
            }
        }
    }

    fun sendTreeUri(
        peerDeviceId: String,
        treeUri: Uri,
    ) {
        val currentNode = activeNode ?: return
        scope.launch {
            runActionSafely {
                val sources = ShareIntentParser.buildSendTreeSources(appContext, treeUri)
                if (sources.isNotEmpty()) {
                    val txId = currentNode.sendFiles(peerDeviceId, sources)
                    resendTreeByTransfer[txId] = treeUri
                }
            }
        }
    }

    fun canResend(transferId: String): Boolean =
        resendUrisByTransfer.containsKey(transferId) || resendTreeByTransfer.containsKey(transferId)

    fun resendTransfer(
        transferId: String,
        peerDeviceId: String,
    ) {
        val uris = resendUrisByTransfer[transferId]
        if (uris != null) {
            sendUris(peerDeviceId, uris)
            return
        }
        val tree = resendTreeByTransfer[transferId]
        if (tree != null) {
            sendTreeUri(peerDeviceId, tree)
        }
    }

    internal fun recordOutgoingUris(
        transferId: String,
        uris: List<Uri>,
    ) {
        resendUrisByTransfer[transferId] = uris
        if (uris.isNotEmpty()) {
            val previewList = uris.take(MAX_TRACKED_PREVIEW_URIS).map { it.toString() }
            _sentImageUris.value = _sentImageUris.value + (transferId to previewList)
            scope.launch {
                ThumbnailCache.persistTransferThumbnails(appContext, transferId, uris)
            }
        }
    }

    fun acceptTransfer(
        transferId: String,
        alwaysAcceptPeerId: String? = null,
    ) {
        val currentNode = activeNode ?: return
        TeleportService.cancelOfferNotification(appContext, transferId)
        if (!alwaysAcceptPeerId.isNullOrBlank()) {
            setPeerAutoAccept(alwaysAcceptPeerId, enabled = true)
        }
        scope.launch { runActionSafely { currentNode.acceptTransfer(transferId) } }
    }

    fun rejectTransfer(transferId: String) {
        val currentNode = activeNode ?: return
        TeleportService.cancelOfferNotification(appContext, transferId)
        scope.launch { runActionSafely { currentNode.rejectTransfer(transferId) } }
    }

    fun cancelTransfer(transferId: String) {
        val currentNode = activeNode ?: return
        TeleportService.cancelOfferNotification(appContext, transferId)
        scope.launch { runActionSafely { currentNode.cancelTransfer(transferId) } }
    }

    fun completeOnboarding(deviceName: String) {
        val trimmed = deviceName.trim()
        updateSettings { cur ->
            val nextName = trimmed.ifEmpty { cur.deviceName }
            cur.copy(deviceName = nextName, onboardingCompleted = true)
        }
        ensureStarted()
    }

    fun setWaitingForPairing(enabled: Boolean) {
        activeNode?.setWaitingForPairing(enabled)
    }

    fun suggestedDeviceName(): String {
        val globalName =
            runCatching {
                Settings.Global.getString(appContext.contentResolver, Settings.Global.DEVICE_NAME)?.trim()
            }.getOrNull()
        if (!globalName.isNullOrBlank()) {
            return globalName
        }
        return buildDeviceDefaultName()
    }

    fun updateSettings(
        copy: UiCopy? = null,
        transform: (AppSettings) -> AppSettings,
    ) {
        val currentNode = activeNode ?: return
        runCatching {
            val updated = currentNode.updateSettings(transform)
            webGuestController.updateAppearance(updated.themeMode, updated.accentColor)
            if (copy != null) {
                _noticeMessage.value = copy.settingsSavedMsg
            }
        }.onFailure {
            _noticeMessage.value = (copy ?: copyForLanguage(_settings.value.language)).settingsSaveError
        }
    }

    /** Xóa tệp danh tính hoặc danh sách tin cậy bị hỏng theo loại lỗi và khởi tạo lại nút mạng. */
    fun recoverFromStartupError() {
        val currentFailure = _startupError.value ?: return
        when (currentFailure.kind) {
            StartupErrorKind.IDENTITY_CORRUPT -> {
                for (name in IDENTITY_FILES) {
                    runCatching { File(configDir, name).delete() }
                }
            }
            StartupErrorKind.TRUST_STORE_CORRUPT -> {
                runCatching { File(configDir, TRUST_STORE_FILE).delete() }
            }
            StartupErrorKind.GENERIC -> Unit
        }
        started = false
        initNode()
        ensureStarted()
    }

    private fun initNode() {
        clearCollectors()
        val created =
            try {
                TeleportNode(
                    TeleportNodeConfig(
                        configDir = configDir,
                        stagingDir = stagingDir,
                        keyWrapper = AndroidKeyStoreWrapper(),
                        exporterProvider = { resolvePeerExporter(appContext, _settings.value, null) },
                        exporterForPeerProvider = {
                                peerId ->
                            resolvePeerExporter(appContext, _settings.value, peerId)
                        },
                        socketBinder = AndroidWifiSocketBinder(appContext),
                        wakeGuard = AndroidTransferWakeGuard(appContext),
                        discoveryFactory = { AndroidNsdDiscovery(appContext) },
                        appVersion = BuildConfig.VERSION_NAME,
                        osName = OS_NAME,
                        sendSourceResolver = { desc, entry -> resolveHostSendSource(appContext, desc, entry) },
                        deltaBasisOpener = AndroidDeltaBasisOpener(appContext),
                        directWifiDriver = AndroidDirectWifiDriver(appContext),
                    ),
                )
            } catch (e: IdentityError) {
                activeNode = null
                _startupError.value = StartupFailure(StartupErrorKind.IDENTITY_CORRUPT, e.message ?: "IdentityError")
                return
            } catch (e: TrustStoreError) {
                activeNode = null
                _startupError.value =
                    StartupFailure(
                        StartupErrorKind.TRUST_STORE_CORRUPT,
                        e.message ?: "TrustStoreError",
                    )
                return
            } catch (e: Exception) {
                activeNode = null
                _startupError.value =
                    StartupFailure(
                        StartupErrorKind.GENERIC,
                        e.message ?: e.javaClass.simpleName,
                    )
                return
            }
        activeNode = created
        created.setOnRemoteClipReady { ready, peerName ->
            if (AndroidClipboardBridge.writeRemoteClip(appContext, ready)) {
                val copy = copyForLanguage(_settings.value.language)
                _noticeMessage.value =
                    String.format(java.util.Locale.US, copy.clipboardReceivedNoticeTemplate, peerName)
            }
        }
        _startupError.value = null
        _stagingBytesFlow.value = runCatching { created.stagingBytes() }.getOrDefault(0L)
        attachNodeCollectors(created)
    }

    private fun attachNodeCollectors(targetNode: TeleportNode) {
        collectorJobs +=
            scope.launch {
                targetNode.settings.collect { next ->
                    _settings.value = next
                    foregroundService.sync(_transfers.value)
                }
            }
        collectorJobs += scope.launch { targetNode.peers.collect { _peers.value = it } }
        collectorJobs += scope.launch { targetNode.discoveredPeers.collect { _discoveredPeers.value = it } }
        collectorJobs += scope.launch { targetNode.waitingForPairing.collect { _waitingForPairing.value = it } }
        collectorJobs += scope.launch { targetNode.pairingInProgress.collect { _pairingInProgress.value = it } }
        collectorJobs +=
            scope.launch {
                targetNode.chatMessages.collect { list ->
                    alerts.onChatMessages(list)
                    _chatMessages.value = list
                }
            }
        collectorJobs +=
            scope.launch {
                targetNode.pairingPrompt.collect { prompt ->
                    alerts.onPairingPrompt(prompt)
                    _pairingPrompt.value = prompt
                }
            }
        collectorJobs +=
            scope.launch {
                targetNode.transfers.collect { list ->
                    alerts.onTransfers(list)
                    _transfers.value = list
                    _stagingBytesFlow.value = runCatching { targetNode.stagingBytes() }.getOrDefault(0L)
                    foregroundService.sync(list)
                }
            }
    }

    private fun clearCollectors() {
        for (job in collectorJobs) {
            job.cancel()
        }
        collectorJobs.clear()
    }

    private fun ensureStarted() {
        val currentNode = activeNode ?: return
        if (started) {
            return
        }
        started = true
        TeleportService.cancelHandler = { transferId -> cancelTransfer(transferId) }
        TeleportService.acceptHandler = { transferId -> acceptTransfer(transferId) }
        TeleportService.rejectHandler = { transferId -> rejectTransfer(transferId) }
        TeleportService.timeoutHandler = { handleForegroundServiceTimeout() }
        TeleportService.taskRemovedHandler = { handleTaskRemoved() }
        scope.launch {
            val defaultName = buildDeviceDefaultName()
            val cur = currentNode.settings.value
            if (cur.deviceName == AppSettings.DEFAULT_DEVICE_NAME && defaultName != AppSettings.DEFAULT_DEVICE_NAME) {
                runCatching { currentNode.updateSettings { it.copy(deviceName = defaultName) } }
            }
            runCatching { currentNode.start() }
                .onSuccess {
                    refreshLocalEndpoints()
                    currentNode.setForegroundDiscovery(isForeground.get())
                    foregroundService.sync(_transfers.value)
                }
                .onFailure {
                    _noticeMessage.value = copyForLanguage(_settings.value.language).startNodeError
                }
        }
    }

    internal fun handleTaskRemoved() {
        foregroundService.setTaskRemoved(true)
        activeNode?.setTaskRemoved(true)
        if (!hasActiveTransfer(_transfers.value) && !webGuestController.isRunning) {
            foregroundService.stopNow()
        } else {
            foregroundService.sync(_transfers.value)
        }
    }

    internal fun handleForegroundServiceTimeout() {
        foregroundService.onTimeoutReset()
        val sync = computeBackgroundTimeoutSync(_settings.value) ?: return
        _settings.value = sync.updatedSettings
        _noticeMessage.value = sync.noticeMessage
        scope.launch {
            runCatching {
                activeNode?.updateSettings { it.copy(backgroundListen = false) }
            }
        }
    }

    fun startWebGuest() {
        startWebGuestSession()
    }

    fun stopWebGuest() {
        scope.launch {
            runCatching { webGuestController.stop() }
        }
    }

    internal suspend fun runActionSafely(block: suspend () -> Unit) {
        try {
            block()
        } catch (err: Exception) {
            _noticeMessage.value = formatErrorForUser(err, copyForLanguage(_settings.value.language))
        }
    }

    private fun buildDeviceDefaultName(): String {
        val model = Build.MODEL?.trim().orEmpty()
        return if (model.isNotEmpty()) model else AppSettings.DEFAULT_DEVICE_NAME
    }

    companion object {
        private const val CONFIG_SUBDIR = "zcl_teleport_cfg"
        private const val STAGING_SUBDIR = "zcl_teleport_stg"
        private const val WEB_GUEST_SUBDIR = "zcl_teleport_web_guest"
        private const val OS_NAME = "android"
        private const val TRUST_STORE_FILE = "trusted.json"
        private val IDENTITY_FILES = listOf("device.crt", "device.key.enc", "device.key")

        @Volatile
        private var instance: TeleportAppHost? = null

        fun getInstance(context: Context): TeleportAppHost =
            instance ?: synchronized(this) {
                instance ?: TeleportAppHost(context.applicationContext).also { instance = it }
            }
    }
}

internal data class TimeoutSyncResult(
    val updatedSettings: AppSettings,
    val noticeMessage: String,
)

internal fun computeBackgroundTimeoutSync(current: AppSettings): TimeoutSyncResult? {
    if (!current.backgroundListen) {
        return null
    }
    return TimeoutSyncResult(
        updatedSettings = current.copy(backgroundListen = false),
        noticeMessage = copyForLanguage(current.language).backgroundListenTimeoutNotice,
    )
}

internal fun launchOpenExportedFile(
    context: Context,
    exported: ExportedFile,
): Boolean {
    if (!exported.location.startsWith(CONTENT_URI_PREFIX)) {
        return false
    }
    val uri = runCatching { Uri.parse(exported.location) }.getOrNull() ?: return false
    val mime = guessMimeType(exported.displayName) ?: WILDCARD_MIME
    val viewIntent =
        Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, mime)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    return runCatching {
        context.startActivity(viewIntent)
    }.isSuccess
}

internal fun launchShareExportedFile(
    context: Context,
    exported: ExportedFile,
): Boolean {
    if (!exported.location.startsWith(CONTENT_URI_PREFIX)) {
        return false
    }
    val uri = runCatching { Uri.parse(exported.location) }.getOrNull() ?: return false
    val mime = guessMimeType(exported.displayName) ?: WILDCARD_MIME
    val sendIntent =
        Intent(Intent.ACTION_SEND).apply {
            type = mime
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    val chooser =
        Intent.createChooser(sendIntent, exported.displayName).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    return runCatching {
        context.startActivity(chooser)
    }.isSuccess
}

internal suspend fun discardAllStagingImpl(node: TeleportNode): Long {
    for (item in node.listPendingReceives()) {
        runCatching { node.discardPendingReceive(item.transferId) }
    }
    runCatching { node.clearOrphanStagingDirs() }
    return runCatching { node.stagingBytes() }.getOrDefault(0L)
}

private const val CONTENT_URI_PREFIX = "content://"
private const val WILDCARD_MIME = "*/*"
private const val MAX_TRACKED_PREVIEW_URIS = 24
