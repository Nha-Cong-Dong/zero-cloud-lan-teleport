package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.PairingOutcome
import io.github.tungkernel.teleport.core.ProtocolConstants
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.net.DiscoveryService
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.rules.Timeout
import java.io.File
import java.util.concurrent.TimeUnit

class TeleportNodeTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout(GLOBAL_TIMEOUT_SEC, TimeUnit.SECONDS)

    @Test
    fun autoAcceptDoesNotBypassPairingConfirmation() =
        runBlocking {
            val nodeA = createNode("pairA")
            val nodeB = createNode("pairB")
            nodeA.updateSettings { it.copy(autoAccept = true) }
            nodeB.updateSettings { it.copy(autoAccept = true) }
            try {
                val portA = nodeA.start(host = LOOPBACK_IP, port = 0)
                val portB = nodeB.start(host = LOOPBACK_IP, port = 0)

                val rejectedJob = async { nodeA.pairWith(listOf(LOOPBACK_IP), portB) }
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.pairingPrompt.first { it != null }
                    nodeB.pairingPrompt.first { it != null }
                }
                assertTrue("Không được tự ghép đôi khi chưa xác nhận mã 6 số", nodeB.peers.value.isEmpty())
                nodeB.rejectPairing()
                nodeA.confirmPairing()
                val rejectedOutcome = withTimeout(EVENT_TIMEOUT_MS) { rejectedJob.await() }
                assertNotEquals(PairingOutcome.PAIRED, rejectedOutcome)
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.pairingPrompt.first { it == null }
                    nodeB.pairingPrompt.first { it == null }
                }
                assertTrue(nodeA.peers.value.isEmpty())
                assertTrue(nodeB.peers.value.isEmpty())

                val acceptedJob = async { nodeB.pairWith(listOf(LOOPBACK_IP), portA) }
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.pairingPrompt.first { it != null }
                    nodeB.pairingPrompt.first { it != null }
                }
                nodeA.confirmPairing()
                nodeB.confirmPairing()
                assertEquals(PairingOutcome.PAIRED, withTimeout(EVENT_TIMEOUT_MS) { acceptedJob.await() })
                assertTrue(nodeA.peers.value.any { it.deviceId == nodeB.identity.deviceId })
                assertTrue(nodeB.peers.value.any { it.deviceId == nodeA.identity.deviceId })
            } finally {
                nodeA.stop()
                nodeB.stop()
            }
        }

    @Test
    fun helloCapabilitiesAdvertiseSwarmAndPauseAndNameHotUpdatesOnListener() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val cfgA = tempFolder.newFolder("helloA")
            val cfgB = tempFolder.newFolder("helloB")
            val outA = tempFolder.newFolder("helloOutA")
            val idA = DeviceIdentity.loadOrCreateIdentity(cfgA, wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(cfgB, wrapper)
            TrustStore.load(cfgA).add(DeviceIdentity.peerCertFromPem(idB.certPem), "PeerB")

            val nodeA =
                TeleportNode(
                    TeleportNodeConfig(
                        configDir = cfgA,
                        stagingDir = tempFolder.newFolder("helloStgA"),
                        keyWrapper = wrapper,
                        exporterProvider = { DirectoryReceiveExporter(outA) },
                    ),
                )
            nodeA.updateSettings { it.copy(deviceName = "InitialPhone") }
            try {
                val portA = nodeA.start(host = LOOPBACK_IP, port = 0)
                val helloB =
                    Hello(
                        protocol = ProtocolConstants.PROTOCOL_VERSION,
                        deviceId = idB.deviceId,
                        name = "DesktopTest",
                        appVersion = "1.9.0",
                        os = "linux",
                        capabilities = emptyList(),
                    )
                val certA = DeviceIdentity.peerCertFromPem(idA.certPem)
                assertControlHello(portA, idB, wrapper, helloB, certA, expectedName = "InitialPhone")

                nodeA.updateSettings { it.copy(deviceName = "RenamedPhone") }
                assertControlHello(portA, idB, wrapper, helloB, certA, expectedName = "RenamedPhone")
            } finally {
                nodeA.stop()
            }
        }

    private suspend fun assertControlHello(
        port: Int,
        clientId: io.github.tungkernel.teleport.trust.Identity,
        keyWrapper: PassthroughKeyWrapper,
        clientHello: Hello,
        serverCert: io.github.tungkernel.teleport.trust.PeerCert,
        expectedName: String,
    ) {
        val conn =
            TeleportClient.openControl(
                addresses = listOf(LOOPBACK_IP),
                port = port,
                identity = clientId,
                keyWrapper = keyWrapper,
                hello = clientHello,
                expectedServerCert = serverCert,
            )
        try {
            assertEquals(expectedName, conn.peer.hello.name)
            assertEquals(
                listOf(
                    io.github.tungkernel.teleport.core.MessageRules.CAP_SWARM_V1,
                    io.github.tungkernel.teleport.core.MessageRules.CAP_PAUSE_V1,
                    io.github.tungkernel.teleport.core.MessageRules.CAP_STREAM_V1,
                    io.github.tungkernel.teleport.core.MessageRules.CAP_MULTI_STREAM_V1,
                ),
                conn.peer.hello.capabilities,
            )
        } finally {
            conn.close()
        }
    }

    @Test
    fun discoverySplitsAdvertisingFromScanningAndReactsToSettings() =
        runBlocking {
            val fakeDiscovery = RecordingDiscoveryService()
            val node = createNode("disc", discoveryFactory = { fakeDiscovery })
            node.updateSettings { it.copy(deviceName = "PixelStart", stealth = false) }
            try {
                val port = node.start(host = LOOPBACK_IP, port = 0)
                assertEquals(listOf("PixelStart:$port:false"), fakeDiscovery.advertised)
                assertFalse(fakeDiscovery.scanning)

                node.startDiscovery()
                assertTrue(fakeDiscovery.scanning)
                node.stopDiscovery()
                assertFalse(fakeDiscovery.scanning)
                assertTrue(fakeDiscovery.advertising)

                node.updateSettings { it.copy(deviceName = "PixelRenamed") }
                assertEquals("PixelRenamed:$port:false", fakeDiscovery.advertised.last())
                assertTrue(fakeDiscovery.advertising)

                node.updateSettings { it.copy(stealth = true) }
                assertFalse(fakeDiscovery.advertising)

                node.updateSettings { it.copy(stealth = false) }
                assertTrue(fakeDiscovery.advertising)
                assertEquals("PixelRenamed:$port:false", fakeDiscovery.advertised.last())
            } finally {
                node.stop()
            }
            assertFalse(fakeDiscovery.advertising)
            assertFalse(fakeDiscovery.scanning)
        }

    @Test
    fun supersededControlLinkDoesNotDisconnectTransfer() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val cfgA = tempFolder.newFolder("supA")
            val cfgB = tempFolder.newFolder("supB")
            val outA = tempFolder.newFolder("supOutA")
            val outB = tempFolder.newFolder("supOutB")
            val idA = DeviceIdentity.loadOrCreateIdentity(cfgA, wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(cfgB, wrapper)
            TrustStore.load(cfgA).add(DeviceIdentity.peerCertFromPem(idB.certPem), "PeerB")
            TrustStore.load(cfgB).add(DeviceIdentity.peerCertFromPem(idA.certPem), "PeerA")

            val nodeA =
                TeleportNode(
                    TeleportNodeConfig(
                        configDir = cfgA,
                        stagingDir = tempFolder.newFolder("supStgA"),
                        keyWrapper = wrapper,
                        exporterProvider = { DirectoryReceiveExporter(outA) },
                    ),
                )
            val nodeB =
                TeleportNode(
                    TeleportNodeConfig(
                        configDir = cfgB,
                        stagingDir = tempFolder.newFolder("supStgB"),
                        keyWrapper = wrapper,
                        exporterProvider = { DirectoryReceiveExporter(outB) },
                    ),
                )
            nodeB.updateSettings { it.copy(autoAccept = true) }
            try {
                nodeA.start(host = LOOPBACK_IP, port = 0)
                val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
                assertEquals(portB, nodeB.listeningPort)

                nodeA.connectPeer(idB.deviceId, listOf(LOOPBACK_IP), portB)
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.peers.first { list -> list.any { it.deviceId == idB.deviceId && it.online } }
                }

                // Mở kết nối điều khiển mới thay thế kết nối cũ, sau đó chờ luồng cũ thoát hẳn.
                nodeA.connectPeer(idB.deviceId, listOf(LOOPBACK_IP), portB)
                delay(SUPERSEDE_SETTLE_MS)
                assertTrue(nodeA.peers.value.any { it.deviceId == idB.deviceId && it.online })

                val srcFile = File(tempFolder.newFolder("supSrc"), "ok.txt")
                srcFile.writeText("van giu ket noi moi")
                val txId = nodeA.sendFiles(idB.deviceId, listOf(LocalFileSource(srcFile)))
                val doneB =
                    withTimeout(EVENT_TIMEOUT_MS) {
                        nodeB.transfers.first { list ->
                            list.any { it.transferId == txId && it.status == TransferStatus.COMPLETED }
                        }
                    }
                assertTrue(doneB.isNotEmpty())
            } finally {
                nodeA.stop()
                nodeB.stop()
            }
        }

    @Test
    fun historyPersistsAcrossRestartAndClearsOnUnpair() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val cfgA = tempFolder.newFolder("histCfgA")
            val cfgB = tempFolder.newFolder("histCfgB")
            val stgA = tempFolder.newFolder("histStgA")
            val stgB = tempFolder.newFolder("histStgB")
            val outA = tempFolder.newFolder("histOutA")
            val outB = tempFolder.newFolder("histOutB")
            val idA = DeviceIdentity.loadOrCreateIdentity(cfgA, wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(cfgB, wrapper)
            TrustStore.load(cfgA).add(DeviceIdentity.peerCertFromPem(idB.certPem), "PeerB")
            TrustStore.load(cfgB).add(DeviceIdentity.peerCertFromPem(idA.certPem), "PeerA")

            val nodeA = buildTestNode(cfgA, stgA, outA, wrapper)
            val nodeB1 =
                buildTestNode(cfgB, stgB, outB, wrapper).apply {
                    updateSettings { it.copy(autoAccept = true) }
                }
            var nodeB2: TeleportNode? = null
            var nodeB3: TeleportNode? = null
            try {
                val txId = sendSampleChatAndFile(nodeA, nodeB1, idA.deviceId, idB.deviceId)
                nodeB1.stop()

                nodeB2 = buildTestNode(cfgB, stgB, outB, wrapper)
                nodeB2.start(host = LOOPBACK_IP, port = 0)
                assertTrue(nodeB2.chatMessages.value.any { it.text == "Lich su tin nhan" })
                assertTrue(
                    nodeB2.transfers.value.any {
                        it.transferId == txId && it.status == TransferStatus.COMPLETED
                    },
                )

                nodeB2.unpair(idA.deviceId)
                assertTrue(nodeB2.chatMessages.value.isEmpty())
                assertTrue(nodeB2.transfers.value.isEmpty())
                nodeB2.stop()
                nodeB2 = null

                nodeB3 = buildTestNode(cfgB, stgB, outB, wrapper)
                assertTrue(nodeB3.chatMessages.value.isEmpty())
                assertTrue(nodeB3.transfers.value.isEmpty())
            } finally {
                nodeA.stop()
                nodeB2?.stop()
                nodeB3?.stop()
            }
        }

    private fun buildTestNode(
        cfg: File,
        stg: File,
        out: File,
        wrapper: PassthroughKeyWrapper,
    ): TeleportNode =
        TeleportNode(
            TeleportNodeConfig(
                configDir = cfg,
                stagingDir = stg,
                keyWrapper = wrapper,
                exporterProvider = { DirectoryReceiveExporter(out) },
            ),
        )

    private suspend fun sendSampleChatAndFile(
        nodeA: TeleportNode,
        nodeB: TeleportNode,
        idA: String,
        idB: String,
    ): String {
        nodeA.start(host = LOOPBACK_IP, port = 0)
        val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
        nodeA.connectPeer(idB, listOf(LOOPBACK_IP), portB)
        withTimeout(EVENT_TIMEOUT_MS) {
            nodeA.peers.first { list -> list.any { it.deviceId == idB && it.online } }
            nodeB.peers.first { list -> list.any { it.deviceId == idA && it.online } }
        }
        nodeA.sendChatText(idB, "Lich su tin nhan")
        withTimeout(EVENT_TIMEOUT_MS) {
            nodeB.chatMessages.first { list -> list.any { it.text == "Lich su tin nhan" } }
        }
        val srcFile = File(tempFolder.newFolder("histSrc"), "note.txt")
        srcFile.writeText("Lich su truyen tep")
        val txId = nodeA.sendFiles(idB, listOf(LocalFileSource(srcFile)))
        withTimeout(EVENT_TIMEOUT_MS) {
            nodeB.transfers.first { list ->
                list.any { it.transferId == txId && it.status == TransferStatus.COMPLETED }
            }
        }
        return txId
    }

    private fun createNode(
        prefix: String,
        discoveryFactory: (() -> DiscoveryService)? = null,
    ): TeleportNode {
        val cfg = tempFolder.newFolder("${prefix}_cfg")
        val stg = tempFolder.newFolder("${prefix}_stg")
        val out = tempFolder.newFolder("${prefix}_out")
        return TeleportNode(
            TeleportNodeConfig(
                configDir = cfg,
                stagingDir = stg,
                keyWrapper = PassthroughKeyWrapper(),
                exporterProvider = { DirectoryReceiveExporter(out) },
                discoveryFactory = discoveryFactory,
            ),
        )
    }

    private class RecordingDiscoveryService : DiscoveryService {
        val advertised = mutableListOf<String>()
        var advertising: Boolean = false
        var scanning: Boolean = false

        override fun startAdvertising(
            deviceId: String,
            deviceName: String,
            port: Int,
            stealth: Boolean,
        ) {
            advertising = true
            advertised.add("$deviceName:$port:$stealth")
        }

        override fun stopAdvertising() {
            advertising = false
        }

        override fun startScanning(
            selfDeviceId: String,
            onPeersChanged: (List<DiscoveredDevice>) -> Unit,
        ) {
            scanning = true
        }

        override fun stopScanning() {
            scanning = false
        }
    }

    @Test
    fun waitingForPairingTemporarilyAllowsPairingWhileStealthEnabled() =
        runBlocking {
            val fakeDiscovery = RecordingDiscoveryService()
            val nodeA = createNode("waitA", discoveryFactory = { fakeDiscovery })
            val nodeB = createNode("waitB")
            nodeA.updateSettings { it.copy(deviceName = "HiddenPhone", stealth = true) }
            try {
                val portA = nodeA.start(host = LOOPBACK_IP, port = 0)
                nodeB.start(host = LOOPBACK_IP, port = 0)
                assertFalse(fakeDiscovery.advertising)

                nodeA.setWaitingForPairing(true)
                assertTrue(nodeA.waitingForPairing.value)
                assertTrue(fakeDiscovery.advertising)

                val pairJob = async { nodeB.pairWith(listOf(LOOPBACK_IP), portA) }
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.pairingPrompt.first { it != null }
                    nodeB.pairingPrompt.first { it != null }
                }
                nodeA.confirmPairing()
                nodeB.confirmPairing()
                assertEquals(PairingOutcome.PAIRED, withTimeout(EVENT_TIMEOUT_MS) { pairJob.await() })

                nodeA.setWaitingForPairing(false)
                assertFalse(nodeA.waitingForPairing.value)
                assertFalse(fakeDiscovery.advertising)
            } finally {
                nodeA.stop()
                nodeB.stop()
            }
        }

    private fun createUxTestNode(
        cfgDir: File,
        outDir: File,
        stagingTag: String,
        wrapper: PassthroughKeyWrapper,
        osName: String,
    ): TeleportNode =
        TeleportNode(
            TeleportNodeConfig(
                configDir = cfgDir,
                stagingDir = tempFolder.newFolder(stagingTag),
                keyWrapper = wrapper,
                exporterProvider = { DirectoryReceiveExporter(outDir) },
                osName = osName,
            ),
        )

    @Test
    fun perPeerAutoAcceptQueuedSendRenameSyncAndClearHistoryWorkEndToEnd() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val cfgA = tempFolder.newFolder("uxA")
            val cfgB = tempFolder.newFolder("uxB")
            val outA = tempFolder.newFolder("uxOutA")
            val outB = tempFolder.newFolder("uxOutB")
            val idA = DeviceIdentity.loadOrCreateIdentity(cfgA, wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(cfgB, wrapper)
            TrustStore.load(cfgA).add(DeviceIdentity.peerCertFromPem(idB.certPem), "OldNameB")
            TrustStore.load(cfgB).add(DeviceIdentity.peerCertFromPem(idA.certPem), "OldNameA")

            val nodeA = createUxTestNode(cfgA, outA, "uxStgA", wrapper, "android")
            val nodeB = createUxTestNode(cfgB, outB, "uxStgB", wrapper, "windows")
            nodeA.updateSettings { it.copy(deviceName = "NewPhoneA") }
            nodeB.updateSettings {
                it.copy(deviceName = "NewDesktopB", autoAccept = false, autoAcceptPeerIds = setOf(idA.deviceId))
            }
            try {
                val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
                nodeA.start(host = LOOPBACK_IP, port = 0)
                nodeA.connectPeer(idB.deviceId, listOf(LOOPBACK_IP), portB)
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.peers.first { list -> list.any { it.deviceId == idB.deviceId && it.online } }
                    nodeB.peers.first { list -> list.any { it.deviceId == idA.deviceId && it.online } }
                }
                assertEquals("NewDesktopB", nodeA.peers.value.first { it.deviceId == idB.deviceId }.name)
                assertEquals("windows", nodeA.peers.value.first { it.deviceId == idB.deviceId }.os)
                assertEquals("NewPhoneA", nodeB.peers.value.first { it.deviceId == idA.deviceId }.name)
                assertEquals("android", nodeB.peers.value.first { it.deviceId == idA.deviceId }.os)

                val f1 = tempFolder.newFile("first.txt").apply { writeText("mot") }
                val f2 = tempFolder.newFile("second.txt").apply { writeText("hai") }
                val tx1 = nodeA.sendFiles(idB.deviceId, listOf(LocalFileSource(f1)))
                val tx2 = nodeA.sendFiles(idB.deviceId, listOf(LocalFileSource(f2)))
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeB.transfers.first { list ->
                        list.any { it.transferId == tx1 && it.status == TransferStatus.COMPLETED } &&
                            list.any { it.transferId == tx2 && it.status == TransferStatus.COMPLETED }
                    }
                }
                assertEquals("mot", File(outB, "first.txt").readText())
                assertEquals("hai", File(outB, "second.txt").readText())

                nodeA.sendChatText(idB.deviceId, "hello")
                withTimeout(EVENT_TIMEOUT_MS) { nodeB.chatMessages.first { it.isNotEmpty() } }
                nodeB.clearHistoryForPeer(idA.deviceId)
                assertTrue(nodeB.chatMessages.value.isEmpty())
                assertTrue(nodeB.transfers.value.isEmpty())
                assertTrue(nodeB.peers.value.any { it.deviceId == idA.deviceId })
            } finally {
                nodeA.stop()
                nodeB.stop()
            }
        }

    @Test
    fun backgroundPresenceControlsAdvertisingLinksAndLanChanges() =
        runBlocking {
            val fakeDiscovery = RecordingDiscoveryService()
            val (nodeA, nodeB, idB) = createPairedBackgroundNodes("bgA", "bgB", fakeDiscovery)
            try {
                val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
                nodeA.start(host = LOOPBACK_IP, port = 0)
                nodeA.setForegroundDiscovery(true)
                nodeA.connectPeer(idB, listOf(LOOPBACK_IP), portB)
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.peers.first { list -> list.any { it.deviceId == idB && it.online } }
                }

                // Mặc định backgroundListen = true: thu nhỏ chỉ tắt quét, vẫn quảng bá & giữ kết nối.
                assertTrue(nodeA.settings.value.backgroundListen)
                nodeA.setForegroundDiscovery(false)
                assertFalse(fakeDiscovery.scanning)
                assertTrue(fakeDiscovery.advertising)
                assertTrue(nodeA.peers.value.any { it.deviceId == idB && it.online })

                // Mất Wi-Fi thì dừng quảng bá; có lại Wi-Fi thì tự quảng bá lại.
                val advBeforeNetDrop = fakeDiscovery.advertised.size
                nodeA.onLanNetworkChanged(available = false, endpointsChanged = true)
                assertFalse(fakeDiscovery.advertising)
                nodeA.onLanNetworkChanged(available = true, endpointsChanged = true)
                assertTrue(fakeDiscovery.advertising)
                assertTrue(fakeDiscovery.advertised.size > advBeforeNetDrop)

                // Tắt backgroundListen lúc đang thu nhỏ -> dừng quảng bá & đóng kết nối nhàn rỗi.
                nodeA.updateSettings { it.copy(backgroundListen = false) }
                assertFalse(fakeDiscovery.advertising)
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.peers.first { list -> list.none { it.deviceId == idB && it.online } }
                }

                // Quay lại tiền cảnh -> bật lại quảng bá.
                nodeA.setForegroundDiscovery(true)
                assertTrue(fakeDiscovery.advertising)
            } finally {
                nodeA.stop()
                nodeB.stop()
            }
        }

    @Test
    fun taskRemovedDefersBackgroundShutdownUntilActiveTransferEnds() =
        runBlocking {
            val fakeDiscovery = RecordingDiscoveryService()
            val (nodeA, nodeB, idB) = createPairedBackgroundNodes("trA", "trB", fakeDiscovery)
            val idA = nodeA.identity.deviceId
            try {
                val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
                nodeA.start(host = LOOPBACK_IP, port = 0)
                nodeA.updateSettings { it.copy(backgroundListen = true, autoAccept = false) }
                nodeA.setForegroundDiscovery(true)
                nodeA.connectPeer(idB, listOf(LOOPBACK_IP), portB)
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.peers.first { list -> list.any { it.deviceId == idB && it.online } }
                }

                val offerFile = tempFolder.newFile("bg_offer.txt").apply { writeText("du lieu") }
                val offerTxId = nodeB.sendFiles(idA, listOf(LocalFileSource(offerFile)))
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.transfers.first { list ->
                        list.any { it.transferId == offerTxId && it.status == TransferStatus.WAITING }
                    }
                }
                nodeA.setForegroundDiscovery(false)
                nodeA.setTaskRemoved(true)
                assertTrue(fakeDiscovery.advertising)

                nodeA.acceptTransfer(offerTxId)
                withTimeout(EVENT_TIMEOUT_MS) {
                    nodeA.transfers.first { list ->
                        list.any { it.transferId == offerTxId && it.status == TransferStatus.COMPLETED }
                    }
                    nodeA.peers.first { list -> list.none { it.deviceId == idB && it.online } }
                }
                assertFalse(fakeDiscovery.advertising)
            } finally {
                nodeA.stop()
                nodeB.stop()
            }
        }

    private fun createPairedBackgroundNodes(
        tagA: String,
        tagB: String,
        fakeDiscovery: RecordingDiscoveryService,
    ): Triple<TeleportNode, TeleportNode, String> {
        val wrapper = PassthroughKeyWrapper()
        val cfgA = tempFolder.newFolder(tagA)
        val cfgB = tempFolder.newFolder(tagB)
        val outA = tempFolder.newFolder("${tagA}Out")
        val outB = tempFolder.newFolder("${tagB}Out")
        val idA = DeviceIdentity.loadOrCreateIdentity(cfgA, wrapper)
        val idB = DeviceIdentity.loadOrCreateIdentity(cfgB, wrapper)
        TrustStore.load(cfgA).add(DeviceIdentity.peerCertFromPem(idB.certPem), "PeerB")
        TrustStore.load(cfgB).add(DeviceIdentity.peerCertFromPem(idA.certPem), "PeerA")
        val nodeA =
            TeleportNode(
                TeleportNodeConfig(
                    configDir = cfgA,
                    stagingDir = tempFolder.newFolder("${tagA}Stg"),
                    keyWrapper = wrapper,
                    exporterProvider = { DirectoryReceiveExporter(outA) },
                    discoveryFactory = { fakeDiscovery },
                    backgroundGraceMs = 0L,
                ),
            )
        val nodeB =
            TeleportNode(
                TeleportNodeConfig(
                    configDir = cfgB,
                    stagingDir = tempFolder.newFolder("${tagB}Stg"),
                    keyWrapper = wrapper,
                    exporterProvider = { DirectoryReceiveExporter(outB) },
                    backgroundGraceMs = 0L,
                ),
            )
        return Triple(nodeA, nodeB, idB.deviceId)
    }

    companion object {
        private const val LOOPBACK_IP = "127.0.0.1"
        private const val GLOBAL_TIMEOUT_SEC = 60L
        private const val EVENT_TIMEOUT_MS = 10_000L
        private const val SUPERSEDE_SETTLE_MS = 250L
    }
}
