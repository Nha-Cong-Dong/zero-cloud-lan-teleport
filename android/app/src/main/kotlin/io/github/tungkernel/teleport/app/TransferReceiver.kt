package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.BlockHeader
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Cancel
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.Resume
import io.github.tungkernel.teleport.core.TransferConstants
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.Verified
import io.github.tungkernel.teleport.net.ConnectionLostError
import io.github.tungkernel.teleport.net.TeleportConnection
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.withLock
import java.io.File
import java.security.MessageDigest

internal interface ReceiverCallbacks {
    fun publish(
        transfer: ActiveTransfer,
        note: String? = null,
    )

    fun recordExported(
        transfer: ActiveTransfer,
        exported: ExportedFile,
    )

    suspend fun cancelLocked(
        transfer: ActiveTransfer,
        reason: String,
        note: String,
    )

    suspend fun finalizeResources(transfer: ActiveTransfer)
}

/** Thực thi luồng nhận khối, kiểm tra toàn vẹn Merkle trên đĩa và xuất tệp cho [TransferEngine]. */
internal class TransferReceiver(
    private val config: TransferEngineConfig,
    private val scope: CoroutineScope,
    private val callbacks: ReceiverCallbacks,
    private val beforeVerifyHookProvider: () -> (suspend (String, Int, File) -> Unit)?,
) {
    suspend fun prepareAndRequestFileLocked(
        transfer: ActiveTransfer,
        fileIndex: Int,
    ) {
        val st = transfer.state
        val fState = st.files[fileIndex]
        st.currentFileIndex = fileIndex
        st.resumeSeq += 1L
        val session =
            StagingFileSession(
                transferDir = File(config.stagingRoot, st.transferId),
                transferId = st.transferId,
                fileIndex = fileIndex,
                fileSize = fState.entry.size,
                relPath = fState.sanitizedRelPath,
                isDir = fState.entry.isDir,
            )
        config.diskExecutor.submit { session.openOrResume() }
        transfer.stagingSession = session
        syncBitfieldSnapshot(fState, session.bitfield)
        callbacks.publish(transfer, NOTE_RECEIVING)
        val seq = st.resumeSeq
        config.controlLink.sendControl(
            st.peerDeviceId,
            Resume(st.transferId, fileIndex, seq, session.bitfield.toBase64()),
        )
        if (!fState.entry.isDir && !session.bitfield.allSet()) {
            maybeClientOpenDataForReceive(transfer, fileIndex, seq)
        }
    }

    fun maybeClientOpenDataForReceive(
        transfer: ActiveTransfer,
        fileIndex: Int,
        seq: Long,
    ) {
        val endpoint = config.controlLink.currentPeerEndpoint(transfer.state.peerDeviceId) ?: return
        if (endpoint.controlIsServer) {
            return
        }
        transfer.dataJob?.cancel()
        transfer.activeDataConn?.abort()
        transfer.dataJob =
            scope.launch {
                val conn = openDataWithFallback(config, transfer, endpoint, fileIndex, seq) ?: return@launch
                receiveBlocksOnConnection(
                    transfer,
                    conn,
                    DataOpen(transfer.state.transferId, fileIndex, seq),
                )
            }
    }

    suspend fun receiveBlocksOnConnection(
        transfer: ActiveTransfer,
        conn: TeleportConnection,
        opening: DataOpen,
    ) {
        val session =
            transfer.stateMutex.withLock {
                val s = transfer.stagingSession
                val st = transfer.state
                if (s == null || opening.fileIndex != st.currentFileIndex || opening.resumeSeq != st.resumeSeq) {
                    null
                } else {
                    transfer.activeDataConn = conn
                    s
                }
            }
        if (session == null) {
            conn.abort()
            return
        }
        val md = MessageDigest.getInstance("SHA-256")
        try {
            val completedCleanly = readAllBlocks(transfer, conn, session, opening.fileIndex, md)
            if (completedCleanly) {
                onStreamEof(transfer, session, opening.fileIndex)
            }
        } catch (_: ConnectionLostError) {
            conn.abort()
            onStreamEof(transfer, session, opening.fileIndex)
        } finally {
            conn.close()
            if (transfer.activeDataConn === conn) {
                transfer.activeDataConn = null
            }
        }
    }

    suspend fun tryCompleteIfReadyLocked(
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
        callbacks.publish(transfer, NOTE_VERIFYING)

        beforeVerifyHookProvider()?.invoke(st.transferId, fileIndex, session.partFile)
        val outcome = config.diskExecutor.submit { session.verifyOnDisk(expectedRoot) }
        when (outcome) {
            is DiskVerifyOutcome.Valid -> exportAndAdvanceLocked(transfer, session, fileIndex)
            is DiskVerifyOutcome.BadBlocks, DiskVerifyOutcome.RootMismatch ->
                handleVerificationMismatchLocked(transfer, session, fileIndex)
        }
    }

    private suspend fun readAllBlocks(
        transfer: ActiveTransfer,
        conn: TeleportConnection,
        session: StagingFileSession,
        fileIndex: Int,
        md: MessageDigest,
    ): Boolean {
        var keepReading = true
        while (keepReading) {
            val pair = conn.readBlock() ?: break
            keepReading =
                processReceivedBlock(
                    transfer = transfer,
                    conn = conn,
                    session = session,
                    fileIndex = fileIndex,
                    header = pair.first,
                    payload = pair.second,
                    md = md,
                )
        }
        return keepReading
    }

    private suspend fun onStreamEof(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        fileIndex: Int,
    ) {
        val st = transfer.state
        config.diskExecutor.submit { session.flushPendingSync() }
        transfer.stateMutex.withLock {
            if (session.bitfield.allSet()) {
                tryCompleteIfReadyLocked(transfer, fileIndex)
            } else if (
                st.status == TransferStatus.TRANSFERRING &&
                config.controlLink.currentPeerEndpoint(st.peerDeviceId) != null
            ) {
                reRequestAfterInterruptionLocked(transfer)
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
                    callbacks.cancelLocked(transfer, TransferEngine.REASON_ERROR, NOTE_VERIFY_FAILED)
                } else {
                    reRequestAfterInterruptionLocked(transfer)
                }
            }
            return false
        }
        config.diskExecutor.submit { session.writeVerifiedBlock(idx, payload, header.sha256) }
        transfer.stateMutex.withLock {
            st.consecutiveBadBlocks = 0
            syncBitfieldSnapshot(st.files[fileIndex], session.bitfield)
            callbacks.publish(transfer)
        }
        return true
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
            callbacks.publish(transfer, NOTE_VERIFY_FAILED)
            runCatching {
                config.controlLink.sendControl(
                    st.peerDeviceId,
                    Cancel(st.transferId, TransferEngine.REASON_ERROR),
                )
            }
            callbacks.finalizeResources(transfer)
            return
        }
        st.transitionTo(TransferStatus.TRANSFERRING)
        st.resumeSeq += 1L
        val seq = st.resumeSeq
        callbacks.publish(transfer, NOTE_RETRYING_BAD_BLOCKS)
        config.controlLink.sendControl(
            st.peerDeviceId,
            Resume(st.transferId, fileIndex, seq, session.bitfield.toBase64()),
        )
        maybeClientOpenDataForReceive(transfer, fileIndex, seq)
    }

    private suspend fun exportAndAdvanceLocked(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        fileIndex: Int,
    ) {
        val st = transfer.state
        val fState = st.files[fileIndex]
        val exporter = transfer.exporter ?: config.exporterProvider()
        st.transitionTo(TransferStatus.SAVING)
        callbacks.publish(transfer, TransferEngine.STATUS_SAVING_FILES)

        val exported =
            config.diskExecutor.submit {
                session.closeHandles()
                val res = exporter.exportFile(session.partFile, session.relPath, session.isDir, null)
                session.deleteTempFiles()
                res
            }
        callbacks.recordExported(transfer, exported)
        fState.verified = true
        transfer.pendingCompleteRoot = null
        transfer.verifyFailures = 0
        config.controlLink.sendControl(st.peerDeviceId, Verified(st.transferId, fileIndex))

        val nextIndex = fileIndex + 1
        if (nextIndex < st.files.size) {
            st.transitionTo(TransferStatus.TRANSFERRING)
            prepareAndRequestFileLocked(transfer, nextIndex)
        } else {
            st.transitionTo(TransferStatus.COMPLETED)
            callbacks.publish(transfer, NOTE_COMPLETED)
            callbacks.finalizeResources(transfer)
        }
    }

    private suspend fun reRequestAfterInterruptionLocked(transfer: ActiveTransfer) {
        val st = transfer.state
        val session = transfer.stagingSession ?: return
        config.diskExecutor.submit { session.flushPendingSync() }
        st.resumeSeq += 1L
        val fIdx = st.currentFileIndex
        syncBitfieldSnapshot(st.files[fIdx], session.bitfield)
        callbacks.publish(transfer)
        config.controlLink.sendControl(
            st.peerDeviceId,
            Resume(st.transferId, fIdx, st.resumeSeq, session.bitfield.toBase64()),
        )
        maybeClientOpenDataForReceive(transfer, fIdx, st.resumeSeq)
    }

    companion object {
        private const val NOTE_RECEIVING = "Đang nhận tệp..."
        private const val NOTE_VERIFYING = "Đang kiểm tra toàn vẹn..."
        private const val NOTE_RETRYING_BAD_BLOCKS = "Đang tải lại khối lỗi..."
        private const val NOTE_COMPLETED = "Đã hoàn tất"
        private const val NOTE_VERIFY_FAILED = "Kiểm tra toàn vẹn thất bại"
    }
}
