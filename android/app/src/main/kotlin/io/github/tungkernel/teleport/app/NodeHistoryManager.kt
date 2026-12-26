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
