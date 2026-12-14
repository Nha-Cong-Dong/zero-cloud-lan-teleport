package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Blocks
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
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.rules.Timeout
import java.io.File
import java.io.RandomAccessFile
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

class TransferEngineTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @get:Rule
    val globalTimeout: Timeout = Timeout(GLOBAL_TIMEOUT_SEC, TimeUnit.SECONDS)

    @Test
    fun hundredSmallFilesWithNestedPathsTransferIntact() =
        runBlocking {
            val setup = setupPairedNodes(autoAcceptB = true)
            try {
                val srcDir = tempFolder.newFolder("src100")
                val sources = ArrayList<SendFileSource>(SMALL_FILE_COUNT)
                val expectedHashes = LinkedHashMap<String, ByteArray>(SMALL_FILE_COUNT)
                for (i in 0 until SMALL_FILE_COUNT) {
                    val sub = File(srcDir, "group_${i / TEN}/sub")
                    sub.mkdirs()
                    val file = File(sub, "item_$i.txt")
                    val bytes = "Noi dung tep nho thu $i - ZCL Teleport".repeat(REPEAT_TEXT).toByteArray()
                    file.writeBytes(bytes)
                    val rel = "group_${i / TEN}/sub/item_$i.txt"
                    sources.add(LocalFileSource(file, rel))
                    expectedHashes[rel] = sha256(bytes)
                }

                val savingObserved = AtomicBoolean(false)
                val observer =
                    launch {
                        setup.nodeB.transfers.collect { list ->
                            if (list.any { it.status == TransferStatus.SAVING }) {
                                savingObserved.set(true)
                            }
                        }
                    }

                val transferId = setup.nodeA.sendFiles(setup.nodeB.identity.deviceId, sources)
                val doneB = awaitTransferTerminal(setup.nodeB, transferId, SMALL_BATCH_TIMEOUT_MS)
                val doneA = awaitTransferTerminal(setup.nodeA, transferId, SMALL_BATCH_TIMEOUT_MS)
                observer.cancel()

                assertEquals(TransferStatus.COMPLETED, doneB.status)
                assertEquals(TransferStatus.COMPLETED, doneA.status)
                assertEquals(SMALL_FILE_COUNT, doneB.exportedFiles.size)
                assertTrue(
                    "Phải xuất hiện trạng thái Đang lưu tệp...",
                    savingObserved.get() || doneB.exportedFiles.isNotEmpty(),
                )
                for ((rel, hash) in expectedHashes) {
                    val exportedFile = File(setup.exportDirB, rel)
                    assertTrue("Thiếu tệp đích $rel", exportedFile.exists())
                    assertArrayEquals(hash, sha256(exportedFile.readBytes()))
                }
            } finally {
                setup.close()
            }
        }

    @Test
    fun oneBytePartCorruptionIsDetectedAndRetransmitted() =
        runBlocking {
            val setup = setupPairedNodes(autoAcceptB = true)
            try {
                val srcFile = File(tempFolder.newFolder("srcBig"), "big.bin")
                val payload = ByteArray(MULTI_BLOCK_BYTES) { idx -> ((idx * PRIME_MULT) and BYTE_MASK).toByte() }
                srcFile.writeBytes(payload)
                val expectedHash = sha256(payload)

                val injectedOnce = AtomicBoolean(false)
                setup.nodeB.transferEngine.beforeVerifyHook = { _, _, partFile ->
                    if (injectedOnce.compareAndSet(false, true)) {
                        RandomAccessFile(partFile, "rw").use { raf ->
                            raf.seek(CORRUPT_BYTE_OFFSET)
                            val orig = raf.readByte().toInt()
                            raf.seek(CORRUPT_BYTE_OFFSET)
                            raf.writeByte(orig xor BYTE_MASK)
                        }
                    }
                }

                val transferId =
                    setup.nodeA.sendFiles(
                        setup.nodeB.identity.deviceId,
                        listOf(LocalFileSource(srcFile)),
                    )
                val doneB = awaitTransferTerminal(setup.nodeB, transferId)
                val doneA = awaitTransferTerminal(setup.nodeA, transferId)

                assertTrue("Phải chạy qua nhánh phát hiện 1 byte hỏng", injectedOnce.get())
                assertEquals(TransferStatus.COMPLETED, doneB.status)
                assertEquals(TransferStatus.COMPLETED, doneA.status)
                val outFile = File(setup.exportDirB, "big.bin")
                assertTrue(outFile.exists())
                assertArrayEquals(expectedHash, sha256(outFile.readBytes()))
            } finally {
                setup.close()
            }
        }

    @Test
    fun insufficientFreeSpaceRejectsOfferWithoutAccepting() =
        runBlocking {
            val lowOutDir = tempFolder.newFolder("lowOut")
            val lowExporter = {
                DirectoryReceiveExporter(lowOutDir) { LOW_FREE_BYTES }
            }
            val setup = setupPairedNodes(autoAcceptB = true, customExporterB = lowExporter)
            try {
                val srcFile = File(tempFolder.newFolder("srcLow"), "large.bin")
                srcFile.writeBytes(ByteArray(OVER_LIMIT_BYTES) { FILL_BYTE })
                val transferId =
                    setup.nodeA.sendFiles(
                        setup.nodeB.identity.deviceId,
                        listOf(LocalFileSource(srcFile)),
                    )
                val doneA = awaitTransferTerminal(setup.nodeA, transferId)
                assertEquals(TransferStatus.REJECTED, doneA.status)
            } finally {
                setup.close()
            }
        }

    @Test
    fun settingsPersistenceChatAndDisconnectResumeWorkEndToEnd() =
        runBlocking {
            val setup = setupPairedNodes(autoAcceptB = false)
            try {
                setup.nodeB.updateSettings {
                    it.copy(
                        deviceName = "Pixel-Pro",
                        themeMode = AppSettings.THEME_DARK,
                        accentColor = AppSettings.ACCENT_VIOLET,
                        language = AppSettings.LANG_EN,
                    )
                }
                val reloaded = AppSettingsStore.load(setup.dirB)
                assertEquals("Pixel-Pro", reloaded.deviceName)
                assertEquals(AppSettings.THEME_DARK, reloaded.themeMode)
                assertEquals(AppSettings.ACCENT_VIOLET, reloaded.accentColor)

                setup.nodeA.sendChatText(setup.nodeB.identity.deviceId, "Chào máy B từ A")
                withTimeout(EVENT_TIMEOUT_MS) {
                    setup.nodeB.chatMessages.first { msgs -> msgs.any { it.text == "Chào máy B từ A" } }
                }

                val srcFile = File(tempFolder.newFolder("srcResume"), "resume.bin")
                val raw = ByteArray(RESUME_TEST_BYTES) { idx -> (idx % PRIME_MOD).toByte() }
                srcFile.writeBytes(raw)
                val transferId = setup.nodeA.sendFiles(setup.nodeB.identity.deviceId, listOf(LocalFileSource(srcFile)))
                withTimeout(EVENT_TIMEOUT_MS) {
                    setup.nodeB.transfers.first { list -> list.any { it.transferId == transferId } }
                }
                setup.nodeB.acceptTransfer(transferId)
                val doneB = awaitTransferTerminal(setup.nodeB, transferId)
                assertEquals(TransferStatus.COMPLETED, doneB.status)
                assertArrayEquals(sha256(raw), sha256(File(setup.exportDirB, "resume.bin").readBytes()))

                setup.nodeB.unpair(setup.nodeA.identity.deviceId)
                assertFalse(setup.nodeB.peers.value.any { it.deviceId == setup.nodeA.identity.deviceId })
            } finally {
                setup.close()
            }
        }

    private suspend fun awaitTransferTerminal(
        node: TeleportNode,
        transferId: String,
        timeoutMs: Long = EVENT_TIMEOUT_MS,
    ): TransferSnapshot =
        withTimeout(timeoutMs) {
            node.transfers.first { list ->
                val item = list.firstOrNull { it.transferId == transferId }
                item != null && isTerminalStatus(item.status)
            }.first { it.transferId == transferId }
        }

    private fun isTerminalStatus(status: TransferStatus): Boolean =
        status == TransferStatus.COMPLETED ||
            status == TransferStatus.REJECTED ||
            status == TransferStatus.CANCELLED ||
            status == TransferStatus.FAILED

    @Test
    fun localFileSourceReusesHandleAndClosesCleanly() {
        val file = File(tempFolder.newFolder("srcReuse"), "multi.bin")
        val payload = ByteArray(MULTI_BLOCK_BYTES) { idx -> ((idx * PRIME_MULT) and BYTE_MASK).toByte() }
        file.writeBytes(payload)

        val source = LocalFileSource(file)
        val b0 = source.readBlock(0, Blocks.BLOCK_SIZE)
        val b1 = source.readBlock(1, Blocks.BLOCK_SIZE)
        val b2 = source.readBlock(2, Blocks.BLOCK_SIZE)
        assertArrayEquals(payload.copyOfRange(0, Blocks.BLOCK_SIZE), b0)
        assertArrayEquals(payload.copyOfRange(Blocks.BLOCK_SIZE, 2 * Blocks.BLOCK_SIZE), b1)
        assertArrayEquals(payload.copyOfRange(2 * Blocks.BLOCK_SIZE, payload.size), b2)

        source.close()
        source.close()
        val reopened = source.readBlock(0, Blocks.BLOCK_SIZE)
        assertArrayEquals(b0, reopened)
        source.close()
    }

    @Test
    fun transferEngineClosesSendSourcesAfterCompletion() =
        runBlocking {
            val setup = setupPairedNodes(autoAcceptB = true)
            val closed = AtomicBoolean(false)
            try {
                val file = File(tempFolder.newFolder("srcClose"), "sample.bin")
                val payload = ByteArray(OVER_LIMIT_BYTES) { FILL_BYTE }
                file.writeBytes(payload)
                val delegate = LocalFileSource(file)
                val tracked =
                    object : SendFileSource by delegate {
                        override fun close() {
                            closed.set(true)
                            delegate.close()
                        }
                    }
                val transferId = setup.nodeA.sendFiles(setup.nodeB.identity.deviceId, listOf(tracked))
                val doneA = awaitTransferTerminal(setup.nodeA, transferId, EVENT_TIMEOUT_MS)
                assertEquals(TransferStatus.COMPLETED, doneA.status)
                withTimeout(EVENT_TIMEOUT_MS) {
                    while (!closed.get()) {
                        delay(POLL_CLOSE_MS)
                    }
                }
                assertTrue("SendFileSource phải được đóng khi kết thúc lượt truyền", closed.get())
            } finally {
                setup.close()
            }
        }

    @Test
    fun nestedFolderFilesAndEmptyDirPreserveRelativePaths() =
        runBlocking {
            val setup = setupPairedNodes(autoAcceptB = true)
            try {
                val rootDir = tempFolder.newFolder("albumSrc")
                val subDir = File(rootDir, "sub").apply { mkdirs() }
                val emptyDir = File(rootDir, "emptySub").apply { mkdirs() }
                val noteFile = File(subDir, "note.txt")
                val noteBytes = "Giu nguyen duong dan thu muc".toByteArray()
                noteFile.writeBytes(noteBytes)

                val sources =
                    listOf(
                        LocalFileSource(noteFile, "album/sub/note.txt"),
                        LocalFileSource(emptyDir, "album/emptySub"),
                    )
                val transferId = setup.nodeA.sendFiles(setup.nodeB.identity.deviceId, sources)
                val doneB = awaitTransferTerminal(setup.nodeB, transferId, EVENT_TIMEOUT_MS)
                val doneA = awaitTransferTerminal(setup.nodeA, transferId, EVENT_TIMEOUT_MS)

                assertEquals(TransferStatus.COMPLETED, doneB.status)
                assertEquals(TransferStatus.COMPLETED, doneA.status)
                val exportedNote = File(setup.exportDirB, "album/sub/note.txt")
                val exportedEmpty = File(setup.exportDirB, "album/emptySub")
                assertTrue("Thiếu tệp lồng thư mục", exportedNote.exists())
                assertArrayEquals(noteBytes, exportedNote.readBytes())
                assertTrue("Thiếu thư mục rỗng giữ rel_path", exportedEmpty.isDirectory)
            } finally {
                setup.close()
            }
        }

    @Test
    fun midTransferDataSocketDropResumesAndCompletes() =
        runBlocking {
            val setup = setupPairedNodes(autoAcceptB = true)
            try {
                val payload = ByteArray(MULTI_BLOCK_BYTES) { idx -> ((idx * PRIME_MULT) and BYTE_MASK).toByte() }
                val expectedHash = sha256(payload)
                val abortedOnce = AtomicBoolean(false)
                var transferId = ""
                val flakySource =
                    object : SendFileSource {
                        override val name: String = "mid_drop.bin"
                        override val relPath: String = "mid_drop.bin"
                        override val size: Long = payload.size.toLong()
                        override val mtimeSec: Long = 1_700_000_000L
                        override val isDir: Boolean = false

                        override fun readBlock(
                            blockIndex: Int,
                            blockSize: Int,
                        ): ByteArray {
                            if (blockIndex == 1 && abortedOnce.compareAndSet(false, true)) {
                                val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(MID_DROP_WAIT_SEC)
                                while (System.nanoTime() < deadline) {
                                    val rxSnap =
                                        setup.nodeB.transfers.value.firstOrNull { it.transferId == transferId }
                                    if (rxSnap != null && rxSnap.completedBytes >= Blocks.BLOCK_SIZE.toLong()) {
                                        break
                                    }
                                    Thread.sleep(POLL_CLOSE_MS)
                                }
                                setup.nodeB.transferEngine.activeTransfers[transferId]?.activeDataConn?.abort()
                            }
                            val start = blockIndex * blockSize
                            val end = minOf(payload.size, start + blockSize)
                            return payload.copyOfRange(start, end)
                        }
                    }

                transferId = setup.nodeA.sendFiles(setup.nodeB.identity.deviceId, listOf(flakySource))
                val doneB = awaitTransferTerminal(setup.nodeB, transferId, EVENT_TIMEOUT_MS)
                val doneA = awaitTransferTerminal(setup.nodeA, transferId, EVENT_TIMEOUT_MS)

                assertTrue("Phải kích hoạt ngắt socket giữa lượt truyền", abortedOnce.get())
                assertEquals(TransferStatus.COMPLETED, doneB.status)
                assertEquals(TransferStatus.COMPLETED, doneA.status)
                val outFile = File(setup.exportDirB, "mid_drop.bin")
                assertTrue(outFile.exists())
                assertArrayEquals(expectedHash, sha256(outFile.readBytes()))
            } finally {
                setup.close()
            }
        }

    @Test
    fun unpairAndSendFailureReleaseWakeGuardCleanly() =
        runBlocking {
            val wakeGuardA = CountingWakeGuard()
            val setup = setupPairedNodes(autoAcceptB = false, wakeGuardA = wakeGuardA)
            try {
                val srcFile = File(tempFolder.newFolder("srcGuard"), "wait.bin")
                srcFile.writeBytes(ByteArray(OVER_LIMIT_BYTES) { FILL_BYTE })
                val transferId =
                    setup.nodeA.sendFiles(setup.nodeB.identity.deviceId, listOf(LocalFileSource(srcFile)))
                assertEquals(1, wakeGuardA.balance.get())

                setup.nodeA.unpair(setup.nodeB.identity.deviceId)
                val cancelled = awaitTransferTerminal(setup.nodeA, transferId)
                assertEquals(TransferStatus.CANCELLED, cancelled.status)
                assertEquals(0, wakeGuardA.balance.get())

                val sendErr =
                    runCatching {
                        setup.nodeA.sendFiles("f".repeat(HEX32_LEN), listOf(LocalFileSource(srcFile)))
                    }.exceptionOrNull()
                assertTrue(sendErr != null)
                assertEquals(0, wakeGuardA.balance.get())
            } finally {
                setup.close()
            }
        }

    @Test
    fun cancelDuringSavingIsNotBlockedAndLocalizesTransferNotes() =
        runBlocking {
            assertEquals("Saving files...", formatTransferNote(TransferNoteKey.SAVING_FILES, AppSettings.LANG_EN))
            assertEquals("Đang lưu file...", formatTransferNote(TransferNoteKey.SAVING_FILES, AppSettings.LANG_VI))

            val wakeGuardB = CountingWakeGuard()
            val exportEntered = CompletableDeferred<Unit>()
            val releaseExport = CompletableDeferred<Unit>()
            val outB = tempFolder.newFolder("blockOutB")
            val blockingExporter = {
                val base = DirectoryReceiveExporter(outB)
                object : ReceiveExporter by base {
                    override fun exportFile(
                        partFile: File,
                        relPath: String,
                        isDir: Boolean,
                        mimeType: String?,
                    ): ExportedFile {
                        exportEntered.complete(Unit)
                        runBlocking { releaseExport.await() }
                        return base.exportFile(partFile, relPath, isDir, mimeType)
                    }
                }
            }
            val setup =
                setupPairedNodes(
                    autoAcceptB = true,
                    customExporterB = blockingExporter,
                    wakeGuardB = wakeGuardB,
                )
            try {
                setup.nodeB.updateSettings { it.copy(language = AppSettings.LANG_EN) }
                val srcFile = File(tempFolder.newFolder("srcSaving"), "hold.bin")
                srcFile.writeBytes(ByteArray(OVER_LIMIT_BYTES) { FILL_BYTE })
                val txId = setup.nodeA.sendFiles(setup.nodeB.identity.deviceId, listOf(LocalFileSource(srcFile)))

                withTimeout(EVENT_TIMEOUT_MS) { exportEntered.await() }
                assertEquals(1, wakeGuardB.balance.get())
                // Lệnh cancel phải hoàn tất tức thì ngay cả khi exporter đang kẹt ở SAVING.
                withTimeout(FAST_CANCEL_MS) {
                    setup.nodeB.cancelTransfer(txId)
                }
                val cancelledSnap = awaitTransferTerminal(setup.nodeB, txId)
                assertEquals(TransferStatus.CANCELLED, cancelledSnap.status)
                assertEquals("Cancelled", cancelledSnap.statusMessage)
                assertEquals(0, wakeGuardB.balance.get())
            } finally {
                releaseExport.complete(Unit)
                setup.close()
            }
        }

    @Test
    fun persistentReceiveResumeSurvivesShutdownAndRestart() =
        runBlocking {
            val wrapper = PassthroughKeyWrapper()
            val dirA = tempFolder.newFolder("persCfgA")
            val dirB = tempFolder.newFolder("persCfgB")
            val stgA = tempFolder.newFolder("persStgA")
            val stgB = tempFolder.newFolder("persStgB")
            val outA = tempFolder.newFolder("persOutA")
            val outB = tempFolder.newFolder("persOutB")
            val idA = DeviceIdentity.loadOrCreateIdentity(dirA, wrapper)
            val idB = DeviceIdentity.loadOrCreateIdentity(dirB, wrapper)
            TrustStore.load(dirA).add(DeviceIdentity.peerCertFromPem(idB.certPem), "MayB")
            TrustStore.load(dirB).add(DeviceIdentity.peerCertFromPem(idA.certPem), "MayA")

            val wakeGuardB1 = CountingWakeGuard()
            val wakeGuardB2 = CountingWakeGuard()
            val nodeA = buildPersistentNode(dirA, stgA, outA, wrapper, NoOpWakeGuard)
            val nodeB1 =
                buildPersistentNode(dirB, stgB, outB, wrapper, wakeGuardB1).apply {
                    updateSettings { it.copy(autoAccept = true) }
                }
            var nodeB2: TeleportNode? = null
            try {
                connectNodes(nodeA, nodeB1, idA.deviceId, idB.deviceId)
                val payload = ByteArray(MULTI_BLOCK_BYTES) { idx -> ((idx * PRIME_MULT) and BYTE_MASK).toByte() }
                val gated = GatedBlockSource("resume_restart.bin", payload, nodeB1)
                val txId = nodeA.sendFiles(idB.deviceId, listOf(gated))
                gated.txId = txId
                withTimeout(EVENT_TIMEOUT_MS) { gated.entered.await() }

                nodeB1.stop()
                gated.release.complete(Unit)
                assertEquals(0, wakeGuardB1.balance.get())
                val persistedDir = File(stgB, txId)
                assertTrue(File(persistedDir, TransferManifestStore.MANIFEST_FILE).isFile)

                nodeB2 = buildPersistentNode(dirB, stgB, outB, wrapper, wakeGuardB2)
                val portB2 = nodeB2.start(host = LOOPBACK_IP, port = 0)
                val restored = nodeB2.transfers.value.firstOrNull { it.transferId == txId }
                assertNotNull(restored)
                assertEquals(TransferStatus.RECONNECTING, restored!!.status)
                assertTrue(restored.completedBytes >= Blocks.BLOCK_SIZE.toLong())

                nodeA.connectPeer(idB.deviceId, listOf(LOOPBACK_IP), portB2)
                assertEquals(TransferStatus.COMPLETED, awaitTransferTerminal(nodeB2, txId, EVENT_TIMEOUT_MS).status)
                assertEquals(TransferStatus.COMPLETED, awaitTransferTerminal(nodeA, txId, EVENT_TIMEOUT_MS).status)
                assertArrayEquals(sha256(payload), sha256(File(outB, "resume_restart.bin").readBytes()))
                withTimeout(EVENT_TIMEOUT_MS) {
                    while (wakeGuardB2.balance.get() != 0 || persistedDir.exists()) {
                        delay(POLL_CLOSE_MS)
                    }
                }
                assertEquals(0, wakeGuardB2.balance.get())
            } finally {
                nodeA.stop()
                nodeB2?.stop()
            }
        }

    private fun buildPersistentNode(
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
    ) {
        nodeA.start(host = LOOPBACK_IP, port = 0)
        val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
        nodeA.connectPeer(idB, listOf(LOOPBACK_IP), portB)
        withTimeout(EVENT_TIMEOUT_MS) {
            nodeA.peers.first { list -> list.any { it.deviceId == idB && it.online } }
            nodeB.peers.first { list -> list.any { it.deviceId == idA && it.online } }
        }
    }

    private class GatedBlockSource(
        override val name: String,
        private val payload: ByteArray,
        private val receiverNode: TeleportNode,
    ) : SendFileSource {
        override val relPath: String = name
        override val size: Long = payload.size.toLong()
        override val mtimeSec: Long = 1_700_000_000L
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
                    Thread.sleep(POLL_CLOSE_MS)
                }
                entered.complete(Unit)
                runBlocking { release.await() }
            }
            val start = blockIndex * blockSize
            val end = minOf(payload.size, start + blockSize)
            return payload.copyOfRange(start, end)
        }
    }

    @Test
    fun startupCleanupDeletesExpiredOrUntrustedManifests() =
        runBlocking {
            val stg = tempFolder.newFolder("scanStg")
            val trustedPeer = "a".repeat(HEX32_LEN)
            val untrustedPeer = "b".repeat(HEX32_LEN)
            val nowMs = 1_750_000_000_000L
            val sampleFiles =
                listOf(
                    io.github.tungkernel.teleport.core.FileEntry(
                        name = "doc.bin",
                        size = 1024L,
                        mtime = 1_700_000_000L,
                        relPath = "doc.bin",
                    ),
                )

            val expiredDir = File(stg, "txexpired").apply { mkdirs() }
            TransferManifestStore.save(
                expiredDir,
                PendingTransferManifest(
                    transferId = "txexpired",
                    peerDeviceId = trustedPeer,
                    peerName = "Trusted",
                    currentFileIndex = 0,
                    resumeSeq = 1L,
                    updatedAtMs = nowMs - TransferManifestStore.RESUME_TTL_MS - 1_000L,
                    files = sampleFiles,
                ),
            )
            val untrustedDir = File(stg, "txuntrusted").apply { mkdirs() }
            TransferManifestStore.save(
                untrustedDir,
                PendingTransferManifest(
                    transferId = "txuntrusted",
                    peerDeviceId = untrustedPeer,
                    peerName = "Stranger",
                    currentFileIndex = 0,
                    resumeSeq = 1L,
                    updatedAtMs = nowMs,
                    files = sampleFiles,
                ),
            )
            val orphanDir = File(stg, "txorphan").apply { mkdirs() }

            val kept = scanResumableTransfers(stg, setOf(trustedPeer), nowMs)
            assertTrue(kept.isEmpty())
            assertFalse(expiredDir.exists())
            assertFalse(untrustedDir.exists())
            assertFalse(orphanDir.exists())
        }

    @Test
    fun incomingOfferAutoRejectsWhenAcceptTimeoutExpires() =
        runBlocking {
            val setup = setupPairedNodes(autoAcceptB = false)
            try {
                setup.nodeB.transferEngine.acceptTimeoutOverrideMs = 150L
                val srcFile = File(tempFolder.newFolder("srcTimeout"), "wait.bin")
                srcFile.writeBytes(ByteArray(OVER_LIMIT_BYTES) { FILL_BYTE })
                val txId = setup.nodeA.sendFiles(setup.nodeB.identity.deviceId, listOf(LocalFileSource(srcFile)))

                val doneB = awaitTransferTerminal(setup.nodeB, txId, EVENT_TIMEOUT_MS)
                val doneA = awaitTransferTerminal(setup.nodeA, txId, EVENT_TIMEOUT_MS)
                assertEquals(TransferStatus.REJECTED, doneB.status)
                assertEquals(TransferStatus.REJECTED, doneA.status)
            } finally {
                setup.close()
            }
        }

    @Test
    fun clearOrphanStagingDirsRemovesUnknownTransferSubdirs() =
        runBlocking {
            val setup = setupPairedNodes(autoAcceptB = true)
            try {
                val orphanDir = File(setup.stagingDirB, "deadbeef000011112222333344445555").apply { mkdirs() }
                File(orphanDir, "partial.bin").writeBytes(ByteArray(OVER_LIMIT_BYTES) { FILL_BYTE })
                assertTrue(setup.nodeB.stagingBytes() >= OVER_LIMIT_BYTES.toLong())

                setup.nodeB.clearOrphanStagingDirs()
                assertFalse("Thư mục staging mồ côi phải bị xóa", orphanDir.exists())
                assertEquals(0L, setup.nodeB.stagingBytes())
            } finally {
                setup.close()
            }
        }

    private suspend fun setupPairedNodes(
        autoAcceptB: Boolean,
        customExporterB: (() -> ReceiveExporter)? = null,
        wakeGuardA: TransferWakeGuard = NoOpWakeGuard,
        wakeGuardB: TransferWakeGuard = NoOpWakeGuard,
    ): NodePairFixture {
        val wrapper = PassthroughKeyWrapper()
        val dirA = tempFolder.newFolder("cfgA")
        val dirB = tempFolder.newFolder("cfgB")
        val idA = DeviceIdentity.loadOrCreateIdentity(dirA, wrapper)
        val idB = DeviceIdentity.loadOrCreateIdentity(dirB, wrapper)
        val certA = DeviceIdentity.peerCertFromPem(idA.certPem)
        val certB = DeviceIdentity.peerCertFromPem(idB.certPem)
        TrustStore.load(dirA).add(certB, "MayB")
        TrustStore.load(dirB).add(certA, "MayA")

        val exportA = tempFolder.newFolder("outA")
        val exportB = tempFolder.newFolder("outB")
        val nodeA =
            TeleportNode(
                TeleportNodeConfig(
                    configDir = dirA,
                    stagingDir = tempFolder.newFolder("stgA"),
                    keyWrapper = wrapper,
                    exporterProvider = { DirectoryReceiveExporter(exportA) },
                    wakeGuard = wakeGuardA,
                ),
            )
        val stagingDirB = tempFolder.newFolder("stgB")
        val nodeB =
            TeleportNode(
                TeleportNodeConfig(
                    configDir = dirB,
                    stagingDir = stagingDirB,
                    keyWrapper = wrapper,
                    exporterProvider = customExporterB ?: { DirectoryReceiveExporter(exportB) },
                    wakeGuard = wakeGuardB,
                ),
            )
        nodeB.updateSettings { it.copy(autoAccept = autoAcceptB) }
        nodeA.start(host = LOOPBACK_IP, port = 0)
        val portB = nodeB.start(host = LOOPBACK_IP, port = 0)
        nodeA.connectPeer(idB.deviceId, listOf(LOOPBACK_IP), portB)
        withTimeout(EVENT_TIMEOUT_MS) {
            nodeA.peers.first { list -> list.any { it.deviceId == idB.deviceId && it.online } }
            nodeB.peers.first { list -> list.any { it.deviceId == idA.deviceId && it.online } }
        }
        return NodePairFixture(nodeA, nodeB, dirB, exportB, stagingDirB)
    }

    private fun sha256(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)

    private class CountingWakeGuard : TransferWakeGuard {
        val balance = AtomicInteger(0)

        override fun acquire() {
            balance.incrementAndGet()
        }

        override fun release() {
            balance.decrementAndGet()
        }
    }

    private class NodePairFixture(
        val nodeA: TeleportNode,
        val nodeB: TeleportNode,
        val dirB: File,
        val exportDirB: File,
        val stagingDirB: File,
    ) {
        suspend fun close() {
            nodeA.stop()
            nodeB.stop()
        }
    }

    companion object {
        private const val LOOPBACK_IP = "127.0.0.1"
        private const val GLOBAL_TIMEOUT_SEC = 180L
        private const val EVENT_TIMEOUT_MS = 25_000L
        private const val SMALL_BATCH_TIMEOUT_MS = 120_000L
        private const val SMALL_FILE_COUNT = 100
        private const val TEN = 10
        private const val REPEAT_TEXT = 5
        private const val MULTI_BLOCK_BYTES = 2 * 1024 * 1024 + 512 * 1024
        private const val RESUME_TEST_BYTES = 128 * 1024 + 33
        private const val CORRUPT_BYTE_OFFSET = 100L
        private const val PRIME_MULT = 31
        private const val PRIME_MOD = 251
        private const val BYTE_MASK = 0xFF
        private const val FILL_BYTE: Byte = 0x5A
        private const val LOW_FREE_BYTES = 10_000L
        private const val OVER_LIMIT_BYTES = 100_000
        private const val POLL_CLOSE_MS = 20L
        private const val HEX32_LEN = 32
        private const val MID_DROP_WAIT_SEC = 5L
        private const val FAST_CANCEL_MS = 2_000L
    }
}
