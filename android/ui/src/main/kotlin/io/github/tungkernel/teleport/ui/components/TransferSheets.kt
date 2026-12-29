package io.github.tungkernel.teleport.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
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
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateMapOf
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
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.path
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.ui.FileKind
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.fileKindFor
import io.github.tungkernel.teleport.ui.formatByteSize
import io.github.tungkernel.teleport.ui.parseManualHostPort
import io.github.tungkernel.teleport.ui.presenceLine
import io.github.tungkernel.teleport.ui.shortenMiddle
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import io.github.tungkernel.teleport.ui.theme.TeleportSheetShape
import androidx.compose.foundation.lazy.grid.itemsIndexed as gridItemsIndexed

/** Khung ảnh thu nhỏ gọn trong bong bóng truyền file; chạm để xem phóng to. */
@Composable
fun InlineImageThumbnail(
    uriString: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    var bitmap by remember(uriString) { mutableStateOf(ThumbnailCache.getCachedThumbnail(uriString)) }
    LaunchedEffect(uriString) {
        if (bitmap == null) {
            bitmap = ThumbnailCache.loadThumbnail(context, uriString)
        }
    }
    val img = bitmap ?: return
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusInner)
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

/** Một ảnh trong bộ sưu tập xem toàn màn hình hỗ trợ vuốt trái/phải. */
data class PreviewImageItem(
    val uriString: String,
    val displayName: String,
    val exported: ExportedFile? = null,
    val transferId: String = "",
    val indexInTransfer: Int = 0,
    val openAsAlbum: Boolean = false,
    val isVideo: Boolean = false,
)

/**
 * Tab xem toàn bộ ảnh trong một lượt gửi/nhận nhiều ảnh: lưới 2–3 cột thoáng đẹp,
 * chạm vào bất kỳ ảnh nào để phóng to toàn màn hình và vuốt qua lại giữa các ảnh trong lô.
 */
@Composable
fun PhotoBatchAlbumDialog(
    items: List<PreviewImageItem>,
    subtitle: String,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenExternal: (PreviewImageItem) -> Unit,
    onShare: (PreviewImageItem) -> Unit,
    onDeleteItem: ((PreviewImageItem) -> Unit)? = null,
) {
    if (items.isEmpty()) return
    var zoomedIndex by remember { mutableStateOf<Int?>(null) }
    androidx.compose.runtime.LaunchedEffect(items.size) {
        val cur = zoomedIndex
        if (cur != null && cur > items.lastIndex) {
            zoomedIndex = items.lastIndex.takeIf { it >= 0 }
        }
    }
    val isEn = copy.settingsTitle == "Settings"
    val title = if (isEn) "${items.size} photos" else "${items.size} ảnh"
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        PhotoBatchAlbumBody(
            items = items,
            title = title,
            subtitle = subtitle,
            copy = copy,
            onDismiss = onDismiss,
            onClickPhoto = { idx -> zoomedIndex = idx },
            onDeleteItem = onDeleteItem,
        )
    }
    zoomedIndex?.let { startIdx ->
        ImagePreviewDialog(
            items = items,
            initialIndex = startIdx.coerceIn(0, items.lastIndex),
            copy = copy,
            onDismiss = { zoomedIndex = null },
            onOpenExternal = onOpenExternal,
            onShare = onShare,
            onDelete =
                onDeleteItem?.let { del ->
                    { item ->
                        del(item)
                        if (items.size <= 1) zoomedIndex = null
                    }
                },
        )
    }
}

@Composable
private fun PhotoBatchAlbumBody(
    items: List<PreviewImageItem>,
    title: String,
    subtitle: String,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onClickPhoto: (Int) -> Unit,
    onDeleteItem: ((PreviewImageItem) -> Unit)?,
) {
    val t = Teleport.tokens
    val columns = if (items.size <= ALBUM_TWO_COL_MAX) ALBUM_COLS_SMALL else ALBUM_COLS_LARGE
    Column(modifier = Modifier.fillMaxSize().background(t.surface)) {
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .statusBarsPadding()
                    .padding(horizontal = 10.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            IconAction(icon = R.drawable.ic_dismiss, contentDescription = copy.backLabel, onClick = onDismiss)
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = t.text,
                )
                if (subtitle.isNotBlank()) {
                    Text(text = subtitle, style = MaterialTheme.typography.labelSmall, color = t.textMuted)
                }
            }
        }
        LazyVerticalGrid(
            columns = GridCells.Fixed(columns),
            modifier = Modifier.weight(1f).fillMaxWidth().navigationBarsPadding(),
            contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            gridItemsIndexed(items, key = { idx, item -> "${item.transferId}:$idx:${item.uriString}" }) { idx, item ->
                AlbumGridTile(
                    item = item,
                    copy = copy,
                    onClick = { onClickPhoto(idx) },
                    onDelete = onDeleteItem?.let { del -> { del(item) } },
                )
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun AlbumGridTile(
    item: PreviewImageItem,
    copy: UiCopy,
    onClick: () -> Unit,
    onDelete: (() -> Unit)? = null,
) {
    val context = LocalContext.current
    val t = Teleport.tokens
    var showMenu by remember(item.uriString, item.indexInTransfer) { mutableStateOf(false) }
    var bitmap by remember(item.uriString, item.transferId, item.indexInTransfer) {
        mutableStateOf(ThumbnailCache.getCachedThumbnail(item.uriString))
    }
    LaunchedEffect(item.uriString, item.transferId, item.indexInTransfer) {
        if (bitmap == null) {
            bitmap =
                ThumbnailCache.loadThumbnail(context, item.uriString)
                    ?: ThumbnailCache.loadPreview(
                        context = context,
                        uriString = item.uriString,
                        transferId = item.transferId,
                        indexInTransfer = item.indexInTransfer,
                    )
        }
    }
    val shape = RoundedCornerShape(ALBUM_TILE_RADIUS_DP.dp)
    Box(
        modifier =
            Modifier
                .fillMaxWidth()
                .aspectRatio(ALBUM_TILE_ASPECT_RATIO)
                .clip(shape)
                .background(t.surfaceRaised)
                .border(TeleportDimens.Hairline, t.border.copy(alpha = ALBUM_TILE_BORDER_ALPHA), shape)
                .combinedClickable(
                    role = Role.Image,
                    onClick = onClick,
                    onLongClick = if (onDelete != null) ({ showMenu = true }) else null,
                ),
        contentAlignment = Alignment.Center,
    ) {
        val img = bitmap
        if (img != null) {
            Image(img, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
        } else {
            Icon(painterResource(R.drawable.ic_image), null, tint = t.textMuted, modifier = Modifier.size(26.dp))
        }
        if (showMenu && onDelete != null) {
            AlbumTileDeleteMenu(
                label = copy.deletePhotoLabel,
                onDismiss = { showMenu = false },
                onDelete = { showMenu = false.also { onDelete() } },
            )
        }
    }
}

@Composable
private fun AlbumTileDeleteMenu(
    label: String,
    onDismiss: () -> Unit,
    onDelete: () -> Unit,
) {
    val t = Teleport.tokens
    DropdownMenu(
        expanded = true,
        onDismissRequest = onDismiss,
        shape = RoundedCornerShape(TeleportDimens.MobileRadiusInner),
        containerColor = t.surfaceRaised,
        border = BorderStroke(TeleportDimens.Hairline, t.border),
    ) {
        DropdownMenuItem(
            text = {
                Text(
                    text = label,
                    style = MaterialTheme.typography.bodyMedium,
                    color = t.danger,
                )
            },
            leadingIcon = {
                Icon(
                    painter = painterResource(R.drawable.ic_delete),
                    contentDescription = null,
                    tint = t.danger,
                    modifier = Modifier.size(18.dp),
                )
            },
            onClick = onDelete,
        )
    }
}

private const val ALBUM_TWO_COL_MAX = 6
private const val ALBUM_COLS_SMALL = 2
private const val ALBUM_COLS_LARGE = 3
private const val ALBUM_TILE_RADIUS_DP = 16
private const val ALBUM_TILE_ASPECT_RATIO = 0.84f
private const val ALBUM_TILE_BORDER_ALPHA = 0.45f

/** Hộp xem ảnh phóng to toàn màn hình: vuốt trái/phải để chuyển ảnh, chụm hoặc chạm đúp để phóng to. */
@Composable
fun ImagePreviewDialog(
    items: List<PreviewImageItem>,
    initialIndex: Int,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenExternal: (PreviewImageItem) -> Unit,
    onShare: (PreviewImageItem) -> Unit,
    onDelete: ((PreviewImageItem) -> Unit)? = null,
) {
    if (items.isEmpty()) {
        return
    }
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        ImagePreviewPagerBody(
            items = items,
            initialIndex = initialIndex.coerceIn(0, items.lastIndex),
            copy = copy,
            onDismiss = onDismiss,
            onOpenExternal = onOpenExternal,
            onShare = onShare,
            onDelete = onDelete,
        )
    }
}

@Composable
private fun ImagePreviewPagerBody(
    items: List<PreviewImageItem>,
    initialIndex: Int,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenExternal: (PreviewImageItem) -> Unit,
    onShare: (PreviewImageItem) -> Unit,
    onDelete: ((PreviewImageItem) -> Unit)? = null,
) {
    val pagerState = rememberPagerState(initialPage = initialIndex, pageCount = { items.size })
    var isCurrentPageZoomed by remember { mutableStateOf(false) }
    LaunchedEffect(pagerState.settledPage) {
        isCurrentPageZoomed = false
    }
    val activeItem = items[pagerState.currentPage.coerceIn(0, items.lastIndex)]
    var showInfoSheet by remember { mutableStateOf(false) }
    val dimensionsByPage = remember(items) { mutableStateMapOf<Int, Pair<Int, Int>>() }
    val activeDimensions = dimensionsByPage[pagerState.currentPage]
    Box(modifier = Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.94f))) {
        HorizontalPager(
            state = pagerState,
            userScrollEnabled = !isCurrentPageZoomed,
            beyondViewportPageCount = 1,
            modifier = Modifier.fillMaxSize(),
        ) { page ->
            ZoomableGalleryPage(
                item = items[page],
                isCurrentPage = page == pagerState.currentPage,
                onDimensionsLoaded = { dims ->
                    if (dims != null) {
                        dimensionsByPage[page] = dims
                    }
                },
                onZoomChanged = { zoomed ->
                    if (page == pagerState.currentPage) {
                        isCurrentPageZoomed = zoomed
                    }
                },
            )
        }
        PreviewTopBar(
            positionLabel = if (items.size > 1) "${pagerState.currentPage + 1} / ${items.size}" else null,
            copy = copy,
            modifier = Modifier.align(Alignment.TopCenter),
            onDismiss = onDismiss,
            onToggleInfo = { showInfoSheet = !showInfoSheet },
            onShare = { onShare(activeItem) },
            onOpenExternal = { onOpenExternal(activeItem) },
            onDelete = onDelete?.let { del -> { del(activeItem) } },
        )
        ImagePreviewBottomChrome(
            activeItem = activeItem,
            dimensions = activeDimensions,
            showInfo = showInfoSheet,
            total = items.size,
            current = pagerState.currentPage,
            copy = copy,
            modifier = Modifier.align(Alignment.BottomCenter),
            onDismissInfo = { showInfoSheet = false },
        )
    }
}

@Composable
private fun ImagePreviewBottomChrome(
    activeItem: PreviewImageItem,
    dimensions: Pair<Int, Int>?,
    showInfo: Boolean,
    total: Int,
    current: Int,
    copy: UiCopy,
    modifier: Modifier = Modifier,
    onDismissInfo: () -> Unit,
) {
    Column(
        modifier = modifier.fillMaxWidth().navigationBarsPadding().padding(bottom = 18.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (showInfo) {
            ImageInfoOverlayCard(
                item = activeItem,
                dimensions = dimensions,
                copy = copy,
                modifier = Modifier.padding(horizontal = 16.dp),
                onDismiss = onDismissInfo,
            )
        }
        if (total in 2..MAX_PAGER_DOTS) {
            GalleryDotsIndicator(total = total, current = current)
        }
    }
}

@Composable
private fun ZoomableGalleryPage(
    item: PreviewImageItem,
    isCurrentPage: Boolean,
    onDimensionsLoaded: (Pair<Int, Int>?) -> Unit,
    onZoomChanged: (Boolean) -> Unit,
) {
    val context = LocalContext.current
    var bitmap by remember(item.uriString) { mutableStateOf(ThumbnailCache.getCachedThumbnail(item.uriString)) }
    var loadFinished by remember(item.uriString) { mutableStateOf(false) }
    LaunchedEffect(item.uriString, item.transferId, item.indexInTransfer) {
        val loaded = ThumbnailCache.loadPreview(context, item.uriString, item.transferId, item.indexInTransfer)
        if (loaded != null) {
            bitmap = loaded
            onDimensionsLoaded(loaded.width to loaded.height)
        } else {
            bitmap?.let { onDimensionsLoaded(it.width to it.height) }
        }
        loadFinished = true
    }
    var scale by remember(item.uriString) { mutableFloatStateOf(1f) }
    var offset by remember(item.uriString) { mutableStateOf(Offset.Zero) }
    var containerSize by remember { mutableStateOf(IntSize.Zero) }
    LaunchedEffect(isCurrentPage) {
        if (!isCurrentPage && (scale > ZOOM_THRESHOLD || offset != Offset.Zero)) {
            scale = 1f
            offset = Offset.Zero
        }
    }
    Box(
        modifier =
            Modifier
                .fillMaxSize()
                .onSizeChanged { containerSize = it }
                .galleryDoubleTapZoom(item.uriString, { scale > ZOOM_THRESHOLD }) { next ->
                    scale = next
                    offset = Offset.Zero
                    onZoomChanged(next > ZOOM_THRESHOLD)
                }
                .galleryPinchAndPan(item.uriString, { scale }, { offset }, { containerSize }) { nextScale, nextOffset ->
                    scale = nextScale
                    offset = nextOffset
                    onZoomChanged(nextScale > ZOOM_THRESHOLD)
                },
        contentAlignment = Alignment.Center,
    ) {
        GalleryPageContent(
            bitmap = bitmap,
            loadFinished = loadFinished,
            displayName = item.displayName,
            scale = scale,
            offset = offset,
        )
    }
}

@Composable
private fun GalleryPageContent(
    bitmap: ImageBitmap?,
    loadFinished: Boolean,
    displayName: String,
    scale: Float,
    offset: Offset,
) {
    if (bitmap != null) {
        Image(
            bitmap = bitmap,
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
    } else if (!loadFinished) {
        CircularProgressIndicator(color = Color.White, strokeWidth = 2.5.dp, modifier = Modifier.size(32.dp))
    } else {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Icon(
                painter = painterResource(R.drawable.ic_image),
                contentDescription = null,
                tint = Color.White.copy(alpha = 0.65f),
                modifier = Modifier.size(44.dp),
            )
            Text(
                text = displayName,
                style = MaterialTheme.typography.bodySmall,
                color = Color.White.copy(alpha = 0.72f),
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

private fun Modifier.galleryDoubleTapZoom(
    key: String,
    isZoomed: () -> Boolean,
    onToggle: (Float) -> Unit,
): Modifier =
    pointerInput(key) {
        detectTapGestures(
            onDoubleTap = { onToggle(if (isZoomed()) 1f else DOUBLE_TAP_ZOOM) },
        )
    }

private fun Modifier.galleryPinchAndPan(
    key: String,
    currentScale: () -> Float,
    currentOffset: () -> Offset,
    containerSize: () -> IntSize,
    onTransform: (Float, Offset) -> Unit,
): Modifier =
    pointerInput(key) {
        awaitEachGesture {
            awaitFirstDown(requireUnconsumed = false)
            do {
                val event = awaitPointerEvent()
                val pressed = event.changes.count { it.pressed }
                val zoom = event.calculateZoom()
                val pan = event.calculatePan()
                val scale = currentScale()
                val zooming = pressed >= MIN_PINCH_POINTERS && zoom != 1f
                if (zooming || scale > ZOOM_THRESHOLD) {
                    val nextScale = (scale * zoom).coerceIn(1f, MAX_PREVIEW_ZOOM)
                    val nextOffset = clampZoomOffset(currentOffset() + pan, nextScale, containerSize())
                    onTransform(nextScale, nextOffset)
                    event.changes.forEach { change ->
                        if (change.positionChanged()) {
                            change.consume()
                        }
                    }
                }
            } while (event.changes.any { it.pressed })
        }
    }

private fun clampZoomOffset(
    candidate: Offset,
    scale: Float,
    size: IntSize,
): Offset {
    if (scale <= ZOOM_THRESHOLD) {
        return Offset.Zero
    }
    val maxX = ((scale - 1f) * size.width / HALF_DIVISOR).coerceAtLeast(0f)
    val maxY = ((scale - 1f) * size.height / HALF_DIVISOR).coerceAtLeast(0f)
    return Offset(candidate.x.coerceIn(-maxX, maxX), candidate.y.coerceIn(-maxY, maxY))
}

@Composable
private fun PreviewTopBar(
    positionLabel: String?,
    copy: UiCopy,
    modifier: Modifier = Modifier,
    onDismiss: () -> Unit,
    onToggleInfo: () -> Unit,
    onShare: () -> Unit,
    onOpenExternal: () -> Unit,
    onDelete: (() -> Unit)? = null,
) {
    Row(
        modifier =
            modifier
                .fillMaxWidth()
                .background(Color.Black.copy(alpha = 0.50f))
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
        Box(modifier = Modifier.weight(1f)) {
            if (positionLabel != null) {
                Text(
                    text = positionLabel,
                    style = MaterialTheme.typography.titleSmall,
                    color = Color.White.copy(alpha = 0.90f),
                    maxLines = 1,
                )
            }
        }
        IconAction(
            icon = R.drawable.ic_info,
            contentDescription = copy.deviceInfoLabel,
            tint = Color.White,
            onClick = onToggleInfo,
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
        if (onDelete != null) {
            IconAction(
                icon = R.drawable.ic_delete,
                contentDescription = copy.deletePhotoLabel,
                tint = Teleport.tokens.danger,
                onClick = onDelete,
            )
        }
    }
}

@Composable
private fun ImageInfoOverlayCard(
    item: PreviewImageItem,
    dimensions: Pair<Int, Int>?,
    copy: UiCopy,
    modifier: Modifier = Modifier,
    onDismiss: () -> Unit,
) {
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusCard)
    Column(
        modifier =
            modifier
                .fillMaxWidth()
                .clip(shape)
                .background(Color.Black.copy(alpha = 0.82f))
                .border(TeleportDimens.Hairline, Color.White.copy(alpha = 0.18f), shape)
                .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                text = item.displayName,
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.SemiBold,
                color = Color.White,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            IconAction(
                icon = R.drawable.ic_dismiss,
                contentDescription = copy.closeLabel,
                tint = Color.White.copy(alpha = 0.72f),
                onClick = onDismiss,
            )
        }
        dimensions?.let { (w, h) ->
            Text(
                text = "$w × $h px",
                style = MaterialTheme.typography.bodySmall,
                color = Color.White.copy(alpha = 0.72f),
            )
        }
    }
}

@Composable
private fun GalleryDotsIndicator(
    total: Int,
    current: Int,
    modifier: Modifier = Modifier,
) {
    Row(
        modifier =
            modifier
                .clip(RoundedCornerShape(999.dp))
                .background(Color.Black.copy(alpha = 0.45f))
                .padding(horizontal = 10.dp, vertical = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        for (idx in 0 until total) {
            val active = idx == current
            Box(
                modifier =
                    Modifier
                        .size(if (active) 7.dp else 5.dp)
                        .clip(CircleShape)
                        .background(if (active) Color.White else Color.White.copy(alpha = 0.42f)),
            )
        }
    }
}

/** Bottom Sheet liệt kê chi tiết 1 tệp hoặc toàn bộ tệp trong một lượt truyền, kèm thumbnail và biểu tượng loại tệp. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TransferFilesSheet(
    snapshot: TransferSnapshot,
    language: String,
    copy: UiCopy,
    onDismiss: () -> Unit,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onPreviewImage: ((PreviewImageItem) -> Unit)? = null,
    onDeleteFile: ((Int, String?) -> Unit)? = null,
    sentUris: List<String> = emptyList(),
) {
    val t = Teleport.tokens
    val isEn = copy.settingsTitle == "Settings"
    val sheetTitle =
        if (snapshot.totalFiles <= 1) {
            if (isEn) "File details" else "Chi tiết tệp"
        } else {
            "${copy.filesListTitle} (${snapshot.totalFiles})"
        }
    val exportedByRel =
        remember(snapshot.exportedFiles) {
            buildMap {
                for (exp in snapshot.exportedFiles) {
                    put(exp.relPath, exp)
                    val stripped = exp.relPath.substringAfter('/', exp.relPath)
                    if (stripped != exp.relPath) {
                        putIfAbsent(stripped, exp)
                    }
                    if (exp.displayName.isNotBlank()) {
                        putIfAbsent(exp.displayName, exp)
                    }
                }
            }
        }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        shape = TeleportSheetShape,
        containerColor = t.surfaceRaised,
        contentColor = t.text,
    ) {
        Column(modifier = Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 16.dp)) {
            Text(
                text = sheetTitle,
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
            TransferFilesList(
                snapshot,
                exportedByRel,
                sentUris,
                language,
                copy,
                onOpenFile,
                onShareFile,
                onPreviewImage,
                onDeleteFile,
            )
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun TransferFilesList(
    snapshot: TransferSnapshot,
    exportedByRel: Map<String, ExportedFile>,
    sentUris: List<String>,
    language: String,
    copy: UiCopy,
    onOpenFile: (ExportedFile) -> Unit,
    onShareFile: (ExportedFile) -> Unit,
    onPreviewImage: ((PreviewImageItem) -> Unit)?,
    onDeleteFile: ((Int, String?) -> Unit)?,
) {
    val openOrPreview = { title: String, isDir: Boolean, openable: ExportedFile? ->
        openOrPreviewFileRow(snapshot.transferId, title, isDir, openable, onOpenFile, onPreviewImage)
    }
    LazyColumn(modifier = Modifier.fillMaxWidth().heightIn(max = 420.dp)) {
        when {
            snapshot.files.isNotEmpty() ->
                itemsIndexed(snapshot.files, key = { idx, e -> "$idx:${e.relPath}" }) { idx, entry ->
                    val matchedExported =
                        exportedByRel[entry.relPath]
                            ?: exportedByRel[entry.name]
                            ?: snapshot.exportedFiles.getOrNull(idx)
                                ?.takeIf { snapshot.exportedFiles.size == snapshot.files.size }
                    val openable = matchedExported?.takeIf { it.location.startsWith(CONTENT_URI_PREFIX) }
                    val title = entry.relPath.ifBlank { entry.name }
                    FileListRow(
                        title = title,
                        subtitle = if (entry.isDir) null else formatByteSize(entry.size, language),
                        isDir = entry.isDir,
                        openable = openable,
                        thumbUri = openable?.location ?: sentUris.getOrNull(idx),
                        copy = copy,
                        onRowClick = { openOrPreview(title, entry.isDir, openable) },
                        onOpen = { openable?.let(onOpenFile) },
                        onShare = { openable?.let(onShareFile) },
                        onDelete = onDeleteFile?.let { del -> { del(idx, openable?.location) } },
                    )
                }
            snapshot.exportedFiles.isNotEmpty() ->
                itemsIndexed(snapshot.exportedFiles, key = { idx, e -> "$idx:${e.location}:${e.relPath}" }) { idx, e ->
                    val openable = e.takeIf { it.location.startsWith(CONTENT_URI_PREFIX) }
                    val title = e.displayName.ifBlank { e.relPath }
                    FileListRow(
                        title = title,
                        subtitle = e.relPath.takeIf { it != e.displayName },
                        isDir = false,
                        openable = openable,
                        thumbUri = openable?.location ?: sentUris.getOrNull(idx),
                        copy = copy,
                        onRowClick = { openOrPreview(title, false, openable) },
                        onOpen = { openable?.let(onOpenFile) },
                        onShare = { openable?.let(onShareFile) },
                        onDelete = onDeleteFile?.let { del -> { del(idx, e.location) } },
                    )
                }
            snapshot.currentFileName.isNotBlank() ->
                item(key = "single:${snapshot.transferId}") {
                    SingleFallbackFileRow(snapshot, sentUris.firstOrNull(), language, copy, onDeleteFile)
                }
        }
    }
}

@Composable
private fun SingleFallbackFileRow(
    snapshot: TransferSnapshot,
    thumbUri: String?,
    language: String,
    copy: UiCopy,
    onDeleteFile: ((Int, String?) -> Unit)?,
) {
    FileListRow(
        title = snapshot.currentFileName,
        subtitle = formatByteSize(snapshot.totalBytes, language),
        isDir = false,
        openable = null,
        thumbUri = thumbUri,
        copy = copy,
        onRowClick = {},
        onOpen = {},
        onShare = {},
        onDelete = onDeleteFile?.let { del -> { del(0, null) } },
    )
}

private fun openOrPreviewFileRow(
    transferId: String,
    title: String,
    isDir: Boolean,
    openable: ExportedFile?,
    onOpenFile: (ExportedFile) -> Unit,
    onPreviewImage: ((PreviewImageItem) -> Unit)?,
) {
    if (openable == null) {
        return
    }
    if (!isDir && onPreviewImage != null && fileKindFor(title, 1) == FileKind.IMAGE) {
        onPreviewImage(PreviewImageItem(openable.location, openable.displayName, openable, transferId))
    } else {
        onOpenFile(openable)
    }
}

@Composable
private fun FileListRow(
    title: String,
    subtitle: String?,
    isDir: Boolean,
    openable: ExportedFile?,
    thumbUri: String?,
    copy: UiCopy,
    onRowClick: () -> Unit,
    onOpen: () -> Unit,
    onShare: () -> Unit,
    onDelete: (() -> Unit)? = null,
) {
    val t = Teleport.tokens
    val kind = if (isDir) FileKind.DOCUMENT else fileKindFor(title, 1)
    val showMediaThumb = !isDir && (kind == FileKind.VIDEO || (kind == FileKind.IMAGE && !thumbUri.isNullOrBlank()))
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .then(if (openable != null) Modifier.clickable(role = Role.Button, onClick = onRowClick) else Modifier)
                .padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (showMediaThumb) {
            CompactImageThumb(
                uriString = thumbUri.orEmpty(),
                size = 40.dp,
                isVideo = kind == FileKind.VIDEO,
                onClick = onRowClick,
            )
        } else {
            Box(modifier = Modifier.size(40.dp), contentAlignment = Alignment.Center) {
                FileTypeBadgeIcon(
                    fileName = title,
                    isDir = isDir,
                    tint = t.textMuted,
                    size = 30.dp,
                )
            }
        }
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
        if (onDelete != null) {
            IconAction(
                icon = R.drawable.ic_delete,
                contentDescription = copy.deleteFileLabel,
                tint = t.danger,
                onClick = onDelete,
            )
        }
    }
}

private data class AttachOptionSpec(
    val icon: Int?,
    val vectorIcon: ImageVector? = null,
    val title: String,
    val subtitle: String,
    val action: () -> Unit,
)

/** Biểu tượng máy ảnh nét đơn 20×20 đồng bộ phong cách Fluent cho tùy chọn Chụp ảnh. */
private val CameraLineIcon: ImageVector by lazy {
    ImageVector.Builder(
        name = "CameraLine",
        defaultWidth = 20.dp,
        defaultHeight = 20.dp,
        viewportWidth = 20f,
        viewportHeight = 20f,
    ).apply {
        val stroke = SolidColor(Color.White)
        path(
            stroke = stroke,
            strokeLineWidth = 1.5f,
            strokeLineCap = StrokeCap.Round,
            strokeLineJoin = StrokeJoin.Round,
        ) {
            moveTo(3.5f, 6.5f)
            lineTo(6.2f, 6.5f)
            lineTo(7.4f, 4.5f)
            lineTo(12.6f, 4.5f)
            lineTo(13.8f, 6.5f)
            lineTo(16.5f, 6.5f)
            arcTo(1.5f, 1.5f, 0f, false, true, 18f, 8f)
            lineTo(18f, 15f)
            arcTo(1.5f, 1.5f, 0f, false, true, 16.5f, 16.5f)
            lineTo(3.5f, 16.5f)
            arcTo(1.5f, 1.5f, 0f, false, true, 2f, 15f)
            lineTo(2f, 8f)
            arcTo(1.5f, 1.5f, 0f, false, true, 3.5f, 6.5f)
            close()
        }
        path(
            stroke = stroke,
            strokeLineWidth = 1.5f,
            strokeLineCap = StrokeCap.Round,
            strokeLineJoin = StrokeJoin.Round,
        ) {
            moveTo(10f, 8.25f)
            arcTo(3f, 3f, 0f, true, true, 9.99f, 8.25f)
            close()
        }
    }.build()
}

/** Bottom Sheet chọn nguồn gửi trên Android: Chụp ảnh, Ảnh & Video, File, Thư mục, hoặc Bộ nhớ tạm. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AttachPickerSheet(
    copy: UiCopy,
    onDismiss: () -> Unit,
    onTakePhoto: () -> Unit,
    onPickPhotos: () -> Unit,
    onPickFiles: () -> Unit,
    onPickFolder: () -> Unit,
    onPasteClipboard: () -> Unit,
    onPushClipboard: () -> Unit,
) {
    val t = Teleport.tokens
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val gridOptions =
        listOf(
            AttachOptionSpec(null, CameraLineIcon, copy.attachCameraLabel, copy.attachCameraDesc, onTakePhoto),
            AttachOptionSpec(R.drawable.ic_image, null, copy.attachPhotosLabel, copy.attachPhotosDesc, onPickPhotos),
            AttachOptionSpec(R.drawable.ic_attach, null, copy.attachFilesLabel, copy.attachFilesDesc, onPickFiles),
            AttachOptionSpec(R.drawable.ic_folder, null, copy.attachFolderLabel, copy.attachFolderDesc, onPickFolder),
        )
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
                    .navigationBarsPadding()
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp, vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text(text = copy.attachLabel, style = MaterialTheme.typography.titleMedium, color = t.text)
            AttachTileGrid(options = gridOptions, onDismiss = onDismiss)
            HorizontalDivider(color = t.border)
            AttachOptionRow(
                icon = R.drawable.ic_clipboard_paste,
                vectorIcon = null,
                title = copy.pasteClipboardLabel,
                subtitle = copy.pasteClipboardDesc,
                onClick = {
                    onDismiss()
                    onPasteClipboard()
                },
            )
            AttachOptionRow(
                icon = R.drawable.ic_arrow_upload,
                vectorIcon = null,
                title = copy.pushClipboardLabel,
                subtitle = copy.pushClipboardDesc,
                onClick = {
                    onDismiss()
                    onPushClipboard()
                },
            )
            Spacer(Modifier.height(10.dp))
        }
    }
}

@Composable
private fun AttachTileGrid(
    options: List<AttachOptionSpec>,
    onDismiss: () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        options.chunked(2).forEach { row ->
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                for (opt in row) {
                    AttachGridTile(
                        opt = opt,
                        onClick = {
                            onDismiss()
                            opt.action()
                        },
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }
    }
}

@Composable
private fun AttachGridTile(
    opt: AttachOptionSpec,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusInner)
    Column(
        modifier =
            modifier
                .clip(shape)
                .background(t.surface)
                .border(TeleportDimens.Hairline, t.border, shape)
                .clickable(role = Role.Button, onClick = onClick)
                .padding(horizontal = 12.dp, vertical = 14.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Box(
            modifier =
                Modifier
                    .size(40.dp)
                    .clip(RoundedCornerShape(TeleportDimens.MobileRadiusControl))
                    .background(t.accentSubtle),
            contentAlignment = Alignment.Center,
        ) {
            if (opt.vectorIcon != null) {
                Icon(
                    imageVector = opt.vectorIcon,
                    contentDescription = null,
                    tint = t.accentText,
                    modifier = Modifier.size(20.dp),
                )
            } else if (opt.icon != null) {
                Icon(
                    painter = painterResource(opt.icon),
                    contentDescription = null,
                    tint = t.accentText,
                    modifier = Modifier.size(20.dp),
                )
            }
        }
        Text(
            text = opt.title,
            style = MaterialTheme.typography.bodyMedium,
            fontWeight = FontWeight.SemiBold,
            color = t.text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
private fun AttachOptionRow(
    icon: Int?,
    vectorIcon: ImageVector?,
    title: String,
    subtitle: String,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusInner)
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
                    .clip(RoundedCornerShape(TeleportDimens.MobileRadiusControl))
                    .background(t.accentSubtle),
            contentAlignment = Alignment.Center,
        ) {
            if (vectorIcon != null) {
                Icon(
                    imageVector = vectorIcon,
                    contentDescription = null,
                    tint = t.accentText,
                    modifier = Modifier.size(20.dp),
                )
            } else if (icon != null) {
                Icon(
                    painter = painterResource(icon),
                    contentDescription = null,
                    tint = t.accentText,
                    modifier = Modifier.size(20.dp),
                )
            }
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
            shape = RoundedCornerShape(TeleportDimens.MobileRadiusDialog),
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
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusControl)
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
        shape = TeleportSheetShape,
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
private const val ZOOM_THRESHOLD = 1.01f
private const val HALF_DIVISOR = 2f
private const val MIN_PINCH_POINTERS = 2
private const val MAX_PAGER_DOTS = 10
