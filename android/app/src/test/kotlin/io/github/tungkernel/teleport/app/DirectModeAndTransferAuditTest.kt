package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Blocks
import io.github.tungkernel.teleport.core.DirectEndpoint
import io.github.tungkernel.teleport.core.DirectLinkPhase
import io.github.tungkernel.teleport.core.FileEntry
import io.github.tungkernel.teleport.core.Offer
import io.github.tungkernel.teleport.core.OfferChunk
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.net.NoOpSocketBinder
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.util.concurrent.atomic.AtomicInteger

class DirectModeAndTransferAuditTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    private class FakeDirectDriver(
        private val gate: CompletableDeferred<Unit>,
    ) : DirectWifiDriver {
        val stopHostCalls = AtomicInteger(0)
        val disconnectCalls = AtomicInteger(0)

        override suspend fun startHost(
            port: Int,
            deviceIdPrefix: String,
            certFingerprintPrefix: String,
        ): DirectEndpoint {
            gate.await()
            return DirectEndpoint(
                ssid = "DIRECT-ZP-Test",
                passphrase = "pass-word-1234",
                ipv4 = "192.168.49.1",
                port = port,
                deviceIdPrefix = deviceIdPrefix.ifEmpty { "a1b2c3d4" },
                certFingerprintPrefix = certFingerprintPrefix.ifEmpty { "0123456789abcdef" },
            )
        }

        override suspend fun stopHost() {
            stopHostCalls.incrementAndGet()
        }

        override suspend fun connectClient(endpoint: DirectEndpoint): Boolean {
            gate.await()
            return true
        }

        override suspend fun disconnectClient() {
            disconnectCalls.incrementAndGet()
        }
    }

    @Test
    fun startHostCancellationCallsStopHostWithoutLeakingHotspot() =
        runBlocking {
            val gate = CompletableDeferred<Unit>()
            val driver = FakeDirectDriver(gate)
            val ctrlScope = CoroutineScope(Dispatchers.Default + SupervisorJob())
            val controller = DirectModeController(driver = driver, scope = ctrlScope)
            try {
                val job = launch { controller.startHost(port = 47474) }
                withTimeout(5_000L) {
                    controller.state.first { it.phase == DirectLinkPhase.STARTING_HOST }
                }
                job.cancel()
                job.join()
                assertTrue("Phải gọi stopHost khi hủy startHost giữa chừng", driver.stopHostCalls.get() >= 1)
                assertEquals(DirectLinkPhase.IDLE, controller.state.value.phase)
            } finally {
                ctrlScope.cancel()
            }
        }

    private fun buildTestEngine(): TransferEngine {
        val cfg = tempFolder.newFolder("cfg")
        val staging = tempFolder.newFolder("stg")
        val outDir = tempFolder.newFolder("out")
        val wrapper = PassthroughKeyWrapper()
        val identity = DeviceIdentity.loadOrCreateIdentity(cfg, wrapper)
        val control =
            object : ControlLinkProvider {
                override suspend fun sendControl(
                    peerDeviceId: String,
                    message: WireMessage,
                ) = Unit

                override fun currentPeerEndpoint(peerDeviceId: String): ConnectedPeerEndpoint? = null
            }
        return TransferEngine(
            TransferEngineConfig(
                identity = identity,
                keyWrapper = wrapper,
                localHelloProvider = { buildLocalHello(identity.deviceId, "Test", "2.6.1", "android") },
                stagingRoot = staging,
                exporterProvider = { DirectoryReceiveExporter(outDir) },
                diskExecutor = DiskExecutor(),
                controlLink = control,
                settingsProvider = { AppSettings(autoAccept = false) },
                socketBinder = NoOpSocketBinder,
                wakeGuard = NoOpWakeGuard,
            ),
        )
    }

    @Test
    fun peerDisconnectClearsStaleOfferAssemblersAndAllowsSubsequentChunkedOffers() =
        runBlocking {
            val peerId = "b".repeat(32)
            val engine = buildTestEngine()
            try {
                // Giả lập 10 lượt offer chia mảnh bị đứt kết nối giữa chừng (> ngưỡng 8 cũ).
                for (i in 1..10) {
                    val header =
                        Offer(
                            transferId = "%032x".format(i),
                            blockSize = Blocks.BLOCK_SIZE,
                            files = emptyList(),
                            totalFiles = 2,
                            manifestChunks = 2,
                        )
                    engine.onControlMessage(peerId, "Peer", header)
                    delay(10L)
                    engine.onPeerDisconnected(peerId)
                    delay(10L)
                }

                val okTid = "f".repeat(32)
                engine.onControlMessage(
                    peerId,
                    "Peer",
                    Offer(okTid, Blocks.BLOCK_SIZE, emptyList(), totalFiles = 1, manifestChunks = 1),
                )
                engine.onControlMessage(
                    peerId,
                    "Peer",
                    OfferChunk(okTid, 0, listOf(FileEntry(name = "ok.txt", size = 4L, mtime = 1_700_000_000_000L))),
                )

                val received =
                    withTimeout(5_000L) {
                        engine.transfers.first { list -> list.any { it.transferId == okTid } }
                    }
                assertEquals(TransferStatus.WAITING, received.first { it.transferId == okTid }.status)
            } finally {
                engine.shutdown()
            }
        }
}
