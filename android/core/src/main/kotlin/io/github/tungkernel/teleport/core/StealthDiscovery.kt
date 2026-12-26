package io.github.tungkernel.teleport.core

import java.nio.ByteBuffer
import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** Thông tin tối thiểu của một máy tin cậy để đối chiếu beacon ẩn danh (`protocol = 2`). */
data class TrustedBeaconPeer(
    val deviceId: String,
    val fingerprintHex: String,
)

/** Kết quả khớp mã beacon nhận được trên LAN với một máy tin cậy. */
data class BeaconMatch(
    val deviceId: String,
    val epoch: Long,
    val tokenHex: String,
)

/**
 * Khám phá ẩn danh xoay định danh theo chu kỳ (`protocol = 2`, sans-IO thuần).
 * Khớp từng byte với `src/teleport/core/stealth_discovery.py` và bộ vector `protocol_v2/stealth_discovery.json`.
 */
object StealthDiscovery {
    const val BEACON_PROTOCOL_VERSION: Int = 2
    const val EPOCH_SECONDS: Long = 300L
    const val BEACON_TOKEN_BYTES: Int = 16
    const val DEFAULT_CLOCK_SKEW_EPOCHS: Int = 1

    private const val FINGERPRINT_HEX_LEN = 64
    private const val EPOCH_BYTE_LEN = 8
    private const val HEX_RADIX = 16
    private val PAIR_KEY_DOMAIN = "zcl-teleport-v2-beacon-key\u0000".toByteArray(StandardCharsets.US_ASCII)
    private val BEACON_DOMAIN = "zcl-teleport-v2-beacon\u0000".toByteArray(StandardCharsets.US_ASCII)

    fun normalizeFingerprintHex(fingerprintHex: String): String {
        val cleaned = fingerprintHex.trim().replace(":", "").lowercase()
        require(cleaned.length == FINGERPRINT_HEX_LEN) {
            "Dấu vân tay SHA-256 phải có đúng 64 ký tự hex"
        }
        decodeHex(cleaned)
        return cleaned
    }

    fun epochForTimestamp(
        unixTimestampSeconds: Long,
        epochSeconds: Long = EPOCH_SECONDS,
    ): Long {
        require(epochSeconds > 0L) { "epochSeconds phải dương" }
        require(unixTimestampSeconds >= 0L) { "unixTimestampSeconds không được âm" }
        return unixTimestampSeconds / epochSeconds
    }

    fun derivePairBeaconKey(
        fpAHex: String,
        fpBHex: String,
    ): ByteArray {
        val normA = normalizeFingerprintHex(fpAHex)
        val normB = normalizeFingerprintHex(fpBHex)
        val (low, high) = if (normA <= normB) normA to normB else normB to normA
        val digest = MessageDigest.getInstance("SHA-256")
        digest.update(PAIR_KEY_DOMAIN)
        digest.update(low.toByteArray(StandardCharsets.US_ASCII))
        digest.update(':'.code.toByte())
        digest.update(high.toByteArray(StandardCharsets.US_ASCII))
        return digest.digest()
    }

    fun computeBeaconToken(
        senderFpHex: String,
        receiverFpHex: String,
        epoch: Long,
    ): String {
        require(epoch >= 0L) { "epoch không được âm" }
        val senderNorm = normalizeFingerprintHex(senderFpHex)
        val receiverNorm = normalizeFingerprintHex(receiverFpHex)
        val pairKey = derivePairBeaconKey(senderNorm, receiverNorm)
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(pairKey, "HmacSHA256"))
        mac.update(BEACON_DOMAIN)
        mac.update(decodeHex(senderNorm))
        mac.update(ByteBuffer.allocate(EPOCH_BYTE_LEN).putLong(epoch).array())
        val raw = mac.doFinal().copyOfRange(0, BEACON_TOKEN_BYTES)
        return encodeHex(raw)
    }

    fun resolveIncomingBeacon(
        tokenHex: String,
        selfFpHex: String,
        trustedPeers: List<TrustedBeaconPeer>,
        nowSeconds: Long,
        epochSeconds: Long = EPOCH_SECONDS,
        skewEpochs: Int = DEFAULT_CLOCK_SKEW_EPOCHS,
    ): BeaconMatch? {
        val cleaned = tokenHex.trim().lowercase()
        if (cleaned.length != BEACON_TOKEN_BYTES * 2) return null
        val candidateBytes = runCatching { decodeHex(cleaned) }.getOrNull() ?: return null
        require(skewEpochs >= 0) { "skewEpochs không được âm" }

        val selfNorm = normalizeFingerprintHex(selfFpHex)
        val currentEpoch = epochForTimestamp(nowSeconds, epochSeconds)
        val startEpoch = maxOf(0L, currentEpoch - skewEpochs)
        val endEpoch = currentEpoch + skewEpochs
        for (peer in trustedPeers) {
            for (ep in startEpoch..endEpoch) {
                val expected = computeBeaconToken(peer.fingerprintHex, selfNorm, ep)
                if (MessageDigest.isEqual(decodeHex(expected), candidateBytes)) {
                    return BeaconMatch(deviceId = peer.deviceId, epoch = ep, tokenHex = cleaned)
                }
            }
        }
        return null
    }

    private fun decodeHex(hex: String): ByteArray {
        require(hex.length % 2 == 0) { "Chuỗi hex không chẵn độ dài" }
        return ByteArray(hex.length / 2) { i ->
            hex.substring(i * 2, i * 2 + 2).toInt(HEX_RADIX).toByte()
        }
    }

    private fun encodeHex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it) }
}
