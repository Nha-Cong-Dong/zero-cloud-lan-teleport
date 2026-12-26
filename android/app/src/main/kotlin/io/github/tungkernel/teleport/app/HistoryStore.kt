package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferFailureDetail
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

/** Dữ liệu lịch sử chat và lượt truyền đã kết thúc lưu cục bộ trên đĩa. */
internal data class HistoryData(
    val chats: List<ChatEntry> = emptyList(),
    val transfers: List<TransferSnapshot> = emptyList(),
)

/** Đọc/ghi nguyên tử lịch sử chat và lịch sử truyền tệp trong `history.json`. */
internal object HistoryStore {
    const val HISTORY_FILE: String = "history.json"
    const val HISTORY_VERSION: Int = 1
    const val MAX_CHAT_ENTRIES: Int = 500
    const val MAX_TRANSFER_ENTRIES: Int = 1000
    const val MAX_TRANSFERS_PER_PEER: Int = 100
    private val jsonFormatter = Json { prettyPrint = true }

    fun load(configDir: File): HistoryData {
        val file = File(configDir, HISTORY_FILE)
        if (!file.isFile) {
            return HistoryData()
        }
        val text =
            try {
                file.readText(Charsets.UTF_8).removePrefix("\uFEFF")
            } catch (_: Exception) {
                return HistoryData()
            }
        val obj =
            try {
                Json.parseToJsonElement(text) as? JsonObject ?: return HistoryData()
            } catch (_: Exception) {
                return HistoryData()
            }
        return parseHistory(obj)
    }

    @Synchronized
    fun save(
        configDir: File,
        data: HistoryData,
    ) {
        if (!configDir.exists() && !configDir.mkdirs() && !configDir.exists()) {
            error("Không tạo được thư mục cấu hình: $configDir")
        }
        val trimmedChats = data.chats.takeLast(MAX_CHAT_ENTRIES)
        val trimmedTransfers =
            data.transfers
                .filter { isTerminalTransferStatus(it.status) }
                .takeLast(MAX_TRANSFER_ENTRIES)
        val obj =
            buildJsonObject {
                put("version", HISTORY_VERSION)
                put(
                    "chats",
                    buildJsonArray {
                        for (chat in trimmedChats) {
                            add(encodeChat(chat))
                        }
                    },
                )
                put(
                    "transfers",
                    buildJsonArray {
                        for (tx in trimmedTransfers) {
                            add(encodeTransfer(tx))
                        }
                    },
                )
            }
        val payload = jsonFormatter.encodeToString(JsonObject.serializer(), obj) + "\n"
        AtomicFile.writeAtomic(File(configDir, HISTORY_FILE), payload.toByteArray(Charsets.UTF_8))
    }

    private fun parseHistory(obj: JsonObject): HistoryData {
        val chats =
            (obj["chats"] as? JsonArray)
                ?.mapNotNull { elem -> (elem as? JsonObject)?.let(::parseChat) }
                ?.takeLast(MAX_CHAT_ENTRIES)
                .orEmpty()
        val transfers =
            (obj["transfers"] as? JsonArray)
                ?.mapNotNull { elem -> (elem as? JsonObject)?.let(::parseTransfer) }
                ?.filter { isTerminalTransferStatus(it.status) }
                ?.takeLast(MAX_TRANSFER_ENTRIES)
                .orEmpty()
        return HistoryData(chats = chats, transfers = transfers)
    }

    private fun encodeChat(entry: ChatEntry): JsonObject =
        buildJsonObject {
            put("msg_id", entry.msgId)
            put("peer_device_id", entry.peerDeviceId)
            put("outgoing", entry.outgoing)
            put("text", entry.text)
            put("timestamp_ms", entry.timestampMs)
            if (entry.status != ChatEntry.STATUS_SENT) {
                put("status", entry.status)
            }
        }

    private fun parseChat(obj: JsonObject): ChatEntry? {
        val msgId = stringOrNull(obj, "msg_id")?.takeIf { it.isNotBlank() } ?: return null
        val peerDeviceId = stringOrNull(obj, "peer_device_id")?.takeIf { it.isNotBlank() } ?: return null
        val outgoing = boolOrNull(obj, "outgoing") ?: return null
        val text = stringOrNull(obj, "text") ?: return null
        val timestampMs = longOrNull(obj, "timestamp_ms") ?: return null
        val status = stringOrNull(obj, "status")?.takeIf { it.isNotBlank() } ?: ChatEntry.STATUS_SENT
        return ChatEntry(
            msgId = msgId,
            peerDeviceId = peerDeviceId,
            outgoing = outgoing,
            text = text,
            timestampMs = timestampMs,
            status = status,
        )
    }

    private fun encodeTransfer(tx: TransferSnapshot): JsonObject =
        buildJsonObject {
            put("transfer_id", tx.transferId)
            put("peer_device_id", tx.peerDeviceId)
            put("peer_name", tx.peerName)
            put("direction", tx.direction.name)
            put("status", tx.status.name)
            put("status_message", tx.statusMessage)
            put("completed_bytes", tx.completedBytes)
            put("total_bytes", tx.totalBytes)
            put("current_file_index", tx.currentFileIndex)
            put("total_files", tx.totalFiles)
            put("current_file_name", tx.currentFileName)
            put("status_note_key", tx.statusNoteKey.name)
            put("timestamp_ms", tx.timestampMs)
            if (tx.failureDetail != null) {
                put("failure_detail", tx.failureDetail.name)
            }
            put(
                "exported_files",
                buildJsonArray {
                    for (exp in tx.exportedFiles) {
                        add(
                            buildJsonObject {
                                put("display_name", exp.displayName)
                                put("rel_path", exp.relPath)
                                put("location", exp.location)
                            },
                        )
                    }
                },
            )
            if (tx.files.isNotEmpty()) {
                put(
                    "files",
                    buildJsonArray {
                        for (f in tx.files) {
                            add(
                                buildJsonObject {
                                    put("name", f.name)
                                    put("rel_path", f.relPath)
                                    put("size", f.size)
                                    if (f.isDir) {
                                        put("is_dir", true)
                                    }
                                },
                            )
                        }
                    },
                )
            }
        }

    private fun parseTransfer(obj: JsonObject): TransferSnapshot? {
        val transferId = nonBlankString(obj, "transfer_id") ?: return null
        val peerDeviceId = nonBlankString(obj, "peer_device_id") ?: return null
        val direction = parseEnum<Direction>(obj, "direction") ?: return null
        val status = parseEnum<TransferStatus>(obj, "status") ?: return null
        val completedBytes = longOrNull(obj, "completed_bytes") ?: return null
        val totalBytes = longOrNull(obj, "total_bytes") ?: return null
        val currentFileIndex = intOrNull(obj, "current_file_index") ?: return null
        val totalFiles = intOrNull(obj, "total_files") ?: return null
        return TransferSnapshot(
            transferId = transferId,
            peerDeviceId = peerDeviceId,
            peerName = nonBlankString(obj, "peer_name") ?: peerDeviceId,
            direction = direction,
            status = status,
            statusMessage = stringOrNull(obj, "status_message").orEmpty(),
            completedBytes = completedBytes,
            totalBytes = totalBytes,
            currentFileIndex = currentFileIndex,
            totalFiles = totalFiles,
            currentFileName = stringOrNull(obj, "current_file_name").orEmpty(),
            exportedFiles = parseExportedFiles(obj),
            failureDetail = parseEnum<TransferFailureDetail>(obj, "failure_detail"),
            statusNoteKey = parseEnum<TransferNoteKey>(obj, "status_note_key") ?: TransferNoteKey.NONE,
            timestampMs = longOrNull(obj, "timestamp_ms") ?: 0L,
            files = parseFileSummaries(obj),
        )
    }

    private fun parseFileSummaries(obj: JsonObject): List<TransferFileSummary> =
        (obj["files"] as? JsonArray)
            ?.mapNotNull { elem -> (elem as? JsonObject)?.let(::parseFileSummary) }
            .orEmpty()

    private fun parseFileSummary(obj: JsonObject): TransferFileSummary? {
        val name = stringOrNull(obj, "name") ?: return null
        val relPath = stringOrNull(obj, "rel_path") ?: name
        val size = longOrNull(obj, "size") ?: 0L
        val isDir = boolOrNull(obj, "is_dir") ?: false
        return TransferFileSummary(name = name, relPath = relPath, size = size, isDir = isDir)
    }

    private fun parseExportedFiles(obj: JsonObject): List<ExportedFile> =
        (obj["exported_files"] as? JsonArray)
            ?.mapNotNull { elem -> (elem as? JsonObject)?.let(::parseExportedFile) }
            .orEmpty()

    private fun nonBlankString(
        obj: JsonObject,
        key: String,
    ): String? = stringOrNull(obj, key)?.takeIf { it.isNotBlank() }

    private inline fun <reified E : Enum<E>> parseEnum(
        obj: JsonObject,
        key: String,
    ): E? {
        val raw = stringOrNull(obj, key) ?: return null
        return runCatching { enumValueOf<E>(raw) }.getOrNull()
    }

    private fun parseExportedFile(obj: JsonObject): ExportedFile? {
        val displayName = stringOrNull(obj, "display_name") ?: return null
        val relPath = stringOrNull(obj, "rel_path") ?: return null
        val location = stringOrNull(obj, "location") ?: return null
        return ExportedFile(displayName = displayName, relPath = relPath, location = location)
    }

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

/** Bộ đệm trong RAM giữ tối đa [HistoryStore.MAX_TRANSFER_ENTRIES] lượt truyền đã kết thúc. */
internal class TransferHistoryBuffer {
    private val items = ArrayList<TransferSnapshot>()

    fun load(snapshots: List<TransferSnapshot>) {
        items.clear()
        items.addAll(
            snapshots
                .filter { isTerminalTransferStatus(it.status) }
                .takeLast(HistoryStore.MAX_TRANSFER_ENTRIES),
        )
    }

    fun removePeer(peerDeviceId: String) {
        items.removeAll { it.peerDeviceId == peerDeviceId }
    }

    fun removeTransfer(transferId: String): Boolean = items.removeAll { it.transferId == transferId }

    fun replaceTransfer(updated: TransferSnapshot): Boolean {
        val idx = items.indexOfFirst { it.transferId == updated.transferId }
        if (idx >= 0) {
            items[idx] = updated
            return true
        }
        items.add(updated)
        return true
    }

    fun clearAll() {
        items.clear()
    }

    fun recordTerminal(snap: TransferSnapshot) {
        items.removeAll { it.transferId == snap.transferId }
        items.add(snap)
        var peerCount = items.count { it.peerDeviceId == snap.peerDeviceId }
        if (peerCount > HistoryStore.MAX_TRANSFERS_PER_PEER) {
            val iter = items.iterator()
            while (iter.hasNext() && peerCount > HistoryStore.MAX_TRANSFERS_PER_PEER) {
                if (iter.next().peerDeviceId == snap.peerDeviceId) {
                    iter.remove()
                    peerCount--
                }
            }
        }
        if (items.size > HistoryStore.MAX_TRANSFER_ENTRIES) {
            val drop = items.size - HistoryStore.MAX_TRANSFER_ENTRIES
            repeat(drop) { items.removeAt(0) }
        }
    }

    fun combine(activeSnaps: List<TransferSnapshot>): List<TransferSnapshot> {
        val activeIds = activeSnaps.mapTo(HashSet(activeSnaps.size)) { it.transferId }
        val result = ArrayList<TransferSnapshot>(items.size + activeSnaps.size)
        for (hist in items) {
            if (hist.transferId !in activeIds) {
                result.add(hist)
            }
        }
        result.addAll(activeSnaps)
        return result
    }
}
