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

enum class ShareErrorKind {
    UNKNOWN_FILE_SIZE,
    TOO_MANY_FILES,
    PERMISSION_DENIED,
}

class ShareParseException(
    val kind: ShareErrorKind,
    val detail: String = "",
    cause: Throwable? = null,
) : IOException(detail.ifBlank { kind.name }, cause)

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
            try {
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
            } catch (e: SecurityException) {
                throw ShareParseException(ShareErrorKind.PERMISSION_DENIED, displayName, e)
            }
            if (fileSize < 0L) {
                throw ShareParseException(ShareErrorKind.UNKNOWN_FILE_SIZE, displayName)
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
        try {
            val treeDocId = DocumentsContract.getTreeDocumentId(treeUri)
            val rootDocUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, treeDocId)
            val rootRelPath = Filenames.prepareOutgoingName(queryRootDisplayName(resolver, rootDocUri))
            val traversal = TreeTraversalState(context = context, treeUri = treeUri)
            traversal.queue.addLast(treeDocId to rootRelPath)
            while (traversal.queue.isNotEmpty()) {
                val (dirDocId, dirRelPath) = traversal.queue.removeFirst()
                if (!traversal.visited.add(dirDocId)) {
                    continue
                }
                val hasChildren = collectDirectoryChildren(traversal, dirDocId, dirRelPath)
                if (!hasChildren) {
                    val emptyDirUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, dirDocId)
                    traversal.sources.add(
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
            return traversal.sources
        } catch (e: SecurityException) {
            throw ShareParseException(ShareErrorKind.PERMISSION_DENIED, treeUri.toString(), e)
        }
    }

    internal fun joinOutgoingRelPath(
        parentRel: String,
        rawChildName: String,
    ): String {
        val childName = Filenames.prepareOutgoingName(rawChildName.trim())
        return if (parentRel.isBlank()) childName else "$parentRel/$childName"
    }

    private fun collectDirectoryChildren(
        traversal: TreeTraversalState,
        dirDocId: String,
        dirRelPath: String,
    ): Boolean {
        val resolver = traversal.context.applicationContext.contentResolver
        val childrenUri = DocumentsContract.buildChildDocumentsUriUsingTree(traversal.treeUri, dirDocId)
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
                    traversal.queue.addLast(childId to childRel)
                } else {
                    appendTreeFileSource(traversal, cursor, cols, childId, rawName, childRel)
                }
            }
        }
        return hasChildren
    }

    private fun appendTreeFileSource(
        traversal: TreeTraversalState,
        cursor: Cursor,
        cols: TreeCursorColumns,
        childId: String,
        rawName: String,
        childRel: String,
    ) {
        val resolver = traversal.context.applicationContext.contentResolver
        val childUri = DocumentsContract.buildDocumentUriUsingTree(traversal.treeUri, childId)
        val fileSize = resolveTreeFileSize(resolver, childUri, cols.readLong(cursor, cols.size, -1L), rawName)
        val lastModMs = cols.readLong(cursor, cols.mtime, 0L)
        traversal.sources.add(
            AndroidUriFileSource(
                context = traversal.context,
                uri = childUri,
                rawName = rawName,
                rawRelPath = childRel,
                size = fileSize,
                mtimeSec = (lastModMs / MILLIS_PER_SEC).coerceAtLeast(0L),
                isDir = false,
            ),
        )
        if (traversal.sources.size > MessageRules.MAX_OFFER_FILES) {
            throw ShareParseException(ShareErrorKind.TOO_MANY_FILES, traversal.sources.size.toString())
        }
    }

    private class TreeTraversalState(
        val context: Context,
        val treeUri: Uri,
        val queue: ArrayDeque<Pair<String, String>> = ArrayDeque(),
        val visited: HashSet<String> = HashSet(),
        val sources: MutableList<SendFileSource> = ArrayList(),
    )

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
        val name =
            resolver.query(rootDocUri, projection, null, null, null)?.use { cursor ->
                if (!cursor.moveToFirst()) {
                    return@use null
                }
                val idx = cursor.getColumnIndex(DocumentsContract.Document.COLUMN_DISPLAY_NAME)
                if (idx >= 0 && !cursor.isNull(idx)) cursor.getString(idx)?.trim() else null
            }
        return name?.takeIf { it.isNotEmpty() } ?: DEFAULT_TREE_NAME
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
            throw ShareParseException(ShareErrorKind.UNKNOWN_FILE_SIZE, displayName)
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
        val streamUri = readStreamExtra(intent) ?: readClipDataUris(intent).firstOrNull()
        if (streamUri != null) {
            return PendingShare.Files(listOf(streamUri))
        }
        val text = intent.getStringExtra(Intent.EXTRA_TEXT)?.trim() ?: readClipDataText(intent)
        return if (!text.isNullOrEmpty()) PendingShare.Text(text) else null
    }

    private fun parseMultipleSend(intent: Intent): PendingShare? {
        val extraUris = readStreamListExtra(intent)
        val uris = if (extraUris.isNotEmpty()) extraUris else readClipDataUris(intent)
        return if (uris.isNotEmpty()) PendingShare.Files(uris) else null
    }

    private fun readClipDataUris(intent: Intent): List<Uri> {
        val clip = intent.clipData ?: return emptyList()
        val result = ArrayList<Uri>(clip.itemCount)
        for (i in 0 until clip.itemCount) {
            val uri = clip.getItemAt(i)?.uri
            if (uri != null && uri !in result) {
                result.add(uri)
            }
        }
        return result
    }

    private fun readClipDataText(intent: Intent): String? {
        val clip = intent.clipData ?: return null
        for (i in 0 until clip.itemCount) {
            val text = clip.getItemAt(i)?.text?.toString()?.trim()
            if (!text.isNullOrEmpty()) {
                return text
            }
        }
        return null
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
