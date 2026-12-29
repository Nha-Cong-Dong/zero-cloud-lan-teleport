package io.github.tungkernel.teleport.ui

import android.content.ClipData
import android.content.ClipDescription
import android.content.ClipboardManager
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import androidx.core.content.FileProvider
import io.github.tungkernel.teleport.core.ClipKind
import io.github.tungkernel.teleport.core.ClipReady
import io.github.tungkernel.teleport.core.ClipboardCodec
import java.io.ByteArrayOutputStream
import java.io.File

/** Nội dung đọc được từ khay nhớ tạm hệ thống Android (đã bỏ qua dữ liệu nhạy cảm). */
sealed interface AndroidClipPayload {
    data class Text(
        val text: String,
    ) : AndroidClipPayload

    data class Png(
        val bytes: ByteArray,
    ) : AndroidClipPayload {
        override fun toString(): String = "AndroidClipPayload.Png(size=${bytes.size})"
    }
}

/** Cầu nối giữa Android `ClipboardManager` (API 29–35) và `ClipboardSyncManager`. */
object AndroidClipboardBridge {
    private const val CLIP_IMAGE_SUBDIR = "clipboard_images"
    private const val FILE_PROVIDER_SUFFIX = ".fileprovider"
    private const val MAX_CLIP_CACHE_FILES = 5
    private const val PNG_QUALITY = 100

    fun isSensitiveClip(description: ClipDescription?): Boolean {
        if (description == null) {
            return false
        }
        val extras = description.extras ?: return false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            extras.getBoolean(ClipDescription.EXTRA_IS_SENSITIVE, false)
        ) {
            return true
        }
        return extras.getBoolean("android.content.extra.IS_SENSITIVE", false)
    }

    fun readCurrentClip(context: Context): AndroidClipPayload? {
        val manager = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager ?: return null
        val clip = manager.primaryClip ?: return null
        if (clip.itemCount <= 0 || isSensitiveClip(clip.description)) {
            return null
        }
        val item = clip.getItemAt(0) ?: return null
        val uri = item.uri
        if (uri != null) {
            val mime = context.contentResolver.getType(uri).orEmpty()
            if (mime.startsWith("image/")) {
                val png = decodeUriToPng(context, uri)
                if (png != null && png.size <= ClipboardCodec.MAX_PNG_BYTES) {
                    return AndroidClipPayload.Png(png)
                }
            }
        }
        val text = item.coerceToText(context)?.toString()?.trim().orEmpty()
        return if (text.isNotEmpty()) AndroidClipPayload.Text(text) else null
    }

    fun writeRemoteClip(
        context: Context,
        ready: ClipReady,
    ): Boolean {
        val manager = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager ?: return false
        return when (ready.kind) {
            ClipKind.TEXT -> {
                val text = ready.textContent ?: return false
                manager.setPrimaryClip(ClipData.newPlainText("ZCL Teleport", text))
                true
            }
            ClipKind.PNG -> {
                val bytes = ready.binaryContent ?: return false
                writePngClip(context, manager, ready.clipId, bytes)
            }
        }
    }

    private fun writePngClip(
        context: Context,
        manager: ClipboardManager,
        clipId: String,
        pngBytes: ByteArray,
    ): Boolean =
        runCatching {
            val dir = File(context.cacheDir, CLIP_IMAGE_SUBDIR).apply { mkdirs() }
            pruneOldClipFiles(dir)
            val file = File(dir, "clip_${clipId.take(CLIP_ID_PREFIX)}.png")
            file.writeBytes(pngBytes)
            val authority = context.packageName + FILE_PROVIDER_SUFFIX
            val uri = FileProvider.getUriForFile(context, authority, file)
            manager.setPrimaryClip(ClipData.newUri(context.contentResolver, "ZCL Teleport", uri))
            true
        }.getOrDefault(false)

    private fun decodeUriToPng(
        context: Context,
        uri: Uri,
    ): ByteArray? =
        runCatching {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            context.contentResolver.openInputStream(uri)?.use { stream ->
                BitmapFactory.decodeStream(stream, null, bounds)
            } ?: return@runCatching null
            if (
                bounds.outWidth <= 0 ||
                bounds.outHeight <= 0 ||
                bounds.outWidth > ClipboardCodec.MAX_IMAGE_SIDE ||
                bounds.outHeight > ClipboardCodec.MAX_IMAGE_SIDE
            ) {
                return@runCatching null
            }
            context.contentResolver.openInputStream(uri)?.use { stream ->
                val bmp = BitmapFactory.decodeStream(stream) ?: return@use null
                try {
                    if (bmp.width > ClipboardCodec.MAX_IMAGE_SIDE || bmp.height > ClipboardCodec.MAX_IMAGE_SIDE) {
                        return@use null
                    }
                    ByteArrayOutputStream().use { out ->
                        if (bmp.compress(Bitmap.CompressFormat.PNG, PNG_QUALITY, out)) out.toByteArray() else null
                    }
                } finally {
                    bmp.recycle()
                }
            }
        }.getOrNull()

    private fun pruneOldClipFiles(dir: File) {
        val files = dir.listFiles()?.sortedByDescending { it.lastModified() }.orEmpty()
        for (stale in files.drop(MAX_CLIP_CACHE_FILES)) {
            runCatching { stale.delete() }
        }
    }

    private const val CLIP_ID_PREFIX = 12
}
