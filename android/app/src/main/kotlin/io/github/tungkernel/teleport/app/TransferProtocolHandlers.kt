package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Cancel
import io.github.tungkernel.teleport.core.ChatText
import io.github.tungkernel.teleport.core.DeltaMatch
import io.github.tungkernel.teleport.core.DeltaProbe
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.Merkle
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.Offer
import io.github.tungkernel.teleport.core.ReceiptFile
import io.github.tungkernel.teleport.core.SwarmOffer
import io.github.tungkernel.teleport.core.TransferPause
import io.github.tungkernel.teleport.core.TransferResume
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.splitOfferForWire
import io.github.tungkernel.teleport.core.toHexLower
import kotlinx.coroutines.sync.withLock

internal suspend fun replyUnknownTransferSafely(
    controlLink: ControlLinkProvider,
    peerDeviceId: String,
    transferId: String,
) {
    runCatching {
        controlLink.sendControl(
            peerDeviceId,
            Cancel(transferId = transferId, reason = TransferEngine.REASON_UNKNOWN_TRANSFER),
        )
    }
}

internal suspend fun pauseTransferLocal(
    transfer: ActiveTransfer,
    config: TransferEngineConfig,
    setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    publish: () -> Unit,
) {
    val shouldNotifyPeer: Boolean
    val peerId = transfer.state.peerDeviceId
    val transferId = transfer.state.transferId
    transfer.stateMutex.withLock {
        val st = transfer.state
        if (st.status != TransferStatus.TRANSFERRING && st.status != TransferStatus.RECONNECTING) {
            return
        }
        transfer.dataJob?.cancel()
        transfer.dataJob = null
        transfer.activeDataConn?.abort()
        transfer.activeDataConn = null
        transfer.streamSend?.close()
        transfer.streamSend = null
        transfer.streamRecv?.close()
        transfer.streamRecv = null
        val session = transfer.stagingSession
        if (session != null) {
            config.diskExecutor.submit { session.flushPendingSync() }
        }
        st.transitionTo(TransferStatus.PAUSED)
        setNote(transfer, TransferNoteKey.PAUSED)
        publish()
        shouldNotifyPeer = peerSupportsPause(config.controlLink, peerId)
    }
    if (shouldNotifyPeer) {
        runCatching { config.controlLink.sendControl(peerId, TransferPause(transferId)) }
    }
}

internal suspend fun resumeTransferLocal(
    transfer: ActiveTransfer,
    config: TransferEngineConfig,
    receiver: TransferReceiver,
    setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    publish: () -> Unit,
) {
    val peerId = transfer.state.peerDeviceId
    val transferId = transfer.state.transferId
    val notifyPeer = peerSupportsPause(config.controlLink, peerId)
    transfer.stateMutex.withLock {
        val st = transfer.state
        if (st.status != TransferStatus.PAUSED) {
            return
        }
        if (config.controlLink.currentPeerEndpoint(peerId) == null) {
            st.transitionTo(TransferStatus.RECONNECTING)
            setNote(transfer, TransferNoteKey.RECONNECTING)
            publish()
            return
        }
        if (notifyPeer) {
            runCatching { config.controlLink.sendControl(peerId, TransferResume(transferId)) }
        }
        resumeActiveTransferLocked(transfer, receiver, setNote, publish)
    }
}

internal suspend fun applyIncomingTransferPause(
    peerDeviceId: String,
    msg: TransferPause,
    activeTransfers: Map<String, ActiveTransfer>,
    config: TransferEngineConfig,
    setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    publish: () -> Unit,
) {
    val transfer = activeTransfers[msg.transferId]
    if (transfer == null) {
        replyUnknownTransferSafely(config.controlLink, peerDeviceId, msg.transferId)
        return
    }
    transfer.stateMutex.withLock {
        val st = transfer.state
        if (st.peerDeviceId != peerDeviceId) {
            return
        }
        if (st.status == TransferStatus.TRANSFERRING || st.status == TransferStatus.RECONNECTING) {
            transfer.dataJob?.cancel()
            transfer.dataJob = null
            transfer.activeDataConn?.abort()
            transfer.activeDataConn = null
            transfer.streamSend?.close()
            transfer.streamSend = null
            transfer.streamRecv?.close()
            transfer.streamRecv = null
            val session = transfer.stagingSession
            if (session != null) {
                config.diskExecutor.submit { session.flushPendingSync() }
            }
            st.transitionTo(TransferStatus.PAUSED)
            setNote(transfer, TransferNoteKey.PAUSED)
            publish()
        }
    }
}

internal suspend fun applyIncomingTransferResume(
    peerDeviceId: String,
    msg: TransferResume,
    activeTransfers: Map<String, ActiveTransfer>,
    config: TransferEngineConfig,
    receiver: TransferReceiver,
    setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    publish: () -> Unit,
) {
    val transfer = activeTransfers[msg.transferId]
    if (transfer == null) {
        replyUnknownTransferSafely(config.controlLink, peerDeviceId, msg.transferId)
        return
    }
    transfer.stateMutex.withLock {
        val st = transfer.state
        if (st.peerDeviceId != peerDeviceId) {
            return
        }
        // Nếu TransferPause trước đó bị lỡ khi bên nhận chưa vào TRANSFERRING,
        // bên gửi vẫn có thể đã bỏ qua Resume cũ; đồng bộ lại ngay khi nhận TransferResume.
        val shouldResyncRecv = st.direction == Direction.RECEIVE && st.status == TransferStatus.TRANSFERRING
        if (st.status != TransferStatus.PAUSED && !shouldResyncRecv) {
            return
        }
        resumeActiveTransferLocked(transfer, receiver, setNote, publish)
    }
}

internal suspend fun applyIncomingDeltaProbe(
    peerDeviceId: String,
    probe: DeltaProbe,
    activeTransfers: Map<String, ActiveTransfer>,
    config: TransferEngineConfig,
) {
    val transfer = activeTransfers[probe.transferId]
    if (transfer == null) {
        replyUnknownTransferSafely(config.controlLink, peerDeviceId, probe.transferId)
        return
    }
    val source =
        transfer.stateMutex.withLock {
            val st = transfer.state
            if (st.direction != Direction.SEND || st.peerDeviceId != peerDeviceId) {
                return
            }
            transfer.sendSources.getOrNull(probe.fileIndex)
        } ?: return
    val deltaStore = config.deltaIndexStore
    val matched =
        if (deltaStore != null) {
            config.diskExecutor.submit { deltaStore.evaluateProbe(source, probe) }
        } else {
            emptyList()
        }
    runCatching {
        config.controlLink.sendControl(
            peerDeviceId,
            DeltaMatch(
                transferId = probe.transferId,
                fileIndex = probe.fileIndex,
                seq = probe.seq,
                matched = matched,
            ),
        )
    }
}

internal suspend fun resyncSendTransferOnReconnectLocked(
    transfer: ActiveTransfer,
    peerDeviceId: String,
    config: TransferEngineConfig,
    setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    publish: () -> Unit,
) {
    val st = transfer.state
    when (st.status) {
        TransferStatus.WAITING -> {
            val entries = transfer.pendingOfferEntries ?: st.files.map { it.entry }
            val offer =
                Offer(
                    transferId = st.transferId,
                    blockSize = io.github.tungkernel.teleport.core.Blocks.BLOCK_SIZE,
                    files = entries,
                    delta = config.settingsProvider().deltaSyncEnabled,
                    swarm = transfer.swarmOffer,
                )
            runCatching {
                for (wireMsg in splitOfferForWire(offer)) {
                    config.controlLink.sendControl(peerDeviceId, wireMsg)
                }
            }
        }
        TransferStatus.RECONNECTING -> {
            st.transitionTo(TransferStatus.TRANSFERRING)
            val pendingComplete = transfer.lastSentComplete
            val curFile = st.files.getOrNull(st.currentFileIndex)
            val resendComplete =
                pendingComplete != null &&
                    pendingComplete.fileIndex == st.currentFileIndex &&
                    curFile?.verified == false
            if (resendComplete) {
                setNote(transfer, TransferNoteKey.SENDING)
                publish()
                runCatching { config.controlLink.sendControl(peerDeviceId, pendingComplete!!) }
            } else {
                setNote(transfer, TransferNoteKey.WAITING_RESUME)
                publish()
            }
        }
        else -> Unit
    }
}

private suspend fun resumeActiveTransferLocked(
    transfer: ActiveTransfer,
    receiver: TransferReceiver,
    setNote: (ActiveTransfer, TransferNoteKey) -> Unit,
    publish: () -> Unit,
) {
    val st = transfer.state
    if (st.direction == Direction.RECEIVE) {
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
    } else {
        st.transitionTo(TransferStatus.TRANSFERRING)
        setNote(transfer, TransferNoteKey.WAITING_RESUME)
        publish()
    }
}

private fun peerSupportsPause(
    controlLink: ControlLinkProvider,
    peerDeviceId: String,
): Boolean {
    val caps = controlLink.currentPeerEndpoint(peerDeviceId)?.peerCapabilities.orEmpty()
    return MessageRules.CAP_PAUSE_V1 in caps
}

internal suspend fun sendFilesToPeersImpl(
    targets: List<Pair<String, String>>,
    sourcesProvider: (String) -> List<SendFileSource>,
    controlLink: ControlLinkProvider,
    sendOne: suspend (String, String, List<SendFileSource>, SwarmOffer?) -> String,
): List<String> {
    if (targets.isEmpty()) {
        return emptyList()
    }
    val groupId =
        if (targets.size >= 2) {
            java.util.UUID.randomUUID().toString().replace("-", "")
        } else {
            null
        }
    val swarmPeerIds =
        if (groupId != null) {
            targets.map { it.first }.distinct().take(MessageRules.MAX_SWARM_PEERS)
        } else {
            emptyList()
        }
    val ids = ArrayList<String>(targets.size)
    for ((peerId, peerName) in targets) {
        val sources = sourcesProvider(peerId)
        val peerCaps = controlLink.currentPeerEndpoint(peerId)?.peerCapabilities.orEmpty()
        val swarmOffer =
            if (groupId != null && swarmPeerIds.size >= 2 && MessageRules.CAP_SWARM_V1 in peerCaps) {
                SwarmOffer(groupId = groupId, peers = swarmPeerIds)
            } else {
                null
            }
        ids.add(sendOne(peerId, peerName, sources, swarmOffer))
    }
    return ids
}

internal suspend fun clearOrphanStagingDirsImpl(
    stagingRoot: java.io.File,
    activeTransfers: Map<String, ActiveTransfer>,
    diskExecutor: DiskExecutor,
) {
    val keepIds =
        activeTransfers.values
            .filter { !isTerminalTransferStatus(it.state.status) }
            .map { it.state.transferId }
            .toSet()
    diskExecutor.submit {
        val children = stagingRoot.listFiles() ?: return@submit
        for (child in children) {
            if (child.name !in keepIds) {
                runCatching { child.deleteRecursively() }
            }
        }
    }
}

internal suspend fun applyIncomingDeltaMatchImpl(
    peerDeviceId: String,
    match: DeltaMatch,
    activeTransfers: Map<String, ActiveTransfer>,
    controlLink: ControlLinkProvider,
    receiver: TransferReceiver,
) {
    val transfer = activeTransfers[match.transferId]
    if (transfer == null) {
        replyUnknownTransferSafely(controlLink, peerDeviceId, match.transferId)
        return
    }
    receiver.handleDeltaMatch(transfer, match)
}

internal fun shouldAcceptIncomingControlLink(
    selfDeviceId: String,
    peerDeviceId: String,
    existingConnectedAtMs: Long,
    existingIsServer: Boolean,
    incomingIsServer: Boolean,
    nowMs: Long,
    replaceAfterMs: Long,
): Boolean {
    val ageMs = nowMs - existingConnectedAtMs
    val incomingLocal = !incomingIsServer
    val existingLocal = !existingIsServer
    return (ageMs >= replaceAfterMs) ||
        (existingLocal == incomingLocal) ||
        if (incomingLocal) selfDeviceId < peerDeviceId else peerDeviceId < selfDeviceId
}

internal fun saveReceiptForCompletedTransfer(
    configDir: java.io.File,
    identity: io.github.tungkernel.teleport.trust.Identity,
    keyWrapper: io.github.tungkernel.teleport.trust.PrivateKeyWrapper,
    diskExecutor: DiskExecutor,
    snapshot: TransferSnapshot,
    verifiedRoots: Map<Int, String>,
) {
    val emptyRoot = Merkle.EMPTY_ROOT.toHexLower()
    val receiptFiles =
        snapshot.files.mapIndexedNotNull { idx, f ->
            if (f.isDir) {
                null
            } else {
                val root = verifiedRoots[idx] ?: if (f.size == 0L) emptyRoot else null
                root?.let {
                    ReceiptFile(
                        name = f.relPath.ifBlank { f.name },
                        size = f.size,
                        merkleRoot = it,
                    )
                }
            }
        }
    if (receiptFiles.isEmpty()) {
        return
    }
    diskExecutor.enqueue {
        ReceiptStore.createAndSave(
            configDir = configDir,
            identity = identity,
            keyWrapper = keyWrapper,
            request =
                ReceiptSaveRequest(
                    transferId = snapshot.transferId,
                    direction = snapshot.direction,
                    peerDeviceId = snapshot.peerDeviceId,
                    peerName = snapshot.peerName,
                    files = receiptFiles,
                ),
        )
    }
}

internal suspend fun flushQueuedChatsImpl(
    deviceId: String,
    pending: List<ChatEntry>,
    controlLink: ControlLinkProvider,
): Set<String> {
    if (pending.isEmpty()) {
        return emptySet()
    }
    val sentIds = HashSet<String>()
    for (entry in pending) {
        val ok =
            runCatching {
                controlLink.sendControl(deviceId, ChatText(msgId = entry.msgId, text = entry.text))
            }.isSuccess
        if (ok) {
            sentIds.add(entry.msgId)
        } else {
            break
        }
    }
    return sentIds
}
