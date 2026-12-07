package io.github.tungkernel.teleport.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import io.github.tungkernel.teleport.app.AndroidMediaStoreExporter
import io.github.tungkernel.teleport.app.AndroidSafTreeExporter
import io.github.tungkernel.teleport.app.AndroidTransferWakeGuard
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.PairingPrompt
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.ReceiveExporter
import io.github.tungkernel.teleport.app.TeleportNode
import io.github.tungkernel.teleport.app.TeleportNodeConfig
import io.github.tungkernel.teleport.app.TeleportService
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.core.PairingOutcome
import io.github.tungkernel.teleport.net.AndroidNsdDiscovery
import io.github.tungkernel.teleport.net.AndroidWifiSocketBinder
import io.github.tungkernel.teleport.net.listLocalLanIpv4Addresses
import io.github.tungkernel.teleport.trust.AndroidKeyStoreWrapper
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.io.File

/** Giữ vòng đời [TeleportNode], Foreground Service và thao tác bất đồng bộ cho giao diện Compose. */
class TeleportAppHost private constructor(
    private val appContext: Context,
) {
    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private val configDir = File(appContext.filesDir, CONFIG_SUBDIR).apply { mkdirs() }
    private val stagingDir = File(appContext.filesDir, STAGING_SUBDIR).apply { mkdirs() }

    val node: TeleportNode =
        TeleportNode(
            TeleportNodeConfig(
                configDir = configDir,
                stagingDir = stagingDir,
                keyWrapper = AndroidKeyStoreWrapper(),
                exporterProvider = ::resolveExporter,
                socketBinder = AndroidWifiSocketBinder(appContext),
                wakeGuard = AndroidTransferWakeGuard(appContext),
                discoveryFactory = { AndroidNsdDiscovery(appContext) },
                appVersion = APP_VERSION,
                osName = OS_NAME,
            ),
        )

    val settings: StateFlow<AppSettings> = node.settings
    val peers: StateFlow<List<PeerStatus>> = node.peers
    val discoveredPeers: StateFlow<List<DiscoveredDevice>> = node.discoveredPeers
    val chatMessages: StateFlow<List<ChatEntry>> = node.chatMessages
    val transfers: StateFlow<List<TransferSnapshot>> = node.transfers
    val pairingPrompt: StateFlow<PairingPrompt?> = node.pairingPrompt

    private val _pendingShare = MutableStateFlow<PendingShare?>(null)
    val pendingShare: StateFlow<PendingShare?> = _pendingShare.asStateFlow()

    private val _selectedPeerId = MutableStateFlow<String?>(null)
    val selectedPeerId: StateFlow<String?> = _selectedPeerId.asStateFlow()

    private val _noticeMessage = MutableStateFlow<String?>(null)
    val noticeMessage: StateFlow<String?> = _noticeMessage.asStateFlow()

    @Volatile
    private var started = false

    @Volatile
    private var serviceRunning = false
    private val notifyThrottle = NotificationUpdateThrottle()

    init {
        ensureStarted()
    }

    fun selectPeer(deviceId: String?) {
        _selectedPeerId.value = deviceId
    }

    fun consumeNotice() {
        _noticeMessage.value = null
    }

    fun showNotice(message: String) {
        _noticeMessage.value = message
    }

    fun localEndpoints(): List<String> {
        val port = node.listeningPort
        return listLocalLanIpv4Addresses().map { ip -> "$ip:$port" }
    }

    fun onIncomingShare(intent: Intent?) {
        val parsed = ShareIntentParser.parse(intent) ?: return
        _pendingShare.value = parsed
        _selectedPeerId.value = null
    }

    fun clearPendingShare() {
        _pendingShare.value = null
    }

    fun sendPendingShareTo(peerDeviceId: String) {
        val share = _pendingShare.value ?: return
        _pendingShare.value = null
        _selectedPeerId.value = peerDeviceId
        when (share) {
            is PendingShare.Text -> sendChat(peerDeviceId, share.text)
            is PendingShare.Files -> sendUris(peerDeviceId, share.uris)
        }
    }

    fun sendChat(
        peerDeviceId: String,
        text: String,
    ) {
        val trimmed = text.trim()
        if (trimmed.isEmpty()) {
            return
        }
        scope.launch {
            runActionSafely {
                node.sendChatText(peerDeviceId, trimmed)
            }
        }
    }

    fun sendUris(
        peerDeviceId: String,
        uris: List<Uri>,
    ) {
        if (uris.isEmpty()) {
            return
        }
        scope.launch {
            runActionSafely {
                val sources = ShareIntentParser.buildSendSources(appContext, uris)
                node.sendFiles(peerDeviceId, sources)
            }
        }
    }

    fun sendTreeUri(
        peerDeviceId: String,
        treeUri: Uri,
    ) {
        scope.launch {
            runActionSafely {
                val sources = ShareIntentParser.buildSendTreeSources(appContext, treeUri)
                if (sources.isNotEmpty()) {
                    node.sendFiles(peerDeviceId, sources)
                }
            }
        }
    }

    fun acceptTransfer(transferId: String) {
        scope.launch { runActionSafely { node.acceptTransfer(transferId) } }
    }

    fun rejectTransfer(transferId: String) {
        scope.launch { runActionSafely { node.rejectTransfer(transferId) } }
    }

    fun cancelTransfer(transferId: String) {
        scope.launch { runActionSafely { node.cancelTransfer(transferId) } }
    }

    fun connectPeer(
        deviceId: String,
        addresses: List<String>,
        port: Int,
    ) {
        scope.launch {
            runActionSafely {
                node.connectPeer(deviceId, addresses, port)
            }
        }
    }

    fun pairWith(
        addresses: List<String>,
        port: Int,
        copy: UiCopy,
    ) {
        scope.launch {
            runActionSafely {
                val outcome = node.pairWith(addresses, port)
                _noticeMessage.value =
                    if (outcome == PairingOutcome.PAIRED) copy.pairingSuccessMsg else copy.pairingFailedMsg
            }
        }
    }

    fun confirmPairing() {
        node.confirmPairing()
    }

    fun rejectPairing() {
        node.rejectPairing()
    }

    fun unpair(deviceId: String) {
        scope.launch {
            runActionSafely {
                node.unpair(deviceId)
                if (_selectedPeerId.value == deviceId) {
                    _selectedPeerId.value = null
                }
            }
        }
    }

    fun updateSettings(
        copy: UiCopy? = null,
        transform: (AppSettings) -> AppSettings,
    ) {
        runCatching {
            node.updateSettings(transform)
            if (copy != null) {
                _noticeMessage.value = copy.settingsSavedMsg
            }
        }.onFailure { err ->
            _noticeMessage.value = err.message ?: err.javaClass.simpleName
        }
    }

    fun setReceiveTreeUri(
        uri: Uri?,
        copy: UiCopy,
    ) {
        if (uri != null) {
            val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            runCatching { appContext.contentResolver.takePersistableUriPermission(uri, flags) }
        }
        updateSettings(copy) { cur -> cur.copy(receiveTreeUri = uri?.toString()) }
    }

    fun startRadar() {
        node.startDiscovery()
    }

    fun stopRadar() {
        node.stopDiscovery()
    }

    private fun ensureStarted() {
        if (started) {
            return
        }
        started = true
        TeleportService.cancelHandler = { transferId -> cancelTransfer(transferId) }
        scope.launch {
            val defaultName = buildDeviceDefaultName()
            if (node.settings.value.deviceName == AppSettings.DEFAULT_DEVICE_NAME) {
                runCatching { node.updateSettings { it.copy(deviceName = defaultName) } }
            }
            runCatching { node.start() }
                .onFailure { err -> _noticeMessage.value = err.message ?: err.javaClass.simpleName }
        }
        scope.launch {
            node.transfers.collect { list ->
                syncForegroundService(list)
            }
        }
    }

    private fun syncForegroundService(list: List<TransferSnapshot>) {
        val active = list.firstOrNull { hasActiveTransfer(listOf(it)) }
        if (active != null) {
            val pct =
                if (active.totalBytes > 0L) {
                    ((active.completedBytes * PERCENT_SCALE) / active.totalBytes).toInt().coerceIn(0, PERCENT_SCALE)
                } else {
                    -1
                }
            val key =
                NotificationKey(
                    transferId = active.transferId,
                    status = active.status,
                    fileName = active.currentFileName,
                    progressPercent = pct,
                )
            val shouldEmit =
                synchronized(notifyThrottle) {
                    notifyThrottle.shouldEmit(key, SystemClock.elapsedRealtime())
                }
            if (!shouldEmit) {
                return
            }
            runCatching {
                TeleportService.startOrUpdate(
                    context = appContext,
                    title = "${active.peerName} - ${active.currentFileName}",
                    detail = active.statusMessage.ifBlank { active.status.name },
                    progressPercent = pct,
                    transferId = active.transferId,
                    language = node.settings.value.language,
                )
                serviceRunning = true
            }
        } else if (serviceRunning) {
            synchronized(notifyThrottle) { notifyThrottle.reset() }
            serviceRunning = false
            runCatching { TeleportService.stop(appContext) }
        }
    }

    private fun resolveExporter(): ReceiveExporter {
        val rawTree = node.settings.value.receiveTreeUri
        if (!rawTree.isNullOrBlank()) {
            val parsed = runCatching { Uri.parse(rawTree) }.getOrNull()
            if (parsed != null) {
                return AndroidSafTreeExporter(appContext, parsed)
            }
        }
        return AndroidMediaStoreExporter(appContext)
    }

    private suspend fun runActionSafely(block: suspend () -> Unit) {
        try {
            block()
        } catch (err: Exception) {
            _noticeMessage.value = err.message ?: err.javaClass.simpleName
        }
    }

    private fun buildDeviceDefaultName(): String {
        val model = Build.MODEL?.trim().orEmpty()
        return if (model.isNotEmpty()) model else AppSettings.DEFAULT_DEVICE_NAME
    }

    companion object {
        private const val CONFIG_SUBDIR = "zcl_teleport_cfg"
        private const val STAGING_SUBDIR = "zcl_teleport_stg"
        private const val APP_VERSION = "2.0.0"
        private const val OS_NAME = "android"
        private const val PERCENT_SCALE = 100

        @Volatile
        private var instance: TeleportAppHost? = null

        fun getInstance(context: Context): TeleportAppHost =
            instance ?: synchronized(this) {
                instance ?: TeleportAppHost(context.applicationContext).also { instance = it }
            }
    }
}
