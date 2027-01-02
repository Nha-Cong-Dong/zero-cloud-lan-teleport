package io.github.tungkernel.teleport.net

import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.InputStream
import java.io.OutputStream
import java.net.Socket
import java.nio.charset.StandardCharsets
import java.util.Locale

/** Bộ xử lý định tuyến công khai, xác thực, tài nguyên tĩnh và JSON API cho [WebGuestServer]. */
internal class WebGuestPublicHandlers(
    private val server: WebGuestServer,
    private val assets: WebGuestAssets,
    private val authGuard: WebGuestAuthGuard,
    private val fileHandlers: WebGuestFileHandlers,
    private val uploadHandlers: WebGuestUploadHandlers,
) {
    fun tryHandlePublicRoute(
        clientIp: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean? {
        val corsOrStatic = tryHandleCorsOrStatic(req, output, keepAlive)
        if (corsOrStatic != null) return corsOrStatic
        if (server.isSessionExpiredOrConsumed()) {
            WebGuestHttpHelpers.writeJson(
                output,
                HttpStatus.GONE,
                buildJsonObject {
                    put("ok", false)
                    put("error", "Phiên chia sẻ đã kết thúc.")
                },
                keepAlive = false,
            )
            return false
        }
        return tryHandleAuthOrEntry(clientIp, req, input, output, keepAlive)
    }

    private fun tryHandleCorsOrStatic(
        req: ParsedHttpRequest,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean? {
        if (req.method == "OPTIONS") {
            WebGuestHttpHelpers.writeResponse(
                output,
                HttpStatus.OK,
                "text/plain",
                ByteArray(0),
                keepAlive = keepAlive,
                extraHeaders = mapOf("Allow" to "GET, POST, DELETE, OPTIONS"),
            )
            return keepAlive
        }
        if (req.method != "GET") return null
        val staticRes = WebGuestAssets.STATIC_ROUTES[req.path]
        if (staticRes != null && staticRes.isPublic) {
            return serveStaticAsset(staticRes, req.headers, output, keepAlive)
        }
        if (req.path == "/bricolage.ttf") {
            return serveFont(req.headers, output, keepAlive)
        }
        return null
    }

    private fun tryHandleAuthOrEntry(
        clientIp: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean? =
        when {
            req.method == "POST" && req.path == "/api/auth" -> {
                handlePostAuth(clientIp, req, input, output)
                false
            }
            req.method == "GET" && req.path.startsWith("/g/") -> {
                handleLegacyTokenPath(clientIp, req, output)
                false
            }
            req.method == "GET" && (req.path == "/" || req.path == "/index.html") -> {
                handleRootPage(clientIp, req, output, keepAlive)
            }
            else -> null
        }

    fun serveStaticAsset(
        res: WebGuestAssets.StaticResource,
        headers: Map<String, String>,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        val raw = assets.loadBytes(res.resourceName)
        if (raw == null) {
            writeNotFound(output)
            return false
        }
        val cacheCtrl = if (res.isPublic) "public, max-age=3600" else "private, max-age=300"
        val etag = assets.etagFor(res.resourceName, raw)
        if (headers["if-none-match"]?.trim() == etag) {
            WebGuestHttpHelpers.writeResponse(
                output = output,
                status = HttpStatus.NOT_MODIFIED,
                contentType = res.contentType,
                body = ByteArray(0),
                keepAlive = keepAlive,
                extraHeaders = mapOf("Cache-Control" to cacheCtrl, "ETag" to etag, "Vary" to "Accept-Encoding"),
            )
            return keepAlive
        }
        val wantsGzip = res.compressible && headers["accept-encoding"].orEmpty().lowercase(Locale.US).contains("gzip")
        val body = if (wantsGzip) assets.gzipFor(res.resourceName, raw) else raw
        val extra = LinkedHashMap<String, String>()
        extra["Cache-Control"] = cacheCtrl
        extra["ETag"] = etag
        extra["Vary"] = "Accept-Encoding"
        if (wantsGzip) extra["Content-Encoding"] = "gzip"
        WebGuestHttpHelpers.writeResponse(output, HttpStatus.OK, res.contentType, body, keepAlive, extra)
        return keepAlive
    }

    private fun serveFont(
        headers: Map<String, String>,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        val bytes = server.config.fontBytesProvider()
        if (bytes == null || bytes.isEmpty()) {
            writeNotFound(output)
            return false
        }
        val etag = assets.etagFor("bricolage.ttf", bytes)
        if (headers["if-none-match"]?.trim() == etag) {
            WebGuestHttpHelpers.writeResponse(
                output,
                HttpStatus.NOT_MODIFIED,
                "font/ttf",
                ByteArray(0),
                keepAlive = keepAlive,
                extraHeaders = mapOf("Cache-Control" to "public, max-age=86400", "ETag" to etag),
            )
            return keepAlive
        }
        WebGuestHttpHelpers.writeResponse(
            output,
            HttpStatus.OK,
            "font/ttf",
            bytes,
            keepAlive = keepAlive,
            extraHeaders = mapOf("Cache-Control" to "public, max-age=86400", "ETag" to etag),
        )
        return keepAlive
    }

    private fun handleLegacyTokenPath(
        clientIp: String,
        req: ParsedHttpRequest,
        output: OutputStream,
    ) {
        val lockedSec = authGuard.isIpLocked(clientIp)
        if (lockedSec > 0L) {
            WebGuestHttpHelpers.writeResponse(
                output,
                HttpStatus.TOO_MANY_REQUESTS,
                "text/plain; charset=utf-8",
                "Too Many Requests\n".toByteArray(StandardCharsets.UTF_8),
                extraHeaders = mapOf("Retry-After" to lockedSec.toString()),
            )
            return
        }
        val candidate = req.path.removePrefix("/g/").trim('/')
        if (!authGuard.tokenMatches(candidate)) {
            val fail = authGuard.recordFailure(clientIp)
            val extra =
                if (fail.statusCode == HttpStatus.TOO_MANY_REQUESTS) {
                    mapOf("Retry-After" to fail.retryAfterSec.coerceAtLeast(1L).toString())
                } else {
                    emptyMap()
                }
            val msg = if (fail.statusCode == HttpStatus.TOO_MANY_REQUESTS) "Too Many Requests\n" else "Forbidden\n"
            WebGuestHttpHelpers.writeResponse(
                output,
                fail.statusCode,
                "text/plain",
                msg.toByteArray(StandardCharsets.UTF_8),
                extraHeaders = extra,
            )
            return
        }
        val peerId = authGuard.resolvePeerId(req.headers)
        WebGuestHttpHelpers.writeResponse(
            output = output,
            status = HttpStatus.FOUND,
            contentType = "text/plain; charset=utf-8",
            body = ByteArray(0),
            extraHeaders = mapOf("Location" to "/?token=${server.token}", "Cache-Control" to "no-store"),
            setCookies = authGuard.authCookies(peerId),
        )
    }

    private fun handleRootPage(
        clientIp: String,
        req: ParsedHttpRequest,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        val authResult = authGuard.verifyRequest(clientIp, req.headers, req.query)
        if (!authResult.ok && authResult.statusCode == HttpStatus.TOO_MANY_REQUESTS) {
            WebGuestHttpHelpers.writeResponse(
                output,
                HttpStatus.TOO_MANY_REQUESTS,
                "text/plain; charset=utf-8",
                "Too Many Requests\n".toByteArray(StandardCharsets.UTF_8),
                keepAlive = false,
                extraHeaders = mapOf("Retry-After" to authResult.retryAfterSec.coerceAtLeast(1L).toString()),
            )
            return false
        }
        val authorized = authResult.ok
        val resourceName = if (authorized) "guest.html" else "pin.html"
        val htmlText = assets.loadText(resourceName)
        if (htmlText.isEmpty()) {
            WebGuestHttpHelpers.writeResponse(
                output,
                HttpStatus.INTERNAL_ERROR,
                "text/plain; charset=utf-8",
                "Missing web asset $resourceName\n".toByteArray(StandardCharsets.UTF_8),
                keepAlive = false,
            )
            return false
        }
        val rawBody = assets.injectAppearance(htmlText, server.currentThemeValue(), server.currentAccentValue())
        val wantsGzip = req.headers["accept-encoding"].orEmpty().lowercase(Locale.US).contains("gzip")
        val body = if (wantsGzip) WebGuestAssets.compressGzip(rawBody) else rawBody
        val extra = LinkedHashMap<String, String>()
        extra["Cache-Control"] = "no-store"
        extra["Vary"] = "Accept-Encoding"
        if (wantsGzip) extra["Content-Encoding"] = "gzip"
        val cookies =
            if (authorized) {
                val peerId = authGuard.resolvePeerId(req.headers)
                server.ensurePeer(peerId, clientIp, req.headers["user-agent"])
                authGuard.authCookies(peerId)
            } else {
                emptyList()
            }
        WebGuestHttpHelpers.writeResponse(
            output = output,
            status = HttpStatus.OK,
            contentType = "text/html; charset=utf-8",
            body = body,
            keepAlive = keepAlive,
            extraHeaders = extra,
            setCookies = cookies,
        )
        return keepAlive
    }

    private fun handlePostAuth(
        clientIp: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
    ) {
        val contentLen = req.headers["content-length"]?.toIntOrNull() ?: 0
        if (contentLen <= 0 || contentLen > WebGuestDefaults.MAX_AUTH_BODY_BYTES) {
            WebGuestHttpHelpers.writeJson(
                output,
                HttpStatus.BAD_REQUEST,
                buildJsonObject {
                    put("ok", false)
                    put("error", "Yêu cầu xác thực không hợp lệ.")
                },
            )
            return
        }
        val rawBytes = WebGuestHttpHelpers.readExactBody(input, contentLen) ?: return
        val rawText = rawBytes.toString(StandardCharsets.UTF_8).trim()
        val pinCandidate = WebGuestHttpHelpers.toJsonStringField(rawText, "pin") ?: rawText
        val result = authGuard.verifyPin(clientIp, pinCandidate)
        if (result.ok) {
            val peerId = authGuard.resolvePeerId(req.headers)
            server.ensurePeer(peerId, clientIp, req.headers["user-agent"])
            WebGuestHttpHelpers.writeJson(
                output = output,
                status = HttpStatus.OK,
                payload = buildJsonObject { put("ok", true) },
                extraHeaders = mapOf("Cache-Control" to "no-store"),
                setCookies = authGuard.authCookies(peerId),
            )
            return
        }
        val extra =
            if (result.retryAfterSec > 0L) {
                mapOf("Retry-After" to result.retryAfterSec.toString())
            } else {
                emptyMap()
            }
        val msg =
            if (result.statusCode == HttpStatus.TOO_MANY_REQUESTS) {
                "Nhập sai mã quá nhiều lần. Vui lòng thử lại sau."
            } else {
                "Mã PIN không chính xác."
            }
        WebGuestHttpHelpers.writeJson(
            output = output,
            status = result.statusCode,
            payload =
                buildJsonObject {
                    put("ok", false)
                    put("error", msg)
                    if (result.retryAfterSec > 0L) {
                        put("retry_after", result.retryAfterSec)
                    } else {
                        put("remaining_attempts", result.remainingAttempts)
                    }
                },
            extraHeaders = extra,
        )
    }

    fun handleGuestExtend(
        clientIp: String,
        input: InputStream,
        req: ParsedHttpRequest,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        drainSmallBody(input, req.headers["content-length"]?.toIntOrNull() ?: 0)
        val rem = server.remainingSeconds()
        if (rem == null || rem > WebGuestDefaults.EXTEND_MIN_REMAINING_SEC) {
            val msg =
                if (rem == null) {
                    "Phiên này không đặt giới hạn tự tắt."
                } else {
                    "Chỉ có thể gia hạn khi phiên còn dưới 5 phút."
                }
            WebGuestHttpHelpers.writeJson(
                output,
                HttpStatus.BAD_REQUEST,
                buildJsonObject {
                    put("ok", false)
                    put("error", msg)
                },
                keepAlive = keepAlive,
            )
            return
        }
        val retryAfter = authGuard.checkExtendRateLimit(clientIp)
        if (retryAfter > 0L) {
            WebGuestHttpHelpers.writeJson(
                output,
                HttpStatus.TOO_MANY_REQUESTS,
                buildJsonObject {
                    put("ok", false)
                    put("error", "Vui lòng đợi một lát trước khi gia hạn tiếp.")
                    put("retry_after", retryAfter)
                },
                extraHeaders = mapOf("Retry-After" to retryAfter.toString()),
            )
            return
        }
        WebGuestHttpHelpers.writeJson(
            output,
            HttpStatus.OK,
            server.extendSessionByHost(WebGuestDefaults.EXTEND_EXTRA_SEC),
            keepAlive = keepAlive,
        )
    }

    fun handlePostText(
        clientIp: String,
        peerId: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        if (!authGuard.checkTextRateLimit(clientIp)) {
            WebGuestHttpHelpers.writeJson(
                output,
                HttpStatus.TOO_MANY_REQUESTS,
                buildJsonObject {
                    put("ok", false)
                    put("error", "Bạn gửi tin nhắn quá nhanh, vui lòng đợi vài giây.")
                },
            )
            return
        }
        val text = readValidTextPayload(req, input, output, keepAlive) ?: return
        val item = server.recordGuestText(peerId, text)
        WebGuestHttpHelpers.writeJson(
            output,
            HttpStatus.OK,
            buildJsonObject {
                put("ok", true)
                put("item", WebGuestHttpHelpers.textItemJson(item))
            },
            keepAlive = keepAlive,
        )
    }

    private fun readValidTextPayload(
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ): String? {
        val contentLen = req.headers["content-length"]?.toIntOrNull() ?: 0
        if (contentLen <= 0 || contentLen > WebGuestDefaults.MAX_JSON_BODY_BYTES) {
            WebGuestHttpHelpers.writeJson(
                output,
                HttpStatus.BAD_REQUEST,
                buildJsonObject {
                    put("ok", false)
                    put("error", "Nội dung tin nhắn không hợp lệ.")
                },
                keepAlive = keepAlive,
            )
            return null
        }
        val raw = WebGuestHttpHelpers.readExactBody(input, contentLen)?.toString(StandardCharsets.UTF_8) ?: return null
        val text = (WebGuestHttpHelpers.toJsonStringField(raw, "text") ?: raw).trim()
        if (text.isEmpty() || text.toByteArray(StandardCharsets.UTF_8).size > WebGuestDefaults.MAX_TEXT_BYTES) {
            WebGuestHttpHelpers.writeJson(
                output,
                HttpStatus.PAYLOAD_TOO_LARGE,
                buildJsonObject {
                    put("ok", false)
                    put("error", "Tin nhắn trống hoặc vượt quá 64 KiB.")
                },
                keepAlive = keepAlive,
            )
            return null
        }
        return text
    }

    fun handlePeerRegister(
        clientIp: String,
        peerId: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        val contentLen = req.headers["content-length"]?.toIntOrNull() ?: 0
        val bytes =
            if (contentLen in 1..WebGuestDefaults.MAX_JSON_BODY_BYTES) {
                WebGuestHttpHelpers.readExactBody(input, contentLen)
            } else {
                ByteArray(0)
            } ?: return
        val wanted = WebGuestHttpHelpers.toJsonStringField(bytes.toString(StandardCharsets.UTF_8), "name").orEmpty()
        val safeName = WebGuestHttpHelpers.sanitizePeerName(wanted)
        server.updatePeerName(peerId, clientIp, safeName)
        WebGuestHttpHelpers.writeJson(
            output,
            HttpStatus.OK,
            buildJsonObject {
                put("ok", true)
                put("peer_id", peerId)
                put("name", safeName)
            },
            keepAlive = keepAlive,
        )
    }

    private fun drainSmallBody(
        input: InputStream,
        contentLen: Int,
    ) {
        if (contentLen in 1..WebGuestDefaults.MAX_JSON_BODY_BYTES) {
            WebGuestHttpHelpers.readExactBody(input, contentLen)
        }
    }

    suspend fun handleAuthorizedGet(
        socket: Socket,
        clientIp: String,
        peerId: String,
        req: ParsedHttpRequest,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        val staticRes = WebGuestAssets.STATIC_ROUTES[req.path]
        if (staticRes != null) {
            return serveStaticAsset(staticRes, req.headers, output, keepAlive)
        }
        return when {
            req.path == "/api/info" -> {
                WebGuestHttpHelpers.writeJson(output, HttpStatus.OK, buildInfoJson(peerId), keepAlive = keepAlive)
                keepAlive
            }
            req.path == "/api/texts" -> {
                val payload =
                    buildJsonObject {
                        put("texts", WebGuestHttpHelpers.textsJsonArray(server.visibleTextsFor(peerId)))
                    }
                WebGuestHttpHelpers.writeJson(output, HttpStatus.OK, payload, keepAlive = keepAlive)
                keepAlive
            }
            req.path == "/api/events" -> {
                server.handleSseStream(socket, clientIp, peerId, output)
                false
            }
            req.path == "/api/upload/status" -> {
                uploadHandlers.handleResumableStatus(peerId, req, output, keepAlive)
            }
            req.path == "/api/download-zip" -> {
                fileHandlers.handleDownloadZip(peerId, req, output)
                false
            }
            req.path.startsWith("/api/shared/") && req.path.endsWith("/tree") -> {
                fileHandlers.handleSharedTree(peerId, req, output, keepAlive)
            }
            req.path.startsWith("/api/preview/") -> {
                fileHandlers.handlePreview(peerId, req, output, keepAlive)
            }
            req.path.startsWith("/api/download/") || req.path.startsWith("/api/files/") -> {
                fileHandlers.handleDownload(peerId, req, output, keepAlive)
            }
            else -> {
                writeNotFound(output)
                false
            }
        }
    }

    suspend fun handleAuthorizedPost(
        clientIp: String,
        peerId: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        if (req.path in UPLOAD_AND_TEXT_PATHS && !server.currentScope.allowsUpload) {
            WebGuestHttpHelpers.writeResponse(
                output,
                HttpStatus.FORBIDDEN,
                "text/plain",
                "Forbidden\n".toByteArray(StandardCharsets.UTF_8),
            )
            return
        }
        when (req.path) {
            "/api/session/extend" -> handleGuestExtend(clientIp, input, req, output, keepAlive)
            "/api/text" -> handlePostText(clientIp, peerId, req, input, output, keepAlive)
            "/api/peers/register" -> handlePeerRegister(clientIp, peerId, req, input, output, keepAlive)
            "/api/upload" -> uploadHandlers.handleSingleUpload(peerId, req, input, output)
            "/api/upload/init" -> uploadHandlers.handleResumableInit(peerId, req, input, output, keepAlive)
            "/api/upload/chunk" -> uploadHandlers.handleResumableChunk(peerId, req, input, output, keepAlive)
            "/api/upload/finish" -> uploadHandlers.handleResumableFinish(peerId, req, input, output, keepAlive)
            "/api/upload/cancel" -> uploadHandlers.handleResumableCancel(peerId, req, input, output)
            else ->
                WebGuestHttpHelpers.writeJson(
                    output,
                    HttpStatus.FORBIDDEN,
                    buildJsonObject {
                        put("ok", false)
                        put("error", "Tính năng chuyển tiếp giữa các trình duyệt không bật trên thiết bị này.")
                    },
                )
        }
    }

    fun buildInfoJson(peerId: String): JsonObject {
        val rem = server.remainingSeconds()
        val exp = server.expiresAtEpochMs()
        return buildJsonObject {
            put("session_id", server.sessionId)
            put("hub_enabled", false)
            put("device_name", server.config.deviceName)
            put("device", server.config.deviceName)
            put("allow_upload", server.currentScope.allowsUpload)
            put("files", WebGuestHttpHelpers.filesJsonArray(server.visibleFilesFor(peerId)))
            put("scope", server.currentScope.wireValue)
            put("one_shot", server.config.oneShot)
            put("auto_accept", server.isAutoAcceptEnabled())
            put("inactivity_timeout", server.currentTimeoutSecValue())
            put("expires_at", exp?.let { JsonPrimitive(it / SEC_DIVISOR) } ?: JsonNull)
            put("remaining", rem?.let { JsonPrimitive(it) } ?: JsonNull)
            put("texts", WebGuestHttpHelpers.textsJsonArray(server.visibleTextsFor(peerId)))
            put("theme", server.currentThemeValue())
            put("accent", server.currentAccentValue())
            put("peer_id", peerId)
            put("peer_name", server.peerDisplayName(peerId))
            put("peers", buildJsonArray {})
            put("resumable_threshold", WebGuestDefaults.RESUMABLE_THRESHOLD_BYTES)
            put("resumable_chunk_size", WebGuestDefaults.RESUMABLE_CHUNK_BYTES)
        }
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
        private const val SEC_DIVISOR = 1000.0
        private val UPLOAD_AND_TEXT_PATHS: Set<String> =
            setOf(
                "/api/upload",
                "/api/upload/init",
                "/api/upload/chunk",
                "/api/upload/finish",
                "/api/upload/cancel",
                "/api/text",
            )
    }
}
