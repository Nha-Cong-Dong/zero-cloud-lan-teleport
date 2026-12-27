package io.github.tungkernel.teleport.net

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import java.io.File
import java.io.FileInputStream
import java.io.InputStream
import java.io.OutputStream
import java.nio.charset.StandardCharsets

/** Bộ xử lý tải lên tệp (luồng đơn, phân mảnh nối tiếp và hủy phiên tải lên) cho [WebGuestServer]. */
internal class WebGuestUploadHandlers(
    private val server: WebGuestServer,
) {
    suspend fun handleSingleUpload(
        peerId: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
    ) {
        val contentLen = req.headers["content-length"]?.toLongOrNull() ?: -1L
        if (!validateUploadPreconditions(contentLen, output)) return
        val relPath = resolveUploadRelPath(req.query["name"] ?: req.headers["x-file-name"], req.query["rel_path"])
        val peerName = server.peerDisplayName(peerId)
        val uploadId = server.uploadManager.newUploadId()

        if (!awaitApprovalIfNeeded(uploadId, peerId, peerName, relPath, contentLen, output, keepAlive = false)) {
            return
        }
        executeSingleUpload(uploadId, peerId, peerName, relPath, contentLen, input, output)
    }

    private fun validateUploadPreconditions(
        contentLen: Long,
        output: OutputStream,
    ): Boolean {
        if (contentLen < 0L || contentLen > server.config.maxUploadBytes) {
            writeErrorJson(output, HttpStatus.PAYLOAD_TOO_LARGE, "Kích thước tệp không hợp lệ hoặc quá lớn.")
            return false
        }
        if (!server.config.hasEnoughSpace(contentLen)) {
            writeErrorJson(output, HttpStatus.INSUFFICIENT_STORAGE, "Thiết bị không đủ dung lượng trống.")
            return false
        }
        return true
    }

    private fun executeSingleUpload(
        uploadId: String,
        peerId: String,
        peerName: String,
        relPath: String,
        contentLen: Long,
        input: InputStream,
        output: OutputStream,
    ) {
        server.activeTransfers.incrementAndGet()
        var partFile: File? = null
        try {
            partFile =
                server.uploadManager.streamToPartFile(uploadId, input, contentLen) { received ->
                    server.touchActivity()
                    server.config.onUploadProgress?.invoke(uploadId, peerId, relPath, received, contentLen)
                }
            if (partFile == null) {
                server.config.onUploadAborted?.invoke(uploadId, peerId, relPath)
                writeErrorJson(output, HttpStatus.BAD_REQUEST, "Tải lên bị ngắt giữa chừng hoặc đã bị hủy.")
                return
            }
            val outcome = deliverCompletedPart(peerId, peerName, relPath, partFile, contentLen)
            writeUploadOutcome(output, relPath, contentLen, outcome, sha256 = null, keepAlive = false)
            if (outcome.accepted) server.consumeOneShotIfNeeded()
        } finally {
            partFile?.delete()
            server.activeTransfers.decrementAndGet()
        }
    }

    suspend fun handleResumableInit(
        peerId: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        val obj = readJsonBodyOrRespond(req, input, output, keepAlive) ?: return
        val rawName = (obj["name"] as? JsonPrimitive)?.content ?: "upload.bin"
        val rawRel = (obj["rel_path"] as? JsonPrimitive)?.content
        val totalSize = (obj["size"] as? JsonPrimitive)?.longOrNull ?: -1L
        val relPath = resolveUploadRelPath(rawName, rawRel)
        val peerName = server.peerDisplayName(peerId)
        val initRes = server.uploadManager.initResumable(peerId, peerName, relPath, totalSize)
        val sess = initRes.session
        if (sess == null) {
            writeErrorJson(output, initRes.statusCode, initRes.error, keepAlive)
            return
        }
        if (!awaitApprovalIfNeeded(sess.uploadId, peerId, peerName, relPath, totalSize, output, keepAlive)) {
            server.uploadManager.cancelUpload(sess.uploadId)
            return
        }
        WebGuestHttpHelpers.writeJson(
            output,
            HttpStatus.OK,
            buildJsonObject {
                put("ok", true)
                put("upload_id", sess.uploadId)
                put("chunk_size", WebGuestDefaults.RESUMABLE_CHUNK_BYTES)
                put("offset", 0L)
            },
            keepAlive = keepAlive,
        )
    }

    fun handleResumableStatus(
        peerId: String,
        req: ParsedHttpRequest,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        val uid = req.query["id"].orEmpty().trim()
        val sess = server.uploadManager.getSession(uid, peerId)
        if (sess == null) {
            writeErrorJson(output, HttpStatus.NOT_FOUND, "Phiên tải lên không tồn tại.", keepAlive)
            return
        }
        WebGuestHttpHelpers.writeJson(
            output,
            HttpStatus.OK,
            buildJsonObject {
                put("ok", true)
                put("upload_id", sess.uploadId)
                put("offset", sess.receivedBytes)
                put("size", sess.totalSize)
            },
            keepAlive = keepAlive,
        )
    }

    fun handleResumableChunk(
        peerId: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        val uid = req.query["id"].orEmpty().trim()
        val offset = req.query["offset"]?.toLongOrNull() ?: -1L
        val chunkLen = req.headers["content-length"]?.toLongOrNull() ?: -1L
        if (uid.isEmpty() || offset < 0L || chunkLen < 0L) {
            writeErrorJson(output, HttpStatus.BAD_REQUEST, "Thiếu thông tin mảnh dữ liệu.", keepAlive)
            return
        }
        server.activeTransfers.incrementAndGet()
        try {
            val res =
                server.uploadManager.appendChunk(uid, peerId, offset, input, chunkLen) { sess ->
                    server.touchActivity()
                    server.config.onUploadProgress?.invoke(
                        sess.uploadId,
                        peerId,
                        sess.relPath,
                        sess.receivedBytes,
                        sess.totalSize,
                    )
                }
            val payload =
                buildJsonObject {
                    put("ok", res.statusCode == HttpStatus.OK)
                    if (res.statusCode == HttpStatus.OK) {
                        put("offset", res.received)
                    } else {
                        put("error", res.error)
                        if (res.statusCode == HttpStatus.CONFLICT) put("offset", res.expectedOffset)
                    }
                }
            WebGuestHttpHelpers.writeJson(output, res.statusCode, payload, keepAlive = keepAlive)
        } finally {
            server.activeTransfers.decrementAndGet()
        }
    }

    fun handleResumableFinish(
        peerId: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        val uid = extractUploadId(req, input)
        val sess = server.uploadManager.takeFinishedSession(uid, peerId)
        if (sess == null) {
            writeErrorJson(output, HttpStatus.CONFLICT, "Phiên tải lên chưa đủ dữ liệu hoặc không tồn tại.", keepAlive)
            return
        }
        try {
            val sha256 = server.uploadManager.computeSha256Hex(sess.tempFile)
            val outcome = deliverCompletedPart(peerId, sess.peerName, sess.relPath, sess.tempFile, sess.totalSize)
            writeUploadOutcome(output, sess.relPath, sess.totalSize, outcome, sha256, keepAlive)
            if (outcome.accepted) server.consumeOneShotIfNeeded()
        } finally {
            sess.tempFile.delete()
        }
    }

    fun handleResumableCancel(
        peerId: String,
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        val uid = extractUploadId(req, input)
        cancelSessionForPeer(uid, peerId, output, keepAlive)
    }

    fun handleAuthorizedDelete(
        peerId: String,
        req: ParsedHttpRequest,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        if (!req.path.startsWith("/api/upload/")) {
            WebGuestHttpHelpers.writeResponse(
                output,
                HttpStatus.NOT_FOUND,
                "text/plain",
                "Not Found\n".toByteArray(StandardCharsets.UTF_8),
                keepAlive = keepAlive,
            )
            return
        }
        val uid = WebGuestHttpHelpers.decodeUrl(req.path.removePrefix("/api/upload/").trim('/'))
        cancelSessionForPeer(uid, peerId, output, keepAlive)
    }

    private fun cancelSessionForPeer(
        uid: String,
        peerId: String,
        output: OutputStream,
        keepAlive: Boolean,
    ) {
        val sess = server.uploadManager.getSession(uid, peerId)
        if (sess == null) {
            writeErrorJson(output, HttpStatus.NOT_FOUND, "Phiên tải lên không tồn tại.", keepAlive)
            return
        }
        server.uploadManager.cancelUpload(uid)
        server.config.onUploadAborted?.invoke(uid, peerId, sess.relPath)
        WebGuestHttpHelpers.writeJson(
            output,
            HttpStatus.OK,
            buildJsonObject {
                put("ok", true)
                put("upload_id", uid)
            },
            keepAlive = keepAlive,
        )
    }

    private suspend fun awaitApprovalIfNeeded(
        uploadId: String,
        peerId: String,
        peerName: String,
        relPath: String,
        sizeBytes: Long,
        output: OutputStream,
        keepAlive: Boolean,
    ): Boolean {
        if (server.isAutoAcceptEnabled()) return true
        val approved =
            server.uploadManager.awaitApproval(
                uploadId,
                peerId,
                peerName,
                relPath,
                sizeBytes,
                server.config.onUploadRequest,
            )
        if (!approved) {
            writeErrorJson(output, HttpStatus.FORBIDDEN, "Chủ máy đã từ chối nhận tệp này.", keepAlive)
        }
        return approved
    }

    private fun deliverCompletedPart(
        peerId: String,
        peerName: String,
        relPath: String,
        partFile: File,
        sizeBytes: Long,
    ): WebGuestUploadOutcome {
        val partCallback = server.config.onUploadPartReady
        if (partCallback != null) {
            return partCallback(peerId, peerName, relPath, partFile, sizeBytes)
        }
        val ok =
            FileInputStream(partFile).use { stream ->
                server.config.onUpload(relPath.substringAfterLast('/'), stream, sizeBytes)
            }
        return WebGuestUploadOutcome(accepted = ok, savedName = relPath.substringAfterLast('/'))
    }

    private fun writeUploadOutcome(
        output: OutputStream,
        relPath: String,
        sizeBytes: Long,
        outcome: WebGuestUploadOutcome,
        sha256: String?,
        keepAlive: Boolean,
    ) {
        if (!outcome.accepted) {
            val status = if (outcome.outOfSpace) HttpStatus.INSUFFICIENT_STORAGE else HttpStatus.INTERNAL_ERROR
            writeErrorJson(output, status, outcome.errorMessage.ifEmpty { "Không lưu được tệp." }, keepAlive)
            return
        }
        WebGuestHttpHelpers.writeJson(
            output,
            HttpStatus.OK,
            buildJsonObject {
                put("ok", true)
                put("filename", outcome.savedName.ifEmpty { relPath.substringAfterLast('/') })
                put("rel_path", relPath)
                put("size", sizeBytes.coerceAtLeast(0L))
                if (sha256 != null) put("sha256", sha256)
            },
            keepAlive = keepAlive,
        )
    }

    private fun readJsonBodyOrRespond(
        req: ParsedHttpRequest,
        input: InputStream,
        output: OutputStream,
        keepAlive: Boolean,
    ): JsonObject? {
        val len = req.headers["content-length"]?.toIntOrNull() ?: 0
        if (len <= 0 || len > WebGuestDefaults.MAX_JSON_BODY_BYTES) {
            writeErrorJson(output, HttpStatus.BAD_REQUEST, "Nội dung JSON không hợp lệ.", keepAlive)
            return null
        }
        val text = WebGuestHttpHelpers.readExactBody(input, len)?.toString(StandardCharsets.UTF_8) ?: return null
        val obj = runCatching { Json.parseToJsonElement(text) as? JsonObject }.getOrNull()
        if (obj == null) {
            writeErrorJson(output, HttpStatus.BAD_REQUEST, "JSON sai định dạng.", keepAlive)
        }
        return obj
    }

    private fun extractUploadId(
        req: ParsedHttpRequest,
        input: InputStream,
    ): String {
        val bodyLen = req.headers["content-length"]?.toIntOrNull() ?: 0
        val bodyText =
            if (bodyLen in 1..WebGuestDefaults.MAX_JSON_BODY_BYTES) {
                WebGuestHttpHelpers.readExactBody(input, bodyLen)?.toString(StandardCharsets.UTF_8).orEmpty()
            } else {
                ""
            }
        return req.query["id"].orEmpty().trim().ifEmpty {
            WebGuestHttpHelpers.toJsonStringField(bodyText, "upload_id").orEmpty()
        }
    }

    private fun resolveUploadRelPath(
        rawName: String?,
        rawRel: String?,
    ): String {
        val rel = rawRel.orEmpty().trim()
        return if (rel.isNotEmpty()) {
            WebGuestHttpHelpers.sanitizeRelPath(rel)
        } else {
            WebGuestHttpHelpers.sanitizeFileName(rawName ?: "upload.bin")
        }
    }

    private fun writeErrorJson(
        output: OutputStream,
        status: Int,
        message: String,
        keepAlive: Boolean = false,
    ) {
        WebGuestHttpHelpers.writeJson(
            output,
            status,
            buildJsonObject {
                put("ok", false)
                put("error", message)
            },
            keepAlive = keepAlive,
        )
    }
}
