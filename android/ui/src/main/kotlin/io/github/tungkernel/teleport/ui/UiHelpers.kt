package io.github.tungkernel.teleport.ui

import android.net.Uri
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferNoteKey
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.app.formatTransferNote
import io.github.tungkernel.teleport.core.Direction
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

/** Định dạng kích thước byte theo B / KB / MB / GB (hệ 1024, dấu phẩy tiếng Việt như bản máy tính). */
fun formatByteSize(
    bytes: Long,
    language: String = AppSettings.LANG_VI,
): String {
    val safe = bytes.coerceAtLeast(0L)
    val formatted =
        when {
            safe < KIB_LIMIT -> "$safe B"
            safe < MIB_LIMIT -> String.format(Locale.US, "%.1f KB", safe.toDouble() / UNIT_STEP)
            safe < GIB_LIMIT ->
                String.format(Locale.US, "%.1f MB", safe.toDouble() / (UNIT_STEP * UNIT_STEP))
            else ->
                String.format(
                    Locale.US,
                    "%.2f GB",
                    safe.toDouble() / (UNIT_STEP * UNIT_STEP * UNIT_STEP),
                )
        }
    return if (AppSettings.resolvedLanguage(language) == AppSettings.LANG_EN) formatted else formatted.replace('.', ',')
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
        AppSettings.ACCENT_MINT -> copy.accentMint
        AppSettings.ACCENT_OCEAN -> copy.accentOcean
        AppSettings.ACCENT_VIOLET -> copy.accentViolet
        AppSettings.ACCENT_ROSE -> copy.accentRose
        AppSettings.ACCENT_AMBER -> copy.accentAmber
        AppSettings.ACCENT_GRAPHITE -> copy.accentGraphite
        else -> copy.accentMint
    }

private fun pickDirectionText(
    sending: Boolean,
    sendText: String,
    recvText: String,
): String = if (sending) sendText else recvText

/** Nhãn trạng thái đã dịch của một lượt truyền; không bao giờ trả tên enum thô. */
fun transferStatusLabel(
    copy: UiCopy,
    direction: Direction,
    status: TransferStatus,
): String {
    val sending = direction == Direction.SEND
    return when (status) {
        TransferStatus.QUEUED -> copy.statusQueued
        TransferStatus.WAITING -> pickDirectionText(sending, copy.statusWaitingPeer, copy.statusWaitingYou)
        TransferStatus.TRANSFERRING -> pickDirectionText(sending, copy.statusSending, copy.statusReceiving)
        TransferStatus.PAUSED -> copy.statusPaused
        TransferStatus.VERIFYING -> copy.statusVerifying
        TransferStatus.SAVING -> copy.statusSaving
        TransferStatus.RECONNECTING -> copy.statusReconnecting
        TransferStatus.COMPLETED -> pickDirectionText(sending, copy.statusSent, copy.statusSaved)
        TransferStatus.REJECTED -> copy.statusRejected
        TransferStatus.CANCELLED -> copy.statusCancelled
        TransferStatus.FAILED -> copy.statusFailed
    }
}

/** Dòng trạng thái của thẻ truyền: ghi chú đã dịch của `:app` nếu có, không thì nhãn theo [transferStatusLabel]. */
fun transferStatusLine(
    copy: UiCopy,
    snapshot: TransferSnapshot,
    language: String,
): String {
    if (snapshot.statusNoteKey != TransferNoteKey.NONE) {
        return formatTransferNote(snapshot.statusNoteKey, language)
    }
    return snapshot.statusMessage.ifBlank { transferStatusLabel(copy, snapshot.direction, snapshot.status) }
}

/** Định dạng số file của một lượt truyền theo ngôn ngữ hiện hành. */
fun formatFileCount(
    copy: UiCopy,
    count: Int,
): String = String.format(Locale.US, copy.fileCountTemplate, count.coerceAtLeast(0))

/** Chuỗi tóm tắt một lượt truyền đã kết thúc cho dòng phụ ở sảnh ngoài (đồng bộ với bản máy tính). */
fun formatTransferActivityPreview(
    tx: TransferSnapshot,
    copy: UiCopy,
): String {
    val fileCount = maxOf(tx.totalFiles, tx.files.size, tx.exportedFiles.size)
    val singleName =
        if (fileCount == 1) {
            tx.files.firstOrNull()?.name?.takeIf { it.isNotBlank() }
                ?: tx.exportedFiles.firstOrNull()?.displayName?.takeIf { it.isNotBlank() }
                ?: tx.currentFileName.takeIf { it.isNotBlank() }
        } else {
            null
        }
    val what = singleName ?: formatFileCount(copy, fileCount)
    return when (tx.status) {
        TransferStatus.COMPLETED -> {
            val tpl = if (tx.direction == Direction.SEND) copy.previewSentTemplate else copy.previewReceivedTemplate
            String.format(Locale.US, tpl, what)
        }
        else -> "${transferStatusLabel(copy, tx.direction, tx.status)} · $what"
    }
}

/** Dòng xem trước mới nhất cho một máy ở sảnh ngoài: ưu tiên hoạt động (tin nhắn hoặc file) có thời điểm mới nhất. */
fun peerLatestPreviewLine(
    peerTransfers: List<TransferSnapshot>,
    latestMessage: ChatEntry?,
    copy: UiCopy,
    maxMsgChars: Int = 40,
): String? {
    val latestTransfer = peerTransfers.maxByOrNull { it.timestampMs }
    val msgTs = latestMessage?.timestampMs ?: Long.MIN_VALUE
    return when {
        latestTransfer != null && latestTransfer.timestampMs >= msgTs ->
            formatTransferActivityPreview(latestTransfer, copy)
        latestMessage != null -> latestMessage.text.replace('\n', ' ').take(maxMsgChars)
        else -> null
    }
}

/**
 * Rút gọn tên file dài bằng `…` ở giữa, giữ đầu tên và phần đuôi (gồm phần mở rộng) để vẫn nhận ra loại file.
 * Chuỗi không quá [maxChars] ký tự giữ nguyên.
 */
fun shortenMiddle(
    name: String,
    maxChars: Int = DEFAULT_NAME_CHARS,
): String {
    if (name.length <= maxChars || maxChars < MIN_SHORTEN_CHARS) {
        return name
    }
    val keep = maxChars - 1
    val head = keep / 2
    val tail = keep - head
    return name.take(head) + "…" + name.takeLast(tail)
}

private const val DEFAULT_NAME_CHARS = 36
private const val MIN_SHORTEN_CHARS = 5

/** Kiểm tra xem còn lượt truyền nào đang chạy để quyết định vòng đời `TeleportService`. */
fun hasActiveTransfer(transfers: List<TransferSnapshot>): Boolean =
    transfers.any { t ->
        t.status == TransferStatus.QUEUED ||
            t.status == TransferStatus.WAITING ||
            t.status == TransferStatus.TRANSFERRING ||
            t.status == TransferStatus.PAUSED ||
            t.status == TransferStatus.VERIFYING ||
            t.status == TransferStatus.SAVING ||
            t.status == TransferStatus.RECONNECTING
    }

/** Tên hiển thị ưu tiên biệt danh cục bộ nếu người dùng đã đặt. */
fun displayNameForPeer(
    peer: PeerStatus,
    nicknames: Map<String, String>,
): String = nicknames[peer.deviceId]?.trim()?.takeIf { it.isNotEmpty() } ?: peer.name

private fun formatShareParseError(
    error: ShareParseException,
    copy: UiCopy,
): String =
    when (error.kind) {
        ShareErrorKind.PERMISSION_DENIED -> copy.sharePermissionError
        ShareErrorKind.UNKNOWN_FILE_SIZE -> String.format(Locale.US, copy.shareUnknownSizeError, error.detail)
        ShareErrorKind.TOO_MANY_FILES ->
            String.format(
                Locale.US,
                copy.shareTooManyFilesError,
                io.github.tungkernel.teleport.core.MessageRules.MAX_OFFER_FILES,
            )
    }

private fun isNetworkConnectivityError(
    error: Throwable,
    msg: String,
): Boolean =
    error is java.net.ConnectException ||
        error is java.net.SocketTimeoutException ||
        error is java.net.NoRouteToHostException ||
        error is java.net.UnknownHostException ||
        NETWORK_ERROR_HINTS.any { it in msg }

private val NETWORK_ERROR_HINTS = listOf("unreachable", "timeout", "refused")
private val IDENTITY_ERROR_HINTS = listOf("fingerprint", "certificate")
private val REJECTED_ERROR_HINTS = listOf("rejected", "peerrejectedtrust")

/** Ánh xạ lỗi kết nối/giao thức sang thông báo song ngữ rõ nguyên nhân theo `mvp.md §8`. */
fun formatErrorForUser(
    error: Throwable,
    copy: UiCopy,
): String {
    if (error is ShareParseException) {
        return formatShareParseError(error, copy)
    }
    val msg = error.message.orEmpty().lowercase(Locale.ROOT)
    val cls = error.javaClass.simpleName.lowercase(Locale.ROOT)
    return when {
        "identitymismatch" in cls || IDENTITY_ERROR_HINTS.any { it in msg } -> copy.errIdentityMismatch
        REJECTED_ERROR_HINTS.any { it in cls } || "untrusted" in msg -> copy.errPeerRejectedTrust
        "protocolversion" in cls || "version" in msg -> copy.errProtocolVersionMismatch
        isNetworkConnectivityError(error, msg) -> copy.errWifiIsolation
        else -> copy.genericActionError
    }
}

/** Sắp xếp danh sách máy ở Trang chính: chờ nhận → ghim → đang truyền → trực tuyến → gần nhất → tên. */
fun sortPeersForHome(
    peers: List<PeerStatus>,
    messages: List<ChatEntry>,
    transfers: List<TransferSnapshot>,
    pinnedPeerIds: Set<String> = emptySet(),
    nicknames: Map<String, String> = emptyMap(),
): List<PeerStatus> {
    val waitingOfferPeers =
        transfers
            .filter { it.direction == Direction.RECEIVE && it.status == TransferStatus.WAITING }
            .mapTo(HashSet()) { it.peerDeviceId }
    val activePeers =
        transfers
            .filter { hasActiveTransfer(listOf(it)) }
            .mapTo(HashSet()) { it.peerDeviceId }
    val lastActivityByPeer = HashMap<String, Long>()
    for (m in messages) {
        val prev = lastActivityByPeer[m.peerDeviceId] ?: 0L
        if (m.timestampMs > prev) lastActivityByPeer[m.peerDeviceId] = m.timestampMs
    }
    for (tx in transfers) {
        val prev = lastActivityByPeer[tx.peerDeviceId] ?: 0L
        if (tx.timestampMs > prev) lastActivityByPeer[tx.peerDeviceId] = tx.timestampMs
    }
    return peers.sortedWith(
        compareByDescending<PeerStatus> { it.deviceId in waitingOfferPeers }
            .thenByDescending { it.deviceId in pinnedPeerIds }
            .thenByDescending { it.deviceId in activePeers }
            .thenByDescending { it.online }
            .thenByDescending { lastActivityByPeer[it.deviceId] ?: 0L }
            .thenBy { displayNameForPeer(it, nicknames).lowercase(Locale.ROOT) },
    )
}

/** Lọc danh sách mục trò chuyện theo từ khóa [query] (tin nhắn hoặc tên file). */
fun filterChatTimeline(
    timeline: List<ChatTimelineItem>,
    query: String,
): List<ChatTimelineItem> {
    val q = query.trim().lowercase(Locale.ROOT)
    if (q.isEmpty()) {
        return timeline
    }
    return timeline.filter { item ->
        when (item) {
            is ChatTimelineItem.Message -> item.entry.text.lowercase(Locale.ROOT).contains(q)
            is ChatTimelineItem.Transfer -> {
                val s = item.snapshot
                s.currentFileName.lowercase(Locale.ROOT).contains(q) ||
                    s.files.any { f ->
                        f.name.lowercase(Locale.ROOT).contains(q) || f.relPath.lowercase(Locale.ROOT).contains(q)
                    } ||
                    s.exportedFiles.any { it.displayName.lowercase(Locale.ROOT).contains(q) }
            }
        }
    }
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
