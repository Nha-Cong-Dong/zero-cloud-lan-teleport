package io.github.tungkernel.teleport.app

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.io.File

/** Quản lý lịch sử tin nhắn `chat_text` (kể cả hàng chờ ngoại tuyến) và lịch sử lượt truyền cho [TeleportNode]. */
internal class NodeHistoryManager(
    private val configDir: File,
    private val diskExecutor: DiskExecutor,
) {
    private val lock = Any()
    private val transferHistory = ArrayList<TransferSnapshot>()
    private val _chatMessages = MutableStateFlow<List<ChatEntry>>(emptyList())
    val chatMessages: StateFlow<List<ChatEntry>> = _chatMessages.asStateFlow()

    fun loadIntoEngine(transferEngine: TransferEngine) {
        val loaded = HistoryStore.load(configDir)
        synchronized(lock) {
            _chatMessages.value = loaded.chats.takeLast(HistoryStore.MAX_CHAT_ENTRIES)
            transferHistory.clear()
            transferHistory.addAll(loaded.transfers.takeLast(HistoryStore.MAX_TRANSFER_ENTRIES))
            transferEngine.loadHistorySnapshots(transferHistory.toList())
        }
    }

    fun appendChat(
        msgId: String,
        peerDeviceId: String,
        outgoing: Boolean,
        text: String,
        status: String = ChatEntry.STATUS_SENT,
    ) {
        val entry =
            ChatEntry(
                msgId = msgId,
                peerDeviceId = peerDeviceId,
                outgoing = outgoing,
                text = text,
                timestampMs = System.currentTimeMillis(),
                status = status,
            )
        synchronized(lock) {
            _chatMessages.value = (_chatMessages.value + entry).takeLast(HistoryStore.MAX_CHAT_ENTRIES)
        }
        persistAsync()
    }

    fun queuedOutgoingChats(peerDeviceId: String): List<ChatEntry> =
        synchronized(lock) {
            _chatMessages.value.filter {
                it.peerDeviceId == peerDeviceId && it.outgoing && it.status == ChatEntry.STATUS_QUEUED
            }
        }

    fun hasQueuedOutgoingChat(peerDeviceId: String): Boolean =
        _chatMessages.value.any {
            it.peerDeviceId == peerDeviceId && it.outgoing && it.status == ChatEntry.STATUS_QUEUED
        }

    fun markChatsSent(msgIds: Set<String>) {
        if (msgIds.isEmpty()) {
            return
        }
        synchronized(lock) {
            _chatMessages.value =
                _chatMessages.value.map { item ->
                    if (item.msgId in msgIds) item.copy(status = ChatEntry.STATUS_SENT) else item
                }
        }
        persistAsync()
    }

    fun recordTransfer(snapshot: TransferSnapshot) {
        synchronized(lock) {
            recordTransferHistorySnapshot(transferHistory, snapshot)
        }
        persistAsync()
    }

    fun removeChatMessage(msgId: String): Boolean {
        val removed =
            synchronized(lock) {
                val cur = _chatMessages.value
                val next = cur.filterNot { it.msgId == msgId }
                if (next.size == cur.size) {
                    false
                } else {
                    _chatMessages.value = next
                    true
                }
            }
        if (removed) persistAsync()
        return removed
    }

    fun removeTransfer(transferId: String): Boolean {
        val removed = synchronized(lock) { transferHistory.removeAll { it.transferId == transferId } }
        if (removed) persistAsync()
        return removed
    }

    /**
     * Xóa một ảnh/tệp cụ thể trong lượt truyền nhiều mục đã kết thúc.
     * Trả về `Pair(cóThayĐổi, bảnCậpNhậtHoặcNullNếuĐãXóaCảLượt)`.
     */
    fun removeTransferItem(
        transferId: String,
        itemIndex: Int,
        location: String? = null,
    ): Pair<Boolean, TransferSnapshot?> {
        val result =
            synchronized(lock) {
                val idx = transferHistory.indexOfFirst { it.transferId == transferId }
                if (idx < 0) return@synchronized false to null
                val updated = removeItemFromTransferSnapshot(transferHistory[idx], itemIndex, location)
                if (updated == null) {
                    transferHistory.removeAt(idx)
                    true to null
                } else {
                    transferHistory[idx] = updated
                    true to updated
                }
            }
        if (result.first) persistAsync()
        return result
    }

    fun removeForPeer(peerDeviceId: String) {
        synchronized(lock) {
            _chatMessages.value = _chatMessages.value.filter { it.peerDeviceId != peerDeviceId }
            transferHistory.removeAll { it.peerDeviceId == peerDeviceId }
        }
        persistAsync()
    }

    fun clearAll() {
        synchronized(lock) {
            _chatMessages.value = emptyList()
            transferHistory.clear()
        }
        persistAsync()
    }

    private fun persistAsync() {
        val data =
            synchronized(lock) {
                HistoryData(
                    chats = _chatMessages.value.toList(),
                    transfers = transferHistory.toList(),
                )
            }
        diskExecutor.enqueue { HistoryStore.save(configDir, data) }
    }
}

internal fun removeItemFromTransferSnapshot(
    snap: TransferSnapshot,
    itemIndex: Int,
    location: String?,
): TransferSnapshot? {
    if (snap.totalFiles <= 1) return null
    val expDrop = resolveExportedDropIndex(snap.exportedFiles, itemIndex, location)
    val fileDrop = resolveFileDropIndex(snap.files, snap.exportedFiles.getOrNull(expDrop), itemIndex)
    val nextExported = dropIndexIfValid(snap.exportedFiles, expDrop)
    val droppedSize = snap.files.getOrNull(fileDrop)?.size?.coerceAtLeast(0L) ?: 0L
    val nextFiles = dropIndexIfValid(snap.files, fileDrop)
    val nextTotalFiles = (snap.totalFiles - 1).coerceAtLeast(0)
    if (nextTotalFiles <= 0) return null
    val nextTotalBytes = (snap.totalBytes - droppedSize).coerceAtLeast(0L)
    val nextName =
        nextFiles.firstOrNull()?.name
            ?: nextExported.firstOrNull()?.displayName
            ?: snap.currentFileName
    return snap.copy(
        totalFiles = nextTotalFiles,
        totalBytes = nextTotalBytes,
        completedBytes = snap.completedBytes.coerceAtMost(nextTotalBytes),
        currentFileName = nextName,
        exportedFiles = nextExported,
        files = nextFiles,
    )
}

private fun resolveExportedDropIndex(
    exportedFiles: List<ExportedFile>,
    itemIndex: Int,
    location: String?,
): Int =
    when {
        !location.isNullOrBlank() -> exportedFiles.indexOfFirst { it.location == location }
        itemIndex in exportedFiles.indices -> itemIndex
        else -> -1
    }

private fun resolveFileDropIndex(
    files: List<TransferFileSummary>,
    droppedExp: ExportedFile?,
    itemIndex: Int,
): Int {
    if (droppedExp != null) {
        val strippedRel = droppedExp.relPath.substringAfter('/', droppedExp.relPath)
        val byRel =
            files.indexOfFirst {
                it.relPath == droppedExp.relPath ||
                    it.relPath == strippedRel ||
                    droppedExp.relPath.endsWith("/${it.relPath}") ||
                    it.name == droppedExp.displayName
            }
        if (byRel >= 0) return byRel
    }
    return if (itemIndex in files.indices) itemIndex else -1
}

private fun <T> dropIndexIfValid(
    list: List<T>,
    dropIndex: Int,
): List<T> = if (dropIndex >= 0) list.filterIndexed { i, _ -> i != dropIndex } else list
