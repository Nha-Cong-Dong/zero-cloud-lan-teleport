package io.github.tungkernel.teleport.app

import android.content.ContentResolver
import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.ParcelFileDescriptor
import android.os.StatFs
import android.os.storage.StorageManager
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.system.Os
import android.webkit.MimeTypeMap
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Filenames
import java.io.Closeable
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.util.concurrent.ConcurrentHashMap

/** Mô tả nguồn tệp để khôi phục lượt gửi dở sau khi khởi động lại ứng dụng. */
data class SendSourceDescriptor(
    val kind: String,
    val location: String,
) {
    companion object {
        const val KIND_FILE: String = "file"
        const val KIND_URI: String = "uri"
    }
}

/** Nguồn dữ liệu tệp phía gửi đọc trực tiếp từng khối 1 MiB, không sao chép ra bộ nhớ đệm. */
interface SendFileSource : Closeable {
    val name: String
    val relPath: String
    val size: Long
    val mtimeSec: Long
    val isDir: Boolean
    val persistenceDescriptor: SendSourceDescriptor?
        get() = null

    fun readBlock(
        blockIndex: Int,
        blockSize: Int = Blocks.BLOCK_SIZE,
    ): ByteArray

    /** Kiểm tra tệp nguồn có còn nguyên kích thước/thời điểm sửa trước khi gửi/chốt hay không. */
    fun verifyUnchanged(): Boolean = true

    override fun close() = Unit
}

/** Khôi phục nguồn tệp cục bộ mặc định từ [SendSourceDescriptor] khi ứng dụng khởi động lại. */
fun defaultSendSourceResolver(
    descriptor: SendSourceDescriptor,
    entry: FileEntry,
): SendFileSource? {
    if (descriptor.kind != SendSourceDescriptor.KIND_FILE) {
        return null
    }
    val file = File(descriptor.location)
    if (!file.exists() || file.isDirectory != entry.isDir) {
        return null
    }
    if (!entry.isDir && file.length() != entry.size) {
        return null
    }
    return LocalFileSource(file, entry.relPath)
}

/** Nguồn gửi đọc trực tiếp từ [File] cục bộ bằng [RandomAccessFile] tái sử dụng giữa các khối. */
class LocalFileSource(
    private val file: File,
    rawRelPath: String = "",
) : SendFileSource {
    override val isDir: Boolean = file.isDirectory
    override val name: String = Filenames.prepareOutgoingName(file.name)
    override val relPath: String =
        if (rawRelPath.isBlank()) {
            name
        } else {
            Filenames.prepareOutgoingRelPath(rawRelPath)
        }
    override val size: Long = if (isDir) 0L else file.length()
    override val mtimeSec: Long = file.lastModified().coerceAtLeast(0L)
    override val persistenceDescriptor: SendSourceDescriptor =
        SendSourceDescriptor(SendSourceDescriptor.KIND_FILE, file.absolutePath)

    private val ioLock = Any()
    private var openRaf: RandomAccessFile? = null

    override fun readBlock(
        blockIndex: Int,
        blockSize: Int,
    ): ByteArray {
        require(!isDir) { "Không thể đọc khối từ thư mục" }
        val expectedLen = Blocks.blockLength(size, blockIndex)
        val out = ByteArray(expectedLen)
        synchronized(ioLock) {
            val raf = openRaf ?: RandomAccessFile(file, "r").also { openRaf = it }
            try {
                raf.seek(blockIndex.toLong() * blockSize.toLong())
                raf.readFully(out)
            } catch (e: IOException) {
                closeLocked()
                throw e
            }
        }
        return out
    }

    override fun verifyUnchanged(): Boolean {
        if (isDir) {
            return file.exists() && file.isDirectory
        }
        if (!file.exists() || !file.isFile) {
            return false
        }
        val currentSize = file.length()
        val currentMtime = file.lastModified().coerceAtLeast(0L)
        return currentSize == size && currentMtime == mtimeSec
    }

    override fun close() {
        synchronized(ioLock) {
            closeLocked()
        }
    }

    private fun closeLocked() {
        runCatching { openRaf?.close() }
        openRaf = null
    }
}

/**
 * Nguồn gửi đọc luồng trực tiếp từ Android SAF [Uri] qua `ParcelFileDescriptor` + `FileChannel`.
 *
 * Giữ mở bộ mô tả tệp trong suốt lượt gửi để tránh gọi Binder IPC lặp lại theo từng khối 1 MiB,
 * không chép tệp nguồn sang bộ nhớ đệm nên giữ RAM và dung lượng trống phẳng với tệp nhiều GiB.
 */
class AndroidUriFileSource(
    context: Context,
    private val uri: Uri,
    rawName: String,
    rawRelPath: String = "",
    override val size: Long,
    override val mtimeSec: Long = 0L,
    override val isDir: Boolean = false,
) : SendFileSource {
    override val persistenceDescriptor: SendSourceDescriptor =
        SendSourceDescriptor(SendSourceDescriptor.KIND_URI, uri.toString())
    private val resolver = context.applicationContext.contentResolver
    override val name: String = Filenames.prepareOutgoingName(rawName)
    override val relPath: String =
        if (rawRelPath.isBlank()) {
            name
        } else {
            Filenames.prepareOutgoingRelPath(rawRelPath)
        }

    private val ioLock = Any()
    private var openPfd: ParcelFileDescriptor? = null
    private var openStream: FileInputStream? = null
    private var openChannel: FileChannel? = null
    private var openStatSize: Long = -1L
    private var streamOffset: Long = 0L

    override fun readBlock(
        blockIndex: Int,
        blockSize: Int,
    ): ByteArray {
        require(!isDir) { "Không thể đọc khối từ thư mục" }
        val expectedLen = Blocks.blockLength(size, blockIndex)
        val offset = blockIndex.toLong() * blockSize.toLong()
        synchronized(ioLock) {
            try {
                return readBlockLocked(offset, expectedLen)
            } catch (e: IOException) {
                closeLocked()
                throw e
            }
        }
    }

    override fun verifyUnchanged(): Boolean {
        if (isDir) {
            return true
        }
        val currentSize = queryCurrentUriSize()
        return currentSize == null || currentSize == size
    }

    private fun queryCurrentUriSize(): Long? {
        val statSize = synchronized(ioLock) { openStatSize }
        if (statSize >= 0L) {
            val freshStat =
                runCatching {
                    resolver.openFileDescriptor(uri, "r")?.use { it.statSize }
                }.getOrNull()
            if (freshStat != null && freshStat >= 0L) {
                return freshStat
            }
        }
        return runCatching {
            resolver.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)?.use { c ->
                if (c.moveToFirst() && !c.isNull(0)) c.getLong(0) else null
            }
        }.getOrNull()
    }

    override fun close() {
        synchronized(ioLock) {
            closeLocked()
        }
    }

    private fun readBlockLocked(
        offset: Long,
        expectedLen: Int,
    ): ByteArray {
        ensureOpenLocked()
        return if (openStatSize >= 0L) {
            readSeekableLocked(openChannel!!, offset, expectedLen)
        } else {
            readSequentialLocked(offset, expectedLen)
        }
    }

    private fun ensureOpenLocked() {
        if (openChannel != null) {
            return
        }
        val pfd =
            resolver.openFileDescriptor(uri, "r")
                ?: throw IOException("Không mở được bộ mô tả tệp nguồn: $uri")
        try {
            val fis = FileInputStream(pfd.fileDescriptor)
            openPfd = pfd
            openStream = fis
            openChannel = fis.channel
            openStatSize = pfd.statSize
            streamOffset = 0L
        } catch (e: Exception) {
            runCatching { pfd.close() }
            throw e
        }
    }

    private fun readSeekableLocked(
        channel: FileChannel,
        offset: Long,
        expectedLen: Int,
    ): ByteArray {
        channel.position(offset)
        return readExactBytes(channel, offset, expectedLen)
    }

    private fun readSequentialLocked(
        offset: Long,
        expectedLen: Int,
    ): ByteArray {
        if (offset < streamOffset) {
            closeLocked()
            ensureOpenLocked()
        }
        val channel = openChannel!!
        if (offset > streamOffset) {
            skipSlowly(channel, offset - streamOffset)
            streamOffset = offset
        }
        val out = readExactBytes(channel, offset, expectedLen)
        streamOffset += expectedLen.toLong()
        return out
    }

    private fun readExactBytes(
        channel: FileChannel,
        offset: Long,
        expectedLen: Int,
    ): ByteArray {
        val out = ByteArray(expectedLen)
        val buf = ByteBuffer.wrap(out)
        while (buf.hasRemaining()) {
            val n = channel.read(buf)
            if (n < 0) {
                throw IOException("Nguồn SAF kết thúc sớm khi đọc khối ở offset $offset")
            }
        }
        return out
    }

    private fun closeLocked() {
        runCatching { openStream?.close() }
        runCatching { openPfd?.close() }
        openChannel = null
        openStream = null
        openPfd = null
        openStatSize = -1L
        streamOffset = 0L
    }

    private fun skipSlowly(
        channel: FileChannel,
        bytesToSkip: Long,
    ) {
        val scratch = ByteBuffer.allocate(COPY_BUF_SIZE)
        var remaining = bytesToSkip
        while (remaining > 0L) {
            scratch.clear()
            if (remaining < scratch.capacity()) {
                scratch.limit(remaining.toInt())
            }
            val n = channel.read(scratch)
            if (n < 0) {
                throw IOException("Không tua được thêm $bytesToSkip byte trên luồng SAF")
            }
            remaining -= n.toLong()
        }
    }

    companion object {
        private const val COPY_BUF_SIZE = 64 * 1024
    }
}

/** Thông tin tệp đã xuất thành công sau bước kiểm tra toàn vẹn Merkle. */
data class ExportedFile(
    val displayName: String,
    val relPath: String,
    val location: String,
)

/** Cổng xuất tệp đã kiểm tra toàn vẹn từ thư mục tạm `.part` sang nơi lưu cuối cùng. */
interface ReceiveExporter {
    val sharesStagingVolume: Boolean
        get() = true

    fun availableBytes(): Long

    fun exportFile(
        partFile: File,
        relPath: String,
        isDir: Boolean,
        mimeType: String? = null,
    ): ExportedFile

    fun cleanupOrphaned() = Unit
}

/** Kiểm tra chỗ trống dựa trên tổng dung lượng lô và kích thước tệp lớn nhất đang xử lý trong `staging`. */
object SpaceChecker {
    const val SAFETY_MARGIN_BYTES: Long = 64L * 1024L * 1024L
    const val EXPORT_FACTOR: Long = 2L
    const val UNKNOWN_FREE_BYTES: Long = -1L

    fun requiredBytesForReceive(
        promisedBytes: Long,
        largestFileBytes: Long = promisedBytes,
    ): Long {
        if (promisedBytes <= 0L) {
            return SAFETY_MARGIN_BYTES
        }
        val clampedLargest = largestFileBytes.coerceIn(0L, promisedBytes)
        return safeAdd(safeAdd(promisedBytes, clampedLargest), SAFETY_MARGIN_BYTES)
    }

    fun hasEnoughSpace(
        promisedBytes: Long,
        stagingFreeBytes: Long,
        exportFreeBytes: Long,
        largestFileBytes: Long = promisedBytes,
        sameVolume: Boolean = true,
    ): Boolean {
        val safePromised = promisedBytes.coerceAtLeast(0L)
        val clampedLargest = largestFileBytes.coerceIn(0L, safePromised)
        val stagingOnlyNeeded = safeAdd(clampedLargest, SAFETY_MARGIN_BYTES)
        if (exportFreeBytes < 0L) {
            return stagingFreeBytes >= stagingOnlyNeeded
        }
        val exportNeeded = safeAdd(safePromised, SAFETY_MARGIN_BYTES)
        if (!sameVolume) {
            return stagingFreeBytes >= stagingOnlyNeeded && exportFreeBytes >= exportNeeded
        }
        val neededTotal = requiredBytesForReceive(safePromised, clampedLargest)
        return stagingFreeBytes >= neededTotal && exportFreeBytes >= exportNeeded
    }

    private fun safeAdd(
        a: Long,
        b: Long,
    ): Long {
        val safeA = a.coerceAtLeast(0L)
        val safeB = b.coerceAtLeast(0L)
        return if (safeA > Long.MAX_VALUE - safeB) Long.MAX_VALUE else safeA + safeB
    }

    fun freeBytesOf(dir: File): Long {
        val target = if (dir.exists()) dir else (dir.parentFile ?: File("."))
        return try {
            target.usableSpace
        } catch (_: Exception) {
            0L
        }
    }
}

/** Bộ xuất tệp vào thư mục thông thường (phục vụ kiểm thử JVM và thư mục nội bộ). */
class DirectoryReceiveExporter(
    private val targetDir: File,
    private val availableBytesProvider: (() -> Long)? = null,
) : ReceiveExporter {
    override fun availableBytes(): Long = availableBytesProvider?.invoke() ?: SpaceChecker.freeBytesOf(targetDir)

    override fun exportFile(
        partFile: File,
        relPath: String,
        isDir: Boolean,
        mimeType: String?,
    ): ExportedFile {
        val cleanRel = Filenames.sanitizeRelPath(relPath)
        val destFile = pickNonCollidingTarget(cleanRel)
        val parent = destFile.parentFile ?: targetDir
        if (!parent.exists() && !parent.mkdirs() && !parent.exists()) {
            throw IOException("Không tạo được thư mục đích: $parent")
        }
        if (isDir) {
            if (!destFile.exists() && !destFile.mkdirs() && !destFile.exists()) {
                throw IOException("Không tạo được thư mục nhận: $destFile")
            }
            return ExportedFile(destFile.name, cleanRel, destFile.absolutePath)
        }
        val tmpOut = File(parent, ".${destFile.name}.zcl.tmp")
        try {
            copyStreamedWithSync(partFile, tmpOut)
            if (!tmpOut.renameTo(destFile)) {
                throw IOException("Không đổi tên được tệp đích: $destFile")
            }
            return ExportedFile(destFile.name, cleanRel, destFile.absolutePath)
        } finally {
            if (tmpOut.exists()) {
                tmpOut.delete()
            }
        }
    }

    override fun cleanupOrphaned() {
        if (!targetDir.exists()) {
            return
        }
        targetDir.walkBottomUp().forEach { entry ->
            if (entry.isFile && entry.name.endsWith(".zcl.tmp")) {
                entry.delete()
            }
        }
    }

    private fun pickNonCollidingTarget(cleanRel: String): File {
        val initial = File(targetDir, cleanRel)
        if (!initial.exists()) {
            return initial
        }
        val parent = initial.parentFile ?: targetDir
        val name = initial.name
        val dot = name.lastIndexOf('.')
        val stem = if (dot > 0) name.substring(0, dot) else name
        val ext = if (dot > 0) name.substring(dot) else ""
        var counter = 1
        while (true) {
            val candidate = File(parent, "$stem ($counter)$ext")
            if (!candidate.exists()) {
                return candidate
            }
            counter += 1
        }
    }

    private fun copyStreamedWithSync(
        src: File,
        dst: File,
    ) {
        FileInputStream(src).use { input ->
            FileOutputStream(dst).use { output ->
                copyInputToOutput(input, output)
                output.flush()
                output.fd.sync()
            }
        }
    }
}

/** Xuất tệp vào `Download/ZCL Teleport/` qua `MediaStore.Downloads` kèm cờ `IS_PENDING`. */
class AndroidMediaStoreExporter(
    context: Context,
) : ReceiveExporter {
    private val appContext = context.applicationContext
    private val resolver = appContext.contentResolver

    override fun availableBytes(): Long =
        try {
            val stat = StatFs(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS).path)
            stat.availableBytes
        } catch (_: Exception) {
            SpaceChecker.UNKNOWN_FREE_BYTES
        }

    override fun exportFile(
        partFile: File,
        relPath: String,
        isDir: Boolean,
        mimeType: String?,
    ): ExportedFile {
        val cleanRel = Filenames.sanitizeRelPath(relPath)
        if (isDir) {
            ensureMediaStoreDirectory(resolver, cleanRel)
            return ExportedFile(cleanRel.substringAfterLast('/'), cleanRel, "$BASE_SUBDIR/$cleanRel")
        }
        val displayName = cleanRel.substringAfterLast('/')
        val subFolder = cleanRel.substringBeforeLast('/', "")
        val relDir =
            if (subFolder.isEmpty()) {
                "${Environment.DIRECTORY_DOWNLOADS}/$BASE_SUBDIR"
            } else {
                "${Environment.DIRECTORY_DOWNLOADS}/$BASE_SUBDIR/$subFolder"
            }
        val resolvedMime = mimeType?.takeIf { it.isNotBlank() } ?: guessMimeType(displayName)
        val values =
            ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, displayName)
                put(MediaStore.MediaColumns.RELATIVE_PATH, relDir)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
                if (resolvedMime != null) {
                    put(MediaStore.MediaColumns.MIME_TYPE, resolvedMime)
                }
            }
        val insertedUri =
            resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IOException("MediaStore từ chối tạo mục tải xuống cho $displayName")
        try {
            copyPartToUri(partFile, insertedUri)
            val clearPending = ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }
            resolver.update(insertedUri, clearPending, null, null)
            val actualName = queryActualDisplayName(resolver, insertedUri) ?: displayName
            return ExportedFile(actualName, cleanRel, insertedUri.toString())
        } catch (e: Exception) {
            runCatching { resolver.delete(insertedUri, null, null) }
            throw e
        }
    }

    override fun cleanupOrphaned() {
        val projection = arrayOf(MediaStore.MediaColumns._ID)
        val selection = "${MediaStore.MediaColumns.IS_PENDING} = ? AND ${MediaStore.MediaColumns.RELATIVE_PATH} LIKE ?"
        val args = arrayOf("1", "${Environment.DIRECTORY_DOWNLOADS}/$BASE_SUBDIR%")
        runCatching {
            val cursor =
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                    val queryArgs =
                        Bundle().apply {
                            putInt(MediaStore.QUERY_ARG_MATCH_PENDING, MediaStore.MATCH_INCLUDE)
                            putString(ContentResolver.QUERY_ARG_SQL_SELECTION, selection)
                            putStringArray(ContentResolver.QUERY_ARG_SQL_SELECTION_ARGS, args)
                        }
                    resolver.query(MediaStore.Downloads.EXTERNAL_CONTENT_URI, projection, queryArgs, null)
                } else {
                    @Suppress("DEPRECATION")
                    val pendingUri = MediaStore.setIncludePending(MediaStore.Downloads.EXTERNAL_CONTENT_URI)
                    resolver.query(pendingUri, projection, selection, args, null)
                }
            cursor?.use { c ->
                val idCol = c.getColumnIndexOrThrow(MediaStore.MediaColumns._ID)
                while (c.moveToNext()) {
                    val rowUri =
                        ContentUris.withAppendedId(
                            MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                            c.getLong(idCol),
                        )
                    resolver.delete(rowUri, null, null)
                }
            }
        }
    }

    private fun copyPartToUri(
        partFile: File,
        targetUri: Uri,
    ) {
        if (writeFileViaDescriptor(resolver, partFile, targetUri)) {
            return
        }
        val out =
            resolver.openOutputStream(targetUri)
                ?: throw IOException("Không mở được luồng ghi MediaStore: $targetUri")
        copyFileToOutputStream(partFile, out)
    }

    companion object {
        const val BASE_SUBDIR: String = "ZCL Teleport"
    }
}

/** Xuất tệp vào thư mục SAF (`ACTION_OPEN_DOCUMENT_TREE`) người dùng đã chọn. */
class AndroidSafTreeExporter(
    context: Context,
    private val treeUri: Uri,
) : ReceiveExporter {
    private val appContext = context.applicationContext
    private val resolver = appContext.contentResolver
    private val dirCache = ConcurrentHashMap<String, Uri>()

    override val sharesStagingVolume: Boolean
        get() =
            runCatching {
                DocumentsContract.getTreeDocumentId(treeUri).startsWith(PRIMARY_VOLUME_PREFIX)
            }.getOrDefault(false)

    override fun availableBytes(): Long =
        try {
            val treeDocId = DocumentsContract.getTreeDocumentId(treeUri)
            val rootUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, treeDocId)
            resolver.openFileDescriptor(rootUri, "r")?.use { pfd ->
                val stat = Os.fstatvfs(pfd.fileDescriptor)
                stat.f_bavail * stat.f_frsize
            } ?: fallbackSafAvailableBytes()
        } catch (_: Exception) {
            fallbackSafAvailableBytes()
        }

    private fun fallbackSafAvailableBytes(): Long {
        val treeDocId = runCatching { DocumentsContract.getTreeDocumentId(treeUri) }.getOrNull()
        if (treeDocId != null && treeDocId.startsWith(PRIMARY_VOLUME_PREFIX)) {
            return statFsAvailableBytes(Environment.getExternalStorageDirectory().path)
                ?: SpaceChecker.UNKNOWN_FREE_BYTES
        }
        val volumeId = treeDocId?.substringBefore(VOLUME_SEPARATOR)?.takeIf { it.isNotBlank() }
        if (volumeId != null) {
            resolveVolumePath(volumeId)?.let { volumePath ->
                statFsAvailableBytes(volumePath)?.let { return it }
            }
        }
        return SpaceChecker.UNKNOWN_FREE_BYTES
    }

    private fun resolveVolumePath(volumeId: String): String? {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val sm = appContext.getSystemService(Context.STORAGE_SERVICE) as? StorageManager
            val matchedDir =
                sm?.storageVolumes
                    ?.firstOrNull { it.uuid?.equals(volumeId, ignoreCase = true) == true }
                    ?.directory
            if (matchedDir != null) {
                return matchedDir.path
            }
        }
        val marker = "/$volumeId/"
        val externalDirs = runCatching { appContext.getExternalFilesDirs(null) }.getOrNull().orEmpty()
        for (dir in externalDirs) {
            val path = dir?.absolutePath ?: continue
            val idx = path.indexOf(marker, ignoreCase = true)
            if (idx >= 0) {
                return path.substring(0, idx + marker.length - 1)
            }
        }
        return null
    }

    private fun statFsAvailableBytes(path: String): Long? = runCatching { StatFs(path).availableBytes }.getOrNull()

    override fun exportFile(
        partFile: File,
        relPath: String,
        isDir: Boolean,
        mimeType: String?,
    ): ExportedFile {
        val cleanRel = Filenames.sanitizeRelPath(relPath)
        val segments = cleanRel.split('/').filter { it.isNotEmpty() }
        val treeDocId = DocumentsContract.getTreeDocumentId(treeUri)
        val rootDocUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, treeDocId)
        val dirSegments = if (isDir) segments else segments.dropLast(1)
        var parentDocUri = resolveTargetParentUri(rootDocUri, dirSegments)
        if (isDir) {
            return ExportedFile(segments.lastOrNull() ?: "folder", cleanRel, parentDocUri.toString())
        }
        val fileName = segments.lastOrNull() ?: Filenames.FALLBACK_NAME
        val targetMime = mimeType?.takeIf { it.isNotBlank() } ?: guessMimeType(fileName) ?: DEFAULT_MIME_TYPE
        var created = DocumentsContract.createDocument(resolver, parentDocUri, targetMime, fileName)
        if (created == null && dirSegments.isNotEmpty()) {
            invalidateDirCache(dirSegments)
            parentDocUri = resolveTargetParentUri(rootDocUri, dirSegments)
            created = DocumentsContract.createDocument(resolver, parentDocUri, targetMime, fileName)
        }
        val docUri = created ?: throw IOException("SAF không tạo được tệp đích $fileName")
        try {
            if (!writeFileViaDescriptor(resolver, partFile, docUri)) {
                val out =
                    resolver.openOutputStream(docUri)
                        ?: throw IOException("Không mở được luồng ghi SAF: $docUri")
                copyFileToOutputStream(partFile, out)
            }
            val actualName = queryActualDisplayName(resolver, docUri) ?: fileName
            return ExportedFile(actualName, cleanRel, docUri.toString())
        } catch (e: Exception) {
            runCatching { DocumentsContract.deleteDocument(resolver, docUri) }
            throw e
        }
    }

    private fun resolveTargetParentUri(
        rootUri: Uri,
        dirSegments: List<String>,
    ): Uri {
        var parentDocUri = rootUri
        var currentKey = ""
        for (dirName in dirSegments) {
            currentKey = if (currentKey.isEmpty()) dirName else "$currentKey/$dirName"
            val cached = dirCache[currentKey]
            parentDocUri =
                if (cached != null) {
                    cached
                } else {
                    findOrCreateDir(parentDocUri, dirName).also { dirCache[currentKey] = it }
                }
        }
        return parentDocUri
    }

    private fun invalidateDirCache(dirSegments: List<String>) {
        var currentKey = ""
        for (dirName in dirSegments) {
            currentKey = if (currentKey.isEmpty()) dirName else "$currentKey/$dirName"
            dirCache.remove(currentKey)
        }
    }

    private fun findOrCreateDir(
        parentDocUri: Uri,
        dirName: String,
    ): Uri {
        val childrenUri =
            DocumentsContract.buildChildDocumentsUriUsingTree(
                treeUri,
                DocumentsContract.getDocumentId(parentDocUri),
            )
        val proj =
            arrayOf(
                DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                DocumentsContract.Document.COLUMN_MIME_TYPE,
            )
        resolver.query(childrenUri, proj, null, null, null)?.use { cursor ->
            while (cursor.moveToNext()) {
                val id = cursor.getString(0)
                val name = cursor.getString(1)
                val mime = cursor.getString(2)
                if (name == dirName && mime == DocumentsContract.Document.MIME_TYPE_DIR) {
                    return DocumentsContract.buildDocumentUriUsingTree(treeUri, id)
                }
            }
        }
        return DocumentsContract.createDocument(
            resolver,
            parentDocUri,
            DocumentsContract.Document.MIME_TYPE_DIR,
            dirName,
        ) ?: throw IOException("SAF không tạo được thư mục $dirName")
    }

    companion object {
        private const val PRIMARY_VOLUME_PREFIX = "primary:"
        private const val VOLUME_SEPARATOR = ':'
        private const val DEFAULT_MIME_TYPE = "application/octet-stream"
    }
}

private val FALLBACK_MIME_TYPES: Map<String, String> =
    mapOf(
        "apk" to "application/vnd.android.package-archive",
        "csv" to "text/csv",
        "doc" to "application/msword",
        "docx" to "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "gif" to "image/gif",
        "gz" to "application/gzip",
        "html" to "text/html",
        "jpeg" to "image/jpeg",
        "jpg" to "image/jpeg",
        "json" to "application/json",
        "md" to "text/markdown",
        "mp3" to "audio/mpeg",
        "mp4" to "video/mp4",
        "pdf" to "application/pdf",
        "png" to "image/png",
        "ppt" to "application/vnd.ms-powerpoint",
        "pptx" to "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "7z" to "application/x-7z-compressed",
        "tar" to "application/x-tar",
        "txt" to "text/plain",
        "wav" to "audio/wav",
        "webp" to "image/webp",
        "xls" to "application/vnd.ms-excel",
        "xlsx" to "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xml" to "application/xml",
        "zip" to "application/zip",
    )

/** Suy đoán MIME type từ đuôi tệp để tránh SAF Provider tự gắn `.bin` khi tạo tài liệu mới. */
fun guessMimeType(fileName: String): String? {
    val cleanName = fileName.substringAfterLast('/')
    val dotIdx = cleanName.lastIndexOf('.')
    if (dotIdx <= 0 || dotIdx == cleanName.lastIndex) {
        return null
    }
    val ext = cleanName.substring(dotIdx + 1).lowercase()
    if (!ext.all { it.isLetterOrDigit() }) {
        return null
    }
    val systemMime =
        runCatching {
            MimeTypeMap.getSingleton()?.getMimeTypeFromExtension(ext)
        }.getOrNull()
    return systemMime?.takeIf { it.isNotBlank() } ?: FALLBACK_MIME_TYPES[ext]
}

private fun queryActualDisplayName(
    resolver: ContentResolver,
    uri: Uri,
): String? =
    runCatching {
        resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (!cursor.moveToFirst()) {
                return@use null
            }
            val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (idx >= 0 && !cursor.isNull(idx)) cursor.getString(idx)?.takeIf(String::isNotBlank) else null
        }
    }.getOrNull()

private const val STREAM_COPY_BUFFER_SIZE = 256 * 1024

/** Tạo thư mục rỗng trong `Downloads/ZCL Teleport/<cleanRel>` tương thích Scoped Storage Android 10–15. */
private fun ensureMediaStoreDirectory(
    resolver: ContentResolver,
    cleanRel: String,
) {
    val relDir = "${Environment.DIRECTORY_DOWNLOADS}/${AndroidMediaStoreExporter.BASE_SUBDIR}/$cleanRel"
    val values =
        ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, ".zcl_dir_init")
            put(MediaStore.MediaColumns.RELATIVE_PATH, relDir)
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
    runCatching {
        val placeholder = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values) ?: return
        resolver.delete(placeholder, null, null)
    }
}

/** Bộ mở bản nền Smart Delta cho Android, hỗ trợ đọc khối ngẫu nhiên qua `ContentResolver` (`content://`). */
class AndroidDeltaBasisOpener(
    context: Context,
) : DeltaBasisOpener {
    private val resolver: ContentResolver = context.applicationContext.contentResolver

    override fun open(location: String): DeltaBasisHandle? {
        if (!location.startsWith("content://")) {
            return LocalFileDeltaBasisOpener.open(location)
        }
        return runCatching {
            val uri = Uri.parse(location)
            val pfd = resolver.openFileDescriptor(uri, "r") ?: return null
            val stream = FileInputStream(pfd.fileDescriptor)
            val channel = stream.channel
            val totalSize =
                try {
                    channel.size()
                } catch (e: Exception) {
                    runCatching { stream.close() }
                    runCatching { pfd.close() }
                    throw e
                }
            object : DeltaBasisHandle {
                override val size: Long = totalSize

                override fun readExact(
                    offset: Long,
                    length: Int,
                ): ByteArray? {
                    if (offset < 0L || length <= 0 || offset + length > size) {
                        return null
                    }
                    return runCatching {
                        val buf = ByteArray(length)
                        val bb = ByteBuffer.wrap(buf)
                        var pos = offset
                        while (bb.hasRemaining()) {
                            val n = channel.read(bb, pos)
                            if (n <= 0) {
                                return null
                            }
                            pos += n.toLong()
                        }
                        buf
                    }.getOrNull()
                }

                override fun close() {
                    runCatching { channel.close() }
                    runCatching { stream.close() }
                    runCatching { pfd.close() }
                }
            }
        }.getOrNull()
    }
}

private fun tryKernelCopy(
    inFd: java.io.FileDescriptor,
    outFd: java.io.FileDescriptor,
): Boolean {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
        return false
    }
    return try {
        android.os.FileUtils.copy(inFd, outFd)
        true
    } catch (_: Throwable) {
        false
    }
}

private fun copyStreamWithFallback(
    input: FileInputStream,
    outFd: java.io.FileDescriptor,
) {
    if (tryKernelCopy(input.fd, outFd)) {
        return
    }
    // Reset vị trí đọc và cắt sạch đầu ra nếu kernel copy thất bại giữa chừng
    runCatching { input.channel.position(0L) }
    FileOutputStream(outFd).use { output ->
        runCatching {
            output.channel.truncate(0L)
            output.channel.position(0L)
        }
        copyInputToOutput(input, output)
        output.flush()
    }
}

private fun writeFileViaDescriptor(
    resolver: ContentResolver,
    src: File,
    targetUri: Uri,
): Boolean {
    val pfd = resolver.openFileDescriptor(targetUri, "w") ?: return false
    pfd.use { desc ->
        FileInputStream(src).use { input ->
            copyStreamWithFallback(input, desc.fileDescriptor)
            try {
                desc.fileDescriptor.sync()
            } catch (_: java.io.SyncFailedException) {
                // Một số SAF DocumentsProvider (SMB/SD ảo/cloud) không hỗ trợ fsync trên fd
            }
        }
    }
    return true
}

private fun copyFileToOutputStream(
    src: File,
    out: OutputStream,
) {
    out.use { output ->
        FileInputStream(src).use { input ->
            copyInputToOutput(input, output)
        }
        output.flush()
    }
}

private fun copyInputToOutput(
    input: InputStream,
    output: OutputStream,
) {
    val buf = ByteArray(STREAM_COPY_BUFFER_SIZE)
    while (true) {
        val n = input.read(buf)
        if (n < 0) {
            break
        }
        output.write(buf, 0, n)
    }
}
