package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Accept
import io.github.tungkernel.teleport.core.Bitfield
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Cancel
import io.github.tungkernel.teleport.core.Complete
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.DataStreamOpen
import io.github.tungkernel.teleport.core.DeltaMatch
import io.github.tungkernel.teleport.core.DeltaProbe
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.Offer
import io.github.tungkernel.teleport.core.OfferAssembler
import io.github.tungkernel.teleport.core.OfferChunk
import io.github.tungkernel.teleport.core.Reject
import io.github.tungkernel.teleport.core.Resume
import io.github.tungkernel.teleport.core.SwarmOffer
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.TransferPause
import io.github.tungkernel.teleport.core.TransferResume
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.Verified
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.core.splitOfferForWire
import io.github.tungkernel.teleport.net.TeleportConnection
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong

/** Bộ điều phối truyền nhận tệp tuần tự hóa sự kiện điều khiển, ghi đĩa đơn luồng, Merkle & nối lại. */
class TransferEngine(
    private val config: TransferEngineConfig,
) {
    private val stagingRoot: File = config.stagingRoot
    private val exporterProvider: () -> ReceiveExporter = config.exporterProvider
    private val diskExecutor: DiskExecutor = config.diskExecutor
    private val controlLink: ControlLinkProvider = config.controlLink
    private val settingsProvider: () -> AppSettings = config.settingsProvider
    private val wakeGuard: TransferWakeGuard = config.wakeGuard
    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private val snapshotLock = Any()
    private val sendQueueLock = Any()
    private val lastProgressPublishMs = AtomicLong(0L)
    private val trailingPublishScheduled = AtomicBoolean(false)
    internal val activeTransfers = ConcurrentHashMap<String, ActiveTransfer>()
    private val queuedSendEntries = ConcurrentHashMap<String, List<io.github.tungkernel.teleport.core.FileEntry>>()
    private val historyBuffer = TransferHistoryBuffer()
    private val controlEvents = Channel<QueuedControlEvent>(Channel.UNLIMITED)
    private val _transfers = MutableStateFlow<List<TransferSnapshot>>(emptyList())
    val transfers: StateFlow<List<TransferSnapshot>> = _transfers.asStateFlow()

    @Volatile
    internal var beforeVerifyHook: (suspend (transferId: String, fileIndex: Int, partFile: File) -> Unit)? = null

    @Volatile
    internal var acceptTimeoutOverrideMs: Long? = null

    private val sender =
        TransferSender(
            config = config,
            scope = scope,
            onProgress = { transfer, noteKey ->
                setStatusNote(transfer, noteKey)
                publishProgressSnapshots()
            },
            onSendFailed = { transfer, detail, noteKey ->
                failTransferAndCleanup(transfer, noteKey, detail)
            },
        )

    private val resumeSequencer = ResumeSequencer()
    private val offerAssemblers = ConcurrentHashMap<String, OfferAssembler>()

    private val receiver =
        TransferReceiver(
            config = config,
            scope = scope,
            callbacks =
                object : ReceiverCallbacks {
                    override fun publish(
                        transfer: ActiveTransfer,
                        noteKey: TransferNoteKey?,
                    ) {
                        if (noteKey != null) {
                            setStatusNote(transfer, noteKey)
                            publishSnapshots()
                        } else {
                            publishProgressSnapshots()
                        }
                    }

                    override fun recordExported(
                        transfer: ActiveTransfer,
                        exported: ExportedFile,
                    ) {
                        synchronized(snapshotLock) {
                            transfer.exportedFiles.add(exported)
                        }
                    }

                    override suspend fun cancelLocked(
                        transfer: ActiveTransfer,
                        reason: String,
                        noteKey: TransferNoteKey,
                    ): CleanupResources? = this@TransferEngine.cancelLocked(transfer, reason, noteKey)

                    override fun detachResourcesLocked(transfer: ActiveTransfer): CleanupResources =
                        this@TransferEngine.detachResourcesLocked(transfer)

                    override suspend fun completeCleanup(resources: CleanupResources) {
                        this@TransferEngine.completeCleanup(resources)
                    }
                },
            resumeSequencer = resumeSequencer,
            beforeVerifyHookProvider = { beforeVerifyHook },
        )

    init {
        scope.launch {
            for (ev in controlEvents) {
                try {
                    dispatchControlEvent(ev)
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    // Giữ vòng lặp điều khiển tiếp tục chạy nếu một sự kiện đơn lẻ lỗi.
                }
            }
        }
    }

    /** Khôi phục lượt nhận dở hợp lệ và dọn dữ liệu `.part`/`.state` rác từ phiên trước. */
    suspend fun startupCleanup(
        trustedDeviceIds: Set<String> = emptySet(),
        nowMs: Long = System.currentTimeMillis(),
    ) {
        val retentionMs =
            maxOf(
                TransferManifestStore.RESUME_TTL_MS,
                settingsProvider().tempRetentionDays.toLong() * DAY_MS,
            )
        val manifests =
            diskExecutor.submit {
                val found = scanResumableTransfers(stagingRoot, trustedDeviceIds, nowMs, retentionMs)
                exporterProvider().cleanupOrphaned()
                found
            }
        val lang = settingsProvider().language
        for (manifest in manifests) {
            val transfer =
                restoreManifestTransfer(
                    manifest = manifest,
                    stagingRoot = stagingRoot,
                    diskExecutor = diskExecutor,
                    exporterProvider = {
                        config.exporterForPeerProvider?.invoke(manifest.peerDeviceId) ?: exporterProvider()
                    },
                    sendSourceResolver = config.sendSourceResolver,
                    language = lang,
                )
            if (transfer != null) {
                activeTransfers[manifest.transferId] = transfer
            } else {
                val staleDir = File(stagingRoot, manifest.transferId)
                diskExecutor.enqueue { staleDir.deleteRecursively() }
            }
        }
        publishSnapshots()
    }

    /** Nạp danh sách lịch sử lượt truyền đã kết thúc từ đĩa khi khởi động. */
    fun loadHistorySnapshots(snapshots: List<TransferSnapshot>) {
        synchronized(snapshotLock) { historyBuffer.load(snapshots) }
        publishSnapshots()
    }

    /** Xóa lịch sử lượt truyền của một thiết bị khi hủy ghép đôi hoặc người dùng yêu cầu. */
    fun removeHistoryForPeer(peerDeviceId: String) {
        synchronized(snapshotLock) { historyBuffer.removePeer(peerDeviceId) }
        pruneTerminalActiveTransfers(activeTransfers) { it.state.peerDeviceId == peerDeviceId }
        publishSnapshots()
    }

    /** Xóa một lượt truyền đã kết thúc khỏi danh sách hiển thị và lịch sử trong RAM. */
    fun removeHistoryTransfer(transferId: String): Boolean {
        val removedFromHistory = synchronized(snapshotLock) { historyBuffer.removeTransfer(transferId) }
        val active = activeTransfers[transferId]
        val removedActive =
            active != null &&
                isTerminalTransferStatus(active.state.status) &&
                activeTransfers.remove(transferId, active)
        if (removedFromHistory || removedActive) {
            publishSnapshots()
            return true
        }
        return false
    }

    /** Thay thế bản ghi một lượt truyền đã kết thúc sau khi xóa bớt một ảnh/tệp bên trong. */
    fun updateHistoryTransfer(updated: TransferSnapshot) {
        synchronized(snapshotLock) { historyBuffer.replaceTransfer(updated) }
        pruneTerminalActiveTransfers(activeTransfers) { it.state.transferId == updated.transferId }
        publishSnapshots()
    }

    /** Xóa toàn bộ lịch sử lượt truyền đã kết thúc của mọi thiết bị. */
    fun removeAllHistory() {
        synchronized(snapshotLock) { historyBuffer.clearAll() }
        pruneTerminalActiveTransfers(activeTransfers) { true }
        publishSnapshots()
    }

    /** Danh sách lượt nhận đang dở dang (chờ nối lại) để quản lý trong Cài đặt. */
    fun listPendingReceives(): List<TransferSnapshot> =
        collectPendingReceiveSnapshots(activeTransfers.values, settingsProvider().language)

    /** Tổng dung lượng (byte) tệp tạm hiện có trên đĩa. */
    fun stagingBytes(): Long = stagingDirectoryBytes(stagingRoot)

    /** Hủy và xóa sạch dữ liệu tạm của một lượt nhận dở dang. */
    suspend fun discardPendingReceive(transferId: String) = cancelTransfer(transferId)

    /** Xóa mọi thư mục tạm mồ côi trong `stagingRoot` không thuộc lượt đang chạy. */
    suspend fun clearOrphanStagingDirs() = clearOrphanStagingDirsImpl(stagingRoot, activeTransfers, diskExecutor)

    /** Khởi tạo lượt gửi tệp tới [peerDeviceId]; tự xếp hàng nếu đang bận hoặc máy kia đang ngoại tuyến. */
    suspend fun sendFiles(
        peerDeviceId: String,
        peerName: String,
        sources: List<SendFileSource>,
        swarmOffer: SwarmOffer? = null,
    ): String {
        val (transfer, entries) = createOutgoingTransfer(peerDeviceId, peerName, sources)
        transfer.swarmOffer = swarmOffer
        transfer.pendingOfferEntries = entries
        val transferId = transfer.state.transferId
        val peerOffline = controlLink.currentPeerEndpoint(peerDeviceId) == null
        val shouldQueue =
            synchronized(sendQueueLock) {
                enqueueOrRegisterOutgoing(activeTransfers, queuedSendEntries, transfer, entries, peerOffline) { t ->
                    setStatusNote(t, TransferNoteKey.QUEUED)
                }
            }
        if (shouldQueue) {
            publishSnapshots()
            return transferId
        }
        dispatchOutgoingOffer(transfer, entries, rethrowOnError = true)
        return transferId
    }

    /** Khởi tạo gửi cùng bộ tệp tới nhiều máy đồng thời; tự đính kèm `SwarmOffer` khi máy hỗ trợ `swarm-v1`. */
    suspend fun sendFilesToPeers(
        targets: List<Pair<String, String>>,
        sourcesProvider: (String) -> List<SendFileSource>,
    ): List<String> = sendFilesToPeersImpl(targets, sourcesProvider, controlLink, ::sendFiles)

    /** Tạm dừng thủ công lượt truyền đang chạy (`pause-v1`). */
    suspend fun pauseTransfer(transferId: String) {
        val transfer = activeTransfers[transferId] ?: return
        pauseTransferLocal(transfer, config, ::setStatusNote, ::publishSnapshots)
    }

    /** Tiếp tục lượt truyền đang tạm dừng (`pause-v1`). */
    suspend fun resumeTransfer(transferId: String) {
        val transfer = activeTransfers[transferId] ?: return
        resumeTransferLocal(transfer, config, receiver, ::setStatusNote, ::publishSnapshots)
    }

    private val helperDeps by lazy {
        EngineHelperDeps(
            config = config,
            activeTransfers = activeTransfers,
            setNote = ::setStatusNote,
            detachLocked = ::detachResourcesLocked,
            completeCleanup = ::completeCleanup,
            publish = ::publishSnapshots,
        )
    }

    private suspend fun dispatchOutgoingOffer(
        transfer: ActiveTransfer,
        entries: List<io.github.tungkernel.teleport.core.FileEntry>,
        rethrowOnError: Boolean,
    ) {
        dispatchOutgoingOfferImpl(transfer, entries, rethrowOnError, helperDeps)
    }

    private suspend fun drainNextQueuedSend(peerDeviceId: String) {
        if (controlLink.currentPeerEndpoint(peerDeviceId) == null) {
            return
        }
        val next =
            synchronized(sendQueueLock) {
                promoteNextQueuedSendLocked(activeTransfers, queuedSendEntries, peerDeviceId) { t ->
                    setStatusNote(t, TransferNoteKey.WAITING_ACCEPT)
                }
            } ?: return
        dispatchOutgoingOffer(next.first, next.second, rethrowOnError = false)
    }

    /** Xếp hàng xử lý tuần tự các message điều khiển liên quan tới truyền tệp. */
    fun onControlMessage(
        peerDeviceId: String,
        peerName: String,
        message: WireMessage,
    ) {
        controlEvents.trySend(QueuedControlEvent(peerDeviceId, peerName, message))
    }

    /** Chấp nhận lời mời nhận tệp từ giao diện hoặc tự động nhận. */
    suspend fun acceptTransfer(transferId: String) =
        acceptTransferImpl(transferId, receiver, helperDeps) { t ->
            failTransferAndCleanup(t, TransferNoteKey.TRANSFER_FAILED)
        }

    /** Từ chối lời mời nhận tệp. */
    suspend fun rejectTransfer(
        transferId: String,
        reason: String = REASON_USER_REJECTED,
        needed: Long? = null,
        available: Long? = null,
    ) {
        val transfer = activeTransfers[transferId] ?: return
        val cleanup =
            transfer.stateMutex.withLock {
                rejectLocked(transfer, reason, needed, available)
            }
        cleanup?.let { completeCleanup(it) }
    }

    /** Hủy toàn bộ lượt truyền chưa kết thúc của [peerDeviceId] (dùng khi hủy ghép đôi). */
    suspend fun cancelTransfersForPeer(peerDeviceId: String) {
        offerAssemblers.remove(peerDeviceId)
        cancelTransfersForPeerImpl(peerDeviceId, helperDeps)
    }

    /** Hủy lượt truyền đang diễn ra từ phía người dùng cục bộ. */
    suspend fun cancelTransfer(
        transferId: String,
        reason: String = REASON_CANCEL_USER,
    ) {
        val transfer = activeTransfers[transferId] ?: return
        val cleanup =
            transfer.stateMutex.withLock {
                cancelLocked(transfer, reason, TransferNoteKey.CANCELLED)
            }
        cleanup?.let { completeCleanup(it) }
    }

    /** Xử lý kết nối dữ liệu mTLS vừa mở tới (`DataOpen`). */
    suspend fun handleIncomingDataConnection(
        conn: TeleportConnection,
        opening: DataOpen,
    ) {
        val transfer = activeTransfers[opening.transferId]
        if (transfer == null || conn.peer.hello.deviceId != transfer.state.peerDeviceId) {
            conn.abort()
            return
        }
        if (transfer.state.direction == Direction.RECEIVE) {
            receiver.receiveBlocksOnConnection(transfer, conn, opening)
        } else {
            sender.servePendingResumeOnServerDataConn(transfer, conn, opening)
        }
    }

    /** Xử lý kết nối dữ liệu bền vững `DataStreamOpen` (`stream-v1` / `multi-stream-v1`). */
    suspend fun handleIncomingStreamDataConnection(
        conn: TeleportConnection,
        opening: DataStreamOpen,
    ) {
        val transfer = activeTransfers[opening.transferId]
        if (transfer == null || conn.peer.hello.deviceId != transfer.state.peerDeviceId) {
            conn.abort()
            return
        }
        if (transfer.state.direction == Direction.RECEIVE) {
            receiver.attachIncomingStreamRecvConn(transfer, conn, opening)
        } else {
            sender.attachIncomingStreamSendConn(transfer, conn, opening)
        }
    }

    /** Thông báo đứt kết nối điều khiển để tạm chuyển sang trạng thái chờ nối lại. */
    fun onPeerDisconnected(peerDeviceId: String) {
        offerAssemblers.remove(peerDeviceId)
        scope.launch { onPeerDisconnectedImpl(peerDeviceId, helperDeps) }
    }

    /** Đồng bộ lại lượt truyền và xả hàng chờ gửi sau khi kết nối điều khiển được nối lại (§6.3). */
    suspend fun onPeerReconnected(peerDeviceId: String) {
        offerAssemblers.remove(peerDeviceId)
        for (transfer in activeTransfers.values) {
            if (transfer.state.peerDeviceId != peerDeviceId) {
                continue
            }
            transfer.stateMutex.withLock {
                reconnectTransferLocked(transfer, peerDeviceId)
            }
        }
        drainNextQueuedSend(peerDeviceId)
    }

    /** Dọn sạch mọi lượt truyền và giải phóng `WakeGuard`, giữ lại phần tải dở đang nhận. */
    suspend fun shutdown() {
        controlEvents.close()
        val cleanups = ArrayList<CleanupResources>()
        val nowMs = System.currentTimeMillis()
        for (t in activeTransfers.values) {
            t.stateMutex.withLock {
                cleanups.add(detachTransferOnShutdown(t, stagingRoot, diskExecutor, nowMs))
            }
        }
        for (res in cleanups) {
            completeCleanup(res)
        }
        scope.cancel()
        diskExecutor.settle()
    }

    private suspend fun failTransferAndCleanup(
        transfer: ActiveTransfer,
        noteKey: TransferNoteKey,
        failureDetail: TransferFailureDetail? = null,
    ) {
        failTransferAndCleanupImpl(
            transfer = transfer,
            noteKey = noteKey,
            failureDetail = failureDetail,
            config = config,
            setNote = ::setStatusNote,
            publish = ::publishSnapshots,
        )
    }

    private suspend fun dispatchControlEvent(ev: QueuedControlEvent) {
        when (val msg = ev.message) {
            is Offer -> handleIncomingOfferOrChunk(ev.peerDeviceId, ev.peerName, msg)
            is OfferChunk -> handleIncomingOfferOrChunk(ev.peerDeviceId, ev.peerName, msg)
            is Accept -> applyIncomingAccept(ev.peerDeviceId, msg, helperDeps)
            is Reject -> applyIncomingReject(msg, helperDeps)
            is Resume ->
                applyIncomingResume(ev.peerDeviceId, msg, sender, helperDeps) { transfer ->
                    failTransferAndCleanup(transfer, TransferNoteKey.TRANSFER_FAILED)
                }
            is Complete -> applyIncomingComplete(ev.peerDeviceId, msg, receiver, helperDeps)
            is Verified -> handleIncomingVerified(ev.peerDeviceId, msg)
            is Cancel -> {
                offerAssemblers[ev.peerDeviceId]?.discard(msg.transferId)
                applyIncomingCancel(msg, helperDeps)
            }
            is DeltaProbe -> applyIncomingDeltaProbe(ev.peerDeviceId, msg, activeTransfers, config)
            is DeltaMatch ->
                applyIncomingDeltaMatchImpl(ev.peerDeviceId, msg, activeTransfers, controlLink, receiver)
            is TransferPause ->
                applyIncomingTransferPause(
                    ev.peerDeviceId,
                    msg,
                    activeTransfers,
                    config,
                    ::setStatusNote,
                    ::publishSnapshots,
                )
            is TransferResume ->
                applyIncomingTransferResume(
                    ev.peerDeviceId,
                    msg,
                    activeTransfers,
                    config,
                    receiver,
                    ::setStatusNote,
                    ::publishSnapshots,
                )
            else -> Unit
        }
    }

    private suspend fun reconnectTransferLocked(
        transfer: ActiveTransfer,
        peerDeviceId: String,
    ) {
        val st = transfer.state
        if (st.direction == Direction.SEND) {
            if (st.status == TransferStatus.RECONNECTING && transfer.releasedGuard.compareAndSet(true, false)) {
                wakeGuard.acquire()
            }
            resyncSendTransferOnReconnectLocked(transfer, peerDeviceId, config, ::setStatusNote, ::publishSnapshots)
            return
        }
        if (st.status != TransferStatus.RECONNECTING) {
            return
        }
        if (transfer.releasedGuard.compareAndSet(true, false)) {
            wakeGuard.acquire()
        }
        reconnectReceiveLocked(
            transfer = transfer,
            peerDeviceId = peerDeviceId,
            controlLink = config.controlLink,
            receiver = receiver,
            setNote = ::setStatusNote,
            publish = ::publishSnapshots,
        )
    }

    private suspend fun rejectLocked(
        transfer: ActiveTransfer,
        reason: String,
        needed: Long?,
        available: Long?,
    ): CleanupResources? = rejectTransferLocked(transfer, reason, needed, available, helperDeps)

    private suspend fun cancelLocked(
        transfer: ActiveTransfer,
        reason: String,
        noteKey: TransferNoteKey,
    ): CleanupResources? = cancelTransferLocked(transfer, reason, noteKey, helperDeps)

    private suspend fun handleIncomingOfferOrChunk(
        peerDeviceId: String,
        peerName: String,
        msg: WireMessage,
    ) {
        if (msg is Offer && msg.manifestChunks == null) {
            handleIncomingOffer(peerDeviceId, peerName, msg)
            return
        }
        val assembler = offerAssemblers.computeIfAbsent(peerDeviceId) { OfferAssembler() }
        val nowSec = System.nanoTime() / NANOS_PER_SECOND
        val assembled = runCatching { assembler.feed(msg, nowSeconds = nowSec) }.getOrNull() ?: return
        handleIncomingOffer(peerDeviceId, peerName, assembled)
    }

    private suspend fun handleIncomingOffer(
        peerDeviceId: String,
        peerName: String,
        offer: Offer,
    ) = handleIncomingOfferImpl(
        peerDeviceId = peerDeviceId,
        peerName = peerName,
        offer = offer,
        deps = helperDeps,
        acceptTransfer = ::acceptTransfer,
        scheduleAcceptTimeout = ::scheduleAcceptTimeout,
        onFail = { t -> failTransferAndCleanup(t, TransferNoteKey.TRANSFER_FAILED) },
    )

    private suspend fun handleIncomingVerified(
        peerDeviceId: String,
        verified: Verified,
    ) {
        val transfer = activeTransfers[verified.transferId]
        if (transfer == null) {
            if (config.tombstoneStore?.contains(verified.transferId) != true) {
                replyUnknownTransferSafely(controlLink, peerDeviceId, verified.transferId)
            }
            return
        }
        applyIncomingVerified(
            transfer = transfer,
            peerDeviceId = peerDeviceId,
            fileIndex = verified.fileIndex,
            config = config,
            setNote = ::setStatusNote,
            publish = ::publishSnapshots,
        )
    }

    private fun scheduleAcceptTimeout(
        transfer: ActiveTransfer,
        transferId: String,
    ) {
        val timeoutMs = acceptTimeoutOverrideMs ?: (settingsProvider().acceptTimeoutSec.toLong() * MS_PER_SEC)
        launchAcceptTimeoutJob(scope, transfer, timeoutMs) {
            rejectTransfer(transferId, reason = REASON_TIMEOUT)
        }
    }

    private fun detachResourcesLocked(
        transfer: ActiveTransfer,
        deleteStaging: Boolean = true,
    ): CleanupResources {
        queuedSendEntries.remove(transfer.state.transferId)
        return detachTransferResourcesLocked(
            transfer = transfer,
            deleteStaging = deleteStaging,
            transferDir = File(stagingRoot, transfer.state.transferId),
        )
    }

    private suspend fun completeCleanup(res: CleanupResources) {
        completeTransferCleanup(res, diskExecutor, wakeGuard)
    }

    private fun setStatusNote(
        transfer: ActiveTransfer,
        key: TransferNoteKey,
    ) {
        transfer.statusNoteKey = key
        transfer.statusNote = formatTransferNote(key, settingsProvider().language)
    }

    private fun publishProgressSnapshots() {
        val now = System.currentTimeMillis()
        val prev = lastProgressPublishMs.get()
        val elapsed = now - prev
        if (elapsed >= SNAPSHOT_THROTTLE_MS) {
            if (lastProgressPublishMs.compareAndSet(prev, now)) {
                publishSnapshots()
            }
            return
        }
        // Trailing edge: đảm bảo tiến độ cuối cùng luôn được phản ánh ra UI sau tối đa SNAPSHOT_THROTTLE_MS.
        if (trailingPublishScheduled.compareAndSet(false, true)) {
            val waitMs = (SNAPSHOT_THROTTLE_MS - elapsed).coerceAtLeast(1L)
            scope.launch {
                delay(waitMs)
                if (trailingPublishScheduled.compareAndSet(true, false)) {
                    publishSnapshots()
                }
            }
        }
    }

    private fun publishSnapshots() {
        lastProgressPublishMs.set(System.currentTimeMillis())
        trailingPublishScheduled.set(false)
        val lang = settingsProvider().language
        val activeSnaps = ArrayList<TransferSnapshot>(activeTransfers.size)
        val newlyTerminated = ArrayList<Pair<TransferSnapshot, Map<Int, String>>>()
        val combined: List<TransferSnapshot>
        synchronized(snapshotLock) {
            for (t in activeTransfers.values) {
                val snap = buildTransferSnapshot(t, lang, t.exportedFiles.toList())
                activeSnaps.add(snap)
                if (isTerminalTransferStatus(snap.status) && t.terminalNotified.compareAndSet(false, true)) {
                    historyBuffer.recordTerminal(snap)
                    newlyTerminated.add(snap to t.verifiedRoots.toMap())
                }
            }
            combined = historyBuffer.combine(activeSnaps)
        }
        _transfers.value = combined
        val peersToDrain = LinkedHashSet<String>()
        for ((snap, roots) in newlyTerminated) {
            config.tombstoneStore?.record(snap.transferId)
            if (snap.direction == Direction.SEND) {
                peersToDrain.add(snap.peerDeviceId)
            }
            if (snap.status == TransferStatus.COMPLETED) {
                config.onTransferCompleted?.invoke(snap, roots)
            }
            config.onTerminalTransfer?.invoke(snap)
        }
        for (peerId in peersToDrain) {
            scope.launch { drainNextQueuedSend(peerId) }
        }
    }

    companion object {
        const val REASON_DISK_FULL: String = "no_space"
        const val LEGACY_REASON_DISK_FULL: String = "disk_full"
        const val REASON_USER_REJECTED: String = "user"
        const val REASON_CANCEL_USER: String = "user"
        private const val SNAPSHOT_THROTTLE_MS: Long = 160L
        const val REASON_TIMEOUT: String = "timeout"
        const val REASON_ERROR: String = "error"
        const val REASON_SOURCE_CHANGED: String = "source_changed"
        const val REASON_UNKNOWN_TRANSFER: String = "unknown_transfer"
        private const val MS_PER_SEC: Long = 1000L
        private const val NANOS_PER_SECOND: Double = 1_000_000_000.0
        private const val DAY_MS: Long = 24L * 60L * 60L * 1000L
    }
}

private fun pruneTerminalActiveTransfers(
    activeTransfers: ConcurrentHashMap<String, ActiveTransfer>,
    predicate: (ActiveTransfer) -> Boolean,
) {
    for ((id, transfer) in activeTransfers) {
        if (predicate(transfer) && isTerminalTransferStatus(transfer.state.status)) {
            activeTransfers.remove(id, transfer)
        }
    }
}

private fun collectPendingReceiveSnapshots(
    transfers: Collection<ActiveTransfer>,
    language: String,
): List<TransferSnapshot> =
    transfers
        .filter { it.state.direction == Direction.RECEIVE && it.state.status == TransferStatus.RECONNECTING }
        .map { buildTransferSnapshot(it, language, it.exportedFiles.toList()) }

private fun enqueueOrRegisterOutgoing(
    activeTransfers: ConcurrentHashMap<String, ActiveTransfer>,
    queuedEntries: MutableMap<String, List<io.github.tungkernel.teleport.core.FileEntry>>,
    transfer: ActiveTransfer,
    entries: List<io.github.tungkernel.teleport.core.FileEntry>,
    peerOffline: Boolean,
    onQueued: (ActiveTransfer) -> Unit,
): Boolean {
    val busy = peerOffline || hasActiveOutgoingTransfer(activeTransfers.values, transfer.state.peerDeviceId)
    if (busy) {
        transfer.state.status = TransferStatus.QUEUED
        transfer.releasedGuard.set(true)
        onQueued(transfer)
        queuedEntries[transfer.state.transferId] = entries
    }
    activeTransfers[transfer.state.transferId] = transfer
    return busy
}

private class EngineHelperDeps(
    val config: TransferEngineConfig,
    val activeTransfers: ConcurrentHashMap<String, ActiveTransfer>,
    val setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    val detachLocked: (ActiveTransfer) -> CleanupResources,
    val completeCleanup: suspend (CleanupResources) -> Unit,
    val publish: () -> Unit,
)

private suspend fun dispatchOutgoingOfferImpl(
    transfer: ActiveTransfer,
    entries: List<io.github.tungkernel.teleport.core.FileEntry>,
    rethrowOnError: Boolean,
    deps: EngineHelperDeps,
) {
    val transferId = transfer.state.transferId
    transfer.releasedGuard.set(false)
    deps.config.wakeGuard.acquire()
    deps.publish()
    try {
        val offer =
            Offer(
                transferId = transferId,
                blockSize = Blocks.BLOCK_SIZE,
                files = entries,
                delta = deps.config.settingsProvider().deltaSyncEnabled,
                swarm = transfer.swarmOffer,
            )
        for (wireMsg in splitOfferForWire(offer)) {
            deps.config.controlLink.sendControl(transfer.state.peerDeviceId, wireMsg)
        }
    } catch (e: CancellationException) {
        cleanupFailedOutgoingTransfer(transfer, transferId, deps)
        throw e
    } catch (e: Throwable) {
        cleanupFailedOutgoingTransfer(transfer, transferId, deps)
        if (rethrowOnError) {
            throw e
        }
    }
}

private suspend fun cleanupFailedOutgoingTransfer(
    transfer: ActiveTransfer,
    transferId: String,
    deps: EngineHelperDeps,
) {
    withContext(NonCancellable) {
        val cleanup =
            transfer.stateMutex.withLock {
                if (transfer.state.status != TransferStatus.CANCELLED) {
                    transfer.state.transitionTo(TransferStatus.FAILED)
                }
                deps.setNote(transfer, TransferNoteKey.SEND_FAILED)
                deps.detachLocked(transfer)
            }
        deps.completeCleanup(cleanup)
        deps.activeTransfers.remove(transferId)
        deps.publish()
    }
}

private suspend fun rejectTransferLocked(
    transfer: ActiveTransfer,
    reason: String,
    needed: Long?,
    available: Long?,
    deps: EngineHelperDeps,
): CleanupResources? {
    if (transfer.state.status != TransferStatus.WAITING) {
        return null
    }
    transfer.state.transitionTo(TransferStatus.REJECTED)
    val note =
        if (reason == TransferEngine.REASON_DISK_FULL) {
            TransferNoteKey.DISK_FULL
        } else {
            TransferNoteKey.REJECTED
        }
    deps.setNote(transfer, note)
    deps.publish()
    val cleanup = deps.detachLocked(transfer)
    runCatching {
        deps.config.controlLink.sendControl(
            transfer.state.peerDeviceId,
            Reject(transferId = transfer.state.transferId, reason = reason, needed = needed, available = available),
        )
    }
    return cleanup
}

private suspend fun cancelTransferLocked(
    transfer: ActiveTransfer,
    reason: String,
    noteKey: TransferNoteKey,
    deps: EngineHelperDeps,
): CleanupResources? {
    if (isTerminalTransferStatus(transfer.state.status)) {
        return null
    }
    transfer.state.transitionTo(TransferStatus.CANCELLED)
    deps.setNote(transfer, noteKey)
    deps.publish()
    val cleanup = deps.detachLocked(transfer)
    runCatching {
        deps.config.controlLink.sendControl(
            transfer.state.peerDeviceId,
            Cancel(transferId = transfer.state.transferId, reason = reason),
        )
    }
    return cleanup
}

private suspend fun applyIncomingAccept(
    peerDeviceId: String,
    msg: Accept,
    deps: EngineHelperDeps,
) {
    val transfer = deps.activeTransfers[msg.transferId]
    if (transfer == null) {
        replyUnknownTransferSafely(deps.config.controlLink, peerDeviceId, msg.transferId)
        return
    }
    transfer.stateMutex.withLock {
        if (transfer.state.direction == Direction.SEND && transfer.state.status == TransferStatus.WAITING) {
            transfer.state.transitionTo(TransferStatus.TRANSFERRING)
            persistSendManifestAsync(deps.config.stagingRoot, deps.config.diskExecutor, transfer)
            deps.setNote(transfer, TransferNoteKey.SENDING)
            deps.publish()
        }
    }
}

private suspend fun applyIncomingReject(
    msg: Reject,
    deps: EngineHelperDeps,
) {
    val transfer = deps.activeTransfers[msg.transferId] ?: return
    val cleanup =
        transfer.stateMutex.withLock {
            if (transfer.state.status == TransferStatus.WAITING) {
                transfer.state.transitionTo(TransferStatus.REJECTED)
                val note =
                    if (
                        msg.reason == TransferEngine.REASON_DISK_FULL ||
                        msg.reason == TransferEngine.LEGACY_REASON_DISK_FULL
                    ) {
                        TransferNoteKey.PEER_DISK_FULL
                    } else {
                        TransferNoteKey.REJECTED
                    }
                deps.setNote(transfer, note)
                deps.publish()
                deps.detachLocked(transfer)
            } else {
                null
            }
        }
    cleanup?.let { deps.completeCleanup(it) }
}

private suspend fun applyIncomingCancel(
    msg: Cancel,
    deps: EngineHelperDeps,
) {
    val transfer = deps.activeTransfers[msg.transferId] ?: return
    val cleanup =
        transfer.stateMutex.withLock {
            if (!isTerminalTransferStatus(transfer.state.status)) {
                transfer.state.transitionTo(TransferStatus.CANCELLED)
                deps.setNote(transfer, TransferNoteKey.PEER_CANCELLED)
                deps.publish()
                deps.detachLocked(transfer)
            } else {
                null
            }
        }
    cleanup?.let { deps.completeCleanup(it) }
}

private suspend fun applyIncomingResume(
    peerDeviceId: String,
    resume: Resume,
    sender: TransferSender,
    deps: EngineHelperDeps,
    onFail: suspend (ActiveTransfer) -> Unit,
) {
    val transfer = deps.activeTransfers[resume.transferId]
    if (transfer == null) {
        replyUnknownTransferSafely(deps.config.controlLink, peerDeviceId, resume.transferId)
        return
    }
    val missing = extractMissingForIncomingResume(transfer, peerDeviceId, resume, deps) ?: return
    dispatchResumeToSender(transfer, peerDeviceId, resume, missing, sender, deps, onFail)
}

private suspend fun extractMissingForIncomingResume(
    transfer: ActiveTransfer,
    peerDeviceId: String,
    resume: Resume,
    deps: EngineHelperDeps,
): List<Int>? =
    transfer.stateMutex.withLock {
        val st = transfer.state
        if (st.direction != Direction.SEND || st.peerDeviceId != peerDeviceId) {
            return@withLock null
        }
        if (st.status == TransferStatus.WAITING || st.status == TransferStatus.RECONNECTING) {
            if (st.status == TransferStatus.RECONNECTING && transfer.releasedGuard.compareAndSet(true, false)) {
                deps.config.wakeGuard.acquire()
            }
            st.transitionTo(TransferStatus.TRANSFERRING)
        }
        if (st.status != TransferStatus.TRANSFERRING) {
            return@withLock null
        }
        st.currentFileIndex = resume.fileIndex
        st.resumeSeq = resume.seq
        persistSendManifestAsync(deps.config.stagingRoot, deps.config.diskExecutor, transfer)
        val fileState = st.files[resume.fileIndex]
        val bf = Bitfield.fromBase64(resume.bitfield, fileState.blockCount)
        transfer.updateLatestResume(resume)
        bf.missing()
    }

private suspend fun dispatchResumeToSender(
    transfer: ActiveTransfer,
    peerDeviceId: String,
    resume: Resume,
    missing: List<Int>,
    sender: TransferSender,
    deps: EngineHelperDeps,
    onFail: suspend (ActiveTransfer) -> Unit,
) {
    if (missing.isEmpty()) {
        try {
            sender.sendCompleteForFile(transfer, resume.fileIndex)
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            onFail(transfer)
        }
        return
    }
    val endpoint = deps.config.controlLink.currentPeerEndpoint(peerDeviceId) ?: return
    if (peerSupportsStream(deps.config.controlLink, peerDeviceId)) {
        sender.enqueueStreamResume(transfer, endpoint, resume, missing)
    } else if (!endpoint.controlIsServer) {
        sender.launchClientSendDataJob(transfer, endpoint, resume.fileIndex, resume.seq, missing)
    }
}

private suspend fun applyIncomingComplete(
    peerDeviceId: String,
    msg: Complete,
    receiver: TransferReceiver,
    deps: EngineHelperDeps,
) {
    val transfer = deps.activeTransfers[msg.transferId]
    if (transfer == null) {
        replyUnknownTransferSafely(deps.config.controlLink, peerDeviceId, msg.transferId)
        return
    }
    val shouldCheck =
        transfer.stateMutex.withLock {
            if (transfer.state.direction != Direction.RECEIVE || msg.fileIndex != transfer.state.currentFileIndex) {
                false
            } else {
                transfer.pendingCompleteRoot = msg.merkleRoot
                true
            }
        }
    if (shouldCheck) {
        receiver.tryCompleteIfReady(transfer, msg.fileIndex)
    }
}

private fun hasActiveOutgoingTransfer(
    transfers: Collection<ActiveTransfer>,
    peerDeviceId: String,
): Boolean =
    transfers.any { existing ->
        existing.state.peerDeviceId == peerDeviceId &&
            existing.state.direction == Direction.SEND &&
            !isTerminalTransferStatus(existing.state.status) &&
            existing.state.status != TransferStatus.QUEUED
    }

private fun promoteNextQueuedSendLocked(
    activeTransfers: Map<String, ActiveTransfer>,
    queuedEntries: MutableMap<String, List<io.github.tungkernel.teleport.core.FileEntry>>,
    peerDeviceId: String,
    onPromoted: (ActiveTransfer) -> Unit,
): Pair<ActiveTransfer, List<io.github.tungkernel.teleport.core.FileEntry>>? {
    if (hasActiveOutgoingTransfer(activeTransfers.values, peerDeviceId)) {
        return null
    }
    val candidate =
        activeTransfers.values
            .filter {
                it.state.peerDeviceId == peerDeviceId &&
                    it.state.direction == Direction.SEND &&
                    it.state.status == TransferStatus.QUEUED
            }.minByOrNull { it.createdAtMs } ?: return null
    val entries = queuedEntries.remove(candidate.state.transferId) ?: return null
    candidate.state.transitionTo(TransferStatus.WAITING)
    onPromoted(candidate)
    return candidate to entries
}

private suspend fun restoreManifestTransfer(
    manifest: PendingTransferManifest,
    stagingRoot: File,
    diskExecutor: DiskExecutor,
    exporterProvider: () -> ReceiveExporter,
    sendSourceResolver: (SendSourceDescriptor, io.github.tungkernel.teleport.core.FileEntry) -> SendFileSource?,
    language: String,
): ActiveTransfer? =
    if (manifest.direction == Direction.SEND) {
        restorePendingSendTransfer(
            manifest = manifest,
            sendSourceResolver = sendSourceResolver,
            language = language,
        )
    } else {
        restorePendingReceiveTransfer(
            manifest = manifest,
            stagingRoot = stagingRoot,
            diskExecutor = diskExecutor,
            exporterProvider = exporterProvider,
            language = language,
        )
    }

private fun checkReceiveDiskSpace(
    stagingRoot: File,
    transfer: ActiveTransfer,
    exporter: ReceiveExporter,
): Pair<Long, Long>? {
    val promisedBytes = transfer.state.totalBytes
    val largestFileBytes = transfer.state.files.maxOfOrNull { it.entry.size } ?: 0L
    val stagingFree = SpaceChecker.freeBytesOf(stagingRoot)
    val exportFree = exporter.availableBytes()
    if (
        SpaceChecker.hasEnoughSpace(
            promisedBytes = promisedBytes,
            stagingFreeBytes = stagingFree,
            exportFreeBytes = exportFree,
            largestFileBytes = largestFileBytes,
            sameVolume = exporter.sharesStagingVolume,
        )
    ) {
        return null
    }
    val needed =
        if (exporter.sharesStagingVolume) {
            SpaceChecker.requiredBytesForReceive(promisedBytes, largestFileBytes)
        } else {
            SpaceChecker.requiredBytesForReceive(promisedBytes, 0L)
        }
    val available = if (exportFree >= 0L) exportFree else stagingFree.coerceAtLeast(0L)
    return needed to available
}

private fun persistSendManifestAsync(
    stagingRoot: File,
    diskExecutor: DiskExecutor,
    transfer: ActiveTransfer,
) {
    val manifest = buildManifestFromTransfer(transfer, System.currentTimeMillis()) ?: return
    val dir = File(stagingRoot, transfer.state.transferId)
    diskExecutor.enqueue { TransferManifestStore.save(dir, manifest) }
}

private suspend fun reconnectReceiveLocked(
    transfer: ActiveTransfer,
    peerDeviceId: String,
    controlLink: ControlLinkProvider,
    receiver: TransferReceiver,
    setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    publish: () -> Unit,
) {
    val st = transfer.state
    while (transfer.pendingVerifiedFileIndices.isNotEmpty()) {
        val verifiedIdx = transfer.pendingVerifiedFileIndices.first()
        try {
            controlLink.sendControl(peerDeviceId, Verified(st.transferId, verifiedIdx))
            transfer.pendingVerifiedFileIndices.removeFirst()
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            return
        }
    }
    st.transitionTo(TransferStatus.TRANSFERRING)
    clearPendingDeltaState(transfer)
    val fIdx = st.currentFileIndex
    val session = transfer.stagingSession
    if (session == null || session.fileIndex != fIdx) {
        receiver.prepareAndRequestFileLocked(transfer, fIdx)
        return
    }
    setNote(transfer, TransferNoteKey.RECEIVING)
    publish()
    transfer.streamRecv?.close()
    transfer.streamRecv = null
    receiver.sendResumeAndMaybeOpenDataLocked(transfer, session, fIdx)
}

private suspend fun failTransferAndCleanupImpl(
    transfer: ActiveTransfer,
    noteKey: TransferNoteKey,
    failureDetail: TransferFailureDetail?,
    config: TransferEngineConfig,
    setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    publish: () -> Unit,
) {
    withContext(NonCancellable) {
        val cleanup =
            transfer.stateMutex.withLock {
                if (!isTerminalTransferStatus(transfer.state.status)) {
                    if (failureDetail != null) {
                        transfer.state.failureDetail = failureDetail
                    }
                    transfer.state.transitionTo(TransferStatus.FAILED)
                    setNote(transfer, noteKey)
                    publish()
                }
                detachTransferResourcesLocked(
                    transfer = transfer,
                    deleteStaging = true,
                    transferDir = File(config.stagingRoot, transfer.state.transferId),
                )
            }
        completeTransferCleanup(cleanup, config.diskExecutor, config.wakeGuard)
    }
}

private suspend fun applyIncomingVerified(
    transfer: ActiveTransfer,
    peerDeviceId: String,
    fileIndex: Int,
    config: TransferEngineConfig,
    setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    publish: () -> Unit,
) {
    val cleanup =
        transfer.stateMutex.withLock {
            if (transfer.state.direction != Direction.SEND || transfer.state.peerDeviceId != peerDeviceId) {
                return
            }
            val fState = transfer.state.files.getOrNull(fileIndex) ?: return
            fState.verified = true
            if (transfer.state.files.all { it.verified }) {
                transfer.state.transitionTo(TransferStatus.COMPLETED)
                setNote(transfer, TransferNoteKey.COMPLETED)
                publish()
                detachTransferResourcesLocked(
                    transfer = transfer,
                    deleteStaging = true,
                    transferDir = File(config.stagingRoot, transfer.state.transferId),
                )
            } else {
                transfer.sendSources.getOrNull(fileIndex)?.let { doneSrc ->
                    config.diskExecutor.submit { runCatching { doneSrc.close() } }
                }
                publish()
                null
            }
        }
    cleanup?.let { completeTransferCleanup(it, config.diskExecutor, config.wakeGuard) }
}

private suspend fun acceptTransferImpl(
    transferId: String,
    receiver: TransferReceiver,
    deps: EngineHelperDeps,
    onFail: suspend (ActiveTransfer) -> Unit,
) {
    val transfer = deps.activeTransfers[transferId] ?: return
    var cleanup: CleanupResources? = null
    try {
        transfer.stateMutex.withLock {
            if (transfer.state.direction != Direction.RECEIVE || transfer.state.status != TransferStatus.WAITING) {
                return
            }
            transfer.acceptTimeoutJob?.cancel()
            transfer.acceptTimeoutJob = null
            val exporter =
                transfer.exporter
                    ?: deps.config.exporterForPeerProvider?.invoke(transfer.state.peerDeviceId)
                    ?: deps.config.exporterProvider()
            val spaceShortage = checkReceiveDiskSpace(deps.config.stagingRoot, transfer, exporter)
            if (spaceShortage != null) {
                cleanup =
                    rejectTransferLocked(
                        transfer,
                        TransferEngine.REASON_DISK_FULL,
                        spaceShortage.first,
                        spaceShortage.second,
                        deps,
                    )
                return@withLock
            }
            transfer.state.transitionTo(TransferStatus.TRANSFERRING)
            deps.setNote(transfer, TransferNoteKey.PREPARING)
            deps.publish()
            deps.config.controlLink.sendControl(transfer.state.peerDeviceId, Accept(transferId))
            receiver.prepareAndRequestFileLocked(transfer, 0)
        }
    } catch (e: CancellationException) {
        withContext(NonCancellable) { onFail(transfer) }
        throw e
    } catch (_: Throwable) {
        withContext(NonCancellable) { onFail(transfer) }
        return
    }
    cleanup?.let { deps.completeCleanup(it) }
}

private suspend fun cancelTransfersForPeerImpl(
    peerDeviceId: String,
    deps: EngineHelperDeps,
) {
    val cleanups = ArrayList<CleanupResources>()
    var changed = false
    for (transfer in deps.activeTransfers.values) {
        if (transfer.state.peerDeviceId != peerDeviceId) {
            continue
        }
        transfer.stateMutex.withLock {
            if (!isTerminalTransferStatus(transfer.state.status)) {
                transfer.state.transitionTo(TransferStatus.CANCELLED)
                deps.setNote(transfer, TransferNoteKey.CANCELLED)
                cleanups.add(deps.detachLocked(transfer))
                changed = true
            }
        }
    }
    for (res in cleanups) {
        deps.completeCleanup(res)
    }
    if (changed) {
        deps.publish()
    }
}

private suspend fun onPeerDisconnectedImpl(
    peerDeviceId: String,
    deps: EngineHelperDeps,
) {
    for (transfer in deps.activeTransfers.values) {
        if (transfer.state.peerDeviceId != peerDeviceId) {
            continue
        }
        transfer.stateMutex.withLock {
            if (transfer.state.status == TransferStatus.TRANSFERRING) {
                transfer.activeDataConn?.abort()
                transfer.activeDataConn = null
                transfer.streamSend?.close()
                transfer.streamSend = null
                transfer.streamRecv?.close()
                transfer.streamRecv = null
                transfer.state.transitionTo(TransferStatus.RECONNECTING)
                deps.setNote(transfer, TransferNoteKey.RECONNECTING)
            }
        }
    }
    deps.publish()
}

private suspend fun handleIncomingOfferImpl(
    peerDeviceId: String,
    peerName: String,
    offer: Offer,
    deps: EngineHelperDeps,
    acceptTransfer: suspend (String) -> Unit,
    scheduleAcceptTimeout: (ActiveTransfer, String) -> Unit,
    onFail: suspend (ActiveTransfer) -> Unit,
) {
    if (deps.activeTransfers.containsKey(offer.transferId)) {
        return
    }
    if (deps.config.tombstoneStore?.contains(offer.transferId) == true) {
        replyUnknownTransferSafely(deps.config.controlLink, peerDeviceId, offer.transferId)
        return
    }
    val exporter = deps.config.exporterForPeerProvider?.invoke(peerDeviceId) ?: deps.config.exporterProvider()
    val settings = deps.config.settingsProvider()
    val transfer = createIncomingTransfer(peerDeviceId, peerName, offer, exporter, settings.language)
    transfer.deltaEnabled = offer.delta
    val spaceShortage = checkReceiveDiskSpace(deps.config.stagingRoot, transfer, exporter)
    if (spaceShortage != null) {
        deps.config.controlLink.sendControl(
            peerDeviceId,
            Reject(
                transferId = offer.transferId,
                reason = TransferEngine.REASON_DISK_FULL,
                needed = spaceShortage.first,
                available = spaceShortage.second,
            ),
        )
        return
    }
    deps.activeTransfers[offer.transferId] = transfer
    deps.config.wakeGuard.acquire()
    try {
        deps.publish()
        if (settings.autoAccept || peerDeviceId in settings.autoAcceptPeerIds) {
            acceptTransfer(offer.transferId)
        } else {
            scheduleAcceptTimeout(transfer, offer.transferId)
        }
    } catch (e: CancellationException) {
        withContext(NonCancellable) { onFail(transfer) }
        throw e
    } catch (_: Throwable) {
        withContext(NonCancellable) { onFail(transfer) }
    }
}
