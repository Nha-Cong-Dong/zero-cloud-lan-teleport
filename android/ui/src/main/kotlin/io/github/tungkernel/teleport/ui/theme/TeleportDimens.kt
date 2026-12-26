package io.github.tungkernel.teleport.ui.theme

import androidx.compose.ui.unit.dp

/**
 * Khoảng cách và bo góc, cùng giá trị với `SPACING` và `RADIUS_*` của bản máy tính (`src/teleport/ui/theme.py`);
 * `tests/ui/test_android_token_parity.py` so khớp.
 */
object TeleportDimens {
    // SPACING = (4, 8, 12, 16, 24, 32)
    val SpaceXs = 4.dp
    val SpaceS = 8.dp
    val SpaceM = 12.dp
    val SpaceL = 16.dp
    val SpaceXl = 24.dp
    val SpaceXxl = 32.dp

    // RADIUS_CONTROL, RADIUS_CARD, RADIUS_BLOCK, RADIUS_BUBBLE, RADIUS_BUBBLE_TAIL = 10, 12, 16, 18, 6
    // Giữ nguyên 5 hằng số chuẩn máy tính để kiểm tra đối chiếu token (`test_android_design_parity.py`).
    val RadiusControl = 10.dp
    val RadiusCard = 12.dp
    val RadiusBlock = 16.dp
    val RadiusBubble = 18.dp
    val RadiusBubbleTail = 6.dp

    // Bo góc mềm, hiện đại riêng cho giao diện cảm ứng di động.
    val MobileRadiusThumb = 12.dp
    val MobileRadiusControl = 14.dp
    val MobileRadiusInner = 16.dp
    val MobileRadiusCard = 20.dp
    val MobileRadiusBubble = 20.dp
    val MobileRadiusBubbleTail = 8.dp
    val MobileRadiusBlock = 22.dp
    val MobileRadiusDialog = 26.dp
    val MobileRadiusSheet = 28.dp
    val MobileRadiusPill = 999.dp

    // PRIMARY_BORDER_WIDTH = 2
    val PrimaryBorder = 2.dp
    val Hairline = 1.dp

    /** Vùng chạm tối thiểu trên màn cảm ứng. */
    val TouchTarget = 48.dp
    val AvatarSmall = 40.dp
    val AvatarLarge = 56.dp
    val ProgressHeight = 4.dp
}
