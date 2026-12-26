package io.github.tungkernel.teleport.ui.components

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.MediaStore
import android.provider.OpenableColumns
import androidx.activity.result.contract.ActivityResultContract
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.ui.FileKind
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.formatSafTreeLabel
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens

/**
 * Hợp đồng chụp ảnh gắn rõ `FLAG_GRANT_READ/WRITE_URI_PERMISSION` và `ClipData` cho FileProvider
 * để máy ảnh hệ thống trên mọi dòng Android (kể cả MIUI/HyperOS) ghi ảnh không bị lỗi quyền.
 */
class TakePictureWithGrantContract : ActivityResultContract<Uri, Boolean>() {
    override fun createIntent(
        context: Context,
        input: Uri,
    ): Intent =
        Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
            putExtra(MediaStore.EXTRA_OUTPUT, input)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            clipData = ClipData.newRawUri("", input)
        }

    override fun parseResult(
        resultCode: Int,
        intent: Intent?,
    ): Boolean = resultCode == Activity.RESULT_OK
}

/** Một ảnh, file hoặc thư mục đang xếp chờ trong khay đính kèm trước khi bấm Gửi. */
data class StagedAttachment(
    val uri: Uri,
    val displayName: String,
    val isImage: Boolean,
    val isTree: Boolean = false,
)

/** Nội dung đọc được từ clipboard Android: danh sách URI ảnh/file hoặc chuỗi văn bản. */
data class ClipboardPastePayload(
    val uris: List<Uri>,
    val text: String,
)

/** Đọc URI ảnh/file hoặc văn bản từ clipboard hệ thống Android. */
fun extractClipboardPayload(context: Context): ClipboardPastePayload {
    val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
    val clip = cm?.primaryClip ?: return ClipboardPastePayload(emptyList(), "")
    val uris = mutableListOf<Uri>()
    val texts = mutableListOf<String>()
    for (i in 0 until clip.itemCount) {
        val item = clip.getItemAt(i)
        val uri = item.uri
        if (uri != null && uri.scheme == "content") {
            uris.add(uri)
        } else {
            val txt = item.coerceToText(context)?.toString()?.trim().orEmpty()
            if (txt.isNotEmpty()) texts.add(txt)
        }
    }
    return ClipboardPastePayload(uris = uris, text = texts.joinToString("\n"))
}

/** Dựng mục xếp chờ cho thư mục chọn qua SAF (`OpenDocumentTree`). */
fun resolveStagedTree(uri: Uri): StagedAttachment {
    val label = formatSafTreeLabel(uri.toString()) ?: uri.lastPathSegment.orEmpty().ifBlank { "folder" }
    return StagedAttachment(uri = uri, displayName = label, isImage = false, isTree = true)
}

/** Đọc tên hiển thị và nhận diện ảnh an toàn cho một [Uri] xếp chờ. */
fun resolveStagedAttachment(
    context: Context,
    uri: Uri,
    forceImage: Boolean = false,
): StagedAttachment {
    val resolver = context.applicationContext.contentResolver
    val name =
        runCatching {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                val idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (c.moveToFirst() && idx >= 0 && !c.isNull(idx)) c.getString(idx) else null
            }
        }.getOrNull()?.takeIf { it.isNotBlank() } ?: uri.lastPathSegment.orEmpty().ifBlank { "file" }
    val mime = runCatching { resolver.getType(uri).orEmpty().lowercase() }.getOrDefault("")
    val isImage =
        forceImage ||
            (mime.startsWith("image/") && mime != "image/svg+xml") ||
            fileKindFor(name, 1) == FileKind.IMAGE
    return StagedAttachment(uri = uri, displayName = name, isImage = isImage)
}

/** Một ô ảnh thu nhỏ vuông bo góc cắt giữa (`52.dp`), hỗ trợ lớp phủ `+N` khi vượt quá 4 ảnh. */
@Composable
fun CompactImageThumb(
    uriString: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    size: Dp = 52.dp,
    extraCount: Int = 0,
) {
    val context = LocalContext.current
    val t = Teleport.tokens
    var bitmap by remember(uriString) { mutableStateOf(ThumbnailCache.getCachedThumbnail(uriString)) }
    LaunchedEffect(uriString) {
        if (bitmap == null) {
            bitmap = ThumbnailCache.loadThumbnail(context, uriString)
        }
    }
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusThumb)
    Box(
        modifier =
            modifier
                .size(size)
                .clip(shape)
                .background(t.surface)
                .border(TeleportDimens.Hairline, t.border, shape)
                .clickable(role = Role.Image, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        val img = bitmap
        if (img != null) {
            Image(
                bitmap = img,
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        } else {
            Icon(
                painter = painterResource(R.drawable.ic_image),
                contentDescription = null,
                tint = t.textMuted,
                modifier = Modifier.size(20.dp),
            )
        }
        if (extraCount > 0) {
            Box(
                modifier = Modifier.fillMaxSize().background(t.text.copy(alpha = 0.62f)),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = "+$extraCount",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                    color = t.surfaceRaised,
                )
            }
        }
    }
}

/**
 * Thẻ ảnh đơn tối giản cho luồng chat: chỉ hiện ảnh bo góc lớn sạch sẽ (ẩn tên file và giờ thường trực).
 * Chạm để phóng to toàn màn hình; giữ lâu để xem mốc thời gian cụ thể.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun CleanPhotoBubble(
    uriString: String,
    timestampLabel: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val t = Teleport.tokens
    var bitmap by remember(uriString) { mutableStateOf(ThumbnailCache.getCachedThumbnail(uriString)) }
    var showTimestamp by remember(uriString) { mutableStateOf(false) }
    LaunchedEffect(uriString) {
        if (bitmap == null) {
            bitmap = ThumbnailCache.loadThumbnail(context, uriString)
        }
    }
    val shape = RoundedCornerShape(22.dp)
    Box(
        modifier =
            modifier
                .size(width = 244.dp, height = 204.dp)
                .clip(shape)
                .background(t.surfaceRaised)
                .combinedClickable(
                    onClick = onClick,
                    onLongClick = { showTimestamp = !showTimestamp },
                ),
        contentAlignment = Alignment.Center,
    ) {
        val img = bitmap
        if (img != null) {
            Image(
                bitmap = img,
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        } else {
            Icon(
                painter = painterResource(R.drawable.ic_image),
                contentDescription = null,
                tint = t.textMuted,
                modifier = Modifier.size(28.dp),
            )
        }
        if (showTimestamp && timestampLabel.isNotBlank()) {
            Text(
                text = timestampLabel,
                style = MaterialTheme.typography.labelSmall,
                color = androidx.compose.ui.graphics.Color.White,
                modifier =
                    Modifier
                        .align(Alignment.BottomEnd)
                        .padding(8.dp)
                        .clip(RoundedCornerShape(999.dp))
                        .background(androidx.compose.ui.graphics.Color.Black.copy(alpha = 0.62f))
                        .padding(horizontal = 8.dp, vertical = 3.dp),
            )
        }
    }
}

/**
 * Lưới ảnh gọn 2×2 cho lượt gửi/nhận nhiều ảnh (tối đa 4 ô, ô cuối phủ `+N`).
 * Với 2 ảnh hiển thị 2 ô lớn cạnh nhau; 3–4+ ảnh xếp lưới 2×2 rõ ràng thay cho dòng tên file dài.
 */
@Composable
fun ImageMediaGrid(
    uriStrings: List<String>,
    totalPhotoCount: Int,
    onClickIndex: (Int) -> Unit,
    modifier: Modifier = Modifier,
) {
    val visible = uriStrings.take(MAX_THUMB_STRIP)
    val overflow = (totalPhotoCount.coerceAtLeast(uriStrings.size) - MAX_THUMB_STRIP).coerceAtLeast(0)
    val tileSize = if (visible.size <= 2) 108.dp else 104.dp
    Column(
        modifier = modifier,
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            visible.take(2).forEachIndexed { idx, uri ->
                CompactImageThumb(
                    uriString = uri,
                    size = tileSize,
                    onClick = { onClickIndex(idx) },
                )
            }
        }
        if (visible.size > 2) {
            Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                visible.drop(2).forEachIndexed { offset, uri ->
                    val realIdx = offset + 2
                    CompactImageThumb(
                        uriString = uri,
                        size = tileSize,
                        extraCount = if (realIdx == MAX_THUMB_STRIP - 1) overflow else 0,
                        onClick = { onClickIndex(realIdx) },
                    )
                }
            }
        }
    }
}

/** Dải ảnh thu nhỏ gọn 1 hàng ngang tối đa 4 ô (`52.dp`) + `+N`, đồng bộ với Desktop và Web. */
@Composable
fun ImageThumbStrip(
    uriStrings: List<String>,
    onClickIndex: (Int) -> Unit,
    modifier: Modifier = Modifier,
) {
    val visible = uriStrings.take(MAX_THUMB_STRIP)
    val overflow = (uriStrings.size - MAX_THUMB_STRIP).coerceAtLeast(0)
    Row(
        modifier = modifier,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        visible.forEachIndexed { index, uri ->
            CompactImageThumb(
                uriString = uri,
                size = 52.dp,
                extraCount = if (index == MAX_THUMB_STRIP - 1) overflow else 0,
                onClick = { onClickIndex(index) },
            )
        }
    }
}

/** Khay xếp chờ ảnh/file ngay phía trên ô nhập tin nhắn để gửi gộp 1 lượt. */
@Composable
fun AttachmentStagingTray(
    items: List<StagedAttachment>,
    copy: UiCopy,
    onAddMore: () -> Unit,
    onRemove: (Uri) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (items.isEmpty()) {
        return
    }
    LazyRow(
        modifier = modifier.fillMaxWidth(),
        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.Bottom,
    ) {
        item(key = "staging_add") {
            StagedAddTile(label = copy.addMoreFilesLabel, onClick = onAddMore)
        }
        items(items, key = { it.uri.toString() }) { item ->
            StagedItemTile(
                item = item,
                removeLabel = copy.removeAttachmentLabel,
                onRemove = { onRemove(item.uri) },
            )
        }
    }
}

@Composable
private fun StagedAddTile(
    label: String,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusControl)
    Box(
        modifier = Modifier.size(60.dp),
        contentAlignment = Alignment.BottomStart,
    ) {
        Box(
            modifier =
                Modifier
                    .size(52.dp)
                    .clip(shape)
                    .background(t.surfaceRaised)
                    .border(TeleportDimens.Hairline, t.borderStrong, shape)
                    .clickable(role = Role.Button, onClick = onClick)
                    .semantics { contentDescription = label },
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(R.drawable.ic_add),
                contentDescription = null,
                tint = t.text,
                modifier = Modifier.size(20.dp),
            )
        }
    }
}

@Composable
private fun StagedItemTile(
    item: StagedAttachment,
    removeLabel: String,
    onRemove: () -> Unit,
) {
    val t = Teleport.tokens
    Box(modifier = Modifier.size(60.dp)) {
        if (item.isImage) {
            CompactImageThumb(
                uriString = item.uri.toString(),
                size = 52.dp,
                onClick = {},
                modifier = Modifier.align(Alignment.BottomStart),
            )
        } else {
            StagedFileCard(item = item, modifier = Modifier.align(Alignment.BottomStart))
        }
        Box(
            modifier =
                Modifier
                    .size(20.dp)
                    .align(Alignment.TopEnd)
                    .clip(CircleShape)
                    .background(t.surfaceRaised)
                    .border(TeleportDimens.Hairline, t.borderStrong, CircleShape)
                    .clickable(role = Role.Button, onClick = onRemove)
                    .semantics { contentDescription = removeLabel },
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(R.drawable.ic_dismiss),
                contentDescription = null,
                tint = t.text,
                modifier = Modifier.size(11.dp),
            )
        }
    }
}

@Composable
private fun StagedFileCard(
    item: StagedAttachment,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusControl)
    val iconRes = if (item.isTree) R.drawable.ic_folder else fileKindFor(item.displayName, 1).icon
    Column(
        modifier =
            modifier
                .size(52.dp)
                .clip(shape)
                .background(t.surfaceRaised)
                .border(TeleportDimens.Hairline, t.border, shape)
                .padding(horizontal = 4.dp, vertical = 5.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(
            painter = painterResource(iconRes),
            contentDescription = null,
            tint = t.textMuted,
            modifier = Modifier.size(18.dp),
        )
        Text(
            text = item.displayName,
            style = MaterialTheme.typography.labelSmall,
            color = t.text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

/** Nút thao tác hình tròn (`32.dp`) đặt gọn bên cạnh bong bóng, tránh chiếm khoảng trống bên trong. */
@Composable
fun BubbleIconAction(
    icon: Int,
    contentDescription: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    Box(
        modifier =
            modifier
                .size(32.dp)
                .clip(CircleShape)
                .background(t.surfaceRaised)
                .border(TeleportDimens.Hairline, t.border, CircleShape)
                .clickable(role = Role.Button, onClick = onClick)
                .semantics { this.contentDescription = contentDescription },
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            painter = painterResource(icon),
            contentDescription = null,
            tint = t.textMuted,
            modifier = Modifier.size(16.dp),
        )
    }
}

/** Nút thao tác gọn trong bong bóng (đồng bộ kiểu nút nhỏ gọn với Desktop và Web). */
@Composable
fun BubbleActionChip(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: Int? = null,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusPill)
    Row(
        modifier =
            modifier
                .heightIn(min = 34.dp)
                .clip(shape)
                .background(t.surfaceRaised)
                .border(TeleportDimens.Hairline, t.border, shape)
                .clickable(role = Role.Button, onClick = onClick)
                .padding(horizontal = 10.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center,
    ) {
        if (icon != null) {
            Icon(
                painter = painterResource(icon),
                contentDescription = null,
                tint = t.text,
                modifier = Modifier.size(15.dp),
            )
            Spacer(Modifier.width(5.dp))
        }
        Text(
            text = text,
            style = MaterialTheme.typography.bodySmall,
            fontWeight = FontWeight.Medium,
            color = t.text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

private const val MAX_THUMB_STRIP = 4
