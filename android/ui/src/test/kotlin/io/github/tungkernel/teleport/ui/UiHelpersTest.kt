package io.github.tungkernel.teleport.ui

import androidx.compose.ui.graphics.toArgb
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.ui.theme.resolveColorScheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UiHelpersTest {
    @Test
    fun parseManualHostPortHandlesIpAndOptionalPort() {
        val def = parseManualHostPort("192.168.43.1")
        assertNotNull(def)
        assertEquals("192.168.43.1", def!!.ip)
        assertEquals(TeleportClient.DEFAULT_PORT, def.port)

        val custom = parseManualHostPort(" 10.0.0.5 : 51234 ")
        assertNotNull(custom)
        assertEquals("10.0.0.5", custom!!.ip)
        assertEquals(51234, custom.port)

        assertNull(parseManualHostPort(""))
        assertNull(parseManualHostPort("not-an-ip"))
        assertNull(parseManualHostPort("192.168.1.2:0"))
        assertNull(parseManualHostPort("192.168.1.2:70000"))
    }

    @Test
    fun formatByteSizeFormatsExpectedUnits() {
        assertEquals("0 B", formatByteSize(0L))
        assertEquals("512 B", formatByteSize(512L))
        assertEquals("1.0 KiB", formatByteSize(1024L))
        assertEquals("2.5 MiB", formatByteSize(2L * 1024L * 1024L + 512L * 1024L))
        assertEquals("1.50 GiB", formatByteSize(1536L * 1024L * 1024L))
    }

    @Test
    fun themeCoversAllAccentsInLightAndDarkModes() {
        for (accent in AppSettings.VALID_ACCENTS) {
            val light = resolveColorScheme(darkTheme = false, accentColor = accent)
            val dark = resolveColorScheme(darkTheme = true, accentColor = accent)
            assertEquals(0xFFFAF7F2.toInt(), light.background.toArgb())
            assertEquals(0xFF141416.toInt(), dark.background.toArgb())
            assertTrue(light.primary != dark.primary)
        }
    }

    @Test
    fun localizedCopyIsCompleteAndCleanForBothLanguages() {
        for (lang in listOf(AppSettings.LANG_VI, AppSettings.LANG_EN)) {
            val copy = copyForLanguage(lang)
            assertTrue(copy.appTitle.contains("ZCL Teleport"))
            assertTrue(copy.tabDevices.isNotBlank())
            assertTrue(copy.tabRadar.isNotBlank())
            assertTrue(copy.tabSettings.isNotBlank())
            assertTrue(copy.attachFolderLabel.isNotBlank())
            assertTrue(copy.pairingTitle.isNotBlank())
            assertTrue(copy.folderPermissionError.isNotBlank())
            assertTrue(copy.sharePermissionError.isNotBlank())
            assertTrue(copy.startupErrorTitle.isNotBlank())
            assertTrue(copy.startupResetAction.isNotBlank())
            assertTrue(copy.backgroundListenLabel.isNotBlank())
            assertTrue(copy.backgroundListenHint.isNotBlank())
            assertTrue(copy.backgroundListenTimeoutNotice.isNotBlank())
            assertTrue(copy.acceptTimeoutLabel.isNotBlank())
            assertTrue(copy.connectingToPeerMsg.isNotBlank())
            assertTrue(copy.reconnectLabel.isNotBlank())
            assertTrue(copy.openFileLabel.isNotBlank())
            assertTrue(copy.cannotOpenFileError.isNotBlank())
            assertFalse(copy.stealthHint.contains("sinh thái", ignoreCase = true))
            assertFalse(copy.backgroundListenHint.contains("sinh thái", ignoreCase = true))
        }
    }

    @Test
    fun filtersAndActiveTransferStateWorkAsExpected() {
        val msgs =
            listOf(
                ChatEntry("m1", "peerA", outgoing = true, text = "hello", timestampMs = 1L),
                ChatEntry("m2", "peerB", outgoing = false, text = "hi", timestampMs = 2L),
            )
        assertEquals(1, filterMessagesForPeer(msgs, "peerA").size)

        val savingTx =
            TransferSnapshot(
                transferId = "t1",
                peerDeviceId = "peerA",
                peerName = "Desktop",
                direction = Direction.RECEIVE,
                status = TransferStatus.SAVING,
                statusMessage = "Đang lưu tệp...",
                completedBytes = 1024L,
                totalBytes = 1024L,
                currentFileIndex = 0,
                totalFiles = 1,
                currentFileName = "doc.pdf",
            )
        val completedTx = savingTx.copy(transferId = "t2", peerDeviceId = "peerB", status = TransferStatus.COMPLETED)
        assertEquals(1, filterTransfersForPeer(listOf(savingTx, completedTx), "peerA").size)
        assertTrue(hasActiveTransfer(listOf(savingTx, completedTx)))
        assertFalse(hasActiveTransfer(listOf(completedTx)))
    }

    @Test
    fun mergeChatTimelineInterleavesMessagesAndTransfersByTimestamp() {
        val m1 = ChatEntry("m1", "peerA", outgoing = true, text = "first", timestampMs = 100L)
        val m2 = ChatEntry("m2", "peerA", outgoing = false, text = "third", timestampMs = 300L)
        val tx =
            TransferSnapshot(
                transferId = "tx1",
                peerDeviceId = "peerA",
                peerName = "Desktop",
                direction = Direction.RECEIVE,
                status = TransferStatus.COMPLETED,
                statusMessage = "Đã hoàn tất",
                completedBytes = 10L,
                totalBytes = 10L,
                currentFileIndex = 0,
                totalFiles = 1,
                currentFileName = "note.txt",
                timestampMs = 200L,
            )
        val timeline = mergeChatTimeline(listOf(m2, m1), listOf(tx))
        assertEquals(listOf("msg_m1", "tx_tx1", "msg_m2"), timeline.map { it.key })
    }

    @Test
    fun notificationThrottleRateLimitsProgressAndFlushesStateChanges() {
        val throttle = NotificationUpdateThrottle(minIntervalMs = 500L)
        val start = NotificationKey("t1", TransferStatus.TRANSFERRING, "a.bin", 10)
        assertTrue(throttle.shouldEmit(start, 1000L))
        assertFalse(throttle.shouldEmit(start.copy(progressPercent = 12), 1100L))
        assertFalse(throttle.shouldEmit(start.copy(progressPercent = 10), 1600L))
        assertTrue(throttle.shouldEmit(start.copy(progressPercent = 25), 1600L))
        assertFalse(throttle.shouldEmit(start.copy(progressPercent = 25), 2200L))
        assertTrue(throttle.shouldEmit(start.copy(progressPercent = 100), 2250L))
        assertTrue(throttle.shouldEmit(start.copy(status = TransferStatus.VERIFYING, progressPercent = 100), 2260L))
        assertTrue(throttle.shouldEmit(start.copy(fileName = "b.bin", progressPercent = 0), 2270L))

        throttle.reset()
        assertTrue(throttle.shouldEmit(start, 2280L))
    }

    @Test
    fun joinOutgoingRelPathNormalizesNestedFolderSegments() {
        assertEquals("Album/photo.jpg", ShareIntentParser.joinOutgoingRelPath("Album", " photo.jpg "))
        assertEquals("photo.jpg", ShareIntentParser.joinOutgoingRelPath("", "photo.jpg"))
    }

    @Test
    fun safTreeLabelShareCountAndAccentNamesFormatCleanly() {
        val safUri = "content://com.android.externalstorage.documents/tree/primary%3ADownload%2FTeleport"
        assertEquals("Download/Teleport", formatSafTreeLabel(safUri))
        assertNull(formatSafTreeLabel("   "))

        val vi = copyForLanguage(AppSettings.LANG_VI)
        val en = copyForLanguage(AppSettings.LANG_EN)
        assertEquals("3 mục", formatShareItemsCount(vi, 3))
        assertEquals("3 item(s)", formatShareItemsCount(en, 3))
        for (accent in AppSettings.VALID_ACCENTS) {
            assertTrue(accentLabelFor(vi, accent).isNotBlank())
            assertTrue(accentLabelFor(en, accent).isNotBlank())
        }
    }

    @Test
    fun computeBackgroundTimeoutSyncDisablesBackgroundListenAndBuildsNotice() {
        val disabled = AppSettings(backgroundListen = false, language = AppSettings.LANG_VI)
        assertNull(computeBackgroundTimeoutSync(disabled))

        val enabledVi = AppSettings(backgroundListen = true, language = AppSettings.LANG_VI)
        val syncVi = computeBackgroundTimeoutSync(enabledVi)
        assertNotNull(syncVi)
        assertFalse(syncVi!!.updatedSettings.backgroundListen)
        assertEquals(copyForLanguage(AppSettings.LANG_VI).backgroundListenTimeoutNotice, syncVi.noticeMessage)

        val enabledEn = AppSettings(backgroundListen = true, language = AppSettings.LANG_EN)
        val syncEn = computeBackgroundTimeoutSync(enabledEn)
        assertNotNull(syncEn)
        assertFalse(syncEn!!.updatedSettings.backgroundListen)
        assertEquals(copyForLanguage(AppSettings.LANG_EN).backgroundListenTimeoutNotice, syncEn.noticeMessage)
    }
}
