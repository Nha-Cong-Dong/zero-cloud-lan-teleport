package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Bitfield
import io.github.tungkernel.teleport.core.BlockHeader
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Cancel
import io.github.tungkernel.teleport.core.Complete
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.DataStreamOpen
import io.github.tungkernel.teleport.core.Merkle
import io.github.tungkernel.teleport.core.MerkleStream
import io.github.tungkernel.teleport.core.Resume
import io.github.tungkernel.teleport.core.TokenBucket
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.toHexLower
import io.github.tungkernel.teleport.net.ConnectionLostError
import io.github.tungkernel.teleport.net.TeleportConnection
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.security.MessageDigest

/** Thực thi luồng đọc khối và truyền dữ liệu sang máy nhận cho [TransferEngine]. */
internal class TransferSender(
    private val config: TransferEngineConfig,
    private val scope: CoroutineScope,
    private val onProgress: (ActiveTransfer, TransferNoteKey) -> Unit,
    private val onSendFailed: suspend (ActiveTransfer, TransferFailureDetail?, TransferNoteKey) -> Unit,
) {
    fun enqueueStreamResume(
        transfer: ActiveTransfer,
        endpoint: ConnectedPeerEndpoint,
        resume: Resume,
        missing: List<Int>,
    ) {
        var session = transfer.streamSend
        if (session != null && resume.fileIndex in session.sentFiles) {
            if (session.seq < resume.seq) {
                session.close()
                session = null
                transfer.streamSend = null
            } else {
                session.sentFiles.clear()
            }
        }
        if (session == null) {
            session = createStreamSendSession(transfer)
            transfer.streamSend = session
        }
        val multiEnabled = peerSupportsMultiStream(config.controlLink, transfer.state.peerDeviceId)
        val effStreams = if (multiEnabled) resume.streams.coerceIn(1, ANDROID_MAX_DATA_STREAMS) else 1
        session.enqueueFile(StreamSendFileReq(resume.fileIndex, missing), effStreams, resume.seq, endpoint)
    }

    suspend fun attachIncomingStreamSendConn(
        transfer: ActiveTransfer,
        conn: TeleportConnection,
        opening: DataStreamOpen,
    ) {
        val session =
            transfer.streamSend ?: createStreamSendSession(transfer).also {
                transfer.streamSend = it
            }
        val done = session.attachConnection(opening, conn)
        if (done == null) {
            conn.abort()
            return
        }
        done.await()
    }

    private fun createStreamSendSession(transfer: ActiveTransfer): AndroidStreamSendSession =
        AndroidStreamSendSession(
            config = config,
            scope = scope,
            transfer = transfer,
            onProgress = onProgress,
            onCompleteFile = { t, fIdx -> sendCompleteForFile(t, fIdx) },
            onSourceChanged = { t -> handleSourceChangedFailure(t) },
            onSourceReadError = { t -> handleSourceReadFailure(t) },
            onGenericError = { t -> onSendFailed(t, null, TransferNoteKey.TRANSFER_FAILED) },
        )

    fun launchClientSendDataJob(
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
                val conn = openDataWithFallback(config, transfer, endpoint, fileIndex, seq) ?: return@launch
                streamSession(transfer, conn, fileIndex, missing, rethrowCancellation = false)
            }
    }

    suspend fun servePendingResumeOnServerDataConn(
        transfer: ActiveTransfer,
        conn: TeleportConnection,
        opening: DataOpen,
    ) {
        val resume = awaitMatchingResume(transfer, opening.fileIndex, opening.resumeSeq)
        if (resume == null) {
            conn.abort()
            return
        }
        val fileState = transfer.state.files[opening.fileIndex]
        val bf = Bitfield.fromBase64(resume.bitfield, fileState.blockCount)
        val missing = bf.missing()
        streamSession(transfer, conn, opening.fileIndex, missing, rethrowCancellation = true)
    }

    suspend fun sendCompleteForFile(
        transfer: ActiveTransfer,
        fileIndex: Int,
    ) {
        val src = transfer.sendSources[fileIndex]
        val unchanged = config.diskExecutor.submit { src.verifyUnchanged() }
        if (!unchanged) {
            throw SourceChangedException()
        }
        val rootHex =
            if (src.isDir || src.size == 0L) {
                Merkle.EMPTY_ROOT.toHexLower()
            } else {
                computeSourceMerkleRootHex(transfer, fileIndex, src)
            }
        val completeMsg = Complete(transfer.state.transferId, fileIndex, rootHex)
        transfer.verifiedRoots[fileIndex] = rootHex
        transfer.lastSentComplete = completeMsg
        transfer.state.files[fileIndex].verified = false
        config.controlLink.sendControl(transfer.state.peerDeviceId, completeMsg)
    }

    private suspend fun streamSession(
        transfer: ActiveTransfer,
        conn: TeleportConnection,
        fileIndex: Int,
        missing: List<Int>,
        rethrowCancellation: Boolean,
    ) {
        transfer.activeDataConn?.abort()
        transfer.activeDataConn = conn
        var sentAll = false
        try {
            streamBlocksToPeer(transfer, conn, fileIndex, missing)
            sentAll = true
        } catch (e: CancellationException) {
            conn.abort()
            if (rethrowCancellation) {
                throw e
            }
        } catch (_: SourceChangedException) {
            handleSourceChangedFailure(transfer)
            return
        } catch (_: SourceReadException) {
            handleSourceReadFailure(transfer)
            return
        } catch (_: ConnectionLostError) {
            conn.abort()
        } catch (_: Exception) {
            conn.abort()
        } finally {
            withContext(NonCancellable) {
                conn.close()
                if (transfer.activeDataConn === conn) {
                    transfer.activeDataConn = null
                }
            }
        }
        if (sentAll) {
            try {
                sendCompleteForFile(transfer, fileIndex)
            } catch (e: CancellationException) {
                if (rethrowCancellation) {
                    throw e
                }
            } catch (_: SourceChangedException) {
                handleSourceChangedFailure(transfer)
            } catch (_: SourceReadException) {
                handleSourceReadFailure(transfer)
            } catch (_: Exception) {
                onSendFailed(transfer, null, TransferNoteKey.TRANSFER_FAILED)
            }
        }
    }

    private suspend fun handleSourceReadFailure(transfer: ActiveTransfer) {
        withContext(NonCancellable) {
            onSendFailed(transfer, TransferFailureDetail.SOURCE_READ, TransferNoteKey.SOURCE_READ_FAILED)
            runCatching {
                config.controlLink.sendControl(
                    transfer.state.peerDeviceId,
                    Cancel(transfer.state.transferId, TransferEngine.REASON_ERROR),
                )
            }
        }
    }

    private suspend fun handleSourceChangedFailure(transfer: ActiveTransfer) {
        withContext(NonCancellable) {
            onSendFailed(transfer, TransferFailureDetail.SOURCE_CHANGED, TransferNoteKey.SOURCE_CHANGED)
            runCatching {
                config.controlLink.sendControl(
                    transfer.state.peerDeviceId,
                    Cancel(transfer.state.transferId, TransferEngine.REASON_SOURCE_CHANGED),
                )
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
    ) = coroutineScope {
        val src = transfer.sendSources[fileIndex]
        val unchangedAtStart = config.diskExecutor.submit { src.verifyUnchanged() }
        if (!unchangedAtStart) {
            throw SourceChangedException()
        }
        if (missing.isEmpty()) {
            return@coroutineScope
        }
        val fileState = transfer.state.files[fileIndex]
        val digests = transfer.sentBlockDigests.getOrPut(fileIndex) { arrayOfNulls(fileState.blockCount) }
        var activeLimit = config.settingsProvider().speedLimitBytesPerSec
        var bucket = if (activeLimit > 0L) TokenBucket(rate = activeLimit.toDouble()) else null

        fun launchReadAhead(blockIdx: Int): Deferred<Pair<ByteArray, ByteArray>> =
            async {
                val payload =
                    try {
                        config.diskExecutor.submit { src.readBlock(blockIdx, Blocks.BLOCK_SIZE) }
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        throw SourceReadException(e)
                    }
                val digest = MessageDigest.getInstance("SHA-256").digest(payload)
                payload to digest
            }

        var nextRead: Deferred<Pair<ByteArray, ByteArray>>? = launchReadAhead(missing[0])
        try {
            for (pos in missing.indices) {
                val idx = missing[pos]
                val currentLimit = config.settingsProvider().speedLimitBytesPerSec
                if (currentLimit != activeLimit) {
                    activeLimit = currentLimit
                    bucket = if (activeLimit > 0L) TokenBucket(rate = activeLimit.toDouble()) else null
                }
                val (payload, digest) = nextRead!!.await()
                nextRead = if (pos + 1 < missing.size) launchReadAhead(missing[pos + 1]) else null
                if (idx in digests.indices) {
                    digests[idx] = digest
                }
                val header = BlockHeader(index = idx.toLong(), length = payload.size, sha256 = digest)
                val activeBucket = bucket
                val hook: (suspend (Int) -> Unit)? =
                    if (activeBucket != null) {
                        { chunkBytes -> applyRateLimit(activeBucket, chunkBytes) }
                    } else {
                        null
                    }
                conn.writeBlock(header, payload, beforeChunk = hook)
                fileState.bitfield.set(idx)
                onProgress(transfer, TransferNoteKey.SENDING)
            }
        } finally {
            nextRead?.cancel()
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

    private suspend fun computeSourceMerkleRootHex(
        transfer: ActiveTransfer,
        fileIndex: Int,
        src: SendFileSource,
    ): String {
        val count = Blocks.blockCount(src.size)
        val cached = transfer.sentBlockDigests[fileIndex]
        return try {
            config.diskExecutor.submit {
                val md = MessageDigest.getInstance("SHA-256")
                val stream = MerkleStream()
                for (i in 0 until count) {
                    val cachedDigest = cached?.getOrNull(i)
                    val leaf =
                        if (cachedDigest != null) {
                            cachedDigest
                        } else {
                            val block = src.readBlock(i, Blocks.BLOCK_SIZE)
                            md.digest(block)
                        }
                    stream.feed(leaf)
                }
                stream.root().toHexLower()
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            throw SourceReadException(e)
        }
    }

    private class SourceReadException(cause: Throwable) : Exception(cause)

    internal class SourceChangedException : Exception("Nguồn tệp đã thay đổi trong lúc gửi")

    companion object {
        private const val DATA_OPEN_WAIT_MS = 10_000L
        private const val NANOS_PER_SEC = 1_000_000_000.0
        private const val MILLIS_PER_SEC = 1_000.0
    }
}
