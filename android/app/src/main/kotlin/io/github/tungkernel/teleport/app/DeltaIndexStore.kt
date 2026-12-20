package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Delta
import io.github.tungkernel.teleport.core.DeltaIndexEntry
import io.github.tungkernel.teleport.core.DeltaProbe
import io.github.tungkernel.teleport.core.toHexLower
import io.github.tungkernel.teleport.trust.AtomicFile
import java.io.Closeable
import java.io.File
import java.io.RandomAccessFile
import java.security.MessageDigest

/** Bộ đọc khối ngẫu nhiên từ bản nền Smart Delta (hỗ trợ cả tệp cục bộ lẫn URI `content://`). */
interface DeltaBasisHandle : Closeable {
    val size: Long

    fun readExact(
        offset: Long,
        length: Int,
    ): ByteArray?
}

/** Mở bản nền Smart Delta từ đường dẫn tệp hoặc URI `content://`. */
fun interface DeltaBasisOpener {
    fun open(location: String): DeltaBasisHandle?
}

/** Bộ mở mặc định dùng `RandomAccessFile` cho đường dẫn tệp cục bộ (JVM test & thư mục nội bộ). */
object LocalFileDeltaBasisOpener : DeltaBasisOpener {
    override fun open(location: String): DeltaBasisHandle? {
        if (location.startsWith("content://")) {
            return null
        }
        val file = File(location)
        if (!file.isFile || !file.canRead()) {
            return null
        }
        return runCatching {
            val raf = RandomAccessFile(file, "r")
            object : DeltaBasisHandle {
                override val size: Long = raf.length()

                override fun readExact(
                    offset: Long,
                    length: Int,
                ): ByteArray? {
                    if (offset < 0L || length <= 0 || offset + length > size) {
                        return null
                    }
                    return runCatching {
                        val buf = ByteArray(length)
                        raf.seek(offset)
                        raf.readFully(buf)
                        buf
                    }.getOrNull()
                }

                override fun close() {
                    raf.close()
                }
            }
        }.getOrNull()
    }
}

/** Bảng chỉ mục bản nền Smart Delta (`delta_index.json`) dùng lại các khối trùng khi nhận tệp cập nhật. */
class DeltaIndexStore(
    private val configDir: File,
    private val basisOpener: DeltaBasisOpener = LocalFileDeltaBasisOpener,
) {
    private val lock = Any()
    private val entries = LinkedHashMap<String, DeltaIndexEntry>()

    init {
        loadLocked()
    }

    fun record(
        name: String,
        relPath: String,
        localFile: File,
        merkleRoot: String = "",
    ) {
        if (!localFile.isFile) {
            return
        }
        recordLocation(
            name = name,
            relPath = relPath,
            location = localFile.absolutePath,
            size = localFile.length(),
            mtimeNs = (localFile.lastModified().coerceAtLeast(0L)) * NS_PER_MS,
            merkleRoot = merkleRoot,
        )
    }

    fun recordLocation(
        name: String,
        relPath: String,
        location: String,
        size: Long,
        mtimeNs: Long = 0L,
        merkleRoot: String = "",
    ) {
        if (location.isBlank() || size <= Blocks.BLOCK_SIZE.toLong()) {
            return
        }
        val key = Delta.deltaLookupKey(name, relPath)
        if (key.isEmpty()) {
            return
        }
        val entry =
            DeltaIndexEntry(
                key = key,
                path = location,
                size = size,
                mtimeNs = mtimeNs.coerceAtLeast(0L),
                merkleRoot = merkleRoot,
            )
        synchronized(lock) {
            entries.remove(key)
            entries[key] = entry
            while (entries.size > Delta.MAX_DELTA_INDEX_ENTRIES) {
                val oldest = entries.keys.firstOrNull() ?: break
                entries.remove(oldest)
            }
            saveLocked()
        }
    }

    fun lookupBasis(
        name: String,
        relPath: String,
    ): File? {
        val location = lookupBasisLocation(name, relPath) ?: return null
        if (location.startsWith("content://")) {
            return null
        }
        val candidate = File(location)
        return if (candidate.isFile && candidate.canRead()) candidate else null
    }

    fun lookupBasisLocation(
        name: String,
        relPath: String,
    ): String? {
        val key = Delta.deltaLookupKey(name, relPath)
        val entry = synchronized(lock) { entries[key] } ?: return null
        val readable =
            runCatching {
                basisOpener.open(entry.path)?.use { it.size > 0L } == true
            }.getOrDefault(false)
        return if (readable) entry.path else null
    }

    fun buildProbeForIndices(
        transferId: String,
        fileIndex: Int,
        seq: Long,
        basisFile: File,
        targetSize: Long,
        indices: List<Int>,
    ): DeltaProbe? =
        buildProbeForLocation(
            transferId = transferId,
            fileIndex = fileIndex,
            seq = seq,
            basisLocation = basisFile.absolutePath,
            targetSize = targetSize,
            indices = indices,
        )

    fun buildProbeForLocation(
        transferId: String,
        fileIndex: Int,
        seq: Long,
        basisLocation: String,
        targetSize: Long,
        indices: List<Int>,
    ): DeltaProbe? {
        if (indices.isEmpty()) {
            return null
        }
        val hashes = ArrayList<Pair<Int, String>>(indices.size)
        val md = MessageDigest.getInstance("SHA-256")
        val opened = basisOpener.open(basisLocation) ?: return null
        runCatching {
            opened.use { handle ->
                for (idx in indices) {
                    val expectedLen = Blocks.blockLength(targetSize, idx)
                    val offset = idx.toLong() * Blocks.BLOCK_SIZE.toLong()
                    val buf = handle.readExact(offset, expectedLen) ?: continue
                    hashes.add(idx to md.digest(buf).toHexLower())
                }
            }
        }.onFailure { return null }
        if (hashes.isEmpty()) {
            return null
        }
        return runCatching {
            DeltaProbe(transferId = transferId, fileIndex = fileIndex, seq = seq, hashes = hashes)
        }.getOrNull()
    }

    fun evaluateProbe(
        source: SendFileSource,
        probe: DeltaProbe,
    ): List<Int> {
        if (source.isDir || source.size <= 0L) {
            return emptyList()
        }
        val totalBlocks = Blocks.blockCount(source.size)
        val md = MessageDigest.getInstance("SHA-256")
        val matched = ArrayList<Int>()
        for ((idx, expectedHex) in probe.hashes) {
            val block =
                if (idx in 0 until totalBlocks) {
                    runCatching { source.readBlock(idx, Blocks.BLOCK_SIZE) }.getOrNull()
                } else {
                    null
                }
            if (block != null && md.digest(block).toHexLower() == expectedHex) {
                matched.add(idx)
            }
        }
        return matched
    }

    internal fun copyMatchedBlocks(
        basisFile: File,
        session: StagingFileSession,
        matched: List<Int>,
    ): Int = copyMatchedBlocksFromLocation(basisFile.absolutePath, session, matched)

    internal fun copyMatchedBlocksFromLocation(
        basisLocation: String,
        session: StagingFileSession,
        matched: List<Int>,
        flushAfter: Boolean = true,
    ): Int {
        if (matched.isEmpty()) {
            return 0
        }
        val opened = basisOpener.open(basisLocation) ?: return 0
        val md = MessageDigest.getInstance("SHA-256")
        var copied = 0
        runCatching {
            opened.use { handle ->
                for (idx in matched) {
                    if (copySingleMatchedBlock(handle, session, idx, md)) {
                        copied += 1
                    }
                }
            }
            if (flushAfter) {
                session.flushPendingSync()
            }
        }
        return copied
    }

    private fun copySingleMatchedBlock(
        handle: DeltaBasisHandle,
        session: StagingFileSession,
        idx: Int,
        md: MessageDigest,
    ): Boolean {
        if (idx !in 0 until session.blockCount || idx in session.bitfield) {
            return false
        }
        val expectedLen = Blocks.blockLength(session.fileSize, idx)
        val offset = idx.toLong() * Blocks.BLOCK_SIZE.toLong()
        val buf = handle.readExact(offset, expectedLen) ?: return false
        return session.writeVerifiedBlock(idx, buf, md.digest(buf))
    }

    private fun loadLocked() {
        val file = File(configDir, INDEX_FILE)
        if (!file.isFile) {
            return
        }
        val decoded = runCatching { Delta.decodeDeltaIndex(file.readBytes()) }.getOrDefault(emptyList())
        for (entry in decoded) {
            entries[entry.key] = entry
        }
    }

    private fun saveLocked() {
        runCatching {
            if (!configDir.exists()) {
                configDir.mkdirs()
            }
            val bytes = Delta.encodeDeltaIndex(entries.values.toList())
            AtomicFile.writeAtomic(File(configDir, INDEX_FILE), bytes)
        }
    }

    companion object {
        const val INDEX_FILE: String = "delta_index.json"
        private const val NS_PER_MS: Long = 1_000_000L
    }
}
