package io.github.tungkernel.teleport.core

import java.text.Normalizer
import java.util.Locale

/** Bên gửi không thể gửi tên tệp rỗng, chứa ký tự điều khiển hoặc đoạn `..`. */
class OutgoingNameError(message: String) : IllegalArgumentException(message)

/** Làm sạch tên tệp/đường dẫn tương đối ở bên nhận và khử trùng tên trong `offer`. */
object Filenames {
    const val MAX_NAME_BYTES: Int = 255
    const val MAX_PATH_DEPTH: Int = 32
    const val FALLBACK_NAME: String = "file"
    const val TEMP_DIR_NAME: String = ".teleport"
    const val FALLBACK_MAX_BYTES: Int = 64
    const val MAX_EXTENSION_BYTES: Int = 32

    private const val FIT_ROUNDS = 8
    private const val ASCII_LIMIT = 128
    private const val TWO_BYTE_LIMIT = 0x7FF
    private const val THREE_BYTE_LIMIT = 0xFFFF
    private const val UTF8_1 = 1
    private const val UTF8_2 = 2
    private const val UTF8_3 = 3
    private const val UTF8_4 = 4
    private const val DRIVE_PREFIX_LEN = 2
    private const val DECIMAL_BASE = 10

    private val DROPPED_CHARS: Set<Int> = MessageRules.FORBIDDEN_DISPLAY_CHARS
    private val SEPARATORS_REGEX = Regex("[/\\\\]")
    private val DRIVE_REGEX = Regex("^[A-Za-z]:.*")
    private val RESERVED_STEM_REGEX = Regex("CON|PRN|AUX|NUL|CONIN\\$|CONOUT\\$|(?:COM|LPT)[0-9\u00B9\u00B2\u00B3]")
    private const val WINDOWS_FORBIDDEN_CHARS = "<>:\"|?*"

    fun isDeviceName(name: String): Boolean {
        val beforeDot = name.substringBefore('.').trim { it == ' ' }.uppercase(Locale.ROOT)
        return RESERVED_STEM_REGEX.matches(beforeDot)
    }

    private fun isReserved(name: String): Boolean = name.lowercase(Locale.ROOT) == TEMP_DIR_NAME || isDeviceName(name)

    fun sanitizeFilename(name: String): String {
        var kept = stripDroppedChars(name)
        kept = Normalizer.normalize(kept, Normalizer.Form.NFC)
        kept = kept.split(SEPARATORS_REGEX).last()
        if (DRIVE_REGEX.matches(kept)) {
            kept = kept.substring(DRIVE_PREFIX_LEN)
        }
        kept = replaceWindowsForbidden(kept)
        kept = fitInternal(kept, MAX_NAME_BYTES).trimEnd('.', ' ')
        if (kept.isEmpty()) {
            return FALLBACK_NAME
        }
        if (isReserved(kept)) {
            kept = fitInternal("_$kept", MAX_NAME_BYTES).trimEnd('.', ' ')
        }
        return kept
    }

    fun numbered(
        name: String,
        n: Int,
        maxBytes: Int = MAX_NAME_BYTES,
    ): String {
        require(n >= 1) { "n phải >= 1" }
        val limit = checkMaxBytes(maxBytes)
        return fitInternal(sanitizeFilename(name), limit, " ($n)")
    }

    fun fitFilename(
        name: String,
        maxBytes: Int = MAX_NAME_BYTES,
    ): String {
        val limit = checkMaxBytes(maxBytes)
        var fitted = sanitizeFilename(name)
        repeat(FIT_ROUNDS) {
            if (utf8Len(fitted) <= limit) {
                return fitted
            }
            fitted = sanitizeFilename(fitInternal(fitted, limit))
        }
        throw IllegalArgumentException("không cắt được tên còn <= $limit byte")
    }

    fun fallbackFilename(
        name: String,
        maxBytes: Int = FALLBACK_MAX_BYTES,
    ): String {
        val limit = checkMaxBytes(maxBytes)
        val clean = sanitizeFilename(name)
        val ascii = StringBuilder(clean.length)
        var i = 0
        while (i < clean.length) {
            val cp = clean.codePointAt(i)
            ascii.append(if (cp < ASCII_LIMIT) cp.toChar() else '_')
            i += Character.charCount(cp)
        }
        return fitFilename(ascii.toString(), minOf(limit, FALLBACK_MAX_BYTES))
    }

    fun dedupeKey(name: String): String {
        val nfc = Normalizer.normalize(name, Normalizer.Form.NFC)
        return Normalizer.normalize(nfc.lowercase(Locale.ROOT), Normalizer.Form.NFC)
    }

    fun dedupeOfferNames(names: List<String>): List<String> {
        val cleaned = names.map { sanitizeFilename(it) }
        val keys = cleaned.map { dedupeKey(it) }
        val taken = keys.toHashSet()
        val seen = HashSet<String>()
        val groupNext = HashMap<String, Int>()
        val bandNext = HashMap<String, Int>()
        val result = ArrayList<String>(cleaned.size)
        for (i in cleaned.indices) {
            val name = cleaned[i]
            val key = keys[i]
            if (seen.add(key)) {
                result.add(name)
                continue
            }
            val picked = pickUniqueNumberedName(name, key, taken, groupNext, bandNext)
            taken.add(dedupeKey(picked))
            result.add(picked)
        }
        return result
    }

    fun sanitizeRelPath(
        path: String,
        maxDepth: Int = MAX_PATH_DEPTH,
    ): String {
        require(maxDepth >= 1) { "maxDepth phải >= 1" }
        val segments = path.split(SEPARATORS_REGEX)
        val clean = ArrayList<String>()
        for (segment in segments) {
            val trimmed = segment.trim()
            if (trimmed.isNotEmpty() && trimmed != "." && trimmed != "..") {
                val cleanedSegment = sanitizeFilename(trimmed)
                if (cleanedSegment.isNotEmpty()) {
                    clean.add(cleanedSegment)
                }
            }
        }
        if (clean.isEmpty()) {
            return FALLBACK_NAME
        }
        val kept =
            if (clean.size > maxDepth) {
                if (maxDepth > 1) {
                    clean.subList(0, maxDepth - 1) + clean.last()
                } else {
                    listOf(clean.last())
                }
            } else {
                clean
            }
        return kept.joinToString("/")
    }

    fun dedupeOfferPaths(paths: List<String>): List<String> {
        val cleaned =
            paths.map { p ->
                if ('/' in p || '\\' in p) sanitizeRelPath(p) else sanitizeFilename(p)
            }
        val keys = cleaned.map { dedupeKey(it) }
        val taken = keys.toHashSet()
        val seen = HashSet<String>()
        val result = ArrayList<String>(cleaned.size)
        for (i in cleaned.indices) {
            val path = cleaned[i]
            val key = keys[i]
            if (seen.add(key)) {
                result.add(path)
                continue
            }
            val slash = path.lastIndexOf('/')
            val prefix = if (slash >= 0) path.substring(0, slash + 1) else ""
            val baseName = if (slash >= 0) path.substring(slash + 1) else path
            var n = 1
            while (true) {
                val candPath = prefix + numbered(baseName, n)
                val candKey = dedupeKey(candPath)
                if (taken.add(candKey)) {
                    result.add(candPath)
                    break
                }
                n += 1
            }
        }
        return result
    }

    fun prepareOutgoingName(name: String): String {
        if (name.isEmpty()) {
            throw OutgoingNameError("tên file rỗng")
        }
        if (MessageRules.hasForbiddenFileChar(name)) {
            throw OutgoingNameError("tên file chứa ký tự không được phép")
        }
        return fitInternal(name, MAX_NAME_BYTES)
    }

    fun prepareOutgoingRelPath(
        relPath: String,
        maxDepth: Int = MAX_PATH_DEPTH,
    ): String {
        if (relPath.isEmpty()) {
            return ""
        }
        require(maxDepth >= 1) { "maxDepth phải >= 1" }
        val segments = relPath.split(SEPARATORS_REGEX)
        val cleanSegments = ArrayList<String>()
        for (segment in segments) {
            val trimmed = segment.trim()
            if (trimmed == "..") {
                throw OutgoingNameError("rel_path không được chứa đoạn '..'")
            }
            if (trimmed.isNotEmpty() && trimmed != ".") {
                cleanSegments.add(prepareOutgoingName(trimmed))
            }
        }
        if (cleanSegments.isEmpty()) {
            return ""
        }
        val kept =
            if (cleanSegments.size > maxDepth) {
                if (maxDepth > 1) {
                    cleanSegments.subList(0, maxDepth - 1) + cleanSegments.last()
                } else {
                    listOf(cleanSegments.last())
                }
            } else {
                cleanSegments
            }
        return kept.joinToString("/")
    }

    private fun pickUniqueNumberedName(
        name: String,
        key: String,
        taken: Set<String>,
        groupNext: HashMap<String, Int>,
        bandNext: HashMap<String, Int>,
    ): String {
        val start = groupNext[key] ?: 1
        var digits = 1
        while (true) {
            val low = pow10(digits - 1)
            val high = pow10(digits)
            digits += 1
            if (high <= start) {
                continue
            }
            val bandKey = dedupeKey(fitInternal(name, MAX_NAME_BYTES, "\u0000".repeat(2 + digits)))
            val known = maxOf(low, bandNext[bandKey] ?: low)
            val picked = findUnusedInBand(name, maxOf(start, known), high, taken)
            if (picked != null) {
                val (candidate, nextN) = picked
                if (start <= known) bandNext[bandKey] = nextN
                groupNext[key] = nextN
                return candidate
            }
            if (start <= known) {
                bandNext[bandKey] = high
            }
        }
    }

    private fun findUnusedInBand(
        name: String,
        from: Int,
        high: Int,
        taken: Set<String>,
    ): Pair<String, Int>? {
        var n = from
        while (n < high) {
            val candidate = numbered(name, n)
            n += 1
            if (dedupeKey(candidate) !in taken) {
                return candidate to n
            }
        }
        return null
    }

    private fun pow10(exp: Int): Int {
        var acc = 1
        repeat(exp) { acc *= DECIMAL_BASE }
        return acc
    }

    private fun stripDroppedChars(text: String): String {
        val out = StringBuilder(text.length)
        var i = 0
        while (i < text.length) {
            val ch = text[i]
            val cp = nextValidCodePointOrNull(text, i)
            if (cp != null) {
                out.appendCodePoint(cp)
            }
            i += if (ch.isHighSurrogate() && i + 1 < text.length && text[i + 1].isLowSurrogate()) 2 else 1
        }
        return out.toString()
    }

    private fun nextValidCodePointOrNull(
        text: String,
        index: Int,
    ): Int? {
        val ch = text[index]
        if (ch.isHighSurrogate()) {
            val validPair = index + 1 < text.length && text[index + 1].isLowSurrogate()
            if (!validPair) return null
            val cp = Character.toCodePoint(ch, text[index + 1])
            return cp.takeIf { it !in DROPPED_CHARS && !MessageRules.isControlCodePoint(it) }
        }
        if (ch.isLowSurrogate()) {
            return null
        }
        val cp = ch.code
        return cp.takeIf { it !in DROPPED_CHARS && !MessageRules.isControlCodePoint(it) }
    }

    private fun replaceWindowsForbidden(text: String): String {
        val out = StringBuilder(text.length)
        for (ch in text) {
            out.append(if (ch in WINDOWS_FORBIDDEN_CHARS) '_' else ch)
        }
        return out.toString()
    }

    private fun checkMaxBytes(maxBytes: Int): Int {
        require(maxBytes in 1..MAX_NAME_BYTES) { "maxBytes phải trong 1..$MAX_NAME_BYTES" }
        return maxBytes
    }

    private fun utf8Len(text: String): Int = text.toByteArray(Charsets.UTF_8).size

    private fun splitExt(name: String): Pair<String, String> {
        var start = 0
        while (start < name.length && name[start] == '.') {
            start += 1
        }
        val dot = name.lastIndexOf('.')
        if (dot <= start) {
            return name to ""
        }
        val ext = name.substring(dot)
        if (utf8Len(ext) > MAX_EXTENSION_BYTES) {
            return name to ""
        }
        return name.substring(0, dot) to ext
    }

    private fun fitInternal(
        name: String,
        maxBytes: Int,
        suffix: String = "",
    ): String {
        val (stem, ext) = splitExt(name)
        if (utf8Len(name) + utf8Len(suffix) <= maxBytes) {
            return stem + suffix + ext
        }
        val candidates = listOf(stem to ext, name to "")
        for ((head, tail) in candidates) {
            val budget = maxBytes - utf8Len(suffix) - utf8Len(tail)
            val cut = cutUtf8(head, budget)
            if (cut.isNotEmpty()) {
                return cut + suffix + tail
            }
        }
        throw IllegalArgumentException("maxBytes = $maxBytes không đủ chỗ cho tên và hậu tố '$suffix'")
    }

    private fun cutUtf8(
        text: String,
        maxBytes: Int,
    ): String {
        if (maxBytes <= 0) {
            return ""
        }
        var bytesUsed = 0
        var end = 0
        while (end < text.length) {
            val cp = text.codePointAt(end)
            val charCount = Character.charCount(cp)
            val cpBytes =
                when {
                    cp < ASCII_LIMIT -> UTF8_1
                    cp <= TWO_BYTE_LIMIT -> UTF8_2
                    cp <= THREE_BYTE_LIMIT -> UTF8_3
                    else -> UTF8_4
                }
            if (bytesUsed + cpBytes > maxBytes) {
                break
            }
            bytesUsed += cpBytes
            end += charCount
        }
        return text.substring(0, end)
    }
}
