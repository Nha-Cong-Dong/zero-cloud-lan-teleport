package io.github.tungkernel.teleport.core

private const val HEX_DIGITS = "0123456789abcdef"
private const val HEX_BASE = 16
private const val LOW_NIBBLE_MASK = 0x0F
private const val HIGH_NIBBLE_SHIFT = 4

/** Đổi mảng byte sang chuỗi hex chữ thường. */
fun ByteArray.toHexLower(): String {
    val out = CharArray(size * 2)
    for (i in indices) {
        val v = this[i].toInt() and BYTE_MASK
        out[i * 2] = HEX_DIGITS[v ushr HIGH_NIBBLE_SHIFT]
        out[i * 2 + 1] = HEX_DIGITS[v and LOW_NIBBLE_MASK]
    }
    return String(out)
}

/** Giải mã chuỗi hex độ dài chẵn sang mảng byte; ném [IllegalArgumentException] nếu sai dạng. */
fun String.hexToBytesStrict(requireLowercase: Boolean = false): ByteArray {
    if (length % 2 != 0) {
        throw IllegalArgumentException("chuỗi hex phải có độ dài chẵn")
    }
    val out = ByteArray(length / 2)
    for (i in out.indices) {
        val hi = hexNibble(this[i * 2], requireLowercase)
        val lo = hexNibble(this[i * 2 + 1], requireLowercase)
        out[i] = ((hi shl HIGH_NIBBLE_SHIFT) or lo).toByte()
    }
    return out
}

private fun hexNibble(ch: Char, requireLowercase: Boolean): Int {
    val digit =
        when (ch) {
            in '0'..'9' -> ch - '0'
            in 'a'..'f' -> ch - 'a' + DECIMAL_TEN
            in 'A'..'F' ->
                if (requireLowercase) {
                    throw IllegalArgumentException("hex chỉ được dùng chữ thường: $ch")
                } else {
                    ch - 'A' + DECIMAL_TEN
                }
            else -> throw IllegalArgumentException("ký tự hex không hợp lệ: $ch")
        }
    return if (digit in 0 until HEX_BASE) digit else error("unreachable")
}

private const val BYTE_MASK = 0xFF
private const val DECIMAL_TEN = 10
