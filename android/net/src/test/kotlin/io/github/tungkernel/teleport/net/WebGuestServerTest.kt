package io.github.tungkernel.teleport.net

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL
import java.nio.charset.StandardCharsets
import java.nio.file.Files
import java.util.zip.ZipInputStream

class WebGuestServerTest {
    @Test
    fun `serves shared web UI, authenticates via PIN with HttpOnly cookie, and locks after 5 failures`() {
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
                    theme = "dark",
                    accent = "ocean",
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
            verifyPinPageAndLegacyRedirect(port, server.token)
            verifyCookieAuthInfoAndRange(port, server.token)
            verifySanitizedUpload(port, server.token)
            assertEquals("evil.txt", uploadedName)
            assertEquals("du lieu khach gui", uploadedContent)
            verifyBruteForceLockout(port)
        } finally {
            server.stop()
        }
    }

    @Test
    fun `supports resumable chunked upload, ZIP stream, text messaging, and extend guard`() {
        val tempDir = Files.createTempDirectory("zcl-wg-resumable").toFile()
        var savedBytes = ByteArray(0)
        var receivedText = ""
        val sampleA = "alpha-content".toByteArray(StandardCharsets.UTF_8)
        val sampleSvg = "<svg></svg>".toByteArray(StandardCharsets.UTF_8)
        val server =
            WebGuestServer(
                WebGuestServerConfig(
                    hostAddress = "127.0.0.1",
                    port = 0,
                    token = "tok_resumable_1234",
                    pin = "654321",
                    deviceName = "Android Host",
                    inactivityTimeoutSec = 240L,
                    stagingDir = tempDir,
                    sharedFilesProvider = {
                        listOf(
                            WebGuestSharedFile("a1", "a.txt", sampleA.size.toLong(), { ByteArrayInputStream(sampleA) }),
                            WebGuestSharedFile(
                                "s1",
                                "xss.svg",
                                sampleSvg.size.toLong(),
                                { ByteArrayInputStream(sampleSvg) },
                            ),
                        )
                    },
                    onUploadPartReady = { _, _, _, partFile, _ ->
                        savedBytes = partFile.readBytes()
                        WebGuestUploadOutcome(accepted = true, savedName = "big.bin")
                    },
                    onTextReceived = { _, _, txt -> receivedText = txt },
                ),
            )
        val port = server.start()
        try {
            verifySvgGuardAndZip(port, server.token)
            verifyTwoWayText(port, server)
            assertEquals("Xin chao", receivedText)
            verifyResumableChunks(port, server.token)
            assertEquals("HELLOWORLD", savedBytes.toString(StandardCharsets.UTF_8))
            verifyExtendPolicy(port, server.token)
        } finally {
            server.stop()
            tempDir.deleteRecursively()
        }
    }

    @Test
    fun `rejects public IPs and sanitizes filenames`() {
        assertTrue(WebGuestAuthGuard.isAllowedLanAddress(InetAddress.getByName("127.0.0.1")))
        assertTrue(WebGuestAuthGuard.isAllowedLanAddress(InetAddress.getByName("192.168.1.20")))
        assertTrue(WebGuestAuthGuard.isAllowedLanAddress(InetAddress.getByName("100.64.1.2")))
        assertFalse(WebGuestAuthGuard.isAllowedLanAddress(InetAddress.getByName("8.8.8.8")))
        assertEquals("report.pdf", WebGuestServer.sanitizeFileName("../nested/report.pdf"))
        assertEquals("upload.bin", WebGuestServer.sanitizeFileName(".."))
        assertEquals("a.txt", WebGuestServer.sanitizeFileName("a\r\n.txt"))
    }

    private fun verifyPinPageAndLegacyRedirect(
        port: Int,
        token: String,
    ) {
        val pinConn = openConn("http://127.0.0.1:$port/")
        assertEquals(200, pinConn.responseCode)
        assertEquals("nosniff", pinConn.getHeaderField("X-Content-Type-Options"))
        assertEquals("DENY", pinConn.getHeaderField("X-Frame-Options"))
        val pinHtml = pinConn.inputStream.readBytes().toString(StandardCharsets.UTF_8)
        assertTrue(pinHtml.contains("/theme.css"))
        assertTrue(pinHtml.contains("data-accent=\"ocean\""))

        val legacyConn = openConn("http://127.0.0.1:$port/g/$token", followRedirects = false)
        assertEquals(302, legacyConn.responseCode)
        assertEquals("/?token=$token", legacyConn.getHeaderField("Location"))
    }

    private fun verifyCookieAuthInfoAndRange(
        port: Int,
        token: String,
    ) {
        val authOk = openConn("http://127.0.0.1:$port/api/auth", method = "POST")
        authOk.setRequestProperty("Content-Type", "application/json")
        authOk.doOutput = true
        authOk.outputStream.use { it.write("""{"pin":"123456"}""".toByteArray(StandardCharsets.UTF_8)) }
        assertEquals(200, authOk.responseCode)
        val setCookies = authOk.headerFields["Set-Cookie"].orEmpty().joinToString(";")
        assertTrue(setCookies.contains("teleport_token=$token"))
        assertTrue(setCookies.lowercase().contains("httponly"))

        val infoConn = openConn("http://127.0.0.1:$port/api/info")
        infoConn.setRequestProperty("Cookie", "teleport_token=$token")
        assertEquals(200, infoConn.responseCode)
        val infoText = infoConn.inputStream.readBytes().toString(StandardCharsets.UTF_8)
        assertTrue(infoText.contains("hello.txt"))
        assertTrue(infoText.contains("\"hub_enabled\":false"))
        assertTrue(infoText.contains("\"session_id\""))

        val rangeConn = openConn("http://127.0.0.1:$port/api/download/f1?token=$token")
        rangeConn.setRequestProperty("Range", "bytes=0-6")
        assertEquals(206, rangeConn.responseCode)
        assertEquals("noi dun", rangeConn.inputStream.readBytes().toString(StandardCharsets.UTF_8))
    }

    private fun verifySanitizedUpload(
        port: Int,
        token: String,
    ) {
        val upConn = openConn("http://127.0.0.1:$port/api/upload?name=../../evil.txt", method = "POST")
        upConn.setRequestProperty("X-Teleport-Token", token)
        upConn.doOutput = true
        val payload = "du lieu khach gui".toByteArray(StandardCharsets.UTF_8)
        upConn.setFixedLengthStreamingMode(payload.size)
        upConn.outputStream.use { it.write(payload) }
        assertEquals(200, upConn.responseCode)
    }

    private fun verifyBruteForceLockout(port: Int) {
        repeat(4) {
            val bad = openConn("http://127.0.0.1:$port/api/auth", method = "POST")
            bad.doOutput = true
            bad.outputStream.use { it.write("""{"pin":"000000"}""".toByteArray(StandardCharsets.UTF_8)) }
            assertEquals(403, bad.responseCode)
        }
        val locked = openConn("http://127.0.0.1:$port/api/auth", method = "POST")
        locked.doOutput = true
        locked.outputStream.use { it.write("""{"pin":"000000"}""".toByteArray(StandardCharsets.UTF_8)) }
        assertEquals(429, locked.responseCode)
        assertNotNull(locked.getHeaderField("Retry-After"))
    }

    private fun verifySvgGuardAndZip(
        port: Int,
        token: String,
    ) {
        val svgConn = openConn("http://127.0.0.1:$port/api/download/s1?token=$token&inline=1")
        assertEquals(200, svgConn.responseCode)
        assertTrue(svgConn.getHeaderField("Content-Disposition").startsWith("attachment"))

        val zipConn = openConn("http://127.0.0.1:$port/api/download-zip?token=$token")
        assertEquals(200, zipConn.responseCode)
        val entries = mutableListOf<String>()
        ZipInputStream(zipConn.inputStream).use { zis ->
            while (true) {
                val e = zis.nextEntry ?: break
                entries.add(e.name)
            }
        }
        assertEquals(listOf("a.txt", "xss.svg"), entries)
    }

    private fun verifyTwoWayText(
        port: Int,
        server: WebGuestServer,
    ) {
        val hostMsg = server.pushText("Chao tu Android")
        assertEquals("host", hostMsg.sender)
        val postText = openConn("http://127.0.0.1:$port/api/text?token=${server.token}", method = "POST")
        postText.doOutput = true
        postText.outputStream.use { it.write("""{"text":"Xin chao"}""".toByteArray(StandardCharsets.UTF_8)) }
        assertEquals(200, postText.responseCode)
    }

    private fun verifyResumableChunks(
        port: Int,
        token: String,
    ) {
        val cookie = "teleport_token=$token; teleport_peer=aabbccdd11223344"
        val initConn = openConn("http://127.0.0.1:$port/api/upload/init", method = "POST")
        initConn.setRequestProperty("Cookie", cookie)
        initConn.doOutput = true
        initConn.outputStream.use {
            it.write("""{"name":"big.bin","size":10}""".toByteArray(StandardCharsets.UTF_8))
        }
        assertEquals(200, initConn.responseCode)
        val initBody = initConn.inputStream.readBytes().toString(StandardCharsets.UTF_8)
        val uid = WebGuestHttpHelpers.toJsonStringField(initBody, "upload_id")!!

        val c1 = openConn("http://127.0.0.1:$port/api/upload/chunk?id=$uid&offset=0", method = "POST")
        c1.setRequestProperty("Cookie", cookie)
        c1.doOutput = true
        c1.setFixedLengthStreamingMode(5)
        c1.outputStream.use { it.write("HELLO".toByteArray(StandardCharsets.UTF_8)) }
        assertEquals(200, c1.responseCode)

        val c2 = openConn("http://127.0.0.1:$port/api/upload/chunk?id=$uid&offset=5", method = "POST")
        c2.setRequestProperty("Cookie", cookie)
        c2.doOutput = true
        c2.setFixedLengthStreamingMode(5)
        c2.outputStream.use { it.write("WORLD".toByteArray(StandardCharsets.UTF_8)) }
        assertEquals(200, c2.responseCode)

        val fin = openConn("http://127.0.0.1:$port/api/upload/finish?id=$uid", method = "POST")
        fin.setRequestProperty("Cookie", cookie)
        fin.doOutput = true
        fin.outputStream.use { it.write("{}".toByteArray(StandardCharsets.UTF_8)) }
        assertEquals(200, fin.responseCode)
    }

    private fun verifyExtendPolicy(
        port: Int,
        token: String,
    ) {
        val ext1 = openConn("http://127.0.0.1:$port/api/session/extend?token=$token", method = "POST")
        ext1.doOutput = true
        ext1.outputStream.use { it.write("{}".toByteArray(StandardCharsets.UTF_8)) }
        assertEquals(200, ext1.responseCode)

        val ext2 = openConn("http://127.0.0.1:$port/api/session/extend?token=$token", method = "POST")
        ext2.doOutput = true
        ext2.outputStream.use { it.write("{}".toByteArray(StandardCharsets.UTF_8)) }
        assertEquals(400, ext2.responseCode)
    }

    private fun openConn(
        url: String,
        method: String = "GET",
        followRedirects: Boolean = true,
    ): HttpURLConnection =
        (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            instanceFollowRedirects = followRedirects
            connectTimeout = 5000
            readTimeout = 5000
        }
}
