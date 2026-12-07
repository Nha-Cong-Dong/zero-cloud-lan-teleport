package io.github.tungkernel.teleport.core

import io.github.tungkernel.teleport.core.VectorLoader.array
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test

class ClipboardVectorTest {
    @Test
    fun normalizeAndFingerprintsMatchVector() {
        val root = VectorLoader.loadObject("clipboard_fp.json")
        val c = root["constants"]!!.jsonObject
        assertEquals(c["MAX_CLIP_MESSAGE_SIZE"]!!.jsonPrimitive.int, ClipboardCodec.MAX_CLIP_MESSAGE_SIZE)
        assertEquals(c["MAX_PNG_BYTES"]!!.jsonPrimitive.int, ClipboardCodec.MAX_PNG_BYTES)
        assertEquals(c["MAX_TEXT_BYTES"]!!.jsonPrimitive.int, ClipboardCodec.MAX_TEXT_BYTES)
        assertEquals(c["PNG_FRAGMENT_BYTES"]!!.jsonPrimitive.int, ClipboardCodec.PNG_FRAGMENT_BYTES)

        for (item in root.array("normalize_text")) {
            val n = item.jsonObject
            val cps = n.array("input_codepoints").map { it.jsonPrimitive.int }.toIntArray()
            assertEquals(n["expected"]!!.jsonPrimitive.content, ClipboardCodec.normalizeCodepoints(cps))
        }
        for (item in root.array("text_fingerprints")) {
            val tf = item.jsonObject
            assertEquals(
                tf["sha256"]!!.jsonPrimitive.content,
                ClipboardCodec.textFingerprint(tf["text"]!!.jsonPrimitive.content),
            )
        }
        val img = root["image_fingerprint"]!!.jsonObject
        assertEquals(
            img["sha256"]!!.jsonPrimitive.content,
            ClipboardCodec.imageFingerprint(
                width = img["width"]!!.jsonPrimitive.int,
                height = img["height"]!!.jsonPrimitive.int,
                pixelFormat = img["pixel_format"]!!.jsonPrimitive.content,
                pixels = img["pixels_hex"]!!.jsonPrimitive.content.hexToBytesStrict(),
            ),
        )
    }

    @Test
    fun sensitiveSplitAssembleAndLoopGuardMatchVector() {
        val root = VectorLoader.loadObject("clipboard_fp.json")
        for (item in root.array("is_sensitive")) {
            val s = item.jsonObject
            val dwords =
                s["dword_values_hex"]!!.jsonObject.mapValues { (_, v) ->
                    v.jsonPrimitive.content.hexToBytesStrict()
                }
            val formats = s.array("formats").map { it.jsonPrimitive.content }
            assertEquals(s["expected"]!!.jsonPrimitive.boolean, ClipboardCodec.isSensitive(formats) { dwords[it] })
        }

        val asm = ClipAssembler()
        val deviceId = "54bdced00f05599a41ddf4d5feea7beb"
        for (item in root.array("split_clip")) {
            val sc = item.jsonObject
            val clipId = sc["clip_id"]!!.jsonPrimitive.content
            val kind = sc["kind"]!!.jsonPrimitive.content
            val actualChunks =
                if (kind == ClipKind.TEXT.wire) {
                    ClipboardCodec.splitTextClip(clipId, sc["text"]!!.jsonPrimitive.content)
                } else {
                    ClipboardCodec.splitPngClip(clipId, decodeBase64Strict(sc["png_base64"]!!.jsonPrimitive.content))
                }
            val expectedChunks = sc.array("chunks").map { Messages.parseMessage(it.jsonObject) as Clipboard }
            assertEquals(expectedChunks, actualChunks)
            val events = actualChunks.flatMap { chunk -> asm.feed(deviceId, chunk, 1.0) }
            assertEquals(1, events.size)
            assertTrue(events.single() is ClipReady)
        }
        val guard = LoopGuard()
        assertTrue(guard.localChanged(ClipboardCodec.textFingerprint("a")))
        assertFalse(guard.localChanged(ClipboardCodec.textFingerprint("a")))
    }
}
