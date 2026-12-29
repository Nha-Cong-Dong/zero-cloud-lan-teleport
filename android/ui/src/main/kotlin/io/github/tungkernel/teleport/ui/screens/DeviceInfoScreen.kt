package io.github.tungkernel.teleport.ui.screens

import android.content.Intent
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.ui.FileKind
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.components.ActionRow
import io.github.tungkernel.teleport.ui.components.CompactImageThumb
import io.github.tungkernel.teleport.ui.components.ConnectByIpDialog
import io.github.tungkernel.teleport.ui.components.DeviceAvatar
import io.github.tungkernel.teleport.ui.components.IconAction
import io.github.tungkernel.teleport.ui.components.ImagePreviewDialog
import io.github.tungkernel.teleport.ui.components.LabeledSwitch
import io.github.tungkernel.teleport.ui.components.PageTopBar
import io.github.tungkernel.teleport.ui.components.PreviewImageItem
import io.github.tungkernel.teleport.ui.components.PrimaryButton
import io.github.tungkernel.teleport.ui.components.QuietButton
import io.github.tungkernel.teleport.ui.components.SecondaryButton
import io.github.tungkernel.teleport.ui.components.SectionHeader
import io.github.tungkernel.teleport.ui.components.SegmentedControl
import io.github.tungkernel.teleport.ui.components.SettingRow
import io.github.tungkernel.teleport.ui.components.StatusChip
import io.github.tungkernel.teleport.ui.components.ThumbnailCache
import io.github.tungkernel.teleport.ui.components.Tone
import io.github.tungkernel.teleport.ui.components.ToneText
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.formatSafTreeLabel
import io.github.tungkernel.teleport.ui.presenceLine
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.util.Calendar
import java.util.Locale

/**
 * Thông tin một máy đã ghép đôi, đồng bộ khung bên phải của bản máy tính: avatar theo OS, tên, trạng thái,
 * chip “Kết nối mã hóa an toàn”, 3 nút tròn thao tác nhanh, mục “Tùy chỉnh cho máy này” (tự động nhận riêng),
 * và mục “Kết nối và bảo mật” (mã máy, kết nối bằng IP, xóa lịch sử, hủy ghép đôi).
 */
@Composable
fun DeviceInfoScreen(
    peer: PeerStatus,
    os: String?,
    autoAcceptEnabled: Boolean,
    pinned: Boolean = false,
    nickname: String = "",
    clipboardSyncEnabled: Boolean = false,
    peerReceiveTreeUri: String? = null,
    peerTransfers: List<TransferSnapshot> = emptyList(),
    peerMessages: List<ChatEntry> = emptyList(),
    copy: UiCopy,
    modifier: Modifier = Modifier,
    onBack: (() -> Unit)?,
    onSearchInChat: () -> Unit,
    onToggleAutoAccept: (Boolean) -> Unit,
    onTogglePin: (Boolean) -> Unit = {},
    onSaveNickname: (String) -> Unit = {},
    onToggleClipboardSync: (Boolean) -> Unit = {},
    onSelectPeerFolder: (Uri?) -> Unit = {},
    onOpenExportedFile: (ExportedFile) -> Unit = {},
    onShareExportedFile: (ExportedFile) -> Unit = onOpenExportedFile,
    onDeleteTransferItem: (String, Int, String?) -> Unit = { _, _, _ -> },
    onReconnect: () -> Unit,
    onConnectByIp: (ip: String, port: Int) -> Unit,
    onInvalidAddress: () -> Unit,
    onClearHistory: () -> Unit,
    onCopiedValue: (String) -> Unit,
    onUnpair: () -> Unit,
) {
    val clipboard = LocalClipboardManager.current
    val effectiveOs = peer.os ?: os
    var confirmUnpair by remember { mutableStateOf(false) }
    var confirmClearHistory by remember { mutableStateOf(false) }
    var showConnectIp by remember { mutableStateOf(false) }
    val folderLauncher =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
            if (uri != null) onSelectPeerFolder(uri)
        }

    val copyFingerprint = {
        clipboard.setText(AnnotatedString(peer.shortFingerprint))
        onCopiedValue(peer.shortFingerprint)
    }
    DeviceInfoContent(
        peer = peer, os = effectiveOs, autoAcceptEnabled = autoAcceptEnabled, pinned = pinned,
        nickname = nickname, clipboardSyncEnabled = clipboardSyncEnabled,
        peerReceiveTreeUri = peerReceiveTreeUri, peerTransfers = peerTransfers,
        peerMessages = peerMessages, copy = copy, modifier = modifier, onBack = onBack,
        onSearchInChat = onSearchInChat, onToggleAutoAccept = onToggleAutoAccept,
        onTogglePin = onTogglePin, onSaveNickname = onSaveNickname,
        onToggleClipboardSync = onToggleClipboardSync,
        onChoosePeerFolder = { folderLauncher.launch(null) },
        onResetPeerFolder = { onSelectPeerFolder(null) },
        onOpenExportedFile = onOpenExportedFile, onShareExportedFile = onShareExportedFile,
        onDeleteTransferItem = onDeleteTransferItem,
        onReconnect = onReconnect,
        onCopyFingerprint = copyFingerprint, onOpenConnectIp = { showConnectIp = true },
        onRequestClearHistory = { confirmClearHistory = true },
        onRequestUnpair = { confirmUnpair = true },
    )
    DeviceInfoDialogs(
        peer = peer, showConnectIp = showConnectIp, confirmClearHistory = confirmClearHistory,
        confirmUnpair = confirmUnpair, copy = copy, onDismissConnectIp = { showConnectIp = false },
        onConnectByIp = onConnectByIp, onInvalidAddress = onInvalidAddress,
        onDismissClearHistory = { confirmClearHistory = false },
        onConfirmClearHistory = {
            confirmClearHistory = false
            onClearHistory()
        },
        onDismissUnpair = { confirmUnpair = false },
        onConfirmUnpair = {
            confirmUnpair = false
            onUnpair()
        },
    )
}

@Composable
private fun DeviceInfoContent(
    peer: PeerStatus,
    os: String?,
    autoAcceptEnabled: Boolean,
    pinned: Boolean,
    nickname: String,
    clipboardSyncEnabled: Boolean,
    peerReceiveTreeUri: String?,
    peerTransfers: List<TransferSnapshot>,
    peerMessages: List<ChatEntry>,
    copy: UiCopy,
    modifier: Modifier,
    onBack: (() -> Unit)?,
    onSearchInChat: () -> Unit,
    onToggleAutoAccept: (Boolean) -> Unit,
    onTogglePin: (Boolean) -> Unit,
    onSaveNickname: (String) -> Unit,
    onToggleClipboardSync: (Boolean) -> Unit,
    onChoosePeerFolder: () -> Unit,
    onResetPeerFolder: () -> Unit,
    onOpenExportedFile: (ExportedFile) -> Unit,
    onShareExportedFile: (ExportedFile) -> Unit,
    onDeleteTransferItem: (String, Int, String?) -> Unit,
    onReconnect: () -> Unit,
    onCopyFingerprint: () -> Unit,
    onOpenConnectIp: () -> Unit,
    onRequestClearHistory: () -> Unit,
    onRequestUnpair: () -> Unit,
) {
    val t = Teleport.tokens
    Column(modifier = modifier.background(t.surface)) {
        if (onBack != null) {
            PageTopBar(title = copy.deviceInfoLabel, onBack = onBack, backLabel = copy.backLabel)
        }
        Column(
            modifier =
                Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .navigationBarsPadding()
                    .verticalScroll(rememberScrollState())
                    .padding(20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            DeviceInfoHeader(peer, os, copy, onSearchInChat, onReconnect, onOpenConnectIp)
            Spacer(Modifier.height(20.dp))
            PeerCustomSection(
                autoAcceptEnabled = autoAcceptEnabled,
                pinned = pinned,
                nickname = nickname,
                clipboardSyncEnabled = clipboardSyncEnabled,
                peerReceiveTreeUri = peerReceiveTreeUri,
                copy = copy,
                onToggleAutoAccept = onToggleAutoAccept,
                onTogglePin = onTogglePin,
                onSaveNickname = onSaveNickname,
                onToggleClipboardSync = onToggleClipboardSync,
                onChoosePeerFolder = onChoosePeerFolder,
                onResetPeerFolder = onResetPeerFolder,
            )
            Spacer(Modifier.height(20.dp))
            SharedMediaSection(
                transfers = peerTransfers,
                messages = peerMessages,
                copy = copy,
                onOpenExportedFile = onOpenExportedFile,
                onShareExportedFile = onShareExportedFile,
                onDeleteTransferItem = onDeleteTransferItem,
            )
            Spacer(Modifier.height(20.dp))
            ConnectionSecuritySection(
                peer = peer,
                copy = copy,
                onCopyFingerprint = onCopyFingerprint,
                onRequestClearHistory = onRequestClearHistory,
                onRequestUnpair = onRequestUnpair,
            )
        }
    }
}

@Composable
private fun DeviceInfoHeader(
    peer: PeerStatus,
    os: String?,
    copy: UiCopy,
    onSearchInChat: () -> Unit,
    onReconnect: () -> Unit,
    onOpenConnectIp: () -> Unit,
) {
    val t = Teleport.tokens
    DeviceAvatar(os = os, online = peer.online, size = 72.dp)
    Spacer(Modifier.height(12.dp))
    Text(
        text = peer.name,
        style = MaterialTheme.typography.titleLarge,
        color = t.text,
        textAlign = TextAlign.Center,
    )
    Spacer(Modifier.height(4.dp))
    ToneText(
        text = presenceLine(peer.online, os, null, copy),
        tone = Tone.MUTED,
        textAlign = TextAlign.Center,
    )
    if (peer.online) {
        Spacer(Modifier.height(12.dp))
        StatusChip(text = copy.secureConnectionLabel, icon = R.drawable.ic_lock_closed)
    }
    Spacer(Modifier.height(16.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(20.dp), verticalAlignment = Alignment.Top) {
        QuickActionCircle(
            icon = R.drawable.ic_search,
            label = copy.searchChatHint.substringBefore(' '),
            contentDescription = copy.searchChatHint,
            onClick = onSearchInChat,
        )
        QuickActionCircle(
            icon = R.drawable.ic_arrow_clockwise,
            label = copy.reconnectLabel,
            contentDescription = copy.reconnectLabel,
            enabled = !peer.online && peer.address != null && peer.port != null,
            onClick = onReconnect,
        )
        QuickActionCircle(
            icon = R.drawable.ic_globe,
            label = copy.manualAddressButtonLabel,
            contentDescription = copy.connectByIpLabel,
            onClick = onOpenConnectIp,
        )
    }
}

@Composable
private fun QuickActionCircle(
    icon: Int,
    label: String,
    contentDescription: String,
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        modifier = Modifier.widthIn(min = 68.dp, max = 96.dp),
    ) {
        IconAction(
            icon = icon,
            contentDescription = contentDescription,
            outlined = true,
            enabled = enabled,
            onClick = onClick,
        )
        Spacer(Modifier.height(4.dp))
        ToneText(
            text = label,
            tone = Tone.MUTED,
            style = MaterialTheme.typography.labelSmall,
            textAlign = TextAlign.Center,
            maxLines = 2,
        )
    }
}

@Composable
private fun PeerCustomSection(
    autoAcceptEnabled: Boolean,
    pinned: Boolean,
    nickname: String,
    clipboardSyncEnabled: Boolean,
    peerReceiveTreeUri: String?,
    copy: UiCopy,
    onToggleAutoAccept: (Boolean) -> Unit,
    onTogglePin: (Boolean) -> Unit,
    onSaveNickname: (String) -> Unit,
    onToggleClipboardSync: (Boolean) -> Unit,
    onChoosePeerFolder: () -> Unit,
    onResetPeerFolder: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SectionHeader(text = copy.peerCustomSectionLabel)
        PeerNicknameRow(nickname = nickname, copy = copy, onSave = onSaveNickname)
        SettingRow(
            title = copy.pinPeerLabel,
            description = copy.pinPeerHint,
            trailing = {
                LabeledSwitch(
                    checked = pinned,
                    onCheckedChange = onTogglePin,
                    onLabel = copy.switchOn,
                    offLabel = copy.switchOff,
                )
            },
        )
        SettingRow(
            title = copy.autoAcceptPeerLabel,
            description = copy.autoAcceptPeerHint,
            trailing = {
                LabeledSwitch(
                    checked = autoAcceptEnabled,
                    onCheckedChange = onToggleAutoAccept,
                    onLabel = copy.switchOn,
                    offLabel = copy.switchOff,
                )
            },
        )
        SettingRow(
            title = copy.clipboardSyncPeerLabel,
            description = copy.clipboardSyncPeerHint,
            trailing = {
                LabeledSwitch(
                    checked = clipboardSyncEnabled,
                    onCheckedChange = onToggleClipboardSync,
                    onLabel = copy.switchOn,
                    offLabel = copy.switchOff,
                )
            },
        )
        SettingRow(
            title = copy.peerReceiveFolderLabel,
            description = formatSafTreeLabel(peerReceiveTreeUri) ?: copy.peerReceiveFolderDefault,
            below = {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SecondaryButton(
                        text = copy.chooseFolderLabel,
                        icon = R.drawable.ic_folder,
                        onClick = onChoosePeerFolder,
                    )
                    if (peerReceiveTreeUri != null) {
                        QuietButton(text = copy.resetDefaultLabel, onClick = onResetPeerFolder)
                    }
                }
            },
        )
    }
}

@Composable
private fun PeerNicknameRow(
    nickname: String,
    copy: UiCopy,
    onSave: (String) -> Unit,
) {
    val t = Teleport.tokens
    var draft by remember(nickname) { mutableStateOf(nickname) }
    val changed = draft.trim() != nickname.trim()
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusControl)
    SettingRow(
        title = copy.nicknameLabel,
        description = copy.nicknameHint,
        below = {
            Row(verticalAlignment = Alignment.CenterVertically) {
                BasicTextField(
                    value = draft,
                    onValueChange = { draft = it },
                    singleLine = true,
                    textStyle = MaterialTheme.typography.bodyMedium.copy(color = t.text),
                    cursorBrush = SolidColor(t.accentStrong),
                    modifier =
                        Modifier
                            .weight(1f)
                            .heightIn(min = 42.dp)
                            .clip(shape)
                            .background(t.surfaceRaised)
                            .border(TeleportDimens.Hairline, t.borderStrong, shape)
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                    decorationBox = { inner ->
                        Box(contentAlignment = Alignment.CenterStart) {
                            if (draft.isEmpty()) {
                                Text(
                                    text = copy.nicknameLabel,
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = t.textMuted,
                                )
                            }
                            inner()
                        }
                    },
                )
                Spacer(Modifier.width(8.dp))
                PrimaryButton(text = copy.saveLabel, onClick = { onSave(draft.trim()) }, enabled = changed)
            }
        },
    )
}

@Composable
private fun DeviceInfoDialogs(
    peer: PeerStatus,
    showConnectIp: Boolean,
    confirmClearHistory: Boolean,
    confirmUnpair: Boolean,
    copy: UiCopy,
    onDismissConnectIp: () -> Unit,
    onConnectByIp: (String, Int) -> Unit,
    onInvalidAddress: () -> Unit,
    onDismissClearHistory: () -> Unit,
    onConfirmClearHistory: () -> Unit,
    onDismissUnpair: () -> Unit,
    onConfirmUnpair: () -> Unit,
) {
    if (showConnectIp) {
        val initial =
            if (!peer.address.isNullOrBlank() && peer.port != null) {
                "${peer.address}:${peer.port}"
            } else {
                peer.address.orEmpty()
            }
        ConnectByIpDialog(
            peerName = peer.name,
            initialAddress = initial,
            copy = copy,
            onDismiss = onDismissConnectIp,
            onConnect = onConnectByIp,
            onInvalidAddress = onInvalidAddress,
        )
    }
    if (confirmClearHistory) {
        ClearHistoryConfirmDialog(
            title = String.format(Locale.US, copy.clearPeerHistoryConfirmTitle, peer.name),
            body = copy.clearPeerHistoryConfirmBody,
            confirmLabel = copy.confirmLabel,
            cancelLabel = copy.cancelLabel,
            onDismiss = onDismissClearHistory,
            onConfirm = onConfirmClearHistory,
        )
    }
    if (confirmUnpair) {
        UnpairConfirmDialog(
            copy = copy,
            peerName = peer.name,
            onDismiss = onDismissUnpair,
            onConfirm = onConfirmUnpair,
        )
    }
}

@Composable
private fun ConnectionSecuritySection(
    peer: PeerStatus,
    copy: UiCopy,
    onCopyFingerprint: () -> Unit,
    onRequestClearHistory: () -> Unit,
    onRequestUnpair: () -> Unit,
) {
    val t = Teleport.tokens
    var showSecurityDetails by remember(peer.deviceId) { mutableStateOf(false) }
    Column(modifier = Modifier.fillMaxWidth()) {
        SectionHeader(text = copy.connectionSectionLabel)
        ActionRow(
            text = copy.securityDetailsLabel,
            icon = R.drawable.ic_shield_checkmark,
            onClick = { showSecurityDetails = !showSecurityDetails },
        )
        if (showSecurityDetails) {
            Column(modifier = Modifier.fillMaxWidth().padding(start = 40.dp, end = 8.dp, bottom = 8.dp)) {
                ToneText(
                    text = String.format(Locale.US, copy.deviceIdTemplate, peer.deviceId.take(DEVICE_ID_CHARS)),
                    tone = Tone.MUTED,
                    style = MaterialTheme.typography.bodySmall,
                )
                Text(
                    text = peer.shortFingerprint,
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                    color = t.accentText,
                    modifier =
                        Modifier
                            .clip(RoundedCornerShape(TeleportDimens.MobileRadiusThumb))
                            .clickable(role = Role.Button, onClick = onCopyFingerprint)
                            .padding(vertical = 4.dp),
                )
            }
        }
        ActionRow(
            text = copy.clearPeerHistoryLabel,
            icon = R.drawable.ic_delete,
            onClick = onRequestClearHistory,
        )
        ActionRow(
            text = copy.unpairLabel,
            icon = R.drawable.ic_link_dismiss,
            danger = true,
            onClick = onRequestUnpair,
        )
    }
}

private const val DEVICE_ID_CHARS = 8
private const val SHARED_TAB_PHOTOS = 0
private const val SHARED_TAB_FILES = 1
private const val SHARED_TAB_LINKS = 2
private const val MAX_SHARED_PHOTOS = 32
private const val MAX_SHARED_ITEMS = 12
private val SHARED_URL_REGEX = Regex("https?://[^\\s<>\"']+")

@Composable
private fun SharedMediaSection(
    transfers: List<TransferSnapshot>,
    messages: List<ChatEntry>,
    copy: UiCopy,
    onOpenExportedFile: (ExportedFile) -> Unit,
    onShareExportedFile: (ExportedFile) -> Unit,
    onDeleteTransferItem: (String, Int, String?) -> Unit,
) {
    val context = LocalContext.current
    var selectedTab by remember { mutableIntStateOf(SHARED_TAB_PHOTOS) }
    var photos by remember { mutableStateOf<List<SharedPhotoEntry>>(emptyList()) }
    LaunchedEffect(context, transfers) {
        photos = withContext(Dispatchers.IO) { collectSharedPhotos(context, transfers) }
    }
    val docs = remember(transfers) { collectSharedDocs(transfers) }
    val links = remember(messages) { collectSharedLinks(messages) }
    val tabs =
        listOf(
            SHARED_TAB_PHOTOS to copy.sharedTabPhotos,
            SHARED_TAB_FILES to copy.sharedTabFiles,
            SHARED_TAB_LINKS to copy.sharedTabLinks,
        )
    var previewPhotoIndex by remember { mutableStateOf<Int?>(null) }
    Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        SectionHeader(text = copy.sharedMediaSectionTitle)
        SegmentedControl(options = tabs, selected = selectedTab, onSelect = { selectedTab = it })
        when (selectedTab) {
            SHARED_TAB_PHOTOS ->
                SharedPhotosStrip(photos = photos, copy = copy, onClickPhoto = { previewPhotoIndex = it })
            SHARED_TAB_FILES ->
                SharedDocsList(
                    docs = docs,
                    copy = copy,
                    onOpenExportedFile = onOpenExportedFile,
                    onDeleteDoc = { doc ->
                        onDeleteTransferItem(doc.transferId, doc.indexInTransfer, doc.exported.location)
                    },
                )
            else ->
                SharedLinksList(links = links, copy = copy)
        }
    }
    previewPhotoIndex?.let { startIdx ->
        SharedPhotosPreviewHost(
            photos = photos,
            startIndex = startIdx,
            copy = copy,
            onDismiss = { previewPhotoIndex = null },
            onOpenExportedFile = onOpenExportedFile,
            onShareExportedFile = onShareExportedFile,
            onDeletePhoto = { item ->
                onDeleteTransferItem(item.transferId, item.indexInTransfer, item.uriString)
                if (photos.size <= 1) previewPhotoIndex = null
            },
        )
    }
}

private data class SharedDocEntry(
    val exported: ExportedFile,
    val transferId: String,
    val indexInTransfer: Int,
)

private fun collectSharedPhotos(
    context: android.content.Context,
    transfers: List<TransferSnapshot>,
): List<SharedPhotoEntry> =
    buildList {
        for (tr in transfers.asReversed()) {
            tr.exportedFiles.forEachIndexed { idx, exp ->
                if (fileKindFor(exp.displayName, 1) == FileKind.IMAGE) {
                    add(SharedPhotoEntry(exp.location, tr.timestampMs, exp, tr.transferId, idx))
                }
            }
            if (tr.exportedFiles.isEmpty()) {
                val cached = ThumbnailCache.findCachedThumbnails(context, tr.transferId)
                cached.forEachIndexed { diskIdx, uri ->
                    val name = tr.files.getOrNull(diskIdx)?.name ?: tr.currentFileName
                    add(SharedPhotoEntry(uri, tr.timestampMs, null, tr.transferId, diskIdx, name))
                }
            }
        }
    }.take(MAX_SHARED_PHOTOS)

private fun collectSharedDocs(transfers: List<TransferSnapshot>): List<SharedDocEntry> =
    transfers.asReversed().flatMap { tr ->
        tr.exportedFiles.mapIndexedNotNull { idx, exp ->
            if (fileKindFor(exp.displayName, 1) != FileKind.IMAGE) {
                SharedDocEntry(exp, tr.transferId, idx)
            } else {
                null
            }
        }
    }.take(MAX_SHARED_ITEMS)

private fun collectSharedLinks(messages: List<ChatEntry>): List<String> =
    messages.asReversed().flatMap { msg ->
        SHARED_URL_REGEX.findAll(msg.text).map { it.value }.toList()
    }.distinct().take(MAX_SHARED_ITEMS)

@Composable
private fun SharedPhotosPreviewHost(
    photos: List<SharedPhotoEntry>,
    startIndex: Int,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenExportedFile: (ExportedFile) -> Unit,
    onShareExportedFile: (ExportedFile) -> Unit,
    onDeletePhoto: (PreviewImageItem) -> Unit,
) {
    if (photos.isEmpty()) {
        androidx.compose.runtime.LaunchedEffect(Unit) { onDismiss() }
        return
    }
    val galleryItems =
        remember(photos) {
            photos.map { entry ->
                PreviewImageItem(
                    uriString = entry.uriString,
                    displayName = entry.exported?.displayName ?: entry.displayName,
                    exported = entry.exported,
                    transferId = entry.transferId,
                    indexInTransfer = entry.indexInTransfer,
                )
            }
        }
    ImagePreviewDialog(
        items = galleryItems,
        initialIndex = startIndex.coerceIn(0, galleryItems.lastIndex),
        copy = copy,
        onDismiss = onDismiss,
        onOpenExternal = { item -> item.exported?.let(onOpenExportedFile) },
        onShare = { item -> item.exported?.let(onShareExportedFile) },
        onDelete = onDeletePhoto,
    )
}

private data class SharedPhotoEntry(
    val uriString: String,
    val timestampMs: Long,
    val exported: ExportedFile?,
    val transferId: String = "",
    val indexInTransfer: Int = 0,
    val displayName: String = "",
)

private fun monthHeadingLabel(
    timestampMs: Long,
    isEn: Boolean,
): String? {
    if (timestampMs <= 0L) return null
    val cal = Calendar.getInstance().apply { timeInMillis = timestampMs }
    val month = cal.get(Calendar.MONTH) + 1
    val year = cal.get(Calendar.YEAR)
    return if (isEn) "$month/$year" else "Tháng $month năm $year"
}

@Composable
private fun SharedPhotosStrip(
    photos: List<SharedPhotoEntry>,
    copy: UiCopy,
    onClickPhoto: (Int) -> Unit,
) {
    val t = Teleport.tokens
    if (photos.isEmpty()) {
        ToneText(
            text = copy.noSharedPhotosHint,
            tone = Tone.MUTED,
            style = MaterialTheme.typography.bodySmall,
        )
        return
    }
    val indexed = remember(photos) { photos.mapIndexed { idx, entry -> idx to entry } }
    val grouped =
        remember(indexed, copy.isEnglish) {
            indexed.groupBy { monthHeadingLabel(it.second.timestampMs, copy.isEnglish) }
        }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        for ((label, itemsInMonth) in grouped) {
            val shape = RoundedCornerShape(TeleportDimens.MobileRadiusCard)
            Column(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .clip(shape)
                        .background(t.surfaceRaised)
                        .border(TeleportDimens.Hairline, t.border, shape)
                        .padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (!label.isNullOrBlank()) {
                    Text(
                        text = label,
                        style = MaterialTheme.typography.labelLarge,
                        color = t.text,
                    )
                }
                for (rowItems in itemsInMonth.chunked(4)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        for ((globalIdx, entry) in rowItems) {
                            CompactImageThumb(
                                uriString = entry.uriString,
                                size = 72.dp,
                                onClick = { onClickPhoto(globalIdx) },
                                modifier = Modifier.weight(1f).aspectRatio(1f),
                            )
                        }
                        repeat(4 - rowItems.size) {
                            Spacer(Modifier.weight(1f))
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SharedDocsList(
    docs: List<SharedDocEntry>,
    copy: UiCopy,
    onOpenExportedFile: (ExportedFile) -> Unit,
    onDeleteDoc: (SharedDocEntry) -> Unit,
) {
    val t = Teleport.tokens
    if (docs.isEmpty()) {
        ToneText(
            text = copy.noSharedFilesHint,
            tone = Tone.MUTED,
            style = MaterialTheme.typography.bodySmall,
        )
        return
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        for (doc in docs) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(modifier = Modifier.weight(1f)) {
                    ActionRow(
                        text = doc.exported.displayName,
                        icon = R.drawable.ic_document,
                        onClick = { onOpenExportedFile(doc.exported) },
                    )
                }
                IconAction(
                    icon = R.drawable.ic_delete,
                    contentDescription = copy.deleteFileLabel,
                    tint = t.danger,
                    onClick = { onDeleteDoc(doc) },
                )
            }
        }
    }
}

@Composable
private fun SharedLinksList(
    links: List<String>,
    copy: UiCopy,
) {
    val context = LocalContext.current
    if (links.isEmpty()) {
        ToneText(
            text = copy.noSharedLinksHint,
            tone = Tone.MUTED,
            style = MaterialTheme.typography.bodySmall,
        )
        return
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        for (url in links) {
            ActionRow(
                text = url,
                icon = R.drawable.ic_globe,
                onClick = {
                    runCatching {
                        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                    }
                },
            )
        }
    }
}

/** Hộp xác nhận xóa lịch sử trò chuyện và lượt truyền. */
@Composable
fun ClearHistoryConfirmDialog(
    title: String,
    body: String,
    confirmLabel: String,
    cancelLabel: String,
    onDismiss: () -> Unit,
    onConfirm: () -> Unit,
) {
    val t = Teleport.tokens
    AlertDialog(
        onDismissRequest = onDismiss,
        shape = RoundedCornerShape(TeleportDimens.MobileRadiusDialog),
        containerColor = t.surfaceRaised,
        titleContentColor = t.text,
        textContentColor = t.textMuted,
        title = { Text(text = title, style = MaterialTheme.typography.titleMedium, color = t.text) },
        text = { Text(text = body, color = t.textMuted) },
        confirmButton = { QuietButton(text = confirmLabel, danger = true, onClick = onConfirm) },
        dismissButton = { QuietButton(text = cancelLabel, onClick = onDismiss) },
    )
}

/** Hộp xác nhận hủy ghép đôi; nút xác nhận là nút nguy hiểm (chữ `danger`). */
@Composable
fun UnpairConfirmDialog(
    copy: UiCopy,
    peerName: String? = null,
    onDismiss: () -> Unit,
    onConfirm: () -> Unit,
) {
    val t = Teleport.tokens
    val title =
        if (!peerName.isNullOrBlank()) {
            String.format(Locale.US, copy.unpairConfirmNamedTitle, peerName)
        } else {
            copy.unpairConfirmTitle
        }
    AlertDialog(
        onDismissRequest = onDismiss,
        shape = RoundedCornerShape(TeleportDimens.MobileRadiusDialog),
        containerColor = t.surfaceRaised,
        titleContentColor = t.text,
        textContentColor = t.textMuted,
        title = { Text(text = title, style = MaterialTheme.typography.titleMedium, color = t.text) },
        text = { Text(text = copy.unpairConfirmBody, color = t.textMuted) },
        confirmButton = { QuietButton(text = copy.unpairLabel.trimEnd('…'), danger = true, onClick = onConfirm) },
        dismissButton = { QuietButton(text = copy.cancelLabel, onClick = onDismiss) },
    )
}
