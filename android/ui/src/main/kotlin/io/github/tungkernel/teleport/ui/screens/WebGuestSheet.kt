package io.github.tungkernel.teleport.ui.screens

import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.WebGuestSessionState
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.theme.TeleportSheetShape

/**
 * Sheet quản lý phiên Chia sẻ qua trình duyệt ngay trên Android: bật/tắt máy chủ HTTP cục bộ,
 * hiển thị mã QR, địa chỉ ngắn dễ gõ, mã PIN 6 số tách cụm và số file khách đã gửi lên.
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
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        shape = TeleportSheetShape,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .navigationBarsPadding()
                    .padding(horizontal = 20.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(
                text = if (isEn) "Browser sharing" else "Chia sẻ qua trình duyệt",
                style = MaterialTheme.typography.titleMedium,
                color = t.text,
            )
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
            "Open a temporary local page on Wi-Fi so guests can send files from any browser without installing an app."
        } else {
            "Mở trang web tạm trên Wi-Fi để máy khách gửi file bằng trình duyệt mà không cần cài ứng dụng."
        }
    ToneText(text = hint, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
    PrimaryButton(
        text = if (isEn) "Start browser sharing" else "Mở phiên chia sẻ",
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
    val clipboard = LocalClipboardManager.current
    val shortAddress = formatShortGuestUrl(session.url)
    val groupedPin = formatGroupedPin(session.pin)

    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        QrCodeBox(
            payload = session.url,
            contentDescription = if (isEn) "Browser sharing QR" else "Mã QR chia sẻ qua trình duyệt",
            modifier = Modifier.align(Alignment.CenterHorizontally),
        )
        WebGuestAccessCard(
            shortAddress = shortAddress,
            groupedPin = groupedPin,
            isEn = isEn,
            onCopyAddress = {
                clipboard.setText(AnnotatedString(session.url))
                onCopiedUrl(shortAddress)
            },
            onCopyPin = {
                clipboard.setText(AnnotatedString(session.pin))
                onCopiedUrl(groupedPin)
            },
        )
        val receivedLabel =
            if (isEn) "Files received: ${session.receivedCount}" else "File đã nhận: ${session.receivedCount}"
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

@Composable
private fun WebGuestAccessCard(
    shortAddress: String,
    groupedPin: String,
    isEn: Boolean,
    onCopyAddress: () -> Unit,
    onCopyPin: () -> Unit,
) {
    val t = Teleport.tokens
    val cardShape = RoundedCornerShape(TeleportDimens.MobileRadiusInner)
    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(cardShape)
                .background(t.surface)
                .border(TeleportDimens.Hairline, t.border, cardShape)
                .padding(horizontal = 14.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                text = shortAddress,
                style = MaterialTheme.typography.bodyMedium,
                fontFamily = FontFamily.Monospace,
                color = t.accentText,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            IconAction(
                icon = R.drawable.ic_copy,
                contentDescription = if (isEn) "Copy address" else "Sao chép địa chỉ",
                onClick = onCopyAddress,
            )
        }
        WebGuestPinRow(groupedPin = groupedPin, isEn = isEn, onCopyPin = onCopyPin)
    }
}

@Composable
private fun WebGuestPinRow(
    groupedPin: String,
    isEn: Boolean,
    onCopyPin: () -> Unit,
) {
    val t = Teleport.tokens
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            ToneText(
                text = if (isEn) "PIN" else "Mã PIN",
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
            )
            Text(
                text = groupedPin,
                style = MaterialTheme.typography.titleMedium,
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.Bold,
                color = t.text,
            )
        }
        IconAction(
            icon = R.drawable.ic_copy,
            contentDescription = if (isEn) "Copy PIN" else "Sao chép mã PIN",
            onClick = onCopyPin,
        )
    }
}

private fun formatShortGuestUrl(fullUrl: String): String =
    runCatching {
        val uri = Uri.parse(fullUrl)
        val scheme = uri.scheme
        val host = uri.host
        val port = uri.port
        if (!scheme.isNullOrBlank() && !host.isNullOrBlank()) {
            if (port > 0) "$scheme://$host:$port" else "$scheme://$host"
        } else {
            fullUrl
        }
    }.getOrDefault(fullUrl)

private fun formatGroupedPin(pin: String): String {
    val clean = pin.filter { it.isDigit() }
    return if (clean.length == PIN_LENGTH) {
        "${clean.substring(0, PIN_HALF)} ${clean.substring(PIN_HALF)}"
    } else {
        pin
    }
}

private const val PIN_LENGTH = 6
private const val PIN_HALF = 3
