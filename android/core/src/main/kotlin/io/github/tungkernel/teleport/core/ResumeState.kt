package io.github.tungkernel.teleport.core

import java.io.ByteArrayInputStream
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.util.zip.CRC32

class StateError(message: String, cause: Throwable? = null) : IllegalArgumentException(message, cause)

data class ReplayResult(
    val bitfield: Bitfield,
    val leaves: ByteArray,
    val target: String?,
    val reserved: String?,
    val goodEnd: Int,
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is ReplayResult) return false
        return bitfield == other.bitfield &&
            leaves.contentEquals(other.leaves) &&
            target == other.target &&
            reserved == other.reserved &&
            goodEnd == other.goodEnd
    }

    override fun hashCode(): Int {
        var result = bitfield.hashCode()
        result = 31 * result + leaves.contentHashCode()
        result = 31 * result + (target?.hashCode() ?: 0)
        result = 31 * result + (reserved?.hashCode() ?: 0)
        result = 31 * result + goodEnd
        return result
    }
}

/** Mã hóa & đọc lại nhật ký `.state` phục vụ cơ chế nối lại tệp (sans-IO). */
object ResumeState {
    val STATE_MAGIC: ByteArray = "TPRS".toByteArray(Charsets.US_ASCII)
    const val STATE_VERSION: Int = 1
    const val HEADER_SIZE: Int = 41
    const val RECORD_MARK: Int = 0x01
    const val RECORD_CLEAR: Int = 0x02
    const val RECORD_CLEAR_ALL: Int = 0x03
    const val RECORD_TARGET: Int = 0x04
    const val RECORD_RESERVED: Int = 0x05
    const val MAX_RECORD_BLOCKS: Int = 0xFFFF
    const val COMPACT_MARK_BLOCKS: Int = 256
    const val MAX_NAME_RECORDS: Int = 1024

    private const val HEADER_BODY_SIZE = 37
    private const val HEADER_SIZE_OFFSET = 25
    private const val HEADER_BLOCK_SIZE_OFFSET = 33
    private const val RECORD_HEAD_SIZE = 3
    private const val RECORD_OVERHEAD = 7
    private const val CLEAR_ALL_SIZE = 5
    private const val MARK_ENTRY_SIZE = 36
    private const val U16_MAX = 0xFFFF
    private const val U32_SIZE = 4
    private const val U64_SIZE = 8
    private const val LAST_U32_BYTE = 3
    private const val BYTE_MASK = 0xFF
    private const val BYTE_MASK_L = 0xFFL
    private const val SHIFT_8 = 8
    private const val SHIFT_16 = 16
    private const val SHIFT_24 = 24
    private const val ZERO_DIGEST = 0.toByte()

    fun encodeHeader(
        transferId: String,
        fileIndex: Int,
        size: Long,
        blockSize: Int = Blocks.BLOCK_SIZE,
    ): ByteArray {
        try {
            MessageRules.validateTransferId(transferId)
        } catch (e: MessageError) {
            throw StateError(e.message ?: "transferId sai", e)
        }
        if (fileIndex !in 0 until MessageRules.MAX_OFFER_FILES) {
            throw StateError("fileIndex ngoài phạm vi")
        }
        if (size !in 0L..Blocks.MAX_FILE_SIZE) {
            throw StateError("size ngoài phạm vi")
        }
        if (blockSize <= 0) {
            throw StateError("blockSize phải > 0")
        }
        val buf = ByteBuffer.allocate(HEADER_SIZE)
        buf.put(STATE_MAGIC)
        buf.put(STATE_VERSION.toByte())
        buf.put(transferId.hexToBytesStrict(requireLowercase = true))
        buf.putInt(fileIndex)
        buf.putLong(size)
        buf.putInt(blockSize)
        val crc = crc32(buf.array(), 0, HEADER_BODY_SIZE)
        buf.putInt(crc.toInt())
        return buf.array()
    }

    fun checkHeader(
        data: ByteArray,
        transferId: String,
        fileIndex: Int,
        size: Long,
        blockSize: Int = Blocks.BLOCK_SIZE,
    ): Boolean {
        if (data.size < HEADER_SIZE) {
            return false
        }
        val expected = encodeHeader(transferId, fileIndex, size, blockSize)
        return data.copyOfRange(0, HEADER_SIZE).contentEquals(expected)
    }

    fun encodeMark(blocks: List<Pair<Int, ByteArray>>): ByteArray {
        if (blocks.isEmpty() || blocks.size > MAX_RECORD_BLOCKS) {
            throw StateError("MARK phải chứa 1..$MAX_RECORD_BLOCKS khối")
        }
        val body = ByteBuffer.allocate(blocks.size * MARK_ENTRY_SIZE)
        for ((index, digest) in blocks) {
            if (index !in 0 until Blocks.MAX_BLOCKS) {
                throw StateError("index ngoài phạm vi: $index")
            }
            if (digest.size != Blocks.DIGEST_SIZE) {
                throw StateError("sha256 phải đúng ${Blocks.DIGEST_SIZE} byte")
            }
            body.putInt(index)
            body.put(digest)
        }
        return wrapRecord(RECORD_MARK, blocks.size, body.array())
    }

    fun encodeClear(indices: List<Int>): ByteArray {
        if (indices.isEmpty() || indices.size > MAX_RECORD_BLOCKS) {
            throw StateError("CLEAR phải chứa 1..$MAX_RECORD_BLOCKS chỉ số")
        }
        val body = ByteBuffer.allocate(indices.size * U32_SIZE)
        for (index in indices) {
            if (index !in 0 until Blocks.MAX_BLOCKS) {
                throw StateError("index ngoài phạm vi: $index")
            }
            body.putInt(index)
        }
        return wrapRecord(RECORD_CLEAR, indices.size, body.array())
    }

    fun encodeClearAll(): ByteArray {
        val out = ByteArray(CLEAR_ALL_SIZE)
        out[0] = RECORD_CLEAR_ALL.toByte()
        val crc = crc32(out, 0, 1)
        ByteBuffer.wrap(out, 1, U32_SIZE).putInt(crc.toInt())
        return out
    }

    fun encodeTarget(name: String): ByteArray = encodeNameRecord(RECORD_TARGET, name)

    fun encodeReserved(name: String): ByteArray = encodeNameRecord(RECORD_RESERVED, name)

    /** Đọc lại nhật ký `.state` từ đầu tới bản ghi hỏng đầu tiên (bọc qua hàm đọc luồng). */
    fun replay(
        data: ByteArray,
        nBlocks: Int,
    ): ReplayResult = replay(ByteArrayInputStream(data), nBlocks)

    /** Đọc lại nhật ký `.state` theo từng bản ghi từ [input] để không giữ toàn bộ tệp trong RAM. */
    fun replay(
        input: InputStream,
        nBlocks: Int,
    ): ReplayResult {
        val header = ByteArray(HEADER_SIZE)
        if (!readExactOrEof(input, header, HEADER_SIZE)) {
            throw StateError("file .state ngắn hơn header")
        }
        validateReplayHeader(header, nBlocks)
        val state = ReplayContext(nBlocks, Bitfield(nBlocks), ByteArray(nBlocks * Blocks.DIGEST_SIZE))
        var pos = HEADER_SIZE
        val headBuf = ByteArray(RECORD_HEAD_SIZE)
        val clearAllTail = ByteArray(U32_SIZE)
        while (true) {
            val consumed = readAndApplyNextRecord(input, headBuf, clearAllTail, state)
            if (consumed == 0) {
                break
            }
            pos += consumed
        }
        val validReserved = state.reserved?.takeIf { it == state.target }
        return ReplayResult(state.bits, state.leaves, state.target, validReserved, pos)
    }

    private fun readAndApplyNextRecord(
        input: InputStream,
        headBuf: ByteArray,
        clearAllTail: ByteArray,
        state: ReplayContext,
    ): Int {
        val first = input.read()
        if (first < 0) {
            return 0
        }
        val kind = first and BYTE_MASK
        if (kind == RECORD_CLEAR_ALL) {
            return readAndApplyClearAll(input, first, clearAllTail, state)
        }
        if (!readExactOrEof(input, headBuf, RECORD_HEAD_SIZE - 1, offset = 1)) {
            return 0
        }
        headBuf[0] = first.toByte()
        val count = ((headBuf[1].toInt() and BYTE_MASK) shl SHIFT_8) or (headBuf[2].toInt() and BYTE_MASK)
        val bodyLen = recordBodyLen(kind, count) ?: return 0
        val recLen = RECORD_OVERHEAD + bodyLen
        val rec = ByteArray(recLen)
        headBuf.copyInto(rec, destinationOffset = 0)
        if (!readExactOrEof(input, rec, bodyLen + U32_SIZE, offset = RECORD_HEAD_SIZE)) {
            return 0
        }
        if (!crcMatches(rec, 0, RECORD_HEAD_SIZE + bodyLen)) {
            return 0
        }
        return if (applyRecord(rec, RECORD_HEAD_SIZE, kind, count, bodyLen, state)) recLen else 0
    }

    private fun readAndApplyClearAll(
        input: InputStream,
        first: Int,
        clearAllTail: ByteArray,
        state: ReplayContext,
    ): Int {
        if (!readExactOrEof(input, clearAllTail, U32_SIZE)) {
            return 0
        }
        val rec = ByteArray(CLEAR_ALL_SIZE)
        rec[0] = first.toByte()
        clearAllTail.copyInto(rec, destinationOffset = 1)
        if (!crcMatches(rec, 0, 1)) {
            return 0
        }
        clearAll(state.bits, state.leaves)
        return CLEAR_ALL_SIZE
    }

    /** Tính kích thước (byte, gồm header) của bản `.state` sau khi gộp gọn. */
    fun compactLengthFor(
        marked: Int,
        target: String? = null,
        reserved: String? = null,
    ): Long {
        if (marked !in 0..Blocks.MAX_BLOCKS) {
            throw StateError("marked ngoài phạm vi")
        }
        var total = HEADER_SIZE.toLong()
        if (target != null) {
            val targetBytes = target.toByteArray(Charsets.UTF_8)
            if (targetBytes.size !in 1..Filenames.MAX_NAME_BYTES || Filenames.sanitizeFilename(target) != target) {
                throw StateError("target không hợp lệ")
            }
            total += RECORD_OVERHEAD.toLong() + targetBytes.size.toLong()
            if (reserved != null) {
                val resBytes = reserved.toByteArray(Charsets.UTF_8)
                if (resBytes.size !in 1..Filenames.MAX_NAME_BYTES || Filenames.sanitizeFilename(reserved) != reserved) {
                    throw StateError("reserved không hợp lệ")
                }
                if (reserved == target) {
                    total += RECORD_OVERHEAD.toLong() + resBytes.size.toLong()
                }
            }
        }
        var remaining = marked
        while (remaining > 0) {
            val chunk = minOf(remaining, COMPACT_MARK_BLOCKS)
            total += RECORD_OVERHEAD.toLong() + chunk.toLong() * MARK_ENTRY_SIZE.toLong()
            remaining -= chunk
        }
        return total
    }

    /** Sinh lần lượt các bản ghi đã gộp gọn để ghi tuần tự ra `.state` mới mà không dựng cả tệp trong RAM. */
    fun compactRecords(
        bits: Bitfield,
        leaves: ByteArray,
        target: String? = null,
        reserved: Boolean = false,
        maxMark: Int = COMPACT_MARK_BLOCKS,
    ): Sequence<ByteArray> {
        if (leaves.size != Blocks.DIGEST_SIZE * bits.size) {
            throw StateError("leaves phải đúng ${Blocks.DIGEST_SIZE} * số khối byte")
        }
        if (target == null && reserved) {
            throw StateError("RESERVED cần có TARGET")
        }
        if (maxMark !in 1..MAX_RECORD_BLOCKS) {
            throw StateError("maxMark ngoài phạm vi 1..$MAX_RECORD_BLOCKS")
        }
        if (target != null) {
            val raw = target.toByteArray(Charsets.UTF_8)
            if (raw.size !in 1..Filenames.MAX_NAME_BYTES || Filenames.sanitizeFilename(target) != target) {
                throw StateError("target không hợp lệ")
            }
        }
        return sequence {
            if (target != null) {
                yield(encodeTarget(target))
                if (reserved) {
                    yield(encodeReserved(target))
                }
            }
            val batch = ArrayList<Pair<Int, ByteArray>>(minOf(maxMark, bits.size))
            for (idx in 0 until bits.size) {
                if (idx in bits) {
                    val off = idx * Blocks.DIGEST_SIZE
                    val digest = leaves.copyOfRange(off, off + Blocks.DIGEST_SIZE)
                    batch.add(idx to digest)
                    if (batch.size == maxMark) {
                        yield(encodeMark(batch))
                        batch.clear()
                    }
                }
            }
            if (batch.isNotEmpty()) {
                yield(encodeMark(batch))
            }
        }
    }

    private fun readExactOrEof(
        input: InputStream,
        target: ByteArray,
        length: Int,
        offset: Int = 0,
    ): Boolean {
        var read = 0
        while (read < length) {
            val n = input.read(target, offset + read, length - read)
            if (n < 0) {
                return false
            }
            read += n
        }
        return true
    }

    private fun validateReplayHeader(
        data: ByteArray,
        nBlocks: Int,
    ) {
        if (data.size < HEADER_SIZE) {
            throw StateError("file .state ngắn hơn header")
        }
        if (!data.copyOfRange(0, STATE_MAGIC.size).contentEquals(STATE_MAGIC)) {
            throw StateError("sai magic trong header .state")
        }
        if ((data[STATE_MAGIC.size].toInt() and BYTE_MASK) != STATE_VERSION) {
            throw StateError("sai phiên bản header .state")
        }
        if (!crcMatches(data, 0, HEADER_BODY_SIZE)) {
            throw StateError("sai CRC32 header .state")
        }
        val size = ByteBuffer.wrap(data, HEADER_SIZE_OFFSET, U64_SIZE).long
        val blockSize = ByteBuffer.wrap(data, HEADER_BLOCK_SIZE_OFFSET, U32_SIZE).int
        if (blockSize != Blocks.BLOCK_SIZE || size !in 0L..Blocks.MAX_FILE_SIZE) {
            throw StateError("kích thước trong header .state không hợp lệ")
        }
        if (Blocks.blockCount(size) != nBlocks) {
            throw StateError("số khối trong header .state không khớp")
        }
    }

    private class ReplayContext(
        val nBlocks: Int,
        val bits: Bitfield,
        val leaves: ByteArray,
    ) {
        var target: String? = null
        var reserved: String? = null
        var nameRecords: Int = 0
    }

    private fun applyRecord(
        data: ByteArray,
        payloadOffset: Int,
        kind: Int,
        count: Int,
        bodyLen: Int,
        state: ReplayContext,
    ): Boolean {
        return when (kind) {
            RECORD_MARK -> applyMark(data, payloadOffset, count, state.nBlocks, state.bits, state.leaves)
            RECORD_CLEAR -> applyClear(data, payloadOffset, count, state.nBlocks, state.bits, state.leaves)
            RECORD_TARGET -> applyNameRecord(data, payloadOffset, bodyLen, state, isReserved = false)
            RECORD_RESERVED -> applyNameRecord(data, payloadOffset, bodyLen, state, isReserved = true)
            else -> false
        }
    }

    private fun applyNameRecord(
        data: ByteArray,
        payloadOffset: Int,
        bodyLen: Int,
        state: ReplayContext,
        isReserved: Boolean,
    ): Boolean {
        if (++state.nameRecords > MAX_NAME_RECORDS) {
            return false
        }
        val name = decodeSanitizedName(data, payloadOffset, bodyLen) ?: return false
        if (isReserved) {
            state.reserved = name
        } else {
            state.reserved = null
            state.target = name
        }
        return true
    }

    private fun recordBodyLen(
        kind: Int,
        count: Int,
    ): Int? {
        return when (kind) {
            RECORD_MARK -> if (count >= 1) count * MARK_ENTRY_SIZE else null
            RECORD_CLEAR -> if (count >= 1) count * U32_SIZE else null
            RECORD_TARGET, RECORD_RESERVED -> if (count in 1..Filenames.MAX_NAME_BYTES) count else null
            else -> null
        }
    }

    private fun applyMark(
        data: ByteArray,
        offset: Int,
        count: Int,
        nBlocks: Int,
        bits: Bitfield,
        leaves: ByteArray,
    ): Boolean {
        var cur = offset
        repeat(count) {
            val idx = readU32(data, cur)
            if (idx !in 0L until nBlocks.toLong()) {
                return false
            }
            val i = idx.toInt()
            bits.set(i)
            data.copyInto(
                destination = leaves,
                destinationOffset = i * Blocks.DIGEST_SIZE,
                startIndex = cur + U32_SIZE,
                endIndex = cur + MARK_ENTRY_SIZE,
            )
            cur += MARK_ENTRY_SIZE
        }
        return true
    }

    private fun applyClear(
        data: ByteArray,
        offset: Int,
        count: Int,
        nBlocks: Int,
        bits: Bitfield,
        leaves: ByteArray,
    ): Boolean {
        var cur = offset
        repeat(count) {
            val idx = readU32(data, cur)
            if (idx !in 0L until nBlocks.toLong()) {
                return false
            }
            val i = idx.toInt()
            bits.clear(i)
            leaves.fill(ZERO_DIGEST, i * Blocks.DIGEST_SIZE, (i + 1) * Blocks.DIGEST_SIZE)
            cur += U32_SIZE
        }
        return true
    }

    private fun clearAll(
        bits: Bitfield,
        leaves: ByteArray,
    ) {
        for (i in 0 until bits.size) {
            bits.clear(i)
        }
        leaves.fill(ZERO_DIGEST)
    }

    private fun decodeSanitizedName(
        data: ByteArray,
        offset: Int,
        len: Int,
    ): String? {
        val text =
            try {
                Charsets.UTF_8
                    .newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(data, offset, len))
                    .toString()
            } catch (_: CharacterCodingException) {
                return null
            }
        return if (Filenames.sanitizeFilename(text) == text) text else null
    }

    private fun encodeNameRecord(
        kind: Int,
        name: String,
    ): ByteArray {
        val raw = name.toByteArray(Charsets.UTF_8)
        if (raw.size !in 1..Filenames.MAX_NAME_BYTES || Filenames.sanitizeFilename(name) != name) {
            throw StateError("tên đích không hợp lệ cho bản ghi trạng thái")
        }
        return wrapRecord(kind, raw.size, raw)
    }

    private fun wrapRecord(
        kind: Int,
        count: Int,
        body: ByteArray,
    ): ByteArray {
        require(count in 1..U16_MAX) { "count ngoài phạm vi u16" }
        val out = ByteArray(RECORD_HEAD_SIZE + body.size + U32_SIZE)
        out[0] = kind.toByte()
        out[1] = ((count ushr SHIFT_8) and BYTE_MASK).toByte()
        out[2] = (count and BYTE_MASK).toByte()
        body.copyInto(out, destinationOffset = RECORD_HEAD_SIZE)
        val crc = crc32(out, 0, RECORD_HEAD_SIZE + body.size)
        ByteBuffer.wrap(out, RECORD_HEAD_SIZE + body.size, U32_SIZE).putInt(crc.toInt())
        return out
    }

    private fun crcMatches(
        data: ByteArray,
        start: Int,
        payloadLen: Int,
    ): Boolean {
        val actual = crc32(data, start, payloadLen)
        val recorded = readU32(data, start + payloadLen)
        return actual == recorded
    }

    private fun crc32(
        data: ByteArray,
        offset: Int,
        len: Int,
    ): Long {
        val crc = CRC32()
        crc.update(data, offset, len)
        return crc.value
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
