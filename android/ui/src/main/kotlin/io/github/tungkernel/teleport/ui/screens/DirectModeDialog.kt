package io.github.tungkernel.teleport.ui.screens

import android.content.Context
import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.DirectModeState
import io.github.tungkernel.teleport.core.DirectLinkPhase
import io.github.tungkernel.teleport.net.listLocalUsbIpv4Addresses
import io.github.tungkernel.teleport.ui.TeleportAppHost
import io.github.tungkernel.teleport.app.connectDirectUri as nodeConnectDirectUri
import io.github.tungkernel.teleport.app.startDirectHost as nodeStartDirectHost
import io.github.tungkernel.teleport.app.stopDirectMode as nodeStopDirectMode

private const val ACTION_TETHER_SETTINGS = "android.settings.TETHER_SETTINGS"
private const val SECTION_SPACING_DP = 12
private const val SMALL_SPACING_DP = 8

/** Bật điểm phát Wi-Fi cục bộ không cần router từ [TeleportAppHost]. */
fun TeleportAppHost.startDirectHost() {
    launchNodeAction { node ->
        node.nodeStartDirectHost()
    }
}

/** Nối vào điểm phát Wi-Fi tạm của máy khác bằng chuỗi URI bàn giao từ mã QR hoặc BLE. */
fun TeleportAppHost.connectDirectUri(uri: String) {
    launchNodeAction { node ->
        val endpoint = node.nodeConnectDirectUri(uri)
        postNotice("Đã nối vào ${endpoint.ssid} (${endpoint.ipv4}:${endpoint.port})")
    }
}

/** Tắt điểm phát cục bộ hoặc ngắt Wi-Fi tạm hiện tại. */
fun TeleportAppHost.stopDirectMode() {
    launchNodeAction { node ->
        node.nodeStopDirectMode("user_stopped")
    }
}

/** Mở thẳng màn hình Cài đặt Chia sẻ kết nối USB của Android (fallback sang Cài đặt mạng). */
fun openUsbTetheringSettings(context: Context) {
    val tetherIntent =
        Intent(ACTION_TETHER_SETTINGS).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    val opened =
        runCatching {
            context.startActivity(tetherIntent)
            true
        }.getOrDefault(false)
    if (!opened) {
        val fallback =
            Intent(Settings.ACTION_WIRELESS_SETTINGS).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
        runCatching { context.startActivity(fallback) }
    }
}

/** Hộp thoại Kết nối trực tiếp không cần Wi-Fi chung và mở nhanh Chia sẻ kết nối USB. */
@Composable
fun DirectModeDialog(
    state: DirectModeState,
    onStartHost: () -> Unit,
    onStopMode: () -> Unit,
    onOpenQrScan: () -> Unit,
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current
    val usbIps = remember(state.phase) { listLocalUsbIpv4Addresses() }
    val hostActive = state.phase == DirectLinkPhase.HOSTING || state.phase == DirectLinkPhase.ACTIVE

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Kết nối trực tiếp") },
        text = {
            Column(
                modifier = Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(SECTION_SPACING_DP.dp),
            ) {
                UsbStatusSection(
                    usbIps = usbIps,
                    onOpenSettings = { openUsbTetheringSettings(context) },
                )
                DirectWifiSection(
                    state = state,
                    hostActive = hostActive,
                    onStartHost = onStartHost,
                    onStopMode = onStopMode,
                    onOpenQrScan = onOpenQrScan,
                )
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) {
                Text("Đóng")
            }
        },
    )
}

@Composable
private fun UsbStatusSection(
    usbIps: List<String>,
    onOpenSettings: () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(SMALL_SPACING_DP.dp)) {
        val usbText =
            if (usbIps.isNotEmpty()) {
                "Cáp USB sẵn sàng (${usbIps.joinToString(", ")}) — tự động ưu tiên đường truyền cáp."
            } else {
                "Cắm cáp USB vào máy tính và bật Chia sẻ kết nối USB để truyền tệp lớn ổn định."
            }
        Text(text = usbText, style = MaterialTheme.typography.bodySmall)
        OutlinedButton(onClick = onOpenSettings, modifier = Modifier.fillMaxWidth()) {
            Text("Mở cài đặt Chia sẻ kết nối USB")
        }
    }
}

@Composable
private fun DirectWifiSection(
    state: DirectModeState,
    hostActive: Boolean,
    onStartHost: () -> Unit,
    onStopMode: () -> Unit,
    onOpenQrScan: () -> Unit,
) {
    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(SMALL_SPACING_DP.dp),
    ) {
        val uri = state.uri
        val endpoint = state.endpoint
        if (hostActive && !uri.isNullOrBlank() && endpoint != null) {
            QrCodeBox(
                payload = uri,
                contentDescription = "Mã QR kết nối trực tiếp ${endpoint.ssid}",
            )
            Text(
                text = "Đang phát ${endpoint.ssid} — máy kia quét mã QR để nối trực tiếp.",
                style = MaterialTheme.typography.bodySmall,
            )
        } else {
            Text(
                text = "Phát Wi-Fi cục bộ hoặc quét mã QR của máy phát khi không có router chung.",
                style = MaterialTheme.typography.bodySmall,
            )
        }
        state.lastError?.takeIf { it.isNotBlank() }?.let { err ->
            Text(
                text = err,
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall,
            )
        }
        Spacer(modifier = Modifier.height(SMALL_SPACING_DP.dp))
        DirectWifiButtons(
            hostActive = hostActive,
            onStartHost = onStartHost,
            onStopMode = onStopMode,
            onOpenQrScan = onOpenQrScan,
        )
    }
}

@Composable
private fun DirectWifiButtons(
    hostActive: Boolean,
    onStartHost: () -> Unit,
    onStopMode: () -> Unit,
    onOpenQrScan: () -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(SMALL_SPACING_DP.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (hostActive) {
            OutlinedButton(onClick = onStopMode, modifier = Modifier.weight(1f).padding(vertical = 2.dp)) {
                Text("Dừng phát")
            }
        } else {
            Button(onClick = onStartHost, modifier = Modifier.weight(1f).padding(vertical = 2.dp)) {
                Text("Phát Wi-Fi")
            }
        }
        OutlinedButton(onClick = onOpenQrScan, modifier = Modifier.weight(1f).padding(vertical = 2.dp)) {
            Text("Quét mã QR")
        }
    }
}
