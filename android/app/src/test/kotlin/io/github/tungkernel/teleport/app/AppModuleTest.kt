package io.github.tungkernel.teleport.app

import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import org.junit.Assert.assertEquals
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
            )
        val runningTx = completedTx.copy(transferId = "t2", status = TransferStatus.TRANSFERRING)
        HistoryStore.save(dir, HistoryData(chats = listOf(chat), transfers = listOf(completedTx, runningTx)))
        val loaded = HistoryStore.load(dir)
        assertEquals(listOf(chat), loaded.chats)
        assertEquals(1, loaded.transfers.size)
        assertEquals("t1", loaded.transfers.first().transferId)
    }
}
