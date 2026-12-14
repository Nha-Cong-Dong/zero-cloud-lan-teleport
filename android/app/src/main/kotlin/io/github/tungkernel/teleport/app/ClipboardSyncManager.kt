package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.ClipAssembler
import io.github.tungkernel.teleport.core.ClipKind
import io.github.tungkernel.teleport.core.ClipReady
import io.github.tungkernel.teleport.core.Clipboard
import io.github.tungkernel.teleport.core.ClipboardCodec
import io.github.tungkernel.teleport.core.LoopGuard
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.util.UUID

/** Một mục trong lịch sử bộ nhớ tạm cục bộ (chỉ giữ trên RAM theo mvp N9, không ghi đĩa). */
data class LocalClipboardItem(
    val clipId: String,
    val peerDeviceId: String,
    val peerName: String,
    val outgoing: Boolean,
    val kind: ClipKind,
    val text: String?,
    val pngBytes: ByteArray?,
    val timestampMs: Long,
) {
    val byteSize: Int
        get() = (text?.toByteArray(Charsets.UTF_8)?.size ?: 0) + (pngBytes?.size ?: 0)

    override fun toString(): String =
        "LocalClipboardItem(clipId=$clipId, peerDeviceId=$peerDeviceId, outgoing=$outgoing, kind=$kind)"

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is LocalClipboardItem) return false
        return clipId == other.clipId &&
            peerDeviceId == other.peerDeviceId &&
            outgoing == other.outgoing &&
            kind == other.kind &&
            text == other.text &&
            timestampMs == other.timestampMs &&
            (
                (pngBytes == null && other.pngBytes == null) ||
                    (pngBytes != null && other.pngBytes != null && pngBytes.contentEquals(other.pngBytes))
            )
    }

    override fun hashCode(): Int {
        var result = clipId.hashCode()
        result = 31 * result + peerDeviceId.hashCode()
        result = 31 * result + outgoing.hashCode()
        result = 31 * result + kind.hashCode()
        result = 31 * result + (text?.hashCode() ?: 0)
        result = 31 * result + (pngBytes?.contentHashCode() ?: 0)
        result = 31 * result + timestampMs.hashCode()
        return result
    }
}

/** Điều phối đồng bộ clipboard 2 chiều (văn bản + ảnh PNG) qua `:core` `ClipboardCodec`/`ClipAssembler`/`LoopGuard`. */
class ClipboardSyncManager(
    private val settingsProvider: () -> AppSettings,
    private val sendControl: suspend (String, Clipboard) -> Unit,
    private val monotonicSec: () -> Double = { System.nanoTime().toDouble() / NANOS_PER_SEC },
) {
    private val lock = Any()
    private val assembler = ClipAssembler()
    private val loopGuard = LoopGuard()
    private val historyItems = ArrayList<LocalClipboardItem>()

    private val _history = MutableStateFlow<List<LocalClipboardItem>>(emptyList())
    val history: StateFlow<List<LocalClipboardItem>> = _history.asStateFlow()

    @Volatile
    private var onRemoteClipReady: ((ClipReady, String) -> Unit)? = null

    fun setOnRemoteClipReady(listener: ((ClipReady, String) -> Unit)?) {
        onRemoteClipReady = listener
    }

    fun onIncomingMessage(
        peerDeviceId: String,
        peerName: String,
        message: Clipboard,
    ) {
        if (peerDeviceId !in settingsProvider().clipboardPeerIds) {
            return
        }
        val readyList =
            synchronized(lock) {
                assembler.feed(peerDeviceId, message, monotonicSec()).filterIsInstance<ClipReady>()
            }
        for (ready in readyList) {
            val fp =
                if (ready.kind == ClipKind.TEXT && ready.textContent != null) {
                    ClipboardCodec.textFingerprint(ready.textContent!!)
                } else {
                    ready.sha256
                }
            synchronized(lock) {
                loopGuard.remoteWritten(fp, ready.sha256)
                recordHistoryLocked(
                    LocalClipboardItem(
                        clipId = ready.clipId,
                        peerDeviceId = peerDeviceId,
                        peerName = peerName,
                        outgoing = false,
                        kind = ready.kind,
                        text = ready.textContent,
                        pngBytes = ready.binaryContent,
                        timestampMs = System.currentTimeMillis(),
                    ),
                )
            }
            onRemoteClipReady?.invoke(ready, peerName)
        }
    }

    suspend fun pushText(
        peerDeviceId: String,
        peerName: String,
        text: String,
        bypassLoopGuard: Boolean = true,
    ): Boolean {
        val normalized = ClipboardCodec.normalizeText(text)
        if (normalized.isEmpty()) {
            return false
        }
        val fp = ClipboardCodec.textFingerprint(normalized)
        val shouldSend =
            synchronized(lock) {
                if (bypassLoopGuard) {
                    loopGuard.remoteWritten(fp)
                    true
                } else {
                    loopGuard.localChanged(fp)
                }
            }
        if (!shouldSend) {
            return false
        }
        val clipId = UUID.randomUUID().toString().replace("-", "")
        val chunks = ClipboardCodec.splitTextClip(clipId, normalized)
        for (chunk in chunks) {
            sendControl(peerDeviceId, chunk)
        }
        synchronized(lock) {
            recordHistoryLocked(
                LocalClipboardItem(
                    clipId = clipId,
                    peerDeviceId = peerDeviceId,
                    peerName = peerName,
                    outgoing = true,
                    kind = ClipKind.TEXT,
                    text = normalized,
                    pngBytes = null,
                    timestampMs = System.currentTimeMillis(),
                ),
            )
        }
        return true
    }

    suspend fun pushPng(
        peerDeviceId: String,
        peerName: String,
        pngBytes: ByteArray,
        bypassLoopGuard: Boolean = true,
    ): Boolean {
        if (pngBytes.isEmpty()) {
            return false
        }
        val clipId = UUID.randomUUID().toString().replace("-", "")
        val chunks = ClipboardCodec.splitPngClip(clipId, pngBytes)
        val sha = chunks.first().sha256
        val shouldSend =
            synchronized(lock) {
                if (bypassLoopGuard) {
                    loopGuard.remoteWritten(sha)
                    true
                } else {
                    loopGuard.localChanged(sha)
                }
            }
        if (!shouldSend) {
            return false
        }
        for (chunk in chunks) {
            sendControl(peerDeviceId, chunk)
        }
        synchronized(lock) {
            recordHistoryLocked(
                LocalClipboardItem(
                    clipId = clipId,
                    peerDeviceId = peerDeviceId,
                    peerName = peerName,
                    outgoing = true,
                    kind = ClipKind.PNG,
                    text = null,
                    pngBytes = pngBytes.copyOf(),
                    timestampMs = System.currentTimeMillis(),
                ),
            )
        }
        return true
    }

    fun onPeerDisconnected(peerDeviceId: String) {
        synchronized(lock) {
            assembler.linkLost(peerDeviceId)
        }
    }

    fun clearHistory() {
        synchronized(lock) {
            historyItems.clear()
            loopGuard.reset()
            _history.value = emptyList()
        }
    }

    private fun recordHistoryLocked(item: LocalClipboardItem) {
        historyItems.removeAll { it.clipId == item.clipId }
        historyItems.add(0, item)
        while (historyItems.size > MAX_HISTORY_ITEMS) {
            historyItems.removeAt(historyItems.lastIndex)
        }
        var total = historyItems.sumOf { it.byteSize }
        while (total > MAX_HISTORY_BYTES && historyItems.size > 1) {
            val dropped = historyItems.removeAt(historyItems.lastIndex)
            total -= dropped.byteSize
        }
        _history.value = historyItems.toList()
    }

    companion object {
        const val MAX_HISTORY_ITEMS: Int = 25
        const val MAX_HISTORY_BYTES: Int = 32 * 1024 * 1024
        private const val NANOS_PER_SEC: Double = 1_000_000_000.0
    }
}
