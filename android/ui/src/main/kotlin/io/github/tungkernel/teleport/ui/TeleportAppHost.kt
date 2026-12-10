package io.github.tungkernel.teleport.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import io.github.tungkernel.teleport.app.AndroidMediaStoreExporter
import io.github.tungkernel.teleport.app.AndroidSafTreeExporter
import io.github.tungkernel.teleport.app.AndroidTransferWakeGuard
import io.github.tungkernel.teleport.app.AndroidUriFileSource
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.AppSettingsStore
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.PairingPrompt
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.ReceiveExporter
import io.github.tungkernel.teleport.app.SendFileSource
import io.github.tungkernel.teleport.app.SendSourceDescriptor
import io.github.tungkernel.teleport.app.TeleportNode
import io.github.tungkernel.teleport.app.TeleportNodeConfig
import io.github.tungkernel.teleport.app.TeleportService
import io.github.tungkernel.teleport.app.TransferNoteKey
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.app.defaultSendSourceResolver
import io.github.tungkernel.teleport.app.formatTransferNote
import io.github.tungkernel.teleport.app.guessMimeType
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.PairingOutcome
import io.github.tungkernel.teleport.net.AndroidNsdDiscovery
import io.github.tungkernel.teleport.net.AndroidWifiSocketBinder
import io.github.tungkernel.teleport.net.listLocalLanIpv4Addresses
import io.github.tungkernel.teleport.trust.AndroidKeyStoreWrapper
import io.github.tungkernel.teleport.trust.IdentityError
import io.github.tungkernel.teleport.trust.TrustStoreError
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.io.File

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
    private val appContext: Context,
) {
    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private val configDir = File(appContext.filesDir, CONFIG_SUBDIR).apply { mkdirs() }
    private val stagingDir = File(appContext.filesDir, STAGING_SUBDIR).apply { mkdirs() }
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

    private val _startupError = MutableStateFlow<StartupFailure?>(null)
    val startupError: StateFlow<StartupFailure?> = _startupError.asStateFlow()

    private val _pendingShare = MutableStateFlow<PendingShare?>(null)
    val pendingShare: StateFlow<PendingShare?> = _pendingShare.asStateFlow()

    private val _selectedPeerId = MutableStateFlow<String?>(null)
    val selectedPeerId: StateFlow<String?> = _selectedPeerId.asStateFlow()

    private val _noticeMessage = MutableStateFlow<String?>(null)
    val noticeMessage: StateFlow<String?> = _noticeMessage.asStateFlow()

    @Volatile
    private var activeNode: TeleportNode? = null

    val nodeOrNull: TeleportNode?
        get() = activeNode

    val node: TeleportNode
        get() = activeNode ?: error("Nút mạng chưa sẵn sàng")

    private enum class ServiceMode {
        STOPPED,
        LISTENING,
        TRANSFERRING,
    }

    @Volatile
    private var started = false

    @Volatile
    private var serviceMode = ServiceMode.STOPPED

    @Volatile
    private var serviceLanguage = _settings.value.language
    private val notifyThrottle = NotificationUpdateThrottle()

    init {
        initNode()
        ensureStarted()
    }

    fun shortFingerprint(): String = activeNode?.identity?.shortFingerprint.orEmpty()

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
        val port = activeNode?.listeningPort ?: return emptyList()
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
                    currentNode.sendFiles(peerDeviceId, sources)
                }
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
                currentNode.sendFiles(peerDeviceId, sources)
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
                    currentNode.sendFiles(peerDeviceId, sources)
                }
            }
        }
    }

    fun acceptTransfer(transferId: String) {
        val currentNode = activeNode ?: return
        scope.launch { runActionSafely { currentNode.acceptTransfer(transferId) } }
    }

    fun rejectTransfer(transferId: String) {
        val currentNode = activeNode ?: return
        scope.launch { runActionSafely { currentNode.rejectTransfer(transferId) } }
    }

    fun cancelTransfer(transferId: String) {
        val currentNode = activeNode ?: return
        scope.launch { runActionSafely { currentNode.cancelTransfer(transferId) } }
    }

    fun connectPeer(
        deviceId: String,
        addresses: List<String>,
        port: Int,
    ) {
        val currentNode = activeNode ?: return
        scope.launch {
            runActionSafely {
                currentNode.connectPeer(deviceId, addresses, port)
            }
        }
    }

    fun reconnectPeer(
        peer: PeerStatus,
        copy: UiCopy,
    ) {
        val currentNode = activeNode ?: return
        val addr = peer.address
        val port = peer.port
        if (addr == null || port == null) {
            _noticeMessage.value = copy.peerOfflineError
            return
        }
        _noticeMessage.value = copy.connectingToPeerMsg
        scope.launch {
            val ok = runCatching { currentNode.connectPeer(peer.deviceId, listOf(addr), port) }.isSuccess
            if (!ok) {
                _noticeMessage.value = copy.peerOfflineError
            }
        }
    }

    fun openExportedFile(
        exported: ExportedFile,
        copy: UiCopy,
    ) {
        if (!launchOpenExportedFile(appContext, exported)) {
            _noticeMessage.value = copy.cannotOpenFileError
        }
    }

    fun pairWith(
        addresses: List<String>,
        port: Int,
        copy: UiCopy,
    ) {
        val currentNode = activeNode ?: return
        scope.launch {
            runActionSafely {
                val outcome = currentNode.pairWith(addresses, port)
                _noticeMessage.value =
                    if (outcome == PairingOutcome.PAIRED) copy.pairingSuccessMsg else copy.pairingFailedMsg
            }
        }
    }

    fun confirmPairing() {
        activeNode?.confirmPairing()
    }

    fun rejectPairing() {
        activeNode?.rejectPairing()
    }

    fun unpair(deviceId: String) {
        val currentNode = activeNode ?: return
        scope.launch {
            runActionSafely {
                currentNode.unpair(deviceId)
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
        val currentNode = activeNode ?: return
        runCatching {
            currentNode.updateSettings(transform)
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
            val granted =
                runCatching {
                    appContext.contentResolver.takePersistableUriPermission(uri, flags)
                }.isSuccess
            if (!granted) {
                _noticeMessage.value = copy.folderPermissionError
                return
            }
        }
        updateSettings(copy) { cur -> cur.copy(receiveTreeUri = uri?.toString()) }
    }

    fun startRadar() {
        activeNode?.startDiscovery()
    }

    fun stopRadar() {
        activeNode?.stopDiscovery()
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
                        exporterProvider = ::resolveExporter,
                        socketBinder = AndroidWifiSocketBinder(appContext),
                        wakeGuard = AndroidTransferWakeGuard(appContext),
                        discoveryFactory = { AndroidNsdDiscovery(appContext) },
                        appVersion = BuildConfig.VERSION_NAME,
                        osName = OS_NAME,
                        sendSourceResolver = ::resolveSendSource,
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
        _startupError.value = null
        attachNodeCollectors(created)
    }

    private fun attachNodeCollectors(targetNode: TeleportNode) {
        collectorJobs +=
            scope.launch {
                targetNode.settings.collect { next ->
                    _settings.value = next
                    syncForegroundService(_transfers.value)
                }
            }
        collectorJobs += scope.launch { targetNode.peers.collect { _peers.value = it } }
        collectorJobs += scope.launch { targetNode.discoveredPeers.collect { _discoveredPeers.value = it } }
        collectorJobs += scope.launch { targetNode.chatMessages.collect { _chatMessages.value = it } }
        collectorJobs += scope.launch { targetNode.pairingPrompt.collect { _pairingPrompt.value = it } }
        collectorJobs +=
            scope.launch {
                targetNode.transfers.collect { list ->
                    _transfers.value = list
                    syncForegroundService(list)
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
        TeleportService.timeoutHandler = { handleForegroundServiceTimeout() }
        scope.launch {
            val defaultName = buildDeviceDefaultName()
            if (currentNode.settings.value.deviceName == AppSettings.DEFAULT_DEVICE_NAME) {
                runCatching { currentNode.updateSettings { it.copy(deviceName = defaultName) } }
            }
            runCatching { currentNode.start() }
                .onFailure { err -> _noticeMessage.value = err.message ?: err.javaClass.simpleName }
        }
    }

    internal fun handleForegroundServiceTimeout() {
        synchronized(notifyThrottle) { notifyThrottle.reset() }
        serviceMode = ServiceMode.STOPPED
        val sync = computeBackgroundTimeoutSync(_settings.value) ?: return
        _settings.value = sync.updatedSettings
        _noticeMessage.value = sync.noticeMessage
        scope.launch {
            runCatching {
                activeNode?.updateSettings { it.copy(backgroundListen = false) }
            }
        }
    }

    private fun syncForegroundService(list: List<TransferSnapshot>) {
        val active = list.firstOrNull { hasActiveTransfer(listOf(it)) }
        val lang = _settings.value.language
        when {
            active != null -> emitTransferNotification(active, lang)
            _settings.value.backgroundListen -> ensureListeningNotification(lang)
            serviceMode != ServiceMode.STOPPED -> stopForegroundNotification()
        }
    }

    private fun emitTransferNotification(
        active: TransferSnapshot,
        lang: String,
    ) {
        if (serviceMode == ServiceMode.LISTENING) {
            synchronized(notifyThrottle) { notifyThrottle.reset() }
        }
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
        val shouldEmit = synchronized(notifyThrottle) { notifyThrottle.shouldEmit(key, SystemClock.elapsedRealtime()) }
        if (!shouldEmit) {
            return
        }
        val detail =
            if (active.statusNoteKey != TransferNoteKey.NONE) {
                formatTransferNote(active.statusNoteKey, lang)
            } else {
                active.statusMessage.ifBlank { active.status.name }
            }
        runCatching {
            TeleportService.startOrUpdate(
                context = appContext,
                title = "${active.peerName} - ${active.currentFileName}",
                detail = detail,
                progressPercent = pct,
                transferId = active.transferId,
                language = lang,
            )
            serviceMode = ServiceMode.TRANSFERRING
            serviceLanguage = lang
        }
    }

    private fun ensureListeningNotification(lang: String) {
        if (serviceMode == ServiceMode.LISTENING && serviceLanguage == lang) {
            return
        }
        synchronized(notifyThrottle) { notifyThrottle.reset() }
        runCatching {
            TeleportService.startListening(appContext, lang)
            serviceMode = ServiceMode.LISTENING
            serviceLanguage = lang
        }
    }

    private fun stopForegroundNotification() {
        synchronized(notifyThrottle) { notifyThrottle.reset() }
        serviceMode = ServiceMode.STOPPED
        runCatching { TeleportService.stop(appContext) }
    }

    private fun resolveSendSource(
        descriptor: SendSourceDescriptor,
        entry: FileEntry,
    ): SendFileSource? {
        if (descriptor.kind == SendSourceDescriptor.KIND_FILE) {
            return defaultSendSourceResolver(descriptor, entry)
        }
        if (descriptor.kind != SendSourceDescriptor.KIND_URI) {
            return null
        }
        val uri = runCatching { Uri.parse(descriptor.location) }.getOrNull() ?: return null
        if (entry.isDir) {
            return AndroidUriFileSource(
                context = appContext,
                uri = uri,
                rawName = entry.name,
                rawRelPath = entry.relPath,
                size = 0L,
                mtimeSec = entry.mtime,
                isDir = true,
            )
        }
        val openedOk =
            runCatching {
                appContext.contentResolver.openFileDescriptor(uri, "r")?.use { pfd ->
                    pfd.statSize < 0L || pfd.statSize == entry.size
                } ?: false
            }.getOrDefault(false)
        if (!openedOk) {
            return null
        }
        return AndroidUriFileSource(
            context = appContext,
            uri = uri,
            rawName = entry.name,
            rawRelPath = entry.relPath,
            size = entry.size,
            mtimeSec = entry.mtime,
            isDir = false,
        )
    }

    private fun resolveExporter(): ReceiveExporter {
        val rawTree = _settings.value.receiveTreeUri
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
        } catch (err: ShareParseException) {
            val copy = copyForLanguage(_settings.value.language)
            _noticeMessage.value =
                when (err.kind) {
                    ShareErrorKind.PERMISSION_DENIED -> copy.sharePermissionError
                    ShareErrorKind.UNKNOWN_FILE_SIZE -> String.format(copy.shareUnknownSizeError, err.detail)
                    ShareErrorKind.TOO_MANY_FILES ->
                        String.format(copy.shareTooManyFilesError, MessageRules.MAX_OFFER_FILES)
                }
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
        private const val OS_NAME = "android"
        private const val PERCENT_SCALE = 100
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

private const val CONTENT_URI_PREFIX = "content://"
private const val WILDCARD_MIME = "*/*"
