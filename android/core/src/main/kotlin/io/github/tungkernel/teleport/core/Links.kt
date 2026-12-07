package io.github.tungkernel.teleport.core

enum class ConnectResult {
    OK,
    UNREACHABLE,
    REJECTED,
    IDENTITY_MISMATCH,
    VERSION_MISMATCH,
}

sealed interface LinkAction {
    data class Connect(
        val deviceId: String,
        val attemptId: Long,
        val addresses: List<String>,
        val port: Int,
        val fromHint: Boolean = false,
    ) : LinkAction

    data class CancelConnect(
        val deviceId: String,
        val attemptId: Long,
    ) : LinkAction

    data class CloseConnection(
        val deviceId: String,
        val connId: Long,
    ) : LinkAction

    data class Notify(val event: LinkEvent) : LinkAction
}

sealed interface LinkEvent {
    val deviceId: String

    data class LinkUp(
        override val deviceId: String,
        val connId: Long,
        val outgoing: Boolean,
    ) : LinkEvent

    data class LinkDown(
        override val deviceId: String,
        val connId: Long,
    ) : LinkEvent

    data class LinkFailed(
        override val deviceId: String,
        val result: ConnectResult,
        val fromHint: Boolean = false,
        val addresses: List<String> = emptyList(),
        val port: Int? = null,
    ) : LinkEvent

    data class LinkSwitched(
        override val deviceId: String,
        val oldConnId: Long,
        val connId: Long,
        val outgoing: Boolean,
    ) : LinkEvent
}

/** Kiểm tra endpoint IPv4 + cổng (dùng cho `last_address` trong `trusted.json` và nhập tay). */
object Links {
    const val MIN_PORT: Int = 1
    const val MAX_PORT: Int = 65535
    const val REPLACE_AFTER: Double = 15.0
    const val RETRY_BASE: Double = 1.0
    const val RETRY_MAX: Double = 30.0
    const val EVENT_RETRY_GAP: Double = 2.0
    const val UNREACHABLE_REPORT_AFTER: Int = 3

    fun checkEndpoint(
        ip: String,
        port: Int,
    ): Pair<String, Int> {
        val parsed =
            Discovery.parseUsableIpv4(ip, lanOnly = false)
                ?: throw IllegalArgumentException("địa chỉ IPv4 không hợp lệ: '$ip'")
        require(port in MIN_PORT..MAX_PORT) { "cổng phải trong $MIN_PORT..$MAX_PORT" }
        return parsed.second to port
    }
}

/** Theo dõi kết nối điều khiển (tối đa 1 mỗi máy tin cậy) với chống trùng đồng bộ. */
class LinkTracker(private val selfDeviceId: String) {
    private data class Conn(val connId: Long, val since: Double, val local: Boolean)

    private data class Target(val addresses: List<String>, val port: Int)

    private class DeviceState {
        var trusted: Boolean = false
        var seen: Target? = null
        var hint: Target? = null
        var current: Conn? = null
        var attemptId: Long? = null
        var attemptFromHint: Boolean = false
        var attemptTarget: Target? = null
        var failures: Int = 0
        var blocked: Boolean = false
        var nextAt: Double? = null
    }

    init {
        MessageRules.validateDeviceId(selfDeviceId)
    }

    private val devices = LinkedHashMap<String, DeviceState>()
    private var nextAttemptId: Long = 1L
    private var nextConnId: Long = 1L

    fun nextConnId(): Long = nextConnId++

    fun setTrusted(
        deviceIds: Set<String>,
        now: Double,
    ): List<LinkAction> {
        checkNow(now)
        val actions = ArrayList<LinkAction>()
        for (id in deviceIds) {
            MessageRules.validateDeviceId(id)
            if (id != selfDeviceId) {
                devices.getOrPut(id) { DeviceState() }.trusted = true
            }
        }
        pruneUntrusted(deviceIds, actions)
        for ((id, st) in devices) {
            if (st.canAutoStart()) {
                maybeStartConnect(id, st, fromHint = false, actions = actions)
            }
        }
        return actions
    }

    private fun pruneUntrusted(
        deviceIds: Set<String>,
        actions: MutableList<LinkAction>,
    ) {
        val toRemove = ArrayList<String>()
        for ((id, st) in devices) {
            if (id in deviceIds) {
                continue
            }
            st.trusted = false
            st.attemptId?.let { actions.add(LinkAction.CancelConnect(id, it)) }
            st.attemptId = null
            st.current?.let {
                actions.add(LinkAction.CloseConnection(id, it.connId))
                actions.add(LinkAction.Notify(LinkEvent.LinkDown(id, it.connId)))
            }
            st.current = null
            st.nextAt = null
            if (st.seen == null) {
                toRemove.add(id)
            }
        }
        toRemove.forEach { devices.remove(it) }
    }

    private fun DeviceState.canAutoStart(): Boolean {
        return trusted && current == null && attemptId == null && !blocked && nextAt == null
    }

    fun serviceSeen(
        deviceId: String,
        addresses: List<String>,
        port: Int,
        now: Double,
    ): List<LinkAction> {
        checkNow(now)
        MessageRules.validateDeviceId(deviceId)
        if (deviceId == selfDeviceId || addresses.isEmpty()) {
            return emptyList()
        }
        val st = devices.getOrPut(deviceId) { DeviceState() }
        st.seen = Target(addresses.toList(), port)
        val actions = ArrayList<LinkAction>()
        if (st.trusted && st.current == null && st.attemptId == null && !st.blocked) {
            maybeStartConnect(deviceId, st, fromHint = false, actions = actions)
        }
        return actions
    }

    fun serviceGone(deviceId: String) {
        val st = devices[deviceId] ?: return
        st.seen = null
        st.nextAt = null
        if (!st.trusted && st.current == null && st.hint == null) {
            devices.remove(deviceId)
        }
    }

    fun hint(
        deviceId: String,
        addresses: List<String>,
        port: Int,
        now: Double,
    ): List<LinkAction> {
        checkNow(now)
        MessageRules.validateDeviceId(deviceId)
        val st = devices.getOrPut(deviceId) { DeviceState() }
        st.hint = Target(addresses.toList(), port)
        st.blocked = false
        st.failures = 0
        st.nextAt = null
        val actions = ArrayList<LinkAction>()
        if (st.trusted && st.current == null && st.attemptId == null) {
            maybeStartConnect(deviceId, st, fromHint = true, actions = actions)
        }
        return actions
    }

    fun incoming(
        deviceId: String,
        connId: Long,
        now: Double,
    ): List<LinkAction> {
        checkNow(now)
        val st = devices[deviceId] ?: return listOf(LinkAction.CloseConnection(deviceId, connId))
        if (!st.trusted) {
            return listOf(LinkAction.CloseConnection(deviceId, connId))
        }
        return acceptConnection(deviceId, st, Conn(connId, now, local = false), now)
    }

    fun connectFinished(
        deviceId: String,
        attemptId: Long,
        result: ConnectResult,
        connId: Long?,
        now: Double,
    ): List<LinkAction> {
        checkNow(now)
        val st = devices[deviceId] ?: return emptyList()
        if (st.attemptId != attemptId) {
            if (connId != null && result == ConnectResult.OK) {
                return listOf(LinkAction.CloseConnection(deviceId, connId))
            }
            return emptyList()
        }
        val wasHint = st.attemptFromHint
        val target = st.attemptTarget
        st.attemptId = null
        st.attemptFromHint = false
        st.attemptTarget = null
        if (result == ConnectResult.OK && connId != null && st.trusted) {
            st.failures = 0
            st.blocked = false
            st.nextAt = null
            return acceptConnection(deviceId, st, Conn(connId, now, local = true), now)
        }
        return handleFailure(deviceId, st, result, wasHint, target, now)
    }

    fun connectionClosed(
        deviceId: String,
        connId: Long,
        now: Double,
    ): List<LinkAction> {
        checkNow(now)
        val st = devices[deviceId] ?: return emptyList()
        val cur = st.current ?: return emptyList()
        if (cur.connId != connId) {
            return emptyList()
        }
        st.current = null
        val actions = ArrayList<LinkAction>()
        actions.add(LinkAction.Notify(LinkEvent.LinkDown(deviceId, connId)))
        if (st.trusted && !st.blocked && (st.seen != null || st.hint != null)) {
            st.nextAt = now + Links.RETRY_BASE
        }
        return actions
    }

    fun tick(now: Double): List<LinkAction> {
        checkNow(now)
        val actions = ArrayList<LinkAction>()
        for ((id, st) in devices) {
            val due = st.nextAt ?: continue
            if (now >= due && st.trusted && st.current == null && st.attemptId == null && !st.blocked) {
                st.nextAt = null
                maybeStartConnect(id, st, fromHint = false, actions = actions)
            }
        }
        return actions
    }

    fun isConnected(deviceId: String): Boolean = devices[deviceId]?.current != null

    private fun acceptConnection(
        deviceId: String,
        st: DeviceState,
        incomingConn: Conn,
        now: Double,
    ): List<LinkAction> {
        val cur = st.current
        if (cur == null) {
            st.current = incomingConn
            return listOf(LinkAction.Notify(LinkEvent.LinkUp(deviceId, incomingConn.connId, incomingConn.local)))
        }
        val keepNew =
            (now - cur.since >= Links.REPLACE_AFTER) ||
                (cur.local == incomingConn.local) ||
                if (incomingConn.local) selfDeviceId < deviceId else deviceId < selfDeviceId
        return if (keepNew) {
            st.current = incomingConn
            listOf(
                LinkAction.CloseConnection(deviceId, cur.connId),
                LinkAction.Notify(
                    LinkEvent.LinkSwitched(
                        deviceId = deviceId,
                        oldConnId = cur.connId,
                        connId = incomingConn.connId,
                        outgoing = incomingConn.local,
                    ),
                ),
            )
        } else {
            listOf(LinkAction.CloseConnection(deviceId, incomingConn.connId))
        }
    }

    private fun handleFailure(
        deviceId: String,
        st: DeviceState,
        result: ConnectResult,
        wasHint: Boolean,
        target: Target?,
        now: Double,
    ): List<LinkAction> {
        val actions = ArrayList<LinkAction>()
        val blocking = result != ConnectResult.UNREACHABLE
        if (blocking) {
            st.blocked = true
            st.nextAt = null
            actions.add(
                LinkAction.Notify(
                    LinkEvent.LinkFailed(
                        deviceId = deviceId,
                        result = result,
                        fromHint = wasHint,
                        addresses = if (wasHint && target != null) target.addresses else emptyList(),
                        port = if (wasHint && target != null) target.port else null,
                    ),
                ),
            )
            return actions
        }
        st.failures += 1
        if (wasHint || st.failures == Links.UNREACHABLE_REPORT_AFTER) {
            actions.add(
                LinkAction.Notify(
                    LinkEvent.LinkFailed(
                        deviceId = deviceId,
                        result = ConnectResult.UNREACHABLE,
                        fromHint = wasHint,
                        addresses = if (wasHint && target != null) target.addresses else emptyList(),
                        port = if (wasHint && target != null) target.port else null,
                    ),
                ),
            )
        }
        if (st.seen != null) {
            val shift = minOf(st.failures - 1, MAX_DELAY_EXP)
            val delay = minOf(Links.RETRY_MAX, Links.RETRY_BASE * (1 shl shift))
            st.nextAt = now + delay
        }
        return actions
    }

    private fun maybeStartConnect(
        deviceId: String,
        st: DeviceState,
        fromHint: Boolean,
        actions: MutableList<LinkAction>,
    ) {
        val target = if (fromHint) (st.hint ?: st.seen) else (st.seen ?: st.hint)
        if (target == null) {
            return
        }
        val attemptId = nextAttemptId++
        st.attemptId = attemptId
        st.attemptFromHint = fromHint
        st.attemptTarget = target
        actions.add(
            LinkAction.Connect(
                deviceId = deviceId,
                attemptId = attemptId,
                addresses = target.addresses,
                port = target.port,
                fromHint = fromHint,
            ),
        )
    }

    private fun checkNow(now: Double) {
        require(now.isFinite()) { "now phải hữu hạn" }
    }

    companion object {
        private const val MAX_DELAY_EXP = 20
    }
}
