package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.net.WebGuestServer
import io.github.tungkernel.teleport.net.WebGuestServerConfig
import io.github.tungkernel.teleport.net.WebGuestSharedFile
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicInteger

/** Trạng thái phiên Web Guest nhẹ đang mở trên bản Android. */
data class WebGuestSessionState(
    val url: String,
    val pin: String,
    val port: Int,
    val sharedFileNames: List<String>,
    val receivedCount: Int,
    val expiresAtMs: Long,
)

/**
 * Điều phối vòng đời [WebGuestServer] ở tầng `:app`: mở/đóng phiên, giữ danh sách tệp
 * chia sẻ và ghi tệp khách gửi lên vào thư mục đích theo luồng an toàn.
 */
class WebGuestController(
    private val receiveDir: File,
    private val deviceNameProvider: () -> String,
    private val lanHostProvider: () -> String,
    private val sessionDurationMs: Long = DEFAULT_SESSION_DURATION_MS,
    private val clockMs: () -> Long = System::currentTimeMillis,
) {
    private val lock = Any()
    private val sharedFiles = CopyOnWriteArrayList<WebGuestSharedFile>()
    private val receivedCount = AtomicInteger(0)
    private var activeServer: WebGuestServer? = null

    private val _session = MutableStateFlow<WebGuestSessionState?>(null)
    val session: StateFlow<WebGuestSessionState?> = _session.asStateFlow()

    /** Mở phiên Web Guest mới (hoặc trả về phiên đang mở). */
    fun start(
        hostAddress: String = "0.0.0.0",
        port: Int = 0,
        allowUpload: Boolean = true,
    ): WebGuestSessionState =
        synchronized(lock) {
            _session.value?.let { return it }
            receiveDir.mkdirs()
            receivedCount.set(0)
            val expiresAt = clockMs() + sessionDurationMs
            val server =
                WebGuestServer(
                    WebGuestServerConfig(
                        hostAddress = hostAddress,
                        port = port,
                        deviceName = deviceNameProvider(),
                        allowUpload = allowUpload,
                        sharedFilesProvider = { sharedFiles.toList() },
                        onUpload = ::saveUploadedStream,
                        expiresAtMs = expiresAt,
                        clockMs = clockMs,
                    ),
                )
            val boundPort = server.start()
            activeServer = server
            val advertiseHost = lanHostProvider().ifBlank { "127.0.0.1" }
            val state =
                WebGuestSessionState(
                    url = "http://$advertiseHost:$boundPort/g/${server.token}",
                    pin = server.pin,
                    port = boundPort,
                    sharedFileNames = sharedFiles.map { it.name },
                    receivedCount = 0,
                    expiresAtMs = expiresAt,
                )
            _session.value = state
            state
        }

    /** Cập nhật danh sách tệp chia sẻ cho khách tải về. */
    fun setSharedFiles(files: List<WebGuestSharedFile>) {
        synchronized(lock) {
            sharedFiles.clear()
            sharedFiles.addAll(files)
            _session.value = _session.value?.copy(sharedFileNames = sharedFiles.map { it.name })
        }
    }

    /** Đóng phiên Web Guest đang mở và giải phóng cổng. */
    fun stop() {
        synchronized(lock) {
            activeServer?.stop()
            activeServer = null
            sharedFiles.clear()
            _session.value = null
        }
    }

    private fun saveUploadedStream(
        fileName: String,
        stream: InputStream,
        @Suppress("UNUSED_PARAMETER") contentLength: Long,
    ): Boolean {
        val target = resolveUniqueTargetFile(receiveDir, fileName)
        return runCatching {
            FileOutputStream(target).use { out ->
                stream.copyTo(out, COPY_BUFFER_BYTES)
                out.fd.sync()
            }
            val count = receivedCount.incrementAndGet()
            synchronized(lock) {
                _session.value = _session.value?.copy(receivedCount = count)
            }
            true
        }.getOrElse {
            target.delete()
            false
        }
    }

    companion object {
        const val DEFAULT_SESSION_DURATION_MS: Long = 30L * 60L * 1000L
        private const val COPY_BUFFER_BYTES = 64 * 1024

        internal fun resolveUniqueTargetFile(
            dir: File,
            fileName: String,
        ): File {
            dir.mkdirs()
            val candidate = File(dir, fileName)
            if (!candidate.exists()) return candidate
            val dot = fileName.lastIndexOf('.')
            val stem = if (dot > 0) fileName.substring(0, dot) else fileName
            val ext = if (dot > 0) fileName.substring(dot) else ""
            var index = 1
            while (true) {
                val next = File(dir, "$stem ($index)$ext")
                if (!next.exists()) return next
                index++
            }
        }
    }
}
