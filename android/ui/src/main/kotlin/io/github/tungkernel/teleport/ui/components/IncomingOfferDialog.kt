package io.github.tungkernel.teleport.ui.components

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.formatByteSize
import io.github.tungkernel.teleport.ui.formatFileCount
import io.github.tungkernel.teleport.ui.formatSafTreeLabel
import io.github.tungkernel.teleport.ui.shortenMiddle
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import java.util.Locale

private const val MAX_PREVIEW_FILES = 3

/**
 * Hộp thoại lời mời nhận file nổi (khớp mvp 7.3): bật lên khi có lời mời mới mà người dùng đang ở màn khác.
 * Cho phép xem nhanh danh sách file, đổi thư mục lưu, bật “Luôn nhận từ thiết bị này”, rồi Từ chối hoặc Nhận.
 */
@Composable
fun IncomingOfferDialog(
    offer: TransferSnapshot,
    peerOs: String?,
    settings: AppSettings,
    copy: UiCopy,
    onAccept: (alwaysAcceptFromPeer: Boolean) -> Unit,
    onReject: () -> Unit,
    onChangeFolder: (Uri) -> Unit,
    onOpenChat: () -> Unit,
) {
    val t = Teleport.tokens
    var alwaysAccept by remember(offer.transferId) { mutableStateOf(false) }
    val folderLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onChangeFolder(uri)
        }
    Dialog(
        onDismissRequest = onOpenChat,
        properties = DialogProperties(dismissOnClickOutside = false, usePlatformDefaultWidth = false),
    ) {
        Surface(
            shape = RoundedCornerShape(TeleportDimens.MobileRadiusDialog),
            color = t.surfaceRaised,
            contentColor = t.text,
            modifier = Modifier.padding(16.dp).widthIn(max = 460.dp).fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(20.dp)) {
                OfferDialogHeader(offer = offer, peerOs = peerOs, language = settings.language, copy = copy)
                Spacer(Modifier.height(14.dp))
                OfferFilePreviewList(offer = offer, language = settings.language, copy = copy)
                Spacer(Modifier.height(12.dp))
                OfferDestinationControls(
                    receiveTreeUri = settings.receiveTreeUri,
                    alwaysAccept = alwaysAccept,
                    copy = copy,
                    onToggleAlwaysAccept = { alwaysAccept = !alwaysAccept },
                    onChangeFolder = { folderLauncher.launch(null) },
                )
                Spacer(Modifier.height(14.dp))
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    SecondaryButton(text = copy.rejectLabel, onClick = onReject, modifier = Modifier.weight(1f))
                    PrimaryButton(
                        text = copy.acceptLabel,
                        onClick = { onAccept(alwaysAccept) },
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }
    }
}

@Composable
private fun OfferDialogHeader(
    offer: TransferSnapshot,
    peerOs: String?,
    language: String,
    copy: UiCopy,
) {
    val t = Teleport.tokens
    Row(verticalAlignment = Alignment.CenterVertically) {
        DeviceAvatar(os = peerOs, online = true)
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = String.format(Locale.US, copy.incomingOfferBannerTitle, offer.peerName),
                style = MaterialTheme.typography.titleMedium,
                color = t.text,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            ToneText(
                text = "${formatFileCount(copy, offer.totalFiles)} · ${formatByteSize(offer.totalBytes, language)}",
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
            )
        }
    }
}

@Composable
private fun OfferDestinationControls(
    receiveTreeUri: String?,
    alwaysAccept: Boolean,
    copy: UiCopy,
    onToggleAlwaysAccept: () -> Unit,
    onChangeFolder: () -> Unit,
) {
    val t = Teleport.tokens
    val customFolder = formatSafTreeLabel(receiveTreeUri)
    if (customFolder != null) {
        Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            ToneText(
                text = String.format(Locale.US, copy.saveToTemplate, customFolder),
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
                maxLines = 1,
                modifier = Modifier.weight(1f),
            )
            Spacer(Modifier.width(8.dp))
            QuietButton(text = copy.chooseFolderLabel, onClick = onChangeFolder)
        }
    }
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .clickable(role = Role.Checkbox, onClick = onToggleAlwaysAccept)
                .padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(
            checked = alwaysAccept,
            onCheckedChange = null,
            colors =
                CheckboxDefaults.colors(
                    checkedColor = t.accentStrong,
                    checkmarkColor = t.surfaceRaised,
                    uncheckedColor = t.borderStrong,
                ),
        )
        Spacer(Modifier.width(8.dp))
        Text(
            text = copy.alwaysAcceptFromPeerLabel,
            style = MaterialTheme.typography.bodyMedium,
            color = t.text,
            modifier = Modifier.weight(1f),
        )
        if (customFolder == null) {
            QuietButton(text = copy.chooseFolderLabel, onClick = onChangeFolder)
        }
    }
}

@Composable
private fun OfferFilePreviewList(
    offer: TransferSnapshot,
    language: String,
    copy: UiCopy,
) {
    val items = offer.files.take(MAX_PREVIEW_FILES)
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (items.isEmpty()) {
            OfferPreviewRow(
                icon = fileKindFor(offer.currentFileName, offer.totalFiles).icon,
                title = shortenMiddle(offer.currentFileName),
                sizeLabel = null,
            )
        } else {
            for (f in items) {
                OfferPreviewRow(
                    icon = if (f.isDir) R.drawable.ic_folder else fileKindFor(f.name, 1).icon,
                    title = shortenMiddle(f.relPath.ifBlank { f.name }, maxChars = 30),
                    sizeLabel = if (f.isDir) null else formatByteSize(f.size, language),
                )
            }
            val remaining = offer.totalFiles - items.size
            if (remaining > 0) {
                ToneText(
                    text = String.format(Locale.US, copy.moreFilesTemplate, remaining),
                    tone = Tone.MUTED,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
    }
}

@Composable
private fun OfferPreviewRow(
    icon: Int,
    title: String,
    sizeLabel: String?,
) {
    val t = Teleport.tokens
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Icon(
            painter = painterResource(icon),
            contentDescription = null,
            tint = t.textMuted,
            modifier = Modifier.size(18.dp),
        )
        Spacer(Modifier.width(8.dp))
        Text(
            text = title,
            style = MaterialTheme.typography.bodyMedium,
            fontWeight = FontWeight.Medium,
            color = t.text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        if (sizeLabel != null) {
            Spacer(Modifier.width(8.dp))
            ToneText(text = sizeLabel, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
        }
    }
}
