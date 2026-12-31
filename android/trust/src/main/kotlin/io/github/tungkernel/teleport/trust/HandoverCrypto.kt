package io.github.tungkernel.teleport.trust

import io.github.tungkernel.teleport.core.DirectEndpoint
import io.github.tungkernel.teleport.core.DirectLinkException
import io.github.tungkernel.teleport.core.DirectLinkUri
import org.bouncycastle.crypto.digests.SHA256Digest
import org.bouncycastle.crypto.generators.HKDFBytesGenerator
import org.bouncycastle.crypto.params.HKDFParameters
import java.security.GeneralSecurityException
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * Mã hóa và xác thực gói bàn giao kết nối trực tiếp (`DirectEndpoint`) cho Android.
 *
 * Đồng bộ hoàn toàn định dạng dây (`version(1B=0x01) || nonce(12B) || ciphertext+tag`)
 * và thuật toán HKDF-SHA256 + AES-256-GCM với `src/teleport/trust/handover.py`.
 * Dùng trực tiếp API đối tượng BouncyCastle (không gọi `Security.addProvider`).
 */
class HandoverException(message: String, cause: Throwable? = null) : IllegalArgumentException(message, cause)

object HandoverCrypto {
    const val VERSION: Byte = 0x01
    const val NONCE_BYTES: Int = 12
    const val KEY_BYTES: Int = 32
    const val GCM_TAG_BITS: Int = 128
    const val GCM_TAG_BYTES: Int = 16
    const val MIN_SALT_BYTES: Int = 8
    const val DEFAULT_FINGERPRINT_PREFIX_LEN: Int = 16

    val DEFAULT_INFO: ByteArray = "teleport-direct-handover-v1".toByteArray(Charsets.UTF_8)

    private val secureRandom = SecureRandom()
    private val hexRegex = Regex("^[0-9a-f]+$")

    fun generateHandoverKey(): ByteArray {
        val key = ByteArray(KEY_BYTES)
        secureRandom.nextBytes(key)
        return key
    }

    fun deriveHandoverKey(
        sharedSecret: ByteArray,
        salt: ByteArray,
        info: ByteArray = DEFAULT_INFO,
    ): ByteArray {
        if (sharedSecret.isEmpty()) throw HandoverException("Bí mật chung không được rỗng")
        if (salt.size < MIN_SALT_BYTES) throw HandoverException("Salt HKDF phải có ít nhất 8 byte")
        val hkdf = HKDFBytesGenerator(SHA256Digest())
        hkdf.init(HKDFParameters(sharedSecret, salt, info))
        val out = ByteArray(KEY_BYTES)
        hkdf.generateBytes(out, 0, KEY_BYTES)
        return out
    }

    fun sealDirectEndpoint(
        endpoint: DirectEndpoint,
        key: ByteArray,
        aad: ByteArray = ByteArray(0),
        nonce: ByteArray? = null,
    ): ByteArray {
        if (key.size != KEY_BYTES) throw HandoverException("Khóa bàn giao phải dài đúng 32 byte")
        val iv = nonce ?: ByteArray(NONCE_BYTES).also { secureRandom.nextBytes(it) }
        if (iv.size != NONCE_BYTES) throw HandoverException("Nonce AES-GCM phải dài đúng 12 byte")
        val plaintext = DirectLinkUri.encode(endpoint).toByteArray(Charsets.UTF_8)
        val ciphertext =
            try {
                val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(GCM_TAG_BITS, iv))
                if (aad.isNotEmpty()) cipher.updateAAD(aad)
                cipher.doFinal(plaintext)
            } catch (exc: GeneralSecurityException) {
                throw HandoverException("Không thể mã hóa gói bàn giao", exc)
            }
        val result = ByteArray(1 + NONCE_BYTES + ciphertext.size)
        result[0] = VERSION
        System.arraycopy(iv, 0, result, 1, NONCE_BYTES)
        System.arraycopy(ciphertext, 0, result, 1 + NONCE_BYTES, ciphertext.size)
        return result
    }

    fun openDirectEndpoint(
        blob: ByteArray,
        key: ByteArray,
        aad: ByteArray = ByteArray(0),
    ): DirectEndpoint {
        if (key.size != KEY_BYTES) throw HandoverException("Khóa bàn giao phải dài đúng 32 byte")
        val minLen = 1 + NONCE_BYTES + GCM_TAG_BYTES
        if (blob.size < minLen) throw HandoverException("Gói bàn giao quá ngắn")
        if (blob[0] != VERSION) throw HandoverException("Phiên bản gói bàn giao không được hỗ trợ: ${blob[0]}")
        val iv = blob.copyOfRange(1, 1 + NONCE_BYTES)
        val ciphertext = blob.copyOfRange(1 + NONCE_BYTES, blob.size)
        val plaintext =
            try {
                val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(GCM_TAG_BITS, iv))
                if (aad.isNotEmpty()) cipher.updateAAD(aad)
                cipher.doFinal(ciphertext)
            } catch (exc: GeneralSecurityException) {
                throw HandoverException("Xác thực gói bàn giao thất bại", exc)
            }
        return try {
            DirectLinkUri.decode(plaintext.toString(Charsets.UTF_8))
        } catch (exc: DirectLinkException) {
            throw HandoverException("Nội dung gói bàn giao không hợp lệ: ${exc.message}", exc)
        }
    }

    fun fingerprintPrefix(
        fullFingerprint: String,
        length: Int = DEFAULT_FINGERPRINT_PREFIX_LEN,
    ): String {
        val cleaned = fullFingerprint.replace(":", "").trim().lowercase()
        if (cleaned.length < length || !hexRegex.matches(cleaned)) {
            throw HandoverException("Dấu vân tay chứng chỉ không hợp lệ")
        }
        return cleaned.substring(0, length)
    }

    fun matchesFingerprintPrefix(
        fullFingerprint: String,
        prefix: String,
    ): Boolean {
        if (prefix.isEmpty()) return false
        val normPrefix = prefix.replace(":", "").trim().lowercase()
        val normFull = fullFingerprint.replace(":", "").trim().lowercase()
        if (normPrefix.length < DEFAULT_FINGERPRINT_PREFIX_LEN || normFull.length < normPrefix.length) {
            return false
        }
        if (!hexRegex.matches(normPrefix)) return false
        return MessageDigest.isEqual(
            normFull.substring(0, normPrefix.length).toByteArray(Charsets.US_ASCII),
            normPrefix.toByteArray(Charsets.US_ASCII),
        )
    }
}
