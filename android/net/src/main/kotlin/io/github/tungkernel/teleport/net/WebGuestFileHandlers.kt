package io.github.tungkernel.teleport.net

import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.nio.charset.StandardCharsets

/** Thông số một luồng tải xuống tệp đơn lẻ (tránh vượt ngưỡng số tham số). */
internal data class SingleFileStreamSpec(
    val fileId: String,
    val peerId: String,
    val fileName: String,
    val sizeBytes: Long,
    val mimeType: String,
    val openStream: () -> InputStream,
    val inline: Boolean,
    val keepAlive: Boolean,
)

/** Bộ xử lý tải xuống tệp (Range/206), nén ZIP stream và duyệt cây thư mục cho [WebGuestServer]. */
internal class WebGuestFileHandlers(
    private val server: WebGuestServer,
) {
    fun handleSharedTree(
        peerId: String,
        req: ParsedHttpRequest,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        if (!server.currentScope.allowsDownload) {
            writeForbidden(output)
            return false
        }
        val rawId = req.path.removePrefix("/api/shared/").removeSuffix("/tree").trim('/')
        val fileId = WebGuestHttpHelpers.decodeUrl(rawId)
        val item = server.visibleFilesFor(peerId).firstOrNull { it.id == fileId && it.isDir }
        if (item == null) {
            writeNotFound(output)
            return false
        }
        val allEntries = item.treeEntriesProvider?.invoke().orEmpty()
        val truncated = allEntries.size > WebGuestDefaults.MAX_TREE_ITEMS
        val shown = if (truncated) allEntries.take(WebGuestDefaults.MAX_TREE_ITEMS) else allEntries
        val payload =
            buildJsonObject {
                put("id", item.id)
                put("name", item.name)
                put("truncated", truncated)
                put("files", treeEntriesJson(shown))
            }
        WebGuestHttpHelpers.writeJson(output, HttpStatus.OK, payload, keepAlive = keepAlive)
        return keepAlive
    }

    fun handlePreview(
        peerId: String,
        req: ParsedHttpRequest,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        if (!server.currentScope.allowsDownload) {
            writeForbidden(output)
            return false
        }
        val rawId = req.path.removePrefix("/api/preview/").trim('/')
        val fileId = WebGuestHttpHelpers.decodeUrl(rawId)
        val item = server.visibleFilesFor(peerId).firstOrNull { it.id == fileId && !it.isDir }
        if (item == null) {
            writeNotFound(output)
            return false
        }
        if (!WebGuestHttpHelpers.isDocPreview(item.name, isDir = false)) {
            writeUnsupportedPreview(output, item.name, keepAlive)
            return keepAlive
        }
        if (!server.tryClaimOneShot()) {
            writeOneShotGone(output)
            return false
        }
        return renderTextPreview(item, output, keepAlive)
    }

    private fun renderTextPreview(
        item: WebGuestSharedFile,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        var delivered = false
        try {
            val raw = readBoundedPreviewBytes(item.openStream)
            if (raw.any { it == 0.toByte() }) {
                writeUnsupportedPreview(output, item.name, keepAlive)
                return keepAlive
            }
            val truncated = raw.size > MAX_PREVIEW_BYTES
            val slice = if (truncated) raw.copyOf(MAX_PREVIEW_BYTES) else raw
            val responseKeepAlive = keepAlive && !server.config.oneShot
            WebGuestHttpHelpers.writeJson(
                output,
                HttpStatus.OK,
                buildJsonObject {
                    put("kind", "text")
                    put("name", item.name)
                    put("text", slice.toString(StandardCharsets.UTF_8))
                    put("truncated", truncated)
                },
                keepAlive = responseKeepAlive,
            )
            delivered = true
            return responseKeepAlive
        } catch (_: IOException) {
            WebGuestHttpHelpers.writeResponse(
                output,
                HttpStatus.INTERNAL_ERROR,
                "text/plain",
                "Preview Error\n".toByteArray(StandardCharsets.UTF_8),
                keepAlive = false,
            )
            return false
        } finally {
            if (delivered) {
                server.consumeOneShotIfNeeded()
            } else {
                server.releaseOneShotClaim()
            }
        }
    }

    private fun writeUnsupportedPreview(
        output: OutputStream,
        name: String,
        keepAlive: Boolean,
    ) {
        WebGuestHttpHelpers.writeJson(
            output,
            HttpStatus.OK,
            buildJsonObject {
                put("kind", "unsupported")
                put("name", name)
            },
            keepAlive = keepAlive,
        )
    }

    fun handleDownloadZip(
        peerId: String,
        req: ParsedHttpRequest,
        output: OutputStream,
    ) {
        if (!server.currentScope.allowsDownload) {
            writeForbidden(output)
            return
        }
        val rawIds = req.query["ids"].orEmpty().trim()
        val wanted =
            if (rawIds.isEmpty()) null else rawIds.split(',').map { it.trim() }.filter { it.isNotEmpty() }.toSet()
        val items = server.visibleFilesFor(peerId).filter { wanted == null || it.id in wanted }
        val sources = collectZipSources(items)
        if (sources.isEmpty()) {
            writeNotFound(output)
            return
        }
        if (!server.tryClaimOneShot()) {
            writeOneShotGone(output)
            return
        }
        var delivered = false
        try {
            streamZipResponse("teleport-files.zip", sources, output)
            delivered = true
        } finally {
            if (delivered) {
                server.consumeOneShotIfNeeded()
            } else {
                server.releaseOneShotClaim()
            }
        }
    }

    fun handleDownload(
        peerId: String,
        req: ParsedHttpRequest,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        if (!server.currentScope.allowsDownload) {
            writeForbidden(output)
            return false
        }
        val rawId =
            if (req.path.startsWith("/api/download/")) {
                req.path.removePrefix("/api/download/")
            } else {
                req.path.removePrefix("/api/files/")
            }.trim('/')
        val item = server.visibleFilesFor(peerId).firstOrNull { it.id == WebGuestHttpHelpers.decodeUrl(rawId) }
        if (item == null) {
            writeNotFound(output)
            return false
        }
        val inlineReq = req.query["inline"] == "1"
        if (item.isDir) {
            return handleDirectoryDownload(peerId, item, req, inlineReq, output, keepAlive)
        }
        val mime = WebGuestHttpHelpers.guessMimeType(item.name, item.mimeType)
        val isInline = inlineReq && WebGuestHttpHelpers.isSafeInlineMime(mime)
        val responseKeepAlive = keepAlive && !server.config.oneShot
        val spec =
            SingleFileStreamSpec(
                fileId = item.id,
                peerId = peerId,
                fileName = item.name,
                sizeBytes = item.sizeBytes,
                mimeType = mime,
                openStream = item.openStream,
                inline = isInline,
                keepAlive = responseKeepAlive,
            )
        return streamWithOneShotGuard(spec, req.headers, output)
    }

    private fun handleDirectoryDownload(
        peerId: String,
        item: WebGuestSharedFile,
        req: ParsedHttpRequest,
        inlineReq: Boolean,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        val subpath = req.query["subpath"].orEmpty().trim()
        if (subpath.isNotEmpty()) {
            val cleanSub = subpath.replace('\\', '/').trimStart('/')
            val entry = item.treeEntriesProvider?.invoke()?.firstOrNull { it.relPath == cleanSub }
            if (entry == null) {
                writeNotFound(output)
                return false
            }
            val isInline = inlineReq && WebGuestHttpHelpers.isSafeInlineMime(entry.mimeType)
            val responseKeepAlive = keepAlive && !server.config.oneShot
            val spec =
                SingleFileStreamSpec(
                    fileId = item.id,
                    peerId = peerId,
                    fileName = entry.name,
                    sizeBytes = entry.sizeBytes,
                    mimeType = entry.mimeType,
                    openStream = entry.openStream,
                    inline = isInline,
                    keepAlive = responseKeepAlive,
                )
            return streamWithOneShotGuard(spec, req.headers, output)
        }
        val sources = collectZipSources(listOf(item))
        if (sources.isEmpty()) {
            writeNotFound(output)
            return false
        }
        if (!server.tryClaimOneShot()) {
            writeOneShotGone(output)
            return false
        }
        var delivered = false
        try {
            streamZipResponse("${WebGuestHttpHelpers.sanitizeFileName(item.name)}.zip", sources, output)
            delivered = true
        } finally {
            if (delivered) {
                server.consumeOneShotIfNeeded()
            } else {
                server.releaseOneShotClaim()
            }
        }
        return false
    }

    private fun streamWithOneShotGuard(
        spec: SingleFileStreamSpec,
        reqHeaders: Map<String, String>,
        output: OutputStream,
    ): Boolean {
        if (!server.tryClaimOneShot()) {
            writeOneShotGone(output)
            return false
        }
        var delivered = false
        try {
            delivered = streamSingleFile(spec, reqHeaders, output)
            return spec.keepAlive && delivered
        } finally {
            if (delivered) {
                server.consumeOneShotIfNeeded()
            } else {
                server.releaseOneShotClaim()
            }
        }
    }

    private fun streamSingleFile(
        spec: SingleFileStreamSpec,
        reqHeaders: Map<String, String>,
        output: OutputStream,
    ): Boolean {
        val etag = "\"${spec.fileId}-${spec.sizeBytes.toString(HEX_RADIX)}\""
        val range = WebGuestHttpHelpers.parseRange(reqHeaders["range"], reqHeaders["if-range"], etag, spec.sizeBytes)
        val start = range?.first ?: 0L
        val end = range?.last ?: (spec.sizeBytes - 1L).coerceAtLeast(-1L)
        val contentLength = if (spec.sizeBytes <= 0L) 0L else (end - start + 1L)
        val safeName = WebGuestHttpHelpers.sanitizeFileName(spec.fileName)

        writeFileResponseHeaders(spec, safeName, etag, range, contentLength, output)
        server.activeTransfers.incrementAndGet()
        try {
            val sent = copyFileRangeToOutput(spec, safeName, start, contentLength, output)
            if (!spec.inline && sent == contentLength) {
                server.config.onDownloadComplete?.invoke(spec.fileId, spec.peerId, safeName, sent)
            }
            return contentLength == 0L || sent > 0L
        } finally {
            server.activeTransfers.decrementAndGet()
        }
    }

    private fun writeFileResponseHeaders(
        spec: SingleFileStreamSpec,
        safeName: String,
        etag: String,
        range: LongRange?,
        contentLength: Long,
        output: OutputStream,
    ) {
        val status = if (range != null) HttpStatus.PARTIAL_CONTENT else HttpStatus.OK
        val encoded = WebGuestHttpHelpers.encodeUrlSegment(safeName)
        val disp = if (spec.inline) "inline" else "attachment"
        val hdr =
            buildString {
                append("HTTP/1.1 ").append(status).append(' ').append(HttpStatus.reason(status)).append("\r\n")
                append("Content-Type: ").append(spec.mimeType).append("\r\n")
                append("Content-Length: ").append(contentLength).append("\r\n")
                append("Content-Disposition: ").append(disp)
                append("; filename=\"").append(encoded).append("\"; filename*=UTF-8''").append(encoded).append("\r\n")
                append("ETag: ").append(etag).append("\r\n")
                append("Accept-Ranges: bytes\r\n")
                append("X-Content-Type-Options: nosniff\r\n")
                append("Referrer-Policy: no-referrer\r\n")
                if (spec.inline) {
                    append("Cache-Control: private, max-age=300\r\n")
                    append("X-Frame-Options: SAMEORIGIN\r\n")
                }
                if (range != null) {
                    append("Content-Range: bytes ").append(range.first).append('-').append(range.last)
                    append('/').append(spec.sizeBytes).append("\r\n")
                }
                append(if (spec.keepAlive) "Connection: keep-alive\r\n\r\n" else "Connection: close\r\n\r\n")
            }
        output.write(hdr.toByteArray(StandardCharsets.ISO_8859_1))
    }

    private class ProgressTracker(
        var lastAtMs: Long,
        var lastBytes: Long = 0L,
    )

    private fun copyFileRangeToOutput(
        spec: SingleFileStreamSpec,
        safeName: String,
        start: Long,
        contentLength: Long,
        output: OutputStream,
    ): Long {
        if (contentLength <= 0L) {
            output.flush()
            return 0L
        }
        var sent = 0L
        val tracker = ProgressTracker(server.config.clockMs())
        spec.openStream().use { input ->
            skipFully(input, start)
            val buf = ByteArray(WebGuestDefaults.STREAM_BUFFER_BYTES)
            while (sent < contentLength && !server.isClosed()) {
                val toRead = minOf(buf.size.toLong(), contentLength - sent).toInt()
                val n = input.read(buf, 0, toRead)
                if (n <= 0) break
                output.write(buf, 0, n)
                sent += n
                server.touchActivity()
                maybeReportProgress(spec, safeName, sent, contentLength, tracker)
            }
            output.flush()
        }
        return sent
    }

    private fun maybeReportProgress(
        spec: SingleFileStreamSpec,
        safeName: String,
        sent: Long,
        contentLength: Long,
        tracker: ProgressTracker,
    ) {
        if (spec.inline) return
        val now = server.config.clockMs()
        val intervalDue = (now - tracker.lastAtMs) >= WebGuestDefaults.PROGRESS_INTERVAL_MS
        val bytesDue = (sent - tracker.lastBytes) >= WebGuestDefaults.PROGRESS_MIN_BYTES
        if (intervalDue || bytesDue) {
            tracker.lastAtMs = now
            tracker.lastBytes = sent
            server.config.onDownloadProgress?.invoke(
                spec.fileId,
                spec.peerId,
                safeName,
                sent,
                contentLength,
            )
        }
    }

    private fun streamZipResponse(
        zipName: String,
        sources: List<WebGuestZipStreamer.ZipEntrySource>,
        output: OutputStream,
    ) {
        val plan = WebGuestZipStreamer.plan(sources)
        val encoded = WebGuestHttpHelpers.encodeUrlSegment(zipName)
        val hdr =
            buildString {
                append("HTTP/1.1 200 OK\r\n")
                append("Content-Type: application/zip\r\n")
                append("Content-Length: ").append(plan.totalZipBytes).append("\r\n")
                append("Content-Disposition: attachment; filename=\"").append(encoded)
                append("\"; filename*=UTF-8''").append(encoded).append("\r\n")
                append("X-Content-Type-Options: nosniff\r\n")
                append("Referrer-Policy: no-referrer\r\n")
                if (plan.skippedLargeCount > 0) {
                    append("X-Teleport-Zip-Skipped: ").append(plan.skippedLargeCount).append("\r\n")
                }
                append("Connection: close\r\n\r\n")
            }
        output.write(hdr.toByteArray(StandardCharsets.ISO_8859_1))
        server.activeTransfers.incrementAndGet()
        try {
            WebGuestZipStreamer.streamTo(plan, output) { server.touchActivity() }
        } finally {
            server.activeTransfers.decrementAndGet()
        }
    }

    private fun collectZipSources(items: List<WebGuestSharedFile>): List<WebGuestZipStreamer.ZipEntrySource> {
        val out = mutableListOf<WebGuestZipStreamer.ZipEntrySource>()
        for (item in items) {
            val cleanRoot = WebGuestHttpHelpers.sanitizeFileName(item.name)
            if (!item.isDir) {
                out.add(WebGuestZipStreamer.ZipEntrySource(cleanRoot, item.sizeBytes, item.openStream))
            } else {
                for (entry in item.treeEntriesProvider?.invoke().orEmpty()) {
                    val arc = WebGuestHttpHelpers.sanitizeRelPath("$cleanRoot/${entry.relPath}")
                    out.add(WebGuestZipStreamer.ZipEntrySource(arc, entry.sizeBytes, entry.openStream))
                }
            }
        }
        return out
    }

    private fun treeEntriesJson(entries: List<WebGuestTreeEntry>) =
        buildJsonArray {
            for (e in entries) {
                add(
                    buildJsonObject {
                        put("rel_path", e.relPath)
                        put("name", e.name)
                        put("size", e.sizeBytes)
                        put("mime", e.mimeType)
                        put("is_image", e.isImage)
                        put("is_media", e.isMedia)
                    },
                )
            }
        }

    private fun skipFully(
        input: InputStream,
        bytesToSkip: Long,
    ) {
        var remaining = bytesToSkip
        val buf = ByteArray(SKIP_BUFFER_BYTES)
        while (remaining > 0L) {
            val skipped = input.skip(remaining)
            if (skipped > 0L) {
                remaining -= skipped
            } else {
                val n = input.read(buf, 0, minOf(buf.size.toLong(), remaining).toInt())
                if (n <= 0) break
                remaining -= n
            }
        }
    }

    private fun readBoundedPreviewBytes(openStream: () -> InputStream): ByteArray {
        val limit = MAX_PREVIEW_BYTES + 1
        val out = ByteArrayOutputStream()
        openStream().use { input ->
            val buf = ByteArray(SKIP_BUFFER_BYTES)
            while (out.size() < limit) {
                val want = minOf(buf.size, limit - out.size())
                val n = input.read(buf, 0, want)
                if (n <= 0) break
                out.write(buf, 0, n)
            }
        }
        return out.toByteArray()
    }

    private fun writeOneShotGone(output: OutputStream) {
        WebGuestHttpHelpers.writeJson(
            output,
            HttpStatus.GONE,
            buildJsonObject {
                put("ok", false)
                put("error", "Phiên chỉ dùng 1 lượt đã kết thúc hoặc đang thực hiện.")
            },
            keepAlive = false,
        )
    }

    private fun writeForbidden(output: OutputStream) {
        WebGuestHttpHelpers.writeResponse(
            output,
            HttpStatus.FORBIDDEN,
            "text/plain",
            "Forbidden\n".toByteArray(StandardCharsets.UTF_8),
            keepAlive = false,
        )
    }

    private fun writeNotFound(output: OutputStream) {
        WebGuestHttpHelpers.writeResponse(
            output,
            HttpStatus.NOT_FOUND,
            "text/plain",
            "Not Found\n".toByteArray(StandardCharsets.UTF_8),
            keepAlive = false,
        )
    }

    companion object {
        private const val HEX_RADIX = 16
        private const val SKIP_BUFFER_BYTES = 8192
        private const val MAX_PREVIEW_BYTES = 256 * 1024
    }
}
