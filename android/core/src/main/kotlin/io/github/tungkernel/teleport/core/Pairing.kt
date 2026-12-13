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
        val dl = deadline
        if (event != PairingEvent.Start && dl != null && now >= dl) {
            return onTick(now)
        }
        return when (event) {
            PairingEvent.Start -> onStart(now)
            is PairingEvent.MessageReceived -> onMessage(event.message, now)
            PairingEvent.UserConfirmed -> onUserConfirmed(now)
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
        val dl = deadline
        if (event != PairingEvent.Start && dl != null && now >= dl) {
            return onTick(now)
        }
        return when (event) {
            PairingEvent.Start -> emptyList()
            is PairingEvent.MessageReceived -> onMessage(event.message, now)
            PairingEvent.UserConfirmed -> onUserConfirmed(now)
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

/** Thẻ giữ chỗ một phiên ghép đôi đang chạy trong [PairingGate]. */
data class PairingSlot(
    val id: Long,
    val role: PairingRole,
    val ip: String,
    val aliases: Set<String> = emptySet(),
)

enum class PairingDecision {
    ACCEPT,
    BUSY,
}

data class PairingAdmission(
    val decision: PairingDecision,
    val slot: PairingSlot? = null,
    val cancelOutgoing: PairingSlot? = null,
)

/** Giao diện cảnh báo nhiều mã khi số mã trong cửa sổ (kể cả mã đang hiện) ≥ số này; như `core/pairing.py`. */
const val WARN_RECENT_CODES: Int = 3

/**
 * Cửa vào cho các phiên ghép đôi của một node (sans-IO): tối đa một phiên tại một thời điểm,
 * giới hạn `MAX_CODES_PER_WINDOW` mã trong `CODE_WINDOW` giây và tăng thời gian chờ theo cấp số nhân theo IP.
 */
class PairingGate(
    ownDeviceId: String,
    accepting: Boolean = false,
) {
    private class IpRecord(
        val failures: Int,
        val blockedUntil: Double,
    )

    private val selfDeviceId = MessageRules.validateDeviceId(ownDeviceId)
    private var lastNow: Double? = null
    private var nextId: Long = 1L
    private val records = LinkedHashMap<String, IpRecord>()
    private val codeTimestamps = ArrayDeque<Double>()

    var accepting: Boolean = accepting

    var active: PairingSlot? = null
        private set

    fun initiatingTo(ip: String): Boolean {
        require(ip.isNotEmpty()) { "ip phải khác rỗng" }
        val cur = active ?: return false
        return cur.role == PairingRole.INITIATOR && (ip == cur.ip || ip in cur.aliases)
    }

    fun beginOutgoing(
        ip: String,
        also: Collection<String> = emptyList(),
    ): PairingSlot? {
        require(ip.isNotEmpty()) { "ip phải khác rỗng" }
        val aliases = LinkedHashSet<String>()
        for (addr in also) {
            require(addr.isNotEmpty()) { "ip trong also phải khác rỗng" }
            if (addr != ip) {
                aliases.add(addr)
            }
        }
        require(aliases.size <= MAX_ALIASES) { "also có tối đa $MAX_ALIASES địa chỉ khác ip" }
        if (active != null) {
            return null
        }
        return newSlot(PairingRole.INITIATOR, ip, aliases)
    }

    fun admit(
        ip: String,
        peerDeviceId: String,
        now: Double,
    ): PairingAdmission {
        require(ip.isNotEmpty()) { "ip phải khác rỗng" }
        MessageRules.validateDeviceId(peerDeviceId)
        val checkedNow = advanceNow(now)
        pruneRecords(checkedNow, keepIp = null)

        val busy = PairingAdmission(PairingDecision.BUSY)
        if (peerDeviceId == selfDeviceId) {
            return busy
        }
        val cur = active
        if (cur != null && cur.role == PairingRole.INITIATOR && (ip == cur.ip || ip in cur.aliases)) {
            return if (selfDeviceId > peerDeviceId) {
                PairingAdmission(
                    decision = PairingDecision.ACCEPT,
                    slot = newSlot(PairingRole.RESPONDER, ip),
                    cancelOutgoing = cur,
                )
            } else {
                busy
            }
        }
        if (!accepting || cur != null) {
            return busy
        }
        val blocked = blockedUntil(ip)
        if (blocked != null && checkedNow < blocked) {
            return busy
        }
        if (countCodes(checkedNow) >= MAX_CODES_PER_WINDOW) {
            return busy
        }
        return PairingAdmission(
            decision = PairingDecision.ACCEPT,
            slot = newSlot(PairingRole.RESPONDER, ip),
        )
    }

    fun codeShown(
        slot: PairingSlot,
        now: Double,
    ): Int {
        val checkedNow = advanceNow(now)
        if (slot == active && slot.role == PairingRole.RESPONDER) {
            if (codeTimestamps.size >= MAX_CODE_TIMES) {
                codeTimestamps.removeFirst()
            }
            codeTimestamps.addLast(checkedNow)
        }
        return countCodes(checkedNow)
    }

    fun recentCodes(now: Double): Int = countCodes(advanceNow(now))

    fun finish(
        slot: PairingSlot,
        outcome: PairingOutcome,
        now: Double,
    ) {
        val checkedNow = advanceNow(now)
        var keepIp: String? = null
        if (slot == active) {
            active = null
            if (slot.role == PairingRole.RESPONDER) {
                recordOutcome(slot.ip, outcome, checkedNow)
                keepIp = slot.ip
            }
        }
        pruneRecords(checkedNow, keepIp = keepIp)
    }

    fun blockedUntil(ip: String): Double? = records[ip]?.blockedUntil

    fun failures(ip: String): Int = records[ip]?.failures ?: 0

    private fun countCodes(now: Double): Int {
        while (codeTimestamps.isNotEmpty() && codeTimestamps.first() + CODE_WINDOW <= now) {
            codeTimestamps.removeFirst()
        }
        return codeTimestamps.size
    }

    private fun newSlot(
        role: PairingRole,
        ip: String,
        aliases: Set<String> = emptySet(),
    ): PairingSlot {
        val slot = PairingSlot(id = nextId++, role = role, ip = ip, aliases = aliases)
        active = slot
        return slot
    }

    private fun recordOutcome(
        ip: String,
        outcome: PairingOutcome,
        now: Double,
    ) {
        if (outcome == PairingOutcome.PAIRED) {
            records.remove(ip)
            return
        }
        if (outcome == PairingOutcome.CANCELLED) {
            return
        }
        val prev = records[ip]
        val failures = if (prev == null) 1 else prev.failures + 1
        val exponent = minOf(failures - 1, MAX_BACKOFF_EXPONENT)
        val wait = minOf(BACKOFF_BASE * Math.pow(BACKOFF_MULTIPLIER, exponent.toDouble()), BACKOFF_MAX)
        records[ip] = IpRecord(failures = failures, blockedUntil = now + wait)
    }

    private fun pruneRecords(
        now: Double,
        keepIp: String?,
    ) {
        val cur = active
        val busyIp = if (cur != null && cur.role == PairingRole.RESPONDER) cur.ip else null
        val iter = records.entries.iterator()
        while (iter.hasNext()) {
            val (ip, record) = iter.next()
            if (ip != busyIp && now >= record.blockedUntil + BACKOFF_FORGET_AFTER) {
                iter.remove()
            }
        }
        val excess = records.size - MAX_TRACKED_IPS
        if (excess > 0) {
            val candidates =
                records.entries
                    .filter { (ip, _) -> ip != keepIp && ip != busyIp }
                    .sortedBy { it.value.blockedUntil }
                    .take(excess)
            for ((ip, _) in candidates) {
                records.remove(ip)
            }
        }
    }

    private fun advanceNow(now: Double): Double {
        require(now.isFinite()) { "now phải hữu hạn" }
        val last = lastNow
        require(last == null || now >= last) { "now không được lùi" }
        lastNow = now
        return now
    }

    companion object {
        const val BACKOFF_BASE: Double = 10.0
        const val BACKOFF_MAX: Double = 600.0
        const val BACKOFF_FORGET_AFTER: Double = 600.0
        const val MAX_CODES_PER_WINDOW: Int = 5
        const val CODE_WINDOW: Double = 60.0
        const val MAX_TRACKED_IPS: Int = 1024
        const val MAX_ALIASES: Int = 15
        private const val MAX_CODE_TIMES: Int = 64
        private const val MAX_BACKOFF_EXPONENT: Int = 10
        private const val BACKOFF_MULTIPLIER: Double = 2.0
    }
}
