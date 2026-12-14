package io.github.tungkernel.teleport.ui.components

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.util.LruCache
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Bộ đệm ảnh thu nhỏ và ảnh xem trước nhẹ trong RAM (tối đa 16 MB, không cần thư viện ngoài). */
internal object ThumbnailCache {
    private const val MAX_CACHE_KB = 16 * 1024
    private const val KILOBYTE = 1024
    private const val PREVIEW_MAX_PX = 1440
    private const val THUMB_MAX_PX = 480

    private val cache =
        object : LruCache<String, Bitmap>(MAX_CACHE_KB) {
            override fun sizeOf(
                key: String,
                value: Bitmap,
            ): Int = (value.byteCount / KILOBYTE).coerceAtLeast(1)
        }

    suspend fun loadThumbnail(
        context: Context,
        uriString: String,
    ): ImageBitmap? = loadScaled(context, uriString, THUMB_MAX_PX, cacheKey = "t:$uriString")

    suspend fun loadPreview(
        context: Context,
        uriString: String,
    ): ImageBitmap? = loadScaled(context, uriString, PREVIEW_MAX_PX, cacheKey = "p:$uriString")

    private suspend fun loadScaled(
        context: Context,
        uriString: String,
        maxSidePx: Int,
        cacheKey: String,
    ): ImageBitmap? {
        cache.get(cacheKey)?.let { return it.asImageBitmap() }
        return withContext(Dispatchers.IO) {
            runCatching {
                val uri = Uri.parse(uriString)
                val resolver = context.applicationContext.contentResolver
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
                val rawW = bounds.outWidth
                val rawH = bounds.outHeight
                if (rawW <= 0 || rawH <= 0) {
                    return@runCatching null
                }
                var sample = 1
                while (rawW / sample > maxSidePx || rawH / sample > maxSidePx) {
                    sample *= 2
                }
                val decodeOpts = BitmapFactory.Options().apply { inSampleSize = sample }
                val bmp = resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, decodeOpts) }
                if (bmp != null) {
                    cache.put(cacheKey, bmp)
                    bmp.asImageBitmap()
                } else {
                    null
                }
            }.getOrNull()
        }
    }
}
