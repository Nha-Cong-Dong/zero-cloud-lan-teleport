package io.github.tungkernel.teleport.core

/** Cửa nhận kết nối của cổng chung (sans-IO): tách pool chung và pool ưu tiên theo IP. */
enum class Pool {
    GENERAL,
    PRIORITY,
}

enum class Refusal {
    OPENING_PER_IP,
    OPENING_TOTAL,
    RATE_PER_IP,
    RATE_TOTAL,
}

data class Ticket(
    val id: Long,
    val ip: String,
    val pool: Pool,
)

sealed interface AdmitResult {
    data class Accepted(val ticket: Ticket) : AdmitResult

    data class Rejected(val reason: Refusal) : AdmitResult
}

class AdmissionGate {
    private class Bucket(var tokens: Double, var stamp: Double) {
        fun available(now: Double, rate: Double, burst: Double): Double {
            val elapsed = now - stamp
            val refill = if (elapsed > 0.0) elapsed * rate else 0.0
            return minOf(burst, tokens + refill)
        }

        fun take(now: Double, rate: Double, burst: Double) {
            tokens = available(now, rate, burst) - 1.0
            stamp = now
        }

        fun giveBack(now: Double, rate: Double, burst: Double) {
            tokens = minOf(burst, available(now, rate, burst) + 1.0)
            stamp = now
        }
    }

    private class IpEntry(var bucket: Bucket, var opening: Int = 0)

    private class LiveTicket(
        val ticket: Ticket,
        var anonymous: Boolean = false,
        var refunded: Boolean = false,
    )

    private var lastNow: Double? = null
    private var nextId: Long = 1L
    private var openingGeneral: Int = 0
    private var openingPriority: Int = 0
    private val generalEntries = LinkedHashMap<String, IpEntry>()
    private val priorityIps = HashSet<String>()
    private val priorityEntries = HashMap<String, IpEntry>()
    private val totalBuckets = HashMap<Pool, Bucket>()
    private val live = HashMap<Long, LiveTicket>()
    private val anonymousPerIp = HashMap<String, Int>()
    private var anonymousTotal: Int = 0

    fun markPriorityIp(ip: String) {
        priorityIps.add(ip)
    }

    fun clearPriorityIp(ip: String) {
        priorityIps.remove(ip)
    }

    fun admit(ip: String, now: Double): AdmitResult {
        checkNow(now)
        val pool = if (ip in priorityIps) Pool.PRIORITY else Pool.GENERAL
        val maxPerIp = if (pool == Pool.PRIORITY) PRIORITY_OPENING_PER_IP else MAX_OPENING_PER_IP
        val maxTotal = if (pool == Pool.PRIORITY) PRIORITY_OPENING_TOTAL else MAX_OPENING_TOTAL
        val ratePerIp = if (pool == Pool.PRIORITY) PRIORITY_RATE_PER_IP else HANDSHAKE_RATE_PER_IP
        val burstPerIp = if (pool == Pool.PRIORITY) PRIORITY_BURST_PER_IP else HANDSHAKE_BURST_PER_IP
        val rateTotal = if (pool == Pool.PRIORITY) PRIORITY_RATE_TOTAL else HANDSHAKE_RATE_TOTAL
        val burstTotal = if (pool == Pool.PRIORITY) PRIORITY_BURST_TOTAL else HANDSHAKE_BURST_TOTAL

        val table = if (pool == Pool.PRIORITY) priorityEntries else generalEntries
        val entry = table[ip] ?: IpEntry(Bucket(burstPerIp.toDouble(), now))
        val curTotal = if (pool == Pool.PRIORITY) openingPriority else openingGeneral
        val totalBucket = totalBuckets.getOrPut(pool) { Bucket(burstTotal.toDouble(), now) }

        val refusal =
            when {
                entry.opening >= maxPerIp -> Refusal.OPENING_PER_IP
                curTotal >= maxTotal || (table.size >= MAX_TRACKED_IPS && ip !in table) -> Refusal.OPENING_TOTAL
                entry.bucket.available(now, ratePerIp, burstPerIp.toDouble()) < 1.0 -> Refusal.RATE_PER_IP
                totalBucket.available(now, rateTotal, burstTotal.toDouble()) < 1.0 -> Refusal.RATE_TOTAL
                else -> null
            }
        if (refusal != null) {
            return AdmitResult.Rejected(refusal)
        }
        entry.bucket.take(now, ratePerIp, burstPerIp.toDouble())
        totalBucket.take(now, rateTotal, burstTotal.toDouble())
        entry.opening += 1
        table[ip] = entry
        if (pool == Pool.PRIORITY) openingPriority += 1 else openingGeneral += 1
        val ticket = Ticket(id = nextId++, ip = ip, pool = pool)
        live[ticket.id] = LiveTicket(ticket)
        return AdmitResult.Accepted(ticket)
    }

    fun anonymous(ticket: Ticket, now: Double): Boolean {
        checkNow(now)
        val entry = live[ticket.id] ?: return false
        if (entry.anonymous) return true
        val perIp = anonymousPerIp[ticket.ip] ?: 0
        if (perIp >= MAX_ANONYMOUS_PER_IP || anonymousTotal >= MAX_ANONYMOUS_TOTAL) {
            return false
        }
        entry.anonymous = true
        anonymousPerIp[ticket.ip] = perIp + 1
        anonymousTotal += 1
        return true
    }

    fun trusted(ticket: Ticket, now: Double) {
        checkNow(now)
        val entry = live[ticket.id] ?: return
        if (entry.refunded) return
        entry.refunded = true
        val pool = ticket.pool
        val ratePerIp = if (pool == Pool.PRIORITY) PRIORITY_RATE_PER_IP else HANDSHAKE_RATE_PER_IP
        val burstPerIp = if (pool == Pool.PRIORITY) PRIORITY_BURST_PER_IP else HANDSHAKE_BURST_PER_IP
        val rateTotal = if (pool == Pool.PRIORITY) PRIORITY_RATE_TOTAL else HANDSHAKE_RATE_TOTAL
        val burstTotal = if (pool == Pool.PRIORITY) PRIORITY_BURST_TOTAL else HANDSHAKE_BURST_TOTAL
        val table = if (pool == Pool.PRIORITY) priorityEntries else generalEntries
        table[ticket.ip]?.bucket?.giveBack(now, ratePerIp, burstPerIp.toDouble())
        totalBuckets[pool]?.giveBack(now, rateTotal, burstTotal.toDouble())
    }

    fun finish(ticket: Ticket, now: Double) {
        checkNow(now)
        val entry = live.remove(ticket.id) ?: return
        val table = if (ticket.pool == Pool.PRIORITY) priorityEntries else generalEntries
        table[ticket.ip]?.let {
            if (it.opening > 0) it.opening -= 1
        }
        if (ticket.pool == Pool.PRIORITY) {
            if (openingPriority > 0) openingPriority -= 1
        } else {
            if (openingGeneral > 0) openingGeneral -= 1
        }
        if (entry.anonymous) {
            val cur = anonymousPerIp[ticket.ip] ?: 0
            if (cur <= 1) anonymousPerIp.remove(ticket.ip) else anonymousPerIp[ticket.ip] = cur - 1
            if (anonymousTotal > 0) anonymousTotal -= 1
        }
    }

    private fun checkNow(now: Double) {
        require(now.isFinite()) { "now phải hữu hạn" }
        val last = lastNow
        require(last == null || now >= last) { "now không được lùi" }
        lastNow = now
    }

    companion object {
        const val MAX_OPENING_PER_IP: Int = 4
        const val MAX_OPENING_TOTAL: Int = 64
        const val MAX_ANONYMOUS_PER_IP: Int = 1
        const val MAX_ANONYMOUS_TOTAL: Int = 8
        const val HANDSHAKE_RATE_PER_IP: Double = 1.0
        const val HANDSHAKE_BURST_PER_IP: Int = 2
        const val HANDSHAKE_RATE_TOTAL: Double = 4.0
        const val HANDSHAKE_BURST_TOTAL: Int = 4
        const val PRIORITY_OPENING_PER_IP: Int = 4
        const val PRIORITY_OPENING_TOTAL: Int = 16
        const val PRIORITY_RATE_PER_IP: Double = 2.0
        const val PRIORITY_BURST_PER_IP: Int = 4
        const val PRIORITY_RATE_TOTAL: Double = 4.0
        const val PRIORITY_BURST_TOTAL: Int = 4
        const val MAX_TRACKED_IPS: Int = 4096
    }
}
