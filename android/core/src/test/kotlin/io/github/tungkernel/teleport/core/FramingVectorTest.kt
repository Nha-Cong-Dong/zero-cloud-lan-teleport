package io.github.tungkernel.teleport.core

import io.github.tungkernel.teleport.core.VectorLoader.array
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.assertThrows

class FramingVectorTest {
    @Test
    fun constantsMatchLockedVector() {
        val root = VectorLoader.loadObject("framing.json")
        val c = root["constants"]!!.jsonObject
        assertEquals(c["MAX_JSON_DEPTH"]!!.jsonPrimitive.int, Framing.MAX_JSON_DEPTH)
        assertEquals(c["MAX_MESSAGE_SIZE"]!!.jsonPrimitive.int, Framing.MAX_MESSAGE_SIZE)
        assertEquals(c["MAX_PAIRING_MESSAGE_SIZE"]!!.jsonPrimitive.int, Framing.MAX_PAIRING_MESSAGE_SIZE)
    }

    @Test
    fun validFramedMessagesDecodeAndReencodeIdentically() {
        val root = VectorLoader.loadObject("framing.json")
        for (item in root.array("valid")) {
            val case = item.jsonObject
            val raw = case["wire_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
            if (case.containsKey("objs")) {
                val decoded = ArrayList<JsonObject>()
                var pos = 0
                while (pos < raw.size) {
                    val len = Framing.decodeHeader(raw.copyOfRange(pos, pos + Framing.HEADER_SIZE))
                    val body = raw.copyOfRange(pos + Framing.HEADER_SIZE, pos + Framing.HEADER_SIZE + len)
                    decoded.add(Framing.decodeBody(body))
                    pos += Framing.HEADER_SIZE + len
                }
                assertEquals(case.array("objs").map { it.jsonObject }, decoded)
            } else {
                val len = Framing.decodeHeader(raw.copyOfRange(0, Framing.HEADER_SIZE))
                val body = raw.copyOfRange(Framing.HEADER_SIZE, Framing.HEADER_SIZE + len)
                val obj = Framing.decodeBody(body)
                assertEquals(case["obj"]!!.jsonObject, obj)
                assertEquals(raw.toHexLower(), Framing.encodeMessage(obj).toHexLower())
            }
        }
    }

    @Test
    fun invalidHeadersThrowFramingError() {
        val root = VectorLoader.loadObject("framing.json")
        for (item in root.array("invalid_headers")) {
            val bad = item.jsonObject
            val hdr = bad["header_hex"]!!.jsonPrimitive.content.hexToBytesStrict()
            val maxSize = bad["max_size"]!!.jsonPrimitive.int
            assertThrows<FramingError> {
                Framing.decodeHeader(hdr, maxSize = maxSize)
            }
        }
    }

    @Test
    fun invalidBodiesThrowFramingError() {
        val root = VectorLoader.loadObject("framing.json")
        for (item in root.array("invalid_bodies")) {
            val bad = item.jsonObject
            val body = bad["body_hex"]!!.jsonPrimitive.content.hexToBytesStrict()
            assertThrows<FramingError> {
                Framing.decodeBody(body)
            }
        }
    }
}
