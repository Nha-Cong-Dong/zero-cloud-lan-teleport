package io.github.tungkernel.teleport.ui.components

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.formatByteSize
import io.github.tungkernel.teleport.ui.parseManualHostPort
import io.github.tungkernel.teleport.ui.presenceLine
import io.github.tungkernel.teleport.ui.shortenMiddle
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens

/** Khung ảnh thu nhỏ gọn trong bong bóng truyền file; chạm để xem phóng to. */
@Composable
fun InlineImageThumbnail(
    uriString: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    var bitmap by remember(uriString) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(uriString) {
        bitmap = ThumbnailCache.loadThumbnail(context, uriString)
    }
    val img = bitmap ?: return
    val shape = RoundedCornerShape(TeleportDimens.RadiusCard)
    Image(
        bitmap = img,
        contentDescription = null,
        contentScale = ContentScale.Crop,
        modifier =
            modifier
                .fillMaxWidth()
                .heightIn(min = 120.dp, max = 210.dp)
                .clip(shape)
                .clickable(role = Role.Image, onClick = onClick),
    )
}

/** Hộp xem ảnh phóng to toàn màn hình kèm nút Mở ngoài và Chia sẻ. */
@Composable
fun ImagePreviewDialog(
    uriString: String,
    displayName: String,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenExternal: () -> Unit,
    onShare: () -> Unit,
) {
    val context = LocalContext.current
    var bitmap by remember(uriString) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(uriString) {
        bitmap = ThumbnailCache.loadPreview(context, uriString)
    }
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        ZoomableImagePreviewCanvas(
            uriString = uriString,
            bitmap = bitmap,
            displayName = displayName,
            copy = copy,
            onDismiss = onDismiss,
            onOpenExternal = onOpenExternal,
            onShare = onShare,
        )
    }
}

@Composable
private fun ZoomableImagePreviewCanvas(
    uriString: String,
    bitmap: ImageBitmap?,
    displayName: String,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenExternal: () -> Unit,
    onShare: () -> Unit,
) {
    var scale by remember(uriString) { mutableFloatStateOf(1f) }
    var offset by remember(uriString) { mutableStateOf(Offset.Zero) }
    Box(
        modifier =
            Modifier
                .fillMaxSize()
                .background(Color.Black.copy(alpha = 0.92f))
                .pointerInput(uriString) {
                    detectTransformGestures { _, pan, zoom, _ ->
                        val nextScale = (scale * zoom).coerceIn(1f, MAX_PREVIEW_ZOOM)
                        scale = nextScale
                        offset = if (nextScale > 1f) offset + pan else Offset.Zero
                    }
                }
                .pointerInput(uriString) {
                    detectTapGestures(
                        onDoubleTap = {
                            if (scale > 1f) {
                                scale = 1f
                                offset = Offset.Zero
                            } else {
                                scale = DOUBLE_TAP_ZOOM
                            }
                        },
                    )
                },
    ) {
        bitmap?.let { img ->
            Image(
                bitmap = img,
                contentDescription = displayName,
                contentScale = ContentScale.Fit,
                modifier =
                    Modifier
                        .fillMaxSize()
                        .padding(vertical = 64.dp, horizontal = 8.dp)
                        .graphicsLayer(
                            scaleX = scale,
                            scaleY = scale,
                            translationX = offset.x,
                            translationY = offset.y,
                        ),
            )
        }
        PreviewTopBar(
            displayName = displayName,
            copy = copy,
            modifier = Modifier.align(Alignment.TopCenter),
            onDismiss = onDismiss,
            onShare = onShare,
            onOpenExternal = onOpenExternal,
        )
    }
}

@Composable
private fun PreviewTopBar(
    displayName: String,
    copy: UiCopy,
    modifier: Modifier = Modifier,
    onDismiss: () -> Unit,
    onShare: () -> Unit,
    onOpenExternal: () -> Unit,
) {
    Row(
        modifier =
            modifier
                .fillMaxWidth()
                .background(Color.Black.copy(alpha = 0.55f))
                .statusBarsPadding()
                .padding(horizontal = 8.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconAction(
            icon = R.drawable.ic_dismiss,
            contentDescription = copy.closeLabel,
            tint = Color.White,
            onClick = onDismiss,
        )
        Spacer(Modifier.width(8.dp))
        Text(
            text = shortenMiddle(displayName, maxChars = 32),
            style = MaterialTheme.typography.bodyLarge,
            color = Color.White,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        IconAction(
            icon = R.drawable.ic_share_android,
            contentDescription = copy.shareLabel,
            tint = Color.White,
            onClick = onShare,
        )
        IconAction(
            icon = R.drawable.ic_folder_open,
            contentDescription = copy.openFileLabel,
            tint = Color.White,
            onClick = onOpenExternal,
        )
    }
}

/** Bottom Sheet liệt kê toàn bộ tệp trong một lượt truyền nhiều tệp, hỗ trợ Mở và Chia sẻ từng tệp. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TransferFilesSheet(
    snapshot: TransferSnapshot,
    language: String,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
) {
    val t = Teleport.tokens
    val exportedByRel = remember(snapshot.exportedFiles) { snapshot.exportedFiles.associateBy { it.relPath } }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        Column(modifier = Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 16.dp)) {
            Text(
                text = "${copy.filesListTitle} (${snapshot.totalFiles})",
                style = MaterialTheme.typography.titleMedium,
                color = t.text,
            )
            ToneText(
                text = formatByteSize(snapshot.totalBytes, language),
                tone = Tone.MUTED,
                style = MaterialTheme.typography.bodySmall,
            )
            Spacer(Modifier.height(12.dp))
            HorizontalDivider(color = t.border)
            TransferFilesList(snapshot, exportedByRel, language, copy, onOpenFile, onShareFile)
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun TransferFilesList(
    snapshot: TransferSnapshot,
    exportedByRel: Map<String, ExportedFile>,
    language: String,
    copy: UiCopy,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
) {
    LazyColumn(modifier = Modifier.fillMaxWidth().heightIn(max = 420.dp)) {
        if (snapshot.files.isNotEmpty()) {
            itemsIndexed(snapshot.files, key = { idx, entry -> "$idx:${entry.relPath}" }) { _, entry ->
                val openable = exportedByRel[entry.relPath]?.takeIf { it.location.startsWith(CONTENT_URI_PREFIX) }
                FileListRow(
                    title = entry.relPath.ifBlank { entry.name },
                    subtitle = if (entry.isDir) null else formatByteSize(entry.size, language),
                    isDir = entry.isDir,
                    openable = openable,
                    copy = copy,
                    onOpen = { openable?.let(onOpenFile) },
                    onShare = { openable?.let(onShareFile) },
                )
            }
        } else {
            itemsIndexed(
                snapshot.exportedFiles,
                key = { idx, exp -> "$idx:${exp.location}:${exp.relPath}" },
            ) { _, exp ->
                val openable = exp.takeIf { it.location.startsWith(CONTENT_URI_PREFIX) }
                FileListRow(
                    title = exp.displayName.ifBlank { exp.relPath },
                    subtitle = exp.relPath.takeIf { it != exp.displayName },
                    isDir = false,
                    openable = openable,
                    copy = copy,
                    onOpen = { openable?.let(onOpenFile) },
                    onShare = { openable?.let(onShareFile) },
                )
            }
        }
    }
}

@Composable
private fun FileListRow(
    title: String,
    subtitle: String?,
    isDir: Boolean,
    openable: ExportedFile?,
    copy: UiCopy,
    onOpen: () -> Unit,
    onShare: () -> Unit,
) {
    val t = Teleport.tokens
    val icon = if (isDir) R.drawable.ic_folder else fileKindFor(title, 1).icon
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .then(if (openable != null) Modifier.clickable(role = Role.Button, onClick = onOpen) else Modifier)
                .padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            painter = painterResource(icon),
            contentDescription = null,
            tint = t.textMuted,
            modifier = Modifier.size(20.dp),
        )
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = shortenMiddle(title, maxChars = 34),
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.Medium,
                color = t.text,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (!subtitle.isNullOrBlank()) {
                ToneText(text = subtitle, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall, maxLines = 1)
            }
        }
        if (openable != null) {
            IconAction(icon = R.drawable.ic_share_android, contentDescription = copy.shareLabel, onClick = onShare)
            IconAction(icon = R.drawable.ic_folder_open, contentDescription = copy.openFileLabel, onClick = onOpen)
        }
    }
}

/** Bottom Sheet chọn nguồn gửi trên Android: Ảnh & Video, File, Thư mục, hoặc Dán từ bộ nhớ tạm. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AttachPickerSheet(
    copy: UiCopy,
    onDismiss: () -> Unit,
    onPickPhotos: () -> Unit,
    onPickFiles: () -> Unit,
    onPickFolder: () -> Unit,
    onPasteClipboard: () -> Unit,
) {
    val t = Teleport.tokens
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 16.dp, vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Text(text = copy.attachLabel, style = MaterialTheme.typography.titleMedium, color = t.text)
            Spacer(Modifier.height(6.dp))
            AttachOptionRow(
                icon = R.drawable.ic_image,
                title = copy.attachPhotosLabel,
                subtitle = copy.attachPhotosDesc,
                onClick = {
                    onDismiss()
                    onPickPhotos()
                },
            )
            AttachOptionRow(
                icon = R.drawable.ic_attach,
                title = copy.attachFilesLabel,
                subtitle = copy.attachFilesDesc,
                onClick = {
                    onDismiss()
                    onPickFiles()
                },
            )
            AttachOptionRow(
                icon = R.drawable.ic_folder,
                title = copy.attachFolderLabel,
                subtitle = copy.attachFolderDesc,
                onClick = {
                    onDismiss()
                    onPickFolder()
                },
            )
            AttachOptionRow(
                icon = R.drawable.ic_clipboard_paste,
                title = copy.pasteClipboardLabel,
                subtitle = copy.pasteClipboardDesc,
                onClick = {
                    onDismiss()
                    onPasteClipboard()
                },
            )
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun AttachOptionRow(
    icon: Int,
    title: String,
    subtitle: String,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.RadiusCard)
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .clip(shape)
                .clickable(role = Role.Button, onClick = onClick)
                .padding(horizontal = 10.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier =
                Modifier
                    .size(40.dp)
                    .clip(RoundedCornerShape(TeleportDimens.RadiusCard))
                    .background(t.accentSubtle),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(icon),
                contentDescription = null,
                tint = t.accentText,
                modifier = Modifier.size(20.dp),
            )
        }
        Spacer(Modifier.width(14.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.bodyLarge,
                fontWeight = FontWeight.Medium,
                color = t.text,
            )
            ToneText(text = subtitle, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
        }
    }
}

/** Hộp nhập địa chỉ IP thủ công để nối lại một máy đã ghép đôi khi đổi mạng hoặc không có mDNS. */
@Composable
fun ConnectByIpDialog(
    peerName: String,
    initialAddress: String,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onConnect: (ip: String, port: Int) -> Unit,
    onInvalidAddress: () -> Unit,
) {
    val t = Teleport.tokens
    var input by rememberSaveable { mutableStateOf(initialAddress) }
    val submit = {
        val parsed = parseManualHostPort(input)
        if (parsed == null) {
            onInvalidAddress()
        } else {
            onConnect(parsed.ip, parsed.port)
            onDismiss()
        }
    }
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            shape = RoundedCornerShape(TeleportDimens.RadiusBlock),
            color = t.surfaceRaised,
            contentColor = t.text,
            modifier = Modifier.padding(16.dp).widthIn(max = 440.dp).fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(20.dp)) {
                Text(
                    text = "${copy.connectByIpLabel.trimEnd('…')} · $peerName",
                    style = MaterialTheme.typography.titleMedium,
                    color = t.text,
                )
                Spacer(Modifier.height(6.dp))
                ToneText(text = copy.connectByIpHint, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
                Spacer(Modifier.height(14.dp))
                IpAddressInputField(
                    value = input,
                    placeholder = copy.manualAddressPlaceholder,
                    onValueChange = { input = it },
                    onSubmit = submit,
                )
                Spacer(Modifier.height(16.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End),
                ) {
                    SecondaryButton(text = copy.cancelLabel, onClick = onDismiss)
                    PrimaryButton(text = copy.connectLabel, onClick = submit, enabled = input.isNotBlank())
                }
            }
        }
    }
}

@Composable
private fun IpAddressInputField(
    value: String,
    placeholder: String,
    onValueChange: (String) -> Unit,
    onSubmit: () -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.RadiusControl)
    BasicTextField(
        value = value,
        onValueChange = onValueChange,
        singleLine = true,
        textStyle = MaterialTheme.typography.bodyLarge.copy(color = t.text),
        cursorBrush = SolidColor(t.accentStrong),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
        keyboardActions = KeyboardActions(onGo = { onSubmit() }),
        modifier =
            Modifier
                .fillMaxWidth()
                .heightIn(min = 44.dp)
                .clip(shape)
                .background(t.surface)
                .border(TeleportDimens.Hairline, t.borderStrong, shape)
                .padding(horizontal = 12.dp, vertical = 11.dp),
        decorationBox = { inner ->
            Box {
                if (value.isEmpty()) {
                    Text(text = placeholder, style = MaterialTheme.typography.bodyLarge, color = t.textMuted)
                }
                inner()
            }
        },
    )
}

/** Bottom Sheet thao tác nhanh khi nhấn giữ một máy trên Trang chính. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PeerQuickActionsSheet(
    peer: PeerStatus,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenChat: () -> Unit,
    onReconnect: () -> Unit,
    onOpenInfo: () -> Unit,
    onRequestUnpair: () -> Unit,
) {
    val t = Teleport.tokens
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        PeerQuickActionsContent(
            peer = peer,
            copy = copy,
            onDismiss = onDismiss,
            onOpenChat = onOpenChat,
            onReconnect = onReconnect,
            onOpenInfo = onOpenInfo,
            onRequestUnpair = onRequestUnpair,
        )
    }
}

@Composable
private fun PeerQuickActionsContent(
    peer: PeerStatus,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenChat: () -> Unit,
    onReconnect: () -> Unit,
    onOpenInfo: () -> Unit,
    onRequestUnpair: () -> Unit,
) {
    val t = Teleport.tokens
    Column(
        modifier =
            Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 16.dp, vertical = 4.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            DeviceAvatar(os = peer.os, online = peer.online)
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(text = peer.name, style = MaterialTheme.typography.titleMedium, color = t.text)
                ToneText(
                    text = presenceLine(peer.online, peer.os, null, copy),
                    tone = Tone.MUTED,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
        Spacer(Modifier.height(12.dp))
        HorizontalDivider(color = t.border)
        Spacer(Modifier.height(6.dp))
        ActionRow(text = copy.deviceInfoLabel, icon = R.drawable.ic_info, onClick = {
            onDismiss()
            onOpenInfo()
        })
        if (!peer.online && peer.address != null && peer.port != null) {
            ActionRow(text = copy.reconnectLabel, icon = R.drawable.ic_arrow_clockwise, onClick = {
                onDismiss()
                onReconnect()
            })
        } else {
            ActionRow(text = copy.sendLabel, icon = R.drawable.ic_attach, onClick = {
                onDismiss()
                onOpenChat()
            })
        }
        ActionRow(text = copy.unpairLabel, icon = R.drawable.ic_link_dismiss, danger = true, onClick = {
            onDismiss()
            onRequestUnpair()
        })
        Spacer(Modifier.height(16.dp))
    }
}

private const val CONTENT_URI_PREFIX = "content://"
private const val MAX_PREVIEW_ZOOM = 4f
private const val DOUBLE_TAP_ZOOM = 2.5f
