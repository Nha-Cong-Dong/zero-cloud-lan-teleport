package io.github.tungkernel.teleport.trust

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Giao diện bọc/giải bọc khóa riêng danh tính để có thể unit test độc lập trên JVM. */
interface PrivateKeyWrapper {
    fun wrap(plain: ByteArray): ByteArray

    fun unwrap(wrapped: ByteArray): ByteArray
}

/** Bọc khóa riêng bằng khóa AES-256-GCM lưu trong Android Keystore. */
class AndroidKeyStoreWrapper(
    private val alias: String = DEFAULT_ALIAS,
) : PrivateKeyWrapper {
    override fun wrap(plain: ByteArray): ByteArray {
        val secretKey = getOrCreateKey()
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, secretKey)
        val iv = cipher.iv
        require(iv.size == IV_LEN) { "độ dài IV không hợp lệ: ${iv.size}" }
        val ciphertext = cipher.doFinal(plain)
        val out = ByteArray(1 + IV_LEN + ciphertext.size)
        out[0] = FORMAT_VERSION
        iv.copyInto(out, destinationOffset = 1)
        ciphertext.copyInto(out, destinationOffset = 1 + IV_LEN)
        return out
    }

    override fun unwrap(wrapped: ByteArray): ByteArray {
        if (wrapped.size <= 1 + IV_LEN || wrapped[0] != FORMAT_VERSION) {
            throw GeneralSecurityException("định dạng khóa đã bọc không hợp lệ")
        }
        val iv = wrapped.copyOfRange(1, 1 + IV_LEN)
        val ciphertext = wrapped.copyOfRange(1 + IV_LEN, wrapped.size)
        val secretKey = getExistingKey()
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, secretKey, GCMParameterSpec(TAG_BITS, iv))
        return cipher.doFinal(ciphertext)
    }

    private fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        val existing = ks.getKey(alias, null) as? SecretKey
        if (existing != null) {
            return existing
        }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        val spec =
            KeyGenParameterSpec.Builder(
                alias,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(KEY_BITS)
                .build()
        generator.init(spec)
        return generator.generateKey()
    }

    private fun getExistingKey(): SecretKey {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        return ks.getKey(alias, null) as? SecretKey
            ?: throw GeneralSecurityException("không tìm thấy khóa bọc '$alias' trong Android Keystore")
    }

    companion object {
        const val DEFAULT_ALIAS: String = "teleport_identity_wrap_key"
        private const val ANDROID_KEYSTORE = "AndroidKeyStore"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val KEY_BITS = 256
        private const val TAG_BITS = 128
        private const val IV_LEN = 12
        private const val FORMAT_VERSION: Byte = 1
    }
}

/** Chỉ dùng cho unit test trên JVM nơi không có Android Keystore thật. */
class PassthroughKeyWrapper : PrivateKeyWrapper {
    override fun wrap(plain: ByteArray): ByteArray = plain.copyOf()

    override fun unwrap(wrapped: ByteArray): ByteArray = wrapped.copyOf()
}
