package io.github.tungkernel.teleport.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** Kiểm tra kiểu và miền giá trị dùng chung cho message điều khiển và các tầng trên. */
object MessageRules {
    const val PROTOCOL_VERSION: Int = ProtocolConstants.PROTOCOL_VERSION
    const val CAP_SWARM_V1: String = "swarm-v1"
    const val CAP_PAUSE_V1: String = "pause-v1"
    const val CAP_STREAM_V1: String = "stream-v1"
    const val CAP_MULTI_STREAM_V1: String = "multi-stream-v1"
    const val CAP_SELECTIVE_V1: String = "selective-v1"
    const val MAX_DATA_STREAMS: Int = 4
    const val MAX_CAPABILITIES: Int = 16
    const val MAX_CAPABILITY_LEN: Int = 32
    const val MAX_SWARM_PEERS: Int = 32
    const val MAX_SWARM_HASH_BATCH: Int = 128
    const val MAX_SWARM_BLOCK_LIST: Int = 64
    const val MAX_SWARM_HASHES_BASE64_LEN: Int = ((MAX_SWARM_HASH_BATCH * Blocks.DIGEST_SIZE + 2) / 3) * 4
    const val MAX_NAME_LEN: Int = 64
    const val MAX_APP_VERSION_LEN: Int = 32
    const val MAX_CERT_PEM_LEN: Int = 8192
    const val MAX_SAFE_INTEGER: Long = (1L shl 53) - 1L
    const val MAX_OFFER_FILES: Int = 1_000_000
    const val OFFER_CHUNK_TARGET_BYTES: Int = 512 * 1024
    const val MAX_OFFER_CHUNKS: Int = 200_000
    const val MAX_PENDING_CHUNKED_OFFERS: Int = 8
    const val OFFER_ASSEMBLER_TTL_SECONDS: Double = 60.0
    const val MAX_FILE_NAME_BYTES: Int = 255
    const val MAX_REL_PATH_BYTES: Int = 4096
    const val MAX_DELTA_PROBE: Int = 256
    const val MAX_CLIP_KIND_LEN: Int = 64
    const val MAX_CHAT_TEXT_BYTES: Int = 16 * 1024
    const val CERT_PEM_HEADER: String = "-----BEGIN CERTIFICATE-----"
    const val SIGNATURE_HEX_LEN: Int = 2 * PairingCode.PROOF_SIGNATURE_SIZE

    internal val DEVICE_ID_REGEX = Regex("[0-9a-f]{32}")
    internal val HEX32_REGEX = Regex("[0-9a-f]{64}")
    internal val SIGNATURE_REGEX = Regex("[0-9a-f]{$SIGNATURE_HEX_LEN}")
    private val REASON_REGEX = Regex("[a-z_]{1,32}")
    private val OS_REGEX = Regex("[a-z0-9_]{1,16}")
    private val CAPABILITY_REGEX = Regex("[a-z0-9][a-z0-9._-]{0,31}")
    private val CLIP_KIND_REGEX = Regex("[a-z0-9][a-z0-9.+-]*(?:/[a-z0-9][a-z0-9.+-]*)?")
    private val DRIVE_PREFIX_REGEX = Regex("^[A-Za-z]:.*")
    private val INT_LITERAL_REGEX = Regex("-?(?:0|[1-9][0-9]*)")

    internal val FORBIDDEN_DISPLAY_CHARS: Set<Int> =
        setOf(
            0x2028,
            0x2029,
            0x200B,
            0xFEFF,
            0x2060,
            0x200E,
            0x200F,
            0x202A,
            0x202B,
            0x202C,
            0x202D,
            0x202E,
            0x2066,
            0x2067,
            0x2068,
            0x2069,
        )

    private const val C0_END = 0x1F
    private const val HEX_RADIX = 16
    private const val DEL = 0x7F
    private const val C1_END = 0x9F
    private const val NEXT_LINE_CP = 0x0085

    fun isControlCodePoint(cp: Int): Boolean = cp in 0..C0_END || cp in DEL..C1_END

    private fun isUnicodeWhitespace(cp: Int): Boolean =
        Character.isWhitespace(cp) || Character.isSpaceChar(cp) || cp == NEXT_LINE_CP

    fun hasForbiddenFileChar(text: String): Boolean {
        var i = 0
        while (i < text.length) {
            val ch = text[i]
            if (ch.isHighSurrogate()) {
                if (i + 1 >= text.length || !text[i + 1].isLowSurrogate()) {
                    return true
                }
                i += 2
                continue
            }
            if (ch.isLowSurrogate() || isControlCodePoint(ch.code)) {
                return true
            }
            i += 1
        }
        return false
    }

    fun hasLoneSurrogate(text: String): Boolean {
        var i = 0
        while (i < text.length) {
            val ch = text[i]
            if (ch.isHighSurrogate()) {
                if (i + 1 >= text.length || !text[i + 1].isLowSurrogate()) {
                    return true
                }
                i += 2
                continue
            }
            if (ch.isLowSurrogate()) {
                return true
            }
            i += 1
        }
        return false
    }

    fun validateText(
        value: String,
        field: String,
        maxLen: Int,
    ): String {
        val cpCount = value.codePointCount(0, value.length)
        if (cpCount !in 1..maxLen) {
            throw MessageError("$field phải dài 1..$maxLen ký tự")
        }
        if (value.isNotEmpty()) {
            val firstCp = value.codePointAt(0)
            val lastCp = value.codePointBefore(value.length)
            if (isUnicodeWhitespace(firstCp) || isUnicodeWhitespace(lastCp)) {
                throw MessageError("$field không được có khoảng trắng ở đầu hoặc cuối")
            }
        }
        if (hasLoneSurrogate(value)) {
            throw MessageError("$field chứa ký tự surrogate lẻ")
        }
        var i = 0
        while (i < value.length) {
            val cp = value.codePointAt(i)
            if (cp in FORBIDDEN_DISPLAY_CHARS || isControlCodePoint(cp)) {
                val hexCp = cp.toString(HEX_RADIX).uppercase()
                throw MessageError("$field chứa ký tự không được phép: U+$hexCp")
            }
            i += Character.charCount(cp)
        }
        return value
    }

    fun validateDeviceId(value: String): String {
        if (!DEVICE_ID_REGEX.matches(value)) {
            throw MessageError("device_id phải là đúng 32 ký tự hex thường")
        }
        return value
    }

    fun validateTransferId(value: String): String {
        if (!DEVICE_ID_REGEX.matches(value)) {
            throw MessageError("transfer_id phải là đúng 32 ký tự hex thường")
        }
        return value
    }

    fun validateDeviceName(value: String): String = validateText(value, "name", MAX_NAME_LEN)

    fun validateAppVersion(value: String): String = validateText(value, "app_version", MAX_APP_VERSION_LEN)

    fun validateOs(value: String): String {
        if (!OS_REGEX.matches(value)) {
            throw MessageError("os phải gồm 1..16 ký tự a-z, 0-9 hoặc _")
        }
        return value
    }

    fun validateReason(value: String): String {
        if (!REASON_REGEX.matches(value)) {
            throw MessageError("reason phải gồm 1..32 ký tự a-z hoặc _")
        }
        return value
    }

    fun validateHex32(
        value: String,
        field: String,
    ): String {
        if (!HEX32_REGEX.matches(value)) {
            throw MessageError("$field phải là đúng 64 ký tự hex thường")
        }
        return value
    }

    fun validateFileName(value: String): String {
        if (value.length > MAX_FILE_NAME_BYTES * 2 && value.toByteArray(Charsets.UTF_8).size > MAX_FILE_NAME_BYTES) {
            throw MessageError("name dài quá $MAX_FILE_NAME_BYTES byte UTF-8")
        }
        if (hasForbiddenFileChar(value)) {
            throw MessageError("name chứa ký tự điều khiển hoặc surrogate lẻ")
        }
        if (value.toByteArray(Charsets.UTF_8).size > MAX_FILE_NAME_BYTES) {
            throw MessageError("name dài quá $MAX_FILE_NAME_BYTES byte UTF-8")
        }
        return value
    }

    fun validateRelPath(value: String): String {
        if (value.isEmpty()) {
            return ""
        }
        if (hasForbiddenFileChar(value)) {
            throw MessageError("rel_path chứa ký tự điều khiển hoặc surrogate lẻ")
        }
        if (value.toByteArray(Charsets.UTF_8).size > MAX_REL_PATH_BYTES) {
            throw MessageError("rel_path dài quá $MAX_REL_PATH_BYTES byte UTF-8")
        }
        if (value.startsWith("/") || value.startsWith("\\")) {
            throw MessageError("rel_path không được là đường dẫn tuyệt đối")
        }
        if (DRIVE_PREFIX_REGEX.matches(value)) {
            throw MessageError("rel_path không được chứa ký tự ổ đĩa")
        }
        val segments = value.split('/', '\\')
        if (segments.any { it == ".." }) {
            throw MessageError("rel_path không được chứa đoạn '..'")
        }
        return value
    }

    fun validateCapabilities(values: List<String>): List<String> {
        if (values.size > MAX_CAPABILITIES) {
            throw MessageError("capabilities không quá $MAX_CAPABILITIES phần tử")
        }
        val seen = HashSet<String>()
        for (item in values) {
            if (!CAPABILITY_REGEX.matches(item)) {
                throw MessageError("mỗi capability phải gồm 1..32 ký tự ASCII a-z, 0-9, ., _, -")
            }
            if (!seen.add(item)) {
                throw MessageError("trùng capability '$item'")
            }
        }
        return values.toList()
    }

    fun validateClipKind(value: String): String {
        if (value.length !in 1..MAX_CLIP_KIND_LEN || !CLIP_KIND_REGEX.matches(value)) {
            throw MessageError("kind phải dài 1..$MAX_CLIP_KIND_LEN ký tự MIME viết thường")
        }
        return value
    }

    fun validateBlockIndices(
        values: List<Int>,
        field: String,
        minLen: Int,
        maxLen: Int,
        minVal: Int = 0,
    ): List<Int> {
        if (values.size !in minLen..maxLen) {
            throw MessageError("$field phải có $minLen..$maxLen phần tử")
        }
        var previous = minVal - 1
        for (idx in values) {
            if (idx !in minVal until Blocks.MAX_BLOCKS) {
                throw MessageError("$field chứa chỉ số ngoài phạm vi $minVal..${Blocks.MAX_BLOCKS - 1}")
            }
            if (idx <= previous) {
                throw MessageError("chỉ số khối trong $field phải tăng ngặt và >= $minVal")
            }
            previous = idx
        }
        return values.toList()
    }

    fun requireIntInRange(
        el: JsonElement,
        field: String,
        lo: Long,
        hi: Long,
    ): Long {
        val prim = el as? JsonPrimitive ?: throw MessageError("$field phải là số nguyên")
        if (prim.isString) {
            throw MessageError("$field phải là số nguyên")
        }
        val raw = prim.content
        if (!INT_LITERAL_REGEX.matches(raw)) {
            throw MessageError("$field phải là số nguyên (không nhận boolean hay số thực)")
        }
        val value = raw.toLongOrNull() ?: throw MessageError("$field phải là số nguyên $lo..$hi")
        if (value !in lo..hi) {
            throw MessageError("$field phải là số nguyên $lo..$hi")
        }
        return value
    }

    fun requireBoolean(
        el: JsonElement,
        field: String,
    ): Boolean {
        val prim = el as? JsonPrimitive ?: throw MessageError("$field phải là bool")
        if (prim.isString) {
            throw MessageError("$field phải là bool")
        }
        return when (prim.content) {
            "true" -> true
            "false" -> false
            else -> throw MessageError("$field phải là bool")
        }
    }

    fun requireString(
        el: JsonElement,
        field: String,
    ): String {
        val prim = el as? JsonPrimitive ?: throw MessageError("$field phải là chuỗi")
        if (!prim.isString) {
            throw MessageError("$field phải là chuỗi")
        }
        return prim.content
    }

    fun requireObject(
        el: JsonElement,
        field: String,
    ): JsonObject {
        return el as? JsonObject ?: throw MessageError("$field phải là một JSON object")
    }

    fun requireArray(
        el: JsonElement,
        field: String,
    ): JsonArray {
        return el as? JsonArray ?: throw MessageError("$field phải là một mảng JSON")
    }

    fun requireNonNullField(
        obj: JsonObject,
        key: String,
        msgType: String,
    ): JsonElement {
        val el = obj[key] ?: throw MessageError("message $msgType thiếu trường $key")
        if (el is JsonNull) {
            throw MessageError("message $msgType thiếu trường $key")
        }
        return el
    }

    fun optionalField(
        obj: JsonObject,
        key: String,
        msgType: String,
    ): JsonElement? {
        if (!obj.containsKey(key)) {
            return null
        }
        val el = obj[key]
        if (el == null || el is JsonNull) {
            throw MessageError("trường $key của message $msgType không được là null")
        }
        return el
    }
}

open class MessageError(message: String, cause: Throwable? = null) : IllegalArgumentException(message, cause)

class UnknownMessageType(message: String) : MessageError(message)

class WrongConnectionKind(message: String) : MessageError(message)

enum class ConnectionKind(val wire: String) {
    PAIRING("pairing"),
    CONTROL("control"),
    DATA("data"),
}

enum class OsName(val wire: String) {
    WINDOWS("windows"),
    MACOS("macos"),
    LINUX("linux"),
    ANDROID("android"),
}

enum class AbortReason(val wire: String) {
    USER("user"),
    BUSY("busy"),
    TIMEOUT("timeout"),
    INVALID("invalid"),
}

enum class RejectReason(val wire: String) {
    USER("user"),
    NO_SPACE("no_space"),
    BUSY("busy"),
    FILE_TOO_LARGE("file_too_large"),
    NOT_RECEIVING("not_receiving"),
}

enum class CancelReason(val wire: String) {
    USER("user"),
    SOURCE_CHANGED("source_changed"),
    UNKNOWN_TRANSFER("unknown_transfer"),
    ERROR("error"),
    EXPIRED("expired"),
}

enum class ClipKind(val wire: String) {
    TEXT("text"),
    PNG("image/png"),
}
