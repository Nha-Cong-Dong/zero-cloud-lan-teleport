package io.github.tungkernel.teleport.core

import kotlinx.serialization.json.Json
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import java.io.File

class ProtocolVectorsSmokeTest {
    private val expectedVectorFiles =
        listOf(
            "bitfield.json",
            "blocks.json",
            "clipboard_fp.json",
            "discovery_txt.json",
            "filenames.json",
            "framing.json",
            "merkle.json",
            "messages.json",
            "pairing_code.json",
            "receipts.json",
        )

    @Test
    fun vectorsDirectoryExistsAndContainsAllLockedJsonFiles() {
        val vectorsPath =
            requireNotNull(System.getProperty("teleport.vectorsDir")) {
                "Thiếu system property teleport.vectorsDir"
            }
        val vectorsDir = File(vectorsPath)
        assertTrue(vectorsDir.isDirectory, "Thư mục vector không tồn tại: ${vectorsDir.absolutePath}")

        expectedVectorFiles.forEach { fileName ->
            val file = File(vectorsDir, fileName)
            assertTrue(file.isFile, "Thiếu tệp vector: $fileName")
            val parsed = Json.parseToJsonElement(file.readText(Charsets.UTF_8))
            assertTrue(parsed.toString().isNotEmpty(), "Tệp vector rỗng: $fileName")
        }
    }

    @Test
    fun protocolConstantsMatchLockedV1Contract() {
        assertEquals(1, ProtocolConstants.PROTOCOL_VERSION)
        assertEquals(47474, ProtocolConstants.DEFAULT_PORT)
        assertEquals("teleport-", ProtocolConstants.CN_PREFIX)
        assertEquals("android", ProtocolConstants.OS_NAME)
    }
}
