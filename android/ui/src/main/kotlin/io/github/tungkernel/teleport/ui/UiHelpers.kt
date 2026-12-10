package io.github.tungkernel.teleport.ui

import android.net.Uri
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Links
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.net.TeleportClient
import java.net.URLDecoder
import java.util.Locale

private const val UNIT_STEP = 1024.0
private const val KIB_LIMIT = 1024L
private const val MIB_LIMIT = 1024L * 1024L
private const val GIB_LIMIT = 1024L * 1024L * 1024L

/** Dữ liệu được gửi sang ZCL Teleport qua Android Share Sheet. */
sealed interface PendingShare {
    data class Text(
        val text: String,
    ) : PendingShare

    data class Files(
        val uris: List<Uri>,
    ) : PendingShare
}

/** Địa chỉ IPv4 + cổng đã kiểm tra từ ô nhập thủ công trên Radar. */
data class ManualEndpoint(
    val ip: String,
    val port: Int,
)

/** Phân tích chuỗi `ip` hoặc `ip:port`; trả `null` nếu IPv4 sai hoặc cổng ngoài `1..65535`. */
fun parseManualHostPort(
    raw: String,
    defaultPort: Int = TeleportClient.DEFAULT_PORT,
): ManualEndpoint? {
    val trimmed = raw.trim()
    if (trimmed.isEmpty()) {
        return null
    }
    val colonIdx = trimmed.lastIndexOf(':')
    val host: String
    val port: Int
    if (colonIdx > 0) {
        host = trimmed.substring(0, colonIdx).trim()
        val parsedPort = trimmed.substring(colonIdx + 1).trim().toIntOrNull() ?: return null
        if (parsedPort !in Links.MIN_PORT..Links.MAX_PORT) {
            return null
        }
        port = parsedPort
    } else {
        host = trimmed
        port = defaultPort
    }
    val pair = runCatching { Links.checkEndpoint(host, port) }.getOrNull() ?: return null
    return ManualEndpoint(ip = pair.first, port = pair.second)
}

/** Định dạng kích thước byte theo B / KiB / MiB / GiB gọn gàng cho thẻ truyền tệp. */
fun formatByteSize(bytes: Long): String {
    val safe = bytes.coerceAtLeast(0L)
    return when {
        safe < KIB_LIMIT -> "$safe B"
        safe < MIB_LIMIT -> String.format(Locale.US, "%.1f KiB", safe.toDouble() / UNIT_STEP)
        safe < GIB_LIMIT ->
            String.format(Locale.US, "%.1f MiB", safe.toDouble() / (UNIT_STEP * UNIT_STEP))
        else ->
            String.format(
                Locale.US,
                "%.2f GiB",
                safe.toDouble() / (UNIT_STEP * UNIT_STEP * UNIT_STEP),
            )
    }
}

/** Mục hiển thị đã trộn theo thời gian trên dòng chat (tin nhắn hoặc lượt truyền tệp). */
sealed interface ChatTimelineItem {
    val key: String
    val timestampMs: Long

    data class Message(
        val entry: ChatEntry,
    ) : ChatTimelineItem {
        override val key: String = "msg_${entry.msgId}"
        override val timestampMs: Long = entry.timestampMs
    }

    data class Transfer(
        val snapshot: TransferSnapshot,
    ) : ChatTimelineItem {
        override val key: String = "tx_${snapshot.transferId}"
        override val timestampMs: Long = snapshot.timestampMs
    }
}

/** Trộn danh sách tin nhắn và lượt truyền tệp theo đúng thứ tự thời gian tăng dần. */
fun mergeChatTimeline(
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
): List<ChatTimelineItem> =
    (messages.map { ChatTimelineItem.Message(it) } + transfers.map { ChatTimelineItem.Transfer(it) })
        .sortedBy { it.timestampMs }

fun filterMessagesForPeer(
    all: List<ChatEntry>,
    peerDeviceId: String,
): List<ChatEntry> = all.filter { it.peerDeviceId == peerDeviceId }

fun filterTransfersForPeer(
    all: List<TransferSnapshot>,
    peerDeviceId: String,
): List<TransferSnapshot> = all.filter { it.peerDeviceId == peerDeviceId }

/** Định dạng số lượng mục đang chờ gửi từ Share Sheet theo ngôn ngữ hiện hành. */
fun formatShareItemsCount(
    copy: UiCopy,
    count: Int,
): String = String.format(Locale.US, copy.shareItemsCountTemplate, count.coerceAtLeast(0))

/** Rút gọn URI thư mục SAF (`content://...`) thành tên thư mục dễ đọc cho màn hình Cài đặt. */
fun formatSafTreeLabel(rawUri: String?): String? {
    val trimmed = rawUri?.trim()?.takeIf { it.isNotEmpty() } ?: return null
    val decoded = runCatching { URLDecoder.decode(trimmed, "UTF-8") }.getOrDefault(trimmed)
    val colonIdx = decoded.lastIndexOf(':')
    val segment =
        if (colonIdx >= 0 && colonIdx + 1 < decoded.length) {
            decoded.substring(colonIdx + 1)
        } else {
            decoded.substringAfterLast('/')
        }
    return segment.trim('/').ifEmpty { decoded }
}

/** Trả về tên màu nhấn theo ngôn ngữ hiện hành của [copy]. */
fun accentLabelFor(
    copy: UiCopy,
    accent: String,
): String =
    when (accent) {
        AppSettings.ACCENT_OCEAN -> copy.accentOcean
        AppSettings.ACCENT_FOREST -> copy.accentForest
        AppSettings.ACCENT_AMBER -> copy.accentAmber
        AppSettings.ACCENT_CORAL -> copy.accentCoral
        AppSettings.ACCENT_INDIGO -> copy.accentIndigo
        AppSettings.ACCENT_SLATE -> copy.accentSlate
        else -> accent.replaceFirstChar { it.uppercase() }
    }

/** Kiểm tra xem còn lượt truyền nào đang chạy để quyết định vòng đời `TeleportService`. */
fun hasActiveTransfer(transfers: List<TransferSnapshot>): Boolean =
    transfers.any { t ->
        t.status == TransferStatus.WAITING ||
            t.status == TransferStatus.TRANSFERRING ||
            t.status == TransferStatus.VERIFYING ||
            t.status == TransferStatus.SAVING ||
            t.status == TransferStatus.RECONNECTING
    }

/** Khóa trạng thái dùng để khử trùng và giới hạn tần suất cập nhật thông báo nền. */
data class NotificationKey(
    val transferId: String,
    val status: TransferStatus,
    val fileName: String,
    val progressPercent: Int,
)

/** Giới hạn tần suất cập nhật thông báo nền để tránh hệ điều hành bóp thông báo khi truyền nhanh. */
class NotificationUpdateThrottle(
    private val minIntervalMs: Long = DEFAULT_NOTIFY_INTERVAL_MS,
) {
    private var lastKey: NotificationKey? = null
    private var lastEmittedAtMs: Long = 0L

    fun shouldEmit(
        key: NotificationKey,
        nowMs: Long,
    ): Boolean {
        val prev = lastKey
        val forceEmit =
            prev == null ||
                prev.transferId != key.transferId ||
                prev.status != key.status ||
                prev.fileName != key.fileName ||
                (key.progressPercent == PERCENT_COMPLETE && prev.progressPercent != PERCENT_COMPLETE)
        if (forceEmit) {
            lastKey = key
            lastEmittedAtMs = nowMs
            return true
        }
        if (key.progressPercent != prev.progressPercent && nowMs - lastEmittedAtMs >= minIntervalMs) {
            lastKey = key
            lastEmittedAtMs = nowMs
            return true
        }
        return false
    }

    fun reset() {
        lastKey = null
        lastEmittedAtMs = 0L
    }

    companion object {
        const val DEFAULT_NOTIFY_INTERVAL_MS: Long = 500L
        private const val PERCENT_COMPLETE = 100
    }
}
