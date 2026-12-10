package io.github.tungkernel.teleport.ui.theme

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat
import io.github.tungkernel.teleport.app.AppSettings

private val LightBackground = Color(0xFFFAF7F2)
private val LightSurface = Color(0xFFFFFFFF)
private val LightSurfaceVariant = Color(0xFFF2ECE3)
private val LightOnSurface = Color(0xFF1F1D1A)
private val LightOnSurfaceVariant = Color(0xFF5D574F)
private val LightOutline = Color(0xFFD5CCB8)

private val DarkBackground = Color(0xFF141416)
private val DarkSurface = Color(0xFF1C1C20)
private val DarkSurfaceVariant = Color(0xFF26262C)
private val DarkOnSurface = Color(0xFFF4F3F0)
private val DarkOnSurfaceVariant = Color(0xFFB3B0A8)
private val DarkOutline = Color(0xFF3E3E46)

private data class AccentPalette(
    val lightPrimary: Color,
    val lightContainer: Color,
    val darkPrimary: Color,
    val darkContainer: Color,
)

private val AccentPalettes: Map<String, AccentPalette> =
    mapOf(
        AppSettings.ACCENT_OCEAN to
            AccentPalette(
                lightPrimary = Color(0xFF0E6BA8),
                lightContainer = Color(0xFFD6ECFA),
                darkPrimary = Color(0xFF6AB8ED),
                darkContainer = Color(0xFF144266),
            ),
        AppSettings.ACCENT_FOREST to
            AccentPalette(
                lightPrimary = Color(0xFF1F6F50),
                lightContainer = Color(0xFFD2F0E2),
                darkPrimary = Color(0xFF6CD1A8),
                darkContainer = Color(0xFF164A36),
            ),
        AppSettings.ACCENT_AMBER to
            AccentPalette(
                lightPrimary = Color(0xFF9C5B0E),
                lightContainer = Color(0xFFFAE5C5),
                darkPrimary = Color(0xFFF0B462),
                darkContainer = Color(0xFF59340B),
            ),
        AppSettings.ACCENT_CORAL to
            AccentPalette(
                lightPrimary = Color(0xFFB54434),
                lightContainer = Color(0xFFFCDCD7),
                darkPrimary = Color(0xFFF28E80),
                darkContainer = Color(0xFF63231B),
            ),
        AppSettings.ACCENT_INDIGO to
            AccentPalette(
                lightPrimary = Color(0xFF4252B5),
                lightContainer = Color(0xFFDCE1FA),
                darkPrimary = Color(0xFF95A3F5),
                darkContainer = Color(0xFF26306B),
            ),
        AppSettings.ACCENT_SLATE to
            AccentPalette(
                lightPrimary = Color(0xFF4A5866),
                lightContainer = Color(0xFFDDE3EA),
                darkPrimary = Color(0xFF9FB0C2),
                darkContainer = Color(0xFF2E3842),
            ),
    )

/** Dựng bảng màu Material 3 sáng (kem ấm) hoặc tối (`#141416`) kèm màu nhấn được chọn. */
fun resolveColorScheme(
    darkTheme: Boolean,
    accentColor: String,
): ColorScheme {
    val accent = AccentPalettes[accentColor] ?: AccentPalettes.getValue(AppSettings.ACCENT_OCEAN)
    return if (darkTheme) {
        darkColorScheme(
            primary = accent.darkPrimary,
            onPrimary = DarkBackground,
            primaryContainer = accent.darkContainer,
            onPrimaryContainer = DarkOnSurface,
            background = DarkBackground,
            onBackground = DarkOnSurface,
            surface = DarkSurface,
            onSurface = DarkOnSurface,
            surfaceVariant = DarkSurfaceVariant,
            onSurfaceVariant = DarkOnSurfaceVariant,
            outline = DarkOutline,
        )
    } else {
        lightColorScheme(
            primary = accent.lightPrimary,
            onPrimary = Color.White,
            primaryContainer = accent.lightContainer,
            onPrimaryContainer = LightOnSurface,
            background = LightBackground,
            onBackground = LightOnSurface,
            surface = LightSurface,
            onSurface = LightOnSurface,
            surfaceVariant = LightSurfaceVariant,
            onSurfaceVariant = LightOnSurfaceVariant,
            outline = LightOutline,
        )
    }
}

@Composable
fun TeleportTheme(
    themeMode: String,
    accentColor: String,
    content: @Composable () -> Unit,
) {
    val isDark =
        when (themeMode) {
            AppSettings.THEME_DARK -> true
            AppSettings.THEME_LIGHT -> false
            else -> isSystemInDarkTheme()
        }
    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            val window = view.context.findActivity()?.window
            if (window != null) {
                val controller = WindowCompat.getInsetsController(window, view)
                controller.isAppearanceLightStatusBars = !isDark
                controller.isAppearanceLightNavigationBars = !isDark
            }
        }
    }
    MaterialTheme(
        colorScheme = resolveColorScheme(isDark, accentColor),
        content = content,
    )
}

private tailrec fun Context.findActivity(): Activity? =
    when (this) {
        is Activity -> this
        is ContextWrapper -> baseContext.findActivity()
        else -> null
    }
