package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class AppModuleTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @Test
    fun markerMatchesProtocolAndNetDefaults() {
        assertEquals(1, AppModuleMarker.PROTOCOL_VERSION)
        assertEquals(47474, AppModuleMarker.DEFAULT_PORT)
        assertEquals("android", AppModuleMarker.OS_NAME)
    }

    @Test
    fun settingsStorePersistsBackgroundListenAndAcceptTimeout() {
        val dir = tempFolder.newFolder("settings")
        assertTrue(AppSettings().backgroundListen)
        assertTrue(AppSettingsStore.load(dir).backgroundListen)
        val saved = AppSettings(acceptTimeoutSec = 120, backgroundListen = false)
        AppSettingsStore.save(dir, saved)
        val loaded = AppSettingsStore.load(dir)
        assertEquals(120, loaded.acceptTimeoutSec)
        assertFalse(loaded.backgroundListen)
    }

    @Test
    fun accentMatchesDesktopSetAndMigratesLegacyValues() {
        assertEquals(listOf("mint", "ocean", "violet", "rose", "amber", "graphite"), AppSettings.ACCENTS)
        assertEquals(AppSettings.ACCENT_GRAPHITE, AppSettings().accentColor)
        val expected =
            mapOf(
                "forest" to "mint",
                "coral" to "rose",
                "indigo" to "violet",
                "slate" to "graphite",
                "ocean" to "ocean",
                "amber" to "amber",
                "khong-ro" to "graphite",
            )
        for ((stored, migrated) in expected) {
            val dir = tempFolder.newFolder("accent_$stored")
            File(dir, AppSettingsStore.SETTINGS_FILE).writeText("{\"accent_color\": \"$stored\"}", Charsets.UTF_8)
            assertEquals(migrated, AppSettingsStore.load(dir).accentColor)
        }
        assertEquals(AppSettings.DEFAULT_ACCENT, AppSettings.accentFromSetting(null))
    }

    @Test
    fun deleteSingleChatMessageRemovesOnlyTargetAndPersists() {
        val dir = tempFolder.newFolder("chat_del")
        val executor = DiskExecutor()
        val mgr = NodeHistoryManager(dir, executor)
        mgr.appendChat("m1", "peer1", outgoing = true, text = "Tin 1")
        mgr.appendChat("m2", "peer1", outgoing = false, text = "Tin 2")
        assertTrue(mgr.removeChatMessage("m1"))
        assertFalse(mgr.removeChatMessage("missing-id"))
        assertEquals(listOf("m2"), mgr.chatMessages.value.map { it.msgId })
        kotlinx.coroutines.runBlocking { executor.settle() }
        val reloaded = HistoryStore.load(dir)
        assertEquals(listOf("m2"), reloaded.chats.map { it.msgId })
    }

    @Test
    fun deleteSingleTransferAndBatchItemPersists() {
        val dir = tempFolder.newFolder("tx_del")
        val executor = DiskExecutor()
        val mgr = NodeHistoryManager(dir, executor)
        val batch =
            TransferSnapshot(
                transferId = "tx_batch",
                peerDeviceId = "peer1",
                peerName = "MayA",
                direction = Direction.RECEIVE,
                status = TransferStatus.COMPLETED,
                statusMessage = "Đã lưu",
                completedBytes = 300L,
                totalBytes = 300L,
                currentFileIndex = 2,
                totalFiles = 3,
                currentFileName = "a.jpg",
                exportedFiles =
                    listOf(
                        ExportedFile("a.jpg", "a.jpg", "content://media/1"),
                        ExportedFile("b.jpg", "b.jpg", "content://media/2"),
                        ExportedFile("c.jpg", "c.jpg", "content://media/3"),
                    ),
                files =
                    listOf(
                        TransferFileSummary("a.jpg", "a.jpg", 100L),
                        TransferFileSummary("b.jpg", "b.jpg", 100L),
                        TransferFileSummary("c.jpg", "c.jpg", 100L),
                    ),
                timestampMs = 1000L,
            )
        val single =
            batch.copy(
                transferId = "tx_doc",
                totalFiles = 1,
                totalBytes = 50L,
                completedBytes = 50L,
                currentFileName = "notes.pdf",
                exportedFiles = listOf(ExportedFile("notes.pdf", "notes.pdf", "content://media/9")),
                files = listOf(TransferFileSummary("notes.pdf", "notes.pdf", 50L)),
            )
        mgr.recordTransfer(batch)
        mgr.recordTransfer(single)

        val (changed, updated) = mgr.removeTransferItem("tx_batch", 0, "content://media/1")
        assertTrue(changed)
        assertEquals(2, updated?.totalFiles)
        assertEquals(listOf("b.jpg", "c.jpg"), updated?.exportedFiles?.map { it.displayName })
        assertEquals(200L, updated?.totalBytes)

        assertTrue(mgr.removeTransfer("tx_doc"))
        assertFalse(mgr.removeTransfer("missing"))

        kotlinx.coroutines.runBlocking { executor.settle() }
        val reloaded = HistoryStore.load(dir)
        assertEquals(listOf("tx_batch"), reloaded.transfers.map { it.transferId })
        assertEquals(2, reloaded.transfers.first().totalFiles)
    }

    @Test
    fun historyStoreHandlesCorruptJsonAndTrimsLimits() {
        val dir = tempFolder.newFolder("history")
        File(dir, HistoryStore.HISTORY_FILE).writeText("{not-valid-json")
        val fallback = HistoryStore.load(dir)
        assertTrue(fallback.chats.isEmpty())
        assertTrue(fallback.transfers.isEmpty())

        val chat = ChatEntry("m1", "peer1", outgoing = true, text = "xin chao", timestampMs = 1234L)
        val completedTx =
            TransferSnapshot(
                transferId = "t1",
                peerDeviceId = "peer1",
                peerName = "MayA",
                direction = Direction.RECEIVE,
                status = TransferStatus.COMPLETED,
                statusMessage = "Đã hoàn tất",
                completedBytes = 512L,
                totalBytes = 512L,
                currentFileIndex = 0,
                totalFiles = 1,
                currentFileName = "a.txt",
                statusNoteKey = TransferNoteKey.COMPLETED,
                timestampMs = 5678L,
            )
        val runningTx = completedTx.copy(transferId = "t2", status = TransferStatus.TRANSFERRING)
        HistoryStore.save(dir, HistoryData(chats = listOf(chat), transfers = listOf(completedTx, runningTx)))
        val loaded = HistoryStore.load(dir)
        assertEquals(listOf(chat), loaded.chats)
        assertEquals(1, loaded.transfers.size)
        assertEquals("t1", loaded.transfers.first().transferId)
        assertEquals(5678L, loaded.transfers.first().timestampMs)
    }

    @Test
    fun guessMimeTypeResolvesCommonExtensionsAndRejectsMissingExt() {
        assertEquals("image/jpeg", guessMimeType("album/photo.JPG"))
        assertEquals("application/pdf", guessMimeType("report.pdf"))
        assertEquals("application/zip", guessMimeType("archive.zip"))
        assertNull(guessMimeType("README"))
        assertNull(guessMimeType(".hidden"))
    }

    @Test
    fun teleportServiceOnTimeoutInvokesRegisteredHandler() {
        val previous = TeleportService.timeoutHandler
        var called = 0
        try {
            TeleportService.timeoutHandler = { called += 1 }
            TeleportService().onTimeout(startId = 1, fgsType = 0)
            assertEquals(1, called)
        } finally {
            TeleportService.timeoutHandler = previous
        }
    }

    @Test
    fun teleportServiceOnTaskRemovedInvokesRegisteredHandler() {
        val previous = TeleportService.taskRemovedHandler
        var called = 0
        try {
            TeleportService.taskRemovedHandler = { called += 1 }
            TeleportService().onTaskRemoved(null)
            assertEquals(1, called)
        } finally {
            TeleportService.taskRemovedHandler = previous
        }
    }

    @Test
    fun spaceCheckerUsesLargestFileOverheadOnSameVolume() {
        val mib = 1024L * 1024L
        val promised = 1_000L * mib
        val largest = 100L * mib
        val margin = SpaceChecker.SAFETY_MARGIN_BYTES

        assertEquals(promised * 2L + margin, SpaceChecker.requiredBytesForReceive(promised))
        assertEquals(promised + largest + margin, SpaceChecker.requiredBytesForReceive(promised, largest))

        assertTrue(
            SpaceChecker.hasEnoughSpace(
                promisedBytes = promised,
                stagingFreeBytes = 1_200L * mib,
                exportFreeBytes = 1_200L * mib,
                largestFileBytes = largest,
                sameVolume = true,
            ),
        )
        assertFalse(
            SpaceChecker.hasEnoughSpace(
                promisedBytes = promised,
                stagingFreeBytes = 1_100L * mib,
                exportFreeBytes = 1_200L * mib,
                largestFileBytes = largest,
                sameVolume = true,
            ),
        )
    }

    @Test
    fun spaceCheckerHandlesCrossVolumeAndUnknownExportFree() {
        val mib = 1024L * 1024L
        val promised = 1_000L * mib
        val largest = 100L * mib

        assertTrue(
            SpaceChecker.hasEnoughSpace(
                promisedBytes = promised,
                stagingFreeBytes = 200L * mib,
                exportFreeBytes = 1_100L * mib,
                largestFileBytes = largest,
                sameVolume = false,
            ),
        )
        assertFalse(
            SpaceChecker.hasEnoughSpace(
                promisedBytes = promised,
                stagingFreeBytes = 120L * mib,
                exportFreeBytes = 1_100L * mib,
                largestFileBytes = largest,
                sameVolume = false,
            ),
        )
        assertTrue(
            SpaceChecker.hasEnoughSpace(
                promisedBytes = promised,
                stagingFreeBytes = 200L * mib,
                exportFreeBytes = SpaceChecker.UNKNOWN_FREE_BYTES,
                largestFileBytes = largest,
                sameVolume = false,
            ),
        )
        assertFalse(
            SpaceChecker.hasEnoughSpace(
                promisedBytes = promised,
                stagingFreeBytes = 120L * mib,
                exportFreeBytes = SpaceChecker.UNKNOWN_FREE_BYTES,
                largestFileBytes = largest,
                sameVolume = false,
            ),
        )
    }

    @Test
    fun settingsStorePersistsNewUxFieldsAndKeepsLegacyDefaults() {
        val dir = tempFolder.newFolder("settings_ux")
        val saved =
            AppSettings(
                autoAcceptPeerIds = setOf("peerB", "peerA"),
                knownPeerOs = mapOf("peerA" to "windows"),
                subfolderPerTransfer = true,
                tempRetentionDays = 14,
                onboardingCompleted = true,
            )
        AppSettingsStore.save(dir, saved)
        val loaded = AppSettingsStore.load(dir)
        assertEquals(setOf("peerA", "peerB"), loaded.autoAcceptPeerIds)
        assertEquals(mapOf("peerA" to "windows"), loaded.knownPeerOs)
        assertTrue(loaded.subfolderPerTransfer)
        assertEquals(14, loaded.tempRetentionDays)
        assertTrue(loaded.onboardingCompleted)

        // File cũ thiếu onboarding_completed không ép người dùng cũ xem lại màn hình chào.
        val legacyDir = tempFolder.newFolder("settings_legacy")
        File(legacyDir, AppSettingsStore.SETTINGS_FILE).writeText("""{"device_name":"OldPhone"}""", Charsets.UTF_8)
        val legacy = AppSettingsStore.load(legacyDir)
        assertEquals("OldPhone", legacy.deviceName)
        assertTrue(legacy.onboardingCompleted)
        assertEquals(AppSettings.DEFAULT_TEMP_RETENTION_DAYS, legacy.tempRetentionDays)
    }

    @Test
    fun historyStorePersistsFileSummariesAndClearAllWorks() {
        val dir = tempFolder.newFolder("history_files")
        val tx =
            TransferSnapshot(
                transferId = "tx_multi",
                peerDeviceId = "peer1",
                peerName = "MayA",
                direction = Direction.RECEIVE,
                status = TransferStatus.COMPLETED,
                statusMessage = "Đã hoàn tất",
                completedBytes = 300L,
                totalBytes = 300L,
                currentFileIndex = 1,
                totalFiles = 2,
                currentFileName = "b.jpg",
                timestampMs = 9999L,
                files =
                    listOf(
                        TransferFileSummary("a.jpg", "a.jpg", 100L),
                        TransferFileSummary("b.jpg", "sub/b.jpg", 200L),
                    ),
            )
        HistoryStore.save(dir, HistoryData(chats = emptyList(), transfers = listOf(tx)))
        val loaded = HistoryStore.load(dir)
        assertEquals(2, loaded.transfers.first().files.size)
        assertEquals("sub/b.jpg", loaded.transfers.first().files[1].relPath)

        val buf = TransferHistoryBuffer()
        buf.load(loaded.transfers)
        assertEquals(1, buf.combine(emptyList()).size)
        buf.clearAll()
        assertTrue(buf.combine(emptyList()).isEmpty())
    }
}
