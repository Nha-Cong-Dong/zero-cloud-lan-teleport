package io.github.tungkernel.teleport.ui

import androidx.compose.ui.graphics.GraphicsLayerScope
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.layout.AlignmentLine
import androidx.compose.ui.layout.Measurable
import androidx.compose.ui.layout.MeasureScope
import androidx.compose.ui.layout.Placeable
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.LayoutDirection
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferFileSummary
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.net.TeleportClient
import io.github.tungkernel.teleport.ui.components.deviceIconForOs
import io.github.tungkernel.teleport.ui.components.isPairingCountdownUrgent
import io.github.tungkernel.teleport.ui.components.measureSegmented
import io.github.tungkernel.teleport.ui.components.sanitizePairingDisplayName
import io.github.tungkernel.teleport.ui.theme.colorSchemeFor
import io.github.tungkernel.teleport.ui.theme.teleportTokens
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Calendar
import java.util.TimeZone

class UiHelpersTest {
    @Test
    fun transferStatusLabelNeverFallsBackToEnumName() {
        for (lang in listOf(AppSettings.LANG_VI, AppSettings.LANG_EN)) {
            val copy = copyForLanguage(lang)
            for (direction in Direction.entries) {
                for (status in TransferStatus.entries) {
                    val label = transferStatusLabel(copy, direction, status)
                    assertTrue(label.isNotBlank())
                    assertFalse("$status lộ tên enum", label == status.name)
                }
            }
        }
        val vi = copyForLanguage(AppSettings.LANG_VI)
        assertEquals(vi.statusWaitingPeer, transferStatusLabel(vi, Direction.SEND, TransferStatus.WAITING))
        assertEquals(vi.statusWaitingYou, transferStatusLabel(vi, Direction.RECEIVE, TransferStatus.WAITING))
    }

    @Test
    fun shortenMiddleKeepsExtension() {
        assertEquals("anh.jpg", shortenMiddle("anh.jpg"))
        val long = "Screenshot_2026-12-11-17-57-30-193_io.github.tungkernel.teleport.jpg"
        val short = shortenMiddle(long, maxChars = 24)
        assertEquals(24, short.length)
        assertTrue(short.startsWith("Screenshot_"))
        assertTrue(short.endsWith("teleport.jpg"))
        assertTrue(short.contains("…"))
    }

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
        assertEquals("1,0 KB", formatByteSize(1024L, AppSettings.LANG_VI))
        assertEquals("1.0 KB", formatByteSize(1024L, AppSettings.LANG_EN))
        assertEquals("2,5 MB", formatByteSize(2L * 1024L * 1024L + 512L * 1024L, AppSettings.LANG_VI))
        assertEquals("1.50 GB", formatByteSize(1536L * 1024L * 1024L, AppSettings.LANG_EN))
    }

    @Test
    fun themeCoversAllAccentsInLightAndDarkModes() {
        for (accent in AppSettings.ACCENTS) {
            val lightTokens = teleportTokens(dark = false, accent = accent)
            val darkTokens = teleportTokens(dark = true, accent = accent)
            val light = colorSchemeFor(lightTokens)
            val dark = colorSchemeFor(darkTokens)
            assertEquals(0xFFFAF7F2.toInt(), light.background.toArgb())
            assertEquals(0xFF1B1A14.toInt(), dark.background.toArgb())
            assertEquals(lightTokens.accentStrong, light.primary)
            assertEquals(lightTokens.bubbleOut, lightTokens.accentSubtle)
            assertTrue(light.primary != dark.primary)
            assertTrue(accentLabelFor(copyForLanguage(AppSettings.LANG_VI), accent).isNotBlank())
        }
        // Mã lạ về bộ mặc định (`graphite`).
        assertEquals(teleportTokens(false, AppSettings.DEFAULT_ACCENT), teleportTokens(false, "khong-co"))
        assertEquals(0xFF1E7F61.toInt(), teleportTokens(false, AppSettings.ACCENT_MINT).accentStrong.toArgb())
    }

    @Test
    fun localizedCopyIsCompleteAndCleanForBothLanguages() {
        val fields = UiCopy::class.java.declaredFields.filter { it.type == String::class.java }
        assertTrue(fields.size >= 100)
        for (lang in listOf(AppSettings.LANG_VI, AppSettings.LANG_EN)) {
            val copy = copyForLanguage(lang)
            assertTrue(copy.appTitle.contains("ZCL Teleport"))
            for (field in fields) {
                field.isAccessible = true
                val value = field.get(copy) as String
                assertTrue("${field.name} ($lang) bị rỗng", value.isNotBlank())
                assertFalse("${field.name} ($lang) chứa cụm cấm", value.contains("sinh thái", ignoreCase = true))
                assertFalse("${field.name} ($lang) chứa cụm cấm", value.contains("ecosystem", ignoreCase = true))
                if (lang == AppSettings.LANG_VI) {
                    assertFalse("${field.name} dùng chữ 'tệp' thay vì 'file'", value.contains("tệp", ignoreCase = true))
                }
            }
        }
        assertEquals(AppSettings.LANG_VI, AppSettings.resolvedLanguage(AppSettings.LANG_SYSTEM, "vi"))
        assertEquals(AppSettings.LANG_EN, AppSettings.resolvedLanguage(AppSettings.LANG_SYSTEM, "en"))
        assertEquals(AppSettings.LANG_VI, AppSettings.resolvedLanguage(AppSettings.LANG_VI, "en"))
        assertEquals(AppSettings.LANG_EN, AppSettings.resolvedLanguage(AppSettings.LANG_EN, "vi"))
    }

    @Test
    fun chatSeparatorClockAndFileKindsMatchDesktopRules() {
        val utc = TimeZone.getTimeZone("UTC")

        fun utcMs(
            y: Int,
            m: Int,
            d: Int,
            h: Int,
            min: Int,
        ): Long =
            Calendar.getInstance(utc).apply {
                clear()
                set(y, m - 1, d, h, min, 0)
            }.timeInMillis

        val morning = utcMs(2026, 10, 28, 10, 38)
        val soonAfter = utcMs(2026, 10, 28, 11, 0)
        val afterGap = morning + SEPARATOR_GAP_MS
        val nextDay = utcMs(2026, 10, 29, 0, 5)
        val prevYear = utcMs(2025, 10, 28, 21, 3)

        assertTrue(needsSeparator(null, morning, utc))
        assertFalse(needsSeparator(morning, soonAfter, utc))
        assertTrue(needsSeparator(morning, afterGap, utc))
        assertTrue(needsSeparator(soonAfter, nextDay, utc))
        assertEquals("10:38", clockText(morning, utc))

        val vi = copyForLanguage(AppSettings.LANG_VI)
        val en = copyForLanguage(AppSettings.LANG_EN)
        val nowSameDay = utcMs(2026, 10, 29, 15, 0)
        assertEquals("Hôm nay 00:05", separatorText(nextDay, nowSameDay, vi, utc))
        assertEquals("Today 00:05", separatorText(nextDay, nowSameDay, en, utc))
        assertEquals("Hôm qua 10:38", separatorText(morning, nowSameDay, vi, utc))
        assertEquals("Yesterday 10:38", separatorText(morning, nowSameDay, en, utc))
        val earlierSameYear = utcMs(2026, 10, 10, 21, 3)
        assertEquals("10/10 21:03", separatorText(earlierSameYear, nowSameDay, vi, utc))
        assertEquals("28/10/2025 21:03", separatorText(prevYear, nowSameDay, vi, utc))

        assertEquals(FileKind.VIDEO, fileKindFor("phim-4k.MKV"))
        assertEquals(FileKind.IMAGE, fileKindFor("anh.webp"))
        assertEquals(FileKind.AUDIO, fileKindFor("nhac.opus"))
        assertEquals(FileKind.PDF, fileKindFor("tai-lieu.pdf"))
        assertEquals(FileKind.ARCHIVE, fileKindFor("goi.tar.gz"))
        assertEquals(FileKind.DOCUMENT, fileKindFor("ghichu.txt"))
        assertEquals(FileKind.DOCUMENT, fileKindFor("phim.mp4", fileCount = 2))
    }

    @Test
    fun transferRateEstimatorLayoutAndPresenceHelpersWork() {
        val est = TransferRateEstimator(smoothing = 0.5)
        assertEquals(0.0, est.update("t1", 0L, 1_000L), 0.01)
        assertNull(est.etaSeconds("t1", 10_000L))
        val r1 = est.update("t1", 1_000_000L, 2_000L)
        assertEquals(1_000_000.0, r1, 1.0)
        assertEquals(5L, est.etaSeconds("t1", 5_000_000L))
        est.retain(emptySet())
        assertNull(est.etaSeconds("t1", 5_000_000L))

        val vi = copyForLanguage(AppSettings.LANG_VI)
        val en = copyForLanguage(AppSettings.LANG_EN)
        assertEquals("45 giây", formatDuration(45L, vi))
        assertEquals("2 phút", formatDuration(61L, vi))
        assertEquals("2 h", formatDuration(3601L, en))
        assertEquals("61,9%", formatPercent(619L, 1000L, AppSettings.LANG_VI))
        assertEquals("61.9%", formatPercent(619L, 1000L, AppSettings.LANG_EN))
        assertEquals("99,9%", formatPercent(99_999L, 100_000L, AppSettings.LANG_VI))
        assertEquals("99.9%", formatPercent(99_999L, 100_000L, AppSettings.LANG_EN))
        assertEquals("100,0%", formatPercent(100_000L, 100_000L, AppSettings.LANG_VI))
        assertEquals("May·B", sanitizePairingDisplayName("May\u202EB"))
        assertEquals("a".repeat(32) + "…", sanitizePairingDisplayName("a".repeat(40)))

        assertEquals(LayoutMode.COMPACT, layoutModeFor(412))
        assertEquals(LayoutMode.TWO_PANE, layoutModeFor(840))
        assertEquals(LayoutMode.THREE_PANE, layoutModeFor(1280))

        assertEquals("Windows", osLabel("windows"))
        assertEquals("macOS", osLabel("MACOS"))
        assertNull(osLabel("unknown"))
        assertEquals("Trực tuyến · Windows · 192.168.1.20", presenceLine(true, "windows", "192.168.1.20", vi))
        assertEquals("Ngoại tuyến", presenceLine(false, null, null, vi))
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
    fun peerLatestPreviewLinePrefersLatestTransferOrMessage() {
        val vi = copyForLanguage(AppSettings.LANG_VI)
        val en = copyForLanguage(AppSettings.LANG_EN)
        val msg = ChatEntry("m1", "peerA", outgoing = false, text = "xin chào", timestampMs = 200L)
        val sentSingle =
            TransferSnapshot(
                transferId = "tx1",
                peerDeviceId = "peerA",
                peerName = "Tung",
                direction = Direction.SEND,
                status = TransferStatus.COMPLETED,
                statusMessage = "",
                completedBytes = 100L,
                totalBytes = 100L,
                currentFileIndex = 0,
                totalFiles = 1,
                currentFileName = "PTA_paper.pdf",
                timestampMs = 300L,
            )
        val recvBatch =
            sentSingle.copy(
                transferId = "tx2",
                direction = Direction.RECEIVE,
                totalFiles = 5,
                timestampMs = 400L,
            )
        val cancelled =
            sentSingle.copy(
                transferId = "tx3",
                status = TransferStatus.CANCELLED,
                timestampMs = 500L,
            )

        assertEquals("Đã gửi PTA_paper.pdf", peerLatestPreviewLine(listOf(sentSingle), msg, vi))
        assertEquals("Sent PTA_paper.pdf", peerLatestPreviewLine(listOf(sentSingle), msg, en))
        assertEquals("Đã nhận 5 file", peerLatestPreviewLine(listOf(sentSingle, recvBatch), msg, vi))
        assertEquals("Received 5 file(s)", peerLatestPreviewLine(listOf(sentSingle, recvBatch), msg, en))
        assertEquals("Đã hủy · PTA_paper.pdf", peerLatestPreviewLine(listOf(cancelled), msg, vi))

        val newerMsg = msg.copy(msgId = "m2", text = "mới hơn file", timestampMs = 600L)
        assertEquals("mới hơn file", peerLatestPreviewLine(listOf(cancelled), newerMsg, vi))
        assertNull(peerLatestPreviewLine(emptyList(), null, vi))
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

    @Test
    fun homeSortingChatSearchDeviceIconsAndPairingWarningWork() {
        val offlineOld = PeerStatus("p1", "Beta", "AA:BB", online = false, address = null, port = null)
        val onlineIdle = PeerStatus("p2", "Alpha", "CC:DD", online = true, address = "192.168.1.3", port = 47474)
        val withOffer = PeerStatus("p3", "Gamma", "EE:FF", online = true, address = "192.168.1.4", port = 47474)
        val offerTx =
            TransferSnapshot(
                transferId = "offer1",
                peerDeviceId = "p3",
                peerName = "Gamma",
                direction = Direction.RECEIVE,
                status = TransferStatus.WAITING,
                statusMessage = "",
                completedBytes = 0L,
                totalBytes = 100L,
                currentFileIndex = 0,
                totalFiles = 2,
                currentFileName = "photo.jpg",
                timestampMs = 500L,
                files =
                    listOf(
                        TransferFileSummary("photo.jpg", "photo.jpg", 40L),
                        TransferFileSummary("report.pdf", "docs/report.pdf", 60L),
                    ),
            )
        val sorted = sortPeersForHome(listOf(offlineOld, onlineIdle, withOffer), emptyList(), listOf(offerTx))
        assertEquals(listOf("p3", "p2", "p1"), sorted.map { it.deviceId })

        val msg = ChatEntry("m1", "p3", outgoing = false, text = "Gui bao cao", timestampMs = 100L)
        val timeline = mergeChatTimeline(listOf(msg), listOf(offerTx))
        assertEquals(1, filterChatTimeline(timeline, "bao cao").size)
        assertEquals(1, filterChatTimeline(timeline, "report.pdf").size)
        assertEquals(0, filterChatTimeline(timeline, "khong-ton-tai").size)

        assertEquals(R.drawable.ic_phone, deviceIconForOs("android"))
        assertEquals(R.drawable.ic_laptop, deviceIconForOs("macos"))
        assertEquals(R.drawable.ic_desktop, deviceIconForOs("windows"))

        assertTrue(isPairingCountdownUrgent(10L))
        assertTrue(isPairingCountdownUrgent(1L))
        assertFalse(isPairingCountdownUrgent(11L))
        assertFalse(isPairingCountdownUrgent(0L))
    }

    @Test
    fun segmentedControlMeasuresEachChildExactlyOnceInRowAndGrid() {
        val scope =
            object : MeasureScope {
                override val density: Float = 1f
                override val fontScale: Float = 1f
                override val layoutDirection: LayoutDirection = LayoutDirection.Ltr
            }
        val twoItems = listOf(StrictSingleMeasureChild(120, 40), StrictSingleMeasureChild(110, 44))
        val rowResult = scope.measureSegmented(twoItems, Constraints(maxWidth = 320), gap = 3)
        assertEquals(320, rowResult.width)
        assertEquals(44, rowResult.height)
        assertTrue(twoItems.all { it.measureCalls == 1 })

        val threeNarrow =
            listOf(
                StrictSingleMeasureChild(210, 40),
                StrictSingleMeasureChild(90, 40),
                StrictSingleMeasureChild(90, 42),
            )
        val gridResult = scope.measureSegmented(threeNarrow, Constraints(maxWidth = 320), gap = 3)
        assertEquals(320, gridResult.width)
        assertEquals(42 * 2 + 3, gridResult.height)
        assertTrue(threeNarrow.all { it.measureCalls == 1 })

        val unbounded = listOf(StrictSingleMeasureChild(100, 40), StrictSingleMeasureChild(120, 40))
        val unboundedResult = scope.measureSegmented(unbounded, Constraints(), gap = 3)
        assertEquals(223, unboundedResult.width)
        assertEquals(40, unboundedResult.height)
        assertTrue(unbounded.all { it.measureCalls == 1 })

        val zeroWidth = listOf(StrictSingleMeasureChild(100, 40))
        val zeroResult = scope.measureSegmented(zeroWidth, Constraints(maxWidth = 0), gap = 3)
        assertEquals(0, zeroResult.width)
        assertEquals(0, zeroResult.height)
    }

    private class StrictSingleMeasureChild(
        private val intrinsicW: Int,
        private val intrinsicH: Int,
    ) : Measurable {
        override val parentData: Any? = null
        var measureCalls: Int = 0
            private set

        override fun minIntrinsicWidth(height: Int): Int = intrinsicW

        override fun maxIntrinsicWidth(height: Int): Int = intrinsicW

        override fun minIntrinsicHeight(width: Int): Int = intrinsicH

        override fun maxIntrinsicHeight(width: Int): Int = intrinsicH

        override fun measure(constraints: Constraints): Placeable {
            measureCalls += 1
            check(measureCalls == 1) { "measure() may not be called multiple times on the same Measurable" }
            val w = intrinsicW.coerceIn(constraints.minWidth, constraints.maxWidth)
            val h = intrinsicH.coerceIn(constraints.minHeight, constraints.maxHeight)
            return object : Placeable() {
                init {
                    measuredSize = IntSize(w, h)
                }

                override fun get(alignmentLine: AlignmentLine): Int = AlignmentLine.Unspecified

                override fun placeAt(
                    position: IntOffset,
                    zIndex: Float,
                    layerBlock: (GraphicsLayerScope.() -> Unit)?,
                ) = Unit
            }
        }
    }
}
