package io.github.tungkernel.teleport.ui.screens

import io.github.tungkernel.teleport.core.DirectLinkUri
import io.github.tungkernel.teleport.core.Discovery
import io.github.tungkernel.teleport.ui.ManualEndpoint
import io.github.tungkernel.teleport.ui.parseManualHostPort
import java.net.URI

/** Kết quả hợp lệ sau khi quét mã QR của ZCL Teleport (địa chỉ ghép đôi hoặc Web LAN Hub). */
sealed interface QrScanPayload {
    data class TeleportPeer(
        val endpoint: ManualEndpoint,
    ) : QrScanPayload

    data class WebGuestUrl(
        val url: String,
    ) : QrScanPayload

    data class DirectLink(
        val uri: String,
    ) : QrScanPayload
}

/** Phân tích chuỗi QR thành địa chỉ ghép đôi (`teleport://ip:port` hoặc `ip:port`) hoặc URL Web LAN Hub nội bộ. */
fun parseTeleportQrPayload(raw: String): QrScanPayload? {
    val trimmed = raw.trim()
    if (trimmed.isEmpty()) {
        return null
    }
    if (trimmed.startsWith("teleport-direct://", ignoreCase = true)) {
        return runCatching { DirectLinkUri.decode(trimmed) }.getOrNull()?.let {
            QrScanPayload.DirectLink(trimmed)
        }
    }
    if (trimmed.startsWith("teleport://", ignoreCase = true)) {
        val stripped = trimmed.substringAfter("://").substringBefore('/').substringBefore('?')
        val endpoint = parseManualHostPort(stripped) ?: return null
        return QrScanPayload.TeleportPeer(endpoint)
    }
    if (trimmed.startsWith("http://", ignoreCase = true) || trimmed.startsWith("https://", ignoreCase = true)) {
        val uri = runCatching { URI(trimmed) }.getOrNull() ?: return null
        val host = uri.host?.takeIf { it.isNotBlank() } ?: return null
        return if (Discovery.filterAddresses(listOf(host), lanOnly = true).isNotEmpty()) {
            QrScanPayload.WebGuestUrl(trimmed)
        } else {
            null
        }
    }
    val endpoint = parseManualHostPort(trimmed) ?: return null
    return QrScanPayload.TeleportPeer(endpoint)
}
