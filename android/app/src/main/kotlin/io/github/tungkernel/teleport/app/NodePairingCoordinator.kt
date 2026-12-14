package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.AbortReason
import io.github.tungkernel.teleport.core.DeviceCert
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.PairAbort
import io.github.tungkernel.teleport.core.PairRequest
import io.github.tungkernel.teleport.core.PairingAction
import io.github.tungkernel.teleport.core.PairingCode
import io.github.tungkernel.teleport.core.PairingDecision
import io.github.tungkernel.teleport.core.PairingEvent
import io.github.tungkernel.teleport.core.PairingGate
import io.github.tungkernel.teleport.core.PairingOutcome
import io.github.tungkernel.teleport.core.PairingSlot
import io.github.tungkernel.teleport.net.SocketBinder
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.net.TeleportConnection
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.PrivateKeyWrapper
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.security.SecureRandom

/** Điều phối luồng ghép đôi 6 số (cả chủ động và thụ động) cho [TeleportNode]. */
internal class NodePairingCoordinator(
    private val identity: Identity,
    private val keyWrapper: PrivateKeyWrapper,
    private val socketBinder: SocketBinder,
    initialAccepting: Boolean,
    private val currentHello: () -> Hello,
    private val lookupExistingFingerprint: (String) -> String?,
    private val lookupExistingName: (String) -> String? = { null },
    private val savePeer: (DeviceCert, String, String, String, Int) -> Unit,
) {
    private val gateLock = Any()
    private val pairingMutex = Mutex()
    private val random = SecureRandom()
    private val pairingGate = PairingGate(identity.deviceId, accepting = initialAccepting)

    @Volatile
    private var activeDecision: CompletableDeferred<Boolean>? = null

    private val _prompt = MutableStateFlow<PairingPrompt?>(null)
    val prompt: StateFlow<PairingPrompt?> = _prompt.asStateFlow()

    private val _inProgress = MutableStateFlow(false)
    val inProgress: StateFlow<Boolean> = _inProgress.asStateFlow()

    fun setAccepting(accepting: Boolean) {
        synchronized(gateLock) {
            pairingGate.accepting = accepting
        }
    }

    fun confirm() {
        activeDecision?.complete(true)
    }

    fun reject() {
        activeDecision?.complete(false)
    }

    fun cancelActive() {
        activeDecision?.complete(false)
    }

    suspend fun pairWith(
        addresses: List<String>,
        port: Int = TeleportClient.DEFAULT_PORT,
    ): PairingOutcome =
        pairingMutex.withLock {
            val primaryIp = addresses.firstOrNull()?.takeIf { it.isNotBlank() } ?: "0.0.0.0"
            val slot =
                synchronized(gateLock) {
                    pairingGate.beginOutgoing(primaryIp, addresses.drop(1))
                } ?: return@withLock PairingOutcome.PEER_BUSY
            var outcome = PairingOutcome.CONNECTION_LOST
            var conn: TeleportConnection? = null
            _inProgress.value = true
            try {
                val opened =
                    TeleportClient.openPairing(
                        addresses = addresses,
                        port = port,
                        hello = currentHello(),
                        socketBinder = socketBinder,
                    )
                conn = opened
                val peerCert = opened.peer.cert ?: error("Máy kia không gửi chứng chỉ")
                outcome = runInitiatorSession(opened, peerCert)
                return@withLock outcome
            } finally {
                _prompt.value = null
                _inProgress.value = false
                activeDecision = null
                conn?.close()
                synchronized(gateLock) {
                    pairingGate.finish(slot, outcome, monotonicSec())
                }
            }
        }

    suspend fun handleIncoming(conn: TeleportConnection) {
        val req = conn.opening as? PairRequest ?: return
        val gateAdmission =
            synchronized(gateLock) {
                pairingGate.admit(conn.peer.address, conn.peer.hello.deviceId, monotonicSec())
            }
        val slot = gateAdmission.slot
        if (gateAdmission.decision != PairingDecision.ACCEPT || slot == null) {
            runCatching { conn.writeMessage(PairAbort(AbortReason.BUSY.wire)) }
            return
        }
        if (!pairingMutex.tryLock()) {
            synchronized(gateLock) {
                pairingGate.finish(slot, PairingOutcome.CANCELLED, monotonicSec())
            }
            runCatching { conn.writeMessage(PairAbort(AbortReason.BUSY.wire)) }
            return
        }
        val nonce = ByteArray(PairingCode.NONCE_SIZE).also { random.nextBytes(it) }
        val existingFp = lookupExistingFingerprint(conn.peer.hello.deviceId)
        val responder = createPairingResponderForNode(identity.fingerprint, conn, nonce, existingFp)
        val holder = PairingOutcomeHolder()
        _inProgress.value = true
        try {
            val ctx = buildContext(conn, { ev, t -> responder.handle(ev, t) }, holder, responderSlot = slot)
            runPairingSessionLoop(ctx, PairingEvent.MessageReceived(req))
        } finally {
            _prompt.value = null
            _inProgress.value = false
            activeDecision = null
            synchronized(gateLock) {
                pairingGate.finish(slot, holder.outcome, monotonicSec())
            }
            pairingMutex.unlock()
        }
    }

    private suspend fun runInitiatorSession(
        conn: TeleportConnection,
        peerCert: PeerCert,
    ): PairingOutcome {
        val nonce = ByteArray(PairingCode.NONCE_SIZE).also { random.nextBytes(it) }
        val existingFp = lookupExistingFingerprint(peerCert.deviceId)
        val initiator = createPairingInitiatorForNode(identity, keyWrapper, conn, peerCert, nonce, existingFp)
        val holder = PairingOutcomeHolder()
        val ctx = buildContext(conn, { ev, t -> initiator.handle(ev, t) }, holder)
        runPairingSessionLoop(ctx, PairingEvent.Start)
        return holder.outcome
    }

    private fun buildContext(
        conn: TeleportConnection,
        handleFn: (PairingEvent, Double) -> List<PairingAction>,
        holder: PairingOutcomeHolder,
        responderSlot: PairingSlot? = null,
    ): PairingDriverContext =
        PairingDriverContext(
            conn = conn,
            handleFn = handleFn,
            holder = holder,
            responderSlot = responderSlot,
            monotonicSec = ::monotonicSec,
            recordRecentCodes = { slot ->
                synchronized(gateLock) {
                    pairingGate.codeShown(slot, monotonicSec())
                    pairingGate.recentCodes(monotonicSec())
                }
            },
            awaitDecision = ::awaitUserDecision,
            lookupExistingName = lookupExistingName,
            savePeer = savePeer,
        )

    private suspend fun awaitUserDecision(prompt: PairingPrompt): Boolean {
        val deferred = CompletableDeferred<Boolean>()
        activeDecision = deferred
        _prompt.value = prompt
        return try {
            deferred.await()
        } finally {
            _prompt.value = null
            if (activeDecision === deferred) {
                activeDecision = null
            }
        }
    }

    private fun monotonicSec(): Double = System.nanoTime().toDouble() / NANOS_PER_SEC

    companion object {
        private const val NANOS_PER_SEC = 1_000_000_000.0
    }
}
