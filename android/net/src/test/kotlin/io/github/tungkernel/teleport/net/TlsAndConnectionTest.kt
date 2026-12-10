package io.github.tungkernel.teleport.net

import io.github.tungkernel.teleport.core.BlockHeader
import io.github.tungkernel.teleport.core.ChatText
import io.github.tungkernel.teleport.core.ConnectionKind
import io.github.tungkernel.teleport.core.DataOpen
import io.github.tungkernel.teleport.core.DeviceCert
import io.github.tungkernel.teleport.core.Discovery
import io.github.tungkernel.teleport.core.Framing
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.MessageRules
import io.github.tungkernel.teleport.core.Messages
import io.github.tungkernel.teleport.core.PairRequest
import io.github.tungkernel.teleport.core.PairingAction
import io.github.tungkernel.teleport.core.PairingCode
import io.github.tungkernel.teleport.core.PairingEvent
import io.github.tungkernel.teleport.core.PairingInitiator
import io.github.tungkernel.teleport.core.PairingOutcome
import io.github.tungkernel.teleport.core.PairingResponder
import io.github.tungkernel.teleport.core.ProtocolConstants
import io.github.tungkernel.teleport.core.WireMessage
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.rules.Timeout
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketTimeoutException
import java.security.MessageDigest
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import javax.net.ssl.HandshakeCompletedListener
import javax.net.ssl.SSLSession
import javax.net.ssl.SSLSocket
import kotlin.system.measureTimeMillis

class TlsAndConnectionTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout(GLOBAL_TIMEOUT_SEC, TimeUnit.SECONDS)

    @Test
    fun trustedControlAndRevokeDeviceBehavior() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val idA = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("nodeA"), wrapper)
            val dirB = tempFolder.newFolder("nodeB")
            val idB = DeviceIdentity.loadOrCreateIdentity(dirB, wrapper)
            val certA = DeviceIdentity.peerCertFromPem(idA.certPem)
            val certB = DeviceIdentity.peerCertFromPem(idB.certPem)
            val storeB = TrustStore.load(dirB).apply { add(certA, "MayA") }
            val receivedOnB = CopyOnWriteArrayList<WireMessage>()
            val listener = createControlListener(idB, wrapper, listOf(certA), { storeB.isTrusted(it) }, receivedOnB)
            val port = listener.start(host = LOOPBACK_IP, port = 0)
            try {
                verifyControlAndRevocationFlow(idA, wrapper, certB, storeB, receivedOnB, listener, port)
            } finally {
                listener.close()
            }
        }

    private suspend fun verifyControlAndRevocationFlow(
        idA: Identity,
        wrapper: PassthroughKeyWrapper,
        certB: PeerCert,
        storeB: TrustStore,
        receivedOnB: CopyOnWriteArrayList<WireMessage>,
        listener: TeleportListener,
        port: Int,
    ) {
        val connA = openTestControl(idA, wrapper, port, certB, "MayA")
        connA.writeMessage(ChatText(msgId = "a".repeat(HEX32_LEN), text = "Xin chao tu A"))
        val ended = CompletableDeferred<CloseReason>()
        kotlinx.coroutines.coroutineScope {
            val j = launch { ended.complete(ControlChannel(connA).run {}) }
            waitUntil { receivedOnB.any { it is ChatText } }
            assertEquals("Xin chao tu A", receivedOnB.filterIsInstance<ChatText>().first().text)

            storeB.remove(idA.deviceId)
            listener.revokeDevice(idA.deviceId)
            val reason = withTimeout(TEST_TIMEOUT_MS) { ended.await() }
            assertTrue(reason == CloseReason.CONNECTION_LOST || reason == CloseReason.PEER_CLOSED)
            j.cancel()
        }
        assertControlRejected { openTestControl(idA, wrapper, port, certB, "MayA") }
    }

    @Test
    fun wrongPinnedServerCertThrowsIdentityMismatch() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val idA = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("a"), wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("b"), wrapper)
            val idC = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("c"), wrapper)
            val certC = DeviceIdentity.peerCertFromPem(idC.certPem)
            val listener =
                TeleportListener(
                    identity = idB,
                    keyWrapper = wrapper,
                    hello = testHello(idB.deviceId, "MayB"),
                    initialTrusted = listOf(DeviceIdentity.peerCertFromPem(idA.certPem)),
                    isTrusted = { true },
                ) {}
            val port = listener.start(host = LOOPBACK_IP, port = 0)
            try {
                openTestControl(idA, wrapper, port, certC, "MayA")
                fail("Kỳ vọng lỗi IdentityMismatch")
            } catch (e: IdentityMismatch) {
                assertEquals(LOOPBACK_IP, e.address)
            } finally {
                listener.close()
            }
        }

    @Test
    fun anonymousPairingSavesPeerAndAllowsMtlsControl() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val dirA = tempFolder.newFolder("pairA")
            val dirB = tempFolder.newFolder("pairB")
            val idA = DeviceIdentity.loadOrCreateIdentity(dirA, wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(dirB, wrapper)
            val storeA = TrustStore.load(dirA)
            val storeB = TrustStore.load(dirB)

            val responderCode = CompletableDeferred<String>()
            val serverSaved = CompletableDeferred<PeerCert>()
            val listener =
                TeleportListener(
                    identity = idB,
                    keyWrapper = wrapper,
                    hello = testHello(idB.deviceId, "MayB"),
                    initialTrusted = emptyList(),
                    isTrusted = { fp -> storeB.isTrusted(fp) },
                ) { conn ->
                    if (conn.kind == ConnectionKind.PAIRING) {
                        runServerPairing(conn, idB, storeB, responderCode, serverSaved)
                    }
                }
            val port = listener.start(host = LOOPBACK_IP, port = 0)
            try {
                val connA = TeleportClient.openPairing(listOf(LOOPBACK_IP), port, testHello(idA.deviceId, "MayA"))
                val peerCertB = connA.peer.cert!!
                val codeA = runInitiatorPairing(connA, idA, wrapper, peerCertB, storeA)
                assertEquals(withTimeout(TEST_TIMEOUT_MS) { responderCode.await() }, codeA)
                listener.updateTrusted(listOf(withTimeout(TEST_TIMEOUT_MS) { serverSaved.await() }))
                val ctrlConn = openTestControl(idA, wrapper, port, peerCertB, "MayA")
                assertEquals(idB.deviceId, ctrlConn.peer.hello.deviceId)
                ctrlConn.close()
            } finally {
                listener.close()
            }
        }

    @Test
    fun dataConnectionTransfersVerifiedBlock() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val idA = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("dataA"), wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("dataB"), wrapper)
            val certA = DeviceIdentity.peerCertFromPem(idA.certPem)
            val certB = DeviceIdentity.peerCertFromPem(idB.certPem)
            val receivedBlock = CompletableDeferred<Pair<BlockHeader, ByteArray>>()
            val listener =
                TeleportListener(
                    identity = idB,
                    keyWrapper = wrapper,
                    hello = testHello(idB.deviceId, "MayB"),
                    initialTrusted = listOf(certA),
                    isTrusted = { fp -> fp == certA.fingerprint },
                ) { conn ->
                    if (conn.kind == ConnectionKind.DATA) {
                        conn.readBlock()?.let { receivedBlock.complete(it) }
                    }
                }
            val port = listener.start(host = LOOPBACK_IP, port = 0)
            try {
                val payload = ByteArray(TEST_BLOCK_LEN) { idx -> (idx % BYTE_MOD).toByte() }
                val digest = MessageDigest.getInstance("SHA-256").digest(payload)
                val conn =
                    TeleportClient.openData(
                        address = LOOPBACK_IP,
                        port = port,
                        identity = idA,
                        keyWrapper = wrapper,
                        hello = testHello(idA.deviceId, "MayA"),
                        expectedServerCert = certB,
                        opening = DataOpen(transferId = "b".repeat(HEX32_LEN), fileIndex = 0, resumeSeq = 1L),
                    )
                val header = BlockHeader(index = 0L, length = payload.size, sha256 = digest)
                val chunks = mutableListOf<Int>()
                conn.writeBlock(header, payload) { chunks.add(it) }
                assertEquals(payload.size, chunks.sum())
                val (rxHeader, rxPayload) = withTimeout(TEST_TIMEOUT_MS) { receivedBlock.await() }
                assertEquals(header.index, rxHeader.index)
                assertArrayEquals(digest, rxHeader.sha256)
                assertArrayEquals(payload, rxPayload)
                conn.close()
            } finally {
                listener.close()
            }
        }

    @Test
    fun errorPriorityAndNsdAdapterChecks() {
        val ranked =
            mostRelevantError(
                listOf(
                    Unreachable("timeout", LOOPBACK_IP),
                    VersionMismatch("v2", LOOPBACK_IP, 2),
                    Rejected("closed", LOOPBACK_IP),
                    IdentityMismatch("diff", LOOPBACK_IP),
                ),
            )
        assertTrue(ranked is IdentityMismatch)
        val devId = "c".repeat(HEX32_LEN)
        val txtBytes =
            Discovery.buildTxt(deviceId = devId, name = "Pixel", os = "android")
                .mapValues { (_, v) -> v.toByteArray(Charsets.UTF_8) }
        val parsed =
            NsdRecordAdapter.parseResolved(
                serviceName = devId,
                attributes = txtBytes,
                port = TeleportClient.DEFAULT_PORT,
                hostAddresses = listOf(InetAddress.getByName(LAN_IP)),
            )
        assertNotNull(parsed)
        assertEquals(devId, parsed?.deviceId)
        assertEquals(listOf(LAN_IP), parsed?.addresses)
        assertNull(
            NsdRecordAdapter.parseResolved(
                serviceName = "ten-sai",
                attributes = txtBytes,
                port = TeleportClient.DEFAULT_PORT,
                hostAddresses = listOf(InetAddress.getByName(LAN_IP)),
            ),
        )
    }

    @Test
    fun listenerFallsBackToEphemeralPortWhenPreferredPortIsBusy() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val id = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("busyPort"), wrapper)
            ServerSocket(0, 1, InetAddress.getByName(LOOPBACK_IP)).use { occupied ->
                val listener =
                    TeleportListener(
                        identity = id,
                        keyWrapper = wrapper,
                        hello = testHello(id.deviceId, "MayBusy"),
                        initialTrusted = emptyList(),
                        isTrusted = { false },
                    ) { _ -> }
                val actualPort = listener.start(host = LOOPBACK_IP, port = occupied.localPort)
                try {
                    assertTrue(actualPort > 0 && actualPort != occupied.localPort)
                } finally {
                    listener.close()
                }
            }
        }

    @Test
    fun dataConnectionCloseSkipsDrainWhenShutdownOutputThrowsUnsupported() =
        runBlocking {
            val closedCalled = AtomicBoolean(false)
            val flushedCalled = AtomicBoolean(false)
            val blockingInput =
                object : InputStream() {
                    override fun read(): Int {
                        Thread.sleep(CONSCRYPT_READ_BLOCK_MS)
                        return -1
                    }

                    override fun read(
                        b: ByteArray,
                        off: Int,
                        len: Int,
                    ): Int {
                        Thread.sleep(CONSCRYPT_READ_BLOCK_MS)
                        return -1
                    }
                }
            val trackingOutput =
                object : ByteArrayOutputStream() {
                    override fun flush() {
                        flushedCalled.set(true)
                        super.flush()
                    }
                }
            val fakeSsl =
                FakeUnsupportedHalfCloseSslSocket(
                    inStream = blockingInput,
                    outStream = trackingOutput,
                    onClosed = { closedCalled.set(true) },
                )
            val peerInfo =
                PeerInfo(
                    address = LOOPBACK_IP,
                    port = TeleportClient.DEFAULT_PORT,
                    hello = testHello("d".repeat(HEX32_LEN), "Peer"),
                    cert = null,
                )
            val conn =
                TeleportConnection(
                    socket = fakeSsl,
                    kind = ConnectionKind.DATA,
                    peer = peerInfo,
                    isServer = false,
                )
            val elapsedMs = measureTimeMillis { conn.close() }
            assertTrue("Phải flush output trước khi đóng", flushedCalled.get())
            assertTrue("Phải gọi socket.close()", closedCalled.get())
            assertTrue(
                "Không được treo 15s khi shutdownOutput() bị UnsupportedOperationException ($elapsedMs ms)",
                elapsedMs < FAST_CLOSE_LIMIT_MS,
            )
        }

    @Test
    fun openingAndIoTimeoutsMatchSpecAndListenerCutsSlowloris() =
        runBlocking {
            assertEquals(EXPECTED_OPENING_TIMEOUT_MS, TeleportListener.DEFAULT_OPENING_TIMEOUT_MS)
            assertEquals(EXPECTED_OPENING_TIMEOUT_MS, TeleportClient.DEFAULT_OPENING_TIMEOUT_MS)
            assertEquals(EXPECTED_IO_TIMEOUT_MS, TeleportConnection.DEFAULT_IO_TIMEOUT_MS)

            val wrapper = PassthroughKeyWrapper()
            val id = DeviceIdentity.loadOrCreateIdentity(tempFolder.newFolder("slowloris"), wrapper)
            val listener =
                TeleportListener(
                    identity = id,
                    keyWrapper = wrapper,
                    hello = testHello(id.deviceId, "MaySlow"),
                    initialTrusted = emptyList(),
                    isTrusted = { false },
                    openingTimeoutMs = SHORT_OPENING_TIMEOUT_MS,
                ) { _ -> }
            val port = listener.start(host = LOOPBACK_IP, port = 0)
            try {
                val raw = Socket(LOOPBACK_IP, port)
                raw.soTimeout = SHORT_SOCKET_WAIT_MS
                val elapsedMs =
                    measureTimeMillis {
                        val ctx = TlsConfig.anonymousClientContext()
                        val ssl = ctx.socketFactory.createSocket(raw, LOOPBACK_IP, port, true) as SSLSocket
                        TlsConfig.configureSocket(ssl, isClient = true)
                        ssl.startHandshake()
                        // Nhỏ giọt từng byte header mỗi 80ms để cố tình lách soTimeout đơn lẻ.
                        val helloFrame = Messages.encodeWire(testHello("e".repeat(HEX32_LEN), "Slow"))
                        var closedByPeer = false
                        for (b in helloFrame) {
                            try {
                                ssl.outputStream.write(b.toInt())
                                ssl.outputStream.flush()
                                delay(DRIP_INTERVAL_MS)
                            } catch (_: Exception) {
                                closedByPeer = true
                                break
                            }
                        }
                        if (!closedByPeer) {
                            val drainBuf = ByteArray(DRAIN_PROBE_LEN)
                            while (true) {
                                val r = runCatching { ssl.inputStream.read(drainBuf) }.getOrElse { -1 }
                                if (r < 0) break
                            }
                        }
                        runCatching { ssl.close() }
                    }
                assertTrue(
                    "Slowloris phải bị ngắt theo tổng openingTimeoutMs ($elapsedMs ms)",
                    elapsedMs < SLOWLORIS_MAX_ELAPSED_MS,
                )
            } finally {
                listener.close()
            }
        }

    @Test
    fun readBlockTimesOutAndOnReceivedFiresIncrementally() =
        runBlocking {
            val closedCalled = AtomicBoolean(false)
            val silentInput =
                object : InputStream() {
                    override fun read(): Int {
                        throw SocketTimeoutException("read timed out")
                    }

                    override fun read(
                        b: ByteArray,
                        off: Int,
                        len: Int,
                    ): Int {
                        throw SocketTimeoutException("read timed out")
                    }
                }
            val peerInfo =
                PeerInfo(
                    address = LOOPBACK_IP,
                    port = TeleportClient.DEFAULT_PORT,
                    hello = testHello("f".repeat(HEX32_LEN), "Peer"),
                    cert = null,
                )
            val timeoutSocket =
                FakeUnsupportedHalfCloseSslSocket(silentInput, ByteArrayOutputStream()) {
                    closedCalled.set(true)
                }
            val timeoutConn =
                TeleportConnection(
                    socket = timeoutSocket,
                    kind = ConnectionKind.DATA,
                    peer = peerInfo,
                    isServer = false,
                    ioTimeoutMs = SHORT_IO_TIMEOUT_MS,
                )
            var threw = false
            try {
                timeoutConn.readBlock()
            } catch (_: ConnectionLostError) {
                threw = true
            }
            assertTrue("readBlock phải ném ConnectionLostError khi socket timeout", threw)

            val largeText = "A".repeat(LARGE_CHAT_LEN)
            val frame = Messages.encodeWire(ChatText(msgId = "b".repeat(HEX32_LEN), text = largeText))
            var offset = 0
            val chunkedInput =
                object : InputStream() {
                    override fun read(): Int =
                        if (offset < frame.size) {
                            frame[offset++].toInt() and BYTE_MASK
                        } else {
                            -1
                        }

                    override fun read(
                        b: ByteArray,
                        off: Int,
                        len: Int,
                    ): Int {
                        if (offset >= frame.size) return -1
                        val n = minOf(READ_CHUNK_STEP, len, frame.size - offset)
                        frame.copyInto(b, destinationOffset = off, startIndex = offset, endIndex = offset + n)
                        offset += n
                        return n
                    }
                }
            val recvTicks = AtomicInteger(0)
            val chunkedConn =
                TeleportConnection(
                    socket = FakeUnsupportedHalfCloseSslSocket(chunkedInput, ByteArrayOutputStream()) {},
                    kind = ConnectionKind.CONTROL,
                    peer = peerInfo,
                    isServer = false,
                )
            chunkedConn.onReceived = { recvTicks.incrementAndGet() }
            val parsed = chunkedConn.readMessage(Framing.MAX_MESSAGE_SIZE) as ChatText
            assertEquals(largeText, parsed.text)
            assertTrue("onReceived phải được gọi nhiều lần theo chunk (${recvTicks.get()})", recvTicks.get() > 2)
        }

    private fun createControlListener(
        idB: Identity,
        wrapper: PassthroughKeyWrapper,
        initialTrusted: List<PeerCert>,
        isTrusted: (String) -> Boolean,
        received: CopyOnWriteArrayList<WireMessage>,
    ): TeleportListener =
        TeleportListener(
            identity = idB,
            keyWrapper = wrapper,
            hello = testHello(idB.deviceId, "MayB"),
            initialTrusted = initialTrusted,
            isTrusted = isTrusted,
        ) { conn ->
            if (conn.kind == ConnectionKind.CONTROL) {
                ControlChannel(conn).run { msg -> received.add(msg) }
            }
        }

    private suspend fun openTestControl(
        id: Identity,
        wrapper: PassthroughKeyWrapper,
        port: Int,
        expected: PeerCert,
        name: String,
    ): TeleportConnection =
        TeleportClient.openControl(
            addresses = listOf(LOOPBACK_IP),
            port = port,
            identity = id,
            keyWrapper = wrapper,
            hello = testHello(id.deviceId, name),
            expectedServerCert = expected,
        )

    private suspend fun assertControlRejected(block: suspend () -> Unit) {
        try {
            block()
            fail("Kỳ vọng kết nối bị từ chối sau khi thu hồi quyền")
        } catch (_: ConnectError) {
            // Thành công.
        }
    }

    private suspend fun runServerPairing(
        conn: TeleportConnection,
        idB: Identity,
        storeB: TrustStore,
        responderCode: CompletableDeferred<String>,
        serverSaved: CompletableDeferred<PeerCert>,
    ) {
        val req = conn.opening as PairRequest
        val responder =
            PairingResponder(
                selfFingerprint = idB.fingerprint,
                peerHello = conn.peer.hello,
                nonceResponder = ByteArray(PairingCode.NONCE_SIZE) { NONCE_FILL_B },
                parsePeerCertPem = { pem ->
                    val peer = DeviceIdentity.peerCertFromPem(pem)
                    DeviceCert(peer.deviceId, peer.fingerprint, peer.pem)
                },
                verifyProof = { cert, payload, sig ->
                    DeviceIdentity.verifyPairingProof(DeviceIdentity.peerCertFromPem(cert.pem), payload, sig)
                },
            )
        var now = 1.0
        applyResponderActions(
            conn,
            responder,
            responder.handle(PairingEvent.MessageReceived(req), now),
            now,
            storeB,
            responderCode,
            serverSaved,
        )
        while (serverSaved.isActive) {
            val next = conn.readMessage() ?: break
            now += STEP_SEC
            val acts = responder.handle(PairingEvent.MessageReceived(next), now)
            applyResponderActions(conn, responder, acts, now, storeB, responderCode, serverSaved)
        }
    }

    private suspend fun applyResponderActions(
        conn: TeleportConnection,
        responder: PairingResponder,
        actions: List<PairingAction>,
        now: Double,
        storeB: TrustStore,
        responderCode: CompletableDeferred<String>,
        serverSaved: CompletableDeferred<PeerCert>,
    ) {
        var needConfirm = false
        for (action in actions) {
            when (action) {
                is PairingAction.SendMessage -> conn.writeMessage(action.message)
                is PairingAction.ShowCode -> {
                    responderCode.complete(action.code)
                    needConfirm = true
                }
                is PairingAction.SavePeer -> {
                    val saved = DeviceIdentity.peerCertFromPem(action.peer.pem)
                    storeB.add(saved, action.peerName)
                    serverSaved.complete(saved)
                }
                else -> Unit
            }
        }
        if (needConfirm) {
            val confirms = responder.handle(PairingEvent.UserConfirmed, now)
            applyResponderActions(conn, responder, confirms, now, storeB, responderCode, serverSaved)
        }
    }

    private suspend fun runInitiatorPairing(
        conn: TeleportConnection,
        idA: Identity,
        wrapper: PassthroughKeyWrapper,
        peerCertB: PeerCert,
        storeA: TrustStore,
    ): String {
        val initiator =
            PairingInitiator(
                selfFingerprint = idA.fingerprint,
                selfCertPem = idA.certPem,
                peerCert = DeviceCert(peerCertB.deviceId, peerCertB.fingerprint, peerCertB.pem),
                peerHello = conn.peer.hello,
                nonceInitiator = ByteArray(PairingCode.NONCE_SIZE) { NONCE_FILL_A },
                signer = { payload -> DeviceIdentity.signPayload(idA, wrapper, payload) },
            )
        var now = 1.0
        val holder = PairingStateHolder()
        applyInitiatorActions(conn, initiator, initiator.handle(PairingEvent.Start, now), now, storeA, holder)
        while (!holder.done) {
            val next = conn.readMessage() ?: break
            now += STEP_SEC
            val acts = initiator.handle(PairingEvent.MessageReceived(next), now)
            applyInitiatorActions(conn, initiator, acts, now, storeA, holder)
        }
        return requireNotNull(holder.code) { "không nhận được mã ghép đôi" }
    }

    private suspend fun applyInitiatorActions(
        conn: TeleportConnection,
        initiator: PairingInitiator,
        actions: List<PairingAction>,
        now: Double,
        storeA: TrustStore,
        holder: PairingStateHolder,
    ) {
        var needConfirm = false
        for (action in actions) {
            when (action) {
                is PairingAction.SendMessage -> conn.writeMessage(action.message)
                is PairingAction.ShowCode -> {
                    holder.code = action.code
                    needConfirm = true
                }
                is PairingAction.SavePeer ->
                    storeA.add(DeviceIdentity.peerCertFromPem(action.peer.pem), action.peerName)
                is PairingAction.Close -> holder.done = action.outcome == PairingOutcome.PAIRED
                else -> Unit
            }
        }
        if (needConfirm) {
            val confirms = initiator.handle(PairingEvent.UserConfirmed, now)
            applyInitiatorActions(conn, initiator, confirms, now, storeA, holder)
        }
    }

    private suspend fun waitUntil(predicate: () -> Boolean) {
        withTimeout(TEST_TIMEOUT_MS) {
            while (!predicate()) {
                delay(POLL_STEP_MS)
            }
        }
    }

    private fun testHello(
        deviceId: String,
        name: String,
    ): Hello =
        Hello(
            protocol = ProtocolConstants.PROTOCOL_VERSION,
            deviceId = deviceId,
            name = name,
            appVersion = "2.0.0",
            os = "android",
            capabilities = listOf(MessageRules.CAP_SWARM_V1),
        )

    private class PairingStateHolder(
        var code: String? = null,
        var done: Boolean = false,
    )

    private class FakeUnsupportedHalfCloseSslSocket(
        private val inStream: InputStream,
        private val outStream: OutputStream,
        private val onClosed: () -> Unit,
    ) : SSLSocket() {
        private var timeout: Int = 0

        override fun getInputStream(): InputStream = inStream

        override fun getOutputStream(): OutputStream = outStream

        override fun shutdownOutput(): Unit = throw UnsupportedOperationException("Conscrypt unsupported")

        override fun setSoTimeout(timeout: Int) {
            this.timeout = timeout
        }

        override fun getSoTimeout(): Int = timeout

        override fun close() {
            onClosed()
        }

        override fun getSupportedCipherSuites(): Array<String> = emptyArray()

        override fun getEnabledCipherSuites(): Array<String> = emptyArray()

        override fun setEnabledCipherSuites(suites: Array<out String>?) = Unit

        override fun getSupportedProtocols(): Array<String> = emptyArray()

        override fun getEnabledProtocols(): Array<String> = emptyArray()

        override fun setEnabledProtocols(protocols: Array<out String>?) = Unit

        override fun getSession(): SSLSession = throw UnsupportedOperationException()

        override fun addHandshakeCompletedListener(listener: HandshakeCompletedListener?) = Unit

        override fun removeHandshakeCompletedListener(listener: HandshakeCompletedListener?) = Unit

        override fun startHandshake() = Unit

        override fun setUseClientMode(mode: Boolean) = Unit

        override fun getUseClientMode(): Boolean = true

        override fun setNeedClientAuth(need: Boolean) = Unit

        override fun getNeedClientAuth(): Boolean = false

        override fun setWantClientAuth(want: Boolean) = Unit

        override fun getWantClientAuth(): Boolean = false

        override fun setEnableSessionCreation(flag: Boolean) = Unit

        override fun getEnableSessionCreation(): Boolean = true
    }

    companion object {
        private const val LOOPBACK_IP = "127.0.0.1"
        private const val LAN_IP = "192.168.1.42"
        private const val HEX32_LEN = 32
        private const val TEST_BLOCK_LEN = 128 * 1024
        private const val BYTE_MOD = 251
        private const val NONCE_FILL_A: Byte = 0x11
        private const val NONCE_FILL_B: Byte = 0x22
        private const val STEP_SEC = 0.05
        private const val POLL_STEP_MS = 20L
        private const val TEST_TIMEOUT_MS = 10_000L
        private const val GLOBAL_TIMEOUT_SEC = 45L
        private const val CONSCRYPT_READ_BLOCK_MS = 5_000L
        private const val FAST_CLOSE_LIMIT_MS = 1_500L
        private const val EXPECTED_OPENING_TIMEOUT_MS = 10_000
        private const val EXPECTED_IO_TIMEOUT_MS = 30_000
        private const val SHORT_OPENING_TIMEOUT_MS = 350
        private const val SHORT_IO_TIMEOUT_MS = 250
        private const val SHORT_SOCKET_WAIT_MS = 2_000
        private const val DRIP_INTERVAL_MS = 70L
        private const val SLOWLORIS_MAX_ELAPSED_MS = 3_000L
        private const val DRAIN_PROBE_LEN = 256
        private const val LARGE_CHAT_LEN = 1024
        private const val READ_CHUNK_STEP = 128
        private const val BYTE_MASK = 0xFF
    }
}
