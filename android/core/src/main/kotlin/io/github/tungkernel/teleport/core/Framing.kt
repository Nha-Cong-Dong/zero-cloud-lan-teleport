package io.github.tungkernel.teleport.core

import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction

/**
 * Khung message điều khiển: `[4 byte độ dài, big-endian][JSON UTF-8]`.
 *
 * Đặc tả ở `docs/technical/protocol.md` mục 3.
 */
object Framing {
    const val HEADER_SIZE: Int = 4
    const val MAX_MESSAGE_SIZE: Int = 1024 * 1024
    const val MAX_PAIRING_MESSAGE_SIZE: Int = 16 * 1024
    const val MAX_JSON_DEPTH: Int = 64
    const val MAX_INT_DIGITS: Int = 4300

    private const val BYTE_MASK = 0xFFL
    private const val SHIFT_24 = 24
    private const val SHIFT_16 = 16
    private const val SHIFT_8 = 8
    private const val LAST_LEN_BYTE = 3
    private const val BOM_LEN = 3
    private const val BOM_0 = 0xEF.toByte()
    private const val BOM_1 = 0xBB.toByte()
    private const val BOM_2 = 0xBF.toByte()

    internal val compactJson: Json =
        Json {
            encodeDefaults = false
            explicitNulls = false
        }

    /** Mã hóa [JsonObject] thành khung `[4B big-endian length][UTF-8 JSON]`. */
    fun encodeMessage(obj: JsonObject): ByteArray {
        val jsonText = compactJson.encodeToString(JsonObject.serializer(), obj)
        val body = jsonText.toByteArray(Charsets.UTF_8)
        if (body.size > MAX_MESSAGE_SIZE) {
            throw FramingError("message quá lớn: ${body.size} byte")
        }
        val out = ByteArray(HEADER_SIZE + body.size)
        val len = body.size
        out[0] = ((len ushr SHIFT_24) and BYTE_MASK.toInt()).toByte()
        out[1] = ((len ushr SHIFT_16) and BYTE_MASK.toInt()).toByte()
        out[2] = ((len ushr SHIFT_8) and BYTE_MASK.toInt()).toByte()
        out[LAST_LEN_BYTE] = (len and BYTE_MASK.toInt()).toByte()
        body.copyInto(out, destinationOffset = HEADER_SIZE)
        return out
    }

    /** Giải mã 4 byte tiêu đề độ dài và kiểm tra không vượt quá [maxSize]. */
    fun decodeHeader(
        header: ByteArray,
        maxSize: Int = MAX_MESSAGE_SIZE,
    ): Int {
        if (header.size != HEADER_SIZE) {
            throw FramingError("header khung phải đúng $HEADER_SIZE byte")
        }
        val length =
            ((header[0].toLong() and BYTE_MASK) shl SHIFT_24) or
                ((header[1].toLong() and BYTE_MASK) shl SHIFT_16) or
                ((header[2].toLong() and BYTE_MASK) shl SHIFT_8) or
                (header[LAST_LEN_BYTE].toLong() and BYTE_MASK)
        if (length > maxSize.toLong()) {
            throw FramingError("message quá lớn: $length byte")
        }
        return length.toInt()
    }

    /** Giải mã thân khung UTF-8 (không BOM), kiểm tra độ sâu lồng và ép là [JsonObject]. */
    fun decodeBody(body: ByteArray): JsonObject {
        if (hasUtf8Bom(body)) {
            throw FramingError("khung không được có UTF-8 BOM")
        }
        val text = decodeUtf8Strict(body)
        if (exceedsMaxJsonDepth(body, MAX_JSON_DEPTH)) {
            throw FramingError("JSON lồng quá $MAX_JSON_DEPTH cấp")
        }
        if (exceedsMaxIntDigits(body, MAX_INT_DIGITS)) {
            throw FramingError("JSON chứa số nguyên quá dài")
        }
        val element =
            try {
                compactJson.parseToJsonElement(text)
            } catch (e: SerializationException) {
                throw FramingError("nội dung không phải JSON hợp lệ", e)
            } catch (e: IllegalArgumentException) {
                throw FramingError("JSON chứa giá trị không hợp lệ", e)
            }
        return element as? JsonObject
            ?: throw FramingError("message phải là một JSON object")
    }

    private fun hasUtf8Bom(body: ByteArray): Boolean =
        body.size >= BOM_LEN && body[0] == BOM_0 && body[1] == BOM_1 && body[2] == BOM_2

    private fun decodeUtf8Strict(body: ByteArray): String =
        try {
            Charsets.UTF_8
                .newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(body))
                .toString()
        } catch (e: CharacterCodingException) {
            throw FramingError("nội dung không phải UTF-8 hợp lệ", e)
        }

    private fun exceedsMaxJsonDepth(
        body: ByteArray,
        limit: Int,
    ): Boolean {
        var depth = 0
        var inString = false
        var escaped = false
        for (b in body) {
            if (inString) {
                if (escaped) {
                    escaped = false
                } else if (b == '\\'.code.toByte()) {
                    escaped = true
                } else if (b == '"'.code.toByte()) {
                    inString = false
                }
                continue
            }
            when (b) {
                '"'.code.toByte() -> inString = true
                '{'.code.toByte(), '['.code.toByte() -> {
                    depth += 1
                    if (depth > limit) {
                        return true
                    }
                }
                '}'.code.toByte(), ']'.code.toByte() -> {
                    if (depth > 0) {
                        depth -= 1
                    }
                }
            }
        }
        return false
    }

    private fun exceedsMaxIntDigits(
        body: ByteArray,
        limit: Int,
    ): Boolean {
        var inString = false
        var escaped = false
        var digitRun = 0
        for (b in body) {
            if (inString) {
                if (escaped) {
                    escaped = false
                } else if (b == '\\'.code.toByte()) {
                    escaped = true
                } else if (b == '"'.code.toByte()) {
                    inString = false
                }
                continue
            }
            if (b == '"'.code.toByte()) {
                inString = true
                digitRun = 0
            } else if (b in '0'.code.toByte()..'9'.code.toByte()) {
                digitRun += 1
                if (digitRun > limit) {
                    return true
                }
            } else {
                digitRun = 0
            }
        }
        return false
    }
}

/** Khung nhận được không hợp lệ: quá lớn, sai UTF-8, quá sâu hoặc không phải JSON object. */
class FramingError(message: String, cause: Throwable? = null) : Exception(message, cause)
