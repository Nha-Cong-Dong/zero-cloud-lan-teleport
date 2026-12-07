package io.github.tungkernel.teleport.net

import io.github.tungkernel.teleport.core.ChatText
import io.github.tungkernel.teleport.core.ConnectionKind
import io.github.tungkernel.teleport.core.DeviceCert
import io.github.tungkernel.teleport.core.Hello
import io.github.tungkernel.teleport.core.PairRequest
import io.github.tungkernel.teleport.core.PairingAction
import io.github.tungkernel.teleport.core.PairingCode
import io.github.tungkernel.teleport.core.PairingEvent
import io.github.tungkernel.teleport.core.PairingInitiator
import io.github.tungkernel.teleport.core.PairingOutcome
import io.github.tungkernel.teleport.core.PairingResponder
import io.github.tungkernel.teleport.core.ProtocolConstants
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.Identity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import io.github.tungkernel.teleport.trust.PeerCert
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Assume
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.rules.Timeout
import java.io.BufferedReader
import java.io.BufferedWriter
import java.io.File
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

class PythonInteropTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout(GLOBAL_TIMEOUT_SEC, TimeUnit.SECONDS)

    @Test
    fun kotlinClientInteroperatesWithPythonServer() =
        runBlocking {
            val pythonExe = resolvePythonExecutable()
            val pyHome = tempFolder.newFolder("pyServer")
            val ktHome = tempFolder.newFolder("ktClient")
            val handle = startPythonSession(pythonExe, listOf("server", pyHome.absolutePath))
            val stdin = BufferedWriter(OutputStreamWriter(handle.process.outputStream, Charsets.UTF_8))
            try {
                val ready = awaitEvent(handle, "ready")
                val port = ready["port"]!!.jsonPrimitive.int
                val pyCert = DeviceIdentity.peerCertFromPem(ready["cert_pem"]!!.jsonPrimitive.content)
                verifyKotlinAgainstPythonServer(ktHome, port, pyCert, handle, stdin)
            } finally {
                handle.close()
            }
        }

    private suspend fun verifyKotlinAgainstPythonServer(
        ktHome: File,
        port: Int,
        pyCert: PeerCert,
        handle: PythonSessionHandle,
        stdin: BufferedWriter,
    ) {
        val wrapper = PassthroughKeyWrapper()
        val ktId = DeviceIdentity.loadOrCreateIdentity(ktHome, wrapper)
        val ktStore = TrustStore.load(ktHome)
        val pairConn = TeleportClient.openPairing(listOf(LOOPBACK_IP), port, testHello(ktId.deviceId, "KotlinClient"))
        val ktCode = runKotlinInitiatorPairing(pairConn, ktId, wrapper, pyCert, ktStore)
        pairConn.close()

        assertEquals(awaitEvent(handle, "show_code")["code"]!!.jsonPrimitive.content, ktCode)
        awaitEvent(handle, "responder_trust_updated")

        val ctrl =
            TeleportClient.openControl(
                addresses = listOf(LOOPBACK_IP),
                port = port,
                identity = ktId,
                keyWrapper = wrapper,
                hello = testHello(ktId.deviceId, "KotlinClient"),
                expectedServerCert = pyCert,
            )
        verifyControlAndPythonUnpair(ctrl, ktId, wrapper, port, pyCert, handle, stdin)
    }

    private suspend fun verifyControlAndPythonUnpair(
        ctrl: TeleportConnection,
        ktId: Identity,
        wrapper: PassthroughKeyWrapper,
        port: Int,
        pyCert: PeerCert,
        handle: PythonSessionHandle,
        stdin: BufferedWriter,
    ) {
        val replyReceived = CompletableDeferred<String>()
        val ctrlEnded = CompletableDeferred<CloseReason>()
        val runJob =
            kotlinx.coroutines.coroutineScope {
                val j =
                    launch {
                        ctrlEnded.complete(
                            ControlChannel(ctrl).run { msg ->
                                if (msg is ChatText) replyReceived.complete(msg.text)
                            },
                        )
                    }
                ctrl.writeMessage(ChatText(msgId = "e".repeat(HEX32_LEN), text = "Xin chào Python từ Kotlin"))
                assertEquals(
                    "Xin chào Python từ Kotlin",
                    awaitEvent(handle, "server_received_chat")["text"]!!.jsonPrimitive.content,
                )
                assertEquals("Chào Kotlin từ Python", withTimeout(INTEROP_TIMEOUT_MS) { replyReceived.await() })
                stdin.write("UNPAIR_ALL\n")
                stdin.flush()
                awaitEvent(handle, "unpaired")
                withTimeout(INTEROP_TIMEOUT_MS) { ctrlEnded.await() }
                j
            }
        runJob.cancel()
        assertRejectedControl(ktId, wrapper, port, pyCert)
        stdin.write("QUIT\n")
        stdin.flush()
        assertTrue(handle.process.waitFor(PROC_EXIT_SEC, TimeUnit.SECONDS))
    }

    private suspend fun assertRejectedControl(
        ktId: Identity,
        wrapper: PassthroughKeyWrapper,
        port: Int,
        pyCert: PeerCert,
    ) {
        try {
            TeleportClient.openControl(
                addresses = listOf(LOOPBACK_IP),
                port = port,
                identity = ktId,
                keyWrapper = wrapper,
                hello = testHello(ktId.deviceId, "KotlinClient"),
                expectedServerCert = pyCert,
            )
            fail("Kỳ vọng Kotlin client bị từ chối sau khi Python hủy ghép đôi")
        } catch (_: ConnectError) {
            // Đạt yêu cầu.
        }
    }

    @Test
    fun pythonClientInteroperatesWithKotlinServer() =
        runBlocking {
            val pythonExe = resolvePythonExecutable()
            val pyHome = tempFolder.newFolder("pyClient")
            val ktHome = tempFolder.newFolder("ktServer")
            val wrapper = PassthroughKeyWrapper()
            val ktId = DeviceIdentity.loadOrCreateIdentity(ktHome, wrapper)
            val ktStore = TrustStore.load(ktHome)
            val ktShowCode = CompletableDeferred<String>()
            val ktChatSeen = CompletableDeferred<String>()
            val listener = createKotlinInteropListener(ktId, wrapper, ktStore, ktShowCode, ktChatSeen)
            val port = listener.start(host = LOOPBACK_IP, port = 0)
            val handle = startPythonSession(pythonExe, listOf("client", pyHome.absolutePath, port.toString()))
            try {
                assertEquals(
                    awaitEvent(handle, "show_code")["code"]!!.jsonPrimitive.content,
                    withTimeout(INTEROP_TIMEOUT_MS) { ktShowCode.await() },
                )
                awaitEvent(handle, "paired")
                val seenText = awaitDeferredWithLog(handle, "ktChatSeen") { ktChatSeen.await() }
                assertEquals("Chào Kotlin từ Python client", seenText)

                val pyPeer = ktStore.devices().first()
                ktStore.remove(pyPeer.deviceId)
                listener.revokeDevice(pyPeer.deviceId)
                awaitEvent(handle, "client_control_ended")
                awaitEvent(handle, "reconnect_blocked")
                assertTrue(handle.process.waitFor(PROC_EXIT_SEC, TimeUnit.SECONDS))
                assertEquals(0, handle.process.exitValue())
            } finally {
                listener.close()
                handle.close()
            }
        }

    private fun createKotlinInteropListener(
        ktId: Identity,
        wrapper: PassthroughKeyWrapper,
        ktStore: TrustStore,
        ktShowCode: CompletableDeferred<String>,
        ktChatSeen: CompletableDeferred<String>,
    ): TeleportListener {
        var holder: TeleportListener? = null
        val listener =
            TeleportListener(
                identity = ktId,
                keyWrapper = wrapper,
                hello = testHello(ktId.deviceId, "KotlinServer"),
                initialTrusted = emptyList(),
                isTrusted = { fp -> ktStore.isTrusted(fp) },
            ) { conn ->
                if (conn.kind == ConnectionKind.PAIRING) {
                    val saved = runKotlinResponderPairing(conn, ktId, ktStore, ktShowCode)
                    holder?.updateTrusted(listOf(saved))
                } else if (conn.kind == ConnectionKind.CONTROL) {
                    ControlChannel(conn).run { msg ->
                        if (msg is ChatText) ktChatSeen.complete(msg.text)
                    }
                }
            }
        holder = listener
        return listener
    }

    private suspend fun runKotlinInitiatorPairing(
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
        val holder = InitiatorStateHolder()
        processInitiatorActions(conn, initiator, initiator.handle(PairingEvent.Start, now), now, storeA, holder)
        while (!holder.done) {
            val next = conn.readMessage() ?: break
            now += STEP_SEC
            val acts = initiator.handle(PairingEvent.MessageReceived(next), now)
            processInitiatorActions(conn, initiator, acts, now, storeA, holder)
        }
        return requireNotNull(holder.code) { "thiếu mã ghép đôi" }
    }

    private suspend fun processInitiatorActions(
        conn: TeleportConnection,
        initiator: PairingInitiator,
        actions: List<PairingAction>,
        now: Double,
        storeA: TrustStore,
        holder: InitiatorStateHolder,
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
            processInitiatorActions(conn, initiator, confirms, now, storeA, holder)
        }
    }

    private suspend fun runKotlinResponderPairing(
        conn: TeleportConnection,
        idB: Identity,
        storeB: TrustStore,
        showCodeOut: CompletableDeferred<String>,
    ): PeerCert {
        val req = conn.opening as PairRequest
        val responder =
            PairingResponder(
                selfFingerprint = idB.fingerprint,
                peerHello = conn.peer.hello,
                nonceResponder = ByteArray(PairingCode.NONCE_SIZE) { NONCE_FILL_B },
                parsePeerCertPem = { pem ->
                    val pc = DeviceIdentity.peerCertFromPem(pem)
                    DeviceCert(pc.deviceId, pc.fingerprint, pc.pem)
                },
                verifyProof = { cert, payload, sig ->
                    DeviceIdentity.verifyPairingProof(DeviceIdentity.peerCertFromPem(cert.pem), payload, sig)
                },
            )
        var now = 1.0
        val holder = ResponderStateHolder()
        processResponderActions(
            conn,
            responder,
            responder.handle(PairingEvent.MessageReceived(req), now),
            now,
            storeB,
            showCodeOut,
            holder,
        )
        while (!holder.done) {
            val next = conn.readMessage() ?: break
            now += STEP_SEC
            val acts = responder.handle(PairingEvent.MessageReceived(next), now)
            processResponderActions(conn, responder, acts, now, storeB, showCodeOut, holder)
        }
        return requireNotNull(holder.savedPeer) { "ghép đôi không lưu được chứng chỉ peer" }
    }

    private suspend fun processResponderActions(
        conn: TeleportConnection,
        responder: PairingResponder,
        actions: List<PairingAction>,
        now: Double,
        storeB: TrustStore,
        showCodeOut: CompletableDeferred<String>,
        holder: ResponderStateHolder,
    ) {
        var needConfirm = false
        for (action in actions) {
            when (action) {
                is PairingAction.SendMessage -> conn.writeMessage(action.message)
                is PairingAction.ShowCode -> {
                    showCodeOut.complete(action.code)
                    needConfirm = true
                }
                is PairingAction.SavePeer -> {
                    val saved = DeviceIdentity.peerCertFromPem(action.peer.pem)
                    storeB.add(saved, action.peerName)
                    holder.savedPeer = saved
                }
                is PairingAction.Close -> holder.done = true
                else -> Unit
            }
        }
        if (needConfirm) {
            val confirms = responder.handle(PairingEvent.UserConfirmed, now)
            processResponderActions(conn, responder, confirms, now, storeB, showCodeOut, holder)
        }
    }

    private fun resolvePythonExecutable(): String {
        val explicit = System.getProperty("teleport.pythonExe")?.trim().orEmpty()
        Assume.assumeTrue("Thiếu teleport.pythonExe — bỏ qua kiểm thử liên thông Python", explicit.isNotEmpty())
        return explicit
    }

    private fun startPythonSession(
        pythonExe: String,
        args: List<String>,
    ): PythonSessionHandle {
        val repoRoot = System.getProperty("teleport.repoRoot") ?: error("thiếu teleport.repoRoot")
        val scriptPath = File(repoRoot, "android/net/src/test/resources/interop_helper.py").absolutePath
        val pb = ProcessBuilder(listOf(pythonExe, scriptPath) + args)
        pb.directory(File(repoRoot))
        pb.environment()["PYTHONUTF8"] = "1"
        val process = pb.start()
        val events = LinkedBlockingQueue<JsonObject>()
        val stderrLog = StringBuffer()
        val outThread =
            spawnDaemonReader(process.inputStream) { line ->
                val trimmed = line.trim()
                if (trimmed.startsWith("{")) {
                    events.offer(Json.parseToJsonElement(trimmed) as JsonObject)
                }
            }
        val errThread = spawnDaemonReader(process.errorStream) { line -> stderrLog.appendLine(line) }
        return PythonSessionHandle(process, events, stderrLog, outThread, errThread)
    }

    private fun spawnDaemonReader(
        stream: java.io.InputStream,
        onLine: (String) -> Unit,
    ): Thread {
        val t =
            Thread {
                BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { br ->
                    while (true) {
                        val line = br.readLine() ?: break
                        onLine(line)
                    }
                }
            }
        t.isDaemon = true
        t.start()
        return t
    }

    private suspend fun <T> awaitDeferredWithLog(
        handle: PythonSessionHandle,
        label: String,
        block: suspend () -> T,
    ): T =
        try {
            withTimeout(INTEROP_TIMEOUT_MS) { block() }
        } catch (e: Exception) {
            fail(
                "Quá giờ chờ '$label' (${e.javaClass.simpleName}: ${e.message}). " +
                    "alive=${handle.process.isAlive}, events=${handle.events.toList()}, stderr:\n${handle.stderrLog}",
            )
            error("không tới được")
        }

    private fun awaitEvent(
        handle: PythonSessionHandle,
        expectedEvent: String,
    ): JsonObject {
        val deadline = System.currentTimeMillis() + INTEROP_TIMEOUT_MS
        var found: JsonObject? = null
        while (found == null && System.currentTimeMillis() < deadline) {
            val item = handle.events.poll(POLL_INTERVAL_MS, TimeUnit.MILLISECONDS)
            if (item != null && item["event"]?.jsonPrimitive?.content == expectedEvent) {
                found = item
            }
        }
        return found ?: fail("Quá giờ chờ sự kiện Python '$expectedEvent'. stderr:\n${handle.stderrLog}").let {
            error("không tới được")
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
        )

    private class InitiatorStateHolder(
        var code: String? = null,
        var done: Boolean = false,
    )

    private class ResponderStateHolder(
        var savedPeer: PeerCert? = null,
        var done: Boolean = false,
    )

    private class PythonSessionHandle(
        val process: Process,
        val events: LinkedBlockingQueue<JsonObject>,
        val stderrLog: StringBuffer,
        private val outThread: Thread,
        private val errThread: Thread,
    ) {
        fun close() {
            process.destroyForcibly()
            outThread.join(THREAD_JOIN_MS)
            errThread.join(THREAD_JOIN_MS)
        }
    }

    companion object {
        private const val LOOPBACK_IP = "127.0.0.1"
        private const val HEX32_LEN = 32
        private const val NONCE_FILL_A: Byte = 0x31
        private const val NONCE_FILL_B: Byte = 0x42
        private const val STEP_SEC = 0.05
        private const val INTEROP_TIMEOUT_MS = 15_000L
        private const val POLL_INTERVAL_MS = 100L
        private const val PROC_EXIT_SEC = 10L
        private const val THREAD_JOIN_MS = 2_000L
        private const val GLOBAL_TIMEOUT_SEC = 45L
    }
}
