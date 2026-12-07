package io.github.tungkernel.teleport.core

/** Token bucket tính bằng byte / đơn vị để giới hạn tốc độ (sans-IO). */
class TokenBucket(
    val rate: Double,
    val burst: Double = CHUNK_SIZE.toDouble(),
) {
    private var tokens: Double = burst
    private var stamp: Double? = null

    init {
        require(rate.isFinite() && rate > 0.0) { "rate phải là số hữu hạn > 0" }
        require(burst.isFinite() && burst >= 1.0) { "burst phải là số hữu hạn >= 1" }
    }

    fun available(now: Double): Double {
        checkNow(now)
        val last = stamp ?: return burst
        return minOf(burst, tokens + rate * (now - last))
    }

    fun delay(
        n: Long,
        now: Double,
    ): Double {
        checkN(n)
        return maxOf(0.0, (n.toDouble() - available(now)) / rate)
    }

    fun take(
        n: Long,
        now: Double,
    ) {
        checkN(n)
        val updated = available(now) - n.toDouble()
        tokens = updated
        stamp = now
    }

    private fun checkN(n: Long) {
        require(n >= 1L && n.toDouble() <= burst) { "n phải trong 1..$burst" }
    }

    private fun checkNow(now: Double) {
        require(now.isFinite()) { "now phải là số hữu hạn" }
        val last = stamp
        require(last == null || now >= last) { "now không được nhỏ hơn mốc của lần take gần nhất" }
    }

    companion object {
        const val CHUNK_SIZE: Int = 64 * 1024
    }
}
