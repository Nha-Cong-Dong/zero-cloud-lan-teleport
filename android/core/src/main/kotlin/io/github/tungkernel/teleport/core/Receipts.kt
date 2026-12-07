package io.github.tungkernel.teleport.core

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException

enum class Direction(val wire: String) {
    SEND("send"),
    RECEIVE("receive"),
    ;

    companion object {
        fun fromWire(value: String): Direction =
            entries.firstOrNull { it.wire == value }
                ?: throw ReceiptError("direction phải là 'send' hoặc 'receive'")
    }
}

class ReceiptError(message: String, cause: Throwable? = null) : IllegalArgumentException(message, cause)

data class ReceiptFile(
    val name: String,
    val size: Long,
    val merkleRoot: String,
)

data class ReceiptPayload(
    val schema: String,
    val transferId: String,
    val direction: Direction,
    val completedAt: Instant,
    val signerDeviceId: String,
    val signerFingerprint: String,
    val peerDeviceId: String,
    val peerName: String,
    val totalBytes: Long,
    val files: List<ReceiptFile>,
)

data class TransferReceipt(
    val payload: ReceiptPayload,
    val signerCertPem: String,
    val signatureHex: String,
)

/** Biên lai truyền tệp có chữ ký số (`teleport-receipt-v1`, sans-IO). */
object Receipts {
    const val RECEIPT_SCHEMA: String = "teleport-receipt-v1"
    const val MAX_RECEIPT_FILE: Int = 4 * 1024 * 1024
    const val MAX_RECEIPT_FILES: Int = MessageRules.MAX_OFFER_FILES
    const val DIGEST_HEX_LEN: Int = 64
    const val SIGNATURE_HEX_LEN: Int = 128

    private const val ASCII_LIMIT = 128
    private const val BOM_LEN = 3
    private const val BOM_0 = 0xEF.toByte()
    private const val BOM_1 = 0xBB.toByte()
    private const val BOM_2 = 0xBF.toByte()
    private val HEX_64_REGEX = Regex("[0-9a-f]{64}")
    private val HEX_128_REGEX = Regex("[0-9a-f]{128}")
    private val UTC_FORMAT_REGEX = Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
    private val UTC_FORMATTER: DateTimeFormatter = DateTimeFormatter.ISO_INSTANT.withZone(ZoneOffset.UTC)

    @OptIn(ExperimentalSerializationApi::class)
    private val prettyJson: Json =
        Json {
            prettyPrint = true
            prettyPrintIndent = "  "
        }

    fun formatUtcSeconds(instant: Instant): String = UTC_FORMATTER.format(Instant.ofEpochSecond(instant.epochSecond))

    fun parseUtcSeconds(raw: String): Instant {
        if (!UTC_FORMAT_REGEX.matches(raw)) {
            throw ReceiptError("thời gian phải đúng dạng YYYY-MM-DDTHH:MM:SSZ")
        }
        return try {
            Instant.parse(raw)
        } catch (e: DateTimeParseException) {
            throw ReceiptError("thời gian UTC không hợp lệ", e)
        }
    }

    /** Chuỗi byte JSON chuẩn hóa (khóa xếp theo thứ tự alphabet) dùng làm đầu vào chữ ký. */
    fun canonicalPayloadBytes(payload: ReceiptPayload): ByteArray {
        val checked = validatePayload(payload)
        val sortedFiles =
            buildJsonArray {
                checked.files.forEach { file ->
                    add(
                        buildJsonObject {
                            put("merkle_root", file.merkleRoot)
                            put("name", file.name)
                            put("size", file.size)
                        },
                    )
                }
            }
        val sortedBody =
            buildJsonObject {
                put("completed_at", formatUtcSeconds(checked.completedAt))
                put("direction", checked.direction.wire)
                put("files", sortedFiles)
                put("peer_device_id", checked.peerDeviceId)
                put("peer_name", checked.peerName)
                put("schema", checked.schema)
                put("signer_device_id", checked.signerDeviceId)
                put("signer_fingerprint", checked.signerFingerprint)
                put("total_bytes", checked.totalBytes)
                put("transfer_id", checked.transferId)
            }
        val serialized = Framing.compactJson.encodeToString(JsonObject.serializer(), sortedBody)
        return "$RECEIPT_SCHEMA\n$serialized".toByteArray(Charsets.UTF_8)
    }

    fun encodeReceipt(receipt: TransferReceipt): ByteArray {
        val checked = validatePayload(receipt.payload)
        checkCertPem(receipt.signerCertPem)
        checkHex(receipt.signatureHex, "signature_hex", SIGNATURE_HEX_LEN)
        val doc =
            buildJsonObject {
                put("schema", checked.schema)
                put("transfer_id", checked.transferId)
                put("direction", checked.direction.wire)
                put("completed_at", formatUtcSeconds(checked.completedAt))
                put("signer_device_id", checked.signerDeviceId)
                put("signer_fingerprint", checked.signerFingerprint)
                put("peer_device_id", checked.peerDeviceId)
                put("peer_name", checked.peerName)
                put("total_bytes", checked.totalBytes)
                put(
                    "files",
                    buildJsonArray {
                        checked.files.forEach { f ->
                            add(
                                buildJsonObject {
                                    put("name", f.name)
                                    put("size", f.size)
                                    put("merkle_root", f.merkleRoot)
                                },
                            )
                        }
                    },
                )
                put("signer_cert_pem", receipt.signerCertPem)
                put("signature_hex", receipt.signatureHex)
            }
        val encoded = (prettyJson.encodeToString(JsonObject.serializer(), doc) + "\n").toByteArray(Charsets.UTF_8)
        if (encoded.size > MAX_RECEIPT_FILE) {
            throw ReceiptError("biên lai vượt quá giới hạn $MAX_RECEIPT_FILE byte")
        }
        return encoded
    }

    fun decodeReceipt(data: ByteArray): TransferReceipt {
        if (data.size > MAX_RECEIPT_FILE) {
            throw ReceiptError("biên lai dài quá $MAX_RECEIPT_FILE byte")
        }
        val text = decodeUtf8AllowBom(data)
        val doc =
            try {
                prettyJson.parseToJsonElement(text) as? JsonObject
                    ?: throw ReceiptError("biên lai JSON phải là object")
            } catch (e: SerializationException) {
                throw ReceiptError("không phân tích được JSON biên lai", e)
            } catch (e: IllegalArgumentException) {
                throw ReceiptError("không phân tích được JSON biên lai", e)
            }
        val schema = strField(doc, "schema")
        if (schema != RECEIPT_SCHEMA) {
            throw ReceiptError("schema biên lai không được hỗ trợ: '$schema'")
        }
        val filesArr = doc["files"] as? JsonArray ?: throw ReceiptError("files phải là mảng JSON")
        if (filesArr.size > MAX_RECEIPT_FILES) {
            throw ReceiptError("files vượt quá $MAX_RECEIPT_FILES mục")
        }
        val payload =
            validatePayload(
                ReceiptPayload(
                    schema = schema,
                    transferId = strField(doc, "transfer_id"),
                    direction = Direction.fromWire(strField(doc, "direction")),
                    completedAt = parseUtcSeconds(strField(doc, "completed_at")),
                    signerDeviceId = strField(doc, "signer_device_id"),
                    signerFingerprint = strField(doc, "signer_fingerprint"),
                    peerDeviceId = strField(doc, "peer_device_id"),
                    peerName = strField(doc, "peer_name"),
                    totalBytes = intField(doc, "total_bytes"),
                    files = filesArr.map(::parseFile),
                ),
            )
        val certPem = checkCertPem(strField(doc, "signer_cert_pem"))
        val signatureHex = checkHex(strField(doc, "signature_hex"), "signature_hex", SIGNATURE_HEX_LEN)
        return TransferReceipt(payload = payload, signerCertPem = certPem, signatureHex = signatureHex)
    }

    private fun validatePayload(payload: ReceiptPayload): ReceiptPayload {
        if (payload.schema != RECEIPT_SCHEMA) {
            throw ReceiptError("schema phải là '$RECEIPT_SCHEMA'")
        }
        try {
            MessageRules.validateTransferId(payload.transferId)
            MessageRules.validateDeviceId(payload.signerDeviceId)
            MessageRules.validateDeviceId(payload.peerDeviceId)
            MessageRules.validateDeviceName(payload.peerName)
        } catch (e: MessageError) {
            throw ReceiptError(e.message ?: "trường không hợp lệ", e)
        }
        checkHex(payload.signerFingerprint, "signer_fingerprint", DIGEST_HEX_LEN)
        if (payload.files.size > MAX_RECEIPT_FILES) {
            throw ReceiptError("files vượt quá $MAX_RECEIPT_FILES mục")
        }
        val checkedFiles = payload.files.map(::validateFile)
        val sum = checkedFiles.sumOf { it.size }
        if (payload.totalBytes !in 0L..MessageRules.MAX_SAFE_INTEGER || payload.totalBytes != sum) {
            throw ReceiptError("total_bytes không khớp tổng kích thước các tệp")
        }
        return payload.copy(
            completedAt = Instant.ofEpochSecond(payload.completedAt.epochSecond),
            files = checkedFiles,
        )
    }

    private fun validateFile(file: ReceiptFile): ReceiptFile {
        val validName =
            try {
                MessageRules.validateRelPath(file.name)
            } catch (e: MessageError) {
                throw ReceiptError("files[].name không hợp lệ: ${e.message}", e)
            }
        if (validName.isEmpty() || '\\' in validName) {
            throw ReceiptError("files[].name phải là đường dẫn tương đối khác rỗng dùng '/'")
        }
        if (file.size !in 0L..MessageRules.MAX_SAFE_INTEGER) {
            throw ReceiptError("files[].size ngoài phạm vi")
        }
        checkHex(file.merkleRoot, "files[].merkle_root", DIGEST_HEX_LEN)
        return ReceiptFile(name = validName, size = file.size, merkleRoot = file.merkleRoot)
    }

    private fun parseFile(el: JsonElement): ReceiptFile {
        val obj = el as? JsonObject ?: throw ReceiptError("mục trong files phải là object JSON")
        return validateFile(
            ReceiptFile(
                name = strField(obj, "name"),
                size = intField(obj, "size"),
                merkleRoot = strField(obj, "merkle_root"),
            ),
        )
    }

    private fun strField(
        obj: JsonObject,
        key: String,
    ): String {
        return try {
            MessageRules.requireString(obj[key] ?: throw ReceiptError("thiếu trường $key"), key)
        } catch (e: MessageError) {
            throw ReceiptError(e.message ?: "sai trường $key", e)
        }
    }

    private fun intField(
        obj: JsonObject,
        key: String,
    ): Long {
        return try {
            MessageRules.requireIntInRange(
                obj[key] ?: throw ReceiptError("thiếu trường $key"),
                key,
                0L,
                MessageRules.MAX_SAFE_INTEGER,
            )
        } catch (e: MessageError) {
            throw ReceiptError(e.message ?: "sai trường $key", e)
        }
    }

    private fun checkHex(
        value: String,
        field: String,
        len: Int,
    ): String {
        val regex = if (len == DIGEST_HEX_LEN) HEX_64_REGEX else HEX_128_REGEX
        if (!regex.matches(value)) {
            throw ReceiptError("$field phải là đúng $len ký tự hex thường")
        }
        return value
    }

    private fun checkCertPem(value: String): String {
        if (value.length !in 1..MessageRules.MAX_CERT_PEM_LEN || !value.all { it.code < ASCII_LIMIT }) {
            throw ReceiptError("signer_cert_pem phải là chuỗi ASCII 1..${MessageRules.MAX_CERT_PEM_LEN} ký tự")
        }
        return value
    }

    private fun decodeUtf8AllowBom(raw: ByteArray): String {
        val hasBom = raw.size >= BOM_LEN && raw[0] == BOM_0 && raw[1] == BOM_1 && raw[2] == BOM_2
        val offset = if (hasBom) BOM_LEN else 0
        return try {
            Charsets.UTF_8
                .newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(raw, offset, raw.size - offset))
                .toString()
        } catch (e: CharacterCodingException) {
            throw ReceiptError("biên lai không phải UTF-8 hợp lệ", e)
        }
    }
}
