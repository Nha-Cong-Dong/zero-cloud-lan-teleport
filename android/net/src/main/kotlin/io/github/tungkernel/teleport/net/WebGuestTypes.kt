package io.github.tungkernel.teleport.net

import java.io.File
import java.io.InputStream
import java.security.SecureRandom

/** Phạm vi quyền của phiên Chia sẻ qua web (khớp `GuestScope` trên Desktop). */
enum class WebGuestScope(
    val wireValue: String,
) {
    BOTH("both"),
    RECEIVE_ONLY("receive_only"),
    SEND_ONLY("send_only"),
    DROP_ONLY("drop_only"),
    ;

    val allowsDownload: Boolean
        get() = this == BOTH || this == SEND_ONLY

    val allowsUpload: Boolean
        get() = this == BOTH || this == RECEIVE_ONLY || this == DROP_ONLY

    companion object {
        fun fromWire(value: String?): WebGuestScope = entries.firstOrNull { it.wireValue == value } ?: BOTH
    }
}

/** Một tệp con nằm bên trong thư mục chia sẻ. */
data class WebGuestTreeEntry(
    val relPath: String,
    val name: String,
    val sizeBytes: Long,
    val mimeType: String,
    val isImage: Boolean,
    val isMedia: Boolean,
    val openStream: () -> InputStream,
)

/** Tệp hoặc thư mục được chủ máy chia sẻ qua phiên Web Guest. */
data class WebGuestSharedFile(
    val id: String,
    val name: String,
    val sizeBytes: Long,
    val openStream: () -> InputStream,
    val isDir: Boolean = false,
    val peerId: String? = null,
    val mimeType: String? = null,
    val previewUri: String? = null,
    val createdAtMs: Long = System.currentTimeMillis(),
    val treeEntriesProvider: (() -> List<WebGuestTreeEntry>)? = null,
)

/** Thông tin trình duyệt khách đang kết nối. */
data class WebGuestPeerInfo(
    val id: String,
    val name: String,
    val ip: String,
    val online: Boolean,
)

/** Một tin nhắn văn bản 2 chiều giữa chủ máy và trình duyệt. */
data class WebGuestTextItem(
    val id: Int,
    val sender: String,
    val text: String,
    val timestampMs: Long,
    val peerId: String? = null,
)

/** Kết quả sau khi lưu tệp tải lên từ trình duyệt. */
data class WebGuestUploadOutcome(
    val accepted: Boolean,
    val outOfSpace: Boolean = false,
    val savedName: String = "",
    val errorMessage: String = "",
)

/** Cấu hình khởi tạo [WebGuestServer]. */
data class WebGuestServerConfig(
    val hostAddress: String = "0.0.0.0",
    val port: Int = WebGuestDefaults.PREFERRED_PORT,
    val fallbackRandomPort: Boolean = true,
    val token: String = generateWebGuestToken(),
    val pin: String = generateWebGuestPin(),
    val deviceName: String = "ZCL Teleport",
    val scope: WebGuestScope = WebGuestScope.BOTH,
    val oneShot: Boolean = false,
    val autoAccept: Boolean = true,
    val allowUpload: Boolean = true,
    val theme: String = "system",
    val accent: String = WebGuestDefaults.DEFAULT_ACCENT,
    val inactivityTimeoutSec: Long = WebGuestDefaults.DEFAULT_TIMEOUT_SEC,
    val stagingDir: File? = null,
    val maxUploadBytes: Long = DEFAULT_MAX_UPLOAD_BYTES,
    val expiresAtMs: Long = Long.MAX_VALUE,
    val clockMs: () -> Long = System::currentTimeMillis,
    val fontBytesProvider: () -> ByteArray? = { null },
    val sharedFilesProvider: () -> List<WebGuestSharedFile> = { emptyList() },
    val hasEnoughSpace: (bytes: Long) -> Boolean = { true },
    val onUpload: (fileName: String, content: InputStream, contentLength: Long) -> Boolean = { _, _, _ -> false },
    val onUploadPartReady: (
        (
            peerId: String,
            peerName: String,
            relPath: String,
            partFile: File,
            sizeBytes: Long,
        ) -> WebGuestUploadOutcome
    )? = null,
    val onUploadRequest: (
        (uploadId: String, peerId: String, peerName: String, fileName: String, sizeBytes: Long) -> Unit
    )? = null,
    val onUploadProgress: ((uploadId: String, peerId: String, fileName: String, received: Long, total: Long) -> Unit)? =
        null,
    val onUploadAborted: ((uploadId: String, peerId: String, fileName: String) -> Unit)? = null,
    val onDownloadProgress: ((fileId: String, peerId: String, fileName: String, sent: Long, total: Long) -> Unit)? =
        null,
    val onDownloadComplete: ((fileId: String, peerId: String, fileName: String, total: Long) -> Unit)? = null,
    val onTextReceived: ((peerId: String, peerName: String, text: String) -> Unit)? = null,
    val onPeersChanged: ((peers: List<WebGuestPeerInfo>) -> Unit)? = null,
    val onSessionExtended: ((expiresAtMs: Long, remainingSec: Long?) -> Unit)? = null,
    val onSessionExpired: ((reason: String) -> Unit)? = null,
) {
    val effectiveScope: WebGuestScope
        get() = if (!allowUpload && scope == WebGuestScope.BOTH) WebGuestScope.SEND_ONLY else scope

    companion object {
        const val DEFAULT_MAX_UPLOAD_BYTES: Long = 8L * 1024L * 1024L * 1024L
        private const val TOKEN_BYTES = 16
        private const val SESSION_ID_BYTES = 8
        private const val PIN_BOUND = 1_000_000
        private const val PIN_DIGITS = 6

        fun generateWebGuestToken(random: SecureRandom = SecureRandom()): String {
            val bytes = ByteArray(TOKEN_BYTES)
            random.nextBytes(bytes)
            return bytes.joinToString("") { "%02x".format(it) }
        }

        fun generateSessionId(random: SecureRandom = SecureRandom()): String {
            val bytes = ByteArray(SESSION_ID_BYTES)
            random.nextBytes(bytes)
            return bytes.joinToString("") { "%02x".format(it) }
        }

        fun generateWebGuestPin(random: SecureRandom = SecureRandom()): String =
            random.nextInt(PIN_BOUND).toString().padStart(PIN_DIGITS, '0')
    }
}

/** Hằng số chung cho máy chủ HTTP Web Guest trên Android. */
object WebGuestDefaults {
    const val PREFERRED_PORT = 7777
    const val DEFAULT_ACCENT = "graphite"
    const val DEFAULT_TIMEOUT_SEC = 600L
    const val MAX_TIMEOUT_SEC = 24L * 3600L
    const val SESSION_WARNING_SEC = 120L
    const val EXTEND_EXTRA_SEC = 600L
    const val EXTEND_MIN_REMAINING_SEC = 300L
    const val EXTEND_RATE_LIMIT_MS = 60_000L
    const val RESUMABLE_THRESHOLD_BYTES = 8L * 1024L * 1024L
    const val RESUMABLE_CHUNK_BYTES = 4L * 1024L * 1024L
    const val MAX_RESUMABLE_CHUNK_BYTES = 16L * 1024L * 1024L
    const val RESUMABLE_TTL_MS = 30L * 60L * 1000L
    const val MAX_RESUMABLE_SESSIONS = 32
    const val MAX_TEXT_BYTES = 64 * 1024
    const val MAX_TEXT_HISTORY = 50
    const val TEXT_RATE_WINDOW_MS = 10_000L
    const val TEXT_RATE_MAX = 20
    const val MAX_TREE_ITEMS = 1000
    const val MAX_AUTH_ATTEMPTS = 5
    const val AUTH_LOCKOUT_MS = 300_000L
    const val MAX_TRACKED_IPS = 1024
    const val MAX_AUTH_BODY_BYTES = 512
    const val MAX_JSON_BODY_BYTES = 128 * 1024
    const val APPROVAL_TIMEOUT_MS = 120_000L
    const val SSE_KEEPALIVE_MS = 25_000L
    const val WATCHDOG_STEP_MS = 5_000L
    const val KEEP_ALIVE_TIMEOUT_MS = 15_000
    const val KEEP_ALIVE_MAX_REQUESTS = 100
    const val PROGRESS_INTERVAL_MS = 200L
    const val PROGRESS_MIN_BYTES = 1024L * 1024L
    const val STREAM_BUFFER_BYTES = 64 * 1024
    const val ZIP_MAX_UINT32 = 0xFFFFFFFFL
    const val ONE_SHOT_CLOSE_DELAY_MS = 200L

    val ALLOWED_THEMES: Set<String> = setOf("system", "light", "dark")
    val ALLOWED_ACCENTS: Set<String> = setOf("mint", "ocean", "violet", "rose", "amber", "graphite")
    val INLINE_MEDIA_MIMES: Set<String> =
        setOf(
            "video/mp4",
            "video/webm",
            "audio/mpeg",
            "audio/ogg",
            "audio/wav",
            "audio/x-wav",
            "audio/mp4",
            "audio/aac",
        )
}

/** Mã trạng thái HTTP chuẩn dùng xuyên suốt Web Guest Android. */
object HttpStatus {
    const val OK = 200
    const val PARTIAL_CONTENT = 206
    const val FOUND = 302
    const val NOT_MODIFIED = 304
    const val BAD_REQUEST = 400
    const val FORBIDDEN = 403
    const val NOT_FOUND = 404
    const val METHOD_NOT_ALLOWED = 405
    const val CONFLICT = 409
    const val GONE = 410
    const val PAYLOAD_TOO_LARGE = 413
    const val TOO_MANY_REQUESTS = 429
    const val HEADERS_TOO_LARGE = 431
    const val INTERNAL_ERROR = 500
    const val GATEWAY_TIMEOUT = 504
    const val INSUFFICIENT_STORAGE = 507

    private val REASONS: Map<Int, String> =
        mapOf(
            OK to "OK",
            PARTIAL_CONTENT to "Partial Content",
            FOUND to "Found",
            NOT_MODIFIED to "Not Modified",
            BAD_REQUEST to "Bad Request",
            FORBIDDEN to "Forbidden",
            NOT_FOUND to "Not Found",
            METHOD_NOT_ALLOWED to "Method Not Allowed",
            CONFLICT to "Conflict",
            GONE to "Gone",
            PAYLOAD_TOO_LARGE to "Payload Too Large",
            TOO_MANY_REQUESTS to "Too Many Requests",
            HEADERS_TOO_LARGE to "Request Header Fields Too Large",
            INTERNAL_ERROR to "Internal Server Error",
            GATEWAY_TIMEOUT to "Gateway Timeout",
            INSUFFICIENT_STORAGE to "Insufficient Storage",
        )

    fun reason(code: Int): String = REASONS[code] ?: "Error"
}
