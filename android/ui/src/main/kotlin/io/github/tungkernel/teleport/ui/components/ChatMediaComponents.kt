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
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.tungkernel.teleport.ui.FileKind
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.fileTypeBadgeCode
import io.github.tungkernel.teleport.ui.formatSafTreeLabel
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import kotlinx.coroutines.delay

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

private val VIDEO_POSTER_BG = Color(0xFF22211E)

/** Nút phát video tròn mờ viền trắng đặt giữa khung hình thu nhỏ, đồng bộ với Desktop và Web. */
@Composable
fun VideoPlayBadge(
    compact: Boolean = false,
    modifier: Modifier = Modifier,
) {
    val circleSize = if (compact) 24.dp else 44.dp
    val iconSize = if (compact) 12.dp else 20.dp
    Box(
        modifier =
            modifier
                .size(circleSize)
                .clip(CircleShape)
                .background(Color.Black.copy(alpha = 0.58f))
                .border(1.5.dp, Color.White.copy(alpha = 0.88f), CircleShape),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            painter = painterResource(R.drawable.ic_play),
            contentDescription = null,
            tint = Color.White,
            modifier = Modifier.size(iconSize),
        )
    }
}

/** Biểu tượng loại tệp nét đơn có chữ phân biệt (W, X, P, PDF, TXT, </>) đồng bộ với Desktop và Web. */
@Composable
fun FileTypeBadgeIcon(
    fileName: String,
    isDir: Boolean,
    tint: Color,
    size: Dp = 24.dp,
    modifier: Modifier = Modifier,
) {
    val code = if (isDir) null else fileTypeBadgeCode(fileName)
    if (code == null) {
        val iconRes = if (isDir) R.drawable.ic_folder else fileKindFor(fileName, 1).icon
        Icon(
            painter = painterResource(iconRes),
            contentDescription = null,
            tint = tint,
            modifier = modifier.size(size),
        )
        return
    }
    val shape = RoundedCornerShape(6.dp)
    val fontSize =
        when {
            size >= 30.dp && code.length == 1 -> 13.sp
            size >= 30.dp -> 8.5.sp
            code.length == 1 -> 10.sp
            else -> 7.sp
        }
    Box(
        modifier =
            modifier
                .size(size)
                .clip(shape)
                .border(1.6.dp, tint, shape),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = code,
            color = tint,
            fontSize = fontSize,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            softWrap = false,
        )
    }
}

/** Một ô ảnh/video thu nhỏ vuông bo góc cắt giữa (`52.dp`), hỗ trợ lớp phủ `+N` và nút phát video. */
private suspend fun loadThumbnailWithRetry(
    context: Context,
    uriString: String,
): androidx.compose.ui.graphics.ImageBitmap? {
    val loaded = ThumbnailCache.loadThumbnail(context, uriString)
    if (loaded != null) return loaded
    delay(THUMB_RETRY_DELAY_MS)
    return ThumbnailCache.loadThumbnail(context, uriString, forceRetry = true)
}

@Composable
fun CompactImageThumb(
    uriString: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    size: Dp = 52.dp,
    extraCount: Int = 0,
    isVideo: Boolean = false,
) {
    val context = LocalContext.current
    val t = Teleport.tokens
    var bitmap by remember(uriString) {
        mutableStateOf(if (uriString.isNotBlank()) ThumbnailCache.getCachedThumbnail(uriString) else null)
    }
    LaunchedEffect(uriString) {
        if (bitmap == null && uriString.isNotBlank()) {
            bitmap = loadThumbnailWithRetry(context, uriString)
        }
    }
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusThumb)
    Box(
        modifier =
            modifier
                .size(size)
                .clip(shape)
                .background(if (isVideo) VIDEO_POSTER_BG else t.surface)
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
        } else if (!isVideo) {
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
        } else if (isVideo) {
            VideoPlayBadge(compact = true)
        }
    }
}

/** Trạng thái tiến độ nổi trên ảnh khi lượt gửi/nhận ảnh đang chạy (không bọc khung thẻ cồng kềnh). */
data class PhotoTransferOverlay(
    val fraction: Float,
    val label: String,
    val isPaused: Boolean,
    val canPauseResume: Boolean,
    val onPause: () -> Unit,
    val onResume: () -> Unit,
    val onCancel: () -> Unit,
)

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
    progressOverlay: PhotoTransferOverlay? = null,
    onLongClick: (() -> Unit)? = null,
    isVideo: Boolean = false,
) {
    val context = LocalContext.current
    val t = Teleport.tokens
    var bitmap by remember(uriString) {
        mutableStateOf(if (uriString.isNotBlank()) ThumbnailCache.getCachedThumbnail(uriString) else null)
    }
    var showTimestamp by remember(uriString) { mutableStateOf(false) }
    LaunchedEffect(uriString) {
        if (bitmap == null && uriString.isNotBlank()) {
            bitmap = loadThumbnailWithRetry(context, uriString)
        }
    }
    val shape = RoundedCornerShape(CLEAN_PHOTO_RADIUS)
    Box(
        modifier =
            modifier
                .size(width = CLEAN_PHOTO_WIDTH, height = CLEAN_PHOTO_HEIGHT)
                .clip(shape)
                .background(if (isVideo) VIDEO_POSTER_BG else t.surfaceRaised)
                .combinedClickable(
                    onClick = onClick,
                    onLongClick = { onLongClick?.invoke() ?: run { showTimestamp = !showTimestamp } },
                ),
        contentAlignment = Alignment.Center,
    ) {
        CleanMediaBoxContent(bitmap = bitmap, isVideo = isVideo)
        if (progressOverlay != null) {
            PhotoProgressOverlayBar(overlay = progressOverlay, modifier = Modifier.align(Alignment.BottomCenter))
        } else if (showTimestamp && timestampLabel.isNotBlank()) {
            PhotoTimestampPill(label = timestampLabel, modifier = Modifier.align(Alignment.BottomEnd))
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun CleanSingleFileBubble(
    fileName: String,
    sizeLabel: String,
    timestampLabel: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    progressOverlay: PhotoTransferOverlay? = null,
    onLongClick: (() -> Unit)? = null,
) {
    val t = Teleport.tokens
    val accent = fileCardAccentColor(fileName, t.accentStrong)
    val extLabel = remember(fileName) { fileCardExtLabel(fileName) }
    val bgTint = accent.copy(alpha = if (t.isDark) 0.16f else 0.09f)
    val pillBg = accent.copy(alpha = if (t.isDark) 0.28f else 0.16f)
    val borderColor = accent.copy(alpha = if (t.isDark) 0.26f else 0.20f)
    val shape = RoundedCornerShape(CLEAN_FILE_CARD_RADIUS)
    var showTimestamp by remember(fileName) { mutableStateOf(false) }

    Box(
        modifier =
            modifier
                .size(width = CLEAN_FILE_CARD_WIDTH, height = CLEAN_FILE_CARD_HEIGHT)
                .clip(shape)
                .background(t.surfaceRaised)
                .background(bgTint)
                .border(1.dp, borderColor, shape)
                .combinedClickable(
                    role = Role.Button,
                    onClick = onClick,
                    onLongClick = { onLongClick?.invoke() ?: run { showTimestamp = !showTimestamp } },
                ),
    ) {
        Box(
            modifier =
                Modifier
                    .align(Alignment.TopEnd)
                    .padding(7.dp)
                    .background(pillBg, RoundedCornerShape(5.dp))
                    .padding(horizontal = 5.dp, vertical = 2.dp),
        ) {
            Text(
                text = extLabel,
                style = MaterialTheme.typography.labelSmall.copy(fontSize = 9.sp, fontWeight = FontWeight.Bold),
                color = if (t.isDark) t.text else accent,
                maxLines = 1,
            )
        }
        CleanSingleFileCardBody(
            fileName = fileName,
            sizeLabel = sizeLabel,
            modifier = Modifier.align(Alignment.Center),
        )
        if (progressOverlay != null) {
            PhotoProgressOverlayBar(overlay = progressOverlay, modifier = Modifier.align(Alignment.BottomCenter))
        } else if (showTimestamp && timestampLabel.isNotBlank()) {
            PhotoTimestampPill(label = timestampLabel, modifier = Modifier.align(Alignment.BottomEnd))
        }
    }
}

@Composable
private fun CleanSingleFileCardBody(
    fileName: String,
    sizeLabel: String,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    Column(
        modifier = modifier.padding(horizontal = 10.dp, vertical = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        FileTypeBadgeIcon(fileName = fileName, isDir = false, tint = t.text, size = 28.dp)
        Text(
            text = fileName,
            style = MaterialTheme.typography.labelMedium,
            color = t.text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.Center,
        )
        if (sizeLabel.isNotBlank()) {
            Text(
                text = sizeLabel,
                style = MaterialTheme.typography.labelSmall,
                color = t.textMuted,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                textAlign = TextAlign.Center,
            )
        }
    }
}

@Composable
private fun CleanMediaBoxContent(
    bitmap: androidx.compose.ui.graphics.ImageBitmap?,
    isVideo: Boolean,
) {
    val t = Teleport.tokens
    if (bitmap != null) {
        Image(
            bitmap = bitmap,
            contentDescription = null,
            contentScale = ContentScale.Crop,
            modifier = Modifier.fillMaxSize(),
        )
    } else if (!isVideo) {
        Icon(
            painter = painterResource(R.drawable.ic_image),
            contentDescription = null,
            tint = t.textMuted,
            modifier = Modifier.size(28.dp),
        )
    }
    if (isVideo) VideoPlayBadge(compact = false)
}

/** Một ô trong lưới không viền: có thể là ảnh/video hoặc ô thẻ tệp cho file thường trong lô hỗn hợp. */
sealed interface GridTileItem {
    data class Media(
        val uriString: String,
        val isVideo: Boolean = false,
    ) : GridTileItem

    data class FileCard(
        val fileName: String,
    ) : GridTileItem
}

/** Overload tiện lợi cho nơi chỉ có danh sách URI ảnh (vd. phòng Web khách). */
@Composable
fun CleanPhotoGridBubble(
    uriStrings: List<String>,
    totalPhotoCount: Int,
    timestampLabel: String,
    onClickIndex: (Int) -> Unit,
    modifier: Modifier = Modifier,
    progressOverlay: PhotoTransferOverlay? = null,
    onLongClick: (() -> Unit)? = null,
) {
    val tiles = remember(uriStrings) { uriStrings.map { GridTileItem.Media(it) } }
    CleanMixedGridBubble(
        tiles = tiles,
        totalItemCount = totalPhotoCount,
        timestampLabel = timestampLabel,
        onClickIndex = onClickIndex,
        modifier = modifier,
        progressOverlay = progressOverlay,
        onLongClick = onLongClick,
    )
}

/**
 * Thẻ lưới nhiều mục tối giản đồng bộ với [CleanPhotoBubble]: không khung bọc thẻ, không tiêu đề “N file”,
 * ghép ảnh và ô tệp bo góc liền mạch (2 ô cạnh nhau, 3 ô kiểu 1+2, 4+ ô lưới 2×2 kèm `+N`), giữ lâu hiện giờ.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun CleanMixedGridBubble(
    tiles: List<GridTileItem>,
    totalItemCount: Int,
    timestampLabel: String,
    onClickIndex: (Int) -> Unit,
    modifier: Modifier = Modifier,
    progressOverlay: PhotoTransferOverlay? = null,
    onLongClick: (() -> Unit)? = null,
) {
    val visible = tiles.take(MAX_THUMB_STRIP)
    val overflow = (totalItemCount.coerceAtLeast(tiles.size) - MAX_THUMB_STRIP).coerceAtLeast(0)
    var showTimestamp by remember(tiles) { mutableStateOf(false) }
    val shape = RoundedCornerShape(CLEAN_PHOTO_RADIUS)
    val gridHeight =
        when (visible.size) {
            2 -> CLEAN_GRID_TWO_HEIGHT
            3 -> CLEAN_PHOTO_HEIGHT
            else -> CLEAN_GRID_FOUR_HEIGHT
        }
    Box(
        modifier =
            modifier
                .size(width = CLEAN_PHOTO_WIDTH, height = gridHeight)
                .clip(shape)
                .background(Teleport.tokens.surfaceRaised),
    ) {
        CleanMosaicLayout(
            visible = visible,
            overflow = overflow,
            onClickIndex = onClickIndex,
            onLongClick = {
                if (onLongClick != null) {
                    onLongClick()
                } else {
                    showTimestamp = !showTimestamp
                }
            },
        )
        if (progressOverlay != null) {
            PhotoProgressOverlayBar(
                overlay = progressOverlay,
                modifier = Modifier.align(Alignment.BottomCenter),
            )
        } else if (showTimestamp && timestampLabel.isNotBlank()) {
            PhotoTimestampPill(
                label = timestampLabel,
                modifier = Modifier.align(Alignment.BottomEnd),
            )
        }
    }
}

@Composable
private fun CleanMosaicLayout(
    visible: List<GridTileItem>,
    overflow: Int,
    onClickIndex: (Int) -> Unit,
    onLongClick: () -> Unit,
) {
    when (visible.size) {
        2 -> CleanTwoPhotoRow(visible, onClickIndex, onLongClick)
        3 -> CleanThreePhotoMosaic(visible, onClickIndex, onLongClick)
        else -> CleanFourPhotoGrid(visible, overflow, onClickIndex, onLongClick)
    }
}

@Composable
private fun CleanTwoPhotoRow(
    visible: List<GridTileItem>,
    onClickIndex: (Int) -> Unit,
    onLongClick: () -> Unit,
) {
    Row(modifier = Modifier.fillMaxSize(), horizontalArrangement = Arrangement.spacedBy(MOSAIC_GAP)) {
        visible.forEachIndexed { idx, tile ->
            MosaicGridTile(
                item = tile,
                extraCount = 0,
                onClick = { onClickIndex(idx) },
                onLongClick = onLongClick,
                modifier = Modifier.weight(1f).fillMaxHeight(),
            )
        }
    }
}

@Composable
private fun CleanThreePhotoMosaic(
    visible: List<GridTileItem>,
    onClickIndex: (Int) -> Unit,
    onLongClick: () -> Unit,
) {
    Row(modifier = Modifier.fillMaxSize(), horizontalArrangement = Arrangement.spacedBy(MOSAIC_GAP)) {
        MosaicGridTile(
            item = visible[0],
            extraCount = 0,
            onClick = { onClickIndex(0) },
            onLongClick = onLongClick,
            modifier = Modifier.weight(1.15f).fillMaxHeight(),
        )
        Column(
            modifier = Modifier.weight(1f).fillMaxHeight(),
            verticalArrangement = Arrangement.spacedBy(MOSAIC_GAP),
        ) {
            MosaicGridTile(
                item = visible[1],
                extraCount = 0,
                onClick = { onClickIndex(1) },
                onLongClick = onLongClick,
                modifier = Modifier.fillMaxWidth().weight(1f),
            )
            MosaicGridTile(
                item = visible[2],
                extraCount = 0,
                onClick = { onClickIndex(2) },
                onLongClick = onLongClick,
                modifier = Modifier.fillMaxWidth().weight(1f),
            )
        }
    }
}

@Composable
private fun CleanFourPhotoGrid(
    visible: List<GridTileItem>,
    overflow: Int,
    onClickIndex: (Int) -> Unit,
    onLongClick: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(MOSAIC_GAP)) {
        Row(
            modifier = Modifier.fillMaxWidth().weight(1f),
            horizontalArrangement = Arrangement.spacedBy(MOSAIC_GAP),
        ) {
            visible.take(2).forEachIndexed { idx, tile ->
                MosaicGridTile(
                    item = tile,
                    extraCount = 0,
                    onClick = { onClickIndex(idx) },
                    onLongClick = onLongClick,
                    modifier = Modifier.weight(1f).fillMaxHeight(),
                )
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth().weight(1f),
            horizontalArrangement = Arrangement.spacedBy(MOSAIC_GAP),
        ) {
            visible.drop(2).forEachIndexed { offset, tile ->
                val realIdx = offset + 2
                MosaicGridTile(
                    item = tile,
                    extraCount = if (realIdx == MAX_THUMB_STRIP - 1) overflow else 0,
                    onClick = { onClickIndex(realIdx) },
                    onLongClick = onLongClick,
                    modifier = Modifier.weight(1f).fillMaxHeight(),
                )
            }
        }
    }
}

@Composable
private fun MosaicGridTile(
    item: GridTileItem,
    extraCount: Int,
    onClick: () -> Unit,
    onLongClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    when (item) {
        is GridTileItem.Media ->
            MosaicPhotoTile(
                uriString = item.uriString,
                extraCount = extraCount,
                onClick = onClick,
                onLongClick = onLongClick,
                modifier = modifier,
            )
        is GridTileItem.FileCard ->
            MosaicFileTile(
                fileName = item.fileName,
                extraCount = extraCount,
                onClick = onClick,
                onLongClick = onLongClick,
                modifier = modifier,
            )
    }
}

private fun fileCardAccentColor(
    fileName: String,
    fallback: Color,
): Color {
    val badge = fileTypeBadgeCode(fileName)
    return when {
        badge == "PDF" -> Color(FILE_ACCENT_PDF)
        badge == "W" -> Color(FILE_ACCENT_WORD)
        badge == "X" -> Color(FILE_ACCENT_EXCEL)
        badge == "P" -> Color(FILE_ACCENT_PPT)
        badge == "</>" -> Color(FILE_ACCENT_CODE)
        badge == "TXT" -> Color(FILE_ACCENT_TEXT)
        else ->
            when (fileKindFor(fileName, 1)) {
                FileKind.ARCHIVE -> Color(FILE_ACCENT_ARCHIVE)
                FileKind.AUDIO -> Color(FILE_ACCENT_AUDIO)
                FileKind.IMAGE -> Color(FILE_ACCENT_VECTOR)
                else -> fallback
            }
    }
}

private fun fileCardExtLabel(fileName: String): String {
    val dot = fileName.lastIndexOf('.')
    if (dot >= 0 && dot < fileName.lastIndex) {
        return fileName.substring(dot + 1).uppercase(java.util.Locale.ROOT).take(MAX_EXT_LABEL_CHARS)
    }
    return fileTypeBadgeCode(fileName) ?: "FILE"
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun MosaicFileTile(
    fileName: String,
    extraCount: Int,
    onClick: () -> Unit,
    onLongClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    val accent = fileCardAccentColor(fileName, t.accentStrong)
    val extLabel = remember(fileName) { fileCardExtLabel(fileName) }
    val bgTint = accent.copy(alpha = if (t.isDark) 0.16f else 0.09f)
    val pillBg = accent.copy(alpha = if (t.isDark) 0.28f else 0.16f)
    Box(
        modifier =
            modifier
                .background(t.surfaceRaised)
                .background(bgTint)
                .combinedClickable(
                    role = Role.Button,
                    onClick = onClick,
                    onLongClick = onLongClick,
                ),
    ) {
        Box(
            modifier =
                Modifier
                    .align(Alignment.TopEnd)
                    .padding(6.dp)
                    .background(pillBg, RoundedCornerShape(5.dp))
                    .padding(horizontal = 5.dp, vertical = 2.dp),
        ) {
            Text(
                text = extLabel,
                style = MaterialTheme.typography.labelSmall.copy(fontSize = 9.sp, fontWeight = FontWeight.Bold),
                color = if (t.isDark) t.text else accent,
                maxLines = 1,
            )
        }
        Column(
            modifier = Modifier.align(Alignment.Center).padding(horizontal = 8.dp, vertical = 6.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            FileTypeBadgeIcon(
                fileName = fileName,
                isDir = false,
                tint = t.text,
                size = 26.dp,
            )
            Text(
                text = fileName,
                style = MaterialTheme.typography.labelSmall,
                color = t.text,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                textAlign = TextAlign.Center,
            )
        }
        if (extraCount > 0) {
            MosaicExtraOverlay(extraCount = extraCount)
        }
    }
}

@Composable
private fun MosaicExtraOverlay(extraCount: Int) {
    Box(
        modifier = Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.62f)),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = "+$extraCount",
            style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
            color = Color.White,
        )
    }
}

private const val MAX_EXT_LABEL_CHARS = 5
private const val FILE_ACCENT_PDF = 0xFFD94B4BL
private const val FILE_ACCENT_WORD = 0xFF2F6FEDL
private const val FILE_ACCENT_EXCEL = 0xFF218752L
private const val FILE_ACCENT_PPT = 0xFFD96B27L
private const val FILE_ACCENT_ARCHIVE = 0xFFB88214L
private const val FILE_ACCENT_AUDIO = 0xFFA64AC9L
private const val FILE_ACCENT_CODE = 0xFF0F8B8DL
private const val FILE_ACCENT_VECTOR = 0xFF6B5CE7L
private const val FILE_ACCENT_TEXT = 0xFF4C6B8AL

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun MosaicPhotoTile(
    uriString: String,
    extraCount: Int,
    onClick: () -> Unit,
    onLongClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val t = Teleport.tokens
    var bitmap by remember(uriString) { mutableStateOf(ThumbnailCache.getCachedThumbnail(uriString)) }
    LaunchedEffect(uriString) {
        if (bitmap == null) {
            bitmap = loadThumbnailWithRetry(context, uriString)
        }
    }
    Box(
        modifier =
            modifier
                .background(t.surface)
                .combinedClickable(onClick = onClick, onLongClick = onLongClick),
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
                modifier = Modifier.size(22.dp),
            )
        }
        if (extraCount > 0) {
            Box(
                modifier = Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.56f)),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = "+$extraCount",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                    color = Color.White,
                )
            }
        }
    }
}

@Composable
private fun PhotoTimestampPill(
    label: String,
    modifier: Modifier = Modifier,
) {
    Text(
        text = label,
        style = MaterialTheme.typography.labelSmall,
        color = Color.White,
        modifier =
            modifier
                .padding(8.dp)
                .clip(RoundedCornerShape(999.dp))
                .background(Color.Black.copy(alpha = 0.66f))
                .padding(horizontal = 8.dp, vertical = 3.dp),
    )
}

@Composable
private fun PhotoProgressOverlayBar(
    overlay: PhotoTransferOverlay,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier =
            modifier
                .fillMaxWidth()
                .background(Color.Black.copy(alpha = 0.72f))
                .padding(horizontal = 10.dp, vertical = 7.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(
                text = overlay.label,
                style = MaterialTheme.typography.labelSmall,
                color = Color.White,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            if (overlay.canPauseResume) {
                OverlayCircleButton(
                    iconRes = if (overlay.isPaused) R.drawable.ic_play else R.drawable.ic_pause,
                    onClick = if (overlay.isPaused) overlay.onResume else overlay.onPause,
                )
            }
            OverlayCircleButton(iconRes = R.drawable.ic_dismiss, onClick = overlay.onCancel)
        }
        LinearProgressIndicator(
            progress = { overlay.fraction.coerceIn(0f, 1f) },
            modifier = Modifier.fillMaxWidth().height(3.dp).clip(RoundedCornerShape(2.dp)),
            color = Color.White,
            trackColor = Color.White.copy(alpha = 0.28f),
            gapSize = 0.dp,
            drawStopIndicator = {},
        )
    }
}

@Composable
private fun OverlayCircleButton(
    iconRes: Int,
    onClick: () -> Unit,
) {
    Box(
        modifier =
            Modifier
                .size(24.dp)
                .clip(CircleShape)
                .background(Color.White.copy(alpha = 0.18f))
                .clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            painter = painterResource(iconRes),
            contentDescription = null,
            tint = Color.White,
            modifier = Modifier.size(13.dp),
        )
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
    val overflow = (totalPhotoCount.coerceAtLeast(uriStrings.size) - visible.size).coerceAtLeast(0)
    val tileSize = if (visible.size <= 2) 108.dp else 104.dp
    Column(
        modifier = modifier,
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            visible.take(2).forEachIndexed { idx, uri ->
                val isLast = visible.size <= 2 && idx == visible.lastIndex
                CompactImageThumb(
                    uriString = uri,
                    size = tileSize,
                    extraCount = if (isLast) overflow else 0,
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
                        extraCount = if (realIdx == visible.lastIndex) overflow else 0,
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
private const val THUMB_RETRY_DELAY_MS = 1_500L
private val CLEAN_PHOTO_WIDTH = 244.dp
private val CLEAN_PHOTO_HEIGHT = 204.dp
private val CLEAN_FILE_CARD_WIDTH = 168.dp
private val CLEAN_FILE_CARD_HEIGHT = 132.dp
private val CLEAN_FILE_CARD_RADIUS = 14.dp
private val CLEAN_GRID_TWO_HEIGHT = 152.dp
private val CLEAN_GRID_FOUR_HEIGHT = 224.dp
private val CLEAN_PHOTO_RADIUS = 22.dp
private val MOSAIC_GAP = 3.dp
