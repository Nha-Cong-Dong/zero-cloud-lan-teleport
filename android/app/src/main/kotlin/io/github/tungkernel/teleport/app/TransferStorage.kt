package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Bitfield
import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.Merkle
import io.github.tungkernel.teleport.core.MerkleStream
import io.github.tungkernel.teleport.core.ResumeState
import io.github.tungkernel.teleport.core.TransferConstants
import io.github.tungkernel.teleport.core.toHexLower
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.security.MessageDigest

/** Phiên đọc/ghi đĩa tuần tự cho một tệp đang nhận (`file_<idx>.part` và `file_<idx>.state`). */
internal class StagingFileSession(
    val transferDir: File,
    val transferId: String,
    val fileIndex: Int,
    val fileSize: Long,
    val relPath: String,
    val isDir: Boolean,
) {
    val partFile: File = File(transferDir, "file_$fileIndex.part")
    val stateFile: File = File(transferDir, "file_$fileIndex.state")
    val blockCount: Int = Blocks.blockCount(fileSize)
    private val useFastSmall: Boolean = blockCount <= 1

    var bitfield: Bitfield = Bitfield(blockCount)
        private set

    var leaves: ByteArray = ByteArray(blockCount * Blocks.DIGEST_SIZE)
        private set

    private var unsyncedCount: Int = 0
    private val pendingMarks = ArrayList<Pair<Int, ByteArray>>()
    private var partRaf: RandomAccessFile? = null
    private var stateFos: FileOutputStream? = null

    /** Nạp hoặc khởi tạo cặp `.part`/`.state`; bản ghi hỏng từ đầu trở đi sẽ đặt lại bitfield trống. */
    fun openOrResume() {
        if (isDir) {
            return
        }
        if (!transferDir.exists() && !transferDir.mkdirs() && !transferDir.exists()) {
            error("Không tạo được thư mục tạm: $transferDir")
        }
        if (useFastSmall) {
            resetCleanState()
            return
        }
        val canReplay = partFile.exists() && stateFile.exists() && stateFile.length() >= ResumeState.HEADER_SIZE
        if (canReplay && tryReplayExistingState()) {
            partRaf = RandomAccessFile(partFile, "rw")
            return
        }
        resetCleanState()
    }

    /** Ghi một khối hợp lệ vào đúng vị trí trong `.part`; đánh dấu bền sau mỗi [SYNC_EVERY] khối. */
    fun writeVerifiedBlock(
        blockIndex: Int,
        payload: ByteArray,
        digest: ByteArray,
    ): Boolean {
        if (blockIndex !in 0 until blockCount || blockIndex in bitfield) {
            return false
        }
        val raf = partRaf ?: error("StagingFileSession chưa được mở")
        raf.seek(blockIndex.toLong() * Blocks.BLOCK_SIZE.toLong())
        raf.write(payload)
        digest.copyInto(leaves, destinationOffset = blockIndex * Blocks.DIGEST_SIZE)
        bitfield.set(blockIndex)
        pendingMarks.add(blockIndex to digest.copyOf())
        unsyncedCount += 1
        if (unsyncedCount >= TransferConstants.SYNC_EVERY) {
            flushPendingSync()
        }
        return true
    }

    /** Ép `fsync` mọi khối `.part` đang chờ rồi nối bản ghi `MARK` vào `.state`. */
    fun flushPendingSync() {
        if (pendingMarks.isEmpty()) {
            return
        }
        partRaf?.fd?.sync()
        if (!useFastSmall) {
            val markRecord = ResumeState.encodeMark(pendingMarks)
            appendToStateFile(markRecord)
        }
        pendingMarks.clear()
        unsyncedCount = 0
    }

    /**
     * Đọc lại toàn bộ `.part` từ đĩa để phát hiện mọi sai lệch (kể cả sửa 1 byte trên đĩa).
     *
     * Trả về danh sách chỉ số khối bị hỏng, hoặc danh sách rỗng nếu tất cả khối và [expectedMerkleRootHex] khớp.
     */
    fun verifyOnDisk(expectedMerkleRootHex: String): DiskVerifyOutcome {
        if (isDir || blockCount == 0) {
            val expected = Merkle.EMPTY_ROOT.toHexLower()
            return if (expected == expectedMerkleRootHex) {
                DiskVerifyOutcome.Valid
            } else {
                DiskVerifyOutcome.RootMismatch
            }
        }
        flushPendingSync()
        val raf = partRaf ?: RandomAccessFile(partFile, "rw").also { partRaf = it }
        if (raf.length() != fileSize) {
            raf.setLength(fileSize)
            raf.fd.sync()
        }
        val badBlocks = ArrayList<Int>()
        val stream = MerkleStream()
        val md = MessageDigest.getInstance("SHA-256")
        val buf = ByteArray(minOf(fileSize, Blocks.BLOCK_SIZE.toLong()).toInt())
        for (i in 0 until blockCount) {
            val len = Blocks.blockLength(fileSize, i)
            raf.seek(i.toLong() * Blocks.BLOCK_SIZE.toLong())
            raf.readFully(buf, 0, len)
            md.update(buf, 0, len)
            val actualDigest = md.digest()
            val expectedOff = i * Blocks.DIGEST_SIZE
            if (!digestMatchesAt(actualDigest, leaves, expectedOff)) {
                badBlocks.add(i)
            }
            stream.feed(actualDigest)
        }
        if (badBlocks.isNotEmpty()) {
            clearBlocks(badBlocks)
            return DiskVerifyOutcome.BadBlocks(badBlocks)
        }
        val rootHex = stream.root().toHexLower()
        return if (rootHex == expectedMerkleRootHex) {
            DiskVerifyOutcome.Valid
        } else {
            clearAllBlocks()
            DiskVerifyOutcome.RootMismatch
        }
    }

    fun clearBlocks(indices: List<Int>) {
        if (indices.isEmpty()) {
            return
        }
        for (idx in indices) {
            bitfield.clear(idx)
        }
        if (!useFastSmall) {
            appendToStateFile(ResumeState.encodeClear(indices))
        }
    }

    fun clearAllBlocks() {
        bitfield = Bitfield(blockCount)
        leaves = ByteArray(blockCount * Blocks.DIGEST_SIZE)
        if (!useFastSmall) {
            appendToStateFile(ResumeState.encodeClearAll())
        }
    }

    fun closeHandles() {
        runCatching { partRaf?.close() }
        partRaf = null
        closeStateFos()
    }

    private fun closeStateFos() {
        runCatching { stateFos?.close() }
        stateFos = null
    }

    fun deleteTempFiles() {
        closeHandles()
        runCatching { if (partFile.exists()) partFile.delete() }
        runCatching { if (stateFile.exists()) stateFile.delete() }
    }

    private fun tryReplayExistingState(): Boolean =
        try {
            val header = readHeaderBytes()
            if (!ResumeState.checkHeader(header, transferId, fileIndex, fileSize)) {
                false
            } else {
                val totalBytes = stateFile.length()
                val replayed =
                    FileInputStream(stateFile).buffered().use { buffered ->
                        ResumeState.replay(buffered, blockCount)
                    }
                bitfield = replayed.bitfield
                leaves = replayed.leaves
                truncateCorruptTailIfNeeded(totalBytes, replayed.goodEnd.toLong())
                true
            }
        } catch (_: Exception) {
            false
        }

    private fun readHeaderBytes(): ByteArray {
        val header = ByteArray(ResumeState.HEADER_SIZE)
        FileInputStream(stateFile).use { fis ->
            var read = 0
            while (read < header.size) {
                val n = fis.read(header, read, header.size - read)
                if (n < 0) {
                    break
                }
                read += n
            }
        }
        return header
    }

    private fun truncateCorruptTailIfNeeded(
        totalBytes: Long,
        goodEnd: Long,
    ) {
        if (goodEnd >= totalBytes) {
            return
        }
        RandomAccessFile(stateFile, "rw").use { sRaf ->
            sRaf.setLength(goodEnd)
            sRaf.fd.sync()
        }
    }

    private fun resetCleanState() {
        closeHandles()
        if (partFile.exists()) {
            partFile.delete()
        }
        if (useFastSmall) {
            if (stateFile.exists()) {
                stateFile.delete()
            }
            partRaf = RandomAccessFile(partFile, "rw")
        } else {
            val header = ResumeState.encodeHeader(transferId, fileIndex, fileSize)
            FileOutputStream(stateFile, false).use { fos ->
                fos.write(header)
                fos.flush()
                fos.fd.sync()
            }
            partRaf =
                RandomAccessFile(partFile, "rw").also { raf ->
                    raf.setLength(fileSize)
                    raf.fd.sync()
                }
        }
        bitfield = Bitfield(blockCount)
        leaves = ByteArray(blockCount * Blocks.DIGEST_SIZE)
    }

    private fun appendToStateFile(record: ByteArray) {
        val fos = stateFos ?: FileOutputStream(stateFile, true).also { stateFos = it }
        fos.write(record)
        fos.flush()
        fos.fd.sync()
        maybeCompactStateFile()
    }

    private fun maybeCompactStateFile() {
        val compactSize = ResumeState.compactLengthFor(bitfield.count(), null, null)
        val threshold = maxOf(COMPACT_MIN_BYTES, compactSize * 2L)
        if (stateFile.length() < threshold) {
            return
        }
        closeStateFos()
        val tmpFile = File(transferDir, "file_$fileIndex.state.tmp")
        val header = ResumeState.encodeHeader(transferId, fileIndex, fileSize)
        FileOutputStream(tmpFile, false).use { fos ->
            fos.write(header)
            for (rec in ResumeState.compactRecords(bitfield, leaves)) {
                fos.write(rec)
            }
            fos.flush()
            fos.fd.sync()
        }
        if (!tmpFile.renameTo(stateFile)) {
            if (stateFile.delete() && !tmpFile.renameTo(stateFile)) {
                tmpFile.delete()
            }
        }
    }

    companion object {
        private const val COMPACT_MIN_BYTES = 64L * 1024L
    }
}

internal sealed interface DiskVerifyOutcome {
    data object Valid : DiskVerifyOutcome

    data class BadBlocks(val indices: List<Int>) : DiskVerifyOutcome

    data object RootMismatch : DiskVerifyOutcome
}

/** Quét thư mục tạm khi khởi động: giữ lượt truyền dở hợp lệ mới nhất mỗi peer/chiều, dọn rác cũ/hết hạn. */
internal fun scanResumableTransfers(
    stagingRoot: File,
    trustedDeviceIds: Set<String>,
    nowMs: Long = System.currentTimeMillis(),
    retentionMs: Long = TransferManifestStore.RESUME_TTL_MS,
): List<PendingTransferManifest> {
    if (!stagingRoot.exists()) {
        return emptyList()
    }
    val children = stagingRoot.listFiles() ?: return emptyList()
    val keptByPeer = LinkedHashMap<Pair<String, Direction>, Pair<File, PendingTransferManifest>>()
    for (child in children) {
        if (child.isDirectory) {
            processStagingChild(child, trustedDeviceIds, nowMs, retentionMs, keptByPeer)
        }
    }
    return keptByPeer.values.map { it.second }
}

private fun processStagingChild(
    child: File,
    trustedDeviceIds: Set<String>,
    nowMs: Long,
    retentionMs: Long,
    keptByPeer: MutableMap<Pair<String, Direction>, Pair<File, PendingTransferManifest>>,
) {
    val manifest = loadValidManifest(child, trustedDeviceIds, nowMs, retentionMs)
    if (manifest == null) {
        child.deleteRecursively()
        return
    }
    val key = manifest.peerDeviceId to manifest.direction
    val existing = keptByPeer[key]
    if (existing == null || manifest.updatedAtMs > existing.second.updatedAtMs) {
        existing?.first?.deleteRecursively()
        keptByPeer[key] = child to manifest
    } else {
        child.deleteRecursively()
    }
}

private fun loadValidManifest(
    dir: File,
    trustedDeviceIds: Set<String>,
    nowMs: Long,
    retentionMs: Long,
): PendingTransferManifest? {
    val manifest = TransferManifestStore.load(dir) ?: return null
    val withinTtl =
        nowMs - manifest.updatedAtMs <= retentionMs &&
            manifest.updatedAtMs <= nowMs + TransferManifestStore.FUTURE_SKEW_MS
    val matchesPeer = manifest.transferId == dir.name && manifest.peerDeviceId in trustedDeviceIds
    return manifest.takeIf { withinTtl && matchesPeer }
}

/** Tính tổng dung lượng (byte) các tệp tạm đang nằm trong thư mục staging. */
internal fun stagingDirectoryBytes(stagingRoot: File): Long {
    if (!stagingRoot.exists()) {
        return 0L
    }
    return runCatching {
        stagingRoot.walkTopDown().filter { it.isFile }.sumOf { it.length() }
    }.getOrDefault(0L)
}

private fun digestMatchesAt(
    actual: ByteArray,
    leaves: ByteArray,
    offset: Int,
): Boolean {
    if (actual.size != Blocks.DIGEST_SIZE || offset + Blocks.DIGEST_SIZE > leaves.size) {
        return false
    }
    for (i in 0 until Blocks.DIGEST_SIZE) {
        if (actual[i] != leaves[offset + i]) {
            return false
        }
    }
    return true
}

/** Dọn dẹp thư mục tạm `.part`/`.state` còn sót từ phiên chạy trước bị tắt đột ngột. */
internal fun cleanupStaleTransferDirs(stagingRoot: File) {
    if (!stagingRoot.exists()) {
        return
    }
    val children = stagingRoot.listFiles() ?: return
    for (child in children) {
        if (child.isDirectory) {
            child.deleteRecursively()
        }
    }
}
