package io.github.tungkernel.teleport.core

/**
 * Bitfield các khối bên nhận đã có, thứ tự bit MSB-first trong từng byte.
 *
 * Đặc tả ở `docs/technical/protocol.md` mục 3.3, 4.1.
 */
class Bitfield(val size: Int) {
    private val bits: ByteArray

    init {
        require(size in 0..Blocks.MAX_BLOCKS) { "n phải là số nguyên 0..${Blocks.MAX_BLOCKS}" }
        bits = ByteArray(byteLen(size))
    }

    fun set(index: Int) {
        checkIndex(index)
        val byteIdx = index ushr BYTE_SHIFT
        val mask = MSB_MASK ushr (index and BIT_MASK)
        bits[byteIdx] = (bits[byteIdx].toInt() or mask).toByte()
    }

    fun clear(index: Int) {
        checkIndex(index)
        val byteIdx = index ushr BYTE_SHIFT
        val mask = (MSB_MASK ushr (index and BIT_MASK)).inv() and BYTE_ALL
        bits[byteIdx] = (bits[byteIdx].toInt() and mask).toByte()
    }

    operator fun contains(index: Int): Boolean {
        if (index !in 0 until size) {
            return false
        }
        val b = bits[index ushr BYTE_SHIFT].toInt() and BYTE_ALL
        return (b and (MSB_MASK ushr (index and BIT_MASK))) != 0
    }

    fun count(): Int {
        var total = 0
        for (b in bits) {
            total += Integer.bitCount(b.toInt() and BYTE_ALL)
        }
        return total
    }

    fun allSet(): Boolean {
        val full = size ushr BYTE_SHIFT
        val rest = size and BIT_MASK
        for (i in 0 until full) {
            if ((bits[i].toInt() and BYTE_ALL) != BYTE_ALL) {
                return false
            }
        }
        if (rest == 0) {
            return true
        }
        val expected = (BYTE_ALL shl (BITS_PER_BYTE - rest)) and BYTE_ALL
        return (bits[full].toInt() and BYTE_ALL) == expected
    }

    fun missing(): List<Int> {
        val out = ArrayList<Int>()
        for (byteIndex in bits.indices) {
            val b = bits[byteIndex].toInt() and BYTE_ALL
            if (b == BYTE_ALL) {
                continue
            }
            val base = byteIndex * BITS_PER_BYTE
            val limit = minOf(BITS_PER_BYTE, size - base)
            for (bit in 0 until limit) {
                if ((b and (MSB_MASK ushr bit)) == 0) {
                    out.add(base + bit)
                }
            }
        }
        return out
    }

    fun toBytes(): ByteArray = bits.copyOf()

    fun toBase64(): String = encodeBase64(bits)

    private fun checkIndex(index: Int) {
        if (index !in 0 until size) {
            throw IndexOutOfBoundsException("chỉ số khối phải nằm trong 0..${size - 1}")
        }
    }

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is Bitfield) return false
        return size == other.size && bits.contentEquals(other.bits)
    }

    override fun hashCode(): Int = 31 * size + bits.contentHashCode()

    override fun toString(): String = "<Bitfield ${count()}/$size>"

    companion object {
        const val MAX_BITFIELD_BYTES: Int = (Blocks.MAX_BLOCKS + 7) / 8
        const val MAX_BITFIELD_BASE64_LEN: Int = ((MAX_BITFIELD_BYTES + 2) / 3) * 4

        private const val BITS_PER_BYTE = 8
        private const val BASE64_IN_BYTES = 3
        private const val BASE64_OUT_CHARS = 4
        private const val BYTE_SHIFT = 3
        private const val BIT_MASK = 7
        private const val MSB_MASK = 0x80
        private const val BYTE_ALL = 0xFF

        fun byteLen(n: Int): Int =
            if (n == 0) 0 else (n - 1) / BITS_PER_BYTE + 1

        fun base64Len(n: Int): Int {
            val bytes = byteLen(n)
            return if (bytes == 0) 0 else ((bytes - 1) / BASE64_IN_BYTES + 1) * BASE64_OUT_CHARS
        }

        /** Đọc bitfield [n] khối từ Base64 chuẩn, từ chối chuỗi lạ hoặc bit thừa khác 0. */
        fun fromBase64(encoded: String, n: Int): Bitfield {
            val field = Bitfield(n)
            val expectedBytes = byteLen(n)
            require(encoded.length == base64Len(n)) { "bitfield phải dài đúng $expectedBytes byte" }
            val raw = decodeBase64Strict(encoded)
            require(raw.size == expectedBytes) { "bitfield phải dài đúng $expectedBytes byte" }
            val rest = n % BITS_PER_BYTE
            if (rest != 0 && ((raw.last().toInt() and BYTE_ALL) and (BYTE_ALL ushr rest)) != 0) {
                throw IllegalArgumentException("các bit thừa ở cuối bitfield phải bằng 0")
            }
            raw.copyInto(field.bits)
            return field
        }
    }
}
