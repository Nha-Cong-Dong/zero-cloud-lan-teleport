package io.github.tungkernel.teleport.ui.components

import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens

private val ControlShape = RoundedCornerShape(TeleportDimens.MobileRadiusPill)
private val ButtonPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp)
private val ButtonMinHeight = 44.dp
private const val DISABLED_ALPHA = 0.5f

/**
 * Nút chính như bản máy tính: nền `accent` nhạt, chữ `accent_text`, viền 2 dp `accent_strong`, bo `RADIUS_CONTROL`;
 * nhấn đổi nền `accent_pressed`.
 */
@Composable
fun PrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    @DrawableRes icon: Int? = null,
) {
    val t = Teleport.tokens
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    Button(
        onClick = onClick,
        modifier = modifier.defaultMinSize(minHeight = ButtonMinHeight),
        enabled = enabled,
        shape = ControlShape,
        border = BorderStroke(TeleportDimens.PrimaryBorder, if (enabled) t.accentStrong else t.border),
        colors =
            ButtonDefaults.buttonColors(
                containerColor = if (pressed) t.accentPressed else t.accent,
                contentColor = t.accentText,
                disabledContainerColor = t.surfaceRaised,
                disabledContentColor = t.textMuted.copy(alpha = DISABLED_ALPHA),
            ),
        contentPadding = ButtonPadding,
        interactionSource = interaction,
    ) {
        ButtonContent(text, icon)
    }
}

/** Nút phụ: nền `surface_raised`, viền 1 dp `border_strong`, chữ `text`. */
@Composable
fun SecondaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    @DrawableRes icon: Int? = null,
) {
    val t = Teleport.tokens
    OutlinedButton(
        onClick = onClick,
        modifier = modifier.defaultMinSize(minHeight = ButtonMinHeight),
        enabled = enabled,
        shape = ControlShape,
        border = BorderStroke(TeleportDimens.Hairline, if (enabled) t.borderStrong else t.border),
        colors =
            ButtonDefaults.outlinedButtonColors(
                containerColor = t.surfaceRaised,
                contentColor = t.text,
                disabledContentColor = t.textMuted.copy(alpha = DISABLED_ALPHA),
            ),
        contentPadding = ButtonPadding,
    ) {
        ButtonContent(text, icon)
    }
}

/** Nút chữ (không nền): mặc định màu `accent_text`; [danger] dùng `danger` cho hành động phá hủy. */
@Composable
fun QuietButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    danger: Boolean = false,
    enabled: Boolean = true,
    @DrawableRes icon: Int? = null,
) {
    val t = Teleport.tokens
    TextButton(
        onClick = onClick,
        modifier = modifier.defaultMinSize(minHeight = ButtonMinHeight),
        enabled = enabled,
        shape = ControlShape,
        colors = ButtonDefaults.textButtonColors(contentColor = if (danger) t.danger else t.accentText),
        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
    ) {
        ButtonContent(text, icon)
    }
}

@Composable
private fun RowScope.ButtonContent(
    text: String,
    @DrawableRes icon: Int?,
) {
    if (icon != null) {
        Icon(painter = painterResource(icon), contentDescription = null, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(8.dp))
    }
    Text(text = text, maxLines = 1, overflow = TextOverflow.Ellipsis)
}

/**
 * Nút biểu tượng tròn 40 dp (vùng chạm 48 dp); [outlined] có viền `border` như nút tròn ở khung thông tin máy
 * của bản máy tính.
 */
@Composable
fun IconAction(
    @DrawableRes icon: Int,
    contentDescription: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    outlined: Boolean = false,
    tint: Color = Color.Unspecified,
) {
    val t = Teleport.tokens
    val color = if (tint == Color.Unspecified) t.text else tint
    if (outlined) {
        Surface(
            onClick = onClick,
            enabled = enabled,
            modifier = modifier.size(TeleportDimens.AvatarSmall),
            shape = CircleShape,
            color = t.surfaceRaised,
            contentColor = color,
            border = BorderStroke(TeleportDimens.Hairline, t.border),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = androidx.compose.foundation.layout.Arrangement.Center,
            ) {
                Icon(
                    painter = painterResource(icon),
                    contentDescription = contentDescription,
                    modifier = Modifier.size(20.dp),
                )
            }
        }
    } else {
        IconButton(
            onClick = onClick,
            enabled = enabled,
            modifier = modifier,
            colors =
                IconButtonDefaults.iconButtonColors(
                    contentColor = color,
                    disabledContentColor = t.textMuted.copy(alpha = DISABLED_ALPHA),
                ),
        ) {
            Icon(
                painter = painterResource(icon),
                contentDescription = contentDescription,
                modifier = Modifier.size(22.dp),
            )
        }
    }
}
