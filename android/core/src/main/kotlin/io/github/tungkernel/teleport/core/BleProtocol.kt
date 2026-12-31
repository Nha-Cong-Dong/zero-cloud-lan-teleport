package io.github.tungkernel.teleport.core

import java.security.MessageDigest

/** Giao thức khám phá và bàn giao không chạm qua Bluetooth Low Energy (sans-IO). */
object BleProtocol {
    const val SERVICE_UUID: String = "7a636c74-656c-4570-8f72-740000000001"
    const val CHAR_HANDOVER_REQ_UUID: String = "7a636c74-656c-4570-8f72-740000000002"
    const val CHAR_HANDOVER_RESP_UUID: String = "7a636c74-656c-4570-8f72-740000000003"

    const val VERSION: Int = 0x01
    const val BEACON_SIZE: Int = 14
    const val SALT_SIZE: Int = 4
    const val HASH_SIZE: Int = 8
    const val NONCE_SIZE: Int = 12
    const val HANDOVER_REQ_SIZE: Int = 1 + HASH_SIZE + NONCE_SIZE + 2

    const val FLAG_WIFI_DIRECT_HOST: Int = 0x01
    const val FLAG_WIFI_DIRECT_CLIENT: Int = 0x02
    const val FLAG_USB_READY: Int = 0x04
    const val FLAG_ACCEPTING_PAIRING: Int = 0x08

    const val ROTATION_INTERVAL_SECONDS: Double = 900.0
    const val DEFAULT_HANDOVER_COOLDOWN_SECONDS: Double = 10.0

    private const val FLAGS_MASK = 0x0F
    private const val BYTE_MASK = 0xFF
    private const val SHIFT_8 = 8
    private const val MAX_UINT16 = 0xFFFF

    fun computeDeviceIdHash(
        deviceId: String,
        salt: ByteArray,
    ): ByteArray {
        if (deviceId.isBlank()) {
            throw BleProtocolException("deviceId không được rỗng")
        }
        if (salt.size < SALT_SIZE) {
            throw BleProtocolException("salt phải dài ít nhất $SALT_SIZE byte")
        }
        val md = MessageDigest.getInstance("SHA-256")
        md.update(salt)
        md.update(deviceId.toByteArray(Charsets.UTF_8))
        return md.digest().copyOfRange(0, HASH_SIZE)
    }

    fun buildBeacon(
        deviceId: String,
        rotatingSalt: ByteArray,
        flags: Int,
    ): BleBeacon {
        if (rotatingSalt.size != SALT_SIZE) {
            throw BleProtocolException("rotatingSalt phải dài đúng $SALT_SIZE byte")
        }
        val hash = computeDeviceIdHash(deviceId, rotatingSalt)
        return BleBeacon(
            version = VERSION,
            flags = flags and FLAGS_MASK,
            rotatingSalt = rotatingSalt.copyOf(),
            deviceIdHash = hash,
        )
    }

    fun encodeBeacon(beacon: BleBeacon): ByteArray {
        val out = ByteArray(BEACON_SIZE)
        out[0] = beacon.version.toByte()
        out[1] = (beacon.flags and FLAGS_MASK).toByte()
        beacon.rotatingSalt.copyInto(out, destinationOffset = 2)
        beacon.deviceIdHash.copyInto(out, destinationOffset = 2 + SALT_SIZE)
        return out
    }

    fun decodeBeacon(data: ByteArray): BleBeacon {
        if (data.size != BEACON_SIZE) {
            throw BleProtocolException("BLE beacon phải dài đúng $BEACON_SIZE byte, nhận ${data.size}")
        }
        val version = data[0].toInt() and BYTE_MASK
        val flags = data[1].toInt() and FLAGS_MASK
        val salt = data.copyOfRange(2, 2 + SALT_SIZE)
        val hash = data.copyOfRange(2 + SALT_SIZE, BEACON_SIZE)
        return BleBeacon(version = version, flags = flags, rotatingSalt = salt, deviceIdHash = hash)
    }

    fun matchTrustedDevice(
        beacon: BleBeacon,
        trustedDeviceIds: Iterable<String>,
    ): String? {
        var matched: String? = null
        for (devId in trustedDeviceIds) {
            if (devId.isEmpty()) continue
            val expected = computeDeviceIdHash(devId, beacon.rotatingSalt)
            if (MessageDigest.isEqual(expected, beacon.deviceIdHash) && matched == null) {
                matched = devId
            }
        }
        return matched
    }

    fun encodeHandoverRequest(req: BleHandoverRequest): ByteArray {
        val out = ByteArray(HANDOVER_REQ_SIZE)
        out[0] = req.version.toByte()
        req.clientDeviceIdHash.copyInto(out, destinationOffset = 1)
        req.nonce.copyInto(out, destinationOffset = 1 + HASH_SIZE)
        out[HANDOVER_REQ_SIZE - 2] = ((req.clientFlags ushr SHIFT_8) and BYTE_MASK).toByte()
        out[HANDOVER_REQ_SIZE - 1] = (req.clientFlags and BYTE_MASK).toByte()
        return out
    }

    fun decodeHandoverRequest(data: ByteArray): BleHandoverRequest {
        if (data.size != HANDOVER_REQ_SIZE) {
            throw BleProtocolException(
                "BLE handover request phải dài đúng $HANDOVER_REQ_SIZE byte, nhận ${data.size}",
            )
        }
        val version = data[0].toInt() and BYTE_MASK
        val devHash = data.copyOfRange(1, 1 + HASH_SIZE)
        val nonce = data.copyOfRange(1 + HASH_SIZE, 1 + HASH_SIZE + NONCE_SIZE)
        val hi = data[HANDOVER_REQ_SIZE - 2].toInt() and BYTE_MASK
        val lo = data[HANDOVER_REQ_SIZE - 1].toInt() and BYTE_MASK
        val flags = (hi shl SHIFT_8) or lo
        return BleHandoverRequest(
            version = version,
            clientDeviceIdHash = devHash,
            nonce = nonce,
            clientFlags = flags and MAX_UINT16,
        )
    }

    fun matchHandoverRequester(
        req: BleHandoverRequest,
        trustedDeviceIds: Iterable<String>,
    ): String? {
        var matched: String? = null
        for (devId in trustedDeviceIds) {
            if (devId.isEmpty()) continue
            val expected = computeDeviceIdHash(devId, req.nonce)
            if (MessageDigest.isEqual(expected, req.clientDeviceIdHash) && matched == null) {
                matched = devId
            }
        }
        return matched
    }
}

class BleProtocolException(message: String) : IllegalArgumentException(message)

data class BleBeacon(
    val version: Int,
    val flags: Int,
    val rotatingSalt: ByteArray,
    val deviceIdHash: ByteArray,
) {
    init {
        if (version != BleProtocol.VERSION) {
            throw BleProtocolException("Phiên bản BLE beacon không hỗ trợ: $version")
        }
        if (rotatingSalt.size != BleProtocol.SALT_SIZE) {
            throw BleProtocolException("rotatingSalt phải dài đúng ${BleProtocol.SALT_SIZE} byte")
        }
        if (deviceIdHash.size != BleProtocol.HASH_SIZE) {
            throw BleProtocolException("deviceIdHash phải dài đúng ${BleProtocol.HASH_SIZE} byte")
        }
    }

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is BleBeacon) return false
        return version == other.version &&
            flags == other.flags &&
            rotatingSalt.contentEquals(other.rotatingSalt) &&
            deviceIdHash.contentEquals(other.deviceIdHash)
    }

    override fun hashCode(): Int {
        var res = version
        res = 31 * res + flags
        res = 31 * res + rotatingSalt.contentHashCode()
        res = 31 * res + deviceIdHash.contentHashCode()
        return res
    }
}

data class BleHandoverRequest(
    val version: Int,
    val clientDeviceIdHash: ByteArray,
    val nonce: ByteArray,
    val clientFlags: Int,
) {
    init {
        if (version != BleProtocol.VERSION) {
            throw BleProtocolException("Phiên bản handover request không hỗ trợ: $version")
        }
        if (clientDeviceIdHash.size != BleProtocol.HASH_SIZE) {
            throw BleProtocolException("clientDeviceIdHash phải dài đúng ${BleProtocol.HASH_SIZE} byte")
        }
        if (nonce.size != BleProtocol.NONCE_SIZE) {
            throw BleProtocolException("nonce phải dài đúng ${BleProtocol.NONCE_SIZE} byte")
        }
    }

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is BleHandoverRequest) return false
        return version == other.version &&
            clientDeviceIdHash.contentEquals(other.clientDeviceIdHash) &&
            nonce.contentEquals(other.nonce) &&
            clientFlags == other.clientFlags
    }

    override fun hashCode(): Int {
        var res = version
        res = 31 * res + clientDeviceIdHash.contentHashCode()
        res = 31 * res + nonce.contentHashCode()
        res = 31 * res + clientFlags
        return res
    }
}

class BleHandoverRateLimiter(
    private val cooldownSeconds: Double = BleProtocol.DEFAULT_HANDOVER_COOLDOWN_SECONDS,
) {
    private val lastSeen = mutableMapOf<String, Double>()

    fun allow(
        deviceId: String,
        nowSeconds: Double,
    ): Boolean {
        val last = lastSeen[deviceId]
        if (last != null && (nowSeconds - last) < cooldownSeconds) {
            return false
        }
        lastSeen[deviceId] = nowSeconds
        return true
    }
}
