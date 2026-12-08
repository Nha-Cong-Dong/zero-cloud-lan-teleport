package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.rules.Timeout
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

class PersistentTransferResumeTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout.seconds(GLOBAL_TIMEOUT_SEC)

    @Test
    fun persistentSendResumeSurvivesShutdownAndRestart() =
        runBlocking {
            val env = setupPairedDirs("sendPers")
            val srcFile = File(tempFolder.newFolder("sendPersSrc"), "send_resume.bin")
            val payload = ByteArray(MULTI_BLOCK_BYTES) { idx -> ((idx * PRIME_MULT) and BYTE_MASK).toByte() }
            srcFile.writeBytes(payload)

            val guardA1 = CountingWakeGuard()
            val guardA2 = CountingWakeGuard()
            val nodeA1 = buildNode(env.dirA, env.stgA, env.outA, env.wrapper, guardA1)
            val nodeB =
                buildNode(env.dirB, env.stgB, env.outB, env.wrapper, NoOpWakeGuard).apply {
                    updateSettings { it.copy(autoAccept = true) }
                }
            var nodeA2: TeleportNode? = null
            try {
                val portB = connectNodes(nodeA1, nodeB, env.idA, env.idB)
                val desc = LocalFileSource(srcFile).persistenceDescriptor
                val gated = GatedSendSource("send_resume.bin", payload, nodeB, desc)
                val txId = nodeA1.sendFiles(env.idB, listOf(gated))
                gated.txId = txId
                withTimeout(EVENT_TIMEOUT_MS) { gated.entered.await() }

                launch {
                    delay(POLL_MS)
                    gated.release.complete(Unit)
                }
                nodeA1.stop()
                assertEquals(0, guardA1.balance.get())
                val persistedDir = File(env.stgA, txId)
                assertTrue(File(persistedDir, TransferManifestStore.MANIFEST_FILE).isFile)

                nodeA2 = buildNode(env.dirA, env.stgA, env.outA, env.wrapper, guardA2)
                nodeA2.start(host = LOOPBACK_IP, port = 0)
                val restored = nodeA2.transfers.value.firstOrNull { it.transferId == txId }
                assertNotNull(restored)
                assertEquals(Direction.SEND, restored!!.direction)
                assertEquals(TransferStatus.RECONNECTING, restored.status)

                nodeA2.connectPeer(env.idB, listOf(LOOPBACK_IP), portB)
                assertEquals(TransferStatus.COMPLETED, awaitTerminal(nodeB, txId).status)
                assertEquals(TransferStatus.COMPLETED, awaitTerminal(nodeA2, txId).status)
                assertArrayEquals(sha256(payload), sha256(File(env.outB, "send_resume.bin").readBytes()))
                awaitCleanup(guardA2, persistedDir)
            } finally {
                nodeA2?.stop()
                nodeB.stop()
            }
        }

    @Test
    fun startupCleanupDropsSendManifestWhenSourceFileIsMissing() =
        runBlocking {
            val env = setupPairedDirs("missingSend")
            val missingFile = File(tempFolder.newFolder("missingSrc"), "gone.bin")
            val txId = "txsendmissing01"
            val manifestDir = File(env.stgA, txId).apply { mkdirs() }
            TransferManifestStore.save(
                manifestDir,
                PendingTransferManifest(
                    transferId = txId,
                    peerDeviceId = env.idB,
                    peerName = "PeerB",
                    currentFileIndex = 0,
                    resumeSeq = 1L,
                    updatedAtMs = System.currentTimeMillis(),
                    files = listOf(FileEntry("gone.bin", MISSING_FILE_SIZE, DEFAULT_MTIME, "gone.bin")),
                    direction = Direction.SEND,
                    sources = listOf(SendSourceDescriptor(SendSourceDescriptor.KIND_FILE, missingFile.absolutePath)),
                ),
            )
            val node = buildNode(env.dirA, env.stgA, env.outA, env.wrapper, NoOpWakeGuard)
            try {
                node.start(host = LOOPBACK_IP, port = 0)
                assertTrue(node.transfers.value.none { it.transferId == txId })
                withTimeout(EVENT_TIMEOUT_MS) {
                    while (manifestDir.exists()) {
                        delay(POLL_MS)
                    }
                }
            } finally {
                node.stop()
            }
        }

    private fun setupPairedDirs(prefix: String): PairedEnv {
        val wrapper = PassthroughKeyWrapper()
        val dirA = tempFolder.newFolder("${prefix}CfgA")
        val dirB = tempFolder.newFolder("${prefix}CfgB")
        val stgA = tempFolder.newFolder("${prefix}StgA")
        val stgB = tempFolder.newFolder("${prefix}StgB")
        val outA = tempFolder.newFolder("${prefix}OutA")
        val outB = tempFolder.newFolder("${prefix}OutB")
        val certA = DeviceIdentity.loadOrCreateIdentity(dirA, wrapper)
        val certB = DeviceIdentity.loadOrCreateIdentity(dirB, wrapper)
        TrustStore.load(dirA).add(DeviceIdentity.peerCertFromPem(certB.certPem), "PeerB")
        TrustStore.load(dirB).add(DeviceIdentity.peerCertFromPem(certA.certPem), "PeerA")
        return PairedEnv(wrapper, dirA, dirB, stgA, stgB, outA, outB, certA.deviceId, certB.deviceId)
    }

    private fun buildNode(
        cfg: File,
        stg: File,
        out: File,
        wrapper: PassthroughKeyWrapper,
        guard: TransferWakeGuard,
    ): TeleportNode =
        TeleportNode(
            TeleportNodeConfig(
                configDir = cfg,
                stagingDir = stg,
                keyWrapper = wrapper,
                exporterProvider = { DirectoryReceiveExporter(out) },
                wakeGuard = guard,
            ),
        )

    private suspend fun connectNodes(
        nodeA: TeleportNode,
        nodeB: TeleportNode,
        idA: String,
        idB: String,
    ): Int {
        nodeA.start(host = LOOPBACK_IP, port = 0)
        val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
        nodeA.connectPeer(idB, listOf(LOOPBACK_IP), portB)
        withTimeout(EVENT_TIMEOUT_MS) {
            nodeA.peers.first { list -> list.any { it.deviceId == idB && it.online } }
            nodeB.peers.first { list -> list.any { it.deviceId == idA && it.online } }
        }
        return portB
    }

    private suspend fun awaitTerminal(
        node: TeleportNode,
        transferId: String,
    ): TransferSnapshot =
        withTimeout(EVENT_TIMEOUT_MS) {
            node.transfers.first { list ->
                val item = list.firstOrNull { it.transferId == transferId }
                item != null && isTerminalTransferStatus(item.status)
            }.first { it.transferId == transferId }
        }

    private suspend fun awaitCleanup(
        guard: CountingWakeGuard,
        persistedDir: File,
    ) {
        withTimeout(EVENT_TIMEOUT_MS) {
            while (guard.balance.get() != 0 || persistedDir.exists()) {
                delay(POLL_MS)
            }
        }
        assertEquals(0, guard.balance.get())
    }

    private fun sha256(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)

    private class PairedEnv(
        val wrapper: PassthroughKeyWrapper,
        val dirA: File,
        val dirB: File,
        val stgA: File,
        val stgB: File,
        val outA: File,
        val outB: File,
        val idA: String,
        val idB: String,
    )

    private class CountingWakeGuard : TransferWakeGuard {
        val balance = AtomicInteger(0)

        override fun acquire() {
            balance.incrementAndGet()
        }

        override fun release() {
            balance.decrementAndGet()
        }
    }

    private class GatedSendSource(
        override val name: String,
        private val payload: ByteArray,
        private val receiverNode: TeleportNode,
        override val persistenceDescriptor: SendSourceDescriptor?,
    ) : SendFileSource {
        override val relPath: String = name
        override val size: Long = payload.size.toLong()
        override val mtimeSec: Long = DEFAULT_MTIME
        override val isDir: Boolean = false
        val entered = CompletableDeferred<Unit>()
        val release = CompletableDeferred<Unit>()
        private val triggered = AtomicBoolean(false)

        @Volatile
        var txId: String = ""

        override fun readBlock(
            blockIndex: Int,
            blockSize: Int,
        ): ByteArray {
            if (blockIndex == 1 && triggered.compareAndSet(false, true)) {
                val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(MID_DROP_WAIT_SEC)
                while (System.nanoTime() < deadline) {
                    val rxSnap = receiverNode.transfers.value.firstOrNull { it.transferId == txId }
                    if (rxSnap != null && rxSnap.completedBytes >= Blocks.BLOCK_SIZE.toLong()) {
                        break
                    }
                    Thread.sleep(POLL_MS)
                }
                entered.complete(Unit)
                runBlocking { release.await() }
            }
            val start = blockIndex * blockSize
            val end = minOf(payload.size, start + blockSize)
            return payload.copyOfRange(start, end)
        }
    }

    companion object {
        private const val LOOPBACK_IP = "127.0.0.1"
        private const val GLOBAL_TIMEOUT_SEC = 180L
        private const val EVENT_TIMEOUT_MS = 25_000L
        private const val MULTI_BLOCK_BYTES = 2 * 1024 * 1024 + 512 * 1024
        private const val PRIME_MULT = 31
        private const val BYTE_MASK = 0xFF
        private const val POLL_MS = 20L
        private const val MID_DROP_WAIT_SEC = 5L
        private const val MISSING_FILE_SIZE = 1024L
        private const val DEFAULT_MTIME = 1_700_000_000L
    }
}
