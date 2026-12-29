package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.DataStreamOpen
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.StreamBlockHeader
import io.github.tungkernel.teleport.core.TokenBucket
import io.github.tungkernel.teleport.core.TransferConstants
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.net.ConnectionLostError
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.net.TeleportConnection
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.selects.select
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.security.MessageDigest
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.ConcurrentLinkedDeque
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

internal const val ANDROID_MULTI_STREAM_MIN_BYTES: Long = 16L * 1024L * 1024L
internal const val ANDROID_MULTI_STREAM_LARGE_BYTES: Long = 64L * 1024L * 1024L
internal const val ANDROID_MAX_DATA_STREAMS: Int = 3
internal const val ANDROID_REORDER_WINDOW: Int = 12
internal const val ANDROID_STREAM_STAGGER_MS: Long = 60L
private const val STREAM_READY_QUEUE_CAPACITY: Int = 6
private const val STREAM_WRITE_QUEUE_CAPACITY: Int = 10
private const val SEND_READAHEAD_DEPTH: Int = 2
private const val STREAM_STALL_DROP_MS: Long = 1_500L
private const val STREAM_STALL_HOLE_MS: Long = 8_000L
private const val STREAM_WATCHDOG_TICK_MS: Long = 500L
private const val STREAM_OPEN_RETRIES: Int = 3
private const val STREAM_OPEN_RETRY_STEP_MS: Long = 250L
private const val NANOS_PER_SEC: Double = 1_000_000_000.0
private const val MILLIS_PER_SEC: Double = 1_000.0

internal fun peerSupportsStream(
    controlLink: ControlLinkProvider,
    peerDeviceId: String,
): Boolean {
    val caps = controlLink.currentPeerEndpoint(peerDeviceId)?.peerCapabilities ?: return false
    return MessageRules.CAP_STREAM_V1 in caps
}

internal fun peerSupportsMultiStream(
    controlLink: ControlLinkProvider,
    peerDeviceId: String,
): Boolean {
    val caps = controlLink.currentPeerEndpoint(peerDeviceId)?.peerCapabilities ?: return false
    return MessageRules.CAP_STREAM_V1 in caps && MessageRules.CAP_MULTI_STREAM_V1 in caps
}

internal fun chooseAndroidStreamCount(
    remainingBytes: Long,
    multiEnabled: Boolean,
): Int =
    when {
        !multiEnabled || remainingBytes < ANDROID_MULTI_STREAM_MIN_BYTES -> 1
        remainingBytes >= ANDROID_MULTI_STREAM_LARGE_BYTES -> ANDROID_MAX_DATA_STREAMS
        else -> 2
    }

internal suspend fun openStreamDataWithFallback(
    config: TransferEngineConfig,
    transfer: ActiveTransfer,
    endpoint: ConnectedPeerEndpoint,
    opening: DataStreamOpen,
): TeleportConnection? {
    var opened: TeleportConnection? = null
    var attempt = 0
    while (attempt <= STREAM_OPEN_RETRIES && opened == null && transfer.state.status == TransferStatus.TRANSFERRING) {
        opened =
            try {
                TeleportClient.openData(
                    address = endpoint.address,
                    port = endpoint.port,
                    identity = config.identity,
                    keyWrapper = config.keyWrapper,
                    hello = config.localHelloProvider(),
                    expectedServerCert = endpoint.peerCert,
                    opening = opening,
                    socketBinder = config.socketBinder,
                )
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                null
            }
        if (opened == null && attempt < STREAM_OPEN_RETRIES) {
            delay(STREAM_OPEN_RETRY_STEP_MS * (attempt + 1))
        }
        attempt += 1
    }
    return opened
}

internal suspend fun prepareAndroidStreamRecv(
    config: TransferEngineConfig,
    transfer: ActiveTransfer,
    session: StagingFileSession,
    fileIndex: Int,
    streams: Int,
    seq: Long,
    factory: (ActiveTransfer) -> AndroidStreamRecvSession,
) {
    val endpoint = config.controlLink.currentPeerEndpoint(transfer.state.peerDeviceId)
    val recv = transfer.streamRecv ?: factory(transfer).also { transfer.streamRecv = it }
    recv.prepareFile(
        fileIndex = fileIndex,
        staging = session,
        missingBlocks = session.bitfield.missing(),
        streams = streams,
        resumeSeq = seq,
        endpoint = endpoint,
    )
}

internal suspend fun attachAndroidStreamRecvConn(
    transfer: ActiveTransfer,
    conn: TeleportConnection,
    opening: DataStreamOpen,
    factory: (ActiveTransfer) -> AndroidStreamRecvSession,
) {
    val recv =
        transfer.stateMutex.withLock {
            if (transfer.state.status != TransferStatus.TRANSFERRING) {
                null
            } else {
                transfer.streamRecv ?: factory(transfer).also { transfer.streamRecv = it }
            }
        }
    if (recv == null) {
        conn.abort()
        return
    }
    val done = recv.attachConnection(opening, conn)
    if (done == null) {
        conn.abort()
        return
    }
    done.await()
}

internal fun buildAndroidStreamRecvSession(
    config: TransferEngineConfig,
    scope: CoroutineScope,
    transfer: ActiveTransfer,
    callbacks: ReceiverCallbacks,
    onTryComplete: suspend (ActiveTransfer, Int) -> Unit,
    onReRequestLocked: suspend (ActiveTransfer) -> Unit,
): AndroidStreamRecvSession =
    AndroidStreamRecvSession(
        config = config,
        scope = scope,
        transfer = transfer,
        onBlockWritten = { t, fIdx, staging ->
            handleStreamBlockWritten(config, scope, t, fIdx, staging, callbacks, onTryComplete)
        },
        onBadBlock = { t ->
            scope.launch { handleStreamBadBlock(t, callbacks, onReRequestLocked) }
        },
        onRecover = { t ->
            scope.launch { handleStreamRecover(config, t, onReRequestLocked) }
        },
    )

private suspend fun handleStreamBlockWritten(
    config: TransferEngineConfig,
    scope: CoroutineScope,
    transfer: ActiveTransfer,
    fileIndex: Int,
    staging: StagingFileSession,
    callbacks: ReceiverCallbacks,
    onTryComplete: suspend (ActiveTransfer, Int) -> Unit,
) {
    val allSet =
        transfer.stateMutex.withLock {
            transfer.state.consecutiveBadBlocks = 0
            syncBitfieldSnapshot(transfer.state.files[fileIndex], staging.bitfield)
            callbacks.publish(transfer)
            staging.bitfield.allSet()
        }
    if (allSet) {
        config.diskExecutor.submit { staging.flushPendingSync() }
        scope.launch { onTryComplete(transfer, fileIndex) }
    }
}

private suspend fun handleStreamBadBlock(
    transfer: ActiveTransfer,
    callbacks: ReceiverCallbacks,
    onReRequestLocked: suspend (ActiveTransfer) -> Unit,
) {
    val cleanup =
        transfer.stateMutex.withLock {
            val st = transfer.state
            st.consecutiveBadBlocks += 1
            transfer.streamRecv?.close()
            transfer.streamRecv = null
            if (st.consecutiveBadBlocks > TransferConstants.MAX_BAD_BLOCKS) {
                st.failureDetail = TransferFailureDetail.CORRUPT_BLOCKS
                callbacks.cancelLocked(
                    transfer,
                    TransferEngine.REASON_ERROR,
                    TransferNoteKey.VERIFY_FAILED,
                )
            } else {
                onReRequestLocked(transfer)
                null
            }
        }
    cleanup?.let { callbacks.completeCleanup(it) }
}

private suspend fun handleStreamRecover(
    config: TransferEngineConfig,
    transfer: ActiveTransfer,
    onReRequestLocked: suspend (ActiveTransfer) -> Unit,
) {
    val session =
        transfer.stateMutex.withLock {
            val st = transfer.state
            val s = transfer.stagingSession
            val shouldRecover =
                st.status == TransferStatus.TRANSFERRING &&
                    s != null &&
                    !s.bitfield.allSet() &&
                    config.controlLink.currentPeerEndpoint(st.peerDeviceId) != null
            if (shouldRecover) {
                transfer.streamRecv?.close()
                transfer.streamRecv = null
                s
            } else {
                null
            }
        }
    if (session != null) {
        config.diskExecutor.submit { session.flushPendingSync() }
        transfer.stateMutex.withLock {
            if (transfer.state.status == TransferStatus.TRANSFERRING && transfer.stagingSession === session) {
                onReRequestLocked(transfer)
            }
        }
    }
}

internal data class StreamSendFileReq(
    val fileIndex: Int,
    val missing: List<Int>,
)

private data class StreamSendBlock(
    val fileIndex: Int,
    val blockIndex: Int,
    val payload: ByteArray,
    val sha256: ByteArray,
)

private data class StreamWriteBlock(
    val fileIndex: Int,
    val blockIndex: Int,
    val payload: ByteArray,
    val sha256: ByteArray,
    val staging: StagingFileSession,
)

private class WorkerRateState(
    var limit: Long = 0L,
    var bucket: TokenBucket? = null,
) {
    fun refresh(currentLimit: Long): TokenBucket? {
        if (currentLimit != limit) {
            limit = currentLimit
            bucket = if (limit > 0L) TokenBucket(rate = limit.toDouble()) else null
        }
        return bucket
    }
}

/** Phiên gửi `stream-v1` / `multi-stream-v1` giữ 1..2 kết nối dữ liệu bền vững qua nhiều tệp. */
internal class AndroidStreamSendSession(
    private val config: TransferEngineConfig,
    private val scope: CoroutineScope,
    private val transfer: ActiveTransfer,
    private val onProgress: (ActiveTransfer, TransferNoteKey) -> Unit,
    private val onCompleteFile: suspend (ActiveTransfer, Int) -> Unit,
    private val onSourceChanged: suspend (ActiveTransfer) -> Unit,
    private val onSourceReadError: suspend (ActiveTransfer) -> Unit,
    private val onGenericError: suspend (ActiveTransfer) -> Unit,
) {
    @Volatile
    var seq: Long = 0L

    @Volatile
    var targetStreams: Int = 1

    private val closed = AtomicBoolean(false)
    val sentFiles: MutableSet<Int> = ConcurrentHashMap.newKeySet()
    private val openedIds: MutableSet<Int> = ConcurrentHashMap.newKeySet()
    private val conns = ConcurrentHashMap<Int, TeleportConnection>()
    private val connDones = ConcurrentHashMap<Int, CompletableDeferred<Unit>>()
    private val workerJobs = ConcurrentHashMap<Int, Job>()
    private val openerJobs = ConcurrentHashMap<Int, Job>()
    private val fileQueue = Channel<StreamSendFileReq>(Channel.UNLIMITED)
    private val readyQueue = Channel<StreamSendBlock>(STREAM_READY_QUEUE_CAPACITY)
    private val retryQueue = ConcurrentLinkedDeque<StreamSendBlock>()
    private val inflightLock = Any()
    private val inflight = HashMap<Int, MutableSet<Int>>()
    private val skewSignal = Channel<Unit>(Channel.CONFLATED)

    @Volatile
    private var readerJob: Job? = null

    fun enqueueFile(
        req: StreamSendFileReq,
        streams: Int,
        resumeSeq: Long,
        endpoint: ConnectedPeerEndpoint,
    ) {
        if (closed.get()) {
            return
        }
        sentFiles.add(req.fileIndex)
        targetStreams = maxOf(targetStreams, streams.coerceIn(1, ANDROID_MAX_DATA_STREAMS))
        if (seq == 0L) {
            seq = resumeSeq
        }
        ensureReaderStarted()
        fileQueue.trySend(req)
        if (!endpoint.controlIsServer) {
            ensureClientStreamOpened(endpoint, streamId = 0, delayMs = 0L)
            if (conns.containsKey(0)) {
                maybeOpenExtraStreams(endpoint)
            }
        }
    }

    fun attachConnection(
        opening: DataStreamOpen,
        conn: TeleportConnection,
        endpointForExtra: ConnectedPeerEndpoint? = null,
    ): CompletableDeferred<Unit>? {
        if (closed.get() || (seq > 0L && opening.seq < seq)) {
            return null
        }
        seq = maxOf(seq, opening.seq)
        val sid = opening.streamId
        conns.remove(sid)?.abort()
        connDones.remove(sid)?.complete(Unit)
        workerJobs.remove(sid)?.cancel()
        val done = CompletableDeferred<Unit>()
        conns[sid] = conn
        connDones[sid] = done
        workerJobs[sid] = scope.launch { sendWorkerLoop(sid, conn, done) }
        if (sid == 0 && endpointForExtra != null) {
            maybeOpenExtraStreams(endpointForExtra)
        }
        return done
    }

    private fun ensureClientStreamOpened(
        endpoint: ConnectedPeerEndpoint,
        streamId: Int,
        delayMs: Long,
    ) {
        if (closed.get() || !openedIds.add(streamId)) {
            return
        }
        val curSeq = seq
        if (curSeq <= 0L) {
            openedIds.remove(streamId)
            return
        }
        openerJobs[streamId] =
            scope.launch {
                if (delayMs > 0L) {
                    delay(delayMs)
                }
                if (closed.get()) {
                    return@launch
                }
                val opening = DataStreamOpen(transfer.state.transferId, streamId, curSeq)
                val conn = openStreamDataWithFallback(config, transfer, endpoint, opening)
                if (conn == null || closed.get()) {
                    conn?.abort()
                    openedIds.remove(streamId)
                    return@launch
                }
                val done = attachConnection(opening, conn, if (streamId == 0) endpoint else null)
                if (done == null) {
                    conn.abort()
                    return@launch
                }
                done.await()
            }
    }

    private fun maybeOpenExtraStreams(endpoint: ConnectedPeerEndpoint) {
        if (closed.get() || endpoint.controlIsServer || targetStreams <= 1) {
            return
        }
        if (config.settingsProvider().speedLimitBytesPerSec > 0L) {
            return
        }
        for (sid in 1 until targetStreams) {
            ensureClientStreamOpened(endpoint, streamId = sid, delayMs = sid * ANDROID_STREAM_STAGGER_MS)
        }
    }

    private fun ensureReaderStarted() {
        if (readerJob?.isActive == true) {
            return
        }
        readerJob = scope.launch { readerLoop() }
    }

    private suspend fun readerLoop() {
        try {
            for (req in fileQueue) {
                if (closed.get()) {
                    break
                }
                streamFileBlocks(req)
            }
        } catch (_: CancellationException) {
            // Đóng phiên gọn.
        }
    }

    private suspend fun streamFileBlocks(req: StreamSendFileReq) {
        val src = transfer.sendSources[req.fileIndex]
        val unchanged = verifySourceUnchangedSafe(src) ?: return
        if (!unchanged) {
            onSourceChanged(transfer)
            return
        }
        val readOk = readAndQueueFileBlocks(req.fileIndex, req.missing, src)
        if (readOk && !closed.get()) {
            notifyFileComplete(req.fileIndex)
        }
    }

    private suspend fun verifySourceUnchangedSafe(src: SendFileSource): Boolean? =
        try {
            config.diskExecutor.submit { src.verifyUnchanged() }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            onSourceReadError(transfer)
            null
        }

    private suspend fun readAndQueueFileBlocks(
        fileIndex: Int,
        missing: List<Int>,
        src: SendFileSource,
    ): Boolean {
        val fileState = transfer.state.files[fileIndex]
        val digests = transfer.sentBlockDigests.getOrPut(fileIndex) { arrayOfNulls(fileState.blockCount) }
        return try {
            coroutineScope {
                val ahead = ArrayDeque<Pair<Int, Deferred<Pair<ByteArray, ByteArray>>>>(SEND_READAHEAD_DEPTH)
                var nextPos = 0
                while (ahead.size < SEND_READAHEAD_DEPTH && nextPos < missing.size) {
                    val idx = missing[nextPos]
                    ahead.addLast(idx to launchBlockRead(src, idx))
                    nextPos += 1
                }
                try {
                    while (ahead.isNotEmpty()) {
                        if (closed.get()) {
                            return@coroutineScope false
                        }
                        val (idx, deferred) = ahead.removeFirst()
                        val (payload, digest) = deferred.await()
                        while (ahead.size < SEND_READAHEAD_DEPTH && nextPos < missing.size && !closed.get()) {
                            val nxtIdx = missing[nextPos]
                            ahead.addLast(nxtIdx to launchBlockRead(src, nxtIdx))
                            nextPos += 1
                        }
                        if (idx in digests.indices) {
                            digests[idx] = digest
                        }
                        if (!enqueueOneReadBlock(fileIndex, idx, payload, digest)) {
                            return@coroutineScope false
                        }
                    }
                    true
                } finally {
                    while (ahead.isNotEmpty()) {
                        ahead.removeFirst().second.cancel()
                    }
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: StreamReadFailure) {
            onSourceReadError(transfer)
            false
        } catch (_: Exception) {
            onGenericError(transfer)
            false
        }
    }

    private fun CoroutineScope.launchBlockRead(
        src: SendFileSource,
        blockIdx: Int,
    ): Deferred<Pair<ByteArray, ByteArray>> =
        async(start = CoroutineStart.UNDISPATCHED) {
            val payload =
                try {
                    config.diskExecutor.submit { src.readBlock(blockIdx, Blocks.BLOCK_SIZE) }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    throw StreamReadFailure(e)
                }
            val digest =
                withContext(Dispatchers.Default) {
                    MessageDigest.getInstance("SHA-256").digest(payload)
                }
            payload to digest
        }

    private suspend fun enqueueOneReadBlock(
        fileIndex: Int,
        idx: Int,
        payload: ByteArray,
        digest: ByteArray,
    ): Boolean {
        awaitSkewRoom(fileIndex, idx)
        if (closed.get()) {
            return false
        }
        synchronized(inflightLock) {
            inflight.getOrPut(fileIndex) { HashSet() }.add(idx)
        }
        readyQueue.send(StreamSendBlock(fileIndex, idx, payload, digest))
        return true
    }

    private suspend fun notifyFileComplete(fileIndex: Int) {
        try {
            onCompleteFile(transfer, fileIndex)
        } catch (e: CancellationException) {
            throw e
        } catch (_: TransferSender.SourceChangedException) {
            onSourceChanged(transfer)
        } catch (_: Exception) {
            onGenericError(transfer)
        }
    }

    private suspend fun awaitSkewRoom(
        fileIndex: Int,
        idx: Int,
    ) {
        while (!closed.get()) {
            val minActive = synchronized(inflightLock) { inflight[fileIndex]?.minOrNull() }
            if (minActive == null || idx < minActive + ANDROID_REORDER_WINDOW) {
                return
            }
            skewSignal.receiveCatching()
        }
    }

    private suspend fun sendWorkerLoop(
        sid: Int,
        conn: TeleportConnection,
        done: CompletableDeferred<Unit>,
    ) {
        val rate = WorkerRateState()
        var current: StreamSendBlock? = null
        try {
            while (!closed.get() && !conn.isClosed) {
                val item = retryQueue.pollFirst() ?: readyQueue.receiveCatching().getOrNull() ?: break
                current = item
                writeOneStreamBlock(conn, item, rate)
                current = null
                markBlockInflightDone(item)
            }
        } catch (_: CancellationException) {
            // Đóng luồng gọn.
        } catch (_: Exception) {
            requeueFailedBlock(current)
        } finally {
            conns.remove(sid, conn)
            connDones.remove(sid, done)
            workerJobs.remove(sid)
            conn.abort()
            done.complete(Unit)
        }
    }

    private suspend fun writeOneStreamBlock(
        conn: TeleportConnection,
        item: StreamSendBlock,
        rate: WorkerRateState,
    ) {
        val activeBucket = rate.refresh(config.settingsProvider().speedLimitBytesPerSec)
        val hook: (suspend (Int) -> Unit)? =
            activeBucket?.let { b -> { chunkBytes -> applyStreamRateLimit(b, chunkBytes) } }
        val hdr =
            StreamBlockHeader(
                fileIndex = item.fileIndex.toLong(),
                index = item.blockIndex.toLong(),
                length = item.payload.size,
                sha256 = item.sha256,
            )
        conn.writeStreamBlock(hdr, item.payload, beforeChunk = hook)
    }

    private fun markBlockInflightDone(item: StreamSendBlock) {
        synchronized(inflightLock) {
            val active = inflight[item.fileIndex]
            if (active != null) {
                active.remove(item.blockIndex)
                if (active.isEmpty()) {
                    inflight.remove(item.fileIndex)
                }
            }
        }
        skewSignal.trySend(Unit)
        transfer.state.files.getOrNull(item.fileIndex)?.bitfield?.set(item.blockIndex)
        onProgress(transfer, TransferNoteKey.SENDING)
    }

    private fun requeueFailedBlock(current: StreamSendBlock?) {
        if (current != null && !closed.get()) {
            retryQueue.addFirst(current)
            skewSignal.trySend(Unit)
        }
    }

    fun close() {
        if (!closed.compareAndSet(false, true)) {
            return
        }
        fileQueue.close()
        readyQueue.close()
        skewSignal.close()
        retryQueue.clear()
        readerJob?.cancel()
        readerJob = null
        openerJobs.values.forEach { it.cancel() }
        openerJobs.clear()
        workerJobs.values.forEach { it.cancel() }
        workerJobs.clear()
        conns.values.forEach { it.abort() }
        conns.clear()
        connDones.values.forEach { it.complete(Unit) }
        connDones.clear()
    }

    private class StreamReadFailure(cause: Throwable) : Exception(cause)
}

/**
 * Phiên nhận `stream-v1` / `multi-stream-v1` với bộ đệm sắp thứ tự tuần tự
 * để `StagingFileSession` luôn ghi đĩa liên tục.
 */
internal class AndroidStreamRecvSession(
    private val config: TransferEngineConfig,
    private val scope: CoroutineScope,
    private val transfer: ActiveTransfer,
    private val onBlockWritten: suspend (ActiveTransfer, Int, StagingFileSession) -> Unit,
    private val onBadBlock: suspend (ActiveTransfer) -> Unit,
    private val onRecover: suspend (ActiveTransfer) -> Unit,
) {
    @Volatile
    var seq: Long = 0L

    @Volatile
    var targetStreams: Int = 1

    private val closed = AtomicBoolean(false)
    private val recoverTriggered = AtomicBoolean(false)
    private val openedIds: MutableSet<Int> = ConcurrentHashMap.newKeySet()
    private val conns = ConcurrentHashMap<Int, TeleportConnection>()
    private val connDones = ConcurrentHashMap<Int, CompletableDeferred<Unit>>()
    private val workerJobs = ConcurrentHashMap<Int, Job>()
    private val openerJobs = ConcurrentHashMap<Int, Job>()

    private val reorderMutex = Mutex()
    private var activeFileIndex: Int = -1
    private var activeStaging: StagingFileSession? = null
    private val missing = ArrayDeque<Int>()
    private val missingSet = HashSet<Int>()
    private val reorderBuf = HashMap<Int, Pair<ByteArray, ByteArray>>()
    private val reorderCount = AtomicInteger(0)
    private val unreadHint = AtomicInteger(0)
    private val reorderWake = Channel<Unit>(Channel.CONFLATED)

    private val writeQueue = Channel<StreamWriteBlock>(STREAM_WRITE_QUEUE_CAPACITY)
    private val lastProgressMs = AtomicLong(System.currentTimeMillis())
    private val hadDrop = AtomicBoolean(false)

    @Volatile
    private var writerJob: Job? = null

    @Volatile
    private var stallJob: Job? = null

    suspend fun prepareFile(
        fileIndex: Int,
        staging: StagingFileSession,
        missingBlocks: List<Int>,
        streams: Int,
        resumeSeq: Long,
        endpoint: ConnectedPeerEndpoint?,
    ) {
        if (closed.get()) {
            return
        }
        reorderMutex.withLock {
            activeFileIndex = fileIndex
            activeStaging = staging
            missing.clear()
            missingSet.clear()
            reorderBuf.clear()
            reorderCount.set(0)
            missing.addAll(missingBlocks)
            missingSet.addAll(missingBlocks)
            unreadHint.set(missingBlocks.size)
        }
        reorderWake.trySend(Unit)
        targetStreams = maxOf(targetStreams, streams.coerceIn(1, ANDROID_MAX_DATA_STREAMS))
        if (seq == 0L) {
            seq = resumeSeq
        }
        lastProgressMs.set(System.currentTimeMillis())
        ensureWriterAndWatchdogStarted()
        if (endpoint != null && !endpoint.controlIsServer) {
            ensureClientStreamOpened(endpoint, streamId = 0, delayMs = 0L)
            if (conns.containsKey(0)) {
                maybeOpenExtraStreams(endpoint)
            }
        }
    }

    fun attachConnection(
        opening: DataStreamOpen,
        conn: TeleportConnection,
        endpointForExtra: ConnectedPeerEndpoint? = null,
    ): CompletableDeferred<Unit>? {
        if (closed.get() || (seq > 0L && opening.seq < seq)) {
            return null
        }
        seq = maxOf(seq, opening.seq)
        val sid = opening.streamId
        conns.remove(sid)?.abort()
        connDones.remove(sid)?.complete(Unit)
        workerJobs.remove(sid)?.cancel()
        val done = CompletableDeferred<Unit>()
        conns[sid] = conn
        connDones[sid] = done
        ensureWriterAndWatchdogStarted()
        workerJobs[sid] = scope.launch { recvWorkerLoop(sid, conn, done) }
        if (sid == 0 && endpointForExtra != null) {
            maybeOpenExtraStreams(endpointForExtra)
        }
        return done
    }

    private fun ensureClientStreamOpened(
        endpoint: ConnectedPeerEndpoint,
        streamId: Int,
        delayMs: Long,
    ) {
        if (closed.get() || !openedIds.add(streamId)) {
            return
        }
        val curSeq = seq
        if (curSeq <= 0L) {
            openedIds.remove(streamId)
            return
        }
        openerJobs[streamId] =
            scope.launch {
                if (delayMs > 0L) {
                    delay(delayMs)
                }
                if (closed.get()) {
                    return@launch
                }
                val opening = DataStreamOpen(transfer.state.transferId, streamId, curSeq)
                val conn = openStreamDataWithFallback(config, transfer, endpoint, opening)
                if (conn == null || closed.get()) {
                    conn?.abort()
                    openedIds.remove(streamId)
                    if (streamId == 0 && !closed.get() && conns.isEmpty()) {
                        triggerRecoverOnce()
                    }
                    return@launch
                }
                val done = attachConnection(opening, conn, if (streamId == 0) endpoint else null)
                if (done == null) {
                    conn.abort()
                    return@launch
                }
                done.await()
            }
    }

    private fun maybeOpenExtraStreams(endpoint: ConnectedPeerEndpoint) {
        if (closed.get() || endpoint.controlIsServer || targetStreams <= 1) {
            return
        }
        for (sid in 1 until targetStreams) {
            ensureClientStreamOpened(endpoint, streamId = sid, delayMs = sid * ANDROID_STREAM_STAGGER_MS)
        }
    }

    private fun ensureWriterAndWatchdogStarted() {
        if (writerJob?.isActive != true) {
            writerJob = scope.launch { writerLoop() }
        }
        if (stallJob?.isActive != true) {
            stallJob = scope.launch { watchdogLoop() }
        }
    }

    private suspend fun writerLoop() {
        try {
            for (item in writeQueue) {
                if (closed.get()) {
                    break
                }
                config.diskExecutor.submit {
                    item.staging.writeVerifiedBlock(item.blockIndex, item.payload, item.sha256)
                }
                onBlockWritten(transfer, item.fileIndex, item.staging)
            }
        } catch (_: CancellationException) {
            // Dừng ghi gọn.
        }
    }

    private suspend fun recvWorkerLoop(
        sid: Int,
        conn: TeleportConnection,
        done: CompletableDeferred<Unit>,
    ) {
        var hitBad = false
        try {
            hitBad = readStreamLoop(conn)
        } catch (_: ConnectionLostError) {
            // Đứt luồng: kiểm phục hồi bên dưới.
        } catch (_: CancellationException) {
            return
        } catch (_: Exception) {
            // Lỗi bất thường: đóng luồng và để watchdog/phục hồi xử lý.
        } finally {
            conns.remove(sid, conn)
            connDones.remove(sid, done)
            workerJobs.remove(sid)
            conn.abort()
            done.complete(Unit)
        }
        finalizeRecvWorkerExit(hitBad)
    }

    private suspend fun readStreamLoop(conn: TeleportConnection): Boolean =
        coroutineScope {
            val state = RecvLoopState()
            try {
                var decision = LoopDecision.CONTINUE
                while (decision == LoopDecision.CONTINUE && !closed.get() && !conn.isClosed) {
                    decision = stepPipelinedRead(conn, state)
                }
                decision == LoopDecision.BAD_BLOCK
            } finally {
                state.readDef?.cancel()
                state.pending?.valid?.cancel()
            }
        }

    private suspend fun CoroutineScope.stepPipelinedRead(
        conn: TeleportConnection,
        state: RecvLoopState,
    ): LoopDecision {
        val curPending = state.pending
        if (curPending == null) {
            val nextDef = state.readDef ?: async(Dispatchers.IO) { conn.readStreamBlock() }
            state.readDef = null
            val frame = nextDef.await() ?: return LoopDecision.EOF
            state.pending = prepareHashedFrame(frame.first, frame.second)
            return LoopDecision.CONTINUE
        }
        if (state.readDef == null && unreadHint.get() > 0) {
            state.readDef = async(Dispatchers.IO) { conn.readStreamBlock() }
        }
        val curRead = state.readDef
        if (curRead == null) {
            state.pending = null
            return if (finishHashedFrame(curPending)) LoopDecision.CONTINUE else LoopDecision.BAD_BLOCK
        }
        return handleReadOrHashStep(curPending, curRead, state)
    }

    private suspend fun CoroutineScope.handleReadOrHashStep(
        curPending: PendingRecvFrame,
        curRead: Deferred<Pair<StreamBlockHeader, ByteArray>?>,
        state: RecvLoopState,
    ): LoopDecision =
        when (val step = awaitReadOrHash(curPending, curRead)) {
            is RecvStep.Hashed -> {
                state.pending = null
                if (deliverCheckedFrame(curPending, step.valid)) LoopDecision.CONTINUE else LoopDecision.BAD_BLOCK
            }
            is RecvStep.Read -> {
                state.readDef = null
                state.pending = null
                if (!finishHashedFrame(curPending)) {
                    LoopDecision.BAD_BLOCK
                } else {
                    val nextFrame = step.frame
                    if (nextFrame == null) {
                        LoopDecision.EOF
                    } else {
                        state.pending = prepareHashedFrame(nextFrame.first, nextFrame.second)
                        LoopDecision.CONTINUE
                    }
                }
            }
        }

    private suspend fun awaitReadOrHash(
        pending: PendingRecvFrame,
        readDef: Deferred<Pair<StreamBlockHeader, ByteArray>?>,
    ): RecvStep =
        select {
            pending.valid.onAwait { ok -> RecvStep.Hashed(ok) }
            readDef.onAwait { frame -> RecvStep.Read(frame) }
        }

    private suspend fun CoroutineScope.prepareHashedFrame(
        hdr: StreamBlockHeader,
        payload: ByteArray,
    ): PendingRecvFrame {
        unreadHint.decrementAndGet()
        val fIdx = hdr.fileIndex.toInt()
        val bIdx = hdr.index.toInt()
        val staging = waitForActiveStaging(fIdx)
        val validDef =
            if (staging == null) {
                CompletableDeferred(true)
            } else {
                val expectedLen =
                    if (bIdx in 0 until staging.blockCount) Blocks.blockLength(staging.fileSize, bIdx) else -1
                if (hdr.length != expectedLen) {
                    CompletableDeferred(false)
                } else {
                    async(Dispatchers.Default) {
                        MessageDigest.getInstance("SHA-256").digest(payload).contentEquals(hdr.sha256)
                    }
                }
            }
        return PendingRecvFrame(hdr, payload, staging, validDef)
    }

    private suspend fun finishHashedFrame(pending: PendingRecvFrame): Boolean =
        deliverCheckedFrame(pending, pending.valid.await())

    private suspend fun deliverCheckedFrame(
        pending: PendingRecvFrame,
        valid: Boolean,
    ): Boolean {
        val staging = pending.staging ?: return true
        if (!valid) {
            return false
        }
        deliverOrderedBlock(
            pending.hdr.fileIndex.toInt(),
            pending.hdr.index.toInt(),
            pending.payload,
            pending.hdr.sha256,
            staging,
        )
        return true
    }

    private suspend fun finalizeRecvWorkerExit(hitBad: Boolean) {
        if (closed.get()) {
            return
        }
        if (hitBad) {
            onBadBlock(transfer)
            return
        }
        hadDrop.set(true)
        val incomplete = reorderMutex.withLock { activeStaging != null && missing.isNotEmpty() }
        if (conns.isEmpty() && incomplete) {
            triggerRecoverOnce()
        }
    }

    private suspend fun waitForActiveStaging(fileIndex: Int): StagingFileSession? {
        while (!closed.get()) {
            val cur =
                reorderMutex.withLock {
                    when {
                        activeFileIndex == fileIndex -> activeStaging
                        activeFileIndex > fileIndex -> return null
                        else -> null
                    }
                }
            if (cur != null) {
                return cur
            }
            reorderWake.receiveCatching()
        }
        return null
    }

    private suspend fun deliverOrderedBlock(
        fileIndex: Int,
        blockIndex: Int,
        payload: ByteArray,
        sha256: ByteArray,
        staging: StagingFileSession,
    ) {
        val readyToWrite = ArrayList<StreamWriteBlock>()
        while (!closed.get()) {
            val outcome = offerOrderedLocked(fileIndex, blockIndex, payload, sha256, staging, readyToWrite)
            if (outcome != OfferOutcome.WAIT_ROOM) {
                break
            }
            reorderWake.receiveCatching()
        }
        for (item in readyToWrite) {
            writeQueue.send(item)
        }
        if (readyToWrite.isNotEmpty()) {
            reorderWake.trySend(Unit)
        }
    }

    private suspend fun offerOrderedLocked(
        fileIndex: Int,
        blockIndex: Int,
        payload: ByteArray,
        sha256: ByteArray,
        staging: StagingFileSession,
        outReady: MutableList<StreamWriteBlock>,
    ): OfferOutcome =
        reorderMutex.withLock {
            if (activeFileIndex != fileIndex || blockIndex !in missingSet || missing.isEmpty()) {
                return@withLock OfferOutcome.DONE
            }
            if (blockIndex == missing.first()) {
                drainHeadAndBuffered(fileIndex, blockIndex, payload, sha256, staging, outReady)
                return@withLock OfferOutcome.DONE
            }
            if (reorderBuf.size >= ANDROID_REORDER_WINDOW) {
                return@withLock OfferOutcome.WAIT_ROOM
            }
            if (blockIndex !in reorderBuf) {
                reorderBuf[blockIndex] = payload to sha256
                reorderCount.incrementAndGet()
            }
            OfferOutcome.DONE
        }

    private fun drainHeadAndBuffered(
        fileIndex: Int,
        headIndex: Int,
        payload: ByteArray,
        sha256: ByteArray,
        staging: StagingFileSession,
        outReady: MutableList<StreamWriteBlock>,
    ) {
        missing.removeFirst()
        missingSet.remove(headIndex)
        outReady.add(StreamWriteBlock(fileIndex, headIndex, payload, sha256, staging))
        while (missing.isNotEmpty()) {
            val nextIdx = missing.first()
            val buffered = reorderBuf.remove(nextIdx) ?: break
            missing.removeFirst()
            missingSet.remove(nextIdx)
            reorderCount.decrementAndGet()
            outReady.add(StreamWriteBlock(fileIndex, nextIdx, buffered.first, buffered.second, staging))
        }
        lastProgressMs.set(System.currentTimeMillis())
    }

    private suspend fun watchdogLoop() {
        try {
            while (!closed.get()) {
                delay(STREAM_WATCHDOG_TICK_MS)
                if (closed.get()) {
                    return
                }
                val hasMissing = reorderMutex.withLock { activeStaging != null && missing.isNotEmpty() }
                if (!hasMissing) {
                    continue
                }
                val idleMs = System.currentTimeMillis() - lastProgressMs.get()
                val stalledDrop = hadDrop.get() && idleMs >= STREAM_STALL_DROP_MS
                val stalledHole = reorderCount.get() > 0 && idleMs >= STREAM_STALL_HOLE_MS
                if (stalledDrop || stalledHole) {
                    triggerRecoverOnce()
                    return
                }
            }
        } catch (_: CancellationException) {
            // Dừng watchdog gọn.
        }
    }

    private suspend fun triggerRecoverOnce() {
        if (!recoverTriggered.compareAndSet(false, true)) {
            return
        }
        onRecover(transfer)
    }

    fun close() {
        if (!closed.compareAndSet(false, true)) {
            return
        }
        writeQueue.close()
        reorderWake.close()
        stallJob?.cancel()
        stallJob = null
        writerJob?.cancel()
        writerJob = null
        openerJobs.values.forEach { it.cancel() }
        openerJobs.clear()
        workerJobs.values.forEach { it.cancel() }
        workerJobs.clear()
        conns.values.forEach { it.abort() }
        conns.clear()
        connDones.values.forEach { it.complete(Unit) }
        connDones.clear()
    }

    private enum class OfferOutcome {
        DONE,
        WAIT_ROOM,
    }

    private class PendingRecvFrame(
        val hdr: StreamBlockHeader,
        val payload: ByteArray,
        val staging: StagingFileSession?,
        val valid: Deferred<Boolean>,
    )

    private enum class LoopDecision {
        CONTINUE,
        EOF,
        BAD_BLOCK,
    }

    private class RecvLoopState(
        var pending: PendingRecvFrame? = null,
        var readDef: Deferred<Pair<StreamBlockHeader, ByteArray>?>? = null,
    )

    private sealed interface RecvStep {
        class Hashed(val valid: Boolean) : RecvStep

        class Read(val frame: Pair<StreamBlockHeader, ByteArray>?) : RecvStep
    }
}

private suspend fun applyStreamRateLimit(
    bucket: TokenBucket,
    chunkBytes: Int,
) {
    if (chunkBytes <= 0) {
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
