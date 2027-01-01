package io.github.tungkernel.teleport.ui

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.app.DirectModeState
import io.github.tungkernel.teleport.app.PairingPrompt
import io.github.tungkernel.teleport.app.TransferFileSummary
import io.github.tungkernel.teleport.app.TransferSnapshot
import io.github.tungkernel.teleport.core.Direction
import io.github.tungkernel.teleport.core.TransferStatus
import io.github.tungkernel.teleport.core.WARN_RECENT_CODES
import io.github.tungkernel.teleport.ui.components.IncomingOfferDialog
import io.github.tungkernel.teleport.ui.components.PairingDialog
import io.github.tungkernel.teleport.ui.screens.DirectModeDialog
import io.github.tungkernel.teleport.ui.screens.OnboardingScreen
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
class OnboardingAndDialogsComposeTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val viCopy: UiCopy = copyForLanguage(AppSettings.LANG_VI)

    @Test
    fun onboardingSubmitsSuggestedNameAndSwitchesLanguage() {
        var selectedLang: String? = null
        var completedName: String? = null

        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                OnboardingScreen(
                    settings = AppSettings(language = AppSettings.LANG_VI),
                    suggestedDeviceName = "Pixel 9",
                    copy = viCopy,
                    onSelectLanguage = { selectedLang = it },
                    onComplete = { completedName = it },
                )
            }
        }

        composeRule.onNodeWithText(viCopy.languageEn).performClick()
        assertEquals(AppSettings.LANG_EN, selectedLang)

        composeRule.onNodeWithText(viCopy.onboardingStartLabel).performScrollTo().assertIsEnabled().performClick()
        assertEquals("Pixel 9", completedName)
    }

    @Test
    fun pairingDialogDisplaysCodeWarningAndConfirmRejectActions() {
        var confirmed = false
        var rejected = false
        val prompt =
            PairingPrompt(
                code = "482913",
                formattedCode = "482 913",
                peerDeviceId = "peer-1",
                peerName = "Laptop-A",
                peerOs = "windows",
                isResponder = true,
                peerAddress = "192.168.1.50",
                recentCodes = WARN_RECENT_CODES,
            )

        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                PairingDialog(
                    prompt = prompt,
                    waitingForPeer = false,
                    copy = viCopy,
                    onConfirm = { confirmed = true },
                    onReject = { rejected = true },
                )
            }
        }

        composeRule.onNodeWithText(viCopy.pairingTitle).assertIsDisplayed()
        composeRule.onNodeWithText(viCopy.pairingRequestHint).assertIsDisplayed()
        composeRule.onNodeWithText(viCopy.pairMatchLabel).performClick()
        assertTrue(confirmed)

        composeRule.onNodeWithText(viCopy.pairNoMatchLabel).performClick()
        assertTrue(rejected)
    }

    @Test
    fun incomingOfferDialogAcceptsWithAlwaysAcceptOptionAndRejects() {
        var acceptedAlways: Boolean? = null
        var rejected = false
        val offer =
            TransferSnapshot(
                transferId = "tx-offer-1",
                peerDeviceId = "peer-1",
                peerName = "Workstation",
                direction = Direction.RECEIVE,
                status = TransferStatus.WAITING,
                statusMessage = "",
                completedBytes = 0L,
                totalBytes = 2048L,
                currentFileIndex = 0,
                totalFiles = 1,
                currentFileName = "baocao.pdf",
                files = listOf(TransferFileSummary(name = "baocao.pdf", relPath = "baocao.pdf", size = 2048L)),
            )

        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                IncomingOfferDialog(
                    offer = offer,
                    peerOs = "linux",
                    settings = AppSettings(language = AppSettings.LANG_VI),
                    copy = viCopy,
                    onAccept = { acceptedAlways = it },
                    onReject = { rejected = true },
                    onChangeFolder = {},
                    onOpenChat = {},
                )
            }
        }

        composeRule.onNodeWithText("baocao.pdf", substring = true).assertIsDisplayed()
        composeRule.onNodeWithText(viCopy.alwaysAcceptFromPeerLabel).performClick()
        composeRule.onNodeWithText(viCopy.acceptLabel).performClick()
        assertEquals(true, acceptedAlways)

        composeRule.onNodeWithText(viCopy.rejectLabel).performClick()
        assertTrue(rejected)
    }

    @Test
    fun directModeDialogRendersTitleAndDismisses() {
        var dismissed = false
        composeRule.setContent {
            TeleportTheme(themeMode = AppSettings.THEME_LIGHT, accentColor = AppSettings.ACCENT_MINT) {
                DirectModeDialog(
                    state = DirectModeState(),
                    onStartHost = {},
                    onStopMode = {},
                    onOpenQrScan = {},
                    onDismiss = { dismissed = true },
                )
            }
        }

        composeRule.onNodeWithText("Kết nối trực tiếp").assertIsDisplayed()
        composeRule.onNodeWithText("Đóng").performClick()
        assertTrue(dismissed)
    }
}
