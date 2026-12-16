package io.github.tungkernel.teleport.core

import io.github.tungkernel.teleport.core.VectorLoader.array
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.assertThrows

class BlocksVectorTest {
    @Test
    fun constantsAndMetricsMatchVector() {
        val root = VectorLoader.loadObject("blocks.json")
        val c = root["constants"]!!.jsonObject
        assertEquals(c["BLOCK_HEADER_SIZE"]!!.jsonPrimitive.int, Blocks.BLOCK_HEADER_SIZE)
        assertEquals(c["BLOCK_SIZE"]!!.jsonPrimitive.int, Blocks.BLOCK_SIZE)
        assertEquals(c["BLOCK_TYPE"]!!.jsonPrimitive.int, Blocks.BLOCK_TYPE)
        assertEquals(c["MAX_BLOCKS"]!!.jsonPrimitive.int, Blocks.MAX_BLOCKS)
        assertEquals(c["MAX_FILE_SIZE"]!!.jsonPrimitive.long, Blocks.MAX_FILE_SIZE)
        assertEquals(c["SWARM_BLOCK_HEADER_SIZE"]!!.jsonPrimitive.int, Blocks.SWARM_BLOCK_HEADER_SIZE)
        assertEquals(c["SWARM_BLOCK_TYPE"]!!.jsonPrimitive.int, Blocks.SWARM_BLOCK_TYPE)
        assertEquals(c["STREAM_BLOCK_HEADER_SIZE"]!!.jsonPrimitive.int, Blocks.STREAM_BLOCK_HEADER_SIZE)
        assertEquals(c["STREAM_BLOCK_TYPE"]!!.jsonPrimitive.int, Blocks.STREAM_BLOCK_TYPE)

        for (item in root.array("metrics")) {
            val m = item.jsonObject
            val size = m["size"]!!.jsonPrimitive.long
            assertEquals(m["block_count"]!!.jsonPrimitive.int, Blocks.blockCount(size))
            if (m.containsKey("index")) {
                val idx = m["index"]!!.jsonPrimitive.int
                assertEquals(m["block_length"]!!.jsonPrimitive.int, Blocks.blockLength(size, idx))
            }
        }
    }

    @Test
    fun validAndInvalidHeadersMatchVector() {
        val root = VectorLoader.loadObject("blocks.json")
        for (item in root.array("valid_headers")) {
            val h = item.jsonObject
            val raw = h["header_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
            val parsed = Blocks.parseHeader(raw)
            assertEquals(h["index"]!!.jsonPrimitive.long, parsed.index)
            assertEquals(h["length"]!!.jsonPrimitive.int, parsed.length)
            assertEquals(h["sha256_hex"]!!.jsonPrimitive.content, parsed.sha256.toHexLower())
            Blocks.checkBlock(parsed, h["file_size"]!!.jsonPrimitive.long)
            assertEquals(
                raw.toHexLower(),
                Blocks.packHeader(parsed.index, parsed.length, parsed.sha256).toHexLower(),
            )
        }
        for (item in root.array("valid_swarm_headers")) {
            val sh = item.jsonObject
            val raw = sh["header_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
            val parsed = Blocks.parseSwarmHeader(raw)
            val fileSizes = sh.array("file_sizes").map { it.jsonPrimitive.long }
            assertEquals(sh["file_index"]!!.jsonPrimitive.long, parsed.fileIndex)
            assertEquals(sh["index"]!!.jsonPrimitive.long, parsed.index)
            assertEquals(sh["length"]!!.jsonPrimitive.int, parsed.length)
            Blocks.checkSwarmBlock(parsed, fileSizes)
            assertEquals(
                raw.toHexLower(),
                Blocks.packSwarmHeader(parsed.fileIndex, parsed.index, parsed.length, parsed.sha256).toHexLower(),
            )
        }
        for (item in root.array("invalid_headers")) {
            val raw = item.jsonObject["header_hex"]!!.jsonPrimitive.content.hexToBytesStrict()
            assertThrows<BlockError> { Blocks.parseHeader(raw) }
        }
        for (item in root.array("check_block_errors")) {
            val bad = item.jsonObject
            val hdr = Blocks.parseHeader(bad["header_hex"]!!.jsonPrimitive.content.hexToBytesStrict())
            val size = bad["file_size"]!!.jsonPrimitive.long
            assertThrows<BlockError> { Blocks.checkBlock(hdr, size) }
        }
    }

    @Test
    fun streamHeadersMatchVector() {
        val root = VectorLoader.loadObject("blocks.json")
        for (item in root.array("valid_stream_headers")) {
            val st = item.jsonObject
            val raw = st["header_hex"]!!.jsonPrimitive.content.hexToBytesStrict(requireLowercase = true)
            val parsed = Blocks.parseStreamHeader(raw)
            val fileSizes = st.array("file_sizes").map { it.jsonPrimitive.long }
            assertEquals(st["file_index"]!!.jsonPrimitive.long, parsed.fileIndex)
            assertEquals(st["index"]!!.jsonPrimitive.long, parsed.index)
            assertEquals(st["length"]!!.jsonPrimitive.int, parsed.length)
            Blocks.checkStreamBlock(parsed, fileSizes)
            assertEquals(
                raw.toHexLower(),
                Blocks.packStreamHeader(parsed.fileIndex, parsed.index, parsed.length, parsed.sha256).toHexLower(),
            )
        }
        for (item in root.array("invalid_stream_headers")) {
            val raw = item.jsonObject["header_hex"]!!.jsonPrimitive.content.hexToBytesStrict()
            assertThrows<BlockError> { Blocks.parseStreamHeader(raw) }
        }
        for (item in root.array("check_stream_block_errors")) {
            val bad = item.jsonObject
            val hdr = Blocks.parseStreamHeader(bad["header_hex"]!!.jsonPrimitive.content.hexToBytesStrict())
            val fileSizes = bad.array("file_sizes").map { it.jsonPrimitive.long }
            assertThrows<BlockError> { Blocks.checkStreamBlock(hdr, fileSizes) }
        }
    }
}
