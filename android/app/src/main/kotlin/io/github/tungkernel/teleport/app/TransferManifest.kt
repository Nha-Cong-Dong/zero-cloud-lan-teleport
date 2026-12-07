package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Filenames
import io.github.tungkernel.teleport.core.TransferSessionState
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.trust.AtomicFile
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.longOrNull
import kotlinx.serialization.json.put
import java.io.File

/** Bản ghi bền lưu thông tin lượt nhận đang dở (`transfer.json`) để nối lại sau khi khởi động lại app. */
internal data class PendingReceiveManifest(
    val transferId: String,
    val peerDeviceId: String,
    val peerName: String,
    val currentFileIndex: Int,
    val resumeSeq: Long,
    val updatedAtMs: Long,
    val files: List<FileEntry>,
)

/** Đọc/ghi nguyên tử `transfer.json` trong thư mục tạm của từng lượt nhận. */
internal object TransferManifestStore {
    const val MANIFEST_FILE: String = "transfer.json"
    const val RESUME_TTL_MS: Long = 24L * 60L * 60L * 1000L
    const val FUTURE_SKEW_MS: Long = 5L * 60L * 1000L
    private val jsonFormatter = Json { prettyPrint = true }

    fun save(
        transferDir: File,
        manifest: PendingReceiveManifest,
    ) {
        if (!transferDir.exists() && !transferDir.mkdirs() && !transferDir.exists()) {
            error("Không tạo được thư mục tạm: $transferDir")
        }
        val obj =
            buildJsonObject {
                put("transfer_id", manifest.transferId)
                put("peer_device_id", manifest.peerDeviceId)
                put("peer_name", manifest.peerName)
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
            }
        val payload = jsonFormatter.encodeToString(JsonObject.serializer(), obj) + "\n"
        AtomicFile.writeAtomic(File(transferDir, MANIFEST_FILE), payload.toByteArray(Charsets.UTF_8))
    }

    fun load(transferDir: File): PendingReceiveManifest? {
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
        return parseManifest(obj)
    }

    private fun parseManifest(obj: JsonObject): PendingReceiveManifest? {
        val transferId = stringOrNull(obj, "transfer_id")?.takeIf { it.isNotBlank() } ?: return null
        val peerDeviceId = stringOrNull(obj, "peer_device_id")?.takeIf { it.isNotBlank() } ?: return null
        val peerName = stringOrNull(obj, "peer_name")?.takeIf { it.isNotBlank() } ?: peerDeviceId
        val currentFileIndex = intOrNull(obj, "current_file_index") ?: return null
        val resumeSeq = longOrNull(obj, "resume_seq")?.takeIf { it >= 1L } ?: return null
        val updatedAtMs = longOrNull(obj, "updated_at_ms")?.takeIf { it > 0L } ?: return null
        val filesArr = obj["files"] as? JsonArray ?: return null
        if (filesArr.isEmpty() || currentFileIndex !in 0 until filesArr.size) {
            return null
        }
        val files = ArrayList<FileEntry>(filesArr.size)
        for (elem in filesArr) {
            val item = elem as? JsonObject ?: return null
            val entry = parseFileEntry(item) ?: return null
            files.add(entry)
        }
        return PendingReceiveManifest(
            transferId = transferId,
            peerDeviceId = peerDeviceId,
            peerName = peerName,
            currentFileIndex = currentFileIndex,
            resumeSeq = resumeSeq,
            updatedAtMs = updatedAtMs,
            files = files,
        )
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
    manifest: PendingReceiveManifest,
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
    ).apply {
        stagingSession = session
        releasedGuard.set(true)
    }
}

internal fun buildManifestFromTransfer(
    transfer: ActiveTransfer,
    nowMs: Long,
): PendingReceiveManifest {
    val st = transfer.state
    return PendingReceiveManifest(
        transferId = st.transferId,
        peerDeviceId = st.peerDeviceId,
        peerName = transfer.peerName,
        currentFileIndex = st.currentFileIndex,
        resumeSeq = st.resumeSeq,
        updatedAtMs = nowMs,
        files = st.files.map { it.entry },
    )
}

internal fun detachTransferOnShutdown(
    transfer: ActiveTransfer,
    stagingRoot: File,
    diskExecutor: DiskExecutor,
    nowMs: Long,
): CleanupResources {
    val st = transfer.state
    val preserve =
        st.direction == Direction.RECEIVE &&
            (st.status == TransferStatus.TRANSFERRING || st.status == TransferStatus.RECONNECTING)
    if (preserve) {
        val manifest = buildManifestFromTransfer(transfer, nowMs)
        val dir = File(stagingRoot, st.transferId)
        diskExecutor.enqueue { TransferManifestStore.save(dir, manifest) }
    }
    return detachTransferResourcesLocked(transfer, deleteStaging = !preserve)
}
