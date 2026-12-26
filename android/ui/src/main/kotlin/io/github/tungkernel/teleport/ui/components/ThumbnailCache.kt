package io.github.tungkernel.teleport.ui.components

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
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

/**
 * Bộ đệm ảnh thu nhỏ và ảnh xem trước trong RAM (32 MB, RGB_565 cho thumbnail) kết hợp chỉ mục đĩa
 * `cacheDir/zcl_thumbs/` nạp sẵn trên `Dispatchers.IO` để cuộn lịch sử chat mượt không chặn luồng giao diện.
 */
internal object ThumbnailCache {
    private const val MAX_CACHE_KB = 32 * 1024
    private const val MAX_DISK_CACHE_BYTES = 40L * 1024L * 1024L
    private const val MAX_FAILED_CACHE_SIZE = 512
    private const val KILOBYTE = 1024
    private const val PREVIEW_MAX_PX = 1440
    private const val THUMB_MAX_PX = 320
    private const val DISK_THUMB_MAX_PX = 360
    private const val DISK_JPEG_QUALITY = 82
    private const val MAX_PERSIST_PER_TRANSFER = 12
    private const val MAX_CONCURRENT_DECODES = 2
    private const val DISK_DIR_NAME = "zcl_thumbs"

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

    private val failedKeys = ConcurrentHashMap.newKeySet<String>()
    private val transferDiskIndex = ConcurrentHashMap<String, List<String>>()
    private val indexLoaded = AtomicBoolean(false)

    val isIndexLoaded: Boolean
        get() = indexLoaded.get()

    /** Tra cứu ảnh thu nhỏ đã có sẵn trong RAM (O(1), không chặn luồng UI, không nháy khung chờ khi cuộn). */
    fun getCachedThumbnail(uriString: String): ImageBitmap? = cache.get("t:$uriString")?.imageBitmap

    /** Quét sẵn chỉ mục thư mục `zcl_thumbs/` một lần trên `Dispatchers.IO` để tránh `listFiles()` trên luồng UI. */
    suspend fun preloadTransferIndex(context: Context) {
        if (indexLoaded.get()) return
        withContext(Dispatchers.IO) {
            if (indexLoaded.get()) return@withContext
            val root = File(context.applicationContext.cacheDir, DISK_DIR_NAME)
            val dirs = root.listFiles()?.filter { it.isDirectory }.orEmpty()
            for (dir in dirs) {
                val uris = scanTransferDir(dir)
                if (uris.isNotEmpty()) {
                    transferDiskIndex[dir.name] = uris
                }
            }
            indexLoaded.set(true)
        }
    }

    /** Tra cứu nhanh danh sách `file://` thumbnail của lượt truyền hoàn toàn trong RAM (0 syscall đĩa). */
    fun getCachedTransferThumbnailsSync(transferId: String): List<String> =
        transferDiskIndex[sanitizeId(transferId)].orEmpty()

    suspend fun loadThumbnail(
        context: Context,
        uriString: String,
    ): ImageBitmap? = loadScaled(context, uriString, THUMB_MAX_PX, cacheKey = "t:$uriString", preferRgb565 = true)

    suspend fun loadPreview(
        context: Context,
        uriString: String,
    ): ImageBitmap? = loadScaled(context, uriString, PREVIEW_MAX_PX, cacheKey = "p:$uriString", preferRgb565 = false)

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
                    decodeScaledBitmap(context, uri.toString(), DISK_THUMB_MAX_PX, preferRgb565 = true)
                        ?: return@forEachIndexed
                FileOutputStream(target).use { out ->
                    bmp.compress(Bitmap.CompressFormat.JPEG, DISK_JPEG_QUALITY, out)
                }
            }
        }
        val persisted = scanTransferDir(folder)
        if (persisted.isNotEmpty()) {
            transferDiskIndex[safeId] = persisted
        }
        pruneDiskCacheIfNeeded(root)
    }

    /** Trả về danh sách `file://` của các ảnh thu nhỏ đã lưu sẵn cho một lượt truyền (ưu tiên RAM). */
    fun findCachedThumbnails(
        context: Context,
        transferId: String,
    ): List<String> {
        val safeId = sanitizeId(transferId)
        transferDiskIndex[safeId]?.let { return it }
        if (indexLoaded.get()) return emptyList()
        val folder = File(File(context.applicationContext.cacheDir, DISK_DIR_NAME), safeId)
        val uris = scanTransferDir(folder)
        if (uris.isNotEmpty()) {
            transferDiskIndex[safeId] = uris
        }
        return uris
    }

    private fun scanTransferDir(folder: File): List<String> {
        val files = folder.listFiles()?.filter { it.isFile && it.length() > 0L } ?: return emptyList()
        return files
            .sortedBy { it.nameWithoutExtension.toIntOrNull() ?: Int.MAX_VALUE }
            .map { Uri.fromFile(it).toString() }
    }

    private suspend fun loadScaled(
        context: Context,
        uriString: String,
        maxSidePx: Int,
        cacheKey: String,
        preferRgb565: Boolean,
    ): ImageBitmap? {
        cache.get(cacheKey)?.let { return it.imageBitmap }
        if (cacheKey in failedKeys) return null
        return withContext(decodeDispatcher) {
            cache.get(cacheKey)?.let { return@withContext it.imageBitmap }
            val bmp =
                runCatching {
                    loadSystemThumbnailOrDecode(context, uriString, maxSidePx, preferRgb565)
                }.getOrNull()
            if (bmp == null) {
                if (failedKeys.size >= MAX_FAILED_CACHE_SIZE) failedKeys.clear()
                failedKeys.add(cacheKey)
                return@withContext null
            }
            val img = bmp.asImageBitmap()
            cache.put(cacheKey, CachedImage(bmp, img))
            img
        }
    }

    private fun loadSystemThumbnailOrDecode(
        context: Context,
        uriString: String,
        maxSidePx: Int,
        preferRgb565: Boolean,
    ): Bitmap? {
        if (preferRgb565 && uriString.startsWith("content://")) {
            val sysThumb =
                runCatching {
                    context.applicationContext.contentResolver.loadThumbnail(
                        Uri.parse(uriString),
                        Size(maxSidePx, maxSidePx),
                        null,
                    )
                }.getOrNull()
            if (sysThumb != null) return sysThumb
        }
        return decodeScaledBitmap(context, uriString, maxSidePx, preferRgb565)
    }

    private fun decodeScaledBitmap(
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

    private fun openStream(
        context: Context,
        uriString: String,
    ): InputStream? {
        val uri = Uri.parse(uriString)
        if (uri.scheme == "file") {
            val path = uri.path ?: return null
            val f = File(path)
            return if (f.isFile) f.inputStream() else null
        }
        return context.applicationContext.contentResolver.openInputStream(uri)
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
