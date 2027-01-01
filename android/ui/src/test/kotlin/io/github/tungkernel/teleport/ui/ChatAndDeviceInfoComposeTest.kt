package io.github.tungkernel.teleport.ui

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.ChatEntry
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.TransferFileSummary
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.ui.screens.ChatScreen
import io.github.tungkernel.teleport.ui.screens.DeviceInfoScreen
import io.github.tungkernel.teleport.ui.theme.TeleportTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w412dp-h915dp")
class ChatAndDeviceInfoComposeTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val viCopy: UiCopy = copyForLanguage(AppSettings.LANG_VI)

    private fun samplePeer(): PeerStatus =
        PeerStatus(
            deviceId = "peer-chat-1",
            name = "ThinkPad X1",
            shortFingerprint = "99AA-BBCC",
            online = true,
            address = "192.168.1.44",
            port = 47474,
            os = "linux",
        )

    private fun sampleMessages(
        peerId: String,
        now: Long,
    ): List<ChatEntry> =
        listOf(
            ChatEntry("m1", peerId, outgoing = false, text = "Gửi giúp anh bản vẽ nhé", timestampMs = now - 60_000L),
            ChatEntry("m2", peerId, outgoing = true, text = "Đã gửi ngay rồi", timestampMs = now - 30_000L),
        )

    private fun sampleOffer(
        peer: PeerStatus,
        now: Long,
    ): TransferSnapshot =
        TransferSnapshot(
            transferId = "tx-chat-1",
            peerDeviceId = peer.deviceId,
            peerName = peer.name,
            direction = Direction.RECEIVE,
            status = TransferStatus.WAITING,
            statusMessage = "",
            completedBytes = 0L,
            totalBytes = 4096L,
            currentFileIndex = 0,
            totalFiles = 1,
            currentFileName = "banve.pdf",
            timestampMs = now,
            files = listOf(TransferFileSummary(name = "banve.pdf", relPath = "banve.pdf", size = 4096L)),
        )

    @Test
    fun chatScreenRendersMessagesAndIncomingTransferBubbleActions() {
        var acceptedId: String? = null
        var rejectedId: String? = null
        val peer = samplePeer()
        val now = System.currentTimeMillis()

        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                ChatScreen(
                    peer = peer,
                    os = "linux",
                    messages = sampleMessages(peer.deviceId, now),
                    transfers = listOf(sampleOffer(peer, now)),
                    sentImageUris = emptyMap(),
                    settings = AppSettings(language = AppSettings.LANG_VI),
                    copy = viCopy,
                    onBack = {},
                    onOpenInfo = {},
                    onSendChat = {},
                    onSendUris = {},
                    onSendTreeUri = {},
                    onAcceptTransfer = { id, _ -> acceptedId = id },
                    onRejectTransfer = { rejectedId = it },
                    onCancelTransfer = {},
                    onResendTransfer = {},
                    canResendTransfer = { false },
                    onOpenExportedFile = {},
                    onShareExportedFile = {},
                    onChangeReceiveFolder = {},
                    onReconnect = {},
                    onConnectByIp = { _, _ -> },
                    onInvalidAddress = {},
                    onCopiedText = {},
                    onClipboardEmpty = {},
                )
            }
        }

        composeRule.onNodeWithText("ThinkPad X1").assertIsDisplayed()
        composeRule.onNodeWithText("Gửi giúp anh bản vẽ nhé").assertIsDisplayed()
        composeRule.onNodeWithText("Đã gửi ngay rồi").assertIsDisplayed()
        composeRule.onNodeWithText("banve.pdf", substring = true).assertIsDisplayed()

        composeRule.onNodeWithText(viCopy.acceptLabel).performClick()
        assertEquals("tx-chat-1", acceptedId)

        composeRule.onNodeWithText(viCopy.rejectLabel).performClick()
        assertEquals("tx-chat-1", rejectedId)
    }

    @Test
    fun deviceInfoScreenDisplaysIdentityAndTriggersSearch() {
        var searchTriggered = false
        val peer = samplePeer()

        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                DeviceInfoScreen(
                    peer = peer,
                    os = "linux",
                    autoAcceptEnabled = false,
                    copy = viCopy,
                    onBack = {},
                    onSearchInChat = { searchTriggered = true },
                    onToggleAutoAccept = {},
                    onReconnect = {},
                    onConnectByIp = { _, _ -> },
                    onInvalidAddress = {},
                    onClearHistory = {},
                    onCopiedValue = {},
                    onUnpair = {},
                )
            }
        }

        composeRule.onNodeWithText("ThinkPad X1").assertIsDisplayed()
        composeRule.onNodeWithText(viCopy.secureConnectionLabel).assertIsDisplayed()
        composeRule.onNodeWithContentDescription(viCopy.searchChatHint).performClick()
        assertTrue(searchTriggered)
    }
}
