package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Complete
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.Merkle
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.Offer
import io.github.tungkernel.teleport.core.Resume
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.core.toHexLower
import io.github.tungkernel.teleport.net.NoOpSocketBinder
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.rules.Timeout
import java.util.Collections
import java.util.concurrent.TimeUnit

class ResumeSequenceTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout(TIMEOUT_SEC, TimeUnit.SECONDS)

    @Test
    fun incomingResumesAcrossMultipleTransfersUseStrictlyIncreasingSeq() =
        runBlocking {
            val harness = createHarness()
            try {
                val tx1 = "1".repeat(HEX32_LEN)
                val tx2 = "2".repeat(HEX32_LEN)
                val tx3 = "3".repeat(HEX32_LEN)

                completeTwoFileTransfer(harness, tx1)
                harness.sendOffer(tx2, listOf(FileEntry("batch2.png", 1024L, 2_000L, "batch2.png")))
                harness.sendOffer(tx3, listOf(FileEntry("batch3.png", 2048L, 3_000L, "batch3.png")))
                awaitCondition { harness.sentResumes.size >= 4 }

                val seqs = harness.sentResumes.map { it.seq }
                assertEquals(listOf(tx1, tx1, tx2, tx3), harness.sentResumes.map { it.transferId })
                for (i in 1 until seqs.size) {
                    assertTrue(
                        "Resume.seq phải tăng nghiêm ngặt giữa mọi lượt trên cùng peer, nhận $seqs",
                        seqs[i] > seqs[i - 1],
                    )
                }
            } finally {
                harness.engine.shutdown()
            }
        }

    private suspend fun completeTwoFileTransfer(
        harness: SeqHarness,
        txId: String,
    ) {
        val emptyRoot = Merkle.EMPTY_ROOT.toHexLower()
        harness.sendOffer(
            txId,
            listOf(
                FileEntry("first.png", 0L, 1_000L, "first.png"),
                FileEntry("second.png", 0L, 1_000L, "second.png"),
            ),
        )
        awaitCondition { harness.sentResumes.any { it.transferId == txId && it.fileIndex == 0 } }
        harness.engine.onControlMessage(harness.peerId, PEER_NAME, Complete(txId, 0, emptyRoot))
        awaitCondition { harness.sentResumes.any { it.transferId == txId && it.fileIndex == 1 } }
        harness.engine.onControlMessage(harness.peerId, PEER_NAME, Complete(txId, 1, emptyRoot))
        withTimeout(WAIT_TIMEOUT_MS) {
            harness.engine.transfers.first { list ->
                list.any { it.transferId == txId && it.status == TransferStatus.COMPLETED }
            }
        }
    }

    private suspend fun awaitCondition(predicate: () -> Boolean) {
        withTimeout(WAIT_TIMEOUT_MS) {
            while (!predicate()) {
                delay(POLL_MS)
            }
        }
    }

    private fun createHarness(): SeqHarness {
        val wrapper = PassthroughKeyWrapper()
        val idLocal = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("cfgLocal"), wrapper)
        val idPeer = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("cfgPeer"), wrapper)
        val peerCert = DeviceIdentity.peerCertFromPem(idPeer.certPem)
        val sentResumes = Collections.synchronizedList(ArrayList<Resume>())
        val endpoint =
            ConnectedPeerEndpoint(
                peerDeviceId = idPeer.deviceId,
                peerName = PEER_NAME,
                address = LOOPBACK_IP,
                port = TEST_PORT,
                peerCert = peerCert,
                controlIsServer = true,
            )
        val link =
            object : ControlLinkProvider {
                override suspend fun sendControl(
                    peerDeviceId: String,
                    message: WireMessage,
                ) {
                    if (message is Resume) {
                        sentResumes.add(message)
                    }
                }

                override fun currentPeerEndpoint(peerDeviceId: String): ConnectedPeerEndpoint? =
                    if (peerDeviceId == idPeer.deviceId) endpoint else null
            }
        val outDir = tempFolder.newFolder("out")
        val engine =
            TransferEngine(
                TransferEngineConfig(
                    identity = idLocal,
                    keyWrapper = wrapper,
                    localHelloProvider = {
                        Hello(
                            protocol = MessageRules.PROTOCOL_VERSION,
                            appVersion = APP_VERSION,
                            deviceId = idLocal.deviceId,
                            name = "Android",
                            os = "android",
                        )
                    },
                    stagingRoot = tempFolder.newFolder("stg"),
                    exporterProvider = { DirectoryReceiveExporter(outDir) },
                    diskExecutor = DiskExecutor(),
                    controlLink = link,
                    settingsProvider = { AppSettings(autoAccept = true) },
                    socketBinder = NoOpSocketBinder,
                ),
            )
        return SeqHarness(engine, idPeer.deviceId, sentResumes)
    }

    private class SeqHarness(
        val engine: TransferEngine,
        val peerId: String,
        val sentResumes: MutableList<Resume>,
    ) {
        fun sendOffer(
            transferId: String,
            files: List<FileEntry>,
        ) {
            engine.onControlMessage(
                peerId,
                PEER_NAME,
                Offer(transferId = transferId, blockSize = Blocks.BLOCK_SIZE, files = files),
            )
        }
    }

    companion object {
        private const val LOOPBACK_IP = "127.0.0.1"
        private const val TEST_PORT = 55555
        private const val PEER_NAME = "Desktop"
        private const val APP_VERSION = "2.2.0"
        private const val HEX32_LEN = 32
        private const val TIMEOUT_SEC = 30L
        private const val WAIT_TIMEOUT_MS = 10_000L
        private const val POLL_MS = 20L
    }
}
