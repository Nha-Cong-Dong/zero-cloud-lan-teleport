package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.AbortReason
import io.github.tungkernel.teleport.core.ChatText
import io.github.tungkernel.teleport.core.ConnectionKind
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.DeviceCert
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.PairAbort
import io.github.tungkernel.teleport.core.PairRequest
import io.github.tungkernel.teleport.core.PairingAction
import io.github.tungkernel.teleport.core.PairingCode
import io.github.tungkernel.teleport.core.PairingDecision
import io.github.tungkernel.teleport.core.PairingEvent
import io.github.tungkernel.teleport.core.PairingGate
import io.github.tungkernel.teleport.core.PairingInitiator
import io.github.tungkernel.teleport.core.PairingOutcome
import io.github.tungkernel.teleport.core.PairingResponder
import io.github.tungkernel.teleport.core.PairingSlot
import io.github.tungkernel.teleport.core.ProtocolConstants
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
import io.github.tungkernel.teleport.trust.TrustedDevice
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.File
import java.security.SecureRandom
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
)

/** Lời nhắc đối chiếu mã 6 số khi đang ghép đôi. */
data class PairingPrompt(
    val code: String,
    val formattedCode: String,
    val peerDeviceId: String,
    val peerName: String,
    val peerOs: String,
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
    private val pairingGateLock = Any()
    private val pairingMutex = Mutex()
    private val random = SecureRandom()

    private val _settings = MutableStateFlow(AppSettingsStore.load(config.configDir))
    val settings: StateFlow<AppSettings> = _settings.asStateFlow()

    private val pairingGate = PairingGate(identity.deviceId, accepting = !_settings.value.stealth)

    private val _peers = MutableStateFlow<List<PeerStatus>>(emptyList())
    val peers: StateFlow<List<PeerStatus>> = _peers.asStateFlow()

    private val _discoveredPeers = MutableStateFlow<List<DiscoveredDevice>>(emptyList())
    val discoveredPeers: StateFlow<List<DiscoveredDevice>> = _discoveredPeers.asStateFlow()

    private val _chatMessages = MutableStateFlow<List<ChatEntry>>(emptyList())
    val chatMessages: StateFlow<List<ChatEntry>> = _chatMessages.asStateFlow()

    private val _pairingPrompt = MutableStateFlow<PairingPrompt?>(null)
    val pairingPrompt: StateFlow<PairingPrompt?> = _pairingPrompt.asStateFlow()

    private val activeControlLinks = ConcurrentHashMap<String, ControlLinkState>()
    private val transferHistory = ArrayList<TransferSnapshot>()

    @Volatile
    private var activePairingDecision: CompletableDeferred<Boolean>? = null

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
                allowAnonymous = { !_settings.value.stealth },
            ) { conn ->
                handleIncomingConnection(conn)
            }
        val actualPort = newListener.start(host = host, port = port)
        listener = newListener
        boundPort = actualPort
        syncAdvertising()
        refreshPeersSnapshot()
        return actualPort
    }

    /** Dừng cổng lắng nghe, tắt mDNS và giải phóng toàn bộ kết nối + tài nguyên truyền tệp. */
    suspend fun stop() {
        val svc = synchronized(discoveryLock) { discoveryService?.also { discoveryService = null } }
        svc?.stop()
        _discoveredPeers.value = emptyList()
        activePairingDecision?.complete(false)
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
        }
    }

    /** Tắt quét mDNS và giải phóng `MulticastLock` (giữ nguyên quảng bá nền nếu không ẩn). */
    fun stopDiscovery() {
        discoveryService?.stopScanning()
        _discoveredPeers.value = emptyList()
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
        if (current.stealth) {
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
            TeleportClient.openControl(
                addresses = addresses,
                port = port,
                identity = identity,
                keyWrapper = config.keyWrapper,
                hello = currentHello(),
                expectedServerCert = peerCert,
                socketBinder = config.socketBinder,
            )
        val ip = conn.peer.address
        val trustedName =
            synchronized(stateLock) {
                val latest = trustStore.get(deviceId)
                if (latest == null || latest.fingerprint != peerCert.fingerprint) {
                    null
                } else {
                    runCatching { trustStore.setLastAddress(deviceId, ip, port) }
                    latest.name
                }
            }
        if (trustedName == null) {
            conn.abort()
            error("Thiết bị đã bị hủy ghép đôi: $deviceId")
        }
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
    ): PairingOutcome =
        pairingMutex.withLock {
            val primaryIp = addresses.firstOrNull()?.takeIf { it.isNotBlank() } ?: "0.0.0.0"
            val slot =
                synchronized(pairingGateLock) {
                    pairingGate.beginOutgoing(primaryIp, addresses.drop(1))
                } ?: return@withLock PairingOutcome.PEER_BUSY
            var outcome = PairingOutcome.CONNECTION_LOST
            var conn: TeleportConnection? = null
            try {
                val opened =
                    TeleportClient.openPairing(
                        addresses = addresses,
                        port = port,
                        hello = currentHello(),
                        socketBinder = config.socketBinder,
                    )
                conn = opened
                val peerCert = opened.peer.cert ?: error("Máy kia không gửi chứng chỉ")
                outcome = runInitiatorPairingSession(opened, peerCert)
                return@withLock outcome
            } finally {
                _pairingPrompt.value = null
                activePairingDecision = null
                conn?.close()
                synchronized(pairingGateLock) {
                    pairingGate.finish(slot, outcome, monotonicSec())
                }
            }
        }

    /** Người dùng xác nhận mã 6 số trùng khớp trong hộp thoại ghép đôi. */
    fun confirmPairing() {
        activePairingDecision?.complete(true)
    }

    /** Người dùng từ chối mã ghép đôi. */
    fun rejectPairing() {
        activePairingDecision?.complete(false)
    }

    /** Hủy ghép đôi [deviceId]: xóa khỏi `trusted.json`, dựng lại `SSLContext` và cắt kết nối ngay. */
    suspend fun unpair(deviceId: String) {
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
        persistHistoryAsync()
    }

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
            synchronized(pairingGateLock) {
                pairingGate.accepting = !updated.stealth
            }
        }
        val advertisingChanged = updated.deviceName != previous.deviceName || updated.stealth != previous.stealth
        if (listener != null && advertisingChanged) {
            syncAdvertising()
        }
        return updated
    }

    private suspend fun handleIncomingConnection(conn: TeleportConnection) {
        when (conn.kind) {
            ConnectionKind.PAIRING -> handleIncomingPairing(conn)
            ConnectionKind.CONTROL -> {
                val peerCert = conn.peer.cert ?: return
                val name = trustStore.get(peerCert.deviceId)?.name ?: conn.peer.hello.name
                runControlSession(conn, name, peerCert)
            }
            ConnectionKind.DATA -> {
                val opening = conn.opening as? DataOpen ?: return
                transferEngine.handleIncomingDataConnection(conn, opening)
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
            }
        }
    }

    private suspend fun handleIncomingPairing(conn: TeleportConnection) {
        val req = conn.opening as? PairRequest ?: return
        val gateAdmission =
            synchronized(pairingGateLock) {
                pairingGate.admit(conn.peer.address, conn.peer.hello.deviceId, monotonicSec())
            }
        val slot = gateAdmission.slot
        if (gateAdmission.decision != PairingDecision.ACCEPT || slot == null) {
            runCatching { conn.writeMessage(PairAbort(AbortReason.BUSY.wire)) }
            return
        }
        if (!pairingMutex.tryLock()) {
            synchronized(pairingGateLock) {
                pairingGate.finish(slot, PairingOutcome.CANCELLED, monotonicSec())
            }
            runCatching { conn.writeMessage(PairAbort(AbortReason.BUSY.wire)) }
            return
        }
        val responder = createPairingResponder(conn)
        var now = monotonicSec()
        val holder = PairingOutcomeHolder()
        try {
            val handleFn: (PairingEvent, Double) -> List<PairingAction> = { ev, t -> responder.handle(ev, t) }
            val initActs = handleFn(PairingEvent.MessageReceived(req), now)
            drivePairingActions(conn, handleFn, initActs, now, holder, responderSlot = slot)
            while (!holder.done) {
                val next = conn.readMessage() ?: break
                now = maxOf(now + MIN_STEP_SEC, monotonicSec())
                val acts = handleFn(PairingEvent.MessageReceived(next), now)
                drivePairingActions(conn, handleFn, acts, now, holder, responderSlot = slot)
            }
        } finally {
            _pairingPrompt.value = null
            activePairingDecision = null
            synchronized(pairingGateLock) {
                pairingGate.finish(slot, holder.outcome, monotonicSec())
            }
            pairingMutex.unlock()
        }
    }

    private fun createPairingResponder(conn: TeleportConnection): PairingResponder {
        val nonce = ByteArray(PairingCode.NONCE_SIZE).also { random.nextBytes(it) }
        val existingFp = synchronized(stateLock) { trustStore.get(conn.peer.hello.deviceId)?.fingerprint }
        return PairingResponder(
            selfFingerprint = identity.fingerprint,
            peerHello = conn.peer.hello,
            nonceResponder = nonce,
            parsePeerCertPem = { pem ->
                runCatching { DeviceIdentity.peerCertFromPem(pem) }
                    .map { DeviceCert(it.deviceId, it.fingerprint, it.pem) }
                    .getOrNull()
            },
            verifyProof = { cert, payload, sig ->
                val pc = DeviceIdentity.peerCertFromPem(cert.pem)
                DeviceIdentity.verifyPairingProof(pc, payload, sig)
            },
            existingTrustedFingerprint = existingFp,
        )
    }

    private suspend fun runInitiatorPairingSession(
        conn: TeleportConnection,
        peerCert: PeerCert,
    ): PairingOutcome {
        val nonce = ByteArray(PairingCode.NONCE_SIZE).also { random.nextBytes(it) }
        val existingFp = trustStore.get(peerCert.deviceId)?.fingerprint
        val initiator =
            PairingInitiator(
                selfFingerprint = identity.fingerprint,
                selfCertPem = identity.certPem,
                peerCert = DeviceCert(peerCert.deviceId, peerCert.fingerprint, peerCert.pem),
                peerHello = conn.peer.hello,
                nonceInitiator = nonce,
                signer = { payload -> DeviceIdentity.signPayload(identity, config.keyWrapper, payload) },
                existingTrustedFingerprint = existingFp,
            )
        var now = monotonicSec()
        val holder = PairingOutcomeHolder()
        val handleFn: (PairingEvent, Double) -> List<PairingAction> = { ev, t -> initiator.handle(ev, t) }
        drivePairingActions(conn, handleFn, handleFn(PairingEvent.Start, now), now, holder)
        while (!holder.done) {
            val next = conn.readMessage() ?: break
            now = maxOf(now + MIN_STEP_SEC, monotonicSec())
            drivePairingActions(conn, handleFn, handleFn(PairingEvent.MessageReceived(next), now), now, holder)
        }
        return holder.outcome
    }

    private suspend fun drivePairingActions(
        conn: TeleportConnection,
        handleFn: (PairingEvent, Double) -> List<PairingAction>,
        actions: List<PairingAction>,
        now: Double,
        holder: PairingOutcomeHolder,
        responderSlot: PairingSlot? = null,
    ) {
        var shownPrompt: PairingPrompt? = null
        for (action in actions) {
            when (action) {
                is PairingAction.SendMessage -> conn.writeMessage(action.message)
                is PairingAction.ShowCode -> {
                    if (responderSlot != null) {
                        synchronized(pairingGateLock) {
                            pairingGate.codeShown(responderSlot, monotonicSec())
                        }
                    }
                    shownPrompt =
                        PairingPrompt(
                            action.code,
                            action.formattedCode,
                            action.peerDeviceId,
                            action.peerName,
                            action.peerOs,
                        )
                }
                is PairingAction.SavePeer -> savePairedPeer(action.peer, action.peerName)
                is PairingAction.Close -> {
                    holder.outcome = action.outcome
                    holder.done = true
                }
                else -> Unit
            }
        }
        if (shownPrompt != null) {
            val accepted = awaitPairingUserDecision(shownPrompt)
            val event = if (accepted) PairingEvent.UserConfirmed else PairingEvent.UserRejected
            val nextNow = maxOf(now + MIN_STEP_SEC, monotonicSec())
            drivePairingActions(conn, handleFn, handleFn(event, nextNow), nextNow, holder, responderSlot)
        }
    }

    private suspend fun awaitPairingUserDecision(prompt: PairingPrompt): Boolean {
        val deferred = CompletableDeferred<Boolean>()
        activePairingDecision = deferred
        _pairingPrompt.value = prompt
        return try {
            deferred.await()
        } finally {
            _pairingPrompt.value = null
            if (activePairingDecision === deferred) {
                activePairingDecision = null
            }
        }
    }

    private fun savePairedPeer(
        peer: DeviceCert,
        peerName: String,
    ) {
        val verified = DeviceIdentity.peerCertFromPem(peer.pem)
        val safeName =
            runCatching { MessageRules.validateDeviceName(peerName) }
                .getOrDefault("Thiết bị")
        trustStore.add(verified, safeName)
        val allTrusted = trustStore.devices().map { DeviceIdentity.peerCertFromPem(it.certPem) }
        listener?.updateTrusted(allTrusted)
        refreshPeersSnapshot()
    }

    private fun onTransferTerminated(snapshot: TransferSnapshot) {
        synchronized(stateLock) {
            if (trustStore.get(snapshot.peerDeviceId) == null) {
                return
            }
            transferHistory.removeAll { it.transferId == snapshot.transferId }
            transferHistory.add(snapshot)
            if (transferHistory.size > HistoryStore.MAX_TRANSFER_ENTRIES) {
                val drop = transferHistory.size - HistoryStore.MAX_TRANSFER_ENTRIES
                repeat(drop) { transferHistory.removeAt(0) }
            }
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
        val devices: List<TrustedDevice> = trustStore.devices()
        _peers.value =
            devices.map { d ->
                val link = activeControlLinks[d.deviceId]
                PeerStatus(
                    deviceId = d.deviceId,
                    name = d.name,
                    shortFingerprint = DeviceIdentity.formatFingerprint(d.fingerprint.take(SHORT_FP_HEX_LEN)),
                    online = link != null,
                    address = link?.endpoint?.address ?: d.lastAddress?.first,
                    port = link?.endpoint?.port ?: d.lastAddress?.second,
                )
            }
    }

    private fun currentHello(): Hello =
        Hello(
            protocol = ProtocolConstants.PROTOCOL_VERSION,
            deviceId = identity.deviceId,
            name = _settings.value.deviceName,
            appVersion = config.appVersion,
            os = config.osName,
            capabilities = emptyList(),
        )

    private fun monotonicSec(): Double = System.nanoTime().toDouble() / NANOS_PER_SEC

    private class ControlLinkState(
        val connection: TeleportConnection,
        val endpoint: ConnectedPeerEndpoint,
    )

    private class PairingOutcomeHolder(
        var outcome: PairingOutcome = PairingOutcome.CONNECTION_LOST,
        var done: Boolean = false,
    )

    companion object {
        private const val SHORT_FP_HEX_LEN = 16
        private const val NANOS_PER_SEC = 1_000_000_000.0
        private const val MIN_STEP_SEC = 0.001
    }
}
