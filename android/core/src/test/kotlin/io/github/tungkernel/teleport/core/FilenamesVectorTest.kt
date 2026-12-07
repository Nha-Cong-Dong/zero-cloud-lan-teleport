package io.github.tungkernel.teleport.core

import io.github.tungkernel.teleport.core.VectorLoader.array
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.assertThrows

class FilenamesVectorTest {
    @Test
    fun sanitizeDeviceNameFitFallbackAndDedupeMatchVector() {
        val root = VectorLoader.loadObject("filenames.json")
        val c = root["constants"]!!.jsonObject
        assertEquals(c["FALLBACK_MAX_BYTES"]!!.jsonPrimitive.int, Filenames.FALLBACK_MAX_BYTES)
        assertEquals(c["FALLBACK_NAME"]!!.jsonPrimitive.content, Filenames.FALLBACK_NAME)
        assertEquals(c["MAX_NAME_BYTES"]!!.jsonPrimitive.int, Filenames.MAX_NAME_BYTES)
        assertEquals(c["MAX_PATH_DEPTH"]!!.jsonPrimitive.int, Filenames.MAX_PATH_DEPTH)

        for (item in root.array("sanitize_filename")) {
            val s = item.jsonObject
            assertEquals(
                s["expected"]!!.jsonPrimitive.content,
                Filenames.sanitizeFilename(s["input"]!!.jsonPrimitive.content),
            )
        }
        for (item in root.array("sanitize_rel_path")) {
            val s = item.jsonObject
            assertEquals(
                s["expected"]!!.jsonPrimitive.content,
                Filenames.sanitizeRelPath(
                    s["input"]!!.jsonPrimitive.content,
                    maxDepth = s["max_depth"]!!.jsonPrimitive.int,
                ),
            )
        }
        for (item in root.array("is_device_name")) {
            val s = item.jsonObject
            assertEquals(
                s["expected"]!!.jsonPrimitive.boolean,
                Filenames.isDeviceName(s["input"]!!.jsonPrimitive.content),
            )
        }
        for (item in root.array("fit_and_fallback")) {
            val f = item.jsonObject
            val input = f["input"]!!.jsonPrimitive.content
            if (f.containsKey("fit")) {
                assertEquals(
                    f["fit"]!!.jsonPrimitive.content,
                    Filenames.fitFilename(input, f["max_bytes"]!!.jsonPrimitive.int),
                )
            } else {
                assertEquals(f["fallback"]!!.jsonPrimitive.content, Filenames.fallbackFilename(input))
            }
        }
        val namesCase = root["dedupe_offer_names"]!!.jsonObject
        assertEquals(
            namesCase.array("expected").map { it.jsonPrimitive.content },
            Filenames.dedupeOfferNames(namesCase.array("input").map { it.jsonPrimitive.content }),
        )
        val pathsCase = root["dedupe_offer_paths"]!!.jsonObject
        assertEquals(
            pathsCase.array("expected").map { it.jsonPrimitive.content },
            Filenames.dedupeOfferPaths(pathsCase.array("input").map { it.jsonPrimitive.content }),
        )
    }

    @Test
    fun prepareOutgoingValidAndInvalidMatchVector() {
        val root = VectorLoader.loadObject("filenames.json")
        for (item in root.array("prepare_outgoing_valid")) {
            val v = item.jsonObject
            val expected = v["expected"]!!.jsonPrimitive.content
            if (v.containsKey("name")) {
                assertEquals(expected, Filenames.prepareOutgoingName(v["name"]!!.jsonPrimitive.content))
            } else {
                assertEquals(expected, Filenames.prepareOutgoingRelPath(v["rel_path"]!!.jsonPrimitive.content))
            }
        }
        for (item in root.array("prepare_outgoing_invalid")) {
            val bad = item.jsonObject
            val input = bad["input"]!!.jsonPrimitive.content
            if (bad["kind"]!!.jsonPrimitive.content == "name") {
                assertThrows<OutgoingNameError> { Filenames.prepareOutgoingName(input) }
            } else {
                assertThrows<OutgoingNameError> { Filenames.prepareOutgoingRelPath(input) }
            }
        }
    }
}
