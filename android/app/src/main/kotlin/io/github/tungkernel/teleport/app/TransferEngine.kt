package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Accept
import io.github.tungkernel.teleport.core.Bitfield
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Cancel
import io.github.tungkernel.teleport.core.Complete
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.Offer
import io.github.tungkernel.teleport.core.Reject
import io.github.tungkernel.teleport.core.Resume
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.Verified
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.net.TeleportConnection
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.util.concurrent.ConcurrentHashMap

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
    internal val activeTransfers = ConcurrentHashMap<String, ActiveTransfer>()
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
                publishSnapshots()
            },
            onSendFailed = { transfer, detail, noteKey ->
                failTransferAndCleanup(transfer, noteKey, detail)
            },
        )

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
                        }
                        publishSnapshots()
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
        val manifests =
            diskExecutor.submit {
                val found = scanResumableTransfers(stagingRoot, trustedDeviceIds, nowMs)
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
                    exporterProvider = exporterProvider,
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

    /** Xóa lịch sử lượt truyền của một thiết bị khi hủy ghép đôi. */
    fun removeHistoryForPeer(peerDeviceId: String) {
        synchronized(snapshotLock) { historyBuffer.removePeer(peerDeviceId) }
        for ((id, transfer) in activeTransfers) {
            if (transfer.state.peerDeviceId == peerDeviceId && isTerminalTransferStatus(transfer.state.status)) {
                activeTransfers.remove(id, transfer)
            }
        }
        publishSnapshots()
    }

    /** Khởi tạo lượt gửi tệp từ nguồn [sources] tới thiết bị tin cậy [peerDeviceId]. */
    suspend fun sendFiles(
        peerDeviceId: String,
        peerName: String,
        sources: List<SendFileSource>,
    ): String {
        val (transfer, entries) = createOutgoingTransfer(peerDeviceId, peerName, sources)
        val transferId = transfer.state.transferId
        activeTransfers[transferId] = transfer
        wakeGuard.acquire()
        publishSnapshots()
        try {
            controlLink.sendControl(
                peerDeviceId,
                Offer(transferId = transferId, blockSize = Blocks.BLOCK_SIZE, files = entries),
            )
        } catch (e: Throwable) {
            val cleanup =
                withContext(NonCancellable) {
                    transfer.stateMutex.withLock {
                        if (transfer.state.status != TransferStatus.CANCELLED) {
                            transfer.state.transitionTo(TransferStatus.FAILED)
                        }
                        setStatusNote(transfer, TransferNoteKey.SEND_FAILED)
                        detachResourcesLocked(transfer)
                    }
                }
            completeCleanup(cleanup)
            activeTransfers.remove(transferId)
            publishSnapshots()
            throw e
        }
        return transferId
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
    suspend fun acceptTransfer(transferId: String) {
        val transfer = activeTransfers[transferId] ?: return
        var cleanup: CleanupResources? = null
        try {
            transfer.stateMutex.withLock {
                if (transfer.state.direction != Direction.RECEIVE || transfer.state.status != TransferStatus.WAITING) {
                    return
                }
                transfer.acceptTimeoutJob?.cancel()
                transfer.acceptTimeoutJob = null
                val exporter = transfer.exporter ?: exporterProvider()
                val spaceShortage = checkReceiveDiskSpace(stagingRoot, transfer, exporter)
                if (spaceShortage != null) {
                    cleanup = rejectLocked(transfer, REASON_DISK_FULL, spaceShortage.first, spaceShortage.second)
                    return@withLock
                }
                transfer.state.transitionTo(TransferStatus.TRANSFERRING)
                setStatusNote(transfer, TransferNoteKey.PREPARING)
                publishSnapshots()
                controlLink.sendControl(transfer.state.peerDeviceId, Accept(transferId))
                receiver.prepareAndRequestFileLocked(transfer, 0)
            }
        } catch (e: CancellationException) {
            withContext(NonCancellable) {
                failTransferAndCleanup(transfer, TransferNoteKey.TRANSFER_FAILED)
            }
            throw e
        } catch (_: Throwable) {
            withContext(NonCancellable) {
                failTransferAndCleanup(transfer, TransferNoteKey.TRANSFER_FAILED)
            }
            return
        }
        cleanup?.let { completeCleanup(it) }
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
        val cleanups = ArrayList<CleanupResources>()
        var changed = false
        for (transfer in activeTransfers.values) {
            if (transfer.state.peerDeviceId != peerDeviceId) {
                continue
            }
            transfer.stateMutex.withLock {
                val status = transfer.state.status
                val isTerminal = isTerminalTransferStatus(status)
                if (!isTerminal) {
                    transfer.state.transitionTo(TransferStatus.CANCELLED)
                    setStatusNote(transfer, TransferNoteKey.CANCELLED)
                    cleanups.add(detachResourcesLocked(transfer))
                    changed = true
                }
            }
        }
        for (res in cleanups) {
            completeCleanup(res)
        }
        if (changed) {
            publishSnapshots()
        }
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

    /** Thông báo đứt kết nối điều khiển để tạm chuyển sang trạng thái chờ nối lại. */
    fun onPeerDisconnected(peerDeviceId: String) {
        scope.launch {
            for (transfer in activeTransfers.values) {
                if (transfer.state.peerDeviceId != peerDeviceId) {
                    continue
                }
                transfer.stateMutex.withLock {
                    if (transfer.state.status == TransferStatus.TRANSFERRING) {
                        transfer.activeDataConn?.abort()
                        transfer.activeDataConn = null
                        transfer.state.transitionTo(TransferStatus.RECONNECTING)
                        setStatusNote(transfer, TransferNoteKey.RECONNECTING)
                    }
                }
            }
            publishSnapshots()
        }
    }

    /** Yêu cầu bên nhận phát lại `Resume` sau khi kết nối điều khiển được nối lại. */
    suspend fun onPeerReconnected(peerDeviceId: String) {
        for (transfer in activeTransfers.values) {
            if (transfer.state.peerDeviceId != peerDeviceId) {
                continue
            }
            transfer.stateMutex.withLock {
                reconnectTransferLocked(transfer, peerDeviceId)
            }
        }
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
            is Offer -> handleIncomingOffer(ev.peerDeviceId, ev.peerName, msg)
            is Accept -> handleIncomingAccept(msg)
            is Reject -> handleIncomingReject(msg)
            is Resume -> handleIncomingResume(ev.peerDeviceId, msg)
            is Complete -> handleIncomingComplete(msg)
            is Verified -> handleIncomingVerified(ev.peerDeviceId, msg)
            is Cancel -> handleIncomingCancel(msg)
            else -> Unit
        }
    }

    private suspend fun reconnectTransferLocked(
        transfer: ActiveTransfer,
        peerDeviceId: String,
    ) {
        val st = transfer.state
        if (st.status != TransferStatus.RECONNECTING) {
            return
        }
        if (transfer.releasedGuard.compareAndSet(true, false)) {
            wakeGuard.acquire()
        }
        if (st.direction == Direction.RECEIVE) {
            reconnectReceiveLocked(
                transfer = transfer,
                peerDeviceId = peerDeviceId,
                controlLink = config.controlLink,
                receiver = receiver,
                setNote = ::setStatusNote,
                publish = ::publishSnapshots,
            )
        } else {
            st.transitionTo(TransferStatus.TRANSFERRING)
            setStatusNote(transfer, TransferNoteKey.WAITING_RESUME)
            publishSnapshots()
        }
    }

    private suspend fun rejectLocked(
        transfer: ActiveTransfer,
        reason: String,
        needed: Long?,
        available: Long?,
    ): CleanupResources? {
        val status = transfer.state.status
        if (status != TransferStatus.WAITING) {
            return null
        }
        transfer.state.transitionTo(TransferStatus.REJECTED)
        setStatusNote(transfer, if (reason == REASON_DISK_FULL) TransferNoteKey.DISK_FULL else TransferNoteKey.REJECTED)
        publishSnapshots()
        val cleanup = detachResourcesLocked(transfer)
        runCatching {
            controlLink.sendControl(
                transfer.state.peerDeviceId,
                Reject(transferId = transfer.state.transferId, reason = reason, needed = needed, available = available),
            )
        }
        return cleanup
    }

    private suspend fun cancelLocked(
        transfer: ActiveTransfer,
        reason: String,
        noteKey: TransferNoteKey,
    ): CleanupResources? {
        val status = transfer.state.status
        if (isTerminalTransferStatus(status)) {
            return null
        }
        transfer.state.transitionTo(TransferStatus.CANCELLED)
        setStatusNote(transfer, noteKey)
        publishSnapshots()
        val cleanup = detachResourcesLocked(transfer)
        runCatching {
            controlLink.sendControl(
                transfer.state.peerDeviceId,
                Cancel(transferId = transfer.state.transferId, reason = reason),
            )
        }
        return cleanup
    }

    private suspend fun handleIncomingOffer(
        peerDeviceId: String,
        peerName: String,
        offer: Offer,
    ) {
        val exporter = exporterProvider()
        val transfer = createIncomingTransfer(peerDeviceId, peerName, offer, exporter, settingsProvider().language)
        val spaceShortage = checkReceiveDiskSpace(stagingRoot, transfer, exporter)
        if (spaceShortage != null) {
            controlLink.sendControl(
                peerDeviceId,
                Reject(
                    transferId = offer.transferId,
                    reason = REASON_DISK_FULL,
                    needed = spaceShortage.first,
                    available = spaceShortage.second,
                ),
            )
            return
        }
        activeTransfers[offer.transferId] = transfer
        wakeGuard.acquire()
        try {
            publishSnapshots()
            if (settingsProvider().autoAccept) {
                acceptTransfer(offer.transferId)
            } else {
                scheduleAcceptTimeout(transfer, offer.transferId)
            }
        } catch (e: CancellationException) {
            withContext(NonCancellable) {
                failTransferAndCleanup(transfer, TransferNoteKey.TRANSFER_FAILED)
            }
            throw e
        } catch (_: Throwable) {
            withContext(NonCancellable) {
                failTransferAndCleanup(transfer, TransferNoteKey.TRANSFER_FAILED)
            }
        }
    }

    private suspend fun handleIncomingAccept(msg: Accept) {
        val transfer = activeTransfers[msg.transferId] ?: return
        transfer.stateMutex.withLock {
            if (transfer.state.direction == Direction.SEND && transfer.state.status == TransferStatus.WAITING) {
                transfer.state.transitionTo(TransferStatus.TRANSFERRING)
                persistSendManifestAsync(stagingRoot, diskExecutor, transfer)
                setStatusNote(transfer, TransferNoteKey.SENDING)
                publishSnapshots()
            }
        }
    }

    private suspend fun handleIncomingReject(msg: Reject) {
        val transfer = activeTransfers[msg.transferId] ?: return
        val cleanup =
            transfer.stateMutex.withLock {
                if (transfer.state.status == TransferStatus.WAITING) {
                    transfer.state.transitionTo(TransferStatus.REJECTED)
                    val note =
                        if (msg.reason == REASON_DISK_FULL) {
                            TransferNoteKey.PEER_DISK_FULL
                        } else {
                            TransferNoteKey.REJECTED
                        }
                    setStatusNote(transfer, note)
                    publishSnapshots()
                    detachResourcesLocked(transfer)
                } else {
                    null
                }
            }
        cleanup?.let { completeCleanup(it) }
    }

    private suspend fun handleIncomingCancel(msg: Cancel) {
        val transfer = activeTransfers[msg.transferId] ?: return
        val cleanup =
            transfer.stateMutex.withLock {
                val status = transfer.state.status
                if (!isTerminalTransferStatus(status)) {
                    transfer.state.transitionTo(TransferStatus.CANCELLED)
                    setStatusNote(transfer, TransferNoteKey.PEER_CANCELLED)
                    publishSnapshots()
                    detachResourcesLocked(transfer)
                } else {
                    null
                }
            }
        cleanup?.let { completeCleanup(it) }
    }

    private suspend fun handleIncomingResume(
        peerDeviceId: String,
        resume: Resume,
    ) {
        val transfer = activeTransfers[resume.transferId] ?: return
        val missing: List<Int>
        transfer.stateMutex.withLock {
            val st = transfer.state
            if (st.direction != Direction.SEND || st.peerDeviceId != peerDeviceId) {
                return
            }
            if (st.status == TransferStatus.WAITING || st.status == TransferStatus.RECONNECTING) {
                if (st.status == TransferStatus.RECONNECTING && transfer.releasedGuard.compareAndSet(true, false)) {
                    wakeGuard.acquire()
                }
                st.transitionTo(TransferStatus.TRANSFERRING)
            }
            if (st.status != TransferStatus.TRANSFERRING) {
                return
            }
            st.currentFileIndex = resume.fileIndex
            st.resumeSeq = resume.seq
            persistSendManifestAsync(stagingRoot, diskExecutor, transfer)
            val fileState = st.files[resume.fileIndex]
            val bf = Bitfield.fromBase64(resume.bitfield, fileState.blockCount)
            transfer.updateLatestResume(resume)
            missing = bf.missing()
        }
        if (missing.isEmpty()) {
            try {
                sender.sendCompleteForFile(transfer, resume.fileIndex)
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                failTransferAndCleanup(transfer, TransferNoteKey.TRANSFER_FAILED)
            }
            return
        }
        val endpoint = controlLink.currentPeerEndpoint(peerDeviceId) ?: return
        if (!endpoint.controlIsServer) {
            sender.launchClientSendDataJob(transfer, endpoint, resume.fileIndex, resume.seq, missing)
        }
    }

    private suspend fun handleIncomingComplete(msg: Complete) {
        val transfer = activeTransfers[msg.transferId] ?: return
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

    private suspend fun handleIncomingVerified(
        peerDeviceId: String,
        verified: Verified,
    ) {
        val transfer = activeTransfers[verified.transferId] ?: return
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
    ): CleanupResources =
        detachTransferResourcesLocked(
            transfer = transfer,
            deleteStaging = deleteStaging,
            transferDir = File(stagingRoot, transfer.state.transferId),
        )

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

    private fun publishSnapshots() {
        val lang = settingsProvider().language
        val activeSnaps = ArrayList<TransferSnapshot>(activeTransfers.size)
        val newlyTerminated = ArrayList<TransferSnapshot>()
        val combined: List<TransferSnapshot>
        synchronized(snapshotLock) {
            for (t in activeTransfers.values) {
                val snap = buildTransferSnapshot(t, lang, t.exportedFiles.toList())
                activeSnaps.add(snap)
                if (isTerminalTransferStatus(snap.status) && t.terminalNotified.compareAndSet(false, true)) {
                    historyBuffer.recordTerminal(snap)
                    newlyTerminated.add(snap)
                }
            }
            combined = historyBuffer.combine(activeSnaps)
        }
        _transfers.value = combined
        for (snap in newlyTerminated) {
            config.onTerminalTransfer?.invoke(snap)
        }
    }

    companion object {
        const val REASON_DISK_FULL: String = "disk_full"
        const val REASON_USER_REJECTED: String = "user"
        const val REASON_CANCEL_USER: String = "user"
        const val REASON_TIMEOUT: String = "timeout"
        const val REASON_ERROR: String = "error"
        private const val MS_PER_SEC: Long = 1000L
    }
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
    val fIdx = st.currentFileIndex
    val session = transfer.stagingSession
    if (session == null || session.fileIndex != fIdx) {
        receiver.prepareAndRequestFileLocked(transfer, fIdx)
        return
    }
    st.resumeSeq += 1L
    val bfBase64 = session.bitfield.toBase64()
    setNote(transfer, TransferNoteKey.RECEIVING)
    publish()
    try {
        controlLink.sendControl(peerDeviceId, Resume(st.transferId, fIdx, st.resumeSeq, bfBase64))
        receiver.maybeClientOpenDataForReceive(transfer, fIdx, st.resumeSeq)
    } catch (e: CancellationException) {
        throw e
    } catch (_: Exception) {
        st.transitionTo(TransferStatus.RECONNECTING)
        setNote(transfer, TransferNoteKey.RECONNECTING)
        publish()
    }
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
