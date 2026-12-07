package io.github.tungkernel.teleport.core

import io.github.tungkernel.teleport.core.VectorLoader.array
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test

class ReceiptsDeltaVectorTest {
    @Test
    fun deltaHelpersAndReceiptCanonicalPayloadMatchVector() {
        val root = VectorLoader.loadObject("receipts.json")
        val delta = root["delta"]!!.jsonObject
        val dc = delta["constants"]!!.jsonObject
        assertEquals(dc["DELTA_BATCH_SIZE"]!!.jsonPrimitive.int, Delta.DELTA_BATCH_SIZE)
        assertEquals(dc["DELTA_SAMPLE_THRESHOLD"]!!.jsonPrimitive.int, Delta.DELTA_SAMPLE_THRESHOLD)

        for (item in delta.array("sample_block_indices")) {
            val s = item.jsonObject
            assertEquals(
                s.array("expected").map { it.jsonPrimitive.int },
                Delta.sampleBlockIndices(s["total_blocks"]!!.jsonPrimitive.int),
            )
        }
        for (item in delta.array("remaining_batches")) {
            val r = item.jsonObject
            val expected =
                r.array("expected").map { row ->
                    (row as kotlinx.serialization.json.JsonArray).map { it.jsonPrimitive.int }
                }
            assertEquals(
                expected,
                Delta.remainingBatches(
                    totalBlocks = r["total_blocks"]!!.jsonPrimitive.int,
                    probed = r.array("probed").map { it.jsonPrimitive.int },
                    batchSize = r["batch_size"]!!.jsonPrimitive.int,
                ),
            )
        }
        for (item in delta.array("delta_lookup_key")) {
            val k = item.jsonObject
            assertEquals(
                k["expected"]!!.jsonPrimitive.content,
                Delta.deltaLookupKey(k["name"]!!.jsonPrimitive.content, k["rel_path"]!!.jsonPrimitive.content),
            )
        }
        val deltaJson = delta["delta_index_json_utf8"]!!.jsonPrimitive.content
        val decodedEntries = Delta.decodeDeltaIndex(deltaJson.toByteArray(Charsets.UTF_8))
        assertEquals(2, decodedEntries.size)
        assertEquals(decodedEntries, Delta.decodeDeltaIndex(Delta.encodeDeltaIndex(decodedEntries)))

        val recVec = root["receipt"]!!.jsonObject
        val recBytes = recVec["encoded_json_utf8"]!!.jsonPrimitive.content.toByteArray(Charsets.UTF_8)
        val rec = Receipts.decodeReceipt(recBytes)
        assertEquals(
            recVec["canonical_payload_hex"]!!.jsonPrimitive.content,
            Receipts.canonicalPayloadBytes(rec.payload).toHexLower(),
        )
        assertEquals(rec, Receipts.decodeReceipt(Receipts.encodeReceipt(rec)))
    }
}
