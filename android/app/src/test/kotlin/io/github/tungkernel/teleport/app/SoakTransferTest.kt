package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.rules.Timeout
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/** Kiểm thử sức bền 50 lượt truyền tệp liên tiếp hai chiều (G5 soak test). */
class SoakTransferTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout(GLOBAL_TIMEOUT_SEC, TimeUnit.SECONDS)

    @Test
    fun fiftySequentialBidirectionalTransfersRemainReliableAndClean() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val dirA = tempFolder.newFolder("soakCfgA")
            val dirB = tempFolder.newFolder("soakCfgB")
            val stageA = tempFolder.newFolder("soakStgA")
            val stageB = tempFolder.newFolder("soakStgB")
            val exportA = tempFolder.newFolder("soakOutA")
            val exportB = tempFolder.newFolder("soakOutB")
            val srcDir = tempFolder.newFolder("soakSrc")

            val idA = DeviceIdentity.loadOrCreateIdentity(dirA, wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(dirB, wrapper)
            TrustStore.load(dirA).add(DeviceIdentity.peerCertFromPem(idB.certPem), "SoakB")
            TrustStore.load(dirB).add(DeviceIdentity.peerCertFromPem(idA.certPem), "SoakA")

            val nodeA =
                TeleportNode(
                    TeleportNodeConfig(
                        configDir = dirA,
                        stagingDir = stageA,
                        keyWrapper = wrapper,
                        exporterProvider = { DirectoryReceiveExporter(exportA) },
                    ),
                )
            val nodeB =
                TeleportNode(
                    TeleportNodeConfig(
                        configDir = dirB,
                        stagingDir = stageB,
                        keyWrapper = wrapper,
                        exporterProvider = { DirectoryReceiveExporter(exportB) },
                    ),
                )
            nodeA.updateSettings { it.copy(autoAccept = true) }
            nodeB.updateSettings { it.copy(autoAccept = true) }

            try {
                nodeA.start(host = LOOPBACK_IP, port = 0)
                val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
                nodeA.connectPeer(idB.deviceId, listOf(LOOPBACK_IP), portB)
                awaitOnline(nodeA, idB.deviceId)
                awaitOnline(nodeB, idA.deviceId)

                for (round in 0 until SOAK_ROUNDS) {
                    runSingleSoakRound(
                        round = round,
                        srcDir = srcDir,
                        nodeA = nodeA,
                        nodeB = nodeB,
                        exportA = exportA,
                        exportB = exportB,
                    )
                }
            } finally {
                nodeA.stop()
                nodeB.stop()
            }
            assertEquals(0, stageA.listFiles().orEmpty().size)
            assertEquals(0, stageB.listFiles().orEmpty().size)
        }

    private suspend fun runSingleSoakRound(
        round: Int,
        srcDir: File,
        nodeA: TeleportNode,
        nodeB: TeleportNode,
        exportA: File,
        exportB: File,
    ) {
        val aToB = (round % 2 == 0)
        val sender = if (aToB) nodeA else nodeB
        val receiver = if (aToB) nodeB else nodeA
        val receiverOut = if (aToB) exportB else exportA
        val fileName = "soak_$round.bin"
        val size =
            if (round % MULTI_BLOCK_INTERVAL == 0) {
                MULTI_BLOCK_PAYLOAD_BYTES + (round * STEP_BYTES)
            } else {
                BASE_PAYLOAD_BYTES + (round * STEP_BYTES)
            }
        val payload = ByteArray(size) { idx -> ((idx + round * PRIME_STEP) and BYTE_MASK).toByte() }
        val srcFile = File(srcDir, fileName).apply { writeBytes(payload) }

        val tid = sender.sendFiles(receiver.identity.deviceId, listOf(LocalFileSource(srcFile)))
        awaitCompleted(receiver, tid)
        awaitCompleted(sender, tid)

        val destFile = File(receiverOut, fileName)
        assertTrue("Thiếu tệp đích vòng $round", destFile.exists())
        assertArrayEquals(sha256(payload), sha256(destFile.readBytes()))
    }

    private suspend fun awaitOnline(
        node: TeleportNode,
        peerId: String,
    ) {
        withTimeout(ROUND_TIMEOUT_MS) {
            node.peers.first { list -> list.any { it.deviceId == peerId && it.online } }
        }
    }

    private suspend fun awaitCompleted(
        node: TeleportNode,
        transferId: String,
    ) {
        withTimeout(ROUND_TIMEOUT_MS) {
            node.transfers.first { list ->
                list.any { it.transferId == transferId && it.status == TransferStatus.COMPLETED }
            }
        }
    }

    private fun sha256(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)

    companion object {
        private const val LOOPBACK_IP = "127.0.0.1"
        private const val SOAK_ROUNDS = 50
        private const val BASE_PAYLOAD_BYTES = 16 * 1024
        private const val MULTI_BLOCK_PAYLOAD_BYTES = 1_536 * 1024
        private const val MULTI_BLOCK_INTERVAL = 10
        private const val STEP_BYTES = 2048
        private const val PRIME_STEP = 17
        private const val BYTE_MASK = 0xFF
        private const val ROUND_TIMEOUT_MS = 20_000L
        private const val GLOBAL_TIMEOUT_SEC = 180L
    }
}
