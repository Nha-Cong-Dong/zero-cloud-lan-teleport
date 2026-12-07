package io.github.tungkernel.teleport.core

import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.util.Locale

/** Lỗi bản ghi mDNS của thiết bị khác: tên dịch vụ, TXT, cổng hoặc địa chỉ sai. */
class DiscoveryRecordError(message: String, cause: Throwable? = null) : IllegalArgumentException(message, cause)

data class TxtRecord(
    val deviceId: String,
    val name: String,
    val os: String,
    val proto: Long,
)

data class ResolvedService(
    val name: String,
    val txt: Map<String, ByteArray?>,
    val port: Int?,
    val addresses: List<String>,
)

data class DiscoveredDevice(
    val deviceId: String,
    val name: String,
    val os: String,
    val proto: Long,
    val port: Int,
    val addresses: List<String>,
)

/** Khám phá thiết bị qua mDNS/DNS-SD (sans-IO): bản ghi TXT, lọc IPv4 LAN và kiểm tra dịch vụ. */
object Discovery {
    const val SERVICE_TYPE: String = "_teleport._tcp.local."
    const val SERVICE_TYPE_NO_DOT: String = "_teleport._tcp"
    const val TXT_NAME_MAX_BYTES: Int = 200
    const val MAX_ADDRESSES: Int = 16
    const val MAX_RAW_ADDRESSES: Int = 1024

    private const val SERVICE_SUFFIX: String = ".$SERVICE_TYPE"
    private const val STEALTH_ID_PREFIX_LEN = 6
    private const val MAX_PORT = 65535
    private const val IPV4_OCTETS = 4
    private const val OCTET_MAX = 255
    private const val OCTET_LAST = 3
    private const val RFC1918_10 = 10
    private const val RFC1918_172 = 172
    private const val RFC1918_172_LO = 16
    private const val RFC1918_172_HI = 31
    private const val RFC1918_192 = 192
    private const val RFC1918_168 = 168
    private const val CGNAT_100 = 100
    private const val CGNAT_LO = 64
    private const val CGNAT_HI = 127
    private const val LOOPBACK_127 = 127
    private const val LINK_LOCAL_169 = 169
    private const val LINK_LOCAL_254 = 254
    private const val MULTICAST_MIN = 224
    private const val ASCII_LIMIT = 128
    private const val BYTE_MASK = 0xFF
    private const val SHIFT_24 = 24
    private const val SHIFT_16 = 16
    private const val SHIFT_8 = 8
    private const val ZWJ_CHAR = '\u200D'
    private val PROTO_REGEX = Regex("[1-9][0-9]{0,15}")

    fun truncateTxtName(name: String): String {
        MessageRules.validateDeviceName(name)
        if (name.toByteArray(Charsets.UTF_8).size <= TXT_NAME_MAX_BYTES) {
            return name
        }
        var size = 0
        var end = 0
        while (end < name.length) {
            val cp = name.codePointAt(end)
            val charCount = Character.charCount(cp)
            val cpBytes = name.substring(end, end + charCount).toByteArray(Charsets.UTF_8).size
            if (size + cpBytes > TXT_NAME_MAX_BYTES) {
                break
            }
            size += cpBytes
            end += charCount
        }
        var result = name.substring(0, end)
        while (result.isNotEmpty()) {
            val lastCp = result.codePointBefore(result.length)
            if (!Character.isWhitespace(lastCp) && lastCp != ZWJ_CHAR.code) {
                break
            }
            result = result.substring(0, result.length - Character.charCount(lastCp))
        }
        return MessageRules.validateDeviceName(result)
    }

    fun buildTxt(
        deviceId: String,
        name: String,
        os: String,
        stealth: Boolean = false,
    ): Map<String, String> {
        MessageRules.validateDeviceId(deviceId)
        val publicName =
            if (stealth) {
                "Teleport-${deviceId.substring(0, STEALTH_ID_PREFIX_LEN)}"
            } else {
                name
            }
        return linkedMapOf(
            "id" to deviceId,
            "name" to truncateTxtName(publicName),
            "os" to MessageRules.validateOs(os),
            "proto" to MessageRules.PROTOCOL_VERSION.toString(),
        )
    }

    fun serviceName(deviceId: String): String = MessageRules.validateDeviceId(deviceId) + SERVICE_SUFFIX

    fun deviceIdFromServiceName(name: String): String? {
        if (name.length <= SERVICE_SUFFIX.length) {
            return null
        }
        val suffix = name.substring(name.length - SERVICE_SUFFIX.length)
        if (!suffix.all { it.code < ASCII_LIMIT } || suffix.lowercase(Locale.ROOT) != SERVICE_SUFFIX) {
            return null
        }
        val prefix = name.substring(0, name.length - SERVICE_SUFFIX.length)
        return try {
            MessageRules.validateDeviceId(prefix)
        } catch (_: MessageError) {
            null
        }
    }

    fun parseTxt(txt: Map<String, ByteArray?>): TxtRecord {
        val deviceIdRaw = decodeAscii(txtValue(txt, "id"), "id")
        val rawName = txtValue(txt, "name")
        if (rawName.size > TXT_NAME_MAX_BYTES) {
            throw DiscoveryRecordError("TXT name dài quá $TXT_NAME_MAX_BYTES byte")
        }
        val nameRaw = decodeUtf8Strict(rawName, "name")
        val osRaw = decodeAscii(txtValue(txt, "os"), "os")
        val protoRaw = decodeAscii(txtValue(txt, "proto"), "proto")
        if (!PROTO_REGEX.matches(protoRaw)) {
            throw DiscoveryRecordError("TXT proto phải là số nguyên dương không có số 0 đầu")
        }
        val proto = protoRaw.toLongOrNull() ?: throw DiscoveryRecordError("TXT proto quá lớn")
        if (proto !in 1L..MessageRules.MAX_SAFE_INTEGER) {
            throw DiscoveryRecordError("TXT proto phải trong 1..${MessageRules.MAX_SAFE_INTEGER}")
        }
        return try {
            TxtRecord(
                deviceId = MessageRules.validateDeviceId(deviceIdRaw),
                name = MessageRules.validateDeviceName(nameRaw),
                os = MessageRules.validateOs(osRaw),
                proto = proto,
            )
        } catch (e: MessageError) {
            throw DiscoveryRecordError("TXT không hợp lệ: ${e.message}", e)
        }
    }

    /** Giữ địa chỉ IPv4 LAN/hợp lệ, loại trùng, sắp tăng dần, tối đa [MAX_ADDRESSES]. */
    fun filterAddresses(
        addresses: List<String>,
        lanOnly: Boolean = false,
    ): List<String> {
        val unique = HashMap<Long, String>()
        val limit = minOf(addresses.size, MAX_RAW_ADDRESSES)
        for (i in 0 until limit) {
            val raw = addresses[i]
            val parsed = parseUsableIpv4(raw, lanOnly) ?: continue
            unique[parsed.first] = parsed.second
        }
        return unique.entries
            .sortedBy { it.key }
            .take(MAX_ADDRESSES)
            .map { it.value }
    }

    /** Kiểm tra dữ liệu phân giải mDNS thô thành [DiscoveredDevice] hoặc ném [DiscoveryRecordError]. */
    fun parseService(resolved: ResolvedService): DiscoveredDevice {
        val deviceId =
            deviceIdFromServiceName(resolved.name)
                ?: throw DiscoveryRecordError("tên dịch vụ không hợp lệ: ${resolved.name}")
        val txt = parseTxt(resolved.txt)
        if (txt.deviceId != deviceId) {
            throw DiscoveryRecordError("id trong TXT khác nhãn của tên dịch vụ")
        }
        val port = resolved.port
        if (port == null || port !in 1..MAX_PORT) {
            throw DiscoveryRecordError("cổng phải là số nguyên 1..$MAX_PORT")
        }
        val addresses = filterAddresses(resolved.addresses, lanOnly = true)
        if (addresses.isEmpty()) {
            throw DiscoveryRecordError("không có địa chỉ IPv4 dùng được")
        }
        return DiscoveredDevice(
            deviceId = deviceId,
            name = txt.name,
            os = txt.os,
            proto = txt.proto,
            port = port,
            addresses = addresses,
        )
    }

    private fun txtValue(
        txt: Map<String, ByteArray?>,
        key: String,
    ): ByteArray {
        val value = txt[key] ?: throw DiscoveryRecordError("TXT thiếu hoặc rỗng khóa $key")
        return value
    }

    private fun decodeAscii(
        raw: ByteArray,
        field: String,
    ): String {
        for (b in raw) {
            if ((b.toInt() and BYTE_MASK) >= ASCII_LIMIT) {
                throw DiscoveryRecordError("TXT $field phải là ASCII")
            }
        }
        return String(raw, Charsets.US_ASCII)
    }

    private fun decodeUtf8Strict(
        raw: ByteArray,
        field: String,
    ): String {
        return try {
            Charsets.UTF_8
                .newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(raw))
                .toString()
        } catch (e: CharacterCodingException) {
            throw DiscoveryRecordError("TXT $field không phải UTF-8 hợp lệ", e)
        }
    }

    internal fun parseUsableIpv4(
        raw: String,
        lanOnly: Boolean,
    ): Pair<Long, String>? {
        val octets = parseIpv4Octets(raw) ?: return null
        if (!isUsableIpv4(octets[0], octets[1])) {
            return null
        }
        if (lanOnly && !isLanIpv4(octets[0], octets[1])) {
            return null
        }
        val numeric =
            (octets[0].toLong() shl SHIFT_24) or
                (octets[1].toLong() shl SHIFT_16) or
                (octets[2].toLong() shl SHIFT_8) or
                octets[OCTET_LAST].toLong()
        return numeric to "${octets[0]}.${octets[1]}.${octets[2]}.${octets[OCTET_LAST]}"
    }

    private fun parseIpv4Octets(raw: String): IntArray? {
        val parts = raw.split('.')
        if (parts.size != IPV4_OCTETS) {
            return null
        }
        val octets = IntArray(IPV4_OCTETS)
        for (i in 0 until IPV4_OCTETS) {
            val part = parts[i]
            val invalidSyntax =
                part.isEmpty() ||
                    (part.length > 1 && part[0] == '0') ||
                    !part.all { it in '0'..'9' }
            if (invalidSyntax) {
                return null
            }
            val value = part.toIntOrNull()
            if (value == null || value !in 0..OCTET_MAX) {
                return null
            }
            octets[i] = value
        }
        return octets
    }

    private fun isUsableIpv4(
        b0: Int,
        b1: Int,
    ): Boolean {
        return b0 != 0 &&
            b0 != LOOPBACK_127 &&
            !(b0 == LINK_LOCAL_169 && b1 == LINK_LOCAL_254) &&
            b0 < MULTICAST_MIN
    }

    private fun isLanIpv4(
        b0: Int,
        b1: Int,
    ): Boolean {
        return b0 == RFC1918_10 ||
            (b0 == RFC1918_172 && b1 in RFC1918_172_LO..RFC1918_172_HI) ||
            (b0 == RFC1918_192 && b1 == RFC1918_168) ||
            (b0 == CGNAT_100 && b1 in CGNAT_LO..CGNAT_HI)
    }
}
