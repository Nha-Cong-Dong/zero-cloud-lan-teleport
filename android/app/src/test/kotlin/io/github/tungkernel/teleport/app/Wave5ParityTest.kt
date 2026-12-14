package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.ClipKind
import io.github.tungkernel.teleport.core.ClipboardCodec
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.ReceiptFile
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class Wave5ParityTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @Test
    fun tombstoneStorePersistsAndRespectsTtl() {
        val dir = tempFolder.newFolder("tombstones")
        val now = System.currentTimeMillis()
        val store1 = TombstoneStore(dir)
        store1.record("0123456789abcdef0123456789abcdef", now)
        assertTrue(store1.contains("0123456789abcdef0123456789abcdef", now + 1000L))
        assertFalse(
            store1.contains(
                "0123456789abcdef0123456789abcdef",
                now + TombstoneStore.TOMBSTONE_TTL_MS + 1L,
            ),
        )

        val store2 = TombstoneStore(dir)
        assertTrue(store2.contains("0123456789abcdef0123456789abcdef", now + 5000L))
    }

    @Test
    fun receiptStoreCreatesAndVerifiesEcdsaP256Signature() {
        val cfg = tempFolder.newFolder("receipt_cfg")
        val wrapper = PassthroughKeyWrapper()
        val identity = DeviceIdentity.loadOrCreateIdentity(cfg, wrapper)
        val tid = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        val peerId = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        val files =
            listOf(
                ReceiptFile(
                    name = "docs/report.pdf",
                    size = 4096L,
                    merkleRoot = "c".repeat(64),
                ),
            )
        val saved =
            ReceiptStore.createAndSave(
                configDir = cfg,
                identity = identity,
                keyWrapper = wrapper,
                request =
                    ReceiptSaveRequest(
                        transferId = tid,
                        direction = Direction.RECEIVE,
                        peerDeviceId = peerId,
                        peerName = "Desktop PC",
                        files = files,
                    ),
            )
        assertNotNull(saved)
        val listed = ReceiptStore.listSaved(cfg)
        assertEquals(1, listed.size)

        val verified = ReceiptStore.verifyFile(saved!!, identity.fingerprint, emptySet())
        assertTrue(verified.valid)
        assertTrue(verified.signatureOk)
        assertEquals(true, verified.trustedSigner)
        assertEquals(1, verified.receipt?.payload?.files?.size)

        // Sửa 1 byte trong JSON chữ ký phải làm xác minh thất bại.
        val tampered = saved.readText().replace("Desktop PC", "Fake PC").toByteArray(Charsets.UTF_8)
        val bad = ReceiptStore.verifyBytes(tampered, identity.fingerprint, emptySet())
        assertFalse(bad.valid)
        assertFalse(bad.signatureOk)
    }

    @Test
    fun deltaIndexStoreProbesAndEvaluatesMatchingBlocks() {
        val cfg = tempFolder.newFolder("delta_cfg")
        val basisFile = File(tempFolder.newFolder("basis"), "archive.bin")
        val block0 = ByteArray(Blocks.BLOCK_SIZE) { 0x11 }
        val block1 = ByteArray(Blocks.BLOCK_SIZE) { 0x22 }
        basisFile.writeBytes(block0 + block1)

        val store = DeltaIndexStore(cfg)
        store.record("archive.bin", "archive.bin", basisFile)
        val lookedUp = store.lookupBasis("archive.bin", "archive.bin")
        assertEquals(basisFile.absolutePath, lookedUp?.absolutePath)

        val probe =
            store.buildProbeForIndices(
                transferId = "11111111111111111111111111111111",
                fileIndex = 0,
                seq = 1L,
                basisFile = basisFile,
                targetSize = basisFile.length(),
                indices = listOf(0, 1),
            )
        assertNotNull(probe)

        val updatedFile = File(tempFolder.newFolder("src"), "archive.bin")
        val changedBlock1 = ByteArray(Blocks.BLOCK_SIZE) { 0x33 }
        updatedFile.writeBytes(block0 + changedBlock1)
        val matched = store.evaluateProbe(LocalFileSource(updatedFile), probe!!)
        assertEquals(listOf(0), matched)
    }

    @Test
    fun clipboardSyncManagerReassemblesAndEnforcesPerPeerOptIn() =
        runBlocking {
            val peerId = "1234567890abcdef1234567890abcdef"
            var allowed = false
            val sent = ArrayList<io.github.tungkernel.teleport.core.Clipboard>()
            val mgr =
                ClipboardSyncManager(
                    settingsProvider = {
                        AppSettings(clipboardPeerIds = if (allowed) setOf(peerId) else emptySet())
                    },
                    sendControl = { _, msg -> sent.add(msg) },
                )
            var receivedText: String? = null
            mgr.setOnRemoteClipReady { ready, _ ->
                if (ready.kind == ClipKind.TEXT) receivedText = ready.textContent
            }

            val chunks = ClipboardCodec.splitTextClip("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "Xin chào LAN")
            chunks.forEach { mgr.onIncomingMessage(peerId, "Laptop", it) }
            assertEquals(null, receivedText)

            allowed = true
            val chunks2 = ClipboardCodec.splitTextClip("bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "Xin chào LAN 2")
            chunks2.forEach { mgr.onIncomingMessage(peerId, "Laptop", it) }
            assertEquals("Xin chào LAN 2", receivedText)
            assertEquals(1, mgr.history.value.size)

            assertTrue(mgr.pushText(peerId, "Laptop", "Nội dung đẩy đi"))
            assertTrue(sent.isNotEmpty())
            assertEquals(2, mgr.history.value.size)
            mgr.clearHistory()
            assertTrue(mgr.history.value.isEmpty())
        }

    @Test
    fun appSettingsPersistsWave5FieldsWithBackwardsCompatibility() {
        val dir = tempFolder.newFolder("settings_w5")
        val saved =
            AppSettings(
                deviceName = "Pixel 9",
                visible = false,
                stealth = false,
                deltaSyncEnabled = false,
                clipboardPeerIds = setOf("peer_a"),
                pinnedPeerIds = setOf("peer_b"),
                peerNicknames = mapOf("peer_b" to "Máy bàn"),
                peerReceiveTreeUris = mapOf("peer_b" to "content://tree/custom"),
            )
        AppSettingsStore.save(dir, saved)
        val loaded = AppSettingsStore.load(dir)
        assertEquals(saved, loaded)
    }

    private fun buildNode(
        rootDir: File,
        outDir: File,
        wrapper: PassthroughKeyWrapper,
    ): TeleportNode =
        TeleportNode(
            TeleportNodeConfig(
                configDir = File(rootDir, "cfg"),
                stagingDir = File(rootDir, "stg"),
                keyWrapper = wrapper,
                exporterProvider = { DirectoryReceiveExporter(outDir) },
            ),
        )

    private suspend fun seedMutualTrust(
        dirA: File,
        outA: File,
        dirB: File,
        outB: File,
        wrapper: PassthroughKeyWrapper,
    ) {
        val nodeA = buildNode(dirA, outA, wrapper)
        val nodeB = buildNode(dirB, outB, wrapper)
        try {
            nodeB.start("127.0.0.1", 0)
            nodeA.start("127.0.0.1", 0)
            io.github.tungkernel.teleport.trust.TrustStore.load(File(dirA, "cfg"))
                .add(DeviceIdentity.peerCertFromPem(nodeB.identity.certPem), "NodeB")
            io.github.tungkernel.teleport.trust.TrustStore.load(File(dirB, "cfg"))
                .add(DeviceIdentity.peerCertFromPem(nodeA.identity.certPem), "NodeA")
        } finally {
            runCatching { nodeA.stop() }
            runCatching { nodeB.stop() }
        }
    }

    @Test
    fun offlineChatAndFileQueueDeliverAutomaticallyOnceConnected() =
        runBlocking {
            val dirA = tempFolder.newFolder("nodeA")
            val dirB = tempFolder.newFolder("nodeB")
            val outA = tempFolder.newFolder("outA")
            val outB = tempFolder.newFolder("outB")
            val wrapper = PassthroughKeyWrapper()
            seedMutualTrust(dirA, outA, dirB, outB, wrapper)

            val nodeA = buildNode(dirA, outA, wrapper)
            val nodeB = buildNode(dirB, outB, wrapper)
            try {
                val portB = nodeB.start("127.0.0.1", 0)
                nodeA.start("127.0.0.1", 0)
                nodeB.updateSettings { it.copy(autoAccept = true) }
                val idB = nodeB.identity.deviceId

                nodeA.sendChatText(idB, "Tin xếp hàng ngoại tuyến")
                assertEquals(ChatEntry.STATUS_QUEUED, nodeA.chatMessages.value.last().status)

                val srcFile =
                    File(tempFolder.newFolder("queued_src"), "queued.txt").apply {
                        writeText("hello offline queue")
                    }
                val txId = nodeA.sendFiles(idB, listOf(LocalFileSource(srcFile)))
                assertEquals(TransferStatus.QUEUED, nodeA.transfers.value.first { it.transferId == txId }.status)

                nodeA.connectPeer(idB, listOf("127.0.0.1"), portB)
                withTimeout(15_000L) {
                    nodeB.chatMessages.first { list ->
                        list.any { it.text == "Tin xếp hàng ngoại tuyến" }
                    }
                    nodeB.transfers.first { list ->
                        list.any { it.transferId == txId && it.status == TransferStatus.COMPLETED }
                    }
                    nodeA.transfers.first { list ->
                        list.any { it.transferId == txId && it.status == TransferStatus.COMPLETED }
                    }
                }
                assertEquals(ChatEntry.STATUS_SENT, nodeA.chatMessages.value.last().status)
                assertTrue(File(outB, "queued.txt").isFile)
                assertTrue(MessageRules.CAP_PAUSE_V1 in buildLocalHello(idB, "NodeB", "2.2.0", "android").capabilities)
            } finally {
                nodeA.stop()
                nodeB.stop()
            }
        }
}
