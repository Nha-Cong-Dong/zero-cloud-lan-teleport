package io.github.tungkernel.teleport.net

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.InputStream
import java.io.RandomAccessFile
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.ConcurrentHashMap

/** Quản lý phiên tải lên (đơn luồng & phân mảnh nối tiếp) kèm tệp tạm `.part` nguyên tử và duyệt nhận. */
internal class WebGuestUploadManager(
    private val stagingDir: File,
    private val maxUploadBytes: Long,
    private val hasEnoughSpace: (Long) -> Boolean,
    private val clockMs: () -> Long,
) {
    private val random = SecureRandom()
    private val sessions = ConcurrentHashMap<String, ResumableSession>()
    private val pendingApprovals = ConcurrentHashMap<String, CompletableDeferred<Boolean>>()
    private val cancelledIds = ConcurrentHashMap.newKeySet<String>()

    data class ResumableSession(
        val uploadId: String,
        val peerId: String,
        val peerName: String,
        val relPath: String,
        val totalSize: Long,
        val tempFile: File,
        val createdAtMs: Long,
        @Volatile var updatedAtMs: Long,
        @Volatile var receivedBytes: Long = 0L,
        @Volatile var lastProgMs: Long = 0L,
        @Volatile var lastProgBytes: Long = 0L,
        val lock: Any = Any(),
    )

    data class InitOutcome(
        val statusCode: Int,
        val session: ResumableSession? = null,
        val error: String = "",
    )

    data class ChunkOutcome(
        val statusCode: Int,
        val received: Long = 0L,
        val expectedOffset: Long = 0L,
        val error: String = "",
    )

    fun newUploadId(): String {
        val bytes = ByteArray(UPLOAD_ID_BYTES)
        random.nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it) }
    }

    /** Chờ chủ máy chấp nhận khi tắt tự động nhận (timeout 120s). */
    suspend fun awaitApproval(
        uploadId: String,
        peerId: String,
        peerName: String,
        displayName: String,
        sizeBytes: Long,
        onRequest: ((String, String, String, String, Long) -> Unit)?,
    ): Boolean {
        if (onRequest == null) return false
        val deferred = CompletableDeferred<Boolean>()
        pendingApprovals[uploadId] = deferred
        try {
            onRequest(uploadId, peerId, peerName, displayName, sizeBytes)
            val result = withTimeoutOrNull(WebGuestDefaults.APPROVAL_TIMEOUT_MS) { deferred.await() }
            return result == true
        } finally {
            pendingApprovals.remove(uploadId)
        }
    }

    fun resolveApproval(
        uploadId: String,
        accept: Boolean,
    ): Boolean {
        val deferred = pendingApprovals.remove(uploadId) ?: return false
        return deferred.complete(accept)
    }

    fun cancelUpload(uploadId: String): ResumableSession? {
        cancelledIds.add(uploadId)
        pendingApprovals.remove(uploadId)?.complete(false)
        val removed = sessions.remove(uploadId)
        if (removed != null) {
            synchronized(removed.lock) {
                removed.tempFile.delete()
            }
        }
        return removed
    }

    fun isCancelled(uploadId: String): Boolean = cancelledIds.contains(uploadId)

    /** Ghi luồng upload đơn lẻ vào `.part`, kiểm chứng đủ số byte khớp [contentLength]. */
    fun streamToPartFile(
        uploadId: String,
        input: InputStream,
        contentLength: Long,
        onProgress: (received: Long) -> Unit,
    ): File? {
        stagingDir.mkdirs()
        val partFile = File(stagingDir, "wg_$uploadId.part")
        return try {
            val totalRead = copyStreamToFile(uploadId, input, partFile, contentLength, onProgress)
            if (totalRead != contentLength || cancelledIds.contains(uploadId)) {
                partFile.delete()
                null
            } else {
                partFile
            }
        } catch (_: Exception) {
            partFile.delete()
            null
        } finally {
            cancelledIds.remove(uploadId)
        }
    }

    private fun copyStreamToFile(
        uploadId: String,
        input: InputStream,
        partFile: File,
        contentLength: Long,
        onProgress: (received: Long) -> Unit,
    ): Long {
        var totalRead = 0L
        var lastProgAt = clockMs()
        var lastProgBytes = 0L
        val buf = ByteArray(WebGuestDefaults.STREAM_BUFFER_BYTES)
        FileOutputStream(partFile).use { out ->
            while (totalRead < contentLength && !cancelledIds.contains(uploadId)) {
                val toRead = minOf(buf.size.toLong(), contentLength - totalRead).toInt()
                val n = input.read(buf, 0, toRead)
                if (n <= 0) break
                out.write(buf, 0, n)
                totalRead += n
                val now = clockMs()
                val intervalDue = (now - lastProgAt) >= WebGuestDefaults.PROGRESS_INTERVAL_MS
                val bytesDue = (totalRead - lastProgBytes) >= WebGuestDefaults.PROGRESS_MIN_BYTES
                if (intervalDue || bytesDue) {
                    lastProgAt = now
                    lastProgBytes = totalRead
                    onProgress(totalRead)
                }
            }
            out.fd.sync()
        }
        return totalRead
    }

    fun initResumable(
        peerId: String,
        peerName: String,
        relPath: String,
        totalSize: Long,
    ): InitOutcome {
        cleanupExpired()
        if (totalSize < 0L || totalSize > maxUploadBytes) {
            return InitOutcome(HttpStatus.PAYLOAD_TOO_LARGE, error = "Tệp vượt quá giới hạn kích thước cho phép.")
        }
        if (!hasEnoughSpace(totalSize)) {
            return InitOutcome(HttpStatus.INSUFFICIENT_STORAGE, error = "Thiết bị không đủ dung lượng trống.")
        }
        if (sessions.size >= WebGuestDefaults.MAX_RESUMABLE_SESSIONS) {
            return InitOutcome(HttpStatus.TOO_MANY_REQUESTS, error = "Quá nhiều lượt tải lên đồng thời.")
        }
        stagingDir.mkdirs()
        val uid = newUploadId()
        val now = clockMs()
        val tempFile = File(stagingDir, "wg_res_$uid.part")
        val sess =
            ResumableSession(
                uploadId = uid,
                peerId = peerId,
                peerName = peerName,
                relPath = relPath,
                totalSize = totalSize,
                tempFile = tempFile,
                createdAtMs = now,
                updatedAtMs = now,
            )
        sessions[uid] = sess
        return InitOutcome(HttpStatus.OK, session = sess)
    }

    fun getSession(
        uploadId: String,
        peerId: String,
    ): ResumableSession? {
        val sess = sessions[uploadId] ?: return null
        return if (sess.peerId == peerId) sess else null
    }

    fun appendChunk(
        uploadId: String,
        peerId: String,
        offset: Long,
        input: InputStream,
        chunkLen: Long,
        onProgress: (ResumableSession) -> Unit,
    ): ChunkOutcome {
        val sess =
            sessions[uploadId]
                ?: return ChunkOutcome(HttpStatus.NOT_FOUND, error = "Phiên tải lên không tồn tại.")
        val preErr = validateChunkMeta(sess, peerId, chunkLen)
        if (preErr != null) return preErr
        synchronized(sess.lock) {
            val stateErr = validateChunkState(uploadId, sess, offset, chunkLen)
            if (stateErr != null) return stateErr
            val written = writeChunkBytes(sess.tempFile, offset, input, chunkLen)
            if (written != chunkLen) {
                return ChunkOutcome(
                    statusCode = HttpStatus.BAD_REQUEST,
                    received = sess.receivedBytes,
                    error = "Mảnh dữ liệu bị đứt giữa chừng.",
                )
            }
            sess.receivedBytes += written
            notifyChunkProgress(sess, onProgress)
            return ChunkOutcome(HttpStatus.OK, received = sess.receivedBytes)
        }
    }

    private fun validateChunkMeta(
        sess: ResumableSession,
        peerId: String,
        chunkLen: Long,
    ): ChunkOutcome? =
        when {
            sess.peerId != peerId -> ChunkOutcome(HttpStatus.FORBIDDEN, error = "Không có quyền ghi phiên này.")
            chunkLen < 0L || chunkLen > WebGuestDefaults.MAX_RESUMABLE_CHUNK_BYTES ->
                ChunkOutcome(HttpStatus.PAYLOAD_TOO_LARGE, error = "Mảnh dữ liệu quá lớn.")
            else -> null
        }

    private fun validateChunkState(
        uploadId: String,
        sess: ResumableSession,
        offset: Long,
        chunkLen: Long,
    ): ChunkOutcome? =
        when {
            cancelledIds.contains(uploadId) || !sessions.containsKey(uploadId) ->
                ChunkOutcome(HttpStatus.GONE, error = "Phiên tải lên đã bị hủy.")
            offset != sess.receivedBytes ->
                ChunkOutcome(
                    statusCode = HttpStatus.CONFLICT,
                    received = sess.receivedBytes,
                    expectedOffset = sess.receivedBytes,
                    error = "Lệch vị trí dữ liệu.",
                )
            sess.receivedBytes + chunkLen > sess.totalSize ->
                ChunkOutcome(HttpStatus.BAD_REQUEST, error = "Vượt quá tổng dung lượng khai báo.")
            else -> null
        }

    private fun writeChunkBytes(
        tempFile: File,
        offset: Long,
        input: InputStream,
        chunkLen: Long,
    ): Long {
        val buf = ByteArray(WebGuestDefaults.STREAM_BUFFER_BYTES)
        var written = 0L
        RandomAccessFile(tempFile, "rw").use { raf ->
            raf.seek(offset)
            while (written < chunkLen) {
                val toRead = minOf(buf.size.toLong(), chunkLen - written).toInt()
                val n = input.read(buf, 0, toRead)
                if (n <= 0) break
                raf.write(buf, 0, n)
                written += n
            }
        }
        return written
    }

    private fun notifyChunkProgress(
        sess: ResumableSession,
        onProgress: (ResumableSession) -> Unit,
    ) {
        val now = clockMs()
        sess.updatedAtMs = now
        val intervalDue = (now - sess.lastProgMs) >= WebGuestDefaults.PROGRESS_INTERVAL_MS
        val bytesDue = (sess.receivedBytes - sess.lastProgBytes) >= WebGuestDefaults.PROGRESS_MIN_BYTES
        if (intervalDue || bytesDue) {
            sess.lastProgMs = now
            sess.lastProgBytes = sess.receivedBytes
            onProgress(sess)
        }
    }

    fun takeFinishedSession(
        uploadId: String,
        peerId: String,
    ): ResumableSession? {
        val sess = sessions[uploadId] ?: return null
        if (sess.peerId != peerId) return null
        synchronized(sess.lock) {
            if (sess.receivedBytes != sess.totalSize) return null
            sessions.remove(uploadId)
            return sess
        }
    }

    fun computeSha256Hex(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        val buf = ByteArray(WebGuestDefaults.STREAM_BUFFER_BYTES)
        FileInputStream(file).use { input ->
            while (true) {
                val n = input.read(buf)
                if (n <= 0) break
                digest.update(buf, 0, n)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    fun cleanupExpired() {
        val now = clockMs()
        for ((uid, sess) in sessions) {
            if ((now - sess.updatedAtMs) >= WebGuestDefaults.RESUMABLE_TTL_MS) {
                if (sessions.remove(uid, sess)) {
                    synchronized(sess.lock) {
                        sess.tempFile.delete()
                    }
                }
            }
        }
    }

    fun cleanupAll() {
        for (deferred in pendingApprovals.values) {
            deferred.complete(false)
        }
        pendingApprovals.clear()
        for ((uid, sess) in sessions) {
            if (sessions.remove(uid, sess)) {
                synchronized(sess.lock) {
                    sess.tempFile.delete()
                }
            }
        }
        cancelledIds.clear()
    }

    companion object {
        private const val UPLOAD_ID_BYTES = 12
    }
}
