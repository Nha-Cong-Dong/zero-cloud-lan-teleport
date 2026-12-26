package io.github.tungkernel.teleport.ui.theme

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat
import io.github.tungkernel.teleport.app.AppSettings

/** Ánh xạ token của bản máy tính sang vai trò Material 3 để thành phần M3 còn dùng (dialog, snackbar...) tự khớp. */
fun colorSchemeFor(t: TeleportTokens): ColorScheme {
    val base = if (t.isDark) darkColorScheme() else lightColorScheme()
    return base.copy(
        primary = t.accentStrong,
        onPrimary = t.surfaceRaised,
        primaryContainer = t.accent,
        onPrimaryContainer = t.accentText,
        secondary = t.accentStrong,
        onSecondary = t.surfaceRaised,
        secondaryContainer = t.selected,
        onSecondaryContainer = t.text,
        tertiary = t.accentText,
        background = t.surface,
        onBackground = t.text,
        surface = t.surface,
        onSurface = t.text,
        surfaceVariant = t.selected,
        onSurfaceVariant = t.textMuted,
        surfaceTint = t.surface,
        surfaceBright = t.surfaceRaised,
        surfaceDim = t.sidebar,
        surfaceContainerLowest = t.surfaceRaised,
        surfaceContainerLow = t.surfaceRaised,
        surfaceContainer = t.surfaceRaised,
        surfaceContainerHigh = t.surfaceRaised,
        surfaceContainerHighest = t.selected,
        inverseSurface = t.text,
        inverseOnSurface = t.surface,
        inversePrimary = t.accent,
        outline = t.borderStrong,
        outlineVariant = t.border,
        error = t.danger,
        onError = t.surfaceRaised,
        errorContainer = t.dangerBg,
        onErrorContainer = t.danger,
        scrim = Color.Black.copy(alpha = 0.5f),
    )
}

/** Bo góc M3 mềm, hiện đại cho thành phần di động (dialog, bottom sheet, menu...). */
val TeleportShapes =
    Shapes(
        extraSmall = RoundedCornerShape(TeleportDimens.MobileRadiusThumb),
        small = RoundedCornerShape(TeleportDimens.MobileRadiusControl),
        medium = RoundedCornerShape(TeleportDimens.MobileRadiusCard),
        large = RoundedCornerShape(TeleportDimens.MobileRadiusBlock),
        extraLarge = RoundedCornerShape(TeleportDimens.MobileRadiusDialog),
    )

/** Bo góc trên cho các ModalBottomSheet hiện đại. */
val TeleportSheetShape =
    RoundedCornerShape(
        topStart = TeleportDimens.MobileRadiusSheet,
        topEnd = TeleportDimens.MobileRadiusSheet,
    )

/** Chế độ tối thực tế từ lựa chọn [themeMode] và chế độ hệ thống [systemDark]. */
fun isDarkFor(
    themeMode: String,
    systemDark: Boolean,
): Boolean =
    when (themeMode) {
        AppSettings.THEME_DARK -> true
        AppSettings.THEME_LIGHT -> false
        else -> systemDark
    }

@Composable
fun TeleportTheme(
    themeMode: String,
    accentColor: String,
    content: @Composable () -> Unit,
) {
    val isDark = isDarkFor(themeMode, isSystemInDarkTheme())
    val tokens = remember(isDark, accentColor) { teleportTokens(isDark, accentColor) }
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
    CompositionLocalProvider(
        LocalTeleportTokens provides tokens,
        LocalContentColor provides tokens.text,
    ) {
        MaterialTheme(
            colorScheme = colorSchemeFor(tokens),
            typography = TeleportTypography,
            shapes = TeleportShapes,
        ) {
            CompositionLocalProvider(LocalContentColor provides tokens.text, content = content)
        }
    }
}

/** Token của theme đang áp, dùng trong composable: `Teleport.tokens.accentStrong`. */
object Teleport {
    val tokens: TeleportTokens
        @Composable get() = LocalTeleportTokens.current
}

private tailrec fun Context.findActivity(): Activity? =
    when (this) {
        is Activity -> this
        is ContextWrapper -> baseContext.findActivity()
        else -> null
    }
