package io.github.tungkernel.teleport.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.WebGuestSessionState
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.theme.Teleport

/**
 * Sheet quản lý phiên Web Guest nhẹ ngay trên Android: bật/tắt máy chủ HTTP cục bộ,
 * hiển thị mã QR đường dẫn, mã PIN 6 số và số tệp khách đã gửi lên.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WebGuestSheet(
    session: WebGuestSessionState?,
    language: String,
    onStart: () -> Unit,
    onStop: () -> Unit,
    onCopiedUrl: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    val isEn = language == AppSettings.LANG_EN
    val t = Teleport.tokens
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = t.surfaceRaised, contentColor = t.text) {
        Column(
            modifier = Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 20.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text(text = "Web Guest", style = MaterialTheme.typography.titleMedium, color = t.text)
            if (session == null) {
                WebGuestInactiveContent(isEn = isEn, onStart = onStart)
            } else {
                WebGuestActiveContent(session = session, isEn = isEn, onCopiedUrl = onCopiedUrl, onStop = onStop)
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
private fun WebGuestInactiveContent(
    isEn: Boolean,
    onStart: () -> Unit,
) {
    val hint =
        if (isEn) {
            "Start a temporary local web page on Wi-Fi so guests can upload files from any browser."
        } else {
            "Mở trang web tạm trên Wi-Fi để máy khách gửi tệp bằng trình duyệt mà không cần cài ứng dụng."
        }
    ToneText(text = hint, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
    PrimaryButton(
        text = if (isEn) "Start Web Guest" else "Mở phiên Web Guest",
        icon = R.drawable.ic_globe,
        onClick = onStart,
        modifier = Modifier.fillMaxWidth(),
    )
}

@Composable
private fun WebGuestActiveContent(
    session: WebGuestSessionState,
    isEn: Boolean,
    onCopiedUrl: (String) -> Unit,
    onStop: () -> Unit,
) {
    val t = Teleport.tokens
    val clipboard = LocalClipboardManager.current
    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        QrCodeBox(
            payload = session.url,
            contentDescription = "Web Guest QR",
            modifier = Modifier.align(Alignment.CenterHorizontally),
        )
        Text(
            text = session.url,
            style = MaterialTheme.typography.bodyMedium,
            fontFamily = FontFamily.Monospace,
            color = t.accentText,
        )
        Text(
            text = (if (isEn) "PIN: " else "Mã PIN: ") + session.pin,
            style = MaterialTheme.typography.titleMedium,
            fontFamily = FontFamily.Monospace,
            color = t.text,
        )
        val receivedLabel =
            if (isEn) "Files received: ${session.receivedCount}" else "Tệp đã nhận: ${session.receivedCount}"
        ToneText(text = receivedLabel, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            PrimaryButton(
                text = if (isEn) "Copy link" else "Sao chép liên kết",
                icon = R.drawable.ic_copy,
                onClick = {
                    clipboard.setText(AnnotatedString(session.url))
                    onCopiedUrl(session.url)
                },
                modifier = Modifier.weight(1f),
            )
            SecondaryButton(
                text = if (isEn) "Close session" else "Đóng phiên",
                icon = R.drawable.ic_dismiss,
                onClick = onStop,
                modifier = Modifier.weight(1f),
            )
        }
    }
}
