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
        val saved = AppSettings(acceptTimeoutSec = 120, backgroundListen = true)
        AppSettingsStore.save(dir, saved)
        val loaded = AppSettingsStore.load(dir)
        assertEquals(120, loaded.acceptTimeoutSec)
        assertTrue(loaded.backgroundListen)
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
}
