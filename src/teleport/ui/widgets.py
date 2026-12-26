"""Thành phần dùng chung của giao diện (spec A3): nút icon, badge trạng thái, avatar, bong bóng chat,
thanh thông báo, màn rỗng, đầu trang, công tắc bật/tắt và hàng cài đặt (spec D2), nhóm chọn một
(spec D6) và `safe_tooltip`.

Chỉ có những gì các màn dùng tới. Không có `Card` (đã có `QFrame[surface="card"]` của `ui/theme.py`).

**Quy ước chung**
- Chữ của widget là `Qt.PlainText`; tooltip dựng từ chữ của bên gọi luôn qua `safe_tooltip`. Chữ của
  máy khác do bên gọi đưa qua `texts.peer_label` / `texts.file_label` trước; widget không lọc thêm
  nhưng không bao giờ hiện dạng rich text.
- Chữ đặt sẵn trong widget đi qua `QCoreApplication.translate("Widgets", …)` gọi lúc dùng (viết
  nguyên lời gọi để `pyside6-lupdate` trích được). Mỗi widget có `retranslate()`, gọi khi nhận
  `LanguageChange`.
- **Màu**: nền bong bóng, avatar, chấm, `InfoBar`, vòng tròn của `EmptyState` và đường kẻ của
  `PageHeader` tự vẽ bằng `QPainter`, màu lấy từ `theme.tokens_for(self)` lúc vẽ (không thêm luật
  stylesheet cho `QFrame`/`QWidget` chung, và `bubble_path`/`paint_avatar` dùng lại được trong
  delegate). Viền, chữ, tiêu điểm của `IconButton` dùng luật `QToolButton[iconButton="true"]` của
  `theme.stylesheet`; nền hover/ấn tự vẽ để chuyển dần (dưới). Màu chữ dùng `QLabel[tone=…]` có sẵn.
  Không widget nào gọi `setPalette`.
- **Chuyển động** (spec G2, `ui/motion.py`): `IconButton` đổi nền hover/ấn, `ToggleSwitch` trượt núm,
  `SegmentedControl` trượt khối chọn; chấm của `DeviceAvatar` và `StatusBadge` chuyển màu mờ dần (spec
  G5). Tắt hiệu ứng hay chế độ tức thì: nhảy thẳng. Trạng thái
  (`isChecked()`, chữ “Bật/Tắt”, `value()`, tiêu điểm, trạng thái trợ năng) đổi **ngay**, chỉ phần vẽ
  chạy theo; rảnh thì không hoạt ảnh nào chạy (mvp N3).
- **Đổi sáng/tối**: widget tự vẽ bắt `PaletteChange` và `ApplicationPaletteChange`, tô lại icon (dựng
  lại pixmap qua `ui/icons.py`) và gọi `update()`.

**Token theo thành phần**
- `IconButton`: icon 20 px màu `text`, chế độ Disabled `text_muted`; cỡ `ICON_BUTTON_SIZE` (vùng chạm
  ≥ 24 px, WCAG 2.5.8). `accessibleName` = nhãn, tooltip = nhãn (kèm phím tắt nếu có). Hover/ấn: như
  `buttons.AnimatedButton` (`buttons.ButtonLevels`, `hover_level()` / `press_level()`),
  `QStyleOptionToolButton` bỏ cờ hover/ấn, nền vẽ **trước** `CC_ToolButton`: chữ nhật bo
  `RADIUS_CONTROL` phủ cả nút, màu `blend(selected trong suốt, selected, h)` rồi `blend(…, border, p)`
  (đích bằng màu `:hover` / `:pressed` của QSS). Không có trạng thái đang chạy, không lún. Áp cho mọi
  `IconButton`.
- `StatusBadge`: chấm 8 px + chữ CAPTION đậm. SUCCESS chấm `success`, chữ `tone=success`; BUSY chấm
  `accent_strong`, chữ `tone=accent` (`accent_text`); WARNING `warning` / `tone=warning`; MUTED vòng
  rỗng 2 px `offline`, chữ `tone=muted`. Trạng thái luôn có chữ (mvp N12); chữ rỗng thì ẩn badge.
  Đổi tone khi badge đang hiện: chữ và tên trợ năng đổi ngay, chấm mờ chéo từ kiểu cũ sang kiểu mới
  (`motion.FAST`, `dot_progress()` ∈ [0, 1]); xong thì vẽ đúng đường tĩnh.
- `paint_avatar` / `DeviceAvatar`: hình tròn nền `surface_raised`, viền 1 px `border`, icon
  `text_muted`; máy này (`emphasis`) nền `accent`, icon `accent_text`. Ngoại tuyến thì icon mờ
  (opacity 0,6). Chấm góc dưới phải có vành 2 px màu nền phía sau (`ring`): ONLINE `success`, BUSY
  `accent_strong`, OFFLINE vòng 2 px `offline` ruột màu `ring`, NONE không chấm. Chấm lệch ra ngoài
  hình tròn 1 px khi `rect` còn chỗ; `DeviceAvatar` cỡ đúng bằng đường kính nên chấm nằm sát góc.
  Chấm không mang thông tin một mình: bên gọi đưa trạng thái vào tên của hàng/khối.
  **Chuyển màu chấm** (spec G5 mục 3.3): `paint_avatar(..., previous, progress)` nội suy mô hình
  `_dot_style` (màu ruột, độ “rỗng” của OFFLINE, alpha cả chấm kể cả vành; NONE mượn màu bên kia với
  alpha 0) và độ mờ icon; `previous` None, trùng `presence` hay `progress ≥ 1` thì vẽ đúng hình tĩnh
  (trùng từng điểm ảnh). Chỉ đổi màu, không đổi hình hay cỡ. `DeviceAvatar.set_presence(p, animate=True)`
  chạy `motion.FAST` khi giá trị đổi và avatar đang hiện (đổi tiếp giữa chừng: chạy lại từ đích cũ,
  có thể giật nhẹ ≤ 120 ms, chấp nhận), còn lại nhảy thẳng; `presence_progress()`. Callback đưa vào
  `motion` chỉ giữ tham chiếu yếu tới widget.
- `ChatBubble`: nền `bubble_out` (gửi đi, không viền) / `bubble_in` (nhận vào, viền 1 px `border`);
  ATTENTION viền 2 px `accent_strong`, DANGER viền 2 px `danger`. Hình theo `bubble_path`: bo
  `RADIUS_BUBBLE`, góc dưới phía người gửi bo `RADIUS_BUBBLE_TAIL`. `BubbleRow` đặt bong bóng sát
  phải (OUT) hay sát trái (IN), rộng tối đa `BUBBLE_MAX_RATIO` bề ngang hàng. Móc vẽ chuyển động
  `motion_paint()` (mặc định `(None, 0.0)`, lớp con ở `ui.chat_bubbles` ghi đè): màu phủ lên nền
  (viền vẽ lại trên), và độ dày thêm của viền nhấn vẽ thành vòng thứ hai thụt vào trong.
- `InfoBar`: nền/viền và icon theo mức: INFO `accent_subtle`/`accent_strong`, SUCCESS
  `success_bg`/`success`, WARNING `warning_bg`/`warning`, ERROR `danger_bg`/`danger`; chữ `text`;
  bo `RADIUS_CARD`. Nút hành động nằm ở hàng dưới, thẳng cột chữ (luật PR-1). `accessibleName` bắt
  đầu bằng tên mức (“Lỗi: …”), nên mức không chỉ nói bằng màu; `show_message` gửi sự kiện trợ năng
  Alert (cố gắng tốt nhất: có HĐH không chuyển tới trình đọc màn hình). Chữ là `texts.Text`: đổi
  ngôn ngữ thì câu dựng bằng hàm được dịch lại, câu là chuỗi dịch sẵn bị ẩn (trừ khi bên gọi đã hiện
  lại nó bằng ngôn ngữ mới trước khi thanh nhận `LanguageChange`). Mở/đóng theo chiều cao
  (`motion.HeightAnimator`, `NORMAL`; cha không hiện hay thanh là cửa sổ cấp cao thì tức thì; spec G3).
  Trạng thái logic là `is_open`, đổi ngay khi gọi (bên ngoài đọc `is_open`, không đọc `isHidden()`:
  lúc đang thu về thanh vẫn hiện). Đóng (`clear()`, nút ✕) mà tiêu điểm đang trong thanh thì tiêu điểm
  sang widget kế tiếp trong chuỗi Tab của cùng cửa sổ (hiện, bật, nhận Tab), không có thì bỏ tiêu
  điểm; rồi mới thu về; ✕ phát `dismissed` sau cùng.
- `EmptyState`: vòng tròn 56 px nền `accent_subtle`, icon `accent_text`; icon có cảnh
  (`illustrations.scene_for_icon`) thì thay vòng tròn bằng `illustration` (`illustrations.Illustration`,
  trang trí, cùng cột, cùng khoảng cách tới tiêu đề); tiêu đề SECTION (font điểm nhấn), mô tả
  `tone=muted`, nút chính (`buttons.AnimatedButton`, `primary=True`). Khối rộng tối đa 360 px, căn giữa.
- `PageHeader`: nút “Quay lại” (có chữ, tooltip kèm phím BACK của `ui.shortcuts`), tiêu đề SECTION,
  đường kẻ dưới 1 px `border`. Phím Esc do cửa sổ chính bắt (`main_window`), không nằm ở đây.
- `ToggleSwitch` (spec D2 mục 1.5): `QAbstractButton` checkable, `StrongFocus`, rãnh 40×20 tự vẽ và chữ
  “Bật”/“Tắt” bên phải (trạng thái không chỉ nói bằng màu hay vị trí núm, mvp N12). Tắt: nền
  `surface_raised`, viền 1 px `border_strong`, núm `text_muted`. Bật: nền `accent_strong`, núm
  `surface_raised`. Tiêu điểm: vòng 2 px `theme.focus_ring_color` quanh rãnh. Tắt hẳn (disabled): rãnh
  và núm mờ 0,5, chữ màu chữ bị tắt của bảng màu. Space (của `QAbstractButton`) và Enter đảo trạng
  thái. Núm trượt (`knob_position()` ∈ [0, 1], `motion.NORMAL`): `checkStateSet` (gọi trong mọi
  `setChecked`, kể cả khi đang chặn signal) chạy hoạt ảnh khi công tắc đang hiện và không chặn signal,
  còn lại nhảy thẳng; giữa chừng nền rãnh `blend(surface_raised, accent_strong, k)`, viền
  `border_strong` mờ dần theo `1 − k`, núm `blend(text_muted, surface_raised, k)`; hai đầu đúng hình
  tĩnh. Chữ “Bật/Tắt” và trạng thái đổi ngay; vòng tiêu điểm tĩnh. `border_strong` (viền khi tắt)
  và `accent_strong` (nền khi bật) ≥ 3:1 với `surface` ở cả hai chế độ (`TOGGLE_CONTRAST_PAIRS`). Tên
  và mô tả trợ năng do bên gọi đặt (nhãn và gợi ý của hàng); trạng thái bật/tắt tới trình đọc màn hình
  qua trạng thái “checked” của nút.
- `SettingsRow` (spec D2; dùng ở `ui/settings.py` và `ui/appearance.py`): `QFrame[surface="raised"]`,
  nhãn đậm vừa, gợi ý `tone=muted` xuống dòng, các dòng phụ (`add_line`), control bên phải; hàng hẹp
  tới mức cột chữ còn dưới `LABEL_MIN_WIDTH` thì control xuống hàng dưới (cửa sổ nhỏ nhất không cuộn
  ngang). Control mang tên trợ năng = nhãn hàng và mô tả = gợi ý, trừ khi control có property
  `keepAccessible` (bên gọi tự đặt tên cho từng phần).
- `RovingGroup` (spec D6, mvp N12): nhóm nút chọn một kiểu nút radio. Tab chỉ dừng ở nút đang chọn
  (nút khác `ClickFocus`; chưa nút nào chọn thì nút đầu nhận Tab); mũi tên trái/phải (lên/xuống) đi
  tới nút kế và chọn luôn (`click()`, nên bên dùng nhận `clicked` như khi bấm chuột), Home/End tới
  đầu/cuối, vòng quanh hai đầu; bố cục phải-sang-trái thì đảo trái/phải.
- `SegmentedControl` (spec D6 mục 2.5): khung `QFrame[segmented="true"]` (nền `surface_raised`, viền
  1 px `border_strong`, bo `RADIUS_CONTROL`) chứa các `QRadioButton` mang `segment="first|middle|last"`
  trong một `RovingGroup`. Luật `theme.stylesheet`: nút chưa chọn nền trong suốt (lộ `surface_raised`),
  chữ `text`, hover nền `selected`; đã chọn chữ `accent_text` trên **khối chọn** do khung vẽ trong
  `paintEvent` (nút con vẽ đè): nền `accent`, viền 2 px `accent_strong`, bo `RADIUS_CONTROL − 2`; khung
  tắt thì nền `selected`, viền `border`. Rect đích là `geometry()` của nút đang chọn, đọc lúc vẽ
  (`indicator_rect()`). Đổi lựa chọn khi đang hiện: khối trượt từ rect đang vẽ tới đích
  (`motion.NORMAL`), nút mới chọn mang `SEGMENT_SLIDING_PROPERTY` (chữ `text`) tới khi trượt xong, bị
  thay, ẩn hay nhảy thẳng; chưa hiện hay tắt hiệu ứng: nhảy thẳng. `value()`, `checked_button()`, tiêu
  điểm và `value_selected` không chờ khối;
  tiêu điểm viền `focus_ring_color` và chữ gạch chân (như nút chính: ở chế độ tối viền tiêu điểm chỉ
  khác viền nhấn ≈ 1,7:1); ô tròn của radio rộng 0. Viền 2 px luôn có (trong suốt khi thường) nên nút
  không đổi cỡ. Lựa chọn đọc được bằng nền và chữ, không chỉ bằng màu viền; trình đọc màn hình đọc vai
  trò radio và trạng thái “checked”. `value_selected` chỉ phát khi người dùng chọn giá trị khác giá
  trị đang có; `set_value` không phát. Cặp tương phản phải đạt với mọi màu nhấn × sáng/tối:
  `SEGMENT_CONTRAST_PAIRS`.
"""

from __future__ import annotations

from PySide6.QtGui import QAccessible as QAccessible

from teleport.ui.widgets_base import (
    _BADGE_DOT as _BADGE_DOT,
)
from teleport.ui.widgets_base import (
    _EMPTY_BADGE as _EMPTY_BADGE,
)
from teleport.ui.widgets_base import (
    _EMPTY_MAX_WIDTH as _EMPTY_MAX_WIDTH,
)
from teleport.ui.widgets_base import (
    _ICON_SIZE as _ICON_SIZE,
)
from teleport.ui.widgets_base import (
    _OFFLINE_ICON_OPACITY as _OFFLINE_ICON_OPACITY,
)
from teleport.ui.widgets_base import (
    _PALETTE_EVENTS as _PALETTE_EVENTS,
)
from teleport.ui.widgets_base import (
    _TEXT_FLAGS as _TEXT_FLAGS,
)
from teleport.ui.widgets_base import (
    BUBBLE_MAX_RATIO as BUBBLE_MAX_RATIO,
)
from teleport.ui.widgets_base import (
    ICON_BUTTON_SIZE as ICON_BUTTON_SIZE,
)
from teleport.ui.widgets_base import (
    _check_label as _check_label,
)
from teleport.ui.widgets_base import (
    _demibold as _demibold,
)
from teleport.ui.widgets_base import (
    _plain_label as _plain_label,
)
from teleport.ui.widgets_base import (
    _repolish as _repolish,
)
from teleport.ui.widgets_base import (
    _set_shown as _set_shown,
)
from teleport.ui.widgets_base import (
    _unit as _unit,
)
from teleport.ui.widgets_base import (
    _weak as _weak,
)
from teleport.ui.widgets_base import (
    safe_tooltip as safe_tooltip,
)
from teleport.ui.widgets_controls import (
    _NEXT_KEYS as _NEXT_KEYS,
)
from teleport.ui.widgets_controls import (
    _PLAIN_KEYS as _PLAIN_KEYS,
)
from teleport.ui.widgets_controls import (
    _PREV_KEYS as _PREV_KEYS,
)
from teleport.ui.widgets_controls import (
    _TOGGLE_DISABLED_OPACITY as _TOGGLE_DISABLED_OPACITY,
)
from teleport.ui.widgets_controls import (
    _TOGGLE_KNOB_MARGIN as _TOGGLE_KNOB_MARGIN,
)
from teleport.ui.widgets_controls import (
    _TOGGLE_RING as _TOGGLE_RING,
)
from teleport.ui.widgets_controls import (
    _TOGGLE_TEXT_GAP as _TOGGLE_TEXT_GAP,
)
from teleport.ui.widgets_controls import (
    LABEL_MIN_WIDTH as LABEL_MIN_WIDTH,
)
from teleport.ui.widgets_controls import (
    SEGMENT_CONTRAST_PAIRS as SEGMENT_CONTRAST_PAIRS,
)
from teleport.ui.widgets_controls import (
    TOGGLE_CONTRAST_PAIRS as TOGGLE_CONTRAST_PAIRS,
)
from teleport.ui.widgets_controls import (
    TOGGLE_TRACK as TOGGLE_TRACK,
)
from teleport.ui.widgets_controls import (
    ChatInputEdit as ChatInputEdit,
)
from teleport.ui.widgets_controls import (
    RovingGroup as RovingGroup,
)
from teleport.ui.widgets_controls import (
    SegmentedControl as SegmentedControl,
)
from teleport.ui.widgets_controls import (
    SettingsRow as SettingsRow,
)
from teleport.ui.widgets_controls import (
    ToggleSwitch as ToggleSwitch,
)
from teleport.ui.widgets_controls import (
    _row_label as _row_label,
)
from teleport.ui.widgets_controls import (
    toggle_state_text as toggle_state_text,
)
from teleport.ui.widgets_display import (
    _BADGE_LABEL_TONE as _BADGE_LABEL_TONE,
)
from teleport.ui.widgets_display import (
    _RING_TOKENS as _RING_TOKENS,
)
from teleport.ui.widgets_display import (
    AvatarKind as AvatarKind,
)
from teleport.ui.widgets_display import (
    BadgeTone as BadgeTone,
)
from teleport.ui.widgets_display import (
    BubbleEmphasis as BubbleEmphasis,
)
from teleport.ui.widgets_display import (
    BubbleRow as BubbleRow,
)
from teleport.ui.widgets_display import (
    ChatBubble as ChatBubble,
)
from teleport.ui.widgets_display import (
    DeviceAvatar as DeviceAvatar,
)
from teleport.ui.widgets_display import (
    Direction as Direction,
)
from teleport.ui.widgets_display import (
    IconButton as IconButton,
)
from teleport.ui.widgets_display import (
    Presence as Presence,
)
from teleport.ui.widgets_display import (
    StatusBadge as StatusBadge,
)
from teleport.ui.widgets_display import (
    _BadgeDot as _BadgeDot,
)
from teleport.ui.widgets_display import (
    _dot_style as _dot_style,
)
from teleport.ui.widgets_display import (
    _icon_opacity as _icon_opacity,
)
from teleport.ui.widgets_display import (
    _paint_avatar_fading as _paint_avatar_fading,
)
from teleport.ui.widgets_display import (
    avatar_kind_for_os as avatar_kind_for_os,
)
from teleport.ui.widgets_display import (
    bubble_path as bubble_path,
)
from teleport.ui.widgets_display import (
    paint_avatar as paint_avatar,
)
from teleport.ui.widgets_feedback import (
    _AUTO_DISMISS_RESUME_MS as _AUTO_DISMISS_RESUME_MS,
)
from teleport.ui.widgets_feedback import (
    _INFO_ICONS as _INFO_ICONS,
)
from teleport.ui.widgets_feedback import (
    AUTO_DISMISS_ACTION_MIN_MS as AUTO_DISMISS_ACTION_MIN_MS,
)
from teleport.ui.widgets_feedback import (
    AUTO_DISMISS_ERROR_MS as AUTO_DISMISS_ERROR_MS,
)
from teleport.ui.widgets_feedback import (
    AUTO_DISMISS_INFO_MS as AUTO_DISMISS_INFO_MS,
)
from teleport.ui.widgets_feedback import (
    AUTO_DISMISS_SUCCESS_MS as AUTO_DISMISS_SUCCESS_MS,
)
from teleport.ui.widgets_feedback import (
    AUTO_DISMISS_WARNING_MS as AUTO_DISMISS_WARNING_MS,
)
from teleport.ui.widgets_feedback import (
    EmptyState as EmptyState,
)
from teleport.ui.widgets_feedback import (
    InfoBar as InfoBar,
)
from teleport.ui.widgets_feedback import (
    InfoLevel as InfoLevel,
)
from teleport.ui.widgets_feedback import (
    PageHeader as PageHeader,
)
from teleport.ui.widgets_feedback import (
    _auto_dismiss_enabled as _auto_dismiss_enabled,
)
from teleport.ui.widgets_feedback import (
    _IconBadge as _IconBadge,
)
from teleport.ui.widgets_feedback import (
    _info_colors as _info_colors,
)
from teleport.ui.widgets_feedback import (
    _level_name as _level_name,
)
from teleport.ui.widgets_feedback import (
    _resolve_auto_dismiss_ms as _resolve_auto_dismiss_ms,
)
from teleport.ui.widgets_feedback import (
    auto_dismiss_enabled as auto_dismiss_enabled,
)
from teleport.ui.widgets_feedback import (
    set_auto_dismiss_enabled as set_auto_dismiss_enabled,
)
from teleport.ui.widgets_feedback import (
    style_confirm_box as style_confirm_box,
)
