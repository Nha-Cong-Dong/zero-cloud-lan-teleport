package io.github.tungkernel.teleport.core

import java.security.MessageDigest

/**
 * Mã ghép đôi 6 chữ số có nonce cam kết (kiểu đối chiếu số).
 *
 * Đặc tả ở `docs/technical/protocol.md` mục 5.
 */
object PairingCode {
    const val NONCE_SIZE: Int = 32
    const val CODE_DIGITS: Int = 6
    const val PROOF_SIGNATURE_SIZE: Int = 64

    private val COMMIT_LABEL = "teleport-commit-v1".toByteArray(Charsets.US_ASCII)
    private val PAIR_LABEL = "teleport-pair-v1".toByteArray(Charsets.US_ASCII)
    private val PROOF_LABEL = "teleport-initiator-proof-v1".toByteArray(Charsets.US_ASCII)
    private val HEX_64_REGEX = Regex("[0-9a-f]{64}")
    private val CODE_REGEX = Regex("[0-9]{6}")
    private const val CODE_MODULO = 1_000_000L
    private const val BYTE_MASK = 0xFFL
    private const val SHIFT_24 = 24
    private const val SHIFT_16 = 16
    private const val SHIFT_8 = 8
    private const val CODE_GROUP_SPLIT = 3
    private const val LAST_HEAD_BYTE = 3

    /** Cam kết `SHA-256("teleport-commit-v1" || fp_responder || nonce)` dạng 64 hex thường. */
    fun makeCommitment(
        fpResponder: String,
        nonce: ByteArray,
    ): String {
        val fp = fingerprintBytes(fpResponder, "fpResponder")
        checkNonce(nonce, "nonce")
        val digest = MessageDigest.getInstance("SHA-256")
        digest.update(COMMIT_LABEL)
        digest.update(fp)
        digest.update(nonce)
        return digest.digest().toHexLower()
    }

    /** Kiểm tra cam kết bằng so sánh thời gian hằng. */
    fun checkCommitment(
        fpResponder: String,
        nonce: ByteArray,
        commitment: String,
    ): Boolean {
        val expected = makeCommitment(fpResponder, nonce)
        if (!HEX_64_REGEX.matches(commitment)) {
            return false
        }
        return MessageDigest.isEqual(
            expected.toByteArray(Charsets.US_ASCII),
            commitment.toByteArray(Charsets.US_ASCII),
        )
    }

    /** Tính mã ghép đôi 6 chữ số từ fingerprint và nonce theo đúng vai trò phiên. */
    fun derive(
        fpInitiator: String,
        fpResponder: String,
        nonceInitiator: ByteArray,
        nonceResponder: ByteArray,
    ): String {
        val fpA = fingerprintBytes(fpInitiator, "fpInitiator")
        val fpB = fingerprintBytes(fpResponder, "fpResponder")
        require(!fpA.contentEquals(fpB)) { "hai fingerprint giống nhau: không thể tự ghép đôi" }
        checkNonce(nonceInitiator, "nonceInitiator")
        checkNonce(nonceResponder, "nonceResponder")
        val digest = MessageDigest.getInstance("SHA-256")
        digest.update(PAIR_LABEL)
        digest.update(fpA)
        digest.update(fpB)
        digest.update(nonceInitiator)
        digest.update(nonceResponder)
        val out = digest.digest()
        val head =
            ((out[0].toLong() and BYTE_MASK) shl SHIFT_24) or
                ((out[1].toLong() and BYTE_MASK) shl SHIFT_16) or
                ((out[2].toLong() and BYTE_MASK) shl SHIFT_8) or
                (out[LAST_HEAD_BYTE].toLong() and BYTE_MASK)
        return (head % CODE_MODULO).toString().padStart(CODE_DIGITS, '0')
    }

    /** Dựng payload 155 byte mà bên khởi xướng ký để chứng minh giữ khóa riêng. */
    fun proofPayload(
        fpInitiator: String,
        fpResponder: String,
        nonceInitiator: ByteArray,
        commitment: String,
    ): ByteArray {
        val fpA = fingerprintBytes(fpInitiator, "fpInitiator")
        val fpB = fingerprintBytes(fpResponder, "fpResponder")
        require(!fpA.contentEquals(fpB)) { "hai fingerprint giống nhau: không thể tự ghép đôi" }
        checkNonce(nonceInitiator, "nonceInitiator")
        val commitBytes = fingerprintBytes(commitment, "commitment")
        val out = ByteArray(PROOF_LABEL.size + fpA.size + fpB.size + nonceInitiator.size + commitBytes.size)
        var pos = 0
        PROOF_LABEL.copyInto(out, pos)
        pos += PROOF_LABEL.size
        fpA.copyInto(out, pos)
        pos += fpA.size
        fpB.copyInto(out, pos)
        pos += fpB.size
        nonceInitiator.copyInto(out, pos)
        pos += nonceInitiator.size
        commitBytes.copyInto(out, pos)
        return out
    }

    /** Tách mã 6 chữ số thành dạng `"048 213"` cho dễ đọc. */
    fun formatCode(code: String): String {
        require(CODE_REGEX.matches(code)) { "mã phải là đúng $CODE_DIGITS chữ số 0-9" }
        return "${code.substring(0, CODE_GROUP_SPLIT)} ${code.substring(CODE_GROUP_SPLIT)}"
    }

    private fun fingerprintBytes(
        fp: String,
        field: String,
    ): ByteArray {
        require(HEX_64_REGEX.matches(fp)) { "$field phải là đúng 64 ký tự hex thường" }
        return fp.hexToBytesStrict(requireLowercase = true)
    }

    private fun checkNonce(
        nonce: ByteArray,
        field: String,
    ) {
        require(nonce.size == NONCE_SIZE) { "$field phải là đúng $NONCE_SIZE byte" }
    }
}
