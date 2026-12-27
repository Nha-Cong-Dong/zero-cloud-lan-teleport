package io.github.tungkernel.teleport.ui.screens

import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ApprovalStatus
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.WebGuestActiveTransfer
import io.github.tungkernel.teleport.app.WebGuestSessionState
import io.github.tungkernel.teleport.app.WebGuestTimelineItem
import io.github.tungkernel.teleport.net.WebGuestScope
import io.github.tungkernel.teleport.ui.FileKind
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.WebGuestCopy
import io.github.tungkernel.teleport.ui.components.CleanPhotoBubble
import io.github.tungkernel.teleport.ui.components.CleanPhotoGridBubble
import io.github.tungkernel.teleport.ui.components.FileTypeBadgeIcon
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.PreviewImageItem
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.formatWifiQrPayload
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.theme.teleportTokens
import kotlinx.coroutines.delay
import java.util.Locale

private const val PIN_GROUP_LEN = 3
private const val PIN_FULL_LEN = 6
private const val SEC_PER_MIN = 60L
private const val MS_PER_SEC = 1000L
private const val WARN_SEC = 120L
private const val TIMEOUT_10M = 600L
private const val TIMEOUT_30M = 1800L
private const val TIMEOUT_60M = 3600L
private const val BYTES_KB = 1024.0
private const val BYTES_MB = 1024.0 * 1024.0
private const val BYTES_GB = 1024.0 * 1024.0 * 1024.0
private const val PERCENT_MAX = 100

/** Thẻ thông tin kết nối Web Guest (QR, địa chỉ ngắn, PIN, chọn IP, đếm ngược, gia hạn & dừng). */
@Composable
internal fun WebGuestSessionPanel(
    session: WebGuestSessionState,
    wgCopy: WebGuestCopy,
    onCopiedNotice: (String) -> Unit,
    onEnlargeQr: () -> Unit,
    onSelectIp: (String) -> Unit,
    onExtend: () -> Unit,
    onOpenOptions: () -> Unit,
    onStop: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    val clipboard = LocalClipboardManager.current
    var nowMs by remember(session.expiresAtMs) { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(session.expiresAtMs) {
        if (session.expiresAtMs == Long.MAX_VALUE) return@LaunchedEffect
        while (true) {
            nowMs = System.currentTimeMillis()
            delay(MS_PER_SEC)
        }
    }

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(TeleportDimens.RadiusBlock),
        color = t.surfaceRaised,
        border = BorderStroke(1.dp, t.border),
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            WebGuestQrSection(
                url = session.url,
                shortUrl = session.shortUrl,
                wgCopy = wgCopy,
                onEnlargeQr = onEnlargeQr,
                onCopyDirect = {
                    clipboard.setText(AnnotatedString(session.url))
                    onCopiedNotice(session.shortUrl)
                },
            )
            WebGuestAccessCard(
                shortUrl = session.shortUrl,
                pin = session.pin,
                wgCopy = wgCopy,
                onCopyShort = {
                    clipboard.setText(AnnotatedString(session.shortUrl))
                    onCopiedNotice(session.shortUrl)
                },
                onCopyPin = {
                    clipboard.setText(AnnotatedString(session.pin))
                    onCopiedNotice(formatPinDisplay(session.pin))
                },
            )
            if (session.availableIps.size > 1) {
                WebGuestIpSelector(session.availableIps, session.localIp, wgCopy, onSelectIp)
            }
            WebGuestCountdownRow(session.expiresAtMs, nowMs, wgCopy, onExtend)
            WebGuestPanelActionsRow(wgCopy, onOpenOptions, onStop)
        }
    }
}

@Composable
private fun WebGuestQrSection(
    url: String,
    shortUrl: String,
    wgCopy: WebGuestCopy,
    onEnlargeQr: () -> Unit,
    onCopyDirect: () -> Unit,
) {
    Box(modifier = Modifier.clip(RoundedCornerShape(12.dp)).clickable(onClick = onEnlargeQr)) {
        QrCodeBox(payload = url, contentDescription = "${wgCopy.title} $shortUrl")
    }
    Row(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        QuietButton(text = wgCopy.enlargeQrLabel, onClick = onEnlargeQr)
        QuietButton(text = wgCopy.copyDirectLinkLabel, onClick = onCopyDirect)
    }
}

@Composable
private fun WebGuestPanelActionsRow(
    wgCopy: WebGuestCopy,
    onOpenOptions: () -> Unit,
    onStop: () -> Unit,
) {
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        SecondaryButton(text = wgCopy.optionsLabel, onClick = onOpenOptions, modifier = Modifier.weight(1f))
        SecondaryButton(text = wgCopy.stopButton, onClick = onStop, modifier = Modifier.weight(1f))
    }
}

@Composable
private fun WebGuestAccessCard(
    shortUrl: String,
    pin: String,
    wgCopy: WebGuestCopy,
    onCopyShort: () -> Unit,
    onCopyPin: () -> Unit,
) {
    val t = Teleport.tokens
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(TeleportDimens.RadiusCard),
        color = t.surface,
        border = BorderStroke(1.dp, t.border),
    ) {
        Column(modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(text = wgCopy.addressLabel, style = MaterialTheme.typography.labelSmall, color = t.textMuted)
                    Text(
                        text = shortUrl,
                        style = MaterialTheme.typography.bodyMedium.copy(fontFamily = FontFamily.Monospace),
                        color = t.text,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                IconAction(
                    icon = R.drawable.ic_copy,
                    contentDescription = wgCopy.copyAddressDesc,
                    onClick = onCopyShort,
                )
            }
            HorizontalDivider(color = t.border, modifier = Modifier.padding(vertical = 4.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(text = wgCopy.pinLabel, style = MaterialTheme.typography.labelSmall, color = t.textMuted)
                    Text(
                        text = formatPinDisplay(pin),
                        style =
                            MaterialTheme.typography.titleMedium.copy(
                                fontFamily = FontFamily.Monospace,
                                fontWeight = FontWeight.Bold,
                            ),
                        color = t.text,
                    )
                }
                IconAction(icon = R.drawable.ic_copy, contentDescription = wgCopy.copyPinDesc, onClick = onCopyPin)
            }
        }
    }
}

@Composable
private fun WebGuestIpSelector(
    ips: List<String>,
    selected: String,
    wgCopy: WebGuestCopy,
    onSelect: (String) -> Unit,
) {
    val t = Teleport.tokens
    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(text = wgCopy.ipSelectorLabel, style = MaterialTheme.typography.labelSmall, color = t.textMuted)
        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            ips.forEach { ip ->
                FilterChip(
                    selected = ip == selected,
                    onClick = { onSelect(ip) },
                    label = { Text(ip, style = MaterialTheme.typography.labelMedium) },
                )
            }
        }
    }
}

@Composable
private fun WebGuestCountdownRow(
    expiresAtMs: Long,
    nowMs: Long,
    wgCopy: WebGuestCopy,
    onExtend: () -> Unit,
) {
    val t = Teleport.tokens
    val remainingSec =
        if (expiresAtMs == Long.MAX_VALUE) {
            null
        } else {
            ((expiresAtMs - nowMs) / MS_PER_SEC).coerceAtLeast(0L)
        }
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        val label =
            if (remainingSec == null) {
                wgCopy.noTimeoutLabel
            } else {
                val mins = remainingSec / SEC_PER_MIN
                val secs = remainingSec % SEC_PER_MIN
                String.format(Locale.US, wgCopy.remainingTemplate, mins, secs)
            }
        val color = if (remainingSec != null && remainingSec <= WARN_SEC) t.danger else t.textMuted
        Text(text = label, style = MaterialTheme.typography.labelMedium, color = color)
        if (remainingSec != null) {
            QuietButton(text = wgCopy.extendButton, onClick = onExtend)
        }
    }
}

/** Hộp thoại phóng to mã QR toàn màn hình cho người đối diện dễ quét từ xa. */
@Composable
internal fun WebGuestQrZoomDialog(
    session: WebGuestSessionState,
    wgCopy: WebGuestCopy,
    onDismiss: () -> Unit,
) {
    val t = Teleport.tokens
    Dialog(onDismissRequest = onDismiss) {
        Surface(
            shape = RoundedCornerShape(TeleportDimens.RadiusBlock),
            color = t.surfaceRaised,
            border = BorderStroke(1.dp, t.border),
        ) {
            Column(
                modifier = Modifier.padding(20.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text(text = wgCopy.qrZoomTitle, style = MaterialTheme.typography.titleMedium, color = t.text)
                QrCodeBox(payload = session.url, contentDescription = wgCopy.title)
                Text(
                    text = session.shortUrl,
                    style = MaterialTheme.typography.bodyMedium.copy(fontFamily = FontFamily.Monospace),
                    color = t.text,
                )
                Text(
                    text = "${wgCopy.pinLabel}: ${formatPinDisplay(session.pin)}",
                    style =
                        MaterialTheme.typography.titleLarge.copy(
                            fontFamily = FontFamily.Monospace,
                            fontWeight = FontWeight.Bold,
                        ),
                    color = t.accentStrong,
                )
                PrimaryButton(text = wgCopy.closeLabel, onClick = onDismiss, modifier = Modifier.fillMaxWidth())
            }
        }
    }
}

/** Bảng tùy chọn phiên: quyền (4 chế độ), thời hạn tự tắt, 1 lượt, tự nhận và tạo QR Wi-Fi. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun WebGuestOptionsSheet(
    session: WebGuestSessionState,
    wgCopy: WebGuestCopy,
    onApplyScopeOrOneShot: (WebGuestScope, Boolean) -> Unit,
    onUpdateAutoAccept: (Boolean) -> Unit,
    onUpdateTimeout: (Long) -> Unit,
    onDismiss: () -> Unit,
) {
    val t = Teleport.tokens
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        Column(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 20.dp)
                    .padding(bottom = 28.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text(text = wgCopy.optionsLabel, style = MaterialTheme.typography.titleMedium, color = t.text)
            WebGuestScopeAndTimeoutSection(
                session = session,
                wgCopy = wgCopy,
                onApplyScopeOrOneShot = onApplyScopeOrOneShot,
                onUpdateAutoAccept = onUpdateAutoAccept,
                onUpdateTimeout = onUpdateTimeout,
            )
            HorizontalDivider(color = t.border)
            WebGuestWifiQrSection(wgCopy = wgCopy)
        }
    }
}

@Composable
private fun WebGuestScopeAndTimeoutSection(
    session: WebGuestSessionState,
    wgCopy: WebGuestCopy,
    onApplyScopeOrOneShot: (WebGuestScope, Boolean) -> Unit,
    onUpdateAutoAccept: (Boolean) -> Unit,
    onUpdateTimeout: (Long) -> Unit,
) {
    val t = Teleport.tokens
    Text(text = wgCopy.scopeTitle, style = MaterialTheme.typography.labelMedium, color = t.textMuted)
    val scopes =
        listOf(
            WebGuestScope.BOTH to wgCopy.scopeBoth,
            WebGuestScope.RECEIVE_ONLY to wgCopy.scopeReceiveOnly,
            WebGuestScope.SEND_ONLY to wgCopy.scopeSendOnly,
            WebGuestScope.DROP_ONLY to wgCopy.scopeDropOnly,
        )
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        scopes.forEach { (sc, label) ->
            FilterChip(
                selected = session.scope == sc,
                onClick = { if (session.scope != sc) onApplyScopeOrOneShot(sc, session.oneShot) },
                label = { Text(label) },
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
    Text(text = wgCopy.timeoutTitle, style = MaterialTheme.typography.labelMedium, color = t.textMuted)
    val timeouts =
        listOf(
            TIMEOUT_10M to wgCopy.timeout10m,
            TIMEOUT_30M to wgCopy.timeout30m,
            TIMEOUT_60M to wgCopy.timeout60m,
            0L to wgCopy.timeoutNever,
        )
    Row(
        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        timeouts.forEach { (sec, label) ->
            FilterChip(
                selected = session.inactivityTimeoutSec == sec,
                onClick = { onUpdateTimeout(sec) },
                label = { Text(label) },
            )
        }
    }
    OptionSwitchRow(
        label = wgCopy.oneShotLabel,
        checked = session.oneShot,
        onCheckedChange = { checked -> onApplyScopeOrOneShot(session.scope, checked) },
    )
    OptionSwitchRow(
        label = wgCopy.autoAcceptLabel,
        checked = session.autoAccept,
        onCheckedChange = onUpdateAutoAccept,
    )
}

@Composable
private fun WebGuestWifiQrSection(wgCopy: WebGuestCopy) {
    val t = Teleport.tokens
    var wifiSsid by remember { mutableStateOf("") }
    var wifiPassword by remember { mutableStateOf("") }
    var wifiSecurity by remember { mutableStateOf("WPA") }
    var wifiHidden by remember { mutableStateOf(false) }
    var wifiPayload by remember { mutableStateOf<String?>(null) }
    var wifiError by remember { mutableStateOf(false) }

    Text(text = wgCopy.wifiQrTitle, style = MaterialTheme.typography.titleSmall, color = t.text)
    OutlinedTextField(
        value = wifiSsid,
        onValueChange = {
            wifiSsid = it
            wifiError = false
        },
        label = { Text(wgCopy.wifiSsidHint) },
        singleLine = true,
        modifier = Modifier.fillMaxWidth(),
    )
    if (wifiSecurity != "nopass") {
        OutlinedTextField(
            value = wifiPassword,
            onValueChange = {
                wifiPassword = it
                wifiError = false
            },
            label = { Text(wgCopy.wifiPasswordHint) },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
    }
    WebGuestWifiSecurityRow(
        selected = wifiSecurity,
        wgCopy = wgCopy,
        onSelect = {
            wifiSecurity = it
            wifiError = false
        },
    )
    OptionSwitchRow(label = wgCopy.wifiHiddenLabel, checked = wifiHidden, onCheckedChange = { wifiHidden = it })
    SecondaryButton(
        text = wgCopy.wifiGenerateLabel,
        onClick = {
            val generated = formatWifiQrPayload(wifiSsid, wifiPassword, wifiSecurity, wifiHidden)
            wifiPayload = generated
            wifiError = generated == null
        },
        modifier = Modifier.fillMaxWidth(),
    )
    if (wifiError) {
        Text(text = wgCopy.wifiInvalidError, style = MaterialTheme.typography.bodySmall, color = t.danger)
    }
    wifiPayload?.let { payload ->
        Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
            QrCodeBox(payload = payload, contentDescription = wgCopy.wifiQrTitle)
        }
    }
}

@Composable
private fun WebGuestWifiSecurityRow(
    selected: String,
    wgCopy: WebGuestCopy,
    onSelect: (String) -> Unit,
) {
    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        listOf(
            "WPA" to wgCopy.wifiSecurityWpa,
            "WEP" to wgCopy.wifiSecurityWep,
            "nopass" to wgCopy.wifiSecurityOpen,
        ).forEach { (sec, lbl) ->
            FilterChip(
                selected = selected == sec,
                onClick = { onSelect(sec) },
                label = { Text(lbl) },
            )
        }
    }
}

@Composable
private fun OptionSwitchRow(
    label: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    val t = Teleport.tokens
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(text = label, style = MaterialTheme.typography.bodyMedium, color = t.text, modifier = Modifier.weight(1f))
        Switch(checked = checked, onCheckedChange = onCheckedChange)
    }
}

/** Thanh tiến độ upload/download realtime trên đầu khung chat Web Guest. */
@Composable
internal fun WebGuestTransferBar(
    transfers: List<WebGuestActiveTransfer>,
    wgCopy: WebGuestCopy,
    onCancelUpload: (String) -> Unit,
) {
    if (transfers.isEmpty()) return
    val t = Teleport.tokens
    val first = transfers.first()
    val pct =
        if (first.totalBytes > 0L) {
            ((first.transferredBytes * PERCENT_MAX) / first.totalBytes).toInt().coerceIn(0, PERCENT_MAX)
        } else {
            0
        }
    val label =
        if (first.isUpload) {
            String.format(Locale.US, wgCopy.uploadingTemplate, first.fileName, pct)
        } else {
            String.format(Locale.US, wgCopy.downloadingTemplate, first.fileName, pct)
        }
    Surface(
        modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp),
        shape = RoundedCornerShape(TeleportDimens.RadiusCard),
        color = t.surfaceRaised,
        border = BorderStroke(1.dp, t.border),
    ) {
        Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelMedium,
                    color = t.text,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                if (first.isUpload) {
                    QuietButton(text = wgCopy.cancelLabel, onClick = { onCancelUpload(first.id) })
                }
            }
            LinearProgressIndicator(
                progress = { pct / PERCENT_MAX.toFloat() },
                modifier = Modifier.fillMaxWidth().height(4.dp).clip(RoundedCornerShape(2.dp)),
                color = t.accentStrong,
                trackColor = t.track,
            )
        }
    }
}

internal data class WebGuestPhotoPreviewRequest(
    val items: List<PreviewImageItem>,
    val startIndex: Int,
    val openAsAlbum: Boolean,
    val isShared: Boolean,
    val subtitle: String = "",
)

internal data class WebGuestTimelineCallbacks(
    val onCopyText: (String) -> Unit,
    val onRemoveShared: (String) -> Unit,
    val onOpenReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    val onShareReceived: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    val onResolveApproval: (String, Boolean) -> Unit,
    val onPreviewPhotos: (WebGuestPhotoPreviewRequest) -> Unit,
)

/** Một mục trong dòng thời gian 2 chiều (tin nhắn, tệp chia sẻ, tệp nhận, yêu cầu duyệt nhận). */
@Composable
internal fun WebGuestTimelineRow(
    item: WebGuestTimelineItem,
    wgCopy: WebGuestCopy,
    callbacks: WebGuestTimelineCallbacks,
) {
    when (item) {
        is WebGuestTimelineItem.TextMessage -> WebGuestTextBubble(item, wgCopy, callbacks.onCopyText)
        is WebGuestTimelineItem.SharedItem ->
            WebGuestSharedCard(item, wgCopy, callbacks.onRemoveShared, callbacks.onPreviewPhotos)
        is WebGuestTimelineItem.ReceivedFile ->
            WebGuestReceivedCard(
                item,
                wgCopy,
                callbacks.onOpenReceived,
                callbacks.onShareReceived,
                callbacks.onPreviewPhotos,
            )
        is WebGuestTimelineItem.UploadApprovalRequest ->
            WebGuestApprovalCard(item, wgCopy, callbacks.onResolveApproval)
    }
}

private val WEB_GUEST_PILL_SHAPE = RoundedCornerShape(20.dp)
private val WEB_GUEST_OUT_BUBBLE_SHAPE =
    RoundedCornerShape(
        topStart = TeleportDimens.MobileRadiusBubble,
        topEnd = TeleportDimens.MobileRadiusBubble,
        bottomStart = TeleportDimens.MobileRadiusBubble,
        bottomEnd = TeleportDimens.MobileRadiusBubbleTail,
    )
private val WEB_GUEST_IN_BUBBLE_SHAPE =
    RoundedCornerShape(
        topStart = TeleportDimens.MobileRadiusBubble,
        topEnd = TeleportDimens.MobileRadiusBubble,
        bottomStart = TeleportDimens.MobileRadiusBubbleTail,
        bottomEnd = TeleportDimens.MobileRadiusBubble,
    )
private val GRAPHITE_DARK_BUBBLE_OUT = teleportTokens(dark = true, accent = AppSettings.ACCENT_GRAPHITE).bubbleOut

internal fun isWebGuestImageName(
    name: String,
    isDir: Boolean,
    mimeType: String? = null,
): Boolean {
    if (isDir) return false
    val low = mimeType.orEmpty().lowercase(Locale.ROOT)
    if (low.startsWith("image/") && low != "image/svg+xml") return true
    return fileKindFor(name, 1) == FileKind.IMAGE
}

internal fun isWebGuestVideoName(
    name: String,
    isDir: Boolean,
    mimeType: String? = null,
): Boolean {
    if (isDir) return false
    val low = mimeType.orEmpty().lowercase(Locale.ROOT)
    if (low.startsWith("video/")) return true
    return fileKindFor(name, 1) == FileKind.VIDEO
}

@Composable
internal fun WebGuestSharedPhotoGroupRow(
    items: List<WebGuestTimelineItem.SharedItem>,
    wgCopy: WebGuestCopy,
    onRemoveAll: (List<String>) -> Unit,
    onPreviewPhotos: (WebGuestPhotoPreviewRequest) -> Unit,
) {
    val previewItems =
        remember(items) {
            items.mapIndexedNotNull { idx, entry ->
                val uri = entry.previewUri?.takeIf { s -> s.isNotBlank() } ?: return@mapIndexedNotNull null
                PreviewImageItem(
                    uriString = uri,
                    displayName = entry.name,
                    transferId = entry.fileId,
                    indexInTransfer = idx,
                    openAsAlbum = true,
                )
            }
        }
    val uris = remember(previewItems) { previewItems.map { it.uriString } }
    val totalSize = remember(items) { formatCompactSize(items.sumOf { it.sizeBytes.coerceAtLeast(0L) }) }
    if (uris.size < 2) return
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            WebGuestSideCircleButton(
                iconRes = R.drawable.ic_dismiss,
                contentDescription = wgCopy.removeSharedLabel,
                danger = true,
                onClick = { onRemoveAll(items.map { it.fileId }) },
            )
            CleanPhotoGridBubble(
                uriStrings = uris,
                totalPhotoCount = items.size,
                timestampLabel = "",
                onClickIndex = { idx ->
                    onPreviewPhotos(
                        WebGuestPhotoPreviewRequest(
                            items = previewItems,
                            startIndex = idx.coerceIn(0, previewItems.lastIndex),
                            openAsAlbum = true,
                            isShared = true,
                            subtitle = totalSize,
                        ),
                    )
                },
            )
        }
    }
}

@Composable
internal fun WebGuestReceivedPhotoGroupRow(
    items: List<WebGuestTimelineItem.ReceivedFile>,
    wgCopy: WebGuestCopy,
    onOpen: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onShare: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onPreviewPhotos: (WebGuestPhotoPreviewRequest) -> Unit,
) {
    val previewItems =
        remember(items) {
            items.mapIndexed { idx, entry ->
                PreviewImageItem(
                    uriString = entry.location,
                    displayName = entry.displayName,
                    exported = ExportedFile(entry.displayName, entry.displayName, entry.location),
                    transferId = entry.id,
                    indexInTransfer = idx,
                    openAsAlbum = true,
                )
            }
        }
    val uris = remember(previewItems) { previewItems.map { it.uriString } }
    val totalSize = remember(items) { formatCompactSize(items.sumOf { it.sizeBytes.coerceAtLeast(0L) }) }
    val first = items.firstOrNull() ?: return
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterStart) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            CleanPhotoGridBubble(
                uriStrings = uris,
                totalPhotoCount = items.size,
                timestampLabel = "",
                onClickIndex = { idx ->
                    onPreviewPhotos(
                        WebGuestPhotoPreviewRequest(
                            items = previewItems,
                            startIndex = idx.coerceIn(0, previewItems.lastIndex),
                            openAsAlbum = true,
                            isShared = false,
                            subtitle = totalSize,
                        ),
                    )
                },
            )
            WebGuestSideCircleButton(
                iconRes = R.drawable.ic_document,
                contentDescription = wgCopy.openFileLabel,
                onClick = { onOpen(first) },
            )
            WebGuestSideCircleButton(
                iconRes = R.drawable.ic_share_android,
                contentDescription = wgCopy.shareFileLabel,
                onClick = { onShare(first) },
            )
        }
    }
}

@Composable
private fun WebGuestTextBubble(
    item: WebGuestTimelineItem.TextMessage,
    wgCopy: WebGuestCopy,
    onCopyText: (String) -> Unit,
) {
    val t = Teleport.tokens
    val align = if (item.fromHost) Alignment.CenterEnd else Alignment.CenterStart
    val warmMonoOut = item.fromHost && t.isDark && t.bubbleOut == GRAPHITE_DARK_BUBBLE_OUT
    val bg =
        when {
            warmMonoOut -> t.text
            item.fromHost -> t.bubbleOut
            else -> t.bubbleIn
        }
    val textColor = if (warmMonoOut) t.surface else t.text
    val showBorder = !item.fromHost && !t.isDark
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = align) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            if (item.fromHost) {
                WebGuestSideCircleButton(R.drawable.ic_copy, wgCopy.copyMessageDesc) { onCopyText(item.text) }
            }
            Surface(
                modifier = Modifier.widthIn(max = 280.dp),
                shape = WEB_GUEST_PILL_SHAPE,
                color = bg,
                border = if (showBorder) BorderStroke(1.dp, t.border) else null,
            ) {
                Column(modifier = Modifier.padding(horizontal = 15.dp, vertical = 9.dp)) {
                    if (!item.fromHost && item.senderName.isNotBlank()) {
                        Text(text = item.senderName, style = MaterialTheme.typography.labelSmall, color = t.textMuted)
                    }
                    Text(text = item.text, style = MaterialTheme.typography.bodyMedium, color = textColor)
                }
            }
            if (!item.fromHost) {
                WebGuestSideCircleButton(R.drawable.ic_copy, wgCopy.copyMessageDesc) { onCopyText(item.text) }
            }
        }
    }
}

@Composable
private fun WebGuestSideCircleButton(
    @DrawableRes iconRes: Int,
    contentDescription: String,
    danger: Boolean = false,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    Surface(
        modifier = Modifier.size(28.dp).clip(CircleShape).clickable(onClick = onClick),
        shape = CircleShape,
        color = t.surfaceRaised,
        border = BorderStroke(1.dp, t.border),
    ) {
        Box(contentAlignment = Alignment.Center) {
            Icon(
                painter = painterResource(iconRes),
                contentDescription = contentDescription,
                tint = if (danger) t.danger else t.textMuted,
                modifier = Modifier.size(15.dp),
            )
        }
    }
}

@Composable
private fun WebGuestSharedCard(
    item: WebGuestTimelineItem.SharedItem,
    wgCopy: WebGuestCopy,
    onRemove: (String) -> Unit,
    onPreviewPhotos: (WebGuestPhotoPreviewRequest) -> Unit,
) {
    val previewUri = item.previewUri?.takeIf { it.isNotBlank() }
    val isImg = isWebGuestImageName(item.name, item.isDir, item.mimeType)
    val isVid = isWebGuestVideoName(item.name, item.isDir, item.mimeType)
    if ((previewUri != null && isImg) || isVid) {
        val uri = previewUri.orEmpty()
        val photoItem =
            PreviewImageItem(
                uriString = uri,
                displayName = item.name,
                transferId = item.fileId,
                isVideo = isVid,
            )
        WebGuestSharedPhotoSingleRow(
            previewUri = uri,
            isVideo = isVid,
            wgCopy = wgCopy,
            onRemove = { onRemove(item.fileId) },
            onClick = {
                if (!isVid && uri.isNotBlank()) {
                    onPreviewPhotos(
                        WebGuestPhotoPreviewRequest(
                            items = listOf(photoItem),
                            startIndex = 0,
                            openAsAlbum = false,
                            isShared = true,
                        ),
                    )
                }
            },
        )
        return
    }
    WebGuestSharedFileRow(item, wgCopy, onRemove)
}

@Composable
private fun WebGuestSharedPhotoSingleRow(
    previewUri: String,
    isVideo: Boolean,
    wgCopy: WebGuestCopy,
    onRemove: () -> Unit,
    onClick: () -> Unit,
) {
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            WebGuestSideCircleButton(
                iconRes = R.drawable.ic_dismiss,
                contentDescription = wgCopy.removeSharedLabel,
                danger = true,
                onClick = onRemove,
            )
            CleanPhotoBubble(
                uriString = previewUri,
                timestampLabel = "",
                onClick = onClick,
                isVideo = isVideo,
            )
        }
    }
}

@Composable
private fun WebGuestFileBubbleContent(
    fileName: String,
    isDir: Boolean,
    title: String,
    subtitle: String,
    titleColor: androidx.compose.ui.graphics.Color,
    mutedColor: androidx.compose.ui.graphics.Color,
) {
    Row(
        modifier = Modifier.padding(horizontal = 12.dp, vertical = 9.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        FileTypeBadgeIcon(
            fileName = fileName,
            isDir = isDir,
            tint = mutedColor,
            size = 24.dp,
        )
        Column(modifier = Modifier.weight(1f, fill = false)) {
            Text(
                text = title,
                style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.SemiBold),
                color = titleColor,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = subtitle,
                style = MaterialTheme.typography.labelSmall,
                color = mutedColor,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
private fun WebGuestSharedFileRow(
    item: WebGuestTimelineItem.SharedItem,
    wgCopy: WebGuestCopy,
    onRemove: (String) -> Unit,
) {
    val t = Teleport.tokens
    val warmMonoOut = t.isDark && t.bubbleOut == GRAPHITE_DARK_BUBBLE_OUT
    val bg = if (warmMonoOut) t.text else t.bubbleOut
    val fg = if (warmMonoOut) t.surface else t.text
    val muted = if (warmMonoOut) t.surface.copy(alpha = 0.72f) else t.textMuted
    val dlSuffix =
        if (item.downloadCount > 0) {
            " · " + String.format(Locale.US, wgCopy.downloadedCountTemplate, item.downloadCount)
        } else {
            ""
        }
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            WebGuestSideCircleButton(
                iconRes = R.drawable.ic_dismiss,
                contentDescription = wgCopy.removeSharedLabel,
                danger = true,
                onClick = { onRemove(item.fileId) },
            )
            Surface(
                modifier = Modifier.widthIn(min = 160.dp, max = 268.dp),
                shape = WEB_GUEST_OUT_BUBBLE_SHAPE,
                color = bg,
            ) {
                WebGuestFileBubbleContent(
                    fileName = item.name,
                    isDir = item.isDir,
                    title = item.name,
                    subtitle = "${formatCompactSize(item.sizeBytes)}$dlSuffix",
                    titleColor = fg,
                    mutedColor = muted,
                )
            }
        }
    }
}

@Composable
private fun WebGuestReceivedCard(
    item: WebGuestTimelineItem.ReceivedFile,
    wgCopy: WebGuestCopy,
    onOpen: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onShare: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onPreviewPhotos: (WebGuestPhotoPreviewRequest) -> Unit,
) {
    val isPhoto = item.location.isNotBlank() && isWebGuestImageName(item.displayName, isDir = false)
    val isVideo = isWebGuestVideoName(item.displayName, isDir = false)
    if (isPhoto || isVideo) {
        WebGuestReceivedPhotoSingleRow(item, isVideo, wgCopy, onOpen, onShare, onPreviewPhotos)
        return
    }
    WebGuestReceivedFileRow(item, wgCopy, onOpen, onShare)
}

@Composable
private fun WebGuestReceivedPhotoSingleRow(
    item: WebGuestTimelineItem.ReceivedFile,
    isVideo: Boolean,
    wgCopy: WebGuestCopy,
    onOpen: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onShare: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onPreviewPhotos: (WebGuestPhotoPreviewRequest) -> Unit,
) {
    val photoItem =
        PreviewImageItem(
            uriString = item.location,
            displayName = item.displayName,
            exported = ExportedFile(item.displayName, item.displayName, item.location),
            transferId = item.id,
            isVideo = isVideo,
        )
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterStart) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            CleanPhotoBubble(
                uriString = item.location,
                timestampLabel = "",
                isVideo = isVideo,
                onClick = {
                    if (isVideo) {
                        onOpen(item)
                    } else {
                        onPreviewPhotos(
                            WebGuestPhotoPreviewRequest(
                                items = listOf(photoItem),
                                startIndex = 0,
                                openAsAlbum = false,
                                isShared = false,
                            ),
                        )
                    }
                },
            )
            WebGuestSideCircleButton(
                iconRes = R.drawable.ic_document,
                contentDescription = wgCopy.openFileLabel,
                onClick = { onOpen(item) },
            )
            WebGuestSideCircleButton(
                iconRes = R.drawable.ic_share_android,
                contentDescription = wgCopy.shareFileLabel,
                onClick = { onShare(item) },
            )
        }
    }
}

@Composable
private fun WebGuestReceivedFileRow(
    item: WebGuestTimelineItem.ReceivedFile,
    wgCopy: WebGuestCopy,
    onOpen: (WebGuestTimelineItem.ReceivedFile) -> Unit,
    onShare: (WebGuestTimelineItem.ReceivedFile) -> Unit,
) {
    val t = Teleport.tokens
    val showBorder = !t.isDark
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterStart) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Surface(
                modifier = Modifier.widthIn(min = 160.dp, max = 252.dp),
                shape = WEB_GUEST_IN_BUBBLE_SHAPE,
                color = t.bubbleIn,
                border = if (showBorder) BorderStroke(1.dp, t.border) else null,
            ) {
                WebGuestFileBubbleContent(
                    fileName = item.displayName,
                    isDir = false,
                    title = item.displayName,
                    subtitle = formatCompactSize(item.sizeBytes),
                    titleColor = t.text,
                    mutedColor = t.textMuted,
                )
            }
            WebGuestSideCircleButton(
                iconRes = R.drawable.ic_document,
                contentDescription = wgCopy.openFileLabel,
                onClick = { onOpen(item) },
            )
            WebGuestSideCircleButton(
                iconRes = R.drawable.ic_share_android,
                contentDescription = wgCopy.shareFileLabel,
                onClick = { onShare(item) },
            )
        }
    }
}

@Composable
private fun WebGuestApprovalCard(
    item: WebGuestTimelineItem.UploadApprovalRequest,
    wgCopy: WebGuestCopy,
    onResolve: (String, Boolean) -> Unit,
) {
    val t = Teleport.tokens
    Box(modifier = Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterStart) {
        Surface(
            modifier = Modifier.widthIn(max = 320.dp),
            shape = RoundedCornerShape(TeleportDimens.RadiusBlock),
            color = t.bubbleIn,
            border = BorderStroke(1.dp, t.accentStrong),
        ) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    text = String.format(Locale.US, wgCopy.approvalRequestTitle, item.senderName),
                    style = MaterialTheme.typography.labelSmall,
                    color = t.accentText,
                )
                Text(
                    text = "${item.fileName} (${formatCompactSize(item.sizeBytes)})",
                    style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.SemiBold),
                    color = t.text,
                )
                when (item.status) {
                    ApprovalStatus.PENDING ->
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            PrimaryButton(
                                text = wgCopy.acceptLabel,
                                onClick = { onResolve(item.uploadId, true) },
                            )
                            SecondaryButton(
                                text = wgCopy.rejectLabel,
                                onClick = { onResolve(item.uploadId, false) },
                            )
                        }
                    ApprovalStatus.ACCEPTED ->
                        Text(
                            text = wgCopy.acceptedLabel,
                            style = MaterialTheme.typography.labelSmall,
                            color = t.success,
                        )
                    ApprovalStatus.REJECTED ->
                        Text(
                            text = wgCopy.rejectedLabel,
                            style = MaterialTheme.typography.labelSmall,
                            color = t.danger,
                        )
                }
            }
        }
    }
}

internal fun formatPinDisplay(pin: String): String =
    if (pin.length == PIN_FULL_LEN) {
        "${pin.substring(0, PIN_GROUP_LEN)} ${pin.substring(PIN_GROUP_LEN)}"
    } else {
        pin
    }

private fun formatCompactSize(bytes: Long): String =
    when {
        bytes >= BYTES_GB -> String.format(Locale.US, "%.1f GB", bytes / BYTES_GB)
        bytes >= BYTES_MB -> String.format(Locale.US, "%.1f MB", bytes / BYTES_MB)
        bytes >= BYTES_KB -> String.format(Locale.US, "%.1f KB", bytes / BYTES_KB)
        else -> "$bytes B"
    }
