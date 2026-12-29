package io.github.tungkernel.teleport.ui.components

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.ReceiptVerification
import io.github.tungkernel.teleport.app.SavedReceiptInfo
import io.github.tungkernel.teleport.core.Receipts
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.formatByteSize
import io.github.tungkernel.teleport.ui.shortenMiddle
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.theme.TeleportSheetShape
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** Bottom Sheet duyệt danh sách biên lai ký số đã lưu và kiểm tra chữ ký biên lai từ file ngoài. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ReceiptViewerSheet(
    savedReceipts: List<SavedReceiptInfo>,
    initialVerification: ReceiptVerification?,
    language: String,
    copy: UiCopy,
    onVerifySaved: (File) -> ReceiptVerification,
    onVerifyExternalUri: (Uri) -> ReceiptVerification,
    onDismiss: () -> Unit,
) {
    val t = Teleport.tokens
    val coroutineScope = rememberCoroutineScope()
    var selectedResult by remember(initialVerification) { mutableStateOf(initialVerification) }
    val filePicker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
            if (uri != null) {
                coroutineScope.launch {
                    selectedResult = withContext(Dispatchers.IO) { onVerifyExternalUri(uri) }
                }
            }
        }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        shape = TeleportSheetShape,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        ReceiptViewerSheetContent(
            savedReceipts = savedReceipts,
            selectedResult = selectedResult,
            language = language,
            copy = copy,
            onPickExternal = { filePicker.launch(arrayOf("application/json", "*/*")) },
            onSelectSaved = { file ->
                coroutineScope.launch {
                    selectedResult = withContext(Dispatchers.IO) { onVerifySaved(file) }
                }
            },
        )
    }
}

@Composable
private fun ReceiptViewerSheetContent(
    savedReceipts: List<SavedReceiptInfo>,
    selectedResult: ReceiptVerification?,
    language: String,
    copy: UiCopy,
    onPickExternal: () -> Unit,
    onSelectSaved: (File) -> Unit,
) {
    val t = Teleport.tokens
    Column(
        modifier = Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 16.dp, vertical = 4.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = copy.receiptsTitle,
                style = MaterialTheme.typography.titleMedium,
                color = t.text,
                modifier = Modifier.weight(1f),
            )
            SecondaryButton(
                text = copy.verifyReceiptFileLabel,
                icon = R.drawable.ic_shield_checkmark,
                onClick = onPickExternal,
            )
        }
        selectedResult?.let { result ->
            ReceiptVerificationDetailCard(result = result, language = language, copy = copy)
            HorizontalDivider(color = t.border)
        }
        if (savedReceipts.isEmpty()) {
            ToneText(text = copy.receiptsEmptyHint, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxWidth().heightIn(max = 280.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                items(savedReceipts, key = { it.file.name }) { item ->
                    SavedReceiptRow(item = item, language = language, onClick = { onSelectSaved(item.file) })
                }
            }
        }
        Spacer(Modifier.height(12.dp))
    }
}

@Composable
private fun SavedReceiptRow(
    item: SavedReceiptInfo,
    language: String,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    val payload = item.receipt.payload
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusInner)
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(shape)
                .background(t.surface)
                .border(TeleportDimens.Hairline, t.border, shape)
                .clickable(role = Role.Button, onClick = onClick)
                .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = "${payload.peerName} · ${payload.files.size} file",
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.Medium,
                color = t.text,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            ToneText(
                text =
                    "${Receipts.formatUtcSeconds(payload.completedAt)} · " +
                        formatByteSize(payload.totalBytes, language),
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
                maxLines = 1,
            )
        }
    }
}

@Composable
private fun ReceiptVerificationDetailCard(
    result: ReceiptVerification,
    language: String,
    copy: UiCopy,
) {
    val t = Teleport.tokens
    val badgeTone =
        when {
            !result.valid -> Tone.DANGER
            result.trustedSigner == true -> Tone.SUCCESS
            else -> Tone.WARNING
        }
    val badgeText =
        when {
            !result.valid -> copy.receiptInvalidStatus
            result.trustedSigner == true -> copy.receiptVerifiedTrustedStatus
            else -> copy.receiptVerifiedUnknownStatus
        }
    val detailShape = RoundedCornerShape(TeleportDimens.MobileRadiusInner)
    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(detailShape)
                .background(t.surface)
                .border(TeleportDimens.Hairline, t.borderStrong, detailShape)
                .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        ToneText(text = badgeText, tone = badgeTone, fontWeight = FontWeight.SemiBold)
        result.receipt?.payload?.let { payload ->
            val shortFp = DeviceIdentity.formatFingerprint(payload.signerFingerprint.take(SHORT_FP_CHARS))
            ToneText(
                text = "${payload.peerName} · ${Receipts.formatUtcSeconds(payload.completedAt)}",
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
            )
            Text(
                text = "ECDSA P-256 · $shortFp",
                style = MaterialTheme.typography.labelSmall,
                fontFamily = FontFamily.Monospace,
                color = t.accentText,
            )
            for (f in payload.files.take(MAX_PREVIEW_FILES)) {
                Text(
                    text = "• ${shortenMiddle(
                        f.name,
                        26,
                    )} (${formatByteSize(f.size, language)}) · ${f.merkleRoot.take(HASH_PREFIX)}",
                    style = MaterialTheme.typography.labelSmall,
                    fontFamily = FontFamily.Monospace,
                    color = t.textMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        for (err in result.errors) {
            ToneText(text = err, tone = Tone.DANGER, style = MaterialTheme.typography.bodySmall)
        }
    }
}

private const val SHORT_FP_CHARS = 16
private const val HASH_PREFIX = 12
private const val MAX_PREVIEW_FILES = 6
