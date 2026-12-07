package io.github.tungkernel.teleport.core

import java.util.Base64

/** Mã hóa Base64 chuẩn RFC 4648 (có dấu `=`). */
fun encodeBase64(bytes: ByteArray): String =
    Base64.getEncoder().encodeToString(bytes)

/**
 * Giải mã Base64 chuẩn RFC 4648 một cách nghiêm ngặt:
 * - Chỉ chứa ký tự ASCII.
 * - Bắt buộc đủ dấu đệm `=`, không khoảng trắng, không ký tự lạ.
 * - Bit đệm phải bằng 0 (mã hóa lại phải khớp nguyên văn chuỗi đầu vào).
 */
fun decodeBase64Strict(encoded: String): ByteArray {
    if (!encoded.all { it.code < ASCII_LIMIT }) {
        throw IllegalArgumentException("base64 chỉ gồm ký tự ASCII")
    }
    if (encoded.isEmpty()) {
        return ByteArray(0)
    }
    if (encoded.length % BASE64_QUANTUM != 0) {
        throw IllegalArgumentException("độ dài base64 không hợp lệ")
    }
    val raw =
        try {
            Base64.getDecoder().decode(encoded)
        } catch (e: IllegalArgumentException) {
            throw IllegalArgumentException("base64 không hợp lệ", e)
        }
    if (Base64.getEncoder().encodeToString(raw) != encoded) {
        throw IllegalArgumentException("base64 không ở dạng chuẩn")
    }
    return raw
}

private const val ASCII_LIMIT = 128
private const val BASE64_QUANTUM = 4
