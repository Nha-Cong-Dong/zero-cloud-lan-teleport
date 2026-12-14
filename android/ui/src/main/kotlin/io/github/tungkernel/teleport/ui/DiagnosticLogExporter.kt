package io.github.tungkernel.teleport.ui

import android.content.Context
import android.net.Uri
import android.os.Build
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/** Xuất bản báo cáo chẩn đoán gọn gàng không chứa bí mật, nội dung chat hay clipboard. */
object DiagnosticLogExporter {
    private const val MAX_TRANSFERS_IN_LOG = 40
    private val UTC_FORMAT: DateTimeFormatter = DateTimeFormatter.ISO_INSTANT.withZone(ZoneOffset.UTC)

    fun buildReport(
        settings: AppSettings,
        shortFingerprint: String,
        localEndpoints: List<String>,
        peers: List<PeerStatus>,
        transfers: List<TransferSnapshot>,
    ): String =
        buildString {
            appendLine("=== ZCL Teleport Android Diagnostics ===")
            appendLine("Generated UTC: ${UTC_FORMAT.format(Instant.now())}")
            appendLine("App version: ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})")
            appendLine("Android: API ${Build.VERSION.SDK_INT} (${Build.MANUFACTURER} ${Build.MODEL})")
            appendLine("Device fingerprint: $shortFingerprint")
            appendLine("Visible: ${settings.visible} | Stealth: ${settings.stealth}")
            appendLine("Background listen: ${settings.backgroundListen} | Auto-accept: ${settings.autoAccept}")
            appendLine("Smart Delta: ${settings.deltaSyncEnabled} | Speed limit: ${settings.speedLimitBytesPerSec} B/s")
            appendLine("Local endpoints: ${localEndpoints.joinToString(", ").ifEmpty { "(none)" }}")
            appendLine()
            appendLine("Paired devices (${peers.size}):")
            for (p in peers) {
                val err = p.lastConnectError?.let { " | lastErr=$it" }.orEmpty()
                appendLine("- ${p.deviceId.take(SHORT_ID_LEN)} | online=${p.online} | os=${p.os ?: "?"}$err")
            }
            appendLine()
            appendLine("Recent transfers (last ${minOf(transfers.size, MAX_TRANSFERS_IN_LOG)}):")
            for (tx in transfers.takeLast(MAX_TRANSFERS_IN_LOG)) {
                val fail = tx.failureDetail?.name?.let { " detail=$it" }.orEmpty()
                appendLine(
                    "- ${tx.transferId.take(SHORT_ID_LEN)} dir=${tx.direction.wire} status=${tx.status.name} " +
                        "files=${tx.totalFiles} bytes=${tx.completedBytes}/${tx.totalBytes} " +
                        "note=${tx.statusNoteKey.name}$fail",
                )
            }
        }

    fun writeToUri(
        context: Context,
        uri: Uri,
        report: String,
    ): Boolean =
        runCatching {
            context.contentResolver.openOutputStream(uri)?.use { out ->
                out.write(report.toByteArray(Charsets.UTF_8))
                out.flush()
            } ?: return@runCatching false
            true
        }.getOrDefault(false)

    private const val SHORT_ID_LEN = 12
}
