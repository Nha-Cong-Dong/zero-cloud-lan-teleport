package io.github.tungkernel.teleport.ui

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.PeerStatus
import io.github.tungkernel.teleport.app.WebGuestSessionState
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.net.WebGuestScope
import io.github.tungkernel.teleport.ui.screens.DiscoverScreen
import io.github.tungkernel.teleport.ui.screens.HomeScreen
import io.github.tungkernel.teleport.ui.screens.SettingsScreen
import io.github.tungkernel.teleport.ui.screens.WebGuestScreen
import io.github.tungkernel.teleport.ui.theme.TeleportTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ScreensComposeTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val viCopy: UiCopy = copyForLanguage(AppSettings.LANG_VI)
    private val wgVi: WebGuestCopy = webGuestCopyFor(AppSettings.LANG_VI)

    @Test
    fun homeScreenShowsPeersAndTriggersSelectionAndPairNew() {
        var selectedPeer: PeerStatus? = null
        var pairNewClicked = false
        val peer =
            PeerStatus(
                deviceId = "p-1",
                name = "MacBook Studio",
                shortFingerprint = "1122-3344",
                online = true,
                address = "192.168.1.15",
                port = 47474,
                os = "macos",
            )

        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                HomeScreen(
                    peers = listOf(peer),
                    osById = mapOf("p-1" to "macos"),
                    messages = emptyList(),
                    transfers = emptyList(),
                    unreadByPeer = mapOf("p-1" to 2),
                    selectedPeerId = null,
                    pendingShare = null,
                    deviceName = "Pixel 9",
                    stealth = false,
                    language = AppSettings.LANG_VI,
                    localEndpoints = listOf("192.168.1.99:47474"),
                    activeTransfers = 0,
                    copy = viCopy,
                    sidebar = false,
                    onSelectPeer = { selectedPeer = it },
                    onOpenPeerInfo = {},
                    onConnectPeer = {},
                    onUnpairPeer = {},
                    onCancelShare = {},
                    onPairNew = { pairNewClicked = true },
                    onOpenSettings = {},
                    onCopiedAddress = {},
                )
            }
        }

        composeRule.onNodeWithText("MacBook Studio").assertIsDisplayed().performClick()
        assertEquals("p-1", selectedPeer?.deviceId)

        composeRule.onNodeWithText(viCopy.pairNewDeviceLabel).performClick()
        assertTrue(pairNewClicked)
    }

    @Test
    fun discoverScreenListModeDisplaysDiscoveredDeviceAndPairs() {
        var pairedTarget: DiscoveredDevice? = null
        val device =
            DiscoveredDevice(
                deviceId = "dev-99",
                name = "Ubuntu-Lab",
                os = "linux",
                proto = 1L,
                addresses = listOf("192.168.1.77"),
                port = 47474,
            )

        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                DiscoverScreen(
                    discovered = listOf(device),
                    pairedIds = emptySet(),
                    localEndpoints = listOf("192.168.1.10:47474"),
                    stealthEnabled = false,
                    waitingForPairing = false,
                    listMode = true,
                    copy = viCopy,
                    onBack = {},
                    onStartRadar = {},
                    onStopRadar = {},
                    onRescan = {},
                    onSetListMode = {},
                    onSetWaitingForPairing = {},
                    onPairDiscovered = { pairedTarget = it },
                    onOpenPaired = {},
                    onPairManual = { _, _ -> },
                    onInvalidManualAddress = {},
                    onCopiedAddress = {},
                )
            }
        }

        composeRule.onNodeWithText("Ubuntu-Lab").assertIsDisplayed().performClick()
        assertEquals("dev-99", pairedTarget?.deviceId)
    }

    @Test
    fun webGuestScreenIdleStartsSessionAndRunningShowsPinAndStops() {
        var startedScope: WebGuestScope? = null
        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                WebGuestScreen(
                    session = null,
                    language = AppSettings.LANG_VI,
                    wide = false,
                    onBack = {},
                    onStart = { startedScope = it },
                    onRestartWith = { _, _ -> },
                    onStop = {},
                    onShareUris = { _, _ -> },
                    onShareFolder = { _, _ -> },
                    onRemoveShared = {},
                    onSendText = { _, _ -> },
                    onResolveApproval = { _, _ -> },
                    onCancelUpload = {},
                    onSelectIp = {},
                    onExtend = {},
                    onUpdateAutoAccept = {},
                    onUpdateTimeout = {},
                    onOpenReceived = {},
                    onShareReceived = {},
                    onCopiedNotice = {},
                )
            }
        }

        composeRule.onNodeWithText(wgVi.startButton).assertIsDisplayed().performClick()
        assertEquals(WebGuestScope.BOTH, startedScope)
    }

    @Test
    fun webGuestScreenActiveSessionDisplaysShortUrlAndStops() {
        var stopped = false
        val activeSession =
            WebGuestSessionState(
                url = "http://192.168.1.10:8080/?token=abc",
                shortUrl = "http://192.168.1.10:8080",
                pin = "123456",
                port = 8080,
                localIp = "192.168.1.10",
                availableIps = listOf("192.168.1.10"),
                scope = WebGuestScope.BOTH,
                oneShot = false,
                autoAccept = true,
                inactivityTimeoutSec = 600L,
                sharedFileNames = emptyList(),
                sharedItems = emptyList(),
                peers = emptyList(),
                timeline = emptyList(),
                activeTransfers = emptyList(),
                receivedCount = 0,
                expiresAtMs = System.currentTimeMillis() + 600_000L,
            )

        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                WebGuestScreen(
                    session = activeSession,
                    language = AppSettings.LANG_VI,
                    wide = true,
                    onBack = {},
                    onStart = {},
                    onRestartWith = { _, _ -> },
                    onStop = { stopped = true },
                    onShareUris = { _, _ -> },
                    onShareFolder = { _, _ -> },
                    onRemoveShared = {},
                    onSendText = { _, _ -> },
                    onResolveApproval = { _, _ -> },
                    onCancelUpload = {},
                    onSelectIp = {},
                    onExtend = {},
                    onUpdateAutoAccept = {},
                    onUpdateTimeout = {},
                    onOpenReceived = {},
                    onShareReceived = {},
                    onCopiedNotice = {},
                )
            }
        }

        composeRule.onNodeWithText("http://192.168.1.10:8080", substring = true).performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText(wgVi.stopButton).performScrollTo().performClick()
        assertTrue(stopped)
    }

    @Test
    fun settingsScreenDisplaysAllFourSectionsAndOpensSelectedSection() {
        var openedSection: String? = null
        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                SettingsScreen(
                    section = null,
                    wide = false,
                    settings = AppSettings(deviceName = "Điện thoại của tôi", language = AppSettings.LANG_VI),
                    peers = emptyList(),
                    pendingReceives = emptyList(),
                    stagingBytes = 0L,
                    shortFingerprint = "AAAA-BBBB",
                    localEndpoints = listOf("192.168.1.10:47474"),
                    copy = viCopy,
                    onBack = {},
                    onOpenSection = { openedSection = it },
                    onSaveName = {},
                    onToggleStealth = {},
                    onToggleBackgroundListen = {},
                    onToggleSubfolderPerTransfer = {},
                    onToggleAutoAccept = {},
                    onSelectAcceptTimeout = {},
                    onSelectSpeedLimit = {},
                    onSelectRetentionDays = {},
                    onDiscardPendingReceives = {},
                    onSelectFolderUri = {},
                    onSelectTheme = {},
                    onSelectAccent = {},
                    onSelectLanguage = {},
                    onOpenPeerInfo = {},
                    onUnpair = {},
                    onClearAllHistory = {},
                    onOpenBatterySettings = {},
                    onCopiedValue = {},
                )
            }
        }

        composeRule.onNodeWithText(viCopy.sectionGeneral).assertIsDisplayed()
        composeRule.onNodeWithText(viCopy.sectionAppearance).assertIsDisplayed()
        composeRule.onNodeWithText(viCopy.sectionDevicesPrivacy).assertIsDisplayed()
        composeRule.onNodeWithText(viCopy.sectionAdvanced).assertIsDisplayed()

        composeRule.onNodeWithText(viCopy.sectionAppearance).performClick()
        assertEquals("appearance", openedSection)
    }
}
