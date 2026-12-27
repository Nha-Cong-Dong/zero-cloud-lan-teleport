package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.net.WebGuestScope
import io.github.tungkernel.teleport.net.WebGuestSharedFile
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.StandardCharsets
import java.nio.file.Files

class WebGuestControllerTest {
    @Test
    fun `starts session exports uploads cleanly shares files supports text and stops cleanly`() {
        val tempDir = Files.createTempDirectory("zcl-webguest-app").toFile()
        val stagingDir = Files.createTempDirectory("zcl-webguest-stg").toFile()
        var runningSignal = false
        try {
            val controller =
                WebGuestController(
                    receiveDir = tempDir,
                    deviceNameProvider = { "Android Host" },
                    lanHostProvider = { "127.0.0.1" },
                    stagingDir = stagingDir,
                    exporterProvider = { DirectoryReceiveExporter(tempDir) },
                    onRunningChanged = { runningSignal = it },
                )
            val state = controller.start(hostAddress = "127.0.0.1", port = 0)
            assertTrue(runningSignal)
            assertNotNull(controller.session.value)
            assertTrue(state.url.startsWith("http://127.0.0.1:${state.port}/?token="))
            assertEquals("http://127.0.0.1:${state.port}", state.shortUrl)
            val token = state.url.substringAfter("?token=")

            // 1. Chia sẻ file từ Android sang trình duyệt & xác nhận tăng lượt tải
            verifyShareAndDownload(controller, state, token)

            // 2. Upload 2 file cùng tên -> xuất sạch qua ReceiveExporter, không để lại .part rác
            verifyUniqueUploads(controller, state, token, tempDir, stagingDir)

            // 3. Nhắn tin văn bản 2 chiều và đổi IP hiển thị nóng
            assertTrue(controller.sendText("Xin chao trinh duyet"))
            assertTrue(
                controller.session.value!!.timeline.any {
                    it is WebGuestTimelineItem.TextMessage && it.fromHost && it.text == "Xin chao trinh duyet"
                },
            )
            controller.updateDisplayIp("192.168.1.99")
            assertEquals("http://192.168.1.99:${state.port}", controller.session.value?.shortUrl)

            controller.stop()
            assertNull(controller.session.value)
            assertEquals(false, runningSignal)
        } finally {
            tempDir.deleteRecursively()
            stagingDir.deleteRecursively()
        }
    }

    private fun verifyShareAndDownload(
        controller: WebGuestController,
        state: WebGuestSessionState,
        token: String,
    ) {
        val sharedPayload = "du lieu tu dien thoai".toByteArray(StandardCharsets.UTF_8)
        controller.addSharedFiles(
            listOf(
                WebGuestSharedFile(
                    id = "photo1",
                    name = "anh.txt",
                    sizeBytes = sharedPayload.size.toLong(),
                    openStream = { ByteArrayInputStream(sharedPayload) },
                ),
            ),
        )
        val dlUrl = "http://127.0.0.1:${state.port}/api/download/photo1?token=$token"
        val dlConn = URL(dlUrl).openConnection() as HttpURLConnection
        assertEquals(200, dlConn.responseCode)
        assertEquals("du lieu tu dien thoai", dlConn.inputStream.readBytes().toString(StandardCharsets.UTF_8))
        assertEquals(1, controller.session.value?.sharedItems?.firstOrNull()?.downloadCount)
    }

    private fun verifyUniqueUploads(
        controller: WebGuestController,
        state: WebGuestSessionState,
        token: String,
        tempDir: File,
        stagingDir: File,
    ) {
        repeat(2) { idx ->
            val upUrl = "http://127.0.0.1:${state.port}/api/upload?name=note.txt"
            val conn = URL(upUrl).openConnection() as HttpURLConnection
            conn.requestMethod = "POST"
            conn.doOutput = true
            conn.setRequestProperty("X-Teleport-Token", token)
            val body = "lan-$idx".toByteArray(StandardCharsets.UTF_8)
            conn.setFixedLengthStreamingMode(body.size)
            conn.outputStream.use { it.write(body) }
            assertEquals(200, conn.responseCode)
        }
        assertEquals(2, controller.session.value?.receivedCount)
        assertEquals("lan-0", File(tempDir, "note.txt").readText())
        assertEquals("lan-1", File(tempDir, "note (1).txt").readText())
        assertTrue(stagingDir.listFiles().orEmpty().none { it.name.endsWith(".part") })
    }

    @Test
    fun `drop_only separates uploads by guest subfolder`() {
        val tempDir = Files.createTempDirectory("zcl-webguest-drop").toFile()
        val stagingDir = Files.createTempDirectory("zcl-webguest-drop-stg").toFile()
        try {
            val controller =
                WebGuestController(
                    receiveDir = tempDir,
                    deviceNameProvider = { "Phong Thu" },
                    lanHostProvider = { "127.0.0.1" },
                    stagingDir = stagingDir,
                    exporterProvider = { DirectoryReceiveExporter(tempDir) },
                )
            val state =
                controller.start(
                    hostAddress = "127.0.0.1",
                    port = 0,
                    scope = WebGuestScope.DROP_ONLY,
                )
            val token = state.url.substringAfter("?token=")
            val cookie = "teleport_token=$token; teleport_peer=1122334455667788"

            val reg =
                URL("http://127.0.0.1:${state.port}/api/peers/register").openConnection() as HttpURLConnection
            reg.requestMethod = "POST"
            reg.doOutput = true
            reg.setRequestProperty("Cookie", cookie)
            reg.outputStream.use { it.write("""{"name":"Minh"}""".toByteArray(StandardCharsets.UTF_8)) }
            assertEquals(200, reg.responseCode)

            val up =
                URL("http://127.0.0.1:${state.port}/api/upload?name=bai.txt").openConnection() as HttpURLConnection
            up.requestMethod = "POST"
            up.doOutput = true
            up.setRequestProperty("Cookie", cookie)
            val payload = "nop bai".toByteArray(StandardCharsets.UTF_8)
            up.setFixedLengthStreamingMode(payload.size)
            up.outputStream.use { it.write(payload) }
            assertEquals(200, up.responseCode)
            assertEquals("nop bai", File(tempDir, "Minh/bai.txt").readText())
            controller.stop()
        } finally {
            tempDir.deleteRecursively()
            stagingDir.deleteRecursively()
        }
    }
}
