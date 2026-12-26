package io.github.tungkernel.teleport.ui.components

import androidx.annotation.DrawableRes
import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.Measurable
import androidx.compose.ui.layout.MeasureResult
import androidx.compose.ui.layout.MeasureScope
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.theme.Teleport
import io.github.tungkernel.teleport.ui.theme.TeleportDimens
import java.util.Locale

/** Thẻ nổi như `QFrame[surface=card]`: nền `surface_raised`, viền `border`, bo `RADIUS_CARD`. */
@Composable
fun RaisedCard(
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    borderColor: Color = Color.Unspecified,
    borderWidth: Dp = TeleportDimens.Hairline,
    containerColor: Color = Color.Unspecified,
    content: @Composable ColumnScope.() -> Unit,
) {
    val t = Teleport.tokens
    val shape = RoundedCornerShape(TeleportDimens.MobileRadiusCard)
    val border = BorderStroke(borderWidth, if (borderColor == Color.Unspecified) t.border else borderColor)
    val color = if (containerColor == Color.Unspecified) t.surfaceRaised else containerColor
    if (onClick != null) {
        Surface(
            onClick = onClick,
            modifier = modifier,
            shape = shape,
            color = color,
            contentColor = t.text,
            border = border,
        ) {
            Column(content = content)
        }
    } else {
        Surface(modifier = modifier, shape = shape, color = color, contentColor = t.text, border = border) {
            Column(content = content)
        }
    }
}

/** Dòng cài đặt dạng thẻ như bản máy tính: tiêu đề + mô tả `text_muted` + điều khiển bên phải, [below] nằm dưới. */
@Composable
fun SettingRow(
    title: String,
    modifier: Modifier = Modifier,
    description: String? = null,
    trailing: (@Composable () -> Unit)? = null,
    below: (@Composable ColumnScope.() -> Unit)? = null,
) {
    RaisedCard(modifier = modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(text = title, style = MaterialTheme.typography.titleSmall)
                    if (!description.isNullOrBlank()) {
                        Spacer(Modifier.height(2.dp))
                        ToneText(text = description, tone = Tone.MUTED, style = MaterialTheme.typography.bodySmall)
                    }
                }
                if (trailing != null) {
                    Spacer(Modifier.width(12.dp))
                    trailing()
                }
            }
            if (below != null) {
                Spacer(Modifier.height(12.dp))
                below()
            }
        }
    }
}

/** Công tắc M3 đồng bộ màu nhấn; giữ `stateDescription` cho trình đọc màn hình mà không lặp chữ Bật/Tắt. */
@Composable
fun LabeledSwitch(
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    onLabel: String,
    offLabel: String,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
) {
    val t = Teleport.tokens
    val stateText = if (checked) onLabel else offLabel
    Box(
        modifier =
            modifier
                .heightIn(min = TeleportDimens.TouchTarget)
                .semantics { stateDescription = stateText }
                .toggleable(value = checked, enabled = enabled, role = Role.Switch, onValueChange = onCheckedChange),
        contentAlignment = Alignment.Center,
    ) {
        Switch(
            checked = checked,
            onCheckedChange = null,
            enabled = enabled,
            colors =
                SwitchDefaults.colors(
                    checkedThumbColor = if (t.isDark) t.surface else t.surfaceRaised,
                    checkedTrackColor = t.accentStrong,
                    checkedBorderColor = t.accentStrong,
                    uncheckedThumbColor = if (t.isDark) t.text else t.borderStrong,
                    uncheckedTrackColor = t.track,
                    uncheckedBorderColor = t.borderStrong,
                ),
        )
    }
}

/**
 * Khối chọn như `SegmentedControl` của bản máy tính: khung viền `border_strong`, mục chọn nền `accent`
 * viền 2 dp `accent_strong`, chữ `accent_text`. Tự chia chiều rộng theo nội dung để không cắt chữ ở màn 360 dp,
 * và gập 2 hàng gọn khi nhãn dài hoặc cỡ chữ hệ thống lớn.
 */
@Composable
fun <T> SegmentedControl(
    options: List<Pair<T, String>>,
    selected: T,
    onSelect: (T) -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    val outer = RoundedCornerShape(TeleportDimens.MobileRadiusCard)
    val gapDp = 4.dp
    Layout(
        modifier =
            modifier
                .clip(outer)
                .border(TeleportDimens.Hairline, t.borderStrong, outer)
                .background(t.surfaceRaised)
                .padding(4.dp)
                .selectableGroup(),
        content = {
            for ((value, label) in options) {
                SegmentChip(label = label, isSelected = value == selected, onClick = { onSelect(value) })
            }
        },
    ) { measurables, constraints ->
        measureSegmented(measurables, constraints, gapDp.roundToPx())
    }
}

@Composable
private fun SegmentChip(
    label: String,
    isSelected: Boolean,
    onClick: () -> Unit,
) {
    val t = Teleport.tokens
    val bg by animateColorAsState(if (isSelected) t.accent else Color.Transparent, label = "segment")
    val inner = RoundedCornerShape(TeleportDimens.MobileRadiusInner)
    Box(
        modifier =
            Modifier
                .heightIn(min = 40.dp)
                .clip(inner)
                .background(bg)
                .border(
                    TeleportDimens.PrimaryBorder,
                    if (isSelected) t.accentStrong else Color.Transparent,
                    inner,
                )
                .selectable(selected = isSelected, role = Role.RadioButton, onClick = onClick)
                .padding(horizontal = 6.dp, vertical = 6.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (isSelected) t.accentText else t.text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.Center,
        )
    }
}

internal fun MeasureScope.measureSegmented(
    measurables: List<Measurable>,
    constraints: Constraints,
    gap: Int,
): MeasureResult {
    if (measurables.isEmpty() || (constraints.hasBoundedWidth && constraints.maxWidth == 0)) {
        return layout(0, 0) {}
    }
    val hasBoundedW = constraints.hasBoundedWidth
    val maxW = if (hasBoundedW) constraints.maxWidth else Int.MAX_VALUE
    val naturals = measurables.map { it.maxIntrinsicWidth(Constraints.Infinity).coerceAtLeast(1) }
    val totalNatural = naturals.sum() + gap * (measurables.size - 1)
    return if (!hasBoundedW || measurables.size <= 2 || totalNatural <= maxW) {
        measureSingleRow(measurables, naturals, totalNatural, constraints, maxW, gap)
    } else {
        measureTwoColumnGrid(measurables, constraints, maxW, gap)
    }
}

private fun MeasureScope.measureSingleRow(
    measurables: List<Measurable>,
    naturals: List<Int>,
    totalNatural: Int,
    constraints: Constraints,
    maxW: Int,
    gap: Int,
): MeasureResult {
    val count = measurables.size
    val widths =
        if (!constraints.hasBoundedWidth) {
            naturals
        } else {
            val totalAvail = (maxW - gap * (count - 1)).coerceAtLeast(count)
            val slack = (totalAvail - naturals.sum()).coerceAtLeast(0)
            val extraPer = slack / count
            val rem = slack % count
            naturals.mapIndexed { idx, w ->
                val raw =
                    if (totalNatural <= maxW) {
                        w + extraPer + if (idx < rem) 1 else 0
                    } else {
                        totalAvail / count + if (idx < totalAvail % count) 1 else 0
                    }
                raw.coerceAtLeast(1)
            }
        }
    val maxH = if (constraints.hasBoundedHeight) constraints.maxHeight.coerceAtLeast(1) else Constraints.Infinity
    val intrinsicH = measurables.mapIndexed { idx, m -> m.maxIntrinsicHeight(widths[idx]) }.max().coerceAtLeast(1)
    val minH = intrinsicH.coerceAtMost(maxH)
    val placeables =
        measurables.mapIndexed { idx, m ->
            val w = widths[idx]
            m.measure(Constraints(minWidth = w, maxWidth = w, minHeight = minH, maxHeight = maxH))
        }
    val rowH = placeables.maxOf { it.height }
    val layoutW = if (constraints.hasBoundedWidth) maxW else widths.sum() + gap * (count - 1)
    return layout(layoutW, rowH) {
        var x = 0
        for (p in placeables) {
            p.placeRelative(x, (rowH - p.height) / 2)
            x += p.width + gap
        }
    }
}

private fun MeasureScope.measureTwoColumnGrid(
    measurables: List<Measurable>,
    constraints: Constraints,
    maxW: Int,
    gap: Int,
): MeasureResult {
    val cols = 2
    val rows = (measurables.size + cols - 1) / cols
    val cellW = ((maxW - gap * (cols - 1)) / cols).coerceAtLeast(1)
    val widths =
        measurables.indices.map { idx ->
            if (idx == measurables.lastIndex && measurables.size % cols == 1) maxW else cellW
        }
    val maxCellH =
        if (constraints.hasBoundedHeight) {
            ((constraints.maxHeight - gap * (rows - 1)) / rows).coerceAtLeast(1)
        } else {
            Constraints.Infinity
        }
    val intrinsicH = measurables.mapIndexed { idx, m -> m.maxIntrinsicHeight(widths[idx]) }.max().coerceAtLeast(1)
    val minH = intrinsicH.coerceAtMost(maxCellH)
    val placeables =
        measurables.mapIndexed { idx, m ->
            val w = widths[idx]
            m.measure(Constraints(minWidth = w, maxWidth = w, minHeight = minH, maxHeight = maxCellH))
        }
    val rowH = placeables.maxOf { it.height }
    val totalH = rowH * rows + gap * (rows - 1)
    return layout(maxW, totalH) {
        placeables.forEachIndexed { idx, p ->
            val r = idx / cols
            val c = idx % cols
            p.placeRelative(c * (cellW + gap), r * (rowH + gap) + (rowH - p.height) / 2)
        }
    }
}

/** Tông chữ như `QLabel[tone=...]` của bản máy tính. */
enum class Tone { NORMAL, MUTED, SUCCESS, WARNING, DANGER, ACCENT }

@Composable
fun toneColor(tone: Tone): Color {
    val t = Teleport.tokens
    return when (tone) {
        Tone.NORMAL -> t.text
        Tone.MUTED -> t.textMuted
        Tone.SUCCESS -> t.success
        Tone.WARNING -> t.warning
        Tone.DANGER -> t.danger
        Tone.ACCENT -> t.accentText
    }
}

@Composable
fun ToneText(
    text: String,
    tone: Tone,
    modifier: Modifier = Modifier,
    style: androidx.compose.ui.text.TextStyle = MaterialTheme.typography.bodyMedium,
    fontWeight: FontWeight? = null,
    maxLines: Int = Int.MAX_VALUE,
    textAlign: TextAlign? = null,
) {
    Text(
        text = text,
        modifier = modifier,
        style = style,
        color = toneColor(tone),
        fontWeight = fontWeight,
        maxLines = maxLines,
        overflow = TextOverflow.Ellipsis,
        textAlign = textAlign,
    )
}

/** Chọn biểu tượng thiết bị theo hệ điều hành: điện thoại Android, laptop macOS, máy tính Windows/Linux. */
@DrawableRes
fun deviceIconForOs(os: String?): Int =
    when (os?.lowercase(Locale.ROOT)) {
        "android", "ios" -> R.drawable.ic_phone
        "macos" -> R.drawable.ic_laptop
        else -> R.drawable.ic_desktop
    }

/**
 * Avatar máy: vòng tròn viền `border`, biểu tượng theo hệ điều hành [os]; [highlighted] (thẻ “Máy này”) nền `accent`.
 * [online] khác null thì có chấm trạng thái `success`/`offline` góc dưới phải.
 */
@Composable
fun DeviceAvatar(
    modifier: Modifier = Modifier,
    os: String? = null,
    online: Boolean? = null,
    size: Dp = TeleportDimens.AvatarSmall,
    highlighted: Boolean = false,
    dimmed: Boolean = false,
) {
    val t = Teleport.tokens
    val alpha = if (dimmed) 0.55f else 1f
    Box(modifier = modifier.size(size)) {
        Box(
            modifier =
                Modifier
                    .fillMaxSize()
                    .background(if (highlighted) t.accent else t.surfaceRaised, CircleShape)
                    .border(TeleportDimens.Hairline, if (highlighted) t.accent else t.border, CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(deviceIconForOs(os)),
                contentDescription = null,
                tint = (if (highlighted) t.accentText else t.text).copy(alpha = alpha),
                modifier = Modifier.size(size * 0.48f),
            )
        }
        if (online != null) {
            val dot = size * 0.26f
            Box(
                modifier =
                    Modifier
                        .align(Alignment.BottomEnd)
                        .size(dot)
                        .clip(CircleShape)
                        .background(t.surface)
                        .padding(2.dp)
                        .clip(CircleShape)
                        .background(if (online) t.success else t.offline),
            )
        }
    }
}

/** Chip viền tròn kèm biểu tượng, như “Kết nối mã hóa an toàn” của bản máy tính. */
@Composable
fun StatusChip(
    text: String,
    @DrawableRes icon: Int,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    Row(
        modifier =
            modifier
                .clip(CircleShape)
                .border(TeleportDimens.Hairline, t.border, CircleShape)
                .background(t.surfaceRaised)
                .padding(horizontal = 12.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            painter = painterResource(icon),
            contentDescription = null,
            tint = t.textMuted,
            modifier = Modifier.size(16.dp),
        )
        Spacer(Modifier.width(6.dp))
        Text(text = text, style = MaterialTheme.typography.bodySmall, color = t.textMuted)
    }
}

/** Dải thông báo có tông (nền `warning_bg` / `danger_bg` / `accent_subtle`). */
@Composable
fun NoticeBanner(
    text: String,
    tone: Tone,
    modifier: Modifier = Modifier,
    @DrawableRes icon: Int? = null,
    action: (@Composable () -> Unit)? = null,
) {
    val t = Teleport.tokens
    val bg =
        when (tone) {
            Tone.WARNING -> t.warningBg
            Tone.DANGER -> t.dangerBg
            Tone.SUCCESS -> t.successBg
            else -> t.accentSubtle
        }
    Row(
        modifier =
            modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(TeleportDimens.MobileRadiusCard))
                .background(bg)
                .padding(horizontal = 14.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon != null) {
            Icon(
                painter = painterResource(icon),
                contentDescription = null,
                tint = toneColor(tone),
                modifier = Modifier.size(18.dp),
            )
            Spacer(Modifier.width(10.dp))
        }
        ToneText(text = text, tone = if (tone == Tone.ACCENT) Tone.NORMAL else tone, modifier = Modifier.weight(1f))
        if (action != null) {
            Spacer(Modifier.width(8.dp))
            action()
        }
    }
}

/** Trạng thái trống căn giữa: biểu tượng, tiêu đề (font điểm nhấn), mô tả. */
@Composable
fun EmptyState(
    title: String,
    body: String,
    modifier: Modifier = Modifier,
    @DrawableRes icon: Int = R.drawable.ic_desktop,
    action: (@Composable () -> Unit)? = null,
) {
    val t = Teleport.tokens
    Column(
        modifier = modifier.fillMaxWidth().padding(32.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            modifier = Modifier.size(64.dp).clip(CircleShape).background(t.accentSubtle),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(icon),
                contentDescription = null,
                tint = t.accentText,
                modifier = Modifier.size(30.dp),
            )
        }
        Spacer(Modifier.height(16.dp))
        Text(
            text = title,
            style = MaterialTheme.typography.titleMedium,
            color = t.text,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(6.dp))
        ToneText(text = body, tone = Tone.MUTED, textAlign = TextAlign.Center)
        if (action != null) {
            Spacer(Modifier.height(20.dp))
            action()
        }
    }
}

/** Hàng ô màu nhấn: 6 ô tròn đều `1:1` tự co theo bề rộng màn hình (không bóp méo trên màn 360 dp). */
@Composable
fun AccentSwatches(
    accents: List<Pair<String, String>>,
    selected: String,
    swatchColor: (String) -> Color,
    onSelect: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val t = Teleport.tokens
    if (accents.isEmpty()) return
    BoxWithConstraints(modifier = modifier.fillMaxWidth()) {
        val minGap = 6.dp
        val computed = (maxWidth - minGap * (accents.size - 1)) / accents.size
        val swatchSize = computed.coerceIn(36.dp, TeleportDimens.TouchTarget)
        Row(
            modifier = Modifier.fillMaxWidth().selectableGroup(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            for ((id, label) in accents) {
                val isSelected = id == selected
                Box(
                    modifier =
                        Modifier
                            .size(swatchSize)
                            .aspectRatio(1f)
                            .clip(CircleShape)
                            .border(2.dp, if (isSelected) t.text else Color.Transparent, CircleShape)
                            .padding(4.dp)
                            .clip(CircleShape)
                            .background(swatchColor(id))
                            .selectable(selected = isSelected, role = Role.RadioButton, onClick = { onSelect(id) })
                            .semantics { contentDescription = label },
                    contentAlignment = Alignment.Center,
                ) {
                    if (isSelected) {
                        Icon(
                            painter = painterResource(R.drawable.ic_checkmark),
                            contentDescription = null,
                            tint = t.surfaceRaised,
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
            }
        }
    }
}

/** Tiêu đề mục nhỏ (SECTION) phía trên một nhóm thẻ. */
@Composable
fun SectionHeader(
    text: String,
    modifier: Modifier = Modifier,
) {
    Text(
        text = text,
        style = MaterialTheme.typography.titleMedium,
        color = Teleport.tokens.text,
        modifier = modifier.padding(top = 8.dp, bottom = 4.dp),
    )
}

/** Dòng hành động trong danh sách (biểu tượng + chữ), như các dòng trong khung thông tin máy. */
@Composable
fun ActionRow(
    text: String,
    @DrawableRes icon: Int,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    danger: Boolean = false,
    enabled: Boolean = true,
) {
    val color = toneColor(if (danger) Tone.DANGER else Tone.NORMAL)
    Row(
        modifier =
            modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(TeleportDimens.MobileRadiusControl))
                .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
                .heightIn(min = TeleportDimens.TouchTarget)
                .padding(horizontal = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(painter = painterResource(icon), contentDescription = null, tint = color, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(12.dp))
        Text(text = text, color = color, style = MaterialTheme.typography.bodyMedium)
    }
}
