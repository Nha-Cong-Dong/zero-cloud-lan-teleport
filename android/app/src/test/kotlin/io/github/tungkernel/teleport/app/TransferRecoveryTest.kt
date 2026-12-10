package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.Complete
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.Merkle
import io.github.tungkernel.teleport.core.Offer
import io.github.tungkernel.teleport.core.ProtocolConstants
import io.github.tungkernel.teleport.core.Resume
import io.github.tungkernel.teleport.core.TransferFailureDetail
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.Verified
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.core.toHexLower
import io.github.tungkernel.teleport.net.NoOpSocketBinder
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.rules.Timeout
import java.io.File
import java.io.IOException
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

class TransferRecoveryTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout(GLOBAL_TIMEOUT_SEC, TimeUnit.SECONDS)

    @Test
    fun sourceReadFailureFailsSenderCleanlyInsteadOfHanging() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val dirA = tempFolder.newFolder("srcErrCfgA")
            val dirB = tempFolder.newFolder("srcErrCfgB")
            val idA = DeviceIdentity.loadOrCreateIdentity(dirA, wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(dirB, wrapper)
            TrustStore.load(dirA).add(DeviceIdentity.peerCertFromPem(idB.certPem), "MayB")
            TrustStore.load(dirB).add(DeviceIdentity.peerCertFromPem(idA.certPem), "MayA")

            val nodeA = buildNode(dirA, "srcErrStgA", "srcErrOutA", wrapper)
            val nodeB =
                buildNode(dirB, "srcErrStgB", "srcErrOutB", wrapper).apply {
                    updateSettings { it.copy(autoAccept = true) }
                }
            try {
                nodeA.start(host = LOOPBACK_IP, port = 0)
                val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
                nodeA.connectPeer(idB.deviceId, listOf(LOOPBACK_IP), portB)
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.peers.first { list -> list.any { it.deviceId == idB.deviceId && it.online } }
                    nodeB.peers.first { list -> list.any { it.deviceId == idA.deviceId && it.online } }
                }

                val failingSource =
                    object : SendFileSource {
                        override val name: String = "missing.bin"
                        override val relPath: String = "missing.bin"
                        override val size: Long = FAILING_SOURCE_BYTES
                        override val mtimeSec: Long = SAMPLE_MTIME_SEC
                        override val isDir: Boolean = false

                        override fun readBlock(
                            blockIndex: Int,
                            blockSize: Int,
                        ): ByteArray = throw IOException("Quyền đọc nguồn SAF đã hết hạn")
                    }
                val txId = nodeA.sendFiles(idB.deviceId, listOf(failingSource))
                val doneA = awaitTerminal(nodeA, txId)
                val doneB = awaitTerminal(nodeB, txId)
                assertEquals(TransferStatus.FAILED, doneA.status)
                assertEquals(TransferFailureDetail.SOURCE_READ, doneA.failureDetail)
                assertEquals(TransferNoteKey.SOURCE_READ_FAILED, doneA.statusNoteKey)
                assertEquals(TransferStatus.CANCELLED, doneB.status)
            } finally {
                nodeA.stop()
                nodeB.stop()
            }
        }

    @Test
    fun disconnectDuringSavingRecoversWithoutFailingTransfer() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val idA = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("savCfgA"), wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("savCfgB"), wrapper)
            val sentMsgs = CopyOnWriteArrayList<WireMessage>()
            val failVerifiedSend = AtomicBoolean(false)
            val peerOnline = AtomicBoolean(true)
            val controlLink =
                buildFakeSavingControlLink(
                    peerCert = DeviceIdentity.peerCertFromPem(idA.certPem),
                    sentMsgs = sentMsgs,
                    failVerifiedSend = failVerifiedSend,
                    peerOnline = peerOnline,
                )
            val diskExecutor = DiskExecutor()
            val engine = buildSavingTestEngine(idB, wrapper, controlLink, diskExecutor)
            try {
                verifySavingDisconnectAndRecovery(engine, idA.deviceId, sentMsgs, failVerifiedSend, peerOnline)
            } finally {
                engine.shutdown()
            }
        }

    private fun buildNode(
        cfgDir: File,
        stgName: String,
        outName: String,
        wrapper: PassthroughKeyWrapper,
    ): TeleportNode {
        val stgDir = tempFolder.newFolder(stgName)
        val outDir = tempFolder.newFolder(outName)
        return TeleportNode(
            TeleportNodeConfig(
                configDir = cfgDir,
                stagingDir = stgDir,
                keyWrapper = wrapper,
                exporterProvider = { DirectoryReceiveExporter(outDir) },
            ),
        )
    }

    private suspend fun awaitTerminal(
        node: TeleportNode,
        transferId: String,
    ): TransferSnapshot {
        val found =
            kotlinx.coroutines.withTimeoutOrNull(EVENT_TIMEOUT_MS) {
                node.transfers.first { list ->
                    val item = list.firstOrNull { it.transferId == transferId }
                    item != null && isTerminalTransferStatus(item.status)
                }.first { it.transferId == transferId }
            }
        if (found != null) {
            return found
        }
        val current = node.transfers.value.firstOrNull { it.transferId == transferId }
        error("Timeout chờ terminal transferId=$transferId, trạng thái hiện tại=$current")
    }

    private fun buildFakeSavingControlLink(
        peerCert: PeerCert,
        sentMsgs: CopyOnWriteArrayList<WireMessage>,
        failVerifiedSend: AtomicBoolean,
        peerOnline: AtomicBoolean,
    ): ControlLinkProvider =
        object : ControlLinkProvider {
            override suspend fun sendControl(
                peerDeviceId: String,
                message: WireMessage,
            ) {
                if (failVerifiedSend.get() && message is Verified) {
                    throw IOException("Mất kết nối đúng lúc SAVING")
                }
                sentMsgs.add(message)
            }

            override fun currentPeerEndpoint(peerDeviceId: String): ConnectedPeerEndpoint? =
                if (peerOnline.get()) {
                    ConnectedPeerEndpoint(
                        peerDeviceId = peerDeviceId,
                        peerName = "MayA",
                        address = LOOPBACK_IP,
                        port = AppModuleMarker.DEFAULT_PORT,
                        peerCert = peerCert,
                        controlIsServer = true,
                    )
                } else {
                    null
                }
        }

    private fun buildSavingTestEngine(
        idB: Identity,
        wrapper: PassthroughKeyWrapper,
        controlLink: ControlLinkProvider,
        diskExecutor: DiskExecutor,
    ): TransferEngine =
        TransferEngine(
            TransferEngineConfig(
                identity = idB,
                keyWrapper = wrapper,
                localHelloProvider = {
                    Hello(ProtocolConstants.PROTOCOL_VERSION, idB.deviceId, "MayB", "2.0.0", "android")
                },
                stagingRoot = tempFolder.newFolder("savStgB"),
                exporterProvider = { DirectoryReceiveExporter(tempFolder.newFolder("savOutB")) },
                diskExecutor = diskExecutor,
                controlLink = controlLink,
                settingsProvider = { AppSettings(autoAccept = true) },
                socketBinder = NoOpSocketBinder,
            ),
        )

    private suspend fun verifySavingDisconnectAndRecovery(
        engine: TransferEngine,
        peerDeviceId: String,
        sentMsgs: CopyOnWriteArrayList<WireMessage>,
        failVerifiedSend: AtomicBoolean,
        peerOnline: AtomicBoolean,
    ) {
        val txId = "1".repeat(HEX32_LEN)
        val emptyRoot = Merkle.EMPTY_ROOT.toHexLower()
        val files =
            listOf(
                FileEntry("first.txt", 0L, 1L, "first.txt"),
                FileEntry("second.txt", 0L, 1L, "second.txt"),
            )
        engine.onControlMessage(peerDeviceId, "MayA", Offer(txId, Blocks.BLOCK_SIZE, files))
        withTimeout(EVENT_TIMEOUT_MS) {
            engine.transfers.first { list ->
                list.any { it.transferId == txId && it.status == TransferStatus.TRANSFERRING }
            }
        }

        failVerifiedSend.set(true)
        peerOnline.set(false)
        engine.onControlMessage(peerDeviceId, "MayA", Complete(txId, 0, emptyRoot))
        val reconnecting =
            withTimeout(EVENT_TIMEOUT_MS) {
                engine.transfers.first { list ->
                    list.any { it.transferId == txId && it.status == TransferStatus.RECONNECTING }
                }.first { it.transferId == txId }
            }
        assertEquals(1, reconnecting.exportedFiles.size)

        failVerifiedSend.set(false)
        peerOnline.set(true)
        engine.onPeerReconnected(peerDeviceId)
        withTimeout(EVENT_TIMEOUT_MS) {
            while (true) {
                val hasVerified = sentMsgs.any { it is Verified && it.fileIndex == 0 }
                val hasResume = sentMsgs.any { it is Resume && it.fileIndex == 1 }
                if (hasVerified && hasResume) {
                    break
                }
                delay(POLL_CLOSE_MS)
            }
        }

        failVerifiedSend.set(true)
        engine.onControlMessage(peerDeviceId, "MayA", Complete(txId, 1, emptyRoot))
        val completed =
            withTimeout(EVENT_TIMEOUT_MS) {
                engine.transfers.first { list ->
                    list.any { it.transferId == txId && it.status == TransferStatus.COMPLETED }
                }.first { it.transferId == txId }
            }
        assertEquals(2, completed.exportedFiles.size)
    }

    companion object {
        private const val LOOPBACK_IP = "127.0.0.1"
        private const val GLOBAL_TIMEOUT_SEC = 120L
        private const val EVENT_TIMEOUT_MS = 25_000L
        private const val POLL_CLOSE_MS = 20L
        private const val HEX32_LEN = 32
        private const val FAILING_SOURCE_BYTES = 100_000L
        private const val SAMPLE_MTIME_SEC = 1_700_000_000L
    }
}
