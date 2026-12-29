package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.core.Links
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.util.concurrent.ConcurrentHashMap

/** Điều phối vòng lặp tự động kết nối lại với backoff lũy thừa khi lượt truyền bị đứt mạng (`RECONNECTING`). */
internal class PeerReconnectManager(
    private val scope: CoroutineScope,
    private val isActiveNode: () -> Boolean,
    private val isPeerOnline: (String) -> Boolean,
    private val shouldReconnectPeer: (String) -> Boolean,
    private val lookupTrustedLastAddress: (String) -> Pair<String, Int>?,
    private val lookupDiscovered: (String) -> DiscoveredDevice?,
    private val dialPeer: suspend (String, List<String>, Int) -> Unit,
) {
    private val jobs = ConcurrentHashMap<String, Job>()

    fun cancel(deviceId: String) {
        jobs.remove(deviceId)?.cancel()
    }

    fun cancelAll() {
        for (job in jobs.values) {
            job.cancel()
        }
        jobs.clear()
    }

    fun scheduleAll(
        deviceIds: Iterable<String>,
        forceImmediate: Boolean = false,
    ) {
        for (id in deviceIds) {
            scheduleIfNeeded(id, forceImmediate = forceImmediate)
        }
    }

    fun scheduleIfNeeded(
        deviceId: String,
        forceImmediate: Boolean = false,
    ) {
        if (!isActiveNode() || isPeerOnline(deviceId) || !shouldReconnectPeer(deviceId)) {
            return
        }
        if (forceImmediate) {
            jobs.remove(deviceId)?.cancel()
        } else if (jobs[deviceId]?.isActive == true) {
            return
        }
        val job = scope.launch { runBackoffLoop(deviceId, forceImmediate) }
        jobs.put(deviceId, job)?.cancel()
        job.invokeOnCompletion { jobs.remove(deviceId, job) }
    }

    private suspend fun runBackoffLoop(
        deviceId: String,
        immediateFirst: Boolean,
    ) {
        var backoffSec = FOREGROUND_RETRY_BASE_SEC
        var skipDelay = immediateFirst
        var keepTrying = true
        while (keepTrying && isActiveNode() && shouldReconnectPeer(deviceId) && !isPeerOnline(deviceId)) {
            if (!skipDelay) {
                delay((backoffSec * MILLIS_PER_SEC).toLong())
                backoffSec = minOf(backoffSec * BACKOFF_FACTOR, Links.RETRY_MAX)
            }
            skipDelay = false
            keepTrying = attemptReconnectOnce(deviceId)
        }
    }

    private suspend fun attemptReconnectOnce(deviceId: String): Boolean {
        if (!isActiveNode() || !shouldReconnectPeer(deviceId) || isPeerOnline(deviceId)) {
            return false
        }
        val target = resolveTargetEndpoint(deviceId) ?: return true
        val connected =
            try {
                dialPeer(deviceId, target.first, target.second)
                true
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                false
            }
        return !connected
    }

    private fun resolveTargetEndpoint(deviceId: String): Pair<List<String>, Int>? {
        val discovered = lookupDiscovered(deviceId)
        if (discovered != null && discovered.addresses.isNotEmpty()) {
            return discovered.addresses to discovered.port
        }
        val saved = lookupTrustedLastAddress(deviceId) ?: return null
        val port = if (saved.second in Links.MIN_PORT..Links.MAX_PORT) saved.second else TeleportClient.DEFAULT_PORT
        return listOf(saved.first) to port
    }

    companion object {
        private const val MILLIS_PER_SEC = 1000.0
        private const val FOREGROUND_RETRY_BASE_SEC = 2.0
        private const val BACKOFF_FACTOR = 2.0
    }
}

/** Đồng bộ đổi tên máy đã ghép đôi khi máy đó kết nối lại với tên mới trong `Hello`. */
internal fun syncTrustedPeerRename(
    trustStore: TrustStore,
    deviceId: String,
    currentName: String,
    helloName: String,
): String {
    val trimmed = helloName.trim()
    if (trimmed.isEmpty() || trimmed == currentName) {
        return currentName
    }
    return runCatching {
        trustStore.rename(deviceId, trimmed).name
    }.getOrDefault(currentName)
}

internal fun isTransferStatusActive(status: TransferStatus): Boolean =
    status == TransferStatus.QUEUED ||
        status == TransferStatus.WAITING ||
        status == TransferStatus.TRANSFERRING ||
        status == TransferStatus.PAUSED ||
        status == TransferStatus.VERIFYING ||
        status == TransferStatus.SAVING ||
        status == TransferStatus.RECONNECTING

internal fun hasActiveTransferSnapshots(transfers: List<TransferSnapshot>): Boolean =
    transfers.any { isTransferStatusActive(it.status) }

internal fun hasActiveTransferForPeer(
    transfers: List<TransferSnapshot>,
    deviceId: String,
): Boolean = transfers.any { it.peerDeviceId == deviceId && isTransferStatusActive(it.status) }

internal fun hasPendingTransferForPeer(
    transfers: List<TransferSnapshot>,
    deviceId: String,
): Boolean =
    transfers.any {
        it.peerDeviceId == deviceId &&
            (it.status == TransferStatus.RECONNECTING || it.status == TransferStatus.QUEUED)
    }

internal fun buildPeerStatusSnapshot(
    devices: List<io.github.tungkernel.teleport.trust.TrustedDevice>,
    onlineEndpoints: Map<String, ConnectedPeerEndpoint>,
    knownPeerOs: Map<String, String>,
    peerLastErrors: Map<String, String>,
    shortFpHexLen: Int,
): List<PeerStatus> =
    devices.map { d ->
        val ep = onlineEndpoints[d.deviceId]
        PeerStatus(
            deviceId = d.deviceId,
            name = d.name,
            shortFingerprint =
                io.github.tungkernel.teleport.trust.DeviceIdentity.formatFingerprint(
                    d.fingerprint.take(shortFpHexLen),
                ),
            online = ep != null,
            address = ep?.address ?: d.lastAddress?.first,
            port = ep?.port ?: d.lastAddress?.second,
            os = knownPeerOs[d.deviceId],
            lastConnectError = if (ep == null) peerLastErrors[d.deviceId] else null,
        )
    }

internal fun buildLocalHello(
    deviceId: String,
    deviceName: String,
    appVersion: String,
    osName: String,
): io.github.tungkernel.teleport.core.Hello =
    io.github.tungkernel.teleport.core.Hello(
        protocol = io.github.tungkernel.teleport.core.ProtocolConstants.PROTOCOL_VERSION,
        deviceId = deviceId,
        name = deviceName,
        appVersion = appVersion,
        os = osName,
        capabilities =
            listOf(
                io.github.tungkernel.teleport.core.MessageRules.CAP_SWARM_V1,
                io.github.tungkernel.teleport.core.MessageRules.CAP_PAUSE_V1,
                io.github.tungkernel.teleport.core.MessageRules.CAP_STREAM_V1,
                io.github.tungkernel.teleport.core.MessageRules.CAP_MULTI_STREAM_V1,
            ),
    )

internal fun createPairingResponderForNode(
    selfFingerprint: String,
    conn: io.github.tungkernel.teleport.net.TeleportConnection,
    nonce: ByteArray,
    existingFp: String?,
): io.github.tungkernel.teleport.core.PairingResponder =
    io.github.tungkernel.teleport.core.PairingResponder(
        selfFingerprint = selfFingerprint,
        peerHello = conn.peer.hello,
        nonceResponder = nonce,
        parsePeerCertPem = { pem ->
            runCatching { io.github.tungkernel.teleport.trust.DeviceIdentity.peerCertFromPem(pem) }
                .map { io.github.tungkernel.teleport.core.DeviceCert(it.deviceId, it.fingerprint, it.pem) }
                .getOrNull()
        },
        verifyProof = { cert, payload, sig ->
            val pc = io.github.tungkernel.teleport.trust.DeviceIdentity.peerCertFromPem(cert.pem)
            io.github.tungkernel.teleport.trust.DeviceIdentity.verifyPairingProof(pc, payload, sig)
        },
        existingTrustedFingerprint = existingFp,
    )

internal fun createPairingInitiatorForNode(
    identity: io.github.tungkernel.teleport.trust.Identity,
    keyWrapper: io.github.tungkernel.teleport.trust.PrivateKeyWrapper,
    conn: io.github.tungkernel.teleport.net.TeleportConnection,
    peerCert: io.github.tungkernel.teleport.trust.PeerCert,
    nonce: ByteArray,
    existingFp: String?,
): io.github.tungkernel.teleport.core.PairingInitiator =
    io.github.tungkernel.teleport.core.PairingInitiator(
        selfFingerprint = identity.fingerprint,
        selfCertPem = identity.certPem,
        peerCert =
            io.github.tungkernel.teleport.core.DeviceCert(
                peerCert.deviceId,
                peerCert.fingerprint,
                peerCert.pem,
            ),
        peerHello = conn.peer.hello,
        nonceInitiator = nonce,
        signer = { payload ->
            io.github.tungkernel.teleport.trust.DeviceIdentity.signPayload(identity, keyWrapper, payload)
        },
        existingTrustedFingerprint = existingFp,
    )

internal class PairingOutcomeHolder(
    var outcome: io.github.tungkernel.teleport.core.PairingOutcome =
        io.github.tungkernel.teleport.core.PairingOutcome.CONNECTION_LOST,
    var done: Boolean = false,
)

internal class PairingDriverContext(
    val conn: io.github.tungkernel.teleport.net.TeleportConnection,
    val handleFn: (
        io.github.tungkernel.teleport.core.PairingEvent,
        Double,
    ) -> List<io.github.tungkernel.teleport.core.PairingAction>,
    val holder: PairingOutcomeHolder,
    val responderSlot: io.github.tungkernel.teleport.core.PairingSlot? = null,
    val monotonicSec: () -> Double,
    val recordRecentCodes: (io.github.tungkernel.teleport.core.PairingSlot) -> Int,
    val awaitDecision: suspend (PairingPrompt) -> Boolean,
    val lookupExistingName: (String) -> String? = { null },
    val savePeer: (io.github.tungkernel.teleport.core.DeviceCert, String, String, String, Int) -> Unit,
)

internal suspend fun drivePairingActionsForNode(
    ctx: PairingDriverContext,
    actions: List<io.github.tungkernel.teleport.core.PairingAction>,
    now: Double,
) {
    var shownPrompt: PairingPrompt? = null
    for (action in actions) {
        when (action) {
            is io.github.tungkernel.teleport.core.PairingAction.SendMessage -> ctx.conn.writeMessage(action.message)
            is io.github.tungkernel.teleport.core.PairingAction.ShowCode -> {
                val recent = ctx.responderSlot?.let(ctx.recordRecentCodes) ?: 0
                shownPrompt =
                    PairingPrompt(
                        code = action.code,
                        formattedCode = action.formattedCode,
                        peerDeviceId = action.peerDeviceId,
                        peerName = action.peerName,
                        peerOs = action.peerOs,
                        isResponder = ctx.responderSlot != null,
                        peerAddress = ctx.conn.peer.address,
                        recentCodes = recent,
                        expiresAtMs =
                            System.currentTimeMillis() +
                                (io.github.tungkernel.teleport.core.PairingTimings.CONFIRM_TIMEOUT * 1000.0).toLong(),
                        knownName = ctx.lookupExistingName(action.peerDeviceId),
                    )
            }
            is io.github.tungkernel.teleport.core.PairingAction.SavePeer ->
                ctx.savePeer(
                    action.peer,
                    action.peerName,
                    ctx.conn.peer.hello.os,
                    ctx.conn.peer.address,
                    if (ctx.conn.isServer) 0 else ctx.conn.peer.port,
                )
            is io.github.tungkernel.teleport.core.PairingAction.Close -> {
                ctx.holder.outcome = action.outcome
                ctx.holder.done = true
            }
            else -> Unit
        }
    }
    if (shownPrompt != null) {
        val accepted = ctx.awaitDecision(shownPrompt)
        val event =
            if (accepted) {
                io.github.tungkernel.teleport.core.PairingEvent.UserConfirmed
            } else {
                io.github.tungkernel.teleport.core.PairingEvent.UserRejected
            }
        val nextNow = maxOf(now + PAIRING_MIN_STEP_SEC, ctx.monotonicSec())
        drivePairingActionsForNode(ctx, ctx.handleFn(event, nextNow), nextNow)
    }
}

internal suspend fun runPairingSessionLoop(
    ctx: PairingDriverContext,
    initialEvent: io.github.tungkernel.teleport.core.PairingEvent,
) {
    var now = ctx.monotonicSec()
    drivePairingActionsForNode(ctx, ctx.handleFn(initialEvent, now), now)
    while (!ctx.holder.done) {
        val next = ctx.conn.readMessage() ?: break
        now = maxOf(now + PAIRING_MIN_STEP_SEC, ctx.monotonicSec())
        val nextEvent = io.github.tungkernel.teleport.core.PairingEvent.MessageReceived(next)
        drivePairingActionsForNode(ctx, ctx.handleFn(nextEvent, now), now)
    }
}

internal fun persistPairedPeerDevice(
    trustStore: TrustStore,
    peer: io.github.tungkernel.teleport.core.DeviceCert,
    peerName: String,
    peerAddress: String,
    peerPort: Int,
): io.github.tungkernel.teleport.trust.PeerCert {
    val verified = io.github.tungkernel.teleport.trust.DeviceIdentity.peerCertFromPem(peer.pem)
    val safeName =
        runCatching { io.github.tungkernel.teleport.core.MessageRules.validateDeviceName(peerName) }
            .getOrDefault("Thiết bị")
    trustStore.add(verified, safeName)
    if (peerAddress.isNotBlank() && peerPort in Links.MIN_PORT..Links.MAX_PORT) {
        runCatching { trustStore.setLastAddress(verified.deviceId, peerAddress, peerPort) }
    }
    return verified
}

internal fun recordTransferHistorySnapshot(
    history: MutableList<TransferSnapshot>,
    snapshot: TransferSnapshot,
) {
    history.removeAll { it.transferId == snapshot.transferId }
    history.add(snapshot)
    if (history.size > HistoryStore.MAX_TRANSFER_ENTRIES) {
        val drop = history.size - HistoryStore.MAX_TRANSFER_ENTRIES
        repeat(drop) { history.removeAt(0) }
    }
}

private const val PAIRING_MIN_STEP_SEC = 0.001
