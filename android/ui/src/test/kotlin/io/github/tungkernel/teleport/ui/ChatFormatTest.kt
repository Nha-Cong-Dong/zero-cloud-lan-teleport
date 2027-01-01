package io.github.tungkernel.teleport.ui

import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Calendar
import java.util.TimeZone

class ChatFormatTest {
    private val utc: TimeZone = TimeZone.getTimeZone("UTC")
    private val viCopy: UiCopy = copyForLanguage(AppSettings.LANG_VI)
    private val enCopy: UiCopy = copyForLanguage(AppSettings.LANG_EN)

    private fun utcMillis(
        year: Int,
        month: Int,
        day: Int,
        hour: Int,
        minute: Int,
    ): Long =
        Calendar.getInstance(utc).apply {
            clear()
            set(year, month - 1, day, hour, minute, 0)
        }.timeInMillis

    @Test
    fun needsSeparatorDetectsFirstCrossDayAndHourGap() {
        val t1 = utcMillis(2026, 6, 15, 10, 0)
        val tSameHour = utcMillis(2026, 6, 15, 10, 30)
        val tAfterHour = t1 + SEPARATOR_GAP_MS
        val tNextDay = utcMillis(2026, 6, 16, 0, 5)

        assertTrue(needsSeparator(null, t1, utc))
        assertFalse(needsSeparator(t1, tSameHour, utc))
        assertTrue(needsSeparator(t1, tAfterHour, utc))
        assertTrue(needsSeparator(utcMillis(2026, 6, 15, 23, 55), tNextDay, utc))
    }

    @Test
    fun separatorTextFormatsTodayYesterdaySameYearAndOtherYear() {
        val now = utcMillis(2026, 6, 15, 14, 0)
        val today = utcMillis(2026, 6, 15, 9, 5)
        val yesterday = utcMillis(2026, 6, 14, 21, 3)
        val earlierSameYear = utcMillis(2026, 3, 8, 7, 15)
        val prevYear = utcMillis(2025, 10, 28, 21, 3)

        assertEquals("09:05", clockText(today, utc))
        assertTrue(separatorText(today, now, viCopy, utc).contains("09:05"))
        assertTrue(separatorText(yesterday, now, viCopy, utc).contains("21:03"))
        assertTrue(separatorText(earlierSameYear, now, viCopy, utc).contains("07:15"))
        assertTrue(separatorText(prevYear, now, viCopy, utc).contains("2025"))
        assertTrue(separatorText(today, now, enCopy, utc).contains("09:05"))
    }

    @Test
    fun fileKindAndBadgeCodeMatchExpectedCategories() {
        assertEquals(FileKind.VIDEO, fileKindFor("clip.mp4"))
        assertEquals(FileKind.IMAGE, fileKindFor("photo.HEIC"))
        assertEquals(FileKind.AUDIO, fileKindFor("track.flac"))
        assertEquals(FileKind.PDF, fileKindFor("manual.pdf"))
        assertEquals(FileKind.ARCHIVE, fileKindFor("backup.tar.gz"))
        assertEquals(FileKind.DOCUMENT, fileKindFor("notes.txt"))
        assertEquals(FileKind.DOCUMENT, fileKindFor("clip.mp4", fileCount = 2))
        assertEquals(FileKind.DOCUMENT, fileKindFor(""))

        assertEquals("W", fileTypeBadgeCode("report.docx"))
        assertEquals("X", fileTypeBadgeCode("budget.xlsx"))
        assertEquals("P", fileTypeBadgeCode("slides.pptx"))
        assertEquals("PDF", fileTypeBadgeCode("spec.pdf"))
        assertEquals("TXT", fileTypeBadgeCode("readme.md"))
        assertEquals("</>", fileTypeBadgeCode("Main.kt"))
        assertNull(fileTypeBadgeCode("photo.png"))
        assertNull(fileTypeBadgeCode("no_extension"))
    }

    @Test
    fun formatPercentFloorsIncompleteAndRespectsLocaleSeparator() {
        assertEquals("99,9%", formatPercent(9_999L, 10_000L, AppSettings.LANG_VI))
        assertEquals("99.9%", formatPercent(9_999L, 10_000L, AppSettings.LANG_EN))
        assertEquals("100,0%", formatPercent(10_000L, 10_000L, AppSettings.LANG_VI))
        assertEquals("50,0%", formatPercent(500L, 1_000L, AppSettings.LANG_VI))
        assertEquals("100.0%", formatPercent(0L, 0L, AppSettings.LANG_EN))
    }

    @Test
    fun formatDurationHandlesSecondsMinutesAndHours() {
        assertTrue(formatDuration(0L, viCopy).contains("1"))
        assertTrue(formatDuration(45L, viCopy).contains("45"))
        assertTrue(formatDuration(125L, viCopy).contains("3"))
        assertTrue(formatDuration(7_200L, enCopy).contains("2"))
    }

    @Test
    fun rateEstimatorComputesSmoothedRateEtaAndRetainsActive() {
        val estimator = TransferRateEstimator(smoothing = 0.5)
        assertEquals(0.0, estimator.update("tx1", 0L, 1_000L), 0.001)
        assertNull(estimator.etaSeconds("tx1", 10_000L))

        // Dưới ngưỡng MIN_INTERVAL_MS (250ms) giữ nguyên tốc độ cũ
        assertEquals(0.0, estimator.update("tx1", 500L, 1_100L), 0.001)

        // Sau 1 giây tăng 1_000_000 byte -> 1_000_000 B/s
        val r1 = estimator.update("tx1", 1_000_000L, 2_000L)
        assertEquals(1_000_000.0, r1, 1.0)
        assertEquals(5L, estimator.etaSeconds("tx1", 5_000_000L))

        // Giảm byte (lượt mới) reset tốc độ về 0
        assertEquals(0.0, estimator.update("tx1", 100L, 3_000L), 0.001)

        // Retain loại bỏ id không còn hoạt động
        estimator.update("tx2", 0L, 1_000L)
        estimator.update("tx2", 2_000L, 2_000L)
        estimator.retain(setOf("tx1"))
        assertNull(estimator.etaSeconds("tx2", 2_000L))
    }

    @Test
    fun activeTransferDetailLayoutModeAndPresenceLineFormatCleanly() {
        val snap =
            TransferSnapshot(
                transferId = "tx-1",
                peerDeviceId = "peer-1",
                peerName = "Laptop",
                direction = Direction.SEND,
                status = TransferStatus.TRANSFERRING,
                statusMessage = "",
                completedBytes = 500_000L,
                totalBytes = 1_000_000L,
                currentFileIndex = 0,
                totalFiles = 1,
                currentFileName = "demo.bin",
            )
        val detail = activeTransferDetail(snap, 1_048_576.0, 60L, viCopy, AppSettings.LANG_VI)
        assertTrue(detail.contains("50,0%"))
        assertTrue(detail.contains("/s"))

        assertEquals(LayoutMode.COMPACT, layoutModeFor(400))
        assertEquals(LayoutMode.TWO_PANE, layoutModeFor(TWO_PANE_MIN_DP))
        assertEquals(LayoutMode.THREE_PANE, layoutModeFor(THREE_PANE_MIN_DP))

        assertEquals("Windows", osLabel("WINDOWS"))
        assertEquals("macOS", osLabel("macos"))
        assertEquals("Linux", osLabel("linux"))
        assertEquals("Android", osLabel("android"))
        assertNull(osLabel("unknown"))

        val line = presenceLine(online = true, os = "windows", address = "192.168.1.20", copy = viCopy)
        assertEquals("${viCopy.onlineLabel} · Windows · 192.168.1.20", line)
        assertEquals(enCopy.offlineLabel, presenceLine(online = false, os = null, address = "", copy = enCopy))
    }
}
