package io.github.tungkernel.teleport.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.ui.R
import io.github.tungkernel.teleport.ui.theme.Teleport

/**
 * Thanh trên của một trang, như đầu trang “Quay lại · Tìm máy mới” của bản máy tính: nền [background]
 * (mặc định `surface`), gạch chân `border`, nút quay lại tùy chọn, tiêu đề font điểm nhấn, vùng hành động bên phải.
 * Khi [applyStatusBarPadding] = true (mặc định), màu nền tràn sau status bar và nội dung được đệm an toàn.
 */
@Composable
fun PageTopBar(
    title: String,
    modifier: Modifier = Modifier,
    subtitle: String? = null,
    onBack: (() -> Unit)? = null,
    backLabel: String = "",
    background: Color = Color.Unspecified,
    applyStatusBarPadding: Boolean = true,
    leading: (@Composable () -> Unit)? = null,
    actions: @Composable RowScope.() -> Unit = {},
) {
    val t = Teleport.tokens
    Column(
        modifier =
            modifier
                .fillMaxWidth()
                .background(if (background == Color.Unspecified) t.surface else background)
                .then(if (applyStatusBarPadding) Modifier.statusBarsPadding() else Modifier),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().heightIn(min = 60.dp).padding(horizontal = 4.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (onBack != null) {
                IconAction(icon = R.drawable.ic_chevron_left, contentDescription = backLabel, onClick = onBack)
            } else {
                Spacer(Modifier.width(12.dp))
            }
            if (leading != null) {
                leading()
                Spacer(Modifier.width(12.dp))
            }
            val titleStyle =
                if (subtitle == null) {
                    MaterialTheme.typography.titleLarge
                } else {
                    MaterialTheme.typography.titleMedium
                }
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = title,
                    style = titleStyle,
                    color = t.text,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (subtitle != null) {
                    ToneText(
                        text = subtitle,
                        tone = Tone.MUTED,
                        style = MaterialTheme.typography.bodySmall,
                        maxLines = 1,
                    )
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically, content = actions)
            Spacer(Modifier.width(4.dp))
        }
        HorizontalDivider(color = t.border, thickness = 1.dp)
    }
}

/** Khung trống chiều cao cố định, tiện cho khoảng cách dọc trong danh sách. */
@Composable
fun VSpace(height: Int) {
    Box(Modifier.height(height.dp))
}
