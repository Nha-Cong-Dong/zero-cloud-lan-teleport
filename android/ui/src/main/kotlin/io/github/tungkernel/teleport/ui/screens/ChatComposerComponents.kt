@file:Suppress("MatchingDeclarationName")

package io.github.tungkernel.teleport.ui.screens

import android.Manifest
import android.content.pm.PackageManager
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.components.AttachPickerSheet
import io.github.tungkernel.teleport.ui.components.AttachmentStagingTray
import io.github.tungkernel.teleport.ui.components.StagedAttachment
import io.github.tungkernel.teleport.ui.components.TakePictureWithGrantContract
import io.github.tungkernel.teleport.ui.components.extractClipboardPayload
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import kotlinx.coroutines.launch
import java.io.File

/**
 * Ô soạn trên Android: nút Ảnh/Video nhanh (Photo Picker), nút đính kèm (tệp/thư mục), nút dán từ bộ nhớ tạm,
 * ô nhập nhiều dòng và nút Gửi. Đệm `navigationBarsPadding()` trên nền thanh để tràn mép sạch.
 */
internal class ChatAttachLaunchers(
    val launchCamera: () -> Unit,
    val launchPhotos: () -> Unit,
    val launchFiles: () -> Unit,
    val launchFolder: () -> Unit,
)

@Composable
internal fun rememberChatAttachLaunchers(
    onStageUris: (List<Uri>, Boolean) -> Unit,
    onStageTreeUri: (Uri) -> Unit,
    onCreateCameraTarget: () -> Pair<File, Uri>?,
    onCameraError: () -> Unit,
    onCameraPermissionDenied: () -> Unit,
): ChatAttachLaunchers {
    val launchCamera =
        rememberCameraCaptureLauncher(
            onStagePhoto = { uri -> onStageUris(listOf(uri), true) },
            onCreateCameraTarget = onCreateCameraTarget,
            onCameraError = onCameraError,
            onCameraPermissionDenied = onCameraPermissionDenied,
        )
    val photoPicker =
        rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia()) { uris ->
            if (uris.isNotEmpty()) onStageUris(uris, false)
        }
    val filePicker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
            if (uris.isNotEmpty()) onStageUris(uris, false)
        }
    val folderPicker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onStageTreeUri(uri)
        }
    return ChatAttachLaunchers(
        launchCamera = launchCamera,
        launchPhotos = {
            photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo))
        },
        launchFiles = { filePicker.launch(arrayOf("*/*")) },
        launchFolder = { folderPicker.launch(null) },
    )
}

@Composable
private fun rememberCameraCaptureLauncher(
    onStagePhoto: (Uri) -> Unit,
    onCreateCameraTarget: () -> Pair<File, Uri>?,
    onCameraError: () -> Unit,
    onCameraPermissionDenied: () -> Unit,
): () -> Unit {
    val context = LocalContext.current
    var pendingCameraPath by rememberSaveable { mutableStateOf<String?>(null) }
    var pendingCameraUri by rememberSaveable { mutableStateOf<String?>(null) }
    val cameraLauncher =
        rememberLauncherForActivityResult(TakePictureWithGrantContract()) { captured ->
            val file = pendingCameraPath?.let(::File)
            val uri = pendingCameraUri?.let(Uri::parse)
            pendingCameraPath = null
            pendingCameraUri = null
            if (captured && file != null && uri != null && file.isFile && file.length() > 0L) {
                onStagePhoto(uri)
            } else if (file != null) {
                runCatching { file.delete() }
            }
        }
    val startCameraCapture = {
        val target = onCreateCameraTarget()
        if (target == null) {
            onCameraError()
        } else {
            pendingCameraPath = target.first.absolutePath
            pendingCameraUri = target.second.toString()
            runCatching { cameraLauncher.launch(target.second) }.onFailure {
                pendingCameraPath = null
                pendingCameraUri = null
                runCatching { target.first.delete() }
                onCameraError()
            }
        }
    }
    val permissionLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) startCameraCapture() else onCameraPermissionDenied()
        }
    return {
        val hasPerm =
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                PackageManager.PERMISSION_GRANTED
        if (hasPerm) startCameraCapture() else permissionLauncher.launch(Manifest.permission.CAMERA)
    }
}

@Composable
internal fun ChatComposer(
    text: String,
    stagedAttachments: List<StagedAttachment>,
    accentColor: String,
    copy: UiCopy,
    enabled: Boolean,
    onTextChange: (String) -> Unit,
    onSend: () -> Unit,
    onStageUris: (List<Uri>, Boolean) -> Unit,
    onRemoveStaged: (Uri) -> Unit,
    onStageTreeUri: (Uri) -> Unit,
    onCreateCameraTarget: () -> Pair<File, Uri>?,
    onCameraError: () -> Unit,
    onCameraPermissionDenied: () -> Unit,
    onPushClipboard: () -> Unit,
    onClipboardEmpty: () -> Unit,
) {
    val t = Teleport.tokens
    val context = LocalContext.current
    var showAttachSheet by remember { mutableStateOf(false) }
    val launchers =
        rememberChatAttachLaunchers(
            onStageUris = onStageUris,
            onStageTreeUri = onStageTreeUri,
            onCreateCameraTarget = onCreateCameraTarget,
            onCameraError = onCameraError,
            onCameraPermissionDenied = onCameraPermissionDenied,
        )
    val pasteClipboard = {
        val payload = extractClipboardPayload(context)
        when {
            payload.uris.isNotEmpty() -> onStageUris(payload.uris, false)
            payload.text.isNotBlank() -> onTextChange(if (text.isBlank()) payload.text else "$text\n${payload.text}")
            else -> onClipboardEmpty()
        }
    }
    Column(modifier = Modifier.fillMaxWidth().background(t.surface).navigationBarsPadding()) {
        AttachmentStagingTray(
            items = stagedAttachments,
            copy = copy,
            onAddMore = { showAttachSheet = true },
            onRemove = onRemoveStaged,
        )
        ComposerBarRow(
            text = text,
            hasStaged = stagedAttachments.isNotEmpty(),
            accentColor = accentColor,
            copy = copy,
            enabled = enabled,
            onOpenAttach = { showAttachSheet = true },
            onTextChange = onTextChange,
            onSend = onSend,
        )
    }
    if (showAttachSheet) {
        AttachPickerSheet(
            copy = copy,
            onDismiss = { showAttachSheet = false },
            onTakePhoto = launchers.launchCamera,
            onPickPhotos = launchers.launchPhotos,
            onPickFiles = launchers.launchFiles,
            onPickFolder = launchers.launchFolder,
            onPasteClipboard = pasteClipboard,
            onPushClipboard = onPushClipboard,
        )
    }
}

private val COMPOSER_PILL_SHAPE = RoundedCornerShape(26.dp)

@Composable
private fun ComposerBarRow(
    text: String,
    hasStaged: Boolean,
    accentColor: String,
    copy: UiCopy,
    enabled: Boolean,
    onOpenAttach: () -> Unit,
    onTextChange: (String) -> Unit,
    onSend: () -> Unit,
) {
    val t = Teleport.tokens
    val canSend = enabled && (text.isNotBlank() || hasStaged)
    Box(modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp)) {
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .clip(COMPOSER_PILL_SHAPE)
                    .background(t.surfaceRaised)
                    .border(TeleportDimens.Hairline, t.border, COMPOSER_PILL_SHAPE)
                    .padding(horizontal = 6.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            ComposerAttachButton(copy.attachLabel, enabled, onOpenAttach)
            ComposerTextField(
                text = text,
                hint = copy.messageHint,
                enabled = enabled,
                onTextChange = onTextChange,
                modifier = Modifier.weight(1f),
            )
            ComposerSendCircleButton(copy.sendLabel, canSend, accentColor, onSend)
        }
    }
}

@Composable
private fun ComposerAttachButton(
    contentDescription: String,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    Box(
        modifier =
            Modifier
                .size(36.dp)
                .clip(CircleShape)
                .clickable(enabled = enabled, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            painter = painterResource(R.drawable.ic_add),
            contentDescription = contentDescription,
            tint = t.textMuted,
            modifier = Modifier.size(20.dp),
        )
    }
}

@Composable
private fun ComposerSendCircleButton(
    contentDescription: String,
    canSend: Boolean,
    accentColor: String,
    onSend: () -> Unit,
) {
    val t = Teleport.tokens
    val warmMono = t.isDark && accentColor == AppSettings.ACCENT_GRAPHITE
    val sendBg =
        if (!canSend) {
            t.selected
        } else if (warmMono) {
            t.text
        } else {
            t.accentStrong
        }
    val sendTint =
        if (!canSend) {
            t.textMuted
        } else if (warmMono) {
            t.surface
        } else {
            t.surfaceRaised
        }
    Box(
        modifier =
            Modifier
                .size(34.dp)
                .clip(CircleShape)
                .background(sendBg)
                .clickable(enabled = canSend, role = Role.Button, onClick = onSend),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            painter = painterResource(R.drawable.ic_arrow_down),
            contentDescription = contentDescription,
            tint = sendTint,
            modifier = Modifier.size(18.dp).rotate(180f),
        )
    }
}

@Composable
private fun ComposerTextField(
    text: String,
    hint: String,
    enabled: Boolean,
    onTextChange: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    BasicTextField(
        value = text,
        onValueChange = onTextChange,
        enabled = enabled,
        maxLines = 5,
        textStyle = MaterialTheme.typography.bodyLarge.copy(color = t.text),
        cursorBrush = SolidColor(t.accentStrong),
        modifier = modifier.heightIn(min = 38.dp).padding(horizontal = 8.dp, vertical = 9.dp),
        decorationBox = { inner ->
            Box(contentAlignment = Alignment.CenterStart) {
                if (text.isEmpty()) {
                    Text(text = hint, style = MaterialTheme.typography.bodyLarge, color = t.textMuted)
                }
                inner()
            }
        },
    )
}

internal const val LIGHT_DANGER_HEX = 0xFFB5384DL
internal const val LIGHT_SUCCESS_HEX = 0xFF1B6E4EL
