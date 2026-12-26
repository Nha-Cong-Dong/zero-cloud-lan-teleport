package io.github.tungkernel.teleport.net

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.net.URLDecoder
import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.Semaphore

/** Tệp được chủ máy chia sẻ qua phiên Web Guest nhẹ. */
data class WebGuestSharedFile(
    val id: String,
    val name: String,
    val sizeBytes: Long,
    val openStream: () -> InputStream,
)

/** Cấu hình khởi tạo [WebGuestServer]. */
data class WebGuestServerConfig(
    val hostAddress: String = "0.0.0.0",
    val port: Int = 0,
    val token: String = generateWebGuestToken(),
    val pin: String = generateWebGuestPin(),
    val deviceName: String = "ZCL Teleport",
    val allowUpload: Boolean = true,
    val sharedFilesProvider: () -> List<WebGuestSharedFile> = { emptyList() },
    val onUpload: (fileName: String, content: InputStream, contentLength: Long) -> Boolean = { _, _, _ -> false },
    val maxUploadBytes: Long = DEFAULT_MAX_UPLOAD_BYTES,
    val expiresAtMs: Long = Long.MAX_VALUE,
    val clockMs: () -> Long = System::currentTimeMillis,
) {
    companion object {
        const val DEFAULT_MAX_UPLOAD_BYTES: Long = 2L * 1024L * 1024L * 1024L
        private const val TOKEN_BYTES = 16
        private const val PIN_BOUND = 1_000_000
        private const val PIN_DIGITS = 6

        fun generateWebGuestToken(random: SecureRandom = SecureRandom()): String {
            val bytes = ByteArray(TOKEN_BYTES)
            random.nextBytes(bytes)
            return bytes.joinToString("") { "%02x".format(it) }
        }

        fun generateWebGuestPin(random: SecureRandom = SecureRandom()): String =
            random.nextInt(PIN_BOUND).toString().padStart(PIN_DIGITS, '0')
    }
}

/**
 * Máy chủ HTTP/1.1 nội bộ tối giản trên LAN cho tính năng Web Guest của bản Android.
 *
 * Bảo vệ bằng token 128-bit và mã PIN 6 số, hỗ trợ tải tệp xuống và nhận tệp tải lên
 * theo luồng (streaming) mà không nạp toàn bộ tệp vào RAM.
 */
class WebGuestServer(
    private val config: WebGuestServerConfig,
) {
    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())
    private val clientSlots = Semaphore(MAX_CONCURRENT_CLIENTS)

    @Volatile
    private var serverSocket: ServerSocket? = null
    private var acceptJob: Job? = null

    val boundPort: Int
        get() = serverSocket?.localPort ?: 0

    val token: String
        get() = config.token

    val pin: String
        get() = config.pin

    /** Mở cổng lắng nghe TCP và trả về cổng thực tế được hệ điều hành cấp. */
    fun start(): Int {
        check(serverSocket == null) { "WebGuestServer đã khởi động" }
        val bindAddr = InetAddress.getByName(config.hostAddress)
        val socket = ServerSocket(config.port, LISTEN_BACKLOG, bindAddr)
        serverSocket = socket
        acceptJob =
            scope.launch {
                acceptLoop(socket)
            }
        return socket.localPort
    }

    /** Đóng cổng lắng nghe và hủy các tác vụ đang chạy. */
    fun stop() {
        val sock = serverSocket
        serverSocket = null
        runCatching { sock?.close() }
        acceptJob?.cancel()
        acceptJob = null
        scope.cancel()
    }

    private suspend fun acceptLoop(socket: ServerSocket) {
        while (scope.isActive && !socket.isClosed) {
            val client = acceptNextClient(socket) ?: break
            dispatchClient(client)
        }
    }

    private fun acceptNextClient(socket: ServerSocket): Socket? =
        try {
            socket.accept()
        } catch (_: SocketException) {
            null
        } catch (_: Exception) {
            null
        }

    private fun dispatchClient(client: Socket) {
        if (!clientSlots.tryAcquire()) {
            runCatching { client.close() }
            return
        }
        scope.launch {
            try {
                handleClient(client)
            } finally {
                runCatching { client.close() }
                clientSlots.release()
            }
        }
    }

    private fun handleClient(socket: Socket) {
        socket.soTimeout = SOCKET_TIMEOUT_MS
        val input = BufferedInputStream(socket.getInputStream())
        val output = BufferedOutputStream(socket.getOutputStream())
        val request = parseHttpRequest(input) ?: return
        if (config.clockMs() > config.expiresAtMs) {
            writeTextResponse(output, HTTP_GONE, "Session expired")
            return
        }
        routeRequest(request, input, output)
    }

    private fun routeRequest(
        request: HttpRequest,
        bodyInput: InputStream,
        output: OutputStream,
    ) {
        val path = request.path
        if (request.method == "GET" && path == "/g/${config.token}") {
            writeHtmlResponse(output, buildGuestHtml(config.deviceName, config.token, config.allowUpload))
            return
        }
        if (!isAuthorized(request)) {
            writeTextResponse(output, HTTP_FORBIDDEN, "Forbidden")
            return
        }
        when {
            request.method == "GET" && path == "/api/info" -> handleInfo(output)
            request.method == "GET" && path.startsWith("/api/files/") -> handleDownload(path, output)
            request.method == "POST" && path == "/api/upload" -> handleUpload(request, bodyInput, output)
            else -> writeTextResponse(output, HTTP_NOT_FOUND, "Not found")
        }
    }

    private fun handleInfo(output: OutputStream) {
        val filesJson =
            config.sharedFilesProvider().joinToString(",") { file ->
                """{"id":"${escapeJson(file.id)}","name":"${escapeJson(file.name)}","size":${file.sizeBytes}}"""
            }
        val body =
            """{"device":"${escapeJson(config.deviceName)}",""" +
                """"allow_upload":${config.allowUpload},"files":[$filesJson]}"""
        writeJsonResponse(output, HTTP_OK, body)
    }

    private fun handleDownload(
        path: String,
        output: OutputStream,
    ) {
        val fileId = path.removePrefix("/api/files/")
        val target = config.sharedFilesProvider().firstOrNull { it.id == fileId }
        if (target == null) {
            writeTextResponse(output, HTTP_NOT_FOUND, "File not found")
            return
        }
        val safeName = sanitizeFileName(target.name)
        val headers =
            buildString {
                append("HTTP/1.1 200 OK\r\n")
                append("Content-Type: application/octet-stream\r\n")
                append("Content-Disposition: attachment; filename=\"$safeName\"\r\n")
                if (target.sizeBytes >= 0) {
                    append("Content-Length: ${target.sizeBytes}\r\n")
                }
                append("Connection: close\r\n\r\n")
            }
        output.write(headers.toByteArray(StandardCharsets.UTF_8))
        target.openStream().use { stream ->
            stream.copyTo(output, STREAM_BUFFER_BYTES)
        }
        output.flush()
    }

    private fun handleUpload(
        request: HttpRequest,
        bodyInput: InputStream,
        output: OutputStream,
    ) {
        if (!config.allowUpload) {
            writeTextResponse(output, HTTP_FORBIDDEN, "Upload disabled")
            return
        }
        val contentLength = request.headers["content-length"]?.toLongOrNull() ?: -1L
        if (contentLength < 0L || contentLength > config.maxUploadBytes) {
            writeTextResponse(output, HTTP_BAD_REQUEST, "Invalid content length")
            return
        }
        val rawName = request.query["name"] ?: request.headers["x-file-name"] ?: "upload.bin"
        val safeName = sanitizeFileName(rawName)
        val bounded = BoundedInputStream(bodyInput, contentLength)
        val saved =
            runCatching {
                config.onUpload(safeName, bounded, contentLength)
            }.getOrDefault(false)
        if (saved) {
            writeJsonResponse(output, HTTP_OK, """{"ok":true,"name":"${escapeJson(safeName)}"}""")
        } else {
            writeTextResponse(output, HTTP_INTERNAL_ERROR, "Upload failed")
        }
    }

    private fun isAuthorized(request: HttpRequest): Boolean {
        val suppliedToken = request.headers["x-teleport-token"] ?: request.query["token"] ?: ""
        val suppliedPin = request.headers["x-teleport-pin"] ?: request.query["pin"] ?: ""
        val tokenMatch = constantTimeEquals(suppliedToken, config.token)
        val pinMatch = config.pin.isEmpty() || constantTimeEquals(suppliedPin, config.pin)
        return tokenMatch && pinMatch
    }

    companion object {
        private const val LISTEN_BACKLOG = 16
        private const val MAX_CONCURRENT_CLIENTS = 8
        private const val SOCKET_TIMEOUT_MS = 30_000
        private const val MAX_HEADER_BYTES = 16 * 1024
        private const val STREAM_BUFFER_BYTES = 64 * 1024
        private const val CRLF_STATE_CR1 = 1
        private const val CRLF_STATE_LF1 = 2
        private const val CRLF_STATE_CR2 = 3
        private const val HTTP_OK = 200
        private const val HTTP_BAD_REQUEST = 400
        private const val HTTP_FORBIDDEN = 403
        private const val HTTP_NOT_FOUND = 404
        private const val HTTP_GONE = 410
        private const val HTTP_INTERNAL_ERROR = 500

        /** Lọc tên tệp an toàn, ngăn path traversal và ký tự điều khiển. */
        fun sanitizeFileName(rawName: String): String {
            val base = rawName.replace('\\', '/').substringAfterLast('/')
            val cleaned =
                buildString(base.length) {
                    for (ch in base) {
                        if (ch.code >= ' '.code && ch != '"' && ch != '/' && ch != '\\' && ch != '\u007f') {
                            append(ch)
                        }
                    }
                }.trim()
            return if (cleaned.isEmpty() || cleaned == "." || cleaned == "..") "upload.bin" else cleaned
        }

        private fun constantTimeEquals(
            a: String,
            b: String,
        ): Boolean =
            MessageDigest.isEqual(
                a.toByteArray(StandardCharsets.UTF_8),
                b.toByteArray(StandardCharsets.UTF_8),
            )

        private fun escapeJson(text: String): String =
            buildString(text.length) {
                for (ch in text) {
                    when (ch) {
                        '\\' -> append("\\\\")
                        '"' -> append("\\\"")
                        '\n' -> append("\\n")
                        '\r' -> append("\\r")
                        '\t' -> append("\\t")
                        else -> append(ch)
                    }
                }
            }

        private fun parseHttpRequest(input: InputStream): HttpRequest? {
            val headerBytes = readHeadersBytes(input) ?: return null
            val lines = headerBytes.toString(StandardCharsets.ISO_8859_1).split("\r\n")
            if (lines.isEmpty()) return null
            val parts = lines[0].split(' ')
            if (parts.size < 2) return null
            val method = parts[0].uppercase()
            val fullTarget = parts[1]
            val qIdx = fullTarget.indexOf('?')
            val path = if (qIdx >= 0) fullTarget.substring(0, qIdx) else fullTarget
            val query = if (qIdx >= 0) parseQuery(fullTarget.substring(qIdx + 1)) else emptyMap()
            val headers = mutableMapOf<String, String>()
            for (i in 1 until lines.size) {
                val line = lines[i]
                val colon = line.indexOf(':')
                if (colon > 0) {
                    headers[line.substring(0, colon).trim().lowercase()] = line.substring(colon + 1).trim()
                }
            }
            return HttpRequest(method = method, path = path, query = query, headers = headers)
        }

        private fun readHeadersBytes(input: InputStream): ByteArray? {
            val out = ByteArrayOutputStream()
            var state = 0
            while (out.size() < MAX_HEADER_BYTES) {
                val b = input.read()
                if (b < 0) return null
                out.write(b)
                state =
                    when {
                        state == 0 && b == '\r'.code -> CRLF_STATE_CR1
                        state == CRLF_STATE_CR1 && b == '\n'.code -> CRLF_STATE_LF1
                        state == CRLF_STATE_LF1 && b == '\r'.code -> CRLF_STATE_CR2
                        state == CRLF_STATE_CR2 && b == '\n'.code -> return out.toByteArray()
                        b == '\r'.code -> CRLF_STATE_CR1
                        else -> 0
                    }
            }
            return null
        }

        private fun parseQuery(raw: String): Map<String, String> {
            val map = mutableMapOf<String, String>()
            for (pair in raw.split('&')) {
                if (pair.isEmpty()) continue
                val eq = pair.indexOf('=')
                val k = if (eq >= 0) pair.substring(0, eq) else pair
                val v = if (eq >= 0) pair.substring(eq + 1) else ""
                runCatching {
                    map[URLDecoder.decode(k, "UTF-8")] = URLDecoder.decode(v, "UTF-8")
                }
            }
            return map
        }

        private fun writeTextResponse(
            output: OutputStream,
            status: Int,
            body: String,
        ) {
            writeBytesResponse(output, status, "text/plain; charset=utf-8", body.toByteArray(StandardCharsets.UTF_8))
        }

        private fun writeJsonResponse(
            output: OutputStream,
            status: Int,
            body: String,
        ) {
            writeBytesResponse(
                output,
                status,
                "application/json; charset=utf-8",
                body.toByteArray(StandardCharsets.UTF_8),
            )
        }

        private fun writeHtmlResponse(
            output: OutputStream,
            html: String,
        ) {
            writeBytesResponse(output, HTTP_OK, "text/html; charset=utf-8", html.toByteArray(StandardCharsets.UTF_8))
        }

        private fun writeBytesResponse(
            output: OutputStream,
            status: Int,
            contentType: String,
            body: ByteArray,
        ) {
            val reason =
                when (status) {
                    HTTP_OK -> "OK"
                    HTTP_BAD_REQUEST -> "Bad Request"
                    HTTP_FORBIDDEN -> "Forbidden"
                    HTTP_NOT_FOUND -> "Not Found"
                    HTTP_GONE -> "Gone"
                    else -> "Internal Server Error"
                }
            val header =
                "HTTP/1.1 $status $reason\r\n" +
                    "Content-Type: $contentType\r\n" +
                    "Content-Length: ${body.size}\r\n" +
                    "Cache-Control: no-store\r\n" +
                    "Connection: close\r\n\r\n"
            output.write(header.toByteArray(StandardCharsets.UTF_8))
            output.write(body)
            output.flush()
        }

        private fun buildGuestHtml(
            deviceName: String,
            token: String,
            allowUpload: Boolean,
        ): String {
            val safeDevice =
                deviceName
                    .replace("&", "&amp;")
                    .replace("<", "&lt;")
                    .replace(">", "&gt;")
            val uploadBlock = if (allowUpload) buildUploadSection(safeDevice) else ""
            val scriptBlock = buildGuestScript(token)
            return """
                <!doctype html>
                <html lang="vi">
                <head>
                  <meta charset="utf-8" />
                  <meta name="viewport" content="width=device-width,initial-scale=1" />
                  <title>ZCL Teleport — $safeDevice</title>
                  <style>
                    body{font-family:system-ui,sans-serif;max-width:640px;margin:24px auto;padding:0 16px;color:#111}
                    .card{border:1px solid #ddd;border-radius:12px;padding:16px;margin:16px 0}
                    button{padding:8px 14px;border-radius:8px;border:0;background:#0d9488;color:#fff;cursor:pointer}
                    input[type=text]{padding:8px;border:1px solid #ccc;border-radius:8px;width:140px}
                    ul{padding-left:18px}
                  </style>
                </head>
                <body>
                  <h1>ZCL Teleport — $safeDevice</h1>
                  <section class="card">
                    <label>PIN: <input id="pinInput" type="text" maxlength="6" placeholder="6 số" /></label>
                    <button id="loadBtn" type="button">Kết nối</button>
                  </section>
                  <section class="card">
                    <h2>Tệp được chia sẻ</h2>
                    <ul id="fileList"></ul>
                  </section>
                  $uploadBlock
                  <script>$scriptBlock</script>
                </body>
                </html>
                """.trimIndent()
        }

        private fun buildUploadSection(safeDevice: String): String =
            """
            <section class="card">
              <h2>Gửi tệp tới $safeDevice</h2>
              <input id="fileInput" type="file" multiple />
              <button id="uploadBtn" type="button">Gửi tệp</button>
              <div id="status"></div>
            </section>
            """.trimIndent()

        private fun buildGuestScript(token: String): String =
            """
            const TOKEN = "$token";
            const pinEl = document.getElementById("pinInput");
            const listEl = document.getElementById("fileList");
            async function refresh() {
              const r = await fetch("/api/info", {headers:{"X-Teleport-Token":TOKEN,"X-Teleport-Pin":pinEl.value}});
              if (!r.ok) { listEl.innerHTML = "<li>Sai mã PIN hoặc phiên đã đóng.</li>"; return; }
              const d = await r.json();
              listEl.innerHTML = d.files.map(f =>
                `<li><a href="/api/files/${'$'}{encodeURIComponent(f.id)}?token=${'$'}{TOKEN}&pin=${'$'}{encodeURIComponent(pinEl.value)}">${'$'}{f.name}</a> (${'$'}{f.size} B)</li>`
              ).join("") || "<li>Chưa có tệp nào.</li>";
            }
            document.getElementById("loadBtn").onclick = refresh;
            const upBtn = document.getElementById("uploadBtn");
            if (upBtn) {
              upBtn.onclick = async () => {
                const files = document.getElementById("fileInput").files;
                const st = document.getElementById("status");
                for (const f of files) {
                  st.textContent = "Đang gửi " + f.name + "...";
                  const r = await fetch("/api/upload?name=" + encodeURIComponent(f.name), {
                    method:"POST",
                    headers:{"X-Teleport-Token":TOKEN,"X-Teleport-Pin":pinEl.value},
                    body: f
                  });
                  st.textContent = r.ok ? ("Đã gửi " + f.name) : ("Lỗi gửi " + f.name);
                }
              };
            }
            """.trimIndent()
    }
}

private data class HttpRequest(
    val method: String,
    val path: String,
    val query: Map<String, String>,
    val headers: Map<String, String>,
)

private class BoundedInputStream(
    private val delegate: InputStream,
    private var remaining: Long,
) : InputStream() {
    override fun read(): Int {
        if (remaining <= 0L) return -1
        val value = delegate.read()
        if (value >= 0) remaining--
        return value
    }

    override fun read(
        b: ByteArray,
        off: Int,
        len: Int,
    ): Int {
        if (remaining <= 0L) return -1
        val toRead = minOf(len.toLong(), remaining).toInt()
        val count = delegate.read(b, off, toRead)
        if (count > 0) remaining -= count
        return count
    }
}
