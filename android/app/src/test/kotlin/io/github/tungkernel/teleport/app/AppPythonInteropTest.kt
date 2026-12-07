package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertArrayEquals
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
import java.io.InputStream
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.security.MessageDigest
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

class AppPythonInteropTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout(GLOBAL_TIMEOUT_SEC, TimeUnit.SECONDS)

    @Test
    fun kotlinSendsMultiBlockFileToPythonDesktopServer() =
        runBlocking {
            val ctx = createInteropContext("sendToPy")
            val ktSendFile = File(tempFolder.root, "kotlin_to_python.bin")
            val payload = ByteArray(TEST_FILE_BYTES) { idx -> ((idx * PRIME_MULT) and BYTE_MASK).toByte() }
            ktSendFile.writeBytes(payload)
            val pyRecvOut = File(tempFolder.root, "py_received.bin")
            val handle =
                startPythonSession(
                    ctx.pythonExe,
                    listOf(
                        "python_server_receives",
                        ctx.pyHome.absolutePath,
                        ctx.ktPemFile.absolutePath,
                        pyRecvOut.absolutePath,
                    ),
                )
            try {
                val pyDevId = connectKotlinToReadyPython(handle, ctx)
                val tid = ctx.node.sendFiles(pyDevId, listOf(LocalFileSource(ktSendFile)))
                val pyRecvEv = awaitEvent(handle, "python_received_ok")
                assertEquals(sha256Hex(payload), pyRecvEv["sha256"]!!.jsonPrimitive.content)
                assertArrayEquals(payload, pyRecvOut.readBytes())
                awaitTransferCompleted(ctx.node, tid)
                stopPythonCleanly(handle)
            } finally {
                ctx.node.stop()
                handle.close()
            }
        }

    @Test
    fun pythonDesktopSendsMultiBlockFileToKotlinNode() =
        runBlocking {
            val ctx = createInteropContext("recvFromPy")
            ctx.node.updateSettings { it.copy(autoAccept = true) }
            val payload = ByteArray(TEST_FILE_BYTES) { idx -> ((idx * PRIME_MULT_B) and BYTE_MASK).toByte() }
            val pySendFile = File(tempFolder.root, "python_to_kotlin.bin").apply { writeBytes(payload) }
            val handle =
                startPythonSession(
                    ctx.pythonExe,
                    listOf(
                        "python_server_sends",
                        ctx.pyHome.absolutePath,
                        ctx.ktPemFile.absolutePath,
                        pySendFile.absolutePath,
                    ),
                )
            try {
                connectKotlinToReadyPython(handle, ctx)
                awaitEvent(handle, "python_sent_verified")
                val exported = File(ctx.ktOut, "python_to_kotlin.bin")
                assertTrue("Thiếu tệp nhận từ Python", exported.exists())
                assertArrayEquals(payload, exported.readBytes())
                stopPythonCleanly(handle)
            } finally {
                ctx.node.stop()
                handle.close()
            }
        }

    private fun createInteropContext(prefix: String): InteropContext {
        val pythonExe = resolvePythonExecutable()
        val pyHome = tempFolder.newFolder("${prefix}_py")
        val ktCfg = tempFolder.newFolder("${prefix}_cfg")
        val ktOut = tempFolder.newFolder("${prefix}_out")
        val ktStage = tempFolder.newFolder("${prefix}_stg")
        val wrapper = PassthroughKeyWrapper()
        val ktId = DeviceIdentity.loadOrCreateIdentity(ktCfg, wrapper)
        val ktPemFile = File(tempFolder.root, "${prefix}_kt.pem").apply { writeText(ktId.certPem) }
        val node =
            TeleportNode(
                TeleportNodeConfig(
                    configDir = ktCfg,
                    stagingDir = ktStage,
                    keyWrapper = wrapper,
                    exporterProvider = { DirectoryReceiveExporter(ktOut) },
                ),
            )
        return InteropContext(pythonExe, pyHome, ktCfg, ktOut, ktPemFile, node)
    }

    private suspend fun connectKotlinToReadyPython(
        handle: PythonSessionHandle,
        ctx: InteropContext,
    ): String {
        val ready = awaitEvent(handle, "ready")
        val pyPort = ready["port"]!!.jsonPrimitive.int
        val pyDevId = ready["device_id"]!!.jsonPrimitive.content
        val pyCert = DeviceIdentity.peerCertFromPem(ready["cert_pem"]!!.jsonPrimitive.content)
        TrustStore.load(ctx.ktCfg).add(pyCert, "PythonServer")
        ctx.node.start(host = LOOPBACK_IP, port = 0)
        ctx.node.connectPeer(pyDevId, listOf(LOOPBACK_IP), pyPort)
        withTimeout(INTEROP_TIMEOUT_MS) {
            ctx.node.peers.first { peers -> peers.any { it.deviceId == pyDevId && it.online } }
        }
        return pyDevId
    }

    private suspend fun awaitTransferCompleted(
        node: TeleportNode,
        tid: String,
    ) {
        val done =
            withTimeout(INTEROP_TIMEOUT_MS) {
                node.transfers.first { list ->
                    list.any { it.transferId == tid && it.status == TransferStatus.COMPLETED }
                }.first { it.transferId == tid }
            }
        assertEquals(TransferStatus.COMPLETED, done.status)
    }

    private fun stopPythonCleanly(handle: PythonSessionHandle) {
        val stdin = BufferedWriter(OutputStreamWriter(handle.process.outputStream, Charsets.UTF_8))
        stdin.write("QUIT\n")
        stdin.flush()
        assertTrue(handle.process.waitFor(PROC_EXIT_SEC, TimeUnit.SECONDS))
    }

    private fun resolvePythonExecutable(): String {
        val explicit = System.getProperty("teleport.pythonExe")?.trim().orEmpty()
        Assume.assumeTrue("Thiếu teleport.pythonExe — bỏ qua kiểm thử liên thông :app", explicit.isNotEmpty())
        return explicit
    }

    private fun startPythonSession(
        pythonExe: String,
        args: List<String>,
    ): PythonSessionHandle {
        val repoRoot = System.getProperty("teleport.repoRoot") ?: error("thiếu teleport.repoRoot")
        val scriptPath = File(repoRoot, "android/app/src/test/resources/app_interop_helper.py").absolutePath
        val pb = ProcessBuilder(listOf(pythonExe, scriptPath) + args)
        pb.directory(File(repoRoot))
        pb.environment()["PYTHONUTF8"] = "1"
        val process = pb.start()
        val events = LinkedBlockingQueue<JsonObject>()
        val stderrLog = StringBuffer()
        val outThread =
            spawnReader(process.inputStream) { line ->
                val trimmed = line.trim()
                if (trimmed.startsWith("{")) {
                    events.offer(Json.parseToJsonElement(trimmed) as JsonObject)
                }
            }
        val errThread = spawnReader(process.errorStream) { line -> stderrLog.appendLine(line) }
        return PythonSessionHandle(process, events, stderrLog, outThread, errThread)
    }

    private fun spawnReader(
        stream: InputStream,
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
        return found ?: fail(
            "Quá giờ chờ sự kiện Python '$expectedEvent'. " +
                "alive=${handle.process.isAlive}, stderr:\n${handle.stderrLog}",
        ).let { error("không tới được") }
    }

    private fun sha256Hex(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    private class InteropContext(
        val pythonExe: String,
        val pyHome: File,
        val ktCfg: File,
        val ktOut: File,
        val ktPemFile: File,
        val node: TeleportNode,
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
        private const val TEST_FILE_BYTES = 2 * 1024 * 1024 + 131_072
        private const val PRIME_MULT = 37
        private const val PRIME_MULT_B = 53
        private const val BYTE_MASK = 0xFF
        private const val GLOBAL_TIMEOUT_SEC = 60L
        private const val INTEROP_TIMEOUT_MS = 25_000L
        private const val POLL_INTERVAL_MS = 100L
        private const val PROC_EXIT_SEC = 10L
        private const val THREAD_JOIN_MS = 2_000L
    }
}
