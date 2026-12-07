package io.github.tungkernel.teleport.ui

import android.net.Uri
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Discovery
import io.github.tungkernel.teleport.core.Links
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.net.TeleportClient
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
    val parsedIp = Discovery.parseUsableIpv4(host, lanOnly = false)?.second ?: return null
    return ManualEndpoint(ip = parsedIp, port = port)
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

fun filterMessagesForPeer(
    all: List<ChatEntry>,
    peerDeviceId: String,
): List<ChatEntry> = all.filter { it.peerDeviceId == peerDeviceId }

fun filterTransfersForPeer(
    all: List<TransferSnapshot>,
    peerDeviceId: String,
): List<TransferSnapshot> = all.filter { it.peerDeviceId == peerDeviceId }

/** Kiểm tra xem còn lượt truyền nào đang chạy để quyết định vòng đời `TeleportService`. */
fun hasActiveTransfer(transfers: List<TransferSnapshot>): Boolean =
    transfers.any { t ->
        t.status == TransferStatus.WAITING ||
            t.status == TransferStatus.TRANSFERRING ||
            t.status == TransferStatus.VERIFYING ||
            t.status == TransferStatus.SAVING ||
            t.status == TransferStatus.RECONNECTING
    }
