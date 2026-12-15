package io.github.tungkernel.teleport.core

/**
 * Khung khối nhị phân trên kết nối dữ liệu và phép chia tệp thành khối 1 MiB.
 *
 * Đặc tả ở `docs/technical/protocol.md` mục 4.2.
 */
object Blocks {
    const val BLOCK_SIZE: Int = 1 shl 20
    const val BLOCK_TYPE: Int = 0x02
    const val SWARM_BLOCK_TYPE: Int = 0x03
    const val STREAM_BLOCK_TYPE: Int = 0x04
    const val BLOCK_HEADER_SIZE: Int = 41
    const val SWARM_BLOCK_HEADER_SIZE: Int = 45
    const val STREAM_BLOCK_HEADER_SIZE: Int = 45
    const val DIGEST_SIZE: Int = 32
    const val MAX_FILE_SIZE: Long = 1L shl 42
    const val MAX_BLOCKS: Int = (MAX_FILE_SIZE / BLOCK_SIZE).toInt()

    private const val U32_MAX: Long = 0xFFFF_FFFFL
    private const val BYTE_MASK: Int = 0xFF
    private const val BYTE_MASK_L: Long = 0xFFL
    private const val SHIFT_24 = 24
    private const val SHIFT_16 = 16
    private const val SHIFT_8 = 8
    private const val INDEX_OFFSET = 1
    private const val LENGTH_OFFSET = 5
    private const val HASH_OFFSET = 9
    private const val SWARM_INDEX_OFFSET = 5
    private const val SWARM_LENGTH_OFFSET = 9
    private const val SWARM_HASH_OFFSET = 13
    private const val LAST_U32_BYTE = 3
    private const val HEX_RADIX = 16

    /** Số khối của tệp [size] byte (`ceil(size / BLOCK_SIZE)`). */
    fun blockCount(size: Long): Int {
        require(size in 0L..MAX_FILE_SIZE) { "size phải trong 0..$MAX_FILE_SIZE" }
        if (size == 0L) {
            return 0
        }
        return ((size - 1L) / BLOCK_SIZE + 1L).toInt()
    }

    /** Độ dài khối [index] của tệp [size] byte. */
    fun blockLength(
        size: Long,
        index: Int,
    ): Int {
        val count = blockCount(size)
        require(index in 0 until count) { "index phải trong 0..${count - 1}" }
        val remaining = size - index.toLong() * BLOCK_SIZE
        return minOf(BLOCK_SIZE.toLong(), remaining).toInt()
    }

    /** Mã hóa header 41 byte của một khối dữ liệu. */
    fun packHeader(
        index: Long,
        length: Int,
        sha256: ByteArray,
    ): ByteArray {
        require(index in 0L..U32_MAX) { "index phải trong 0..2^32-1" }
        require(length in 1..BLOCK_SIZE) { "length phải trong 1..$BLOCK_SIZE" }
        require(sha256.size == DIGEST_SIZE) { "sha256 phải đúng $DIGEST_SIZE byte" }
        val out = ByteArray(BLOCK_HEADER_SIZE)
        out[0] = BLOCK_TYPE.toByte()
        writeU32(out, INDEX_OFFSET, index)
        writeU32(out, LENGTH_OFFSET, length.toLong())
        sha256.copyInto(out, destinationOffset = HASH_OFFSET)
        return out
    }

    /** Giải mã header 41 byte từ luồng dữ liệu. */
    fun parseHeader(data: ByteArray): BlockHeader {
        if (data.size != BLOCK_HEADER_SIZE) {
            throw BlockError("header khối phải dài đúng $BLOCK_HEADER_SIZE byte")
        }
        val blockType = data[0].toInt() and BYTE_MASK
        if (blockType != BLOCK_TYPE) {
            throw BlockError("type khối lạ: 0x${blockType.toString(HEX_RADIX).padStart(2, '0')}")
        }
        val index = readU32(data, INDEX_OFFSET)
        val lengthLong = readU32(data, LENGTH_OFFSET)
        if (lengthLong !in 1L..BLOCK_SIZE.toLong()) {
            throw BlockError("length phải trong 1..$BLOCK_SIZE")
        }
        val digest = data.copyOfRange(HASH_OFFSET, BLOCK_HEADER_SIZE)
        return BlockHeader(index = index, length = lengthLong.toInt(), sha256 = digest)
    }

    /** Kiểm tra [header] có khớp chỉ số khối và độ dài mong đợi của tệp [fileSize]. */
    fun checkBlock(
        header: BlockHeader,
        fileSize: Long,
    ) {
        val count = blockCount(fileSize)
        if (header.index !in 0L until count.toLong()) {
            throw BlockError("block_index ${header.index} ngoài phạm vi 0..${count - 1}")
        }
        val expected = blockLength(fileSize, header.index.toInt())
        if (header.length != expected) {
            throw BlockError("khối ${header.index} phải dài $expected byte, header ghi ${header.length}")
        }
    }

    /** Mã hóa header 45 byte của khung khối chuyền tay. */
    fun packSwarmHeader(
        fileIndex: Long,
        index: Long,
        length: Int,
        sha256: ByteArray,
    ): ByteArray {
        require(fileIndex in 0L..U32_MAX) { "fileIndex phải trong 0..2^32-1" }
        require(index in 0L..U32_MAX) { "index phải trong 0..2^32-1" }
        require(length in 1..BLOCK_SIZE) { "length phải trong 1..$BLOCK_SIZE" }
        require(sha256.size == DIGEST_SIZE) { "sha256 phải đúng $DIGEST_SIZE byte" }
        val out = ByteArray(SWARM_BLOCK_HEADER_SIZE)
        out[0] = SWARM_BLOCK_TYPE.toByte()
        writeU32(out, INDEX_OFFSET, fileIndex)
        writeU32(out, SWARM_INDEX_OFFSET, index)
        writeU32(out, SWARM_LENGTH_OFFSET, length.toLong())
        sha256.copyInto(out, destinationOffset = SWARM_HASH_OFFSET)
        return out
    }

    /** Giải mã header 45 byte của khung khối chuyền tay. */
    fun parseSwarmHeader(data: ByteArray): SwarmBlockHeader {
        if (data.size != SWARM_BLOCK_HEADER_SIZE) {
            throw BlockError("header khối chuyền tay phải dài đúng $SWARM_BLOCK_HEADER_SIZE byte")
        }
        val blockType = data[0].toInt() and BYTE_MASK
        if (blockType != SWARM_BLOCK_TYPE) {
            throw BlockError("type khối chuyền tay lạ: 0x${blockType.toString(HEX_RADIX).padStart(2, '0')}")
        }
        val fileIndex = readU32(data, INDEX_OFFSET)
        val index = readU32(data, SWARM_INDEX_OFFSET)
        val lengthLong = readU32(data, SWARM_LENGTH_OFFSET)
        if (lengthLong !in 1L..BLOCK_SIZE.toLong()) {
            throw BlockError("length phải trong 1..$BLOCK_SIZE")
        }
        val digest = data.copyOfRange(SWARM_HASH_OFFSET, SWARM_BLOCK_HEADER_SIZE)
        return SwarmBlockHeader(
            fileIndex = fileIndex,
            index = index,
            length = lengthLong.toInt(),
            sha256 = digest,
        )
    }

    /** Kiểm tra [header] khớp danh sách kích thước tệp của nhóm. */
    fun checkSwarmBlock(
        header: SwarmBlockHeader,
        fileSizes: List<Long>,
    ) {
        if (header.fileIndex !in 0L until fileSizes.size.toLong()) {
            throw BlockError("file_index ${header.fileIndex} ngoài phạm vi 0..${fileSizes.size - 1}")
        }
        val size = fileSizes[header.fileIndex.toInt()]
        val count = blockCount(size)
        if (header.index !in 0L until count.toLong()) {
            throw BlockError("block_index ${header.index} ngoài phạm vi 0..${count - 1}")
        }
        val expected = blockLength(size, header.index.toInt())
        if (header.length != expected) {
            throw BlockError("khối ${header.index} phải dài $expected byte, header ghi ${header.length}")
        }
    }

    /** Mã hóa header 45 byte của khung khối luồng bền vững `stream-v1` (type `0x04`). */
    fun packStreamHeader(
        fileIndex: Long,
        index: Long,
        length: Int,
        sha256: ByteArray,
    ): ByteArray {
        require(fileIndex in 0L..U32_MAX) { "fileIndex phải trong 0..2^32-1" }
        require(index in 0L..U32_MAX) { "index phải trong 0..2^32-1" }
        require(length in 1..BLOCK_SIZE) { "length phải trong 1..$BLOCK_SIZE" }
        require(sha256.size == DIGEST_SIZE) { "sha256 phải đúng $DIGEST_SIZE byte" }
        val out = ByteArray(STREAM_BLOCK_HEADER_SIZE)
        out[0] = STREAM_BLOCK_TYPE.toByte()
        writeU32(out, INDEX_OFFSET, fileIndex)
        writeU32(out, SWARM_INDEX_OFFSET, index)
        writeU32(out, SWARM_LENGTH_OFFSET, length.toLong())
        sha256.copyInto(out, destinationOffset = SWARM_HASH_OFFSET)
        return out
    }

    /** Giải mã header 45 byte của khung khối `stream-v1` (`0x04`). */
    fun parseStreamHeader(data: ByteArray): StreamBlockHeader {
        if (data.size != STREAM_BLOCK_HEADER_SIZE) {
            throw BlockError("header khối stream phải dài đúng $STREAM_BLOCK_HEADER_SIZE byte")
        }
        val blockType = data[0].toInt() and BYTE_MASK
        if (blockType != STREAM_BLOCK_TYPE) {
            throw BlockError("type khối stream lạ: 0x${blockType.toString(HEX_RADIX).padStart(2, '0')}")
        }
        val fileIndex = readU32(data, INDEX_OFFSET)
        val index = readU32(data, SWARM_INDEX_OFFSET)
        val lengthLong = readU32(data, SWARM_LENGTH_OFFSET)
        if (lengthLong !in 1L..BLOCK_SIZE.toLong()) {
            throw BlockError("length phải trong 1..$BLOCK_SIZE")
        }
        val digest = data.copyOfRange(SWARM_HASH_OFFSET, STREAM_BLOCK_HEADER_SIZE)
        return StreamBlockHeader(
            fileIndex = fileIndex,
            index = index,
            length = lengthLong.toInt(),
            sha256 = digest,
        )
    }

    /** Kiểm tra [header] khớp danh sách kích thước tệp của lượt truyền. */
    fun checkStreamBlock(
        header: StreamBlockHeader,
        fileSizes: List<Long>,
    ) {
        if (header.fileIndex !in 0L until fileSizes.size.toLong()) {
            throw BlockError("file_index ${header.fileIndex} ngoài phạm vi 0..${fileSizes.size - 1}")
        }
        val size = fileSizes[header.fileIndex.toInt()]
        val count = blockCount(size)
        if (header.index !in 0L until count.toLong()) {
            throw BlockError("block_index ${header.index} ngoài phạm vi 0..${count - 1}")
        }
        val expected = blockLength(size, header.index.toInt())
        if (header.length != expected) {
            throw BlockError("khối ${header.index} phải dài $expected byte, header ghi ${header.length}")
        }
    }

    private fun writeU32(
        out: ByteArray,
        offset: Int,
        value: Long,
    ) {
        out[offset] = ((value ushr SHIFT_24) and BYTE_MASK_L).toByte()
        out[offset + 1] = ((value ushr SHIFT_16) and BYTE_MASK_L).toByte()
        out[offset + 2] = ((value ushr SHIFT_8) and BYTE_MASK_L).toByte()
        out[offset + LAST_U32_BYTE] = (value and BYTE_MASK_L).toByte()
    }

    private fun readU32(
        data: ByteArray,
        offset: Int,
    ): Long {
        return ((data[offset].toLong() and BYTE_MASK_L) shl SHIFT_24) or
            ((data[offset + 1].toLong() and BYTE_MASK_L) shl SHIFT_16) or
            ((data[offset + 2].toLong() and BYTE_MASK_L) shl SHIFT_8) or
            (data[offset + LAST_U32_BYTE].toLong() and BYTE_MASK_L)
    }
}

/** Header khối chuẩn 41 byte đã giải mã. */
data class BlockHeader(
    val index: Long,
    val length: Int,
    val sha256: ByteArray,
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is BlockHeader) return false
        return index == other.index && length == other.length && sha256.contentEquals(other.sha256)
    }

    override fun hashCode(): Int {
        var result = index.hashCode()
        result = 31 * result + length
        result = 31 * result + sha256.contentHashCode()
        return result
    }
}

/** Header khối chuyền tay 45 byte đã giải mã. */
data class SwarmBlockHeader(
    val fileIndex: Long,
    val index: Long,
    val length: Int,
    val sha256: ByteArray,
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is SwarmBlockHeader) return false
        return fileIndex == other.fileIndex &&
            index == other.index &&
            length == other.length &&
            sha256.contentEquals(other.sha256)
    }

    override fun hashCode(): Int {
        var result = fileIndex.hashCode()
        result = 31 * result + index.hashCode()
        result = 31 * result + length
        result = 31 * result + sha256.contentHashCode()
        return result
    }
}

/** Header khối luồng bền vững `stream-v1` 45 byte đã giải mã. */
data class StreamBlockHeader(
    val fileIndex: Long,
    val index: Long,
    val length: Int,
    val sha256: ByteArray,
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is StreamBlockHeader) return false
        return fileIndex == other.fileIndex &&
            index == other.index &&
            length == other.length &&
            sha256.contentEquals(other.sha256)
    }

    override fun hashCode(): Int {
        var result = fileIndex.hashCode()
        result = 31 * result + index.hashCode()
        result = 31 * result + length
        result = 31 * result + sha256.contentHashCode()
        return result
    }
}

/** Lỗi header khung khối dữ liệu. */
class BlockError(message: String) : IllegalArgumentException(message)
