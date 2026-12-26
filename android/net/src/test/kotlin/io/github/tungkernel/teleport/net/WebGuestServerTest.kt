package io.github.tungkernel.teleport.net

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.StandardCharsets

class WebGuestServerTest {
    @Test
    fun `rejects missing or wrong pin and serves files with valid credentials`() {
        val sampleBytes = "noi dung tep chia se".toByteArray(StandardCharsets.UTF_8)
        var uploadedName = ""
        var uploadedContent = ""
        val server =
            WebGuestServer(
                WebGuestServerConfig(
                    hostAddress = "127.0.0.1",
                    port = 0,
                    token = "0123456789abcdef0123456789abcdef",
                    pin = "123456",
                    deviceName = "Pixel Test",
                    sharedFilesProvider = {
                        listOf(
                            WebGuestSharedFile(
                                id = "f1",
                                name = "hello.txt",
                                sizeBytes = sampleBytes.size.toLong(),
                                openStream = { ByteArrayInputStream(sampleBytes) },
                            ),
                        )
                    },
                    onUpload = { name, stream, _ ->
                        uploadedName = name
                        uploadedContent = stream.readBytes().toString(StandardCharsets.UTF_8)
                        true
                    },
                ),
            )
        val port = server.start()
        try {
            verifyAuthAndDownload(port, server.token)
            verifyUploadSanitization(port, server.token)
            assertEquals("evil.txt", uploadedName)
            assertEquals("du lieu khach gui", uploadedContent)
        } finally {
            server.stop()
        }
    }

    private fun verifyAuthAndDownload(
        port: Int,
        token: String,
    ) {
        val badConn = URL("http://127.0.0.1:$port/api/info").openConnection() as HttpURLConnection
        badConn.setRequestProperty("X-Teleport-Token", token)
        badConn.setRequestProperty("X-Teleport-Pin", "000000")
        assertEquals(403, badConn.responseCode)

        val infoConn = URL("http://127.0.0.1:$port/api/info").openConnection() as HttpURLConnection
        infoConn.setRequestProperty("X-Teleport-Token", token)
        infoConn.setRequestProperty("X-Teleport-Pin", "123456")
        assertEquals(200, infoConn.responseCode)
        assertTrue(infoConn.inputStream.readBytes().toString(StandardCharsets.UTF_8).contains("hello.txt"))

        val dlConn =
            URL("http://127.0.0.1:$port/api/files/f1?token=$token&pin=123456").openConnection() as HttpURLConnection
        assertEquals(200, dlConn.responseCode)
        assertEquals("noi dung tep chia se", dlConn.inputStream.readBytes().toString(StandardCharsets.UTF_8))
    }

    private fun verifyUploadSanitization(
        port: Int,
        token: String,
    ) {
        val upConn =
            URL("http://127.0.0.1:$port/api/upload?name=../../evil.txt").openConnection() as HttpURLConnection
        upConn.requestMethod = "POST"
        upConn.doOutput = true
        upConn.setRequestProperty("X-Teleport-Token", token)
        upConn.setRequestProperty("X-Teleport-Pin", "123456")
        val payload = "du lieu khach gui".toByteArray(StandardCharsets.UTF_8)
        upConn.setFixedLengthStreamingMode(payload.size)
        upConn.outputStream.use { it.write(payload) }
        assertEquals(200, upConn.responseCode)
    }

    @Test
    fun `sanitizeFileName strips traversal and control chars`() {
        assertEquals("report.pdf", WebGuestServer.sanitizeFileName("../nested/report.pdf"))
        assertEquals("upload.bin", WebGuestServer.sanitizeFileName(".."))
        assertEquals("a.txt", WebGuestServer.sanitizeFileName("a\r\n.txt"))
    }
}
