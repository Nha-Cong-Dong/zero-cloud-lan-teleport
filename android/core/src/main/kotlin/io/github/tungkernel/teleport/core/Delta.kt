package io.github.tungkernel.teleport.core

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction

/** Một mục trong chỉ mục tệp đã nhận để dùng lại làm bản nền Smart Delta. */
data class DeltaIndexEntry(
    val key: String,
    val path: String,
    val size: Long,
    val mtimeNs: Long,
    val merkleRoot: String = "",
) {
    init {
        require(key.isNotEmpty() && '\u0000' !in key) { "key phải khác rỗng và không chứa NUL" }
        require(path.isNotEmpty() && '\u0000' !in path) { "path phải khác rỗng và không chứa NUL" }
        require(size in 0L..Blocks.MAX_FILE_SIZE) { "size không hợp lệ" }
        require(mtimeNs >= 0L) { "mtimeNs phải >= 0" }
        require(merkleRoot.isEmpty() || MessageRules.HEX32_REGEX.matches(merkleRoot)) {
            "merkleRoot phải rỗng hoặc đúng 64 hex thường"
        }
    }
}

/** Tiện ích thuần sans-IO cho Smart Delta Teleport. */
object Delta {
    const val DELTA_SAMPLE_THRESHOLD: Int = 4
    const val DELTA_BATCH_SIZE: Int = 128
    const val MAX_DELTA_INDEX_ENTRIES: Int = 2048
    const val DELTA_INDEX_VERSION: Int = 1
    const val MAX_DELTA_INDEX_BYTES: Int = 4 * 1024 * 1024

    private const val SAMPLE_DIVISOR = 3
    private const val SAMPLE_TWO = 2
    private const val NS_PER_SEC = 1_000_000_000L
    private const val BOM_LEN = 3
    private const val BOM_0 = 0xEF.toByte()
    private const val BOM_1 = 0xBB.toByte()
    private const val BOM_2 = 0xBF.toByte()

    @OptIn(ExperimentalSerializationApi::class)
    private val prettyJson: Json =
        Json {
            prettyPrint = true
            prettyPrintIndent = "  "
        }

    fun sampleBlockIndices(totalBlocks: Int): List<Int> {
        if (totalBlocks <= 0) {
            return emptyList()
        }
        if (totalBlocks <= DELTA_SAMPLE_THRESHOLD) {
            return (0 until totalBlocks).toList()
        }
        return sortedSetOf(
            0,
            totalBlocks / SAMPLE_DIVISOR,
            (SAMPLE_TWO * totalBlocks) / SAMPLE_DIVISOR,
            totalBlocks - 1,
        ).toList()
    }

    fun remainingBatches(
        totalBlocks: Int,
        probed: Collection<Int>,
        batchSize: Int = DELTA_BATCH_SIZE,
    ): List<List<Int>> {
        require(batchSize >= 1) { "batchSize phải >= 1" }
        if (totalBlocks <= 0) {
            return emptyList()
        }
        val seen = probed.toHashSet()
        val pending = (0 until totalBlocks).filter { it !in seen }
        return pending.chunked(batchSize)
    }

    fun deltaLookupKey(
        name: String,
        relPath: String = "",
    ): String {
        val raw = relPath.ifEmpty { name }
        return raw.replace('\\', '/')
            .trim()
            .split('/')
            .filter { it.isNotEmpty() && it != "." }
            .joinToString("/")
    }

    fun encodeDeltaIndex(entries: List<DeltaIndexEntry>): ByteArray {
        val bounded = entries.takeLast(MAX_DELTA_INDEX_ENTRIES)
        val payload =
            buildJsonObject {
                put("version", DELTA_INDEX_VERSION)
                put(
                    "entries",
                    buildJsonArray {
                        bounded.forEach { entry ->
                            add(
                                buildJsonObject {
                                    put("key", entry.key)
                                    put("path", entry.path)
                                    put("size", entry.size)
                                    put("mtime_ns", entry.mtimeNs)
                                    if (entry.merkleRoot.isNotEmpty()) {
                                        put("merkle_root", entry.merkleRoot)
                                    }
                                },
                            )
                        }
                    },
                )
            }
        val text = prettyJson.encodeToString(JsonObject.serializer(), payload) + "\n"
        return text.toByteArray(Charsets.UTF_8)
    }

    fun decodeDeltaIndex(raw: ByteArray): List<DeltaIndexEntry> {
        if (raw.isEmpty() || raw.size > MAX_DELTA_INDEX_BYTES) {
            return emptyList()
        }
        val text = decodeUtf8AllowBom(raw) ?: return emptyList()
        val obj =
            try {
                prettyJson.parseToJsonElement(text) as? JsonObject ?: return emptyList()
            } catch (_: SerializationException) {
                return emptyList()
            } catch (_: IllegalArgumentException) {
                return emptyList()
            }
        val version = obj["version"] ?: return emptyList()
        val parsedVer =
            try {
                MessageRules.requireIntInRange(version, "version", 1L, Int.MAX_VALUE.toLong())
            } catch (_: MessageError) {
                return emptyList()
            }
        if (parsedVer < 1L) return emptyList()
        val rawEntries = obj["entries"] as? JsonArray ?: return emptyList()
        return rawEntries.mapNotNull(::parseEntryOrNull).takeLast(MAX_DELTA_INDEX_ENTRIES)
    }

    private fun parseEntryOrNull(el: kotlinx.serialization.json.JsonElement): DeltaIndexEntry? {
        val obj = el as? JsonObject ?: return null
        val key = (obj["key"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return null
        val path = (obj["path"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return null
        val size =
            try {
                MessageRules.requireIntInRange(obj["size"] ?: return null, "size", 0L, Blocks.MAX_FILE_SIZE)
            } catch (_: MessageError) {
                return null
            }
        val mtimeNs =
            try {
                MessageRules.requireIntInRange(
                    obj["mtime_ns"] ?: return null,
                    "mtime_ns",
                    0L,
                    MessageRules.MAX_SAFE_INTEGER * NS_PER_SEC,
                )
            } catch (_: MessageError) {
                return null
            }
        val merkle = (obj["merkle_root"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: ""
        return try {
            DeltaIndexEntry(key, path, size, mtimeNs, merkle)
        } catch (_: IllegalArgumentException) {
            null
        }
    }

    private fun decodeUtf8AllowBom(raw: ByteArray): String? {
        val hasBom = raw.size >= BOM_LEN && raw[0] == BOM_0 && raw[1] == BOM_1 && raw[2] == BOM_2
        val offset = if (hasBom) BOM_LEN else 0
        return try {
            Charsets.UTF_8
                .newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(raw, offset, raw.size - offset))
                .toString()
        } catch (_: CharacterCodingException) {
            null
        }
    }
}
