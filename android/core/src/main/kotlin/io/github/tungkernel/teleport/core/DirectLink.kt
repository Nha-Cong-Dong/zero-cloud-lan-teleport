package io.github.tungkernel.teleport.core

import java.io.ByteArrayOutputStream

/**
 * Mô hình và máy trạng thái kết nối trực tiếp không cần router (sans-IO, thuần Kotlin JVM).
 *
 * Đồng bộ 1-1 định dạng URI `teleport-direct://v1?...` và vòng đời phiên với
 * `src/teleport/core/direct_link.py` trên bản Desktop.
 */
object DirectLinkConstants {
    const val URI_SCHEME: String = "teleport-direct"
    const val URI_VERSION: String = "v1"
    const val DEFAULT_PORT: Int = 47474
    const val DEFAULT_IDLE_TIMEOUT_SECONDS: Double = 120.0
    const val DEFAULT_CONNECT_TIMEOUT_SECONDS: Double = 30.0
    const val MAX_SSID_BYTES: Int = 32
    const val MIN_PASSPHRASE_LENGTH: Int = 8
    const val MAX_PASSPHRASE_LENGTH: Int = 63
    const val MIN_DEVICE_PREFIX_LENGTH: Int = 8
    const val MIN_FINGERPRINT_PREFIX_LENGTH: Int = 16
    const val MAX_HEX_PREFIX_LENGTH: Int = 64
    const val MIN_PORT: Int = 1
    const val MAX_PORT: Int = 65535
}

class DirectLinkException(message: String) : IllegalArgumentException(message)

enum class DirectLinkRole {
    NONE,
    HOST,
    CLIENT,
}

enum class DirectLinkPhase {
    IDLE,
    STARTING_HOST,
    HOSTING,
    CONNECTING_CLIENT,
    ACTIVE,
    TEARING_DOWN,
}

data class DirectEndpoint(
    val ssid: String,
    val passphrase: String,
    val ipv4: String,
    val port: Int = DirectLinkConstants.DEFAULT_PORT,
    val deviceIdPrefix: String = "",
    val certFingerprintPrefix: String = "",
    val bssid: String = "",
    val expiresAtEpochSeconds: Long? = null,
) {
    init {
        validateSsid(ssid)
        validatePassphrase(passphrase)
        validateLocalIpv4(ipv4)
        if (port !in DirectLinkConstants.MIN_PORT..DirectLinkConstants.MAX_PORT) {
            throw DirectLinkException("Cổng TCP phải nằm trong khoảng 1..65535")
        }
        validateHexPrefix(
            deviceIdPrefix,
            fieldName = "deviceIdPrefix",
            minLength = DirectLinkConstants.MIN_DEVICE_PREFIX_LENGTH,
        )
        validateHexPrefix(
            certFingerprintPrefix,
            fieldName = "certFingerprintPrefix",
            minLength = DirectLinkConstants.MIN_FINGERPRINT_PREFIX_LENGTH,
        )
        validateBssid(bssid)
        if (expiresAtEpochSeconds != null && expiresAtEpochSeconds < 0L) {
            throw DirectLinkException("Thời hạn expiresAtEpochSeconds phải không âm")
        }
    }

    fun isExpired(nowEpochSeconds: Long): Boolean {
        val exp = expiresAtEpochSeconds ?: return false
        return nowEpochSeconds >= exp
    }
}

sealed interface DirectLinkAction {
    data object StartHost : DirectLinkAction

    data class StopHost(val reason: String) : DirectLinkAction

    data class ConnectClient(val endpoint: DirectEndpoint) : DirectLinkAction

    data class DisconnectClient(val reason: String) : DirectLinkAction
}

object DirectLinkUri {
    private val prefixString = "${DirectLinkConstants.URI_SCHEME}://${DirectLinkConstants.URI_VERSION}?"
    private val prefixWithSlash = "${DirectLinkConstants.URI_SCHEME}://${DirectLinkConstants.URI_VERSION}/?"

    fun encode(endpoint: DirectEndpoint): String {
        val params =
            buildList {
                add("s" to endpoint.ssid)
                add("p" to endpoint.passphrase)
                add("h" to endpoint.ipv4)
                add("n" to endpoint.port.toString())
                if (endpoint.deviceIdPrefix.isNotEmpty()) add("d" to endpoint.deviceIdPrefix.lowercase())
                if (endpoint.certFingerprintPrefix.isNotEmpty()) add("f" to endpoint.certFingerprintPrefix.lowercase())
                if (endpoint.bssid.isNotEmpty()) add("b" to endpoint.bssid.lowercase())
                if (endpoint.expiresAtEpochSeconds != null) add("e" to endpoint.expiresAtEpochSeconds.toString())
            }
        val query = params.joinToString("&") { (k, v) -> "$k=${percentEncode(v)}" }
        return "$prefixString$query"
    }

    fun decode(uri: String): DirectEndpoint {
        val trimmed = uri.trim()
        if (trimmed.isEmpty()) throw DirectLinkException("URI kết nối trực tiếp rỗng")
        val rawQuery =
            when {
                trimmed.startsWith(prefixString, ignoreCase = true) -> trimmed.substring(prefixString.length)
                trimmed.startsWith(prefixWithSlash, ignoreCase = true) -> trimmed.substring(prefixWithSlash.length)
                else -> throw DirectLinkException("URI không đúng tiền tố teleport-direct://v1?")
            }
        if (rawQuery.contains('#')) {
            throw DirectLinkException("URI không được chứa fragment")
        }
        val params = parseQuery(rawQuery)
        val ssid = params["s"] ?: throw DirectLinkException("Thiếu tham số s (SSID)")
        val passphrase = params["p"] ?: throw DirectLinkException("Thiếu tham số p (passphrase)")
        val ipv4 = params["h"] ?: throw DirectLinkException("Thiếu tham số h (IPv4)")
        val portRaw = params["n"] ?: throw DirectLinkException("Thiếu tham số n (port)")
        val port = portRaw.toIntOrNull() ?: throw DirectLinkException("Cổng TCP trong URI không phải số nguyên")
        val expiresRaw = params["e"]
        val expires =
            if (expiresRaw.isNullOrEmpty()) {
                null
            } else {
                expiresRaw.toLongOrNull() ?: throw DirectLinkException("Thời hạn trong URI không hợp lệ")
            }
        return DirectEndpoint(
            ssid = ssid,
            passphrase = passphrase,
            ipv4 = ipv4,
            port = port,
            deviceIdPrefix = params["d"].orEmpty().lowercase(),
            certFingerprintPrefix = params["f"].orEmpty().lowercase(),
            bssid = params["b"].orEmpty().lowercase(),
            expiresAtEpochSeconds = expires,
        )
    }

    private fun parseQuery(rawQuery: String): Map<String, String> {
        if (rawQuery.isEmpty()) return emptyMap()
        val result = LinkedHashMap<String, String>()
        for (pair in rawQuery.split('&')) {
            if (pair.isEmpty()) continue
            val eqIdx = pair.indexOf('=')
            val key = if (eqIdx >= 0) percentDecode(pair.substring(0, eqIdx)) else percentDecode(pair)
            val value = if (eqIdx >= 0) percentDecode(pair.substring(eqIdx + 1)) else ""
            if (result.containsKey(key)) {
                throw DirectLinkException("Tham số lặp trong URI: $key")
            }
            result[key] = value
        }
        return result
    }
}

class DirectLinkSession {
    var role: DirectLinkRole = DirectLinkRole.NONE
        private set
    var phase: DirectLinkPhase = DirectLinkPhase.IDLE
        private set
    var endpoint: DirectEndpoint? = null
        private set

    private var deadlineSeconds: Double? = null
    private var idleTimeoutSeconds: Double = DirectLinkConstants.DEFAULT_IDLE_TIMEOUT_SECONDS

    fun nextDeadline(): Double? = deadlineSeconds

    fun startHost(
        nowSeconds: Double,
        idleTimeoutSeconds: Double = DirectLinkConstants.DEFAULT_IDLE_TIMEOUT_SECONDS,
    ): List<DirectLinkAction> {
        requireFinitePositive(nowSeconds, idleTimeoutSeconds)
        if (phase != DirectLinkPhase.IDLE) {
            throw DirectLinkException("Không thể bật Host khi đang ở trạng thái $phase")
        }
        role = DirectLinkRole.HOST
        phase = DirectLinkPhase.STARTING_HOST
        endpoint = null
        this.idleTimeoutSeconds = idleTimeoutSeconds
        deadlineSeconds = nowSeconds + idleTimeoutSeconds
        return listOf(DirectLinkAction.StartHost)
    }

    fun hostStarted(
        endpoint: DirectEndpoint,
        nowSeconds: Double,
    ): List<DirectLinkAction> {
        require(nowSeconds.isFinite()) { "Mốc thời gian không hợp lệ" }
        if (phase != DirectLinkPhase.STARTING_HOST) return emptyList()
        phase = DirectLinkPhase.HOSTING
        this.endpoint = endpoint
        deadlineSeconds = nowSeconds + idleTimeoutSeconds
        return emptyList()
    }

    fun hostFailed(): List<DirectLinkAction> {
        if (role != DirectLinkRole.HOST) return emptyList()
        reset()
        return emptyList()
    }

    fun startClient(
        endpoint: DirectEndpoint,
        nowSeconds: Double,
        connectTimeoutSeconds: Double = DirectLinkConstants.DEFAULT_CONNECT_TIMEOUT_SECONDS,
    ): List<DirectLinkAction> {
        requireFinitePositive(nowSeconds, connectTimeoutSeconds)
        if (phase != DirectLinkPhase.IDLE) {
            throw DirectLinkException("Không thể nối Client khi đang ở trạng thái $phase")
        }
        role = DirectLinkRole.CLIENT
        phase = DirectLinkPhase.CONNECTING_CLIENT
        this.endpoint = endpoint
        deadlineSeconds = nowSeconds + connectTimeoutSeconds
        return listOf(DirectLinkAction.ConnectClient(endpoint))
    }

    fun peerConnected(): List<DirectLinkAction> {
        if (phase == DirectLinkPhase.HOSTING || phase == DirectLinkPhase.CONNECTING_CLIENT) {
            phase = DirectLinkPhase.ACTIVE
            deadlineSeconds = null
        }
        return emptyList()
    }

    fun peerDisconnected(nowSeconds: Double): List<DirectLinkAction> {
        require(nowSeconds.isFinite()) { "Mốc thời gian không hợp lệ" }
        if (phase != DirectLinkPhase.ACTIVE) return emptyList()
        if (role == DirectLinkRole.HOST) {
            phase = DirectLinkPhase.HOSTING
            deadlineSeconds = nowSeconds + idleTimeoutSeconds
        }
        return emptyList()
    }

    fun stop(reason: String = "user"): List<DirectLinkAction> {
        if (phase == DirectLinkPhase.IDLE || phase == DirectLinkPhase.TEARING_DOWN) return emptyList()
        val currentRole = role
        phase = DirectLinkPhase.TEARING_DOWN
        deadlineSeconds = null
        return when (currentRole) {
            DirectLinkRole.HOST -> listOf(DirectLinkAction.StopHost(reason))
            DirectLinkRole.CLIENT -> listOf(DirectLinkAction.DisconnectClient(reason))
            DirectLinkRole.NONE -> {
                reset()
                emptyList()
            }
        }
    }

    fun stopped() {
        reset()
    }

    fun tick(nowSeconds: Double): List<DirectLinkAction> {
        require(nowSeconds.isFinite()) { "Mốc thời gian không hợp lệ" }
        val limit = deadlineSeconds ?: return emptyList()
        if (nowSeconds < limit) return emptyList()
        return stop(reason = "timeout")
    }

    private fun reset() {
        role = DirectLinkRole.NONE
        phase = DirectLinkPhase.IDLE
        endpoint = null
        deadlineSeconds = null
    }
}

private const val ASCII_SPACE = 0x20
private const val ASCII_TILDE = 0x7E
private const val ASCII_DEL = 0x7F
private const val HEX_BASE = 16
private const val BYTE_MASK = 0xFF
private const val HIGH_NIBBLE_SHIFT = 4
private const val LOW_NIBBLE_MASK = 0x0F
private const val IPV4_OCTET_COUNT = 4
private const val PRIVATE_10 = 10
private const val PRIVATE_172 = 172
private const val PRIVATE_172_MIN = 16
private const val PRIVATE_172_MAX = 31
private const val PRIVATE_192 = 192
private const val PRIVATE_192_SECOND = 168
private const val LINK_LOCAL_169 = 169
private const val LINK_LOCAL_254 = 254
private const val PERCENT_SEQ_LENGTH = 3

private val HEX_REGEX = Regex("^[0-9a-f]+$")
private val BSSID_REGEX = Regex("^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
private val HEX_CHARS = "0123456789ABCDEF".toCharArray()

private fun requireFinitePositive(
    nowSeconds: Double,
    timeoutSeconds: Double,
) {
    if (!nowSeconds.isFinite() || !timeoutSeconds.isFinite() || timeoutSeconds <= 0.0) {
        throw DirectLinkException("Tham số thời gian không hợp lệ")
    }
}

private fun validateSsid(ssid: String) {
    if (ssid.isEmpty()) throw DirectLinkException("SSID không được để trống")
    if (ssid.toByteArray(Charsets.UTF_8).size > DirectLinkConstants.MAX_SSID_BYTES) {
        throw DirectLinkException("SSID vượt quá 32 byte")
    }
    if (ssid.any { it.code < ASCII_SPACE || it.code == ASCII_DEL }) {
        throw DirectLinkException("SSID chứa ký tự điều khiển không hợp lệ")
    }
}

private fun validatePassphrase(passphrase: String) {
    if (passphrase.length !in DirectLinkConstants.MIN_PASSPHRASE_LENGTH..DirectLinkConstants.MAX_PASSPHRASE_LENGTH) {
        throw DirectLinkException("Mật khẩu Wi-Fi tạm phải dài từ 8 đến 63 ký tự")
    }
    if (passphrase.any { it.code < ASCII_SPACE || it.code > ASCII_TILDE }) {
        throw DirectLinkException("Mật khẩu Wi-Fi tạm chỉ chấp nhận ký tự ASCII in được")
    }
}

private fun validateLocalIpv4(ipv4: String) {
    val parts = ipv4.split('.')
    if (parts.size != IPV4_OCTET_COUNT) throw DirectLinkException("Địa chỉ IPv4 không hợp lệ")
    val octets =
        parts.map { part ->
            if (part.isEmpty() || (part.length > 1 && part[0] == '0')) {
                throw DirectLinkException("Địa chỉ IPv4 không hợp lệ")
            }
            val num = part.toIntOrNull() ?: throw DirectLinkException("Địa chỉ IPv4 không hợp lệ")
            if (num !in 0..BYTE_MASK) throw DirectLinkException("Địa chỉ IPv4 không hợp lệ")
            num
        }
    val isPrivate =
        octets[0] == PRIVATE_10 ||
            (octets[0] == PRIVATE_172 && octets[1] in PRIVATE_172_MIN..PRIVATE_172_MAX) ||
            (octets[0] == PRIVATE_192 && octets[1] == PRIVATE_192_SECOND)
    val isLinkLocal = octets[0] == LINK_LOCAL_169 && octets[1] == LINK_LOCAL_254
    if (!isPrivate && !isLinkLocal) {
        throw DirectLinkException("Địa chỉ IPv4 phải thuộc dải mạng nội bộ")
    }
}

private fun validateHexPrefix(
    value: String,
    fieldName: String,
    minLength: Int,
) {
    if (value.isEmpty()) return
    val norm = value.lowercase()
    if (norm.length !in minLength..DirectLinkConstants.MAX_HEX_PREFIX_LENGTH || !HEX_REGEX.matches(norm)) {
        throw DirectLinkException("$fieldName không hợp lệ")
    }
}

private fun validateBssid(bssid: String) {
    if (bssid.isEmpty()) return
    if (!BSSID_REGEX.matches(bssid.lowercase())) {
        throw DirectLinkException("BSSID không hợp lệ")
    }
}

private fun isUnreserved(byte: Int): Boolean {
    val c = byte.toChar()
    return (c in 'A'..'Z') || (c in 'a'..'z') || (c in '0'..'9') || c == '-' || c == '.' || c == '_' || c == '~'
}

private fun percentEncode(input: String): String {
    val bytes = input.toByteArray(Charsets.UTF_8)
    val out = StringBuilder(bytes.size)
    for (b in bytes) {
        val unsigned = b.toInt() and BYTE_MASK
        if (isUnreserved(unsigned)) {
            out.append(unsigned.toChar())
        } else {
            out.append('%')
            out.append(HEX_CHARS[unsigned ushr HIGH_NIBBLE_SHIFT])
            out.append(HEX_CHARS[unsigned and LOW_NIBBLE_MASK])
        }
    }
    return out.toString()
}

private fun percentDecode(input: String): String {
    val out = ByteArrayOutputStream(input.length)
    var i = 0
    while (i < input.length) {
        val ch = input[i]
        if (ch == '%') {
            if (i + 2 >= input.length) throw DirectLinkException("Mã hóa phần trăm bị cắt cụt")
            val hex = input.substring(i + 1, i + PERCENT_SEQ_LENGTH)
            val parsed = hex.toIntOrNull(HEX_BASE) ?: throw DirectLinkException("Mã hóa phần trăm không hợp lệ")
            out.write(parsed)
            i += PERCENT_SEQ_LENGTH
        } else if (ch == '+') {
            out.write(ASCII_SPACE)
            i += 1
        } else {
            val cp = input.codePointAt(i)
            val charCount = Character.charCount(cp)
            val utf8 = input.substring(i, i + charCount).toByteArray(Charsets.UTF_8)
            out.write(utf8)
            i += charCount
        }
    }
    return out.toByteArray().toString(Charsets.UTF_8)
}
