package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.ChatText
import io.github.tungkernel.teleport.core.ConnectionKind
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.DeviceCert
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.core.Hello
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
    val socketBinder: SocketBinder = NoOpSocketBinder,
    val wakeGuard: TransferWakeGuard = NoOpWakeGuard,
    val discoveryFactory: (() -> DiscoveryService)? = null,
    val appVersion: String = DEFAULT_APP_VERSION,
    val osName: String = "android",
    val sendSourceResolver: (SendSourceDescriptor, io.github.tungkernel.teleport.core.FileEntry) -> SendFileSource? =
        ::defaultSendSourceResolver,
) {
    companion object {
        const val DEFAULT_APP_VERSION: String = "0.0.0-dev"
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
)

/** Tin nhắn văn bản cục bộ hoặc từ thiết bị tin cậy (`chat_text`). */
data class ChatEntry(
    val msgId: String,
    val peerDeviceId: String,
    val outgoing: Boolean,
    val text: String,
    val timestampMs: Long,
)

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
    private val discoveryLock = Any()

    private val _settings = MutableStateFlow(AppSettingsStore.load(config.configDir))
    val settings: StateFlow<AppSettings> = _settings.asStateFlow()

    private val _peers = MutableStateFlow<List<PeerStatus>>(emptyList())
    val peers: StateFlow<List<PeerStatus>> = _peers.asStateFlow()

    private val _discoveredPeers = MutableStateFlow<List<DiscoveredDevice>>(emptyList())
    val discoveredPeers: StateFlow<List<DiscoveredDevice>> = _discoveredPeers.asStateFlow()

    private val _chatMessages = MutableStateFlow<List<ChatEntry>>(emptyList())
    val chatMessages: StateFlow<List<ChatEntry>> = _chatMessages.asStateFlow()

    private val pairingCoordinator =
        NodePairingCoordinator(
            identity = identity,
            keyWrapper = config.keyWrapper,
            socketBinder = config.socketBinder,
            initialAccepting = !_settings.value.stealth,
            currentHello = ::currentHello,
            lookupExistingFingerprint = { id -> synchronized(stateLock) { trustStore.get(id)?.fingerprint } },
            savePeer = ::savePairedPeer,
        )

    val pairingPrompt: StateFlow<PairingPrompt?>
        get() = pairingCoordinator.prompt

    private val _waitingForPairing = MutableStateFlow(false)
    val waitingForPairing: StateFlow<Boolean> = _waitingForPairing.asStateFlow()

    private val activeControlLinks = ConcurrentHashMap<String, ControlLinkState>()
    private val peerLastErrors = ConcurrentHashMap<String, String>()
    private val transferHistory = ArrayList<TransferSnapshot>()
    private val reconnectManager =
        PeerReconnectManager(
            scope = scope,
            isActiveNode = { listener != null },
            isPeerOnline = { id -> activeControlLinks[id] != null },
            hasReconnectingTransfer = { id -> hasReconnectingTransferForPeer(transferEngine.transfers.value, id) },
            lookupTrustedLastAddress = { id -> synchronized(stateLock) { trustStore.get(id)?.lastAddress } },
            lookupDiscovered = { id -> _discoveredPeers.value.firstOrNull { it.deviceId == id } },
            dialPeer = { id, addrs, port -> connectPeer(id, addrs, port) },
        )

    @Volatile
    private var discoveryService: DiscoveryService? = null

    @Volatile
    private var listener: TeleportListener? = null

    @Volatile
    private var boundPort: Int = TeleportListener.DEFAULT_PORT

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

    val transferEngine: TransferEngine =
        TransferEngine(
            TransferEngineConfig(
                identity = identity,
                keyWrapper = config.keyWrapper,
                localHelloProvider = ::currentHello,
                stagingRoot = config.stagingDir,
                exporterProvider = config.exporterProvider,
                diskExecutor = diskExecutor,
                controlLink = transferControlLink,
                settingsProvider = { _settings.value },
                socketBinder = config.socketBinder,
                wakeGuard = config.wakeGuard,
                onTerminalTransfer = ::onTransferTerminated,
                sendSourceResolver = config.sendSourceResolver,
            ),
        )

    val transfers: StateFlow<List<TransferSnapshot>>
        get() = transferEngine.transfers

    init {
        val loaded = HistoryStore.load(config.configDir)
        _chatMessages.value = loaded.chats.takeLast(HistoryStore.MAX_CHAT_ENTRIES)
        transferHistory.addAll(loaded.transfers.takeLast(HistoryStore.MAX_TRANSFER_ENTRIES))
        transferEngine.loadHistorySnapshots(transferHistory)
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
            if (tx.status == TransferStatus.RECONNECTING) {
                reconnectManager.scheduleIfNeeded(tx.peerDeviceId)
            }
        }
        return actualPort
    }

    /** Dừng cổng lắng nghe, tắt mDNS và giải phóng toàn bộ kết nối + tài nguyên truyền tệp. */
    suspend fun stop() {
        reconnectManager.cancelAll()
        val svc = synchronized(discoveryLock) { discoveryService?.also { discoveryService = null } }
        svc?.stop()
        _discoveredPeers.value = emptyList()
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
    fun startDiscovery() {
        val svc = getOrCreateDiscovery() ?: return
        svc.startScanning(selfDeviceId = identity.deviceId) { found ->
            _discoveredPeers.value = found
            for (d in found) {
                if (trustStore.get(d.deviceId) != null) {
                    rememberPeerOs(d.deviceId, d.os)
                    reconnectManager.scheduleIfNeeded(d.deviceId, forceImmediate = true)
                }
            }
        }
    }

    /** Tắt quét mDNS và giải phóng `MulticastLock` (giữ nguyên quảng bá nền nếu không ẩn). */
    fun stopDiscovery() {
        discoveryService?.stopScanning()
        _discoveredPeers.value = emptyList()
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

    private fun getOrCreateDiscovery(): DiscoveryService? {
        val factory = config.discoveryFactory ?: return null
        synchronized(discoveryLock) {
            return discoveryService ?: factory().also { discoveryService = it }
        }
    }

    private fun syncAdvertising() {
        if (listener == null) {
            return
        }
        val current = _settings.value
        val visible = !current.stealth || _waitingForPairing.value
        if (!visible) {
            discoveryService?.stopAdvertising()
        } else {
            getOrCreateDiscovery()?.startAdvertising(
                deviceId = identity.deviceId,
                deviceName = current.deviceName,
                port = boundPort,
                stealth = false,
            )
        }
    }

    /** Mở chủ động kết nối điều khiển mTLS tới thiết bị đã ghép đôi [deviceId]. */
    suspend fun connectPeer(
        deviceId: String,
        addresses: List<String>,
        port: Int = TeleportClient.DEFAULT_PORT,
    ) {
        val device =
            synchronized(stateLock) {
                trustStore.get(deviceId)
            } ?: error("Thiết bị chưa ghép đôi: $deviceId")
        val peerCert = DeviceIdentity.peerCertFromPem(device.certPem)
        val conn =
            try {
                TeleportClient.openControl(
                    addresses = addresses,
                    port = port,
                    identity = identity,
                    keyWrapper = config.keyWrapper,
                    hello = currentHello(),
                    expectedServerCert = peerCert,
                    socketBinder = config.socketBinder,
                )
            } catch (e: Exception) {
                peerLastErrors[deviceId] = e.message ?: e.javaClass.simpleName
                refreshPeersSnapshot()
                throw e
            }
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
                if (controlHandle > 0L) {
                    listener?.noteControlClosed(controlHandle)
                }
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

    /** Hủy ghép đôi [deviceId]: xóa khỏi `trusted.json`, dựng lại `SSLContext` và cắt kết nối ngay. */
    suspend fun unpair(deviceId: String) {
        reconnectManager.cancel(deviceId)
        peerLastErrors.remove(deviceId)
        val removedLink: ControlLinkState?
        synchronized(stateLock) {
            if (trustStore.get(deviceId) != null) {
                trustStore.remove(deviceId)
            }
            removedLink = activeControlLinks.remove(deviceId)
            listener?.revokeDevice(deviceId)
            _chatMessages.value = _chatMessages.value.filter { it.peerDeviceId != deviceId }
            transferHistory.removeAll { it.peerDeviceId == deviceId }
            refreshPeersSnapshot()
        }
        removedLink?.connection?.abort()
        transferEngine.removeHistoryForPeer(deviceId)
        transferEngine.cancelTransfersForPeer(deviceId)
        runCatching {
            updateSettings { cur ->
                cur.copy(
                    autoAcceptPeerIds = cur.autoAcceptPeerIds - deviceId,
                    knownPeerOs = cur.knownPeerOs - deviceId,
                )
            }
        }
        persistHistoryAsync()
    }

    /** Xóa lịch sử trò chuyện và lượt truyền đã kết thúc của một thiết bị mà vẫn giữ ghép đôi. */
    fun clearHistoryForPeer(deviceId: String) {
        synchronized(stateLock) {
            _chatMessages.value = _chatMessages.value.filter { it.peerDeviceId != deviceId }
            transferHistory.removeAll { it.peerDeviceId == deviceId }
        }
        transferEngine.removeHistoryForPeer(deviceId)
        persistHistoryAsync()
    }

    /** Xóa toàn bộ lịch sử trò chuyện và lượt truyền đã kết thúc của mọi thiết bị. */
    fun clearAllHistory() {
        synchronized(stateLock) {
            _chatMessages.value = emptyList()
            transferHistory.clear()
        }
        transferEngine.removeAllHistory()
        persistHistoryAsync()
    }

    /** Danh sách lượt nhận đang dở dang (chờ nối lại) để quản lý trong Cài đặt. */
    fun listPendingReceives(): List<TransferSnapshot> = transferEngine.listPendingReceives()

    /** Tổng dung lượng thư mục tạm trên đĩa (byte). */
    fun stagingBytes(): Long = transferEngine.stagingBytes()

    /** Hủy và xóa sạch dữ liệu tạm của một lượt nhận dở dang. */
    suspend fun discardPendingReceive(transferId: String) = transferEngine.discardPendingReceive(transferId)

    /** Gửi tin nhắn văn bản `chat_text` tới thiết bị tin cậy [deviceId]. */
    suspend fun sendChatText(
        deviceId: String,
        text: String,
    ) {
        val msgId = UUID.randomUUID().toString().replace("-", "")
        val msg = ChatText(msgId = msgId, text = text)
        transferControlLink.sendControl(deviceId, msg)
        appendChatEntry(msgId = msgId, peerDeviceId = deviceId, outgoing = true, text = text)
    }

    /** Khởi tạo gửi danh sách tệp [sources] tới [deviceId]. */
    suspend fun sendFiles(
        deviceId: String,
        sources: List<SendFileSource>,
    ): String {
        val peerName = trustStore.get(deviceId)?.name ?: deviceId
        return transferEngine.sendFiles(deviceId, peerName, sources)
    }

    suspend fun acceptTransfer(transferId: String) = transferEngine.acceptTransfer(transferId)

    suspend fun rejectTransfer(transferId: String) = transferEngine.rejectTransfer(transferId)

    suspend fun cancelTransfer(transferId: String) = transferEngine.cancelTransfer(transferId)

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
        val advertisingChanged = updated.deviceName != previous.deviceName || updated.stealth != previous.stealth
        if (listener != null && advertisingChanged) {
            syncAdvertising()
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
                val opening = conn.opening as? DataOpen ?: return
                transferEngine.handleIncomingDataConnection(conn, opening)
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
        val endpoint =
            ConnectedPeerEndpoint(
                peerDeviceId = deviceId,
                peerName = peerName,
                address = conn.peer.address,
                port = if (conn.isServer) boundPort else conn.peer.port,
                peerCert = peerCert,
                controlIsServer = conn.isServer,
            )
        val link = ControlLinkState(conn, endpoint)
        val accepted =
            synchronized(stateLock) {
                if (!trustStore.isTrusted(peerCert.fingerprint)) {
                    false
                } else {
                    activeControlLinks.put(deviceId, link)?.connection?.abort()
                    refreshPeersSnapshot()
                    true
                }
            }
        if (!accepted) {
            conn.abort()
            return
        }
        transferEngine.onPeerReconnected(deviceId)
        try {
            ControlChannel(conn).run { msg ->
                if (msg is ChatText) {
                    appendChatEntry(msgId = msg.msgId, peerDeviceId = deviceId, outgoing = false, text = msg.text)
                } else {
                    transferEngine.onControlMessage(deviceId, peerName, msg)
                }
            }
        } finally {
            val removed = activeControlLinks.remove(deviceId, link)
            if (removed) {
                refreshPeersSnapshot()
                transferEngine.onPeerDisconnected(deviceId)
                reconnectManager.scheduleIfNeeded(deviceId)
            }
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

    private fun onTransferTerminated(snapshot: TransferSnapshot) {
        synchronized(stateLock) {
            if (trustStore.get(snapshot.peerDeviceId) == null) {
                return
            }
            recordTransferHistorySnapshot(transferHistory, snapshot)
        }
        persistHistoryAsync()
    }

    private fun appendChatEntry(
        msgId: String,
        peerDeviceId: String,
        outgoing: Boolean,
        text: String,
    ) {
        val entry =
            ChatEntry(
                msgId = msgId,
                peerDeviceId = peerDeviceId,
                outgoing = outgoing,
                text = text,
                timestampMs = System.currentTimeMillis(),
            )
        synchronized(stateLock) {
            _chatMessages.value = (_chatMessages.value + entry).takeLast(HistoryStore.MAX_CHAT_ENTRIES)
        }
        persistHistoryAsync()
    }

    private fun persistHistoryAsync() {
        val data =
            synchronized(stateLock) {
                HistoryData(
                    chats = _chatMessages.value.toList(),
                    transfers = transferHistory.toList(),
                )
            }
        diskExecutor.enqueue {
            HistoryStore.save(config.configDir, data)
        }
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
    }
}

private class ControlLinkState(
    val connection: TeleportConnection,
    val endpoint: ConnectedPeerEndpoint,
)
