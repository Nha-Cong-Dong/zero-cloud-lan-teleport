package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.ChatText
import io.github.tungkernel.teleport.core.ClipReady
import io.github.tungkernel.teleport.core.Clipboard
import io.github.tungkernel.teleport.core.ConnectionKind
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.DataStreamOpen
import io.github.tungkernel.teleport.core.DeviceCert
import io.github.tungkernel.teleport.core.DirectEndpoint
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.Links
import io.github.tungkernel.teleport.core.PairingOutcome
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.net.ControlChannel
import io.github.tungkernel.teleport.net.DiscoveryService
import io.github.tungkernel.teleport.net.NoOpSocketBinder
import io.github.tungkernel.teleport.net.SocketBinder
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.net.TeleportConnection
import io.github.tungkernel.teleport.net.TeleportListener
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.PrivateKeyWrapper
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.io.File
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

/** Cấu hình khởi tạo [TeleportNode]. */
data class TeleportNodeConfig(
    val configDir: File,
    val stagingDir: File,
    val keyWrapper: PrivateKeyWrapper,
    val exporterProvider: () -> ReceiveExporter,
    val exporterForPeerProvider: ((String) -> ReceiveExporter)? = null,
    val socketBinder: SocketBinder = NoOpSocketBinder,
    val wakeGuard: TransferWakeGuard = NoOpWakeGuard,
    val discoveryFactory: (() -> DiscoveryService)? = null,
    val appVersion: String = DEFAULT_APP_VERSION,
    val osName: String = "android",
    val sendSourceResolver: (SendSourceDescriptor, io.github.tungkernel.teleport.core.FileEntry) -> SendFileSource? =
        ::defaultSendSourceResolver,
    val deltaBasisOpener: DeltaBasisOpener = LocalFileDeltaBasisOpener,
    val backgroundGraceMs: Long = DEFAULT_BACKGROUND_GRACE_MS,
    val directWifiDriver: DirectWifiDriver? = null,
) {
    companion object {
        const val DEFAULT_APP_VERSION: String = "0.0.0-dev"
        const val DEFAULT_BACKGROUND_GRACE_MS: Long = 2_500L
    }
}

/** Trạng thái thiết bị tin cậy kèm kết nối hiện tại để hiển thị trên danh sách máy. */
data class PeerStatus(
    val deviceId: String,
    val name: String,
    val shortFingerprint: String,
    val online: Boolean,
    val address: String?,
    val port: Int?,
    val os: String? = null,
    val lastConnectError: String? = null,
)

/** Lời nhắc đối chiếu mã 6 số khi đang ghép đôi (đủ dữ liệu cho bố cục chống giả mã ở mvp mục 7.2). */
data class PairingPrompt(
    val code: String,
    val formattedCode: String,
    val peerDeviceId: String,
    val peerName: String,
    val peerOs: String,
    /** Máy này là bên nhận yêu cầu (responder). */
    val isResponder: Boolean = false,
    /** Địa chỉ IP của máy kia trên kết nối đang ghép đôi. */
    val peerAddress: String = "",
    /** Số mã đã hiện trong cửa sổ gần đây (chỉ đếm ở vai responder), dùng cho cảnh báo nhiều mã. */
    val recentCodes: Int = 0,
    /** Mốc hết hạn xác nhận theo đồng hồ tường (ms) = lúc hiện mã + `CONFIRM_TIMEOUT`; 0 là không rõ. */
    val expiresAtMs: Long = 0L,
    /** Tên đã lưu trước đó trong danh sách tin cậy khi ghép đôi lại (null nếu ghép đôi lần đầu). */
    val knownName: String? = null,
)

/** Tin nhắn văn bản cục bộ hoặc từ thiết bị tin cậy (`chat_text`). */
data class ChatEntry(
    val msgId: String,
    val peerDeviceId: String,
    val outgoing: Boolean,
    val text: String,
    val timestampMs: Long,
    val status: String = STATUS_SENT,
) {
    companion object {
        const val STATUS_SENT: String = "sent"
        const val STATUS_QUEUED: String = "queued"
    }
}

/** Nút điều phối trung tâm của `:app`: danh tính, cổng mTLS, khám phá, ghép đôi, chat và truyền tệp. */
class TeleportNode(
    private val config: TeleportNodeConfig,
) {
    val identity: Identity = DeviceIdentity.loadOrCreateIdentity(config.configDir, config.keyWrapper)

    @Volatile
    private var trustStore: TrustStore = TrustStore.load(config.configDir)
    private val diskExecutor = DiskExecutor()
    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private val stateLock = Any()

    private val _settings = MutableStateFlow(AppSettingsStore.load(config.configDir))
    val settings: StateFlow<AppSettings> = _settings.asStateFlow()

    private val _peers = MutableStateFlow<List<PeerStatus>>(emptyList())
    val peers: StateFlow<List<PeerStatus>> = _peers.asStateFlow()

    internal val directModeController: DirectModeController? =
        config.directWifiDriver?.let { driver ->
            DirectModeController(
                driver = driver,
                scope = scope,
                onPeerTarget = { endpoint -> handleDirectPeerTarget(endpoint) },
            )
        }
    private val fallbackDirectState = MutableStateFlow(DirectModeState())
    val directModeState: StateFlow<DirectModeState>
        get() = directModeController?.state ?: fallbackDirectState.asStateFlow()

    internal val currentBoundPort: Int
        get() = boundPort

    private val discoveryController =
        NodeDiscoveryController(
            selfDeviceId = identity.deviceId,
            discoveryFactory = config.discoveryFactory,
            onDevicesFound = ::onDevicesDiscovered,
        )

    val discoveredPeers: StateFlow<List<DiscoveredDevice>>
        get() = discoveryController.discoveredPeers

    private val historyManager = NodeHistoryManager(config.configDir, diskExecutor)

    val chatMessages: StateFlow<List<ChatEntry>>
        get() = historyManager.chatMessages

    private val pairingCoordinator =
        NodePairingCoordinator(
            identity = identity,
            keyWrapper = config.keyWrapper,
            socketBinder = config.socketBinder,
            initialAccepting = !_settings.value.stealth,
            currentHello = ::currentHello,
            lookupExistingFingerprint = { id -> synchronized(stateLock) { trustStore.get(id)?.fingerprint } },
            lookupExistingName = { id -> synchronized(stateLock) { trustStore.get(id)?.name } },
            savePeer = ::savePairedPeer,
        )

    val pairingPrompt: StateFlow<PairingPrompt?>
        get() = pairingCoordinator.prompt

    val pairingInProgress: StateFlow<Boolean>
        get() = pairingCoordinator.inProgress

    private val _waitingForPairing = MutableStateFlow(false)
    val waitingForPairing: StateFlow<Boolean> = _waitingForPairing.asStateFlow()

    private val activeControlLinks = ConcurrentHashMap<String, ControlLinkState>()
    private val peerLastErrors = ConcurrentHashMap<String, String>()
    private val tombstoneStore = TombstoneStore(config.configDir)
    private val deltaIndexStore = DeltaIndexStore(config.configDir, config.deltaBasisOpener)

    private val reconnectManager =
        PeerReconnectManager(
            scope = scope,
            isActiveNode = { listener != null },
            isPeerOnline = { id -> activeControlLinks[id] != null },
            shouldReconnectPeer = { id -> shouldReconnectPeer(id) },
            lookupTrustedLastAddress = { id -> synchronized(stateLock) { trustStore.get(id)?.lastAddress } },
            lookupDiscovered = { id -> discoveryController.discoveredPeers.value.firstOrNull { it.deviceId == id } },
            dialPeer = { id, addrs, port -> connectPeer(id, addrs, port) },
        )

    @Volatile
    private var listener: TeleportListener? = null

    @Volatile
    private var boundPort: Int = TeleportListener.DEFAULT_PORT

    private val backgroundPresence: BackgroundPresenceController =
        BackgroundPresenceController(
            scope = scope,
            graceMs = config.backgroundGraceMs,
            callbacks =
                BackgroundPresenceCallbacks(
                    isListening = { listener != null },
                    isForeground = { discoveryController.foregroundActive },
                    isBackgroundListenEnabled = { _settings.value.backgroundListen },
                    hasActiveTransfers = ::hasActiveTransfers,
                    onSyncAdvertising = ::syncAdvertising,
                    onSuspendPresence = ::suspendBackgroundPresence,
                    onStopAdvertising = { discoveryController.stopAdvertising() },
                    onLanReconnected = {
                        val trustedIds = synchronized(stateLock) { trustStore.devices().map { it.deviceId } }
                        reconnectManager.scheduleAll(trustedIds)
                    },
                ),
        )

    val listeningPort: Int
        get() = boundPort

    private val transferControlLink =
        object : ControlLinkProvider {
            override suspend fun sendControl(
                peerDeviceId: String,
                message: WireMessage,
            ) {
                val link = activeControlLinks[peerDeviceId] ?: error("Không có kết nối điều khiển tới $peerDeviceId")
                link.connection.writeMessage(message)
            }

            override fun currentPeerEndpoint(peerDeviceId: String): ConnectedPeerEndpoint? =
                activeControlLinks[peerDeviceId]?.endpoint
        }

    val clipboardSync: ClipboardSyncManager =
        ClipboardSyncManager(
            settingsProvider = { _settings.value },
            sendControl = { peerId, msg -> transferControlLink.sendControl(peerId, msg) },
        )

    val clipboardHistory: StateFlow<List<LocalClipboardItem>>
        get() = clipboardSync.history

    val transferEngine: TransferEngine =
        TransferEngine(
            TransferEngineConfig(
                identity = identity,
                keyWrapper = config.keyWrapper,
                localHelloProvider = ::currentHello,
                stagingRoot = config.stagingDir,
                exporterProvider = config.exporterProvider,
                exporterForPeerProvider = config.exporterForPeerProvider,
                diskExecutor = diskExecutor,
                controlLink = transferControlLink,
                settingsProvider = { _settings.value },
                socketBinder = config.socketBinder,
                wakeGuard = config.wakeGuard,
                onTerminalTransfer = ::onTransferTerminated,
                onTransferCompleted = ::onTransferCompleted,
                tombstoneStore = tombstoneStore,
                deltaIndexStore = deltaIndexStore,
                sendSourceResolver = config.sendSourceResolver,
            ),
        )

    val transfers: StateFlow<List<TransferSnapshot>>
        get() = transferEngine.transfers

    init {
        historyManager.loadIntoEngine(transferEngine)
    }

    /** Mở cổng lắng nghe mTLS, khôi phục lượt truyền dở, dọn rác và cập nhật trạng thái thiết bị. */
    suspend fun start(
        host: String = TeleportListener.DEFAULT_HOST,
        port: Int = TeleportListener.DEFAULT_PORT,
    ): Int {
        val trustedIds =
            synchronized(stateLock) {
                trustStore = TrustStore.load(config.configDir)
                trustStore.devices().map { it.deviceId }.toSet()
            }
        transferEngine.startupCleanup(trustedIds)
        val trustedCerts = trustStore.devices().map { DeviceIdentity.peerCertFromPem(it.certPem) }
        val newListener =
            TeleportListener(
                identity = identity,
                keyWrapper = config.keyWrapper,
                hello = currentHello(),
                initialTrusted = trustedCerts,
                isTrusted = { fp -> trustStore.isTrusted(fp) },
                allowAnonymous = { !_settings.value.stealth || _waitingForPairing.value },
            ) { conn ->
                handleIncomingConnection(conn)
            }
        val actualPort = newListener.start(host = host, port = port)
        listener = newListener
        boundPort = actualPort
        syncAdvertising()
        refreshPeersSnapshot()
        for (tx in transferEngine.transfers.value) {
            if (tx.status == TransferStatus.RECONNECTING || tx.status == TransferStatus.QUEUED) {
                reconnectManager.scheduleIfNeeded(tx.peerDeviceId)
            }
        }
        if (discoveryController.foregroundActive) {
            reconnectManager.scheduleAll(trustedIds)
            discoveryController.syncScanning()
        }
        return actualPort
    }

    /** Dừng cổng lắng nghe, tắt mDNS và giải phóng toàn bộ kết nối + tài nguyên truyền tệp. */
    suspend fun stop() {
        runCatching { directModeController?.stop("node_stopped") }
        backgroundPresence.cancelPendingSuspend()
        reconnectManager.cancelAll()
        discoveryController.stop()
        pairingCoordinator.cancelActive()
        for (link in activeControlLinks.values) {
            link.connection.abort()
        }
        activeControlLinks.clear()
        listener?.close()
        listener = null
        config.socketBinder.close()
        transferEngine.shutdown()
        diskExecutor.settle()
        scope.cancel()
        refreshPeersSnapshot()
    }

    /** Bật quét mDNS và `MulticastLock` khi mở màn hình Radar. */
    fun startDiscovery() = discoveryController.startRadar()

    /** Tắt quét mDNS khi rời Radar (vẫn giữ quét nếu ứng dụng đang ở tiền cảnh). */
    fun stopDiscovery() = discoveryController.stopRadar()

    /** Bật/tắt chế độ quét mDNS + tự nối máy tin cậy theo vòng đời tiền cảnh của ứng dụng. */
    fun setForegroundDiscovery(active: Boolean) {
        discoveryController.setForeground(active)
        backgroundPresence.onForegroundChanged(active)
        if (active && listener != null) {
            val trustedIds = synchronized(stateLock) { trustStore.devices().map { it.deviceId } }
            reconnectManager.scheduleAll(trustedIds)
        }
    }

    /** Đánh dấu người dùng đã vuốt tắt ứng dụng khỏi danh sách Ứng dụng gần đây hay vừa mở lại. */
    fun setTaskRemoved(removed: Boolean) = backgroundPresence.onTaskRemovedChanged(removed)

    /** Đồng bộ lại mDNS và tự nối máy tin cậy khi mạng Wi-Fi/Hotspot thay đổi hoặc bị ngắt. */
    fun onLanNetworkChanged(
        available: Boolean,
        endpointsChanged: Boolean = false,
    ) = backgroundPresence.onLanNetworkChanged(available, endpointsChanged)

    /** Trả về `true` nếu đang có ít nhất một lượt truyền chưa kết thúc. */
    fun hasActiveTransfers(): Boolean = hasActiveTransferSnapshots(transferEngine.transfers.value)

    private fun suspendBackgroundPresence() {
        discoveryController.stopAdvertising()
        reconnectManager.cancelAll()
        val idleLinks = ArrayList(activeControlLinks.entries)
        var closedAny = false
        for ((peerId, link) in idleLinks) {
            if (hasActiveTransferForPeer(transferEngine.transfers.value, peerId)) {
                continue
            }
            if (activeControlLinks.remove(peerId, link)) {
                link.connection.abort()
                closedAny = true
            }
        }
        if (closedAny) {
            refreshPeersSnapshot()
        }
    }

    private fun onDevicesDiscovered(found: List<DiscoveredDevice>) {
        for (d in found) {
            if (trustStore.get(d.deviceId) != null) {
                rememberPeerOs(d.deviceId, d.os)
                reconnectManager.scheduleIfNeeded(d.deviceId, forceImmediate = true)
            }
        }
    }

    private fun shouldReconnectPeer(deviceId: String): Boolean {
        if (backgroundPresence.suspended) {
            return false
        }
        val isTrusted = synchronized(stateLock) { trustStore.get(deviceId) != null }
        return isTrusted &&
            (
                discoveryController.foregroundActive ||
                    hasPendingTransferForPeer(transferEngine.transfers.value, deviceId) ||
                    historyManager.hasQueuedOutgoingChat(deviceId)
            )
    }

    /** Bật/tắt chế độ “Chờ ghép đôi” tạm thời cho phép ghép đôi ngay cả khi đang ẩn máy (`stealth`). */
    fun setWaitingForPairing(enabled: Boolean) {
        if (_waitingForPairing.value == enabled) {
            return
        }
        _waitingForPairing.value = enabled
        pairingCoordinator.setAccepting(!_settings.value.stealth || enabled)
        syncAdvertising()
    }

    private fun syncAdvertising() {
        discoveryController.syncAdvertising(
            listening = listener != null,
            settings = _settings.value,
            waitingForPairing = _waitingForPairing.value,
            boundPort = boundPort,
            canAdvertise = backgroundPresence.canAdvertise,
        )
    }

    /** Mở chủ động kết nối điều khiển mTLS tới thiết bị đã ghép đôi [deviceId]. */
    suspend fun connectPeer(
        deviceId: String,
        addresses: List<String>,
        port: Int = TeleportClient.DEFAULT_PORT,
    ) {
        val device = synchronized(stateLock) { trustStore.get(deviceId) } ?: error("Thiết bị chưa ghép đôi: $deviceId")
        val peerCert = DeviceIdentity.peerCertFromPem(device.certPem)
        val conn =
            runCatching {
                TeleportClient.openControl(
                    addresses = addresses,
                    port = port,
                    identity = identity,
                    keyWrapper = config.keyWrapper,
                    hello = currentHello(),
                    expectedServerCert = peerCert,
                    socketBinder = config.socketBinder,
                )
            }.onFailure { e ->
                peerLastErrors[deviceId] = e.message ?: e.javaClass.simpleName
                refreshPeersSnapshot()
            }.getOrThrow()
        val ip = conn.peer.address
        val trustedName =
            synchronized(stateLock) {
                val latest = trustStore.get(deviceId)
                if (latest == null || latest.fingerprint != peerCert.fingerprint) {
                    null
                } else {
                    runCatching { trustStore.setLastAddress(deviceId, ip, port) }
                    syncTrustedPeerRename(trustStore, deviceId, latest.name, conn.peer.hello.name)
                }
            }
        if (trustedName == null) {
            conn.abort()
            error("Thiết bị đã bị hủy ghép đôi: $deviceId")
        }
        rememberPeerOs(deviceId, conn.peer.hello.os)
        peerLastErrors.remove(deviceId)
        reconnectManager.cancel(deviceId)
        val controlHandle = listener?.noteControlOpened(ip, peerCert.fingerprint) ?: 0L
        scope.launch {
            try {
                runControlSession(conn, trustedName, peerCert)
            } finally {
                if (controlHandle > 0L) listener?.noteControlClosed(controlHandle)
            }
        }
    }

    /** Chủ động ghép đôi 6 số với máy đích tại [addresses]:[port]. */
    suspend fun pairWith(
        addresses: List<String>,
        port: Int = TeleportClient.DEFAULT_PORT,
    ): PairingOutcome = pairingCoordinator.pairWith(addresses, port)

    /** Người dùng xác nhận mã 6 số trùng khớp trong hộp thoại ghép đôi. */
    fun confirmPairing() = pairingCoordinator.confirm()

    /** Người dùng từ chối mã ghép đôi. */
    fun rejectPairing() = pairingCoordinator.reject()

    internal fun findTrustedForDirect(endpoint: DirectEndpoint): String? =
        synchronized(stateLock) { findTrustedForDirectEndpoint(trustStore, endpoint) }

    /** Hủy ghép đôi [deviceId]: xóa khỏi `trusted.json`, dựng lại `SSLContext` và cắt kết nối ngay. */
    suspend fun unpair(deviceId: String) {
        reconnectManager.cancel(deviceId)
        peerLastErrors.remove(deviceId)
        val removedLink =
            synchronized(stateLock) {
                if (trustStore.get(deviceId) != null) trustStore.remove(deviceId)
                val removed = activeControlLinks.remove(deviceId)
                listener?.revokeDevice(deviceId)
                refreshPeersSnapshot()
                removed
            }
        historyManager.removeForPeer(deviceId)
        removedLink?.connection?.abort()
        transferEngine.removeHistoryForPeer(deviceId)
        transferEngine.cancelTransfersForPeer(deviceId)
        runCatching { updateSettings { stripPeerFromSettings(it, deviceId) } }
    }

    /** Xóa một tin nhắn văn bản cục bộ khỏi lịch sử trò chuyện. */
    fun deleteChatMessage(msgId: String): Boolean = historyManager.removeChatMessage(msgId)

    /** Xóa một lượt gửi/nhận ảnh hoặc tệp đã kết thúc khỏi lịch sử cục bộ (không xóa tệp gốc). */
    fun deleteTransfer(transferId: String): Boolean {
        val removedDisk = historyManager.removeTransfer(transferId)
        val removedEngine = transferEngine.removeHistoryTransfer(transferId)
        return removedDisk || removedEngine
    }

    /** Xóa một ảnh hoặc tệp cụ thể bên trong lượt truyền nhiều mục khỏi lịch sử cục bộ. */
    fun deleteTransferItem(
        transferId: String,
        itemIndex: Int,
        location: String? = null,
    ): Boolean {
        val (changed, updated) = historyManager.removeTransferItem(transferId, itemIndex, location)
        if (!changed) {
            return transferEngine.removeHistoryTransfer(transferId)
        }
        if (updated == null) {
            transferEngine.removeHistoryTransfer(transferId)
        } else {
            transferEngine.updateHistoryTransfer(updated)
        }
        return true
    }

    /** Xóa lịch sử trò chuyện và lượt truyền đã kết thúc của một thiết bị mà vẫn giữ ghép đôi. */
    fun clearHistoryForPeer(deviceId: String) {
        historyManager.removeForPeer(deviceId)
        transferEngine.removeHistoryForPeer(deviceId)
    }

    /** Xóa toàn bộ lịch sử trò chuyện và lượt truyền đã kết thúc của mọi thiết bị. */
    fun clearAllHistory() {
        historyManager.clearAll()
        transferEngine.removeAllHistory()
    }

    /** Danh sách lượt nhận đang dở dang (chờ nối lại) để quản lý trong Cài đặt. */
    fun listPendingReceives(): List<TransferSnapshot> = transferEngine.listPendingReceives()

    /** Tổng dung lượng thư mục tạm trên đĩa (byte). */
    fun stagingBytes(): Long = transferEngine.stagingBytes()

    /** Hủy và xóa sạch dữ liệu tạm của một lượt nhận dở dang. */
    suspend fun discardPendingReceive(transferId: String) = transferEngine.discardPendingReceive(transferId)

    /** Xóa mọi tệp/thư mục tạm mồ côi trên đĩa không thuộc lượt đang chạy. */
    suspend fun clearOrphanStagingDirs() = transferEngine.clearOrphanStagingDirs()

    /** Gửi tin nhắn văn bản `chat_text` tới thiết bị tin cậy [deviceId]; tự xếp hàng nếu ngoại tuyến. */
    suspend fun sendChatText(
        deviceId: String,
        text: String,
    ) {
        check(trustStore.get(deviceId) != null) { "Thiết bị chưa được ghép đôi: $deviceId" }
        val msgId = UUID.randomUUID().toString().replace("-", "")
        val msg = ChatText(msgId = msgId, text = text)
        val sentNow =
            activeControlLinks[deviceId] != null &&
                runCatching { transferControlLink.sendControl(deviceId, msg) }.isSuccess
        val status = if (sentNow) ChatEntry.STATUS_SENT else ChatEntry.STATUS_QUEUED
        historyManager.appendChat(msgId = msgId, peerDeviceId = deviceId, outgoing = true, text = text, status = status)
        if (!sentNow) reconnectManager.scheduleIfNeeded(deviceId, forceImmediate = true)
    }

    /** Khởi tạo gửi danh sách tệp [sources] tới [deviceId]. */
    suspend fun sendFiles(
        deviceId: String,
        sources: List<SendFileSource>,
    ): String {
        val peer = trustStore.get(deviceId) ?: error("Thiết bị chưa được ghép đôi: $deviceId")
        val transferId = transferEngine.sendFiles(deviceId, peer.name, sources)
        if (activeControlLinks[deviceId] == null) reconnectManager.scheduleIfNeeded(deviceId, forceImmediate = true)
        return transferId
    }

    /** Khởi tạo gửi cùng bộ tệp tới nhiều máy đồng thời (`swarm-v1` khi đủ 2 máy trở lên). */
    suspend fun sendFilesToPeers(
        peerIds: List<String>,
        sourcesProvider: (String) -> List<SendFileSource>,
    ): List<String> {
        val targets =
            peerIds.distinct().map { id ->
                val peer = trustStore.get(id) ?: error("Thiết bị chưa được ghép đôi: $id")
                id to peer.name
            }
        val ids = transferEngine.sendFilesToPeers(targets, sourcesProvider)
        targets.forEach { (id, _) ->
            if (activeControlLinks[id] == null) reconnectManager.scheduleIfNeeded(id, forceImmediate = true)
        }
        return ids
    }

    suspend fun acceptTransfer(transferId: String) = transferEngine.acceptTransfer(transferId)

    suspend fun rejectTransfer(transferId: String) = transferEngine.rejectTransfer(transferId)

    suspend fun cancelTransfer(transferId: String) = transferEngine.cancelTransfer(transferId)

    suspend fun pauseTransfer(transferId: String) = transferEngine.pauseTransfer(transferId)

    suspend fun resumeTransfer(transferId: String) = transferEngine.resumeTransfer(transferId)

    suspend fun pushClipboardText(
        deviceId: String,
        text: String,
    ): Boolean = clipboardSync.pushText(deviceId, trustedNameOrId(deviceId), text)

    suspend fun pushClipboardPng(
        deviceId: String,
        pngBytes: ByteArray,
    ): Boolean = clipboardSync.pushPng(deviceId, trustedNameOrId(deviceId), pngBytes)

    fun clearClipboardHistory() = clipboardSync.clearHistory()

    fun setOnRemoteClipReady(listener: ((ClipReady, String) -> Unit)?) = clipboardSync.setOnRemoteClipReady(listener)

    fun listSavedReceipts(): List<SavedReceiptInfo> = ReceiptStore.listSaved(config.configDir)

    fun verifyReceiptFile(file: File): ReceiptVerification =
        ReceiptStore.verifyFile(file, identity.fingerprint, trustedFingerprints())

    fun verifyReceiptBytes(raw: ByteArray): ReceiptVerification =
        ReceiptStore.verifyBytes(raw, identity.fingerprint, trustedFingerprints())

    private fun trustedNameOrId(deviceId: String): String =
        synchronized(stateLock) { trustStore.get(deviceId)?.name } ?: deviceId

    private fun trustedFingerprints(): Set<String> =
        synchronized(stateLock) { trustStore.devices().map { it.fingerprint }.toSet() }

    /** Cập nhật cấu hình cục bộ theo nguyên tử và cập nhật `hello`, `listener` và mDNS nếu cần. */
    fun updateSettings(transform: (AppSettings) -> AppSettings): AppSettings {
        val previous: AppSettings
        val updated: AppSettings
        synchronized(stateLock) {
            previous = _settings.value
            updated = transform(previous)
            AppSettingsStore.save(config.configDir, updated)
            _settings.value = updated
        }
        if (updated.deviceName != previous.deviceName) {
            listener?.updateHello(currentHello())
        }
        if (updated.stealth != previous.stealth) {
            pairingCoordinator.setAccepting(!updated.stealth || _waitingForPairing.value)
        }
        val backgroundChanged = updated.backgroundListen != previous.backgroundListen
        val advertisingChanged =
            updated.deviceName != previous.deviceName ||
                updated.stealth != previous.stealth ||
                updated.visible != previous.visible
        if (listener != null) {
            if (backgroundChanged) {
                backgroundPresence.evaluate(immediate = true)
            }
            if (advertisingChanged && !backgroundPresence.suspended) {
                syncAdvertising()
            }
        }
        if (updated.knownPeerOs != previous.knownPeerOs) {
            refreshPeersSnapshot()
        }
        return updated
    }

    private suspend fun handleIncomingConnection(conn: TeleportConnection) {
        when (conn.kind) {
            ConnectionKind.PAIRING -> pairingCoordinator.handleIncoming(conn)
            ConnectionKind.CONTROL -> {
                val peerCert = conn.peer.cert ?: return
                val name =
                    synchronized(stateLock) {
                        val existing = trustStore.get(peerCert.deviceId)
                        if (existing != null) {
                            syncTrustedPeerRename(trustStore, peerCert.deviceId, existing.name, conn.peer.hello.name)
                        } else {
                            conn.peer.hello.name
                        }
                    }
                rememberPeerOs(peerCert.deviceId, conn.peer.hello.os)
                peerLastErrors.remove(peerCert.deviceId)
                reconnectManager.cancel(peerCert.deviceId)
                runControlSession(conn, name, peerCert)
            }
            ConnectionKind.DATA -> {
                when (val opening = conn.opening) {
                    is DataOpen -> transferEngine.handleIncomingDataConnection(conn, opening)
                    is DataStreamOpen -> transferEngine.handleIncomingStreamDataConnection(conn, opening)
                    else -> conn.abort()
                }
            }
        }
    }

    private fun rememberPeerOs(
        deviceId: String,
        rawOs: String?,
    ) {
        val clean = rawOs?.trim()?.lowercase()?.takeIf { it.isNotEmpty() } ?: return
        if (_settings.value.knownPeerOs[deviceId] == clean) {
            return
        }
        runCatching {
            updateSettings { cur ->
                if (cur.knownPeerOs[deviceId] == clean) {
                    cur
                } else {
                    cur.copy(knownPeerOs = cur.knownPeerOs + (deviceId to clean))
                }
            }
        }
    }

    private suspend fun runControlSession(
        conn: TeleportConnection,
        peerName: String,
        peerCert: PeerCert,
    ) {
        val deviceId = peerCert.deviceId
        val nowMs = System.currentTimeMillis()
        val link = buildControlLinkState(conn, deviceId, peerName, boundPort, peerCert, nowMs)
        val accepted =
            synchronized(stateLock) {
                acceptControlLinkUnderLock(
                    trustStore = trustStore,
                    activeControlLinks = activeControlLinks,
                    selfDeviceId = identity.deviceId,
                    incoming = link,
                    replaceAfterMs = REPLACE_AFTER_MS,
                )
            }
        if (!accepted) {
            conn.abort()
            return
        }
        refreshPeersSnapshot()
        historyManager.markChatsSent(
            flushQueuedChatsImpl(deviceId, historyManager.queuedOutgoingChats(deviceId), transferControlLink),
        )
        transferEngine.onPeerReconnected(deviceId)
        try {
            ControlChannel(conn).run { msg -> dispatchControlWireMessage(deviceId, peerName, msg) }
        } finally {
            if (activeControlLinks.remove(deviceId, link)) {
                refreshPeersSnapshot()
                clipboardSync.onPeerDisconnected(deviceId)
                transferEngine.onPeerDisconnected(deviceId)
                reconnectManager.scheduleIfNeeded(deviceId)
            }
        }
    }

    private fun dispatchControlWireMessage(
        deviceId: String,
        peerName: String,
        msg: WireMessage,
    ) {
        when (msg) {
            is ChatText -> historyManager.appendChat(msg.msgId, deviceId, outgoing = false, text = msg.text)
            is Clipboard -> clipboardSync.onIncomingMessage(deviceId, peerName, msg)
            else -> transferEngine.onControlMessage(deviceId, peerName, msg)
        }
    }

    private fun savePairedPeer(
        peer: DeviceCert,
        peerName: String,
        peerOs: String = "",
        peerAddress: String = "",
        peerPort: Int = 0,
    ) {
        val verified = persistPairedPeerDevice(trustStore, peer, peerName, peerAddress, peerPort)
        rememberPeerOs(verified.deviceId, peerOs)
        val allTrusted = trustStore.devices().map { DeviceIdentity.peerCertFromPem(it.certPem) }
        listener?.updateTrusted(allTrusted)
        refreshPeersSnapshot()
    }

    private fun onTransferCompleted(
        snapshot: TransferSnapshot,
        verifiedRoots: Map<Int, String>,
    ) = saveReceiptForCompletedTransfer(
        configDir = config.configDir,
        identity = identity,
        keyWrapper = config.keyWrapper,
        diskExecutor = diskExecutor,
        snapshot = snapshot,
        verifiedRoots = verifiedRoots,
    )

    private fun onTransferTerminated(snapshot: TransferSnapshot) {
        val isTrusted = synchronized(stateLock) { trustStore.get(snapshot.peerDeviceId) != null }
        if (isTrusted) {
            historyManager.recordTransfer(snapshot)
        }
        backgroundPresence.evaluate(immediate = true)
    }

    private fun refreshPeersSnapshot() {
        val onlineMap = activeControlLinks.mapValues { it.value.endpoint }
        _peers.value =
            buildPeerStatusSnapshot(
                devices = trustStore.devices(),
                onlineEndpoints = onlineMap,
                knownPeerOs = _settings.value.knownPeerOs,
                peerLastErrors = peerLastErrors,
                shortFpHexLen = SHORT_FP_HEX_LEN,
            )
    }

    private fun currentHello(): Hello =
        buildLocalHello(identity.deviceId, _settings.value.deviceName, config.appVersion, config.osName)

    companion object {
        private const val SHORT_FP_HEX_LEN = 16
        private const val REPLACE_AFTER_MS = (Links.REPLACE_AFTER * 1000.0).toLong()
    }
}

private class ControlLinkState(
    val connection: TeleportConnection,
    val endpoint: ConnectedPeerEndpoint,
    val connectedAtMs: Long,
)

private fun buildControlLinkState(
    conn: TeleportConnection,
    deviceId: String,
    peerName: String,
    boundPort: Int,
    peerCert: PeerCert,
    nowMs: Long,
): ControlLinkState =
    ControlLinkState(
        connection = conn,
        endpoint =
            ConnectedPeerEndpoint(
                peerDeviceId = deviceId,
                peerName = peerName,
                address = conn.peer.address,
                port = if (conn.isServer) boundPort else conn.peer.port,
                peerCert = peerCert,
                controlIsServer = conn.isServer,
                peerCapabilities = conn.peer.hello.capabilities.toSet(),
            ),
        connectedAtMs = nowMs,
    )

private fun acceptControlLinkUnderLock(
    trustStore: TrustStore,
    activeControlLinks: ConcurrentHashMap<String, ControlLinkState>,
    selfDeviceId: String,
    incoming: ControlLinkState,
    replaceAfterMs: Long,
): Boolean {
    val deviceId = incoming.endpoint.peerDeviceId
    val fingerprint = incoming.endpoint.peerCert.fingerprint
    if (!trustStore.isTrusted(fingerprint)) {
        return false
    }
    val existing = activeControlLinks[deviceId]
    val keep =
        existing == null ||
            shouldAcceptIncomingControlLink(
                selfDeviceId = selfDeviceId,
                peerDeviceId = deviceId,
                existingConnectedAtMs = existing.connectedAtMs,
                existingIsServer = existing.connection.isServer,
                incomingIsServer = incoming.connection.isServer,
                nowMs = incoming.connectedAtMs,
                replaceAfterMs = replaceAfterMs,
            )
    if (!keep) {
        return false
    }
    activeControlLinks.put(deviceId, incoming)?.connection?.abort()
    return true
}

private const val DIRECT_PREFIX_LENGTH = 8

/** Bật điểm phát Wi-Fi cục bộ không cần router (Host) và trả về thông số bàn giao. */
suspend fun TeleportNode.startDirectHost(): DirectEndpoint =
    requireNotNull(directModeController) { "Thiết bị chưa cấu hình chế độ kết nối trực tiếp" }
        .startHost(
            port = currentBoundPort.takeIf { it > 0 } ?: TeleportListener.DEFAULT_PORT,
            deviceIdPrefix = identity.deviceId.take(DIRECT_PREFIX_LENGTH),
            certFingerprintPrefix = identity.fingerprint.take(DIRECT_PREFIX_LENGTH),
        )

/** Nối vào điểm phát Wi-Fi cục bộ của máy kia bằng chuỗi URI bàn giao từ mã QR hoặc BLE. */
suspend fun TeleportNode.connectDirectUri(uri: String): DirectEndpoint =
    requireNotNull(directModeController) { "Thiết bị chưa cấu hình chế độ kết nối trực tiếp" }
        .connectViaUri(uri)

/** Dừng chế độ kết nối trực tiếp (tắt điểm phát hoặc ngắt Wi-Fi tạm). */
suspend fun TeleportNode.stopDirectMode(reason: String = "user_stopped") {
    directModeController?.stop(reason)
}

private suspend fun TeleportNode.handleDirectPeerTarget(endpoint: DirectEndpoint) {
    val matchedId = findTrustedForDirect(endpoint)
    if (matchedId != null) {
        runCatching { connectPeer(matchedId, listOf(endpoint.ipv4), endpoint.port) }
    } else {
        runCatching { pairWith(listOf(endpoint.ipv4), endpoint.port) }
    }
}

private fun findTrustedForDirectEndpoint(
    trustStore: TrustStore,
    endpoint: DirectEndpoint,
): String? =
    trustStore.devices().firstOrNull { dev ->
        (
            endpoint.deviceIdPrefix.isNotEmpty() &&
                dev.deviceId.startsWith(endpoint.deviceIdPrefix, ignoreCase = true)
        ) ||
            (
                endpoint.certFingerprintPrefix.isNotEmpty() &&
                    dev.fingerprint.startsWith(endpoint.certFingerprintPrefix, ignoreCase = true)
            )
    }?.deviceId

private fun stripPeerFromSettings(
    cur: AppSettings,
    deviceId: String,
): AppSettings =
    cur.copy(
        autoAcceptPeerIds = cur.autoAcceptPeerIds - deviceId,
        knownPeerOs = cur.knownPeerOs - deviceId,
        clipboardPeerIds = cur.clipboardPeerIds - deviceId,
        pinnedPeerIds = cur.pinnedPeerIds - deviceId,
        peerNicknames = cur.peerNicknames - deviceId,
        peerReceiveTreeUris = cur.peerReceiveTreeUris - deviceId,
    )
