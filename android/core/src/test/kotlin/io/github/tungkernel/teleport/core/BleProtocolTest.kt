package io.github.tungkernel.teleport.core

import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertNotEquals
import org.junit.jupiter.api.Assertions.assertNull
import org.junit.jupiter.api.Assertions.assertThrows
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test

class BleProtocolTest {
    @Test
    fun `beacon encode and decode roundtrip preserves all fields`() {
        val salt = byteArrayOf(0x11, 0x22, 0x33, 0x44)
        val flags = BleProtocol.FLAG_WIFI_DIRECT_HOST or BleProtocol.FLAG_USB_READY
        val beacon = BleProtocol.buildBeacon("dev-alice-1234", salt, flags)
        val raw = BleProtocol.encodeBeacon(beacon)
        assertEquals(BleProtocol.BEACON_SIZE, raw.size)
        val decoded = BleProtocol.decodeBeacon(raw)
        assertEquals(beacon, decoded)
    }

    @Test
    fun `rotating salt produces different payload to prevent tracking`() {
        val b1 =
            BleProtocol.encodeBeacon(
                BleProtocol.buildBeacon("dev-alice-1234", byteArrayOf(0, 0, 0, 1), BleProtocol.FLAG_WIFI_DIRECT_HOST),
            )
        val b2 =
            BleProtocol.encodeBeacon(
                BleProtocol.buildBeacon("dev-alice-1234", byteArrayOf(0, 0, 0, 2), BleProtocol.FLAG_WIFI_DIRECT_HOST),
            )
        assertFalse(b1.contentEquals(b2))
    }

    @Test
    fun `matchTrustedDevice finds known peer and ignores unknown`() {
        val salt = byteArrayOf(0x01, 0x02, 0x03, 0x04)
        val beacon = BleProtocol.buildBeacon("dev-bob-9999", salt, BleProtocol.FLAG_WIFI_DIRECT_CLIENT)
        assertEquals("dev-bob-9999", BleProtocol.matchTrustedDevice(beacon, listOf("dev-alice", "dev-bob-9999")))
        assertNull(BleProtocol.matchTrustedDevice(beacon, listOf("dev-alice", "dev-charlie")))
    }

    @Test
    fun `handover request roundtrip and requester matching`() {
        val nonce = ByteArray(BleProtocol.NONCE_SIZE) { (it + 1).toByte() }
        val hash = BleProtocol.computeDeviceIdHash("dev-alice-1234", nonce)
        val req =
            BleHandoverRequest(
                version = BleProtocol.VERSION,
                clientDeviceIdHash = hash,
                nonce = nonce,
                clientFlags = BleProtocol.FLAG_WIFI_DIRECT_CLIENT,
            )
        val raw = BleProtocol.encodeHandoverRequest(req)
        assertEquals(BleProtocol.HANDOVER_REQ_SIZE, raw.size)
        val decoded = BleProtocol.decodeHandoverRequest(raw)
        assertEquals(req, decoded)
        assertEquals("dev-alice-1234", BleProtocol.matchHandoverRequester(decoded, listOf("dev-bob", "dev-alice-1234")))
        assertNull(BleProtocol.matchHandoverRequester(decoded, listOf("dev-bob")))
    }

    @Test
    fun `rate limiter enforces cooldown per device`() {
        val limiter = BleHandoverRateLimiter(cooldownSeconds = 10.0)
        assertTrue(limiter.allow("dev-a", 100.0))
        assertFalse(limiter.allow("dev-a", 105.0))
        assertTrue(limiter.allow("dev-b", 105.0))
        assertTrue(limiter.allow("dev-a", 110.0))
    }

    @Test
    fun `invalid lengths throw BleProtocolException`() {
        assertThrows(BleProtocolException::class.java) {
            BleProtocol.decodeBeacon(byteArrayOf(1, 0, 0))
        }
        assertNotEquals(BleProtocol.SERVICE_UUID, BleProtocol.CHAR_HANDOVER_REQ_UUID)
    }
}
