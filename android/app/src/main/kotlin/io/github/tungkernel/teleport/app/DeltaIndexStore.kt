package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Delta
import io.github.tungkernel.teleport.core.DeltaIndexEntry
import io.github.tungkernel.teleport.core.DeltaProbe
import io.github.tungkernel.teleport.core.toHexLower
import io.github.tungkernel.teleport.trust.AtomicFile
import java.io.File
import java.io.RandomAccessFile
import java.security.MessageDigest

/** Bảng chỉ mục bản nền Smart Delta (`delta_index.json`) dùng lại các khối trùng khi nhận tệp cập nhật. */
class DeltaIndexStore(
    private val configDir: File,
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
        val key = Delta.deltaLookupKey(name, relPath)
        if (key.isEmpty()) {
            return
        }
        val entry =
            runCatching {
                DeltaIndexEntry(
                    key = key,
                    path = localFile.absolutePath,
                    size = localFile.length(),
                    mtimeNs = (localFile.lastModified().coerceAtLeast(0L)) * NS_PER_MS,
                    merkleRoot = merkleRoot,
                )
            }.getOrNull() ?: return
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
        val key = Delta.deltaLookupKey(name, relPath)
        val entry = synchronized(lock) { entries[key] } ?: return null
        val candidate = File(entry.path)
        return if (candidate.isFile && candidate.canRead()) candidate else null
    }

    fun buildProbeForIndices(
        transferId: String,
        fileIndex: Int,
        seq: Long,
        basisFile: File,
        targetSize: Long,
        indices: List<Int>,
    ): DeltaProbe? {
        if (indices.isEmpty() || !basisFile.isFile) {
            return null
        }
        val basisSize = basisFile.length()
        val hashes = ArrayList<Pair<Int, String>>(indices.size)
        val md = MessageDigest.getInstance("SHA-256")
        runCatching {
            RandomAccessFile(basisFile, "r").use { raf ->
                for (idx in indices) {
                    val expectedLen = Blocks.blockLength(targetSize, idx)
                    val offset = idx.toLong() * Blocks.BLOCK_SIZE.toLong()
                    if (offset + expectedLen > basisSize) {
                        continue
                    }
                    val buf = ByteArray(expectedLen)
                    raf.seek(offset)
                    raf.readFully(buf)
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
    ): Int {
        if (matched.isEmpty() || !basisFile.isFile) {
            return 0
        }
        val basisSize = basisFile.length()
        val md = MessageDigest.getInstance("SHA-256")
        var copied = 0
        runCatching {
            RandomAccessFile(basisFile, "r").use { raf ->
                for (idx in matched) {
                    if (copySingleMatchedBlock(raf, basisSize, session, idx, md)) {
                        copied += 1
                    }
                }
            }
            session.flushPendingSync()
        }
        return copied
    }

    private fun copySingleMatchedBlock(
        raf: RandomAccessFile,
        basisSize: Long,
        session: StagingFileSession,
        idx: Int,
        md: MessageDigest,
    ): Boolean {
        if (idx !in 0 until session.blockCount || idx in session.bitfield) {
            return false
        }
        val expectedLen = Blocks.blockLength(session.fileSize, idx)
        val offset = idx.toLong() * Blocks.BLOCK_SIZE.toLong()
        if (offset + expectedLen > basisSize) {
            return false
        }
        val buf = ByteArray(expectedLen)
        raf.seek(offset)
        raf.readFully(buf)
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
