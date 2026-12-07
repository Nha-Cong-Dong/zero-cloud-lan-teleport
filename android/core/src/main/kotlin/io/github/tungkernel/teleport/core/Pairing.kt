package io.github.tungkernel.teleport.core

/** Máy trạng thái ghép đôi (sans-IO) theo giao thức `docs/technical/protocol.md` mục 5. */
enum class PairingRole {
    INITIATOR,
    RESPONDER,
}

enum class PairingState {
    IDLE,
    AWAIT_COMMIT,
    AWAIT_NONCE,
    AWAIT_REVEAL,
    CONFIRMING,
    DONE,
}

enum class PairingOutcome {
    PAIRED,
    USER_REJECTED,
    TIMEOUT,
    PROTOCOL_ERROR,
    IDENTITY_CONFLICT,
    PEER_REJECTED,
    PEER_BUSY,
    PEER_TIMEOUT,
    PEER_INVALID,
    PEER_ABORTED,
    CONNECTION_LOST,
    CANCELLED,
}

data class DeviceCert(
    val deviceId: String,
    val fingerprint: String,
    val pem: String,
)

sealed interface PairingAction {
    data class SendMessage(val message: WireMessage) : PairingAction

    data class SetDeadline(val deadline: Double) : PairingAction

    data class ShowCode(
        val code: String,
        val formattedCode: String,
        val peerDeviceId: String,
        val peerName: String,
        val peerFingerprint: String,
        val peerOs: String,
    ) : PairingAction

    data class SavePeer(
        val peer: DeviceCert,
        val peerName: String,
    ) : PairingAction

    data class Close(val outcome: PairingOutcome) : PairingAction
}

sealed interface PairingEvent {
    data object Start : PairingEvent

    data class MessageReceived(val message: WireMessage) : PairingEvent

    data object UserConfirmed : PairingEvent

    data object UserRejected : PairingEvent

    data object Tick : PairingEvent

    data object ConnectionLost : PairingEvent

    data object Cancel : PairingEvent

    data object BadMessage : PairingEvent
}

object PairingTimings {
    const val MESSAGE_TIMEOUT: Double = 10.0
    const val NONCE_TIMEOUT: Double = 5.0
    const val CONFIRM_TIMEOUT: Double = 60.0
    const val CONFIRM_GRACE: Double = 10.0
}

/** Máy trạng thái cho bên khởi xướng — luôn nhận `pair_commit` trước `pair_nonce`. */
class PairingInitiator(
    private val selfFingerprint: String,
    private val selfCertPem: String,
    private val peerCert: DeviceCert,
    private val peerHello: Hello,
    private val nonceInitiator: ByteArray,
    private val signer: (ByteArray) -> ByteArray,
    private val existingTrustedFingerprint: String? = null,
) {
    var state: PairingState = PairingState.IDLE
        private set

    private var commitment: String? = null
    private var deadline: Double? = null
    private var shownAt: Double? = null
    private var localConfirmed: Boolean = false
    private var peerConfirmed: Boolean = false
    private var savedSent: Boolean = false

    init {
        MessageRules.validateHex32(selfFingerprint, "selfFingerprint")
        require(nonceInitiator.size == PairingCode.NONCE_SIZE) { "nonce phải đúng 32 byte" }
    }

    fun handle(
        event: PairingEvent,
        now: Double,
    ): List<PairingAction> {
        if (state == PairingState.DONE) {
            return emptyList()
        }
        return when (event) {
            PairingEvent.Start -> onStart(now)
            is PairingEvent.MessageReceived -> {
                val dl = deadline
                if (dl != null && now >= dl) {
                    onTick(now)
                } else {
                    onMessage(event.message, now)
                }
            }
            PairingEvent.UserConfirmed -> {
                val dl = deadline
                if (dl != null && now >= dl) {
                    onTick(now)
                } else {
                    onUserConfirmed(now)
                }
            }
            PairingEvent.UserRejected -> abortWith(AbortReason.USER.wire, PairingOutcome.USER_REJECTED)
            PairingEvent.Tick -> onTick(now)
            PairingEvent.ConnectionLost -> close(PairingOutcome.CONNECTION_LOST)
            PairingEvent.Cancel -> abortWith(AbortReason.USER.wire, PairingOutcome.CANCELLED)
            PairingEvent.BadMessage -> abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
    }

    private fun onStart(now: Double): List<PairingAction> {
        check(state == PairingState.IDLE) { "Start chỉ gọi ở IDLE" }
        if (peerCert.fingerprint == selfFingerprint || peerCert.deviceId != peerHello.deviceId) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        if (existingTrustedFingerprint != null && existingTrustedFingerprint != peerCert.fingerprint) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.IDENTITY_CONFLICT)
        }
        state = PairingState.AWAIT_COMMIT
        val dl = now + PairingTimings.MESSAGE_TIMEOUT
        deadline = dl
        return listOf(
            PairingAction.SendMessage(PairRequest(selfCertPem)),
            PairingAction.SetDeadline(dl),
        )
    }

    private fun onMessage(
        msg: WireMessage,
        now: Double,
    ): List<PairingAction> {
        if (msg is PairAbort) {
            return close(mapPeerAbort(msg.reason))
        }
        return when (state) {
            PairingState.AWAIT_COMMIT -> handleCommit(msg, now)
            PairingState.AWAIT_REVEAL -> handleReveal(msg, now)
            PairingState.CONFIRMING -> handleConfirmMsg(msg)
            else -> abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
    }

    private fun handleCommit(
        msg: WireMessage,
        now: Double,
    ): List<PairingAction> {
        if (msg !is PairCommit) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        commitment = msg.commitment
        val payload =
            PairingCode.proofPayload(
                fpInitiator = selfFingerprint,
                fpResponder = peerCert.fingerprint,
                nonceInitiator = nonceInitiator,
                commitment = msg.commitment,
            )
        val sig = signer(payload)
        if (sig.size != PairingCode.PROOF_SIGNATURE_SIZE) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        state = PairingState.AWAIT_REVEAL
        val dl = now + PairingTimings.MESSAGE_TIMEOUT
        deadline = dl
        return listOf(
            PairingAction.SendMessage(PairNonce(nonceInitiator.toHexLower(), sig.toHexLower())),
            PairingAction.SetDeadline(dl),
        )
    }

    private fun handleReveal(
        msg: WireMessage,
        now: Double,
    ): List<PairingAction> {
        if (msg !is PairReveal) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        val commit = commitment ?: return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        val nonceB = msg.nonce.hexToBytesStrict(requireLowercase = true)
        if (!PairingCode.checkCommitment(peerCert.fingerprint, nonceB, commit)) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        val code = PairingCode.derive(selfFingerprint, peerCert.fingerprint, nonceInitiator, nonceB)
        state = PairingState.CONFIRMING
        shownAt = now
        val dl = now + PairingTimings.CONFIRM_TIMEOUT
        deadline = dl
        return listOf(
            PairingAction.ShowCode(
                code = code,
                formattedCode = PairingCode.formatCode(code),
                peerDeviceId = peerCert.deviceId,
                peerName = peerHello.name,
                peerFingerprint = peerCert.fingerprint,
                peerOs = peerHello.os,
            ),
            PairingAction.SetDeadline(dl),
        )
    }

    private fun handleConfirmMsg(msg: WireMessage): List<PairingAction> {
        if (msg !is PairConfirm) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        peerConfirmed = true
        return finishIfBothConfirmed()
    }

    private fun onUserConfirmed(now: Double): List<PairingAction> {
        if (state != PairingState.CONFIRMING || localConfirmed) {
            return emptyList()
        }
        localConfirmed = true
        val actions = ArrayList<PairingAction>()
        actions.add(PairingAction.SendMessage(PairConfirm))
        if (peerConfirmed) {
            actions.addAll(finishIfBothConfirmed())
        } else {
            val base = shownAt?.let { it + PairingTimings.CONFIRM_TIMEOUT } ?: now
            val dl = base + PairingTimings.CONFIRM_GRACE
            deadline = dl
            actions.add(PairingAction.SetDeadline(dl))
        }
        return actions
    }

    private fun finishIfBothConfirmed(): List<PairingAction> {
        if (!localConfirmed || !peerConfirmed || savedSent) {
            return emptyList()
        }
        savedSent = true
        state = PairingState.DONE
        return listOf(
            PairingAction.SavePeer(peerCert, peerHello.name),
            PairingAction.Close(PairingOutcome.PAIRED),
        )
    }

    private fun onTick(now: Double): List<PairingAction> {
        val dl = deadline ?: return emptyList()
        if (now < dl) {
            return emptyList()
        }
        return abortWith(AbortReason.TIMEOUT.wire, PairingOutcome.TIMEOUT)
    }

    private fun abortWith(
        reason: String,
        outcome: PairingOutcome,
    ): List<PairingAction> {
        state = PairingState.DONE
        return listOf(
            PairingAction.SendMessage(PairAbort(reason)),
            PairingAction.Close(outcome),
        )
    }

    private fun close(outcome: PairingOutcome): List<PairingAction> {
        state = PairingState.DONE
        return listOf(PairingAction.Close(outcome))
    }
}

/** Máy trạng thái cho bên trả lời — cam kết nonce trước, kiểm proof rồi mới reveal. */
class PairingResponder(
    private val selfFingerprint: String,
    private val peerHello: Hello,
    private val nonceResponder: ByteArray,
    private val parsePeerCertPem: (String) -> DeviceCert?,
    private val verifyProof: (DeviceCert, ByteArray, ByteArray) -> Boolean,
    private val existingTrustedFingerprint: String? = null,
) {
    var state: PairingState = PairingState.IDLE
        private set

    private val commitment: String = PairingCode.makeCommitment(selfFingerprint, nonceResponder)
    private var peerCert: DeviceCert? = null
    private var deadline: Double? = null
    private var shownAt: Double? = null
    private var localConfirmed: Boolean = false
    private var peerConfirmed: Boolean = false
    private var savedSent: Boolean = false

    init {
        MessageRules.validateHex32(selfFingerprint, "selfFingerprint")
        require(nonceResponder.size == PairingCode.NONCE_SIZE) { "nonce phải đúng 32 byte" }
    }

    fun handle(
        event: PairingEvent,
        now: Double,
    ): List<PairingAction> {
        if (state == PairingState.DONE) {
            return emptyList()
        }
        return when (event) {
            PairingEvent.Start -> emptyList()
            is PairingEvent.MessageReceived -> {
                val dl = deadline
                if (dl != null && now >= dl) {
                    onTick(now)
                } else {
                    onMessage(event.message, now)
                }
            }
            PairingEvent.UserConfirmed -> {
                val dl = deadline
                if (dl != null && now >= dl) {
                    onTick(now)
                } else {
                    onUserConfirmed(now)
                }
            }
            PairingEvent.UserRejected -> abortWith(AbortReason.USER.wire, PairingOutcome.USER_REJECTED)
            PairingEvent.Tick -> onTick(now)
            PairingEvent.ConnectionLost -> close(PairingOutcome.CONNECTION_LOST)
            PairingEvent.Cancel -> abortWith(AbortReason.USER.wire, PairingOutcome.CANCELLED)
            PairingEvent.BadMessage -> abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
    }

    private fun onMessage(
        msg: WireMessage,
        now: Double,
    ): List<PairingAction> {
        if (msg is PairAbort) {
            return close(mapPeerAbort(msg.reason))
        }
        return when (state) {
            PairingState.IDLE -> handleRequest(msg, now)
            PairingState.AWAIT_NONCE -> handleNonce(msg, now)
            PairingState.CONFIRMING -> handleConfirmMsg(msg)
            else -> abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
    }

    private fun handleRequest(
        msg: WireMessage,
        now: Double,
    ): List<PairingAction> {
        if (msg !is PairRequest) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        val cert =
            parsePeerCertPem(msg.cert)
                ?: return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        if (cert.fingerprint == selfFingerprint || cert.deviceId != peerHello.deviceId) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        if (existingTrustedFingerprint != null && existingTrustedFingerprint != cert.fingerprint) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.IDENTITY_CONFLICT)
        }
        peerCert = cert
        state = PairingState.AWAIT_NONCE
        val dl = now + PairingTimings.NONCE_TIMEOUT
        deadline = dl
        return listOf(
            PairingAction.SendMessage(PairCommit(commitment)),
            PairingAction.SetDeadline(dl),
        )
    }

    private fun handleNonce(
        msg: WireMessage,
        now: Double,
    ): List<PairingAction> {
        if (msg !is PairNonce) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        val cert = peerCert ?: return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        val nonceA = msg.nonce.hexToBytesStrict(requireLowercase = true)
        val sig = msg.signature.hexToBytesStrict(requireLowercase = true)
        val payload = PairingCode.proofPayload(cert.fingerprint, selfFingerprint, nonceA, commitment)
        if (!verifyProof(cert, payload, sig)) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        val code = PairingCode.derive(cert.fingerprint, selfFingerprint, nonceA, nonceResponder)
        state = PairingState.CONFIRMING
        shownAt = now
        val dl = now + PairingTimings.CONFIRM_TIMEOUT
        deadline = dl
        return listOf(
            PairingAction.ShowCode(
                code = code,
                formattedCode = PairingCode.formatCode(code),
                peerDeviceId = cert.deviceId,
                peerName = peerHello.name,
                peerFingerprint = cert.fingerprint,
                peerOs = peerHello.os,
            ),
            PairingAction.SendMessage(PairReveal(nonceResponder.toHexLower())),
            PairingAction.SetDeadline(dl),
        )
    }

    private fun handleConfirmMsg(msg: WireMessage): List<PairingAction> {
        if (msg !is PairConfirm) {
            return abortWith(AbortReason.INVALID.wire, PairingOutcome.PROTOCOL_ERROR)
        }
        peerConfirmed = true
        return finishIfBothConfirmed()
    }

    private fun onUserConfirmed(now: Double): List<PairingAction> {
        if (state != PairingState.CONFIRMING || localConfirmed) {
            return emptyList()
        }
        localConfirmed = true
        val actions = ArrayList<PairingAction>()
        actions.add(PairingAction.SendMessage(PairConfirm))
        if (peerConfirmed) {
            actions.addAll(finishIfBothConfirmed())
        } else {
            val base = shownAt?.let { it + PairingTimings.CONFIRM_TIMEOUT } ?: now
            val dl = base + PairingTimings.CONFIRM_GRACE
            deadline = dl
            actions.add(PairingAction.SetDeadline(dl))
        }
        return actions
    }

    private fun finishIfBothConfirmed(): List<PairingAction> {
        val cert = peerCert ?: return emptyList()
        if (!localConfirmed || !peerConfirmed || savedSent) {
            return emptyList()
        }
        savedSent = true
        state = PairingState.DONE
        return listOf(
            PairingAction.SavePeer(cert, peerHello.name),
            PairingAction.Close(PairingOutcome.PAIRED),
        )
    }

    private fun onTick(now: Double): List<PairingAction> {
        val dl = deadline ?: return emptyList()
        if (now < dl) {
            return emptyList()
        }
        return abortWith(AbortReason.TIMEOUT.wire, PairingOutcome.TIMEOUT)
    }

    private fun abortWith(
        reason: String,
        outcome: PairingOutcome,
    ): List<PairingAction> {
        state = PairingState.DONE
        return listOf(
            PairingAction.SendMessage(PairAbort(reason)),
            PairingAction.Close(outcome),
        )
    }

    private fun close(outcome: PairingOutcome): List<PairingAction> {
        state = PairingState.DONE
        return listOf(PairingAction.Close(outcome))
    }
}

private fun mapPeerAbort(reason: String): PairingOutcome =
    when (reason) {
        AbortReason.USER.wire -> PairingOutcome.PEER_REJECTED
        AbortReason.BUSY.wire -> PairingOutcome.PEER_BUSY
        AbortReason.TIMEOUT.wire -> PairingOutcome.PEER_TIMEOUT
        AbortReason.INVALID.wire -> PairingOutcome.PEER_INVALID
        else -> PairingOutcome.PEER_ABORTED
    }
