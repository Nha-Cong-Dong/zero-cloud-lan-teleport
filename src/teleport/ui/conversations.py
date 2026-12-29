"""Danh sách cuộc trò chuyện ở cột trái cửa sổ chính (spec B2; mvp F2, F4, F5, N12).

Mỗi máy **đã ghép đôi** là một hàng: avatar kèm chấm trạng thái, tên máy (font điểm nhấn), dòng phụ
“trạng thái · hoạt động gần nhất”, giờ ở bên phải. Cuối danh sách là nút “＋ Ghép đôi máy mới” (mở
trang “Tìm máy mới”). Ghép đôi máy mới và nhập IP chỉ ở trang đó (`ui.discover`).

**Model** (`ConversationModel`, một `QSortFilterProxyModel` trên `radar.DeviceListModel` dùng chung
với trang “Tìm máy mới”; sắp động): chỉ giữ hàng có `DeviceView.paired`. Thứ tự theo
`conversation_sort_key`: máy đang truyền → máy trực tuyến (đang kết nối hay mDNS thấy) → còn lại;
trong nhóm, hoạt động gần nhất trước; rồi NFC(tên).casefold(), rồi `device_id`. Hoạt động
(`ui.activity.DeviceActivity`) do `ui.transfers` đẩy vào bằng `set_activity`: khóa sắp đổi →
`invalidate()` (lựa chọn, hàng hiện hành và chỉ mục bền giữ nguyên, Qt phát `layoutChanged`); chỉ chữ
đổi (ví dụ phần trăm nguyên) → `dataChanged` đúng một hàng; không đổi gì → không phát. Nhờ vậy mỗi
nhịp tiến độ chỉ vẽ lại một hàng khi phần trăm nguyên đổi. `clear_activity()` khi host mới.

**Role**: `DEVICE_ROLE`, `DEVICE_ID_ROLE`, `FAILURE_ROLE` (từ nguồn; lỗi là
`DeviceListModel.shown_failure`), `PRESENCE_ROLE` (`widgets.Presence`), `STATUS_ROLE` (chữ dòng
phụ), `TONE_ROLE` (`StatusTone`), `TIME_ROLE` (chữ giờ). `DisplayRole` = `texts.peer_label(tên)` (gõ chữ
nhảy theo tên); `AccessibleTextRole` = “{tên}. {dòng phụ}” (+ “. {giờ}”), tới UIA thành Name;
`AccessibleDescriptionRole` = hệ điều hành bằng chữ, câu lỗi kết nối đầy đủ (`radar.connect_failed_text`),
số lượt khi nhiều hơn một, tới UIA thành Description; `ToolTipRole` = các dòng đó qua
`widgets.safe_tooltip`. Dòng phụ là `status_line` (hàm thuần, bảng ở spec B2 mục 2.4): chữ trạng thái
luôn đứng đầu; không truyền gì thì nối “ · ” + hoạt động gần nhất (`activity_text`) hay hệ điều hành.
Giờ là `time_text` (giờ địa phương: “10:42”, “Hôm qua”, “28/10”, “28/10/2025”), tính lúc vẽ qua seam
module `_wall_now` (đọc lúc gọi). Không có hẹn giờ qua nửa đêm: chữ giờ đổi ở lần vẽ lại kế tiếp.

**Delegate** (`ConversationDelegate`, tự vẽ, màu lấy bằng `theme.tokens_for(option.widget)` lúc vẽ)
- Cao `row_height()` = max(`MIN_ROW_HEIGHT`, lineSpacing(tên) + lineSpacing(CAPTION) + 16) + khe 2 px
  giữa hai hàng (nền chừa 1 px trên, 1 px dưới), tính lại khi font của danh sách đổi.
- Lề trong 8; avatar 40 (`widgets.paint_avatar`, luôn `AvatarKind.DESKTOP`: giao thức không có loại
  máy, hệ điều hành ghi bằng chữ; ngoại tuyến thì chỉ icon mờ, chữ không mờ; vành chấm theo màu nền
  hàng); khoảng 12; tên (font của SECTION cỡ bằng thân, DemiBold, `text`, cắt “…”); giờ (CAPTION,
  `text_muted`, căn phải ngang dòng tên); dòng phụ (CAPTION, cắt “…”): NORMAL `text_muted`, BUSY
  `accent_text`, WARNING/DANGER chữ `text` kèm icon `warning` tô `warning`/`danger` ở đầu dòng.
- Nền: thường trong suốt (thấy `sidebar` của cột); rê chuột trộn 50% `sidebar`/`selected`; hàng được
  chọn `selected`; bo `RADIUS_CARD`. Ô mang nền của một hàng là `_row_cell` (delegate và view dùng
  chung). Trong `_ConversationView` nền của hàng được chọn do **view** vẽ (thanh chọn trượt, spec G3):
  `selection_indicator` (`motion.SlidingRect`, `NORMAL`) trượt tới hàng mới khi người dùng đổi máy
  (`note_selection_changed`, chỉ khi view đang hiện), nhảy thẳng khi sắp lại, thêm/bớt hàng, đổi dạng
  thu gọn, đổi cỡ và lần vẽ đầu (`note_layout_changed`); delegate không tô nền hàng được chọn nữa,
  nhưng vành chấm avatar vẫn theo màu `selected`. Ảnh tĩnh giống hệt khi delegate tô. Tiêu điểm
  (danh sách có tiêu điểm, hàng hiện hành): viền 2 px `theme.focus_ring_color`. Đang kéo file qua
  hàng: viền nét đứt 2 px, màu `accent_strong` khi hàng
  không được chọn và `text` khi hàng đang được chọn (không trùng nền chọn), dòng phụ thay bằng
  “Thả để gửi n file” (`accent_text`); n = số URL file cục bộ, không `stat` file nào (không có tổng
  cỡ trong câu). Hàng **không** được chọn còn sáng lên (spec G5 mục 3.2): phủ `accent_subtle` với alpha
  `g · _DROP_GLOW_MAX` lên nền đang có (trên nền đặc là `blend(nền, accent_subtle, g · MAX)`, trên Mica
  vẫn đúng), vành chấm avatar `blend(vành, accent_subtle, g · MAX)`; g = `drop_glow(index)` mờ dần
  `motion.FAST` khi hàng đích đổi. Hàng được chọn không sáng thêm. Viền, câu và `drop_target()` đổi
  **ngay**, chỉ nền mờ dần. `_DROP_GLOW_MAX = 1.0`: `text`, `accent_text`, `text_muted` ≥ 4,5:1 và
  `warning`, `danger` ≥ 3:1 trên `blend(sidebar, accent_subtle, MAX)` với mọi màu nhấn × sáng/tối
  (thấp nhất ≈ 4,8:1, `text_muted` tối; cặp ở `DROP_GLOW_CONTRAST_PAIRS`).
- Chấm trạng thái chuyển màu (spec G5 mục 3.3): view nhớ presence đã thấy của từng máy
  (`_presence_seen`); máy đổi presence khi view đang hiện (`dataChanged` có `PRESENCE_ROLE` hay không
  kèm role, `rowsInserted`, `layoutChanged` khi proxy sắp lại) → `paint_avatar(previous, progress)` chạy
  `motion.FAST` (`presence_fade(index)`), dạng thu gọn thì vòng BUSY mờ theo. `modelReset` (host mới)
  và `setModel` chỉ ghi lại, không chạy; `rowsRemoved` quên máy đã mất. View ẩn thì mọi mức sáng và
  chuyển màu nhảy thẳng tới cuối. Callback đưa vào `motion` chỉ giữ tham chiếu yếu tới view.
- Dạng thu gọn (`compact`, cột trái chỉ còn avatar): ô bo 48 px quanh avatar mang nền, tiêu điểm, viền
  thả; máy đang truyền thêm vòng 2 px `accent_strong` quanh avatar, có lỗi kết nối thì icon `warning`
  16 px ở góc trên phải (trạng thái không chỉ nói bằng màu, WCAG 1.4.1). Chữ ở tooltip và tên trợ năng.
- Bẫy: icon chỉ có cỡ trong `icons.SIZES` (`warning` chỉ có 20): icon 16 px là pixmap 20 vẽ thu vào ô
  16×16, gọi cỡ 16 sẽ `KeyError`.

**View** (`_ConversationView`, `QListView` objectName `conversationList`): bấm trái một lần chỉ chọn;
bấm đúp phát `row_double_clicked` một lần mỗi sự kiện dblclick; Enter/Return phát `row_entered` (bỏ
phím tự lặp); cả hai thành `ConversationList.open_requested`; phím Menu, Shift+F10, chuột phải phát
`menu_requested`. Tab / Shift+Tab đi qua **từng** hàng rồi mới ra khỏi danh sách (vào bằng Tab tới
hàng đầu, Shift+Tab tới hàng cuối), chỉ dời hàng hiện hành, không đổi máy được chọn (đổi bằng chuột
hay phím mũi tên). Không thanh cuộn riêng: cao cố định đúng `rowCount × row_height() + 2×frameWidth`,
cột trái (`sidebar_scroll`) cuộn cả danh sách lẫn nút “＋”. Kéo thả tự xử lý (model không hỗ trợ
mime): chỉ nhận URL file cục bộ (`send.local_paths`, không chạm đĩa), tô hàng dưới con trỏ mà không
đổi hàng đang chọn; hàng không gửi tới được (`radar.can_receive_files` sai; phòng hờ, vì mọi hàng
đã ghép đôi) thì từ chối thả.
`preview_drop(device_id, n)` đi cùng đường với `dragMoveEvent` (ảnh chụp, test).

**`ConversationList`** (objectName `conversations`): signal `send_files_requested(id, list[Path])`
(thả), `pick_files_requested(id)` (menu “Gửi file…”), `drop_hint_requested(câu)` (thả vào chỗ không
có máy: `radar.drop_hint_text()`), `unpair_requested(id)`, `add_device_requested()`,
`current_changed(id | None)`, `open_requested(id)` (Enter, bấm đúp: chọn máy đó rồi mở cuộc trò
chuyện, `ui.chat` đặt tiêu điểm vào nút “Gửi file”). `device_id_at(row)` và `neighbor_id(step)` (so với
máy được chọn, kẹp hai đầu, không vòng; chưa chọn: `step` > 0 → hàng đầu, < 0 → hàng cuối) cho phím
tắt của cửa sổ (`ui.main_window`); tooltip của “＋” ghi kèm phím Tìm máy mới (`ui.shortcuts`).
**Máy hiện hành = máy được chọn** (`current_device`): giữ qua `modelReset` (nhớ id rồi chọn lại) và qua
lúc sắp lại. **Luôn có một cuộc trò chuyện được chọn khi danh sách có hàng** (spec B3 mục 6): sau
`rowsInserted`, `modelReset`, `layoutChanged` và khi hàng đang chọn bị bỏ, chưa máy nào được chọn thì
chọn hàng hiện hành nếu có, không thì hàng 0 (phát `current_changed`). Tab qua hàng vẫn không đổi máy
được chọn. Không có máy đã ghép đôi thì ẩn danh sách, nút “＋” vẫn hiện. Menu ngữ cảnh mở bằng
`popup()` (không `exec()`), tên trợ năng “Thao tác với {tên}”.

Bẫy dời từ radar cũ: nối `rowsAboutToBeRemoved` **trước** `setModel` (phải thấy lựa chọn trước khi view
dời nó sang hàng kế); `setTabKeyNavigation(False)` (Tab do `focusNextPrevChild` xử lý); không thanh
cuộn ngang; `refresh_drop_target` nối `layoutChanged`, `rowsInserted`, `rowsRemoved`, `modelReset`
**của proxy** (proxy sắp lại bằng `layoutChanged`, không `rowsMoved`), để viền thả luôn là hàng dưới
con trỏ, đúng máy nhận khi thả.

**Chữ của máy khác**: tên qua `texts.peer_label`, tên file qua `texts.file_label`, vẽ bằng `drawText`
(chữ thuần); tooltip chỉ qua `safe_tooltip`. Chữ đặt sẵn ở ngữ cảnh `"Conversations"`, gọi lúc dùng,
dựng lại khi `LanguageChange`.
"""

from __future__ import annotations

import contextlib
import datetime
import math
import time
import unicodedata
from typing import Any

from PySide6.QtCore import (
    QAbstractItemModel,
    QCoreApplication,
    QDate,
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    QSignalBlocker,
    QSortFilterProxyModel,
    Qt,
    QTime,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
)
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from teleport.app.devices import DeviceView
from teleport.app.transfers import Direction, TransferResult, TransferStatus
from teleport.core.links import ConnectResult
from teleport.ui import send, shortcuts, texts, theme
from teleport.ui.activity import EMPTY_ACTIVITY, ActiveTransfer, DeviceActivity, FinishedTransfer
from teleport.ui.conversations_delegate import (
    ConversationDelegate,
    StatusTone,
    _ConversationView,
    _event_urls,
    _has_local_files,
)
from teleport.ui.conversations_delegate import _row_cell as _row_cell
from teleport.ui.radar import (
    DEVICE_ID_ROLE,
    DEVICE_ROLE,
    FAILURE_ROLE,
    DeviceListModel,
    can_receive_files,
    connect_failed_text,
    drop_hint_text,
)
from teleport.ui.widgets import ICON_BUTTON_SIZE, IconButton, Presence, safe_tooltip

__all__ = [
    "DEVICE_ID_ROLE",
    "DEVICE_ROLE",
    "DROP_GLOW_CONTRAST_PAIRS",
    "FAILURE_ROLE",
    "MIN_ROW_HEIGHT",
    "PRESENCE_ROLE",
    "STATUS_ROLE",
    "TIME_ROLE",
    "TONE_ROLE",
    "ConversationDelegate",
    "ConversationList",
    "ConversationModel",
    "StatusTone",
    "activity_text",
    "conversation_sort_key",
    "drop_text",
    "status_line",
    "time_text",
]

# Seam: giờ tường (giây epoch) lúc vẽ chữ giờ; đọc lúc gọi, test vá được.
_wall_now = time.time

PRESENCE_ROLE = Qt.ItemDataRole.UserRole + 20  # widgets.Presence của chấm avatar
STATUS_ROLE = Qt.ItemDataRole.UserRole + 21  # chữ dòng phụ
TONE_ROLE = Qt.ItemDataRole.UserRole + 22  # StatusTone của dòng phụ
TIME_ROLE = Qt.ItemDataRole.UserRole + 23  # chữ giờ (rỗng nếu chưa có hoạt động)
UNREAD_ROLE = Qt.ItemDataRole.UserRole + 24  # số tin nhắn chưa đọc (int)
PINNED_ROLE = Qt.ItemDataRole.UserRole + 25  # máy có được ghim lên đầu không (bool)
NICKNAME_ROLE = Qt.ItemDataRole.UserRole + 26  # biệt danh cục bộ (str | None)

MIN_ROW_HEIGHT = 64  # px, nền của một hàng (chưa tính khe giữa hai hàng)
ROW_GAP = 2  # px, khe giữa hai hàng, nằm trong sizeHint (nền chừa 1 px trên, 1 px dưới)
AVATAR_SIZE = 42  # px
COMPACT_CELL = 48  # px, ô bo quanh avatar ở dạng thu gọn
FILTER_SHOW_THRESHOLD = 5  # chỉ hiện ô lọc khi có từ 5 máy đã ghép đôi trở lên
_PADDING = 10  # px, lề trong của hàng
_AVATAR_GAP = 12  # px, avatar → khối chữ
_TIME_GAP = 8  # px, tên → giờ
_LINE_GAP = 3  # px, dòng tên → dòng phụ
_WARNING_ICON = 16  # px, icon cảnh báo đầu dòng phụ / góc ô thu gọn
_WARNING_SOURCE = 20  # px, cỡ có trong `icons.SIZES` (vẽ thu vào ô 16×16)
_PERCENT_CAP = 99  # chưa xong thì không hiện 100%
_LIST_SPACING = 8  # px, danh sách → nút “＋”
_DROP_GLOW_MAX = 1.0  # mức phủ `accent_subtle` khi kéo file qua hàng (tương phản: docstring module)
# (token chữ/icon, tỉ lệ tối thiểu) trên `blend(sidebar, accent_subtle, _DROP_GLOW_MAX)`.
DROP_GLOW_CONTRAST_PAIRS: tuple[tuple[str, float], ...] = (
    ("text", 4.5),
    ("accent_text", 4.5),
    ("text_muted", 4.5),
    ("warning", 3.0),
    ("danger", 3.0),
)

_Index = QModelIndex | QPersistentModelIndex
_ENTER_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
_PALETTE_EVENTS = (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange)
_REJECTED = frozenset(r for r in TransferResult if r.value.startswith("rejected_"))
_CANCELLED = frozenset(
    {
        TransferResult.CANCELLED_USER,
        TransferResult.CANCELLED_OTHER,
        TransferResult.UNKNOWN_TRANSFER,
        TransferResult.UNPAIRED,
    }
)
_BLOCKING = frozenset(
    {ConnectResult.REJECTED, ConnectResult.IDENTITY_MISMATCH, ConnectResult.VERSION_MISMATCH}
)


# ---- Câu chữ (hàm thuần) ---------------------------------------------------------------------


def _files_text(file_count: int, first_name: str | None) -> str:
    """`{what}` của `activity_text`: tên file khi đúng một file và biết tên, không thì “n file”."""
    if file_count == 1 and first_name is not None:
        return texts.file_label(first_name)
    return QCoreApplication.translate("Conversations", "%n file", None, max(0, file_count))


def activity_text(last: FinishedTransfer) -> str:
    """Hoạt động gần nhất (lượt đã kết thúc), bảng ở spec B2 mục 2.4."""
    t = QCoreApplication.translate
    what = _files_text(last.file_count, last.first_name)
    send_side = last.direction is Direction.SEND
    result = last.result
    if result is TransferResult.DONE:
        template = t("Conversations", "Đã gửi {what}") if send_side else t("Conversations", "Đã nhận {what}")
    elif result in _REJECTED:
        if send_side:
            template = t("Conversations", "Bị từ chối · {what}")
        else:
            template = t("Conversations", "Đã từ chối · {what}")
    elif result in _CANCELLED:
        template = t("Conversations", "Đã hủy · {what}")
    elif send_side:
        template = t("Conversations", "Lỗi khi gửi · {what}")
    else:
        template = t("Conversations", "Lỗi khi nhận · {what}")
    return texts.fill(template, what=what)


def _percent(shown: int, total: int) -> str | None:
    """“62%”, chặn ở 99 tới khi xong; `total` = 0 → None (không hiện phần trăm)."""
    if total <= 0:
        return None
    value = min(_PERCENT_CAP, max(0, shown) * 100 // total)
    return f"{value}%"


def _active_text(view_active: ActiveTransfer) -> str:
    """Chữ của một lượt đang chạy (`activity.ActiveTransfer`)."""
    t = QCoreApplication.translate
    status = view_active.status
    sending = view_active.key.direction is Direction.SEND
    percent = _percent(view_active.shown_bytes, view_active.total_bytes)
    if status is TransferStatus.TRANSFERRING:
        if percent is None:
            return t("Conversations", "Đang gửi") if sending else t("Conversations", "Đang nhận")
        template = (
            t("Conversations", "Đang gửi · {percent}")
            if sending
            else t("Conversations", "Đang nhận · {percent}")
        )
        return texts.fill(template, percent=percent)
    if status is TransferStatus.VERIFYING:
        return t("Conversations", "Đang kiểm tra")
    if status is TransferStatus.RECONNECTING:
        if percent is None:
            return t("Conversations", "Đang nối lại")
        return texts.fill(t("Conversations", "Đang nối lại · {percent}"), percent=percent)
    if status is TransferStatus.PAUSED:
        return t("Conversations", "Đã tạm dừng")
    if status is TransferStatus.WAITING:
        return (
            t("Conversations", "Đang chờ trả lời") if sending else t("Conversations", "Đang chờ bạn trả lời")
        )
    return t("Conversations", "Đang chờ")


def failure_text(failure: ConnectResult) -> str:
    """Chữ ngắn cho lần kết nối thất bại (dùng chung danh sách hội thoại và luồng chat)."""
    t = QCoreApplication.translate
    if failure is ConnectResult.REJECTED:
        return t("Conversations", "Bị từ chối kết nối")
    if failure is ConnectResult.IDENTITY_MISMATCH:
        return t("Conversations", "Danh tính đã đổi")
    if failure is ConnectResult.VERSION_MISMATCH:
        return t("Conversations", "Khác phiên bản")
    return t("Conversations", "Không kết nối được")


def is_online(view: DeviceView) -> bool:
    """Máy đang trực tuyến: có kết nối điều khiển hay mDNS đang thấy (dùng chung với menu khay)."""
    return view.connected or view.online


def status_line(
    view: DeviceView, activity: DeviceActivity, failure: ConnectResult | None
) -> tuple[Presence, StatusTone, str]:
    """(chấm, mức, chữ) của dòng phụ, bảng ở spec B2 mục 2.4. Chữ trạng thái luôn đứng đầu."""
    t = QCoreApplication.translate
    if activity.busy:
        if len(activity.active) == 1:
            text = _active_text(activity.active[0])
        else:
            text = t("Conversations", "Đang truyền %n lượt", None, len(activity.active))
        return Presence.BUSY, StatusTone.BUSY, text
    if failure is not None and failure is not ConnectResult.OK:
        presence = Presence.ONLINE if is_online(view) else Presence.OFFLINE
        tone = StatusTone.DANGER if failure in _BLOCKING else StatusTone.WARNING
        head = failure_text(failure)
    elif is_online(view):
        presence, tone, head = Presence.ONLINE, StatusTone.NORMAL, t("Conversations", "Trực tuyến")
    else:
        presence, tone, head = Presence.OFFLINE, StatusTone.NORMAL, t("Conversations", "Ngoại tuyến")
    if activity.last is not None:
        tail: str | None = activity_text(activity.last)
    else:
        tail = texts.os_label(view.os)
    return presence, tone, f"{head} · {tail}" if tail else head


def time_text(at: float | None, now: float) -> str:
    """Giờ của hoạt động gần nhất (giờ địa phương): cùng ngày “10:42”, hôm trước “Hôm qua”, cùng năm
    “28/10”, khác năm “28/10/2025”; ngày sau hôm nay cũng theo hai dạng ngày. None hay giờ không đổi
    được → chuỗi rỗng."""
    if at is None:
        return ""
    t = QCoreApplication.translate
    try:
        moment = datetime.datetime.fromtimestamp(at)
        today = datetime.datetime.fromtimestamp(now).date()
        day = moment.date()
        if day == today:
            return QTime(moment.hour, moment.minute).toString(t("Conversations", "HH:mm"))
        if day < today and day == today - datetime.timedelta(days=1):
            return t("Conversations", "Hôm qua")
    except (OverflowError, OSError, ValueError):
        return ""
    date = QDate(day.year, day.month, day.day)
    if day.year == today.year:
        return date.toString(t("Conversations", "dd/MM"))
    return date.toString(t("Conversations", "dd/MM/yyyy"))


def drop_text(count: int) -> str:
    """Dòng phụ của hàng đang có file kéo qua."""
    return QCoreApplication.translate("Conversations", "Thả để gửi %n file", None, max(0, count))


def conversation_sort_key(view: DeviceView, activity: DeviceActivity) -> tuple[int, float, str, str]:
    """Đang truyền → trực tuyến → còn lại; trong nhóm hoạt động gần nhất trước; rồi tên, mã máy."""
    group = 0 if activity.busy else (1 if is_online(view) else 2)
    at = activity.at
    return (
        group,
        -(at if at is not None else -math.inf),
        unicodedata.normalize("NFC", view.name or "").casefold(),
        view.device_id,
    )


# ---- Model ---------------------------------------------------------------------------------------


class ConversationModel(QSortFilterProxyModel):
    """Các máy đã ghép đôi, sắp theo `conversation_sort_key` (xem docstring module)."""

    def __init__(
        self, source: DeviceListModel | QObject | None = None, parent: QObject | None = None
    ) -> None:
        if isinstance(source, DeviceListModel):
            super().__init__(parent)
        else:
            super().__init__(source if parent is None else parent)
        self._activity: dict[str, DeviceActivity] = {}
        self._unread: dict[str, int] = {}
        self._pinned: dict[str, bool] = {}
        self._nicknames: dict[str, str] = {}
        self._filter_text = ""
        self.setDynamicSortFilter(True)
        if isinstance(source, DeviceListModel):
            self.setSourceModel(source)

    def setSourceModel(self, model: QAbstractItemModel) -> None:
        super().setSourceModel(model)
        self.sort(0, Qt.SortOrder.AscendingOrder)

    # -- API ------------------------------------------------------------------------------------

    def activity(self, device_id: str) -> DeviceActivity:
        return self._activity.get(device_id, EMPTY_ACTIVITY)

    def set_activity(self, device_id: str, activity: DeviceActivity) -> None:
        """Đặt hoạt động của một máy: khóa sắp đổi → `invalidate()`; chỉ chữ đổi → `dataChanged`."""
        old = self.activity(device_id)
        if old == activity:
            return
        if activity == EMPTY_ACTIVITY:
            self._activity.pop(device_id, None)
        else:
            self._activity[device_id] = activity
        row = self.row_of(device_id)
        if row < 0:
            return
        index = self.index(row, 0)
        view = index.data(DEVICE_ROLE)
        if not isinstance(view, DeviceView):
            return
        if conversation_sort_key(view, old) != conversation_sort_key(view, activity):
            self.invalidate()
            return
        failure = self._failure(index)
        if self._signature(view, old, failure) != self._signature(view, activity, failure):
            self.dataChanged.emit(index, index)

    def clear_activity(self) -> None:
        """Quên mọi hoạt động (host mới)."""
        self._activity.clear()
        self._unread.clear()
        self.invalidate()

    def unread_count(self, device_id: str) -> int:
        return self._unread.get(device_id, 0)

    def increment_unread(self, device_id: str) -> None:
        self._unread[device_id] = self._unread.get(device_id, 0) + 1
        row = self.row_of(device_id)
        if row >= 0:
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx)

    def clear_unread(self, device_id: str) -> None:
        if self._unread.pop(device_id, 0):
            row = self.row_of(device_id)
            if row >= 0:
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx)

    def is_pinned(self, device_id: str) -> bool:
        return bool(self._pinned.get(device_id, False))

    def nickname(self, device_id: str) -> str | None:
        return self._nicknames.get(device_id)

    def set_device_meta(
        self,
        *,
        pinned: dict[str, bool] | None = None,
        nicknames: dict[str, str | None] | None = None,
    ) -> None:
        changed = False
        if pinned is not None:
            norm_p = {k: bool(v) for k, v in pinned.items() if v}
            if norm_p != self._pinned:
                self._pinned = norm_p
                changed = True
        if nicknames is not None:
            norm_n = {k: v for k, v in nicknames.items() if isinstance(v, str) and v.strip()}
            if norm_n != self._nicknames:
                self._nicknames = norm_n
                changed = True
        if changed:
            self.invalidate()
            self.refresh()

    def device(self, device_id: str) -> DeviceView | None:
        """View của máy nếu đang có trong danh sách (đã ghép đôi), không thì None."""
        row = self.row_of(device_id)
        if row < 0:
            return None
        view = self.index(row, 0).data(DEVICE_ROLE)
        return view if isinstance(view, DeviceView) else None

    def row_of(self, device_id: str) -> int:
        """Hàng (của proxy) của máy; -1 nếu không có."""
        for row in range(self.rowCount()):
            if self.index(row, 0).data(DEVICE_ID_ROLE) == device_id:
                return row
        return -1

    def devices(self) -> tuple[DeviceView, ...]:
        """Các máy theo thứ tự hiển thị."""
        views = (self.index(row, 0).data(DEVICE_ROLE) for row in range(self.rowCount()))
        return tuple(view for view in views if isinstance(view, DeviceView))

    def refresh(self) -> None:
        """Vẽ lại mọi hàng (đổi ngôn ngữ)."""
        rows = self.rowCount()
        if rows:
            self.dataChanged.emit(self.index(0, 0), self.index(rows - 1, 0))

    def filter_text(self) -> str:
        return self._filter_text

    def set_filter_text(self, text: str) -> None:
        """Lọc danh sách cuộc trò chuyện theo tên máy hoặc đầu mã định danh."""
        cleaned = text.strip().casefold()
        if cleaned == self._filter_text:
            return
        self._filter_text = cleaned
        self.invalidate()

    def unfiltered_count(self) -> int:
        """Tổng số máy đã ghép đôi trong model nguồn (không tính bộ lọc chữ)."""
        model = self.sourceModel()
        if model is None:
            return 0
        count = 0
        for row in range(model.rowCount()):
            view = model.index(row, 0).data(DEVICE_ROLE)
            if isinstance(view, DeviceView) and view.paired:
                count += 1
        return count

    # -- Qt -------------------------------------------------------------------------------------

    def filterAcceptsRow(self, source_row: int, source_parent: _Index) -> bool:
        model = self.sourceModel()
        if model is None:
            return False
        view = model.index(source_row, 0, source_parent).data(DEVICE_ROLE)
        if not (isinstance(view, DeviceView) and view.paired):
            return False
        if not self._filter_text:
            return True
        label = texts.peer_label(view.name, view.device_id).casefold()
        nick = (self._nicknames.get(view.device_id) or "").casefold()
        return (
            self._filter_text in label
            or (bool(nick) and self._filter_text in nick)
            or self._filter_text in view.device_id.casefold()
        )

    def lessThan(self, source_left: _Index, source_right: _Index) -> bool:
        left, right = source_left.data(DEVICE_ROLE), source_right.data(DEVICE_ROLE)
        if not isinstance(left, DeviceView) or not isinstance(right, DeviceView):
            return False
        left_key = (
            not self._pinned.get(left.device_id, False),
            conversation_sort_key(left, self.activity(left.device_id)),
        )
        right_key = (
            not self._pinned.get(right.device_id, False),
            conversation_sort_key(right, self.activity(right.device_id)),
        )
        return left_key < right_key

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        if role == FAILURE_ROLE:
            return self._failure(index)
        if role in (DEVICE_ROLE, DEVICE_ID_ROLE):
            return super().data(index, role)
        view = super().data(index, DEVICE_ROLE)
        if not isinstance(view, DeviceView):
            return None
        if role == UNREAD_ROLE:
            return self._unread.get(view.device_id, 0)
        if role == PINNED_ROLE:
            return bool(self._pinned.get(view.device_id, False))
        if role == NICKNAME_ROLE:
            return self._nicknames.get(view.device_id)
        nick = self._nicknames.get(view.device_id)
        name = nick if nick else texts.peer_label(view.name, view.device_id)
        if role == Qt.ItemDataRole.DisplayRole:
            return name
        activity = self.activity(view.device_id)
        if role == TIME_ROLE:
            return time_text(activity.at, _wall_now())
        failure = self._failure(index)
        presence, tone, status = status_line(view, activity, failure)
        if role == PRESENCE_ROLE:
            return presence
        if role == TONE_ROLE:
            return tone
        if role == STATUS_ROLE:
            return status
        if role == Qt.ItemDataRole.AccessibleTextRole:
            when = time_text(activity.at, _wall_now())
            return ". ".join(part for part in (name, status, when) if part)
        if role == Qt.ItemDataRole.AccessibleDescriptionRole:
            return "\n".join(self._details(view, activity, failure))
        if role == Qt.ItemDataRole.ToolTipRole:
            when = time_text(activity.at, _wall_now())
            lines = [name, status, *([when] if when else []), *self._details(view, activity, failure)]
            return safe_tooltip("\n".join(lines))
        return None

    def flags(self, index: _Index) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    # -- Bên trong ------------------------------------------------------------------------------

    def _failure(self, index: _Index) -> ConnectResult | None:
        """Lỗi kết nối đang hiện của hàng (`DeviceListModel.shown_failure`).

        Đọc thẳng từ model nguồn: đi qua `QVariant` của proxy, `StrEnum` thành `str` thường."""
        source = self.sourceModel()
        view = super().data(index, DEVICE_ROLE)
        if isinstance(source, DeviceListModel) and isinstance(view, DeviceView):
            return source.shown_failure(view)
        value = super().data(index, FAILURE_ROLE)
        try:
            return None if value is None else ConnectResult(value)
        except ValueError:
            return None

    @staticmethod
    def _signature(
        view: DeviceView, activity: DeviceActivity, failure: ConnectResult | None
    ) -> tuple[Any, ...]:
        """Những gì hàng hiện ra từ hoạt động (đổi thì vẽ lại hàng)."""
        return (status_line(view, activity, failure), activity.at, len(activity.active))

    @staticmethod
    def _details(view: DeviceView, activity: DeviceActivity, failure: ConnectResult | None) -> list[str]:
        """Các dòng của mô tả trợ năng: hệ điều hành, câu lỗi kết nối đầy đủ, số lượt (khi > 1)."""
        lines: list[str] = []
        os_label = texts.os_label(view.os)
        if os_label:
            lines.append(os_label)
        if failure is not None and failure is not ConnectResult.OK:
            lines.append(connect_failed_text(view, failure))
        if len(activity.active) > 1:
            lines.append(
                QCoreApplication.translate("Conversations", "Đang truyền %n lượt", None, len(activity.active))
            )
        return lines


# ---- Delegate ------------------------------------------------------------------------------------


class ConversationList(QWidget):
    """Cột trái: danh sách cuộc trò chuyện và nút “Ghép đôi máy mới” (xem docstring module)."""

    send_files_requested = Signal(str, list)  # device_id, list[Path] (thả)
    pick_files_requested = Signal(str)  # menu “Gửi file…”
    pick_folder_requested = Signal(str)  # menu “Gửi thư mục…”
    send_multi_requested = Signal()  # menu “Gửi tới nhiều máy…”
    open_requested = Signal(str)  # Enter, bấm đúp: mở cuộc trò chuyện (tiêu điểm vào thanh gửi)
    drop_hint_requested = Signal(str)  # thả chỗ không có máy: radar.drop_hint_text()
    unpair_requested = Signal(str)
    pin_toggled = Signal(str, bool)  # device_id, pinned
    nickname_requested = Signal(str)  # device_id
    add_device_requested = Signal()  # “＋ Ghép đôi máy mới”
    current_changed = Signal(object)  # device_id đang chọn (str) hay None; phát khi đổi thật

    def __init__(self, devices: DeviceListModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("conversations")
        self.setAutoFillBackground(False)
        self.setAcceptDrops(True)  # thả vào chỗ trống, nút “＋” → gợi ý
        self._menu: QMenu | None = None
        self._compact = False
        self._current_id: str | None = None
        self._restore_id: str | None = None
        self._restore_selected = False
        self._selected_before_remove: str | None = None

        self.filter_edit = QLineEdit(self)
        self.filter_edit.setObjectName("conversationFilterEdit")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setVisible(False)
        self.filter_edit.textChanged.connect(self._on_filter_changed)

        self.model = ConversationModel(devices, self)
        self.delegate = ConversationDelegate(self)
        self.list_view = _ConversationView(self)
        self.delegate.set_base_font(self.list_view.font())
        # Nối trước `setModel`: phải thấy lựa chọn trước khi view dời nó sang hàng kế tiếp.
        self.model.rowsAboutToBeRemoved.connect(self._remember_removed_selection)
        self.list_view.setModel(self.model)
        self.list_view.setItemDelegate(self.delegate)
        for signal in (
            self.model.layoutChanged,
            self.model.rowsInserted,
            self.model.rowsRemoved,
            self.model.modelReset,
        ):
            signal.connect(self.list_view.refresh_drop_target)
        self.list_view.row_double_clicked.connect(self._on_row_activated)
        self.list_view.row_entered.connect(self._on_row_activated)
        self.list_view.menu_requested.connect(self._on_menu_requested)
        self.list_view.files_dropped.connect(self._on_files_dropped)
        self.list_view.metrics_changed.connect(self._on_metrics_changed)

        self.add_button = IconButton(
            "add",
            QCoreApplication.translate("Conversations", "Ghép đôi máy mới"),
            self,
            shortcut=shortcuts.sequence(shortcuts.Shortcut.DISCOVER),
            show_text=True,
        )
        self.add_button.setObjectName("addDeviceButton")
        self.add_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.add_button.setMinimumHeight(40)
        self.add_button.clicked.connect(self.add_device_requested)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(_LIST_SPACING)
        self._layout.addWidget(self.filter_edit)
        self._layout.addWidget(self.list_view)
        self.filter_empty_box = QWidget(self)
        self.filter_empty_box.setObjectName("conversationsFilterEmpty")
        empty_box_layout = QVBoxLayout(self.filter_empty_box)
        m = theme.SPACING[2]
        empty_box_layout.setContentsMargins(m, m, m, m)
        empty_box_layout.setSpacing(theme.SPACING[1])
        self.filter_empty_label = QLabel(self.filter_empty_box)
        self.filter_empty_label.setObjectName("conversationsFilterEmptyLabel")
        self.filter_empty_label.setTextFormat(Qt.TextFormat.PlainText)
        self.filter_empty_label.setWordWrap(True)
        self.filter_empty_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.filter_clear_button = QPushButton(self.filter_empty_box)
        self.filter_clear_button.setObjectName("conversationsFilterClearButton")
        self.filter_clear_button.clicked.connect(self.filter_edit.clear)
        empty_box_layout.addWidget(self.filter_empty_label)
        empty_box_layout.addWidget(self.filter_clear_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.filter_empty_box.setVisible(False)
        self._layout.addWidget(self.filter_empty_box)
        self._layout.addWidget(self.add_button)
        self._layout.addStretch(1)
        QWidget.setTabOrder(self.filter_edit, self.list_view)
        QWidget.setTabOrder(self.list_view, self.add_button)

        self.model.modelAboutToBeReset.connect(self._remember_current)
        self.model.modelReset.connect(self._restore_current)
        self.model.rowsRemoved.connect(self._keep_selection_after_remove)
        for signal in (
            self.model.modelReset,
            self.model.rowsInserted,
            self.model.rowsRemoved,
            self.model.layoutChanged,
        ):
            signal.connect(self._on_rows_changed)
        selection = self.list_view.selectionModel()
        if selection is not None:
            selection.selectionChanged.connect(self._emit_current)
            selection.selectionChanged.connect(self.list_view.note_selection_changed)
        for signal in (
            self.model.layoutChanged,
            self.model.rowsInserted,
            self.model.rowsRemoved,
            self.model.modelReset,
        ):
            signal.connect(self.list_view.note_layout_changed)

        self.retranslate()
        self._on_rows_changed()

    # ---- API -------------------------------------------------------------------------------------

    @property
    def compact(self) -> bool:
        return self._compact

    @property
    def last_menu(self) -> QMenu | None:
        """Menu ngữ cảnh mở gần nhất (test, trợ năng)."""
        return self._menu

    def first_focus_widget(self) -> QWidget:
        return self.filter_edit if not self.filter_edit.isHidden() else self.list_view

    def last_focus_widget(self) -> QWidget:
        return self.add_button

    def current_device(self) -> DeviceView | None:
        """View mới nhất của máy **được chọn**; không có → None."""
        device_id = self._selected_id()
        return None if device_id is None else self.model.device(device_id)

    def device_id_at(self, row: int) -> str | None:
        """Mã máy ở hàng `row` (thứ tự đang hiện); không có hàng đó → None."""
        if not 0 <= row < self.model.rowCount():
            return None
        value = self.model.index(row, 0).data(DEVICE_ID_ROLE)
        return value if isinstance(value, str) else None

    def neighbor_id(self, step: int) -> str | None:
        """Mã máy cách máy được chọn `step` hàng (âm: lên trên); ra ngoài danh sách → None (không
        vòng). Chưa chọn máy nào: `step` > 0 → hàng đầu, `step` < 0 → hàng cuối, 0 → None."""
        rows = self.model.rowCount()
        selected = self._selected_id()
        current = -1 if selected is None else self.model.row_of(selected)
        if current < 0:
            if step == 0 or rows == 0:
                return None
            return self.device_id_at(0 if step > 0 else rows - 1)
        return self.device_id_at(current + step) if step else selected

    def select_device(self, device_id: str) -> bool:
        """Chọn máy (làm máy hiện hành); không có trong danh sách → False."""
        row = self.model.row_of(device_id)
        if row < 0:
            return False
        self.list_view.setCurrentIndex(self.model.index(row, 0))
        return True

    def context_menu_for(self, device_id: str) -> QMenu | None:
        """Menu của một máy (“Gửi file…”, “Hủy ghép đôi…”); không có máy → None. Menu có cha là danh
        sách; người gọi tự `deleteLater()` khi không dùng nữa."""
        view = self.model.device(device_id)
        if view is None:
            return None
        t = QCoreApplication.translate
        menu = QMenu(self)
        theme.style_menu(menu)
        menu.setAccessibleName(
            texts.fill(
                t("Conversations", "Thao tác với {name}"), name=texts.peer_label(view.name, view.device_id)
            )
        )
        if can_receive_files(view):
            action = QAction(t("Conversations", "Gửi file…"), menu)
            action.triggered.connect(lambda _=False, i=view.device_id: self._request_pick(i))
            menu.addAction(action)
            folder_action = QAction(t("Conversations", "Gửi thư mục…"), menu)
            folder_action.triggered.connect(lambda _=False, i=view.device_id: self._request_pick_folder(i))
            menu.addAction(folder_action)
            multi_action = QAction(t("Conversations", "Gửi tới nhiều máy…"), menu)
            multi_action.triggered.connect(self.send_multi_requested)
            menu.addAction(multi_action)
        if view.paired:
            is_pin = self.model.is_pinned(view.device_id)
            pin_label = t("Conversations", "Bỏ ghim") if is_pin else t("Conversations", "Ghim lên đầu")
            pin_action = QAction(pin_label, menu)
            pin_action.triggered.connect(
                lambda _=False, i=view.device_id, nxt=not is_pin: self.pin_toggled.emit(i, nxt)
            )
            menu.addAction(pin_action)
            nick_action = QAction(t("Conversations", "Đặt biệt danh…"), menu)
            nick_action.triggered.connect(lambda _=False, i=view.device_id: self.nickname_requested.emit(i))
            menu.addAction(nick_action)
            action = QAction(t("Conversations", "Hủy ghép đôi…"), menu)
            action.triggered.connect(lambda _=False, i=view.device_id: self._request_unpair(i))
            menu.addAction(action)
        if not menu.actions():
            menu.deleteLater()
            return None
        return menu

    def drop_files(self, device_id: str | None, urls: list[QUrl]) -> bool:
        """Thả `urls` lên máy `device_id` (None: chỗ trống); True nếu đã phát `send_files_requested`.

        Chỉ lấy URL file cục bộ (không chạm đĩa); không có cái nào → bỏ qua. Chỗ trống hay máy không
        còn trong danh sách → `drop_hint_requested`. Máy không gửi tới được → bỏ qua.
        """
        paths = send.local_paths(urls)
        if not paths:
            return False
        view = None if device_id is None else self.model.device(device_id)
        if view is None:
            self.drop_hint_requested.emit(drop_hint_text())
            return False
        if not can_receive_files(view):
            return False
        self.select_device(view.device_id)
        self.send_files_requested.emit(view.device_id, paths)
        return True

    def set_compact(self, compact: bool) -> None:
        """Dạng thu gọn (cột trái chỉ còn avatar) hay đầy đủ."""
        compact = bool(compact)
        if compact == self._compact:
            return
        self._compact = compact
        self.delegate.compact = compact
        button = self.add_button
        if compact:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setProperty(theme.ICON_BUTTON_TEXT_PROPERTY, False)
            button.style().unpolish(button)
            button.style().polish(button)
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            button.setFixedSize(ICON_BUTTON_SIZE, ICON_BUTTON_SIZE)
            self._layout.setAlignment(button, Qt.AlignmentFlag.AlignHCenter)
        else:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setProperty(theme.ICON_BUTTON_TEXT_PROPERTY, True)
            button.style().unpolish(button)
            button.style().polish(button)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setMinimumWidth(0)
            button.setMaximumWidth(16777215)  # QWIDGETSIZE_MAX
            button.setMinimumHeight(40)
            button.setMaximumHeight(16777215)
            self._layout.setAlignment(button, Qt.AlignmentFlag(0))
        self.list_view.note_layout_changed()
        self.list_view.doItemsLayout()
        self.list_view.viewport().update()
        self._update_filter_visibility()
        self.updateGeometry()

    def retranslate(self) -> None:
        t = QCoreApplication.translate
        search_hint = t("Conversations", "Tìm thiết bị…")
        self.filter_edit.setPlaceholderText(search_hint)
        self.filter_edit.setAccessibleName(search_hint)
        self.list_view.setAccessibleName(t("Conversations", "Máy đã ghép đôi"))
        self.list_view.setAccessibleDescription(
            t(
                "Conversations",
                "Mũi tên để chọn máy, Tab để đi qua từng máy, Enter để mở cuộc trò chuyện, "
                "phím Menu để mở thao tác.",
            )
        )
        self.add_button.set_label(t("Conversations", "Ghép đôi máy mới"))
        self.filter_empty_label.setText(t("Conversations", "Không tìm thấy thiết bị phù hợp."))
        self.filter_clear_button.setText(t("Conversations", "Xóa bộ lọc"))
        self.model.refresh()

    # ---- Kéo thả vào phần còn lại ----------------------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if _has_local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if _has_local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = _event_urls(event)
        if not send.local_paths(urls):
            event.ignore()
            return
        event.acceptProposedAction()
        self.drop_files(None, urls)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()

    # ---- Bên trong -------------------------------------------------------------------------------

    def _selected_id(self) -> str | None:
        selection = self.list_view.selectionModel()
        if selection is None:
            return None
        for index in selection.selectedIndexes():
            device_id = index.data(DEVICE_ID_ROLE)
            if isinstance(device_id, str):
                return device_id
        return None

    def _emit_current(self) -> None:
        device_id = self._selected_id()
        if device_id != self._current_id:
            self._current_id = device_id
            self.current_changed.emit(device_id)

    def _on_filter_changed(self, text: str) -> None:
        self.model.set_filter_text(text)

    def _update_filter_visibility(self) -> None:
        show = not self._compact and self.model.unfiltered_count() >= FILTER_SHOW_THRESHOLD
        if not show and self.filter_edit.text():
            with QSignalBlocker(self.filter_edit):
                self.filter_edit.clear()
            self.model.set_filter_text("")
        self.filter_edit.setVisible(show)

    def _on_rows_changed(self) -> None:
        self._update_filter_visibility()
        rows = self.model.rowCount()
        self.list_view.setVisible(rows > 0)
        filter_empty = (
            rows == 0
            and not self._compact
            and self.model.unfiltered_count() > 0
            and bool(self.filter_edit.text().strip())
        )
        self.filter_empty_box.setVisible(filter_empty)
        # Khi chưa có máy đã ghép đôi nào, màn rỗng trung tâm đã có nút “Tìm máy mới” nổi bật.
        self.add_button.setVisible(self.model.unfiltered_count() > 0)
        self._update_height()
        selection = self.list_view.selectionModel()
        if rows and selection is not None and self._selected_id() is None:
            # Luôn có một cuộc trò chuyện được chọn khi có hàng (spec B3 mục 6): hàng hiện hành nếu có,
            # không thì hàng 0.
            current = self.list_view.currentIndex()
            index = current if current.isValid() else self.model.index(0, 0)
            selection.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self._emit_current()

    def _update_height(self) -> None:
        rows = self.model.rowCount()
        height = rows * self.delegate.row_height() + 2 * self.list_view.frameWidth()
        if self.list_view.height() != height or self.list_view.minimumHeight() != height:
            self.list_view.setFixedHeight(height)

    def _on_metrics_changed(self) -> None:
        self.delegate.set_base_font(self.list_view.font())
        self.list_view.doItemsLayout()
        self._update_height()

    def _remember_current(self) -> None:
        index = self.list_view.currentIndex()
        device_id = index.data(DEVICE_ID_ROLE) if index.isValid() else None
        self._restore_id = device_id if isinstance(device_id, str) else None
        self._restore_selected = self._restore_id is not None and self._selected_id() == self._restore_id

    def _restore_current(self) -> None:
        device_id, self._restore_id = self._restore_id, None
        if device_id is None:
            return
        if self._restore_selected:
            self.select_device(device_id)
            return
        row = self.model.row_of(device_id)
        selection = self.list_view.selectionModel()
        if row >= 0 and selection is not None:
            selection.setCurrentIndex(self.model.index(row, 0), QItemSelectionModel.SelectionFlag.NoUpdate)

    def _remember_removed_selection(self) -> None:
        self._selected_before_remove = self._selected_id()

    def _keep_selection_after_remove(self) -> None:
        # Bỏ một hàng mà máy đang chọn vẫn còn: giữ đúng máy đó (Qt có thể dời lựa chọn sang hàng kế).
        # Hàng đang chọn bị bỏ: `_on_rows_changed` chọn hàng hiện hành hay hàng 0.
        device_id, self._selected_before_remove = self._selected_before_remove, None
        if device_id is not None and self.model.row_of(device_id) >= 0 and self._selected_id() != device_id:
            self.select_device(device_id)

    def _device_at(self, index: QModelIndex) -> DeviceView | None:
        device_id = index.data(DEVICE_ID_ROLE) if index.isValid() else None
        return self.model.device(device_id) if isinstance(device_id, str) else None

    def _on_row_activated(self, index: QModelIndex) -> None:
        view = self._device_at(index)
        if view is not None:
            self.select_device(view.device_id)
            self.open_requested.emit(view.device_id)

    def _on_menu_requested(self, index: QModelIndex, global_pos: QPoint) -> None:
        device_id = index.data(DEVICE_ID_ROLE) if index.isValid() else None
        if not isinstance(device_id, str):
            return
        menu = self.context_menu_for(device_id)
        if menu is None:
            return
        old, self._menu = self._menu, menu
        if old is not None:
            with contextlib.suppress(RuntimeError):  # menu cũ có thể đã bị Qt hủy
                old.close()
                old.deleteLater()
        menu.popup(global_pos)

    def _on_files_dropped(self, index: QModelIndex, urls: list[QUrl]) -> None:
        device_id = index.data(DEVICE_ID_ROLE) if index.isValid() else None
        self.drop_files(device_id if isinstance(device_id, str) else None, urls)

    def _emit_if_receivable(self, device_id: str, signal: Any) -> bool:
        view = self.model.device(device_id)
        if view is not None and can_receive_files(view):
            signal.emit(device_id)
            return True
        return False

    def _request_pick(self, device_id: str) -> bool:
        """Phát `pick_files_requested` nếu máy vẫn còn trong danh sách và gửi tới được."""
        return self._emit_if_receivable(device_id, self.pick_files_requested)

    def _request_pick_folder(self, device_id: str) -> bool:
        """Phát `pick_folder_requested` nếu máy vẫn còn trong danh sách và gửi tới được."""
        return self._emit_if_receivable(device_id, self.pick_folder_requested)

    def _request_unpair(self, device_id: str) -> None:
        view = self.model.device(device_id)
        if view is not None and view.paired:
            self.unpair_requested.emit(device_id)
