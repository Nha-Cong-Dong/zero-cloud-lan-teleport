package io.github.tungkernel.teleport.core

import java.security.MessageDigest
import java.util.Locale

class ClipTooLarge(
    val kind: String,
    val size: Long,
    val limit: Long,
) : IllegalArgumentException("clip $kind quá lớn: $size > $limit")

enum class DropReason(val wire: String) {
    DUPLICATE("duplicate"),
    RATE_LIMITED("rate_limited"),
    REPLACED("replaced"),
    UNSUPPORTED_KIND("unsupported_kind"),
    TOO_LARGE("too_large"),
    INCONSISTENT("inconsistent"),
    ORPHAN("orphan"),
    OUT_OF_ORDER("out_of_order"),
    SIZE_MISMATCH("size_mismatch"),
    HASH_MISMATCH("hash_mismatch"),
    INVALID_CONTENT("invalid_content"),
    EXPIRED("expired"),
    LINK_LOST("link_lost"),
}

sealed interface ClipEvent

data class ClipReady(
    val deviceId: String,
    val clipId: String,
    val kind: ClipKind,
    val textContent: String?,
    val binaryContent: ByteArray?,
    val sha256: String,
) : ClipEvent {
    override fun toString(): String = "ClipReady(deviceId=$deviceId, clipId=$clipId, kind=$kind, sha256=$sha256)"

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is ClipReady) return false
        return deviceId == other.deviceId &&
            clipId == other.clipId &&
            kind == other.kind &&
            textContent == other.textContent &&
            sha256 == other.sha256 &&
            binaryContent.contentEqualsOrNull(other.binaryContent)
    }

    override fun hashCode(): Int {
        var result = deviceId.hashCode()
        result = 31 * result + clipId.hashCode()
        result = 31 * result + kind.hashCode()
        result = 31 * result + (textContent?.hashCode() ?: 0)
        result = 31 * result + (binaryContent?.contentHashCode() ?: 0)
        result = 31 * result + sha256.hashCode()
        return result
    }
}

private fun ByteArray?.contentEqualsOrNull(other: ByteArray?): Boolean =
    when {
        this === other -> true
        this == null || other == null -> false
        else -> this.contentEquals(other)
    }

data class ClipDropped(
    val deviceId: String,
    val clipId: String,
    val kind: String,
    val reason: DropReason,
) : ClipEvent

data class PartialClipInfo(
    val deviceId: String,
    val clipId: String,
    val total: Long,
    val received: Long,
    val startedAt: Double,
    val progressAt: Double,
)

/** Tiện ích thuần sans-IO cho đồng bộ clipboard: chuẩn hóa, fingerprint, lọc nhạy cảm, chia/ráp. */
object ClipboardCodec {
    const val MAX_TEXT_BYTES: Int = 1024 * 1024
    const val MAX_PNG_BYTES: Int = 10 * 1024 * 1024
    const val MAX_IMAGE_SIDE: Int = 8192
    const val MAX_CLIP_MESSAGE_SIZE: Int = 768 * 1024
    const val PNG_FRAGMENT_BYTES: Int = 512 * 1024
    const val CLIP_ASSEMBLY_TIMEOUT: Double = 15.0
    const val CLIP_RATE: Double = 5.0
    const val CLIP_BURST: Int = 5

    val PNG_SIGNATURE: ByteArray = byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A)
    val MAX_CLIP_BYTES: Map<String, Long> =
        mapOf(
            ClipKind.TEXT.wire to MAX_TEXT_BYTES.toLong(),
            ClipKind.PNG.wire to MAX_PNG_BYTES.toLong(),
        )

    private const val ENVELOPE_RESERVE = 1024
    private const val TEXT_BUDGET = MAX_CLIP_MESSAGE_SIZE - ENVELOPE_RESERVE
    private const val CONTINUATION_LO = 0x80
    private const val CONTINUATION_HI = 0xBF
    private const val REPLACEMENT_CHAR = '\uFFFD'
    private const val ASCII_LIMIT = 128
    private const val BYTE_MASK_INT = 0xFF
    private const val BYTE_MASK = 0xFFL
    private const val DWORD_BYTES = 4
    private const val LAST_DWORD_BYTE = 3
    private const val SHIFT_8 = 8
    private const val SHIFT_16 = 16
    private const val SHIFT_24 = 24
    private const val JSON_ESCAPE_SHORT_LEN = 2
    private const val JSON_ESCAPE_UNICODE_LEN = 6
    private const val C0_LIMIT = 0x20

    private val IMAGE_FP_PREFIX = "teleport-image-v1\u0000".toByteArray(Charsets.US_ASCII)
    private val SENSITIVE_PRESENCE_CF: Set<String> =
        setOf(
            "excludeclipboardcontentfrommonitorprocessing",
            "org.nspasteboard.concealedtype",
            "x-kde-passwordmanagerhint",
        )
    private val SENSITIVE_DWORD_ZERO_CF: Set<String> =
        setOf(
            "canincludeinclipboardhistory",
            "canuploadtocloudclipboard",
        )
    private val QT_NATIVE_MIME_REGEX = Regex("""application/x-qt-[a-z]+-mime;value="([^"]*)"""")

    /** Thay thế surrogate lẻ bằng U+FFFD và đổi CRLF (`\r\n`) thành LF (`\n`). */
    fun normalizeText(text: String): String {
        val fixed = StringBuilder(text.length)
        var i = 0
        while (i < text.length) {
            val ch = text[i]
            if (ch.isHighSurrogate()) {
                if (i + 1 < text.length && text[i + 1].isLowSurrogate()) {
                    fixed.append(ch).append(text[i + 1])
                    i += 2
                } else {
                    fixed.append(REPLACEMENT_CHAR)
                    i += 1
                }
            } else if (ch.isLowSurrogate()) {
                fixed.append(REPLACEMENT_CHAR)
                i += 1
            } else {
                fixed.append(ch)
                i += 1
            }
        }
        return fixed.toString().replace("\r\n", "\n")
    }

    /** Chuyển danh sách code point (kể cả surrogate UTF-16) sang văn bản đã chuẩn hóa. */
    fun normalizeCodepoints(codepoints: IntArray): String {
        val sb = StringBuilder(codepoints.size)
        for (cp in codepoints) {
            if (cp in Character.MIN_VALUE.code..Character.MAX_VALUE.code) {
                sb.append(cp.toChar())
            } else {
                sb.appendCodePoint(cp)
            }
        }
        return normalizeText(sb.toString())
    }

    fun textFingerprint(text: String): String =
        MessageDigest.getInstance("SHA-256")
            .digest(normalizeText(text).toByteArray(Charsets.UTF_8))
            .toHexLower()

    fun imageFingerprint(
        width: Int,
        height: Int,
        pixelFormat: String,
        pixels: ByteArray,
    ): String {
        require(width in 1..MAX_IMAGE_SIDE) { "width phải trong 1..$MAX_IMAGE_SIDE" }
        require(height in 1..MAX_IMAGE_SIDE) { "height phải trong 1..$MAX_IMAGE_SIDE" }
        require(pixelFormat.isNotEmpty() && '\u0000' !in pixelFormat && pixelFormat.all { it.code < ASCII_LIMIT }) {
            "pixelFormat phải là chuỗi ASCII khác rỗng, không chứa NUL"
        }
        val digest = MessageDigest.getInstance("SHA-256")
        digest.update(IMAGE_FP_PREFIX)
        digest.update(intToBe4(width))
        digest.update(intToBe4(height))
        digest.update(pixelFormat.toByteArray(Charsets.US_ASCII))
        digest.update(0.toByte())
        digest.update(pixels)
        return digest.digest().toHexLower()
    }

    fun isSensitive(
        formats: Iterable<String>,
        valueOf: (String) -> ByteArray?,
    ): Boolean {
        val dwordNames = ArrayList<String>()
        for (name in formats) {
            val folded = name.lowercase(Locale.ROOT)
            val match = QT_NATIVE_MIME_REGEX.matchEntire(folded)
            val root = match?.groupValues?.get(1) ?: folded
            if (root in SENSITIVE_PRESENCE_CF) {
                return true
            }
            if (root in SENSITIVE_DWORD_ZERO_CF) {
                dwordNames.add(name)
            }
        }
        for (name in dwordNames) {
            val value = valueOf(name) ?: return true
            if (value.size < DWORD_BYTES) {
                return true
            }
            val dword =
                ((value[0].toLong() and BYTE_MASK)) or
                    ((value[1].toLong() and BYTE_MASK) shl SHIFT_8) or
                    ((value[2].toLong() and BYTE_MASK) shl SHIFT_16) or
                    ((value[LAST_DWORD_BYTE].toLong() and BYTE_MASK) shl SHIFT_24)
            if (dword == 0L) {
                return true
            }
        }
        return false
    }

    fun splitTextClip(
        clipId: String,
        content: String,
    ): List<Clipboard> {
        MessageRules.validateDeviceId(clipId)
        if (content.length > 2 * MAX_TEXT_BYTES) {
            throw ClipTooLarge(ClipKind.TEXT.wire, content.length.toLong(), MAX_TEXT_BYTES.toLong())
        }
        val raw = normalizeText(content).toByteArray(Charsets.UTF_8)
        require(raw.isNotEmpty()) { "clip rỗng" }
        if (raw.size > MAX_TEXT_BYTES) {
            throw ClipTooLarge(ClipKind.TEXT.wire, raw.size.toLong(), MAX_TEXT_BYTES.toLong())
        }
        val pieces = splitUtf8ForJsonBudget(raw)
        return buildChunks(clipId, ClipKind.TEXT.wire, raw, pieces)
    }

    fun splitPngClip(
        clipId: String,
        raw: ByteArray,
    ): List<Clipboard> {
        MessageRules.validateDeviceId(clipId)
        require(raw.isNotEmpty()) { "clip rỗng" }
        if (raw.size > MAX_PNG_BYTES) {
            throw ClipTooLarge(ClipKind.PNG.wire, raw.size.toLong(), MAX_PNG_BYTES.toLong())
        }
        require(raw.size >= PNG_SIGNATURE.size && raw.copyOfRange(0, PNG_SIGNATURE.size).contentEquals(PNG_SIGNATURE)) {
            "nội dung image/png không mở đầu bằng chữ ký PNG"
        }
        val pieces = ArrayList<String>()
        var offset = 0
        while (offset < raw.size) {
            val end = minOf(raw.size, offset + PNG_FRAGMENT_BYTES)
            pieces.add(encodeBase64(raw.copyOfRange(offset, end)))
            offset = end
        }
        return buildChunks(clipId, ClipKind.PNG.wire, raw, pieces)
    }

    private fun buildChunks(
        clipId: String,
        kind: String,
        raw: ByteArray,
        pieces: List<String>,
    ): List<Clipboard> {
        val sha256 = MessageDigest.getInstance("SHA-256").digest(raw).toHexLower()
        val total = raw.size.toLong()
        val count = pieces.size.toLong()
        return pieces.mapIndexed { idx, piece ->
            Clipboard(
                clipId = clipId,
                kind = kind,
                sha256 = sha256,
                total = total,
                index = idx.toLong(),
                count = count,
                data = piece,
            )
        }
    }

    private fun splitUtf8ForJsonBudget(raw: ByteArray): List<String> {
        val pieces = ArrayList<String>()
        var pos = 0
        while (pos < raw.size) {
            var end = pos
            var cost = 0
            while (end < raw.size) {
                val byteCost = jsonCost(raw[end].toInt() and BYTE_MASK_INT)
                if (cost + byteCost > TEXT_BUDGET) {
                    break
                }
                cost += byteCost
                end += 1
            }
            while (end < raw.size && (raw[end].toInt() and BYTE_MASK_INT) in CONTINUATION_LO..CONTINUATION_HI) {
                end -= 1
            }
            pieces.add(String(raw, pos, end - pos, Charsets.UTF_8))
            pos = end
        }
        return pieces
    }

    private fun jsonCost(b: Int): Int =
        when (b) {
            '"'.code, '\\'.code, '\b'.code, '\u000C'.code, '\n'.code, '\r'.code, '\t'.code ->
                JSON_ESCAPE_SHORT_LEN
            in 0 until C0_LIMIT -> JSON_ESCAPE_UNICODE_LEN
            else -> 1
        }

    private fun intToBe4(v: Int): ByteArray =
        byteArrayOf(
            ((v ushr SHIFT_24) and BYTE_MASK_INT).toByte(),
            ((v ushr SHIFT_16) and BYTE_MASK_INT).toByte(),
            ((v ushr SHIFT_8) and BYTE_MASK_INT).toByte(),
            (v and BYTE_MASK_INT).toByte(),
        )
}

/** Bộ ráp mảnh `clipboard` theo từng thiết bị. */
class ClipAssembler(
    private val timeout: Double = ClipboardCodec.CLIP_ASSEMBLY_TIMEOUT,
    private val rate: Double = ClipboardCodec.CLIP_RATE,
    private val burst: Int = ClipboardCodec.CLIP_BURST,
    private val limits: Map<String, Long> = ClipboardCodec.MAX_CLIP_BYTES,
) {
    private class Partial(
        val clipId: String,
        val kind: String,
        val sha256: String,
        val total: Long,
        val count: Long,
        val startedAt: Double,
        var progressAt: Double,
    ) {
        var nextIndex: Long = 0L
        var received: Long = 0L
        val chunks = ArrayList<ByteArray>()
        val hasher: MessageDigest = MessageDigest.getInstance("SHA-256")
    }

    private class DeviceState(rate: Double, burst: Int) {
        val bucket = TokenBucket(rate = rate, burst = burst.toDouble())
        var partial: Partial? = null
        var lastDropped: String? = null
    }

    private val devices = LinkedHashMap<String, DeviceState>()
    private var lastNow: Double? = null

    init {
        require(timeout.isFinite() && timeout > 0.0) { "timeout phải > 0" }
        TokenBucket(rate = rate, burst = burst.toDouble())
        for ((kind, limit) in limits) {
            require(kind == ClipKind.TEXT.wire || kind == ClipKind.PNG.wire) { "kind không hợp lệ: $kind" }
            require(limit >= 1L) { "limit phải >= 1" }
        }
    }

    fun feed(
        deviceId: String,
        msg: Clipboard,
        now: Double,
    ): List<ClipEvent> {
        val clamped = clampNow(now)
        val events = ArrayList<ClipEvent>()
        var dev = devices[deviceId]
        val existing = dev?.partial
        if (dev != null && existing != null && isExpired(existing, clamped)) {
            events.add(drop(deviceId, dev, DropReason.EXPIRED))
        }
        if (msg.index == 0L) {
            if (dev == null) {
                dev = DeviceState(rate, burst).also { devices[deviceId] = it }
            }
            feedFirst(deviceId, dev, msg, clamped, events)
        } else if (dev != null && dev.partial?.clipId == msg.clipId) {
            feedNext(deviceId, dev, dev.partial!!, msg, clamped, events)
        } else if (dev == null || dev.lastDropped != msg.clipId) {
            events.add(ClipDropped(deviceId, msg.clipId, msg.kind, DropReason.ORPHAN))
        }
        return events
    }

    fun tick(now: Double): List<ClipDropped> {
        val clamped = clampNow(now)
        val events = ArrayList<ClipDropped>()
        val it = devices.entries.iterator()
        while (it.hasNext()) {
            val (deviceId, dev) = it.next()
            val p = dev.partial
            if (p != null) {
                if (isExpired(p, clamped)) {
                    events.add(drop(deviceId, dev, DropReason.EXPIRED))
                }
            } else if (dev.bucket.available(clamped) >= dev.bucket.burst) {
                it.remove()
            }
        }
        return events
    }

    fun linkLost(deviceId: String): List<ClipDropped> {
        val dev = devices[deviceId] ?: return emptyList()
        if (dev.partial == null) return emptyList()
        return listOf(drop(deviceId, dev, DropReason.LINK_LOST))
    }

    fun forgetDevice(deviceId: String) {
        devices.remove(deviceId)
    }

    fun bufferedBytes(): Long = devices.values.sumOf { it.partial?.received ?: 0L }

    fun reservedBytes(): Long = devices.values.sumOf { it.partial?.total ?: 0L }

    fun partials(): List<PartialClipInfo> =
        devices.entries.mapNotNull { (id, dev) ->
            dev.partial?.let { p ->
                PartialClipInfo(id, p.clipId, p.total, p.received, p.startedAt, p.progressAt)
            }
        }

    private fun feedFirst(
        deviceId: String,
        dev: DeviceState,
        msg: Clipboard,
        now: Double,
        events: MutableList<ClipEvent>,
    ) {
        if (dev.partial?.clipId == msg.clipId) {
            events.add(drop(deviceId, dev, DropReason.DUPLICATE))
            return
        }
        if (dev.bucket.available(now) < 1.0) {
            events.add(reject(dev, deviceId, msg, DropReason.RATE_LIMITED))
            return
        }
        dev.bucket.take(1L, now)
        if (dev.partial != null) {
            events.add(drop(deviceId, dev, DropReason.REPLACED))
        }
        val limit = limits[msg.kind]
        val rejectReason =
            when {
                limit == null -> DropReason.UNSUPPORTED_KIND
                msg.total > limit -> DropReason.TOO_LARGE
                msg.count > msg.total -> DropReason.INCONSISTENT
                else -> null
            }
        if (rejectReason != null) {
            events.add(reject(dev, deviceId, msg, rejectReason))
            return
        }
        val partial = Partial(msg.clipId, msg.kind, msg.sha256, msg.total, msg.count, now, now)
        dev.partial = partial
        appendChunk(deviceId, dev, partial, msg, now, events)
    }

    private fun feedNext(
        deviceId: String,
        dev: DeviceState,
        partial: Partial,
        msg: Clipboard,
        now: Double,
        events: MutableList<ClipEvent>,
    ) {
        val matchesMeta =
            msg.kind == partial.kind &&
                msg.sha256 == partial.sha256 &&
                msg.total == partial.total &&
                msg.count == partial.count
        if (!matchesMeta) {
            events.add(drop(deviceId, dev, DropReason.INCONSISTENT))
            return
        }
        if (msg.index != partial.nextIndex) {
            events.add(drop(deviceId, dev, DropReason.OUT_OF_ORDER))
            return
        }
        appendChunk(deviceId, dev, partial, msg, now, events)
    }

    private fun appendChunk(
        deviceId: String,
        dev: DeviceState,
        partial: Partial,
        msg: Clipboard,
        now: Double,
        events: MutableList<ClipEvent>,
    ) {
        val chunk =
            if (partial.kind == ClipKind.TEXT.wire) {
                msg.data.toByteArray(Charsets.UTF_8)
            } else {
                decodeBase64Strict(msg.data)
            }
        if (partial.received + chunk.size > partial.total) {
            events.add(drop(deviceId, dev, DropReason.SIZE_MISMATCH))
            return
        }
        partial.chunks.add(chunk)
        partial.hasher.update(chunk)
        partial.received += chunk.size
        partial.progressAt = now
        partial.nextIndex += 1
        if (partial.nextIndex < partial.count) {
            return
        }
        if (partial.received != partial.total) {
            events.add(drop(deviceId, dev, DropReason.SIZE_MISMATCH))
            return
        }
        val digestHex = partial.hasher.digest().toHexLower()
        if (digestHex != partial.sha256) {
            events.add(drop(deviceId, dev, DropReason.HASH_MISMATCH))
            return
        }
        val raw = combineChunks(partial.chunks, partial.received.toInt())
        if (partial.kind == ClipKind.PNG.wire && !startsWithPngSignature(raw)) {
            events.add(drop(deviceId, dev, DropReason.INVALID_CONTENT))
            return
        }
        dev.partial = null
        val ready =
            if (partial.kind == ClipKind.TEXT.wire) {
                ClipReady(deviceId, partial.clipId, ClipKind.TEXT, String(raw, Charsets.UTF_8), null, partial.sha256)
            } else {
                ClipReady(deviceId, partial.clipId, ClipKind.PNG, null, raw, partial.sha256)
            }
        events.add(ready)
    }

    private fun combineChunks(
        chunks: List<ByteArray>,
        total: Int,
    ): ByteArray {
        val out = ByteArray(total)
        var pos = 0
        for (chunk in chunks) {
            chunk.copyInto(out, destinationOffset = pos)
            pos += chunk.size
        }
        return out
    }

    private fun startsWithPngSignature(raw: ByteArray): Boolean =
        raw.size >= ClipboardCodec.PNG_SIGNATURE.size &&
            raw.copyOfRange(0, ClipboardCodec.PNG_SIGNATURE.size).contentEquals(ClipboardCodec.PNG_SIGNATURE)

    private fun drop(
        deviceId: String,
        dev: DeviceState,
        reason: DropReason,
    ): ClipDropped {
        val p = checkNotNull(dev.partial)
        dev.partial = null
        dev.lastDropped = p.clipId
        return ClipDropped(deviceId, p.clipId, p.kind, reason)
    }

    private fun reject(
        dev: DeviceState,
        deviceId: String,
        msg: Clipboard,
        reason: DropReason,
    ): ClipDropped {
        dev.lastDropped = msg.clipId
        return ClipDropped(deviceId, msg.clipId, msg.kind, reason)
    }

    private fun isExpired(
        partial: Partial,
        now: Double,
    ): Boolean = now >= partial.startedAt + timeout

    private fun clampNow(now: Double): Double {
        require(now.isFinite()) { "now phải là số hữu hạn" }
        val last = lastNow
        if (last != null && now < last) {
            return last
        }
        lastNow = now
        return now
    }
}

/** Chống vòng lặp clipboard cho toàn node. */
class LoopGuard {
    private var current: Set<String> = emptySet()

    fun localChanged(fingerprint: String): Boolean {
        if (fingerprint in current) {
            return false
        }
        current = setOf(fingerprint)
        return true
    }

    fun remoteWritten(vararg fingerprints: String) {
        current = fingerprints.toSet()
    }

    fun isCurrent(fingerprint: String): Boolean = fingerprint in current

    fun reset() {
        current = emptySet()
    }
}
