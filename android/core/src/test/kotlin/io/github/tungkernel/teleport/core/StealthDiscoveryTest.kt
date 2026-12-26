package io.github.tungkernel.teleport.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertNotNull
import org.junit.jupiter.api.Assertions.assertNull
import org.junit.jupiter.api.Test
import java.io.File

class StealthDiscoveryTest {
    @Test
    fun vectorsMatchPythonByteForByte() {
        val vectorFile = locateProtocolV2Vector("stealth_discovery.json")
        val root = Json.parseToJsonElement(vectorFile.readText(Charsets.UTF_8)).jsonObject
        val fpA = root["fp_a"]!!.jsonPrimitive.content
        val fpB = root["fp_b"]!!.jsonPrimitive.content
        val expectedPairKey = root["pair_key_ab_hex"]!!.jsonPrimitive.content

        val keyAB = StealthDiscovery.derivePairBeaconKey(fpA, fpB).joinToString("") { "%02x".format(it) }
        val keyBA = StealthDiscovery.derivePairBeaconKey(fpB, fpA).joinToString("") { "%02x".format(it) }
        assertEquals(expectedPairKey, keyAB)
        assertEquals(expectedPairKey, keyBA)

        for (element in root["cases"]!!.jsonArray) {
            val c = element.jsonObject
            val actual =
                StealthDiscovery.computeBeaconToken(
                    senderFpHex = c["sender_fp"]!!.jsonPrimitive.content,
                    receiverFpHex = c["receiver_fp"]!!.jsonPrimitive.content,
                    epoch = c["epoch"]!!.jsonPrimitive.long,
                )
            assertEquals(c["token_hex"]!!.jsonPrimitive.content, actual, c["name"]!!.jsonPrimitive.content)
        }
    }

    @Test
    fun resolveSupportsClockSkewAndRejectsStranger() {
        val fpA = "11".repeat(32)
        val fpB = "22".repeat(32)
        val fpStranger = "99".repeat(32)
        val epoch = 1000L
        val nowSec = epoch * StealthDiscovery.EPOCH_SECONDS + 42L
        val token = StealthDiscovery.computeBeaconToken(fpA, fpB, epoch)

        val trustedOnB = listOf(TrustedBeaconPeer(deviceId = "dev-a", fingerprintHex = fpA))
        for (delta in listOf(-StealthDiscovery.EPOCH_SECONDS, 0L, StealthDiscovery.EPOCH_SECONDS)) {
            val matched = StealthDiscovery.resolveIncomingBeacon(token, fpB, trustedOnB, nowSec + delta)
            assertNotNull(matched)
            assertEquals("dev-a", matched!!.deviceId)
            assertEquals(epoch, matched.epoch)
        }
        assertNull(
            StealthDiscovery.resolveIncomingBeacon(
                token,
                fpB,
                trustedOnB,
                nowSec + 2L * StealthDiscovery.EPOCH_SECONDS,
            ),
        )
        assertNull(StealthDiscovery.resolveIncomingBeacon(token, fpStranger, trustedOnB, nowSec))
    }

    private fun locateProtocolV2Vector(name: String): File {
        val candidates =
            listOf(
                File("../tests/vectors/protocol_v2/$name"),
                File("../../tests/vectors/protocol_v2/$name"),
                File("tests/vectors/protocol_v2/$name"),
            )
        return candidates.firstOrNull { it.isFile }
            ?: error("Không tìm thấy vector $name từ ${File(".").absolutePath}")
    }
}
