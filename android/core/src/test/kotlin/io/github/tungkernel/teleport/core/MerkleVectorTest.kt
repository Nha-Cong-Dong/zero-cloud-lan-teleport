package io.github.tungkernel.teleport.core

import io.github.tungkernel.teleport.core.VectorLoader.array
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test

class MerkleVectorTest {
    @Test
    fun merkleCasesAndStreamingMatchVector() {
        val root = VectorLoader.loadObject("merkle.json")
        assertEquals(root["empty_root_hex"]!!.jsonPrimitive.content, Merkle.EMPTY_ROOT.toHexLower())

        for (item in root.array("cases")) {
            val case = item.jsonObject
            val leafHexes = case.array("leaves_hex").map { it.jsonPrimitive.content }
            val expectedRoot = case["root_hex"]!!.jsonPrimitive.content
            val leafCount = case["leaf_count"]!!.jsonPrimitive.int
            val leaves = ByteArray(leafHexes.size * Merkle.LEAF_SIZE)
            val stream = MerkleStream()
            leafHexes.forEachIndexed { idx, hex ->
                val leaf = hex.hexToBytesStrict(requireLowercase = true)
                leaf.copyInto(leaves, idx * Merkle.LEAF_SIZE)
                stream.feed(leaf)
            }
            assertEquals(leafCount, stream.count)
            assertEquals(expectedRoot, stream.root().toHexLower())
            assertEquals(expectedRoot, Merkle.merkleRoot(leaves).toHexLower())
        }
    }
}
