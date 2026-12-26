package io.github.tungkernel.teleport.ui.theme

import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import io.github.tungkernel.teleport.app.AppSettings

/**
 * Màu theo vai trò của một chế độ (sáng hoặc tối), cùng tên và cùng giá trị với `Tokens` của bản máy tính
 * (`src/teleport/ui/theme.py`). Bản máy tính là nguồn duy nhất; `tests/ui/test_android_token_parity.py`
 * so từng mã màu của [NEUTRAL_TOKENS] và [ACCENT_TOKENS] với `_TOKENS`/`_ACCENTS`.
 */
@Immutable
data class TeleportTokens(
    val surface: Color,
    val surfaceRaised: Color,
    val sidebar: Color,
    val selected: Color,
    val border: Color,
    val borderStrong: Color,
    val text: Color,
    val textMuted: Color,
    val accent: Color,
    val accentHover: Color,
    val accentPressed: Color,
    val accentText: Color,
    val accentStrong: Color,
    val accentSubtle: Color,
    val bubbleOut: Color,
    val bubbleIn: Color,
    val track: Color,
    val offline: Color,
    val success: Color,
    val successBg: Color,
    val warning: Color,
    val warningBg: Color,
    val danger: Color,
    val dangerBg: Color,
    val isDark: Boolean,
)

// (sáng, tối) cho từng token trung tính; giữ đúng thứ tự và mã của `_TOKENS` trong theme.py.
internal val NEUTRAL_TOKENS: Map<String, Pair<Long, Long>> =
    linkedMapOf(
        "surface" to (0xFFFAF7F2 to 0xFF1B1A14),
        "surface_raised" to (0xFFFFFFFF to 0xFF26251D),
        "sidebar" to (0xFFF4EFEA to 0xFF15140F),
        "selected" to (0xFFE8E0D5 to 0xFF333127),
        "border" to (0xFFE6DFD5 to 0xFF38362B),
        "border_strong" to (0xFF786958 to 0xFF868173),
        "text" to (0xFF241E1A to 0xFFF2F0E8),
        "text_muted" to (0xFF665B4E to 0xFFBBB6A7),
        "bubble_in" to (0xFFFFFFFF to 0xFF2C2B23),
        "track" to (0xFFE8E0D5 to 0xFF343228),
        "offline" to (0xFF75685B to 0xFF9B9687),
        "success" to (0xFF1B6E4E to 0xFF8AE5C3),
        "success_bg" to (0xFFE5F8F0 to 0xFF1B3027),
        "warning" to (0xFF8A5A00 to 0xFFF4CB80),
        "warning_bg" to (0xFFFBEFD5 to 0xFF352B17),
        "danger" to (0xFFB5384D to 0xFFFDAAB3),
        "danger_bg" to (0xFFFDECEE to 0xFF3A2125),
    )

// Bảy token nhấn (sáng, tối) của từng bộ màu nhấn; giữ đúng thứ tự và mã của `_ACCENTS` trong theme.py.
internal val ACCENT_TOKENS: Map<String, Map<String, Pair<Long, Long>>> =
    linkedMapOf(
        AppSettings.ACCENT_MINT to
            accentSet(
                0xFFBFEBD9 to 0xFF2B5A4A,
                0xFFAEE3CD to 0xFF25503F,
                0xFF9DDBC1 to 0xFF204636,
                0xFF0B5E47 to 0xFFA8EBD0,
                0xFF1E7F61 to 0xFF5CC9A0,
                0xFFD9F2E6 to 0xFF21443A,
            ),
        AppSettings.ACCENT_OCEAN to
            accentSet(
                0xFFC7DFF7 to 0xFF24476A,
                0xFFB5D3F2 to 0xFF1F3E5D,
                0xFFA3C7ED to 0xFF1A3550,
                0xFF0B4F86 to 0xFFADD3F8,
                0xFF1F6FB2 to 0xFF6AAEEB,
                0xFFDDEBF9 to 0xFF1F3A55,
            ),
        AppSettings.ACCENT_VIOLET to
            accentSet(
                0xFFDCD3F5 to 0xFF43356E,
                0xFFCFC3F0 to 0xFF3B2F61,
                0xFFC2B3EB to 0xFF332854,
                0xFF4B2E91 to 0xFFD4C6FA,
                0xFF6A4BC4 to 0xFFA68CF0,
                0xFFEAE4F9 to 0xFF352A55,
            ),
        AppSettings.ACCENT_ROSE to
            accentSet(
                0xFFF6CFD8 to 0xFF6A2A3D,
                0xFFF1BDCA to 0xFF5E2536,
                0xFFECABBC to 0xFF52202F,
                0xFF8A1F43 to 0xFFF9BFCF,
                0xFFB23A62 to 0xFFEE7D9E,
                0xFFFAE1E7 to 0xFF4F2330,
            ),
        AppSettings.ACCENT_AMBER to
            accentSet(
                0xFFF6DFB0 to 0xFF5C4417,
                0xFFF1D398 to 0xFF503B14,
                0xFFECC780 to 0xFF443211,
                0xFF6B4300 to 0xFFF7D490,
                0xFF9A6200 to 0xFFE0A845,
                0xFFFAEBCB to 0xFF45361A,
            ),
        AppSettings.ACCENT_GRAPHITE to
            accentSet(
                0xFFDED8CE to 0xFF4E4A3E,
                0xFFD3CCC0 to 0xFF444036,
                0xFFC8C0B2 to 0xFF3B372E,
                0xFF3A342C to 0xFFEAE2D5,
                0xFF5E564B to 0xFFC6BEA8,
                0xFFECE7DF to 0xFF3B382F,
            ),
    )

/** `bubble_out` = `accent_subtle`, như theme.py. */
private fun accentSet(
    accent: Pair<Long, Long>,
    hover: Pair<Long, Long>,
    pressed: Pair<Long, Long>,
    text: Pair<Long, Long>,
    strong: Pair<Long, Long>,
    subtle: Pair<Long, Long>,
): Map<String, Pair<Long, Long>> =
    linkedMapOf(
        "accent" to accent,
        "accent_hover" to hover,
        "accent_pressed" to pressed,
        "accent_text" to text,
        "accent_strong" to strong,
        "accent_subtle" to subtle,
        "bubble_out" to subtle,
    )

/** Token của chế độ [dark] với màu nhấn [accent]; mã lạ về [AppSettings.DEFAULT_ACCENT]. */
fun teleportTokens(
    dark: Boolean,
    accent: String,
): TeleportTokens {
    val set = ACCENT_TOKENS[accent] ?: ACCENT_TOKENS.getValue(AppSettings.DEFAULT_ACCENT)

    fun pick(pair: Pair<Long, Long>): Color = Color(if (dark) pair.second else pair.first)

    fun n(key: String): Color = pick(NEUTRAL_TOKENS.getValue(key))

    fun a(key: String): Color = pick(set.getValue(key))
    return TeleportTokens(
        surface = n("surface"),
        surfaceRaised = n("surface_raised"),
        sidebar = n("sidebar"),
        selected = n("selected"),
        border = n("border"),
        borderStrong = n("border_strong"),
        text = n("text"),
        textMuted = n("text_muted"),
        accent = a("accent"),
        accentHover = a("accent_hover"),
        accentPressed = a("accent_pressed"),
        accentText = a("accent_text"),
        accentStrong = a("accent_strong"),
        accentSubtle = a("accent_subtle"),
        bubbleOut = a("bubble_out"),
        bubbleIn = n("bubble_in"),
        track = n("track"),
        offline = n("offline"),
        success = n("success"),
        successBg = n("success_bg"),
        warning = n("warning"),
        warningBg = n("warning_bg"),
        danger = n("danger"),
        dangerBg = n("danger_bg"),
        isDark = dark,
    )
}

/** Màu ô chọn của màu nhấn (= `accent_strong` của bộ đó), như `accent_swatch` của bản máy tính. */
fun accentSwatch(
    accent: String,
    dark: Boolean,
): Color = teleportTokens(dark, accent).accentStrong

val LocalTeleportTokens =
    staticCompositionLocalOf { teleportTokens(dark = false, accent = AppSettings.DEFAULT_ACCENT) }
