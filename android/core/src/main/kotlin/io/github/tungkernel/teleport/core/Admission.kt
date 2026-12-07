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

/**
 * Cửa nhận kết nối sans-IO: giới hạn số kết nối đang mở đầu, tốc độ bắt tay theo IP và tổng pool,
 * bảo vệ pool ưu tiên với TTL 24 giờ, ngân sách lỗi chống relay qua thiết bị tin cậy và bảng IP có trần LRU.
 */
class AdmissionGate {
    private class Bucket(var tokens: Double, var stamp: Double) {
        fun available(
            now: Double,
            rate: Double,
            burst: Double,
        ): Double {
            val elapsed = now - stamp
            val refill = if (elapsed > 0.0) elapsed * rate else 0.0
            return minOf(burst, tokens + refill)
        }

        fun take(
            now: Double,
            rate: Double,
            burst: Double,
        ) {
            tokens = available(now, rate, burst) - 1.0
            stamp = now
        }

        fun giveBack(
            now: Double,
            rate: Double,
            burst: Double,
        ) {
            tokens = minOf(burst, available(now, rate, burst) + 1.0)
            stamp = now
        }
    }

    private class IpEntry(var bucket: Bucket, var opening: Int = 0)

    private class PriorityRecord(
        val bucket: Bucket,
        val strikes: Bucket,
        var opening: Int = 0,
        val handles: LinkedHashMap<Long, String> = LinkedHashMap(),
        val closed: LinkedHashMap<String, Double> = LinkedHashMap(),
    ) {
        fun active(now: Double): Boolean {
            if (handles.isNotEmpty()) {
                return true
            }
            val latest = lastClosed()
            return latest.isFinite() && now - latest < PRIORITY_TTL
        }

        fun lastClosed(): Double = closed.values.lastOrNull() ?: Double.NEGATIVE_INFINITY

        fun hasActiveFingerprint(
            fingerprint: String,
            now: Double,
        ): Boolean {
            if (fingerprint in handles.values) {
                return true
            }
            val closedAt = closed[fingerprint]
            return closedAt != null && now - closedAt < PRIORITY_TTL
        }

        fun activeFingerprints(now: Double): Set<String> {
            val fps = LinkedHashSet<String>(handles.values)
            for ((fp, closedAt) in closed) {
                if (now - closedAt < PRIORITY_TTL) {
                    fps.add(fp)
                }
            }
            return fps
        }
    }

    private class LiveTicket(
        val ticket: Ticket,
        var anonymous: Boolean = false,
        var refunded: Boolean = false,
    )

    private class PoolCheckParams(
        val pool: Pool,
        val openingPerIp: Int,
        val maxPerIp: Int,
        val maxTotal: Int,
        val ratePerIp: Double,
        val burstPerIp: Int,
        val rateTotal: Double,
        val burstTotal: Int,
    )

    private var lastNow: Double? = null
    private var nextId: Long = 1L
    private var nextHandle: Long = 1L
    private var openingGeneral: Int = 0
    private var openingPriority: Int = 0

    // Dùng accessOrder=false và di chuyển mục vừa dùng xuống cuối để triển khai LRU rõ ràng.
    private val generalEntries = LinkedHashMap<String, IpEntry>()
    private val legacyPriorityIps = HashSet<String>()
    private val priorityRecords = LinkedHashMap<String, PriorityRecord>()
    private val deviceStrikes = LinkedHashMap<String, Bucket>()
    private val handles = HashMap<Long, Pair<String, Double>>()
    private val demotedIps = LinkedHashMap<String, Double>()
    private val totalBuckets = HashMap<Pool, Bucket>()
    private val live = HashMap<Long, LiveTicket>()
    private val anonymousPerIp = HashMap<String, Int>()
    private var anonymousTotal: Int = 0

    val demotedIpsCount: Int
        get() = demotedIps.size

    fun markPriorityIp(ip: String) {
        legacyPriorityIps.add(ip)
    }

    fun clearPriorityIp(ip: String) {
        legacyPriorityIps.remove(ip)
    }

    fun admit(
        ip: String,
        now: Double,
    ): AdmitResult {
        checkNow(now)
        pruneGeneralStep(now)
        val priorityRec = activePriorityRecord(ip, now)
        val isLegacyPriority = priorityRec == null && ip in legacyPriorityIps && !isDemoted(ip, now)
        val pool = if (priorityRec != null || isLegacyPriority) Pool.PRIORITY else Pool.GENERAL
        val params = buildPoolParams(pool, ip, priorityRec)
        val totalBucket = totalBuckets.getOrPut(pool) { Bucket(params.burstTotal.toDouble(), now) }
        val entryBucket =
            when {
                priorityRec != null -> priorityRec.bucket
                pool == Pool.PRIORITY ->
                    priorityRecords.getOrPut(ip) {
                        PriorityRecord(
                            Bucket(PRIORITY_BURST_PER_IP.toDouble(), now),
                            Bucket(PRIORITY_STRIKES.toDouble(), now),
                        )
                    }.bucket
                else -> generalEntries[ip]?.bucket
            }

        val refusal = checkRefusal(params, entryBucket, totalBucket, now)
        if (refusal != null) {
            return AdmitResult.Rejected(refusal)
        }
        if (pool == Pool.GENERAL && ip !in generalEntries && !makeGeneralRoom()) {
            return AdmitResult.Rejected(Refusal.OPENING_TOTAL)
        }

        totalBucket.take(now, params.rateTotal, params.burstTotal.toDouble())
        if (pool == Pool.PRIORITY) {
            val rec = priorityRecords.getValue(ip)
            rec.bucket.take(now, PRIORITY_RATE_PER_IP, PRIORITY_BURST_PER_IP.toDouble())
            rec.opening += 1
            openingPriority += 1
        } else {
            val entry = generalEntries.remove(ip) ?: IpEntry(Bucket(HANDSHAKE_BURST_PER_IP.toDouble(), now))
            entry.bucket.take(now, HANDSHAKE_RATE_PER_IP, HANDSHAKE_BURST_PER_IP.toDouble())
            entry.opening += 1
            generalEntries[ip] = entry
            openingGeneral += 1
        }
        val ticket = Ticket(id = nextId++, ip = ip, pool = pool)
        live[ticket.id] = LiveTicket(ticket)
        return AdmitResult.Accepted(ticket)
    }

    private fun buildPoolParams(
        pool: Pool,
        ip: String,
        priorityRec: PriorityRecord?,
    ): PoolCheckParams {
        if (pool == Pool.PRIORITY) {
            val opening = priorityRec?.opening ?: priorityRecords[ip]?.opening ?: 0
            return PoolCheckParams(
                pool = Pool.PRIORITY,
                openingPerIp = opening,
                maxPerIp = PRIORITY_OPENING_PER_IP,
                maxTotal = PRIORITY_OPENING_TOTAL,
                ratePerIp = PRIORITY_RATE_PER_IP,
                burstPerIp = PRIORITY_BURST_PER_IP,
                rateTotal = PRIORITY_RATE_TOTAL,
                burstTotal = PRIORITY_BURST_TOTAL,
            )
        }
        return PoolCheckParams(
            pool = Pool.GENERAL,
            openingPerIp = generalEntries[ip]?.opening ?: 0,
            maxPerIp = MAX_OPENING_PER_IP,
            maxTotal = MAX_OPENING_TOTAL,
            ratePerIp = HANDSHAKE_RATE_PER_IP,
            burstPerIp = HANDSHAKE_BURST_PER_IP,
            rateTotal = HANDSHAKE_RATE_TOTAL,
            burstTotal = HANDSHAKE_BURST_TOTAL,
        )
    }

    private fun checkRefusal(
        params: PoolCheckParams,
        entryBucket: Bucket?,
        totalBucket: Bucket,
        now: Double,
    ): Refusal? {
        val curTotal = if (params.pool == Pool.PRIORITY) openingPriority else openingGeneral
        val availableIp =
            entryBucket?.available(now, params.ratePerIp, params.burstPerIp.toDouble())
                ?: params.burstPerIp.toDouble()
        return when {
            params.openingPerIp >= params.maxPerIp -> Refusal.OPENING_PER_IP
            curTotal >= params.maxTotal -> Refusal.OPENING_TOTAL
            availableIp < 1.0 -> Refusal.RATE_PER_IP
            totalBucket.available(now, params.rateTotal, params.burstTotal.toDouble()) < 1.0 -> Refusal.RATE_TOTAL
            else -> null
        }
    }

    fun anonymous(
        ticket: Ticket,
        now: Double,
    ): Boolean {
        checkNow(now)
        val entry = live[ticket.id] ?: return false
        if (entry.refunded) return false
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

    fun trusted(
        ticket: Ticket,
        now: Double,
    ) {
        checkNow(now)
        val entry = live[ticket.id] ?: return
        if (entry.refunded || entry.anonymous) return
        entry.refunded = true
        if (ticket.pool == Pool.PRIORITY) {
            totalBuckets[Pool.PRIORITY]?.giveBack(now, PRIORITY_RATE_TOTAL, PRIORITY_BURST_TOTAL.toDouble())
            priorityRecords[ticket.ip]?.bucket?.giveBack(now, PRIORITY_RATE_PER_IP, PRIORITY_BURST_PER_IP.toDouble())
        } else {
            totalBuckets[Pool.GENERAL]?.giveBack(now, HANDSHAKE_RATE_TOTAL, HANDSHAKE_BURST_TOTAL.toDouble())
            generalEntries[ticket.ip]?.bucket?.giveBack(now, HANDSHAKE_RATE_PER_IP, HANDSHAKE_BURST_PER_IP.toDouble())
        }
    }

    fun finish(
        ticket: Ticket,
        now: Double,
    ) {
        checkNow(now)
        val entry = live.remove(ticket.id) ?: return
        releaseOpening(ticket)
        if (entry.anonymous) {
            releaseAnonymous(ticket.ip)
        }
        if (ticket.pool == Pool.PRIORITY && !entry.refunded) {
            applyPriorityStrike(ticket.ip, now)
        }
    }

    private fun releaseOpening(ticket: Ticket) {
        if (ticket.pool == Pool.PRIORITY) {
            val rec = priorityRecords[ticket.ip]
            if (rec != null) {
                if (rec.opening > 0) rec.opening -= 1
                if (rec.opening == 0 && rec.handles.isEmpty() && rec.closed.isEmpty() &&
                    ticket.ip !in legacyPriorityIps
                ) {
                    priorityRecords.remove(ticket.ip)
                }
            }
            if (openingPriority > 0) openingPriority -= 1
        } else {
            generalEntries[ticket.ip]?.let {
                if (it.opening > 0) it.opening -= 1
            }
            if (openingGeneral > 0) openingGeneral -= 1
        }
    }

    private fun releaseAnonymous(ip: String) {
        val cur = anonymousPerIp[ip] ?: 0
        if (cur <= 1) anonymousPerIp.remove(ip) else anonymousPerIp[ip] = cur - 1
        if (anonymousTotal > 0) anonymousTotal -= 1
    }

    /** Cấp ưu tiên cho [ip] gắn với kết nối điều khiển mTLS của thiết bị [fingerprint]. Trả 0 nếu bị từ chối. */
    fun controlOpened(
        ip: String,
        fingerprint: String,
        now: Double,
    ): Long {
        MessageRules.validateHex32(fingerprint, "fingerprint")
        checkNow(now)
        if (isDemoted(ip, now)) {
            return 0L
        }
        var record = priorityRecords[ip]
        val alreadyAttached = record != null && record.hasActiveFingerprint(fingerprint, now)
        if (!alreadyAttached) {
            val devBucket = deviceStrikes[fingerprint]
            if (devBucket != null && devBucket.available(now, strikeRate(), DEVICE_PRIORITY_STRIKES.toDouble()) < 1.0) {
                return 0L
            }
            val activeIpCount =
                priorityRecords.entries.count { (otherIp, rec) ->
                    otherIp != ip && !isDemoted(otherIp, now) && rec.hasActiveFingerprint(fingerprint, now)
                }
            if (activeIpCount >= MAX_PRIORITY_IPS_PER_DEVICE) {
                return 0L
            }
            if (devBucket == null && !makeDeviceRoom(now)) {
                return 0L
            }
        }
        if (record == null) {
            if (!makePriorityRoom(now)) {
                return 0L
            }
            record =
                PriorityRecord(
                    Bucket(PRIORITY_BURST_PER_IP.toDouble(), now),
                    Bucket(PRIORITY_STRIKES.toDouble(), now),
                )
            priorityRecords[ip] = record
        }
        val existingDev = deviceStrikes.remove(fingerprint)
        deviceStrikes[fingerprint] = existingDev ?: Bucket(DEVICE_PRIORITY_STRIKES.toDouble(), now)
        val handle = nextHandle++
        record.handles[handle] = fingerprint
        handles[handle] = ip to now
        return handle
    }

    /** Ghi nhận kết nối điều khiển của [handle] đã đóng; giữ ưu tiên thêm `PRIORITY_TTL` (24 giờ). */
    fun controlClosed(
        handle: Long,
        now: Double,
    ) {
        checkNow(now)
        if (handle <= 0L) {
            return
        }
        val item = handles.remove(handle) ?: return
        val (ip, openedAt) = item
        val record = priorityRecords[ip] ?: return
        val fingerprint = record.handles.remove(handle) ?: return
        if (now - openedAt >= STRIKE_CREDIT_AFTER && !isDemoted(ip, now)) {
            val rate = strikeRate()
            record.strikes.giveBack(now, rate, PRIORITY_STRIKES.toDouble())
            deviceStrikes.remove(fingerprint)?.let { devBucket ->
                devBucket.giveBack(now, rate, DEVICE_PRIORITY_STRIKES.toDouble())
                deviceStrikes[fingerprint] = devBucket
            }
        }
        record.closed.remove(fingerprint)
        record.closed[fingerprint] = now
        while (record.closed.size > MAX_FINGERPRINTS_PER_IP) {
            val oldestFp = record.closed.keys.first()
            record.closed.remove(oldestFp)
        }
    }

    /** Chỉ giữ quyền ưu tiên gắn với các [fingerprints] còn trong danh sách tin cậy. */
    fun retainTrusted(fingerprints: Iterable<String>) {
        val keep = fingerprints.mapTo(HashSet()) { MessageRules.validateHex32(it, "fingerprint") }
        val recIter = priorityRecords.entries.iterator()
        while (recIter.hasNext()) {
            val (ip, record) = recIter.next()
            val handleIter = record.handles.entries.iterator()
            while (handleIter.hasNext()) {
                val (handle, fp) = handleIter.next()
                if (fp !in keep) {
                    handleIter.remove()
                    handles.remove(handle)
                }
            }
            val closedIter = record.closed.keys.iterator()
            while (closedIter.hasNext()) {
                if (closedIter.next() !in keep) {
                    closedIter.remove()
                }
            }
            if (record.opening == 0 && record.handles.isEmpty() && record.closed.isEmpty() &&
                ip !in legacyPriorityIps
            ) {
                recIter.remove()
            }
        }
        val devIter = deviceStrikes.keys.iterator()
        while (devIter.hasNext()) {
            if (devIter.next() !in keep) {
                devIter.remove()
            }
        }
    }

    fun isPriority(
        ip: String,
        now: Double,
    ): Boolean {
        checkNow(now)
        return activePriorityRecord(ip, now) != null || (ip in legacyPriorityIps && !isDemoted(ip, now))
    }

    fun priorityStrikes(
        ip: String,
        now: Double,
    ): Double? {
        checkNow(now)
        val record = activePriorityRecord(ip, now) ?: return null
        return record.strikes.available(now, strikeRate(), PRIORITY_STRIKES.toDouble())
    }

    fun devicePriorityStrikes(
        fingerprint: String,
        now: Double,
    ): Double? {
        MessageRules.validateHex32(fingerprint, "fingerprint")
        checkNow(now)
        val bucket = deviceStrikes[fingerprint] ?: return null
        return bucket.available(now, strikeRate(), DEVICE_PRIORITY_STRIKES.toDouble())
    }

    private fun activePriorityRecord(
        ip: String,
        now: Double,
    ): PriorityRecord? {
        val record = priorityRecords[ip] ?: return null
        if (!isDemoted(ip, now) && (record.active(now) || ip in legacyPriorityIps)) {
            return record
        }
        if (record.opening == 0 && ip !in legacyPriorityIps) {
            priorityRecords.remove(ip)
        }
        return null
    }

    private fun isDemoted(
        ip: String,
        now: Double,
    ): Boolean {
        val until = demotedIps[ip] ?: return false
        if (now < until) {
            return true
        }
        demotedIps.remove(ip)
        return false
    }

    private fun applyPriorityStrike(
        ip: String,
        now: Double,
    ) {
        val record = activePriorityRecord(ip, now) ?: return
        val rate = strikeRate()
        for (fp in record.activeFingerprints(now)) {
            val devBucket = deviceStrikes.remove(fp) ?: continue
            devBucket.take(now, rate, DEVICE_PRIORITY_STRIKES.toDouble())
            if (devBucket.tokens < 0.0) {
                devBucket.tokens = 0.0
            }
            deviceStrikes[fp] = devBucket
        }
        val cap = PRIORITY_STRIKES.toDouble()
        if (record.strikes.available(now, rate, cap) >= 1.0) {
            record.strikes.take(now, rate, cap)
        } else {
            demoteIp(ip, now)
        }
    }

    private fun demoteIp(
        ip: String,
        now: Double,
    ) {
        demotedIps.remove(ip)
        legacyPriorityIps.remove(ip)
        if (demotedIps.size >= MAX_DEMOTED_IPS) {
            val expIter = demotedIps.entries.iterator()
            while (expIter.hasNext()) {
                if (now >= expIter.next().value) {
                    expIter.remove()
                }
            }
            while (demotedIps.size >= MAX_DEMOTED_IPS) {
                val earliest = demotedIps.entries.minByOrNull { it.value }?.key ?: break
                demotedIps.remove(earliest)
            }
        }
        if (demotedIps.size < MAX_DEMOTED_IPS) {
            demotedIps[ip] = now + PRIORITY_TTL
        }
        val record = priorityRecords[ip] ?: return
        for (handle in record.handles.keys) {
            handles.remove(handle)
        }
        record.handles.clear()
        record.closed.clear()
        if (record.opening == 0) {
            priorityRecords.remove(ip)
        }
    }

    private fun pruneGeneralStep(now: Double) {
        val fullBurst = HANDSHAKE_BURST_PER_IP.toDouble()
        repeat(PRUNE_STEP) {
            val firstEntry = generalEntries.entries.firstOrNull() ?: return
            val ip = firstEntry.key
            val entry = firstEntry.value
            if (entry.opening > 0) {
                generalEntries.remove(ip)
                generalEntries[ip] = entry
            } else if (entry.bucket.available(now, HANDSHAKE_RATE_PER_IP, fullBurst) >= fullBurst) {
                generalEntries.remove(ip)
            } else {
                return
            }
        }
    }

    private fun makeGeneralRoom(): Boolean {
        while (generalEntries.size >= MAX_TRACKED_IPS) {
            val victim = generalEntries.entries.firstOrNull { it.value.opening == 0 }?.key ?: return false
            generalEntries.remove(victim)
        }
        return true
    }

    private fun makePriorityRoom(now: Double): Boolean {
        if (priorityRecords.size < MAX_PRIORITY_IPS) {
            return true
        }
        val iter = priorityRecords.entries.iterator()
        while (iter.hasNext()) {
            val (ip, record) = iter.next()
            if (record.opening == 0 && !record.active(now) && ip !in legacyPriorityIps) {
                iter.remove()
            }
        }
        if (priorityRecords.size < MAX_PRIORITY_IPS) {
            return true
        }
        val idle =
            priorityRecords.entries
                .filter { (ip, r) -> r.handles.isEmpty() && r.opening == 0 && ip !in legacyPriorityIps }
                .sortedBy { it.value.lastClosed() }
                .map { it.key }
        for (victim in idle) {
            if (priorityRecords.size < MAX_PRIORITY_IPS) {
                break
            }
            priorityRecords.remove(victim)
        }
        return priorityRecords.size < MAX_PRIORITY_IPS
    }

    private fun makeDeviceRoom(now: Double): Boolean {
        if (deviceStrikes.size < MAX_TRACKED_DEVICES) {
            return true
        }
        val activeFps = HashSet<String>()
        for ((otherIp, rec) in priorityRecords) {
            if (!isDemoted(otherIp, now)) {
                activeFps.addAll(rec.activeFingerprints(now))
            }
        }
        val rate = strikeRate()
        val cap = DEVICE_PRIORITY_STRIKES.toDouble()
        val iter = deviceStrikes.entries.iterator()
        while (iter.hasNext() && deviceStrikes.size >= MAX_TRACKED_DEVICES) {
            val (fp, bucket) = iter.next()
            if (fp !in activeFps && bucket.available(now, rate, cap) >= cap) {
                iter.remove()
            }
        }
        val fallbackIter = deviceStrikes.keys.iterator()
        while (fallbackIter.hasNext() && deviceStrikes.size >= MAX_TRACKED_DEVICES) {
            if (fallbackIter.next() !in activeFps) {
                fallbackIter.remove()
            }
        }
        return deviceStrikes.size < MAX_TRACKED_DEVICES
    }

    private fun strikeRate(): Double = if (STRIKE_REFILL > 0.0) 1.0 / STRIKE_REFILL else Double.POSITIVE_INFINITY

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
        const val PRIORITY_TTL: Double = 24.0 * 3600.0
        const val MAX_TRACKED_IPS: Int = 4096
        const val MAX_PRIORITY_IPS: Int = 256
        const val MAX_DEMOTED_IPS: Int = 1024
        const val PRIORITY_STRIKES: Int = 4
        const val DEVICE_PRIORITY_STRIKES: Int = 4
        const val MAX_PRIORITY_IPS_PER_DEVICE: Int = 2
        const val MAX_TRACKED_DEVICES: Int = 1024
        const val STRIKE_REFILL: Double = 600.0
        const val STRIKE_CREDIT_AFTER: Double = 60.0
        private const val MAX_FINGERPRINTS_PER_IP: Int = 64
        private const val PRUNE_STEP: Int = 4
    }
}
