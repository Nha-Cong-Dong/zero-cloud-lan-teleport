package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Bitfield
import io.github.tungkernel.teleport.core.Complete
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Resume
import io.github.tungkernel.teleport.core.SwarmOffer
import io.github.tungkernel.teleport.core.TransferFileState
import io.github.tungkernel.teleport.core.TransferSessionState
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.net.TeleportConnection
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import kotlin.coroutines.coroutineContext

internal class QueuedControlEvent(
    val peerDeviceId: String,
    val peerName: String,
    val message: WireMessage,
)

/**
 * Cấp phát `seq` tăng nghiêm ngặt theo từng peer (dùng chung cho mọi lượt truyền trên kết nối
 * điều khiển theo `protocol.md` §3.1) và tuần tự hóa việc gửi `Resume` theo peer để tránh đảo
 * thứ tự `seq` trên dây khi nhiều lượt nhận chạy song song.
 */
internal class ResumeSequencer {
    private val nextSeqByPeer = ConcurrentHashMap<String, AtomicLong>()
    private val sendLockByPeer = ConcurrentHashMap<String, Mutex>()

    fun allocateSeq(peerDeviceId: String): Long =
        nextSeqByPeer.computeIfAbsent(peerDeviceId) { AtomicLong(0L) }.incrementAndGet()

    suspend fun sendResume(
        transfer: ActiveTransfer,
        fileIndex: Int,
        bitfieldBase64: String,
        controlLink: ControlLinkProvider,
        streams: Int = 1,
    ): Long {
        val peerId = transfer.state.peerDeviceId
        val peerLock = sendLockByPeer.computeIfAbsent(peerId) { Mutex() }
        return peerLock.withLock {
            val seq = allocateSeq(peerId)
            transfer.state.resumeSeq = seq
            controlLink.sendControl(
                peerId,
                Resume(transfer.state.transferId, fileIndex, seq, bitfieldBase64, streams = streams),
            )
            seq
        }
    }
}

internal fun clearPendingDeltaState(transfer: ActiveTransfer) {
    transfer.pendingDeltaBasis = null
    transfer.pendingDeltaProbed = emptyList()
    transfer.pendingDeltaSeq = 0L
}

internal class ActiveTransfer(
    val state: TransferSessionState,
    val peerName: String,
    val sendSources: List<SendFileSource>,
    val exporter: ReceiveExporter?,
    @Volatile var statusNoteKey: TransferNoteKey = TransferNoteKey.NONE,
    @Volatile var statusNote: String = "",
    val createdAtMs: Long = System.currentTimeMillis(),
) {
    val stateMutex = Mutex()
    val exportedFiles = ArrayList<ExportedFile>()
    val pendingVerifiedFileIndices = ArrayDeque<Int>()
    val sentBlockDigests = ConcurrentHashMap<Int, Array<ByteArray?>>()
    val verifiedRoots = ConcurrentHashMap<Int, String>()
    val releasedGuard = AtomicBoolean(false)
    val terminalNotified = AtomicBoolean(false)
    private val resumeSignalLock = Any()
    private var resumeWaiter = CompletableDeferred<Unit>()

    @Volatile
    var latestResume: Resume? = null
        private set

    @Volatile
    var pendingOfferEntries: List<FileEntry>? = null

    @Volatile
    var lastSentComplete: Complete? = null

    @Volatile
    var swarmOffer: SwarmOffer? = null

    @Volatile
    var deltaEnabled: Boolean = false

    @Volatile
    var pendingDeltaBasis: String? = null

    @Volatile
    var pendingDeltaProbed: List<Int> = emptyList()

    @Volatile
    var pendingDeltaSeq: Long = 0L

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

    @Volatile
    var acceptTimeoutJob: Job? = null

    @Volatile
    var streamSend: AndroidStreamSendSession? = null

    @Volatile
    var streamRecv: AndroidStreamRecvSession? = null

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

internal class CleanupResources(
    val transfer: ActiveTransfer,
    val dataJob: Job?,
    val session: StagingFileSession?,
    val sendSources: List<SendFileSource>,
    val deleteStaging: Boolean = true,
    val transferDir: File? = null,
)

internal fun detachTransferResourcesLocked(
    transfer: ActiveTransfer,
    deleteStaging: Boolean = true,
    transferDir: File? = null,
): CleanupResources {
    transfer.acceptTimeoutJob?.cancel()
    transfer.acceptTimeoutJob = null
    val job = transfer.dataJob
    transfer.dataJob = null
    job?.cancel()
    transfer.activeDataConn?.abort()
    transfer.activeDataConn = null
    transfer.streamSend?.close()
    transfer.streamSend = null
    transfer.streamRecv?.close()
    transfer.streamRecv = null
    val session = transfer.stagingSession
    transfer.stagingSession = null
    transfer.sentBlockDigests.clear()
    return CleanupResources(
        transfer = transfer,
        dataJob = job,
        session = session,
        sendSources = transfer.sendSources,
        deleteStaging = deleteStaging,
        transferDir = transferDir,
    )
}

internal suspend fun completeTransferCleanup(
    res: CleanupResources,
    diskExecutor: DiskExecutor,
    wakeGuard: TransferWakeGuard,
) {
    try {
        val currentJob = coroutineContext[Job]
        val job = res.dataJob
        if (job != null && job !== currentJob) {
            withTimeoutOrNull(FINALIZE_JOIN_TIMEOUT_MS) {
                job.join()
            }
        }
        val session = res.session
        if (session != null) {
            diskExecutor.enqueue {
                if (res.deleteStaging) {
                    session.deleteTempFiles()
                    if (session.transferDir.exists()) {
                        session.transferDir.deleteRecursively()
                    }
                } else {
                    session.flushPendingSync()
                    session.closeHandles()
                }
            }
        } else if (res.deleteStaging && res.transferDir != null) {
            val dir = res.transferDir
            diskExecutor.enqueue {
                if (dir.exists()) {
                    dir.deleteRecursively()
                }
            }
        }
        if (res.sendSources.isNotEmpty()) {
            diskExecutor.enqueue {
                for (src in res.sendSources) {
                    runCatching { src.close() }
                }
            }
        }
    } finally {
        if (res.transfer.releasedGuard.compareAndSet(false, true)) {
            wakeGuard.release()
        }
    }
}

private const val FINALIZE_JOIN_TIMEOUT_MS = 500L

internal fun syncBitfieldSnapshot(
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

internal suspend fun openDataWithFallback(
    config: TransferEngineConfig,
    transfer: ActiveTransfer,
    endpoint: ConnectedPeerEndpoint,
    fileIndex: Int,
    seq: Long,
): TeleportConnection? {
    var opened: TeleportConnection? = null
    var attempt = 0
    while (attempt <= DATA_OPEN_RETRIES && opened == null && transfer.state.status == TransferStatus.TRANSFERRING) {
        opened = tryOpenDataOnce(config, transfer, endpoint, fileIndex, seq)
        if (opened == null && attempt < DATA_OPEN_RETRIES) {
            delay(DATA_OPEN_RETRY_STEP_MS * (attempt + 1))
        }
        attempt += 1
    }
    return opened
}

private suspend fun tryOpenDataOnce(
    config: TransferEngineConfig,
    transfer: ActiveTransfer,
    endpoint: ConnectedPeerEndpoint,
    fileIndex: Int,
    seq: Long,
): TeleportConnection? =
    try {
        TeleportClient.openData(
            address = endpoint.address,
            port = endpoint.port,
            identity = config.identity,
            keyWrapper = config.keyWrapper,
            hello = config.localHelloProvider(),
            expectedServerCert = endpoint.peerCert,
            opening = DataOpen(transfer.state.transferId, fileIndex, seq),
            socketBinder = config.socketBinder,
        )
    } catch (_: Exception) {
        null
    }

private const val DATA_OPEN_RETRIES = 3
private const val DATA_OPEN_RETRY_STEP_MS = 250L

internal fun launchAcceptTimeoutJob(
    scope: CoroutineScope,
    transfer: ActiveTransfer,
    timeoutMs: Long,
    onTimeout: suspend () -> Unit,
) {
    val job =
        scope.launch(start = CoroutineStart.LAZY) {
            delay(timeoutMs)
            val shouldReject =
                transfer.stateMutex.withLock {
                    if (transfer.state.status == TransferStatus.WAITING) {
                        transfer.acceptTimeoutJob = null
                        true
                    } else {
                        false
                    }
                }
            if (shouldReject) {
                onTimeout()
            }
        }
    transfer.acceptTimeoutJob = job
    job.start()
}
