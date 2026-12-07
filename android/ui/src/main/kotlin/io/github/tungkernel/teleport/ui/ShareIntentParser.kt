package io.github.tungkernel.teleport.ui

import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.database.Cursor
import android.net.Uri
import android.os.Build
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import io.github.tungkernel.teleport.app.AndroidUriFileSource
import io.github.tungkernel.teleport.app.SendFileSource
import io.github.tungkernel.teleport.core.Filenames
import io.github.tungkernel.teleport.core.MessageRules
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

    /** Duyệt toàn bộ cây thư mục SAF [treeUri] và giữ nguyên cấu trúc `rel_path` khi gửi. */
    fun buildSendTreeSources(
        context: Context,
        treeUri: Uri,
    ): List<SendFileSource> {
        val resolver = context.applicationContext.contentResolver
        val treeDocId = DocumentsContract.getTreeDocumentId(treeUri)
        val rootDocUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, treeDocId)
        val rootName = queryRootDisplayName(resolver, rootDocUri)
        val rootRelPath = Filenames.prepareOutgoingName(rootName)
        val queue = ArrayDeque<Pair<String, String>>()
        val visited = HashSet<String>()
        val sources = ArrayList<SendFileSource>()
        queue.addLast(treeDocId to rootRelPath)
        while (queue.isNotEmpty()) {
            val (dirDocId, dirRelPath) = queue.removeFirst()
            if (!visited.add(dirDocId)) {
                continue
            }
            val hasChildren =
                collectDirectoryChildren(
                    context = context,
                    treeUri = treeUri,
                    dirDocId = dirDocId,
                    dirRelPath = dirRelPath,
                    queue = queue,
                    sources = sources,
                )
            if (!hasChildren) {
                val emptyDirUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, dirDocId)
                sources.add(
                    AndroidUriFileSource(
                        context = context,
                        uri = emptyDirUri,
                        rawName = dirRelPath.substringAfterLast('/'),
                        rawRelPath = dirRelPath,
                        size = 0L,
                        isDir = true,
                    ),
                )
            }
        }
        return sources
    }

    internal fun joinOutgoingRelPath(
        parentRel: String,
        rawChildName: String,
    ): String {
        val childName = Filenames.prepareOutgoingName(rawChildName.trim())
        return if (parentRel.isBlank()) childName else "$parentRel/$childName"
    }

    private fun collectDirectoryChildren(
        context: Context,
        treeUri: Uri,
        dirDocId: String,
        dirRelPath: String,
        queue: ArrayDeque<Pair<String, String>>,
        sources: MutableList<SendFileSource>,
    ): Boolean {
        val resolver = context.applicationContext.contentResolver
        val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, dirDocId)
        var hasChildren = false
        resolver.query(childrenUri, TREE_CHILD_PROJECTION, null, null, null)?.use { cursor ->
            val cols = TreeCursorColumns.from(cursor)
            while (cursor.moveToNext()) {
                val childId = cols.readString(cursor, cols.id) ?: continue
                hasChildren = true
                val rawName = cols.readString(cursor, cols.name) ?: DEFAULT_CHILD_NAME
                val mime = cols.readString(cursor, cols.mime).orEmpty()
                val childRel = joinOutgoingRelPath(dirRelPath, rawName)
                if (mime == DocumentsContract.Document.MIME_TYPE_DIR) {
                    queue.addLast(childId to childRel)
                } else {
                    val fileSize =
                        resolveTreeFileSize(
                            resolver = resolver,
                            uri = DocumentsContract.buildDocumentUriUsingTree(treeUri, childId),
                            cursorSize = cols.readLong(cursor, cols.size, -1L),
                            displayName = rawName,
                        )
                    val lastModMs = cols.readLong(cursor, cols.mtime, 0L)
                    appendTreeFileSource(
                        context = context,
                        treeUri = treeUri,
                        childId = childId,
                        rawName = rawName,
                        childRel = childRel,
                        fileSize = fileSize,
                        lastModMs = lastModMs,
                        sources = sources,
                    )
                }
            }
        }
        return hasChildren
    }

    private fun appendTreeFileSource(
        context: Context,
        treeUri: Uri,
        childId: String,
        rawName: String,
        childRel: String,
        fileSize: Long,
        lastModMs: Long,
        sources: MutableList<SendFileSource>,
    ) {
        val childUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, childId)
        sources.add(
            AndroidUriFileSource(
                context = context,
                uri = childUri,
                rawName = rawName,
                rawRelPath = childRel,
                size = fileSize,
                mtimeSec = (lastModMs / MILLIS_PER_SEC).coerceAtLeast(0L),
                isDir = false,
            ),
        )
        if (sources.size > MessageRules.MAX_OFFER_FILES) {
            throw IOException("Vượt quá giới hạn ${MessageRules.MAX_OFFER_FILES} tệp mỗi lượt")
        }
    }

    private class TreeCursorColumns(
        val id: Int,
        val name: Int,
        val mime: Int,
        val size: Int,
        val mtime: Int,
    ) {
        fun readString(
            cursor: Cursor,
            idx: Int,
        ): String? = if (idx >= 0 && !cursor.isNull(idx)) cursor.getString(idx)?.takeIf { it.isNotBlank() } else null

        fun readLong(
            cursor: Cursor,
            idx: Int,
            fallback: Long,
        ): Long = if (idx >= 0 && !cursor.isNull(idx)) cursor.getLong(idx) else fallback

        companion object {
            fun from(cursor: Cursor): TreeCursorColumns =
                TreeCursorColumns(
                    id = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_DOCUMENT_ID),
                    name = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_DISPLAY_NAME),
                    mime = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_MIME_TYPE),
                    size = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_SIZE),
                    mtime = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_LAST_MODIFIED),
                )
        }
    }

    private fun queryRootDisplayName(
        resolver: ContentResolver,
        rootDocUri: Uri,
    ): String {
        val projection = arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME)
        resolver.query(rootDocUri, projection, null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) {
                val idx = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_DISPLAY_NAME)
                if (idx >= 0 && !cursor.isNull(idx)) {
                    val value = cursor.getString(idx)?.trim()
                    if (!value.isNullOrEmpty()) {
                        return value
                    }
                }
            }
        }
        return DEFAULT_TREE_NAME
    }

    private fun resolveTreeFileSize(
        resolver: ContentResolver,
        uri: Uri,
        cursorSize: Long,
        displayName: String,
    ): Long {
        if (cursorSize >= 0L) {
            return cursorSize
        }
        val statSize =
            resolver.openFileDescriptor(uri, "r")?.use { pfd ->
                pfd.statSize
            } ?: -1L
        if (statSize < 0L) {
            throw IOException("Không xác định được kích thước tệp nguồn: $displayName")
        }
        return statSize
    }

    private const val DEFAULT_TREE_NAME = "folder"
    private const val DEFAULT_CHILD_NAME = "file"
    private const val MILLIS_PER_SEC = 1_000L
    private val TREE_CHILD_PROJECTION =
        arrayOf(
            DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE,
            DocumentsContract.Document.COLUMN_SIZE,
            DocumentsContract.Document.COLUMN_LAST_MODIFIED,
        )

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
