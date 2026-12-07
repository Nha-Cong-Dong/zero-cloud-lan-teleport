package io.github.tungkernel.teleport.core

enum class KeepaliveAction {
    NONE,
    SEND_PING,
    DEAD,
}

/** Keepalive của kết nối điều khiển (sans-IO): theo dõi thời điểm gửi/nhận theo byte. */
class Keepalive(
    now: Double,
    private val pingInterval: Double = PING_INTERVAL,
    private val deadAfter: Double = DEAD_AFTER,
) {
    private var lastNow: Double
    private var lastSent: Double
    private var lastReceived: Double

    var dead: Boolean = false
        private set

    init {
        require(pingInterval.isFinite() && pingInterval > 0.0) { "pingInterval phải > 0" }
        require(deadAfter.isFinite() && deadAfter > 0.0) { "deadAfter phải > 0" }
        require(pingInterval < deadAfter) { "pingInterval phải nhỏ hơn deadAfter" }
        require(now.isFinite()) { "now phải hữu hạn" }
        lastNow = now
        lastSent = now
        lastReceived = now
    }

    fun sent(now: Double) {
        lastNow = checkNow(now)
        lastSent = lastNow
    }

    fun received(now: Double) {
        lastNow = checkNow(now)
        lastReceived = lastNow
    }

    fun poll(now: Double): KeepaliveAction {
        lastNow = checkNow(now)
        if (dead) {
            return KeepaliveAction.DEAD
        }
        if (lastNow - lastReceived >= deadAfter) {
            dead = true
            return KeepaliveAction.DEAD
        }
        if (lastNow - lastSent >= pingInterval) {
            lastSent = lastNow
            return KeepaliveAction.SEND_PING
        }
        return KeepaliveAction.NONE
    }

    fun nextWakeup(): Double =
        if (dead) {
            Double.POSITIVE_INFINITY
        } else {
            minOf(lastSent + pingInterval, lastReceived + deadAfter)
        }

    private fun checkNow(now: Double): Double {
        require(now.isFinite() && now >= lastNow) { "now phải hữu hạn và không lùi" }
        return now
    }

    companion object {
        const val PING_INTERVAL: Double = 10.0
        const val DEAD_AFTER: Double = 30.0
    }
}
