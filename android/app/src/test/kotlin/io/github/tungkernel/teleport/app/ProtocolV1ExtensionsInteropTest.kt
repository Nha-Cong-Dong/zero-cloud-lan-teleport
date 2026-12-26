package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.trust.DeviceIdentity
import io.github.tungkernel.teleport.trust.PassthroughKeyWrapper
import io.github.tungkernel.teleport.trust.TrustStore
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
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

/**
 * Kiểm thử liên thông trực tiếp giữa `teleport.app.node.Node` thật (Python) và `TeleportNode` thật (Kotlin)
 * cho các mở rộng `protocol = 1`: `stream-v1`, `multi-stream-v1` và `pause-v1`.
 */
class ProtocolV1ExtensionsInteropTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout(GLOBAL_TIMEOUT_SEC, TimeUnit.SECONDS)

    @Test
    fun streamV1MultiFileBidirectionalPythonAndKotlin() =
        runBlocking {
            val ctx = createNodeContext("streamV1", rateLimitBps = 0)
            try {
                val (pyDevId, ktDevId) = connectBothNodes(ctx)
                val ktPayloads = createMixedBatch(ctx.ktSrcDir, prefix = "kt_stream", seed = SEED_A)
                val ktTid = ctx.node.sendFiles(pyDevId, ktPayloads.keys.map { LocalFileSource(File(ctx.ktSrcDir, it)) })
                val pyRecvFin = awaitTransferFinished(ctx.handle, ktTid, "receive")
                assertEquals("done", pyRecvFin["result"]!!.jsonPrimitive.content)
                awaitKotlinStatus(ctx.node, ktTid, TransferStatus.COMPLETED)
                verifySavedFiles(pyRecvFin["files"]!!.jsonObject, ktPayloads)

                val pyPayloads = createMixedBatch(ctx.pySrcDir, prefix = "py_stream", seed = SEED_B)
                val pySendTid = triggerPythonSend(ctx.handle, ktDevId, pyPayloads.keys.map { File(ctx.pySrcDir, it) })
                val pySendFin = awaitTransferFinished(ctx.handle, pySendTid, "send")
                assertEquals("done", pySendFin["result"]!!.jsonPrimitive.content)
                awaitKotlinStatus(ctx.node, pySendTid, TransferStatus.COMPLETED)
                pyPayloads.forEach { (name, expected) ->
                    val out = File(ctx.ktOutDir, name)
                    assertTrue("Thiếu tệp '$name' nhận từ Python", out.exists())
                    assertArrayEquals(expected, out.readBytes())
                }
                stopPythonCleanly(ctx.handle)
            } finally {
                ctx.close()
            }
        }

    @Test
    fun multiStreamV1LargeFileBidirectionalPythonAndKotlin() =
        runBlocking {
            val ctx = createNodeContext("multiStreamV1", rateLimitBps = 0)
            try {
                val (pyDevId, ktDevId) = connectBothNodes(ctx)
                val ktLarge = File(ctx.ktSrcDir, "kt_large_17m.bin")
                val ktHash = writePatternFile(ktLarge, MULTI_STREAM_FILE_BYTES, SEED_A)
                val ktTid = ctx.node.sendFiles(pyDevId, listOf(LocalFileSource(ktLarge)))
                val pyRecvFin = awaitTransferFinished(ctx.handle, ktTid, "receive")
                assertEquals("done", pyRecvFin["result"]!!.jsonPrimitive.content)
                awaitKotlinStatus(ctx.node, ktTid, TransferStatus.COMPLETED)
                val pySaved = File(pyRecvFin["files"]!!.jsonObject["kt_large_17m.bin"]!!.jsonPrimitive.content)
                assertEquals(ktHash, sha256File(pySaved))

                val pyLarge = File(ctx.pySrcDir, "py_large_17m.bin")
                val pyHash = writePatternFile(pyLarge, MULTI_STREAM_FILE_BYTES, SEED_B)
                val pySendTid = triggerPythonSend(ctx.handle, ktDevId, listOf(pyLarge))
                val pySendFin = awaitTransferFinished(ctx.handle, pySendTid, "send")
                assertEquals("done", pySendFin["result"]!!.jsonPrimitive.content)
                awaitKotlinStatus(ctx.node, pySendTid, TransferStatus.COMPLETED)
                val ktSaved = File(ctx.ktOutDir, "py_large_17m.bin")
                assertTrue("Thiếu tệp 17 MiB nhận từ Python", ktSaved.exists())
                assertEquals(pyHash, sha256File(ktSaved))
                stopPythonCleanly(ctx.handle)
            } finally {
                ctx.close()
            }
        }

    @Test
    fun pauseV1PauseAndResumeBetweenPythonAndKotlin() =
        runBlocking {
            val ctx = createNodeContext("pauseV1", rateLimitBps = PAUSE_RATE_LIMIT_BPS)
            try {
                val (_, ktDevId) = connectBothNodes(ctx)
                val pyFile = File(ctx.pySrcDir, "py_pause_4m.bin")
                val expectedHash = writePatternFile(pyFile, PAUSE_TEST_FILE_BYTES, SEED_C)
                val pySendTid = triggerPythonSend(ctx.handle, ktDevId, listOf(pyFile))

                awaitKotlinStatus(ctx.node, pySendTid, TransferStatus.TRANSFERRING)
                ctx.node.pauseTransfer(pySendTid)
                awaitKotlinStatus(ctx.node, pySendTid, TransferStatus.PAUSED)
                val pyPaused = awaitEvent(ctx.handle, "transfer_paused")
                assertEquals(pySendTid, pyPaused["transfer_id"]!!.jsonPrimitive.content)

                ctx.node.resumeTransfer(pySendTid)
                val pySendFin = awaitTransferFinished(ctx.handle, pySendTid, "send")
                assertEquals("done", pySendFin["result"]!!.jsonPrimitive.content)
                awaitKotlinStatus(ctx.node, pySendTid, TransferStatus.COMPLETED)
                val ktSaved = File(ctx.ktOutDir, "py_pause_4m.bin")
                assertTrue("Thiếu tệp sau khi tiếp tục từ pause-v1", ktSaved.exists())
                assertEquals(expectedHash, sha256File(ktSaved))
                stopPythonCleanly(ctx.handle)
            } finally {
                ctx.close()
            }
        }

    private fun createNodeContext(
        prefix: String,
        rateLimitBps: Int,
    ): NodeInteropContext {
        val pythonExe = resolvePythonExecutable()
        val pyHome = tempFolder.newFolder("${prefix}_py_home")
        val pyRecvDir = tempFolder.newFolder("${prefix}_py_recv")
        val pySrcDir = tempFolder.newFolder("${prefix}_py_src")
        val ktCfg = tempFolder.newFolder("${prefix}_kt_cfg")
        val ktOutDir = tempFolder.newFolder("${prefix}_kt_out")
        val ktStage = tempFolder.newFolder("${prefix}_kt_stg")
        val ktSrcDir = tempFolder.newFolder("${prefix}_kt_src")
        val wrapper = PassthroughKeyWrapper()
        val ktId = DeviceIdentity.loadOrCreateIdentity(ktCfg, wrapper)
        val ktPemFile = File(tempFolder.root, "${prefix}_kt.pem").apply { writeText(ktId.certPem) }
        val node =
            TeleportNode(
                TeleportNodeConfig(
                    configDir = ktCfg,
                    stagingDir = ktStage,
                    keyWrapper = wrapper,
                    exporterProvider = { DirectoryReceiveExporter(ktOutDir) },
                ),
            )
        node.updateSettings { it.copy(autoAccept = true, subfolderPerTransfer = false) }
        val handle =
            startPythonNode(
                pythonExe,
                listOf(
                    "python_node",
                    pyHome.absolutePath,
                    ktPemFile.absolutePath,
                    pyRecvDir.absolutePath,
                    rateLimitBps.toString(),
                ),
            )
        return NodeInteropContext(ktId.deviceId, ktCfg, ktOutDir, ktSrcDir, pySrcDir, node, handle)
    }

    private suspend fun connectBothNodes(ctx: NodeInteropContext): Pair<String, String> {
        val ready = awaitEvent(ctx.handle, "ready")
        val pyPort = ready["port"]!!.jsonPrimitive.int
        val pyDevId = ready["device_id"]!!.jsonPrimitive.content
        val pyCert = DeviceIdentity.peerCertFromPem(ready["cert_pem"]!!.jsonPrimitive.content)
        TrustStore.load(ctx.ktCfg).add(pyCert, "PythonRealNode")
        ctx.node.start(host = LOOPBACK_IP, port = 0)
        ctx.node.connectPeer(pyDevId, listOf(LOOPBACK_IP), pyPort)
        withTimeout(INTEROP_TIMEOUT_MS) {
            ctx.node.peers.first { peers -> peers.any { it.deviceId == pyDevId && it.online } }
        }
        awaitEvent(ctx.handle, "peer_connected")
        return pyDevId to ctx.ktDevId
    }

    private fun createMixedBatch(
        dir: File,
        prefix: String,
        seed: Int,
    ): Map<String, ByteArray> {
        val result = LinkedHashMap<String, ByteArray>()
        SMALL_BATCH_SIZES.forEachIndexed { idx, size ->
            val name = "${prefix}_small_$idx.bin"
            val bytes = ByteArray(size) { pos -> (((pos + idx) * (seed + idx)) and BYTE_MASK).toByte() }
            File(dir, name).writeBytes(bytes)
            result[name] = bytes
        }
        val midName = "${prefix}_medium.bin"
        val midBytes = ByteArray(MEDIUM_FILE_BYTES) { pos -> ((pos * seed) and BYTE_MASK).toByte() }
        File(dir, midName).writeBytes(midBytes)
        result[midName] = midBytes
        return result
    }

    private fun triggerPythonSend(
        handle: ProcessHandle,
        ktDevId: String,
        files: List<File>,
    ): String {
        val payload =
            JsonObject(
                mapOf(
                    "cmd" to JsonPrimitive("send"),
                    "device_id" to JsonPrimitive(ktDevId),
                    "paths" to JsonArray(files.map { JsonPrimitive(it.absolutePath) }),
                ),
            )
        handle.sendLine(payload.toString())
        return awaitEvent(handle, "send_started")["transfer_id"]!!.jsonPrimitive.content
    }

    private fun verifySavedFiles(
        savedMap: JsonObject,
        expected: Map<String, ByteArray>,
    ) {
        assertEquals(expected.size, savedMap.size)
        expected.forEach { (name, bytes) ->
            val path = savedMap[name]?.jsonPrimitive?.content ?: fail("Thiếu tệp '$name' phía Python").let { "" }
            assertArrayEquals(bytes, File(path).readBytes())
        }
    }

    private suspend fun awaitKotlinStatus(
        node: TeleportNode,
        tid: String,
        expected: TransferStatus,
    ) {
        withTimeout(INTEROP_TIMEOUT_MS) {
            node.transfers.first { list -> list.any { it.transferId == tid && it.status == expected } }
        }
    }

    private fun awaitTransferFinished(
        handle: ProcessHandle,
        tid: String,
        direction: String,
    ): JsonObject =
        awaitMatchingEvent(handle, "transfer_finished($direction,$tid)") { ev ->
            ev["event"]?.jsonPrimitive?.content == "transfer_finished" &&
                ev["transfer_id"]?.jsonPrimitive?.content == tid &&
                ev["direction"]?.jsonPrimitive?.content == direction
        }

    private fun awaitEvent(
        handle: ProcessHandle,
        expectedEvent: String,
    ): JsonObject =
        awaitMatchingEvent(handle, expectedEvent) { ev ->
            ev["event"]?.jsonPrimitive?.content == expectedEvent
        }

    private fun awaitMatchingEvent(
        handle: ProcessHandle,
        label: String,
        predicate: (JsonObject) -> Boolean,
    ): JsonObject {
        val deadline = System.currentTimeMillis() + INTEROP_TIMEOUT_MS
        while (System.currentTimeMillis() < deadline) {
            val item = handle.events.poll(POLL_INTERVAL_MS, TimeUnit.MILLISECONDS)
            if (item != null && predicate(item)) {
                return item
            }
        }
        fail("Quá giờ chờ sự kiện Python '$label'. alive=${handle.process.isAlive}, stderr:\n${handle.stderrLog}")
        error("không tới được")
    }

    private fun writePatternFile(
        file: File,
        totalBytes: Int,
        seed: Int,
    ): String {
        val md = MessageDigest.getInstance("SHA-256")
        val chunk = ByteArray(PATTERN_CHUNK_BYTES)
        file.outputStream().buffered().use { out ->
            var written = 0
            while (written < totalBytes) {
                val n = minOf(chunk.size, totalBytes - written)
                for (i in 0 until n) {
                    chunk[i] = (((written + i) * seed + (written ushr SHIFT_BLOCK)) and BYTE_MASK).toByte()
                }
                out.write(chunk, 0, n)
                md.update(chunk, 0, n)
                written += n
            }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    private fun sha256File(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        val buf = ByteArray(PATTERN_CHUNK_BYTES)
        file.inputStream().buffered().use { input ->
            while (true) {
                val n = input.read(buf)
                if (n <= 0) break
                md.update(buf, 0, n)
            }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    private fun resolvePythonExecutable(): String {
        val explicit = System.getProperty("teleport.pythonExe")?.trim().orEmpty()
        Assume.assumeTrue("Thiếu teleport.pythonExe — bỏ qua kiểm thử liên thông :app", explicit.isNotEmpty())
        return explicit
    }

    private fun startPythonNode(
        pythonExe: String,
        args: List<String>,
    ): ProcessHandle {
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
        return ProcessHandle(process, events, stderrLog, outThread, errThread)
    }

    private fun spawnReader(
        stream: InputStream,
        onLine: (String) -> Unit,
    ): Thread =
        Thread {
            BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { br ->
                while (true) {
                    val line = br.readLine() ?: break
                    onLine(line)
                }
            }
        }.apply {
            isDaemon = true
            start()
        }

    private fun stopPythonCleanly(handle: ProcessHandle) {
        handle.sendLine("QUIT")
        assertTrue(handle.process.waitFor(PROC_EXIT_SEC, TimeUnit.SECONDS))
    }

    private class NodeInteropContext(
        val ktDevId: String,
        val ktCfg: File,
        val ktOutDir: File,
        val ktSrcDir: File,
        val pySrcDir: File,
        val node: TeleportNode,
        val handle: ProcessHandle,
    ) {
        suspend fun close() {
            node.stop()
            handle.close()
        }
    }

    private class ProcessHandle(
        val process: Process,
        val events: LinkedBlockingQueue<JsonObject>,
        val stderrLog: StringBuffer,
        private val outThread: Thread,
        private val errThread: Thread,
    ) {
        private val stdin = BufferedWriter(OutputStreamWriter(process.outputStream, Charsets.UTF_8))

        @Synchronized
        fun sendLine(line: String) {
            stdin.write(line)
            stdin.newLine()
            stdin.flush()
        }

        fun close() {
            process.destroyForcibly()
            outThread.join(THREAD_JOIN_MS)
            errThread.join(THREAD_JOIN_MS)
        }
    }

    companion object {
        private const val LOOPBACK_IP = "127.0.0.1"
        private val SMALL_BATCH_SIZES = listOf(4_096, 8_192, 16_384, 32_768, 65_536, 131_072)
        private const val MEDIUM_FILE_BYTES = 2 * 1024 * 1024 + 65_536
        private const val MULTI_STREAM_FILE_BYTES = 17 * 1024 * 1024 + 65_536
        private const val PAUSE_TEST_FILE_BYTES = 4 * 1024 * 1024
        private const val PAUSE_RATE_LIMIT_BPS = 1_048_576
        private const val PATTERN_CHUNK_BYTES = 65_536
        private const val SEED_A = 31
        private const val SEED_B = 47
        private const val SEED_C = 61
        private const val SHIFT_BLOCK = 10
        private const val BYTE_MASK = 0xFF
        private const val GLOBAL_TIMEOUT_SEC = 90L
        private const val INTEROP_TIMEOUT_MS = 45_000L
        private const val POLL_INTERVAL_MS = 50L
        private const val PROC_EXIT_SEC = 10L
        private const val THREAD_JOIN_MS = 2_000L
    }
}
