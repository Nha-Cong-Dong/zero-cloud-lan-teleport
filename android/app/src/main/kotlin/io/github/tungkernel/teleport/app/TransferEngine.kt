package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Accept
import io.github.tungkernel.teleport.core.Bitfield
import io.github.tungkernel.teleport.core.BlockHeader
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Cancel
import io.github.tungkernel.teleport.core.Complete
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Filenames
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.Merkle
import io.github.tungkernel.teleport.core.MerkleStream
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.Offer
import io.github.tungkernel.teleport.core.Reject
import io.github.tungkernel.teleport.core.Resume
import io.github.tungkernel.teleport.core.TokenBucket
import io.github.tungkernel.teleport.core.TransferConstants
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.TransferFileState
import io.github.tungkernel.teleport.core.TransferSessionState
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.Verified
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.core.toHexLower
import io.github.tungkernel.teleport.net.ConnectionLostError
import io.github.tungkernel.teleport.net.SocketBinder
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.net.TeleportConnection
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.PrivateKeyWrapper
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean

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
    private val identity: Identity = config.identity
    private val keyWrapper: PrivateKeyWrapper = config.keyWrapper
    private val localHelloProvider: () -> Hello = config.localHelloProvider
    private val stagingRoot: File = config.stagingRoot
    private val exporterProvider: () -> ReceiveExporter = config.exporterProvider
    private val diskExecutor: DiskExecutor = config.diskExecutor
    private val controlLink: ControlLinkProvider = config.controlLink
    private val settingsProvider: () -> AppSettings = config.settingsProvider
    private val socketBinder: SocketBinder = config.socketBinder
    private val wakeGuard: TransferWakeGuard = config.wakeGuard
    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private val snapshotLock = Any()
    private val activeTransfers = ConcurrentHashMap<String, ActiveTransfer>()
    private val controlEvents = Channel<QueuedControlEvent>(Channel.UNLIMITED)
    private val _transfers = MutableStateFlow<List<TransferSnapshot>>(emptyList())
    val transfers: StateFlow<List<TransferSnapshot>> = _transfers.asStateFlow()

    @Volatile
    internal var beforeVerifyHook: (suspend (transferId: String, fileIndex: Int, partFile: File) -> Unit)? = null

    init {
        scope.launch {
            for (ev in controlEvents) {
                dispatchControlEvent(ev)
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
        val fileStates =
            entries.mapIndexed { idx, entry ->
                val count = Blocks.blockCount(entry.size)
                TransferFileState(
                    index = idx,
                    entry = entry,
                    sanitizedRelPath = entry.relPath,
                    blockCount = count,
                    bitfield = Bitfield(count),
                )
            }
        val state =
            TransferSessionState(
                transferId = transferId,
                peerDeviceId = peerDeviceId,
                direction = Direction.SEND,
                files = fileStates,
                status = TransferStatus.WAITING,
            )
        val transfer =
            ActiveTransfer(
                state = state,
                peerName = peerName,
                sendSources = sources,
                exporter = null,
            )
        activeTransfers[transferId] = transfer
        wakeGuard.acquire()
        publishSnapshots()
        controlLink.sendControl(
            peerDeviceId,
            Offer(transferId = transferId, blockSize = Blocks.BLOCK_SIZE, files = entries),
        )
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
            prepareAndRequestFileLocked(transfer, 0)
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
            receiveBlocksOnConnection(transfer, conn, opening)
        } else {
            servePendingResumeOnServerDataConn(transfer, conn, opening)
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
            maybeClientOpenDataForReceive(transfer, fIdx, st.resumeSeq)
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
        val fileStates =
            entries.mapIndexed { idx, entry ->
                val count = Blocks.blockCount(entry.size)
                TransferFileState(
                    index = idx,
                    entry = entry,
                    sanitizedRelPath = paths[idx],
                    blockCount = count,
                    bitfield = Bitfield(count),
                )
            }
        val state =
            TransferSessionState(
                transferId = offer.transferId,
                peerDeviceId = peerDeviceId,
                direction = Direction.RECEIVE,
                files = fileStates,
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
            sendCompleteForFile(transfer, resume.fileIndex)
            return
        }
        val endpoint = controlLink.currentPeerEndpoint(peerDeviceId) ?: return
        if (!endpoint.controlIsServer) {
            launchClientSendDataJob(transfer, endpoint, resume.fileIndex, resume.seq, missing)
        }
    }

    private fun launchClientSendDataJob(
        transfer: ActiveTransfer,
        endpoint: ConnectedPeerEndpoint,
        fileIndex: Int,
        seq: Long,
        missing: List<Int>,
    ) {
        transfer.dataJob?.cancel()
        transfer.activeDataConn?.abort()
        transfer.dataJob =
            scope.launch {
                val conn = openDataWithFallback(transfer, endpoint, fileIndex, seq) ?: return@launch
                transfer.activeDataConn = conn
                try {
                    streamBlocksToPeer(transfer, conn, fileIndex, missing)
                    sendCompleteForFile(transfer, fileIndex)
                } catch (_: CancellationException) {
                    conn.abort()
                } catch (_: Exception) {
                    conn.abort()
                } finally {
                    conn.close()
                    if (transfer.activeDataConn === conn) {
                        transfer.activeDataConn = null
                    }
                }
            }
    }

    private suspend fun openDataWithFallback(
        transfer: ActiveTransfer,
        endpoint: ConnectedPeerEndpoint,
        fileIndex: Int,
        seq: Long,
    ): TeleportConnection? =
        try {
            TeleportClient.openData(
                address = endpoint.address,
                port = endpoint.port,
                identity = identity,
                keyWrapper = keyWrapper,
                hello = localHelloProvider(),
                expectedServerCert = endpoint.peerCert,
                opening = DataOpen(transfer.state.transferId, fileIndex, seq),
                socketBinder = socketBinder,
            )
        } catch (_: Exception) {
            null
        }

    private suspend fun servePendingResumeOnServerDataConn(
        transfer: ActiveTransfer,
        conn: TeleportConnection,
        opening: DataOpen,
    ) {
        val resume = awaitMatchingResume(transfer, opening.fileIndex, opening.resumeSeq)
        if (resume == null) {
            conn.abort()
            return
        }
        transfer.activeDataConn?.abort()
        transfer.activeDataConn = conn
        val fileState = transfer.state.files[opening.fileIndex]
        val bf = Bitfield.fromBase64(resume.bitfield, fileState.blockCount)
        val missing = bf.missing()
        try {
            streamBlocksToPeer(transfer, conn, opening.fileIndex, missing)
            sendCompleteForFile(transfer, opening.fileIndex)
        } catch (e: CancellationException) {
            conn.abort()
            throw e
        } catch (_: Exception) {
            conn.abort()
        } finally {
            conn.close()
            if (transfer.activeDataConn === conn) {
                transfer.activeDataConn = null
            }
        }
    }

    private suspend fun awaitMatchingResume(
        transfer: ActiveTransfer,
        fileIndex: Int,
        resumeSeq: Long,
    ): Resume? =
        withTimeoutOrNull(DATA_OPEN_WAIT_MS) {
            var resolved: Resume? = null
            var stale = false
            while (resolved == null && !stale) {
                val cur = transfer.latestResume
                if (cur != null && cur.fileIndex == fileIndex && cur.seq == resumeSeq) {
                    resolved = cur
                } else if (cur != null && cur.seq > resumeSeq) {
                    stale = true
                } else {
                    transfer.nextResumeWaiter().await()
                }
            }
            resolved
        }

    private suspend fun streamBlocksToPeer(
        transfer: ActiveTransfer,
        conn: TeleportConnection,
        fileIndex: Int,
        missing: List<Int>,
    ) {
        val src = transfer.sendSources[fileIndex]
        val fileState = transfer.state.files[fileIndex]
        val md = MessageDigest.getInstance("SHA-256")
        val limit = settingsProvider().speedLimitBytesPerSec
        val bucket = if (limit > 0L) TokenBucket(rate = limit.toDouble()) else null
        for (idx in missing) {
            val payload = diskExecutor.submit { src.readBlock(idx, Blocks.BLOCK_SIZE) }
            val digest = md.digest(payload)
            val header = BlockHeader(index = idx.toLong(), length = payload.size, sha256 = digest)
            conn.writeBlock(header, payload) { chunkBytes ->
                applyRateLimit(bucket, chunkBytes)
            }
            fileState.bitfield.set(idx)
            transfer.statusNote = NOTE_SENDING
            publishSnapshots()
        }
    }

    private suspend fun applyRateLimit(
        bucket: TokenBucket?,
        chunkBytes: Int,
    ) {
        if (bucket == null || chunkBytes <= 0) {
            return
        }
        val now = System.nanoTime().toDouble() / NANOS_PER_SEC
        val delaySec = bucket.delay(chunkBytes.toLong(), now)
        if (delaySec > 0.0) {
            delay((delaySec * MILLIS_PER_SEC).toLong())
        }
        val after = System.nanoTime().toDouble() / NANOS_PER_SEC
        bucket.take(chunkBytes.toLong(), after)
    }

    private suspend fun sendCompleteForFile(
        transfer: ActiveTransfer,
        fileIndex: Int,
    ) {
        val src = transfer.sendSources[fileIndex]
        val rootHex =
            if (src.isDir || src.size == 0L) {
                Merkle.EMPTY_ROOT.toHexLower()
            } else {
                computeSourceMerkleRootHex(src)
            }
        transfer.state.files[fileIndex].verified = false
        controlLink.sendControl(
            transfer.state.peerDeviceId,
            Complete(transfer.state.transferId, fileIndex, rootHex),
        )
    }

    private suspend fun computeSourceMerkleRootHex(src: SendFileSource): String =
        diskExecutor.submit {
            val count = Blocks.blockCount(src.size)
            val md = MessageDigest.getInstance("SHA-256")
            val stream = MerkleStream()
            for (i in 0 until count) {
                val block = src.readBlock(i, Blocks.BLOCK_SIZE)
                stream.feed(md.digest(block))
            }
            stream.root().toHexLower()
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
                publishSnapshots()
            }
        }
    }

    private suspend fun prepareAndRequestFileLocked(
        transfer: ActiveTransfer,
        fileIndex: Int,
    ) {
        val st = transfer.state
        val fState = st.files[fileIndex]
        st.currentFileIndex = fileIndex
        st.resumeSeq += 1L
        val session =
            StagingFileSession(
                transferDir = File(stagingRoot, st.transferId),
                transferId = st.transferId,
                fileIndex = fileIndex,
                fileSize = fState.entry.size,
                relPath = fState.sanitizedRelPath,
                isDir = fState.entry.isDir,
            )
        diskExecutor.submit { session.openOrResume() }
        transfer.stagingSession = session
        syncBitfieldSnapshot(fState, session.bitfield)
        transfer.statusNote = NOTE_RECEIVING
        publishSnapshots()
        val seq = st.resumeSeq
        controlLink.sendControl(
            st.peerDeviceId,
            Resume(st.transferId, fileIndex, seq, session.bitfield.toBase64()),
        )
        if (!fState.entry.isDir && !session.bitfield.allSet()) {
            maybeClientOpenDataForReceive(transfer, fileIndex, seq)
        }
    }

    private fun maybeClientOpenDataForReceive(
        transfer: ActiveTransfer,
        fileIndex: Int,
        seq: Long,
    ) {
        val endpoint = controlLink.currentPeerEndpoint(transfer.state.peerDeviceId) ?: return
        if (endpoint.controlIsServer) {
            return
        }
        transfer.dataJob?.cancel()
        transfer.activeDataConn?.abort()
        transfer.dataJob =
            scope.launch {
                val conn = openDataWithFallback(transfer, endpoint, fileIndex, seq) ?: return@launch
                receiveBlocksOnConnection(
                    transfer,
                    conn,
                    DataOpen(transfer.state.transferId, fileIndex, seq),
                )
            }
    }

    private suspend fun receiveBlocksOnConnection(
        transfer: ActiveTransfer,
        conn: TeleportConnection,
        opening: DataOpen,
    ) {
        val session = transfer.stagingSession
        val st = transfer.state
        if (session == null || opening.fileIndex != st.currentFileIndex || opening.resumeSeq != st.resumeSeq) {
            conn.abort()
            return
        }
        transfer.activeDataConn = conn
        val md = MessageDigest.getInstance("SHA-256")
        try {
            var keepReading = true
            while (keepReading) {
                val pair = conn.readBlock() ?: break
                keepReading =
                    processReceivedBlock(
                        transfer = transfer,
                        conn = conn,
                        session = session,
                        fileIndex = opening.fileIndex,
                        header = pair.first,
                        payload = pair.second,
                        md = md,
                    )
            }
            if (keepReading) {
                diskExecutor.submit { session.flushPendingSync() }
                transfer.stateMutex.withLock {
                    if (session.bitfield.allSet()) {
                        tryCompleteIfReadyLocked(transfer, opening.fileIndex)
                    } else if (st.status == TransferStatus.TRANSFERRING &&
                        controlLink.currentPeerEndpoint(st.peerDeviceId) != null
                    ) {
                        reRequestAfterInterruptionLocked(transfer)
                    }
                }
            }
        } catch (_: ConnectionLostError) {
            conn.abort()
            diskExecutor.submit { session.flushPendingSync() }
        } finally {
            conn.close()
            if (transfer.activeDataConn === conn) {
                transfer.activeDataConn = null
            }
        }
    }

    private suspend fun processReceivedBlock(
        transfer: ActiveTransfer,
        conn: TeleportConnection,
        session: StagingFileSession,
        fileIndex: Int,
        header: BlockHeader,
        payload: ByteArray,
        md: MessageDigest,
    ): Boolean {
        val st = transfer.state
        val idx = header.index.toInt()
        val expectedLen =
            if (idx in 0 until session.blockCount) Blocks.blockLength(session.fileSize, idx) else -1
        if (header.length != expectedLen || !md.digest(payload).contentEquals(header.sha256)) {
            transfer.stateMutex.withLock {
                st.consecutiveBadBlocks += 1
                conn.abort()
                if (st.consecutiveBadBlocks > TransferConstants.MAX_BAD_BLOCKS) {
                    st.failureDetail = TransferFailureDetail.CORRUPT_BLOCKS
                    cancelLocked(transfer, REASON_ERROR, NOTE_VERIFY_FAILED)
                } else {
                    reRequestAfterInterruptionLocked(transfer)
                }
            }
            return false
        }
        st.consecutiveBadBlocks = 0
        diskExecutor.submit { session.writeVerifiedBlock(idx, payload, header.sha256) }
        syncBitfieldSnapshot(st.files[fileIndex], session.bitfield)
        publishSnapshots()
        return true
    }

    private suspend fun handleIncomingComplete(msg: Complete) {
        val transfer = activeTransfers[msg.transferId] ?: return
        transfer.stateMutex.withLock {
            if (transfer.state.direction != Direction.RECEIVE || msg.fileIndex != transfer.state.currentFileIndex) {
                return
            }
            transfer.pendingCompleteRoot = msg.merkleRoot
            tryCompleteIfReadyLocked(transfer, msg.fileIndex)
        }
    }

    private suspend fun tryCompleteIfReadyLocked(
        transfer: ActiveTransfer,
        fileIndex: Int,
    ) {
        val st = transfer.state
        val expectedRoot = transfer.pendingCompleteRoot ?: return
        val session = transfer.stagingSession ?: return
        val wrongFile = fileIndex != st.currentFileIndex || !session.bitfield.allSet()
        if (wrongFile || st.status != TransferStatus.TRANSFERRING) {
            return
        }
        st.transitionTo(TransferStatus.VERIFYING)
        transfer.statusNote = NOTE_VERIFYING
        publishSnapshots()

        beforeVerifyHook?.invoke(st.transferId, fileIndex, session.partFile)
        val outcome = diskExecutor.submit { session.verifyOnDisk(expectedRoot) }
        when (outcome) {
            is DiskVerifyOutcome.Valid -> exportAndAdvanceLocked(transfer, session, fileIndex)
            is DiskVerifyOutcome.BadBlocks, DiskVerifyOutcome.RootMismatch ->
                handleVerificationMismatchLocked(transfer, session, fileIndex)
        }
    }

    private suspend fun handleVerificationMismatchLocked(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        fileIndex: Int,
    ) {
        val st = transfer.state
        transfer.verifyFailures += 1
        transfer.pendingCompleteRoot = null
        syncBitfieldSnapshot(st.files[fileIndex], session.bitfield)
        if (transfer.verifyFailures > TransferConstants.MAX_VERIFY_FAILURES) {
            st.failureDetail = TransferFailureDetail.VERIFY_FAILED
            st.transitionTo(TransferStatus.FAILED)
            transfer.statusNote = NOTE_VERIFY_FAILED
            publishSnapshots()
            runCatching {
                controlLink.sendControl(st.peerDeviceId, Cancel(st.transferId, REASON_ERROR))
            }
            finalizeResources(transfer)
            return
        }
        st.transitionTo(TransferStatus.TRANSFERRING)
        st.resumeSeq += 1L
        val seq = st.resumeSeq
        transfer.statusNote = NOTE_RETRYING_BAD_BLOCKS
        publishSnapshots()
        controlLink.sendControl(st.peerDeviceId, Resume(st.transferId, fileIndex, seq, session.bitfield.toBase64()))
        maybeClientOpenDataForReceive(transfer, fileIndex, seq)
    }

    private suspend fun exportAndAdvanceLocked(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        fileIndex: Int,
    ) {
        val st = transfer.state
        val fState = st.files[fileIndex]
        val exporter = transfer.exporter ?: exporterProvider()
        st.transitionTo(TransferStatus.SAVING)
        transfer.statusNote = STATUS_SAVING_FILES
        publishSnapshots()

        val exported =
            diskExecutor.submit {
                session.closeHandles()
                val res = exporter.exportFile(session.partFile, session.relPath, session.isDir, null)
                session.deleteTempFiles()
                res
            }
        synchronized(snapshotLock) {
            transfer.exportedFiles.add(exported)
        }
        fState.verified = true
        transfer.pendingCompleteRoot = null
        transfer.verifyFailures = 0
        controlLink.sendControl(st.peerDeviceId, Verified(st.transferId, fileIndex))

        val nextIndex = fileIndex + 1
        if (nextIndex < st.files.size) {
            st.transitionTo(TransferStatus.TRANSFERRING)
            prepareAndRequestFileLocked(transfer, nextIndex)
        } else {
            st.transitionTo(TransferStatus.COMPLETED)
            transfer.statusNote = NOTE_COMPLETED
            publishSnapshots()
            finalizeResources(transfer)
        }
    }

    private suspend fun reRequestAfterInterruptionLocked(transfer: ActiveTransfer) {
        val st = transfer.state
        val session = transfer.stagingSession ?: return
        diskExecutor.submit { session.flushPendingSync() }
        st.resumeSeq += 1L
        val fIdx = st.currentFileIndex
        syncBitfieldSnapshot(st.files[fIdx], session.bitfield)
        publishSnapshots()
        controlLink.sendControl(
            st.peerDeviceId,
            Resume(st.transferId, fIdx, st.resumeSeq, session.bitfield.toBase64()),
        )
        maybeClientOpenDataForReceive(transfer, fIdx, st.resumeSeq)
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
        if (transfer.releasedGuard.compareAndSet(false, true)) {
            wakeGuard.release()
        }
    }

    private fun syncBitfieldSnapshot(
        fState: TransferFileState,
        source: Bitfield,
    ) {
        for (i in 0 until fState.blockCount) {
            if (i in source) {
                fState.bitfield.set(i)
            } else {
                fState.bitfield.clear(i)
            }
        }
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

    private class QueuedControlEvent(
        val peerDeviceId: String,
        val peerName: String,
        val message: WireMessage,
    )

    private class ActiveTransfer(
        val state: TransferSessionState,
        val peerName: String,
        val sendSources: List<SendFileSource>,
        val exporter: ReceiveExporter?,
        @Volatile var statusNote: String = "",
    ) {
        val stateMutex = Mutex()
        val exportedFiles = ArrayList<ExportedFile>()
        val releasedGuard = AtomicBoolean(false)
        private val resumeSignalLock = Any()
        private var resumeWaiter = CompletableDeferred<Unit>()

        @Volatile
        var latestResume: Resume? = null
            private set

        @Volatile
        var stagingSession: StagingFileSession? = null

        @Volatile
        var pendingCompleteRoot: String? = null

        @Volatile
        var verifyFailures: Int = 0

        @Volatile
        var activeDataConn: TeleportConnection? = null

        @Volatile
        var dataJob: Job? = null

        fun updateLatestResume(resume: Resume) {
            latestResume = resume
            synchronized(resumeSignalLock) {
                resumeWaiter.complete(Unit)
                resumeWaiter = CompletableDeferred()
            }
        }

        fun nextResumeWaiter(): CompletableDeferred<Unit> =
            synchronized(resumeSignalLock) {
                resumeWaiter
            }
    }

    companion object {
        const val STATUS_SAVING_FILES: String = "Đang lưu tệp..."
        const val REASON_DISK_FULL: String = "disk_full"
        const val REASON_USER_REJECTED: String = "user"
        const val REASON_CANCEL_USER: String = "user"
        const val REASON_ERROR: String = "error"

        private const val DATA_OPEN_WAIT_MS = 10_000L
        private const val NOTE_PREPARING = "Đang chuẩn bị nhận..."
        private const val NOTE_WAITING_ACCEPT = "Đang chờ chấp nhận..."
        private const val NOTE_SENDING = "Đang gửi tệp..."
        private const val NOTE_RECEIVING = "Đang nhận tệp..."
        private const val NOTE_VERIFYING = "Đang kiểm tra toàn vẹn..."
        private const val NOTE_RETRYING_BAD_BLOCKS = "Đang tải lại khối lỗi..."
        private const val NOTE_WAITING_RESUME = "Đang chờ bên nhận nối lại..."
        private const val NOTE_RECONNECTING = "Đang nối lại..."
        private const val NOTE_COMPLETED = "Đã hoàn tất"
        private const val NOTE_REJECTED = "Đã từ chối"
        private const val NOTE_DISK_FULL = "Không đủ chỗ trống để lưu tệp an toàn"
        private const val NOTE_PEER_DISK_FULL = "Máy nhận không đủ chỗ trống"
        private const val NOTE_CANCELLED = "Đã hủy"
        private const val NOTE_PEER_CANCELLED = "Máy kia đã hủy"
        private const val NOTE_VERIFY_FAILED = "Kiểm tra toàn vẹn thất bại"
        private const val NANOS_PER_SEC = 1_000_000_000.0
        private const val MILLIS_PER_SEC = 1_000.0
    }
}
