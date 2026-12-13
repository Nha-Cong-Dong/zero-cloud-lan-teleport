@file:OptIn(ExperimentalTextApi::class)

package io.github.tungkernel.teleport.ui.theme

import androidx.compose.material3.Typography
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import io.github.tungkernel.teleport.ui.R

/**
 * Thang chữ theo `font_for` của bản máy tính: TITLE (thân +8 px, đậm) và SECTION (thân +4 px, Medium) dùng font
 * điểm nhấn Bricolage Grotesque (bản variable, SIL OFL 1.1); BODY là font hệ thống, tối thiểu ≈ 15 px như
 * `BASE_MIN_POINT_SIZE`; CAPTION nhỏ hơn thân 1 px.
 */
val BricolageFamily =
    FontFamily(
        Font(
            R.font.bricolage_grotesque,
            weight = FontWeight.Medium,
            variationSettings = FontVariation.Settings(FontVariation.weight(FontWeight.Medium.weight)),
        ),
        Font(
            R.font.bricolage_grotesque,
            weight = FontWeight.SemiBold,
            variationSettings = FontVariation.Settings(FontVariation.weight(FontWeight.SemiBold.weight)),
        ),
        Font(
            R.font.bricolage_grotesque,
            weight = FontWeight.Bold,
            variationSettings = FontVariation.Settings(FontVariation.weight(FontWeight.Bold.weight)),
        ),
    )

private const val BODY_SP = 15
private const val CAPTION_SP = 14
private const val SECTION_SP = 19
private const val TITLE_SP = 23

/** Chữ lớn nhất (mã ghép đôi) gấp `_CODE_FONT_SCALE` = 2,6 lần chữ thân, như `pairing.py`. */
const val CODE_FONT_SCALE = 2.6f

private val Body = TextStyle(fontFamily = FontFamily.Default, fontSize = BODY_SP.sp, lineHeight = 21.sp)
private val Caption = Body.copy(fontSize = CAPTION_SP.sp, lineHeight = 19.sp)
private val Section =
    TextStyle(
        fontFamily = BricolageFamily,
        fontWeight = FontWeight.Medium,
        fontSize = SECTION_SP.sp,
        lineHeight = 25.sp,
    )
private val Title =
    TextStyle(fontFamily = BricolageFamily, fontWeight = FontWeight.Bold, fontSize = TITLE_SP.sp, lineHeight = 29.sp)

val TeleportTypography =
    Typography(
        headlineLarge = Title.copy(fontSize = 28.sp, lineHeight = 34.sp),
        headlineMedium = Title,
        headlineSmall = Title,
        titleLarge = Title,
        titleMedium = Section,
        titleSmall = Body.copy(fontWeight = FontWeight.SemiBold),
        bodyLarge = Body,
        bodyMedium = Body,
        bodySmall = Caption,
        labelLarge = Body.copy(fontWeight = FontWeight.Medium),
        labelMedium = Caption.copy(fontWeight = FontWeight.Medium),
        labelSmall = Caption.copy(fontSize = 12.sp, lineHeight = 16.sp),
    )
