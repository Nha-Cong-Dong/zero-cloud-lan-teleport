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
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.system.Os
import io.github.tungkernel.teleport.core.Blocks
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

/** Nguồn dữ liệu tệp phía gửi đọc trực tiếp từng khối 1 MiB, không sao chép ra bộ nhớ đệm. */
interface SendFileSource : Closeable {
    val name: String
    val relPath: String
    val size: Long
    val mtimeSec: Long
    val isDir: Boolean

    fun readBlock(
        blockIndex: Int,
        blockSize: Int = Blocks.BLOCK_SIZE,
    ): ByteArray

    override fun close() = Unit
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
    override val mtimeSec: Long = (file.lastModified() / MILLIS_PER_SEC).coerceAtLeast(0L)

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

    override fun close() {
        synchronized(ioLock) {
            closeLocked()
        }
    }

    private fun closeLocked() {
        runCatching { openRaf?.close() }
        openRaf = null
    }

    companion object {
        private const val MILLIS_PER_SEC = 1_000L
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
    fun availableBytes(): Long

    fun exportFile(
        partFile: File,
        relPath: String,
        isDir: Boolean,
        mimeType: String? = null,
    ): ExportedFile

    fun cleanupOrphaned() = Unit
}

/** Kiểm tra chỗ trống tính cả hệ số dự phòng gấp đôi khi sao chép từ `filesDir` sang `MediaStore`/SAF. */
object SpaceChecker {
    const val SAFETY_MARGIN_BYTES: Long = 64L * 1024L * 1024L
    const val EXPORT_FACTOR: Long = 2L

    fun requiredBytesForReceive(promisedBytes: Long): Long {
        if (promisedBytes <= 0L) {
            return SAFETY_MARGIN_BYTES
        }
        val doubled =
            if (promisedBytes > Long.MAX_VALUE / EXPORT_FACTOR) {
                Long.MAX_VALUE
            } else {
                promisedBytes * EXPORT_FACTOR
            }
        return if (doubled > Long.MAX_VALUE - SAFETY_MARGIN_BYTES) {
            Long.MAX_VALUE
        } else {
            doubled + SAFETY_MARGIN_BYTES
        }
    }

    fun hasEnoughSpace(
        promisedBytes: Long,
        stagingFreeBytes: Long,
        exportFreeBytes: Long,
    ): Boolean {
        val neededTotal = requiredBytesForReceive(promisedBytes)
        return stagingFreeBytes >= neededTotal && exportFreeBytes >= promisedBytes + SAFETY_MARGIN_BYTES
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
            0L
        }

    override fun exportFile(
        partFile: File,
        relPath: String,
        isDir: Boolean,
        mimeType: String?,
    ): ExportedFile {
        val cleanRel = Filenames.sanitizeRelPath(relPath)
        if (isDir) {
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
        val values =
            ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, displayName)
                put(MediaStore.MediaColumns.RELATIVE_PATH, relDir)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
                if (!mimeType.isNullOrBlank()) {
                    put(MediaStore.MediaColumns.MIME_TYPE, mimeType)
                }
            }
        val insertedUri =
            resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IOException("MediaStore từ chối tạo mục tải xuống cho $displayName")
        try {
            copyPartToUri(partFile, insertedUri)
            val clearPending = ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }
            resolver.update(insertedUri, clearPending, null, null)
            return ExportedFile(displayName, cleanRel, insertedUri.toString())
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
    private val resolver = context.applicationContext.contentResolver

    override fun availableBytes(): Long =
        try {
            val treeDocId = DocumentsContract.getTreeDocumentId(treeUri)
            val rootUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, treeDocId)
            resolver.openFileDescriptor(rootUri, "r")?.use { pfd ->
                val stat = Os.fstatvfs(pfd.fileDescriptor)
                stat.f_bavail * stat.f_frsize
            } ?: fallbackExternalAvailableBytes()
        } catch (_: Exception) {
            fallbackExternalAvailableBytes()
        }

    private fun fallbackExternalAvailableBytes(): Long =
        runCatching {
            StatFs(Environment.getExternalStorageDirectory().path).availableBytes
        }.getOrElse {
            SpaceChecker.SAFETY_MARGIN_BYTES * SAF_FALLBACK_MULTIPLIER
        }

    override fun exportFile(
        partFile: File,
        relPath: String,
        isDir: Boolean,
        mimeType: String?,
    ): ExportedFile {
        val cleanRel = Filenames.sanitizeRelPath(relPath)
        val segments = cleanRel.split('/').filter { it.isNotEmpty() }
        val treeDocId = DocumentsContract.getTreeDocumentId(treeUri)
        var parentDocUri = DocumentsContract.buildDocumentUriUsingTree(treeUri, treeDocId)
        val dirSegments = if (isDir) segments else segments.dropLast(1)
        for (dirName in dirSegments) {
            parentDocUri = findOrCreateDir(parentDocUri, dirName)
        }
        if (isDir) {
            return ExportedFile(segments.lastOrNull() ?: "folder", cleanRel, parentDocUri.toString())
        }
        val fileName = segments.lastOrNull() ?: Filenames.FALLBACK_NAME
        val targetMime = mimeType ?: "application/octet-stream"
        val docUri =
            DocumentsContract.createDocument(resolver, parentDocUri, targetMime, fileName)
                ?: throw IOException("SAF không tạo được tệp đích $fileName")
        try {
            if (!writeFileViaDescriptor(resolver, partFile, docUri)) {
                val out =
                    resolver.openOutputStream(docUri)
                        ?: throw IOException("Không mở được luồng ghi SAF: $docUri")
                copyFileToOutputStream(partFile, out)
            }
            return ExportedFile(fileName, cleanRel, docUri.toString())
        } catch (e: Exception) {
            runCatching { DocumentsContract.deleteDocument(resolver, docUri) }
            throw e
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
        private const val SAF_FALLBACK_MULTIPLIER = 4L
    }
}

private const val STREAM_COPY_BUFFER_SIZE = 64 * 1024

private fun writeFileViaDescriptor(
    resolver: ContentResolver,
    src: File,
    targetUri: Uri,
): Boolean {
    val pfd = resolver.openFileDescriptor(targetUri, "w") ?: return false
    pfd.use { desc ->
        FileOutputStream(desc.fileDescriptor).use { output ->
            FileInputStream(src).use { input ->
                copyInputToOutput(input, output)
            }
            output.flush()
            desc.fileDescriptor.sync()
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
