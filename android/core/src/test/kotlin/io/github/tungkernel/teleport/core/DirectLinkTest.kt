package io.github.tungkernel.teleport.core

import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertNull
import org.junit.jupiter.api.Assertions.assertThrows
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test

class DirectLinkTest {
    private fun sampleEndpoint(): DirectEndpoint =
        DirectEndpoint(
            ssid = "DIRECT-ZP-Teleport 5G",
            passphrase = "pass-word-1234",
            ipv4 = "192.168.49.1",
            port = 47474,
            deviceIdPrefix = "a1b2c3d4",
            certFingerprintPrefix = "0123456789abcdef",
            bssid = "aa:bb:cc:dd:ee:ff",
            expiresAtEpochSeconds = 1700000120L,
        )

    @Test
    fun `uri encode decode roundtrip`() {
        val ep = sampleEndpoint()
        val uri = DirectLinkUri.encode(ep)
        assertTrue(uri.startsWith("teleport-direct://v1?"))
        assertTrue(uri.contains("DIRECT-ZP-Teleport%205G"))
        assertEquals(ep, DirectLinkUri.decode(uri))
    }

    @Test
    fun `validation rejects non local ip and short passphrase`() {
        assertThrows(DirectLinkException::class.java) {
            sampleEndpoint().copy(ipv4 = "8.8.8.8")
        }
        assertThrows(DirectLinkException::class.java) {
            sampleEndpoint().copy(passphrase = "short")
        }
    }

    @Test
    fun `host session transitions and auto timeout`() {
        val session = DirectLinkSession()
        assertEquals(DirectLinkPhase.IDLE, session.phase)

        val startActions = session.startHost(nowSeconds = 100.0, idleTimeoutSeconds = 120.0)
        assertEquals(listOf(DirectLinkAction.StartHost), startActions)
        assertEquals(DirectLinkPhase.STARTING_HOST, session.phase)

        val ep = sampleEndpoint()
        session.hostStarted(ep, nowSeconds = 102.0)
        assertEquals(DirectLinkPhase.HOSTING, session.phase)
        assertEquals(222.0, session.nextDeadline())

        session.peerConnected()
        assertEquals(DirectLinkPhase.ACTIVE, session.phase)
        assertNull(session.nextDeadline())

        session.peerDisconnected(nowSeconds = 300.0)
        assertEquals(DirectLinkPhase.HOSTING, session.phase)
        assertEquals(420.0, session.nextDeadline())

        val timeoutActions = session.tick(nowSeconds = 420.0)
        assertEquals(listOf(DirectLinkAction.StopHost("timeout")), timeoutActions)
        assertEquals(DirectLinkPhase.TEARING_DOWN, session.phase)

        session.stopped()
        assertEquals(DirectLinkPhase.IDLE, session.phase)
    }

    @Test
    fun `uri decode accepts v1 slash prefix and unencoded utf8 ssid`() {
        val rawUri =
            "teleport-direct://v1/?s=Điểm phát 5G&p=pass-word-1234" +
                "&h=192.168.49.1&n=47474&d=a1b2c3d4&f=0123456789abcdef"
        val decoded = DirectLinkUri.decode(rawUri)
        assertEquals("Điểm phát 5G", decoded.ssid)
        assertEquals("192.168.49.1", decoded.ipv4)
        assertEquals(47474, decoded.port)
    }

    @Test
    fun `filenames maxDepth preserves final filename segment`() {
        assertEquals("a/b/c/leaf.txt", Filenames.sanitizeRelPath("a/b/c/d/e/leaf.txt", maxDepth = 4))
    }

    @Test
    fun `offer assembler supports discard, ttl prune, and total files cap`() {
        val assembler = OfferAssembler(maxPending = 2, maxTotalFiles = 4, ttlSeconds = 30.0)
        val h1 =
            Offer(
                transferId = "1".repeat(32),
                blockSize = Blocks.BLOCK_SIZE,
                files = emptyList(),
                totalFiles = 2,
                manifestChunks = 2,
            )
        assertNull(assembler.feed(h1, nowSeconds = 10.0))
        assembler.discard(h1.transferId)

        val h2 = h1.copy(transferId = "2".repeat(32), totalFiles = 2)
        assertNull(assembler.feed(h2, nowSeconds = 20.0))
        assertEquals(1, assembler.prune(nowSeconds = 60.0))

        val h3 = h1.copy(transferId = "3".repeat(32), totalFiles = 3)
        assertNull(assembler.feed(h3, nowSeconds = 70.0))
        val h4 = h1.copy(transferId = "4".repeat(32), totalFiles = 2)
        assertThrows(MessageError::class.java) {
            assembler.feed(h4, nowSeconds = 71.0)
        }
    }
}
