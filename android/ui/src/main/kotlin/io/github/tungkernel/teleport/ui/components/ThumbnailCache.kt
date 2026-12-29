package io.github.tungkernel.teleport.ui.components

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.util.LruCache
import android.util.Size
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.roundToInt

/**
 * Bộ đệm ảnh thu nhỏ và ảnh xem trước trong RAM (32 MB, RGB_565 cho thumbnail) kết hợp chỉ mục đĩa
 * `cacheDir/zcl_thumbs/` nạp sẵn trên `Dispatchers.IO` để cuộn lịch sử chat mượt không chặn luồng giao diện.
 */
internal object ThumbnailCache {
    private const val MAX_CACHE_KB = 32 * 1024
    private const val MAX_DISK_CACHE_BYTES = 48L * 1024L * 1024L
    private const val MAX_FAILED_CACHE_SIZE = 512
    private const val FAILED_RETRY_MS = 5_000L
    private const val KILOBYTE = 1024
    private const val PREVIEW_MAX_PX = 1440
    private const val THUMB_MAX_PX = 360
    private const val DISK_THUMB_MAX_PX = 720
    private const val DISK_JPEG_QUALITY = 84
    private const val MAX_PERSIST_PER_TRANSFER = 24
    private const val MAX_CONCURRENT_DECODES = 2
    private const val DISK_DIR_NAME = "zcl_thumbs"
    private const val VIDEO_FRAME_TIME_US = 500_000L

    @OptIn(ExperimentalCoroutinesApi::class)
    private val decodeDispatcher = Dispatchers.IO.limitedParallelism(MAX_CONCURRENT_DECODES)

    private data class CachedImage(
        val bitmap: Bitmap,
        val imageBitmap: ImageBitmap,
    )

    private val cache =
        object : LruCache<String, CachedImage>(MAX_CACHE_KB) {
            override fun sizeOf(
                key: String,
                value: CachedImage,
            ): Int = (value.bitmap.byteCount / KILOBYTE).coerceAtLeast(1)
        }

    private val failedTimestamps = ConcurrentHashMap<String, Long>()
    private val transferDiskIndex = ConcurrentHashMap<String, Map<Int, String>>()
    private val indexLoaded = AtomicBoolean(false)

    val isIndexLoaded: Boolean
        get() = indexLoaded.get()

    /** Tra cứu ảnh thu nhỏ đã có sẵn trong RAM (O(1), không chặn luồng UI, không nháy khung chờ khi cuộn). */
    fun getCachedThumbnail(uriString: String): ImageBitmap? =
        cache.get("p:$uriString")?.imageBitmap ?: cache.get("t:$uriString")?.imageBitmap

    /** Quét sẵn chỉ mục thư mục `zcl_thumbs/` một lần trên `Dispatchers.IO` để tránh `listFiles()` trên luồng UI. */
    suspend fun preloadTransferIndex(context: Context) {
        if (indexLoaded.get()) return
        withContext(Dispatchers.IO) {
            if (indexLoaded.get()) return@withContext
            val root = File(context.applicationContext.cacheDir, DISK_DIR_NAME)
            val dirs = root.listFiles()?.filter { it.isDirectory }.orEmpty()
            for (dir in dirs) {
                val uris = scanTransferDirIndexed(dir)
                if (uris.isNotEmpty()) {
                    transferDiskIndex[dir.name] = uris
                }
            }
            indexLoaded.set(true)
        }
    }

    /** Tra cứu nhanh danh sách `file://` thumbnail của lượt truyền hoàn toàn trong RAM (0 syscall đĩa). */
    fun getCachedTransferThumbnailsSync(transferId: String): List<String> =
        transferDiskIndex[sanitizeId(transferId)]
            ?.toSortedMap()
            ?.values
            ?.toList()
            .orEmpty()

    /** Tra cứu ánh xạ `fileIndex -> file://` theo đúng chỉ số tệp gốc trong lượt truyền (0 syscall đĩa). */
    fun getCachedTransferThumbnailsIndexedSync(transferId: String): Map<Int, String> =
        transferDiskIndex[sanitizeId(transferId)].orEmpty()

    suspend fun loadThumbnail(
        context: Context,
        uriString: String,
        forceRetry: Boolean = false,
    ): ImageBitmap? =
        loadScaled(
            context = context,
            uriString = uriString,
            maxSidePx = THUMB_MAX_PX,
            cacheKey = "t:$uriString",
            preferRgb565 = true,
            useFailureCooldown = !forceRetry,
        )

    /**
     * Nạp ảnh độ phân giải cao cho trình xem toàn màn hình với chuỗi dự phòng nhiều lớp:
     * ImageDecoder -> BitmapFactory -> ContentResolver.loadThumbnail -> RAM cache -> bản lưu đĩa `zcl_thumbs/`.
     */
    suspend fun loadPreview(
        context: Context,
        uriString: String,
        transferId: String = "",
        indexInTransfer: Int = 0,
    ): ImageBitmap? {
        val full =
            loadScaled(
                context = context,
                uriString = uriString,
                maxSidePx = PREVIEW_MAX_PX,
                cacheKey = "p:$uriString",
                preferRgb565 = false,
                useFailureCooldown = false,
            )
        if (full != null) return full
        getCachedThumbnail(uriString)?.let { return it }
        if (transferId.isNotBlank()) {
            val diskMap = findCachedThumbnailsIndexed(context, transferId)
            val fallbackUri = diskMap[indexInTransfer] ?: diskMap.values.firstOrNull()
            if (fallbackUri != null && fallbackUri != uriString) {
                loadScaled(
                    context = context,
                    uriString = fallbackUri,
                    maxSidePx = PREVIEW_MAX_PX,
                    cacheKey = "p:$fallbackUri",
                    preferRgb565 = false,
                    useFailureCooldown = false,
                )?.let { return it }
            }
        }
        return loadThumbnail(context, uriString)
    }

    /** Lưu ảnh thu nhỏ nén nhẹ vào `cacheDir/zcl_thumbs/<transferId>/` để dùng lại sau khi khởi động lại app. */
    suspend fun persistTransferThumbnails(
        context: Context,
        transferId: String,
        uris: List<Uri>,
    ) = withContext(Dispatchers.IO) {
        if (uris.isEmpty()) return@withContext
        val safeId = sanitizeId(transferId)
        val root = File(context.applicationContext.cacheDir, DISK_DIR_NAME)
        val folder = File(root, safeId)
        if (!folder.exists() && !folder.mkdirs()) return@withContext
        uris.take(MAX_PERSIST_PER_TRANSFER).forEachIndexed { index, uri ->
            val target = File(folder, "$index.jpg")
            if (target.isFile && target.length() > 0L) return@forEachIndexed
            runCatching {
                val bmp =
                    decodeBestBitmap(context, uri.toString(), DISK_THUMB_MAX_PX, preferRgb565 = false)
                        ?: return@forEachIndexed
                try {
                    FileOutputStream(target).use { out ->
                        bmp.compress(Bitmap.CompressFormat.JPEG, DISK_JPEG_QUALITY, out)
                    }
                } finally {
                    bmp.recycle()
                }
            }
        }
        val persisted = scanTransferDirIndexed(folder)
        if (persisted.isNotEmpty()) {
            transferDiskIndex[safeId] = persisted
        }
        pruneDiskCacheIfNeeded(root)
    }

    /** Trả về ánh xạ `fileIndex -> file://` của các ảnh thu nhỏ đã lưu sẵn cho một lượt truyền. */
    fun findCachedThumbnailsIndexed(
        context: Context,
        transferId: String,
    ): Map<Int, String> {
        val safeId = sanitizeId(transferId)
        transferDiskIndex[safeId]?.let { return it }
        if (indexLoaded.get()) return emptyMap()
        val folder = File(File(context.applicationContext.cacheDir, DISK_DIR_NAME), safeId)
        val uris = scanTransferDirIndexed(folder)
        if (uris.isNotEmpty()) {
            transferDiskIndex[safeId] = uris
        }
        return uris
    }

    /** Trả về danh sách `file://` của các ảnh thu nhỏ đã lưu sẵn cho một lượt truyền (ưu tiên RAM). */
    fun findCachedThumbnails(
        context: Context,
        transferId: String,
    ): List<String> = findCachedThumbnailsIndexed(context, transferId).toSortedMap().values.toList()

    /** Xóa sạch ảnh thu nhỏ đĩa, chỉ mục RAM và bộ đệm bitmap của một lượt truyền vừa bị xóa. */
    fun removeTransferThumbnails(
        context: Context,
        transferId: String,
    ) {
        val safeId = sanitizeId(transferId)
        transferDiskIndex.remove(safeId)?.values?.forEach(::evictRamUri)
        val folder = File(File(context.applicationContext.cacheDir, DISK_DIR_NAME), safeId)
        runCatching { folder.deleteRecursively() }
    }

    /** Xóa một ảnh thu nhỏ cụ thể trong bộ đệm đĩa theo chỉ số gốc và dịch chỉ số các tệp sau nó cho khớp `files`. */
    fun removeTransferThumbnailAt(
        context: Context,
        transferId: String,
        itemIndex: Int,
        uriString: String? = null,
    ): List<String> {
        val safeId = sanitizeId(transferId)
        val folder = File(File(context.applicationContext.cacheDir, DISK_DIR_NAME), safeId)
        val files = listSortedThumbFiles(folder)
        val target =
            files.firstOrNull { !uriString.isNullOrBlank() && Uri.fromFile(it).toString() == uriString }
                ?: files.firstOrNull { it.nameWithoutExtension.toIntOrNull() == itemIndex }
        val removedIdx = target?.nameWithoutExtension?.toIntOrNull() ?: itemIndex
        if (target != null) {
            evictRamUri(Uri.fromFile(target).toString())
            runCatching { target.delete() }
        }
        if (!uriString.isNullOrBlank()) evictRamUri(uriString)
        if (removedIdx >= 0) shiftThumbnailFilesAfter(folder, removedIdx)
        val remaining = scanTransferDirIndexed(folder)
        if (remaining.isEmpty()) {
            transferDiskIndex.remove(safeId)
        } else {
            transferDiskIndex[safeId] = remaining
        }
        return remaining.toSortedMap().values.toList()
    }

    private fun listSortedThumbFiles(folder: File): List<File> =
        folder.listFiles()
            ?.filter { it.isFile && it.length() > 0L }
            ?.sortedBy { it.nameWithoutExtension.toIntOrNull() ?: Int.MAX_VALUE }
            .orEmpty()

    private fun shiftThumbnailFilesAfter(
        folder: File,
        removedIdx: Int,
    ) {
        val toShift = listSortedThumbFiles(folder).filter { (it.nameWithoutExtension.toIntOrNull() ?: -1) > removedIdx }
        for (file in toShift) {
            val oldIdx = file.nameWithoutExtension.toIntOrNull() ?: continue
            evictRamUri(Uri.fromFile(file).toString())
            runCatching { file.renameTo(File(folder, "${oldIdx - 1}.jpg")) }
        }
    }

    private fun evictRamUri(uriString: String) {
        cache.remove("t:$uriString")
        cache.remove("p:$uriString")
        failedTimestamps.remove("t:$uriString")
        failedTimestamps.remove("p:$uriString")
    }

    private fun scanTransferDirIndexed(folder: File): Map<Int, String> {
        val files = folder.listFiles()?.filter { it.isFile && it.length() > 0L } ?: return emptyMap()
        return buildMap {
            for (file in files.sortedBy { it.nameWithoutExtension.toIntOrNull() ?: Int.MAX_VALUE }) {
                val idx = file.nameWithoutExtension.toIntOrNull() ?: continue
                put(idx, Uri.fromFile(file).toString())
            }
        }
    }

    private suspend fun loadScaled(
        context: Context,
        uriString: String,
        maxSidePx: Int,
        cacheKey: String,
        preferRgb565: Boolean,
        useFailureCooldown: Boolean,
    ): ImageBitmap? {
        cache.get(cacheKey)?.let { return it.imageBitmap }
        if (useFailureCooldown && isInFailureCooldown(cacheKey)) return null
        return withContext(decodeDispatcher) {
            cache.get(cacheKey)?.let { return@withContext it.imageBitmap }
            val bmp =
                runCatching {
                    decodeBestBitmap(context, uriString, maxSidePx, preferRgb565)
                }.getOrNull()
            if (bmp == null) {
                if (useFailureCooldown) {
                    if (failedTimestamps.size >= MAX_FAILED_CACHE_SIZE) failedTimestamps.clear()
                    failedTimestamps[cacheKey] = SystemClock.uptimeMillis()
                }
                return@withContext null
            }
            failedTimestamps.remove(cacheKey)
            val img = bmp.asImageBitmap()
            cache.put(cacheKey, CachedImage(bmp, img))
            img
        }
    }

    private fun isInFailureCooldown(cacheKey: String): Boolean {
        val failedAt = failedTimestamps[cacheKey] ?: return false
        return SystemClock.uptimeMillis() - failedAt < FAILED_RETRY_MS
    }

    private fun decodeBestBitmap(
        context: Context,
        uriString: String,
        maxSidePx: Int,
        preferRgb565: Boolean,
    ): Bitmap? {
        if (preferRgb565 && uriString.startsWith("content://")) {
            loadContentThumbnail(context, uriString, maxSidePx)?.let { return it }
        }
        decodeWithImageDecoder(context, uriString, maxSidePx, preferRgb565)?.let { return it }
        decodeWithBitmapFactory(context, uriString, maxSidePx, preferRgb565)?.let { return it }
        decodeVideoFrame(context, uriString, maxSidePx)?.let { return it }
        if (!preferRgb565 && uriString.startsWith("content://")) {
            loadContentThumbnail(context, uriString, maxSidePx)?.let { return it }
        }
        return null
    }

    private fun decodeVideoFrame(
        context: Context,
        uriString: String,
        maxSidePx: Int,
    ): Bitmap? {
        val retriever = MediaMetadataRetriever()
        return try {
            val localFile = resolveLocalFile(uriString)
            if (localFile != null) {
                if (!localFile.isFile) return null
                retriever.setDataSource(localFile.absolutePath)
            } else {
                retriever.setDataSource(context.applicationContext, Uri.parse(uriString))
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
                retriever.getScaledFrameAtTime(
                    VIDEO_FRAME_TIME_US,
                    MediaMetadataRetriever.OPTION_CLOSEST_SYNC,
                    maxSidePx,
                    maxSidePx,
                )
            } else {
                retriever.getFrameAtTime(VIDEO_FRAME_TIME_US, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)
            }
        } catch (_: Throwable) {
            null
        } finally {
            runCatching { retriever.release() }
        }
    }

    private fun loadContentThumbnail(
        context: Context,
        uriString: String,
        maxSidePx: Int,
    ): Bitmap? =
        runCatching {
            context.applicationContext.contentResolver.loadThumbnail(
                Uri.parse(uriString),
                Size(maxSidePx, maxSidePx),
                null,
            )
        }.getOrNull()

    private fun decodeWithImageDecoder(
        context: Context,
        uriString: String,
        maxSidePx: Int,
        preferRgb565: Boolean,
    ): Bitmap? =
        runCatching {
            val source = createImageDecoderSource(context, uriString) ?: return@runCatching null
            ImageDecoder.decodeBitmap(source) { decoder, info, _ ->
                decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                decoder.isMutableRequired = false
                if (preferRgb565) {
                    decoder.memorySizePolicy = ImageDecoder.MEMORY_POLICY_LOW_RAM
                }
                val srcW = info.size.width
                val srcH = info.size.height
                val largest = maxOf(srcW, srcH)
                if (largest > maxSidePx && srcW > 0 && srcH > 0) {
                    val scale = maxSidePx.toFloat() / largest.toFloat()
                    val dstW = (srcW * scale).roundToInt().coerceAtLeast(1)
                    val dstH = (srcH * scale).roundToInt().coerceAtLeast(1)
                    decoder.setTargetSize(dstW, dstH)
                }
            }
        }.getOrNull()

    private fun createImageDecoderSource(
        context: Context,
        uriString: String,
    ): ImageDecoder.Source? {
        val localFile = resolveLocalFile(uriString)
        if (localFile != null) {
            return if (localFile.isFile) ImageDecoder.createSource(localFile) else null
        }
        val uri = Uri.parse(uriString)
        return ImageDecoder.createSource(context.applicationContext.contentResolver, uri)
    }

    private fun decodeWithBitmapFactory(
        context: Context,
        uriString: String,
        maxSidePx: Int,
        preferRgb565: Boolean,
    ): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        openStream(context, uriString)?.use { BitmapFactory.decodeStream(it, null, bounds) } ?: return null
        val rawW = bounds.outWidth
        val rawH = bounds.outHeight
        if (rawW <= 0 || rawH <= 0) {
            return null
        }
        var sample = 1
        while (rawW / sample > maxSidePx || rawH / sample > maxSidePx) {
            sample *= 2
        }
        val decodeOpts =
            BitmapFactory.Options().apply {
                inSampleSize = sample
                if (preferRgb565) {
                    inPreferredConfig = Bitmap.Config.RGB_565
                }
            }
        return openStream(context, uriString)?.use { BitmapFactory.decodeStream(it, null, decodeOpts) }
    }

    private fun resolveLocalFile(uriString: String): File? {
        if (uriString.startsWith("/")) {
            return File(uriString)
        }
        val uri = Uri.parse(uriString)
        if (uri.scheme == "file") {
            val path = uri.path ?: return null
            return File(path)
        }
        return null
    }

    private fun openStream(
        context: Context,
        uriString: String,
    ): InputStream? {
        val localFile = resolveLocalFile(uriString)
        if (localFile != null) {
            return if (localFile.isFile) localFile.inputStream() else null
        }
        return context.applicationContext.contentResolver.openInputStream(Uri.parse(uriString))
    }

    private fun sanitizeId(transferId: String): String =
        transferId.filter { it.isLetterOrDigit() || it == '-' || it == '_' }.ifBlank { "t" }

    private fun pruneDiskCacheIfNeeded(root: File) {
        val dirs = root.listFiles()?.filter { it.isDirectory } ?: return
        var total = dirs.sumOf { dirSize(it) }
        if (total <= MAX_DISK_CACHE_BYTES) return
        for (dir in dirs.sortedBy { it.lastModified() }) {
            if (total <= MAX_DISK_CACHE_BYTES) break
            val size = dirSize(dir)
            dir.deleteRecursively()
            transferDiskIndex.remove(dir.name)
            total -= size
        }
    }

    private fun dirSize(dir: File): Long = dir.listFiles()?.sumOf { if (it.isFile) it.length() else 0L } ?: 0L
}
