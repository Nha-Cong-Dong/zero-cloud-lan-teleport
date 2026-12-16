package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Filenames
import io.github.tungkernel.teleport.core.TransferSessionState
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.trust.AtomicFile
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer

/** Bản ghi bền lưu thông tin lượt truyền đang dở (`transfer.json`) để nối lại sau khi khởi động lại app. */
internal data class PendingTransferManifest(
    val transferId: String,
    val peerDeviceId: String,
    val peerName: String,
    val currentFileIndex: Int,
    val resumeSeq: Long,
    val updatedAtMs: Long,
    val files: List<FileEntry>,
    val direction: Direction = Direction.RECEIVE,
    val sources: List<SendSourceDescriptor?> = emptyList(),
)

/** Đọc/ghi nguyên tử `transfer.json` trong thư mục tạm của từng lượt truyền. */
internal object TransferManifestStore {
    const val MANIFEST_FILE: String = "transfer.json"
    const val VERIFIED_LOG_FILE: String = "verified.log"
    const val MANIFEST_CHECKPOINT_INTERVAL: Int = 16
    const val RESUME_TTL_MS: Long = 24L * 60L * 60L * 1000L
    const val FUTURE_SKEW_MS: Long = 5L * 60L * 1000L
    private const val VERIFIED_ENTRY_BYTES: Int = 4
    private val jsonFormatter = Json { prettyPrint = false }

    /**
     * Ghi nhận tiến độ tệp hiện tại: chỉ ghi đầy đủ `transfer.json` tại các mốc checkpoint
     * (mỗi 16 tệp, tệp đầu/lớn hoặc khi `forceFull=true`), còn ở giữa nối 4 byte vào `verified.log`
     * để tránh viết lại nguyên tử toàn bộ danh sách tệp O(N²) trên lô hàng trăm tệp nhỏ.
     */
    fun recordProgress(
        transferDir: File,
        manifest: PendingTransferManifest,
        forceFull: Boolean = false,
    ) {
        val manifestFile = File(transferDir, MANIFEST_FILE)
        val needFull =
            forceFull ||
                !manifestFile.isFile ||
                manifest.currentFileIndex == 0 ||
                manifest.files.size <= MANIFEST_CHECKPOINT_INTERVAL ||
                manifest.currentFileIndex % MANIFEST_CHECKPOINT_INTERVAL == 0
        if (needFull) {
            save(transferDir, manifest)
            val logFile = File(transferDir, VERIFIED_LOG_FILE)
            if (logFile.exists()) {
                logFile.delete()
            }
            return
        }
        val buf = ByteBuffer.allocate(VERIFIED_ENTRY_BYTES).putInt(manifest.currentFileIndex).array()
        FileOutputStream(File(transferDir, VERIFIED_LOG_FILE), true).use { fos ->
            fos.write(buf)
            fos.flush()
        }
    }

    fun save(
        transferDir: File,
        manifest: PendingTransferManifest,
    ) {
        if (!transferDir.exists() && !transferDir.mkdirs() && !transferDir.exists()) {
            error("Không tạo được thư mục tạm: $transferDir")
        }
        val obj =
            buildJsonObject {
                put("transfer_id", manifest.transferId)
                put("peer_device_id", manifest.peerDeviceId)
                put("peer_name", manifest.peerName)
                put("direction", manifest.direction.wire)
                put("current_file_index", manifest.currentFileIndex)
                put("resume_seq", manifest.resumeSeq)
                put("updated_at_ms", manifest.updatedAtMs)
                put(
                    "files",
                    buildJsonArray {
                        for (entry in manifest.files) {
                            add(entry.toJsonObject())
                        }
                    },
                )
                if (manifest.direction == Direction.SEND) {
                    put(
                        "sources",
                        buildJsonArray {
                            for (src in manifest.sources) {
                                if (src == null) {
                                    add(JsonNull)
                                } else {
                                    add(
                                        buildJsonObject {
                                            put("kind", src.kind)
                                            put("location", src.location)
                                        },
                                    )
                                }
                            }
                        },
                    )
                }
            }
        val payload = jsonFormatter.encodeToString(JsonObject.serializer(), obj) + "\n"
        AtomicFile.writeAtomic(File(transferDir, MANIFEST_FILE), payload.toByteArray(Charsets.UTF_8))
    }

    fun load(transferDir: File): PendingTransferManifest? {
        val file = File(transferDir, MANIFEST_FILE)
        if (!file.isFile) {
            return null
        }
        val text =
            try {
                file.readText(Charsets.UTF_8).removePrefix("\uFEFF")
            } catch (_: Exception) {
                return null
            }
        val obj =
            try {
                Json.parseToJsonElement(text) as? JsonObject ?: return null
            } catch (_: Exception) {
                return null
            }
        val parsed = parseManifest(obj) ?: return null
        val loggedIndex = readLatestVerifiedLogIndex(transferDir, parsed.files.size)
        return if (loggedIndex != null && loggedIndex > parsed.currentFileIndex) {
            parsed.copy(currentFileIndex = loggedIndex)
        } else {
            parsed
        }
    }

    private fun readLatestVerifiedLogIndex(
        transferDir: File,
        fileCount: Int,
    ): Int? {
        val logFile = File(transferDir, VERIFIED_LOG_FILE)
        if (!logFile.isFile) {
            return null
        }
        val raw = runCatching { logFile.readBytes() }.getOrNull() ?: return null
        val entries = raw.size / VERIFIED_ENTRY_BYTES
        if (entries <= 0) {
            return null
        }
        val bb = ByteBuffer.wrap(raw, 0, entries * VERIFIED_ENTRY_BYTES)
        var best: Int? = null
        repeat(entries) {
            val idx = bb.int
            if (idx in 0 until fileCount && (best == null || idx > best!!)) {
                best = idx
            }
        }
        return best
    }

    private fun parseManifest(obj: JsonObject): PendingTransferManifest? {
        val transferId = nonBlankString(obj, "transfer_id") ?: return null
        val peerDeviceId = nonBlankString(obj, "peer_device_id") ?: return null
        val peerName = nonBlankString(obj, "peer_name") ?: peerDeviceId
        val direction = parseDirection(obj) ?: return null
        val currentFileIndex = intOrNull(obj, "current_file_index") ?: return null
        val resumeSeq = parseResumeSeq(obj, direction) ?: return null
        val updatedAtMs = longOrNull(obj, "updated_at_ms")?.takeIf { it > 0L } ?: return null
        val files = parseFileList(obj["files"] as? JsonArray) ?: return null
        if (currentFileIndex !in files.indices) {
            return null
        }
        val sources =
            if (direction == Direction.SEND) {
                parseSources(obj["sources"] as? JsonArray, files.size) ?: return null
            } else {
                emptyList()
            }
        return PendingTransferManifest(
            transferId = transferId,
            peerDeviceId = peerDeviceId,
            peerName = peerName,
            currentFileIndex = currentFileIndex,
            resumeSeq = resumeSeq,
            updatedAtMs = updatedAtMs,
            files = files,
            direction = direction,
            sources = sources,
        )
    }

    private fun nonBlankString(
        obj: JsonObject,
        key: String,
    ): String? = stringOrNull(obj, key)?.takeIf { it.isNotBlank() }

    private fun parseResumeSeq(
        obj: JsonObject,
        direction: Direction,
    ): Long? {
        val minSeq = if (direction == Direction.RECEIVE) 1L else 0L
        return longOrNull(obj, "resume_seq")?.takeIf { it >= minSeq }
    }

    private fun parseFileList(arr: JsonArray?): List<FileEntry>? {
        if (arr == null || arr.isEmpty()) {
            return null
        }
        val files = ArrayList<FileEntry>(arr.size)
        for (elem in arr) {
            val item = elem as? JsonObject ?: return null
            val entry = parseFileEntry(item) ?: return null
            files.add(entry)
        }
        return files
    }

    private fun parseDirection(obj: JsonObject): Direction? {
        val raw = obj["direction"] ?: return Direction.RECEIVE
        val wire = (raw as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return null
        return when (wire) {
            Direction.RECEIVE.wire -> Direction.RECEIVE
            Direction.SEND.wire -> Direction.SEND
            else -> null
        }
    }

    private fun parseSources(
        arr: JsonArray?,
        expectedSize: Int,
    ): List<SendSourceDescriptor?>? {
        if (arr == null || arr.size != expectedSize) {
            return null
        }
        val out = ArrayList<SendSourceDescriptor?>(expectedSize)
        for (elem in arr) {
            val item = elem as? JsonObject ?: return null
            val kind = stringOrNull(item, "kind")?.takeIf { it.isNotBlank() } ?: return null
            val location = stringOrNull(item, "location")?.takeIf { it.isNotBlank() } ?: return null
            out.add(SendSourceDescriptor(kind = kind, location = location))
        }
        return out
    }

    private fun parseFileEntry(obj: JsonObject): FileEntry? =
        runCatching {
            val name = stringOrNull(obj, "name") ?: return@runCatching null
            val size = longOrNull(obj, "size") ?: return@runCatching null
            val mtime = longOrNull(obj, "mtime") ?: return@runCatching null
            val relPath = stringOrNull(obj, "rel_path") ?: ""
            val isDir = boolOrNull(obj, "is_dir") ?: false
            FileEntry(name = name, size = size, mtime = mtime, relPath = relPath, isDir = isDir)
        }.getOrNull()

    private fun stringOrNull(
        obj: JsonObject,
        key: String,
    ): String? = (obj[key] as? JsonPrimitive)?.takeIf { it.isString }?.content

    private fun boolOrNull(
        obj: JsonObject,
        key: String,
    ): Boolean? = (obj[key] as? JsonPrimitive)?.takeIf { !it.isString }?.booleanOrNull

    private fun intOrNull(
        obj: JsonObject,
        key: String,
    ): Int? = (obj[key] as? JsonPrimitive)?.takeIf { !it.isString }?.intOrNull

    private fun longOrNull(
        obj: JsonObject,
        key: String,
    ): Long? = (obj[key] as? JsonPrimitive)?.takeIf { !it.isString }?.longOrNull
}

internal suspend fun restorePendingReceiveTransfer(
    manifest: PendingTransferManifest,
    stagingRoot: File,
    diskExecutor: DiskExecutor,
    exporterProvider: () -> ReceiveExporter,
    language: String,
): ActiveTransfer {
    val cleanedPaths = Filenames.dedupeOfferPaths(manifest.files.map { it.relPath.ifBlank { it.name } })
    val fileStates = buildTransferFileStates(manifest.files, cleanedPaths)
    for (idx in 0 until manifest.currentFileIndex) {
        val fs = fileStates[idx]
        fs.verified = true
        for (b in 0 until fs.blockCount) {
            fs.bitfield.set(b)
        }
    }
    val state =
        TransferSessionState(
            transferId = manifest.transferId,
            peerDeviceId = manifest.peerDeviceId,
            direction = Direction.RECEIVE,
            files = fileStates,
            status = TransferStatus.RECONNECTING,
            currentFileIndex = manifest.currentFileIndex,
            resumeSeq = manifest.resumeSeq,
        )
    val targetState = fileStates[manifest.currentFileIndex]
    val session =
        StagingFileSession(
            transferDir = File(stagingRoot, manifest.transferId),
            transferId = manifest.transferId,
            fileIndex = manifest.currentFileIndex,
            fileSize = targetState.entry.size,
            relPath = targetState.sanitizedRelPath,
            isDir = targetState.entry.isDir,
        )
    diskExecutor.submit { session.openOrResume() }
    syncBitfieldSnapshot(targetState, session.bitfield)
    return ActiveTransfer(
        state = state,
        peerName = manifest.peerName,
        sendSources = emptyList(),
        exporter = exporterProvider(),
        statusNoteKey = TransferNoteKey.RECONNECTING,
        statusNote = formatTransferNote(TransferNoteKey.RECONNECTING, language),
        createdAtMs = manifest.updatedAtMs,
    ).apply {
        stagingSession = session
        releasedGuard.set(true)
    }
}

internal fun restorePendingSendTransfer(
    manifest: PendingTransferManifest,
    sendSourceResolver: (SendSourceDescriptor, FileEntry) -> SendFileSource?,
    language: String,
): ActiveTransfer? {
    if (manifest.sources.size != manifest.files.size) {
        return null
    }
    val resolvedSources = ArrayList<SendFileSource>(manifest.files.size)
    for (idx in manifest.files.indices) {
        val desc = manifest.sources[idx]
        val resolved = if (desc != null) sendSourceResolver(desc, manifest.files[idx]) else null
        if (resolved == null) {
            for (opened in resolvedSources) {
                runCatching { opened.close() }
            }
            return null
        }
        resolvedSources.add(resolved)
    }
    val cleanedPaths = Filenames.dedupeOfferPaths(manifest.files.map { it.relPath.ifBlank { it.name } })
    val fileStates = buildTransferFileStates(manifest.files, cleanedPaths)
    for (idx in 0 until manifest.currentFileIndex) {
        val fs = fileStates[idx]
        fs.verified = true
        for (b in 0 until fs.blockCount) {
            fs.bitfield.set(b)
        }
    }
    val state =
        TransferSessionState(
            transferId = manifest.transferId,
            peerDeviceId = manifest.peerDeviceId,
            direction = Direction.SEND,
            files = fileStates,
            status = TransferStatus.RECONNECTING,
            currentFileIndex = manifest.currentFileIndex,
            resumeSeq = manifest.resumeSeq,
        )
    return ActiveTransfer(
        state = state,
        peerName = manifest.peerName,
        sendSources = resolvedSources,
        exporter = null,
        statusNoteKey = TransferNoteKey.WAITING_RESUME,
        statusNote = formatTransferNote(TransferNoteKey.WAITING_RESUME, language),
        createdAtMs = manifest.updatedAtMs,
    ).apply {
        releasedGuard.set(true)
    }
}

internal fun buildManifestFromTransfer(
    transfer: ActiveTransfer,
    nowMs: Long,
): PendingTransferManifest? {
    val st = transfer.state
    val sources =
        if (st.direction == Direction.SEND) {
            val descriptors = transfer.sendSources.map { it.persistenceDescriptor }
            if (descriptors.size != st.files.size || descriptors.any { it == null }) {
                return null
            }
            descriptors
        } else {
            emptyList()
        }
    return PendingTransferManifest(
        transferId = st.transferId,
        peerDeviceId = st.peerDeviceId,
        peerName = transfer.peerName,
        currentFileIndex = st.currentFileIndex,
        resumeSeq = st.resumeSeq,
        updatedAtMs = nowMs,
        files = st.files.map { it.entry },
        direction = st.direction,
        sources = sources,
    )
}

internal fun detachTransferOnShutdown(
    transfer: ActiveTransfer,
    stagingRoot: File,
    diskExecutor: DiskExecutor,
    nowMs: Long,
): CleanupResources {
    val st = transfer.state
    val canPreserve =
        (st.direction == Direction.RECEIVE || st.direction == Direction.SEND) &&
            (
                st.status == TransferStatus.TRANSFERRING ||
                    st.status == TransferStatus.PAUSED ||
                    st.status == TransferStatus.RECONNECTING
            )
    val manifest = if (canPreserve) buildManifestFromTransfer(transfer, nowMs) else null
    val dir = File(stagingRoot, st.transferId)
    val preserve = manifest != null
    if (manifest != null) {
        diskExecutor.enqueue { TransferManifestStore.save(dir, manifest) }
    }
    return detachTransferResourcesLocked(
        transfer = transfer,
        deleteStaging = !preserve,
        transferDir = dir,
    )
}
