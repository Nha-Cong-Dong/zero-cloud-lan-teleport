package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.BlockHeader
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Cancel
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.Delta
import io.github.tungkernel.teleport.core.DeltaMatch
import io.github.tungkernel.teleport.core.Filenames
import io.github.tungkernel.teleport.core.TransferConstants
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.Verified
import io.github.tungkernel.teleport.net.ConnectionLostError
import io.github.tungkernel.teleport.net.TeleportConnection
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.File
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

internal interface ReceiverCallbacks {
    fun publish(
        transfer: ActiveTransfer,
        noteKey: TransferNoteKey? = null,
    )

    fun recordExported(
        transfer: ActiveTransfer,
        exported: ExportedFile,
    )

    suspend fun cancelLocked(
        transfer: ActiveTransfer,
        reason: String,
        noteKey: TransferNoteKey,
    ): CleanupResources?

    fun detachResourcesLocked(transfer: ActiveTransfer): CleanupResources

    suspend fun completeCleanup(resources: CleanupResources)
}

/** Thực thi luồng nhận khối, kiểm tra toàn vẹn Merkle trên đĩa và xuất tệp cho [TransferEngine]. */
internal class TransferReceiver(
    private val config: TransferEngineConfig,
    private val scope: CoroutineScope,
    private val callbacks: ReceiverCallbacks,
    private val resumeSequencer: ResumeSequencer,
    private val beforeVerifyHookProvider: () -> (suspend (String, Int, File) -> Unit)?,
) {
    suspend fun sendResumeForTransferLocked(
        transfer: ActiveTransfer,
        fileIndex: Int,
        bitfieldBase64: String,
    ): Long = resumeSequencer.sendResume(transfer, fileIndex, bitfieldBase64, config.controlLink)

    suspend fun prepareAndRequestFileLocked(
        transfer: ActiveTransfer,
        fileIndex: Int,
    ) {
        val st = transfer.state
        val fState = st.files[fileIndex]
        st.currentFileIndex = fileIndex
        clearPendingDeltaState(transfer)
        val session =
            StagingFileSession(
                transferDir = File(config.stagingRoot, st.transferId),
                transferId = st.transferId,
                fileIndex = fileIndex,
                fileSize = fState.entry.size,
                relPath = fState.sanitizedRelPath,
                isDir = fState.entry.isDir,
            )
        val manifest =
            PendingTransferManifest(
                transferId = st.transferId,
                peerDeviceId = st.peerDeviceId,
                peerName = transfer.peerName,
                currentFileIndex = fileIndex,
                resumeSeq = st.resumeSeq.coerceAtLeast(1L),
                updatedAtMs = System.currentTimeMillis(),
                files = st.files.map { it.entry },
            )
        config.diskExecutor.submit {
            session.openOrResume()
            TransferManifestStore.save(session.transferDir, manifest)
        }
        transfer.stagingSession = session
        syncBitfieldSnapshot(fState, session.bitfield)
        callbacks.publish(transfer, TransferNoteKey.RECEIVING)
        if (tryStartDeltaProbeLocked(transfer, session, fileIndex)) {
            return
        }
        sendResumeAndMaybeOpenDataLocked(transfer, session, fileIndex)
    }

    private suspend fun sendResumeAndMaybeOpenDataLocked(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        fileIndex: Int,
    ) {
        val st = transfer.state
        val fState = st.files[fileIndex]
        val seq =
            try {
                sendResumeForTransferLocked(transfer, fileIndex, session.bitfield.toBase64())
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                st.transitionTo(TransferStatus.RECONNECTING)
                callbacks.publish(transfer, TransferNoteKey.RECONNECTING)
                return
            }
        if (!fState.entry.isDir && !session.bitfield.allSet()) {
            maybeClientOpenDataForReceive(transfer, fileIndex, seq)
        }
    }

    private suspend fun tryStartDeltaProbeLocked(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        fileIndex: Int,
    ): Boolean {
        val deltaStore = config.deltaIndexStore ?: return false
        val st = transfer.state
        val fState = st.files[fileIndex]
        val eligible =
            transfer.deltaEnabled &&
                config.settingsProvider().deltaSyncEnabled &&
                !fState.entry.isDir &&
                session.blockCount >= 2 &&
                session.bitfield.count() == 0
        if (!eligible) {
            return false
        }
        val basis = deltaStore.lookupBasis(fState.entry.name, fState.sanitizedRelPath) ?: return false
        val sample = Delta.sampleBlockIndices(session.blockCount)
        val deltaSeq = resumeSequencer.allocateSeq(st.peerDeviceId)
        val probe =
            config.diskExecutor.submit {
                deltaStore.buildProbeForIndices(st.transferId, fileIndex, deltaSeq, basis, session.fileSize, sample)
            } ?: return false
        transfer.pendingDeltaBasis = basis
        transfer.pendingDeltaProbed = sample
        transfer.pendingDeltaSeq = deltaSeq
        return try {
            config.controlLink.sendControl(st.peerDeviceId, probe)
            true
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            clearPendingDeltaState(transfer)
            false
        }
    }

    suspend fun handleDeltaMatch(
        transfer: ActiveTransfer,
        match: DeltaMatch,
    ) {
        val deltaStore = config.deltaIndexStore ?: return
        val pending =
            transfer.stateMutex.withLock {
                val st = transfer.state
                val session = transfer.stagingSession
                val basis = transfer.pendingDeltaBasis
                val ok =
                    st.status == TransferStatus.TRANSFERRING &&
                        session != null &&
                        basis != null &&
                        match.fileIndex == st.currentFileIndex &&
                        match.seq == transfer.pendingDeltaSeq
                if (!ok) null else Pair(session!!, basis!!)
            } ?: return
        val (session, basis) = pending
        if (match.matched.isNotEmpty()) {
            config.diskExecutor.submit { deltaStore.copyMatchedBlocks(basis, session, match.matched) }
        }
        transfer.stateMutex.withLock {
            val st = transfer.state
            if (st.status != TransferStatus.TRANSFERRING || transfer.stagingSession !== session) {
                return
            }
            syncBitfieldSnapshot(st.files[match.fileIndex], session.bitfield)
            callbacks.publish(transfer, TransferNoteKey.RECEIVING)
            val nextBatch =
                if (match.matched.isNotEmpty()) {
                    Delta.remainingBatches(session.blockCount, transfer.pendingDeltaProbed).firstOrNull()
                } else {
                    null
                }
            if (nextBatch != null) {
                val probe =
                    config.diskExecutor.submit {
                        deltaStore.buildProbeForIndices(
                            st.transferId,
                            match.fileIndex,
                            transfer.pendingDeltaSeq,
                            basis,
                            session.fileSize,
                            nextBatch,
                        )
                    }
                if (probe != null) {
                    transfer.pendingDeltaProbed = transfer.pendingDeltaProbed + nextBatch
                    runCatching { config.controlLink.sendControl(st.peerDeviceId, probe) }
                        .onSuccess { return }
                }
            }
            transfer.pendingDeltaBasis = null
            transfer.pendingDeltaProbed = emptyList()
            sendResumeAndMaybeOpenDataLocked(transfer, session, match.fileIndex)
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
                val valid =
                    s != null &&
                        st.status == TransferStatus.TRANSFERRING &&
                        opening.fileIndex == st.currentFileIndex &&
                        opening.resumeSeq == st.resumeSeq
                if (!valid) {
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

    /**
     * Kiểm tra toàn vẹn Merkle trên đĩa và xuất tệp nếu đủ khối; nhả `stateMutex` trong lúc chạy I/O đĩa
     * nặng để thao tác Hủy / ngắt kết nối không bị treo chờ copy tệp lớn.
     */
    suspend fun tryCompleteIfReady(
        transfer: ActiveTransfer,
        fileIndex: Int,
    ) {
        val snapshot =
            transfer.stateMutex.withLock {
                val st = transfer.state
                val expectedRoot = transfer.pendingCompleteRoot ?: return
                val session = transfer.stagingSession ?: return
                val wrongFile = fileIndex != st.currentFileIndex || !session.bitfield.allSet()
                if (wrongFile || st.status != TransferStatus.TRANSFERRING) {
                    return
                }
                st.transitionTo(TransferStatus.VERIFYING)
                callbacks.publish(transfer, TransferNoteKey.VERIFYING)
                session to expectedRoot
            }
        val (session, expectedRoot) = snapshot
        val outcome = runDiskVerification(transfer, session, fileIndex, expectedRoot)
        if (outcome == null) {
            return
        }
        when (outcome) {
            is DiskVerifyOutcome.Valid -> {
                transfer.verifiedRoots[fileIndex] = expectedRoot
                exportAndAdvance(transfer, session, fileIndex, expectedRoot)
            }
            is DiskVerifyOutcome.BadBlocks, DiskVerifyOutcome.RootMismatch -> {
                val cleanup =
                    transfer.stateMutex.withLock {
                        if (transfer.state.status != TransferStatus.VERIFYING || transfer.stagingSession !== session) {
                            null
                        } else {
                            handleVerificationMismatchLocked(transfer, session, fileIndex)
                        }
                    }
                cleanup?.let { callbacks.completeCleanup(it) }
            }
        }
    }

    private suspend fun runDiskVerification(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        fileIndex: Int,
        expectedRoot: String,
    ): DiskVerifyOutcome? {
        return try {
            beforeVerifyHookProvider()?.invoke(transfer.state.transferId, fileIndex, session.partFile)
            config.diskExecutor.submit { session.verifyOnDisk(expectedRoot) }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            val cleanup =
                transfer.stateMutex.withLock {
                    if (transfer.state.status == TransferStatus.VERIFYING) {
                        transfer.state.failureDetail = TransferFailureDetail.VERIFY_FAILED
                        transfer.state.transitionTo(TransferStatus.FAILED)
                        callbacks.publish(transfer, TransferNoteKey.VERIFY_FAILED)
                    }
                    callbacks.detachResourcesLocked(transfer)
                }
            callbacks.completeCleanup(cleanup)
            null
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
        val shouldComplete =
            transfer.stateMutex.withLock {
                if (session.bitfield.allSet()) {
                    true
                } else {
                    if (
                        st.status == TransferStatus.TRANSFERRING &&
                        config.controlLink.currentPeerEndpoint(st.peerDeviceId) != null
                    ) {
                        reRequestAfterInterruptionLocked(transfer)
                    }
                    false
                }
            }
        if (shouldComplete) {
            tryCompleteIfReady(transfer, fileIndex)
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
            val cleanup =
                transfer.stateMutex.withLock {
                    st.consecutiveBadBlocks += 1
                    conn.abort()
                    if (st.consecutiveBadBlocks > TransferConstants.MAX_BAD_BLOCKS) {
                        st.failureDetail = TransferFailureDetail.CORRUPT_BLOCKS
                        callbacks.cancelLocked(
                            transfer,
                            TransferEngine.REASON_ERROR,
                            TransferNoteKey.VERIFY_FAILED,
                        )
                    } else {
                        reRequestAfterInterruptionLocked(transfer)
                        null
                    }
                }
            cleanup?.let { callbacks.completeCleanup(it) }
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
    ): CleanupResources? {
        val st = transfer.state
        transfer.verifyFailures += 1
        transfer.pendingCompleteRoot = null
        syncBitfieldSnapshot(st.files[fileIndex], session.bitfield)
        if (transfer.verifyFailures > TransferConstants.MAX_VERIFY_FAILURES) {
            st.failureDetail = TransferFailureDetail.VERIFY_FAILED
            st.transitionTo(TransferStatus.FAILED)
            callbacks.publish(transfer, TransferNoteKey.VERIFY_FAILED)
            val cleanup = callbacks.detachResourcesLocked(transfer)
            runCatching {
                config.controlLink.sendControl(
                    st.peerDeviceId,
                    Cancel(st.transferId, TransferEngine.REASON_ERROR),
                )
            }
            return cleanup
        }
        st.transitionTo(TransferStatus.TRANSFERRING)
        callbacks.publish(transfer, TransferNoteKey.RETRYING_BAD_BLOCKS)
        val seq = sendResumeForTransferLocked(transfer, fileIndex, session.bitfield.toBase64())
        maybeClientOpenDataForReceive(transfer, fileIndex, seq)
        return null
    }

    private suspend fun exportAndAdvance(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        fileIndex: Int,
        verifiedRootHex: String,
    ) {
        val exporter =
            transfer.stateMutex.withLock {
                val st = transfer.state
                if (st.status != TransferStatus.VERIFYING || transfer.stagingSession !== session) {
                    return
                }
                st.transitionTo(TransferStatus.SAVING)
                callbacks.publish(transfer, TransferNoteKey.SAVING_FILES)
                transfer.exporter
                    ?: config.exporterForPeerProvider?.invoke(st.peerDeviceId)
                    ?: config.exporterProvider()
            }

        val exported = runExportJob(transfer, session, exporter, verifiedRootHex) ?: return

        val cleanupToRun =
            try {
                transfer.stateMutex.withLock {
                    finishExportedFileLocked(transfer, session, fileIndex, exported)
                }
            } catch (e: CancellationException) {
                val cleanup = failAfterSaving(transfer)
                cleanup?.let { callbacks.completeCleanup(it) }
                throw e
            } catch (_: Throwable) {
                failAfterSaving(transfer)
            }
        cleanupToRun?.let { callbacks.completeCleanup(it) }
    }

    private suspend fun runExportJob(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        exporter: ReceiveExporter,
        verifiedRootHex: String,
    ): ExportedFile? =
        try {
            val exportRelPath = resolveExportRelPath(transfer, session.relPath)
            config.diskExecutor.submit {
                session.closeHandles()
                val mime = guessMimeType(session.relPath)
                val res = exporter.exportFile(session.partFile, exportRelPath, session.isDir, mime)
                if (!session.isDir && !res.location.startsWith("content://")) {
                    config.deltaIndexStore?.record(
                        name = res.displayName,
                        relPath = session.relPath,
                        localFile = File(res.location),
                        merkleRoot = verifiedRootHex,
                    )
                }
                session.deleteTempFiles()
                res
            }
        } catch (e: CancellationException) {
            withContext(NonCancellable) {
                val cleanup = failAfterSaving(transfer)
                callbacks.completeCleanup(cleanup)
            }
            throw e
        } catch (_: Throwable) {
            val cleanup = failAfterSaving(transfer)
            callbacks.completeCleanup(cleanup)
            null
        }

    private fun resolveExportRelPath(
        transfer: ActiveTransfer,
        relPath: String,
    ): String {
        if (!config.settingsProvider().subfolderPerTransfer || transfer.state.files.size <= 1) {
            return relPath
        }
        val safePeer = Filenames.prepareOutgoingName(transfer.peerName).ifBlank { "Device" }
        val stamp = SimpleDateFormat("yyyy-MM-dd HH-mm", Locale.US).format(Date(transfer.createdAtMs))
        val folder = "$safePeer ($stamp)"
        return "$folder/$relPath"
    }

    private suspend fun finishExportedFileLocked(
        transfer: ActiveTransfer,
        session: StagingFileSession,
        fileIndex: Int,
        exported: ExportedFile,
    ): CleanupResources? {
        val st = transfer.state
        if (st.status != TransferStatus.SAVING || transfer.stagingSession !== session) {
            return null
        }
        val fState = st.files[fileIndex]
        callbacks.recordExported(transfer, exported)
        fState.verified = true
        transfer.pendingCompleteRoot = null
        transfer.verifyFailures = 0

        val nextIndex = fileIndex + 1
        if (nextIndex >= st.files.size) {
            sendVerifiedSafely(st.peerDeviceId, st.transferId, fileIndex)
            st.transitionTo(TransferStatus.COMPLETED)
            callbacks.publish(transfer, TransferNoteKey.COMPLETED)
            return callbacks.detachResourcesLocked(transfer)
        }

        val sentVerified = sendVerifiedSafely(st.peerDeviceId, st.transferId, fileIndex)
        if (!sentVerified) {
            transfer.pendingVerifiedFileIndices.addLast(fileIndex)
            st.currentFileIndex = nextIndex
            transfer.stagingSession = null
            persistReceiveManifestLocked(transfer, nextIndex)
            st.transitionTo(TransferStatus.RECONNECTING)
            callbacks.publish(transfer, TransferNoteKey.RECONNECTING)
            return null
        }

        st.transitionTo(TransferStatus.TRANSFERRING)
        prepareAndRequestFileLocked(transfer, nextIndex)
        return null
    }

    private suspend fun sendVerifiedSafely(
        peerDeviceId: String,
        transferId: String,
        fileIndex: Int,
    ): Boolean =
        try {
            config.controlLink.sendControl(peerDeviceId, Verified(transferId, fileIndex))
            true
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            false
        }

    private suspend fun persistReceiveManifestLocked(
        transfer: ActiveTransfer,
        nextIndex: Int,
    ) {
        val st = transfer.state
        val manifest =
            PendingTransferManifest(
                transferId = st.transferId,
                peerDeviceId = st.peerDeviceId,
                peerName = transfer.peerName,
                currentFileIndex = nextIndex,
                resumeSeq = st.resumeSeq,
                updatedAtMs = System.currentTimeMillis(),
                files = st.files.map { it.entry },
            )
        val transferDir = File(config.stagingRoot, st.transferId)
        runCatching {
            config.diskExecutor.submit {
                TransferManifestStore.save(transferDir, manifest)
            }
        }
    }

    private suspend fun failAfterSaving(transfer: ActiveTransfer): CleanupResources =
        transfer.stateMutex.withLock {
            if (transfer.state.status == TransferStatus.SAVING ||
                transfer.state.status == TransferStatus.TRANSFERRING
            ) {
                transfer.state.transitionTo(TransferStatus.FAILED)
                callbacks.publish(transfer, TransferNoteKey.TRANSFER_FAILED)
            }
            callbacks.detachResourcesLocked(transfer)
        }

    private suspend fun reRequestAfterInterruptionLocked(transfer: ActiveTransfer) {
        val st = transfer.state
        val session = transfer.stagingSession ?: return
        config.diskExecutor.submit { session.flushPendingSync() }
        val fIdx = st.currentFileIndex
        syncBitfieldSnapshot(st.files[fIdx], session.bitfield)
        callbacks.publish(transfer)
        try {
            val seq = sendResumeForTransferLocked(transfer, fIdx, session.bitfield.toBase64())
            maybeClientOpenDataForReceive(transfer, fIdx, seq)
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Kết nối điều khiển đã đứt trong lúc gửi Resume; chờ bước nối lại xử lý.
        }
    }
}
