package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Accept
import io.github.tungkernel.teleport.core.Bitfield
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Cancel
import io.github.tungkernel.teleport.core.Complete
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Filenames
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.Offer
import io.github.tungkernel.teleport.core.Reject
import io.github.tungkernel.teleport.core.Resume
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.TransferFileState
import io.github.tungkernel.teleport.core.TransferSessionState
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.Verified
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.net.SocketBinder
import io.github.tungkernel.teleport.net.TeleportConnection
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.PrivateKeyWrapper
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.withLock
import java.io.File
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

/** Ảnh chụp trạng thái một lượt truyền phục vụ tầng UI và dịch vụ nền. */
data class TransferSnapshot(
    val transferId: String,
    val peerDeviceId: String,
    val peerName: String,
    val direction: Direction,
    val status: TransferStatus,
    val statusMessage: String,
    val completedBytes: Long,
    val totalBytes: Long,
    val currentFileIndex: Int,
    val totalFiles: Int,
    val currentFileName: String,
    val exportedFiles: List<ExportedFile> = emptyList(),
    val failureDetail: TransferFailureDetail? = null,
)

/** Cầu nối gửi message điều khiển và truy vấn thông tin peer đang kết nối cho [TransferEngine]. */
interface ControlLinkProvider {
    suspend fun sendControl(
        peerDeviceId: String,
        message: WireMessage,
    )

    fun currentPeerEndpoint(peerDeviceId: String): ConnectedPeerEndpoint?
}

/** Đầu nối peer hiện tại của kết nối điều khiển (IP, cổng, chứng chỉ và chiều kết nối). */
data class ConnectedPeerEndpoint(
    val peerDeviceId: String,
    val peerName: String,
    val address: String,
    val port: Int,
    val peerCert: PeerCert,
    val controlIsServer: Boolean,
)

/** Tập cấu hình phụ thuộc để khởi tạo [TransferEngine]. */
data class TransferEngineConfig(
    val identity: Identity,
    val keyWrapper: PrivateKeyWrapper,
    val localHelloProvider: () -> Hello,
    val stagingRoot: File,
    val exporterProvider: () -> ReceiveExporter,
    val diskExecutor: DiskExecutor,
    val controlLink: ControlLinkProvider,
    val settingsProvider: () -> AppSettings,
    val socketBinder: SocketBinder,
    val wakeGuard: TransferWakeGuard = NoOpWakeGuard,
)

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
    private val controlEvents = Channel<QueuedControlEvent>(Channel.UNLIMITED)
    private val _transfers = MutableStateFlow<List<TransferSnapshot>>(emptyList())
    val transfers: StateFlow<List<TransferSnapshot>> = _transfers.asStateFlow()

    @Volatile
    internal var beforeVerifyHook: (suspend (transferId: String, fileIndex: Int, partFile: File) -> Unit)? = null

    private val sender =
        TransferSender(
            config = config,
            scope = scope,
            onProgress = { transfer, note ->
                transfer.statusNote = note
                publishSnapshots()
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
                        note: String?,
                    ) {
                        if (note != null) {
                            transfer.statusNote = note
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
                        note: String,
                    ) {
                        this@TransferEngine.cancelLocked(transfer, reason, note)
                    }

                    override suspend fun finalizeResources(transfer: ActiveTransfer) {
                        this@TransferEngine.finalizeResources(transfer)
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

    /** Dọn dữ liệu `.part`/`.state` và bản ghi xuất dở từ phiên chạy trước bị tắt đột ngột. */
    suspend fun startupCleanup() {
        diskExecutor.submit {
            cleanupStaleTransferDirs(stagingRoot)
            exporterProvider().cleanupOrphaned()
        }
    }

    /** Khởi tạo lượt gửi tệp từ nguồn [sources] tới thiết bị tin cậy [peerDeviceId]. */
    suspend fun sendFiles(
        peerDeviceId: String,
        peerName: String,
        sources: List<SendFileSource>,
    ): String {
        require(sources.isNotEmpty()) { "Cần ít nhất một tệp để gửi" }
        require(sources.size <= MessageRules.MAX_OFFER_FILES) {
            "Vượt quá giới hạn ${MessageRules.MAX_OFFER_FILES} tệp mỗi lượt"
        }
        val cleanedPaths = Filenames.dedupeOfferPaths(sources.map { it.relPath })
        val entries =
            sources.mapIndexed { idx, src ->
                FileEntry(
                    name = src.name,
                    size = src.size,
                    mtime = src.mtimeSec,
                    relPath = cleanedPaths[idx],
                    isDir = src.isDir,
                )
            }
        val transferId = UUID.randomUUID().toString().replace("-", "")
        val fileStates = buildFileStates(entries, cleanedPaths)
        val state =
            TransferSessionState(
                transferId = transferId,
                peerDeviceId = peerDeviceId,
                direction = Direction.SEND,
                files = fileStates,
                status = TransferStatus.WAITING,
            )
        val transfer = ActiveTransfer(state = state, peerName = peerName, sendSources = sources, exporter = null)
        activeTransfers[transferId] = transfer
        wakeGuard.acquire()
        publishSnapshots()
        try {
            controlLink.sendControl(
                peerDeviceId,
                Offer(transferId = transferId, blockSize = Blocks.BLOCK_SIZE, files = entries),
            )
        } catch (e: Throwable) {
            transfer.stateMutex.withLock {
                if (transfer.state.status != TransferStatus.CANCELLED) {
                    transfer.state.transitionTo(TransferStatus.FAILED)
                }
                transfer.statusNote = NOTE_SEND_FAILED
                finalizeResources(transfer)
            }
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
        transfer.stateMutex.withLock {
            if (transfer.state.direction != Direction.RECEIVE || transfer.state.status != TransferStatus.WAITING) {
                return
            }
            val exporter = transfer.exporter ?: exporterProvider()
            val promisedBytes = transfer.state.totalBytes
            val stagingFree = SpaceChecker.freeBytesOf(stagingRoot)
            val exportFree = exporter.availableBytes()
            if (!SpaceChecker.hasEnoughSpace(promisedBytes, stagingFree, exportFree)) {
                val needed = SpaceChecker.requiredBytesForReceive(promisedBytes)
                rejectLocked(transfer, REASON_DISK_FULL, needed, exportFree)
                return
            }
            transfer.state.transitionTo(TransferStatus.TRANSFERRING)
            transfer.statusNote = NOTE_PREPARING
            publishSnapshots()
            controlLink.sendControl(transfer.state.peerDeviceId, Accept(transferId))
            receiver.prepareAndRequestFileLocked(transfer, 0)
        }
    }

    /** Từ chối lời mời nhận tệp. */
    suspend fun rejectTransfer(
        transferId: String,
        reason: String = REASON_USER_REJECTED,
        needed: Long? = null,
        available: Long? = null,
    ) {
        val transfer = activeTransfers[transferId] ?: return
        transfer.stateMutex.withLock {
            rejectLocked(transfer, reason, needed, available)
        }
    }

    /** Hủy toàn bộ lượt truyền chưa kết thúc của [peerDeviceId] (dùng khi hủy ghép đôi). */
    suspend fun cancelTransfersForPeer(peerDeviceId: String) {
        var changed = false
        for (transfer in activeTransfers.values) {
            if (transfer.state.peerDeviceId != peerDeviceId) {
                continue
            }
            transfer.stateMutex.withLock {
                val status = transfer.state.status
                val isTerminal =
                    status == TransferStatus.COMPLETED ||
                        status == TransferStatus.CANCELLED ||
                        status == TransferStatus.FAILED ||
                        status == TransferStatus.REJECTED
                if (!isTerminal) {
                    transfer.state.transitionTo(TransferStatus.CANCELLED)
                    transfer.statusNote = NOTE_CANCELLED
                    finalizeResources(transfer)
                    changed = true
                }
            }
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
        transfer.stateMutex.withLock {
            cancelLocked(transfer, reason, NOTE_CANCELLED)
        }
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
                        transfer.statusNote = NOTE_RECONNECTING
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

    /** Dọn sạch mọi lượt truyền và giải phóng `WakeGuard`. */
    suspend fun shutdown() {
        controlEvents.close()
        for (t in activeTransfers.values) {
            finalizeResources(t)
        }
        scope.cancel()
        diskExecutor.settle()
    }

    private fun buildFileStates(
        entries: List<FileEntry>,
        cleanedPaths: List<String>,
    ): List<TransferFileState> =
        entries.mapIndexed { idx, entry ->
            val count = Blocks.blockCount(entry.size)
            TransferFileState(
                index = idx,
                entry = entry,
                sanitizedRelPath = cleanedPaths[idx],
                blockCount = count,
                bitfield = Bitfield(count),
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
        st.transitionTo(TransferStatus.TRANSFERRING)
        if (st.direction == Direction.RECEIVE) {
            st.resumeSeq += 1L
            val fIdx = st.currentFileIndex
            val session = transfer.stagingSession
            val bfBase64 = session?.bitfield?.toBase64() ?: st.files[fIdx].bitfield.toBase64()
            transfer.statusNote = NOTE_RECEIVING
            publishSnapshots()
            controlLink.sendControl(peerDeviceId, Resume(st.transferId, fIdx, st.resumeSeq, bfBase64))
            receiver.maybeClientOpenDataForReceive(transfer, fIdx, st.resumeSeq)
        } else {
            transfer.statusNote = NOTE_WAITING_RESUME
            publishSnapshots()
        }
    }

    private suspend fun rejectLocked(
        transfer: ActiveTransfer,
        reason: String,
        needed: Long?,
        available: Long?,
    ) {
        val status = transfer.state.status
        val isTerminal =
            status == TransferStatus.COMPLETED ||
                status == TransferStatus.CANCELLED ||
                status == TransferStatus.REJECTED
        if (isTerminal) {
            return
        }
        transfer.state.transitionTo(TransferStatus.REJECTED)
        transfer.statusNote = if (reason == REASON_DISK_FULL) NOTE_DISK_FULL else NOTE_REJECTED
        publishSnapshots()
        controlLink.sendControl(
            transfer.state.peerDeviceId,
            Reject(transferId = transfer.state.transferId, reason = reason, needed = needed, available = available),
        )
        finalizeResources(transfer)
    }

    private suspend fun cancelLocked(
        transfer: ActiveTransfer,
        reason: String,
        note: String,
    ) {
        val status = transfer.state.status
        val isTerminal =
            status == TransferStatus.COMPLETED ||
                status == TransferStatus.CANCELLED ||
                status == TransferStatus.FAILED
        if (isTerminal) {
            return
        }
        transfer.state.transitionTo(TransferStatus.CANCELLED)
        transfer.statusNote = note
        publishSnapshots()
        runCatching {
            controlLink.sendControl(
                transfer.state.peerDeviceId,
                Cancel(transferId = transfer.state.transferId, reason = reason),
            )
        }
        finalizeResources(transfer)
    }

    private suspend fun handleIncomingOffer(
        peerDeviceId: String,
        peerName: String,
        offer: Offer,
    ) {
        val exporter = exporterProvider()
        val entries = offer.files
        val paths = Filenames.dedupeOfferPaths(entries.map { it.relPath.ifBlank { it.name } })
        val state =
            TransferSessionState(
                transferId = offer.transferId,
                peerDeviceId = peerDeviceId,
                direction = Direction.RECEIVE,
                files = buildFileStates(entries, paths),
                status = TransferStatus.WAITING,
            )
        val promisedBytes = state.totalBytes
        val stagingFree = SpaceChecker.freeBytesOf(stagingRoot)
        val exportFree = exporter.availableBytes()
        if (!SpaceChecker.hasEnoughSpace(promisedBytes, stagingFree, exportFree)) {
            val needed = SpaceChecker.requiredBytesForReceive(promisedBytes)
            controlLink.sendControl(
                peerDeviceId,
                Reject(offer.transferId, REASON_DISK_FULL, needed = needed, available = exportFree),
            )
            return
        }
        val transfer =
            ActiveTransfer(
                state = state,
                peerName = peerName,
                sendSources = emptyList(),
                exporter = exporter,
                statusNote = NOTE_WAITING_ACCEPT,
            )
        activeTransfers[offer.transferId] = transfer
        wakeGuard.acquire()
        publishSnapshots()
        if (settingsProvider().autoAccept) {
            acceptTransfer(offer.transferId)
        }
    }

    private suspend fun handleIncomingAccept(msg: Accept) {
        val transfer = activeTransfers[msg.transferId] ?: return
        transfer.stateMutex.withLock {
            if (transfer.state.direction == Direction.SEND && transfer.state.status == TransferStatus.WAITING) {
                transfer.state.transitionTo(TransferStatus.TRANSFERRING)
                transfer.statusNote = NOTE_SENDING
                publishSnapshots()
            }
        }
    }

    private suspend fun handleIncomingReject(msg: Reject) {
        val transfer = activeTransfers[msg.transferId] ?: return
        transfer.stateMutex.withLock {
            if (transfer.state.status == TransferStatus.WAITING) {
                transfer.state.transitionTo(TransferStatus.REJECTED)
                transfer.statusNote = if (msg.reason == REASON_DISK_FULL) NOTE_PEER_DISK_FULL else NOTE_REJECTED
                publishSnapshots()
                finalizeResources(transfer)
            }
        }
    }

    private suspend fun handleIncomingCancel(msg: Cancel) {
        val transfer = activeTransfers[msg.transferId] ?: return
        transfer.stateMutex.withLock {
            val status = transfer.state.status
            val isTerminal =
                status == TransferStatus.COMPLETED ||
                    status == TransferStatus.CANCELLED ||
                    status == TransferStatus.FAILED
            if (!isTerminal) {
                transfer.state.transitionTo(TransferStatus.CANCELLED)
                transfer.statusNote = NOTE_PEER_CANCELLED
                publishSnapshots()
                finalizeResources(transfer)
            }
        }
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
                st.transitionTo(TransferStatus.TRANSFERRING)
            }
            if (st.status != TransferStatus.TRANSFERRING) {
                return
            }
            st.currentFileIndex = resume.fileIndex
            st.resumeSeq = resume.seq
            val fileState = st.files[resume.fileIndex]
            val bf = Bitfield.fromBase64(resume.bitfield, fileState.blockCount)
            transfer.updateLatestResume(resume)
            missing = bf.missing()
        }
        if (missing.isEmpty()) {
            sender.sendCompleteForFile(transfer, resume.fileIndex)
            return
        }
        val endpoint = controlLink.currentPeerEndpoint(peerDeviceId) ?: return
        if (!endpoint.controlIsServer) {
            sender.launchClientSendDataJob(transfer, endpoint, resume.fileIndex, resume.seq, missing)
        }
    }

    private suspend fun handleIncomingComplete(msg: Complete) {
        val transfer = activeTransfers[msg.transferId] ?: return
        transfer.stateMutex.withLock {
            if (transfer.state.direction != Direction.RECEIVE || msg.fileIndex != transfer.state.currentFileIndex) {
                return
            }
            transfer.pendingCompleteRoot = msg.merkleRoot
            receiver.tryCompleteIfReadyLocked(transfer, msg.fileIndex)
        }
    }

    private suspend fun handleIncomingVerified(
        peerDeviceId: String,
        verified: Verified,
    ) {
        val transfer = activeTransfers[verified.transferId] ?: return
        transfer.stateMutex.withLock {
            if (transfer.state.direction != Direction.SEND || transfer.state.peerDeviceId != peerDeviceId) {
                return
            }
            val fState = transfer.state.files.getOrNull(verified.fileIndex) ?: return
            fState.verified = true
            if (transfer.state.files.all { it.verified }) {
                transfer.state.transitionTo(TransferStatus.COMPLETED)
                transfer.statusNote = NOTE_COMPLETED
                publishSnapshots()
                finalizeResources(transfer)
            } else {
                transfer.sendSources.getOrNull(verified.fileIndex)?.let { doneSrc ->
                    diskExecutor.submit { runCatching { doneSrc.close() } }
                }
                publishSnapshots()
            }
        }
    }

    private suspend fun finalizeResources(transfer: ActiveTransfer) {
        transfer.dataJob?.cancel()
        transfer.activeDataConn?.abort()
        transfer.activeDataConn = null
        val session = transfer.stagingSession
        transfer.stagingSession = null
        if (session != null) {
            diskExecutor.submit {
                session.deleteTempFiles()
                if (session.transferDir.exists()) {
                    session.transferDir.deleteRecursively()
                }
            }
        }
        if (transfer.sendSources.isNotEmpty()) {
            diskExecutor.submit {
                for (src in transfer.sendSources) {
                    runCatching { src.close() }
                }
            }
        }
        if (transfer.releasedGuard.compareAndSet(false, true)) {
            wakeGuard.release()
        }
        transfer.sentBlockDigests.clear()
    }

    private fun publishSnapshots() {
        val list =
            activeTransfers.values.map { t ->
                val st = t.state
                val idx = st.currentFileIndex.coerceIn(0, (st.files.size - 1).coerceAtLeast(0))
                val curName = st.files.getOrNull(idx)?.sanitizedRelPath ?: ""
                val exportedCopy = synchronized(snapshotLock) { t.exportedFiles.toList() }
                TransferSnapshot(
                    transferId = st.transferId,
                    peerDeviceId = st.peerDeviceId,
                    peerName = t.peerName,
                    direction = st.direction,
                    status = st.status,
                    statusMessage = t.statusNote,
                    completedBytes = st.completedBytes(),
                    totalBytes = st.totalBytes,
                    currentFileIndex = st.currentFileIndex,
                    totalFiles = st.files.size,
                    currentFileName = curName,
                    exportedFiles = exportedCopy,
                    failureDetail = st.failureDetail,
                )
            }
        _transfers.value = list
    }

    companion object {
        const val STATUS_SAVING_FILES: String = "Đang lưu tệp..."
        const val REASON_DISK_FULL: String = "disk_full"
        const val REASON_USER_REJECTED: String = "user"
        const val REASON_CANCEL_USER: String = "user"
        const val REASON_ERROR: String = "error"

        private const val NOTE_PREPARING = "Đang chuẩn bị nhận..."
        private const val NOTE_WAITING_ACCEPT = "Đang chờ chấp nhận..."
        private const val NOTE_SENDING = "Đang gửi tệp..."
        private const val NOTE_RECEIVING = "Đang nhận tệp..."
        private const val NOTE_WAITING_RESUME = "Đang chờ bên nhận nối lại..."
        private const val NOTE_RECONNECTING = "Đang nối lại..."
        private const val NOTE_COMPLETED = "Đã hoàn tất"
        private const val NOTE_REJECTED = "Đã từ chối"
        private const val NOTE_DISK_FULL = "Không đủ chỗ trống để lưu tệp an toàn"
        private const val NOTE_PEER_DISK_FULL = "Máy nhận không đủ chỗ trống"
        private const val NOTE_CANCELLED = "Đã hủy"
        private const val NOTE_PEER_CANCELLED = "Máy kia đã hủy"
        private const val NOTE_SEND_FAILED = "Không gửi được lời mời truyền tệp"
    }
}
