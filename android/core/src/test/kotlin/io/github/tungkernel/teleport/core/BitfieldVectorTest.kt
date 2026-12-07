package io.github.tungkernel.teleport.core

import io.github.tungkernel.teleport.core.VectorLoader.array
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.assertThrows

class BitfieldVectorTest {
    @Test
    fun constantsAndCasesMatchVector() {
        val root = VectorLoader.loadObject("bitfield.json")
        val c = root["constants"]!!.jsonObject
        assertEquals(c["MAX_BITFIELD_BYTES"]!!.jsonPrimitive.int, Bitfield.MAX_BITFIELD_BYTES)
        assertEquals(c["MAX_BITFIELD_BASE64_LEN"]!!.jsonPrimitive.int, Bitfield.MAX_BITFIELD_BASE64_LEN)

        for (item in root.array("valid")) {
            val v = item.jsonObject
            val n = v["n"]!!.jsonPrimitive.int
            val b64 = v["base64"]!!.jsonPrimitive.content
            val bf = Bitfield.fromBase64(b64, n)
            assertEquals(v["bytes_hex"]!!.jsonPrimitive.content, bf.toBytes().toHexLower())
            assertEquals(b64, bf.toBase64())
            assertEquals(v["all_set"]!!.jsonPrimitive.boolean, bf.allSet())
            assertEquals(v.array("missing").map { it.jsonPrimitive.int }, bf.missing())
            for (bit in v.array("set_bits").map { it.jsonPrimitive.int }) {
                assertTrue(bit in bf)
            }
        }
        for (item in root.array("invalid")) {
            val bad = item.jsonObject
            assertThrows<IllegalArgumentException> {
                Bitfield.fromBase64(
                    bad["base64"]!!.jsonPrimitive.content,
                    bad["n"]!!.jsonPrimitive.int,
                )
            }
        }
    }
}
