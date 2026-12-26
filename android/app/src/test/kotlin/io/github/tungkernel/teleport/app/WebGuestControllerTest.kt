package io.github.tungkernel.teleport.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.StandardCharsets
import java.nio.file.Files

class WebGuestControllerTest {
    @Test
    fun `starts session saves uploaded files uniquely and stops cleanly`() {
        val tempDir = Files.createTempDirectory("zcl-webguest-app").toFile()
        try {
            val controller =
                WebGuestController(
                    receiveDir = tempDir,
                    deviceNameProvider = { "Android Host" },
                    lanHostProvider = { "127.0.0.1" },
                )
            val state = controller.start(hostAddress = "127.0.0.1", port = 0)
            assertNotNull(controller.session.value)
            assertTrue(state.url.startsWith("http://127.0.0.1:${state.port}/g/"))
            val token = state.url.substringAfterLast("/g/")

            repeat(2) { idx ->
                val conn =
                    URL("http://127.0.0.1:${state.port}/api/upload?name=note.txt").openConnection() as HttpURLConnection
                conn.requestMethod = "POST"
                conn.doOutput = true
                conn.setRequestProperty("X-Teleport-Token", token)
                conn.setRequestProperty("X-Teleport-Pin", state.pin)
                val body = "lan-$idx".toByteArray(StandardCharsets.UTF_8)
                conn.setFixedLengthStreamingMode(body.size)
                conn.outputStream.use { it.write(body) }
                assertEquals(200, conn.responseCode)
            }

            assertEquals(2, controller.session.value?.receivedCount)
            assertEquals("lan-0", File(tempDir, "note.txt").readText())
            assertEquals("lan-1", File(tempDir, "note (1).txt").readText())

            controller.stop()
            assertNull(controller.session.value)
        } finally {
            tempDir.deleteRecursively()
        }
    }
}
