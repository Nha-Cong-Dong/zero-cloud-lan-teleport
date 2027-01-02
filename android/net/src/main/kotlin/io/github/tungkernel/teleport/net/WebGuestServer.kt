package io.github.tungkernel.teleport.net

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.nio.charset.StandardCharsets
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Semaphore
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

/**
 * Máy chủ HTTP/1.1 nội bộ đầy đủ cho tính năng Chia sẻ qua web trên Android (`protocol.md §10`).
 *
 * Phục vụ cùng bộ giao diện Web với Desktop (đồng bộ qua `tools/web_design_sync.py`), hỗ trợ
 * 4 chế độ quyền, 1 lượt, PIN/Cookie HttpOnly, khóa brute-force, SSE, Range/206, ZIP stream,
 * nhắn tin 2 chiều, duyệt cây thư mục và upload phân mảnh nối tiếp.
 */
class WebGuestServer(
    internal val config: WebGuestServerConfig,
) {
    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private val clientSlots = Semaphore(MAX_CONCURRENT_CLIENTS)
    private val assets = WebGuestAssets()
    private val authGuard = WebGuestAuthGuard(config.token, config.pin, config.clockMs)
    private val uploadStagingDir: File =
        config.stagingDir ?: File(System.getProperty("java.io.tmpdir"), "zcl_wg_${System.nanoTime()}")
    internal val uploadManager =
        WebGuestUploadManager(
            stagingDir = uploadStagingDir,
            maxUploadBytes = config.maxUploadBytes,
            hasEnoughSpace = config.hasEnoughSpace,
            clockMs = config.clockMs,
        )
    private val fileHandlers = WebGuestFileHandlers(this)
    private val uploadHandlers = WebGuestUploadHandlers(this)
    private val publicHandlers = WebGuestPublicHandlers(this, assets, authGuard, fileHandlers, uploadHandlers)

    internal val sessionId: String = WebGuestServerConfig.generateSessionId()
    private val closed = AtomicBoolean(false)
    private val consumed = AtomicBoolean(false)
    private val oneShotClaimed = AtomicBoolean(false)
    internal val activeTransfers = AtomicInteger(0)
    private val textSeq = AtomicInteger(0)
    private val texts = CopyOnWriteArrayList<WebGuestTextItem>()
    private val peers = ConcurrentHashMap<String, PeerRecord>()
    private val sseClients = CopyOnWriteArrayList<SseClient>()
    private val activeSockets = ConcurrentHashMap.newKeySet<Socket>()

    @Volatile
    private var serverSocket: ServerSocket? = null

    @Volatile
    private var acceptJob: Job? = null

    @Volatile
    private var watchdogJob: Job? = null

    @Volatile
    private var currentTheme: String =
        if (config.theme in WebGuestDefaults.ALLOWED_THEMES) config.theme else "system"

    @Volatile
    private var currentAccent: String =
        if (config.accent in WebGuestDefaults.ALLOWED_ACCENTS) config.accent else WebGuestDefaults.DEFAULT_ACCENT

    @Volatile
    private var currentAutoAccept: Boolean = config.autoAccept

    @Volatile
    private var currentTimeoutSec: Long = config.inactivityTimeoutSec

    @Volatile
    private var lastActivityMs: Long = config.clockMs()

    @Volatile
    private var warningSent: Boolean = false

    @Volatile
    private var hardExpiresAtMs: Long = config.expiresAtMs

    private data class PeerRecord(
        val id: String,
        val name: String,
        val ip: String,
        val sseCount: Int,
    )

    private class SseClient(
        val peerId: String,
        val socket: Socket,
        val output: OutputStream,
    ) {
        val writeLock = Any()
    }

    val boundPort: Int
        get() = serverSocket?.localPort ?: 0

    val token: String
        get() = config.token

    val pin: String
        get() = config.pin

    val currentScope: WebGuestScope
        get() = config.effectiveScope

    internal fun isClosed(): Boolean = closed.get()

    internal fun isAutoAcceptEnabled(): Boolean = currentAutoAccept

    internal fun currentThemeValue(): String = currentTheme

    internal fun currentAccentValue(): String = currentAccent

    internal fun currentTimeoutSecValue(): Long = currentTimeoutSec

    internal fun peerDisplayName(peerId: String): String = peers[peerId]?.name ?: "Trình duyệt"

    /** Mở cổng lắng nghe TCP (ưu tiên cổng cấu hình, fallback cổng ngẫu nhiên nếu bận). */
    fun start(): Int {
        check(serverSocket == null) { "WebGuestServer đã khởi động" }
        val bindAddr = InetAddress.getByName(config.hostAddress)
        val socket =
            try {
                ServerSocket(config.port, LISTEN_BACKLOG, bindAddr)
            } catch (e: IOException) {
                if (config.port != 0 && config.fallbackRandomPort) {
                    ServerSocket(0, LISTEN_BACKLOG, bindAddr)
                } else {
                    throw e
                }
            }
        serverSocket = socket
        lastActivityMs = config.clockMs()
        acceptJob = scope.launch { acceptLoop(socket) }
        watchdogJob = scope.launch { watchdogLoop() }
        return socket.localPort
    }

    /** Đóng cổng lắng nghe, thông báo các trình duyệt và giải phóng tài nguyên. */
    fun stop(reason: String = "closed") {
        if (!closed.compareAndSet(false, true)) return
        broadcastEvent("session_expired", buildJsonObject { put("reason", reason) })
        val sock = serverSocket
        serverSocket = null
        acceptJob?.cancel()
        watchdogJob?.cancel()
        runCatching { sock?.close() }
        sseClients.forEach { runCatching { it.socket.close() } }
        sseClients.clear()
        activeSockets.forEach { runCatching { it.close() } }
        activeSockets.clear()
        uploadManager.cleanupAll()
        if (config.stagingDir == null) runCatching { uploadStagingDir.deleteRecursively() }
        scope.cancel()
    }

    fun remainingSeconds(): Long? {
        val now = config.clockMs()
        val byHard =
            if (hardExpiresAtMs < Long.MAX_VALUE) {
                ((hardExpiresAtMs - now) / MS_PER_SEC).coerceAtLeast(0L)
            } else {
                null
            }
        val byIdle =
            if (currentTimeoutSec > 0L) {
                (currentTimeoutSec - (now - lastActivityMs) / MS_PER_SEC).coerceAtLeast(0L)
            } else {
                null
            }
        return when {
            byHard != null && byIdle != null -> minOf(byHard, byIdle)
            byHard != null -> byHard
            else -> byIdle
        }
    }

    fun expiresAtEpochMs(): Long? {
        val rem = remainingSeconds() ?: return null
        return config.clockMs() + rem * MS_PER_SEC
    }

    fun notifyFilesUpdated() {
        for (client in sseClients) {
            val payload =
                buildJsonObject {
                    put("files", WebGuestHttpHelpers.filesJsonArray(visibleFilesFor(client.peerId)))
                }
            sendSseToClient(client, "files_updated", payload)
        }
    }

    fun pushText(
        text: String,
        peerId: String? = null,
    ): WebGuestTextItem {
        val clean = text.trim()
        require(clean.isNotEmpty()) { "Văn bản không được rỗng" }
        require(clean.toByteArray(StandardCharsets.UTF_8).size <= WebGuestDefaults.MAX_TEXT_BYTES) {
            "Văn bản vượt quá giới hạn 64 KiB"
        }
        val item =
            WebGuestTextItem(
                id = textSeq.incrementAndGet(),
                sender = "host",
                text = clean,
                timestampMs = config.clockMs(),
                peerId = peerId?.takeIf { it.isNotBlank() },
            )
        appendText(item)
        val payload = buildJsonObject { put("item", WebGuestHttpHelpers.textItemJson(item)) }
        if (item.peerId == null) {
            broadcastEvent("text_message", payload)
        } else {
            sseClients.filter { it.peerId == item.peerId }.forEach { sendSseToClient(it, "text_message", payload) }
        }
        touchActivity()
        return item
    }

    fun setAppearance(
        theme: String,
        accent: String,
    ) {
        val nextTheme = if (theme in WebGuestDefaults.ALLOWED_THEMES) theme else "system"
        val nextAccent = if (accent in WebGuestDefaults.ALLOWED_ACCENTS) accent else WebGuestDefaults.DEFAULT_ACCENT
        if (nextTheme == currentTheme && nextAccent == currentAccent) return
        currentTheme = nextTheme
        currentAccent = nextAccent
        broadcastEvent(
            "appearance",
            buildJsonObject {
                put("theme", currentTheme)
                put("accent", currentAccent)
            },
        )
    }

    fun setAutoAccept(enabled: Boolean) {
        currentAutoAccept = enabled
        broadcastEvent("auto_accept", buildJsonObject { put("auto_accept", enabled) })
    }

    fun setInactivityTimeoutSec(seconds: Long) {
        currentTimeoutSec = seconds.coerceAtLeast(0L)
        if (seconds <= 0L) hardExpiresAtMs = Long.MAX_VALUE
        lastActivityMs = config.clockMs()
        warningSent = false
        broadcastSessionExtended()
    }

    fun extendSessionByHost(extraSec: Long = WebGuestDefaults.EXTEND_EXTRA_SEC): JsonObject {
        val rem = remainingSeconds() ?: 0L
        val nextTotal = (rem + extraSec.coerceAtLeast(MIN_EXTEND_SEC)).coerceAtMost(WebGuestDefaults.MAX_TIMEOUT_SEC)
        lastActivityMs = config.clockMs()
        if (currentTimeoutSec > 0L) currentTimeoutSec = nextTotal
        if (hardExpiresAtMs < Long.MAX_VALUE) hardExpiresAtMs = config.clockMs() + nextTotal * MS_PER_SEC
        warningSent = false
        return broadcastSessionExtended()
    }

    fun resolveUploadRequest(
        uploadId: String,
        accept: Boolean,
    ): Boolean = uploadManager.resolveApproval(uploadId, accept)

    fun cancelUpload(uploadId: String): Boolean {
        val removed = uploadManager.cancelUpload(uploadId) ?: return false
        config.onUploadAborted?.invoke(removed.uploadId, removed.peerId, removed.relPath)
        return true
    }

    fun listPeers(): List<WebGuestPeerInfo> =
        peers.values.map { WebGuestPeerInfo(it.id, it.name, it.ip, it.sseCount > 0) }

    internal fun visibleFilesFor(peerId: String): List<WebGuestSharedFile> {
        if (!currentScope.allowsDownload) return emptyList()
        return config.sharedFilesProvider().filter { it.peerId == null || it.peerId == peerId }
    }

    internal fun touchActivity() {
        lastActivityMs = config.clockMs()
        warningSent = false
    }

    internal fun tryClaimOneShot(): Boolean {
        if (!config.oneShot) return true
        if (consumed.get()) return false
        return oneShotClaimed.compareAndSet(false, true)
    }

    internal fun releaseOneShotClaim() {
        if (config.oneShot && !consumed.get()) {
            oneShotClaimed.set(false)
        }
    }

    internal fun consumeOneShotIfNeeded() {
        if (config.oneShot && consumed.compareAndSet(false, true)) {
            oneShotClaimed.set(true)
            scope.launch {
                delay(WebGuestDefaults.ONE_SHOT_CLOSE_DELAY_MS)
                config.onSessionExpired?.invoke("one_shot")
                stop(reason = "one_shot")
            }
        }
    }

    private suspend fun acceptLoop(server: ServerSocket) {
        while (scope.isActive && !closed.get()) {
            val socket = acceptNextSocket(server) ?: break
            dispatchAcceptedSocket(socket)
        }
    }

    private fun acceptNextSocket(server: ServerSocket): Socket? {
        while (!closed.get()) {
            try {
                return server.accept()
            } catch (_: SocketException) {
                return null
            } catch (_: Exception) {
                if (closed.get()) return null
            }
        }
        return null
    }

    private fun dispatchAcceptedSocket(socket: Socket) {
        if (!clientSlots.tryAcquire()) {
            runCatching { socket.close() }
            return
        }
        activeSockets.add(socket)
        scope.launch {
            try {
                handleConnection(socket)
            } finally {
                activeSockets.remove(socket)
                runCatching { socket.close() }
                clientSlots.release()
            }
        }
    }

    private suspend fun watchdogLoop() {
        while (scope.isActive && !closed.get()) {
            delay(WebGuestDefaults.WATCHDOG_STEP_MS)
            if (!checkWatchdogTick()) break
        }
    }

    private fun checkWatchdogTick(): Boolean {
        uploadManager.cleanupExpired()
        if (activeTransfers.get() > 0) {
            touchActivity()
            return true
        }
        val rem = remainingSeconds() ?: return true
        if (rem <= 0L) {
            config.onSessionExpired?.invoke("timeout")
            stop(reason = "timeout")
            return false
        }
        if (rem <= WebGuestDefaults.SESSION_WARNING_SEC && !warningSent) {
            warningSent = true
            broadcastEvent(
                "session_warning",
                buildJsonObject {
                    put("remaining", rem)
                    expiresAtEpochMs()?.let { put("expires_at", it / SEC_DIVISOR) }
                },
            )
        } else if (rem > WebGuestDefaults.SESSION_WARNING_SEC) {
            warningSent = false
        }
        return true
    }

    private suspend fun handleConnection(socket: Socket) {
        if (!WebGuestAuthGuard.isAllowedLanAddress(socket.inetAddress)) {
            rejectNonLanClient(socket)
            return
        }
        val clientIp = socket.inetAddress?.hostAddress ?: "127.0.0.1"
        val input = BufferedInputStream(socket.getInputStream(), WebGuestDefaults.STREAM_BUFFER_BYTES)
        val output = BufferedOutputStream(socket.getOutputStream(), WebGuestDefaults.STREAM_BUFFER_BYTES)

        var reqIdx = 0
        var active = true
        while (active && reqIdx < WebGuestDefaults.KEEP_ALIVE_MAX_REQUESTS && !closed.get() && !socket.isClosed) {
            active = processSingleRequest(socket, clientIp, reqIdx, input, output)
            reqIdx++
        }
    }

    private suspend fun processSingleRequest(
        socket: Socket,
        clientIp: String,
        reqIdx: Int,
        input: InputStream,
        output: OutputStream,
    ): Boolean {
        socket.soTimeout = if (reqIdx == 0) INITIAL_SOCKET_TIMEOUT_MS else WebGuestDefaults.KEEP_ALIVE_TIMEOUT_MS
        val req = readNextRequest(input, output) ?: return false
        touchActivity()
        val keepAlive = shouldKeepAlive(req, reqIdx)
        val canContinue = dispatchRequest(socket, clientIp, req, input, output, keepAlive)
        return keepAlive && canContinue && !consumed.get() && !closed.get()
    }

    private fun readNextRequest(
        input: InputStream,
        output: OutputStream,
    ): ParsedHttpRequest? =
        try {
            WebGuestHttpHelpers.readRequest(input)
        } catch (_: HeaderLimitExceededException) {
            WebGuestHttpHelpers.writeResponse(
                output,
                HttpStatus.HEADERS_TOO_LARGE,
                "text/plain",
                "Too Many Headers\n".toByteArray(StandardCharsets.UTF_8),
            )
            null
        } catch (_: IOException) {
            null
        }

    private fun rejectNonLanClient(socket: Socket) {
        runCatching {
            val out = BufferedOutputStream(socket.getOutputStream())
            WebGuestHttpHelpers.writeResponse(
                out,
                HttpStatus.FORBIDDEN,
                "text/plain; charset=utf-8",
                "Chỉ cho phép kết nối trong mạng nội bộ.\n".toByteArray(StandardCharsets.UTF_8),
            )
        }
    }

    private fun shouldKeepAlive(
        req: ParsedHttpRequest,
        reqIdx: Int,
    ): Boolean {
        if (config.oneShot || reqIdx + 1 >= WebGuestDefaults.KEEP_ALIVE_MAX_REQUESTS) return false
        if (req.method != "GET" && req.method != "OPTIONS") return false
        if (req.headers.containsKey("transfer-encoding")) return false
        val rawLen = req.headers["content-length"]
        if (rawLen != null && rawLen.trim() != "0") return false
        val conn = req.headers["connection"].orEmpty().lowercase(Locale.US)
        val clientWants =
            (req.httpVersion == "HTTP/1.1" && !conn.contains("close")) ||
                (req.httpVersion == "HTTP/1.0" && conn.contains("keep-alive"))
        return clientWants && req.path != "/api/events" && req.path != "/api/download-zip"
    }

    private suspend fun dispatchRequest(
        socket: Socket,
        clientIp: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        val publicKeep = publicHandlers.tryHandlePublicRoute(clientIp, req, input, output, keepAlive)
        if (publicKeep != null) return publicKeep
        val authResult = authGuard.verifyRequest(clientIp, req.headers, req.query)
        if (!authResult.ok) {
            val extra =
                if (authResult.statusCode == HttpStatus.TOO_MANY_REQUESTS) {
                    mapOf("Retry-After" to authResult.retryAfterSec.coerceAtLeast(1L).toString())
                } else {
                    emptyMap()
                }
            val msg =
                if (authResult.statusCode == HttpStatus.TOO_MANY_REQUESTS) {
                    "Too Many Requests\n"
                } else {
                    "Forbidden\n"
                }
            WebGuestHttpHelpers.writeResponse(
                output,
                authResult.statusCode,
                "text/plain; charset=utf-8",
                msg.toByteArray(StandardCharsets.UTF_8),
                keepAlive = false,
                extraHeaders = extra,
            )
            return false
        }
        val peerId = authGuard.resolvePeerId(req.headers)
        ensurePeer(peerId, clientIp, req.headers["user-agent"])
        return dispatchAuthorized(socket, clientIp, peerId, req, input, output, keepAlive)
    }

    private suspend fun dispatchAuthorized(
        socket: Socket,
        clientIp: String,
        peerId: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean =
        when (req.method) {
            "GET" -> publicHandlers.handleAuthorizedGet(socket, clientIp, peerId, req, output, keepAlive)
            "POST" -> {
                publicHandlers.handleAuthorizedPost(clientIp, peerId, req, input, output, keepAlive = false)
                false
            }
            "DELETE" -> {
                uploadHandlers.handleAuthorizedDelete(peerId, req, output)
                false
            }
            else -> {
                WebGuestHttpHelpers.writeResponse(
                    output,
                    HttpStatus.METHOD_NOT_ALLOWED,
                    "text/plain",
                    "Method Not Allowed\n".toByteArray(StandardCharsets.UTF_8),
                    keepAlive = false,
                )
                false
            }
        }

    internal fun isSessionExpiredOrConsumed(): Boolean {
        if (consumed.get()) return true
        val rem = remainingSeconds()
        return rem != null && rem <= 0L
    }

    internal suspend fun handleSseStream(
        socket: Socket,
        clientIp: String,
        peerId: String,
        output: OutputStream,
    ) {
        socket.soTimeout = 0
        val hdr =
            "HTTP/1.1 200 OK\r\n" +
                "Content-Type: text/event-stream\r\n" +
                "Cache-Control: no-cache\r\n" +
                "Connection: keep-alive\r\n" +
                "X-Content-Type-Options: nosniff\r\n" +
                "Referrer-Policy: no-referrer\r\n\r\n"
        output.write(hdr.toByteArray(StandardCharsets.ISO_8859_1))
        output.write(
            "event: init\ndata: ${publicHandlers.buildInfoJson(peerId)}\n\n".toByteArray(StandardCharsets.UTF_8),
        )
        output.flush()

        val client = SseClient(peerId, socket, output)
        sseClients.add(client)
        incrementPeerSse(peerId, clientIp, 1)
        try {
            while (scope.isActive && !closed.get() && !socket.isClosed) {
                delay(WebGuestDefaults.SSE_KEEPALIVE_MS)
                synchronized(client.writeLock) {
                    output.write("event: ping\ndata: {}\n\n".toByteArray(StandardCharsets.UTF_8))
                    output.flush()
                }
            }
        } catch (_: Exception) {
            // Trình duyệt đã đóng kết nối SSE.
        } finally {
            sseClients.remove(client)
            incrementPeerSse(peerId, clientIp, -1)
        }
    }

    internal fun recordGuestText(
        peerId: String,
        text: String,
    ): WebGuestTextItem {
        val item =
            WebGuestTextItem(
                id = textSeq.incrementAndGet(),
                sender = "guest",
                text = text,
                timestampMs = config.clockMs(),
                peerId = peerId,
            )
        appendText(item)
        val payload = buildJsonObject { put("item", WebGuestHttpHelpers.textItemJson(item)) }
        sseClients.filter { it.peerId == peerId }.forEach { sendSseToClient(it, "text_message", payload) }
        config.onTextReceived?.invoke(peerId, peerDisplayName(peerId), text)
        return item
    }

    internal fun deleteGuestText(
        textId: Int,
        peerId: String,
    ): Pair<Int, String?> {
        if (!currentScope.allowsUpload) {
            return HttpStatus.FORBIDDEN to "Chế độ hiện tại không cho phép xóa tin nhắn."
        }
        val item =
            texts.firstOrNull { it.id == textId }
                ?: return HttpStatus.NOT_FOUND to "Không tìm thấy tin nhắn."
        if (item.sender == "host" || item.peerId.isNullOrBlank() || item.peerId != peerId) {
            return HttpStatus.FORBIDDEN to "Không có quyền xóa tin nhắn này."
        }
        if (!texts.remove(item)) {
            return HttpStatus.NOT_FOUND to "Không tìm thấy tin nhắn."
        }
        touchActivity()
        val payload = buildJsonObject { put("id", textId) }
        sseClients.filter { it.peerId == peerId }.forEach { sendSseToClient(it, "text_deleted", payload) }
        return HttpStatus.OK to null
    }

    internal fun updatePeerName(
        peerId: String,
        ip: String,
        safeName: String,
    ) {
        peers.compute(peerId) { _, prev -> PeerRecord(peerId, safeName, ip, prev?.sseCount ?: 0) }
        notifyPeersChanged()
    }

    internal fun visibleTextsFor(peerId: String): List<WebGuestTextItem> =
        texts.filter { it.peerId == null || it.peerId == peerId }

    private fun appendText(item: WebGuestTextItem) {
        texts.add(item)
        while (texts.size > WebGuestDefaults.MAX_TEXT_HISTORY) texts.removeAt(0)
    }

    internal fun ensurePeer(
        peerId: String,
        ip: String,
        userAgent: String?,
    ) {
        val name = WebGuestHttpHelpers.guessDeviceNameFromUserAgent(userAgent)
        peers.putIfAbsent(peerId, PeerRecord(peerId, name, ip, 0))
    }

    private fun incrementPeerSse(
        peerId: String,
        ip: String,
        delta: Int,
    ) {
        peers.compute(peerId) { _, prev ->
            PeerRecord(peerId, prev?.name ?: "Trình duyệt", ip, ((prev?.sseCount ?: 0) + delta).coerceAtLeast(0))
        }
        notifyPeersChanged()
    }

    private fun notifyPeersChanged() {
        config.onPeersChanged?.invoke(listPeers())
    }

    private fun broadcastSessionExtended(): JsonObject {
        val rem = remainingSeconds()
        val expMs = expiresAtEpochMs()
        val payload =
            buildJsonObject {
                put("ok", true)
                put("inactivity_timeout", currentTimeoutSec)
                put("expires_at", expMs?.let { JsonPrimitive(it / SEC_DIVISOR) } ?: JsonNull)
                put("remaining", rem?.let { JsonPrimitive(it) } ?: JsonNull)
            }
        broadcastEvent("session_extended", payload)
        config.onSessionExtended?.invoke(expMs ?: Long.MAX_VALUE, rem)
        return payload
    }

    private fun broadcastEvent(
        event: String,
        data: JsonObject,
    ) {
        sseClients.forEach { sendSseToClient(it, event, data) }
    }

    private fun sendSseToClient(
        client: SseClient,
        event: String,
        data: JsonObject,
    ) {
        val frame = "event: $event\ndata: $data\n\n".toByteArray(StandardCharsets.UTF_8)
        runCatching {
            synchronized(client.writeLock) {
                client.output.write(frame)
                client.output.flush()
            }
        }.onFailure {
            sseClients.remove(client)
            runCatching { client.socket.close() }
        }
    }

    companion object {
        private const val LISTEN_BACKLOG = 16
        private const val MAX_CONCURRENT_CLIENTS = 16
        private const val INITIAL_SOCKET_TIMEOUT_MS = 30_000
        private const val MS_PER_SEC = 1000L
        private const val SEC_DIVISOR = 1000.0
        private const val MIN_EXTEND_SEC = 60L

        internal fun sanitizeFileName(raw: String): String = WebGuestHttpHelpers.sanitizeFileName(raw)
    }
}
