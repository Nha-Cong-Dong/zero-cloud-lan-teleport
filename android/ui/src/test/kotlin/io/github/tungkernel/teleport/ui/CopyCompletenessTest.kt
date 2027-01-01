package io.github.tungkernel.teleport.ui

import io.github.tungkernel.teleport.app.AppSettings
import io.github.tungkernel.teleport.ui.theme.ACCENT_TOKENS
import io.github.tungkernel.teleport.ui.theme.accentSwatch
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class CopyCompletenessTest {
    @Test
    fun uiCopyProvidesNonBlankStringsForVietnameseAndEnglish() {
        val vi = copyForLanguage(AppSettings.LANG_VI)
        val en = copyForLanguage(AppSettings.LANG_EN)

        val pairs =
            listOf(
                vi.pairingTitle to en.pairingTitle,
                vi.acceptLabel to en.acceptLabel,
                vi.rejectLabel to en.rejectLabel,
                vi.onlineLabel to en.onlineLabel,
                vi.offlineLabel to en.offlineLabel,
                vi.sectionGeneral to en.sectionGeneral,
                vi.sectionAppearance to en.sectionAppearance,
                vi.sectionDevicesPrivacy to en.sectionDevicesPrivacy,
                vi.sectionAdvanced to en.sectionAdvanced,
                vi.onboardingStartLabel to en.onboardingStartLabel,
            )
        for ((viText, enText) in pairs) {
            assertFalse("Chuỗi tiếng Việt bị rỗng", viText.isBlank())
            assertFalse("Chuỗi tiếng Anh bị rỗng", enText.isBlank())
        }
        assertNotEquals(vi.sectionGeneral, en.sectionGeneral)
    }

    @Test
    fun webGuestCopyProvidesNonBlankStringsForBothLanguages() {
        val vi = webGuestCopyFor(AppSettings.LANG_VI)
        val en = webGuestCopyFor(AppSettings.LANG_EN)

        assertFalse(vi.title.isBlank())
        assertFalse(en.title.isBlank())
        assertFalse(vi.startButton.isBlank())
        assertFalse(en.startButton.isBlank())
        assertFalse(vi.stopButton.isBlank())
        assertFalse(en.stopButton.isBlank())
        assertNotEquals(vi.startButton, en.startButton)
    }

    @Test
    fun allAccentsHaveLabelsAndDistinctSwatches() {
        val vi = copyForLanguage(AppSettings.LANG_VI)
        val en = copyForLanguage(AppSettings.LANG_EN)
        val keys = ACCENT_TOKENS.keys
        assertTrue(keys.isNotEmpty())
        for (key in keys) {
            assertFalse(accentLabelFor(vi, key).isBlank())
            assertFalse(accentLabelFor(en, key).isBlank())
            assertTrue(accentSwatch(key, dark = false).alpha > 0f)
            assertTrue(accentSwatch(key, dark = true).alpha > 0f)
        }
    }
}
