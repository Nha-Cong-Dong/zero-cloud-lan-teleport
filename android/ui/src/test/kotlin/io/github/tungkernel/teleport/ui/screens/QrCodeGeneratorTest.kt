package io.github.tungkernel.teleport.ui.screens

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class QrCodeGeneratorTest {
    @Test
    fun buildPairingQrUriPrefixesTeleportScheme() {
        assertEquals("teleport://192.168.1.42:47123", buildPairingQrUri("192.168.1.42:47123"))
        assertEquals("teleport://192.168.1.42:47123", buildPairingQrUri("teleport://192.168.1.42:47123"))
    }

    @Test
    fun encodeQrPixelsGeneratesBlackAndWhiteModules() {
        val pixels = encodeQrPixels("teleport://192.168.1.42:47123", sizePx = 128)
        assertNotNull(pixels)
        assertEquals(128 * 128, pixels!!.size)
        val distinct = pixels.toSet()
        assertTrue("QR phải có đủ 2 màu đen/trắng", distinct.size == 2)
    }

    @Test
    fun encodeQrPixelsRejectsBlankOrInvalidSize() {
        assertNull(encodeQrPixels("", sizePx = 128))
        assertNull(encodeQrPixels("teleport://10.0.0.1:47123", sizePx = 0))
    }
}
