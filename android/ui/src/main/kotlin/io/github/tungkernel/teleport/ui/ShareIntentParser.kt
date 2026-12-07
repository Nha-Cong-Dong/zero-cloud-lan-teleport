package io.github.tungkernel.teleport.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import io.github.tungkernel.teleport.app.AndroidUriFileSource
import io.github.tungkernel.teleport.app.SendFileSource
import java.io.IOException

/** Trích xuất dữ liệu chia sẻ (`ACTION_SEND`, `ACTION_SEND_MULTIPLE`) từ Android Intent. */
object ShareIntentParser {
    fun parse(intent: Intent?): PendingShare? {
        if (intent == null) {
            return null
        }
        return when (intent.action) {
            Intent.ACTION_SEND -> parseSingleSend(intent)
            Intent.ACTION_SEND_MULTIPLE -> parseMultipleSend(intent)
            else -> null
        }
    }

    /** Chuyển danh sách [Uri] SAF thành nguồn đọc thẳng [AndroidUriFileSource], không chép qua cache. */
    fun buildSendSources(
        context: Context,
        uris: List<Uri>,
    ): List<SendFileSource> {
        val resolver = context.applicationContext.contentResolver
        return uris.mapIndexed { index, uri ->
            var displayName = "file_$index"
            var fileSize = -1L
            resolver.query(
                uri,
                arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE),
                null,
                null,
                null,
            )?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val nameIdx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if (nameIdx >= 0 && !cursor.isNull(nameIdx)) {
                        displayName = cursor.getString(nameIdx)
                    }
                    val sizeIdx = cursor.getColumnIndex(OpenableColumns.SIZE)
                    if (sizeIdx >= 0 && !cursor.isNull(sizeIdx)) {
                        fileSize = cursor.getLong(sizeIdx)
                    }
                }
            }
            if (fileSize < 0L) {
                fileSize =
                    resolver.openFileDescriptor(uri, "r")?.use { pfd ->
                        pfd.statSize
                    } ?: -1L
            }
            if (fileSize < 0L) {
                throw IOException("Không xác định được kích thước tệp nguồn: $displayName")
            }
            AndroidUriFileSource(
                context = context,
                uri = uri,
                rawName = displayName,
                size = fileSize,
            )
        }
    }

    private fun parseSingleSend(intent: Intent): PendingShare? {
        val streamUri = readStreamExtra(intent)
        if (streamUri != null) {
            return PendingShare.Files(listOf(streamUri))
        }
        val text = intent.getStringExtra(Intent.EXTRA_TEXT)?.trim()
        return if (!text.isNullOrEmpty()) PendingShare.Text(text) else null
    }

    private fun parseMultipleSend(intent: Intent): PendingShare? {
        val uris = readStreamListExtra(intent)
        return if (uris.isNotEmpty()) PendingShare.Files(uris) else null
    }

    @Suppress("DEPRECATION")
    private fun readStreamExtra(intent: Intent): Uri? =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
        } else {
            intent.getParcelableExtra(Intent.EXTRA_STREAM)
        }

    @Suppress("DEPRECATION")
    private fun readStreamListExtra(intent: Intent): List<Uri> =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java).orEmpty()
        } else {
            intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM).orEmpty()
        }
}
