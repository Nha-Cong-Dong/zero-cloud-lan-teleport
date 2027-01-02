package io.github.tungkernel.teleport.net

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.net.URLDecoder
import java.net.URLEncoder
import java.nio.charset.StandardCharsets
import java.util.Locale

/** Yêu cầu HTTP đã phân tích tiêu đề. */
internal data class ParsedHttpRequest(
    val method: String,
    val path: String,
    val query: Map<String, String>,
    val httpVersion: String,
    val headers: Map<String, String>,
)

/** Hàm tiện ích đọc/ghi HTTP/1.1, tách query, chuẩn hóa tên tệp và MIME cho [WebGuestServer]. */
internal object WebGuestHttpHelpers {
    private const val MAX_HEADER_BYTES = 16 * 1024
    private const val MAX_HEADER_COUNT = 64
    private const val CR = '\r'.code
    private const val LF = '\n'.code
    private const val HEADER_END_LEN = 4
    private const val HTTP_VER_PART_INDEX = 2
    private const val HTTP_VER_MIN_PARTS = 3
    private const val CRLF_SECOND_CR = 2
    private const val CRLF_SECOND_LF = 3
    private const val MS_PER_SEC = 1000
    private const val MAX_FILENAME_LEN = 200
    private const val MAX_PEER_NAME_LEN = 48
    private const val SEC_DIVISOR = 1000.0
    private const val RANGE_PREFIX = "bytes="

    private val DOC_PREVIEW_EXTS: Set<String> =
        setOf(
            "txt",
            "md",
            "markdown",
            "log",
            "json",
            "csv",
            "tsv",
            "xml",
            "yml",
            "yaml",
            "ini",
            "cfg",
            "conf",
            "toml",
            "env",
            "py",
            "kt",
            "kts",
            "java",
            "js",
            "mjs",
            "cjs",
            "ts",
            "tsx",
            "jsx",
            "html",
            "htm",
            "css",
            "scss",
            "sql",
            "sh",
            "bash",
            "ps1",
            "bat",
            "c",
            "h",
            "cpp",
            "hpp",
            "cc",
            "rs",
            "go",
            "swift",
            "rb",
            "php",
        )

    private val MIME_BY_EXT: Map<String, String> =
        mapOf(
            "jpg" to "image/jpeg",
            "jpeg" to "image/jpeg",
            "png" to "image/png",
            "webp" to "image/webp",
            "gif" to "image/gif",
            "bmp" to "image/bmp",
            "ico" to "image/x-icon",
            "svg" to "image/svg+xml",
            "mp4" to "video/mp4",
            "webm" to "video/webm",
            "mp3" to "audio/mpeg",
            "ogg" to "audio/ogg",
            "wav" to "audio/wav",
            "m4a" to "audio/mp4",
            "aac" to "audio/aac",
            "pdf" to "application/pdf",
            "txt" to "text/plain; charset=utf-8",
            "json" to "application/json; charset=utf-8",
            "zip" to "application/zip",
        )

    fun readRequest(input: InputStream): ParsedHttpRequest? {
        val raw = readHeaderBlock(input) ?: return null
        val text = raw.toString(StandardCharsets.ISO_8859_1)
        val lines = text.split("\r\n").filter { it.isNotEmpty() }
        if (lines.isEmpty()) return null
        val parts = lines[0].split(' ')
        if (parts.size < 2) return null
        val method = parts[0].uppercase(Locale.US)
        val rawTarget = parts[1]
        val httpVer =
            if (parts.size >= HTTP_VER_MIN_PARTS) {
                parts[HTTP_VER_PART_INDEX].uppercase(Locale.US)
            } else {
                "HTTP/1.0"
            }

        val qIdx = rawTarget.indexOf('?')
        val path = if (qIdx >= 0) rawTarget.substring(0, qIdx) else rawTarget
        val query = if (qIdx >= 0) parseQuery(rawTarget.substring(qIdx + 1)) else emptyMap()
        val headers = LinkedHashMap<String, String>()
        var count = 0
        for (i in 1 until lines.size) {
            val line = lines[i]
            val colon = line.indexOf(':')
            if (colon <= 0) continue
            count++
            if (count > MAX_HEADER_COUNT) {
                throw HeaderLimitExceededException()
            }
            headers[line.substring(0, colon).trim().lowercase(Locale.US)] =
                line.substring(colon + 1).trim()
        }
        return ParsedHttpRequest(method, path, query, httpVer, headers)
    }

    private fun readHeaderBlock(input: InputStream): ByteArray? {
        val out = ByteArrayOutputStream()
        var matched = 0
        while (out.size() < MAX_HEADER_BYTES) {
            val b = input.read()
            if (b < 0) return if (out.size() == 0) null else out.toByteArray()
            out.write(b)
            matched =
                when {
                    (matched == 0 || matched == CRLF_SECOND_CR) && b == CR -> matched + 1
                    (matched == 1 || matched == CRLF_SECOND_LF) && b == LF -> matched + 1
                    b == CR -> 1
                    else -> 0
                }
            if (matched == HEADER_END_LEN) return out.toByteArray()
        }
        throw HeaderLimitExceededException()
    }

    fun parseQuery(rawQuery: String): Map<String, String> {
        if (rawQuery.isEmpty()) return emptyMap()
        val out = LinkedHashMap<String, String>()
        for (pair in rawQuery.split('&')) {
            if (pair.isEmpty()) continue
            val eq = pair.indexOf('=')
            val key = decodeUrl(if (eq >= 0) pair.substring(0, eq) else pair)
            val value = if (eq >= 0) decodeUrl(pair.substring(eq + 1)) else ""
            out[key] = value
        }
        return out
    }

    fun decodeUrl(value: String): String =
        runCatching { URLDecoder.decode(value, StandardCharsets.UTF_8.name()) }.getOrDefault(value)

    fun encodeUrlSegment(value: String): String =
        URLEncoder.encode(value, StandardCharsets.UTF_8.name()).replace("+", "%20")

    fun readExactBody(
        input: InputStream,
        length: Int,
    ): ByteArray? {
        if (length <= 0) return ByteArray(0)
        val buf = ByteArray(length)
        var offset = 0
        while (offset < length) {
            val n = input.read(buf, offset, length - offset)
            if (n <= 0) return null
            offset += n
        }
        return buf
    }

    fun writeResponse(
        output: OutputStream,
        status: Int,
        contentType: String,
        body: ByteArray,
        keepAlive: Boolean = false,
        extraHeaders: Map<String, String> = emptyMap(),
        setCookies: List<String> = emptyList(),
    ) {
        val sb = StringBuilder()
        sb.append("HTTP/1.1 ").append(status).append(' ').append(HttpStatus.reason(status)).append("\r\n")
        if (status != HttpStatus.NOT_MODIFIED) {
            sb.append("Content-Type: ").append(contentType).append("\r\n")
            sb.append("Content-Length: ").append(body.size).append("\r\n")
        }
        if (keepAlive) {
            sb.append("Connection: keep-alive\r\n")
            val timeoutSec = WebGuestDefaults.KEEP_ALIVE_TIMEOUT_MS / MS_PER_SEC
            sb.append("Keep-Alive: timeout=").append(timeoutSec)
                .append(", max=").append(WebGuestDefaults.KEEP_ALIVE_MAX_REQUESTS).append("\r\n")
        } else {
            sb.append("Connection: close\r\n")
        }
        val lowerKeys = extraHeaders.keys.map { it.lowercase(Locale.US) }.toSet()
        if ("x-content-type-options" !in lowerKeys) {
            sb.append("X-Content-Type-Options: nosniff\r\n")
        }
        if ("referrer-policy" !in lowerKeys) {
            sb.append("Referrer-Policy: no-referrer\r\n")
        }
        if (contentType.lowercase(Locale.US).startsWith("text/html") && "x-frame-options" !in lowerKeys) {
            sb.append("X-Frame-Options: DENY\r\n")
        }
        for ((k, v) in extraHeaders) {
            sb.append(k).append(": ").append(v).append("\r\n")
        }
        for (cookie in setCookies) {
            sb.append("Set-Cookie: ").append(cookie).append("\r\n")
        }
        sb.append("\r\n")
        output.write(sb.toString().toByteArray(StandardCharsets.ISO_8859_1))
        if (status != HttpStatus.NOT_MODIFIED && body.isNotEmpty()) {
            output.write(body)
        }
        output.flush()
    }

    fun writeJson(
        output: OutputStream,
        status: Int,
        payload: JsonObject,
        keepAlive: Boolean = false,
        extraHeaders: Map<String, String> = emptyMap(),
        setCookies: List<String> = emptyList(),
    ) {
        val bytes = payload.toString().toByteArray(StandardCharsets.UTF_8)
        writeResponse(
            output = output,
            status = status,
            contentType = "application/json; charset=utf-8",
            body = bytes,
            keepAlive = keepAlive,
            extraHeaders = extraHeaders,
            setCookies = setCookies,
        )
    }

    fun guessMimeType(
        fileName: String,
        explicit: String? = null,
    ): String {
        if (!explicit.isNullOrBlank()) return explicit
        val ext = fileName.substringAfterLast('.', "").lowercase(Locale.US)
        return MIME_BY_EXT[ext] ?: "application/octet-stream"
    }

    fun isSafeInlineMime(mimeType: String): Boolean {
        val low = mimeType.lowercase(Locale.US).substringBefore(';').trim()
        if (low == "image/svg+xml") return false
        return low.startsWith("image/") || low in WebGuestDefaults.INLINE_MEDIA_MIMES
    }

    fun isPreviewImage(
        fileName: String,
        isDir: Boolean,
        explicitMime: String? = null,
    ): Boolean {
        if (isDir) return false
        val low = guessMimeType(fileName, explicitMime).lowercase(Locale.US).substringBefore(';').trim()
        return low.startsWith("image/") && low != "image/svg+xml"
    }

    fun isPreviewMedia(
        fileName: String,
        isDir: Boolean,
        explicitMime: String? = null,
    ): Boolean {
        if (isDir) return false
        val low = guessMimeType(fileName, explicitMime).lowercase(Locale.US).substringBefore(';').trim()
        return low in WebGuestDefaults.INLINE_MEDIA_MIMES
    }

    fun isPdfFile(
        fileName: String,
        isDir: Boolean,
    ): Boolean = !isDir && fileName.substringAfterLast('.', "").equals("pdf", ignoreCase = true)

    fun isDocPreview(
        fileName: String,
        isDir: Boolean,
    ): Boolean {
        if (isDir) return false
        val ext = fileName.substringAfterLast('.', "").lowercase(Locale.US)
        return ext in DOC_PREVIEW_EXTS
    }

    fun parseRange(
        rangeHeader: String?,
        ifRange: String?,
        etag: String,
        totalSize: Long,
    ): LongRange? {
        if (totalSize <= 0L || rangeHeader.isNullOrBlank()) return null
        if (!ifRange.isNullOrBlank() && ifRange.trim() != etag) return null
        if (!rangeHeader.startsWith(RANGE_PREFIX)) return null
        val spec = rangeHeader.substring(RANGE_PREFIX.length).substringBefore(',').trim()
        return parseByteRangeSpec(spec, totalSize)
    }

    private fun parseByteRangeSpec(
        spec: String,
        totalSize: Long,
    ): LongRange? {
        val dash = spec.indexOf('-')
        if (dash < 0) return null
        val startStr = spec.substring(0, dash).trim()
        val endStr = spec.substring(dash + 1).trim()
        val start =
            if (startStr.isEmpty()) {
                val suffix = endStr.toLongOrNull() ?: return null
                (totalSize - suffix).coerceAtLeast(0L)
            } else {
                startStr.toLongOrNull() ?: return null
            }
        val end =
            if (endStr.isEmpty() || startStr.isEmpty()) {
                totalSize - 1L
            } else {
                (endStr.toLongOrNull() ?: return null).coerceAtMost(totalSize - 1L)
            }
        return if (start in 0L..end && end < totalSize) start..end else null
    }

    fun sanitizeFileName(raw: String): String {
        val leaf = raw.replace('\\', '/').substringAfterLast('/')
        val cleaned =
            leaf
                .replace(Regex("[\\x00-\\x1F\\x7F]"), "")
                .replace(Regex("[<>:\"|?*]"), "_")
                .trim()
                .trimEnd('.')
                .take(MAX_FILENAME_LEN)
        return if (cleaned.isEmpty() || cleaned == "." || cleaned == "..") "upload.bin" else cleaned
    }

    fun sanitizeRelPath(raw: String): String {
        val parts =
            raw.replace('\\', '/')
                .split('/')
                .map { it.trim() }
                .filter { it.isNotEmpty() && it != "." && it != ".." }
                .map { sanitizeFileName(it) }
        return if (parts.isEmpty()) "upload.bin" else parts.joinToString("/")
    }

    fun sanitizePeerName(raw: String): String {
        val cleaned = raw.replace(Regex("[\\x00-\\x1F\\x7F]"), " ").trim().take(MAX_PEER_NAME_LEN)
        return cleaned.ifEmpty { "Trình duyệt" }
    }

    fun filesJsonArray(files: List<WebGuestSharedFile>): JsonArray =
        buildJsonArray {
            for (f in files) {
                add(
                    buildJsonObject {
                        put("id", f.id)
                        put("name", f.name)
                        put("size", f.sizeBytes)
                        put("created_at", f.createdAtMs / SEC_DIVISOR.toDouble())
                        put("is_dir", f.isDir)
                        put("is_image", isPreviewImage(f.name, f.isDir, f.mimeType))
                        put("is_media", isPreviewMedia(f.name, f.isDir, f.mimeType))
                        put("is_pdf", isPdfFile(f.name, f.isDir))
                        put("is_doc_preview", isDocPreview(f.name, f.isDir))
                    },
                )
            }
        }

    fun textsJsonArray(texts: List<WebGuestTextItem>): JsonArray =
        buildJsonArray {
            for (item in texts) {
                add(textItemJson(item))
            }
        }

    fun textItemJson(item: WebGuestTextItem): JsonObject {
        val tsSec = item.timestampMs / SEC_DIVISOR
        return buildJsonObject {
            put("id", item.id)
            put("sender", item.sender)
            put("text", item.text)
            put("ts", tsSec)
            put("created_at", tsSec)
        }
    }

    fun guessDeviceNameFromUserAgent(ua: String?): String {
        val s = ua.orEmpty()
        val os =
            when {
                s.contains("iPhone", ignoreCase = true) -> "iPhone"
                s.contains("iPad", ignoreCase = true) -> "iPad"
                s.contains("Android", ignoreCase = true) -> "Android"
                s.contains("Windows", ignoreCase = true) -> "Windows"
                s.contains("Mac OS X", ignoreCase = true) -> "macOS"
                s.contains("Linux", ignoreCase = true) -> "Linux"
                else -> "Web"
            }
        val browser =
            when {
                s.contains("Edg/", ignoreCase = true) -> "Edge"
                s.contains("Chrome/", ignoreCase = true) -> "Chrome"
                s.contains("Firefox/", ignoreCase = true) -> "Firefox"
                s.contains("Safari/", ignoreCase = true) -> "Safari"
                else -> "Browser"
            }
        return "$browser · $os"
    }

    fun toJsonStringField(
        body: String,
        field: String,
    ): String? =
        runCatching {
            val obj = kotlinx.serialization.json.Json.parseToJsonElement(body) as? JsonObject
            (obj?.get(field) as? JsonPrimitive)?.content
        }.getOrNull()
}

internal class HeaderLimitExceededException : Exception("Header limit exceeded")
