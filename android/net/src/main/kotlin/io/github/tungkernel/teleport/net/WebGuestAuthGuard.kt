package io.github.tungkernel.teleport.net

import java.net.Inet4Address
import java.net.Inet6Address
import java.net.InetAddress
import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.ConcurrentHashMap

/** Kiểm tra và bảo vệ xác thực, giới hạn tốc độ và phạm vi mạng nội bộ cho [WebGuestServer]. */
internal class WebGuestAuthGuard(
    private val token: String,
    private val pin: String,
    private val clockMs: () -> Long,
) {
    private val failedAuth = ConcurrentHashMap<String, AuthFailureRecord>()
    private val textTimestamps = ConcurrentHashMap<String, MutableList<Long>>()
    private val extendTimestamps = ConcurrentHashMap<String, Long>()
    private val random = SecureRandom()

    data class AuthFailureRecord(
        val attempts: Int,
        val unlockAtMs: Long,
    )

    data class PinCheckResult(
        val ok: Boolean,
        val statusCode: Int,
        val remainingAttempts: Int = 0,
        val retryAfterSec: Long = 0L,
    )

    fun isIpLocked(ip: String): Long {
        val rec = failedAuth[ip] ?: return 0L
        val now = clockMs()
        if (rec.unlockAtMs > now) {
            return ((rec.unlockAtMs - now) / MS_PER_SEC).coerceAtLeast(1L)
        }
        if (rec.unlockAtMs > 0L) {
            failedAuth.remove(ip)
        }
        return 0L
    }

    fun tokenMatches(candidate: String?): Boolean {
        if (candidate.isNullOrBlank()) return false
        return constantTimeEquals(candidate.trim(), token)
    }

    fun isRequestAuthorized(
        headers: Map<String, String>,
        query: Map<String, String>,
    ): Boolean {
        val headerToken = headers["x-teleport-token"]
        val queryToken = query["token"]
        val cookieToken = extractCookie(headers["cookie"], COOKIE_TOKEN)
        val hasValidToken =
            tokenMatches(cookieToken) ||
                tokenMatches(queryToken) ||
                tokenMatches(headerToken)
        if (!hasValidToken) return false

        // Tương thích client cũ gửi kèm X-Teleport-Pin / ?pin= phải khớp nếu có truyền.
        val providedPin = headers["x-teleport-pin"] ?: query["pin"]
        if (!providedPin.isNullOrEmpty()) {
            return constantTimeEquals(providedPin.filter(Char::isDigit), pin)
        }
        return true
    }

    /**
     * Xác thực request kèm khóa IP và đếm lần sai khi client gửi token/PIN không khớp.
     * Nếu client không gửi bất kỳ credential nào (vd: tải trang nhập PIN lần đầu), không tính là thử sai.
     */
    fun verifyRequest(
        clientIp: String,
        headers: Map<String, String>,
        query: Map<String, String>,
    ): PinCheckResult {
        val lockedSec = isIpLocked(clientIp)
        if (lockedSec > 0L) {
            return PinCheckResult(
                ok = false,
                statusCode = HttpStatus.TOO_MANY_REQUESTS,
                retryAfterSec = lockedSec,
            )
        }
        if (isRequestAuthorized(headers, query)) {
            return PinCheckResult(ok = true, statusCode = HttpStatus.OK)
        }
        val attempted =
            !headers["x-teleport-token"].isNullOrBlank() ||
                !query["token"].isNullOrBlank() ||
                !extractCookie(headers["cookie"], COOKIE_TOKEN).isNullOrBlank() ||
                !headers["x-teleport-pin"].isNullOrBlank() ||
                !query["pin"].isNullOrBlank()
        if (attempted) {
            return recordFailure(clientIp)
        }
        return PinCheckResult(ok = false, statusCode = HttpStatus.FORBIDDEN)
    }

    fun verifyPin(
        clientIp: String,
        rawPin: String,
    ): PinCheckResult {
        val lockedSec = isIpLocked(clientIp)
        if (lockedSec > 0L) {
            return PinCheckResult(
                ok = false,
                statusCode = HttpStatus.TOO_MANY_REQUESTS,
                retryAfterSec = lockedSec,
            )
        }
        val normalized = rawPin.filter(Char::isDigit)
        if (normalized.isNotEmpty() && constantTimeEquals(normalized, pin)) {
            failedAuth.remove(clientIp)
            return PinCheckResult(ok = true, statusCode = HttpStatus.OK)
        }
        return recordFailure(clientIp)
    }

    fun recordFailure(clientIp: String): PinCheckResult {
        if (failedAuth.size >= WebGuestDefaults.MAX_TRACKED_IPS && !failedAuth.containsKey(clientIp)) {
            failedAuth.clear()
        }
        val now = clockMs()
        val updated =
            failedAuth.compute(clientIp) { _, prev ->
                val baseAttempts =
                    if (prev != null && prev.unlockAtMs > 0L && prev.unlockAtMs <= now) {
                        0
                    } else {
                        prev?.attempts ?: 0
                    }
                val nextAttempts = baseAttempts + 1
                val unlockAt =
                    if (nextAttempts >= WebGuestDefaults.MAX_AUTH_ATTEMPTS) {
                        now + WebGuestDefaults.AUTH_LOCKOUT_MS
                    } else {
                        0L
                    }
                AuthFailureRecord(nextAttempts, unlockAt)
            } ?: AuthFailureRecord(1, 0L)
        return if (updated.attempts >= WebGuestDefaults.MAX_AUTH_ATTEMPTS) {
            PinCheckResult(
                ok = false,
                statusCode = HttpStatus.TOO_MANY_REQUESTS,
                remainingAttempts = 0,
                retryAfterSec = (WebGuestDefaults.AUTH_LOCKOUT_MS / MS_PER_SEC).coerceAtLeast(1L),
            )
        } else {
            PinCheckResult(
                ok = false,
                statusCode = HttpStatus.FORBIDDEN,
                remainingAttempts = WebGuestDefaults.MAX_AUTH_ATTEMPTS - updated.attempts,
            )
        }
    }

    fun checkTextRateLimit(clientIp: String): Boolean {
        val now = clockMs()
        val list = textTimestamps.computeIfAbsent(clientIp) { mutableListOf() }
        synchronized(list) {
            list.removeAll { (now - it) > WebGuestDefaults.TEXT_RATE_WINDOW_MS }
            if (list.size >= WebGuestDefaults.TEXT_RATE_MAX) {
                return false
            }
            list.add(now)
            return true
        }
    }

    fun checkExtendRateLimit(clientIp: String): Long {
        val now = clockMs()
        val last = extendTimestamps[clientIp]
        if (last != null && (now - last) < WebGuestDefaults.EXTEND_RATE_LIMIT_MS) {
            val remainMs = WebGuestDefaults.EXTEND_RATE_LIMIT_MS - (now - last)
            return (remainMs / MS_PER_SEC).coerceAtLeast(1L)
        }
        if (extendTimestamps.size >= WebGuestDefaults.MAX_TRACKED_IPS) {
            extendTimestamps.clear()
        }
        extendTimestamps[clientIp] = now
        return 0L
    }

    fun resolvePeerId(headers: Map<String, String>): String {
        val fromCookie = extractCookie(headers["cookie"], COOKIE_PEER)
        if (!fromCookie.isNullOrBlank() && PEER_ID_REGEX.matches(fromCookie)) {
            return fromCookie
        }
        val bytes = ByteArray(PEER_ID_BYTES)
        random.nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it) }
    }

    fun authCookies(peerId: String): List<String> =
        listOf(
            "$COOKIE_PEER=$peerId; Path=/; HttpOnly; SameSite=Strict",
            "$COOKIE_TOKEN=$token; Path=/; HttpOnly; SameSite=Strict",
        )

    companion object {
        const val COOKIE_TOKEN = "teleport_token"
        const val COOKIE_PEER = "teleport_peer"
        private const val PEER_ID_BYTES = 8
        private const val MS_PER_SEC = 1000L
        private const val CGNAT_FIRST_OCTET = 100
        private const val CGNAT_SECOND_MIN = 64
        private const val CGNAT_SECOND_MAX = 127
        private const val IPV6_ULA_MASK = 0xFE
        private const val IPV6_ULA_PREFIX = 0xFC
        private const val BYTE_MASK = 0xFF
        private val PEER_ID_REGEX = Regex("^[0-9a-fA-F]{8,32}$")

        fun extractCookie(
            cookieHeader: String?,
            name: String,
        ): String? {
            if (cookieHeader.isNullOrBlank()) return null
            for (part in cookieHeader.split(';')) {
                val idx = part.indexOf('=')
                if (idx <= 0) continue
                val key = part.substring(0, idx).trim()
                if (key == name) {
                    return part.substring(idx + 1).trim()
                }
            }
            return null
        }

        fun constantTimeEquals(
            a: String,
            b: String,
        ): Boolean =
            MessageDigest.isEqual(
                a.toByteArray(StandardCharsets.UTF_8),
                b.toByteArray(StandardCharsets.UTF_8),
            )

        /** Chỉ cho phép kết nối từ loopback, mạng riêng LAN, link-local hoặc CGNAT. */
        fun isAllowedLanAddress(address: InetAddress?): Boolean {
            if (address == null) return false
            if (address.isLoopbackAddress || address.isSiteLocalAddress || address.isLinkLocalAddress) {
                return true
            }
            if (address is Inet4Address) {
                val raw = address.address
                val b0 = raw[0].toInt() and BYTE_MASK
                val b1 = raw[1].toInt() and BYTE_MASK
                return b0 == CGNAT_FIRST_OCTET && b1 in CGNAT_SECOND_MIN..CGNAT_SECOND_MAX
            }
            if (address is Inet6Address) {
                val first = address.address[0].toInt() and BYTE_MASK
                return (first and IPV6_ULA_MASK) == IPV6_ULA_PREFIX
            }
            return false
        }
    }
}
