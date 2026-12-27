package io.github.tungkernel.teleport.ui

import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ExportedFile
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferFileSummary
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.ui.components.PreviewImageItem
import io.github.tungkernel.teleport.ui.screens.QrScanPayload
import io.github.tungkernel.teleport.ui.screens.collectChatImageGallery
import io.github.tungkernel.teleport.ui.screens.findGalleryStartIndex
import io.github.tungkernel.teleport.ui.screens.formatPinDisplay
import io.github.tungkernel.teleport.ui.screens.parseTeleportQrPayload
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.ConnectException

class Wave5UiTest {
    @Test
    fun parseTeleportQrPayloadHandlesEndpointsAndLanUrlsOnly() {
        val p1 = parseTeleportQrPayload("teleport://192.168.1.42:45845")
        assertTrue(p1 is QrScanPayload.TeleportPeer)
        val ep1 = (p1 as QrScanPayload.TeleportPeer).endpoint
        assertEquals("192.168.1.42", ep1.ip)
        assertEquals(45845, ep1.port)

        val p2 = parseTeleportQrPayload("http://192.168.137.1:45846/?token=abc")
        assertTrue(p2 is QrScanPayload.WebGuestUrl)

        // Chặn URL công cộng không thuộc dải LAN để tránh chuyển hướng lạ.
        assertNull(parseTeleportQrPayload("https://example.com/phish"))
        assertNull(parseTeleportQrPayload("not-an-address"))
    }

    @Test
    fun formatErrorForUserMapsMvpSection8Categories() {
        val vi = copyForLanguage(AppSettings.LANG_VI)
        assertEquals(
            vi.errIdentityMismatch,
            formatErrorForUser(IllegalStateException("certificate fingerprint mismatch"), vi),
        )
        assertEquals(
            vi.errPeerRejectedTrust,
            formatErrorForUser(IllegalStateException("peer untrusted rejected"), vi),
        )
        assertEquals(
            vi.errProtocolVersionMismatch,
            formatErrorForUser(IllegalStateException("protocol version mismatch"), vi),
        )
        assertEquals(vi.errWifiIsolation, formatErrorForUser(ConnectException("Connection refused"), vi))
    }

    @Test
    fun sortPeersForHomePrioritizesPinnedAndUsesNicknames() {
        val vi = copyForLanguage(AppSettings.LANG_VI)
        val p1 = PeerStatus("id1", "Alpha", "AA:BB", online = true, address = "192.168.1.2", port = 45845)
        val p2 = PeerStatus("id2", "Zeta", "CC:DD", online = false, address = "192.168.1.3", port = 45845)
        val sorted = sortPeersForHome(listOf(p1, p2), emptyList(), emptyList(), pinnedPeerIds = setOf("id2"))
        assertEquals(listOf("id2", "id1"), sorted.map { it.deviceId })
        assertEquals("Máy bàn", displayNameForPeer(p2, mapOf("id2" to "Máy bàn")))
        assertEquals(vi.statusPaused, transferStatusLabel(vi, Direction.SEND, TransferStatus.PAUSED))
    }

    @Test
    fun collectChatImageGalleryOrdersImagesAcrossTransfersAndFindsExactIndex() {
        val snapNewer =
            TransferSnapshot(
                transferId = "tx2",
                peerDeviceId = "p1",
                peerName = "PC",
                direction = Direction.RECEIVE,
                status = TransferStatus.COMPLETED,
                statusMessage = "",
                completedBytes = 200L,
                totalBytes = 200L,
                currentFileIndex = 1,
                totalFiles = 3,
                currentFileName = "c.png",
                exportedFiles =
                    listOf(
                        ExportedFile("b.jpg", "b.jpg", "content://media/2"),
                        ExportedFile("doc.pdf", "doc.pdf", "content://media/99"),
                        ExportedFile("c.png", "c.png", "content://media/3"),
                    ),
                timestampMs = 2_000L,
            )
        val snapOlder =
            TransferSnapshot(
                transferId = "tx1",
                peerDeviceId = "p1",
                peerName = "PC",
                direction = Direction.SEND,
                status = TransferStatus.COMPLETED,
                statusMessage = "",
                completedBytes = 100L,
                totalBytes = 100L,
                currentFileIndex = 0,
                totalFiles = 2,
                currentFileName = "a.png",
                files =
                    listOf(
                        TransferFileSummary("a.png", "a.png", 50L),
                        TransferFileSummary("note.txt", "note.txt", 50L),
                    ),
                timestampMs = 1_000L,
            )
        val gallery =
            collectChatImageGallery(
                transfers = listOf(snapNewer, snapOlder),
                sentImageUris = mapOf("tx1" to listOf("content://media/1", "content://media/98")),
            )
        assertEquals(listOf("a.png", "b.jpg", "c.png"), gallery.map { it.displayName })
        assertEquals(2, findGalleryStartIndex(gallery, PreviewImageItem("content://media/3", "c.png", null, "tx2")))
        assertEquals(0, findGalleryStartIndex(gallery, PreviewImageItem("content://media/1", "a.png", null, "tx1")))
    }

    @Test
    fun webGuestHelpersFormatPinWifiQrAndCopyCleanly() {
        val vi = webGuestCopyFor(AppSettings.LANG_VI)
        val en = webGuestCopyFor(AppSettings.LANG_EN)
        assertTrue(vi.title.isNotBlank())
        assertTrue(en.title.isNotBlank())
        assertEquals("123 456", formatPinDisplay("123456"))
        assertEquals(
            "WIFI:T:WPA;S:My\\;WiFi;P:pa\\:ss;;",
            formatWifiQrPayload("My;WiFi", "pa:ss", "WPA", hidden = false),
        )
        assertEquals(
            "WIFI:T:nopass;S:OpenNet;P:;H:true;;",
            formatWifiQrPayload("OpenNet", "ignored", "nopass", hidden = true),
        )
    }
}
