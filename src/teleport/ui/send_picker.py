"""Hộp “Gửi n file tới…” khi gửi từ File Explorer (đợt F, mục F5, mở rộng mvp F4; N9, N12).

Lệnh `send` của kênh `ui.ipc` (Gửi tới › ZCL Teleport, hay `teleport-gui --send …`) chỉ **điền sẵn**
hộp này. Teleport không bao giờ tự gửi: chỉ nút “Gửi” (bật khi đã chọn máy và đã qua hạn chờ) mới
dẫn tới `TransfersController.request_send`, qua `ui.app` (đường gửi của “Gửi file…” ở khay).

**`SendPickerController`** (`GuiApp.send_picker`, cha là `GuiApp`):
- Yêu cầu đầu thắng, không chồng hộp: đang có hộp mở hay yêu cầu chờ thì `request` bỏ yêu cầu mới
  (trả False). Có hộp thì hộp được đưa lên trước, hiện `busy_notice` ở thanh thông báo của hộp và
  tính lại hạn chờ của nút Gửi. Danh sách file của hộp đang mở không bao giờ đổi.
- Chưa sẵn sàng (màn lần chạy đầu, đang khởi động, lỗi): giữ đúng một yêu cầu (`pending`);
  `set_ready(True)` (do `ui.app` gọi sau ảnh chụp `devices()` đầu tiên của host hiện tại) mở hộp cho
  yêu cầu đó, `discard_pending()` bỏ nó không báo. `set_ready(False)` đóng hộp đang mở.
- `close_all()` đóng hộp và bỏ yêu cầu chờ; gọi lặp không sao.
- Phát `send_confirmed(device_id, tuple[Path, ...])` khi người dùng bấm Gửi (hộp đã đóng), và
  `discover_requested()` khi bấm “Tìm máy mới” ở trạng thái rỗng (hộp đã đóng).

**`SendPickerDialog`** (objectName `sendPickerDialog`, cha là cửa sổ chính, mở bằng `open()`, không
`WA_DeleteOnClose`: controller `deleteLater` khi hộp đóng). Từ trên xuống: tiêu đề `picker_title(n)`
(cũng là `windowTitle` và tên trợ năng); “File sẽ gửi” và danh sách file `sendPickerFiles` (chỉ đọc,
không chọn được; mỗi hàng tên `texts.file_label`, dòng phụ là thư mục cha qua `send.printable`,
tooltip đường dẫn đầy đủ qua `widgets.safe_tooltip`, tên trợ năng `file_row_accessible`; cao tối đa
`FILES_MAX_ROWS` hàng rồi cuộn); “Gửi tới máy” và danh sách máy `sendPickerDevices` (các máy đã ghép
đôi của `ConversationModel`, theo thứ tự của nó, cập nhật sống; tên qua `texts.peer_label`, dòng phụ
trực tuyến/ngoại tuyến bằng chữ; **không chọn sẵn**, kể cả khi chỉ có một máy; máy đang chọn biến
mất thì bỏ chọn); câu cảnh báo `warning_text`; thanh thông báo `sendPickerNotice`; nút “Hủy”
(`sendPickerCancel`) và “Gửi” (`sendPickerSend`, nút mặc định, nút chính tô màu nhấn). Không có máy
đã ghép đôi: thay danh sách bằng `empty_text` và nút “Tìm máy mới” (`sendPickerDiscover`); có máy tới
thì đổi lại ngay và đặt lại tiêu điểm.

**Nút Gửi** chỉ bật khi có máy được chọn **và** hộp đã active ít nhất `SEND_ARM_MS` ms (seam cấp
module `_arm_ms`, đọc lúc dựng hộp): hạn tính từ lần đầu hộp thực sự active (`WindowActivate`), nên
một cú bấm hay phím Enter đang dở lúc hộp bật lên không gửi nhầm. Mỗi lần hộp bị đưa lên lại vì yêu
cầu bận (`show_busy`) thì tắt Gửi và tính hạn lại; `show_busy` chạy tối đa một lần mỗi
`BUSY_REPEAT_MS` (đồng hồ: seam `_clock`, đọc lúc gọi), yêu cầu bận khác trong khoảng đó bị bỏ im
lặng, để tiến trình khác không bật hộp lên liên tục. Máy đang chọn đổi chỗ trong danh sách (máy
khác lên/xuống mạng) thì cũng tắt Gửi và tính hạn lại: hàng dưới con trỏ có thể đã là máy khác.

**Bàn phím trên danh sách máy** (`_DeviceList`): chưa có máy nào được chọn mà nhấn Up/Down/Home/End/
PgUp/PgDn hay Enter thì chỉ chọn hàng hiện hành (hàng đầu khi chưa có) và nuốt phím, không gửi (một
máy: Down chọn được máy đó). Đã chọn rồi thì phím mũi tên như thường; Enter bị Qt cho qua nên `QDialog`
bấm nút mặc định (gửi đúng một lần khi Gửi đang bật); Enter tự lặp (giữ phím) bị nuốt. Bấm đúp /
`activated` chỉ chọn (không nối `activated` vào gì). Enter trên “Hủy” là Hủy. Hủy, Esc, nút đóng:
không phát gì.

**Không I/O trước khi bấm Gửi**: hộp không `stat` file, không dùng `QFileIconProvider` hay API nào
chạm đường dẫn (UNC tới máy không tồn tại không gây truy cập mạng). File có tồn tại không do
`transfers.send` kiểm sau khi bấm Gửi, như kéo thả.

**Bàn phím, trình đọc màn hình (N12)**: tiêu điểm đầu ở danh sách máy (hay “Tìm máy mới”); Tab:
file → máy → (“Tìm máy mới”) → Hủy → Gửi. Mô tả trợ năng của hộp là câu cảnh báo, kèm câu của thanh
thông báo khi có (thanh tự gửi sự kiện Alert). Trạng thái máy luôn bằng chữ, không chỉ bằng màu.
Mọi chữ là chữ thuần (`Qt.PlainText`, `drawText`).

Câu chữ ở ngữ cảnh `"SendPicker"`, gọi lúc dùng; đổi ngôn ngữ thì dịch lại cả hộp.
"""

from __future__ import annotations

import functools
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeyEvent, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from teleport.ui import motion, send, texts, theme
from teleport.ui.conversations import ConversationModel, is_online
from teleport.ui.main_window import MainWindow
from teleport.ui.widgets import (
    AvatarKind,
    InfoBar,
    InfoLevel,
    Presence,
    avatar_kind_for_os,
    paint_avatar,
    safe_tooltip,
)

SEND_ARM_MS = 500  # ms hộp phải active trước khi nút Gửi bật
FILES_MAX_ROWS = 6  # danh sách file cao tối đa từng này hàng, quá thì cuộn
FILES_PREVIEW_LIMIT = 200  # chỉ dựng tối đa từng này mục trong danh sách xem trước để mở hộp tức thì
DEVICES_MIN_ROWS = 3  # danh sách máy cao ít nhất từng này hàng
DIALOG_MAX_WIDTH = 560  # px

BUSY_REPEAT_MS = 2000  # `show_busy` tối đa một lần mỗi từng này ms

# Seam (test): hạn chờ nút Gửi, ms; đọc lúc dựng hộp.
_arm_ms = SEND_ARM_MS
# Seam (test): đồng hồ đơn điệu (giây) cho giới hạn tần suất của `show_busy`; đọc lúc gọi.
_clock: Callable[[], float] = time.monotonic

_SELECT_KEYS = frozenset(
    {
        Qt.Key.Key_Up,
        Qt.Key.Key_Down,
        Qt.Key.Key_Home,
        Qt.Key.Key_End,
        Qt.Key.Key_PageUp,
        Qt.Key.Key_PageDown,
        Qt.Key.Key_Return,
        Qt.Key.Key_Enter,
    }
)
_ENTER_KEYS = frozenset({Qt.Key.Key_Return, Qt.Key.Key_Enter})

_SECONDARY_ROLE = Qt.ItemDataRole.UserRole + 1  # dòng phụ của hàng (str)
_DEVICE_ID_ROLE = Qt.ItemDataRole.UserRole + 2  # device_id của hàng máy (str)
_ELIDE_ROLE = Qt.ItemDataRole.UserRole + 3  # Qt.TextElideMode của dòng phụ
_AVATAR_KIND_ROLE = Qt.ItemDataRole.UserRole + 4  # AvatarKind cho hàng máy
_PRESENCE_ROLE = Qt.ItemDataRole.UserRole + 5  # Presence cho hàng máy
_AVATAR_SIZE = 32  # px, đường kính avatar trong danh sách máy
_AVATAR_GAP = 10  # px, khoảng cách từ avatar tới chữ
_PAD = 8  # px, lề trong của một hàng
_LINE_GAP = 2  # px giữa hai dòng của một hàng
_Index = QModelIndex | QPersistentModelIndex


# ---- Câu chữ ---------------------------------------------------------------------------------


def picker_title(count: int) -> str:
    """Tiêu đề hộp (cũng là tiêu đề cửa sổ và tên trợ năng)."""
    return QCoreApplication.translate("SendPicker", "Gửi %n file tới…", None, count)


def files_label() -> str:
    return QCoreApplication.translate("SendPicker", "File sẽ gửi")


def file_row_accessible(name: str, folder: str) -> str:
    """Tên trợ năng của một hàng file; `name` đã qua `texts.file_label`, `folder` qua `send.printable`."""
    return texts.fill(
        QCoreApplication.translate("SendPicker", "{name}, trong {folder}"), name=name, folder=folder
    )


def devices_label() -> str:
    return QCoreApplication.translate("SendPicker", "Gửi tới máy")


def warning_text() -> str:
    return QCoreApplication.translate(
        "SendPicker",
        "Teleport chỉ gửi khi bạn chọn máy và bấm Gửi. Nếu bạn không tự chọn các file này, hãy bấm Hủy.",
    )


def cancel_text() -> str:
    return QCoreApplication.translate("SendPicker", "Hủy")


def send_text() -> str:
    return QCoreApplication.translate("SendPicker", "Gửi")


def send_many_text(count: int) -> str:
    return QCoreApplication.translate("SendPicker", "Gửi (%n máy)", None, count)


def select_all_text() -> str:
    return QCoreApplication.translate("SendPicker", "Chọn tất cả")


def clear_selection_text() -> str:
    return QCoreApplication.translate("SendPicker", "Bỏ chọn")


def multi_hint_text() -> str:
    return QCoreApplication.translate(
        "SendPicker", "Chọn một hoặc nhiều máy nhận (có thể bấm để bật/tắt từng máy)."
    )


def empty_text() -> str:
    return QCoreApplication.translate(
        "SendPicker", "Chưa ghép đôi với máy nào. Hãy ghép đôi một máy rồi gửi lại từ File Explorer."
    )


def discover_text() -> str:
    return QCoreApplication.translate("SendPicker", "Tìm máy mới")


def web_guest_text() -> str:
    return QCoreApplication.translate("SendPicker", "Gửi qua trình duyệt (Web QR)…")


def busy_notice() -> str:
    return QCoreApplication.translate(
        "SendPicker",
        "Đang mở một hộp gửi file. Hãy gửi hoặc hủy các file này trước, rồi gửi tiếp từ File Explorer.",
    )


# ---- Hàng hai dòng ---------------------------------------------------------------------------


class _TwoLineDelegate(QStyledItemDelegate):
    """Hàng hai dòng: chữ chính (DisplayRole) và dòng phụ (`_SECONDARY_ROLE`), chữ thuần, rút gọn “…”."""

    def _fonts(self, option: QStyleOptionViewItem) -> tuple[QFont, QFont]:
        base = QFont(option.font)
        return base, theme.font_for(theme.TextStyle.CAPTION, base)

    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        primary, secondary = self._fonts(option)
        p_h = QFontMetrics(primary).lineSpacing() + 2
        s_h = QFontMetrics(secondary).lineSpacing() + 1
        text_h = p_h + s_h + _LINE_GAP
        has_avatar = index.data(_AVATAR_KIND_ROLE) is not None
        body_h = max(text_h, _AVATAR_SIZE) if has_avatar else text_h
        return QSize(_PAD * 2 + 160, body_h + 2 * _PAD)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        primary_text = opt.text
        secondary_text = index.data(_SECONDARY_ROLE)
        secondary_text = secondary_text if isinstance(secondary_text, str) else ""
        elide = index.data(_ELIDE_ROLE)
        elide_mode = elide if isinstance(elide, Qt.TextElideMode) else Qt.TextElideMode.ElideRight
        avatar_kind = index.data(_AVATAR_KIND_ROLE)
        presence = index.data(_PRESENCE_ROLE)
        focused = bool(opt.state & QStyle.StateFlag.State_HasFocus) and (widget is None or widget.hasFocus())
        opt.text = ""
        opt.state &= ~QStyle.StateFlag.State_HasFocus
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)

        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        pal = opt.palette
        main_color = pal.color(QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text)
        muted_color = main_color if selected else pal.color(QPalette.ColorRole.PlaceholderText)
        primary_font, secondary_font = self._fonts(opt)
        area = opt.rect.adjusted(_PAD, _PAD, -_PAD, -_PAD)
        painter.save()
        if isinstance(avatar_kind, str):
            av_y = area.top() + max(0, (area.height() - _AVATAR_SIZE) // 2)
            av_rect = QRect(area.left(), av_y, _AVATAR_SIZE, _AVATAR_SIZE)
            pres = Presence(presence) if isinstance(presence, str) else Presence.OFFLINE
            t = theme.tokens_for(widget) if widget is not None else theme.tokens(theme.is_dark_palette(pal))
            ring = t.selected if selected else t.surface_raised
            dpr = float(widget.devicePixelRatioF()) if widget is not None else 1.0
            paint_avatar(
                painter,
                QRectF(av_rect),
                kind=AvatarKind(avatar_kind),
                presence=pres,
                emphasis=False,
                ring=ring,
                tokens=t,
                dpr=dpr,
            )
            area.setLeft(area.left() + _AVATAR_SIZE + _AVATAR_GAP)
        primary_metrics = QFontMetrics(primary_font)
        secondary_metrics = QFontMetrics(secondary_font)
        p_h = primary_metrics.lineSpacing() + 2
        s_h = secondary_metrics.lineSpacing() + 1
        total_text_h = p_h + (s_h + _LINE_GAP if secondary_text else 0)
        top_y = area.top() + max(0, (area.height() - total_text_h) // 2)
        top = QRect(area.left(), top_y, area.width(), p_h)
        bottom = QRect(area.left(), top.bottom() + 1 + _LINE_GAP, area.width(), s_h)
        painter.setFont(primary_font)
        painter.setPen(main_color)
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine)
        painter.drawText(
            top, flags, primary_metrics.elidedText(primary_text, Qt.TextElideMode.ElideRight, top.width())
        )
        if secondary_text:
            painter.setFont(secondary_font)
            painter.setPen(muted_color)
            painter.drawText(
                bottom, flags, secondary_metrics.elidedText(secondary_text, elide_mode, bottom.width())
            )
        if focused:
            dark = theme.is_dark_palette(pal)
            pen = QPen(QColor(theme.focus_ring_color(dark)))
            pen.setWidth(2)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.drawRoundedRect(opt.rect.adjusted(1, 1, -1, -1), 4, 4)
        painter.restore()


def _list(object_name: str, cls: type[QListWidget] = QListWidget) -> QListWidget:
    view = cls()
    view.setObjectName(object_name)
    view.setItemDelegate(_TwoLineDelegate(view))
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    view.setTabKeyNavigation(False)
    view.setUniformItemSizes(True)
    view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    return view


class _DeviceList(QListWidget):
    """Danh sách máy: phím đầu tiên khi chưa chọn máy chỉ chọn hàng hiện hành (docstring module)."""

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in _ENTER_KEYS and event.isAutoRepeat():
            event.accept()  # giữ Enter không gửi
            return
        if key in _SELECT_KEYS and not self.selectedItems() and self.count() > 0:
            item = self.currentItem() or self.item(0)
            if item is not None:
                self.setCurrentItem(item)
                item.setSelected(True)
            event.accept()
            return
        super().keyPressEvent(event)


def _row_height(view: QListWidget) -> int:
    delegate = view.itemDelegate()
    option = QStyleOptionViewItem()
    option.font = view.font()
    return delegate.sizeHint(option, QModelIndex()).height()


# ---- Hộp -------------------------------------------------------------------------------------


class SendPickerDialog(QDialog):
    """Hộp chọn máy nhận cho các file đã điền sẵn (docstring module)."""

    confirmed = Signal(str, object)  # device_id, tuple[Path, ...]; hộp đã đóng
    confirmed_many = Signal(object, object)  # tuple[str, ...], tuple[Path, ...]; hộp đã đóng
    discover_requested = Signal()  # hộp đã đóng
    web_guest_requested = Signal(object)  # tuple[Path, ...]; hộp đã đóng

    def __init__(
        self,
        paths: Sequence[Path],
        model: ConversationModel,
        parent: QWidget | None = None,
        *,
        multi: bool = False,
    ) -> None:
        super().__init__(parent)
        motion.dim_parent_on_show(self)
        self._paths = tuple(Path(p) for p in paths)
        self._model = model
        self._multi = bool(multi)
        self._rows: tuple[tuple[str, str, bool, str | None], ...] | None = None  # (id, tên, online, os)
        self._empty: bool | None = None
        self._resolved = False  # đã gửi / đã đóng: không phát gì nữa
        self._arm_delay = max(0, int(_arm_ms))
        self._armed = False
        self._arm_on_activate = True  # tính hạn ở lần active tới
        self._notice = False  # đang hiện `busy_notice`
        self._busy_at: float | None = None  # lần `show_busy` gần nhất (giây, `_clock`)
        self._arm_timer = QTimer(self)
        self._arm_timer.setSingleShot(True)
        self._arm_timer.timeout.connect(self._on_armed)

        self.setObjectName("sendPickerDialog")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setMinimumWidth(theme.DIALOG_MIN_WIDTH)
        self.setMaximumWidth(DIALOG_MAX_WIDTH)

        self.title_label = self._label("sendPickerTitle")
        self.title_label.setFont(theme.font_for(theme.TextStyle.SECTION, self.title_label.font()))
        self.title_label.setWordWrap(True)
        self.files_caption = self._label("sendPickerFilesLabel")
        self.add_files_button = QPushButton()
        self.add_files_button.setObjectName("sendPickerAddFiles")
        self.add_files_button.setAutoDefault(False)
        self.remove_file_button = QPushButton()
        self.remove_file_button.setObjectName("sendPickerRemoveFile")
        self.remove_file_button.setAutoDefault(False)
        self.remove_file_button.setEnabled(False)
        self._add_dialog: QFileDialog | None = None
        self.files_view = _list("sendPickerFiles")
        self.files_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.files_view.itemSelectionChanged.connect(self._on_file_selection_changed)
        self.files_caption.setBuddy(self.files_view)
        self.devices_caption = self._label("sendPickerDevicesLabel")
        self.select_all_button = QPushButton()
        self.select_all_button.setObjectName("sendPickerSelectAll")
        self.select_all_button.setAutoDefault(False)
        self.multi_hint_label = self._label("sendPickerMultiHint")
        self.multi_hint_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.multi_hint_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.multi_hint_label.font()))
        self.multi_hint_label.setWordWrap(True)
        self.devices_view = _list("sendPickerDevices", _DeviceList)
        self.devices_view.setSelectionMode(
            QAbstractItemView.SelectionMode.MultiSelection
            if self._multi
            else QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.devices_caption.setBuddy(self.devices_view)
        self.empty_label = self._label("sendPickerEmpty")
        self.empty_label.setWordWrap(True)
        self.discover_button = QPushButton()
        self.discover_button.setObjectName("sendPickerDiscover")
        self.discover_button.setAutoDefault(True)
        self.warning_label = self._label("sendPickerWarning")
        self.warning_label.setWordWrap(True)
        self.options_toggle_button = QPushButton()
        self.options_toggle_button.setObjectName("sendPickerOptionsToggle")
        self.options_toggle_button.setFlat(True)
        self.options_toggle_button.setCheckable(True)
        self.options_toggle_button.setChecked(False)
        self.options_toggle_button.setAutoDefault(False)
        self.options_toggle_button.setDefault(False)
        self.options_box = QWidget(self)
        self.options_box.setObjectName("sendPickerOptionsBox")
        options_layout = QVBoxLayout(self.options_box)
        options_layout.setContentsMargins(theme.SPACING[2], 0, 0, 0)
        options_layout.setSpacing(theme.SPACING[1])
        self.exclude_junk_check = QCheckBox(self.options_box)
        self.exclude_junk_check.setObjectName("sendPickerExcludeJunk")
        self.zip_bundle_check = QCheckBox(self.options_box)
        self.zip_bundle_check.setObjectName("sendPickerZipBundle")
        options_layout.addWidget(self.exclude_junk_check)
        options_layout.addWidget(self.zip_bundle_check)
        self.options_box.setVisible(False)
        self.cancel_button = QPushButton()
        self.cancel_button.setObjectName("sendPickerCancel")
        # Nút đang có tiêu điểm nhận Enter (autoDefault): Enter trên “Hủy” là Hủy, không bao giờ là Gửi.
        self.cancel_button.setAutoDefault(True)
        self.web_guest_button = QPushButton()
        self.web_guest_button.setObjectName("sendPickerWebGuest")
        self.web_guest_button.setAutoDefault(False)
        self.web_guest_button.setDefault(False)
        self.send_button = QPushButton()
        self.send_button.setObjectName("sendPickerSend")
        self.send_button.setProperty(theme.PRIMARY_PROPERTY, True)
        self.send_button.setDefault(True)  # Enter trên danh sách máy: gửi khi nút đang bật
        self.send_button.setEnabled(False)
        self.notice = InfoBar()
        self.notice.setObjectName("sendPickerNotice")
        self.notice.dismissed.connect(self._on_notice_dismissed)

        devices_header = QHBoxLayout()
        devices_header.addWidget(self.devices_caption, 1, Qt.AlignmentFlag.AlignVCenter)
        devices_header.addWidget(
            self.select_all_button, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        empty_row = QHBoxLayout()
        empty_row.addWidget(self.discover_button, 0, Qt.AlignmentFlag.AlignLeft)
        empty_row.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addWidget(self.web_guest_button)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.send_button)
        files_header = QHBoxLayout()
        files_header.addWidget(self.files_caption, 1, Qt.AlignmentFlag.AlignVCenter)
        files_header.addWidget(self.add_files_button, 0, Qt.AlignmentFlag.AlignRight)
        files_header.addWidget(self.remove_file_button, 0, Qt.AlignmentFlag.AlignRight)
        layout = QVBoxLayout(self)
        layout.setSpacing(theme.SPACING[1])
        layout.addWidget(self.title_label)
        layout.addSpacing(theme.SPACING[1])
        layout.addLayout(files_header)
        layout.addWidget(self.files_view)
        options_row = QHBoxLayout()
        options_row.addWidget(self.options_toggle_button, 0, Qt.AlignmentFlag.AlignLeft)
        options_row.addStretch(1)
        layout.addLayout(options_row)
        layout.addWidget(self.options_box)
        layout.addSpacing(theme.SPACING[1])
        layout.addLayout(devices_header)
        layout.addWidget(self.multi_hint_label)
        layout.addWidget(self.devices_view, 1)
        layout.addWidget(self.empty_label)
        layout.addLayout(empty_row)
        layout.addSpacing(theme.SPACING[2])
        layout.addWidget(self.warning_label)
        layout.addWidget(self.notice)
        layout.addSpacing(theme.SPACING[1])
        layout.addLayout(buttons)
        QWidget.setTabOrder(self.files_view, self.select_all_button)
        QWidget.setTabOrder(self.select_all_button, self.devices_view)
        QWidget.setTabOrder(self.devices_view, self.discover_button)
        QWidget.setTabOrder(self.discover_button, self.web_guest_button)
        QWidget.setTabOrder(self.web_guest_button, self.cancel_button)
        QWidget.setTabOrder(self.cancel_button, self.send_button)

        self.add_files_button.clicked.connect(self._on_add_files)
        self.remove_file_button.clicked.connect(self._on_remove_selected_file)
        self.options_toggle_button.toggled.connect(self._on_options_toggled)
        self.select_all_button.clicked.connect(self._toggle_select_all)
        self.web_guest_button.clicked.connect(self._on_web_guest)
        self.cancel_button.clicked.connect(self.reject)
        self.send_button.clicked.connect(self._on_send)
        self.discover_button.clicked.connect(self._on_discover)
        selection = self.devices_view.selectionModel()
        selection.selectionChanged.connect(self._refresh_send)
        for signal in (
            model.rowsInserted,
            model.rowsRemoved,
            model.modelReset,
            model.layoutChanged,
            model.dataChanged,
        ):
            signal.connect(self._sync_devices)

        self.retranslate()
        self._fit_files_height()
        self.devices_view.setMinimumHeight(
            DEVICES_MIN_ROWS * _row_height(self.devices_view) + 2 * self.devices_view.frameWidth()
        )
        (self.discover_button if self._empty else self.devices_view).setFocus()

    @staticmethod
    def _label(object_name: str) -> QLabel:
        label = QLabel()
        label.setObjectName(object_name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    # -- Trạng thái -------------------------------------------------------------------------------

    @property
    def paths(self) -> tuple[Path, ...]:
        return self._paths

    @property
    def armed(self) -> bool:
        """Đã qua hạn chờ của nút Gửi."""
        return self._armed

    def selected_devices(self) -> tuple[str, ...]:
        """Các `device_id` đang chọn theo đúng thứ tự hiện, không trùng."""
        ids: list[str] = []
        seen: set[str] = set()
        for row in range(self.devices_view.count()):
            item = self.devices_view.item(row)
            if item is None or not item.isSelected():
                continue
            value = item.data(_DEVICE_ID_ROLE)
            if isinstance(value, str) and value not in seen:
                seen.add(value)
                ids.append(value)
        return tuple(ids)

    def selected_device(self) -> str | None:
        """`device_id` đầu tiên đang chọn, hay None."""
        ids = self.selected_devices()
        return ids[0] if ids else None

    def device_ids(self) -> list[str]:
        """Các máy đang có trong danh sách, theo thứ tự hiện."""
        return [row[0] for row in self._rows or ()]

    def select_device(self, device_id: str) -> bool:
        """Chọn duy nhất máy `device_id` (như bấm chuột); không có → False."""
        for row in range(self.devices_view.count()):
            item = self.devices_view.item(row)
            if item is not None and item.data(_DEVICE_ID_ROLE) == device_id:
                self.devices_view.clearSelection()
                self.devices_view.setCurrentItem(item)
                item.setSelected(True)
                return True
        return False

    def select_devices(self, device_ids: Iterable[str]) -> int:
        """Chọn đồng thời các máy có mã trong `device_ids` (bỏ chọn máy khác); trả số máy chọn được."""
        wanted = set(device_ids)
        selection = self.devices_view.selectionModel()
        selected_count = 0
        first_item: QListWidgetItem | None = None
        selection.blockSignals(True)
        try:
            for row in range(self.devices_view.count()):
                item = self.devices_view.item(row)
                if item is None:
                    continue
                match = item.data(_DEVICE_ID_ROLE) in wanted
                item.setSelected(match)
                if match:
                    selected_count += 1
                    if first_item is None:
                        first_item = item
            if first_item is not None:
                self.devices_view.setCurrentItem(first_item, QItemSelectionModel.SelectionFlag.NoUpdate)
        finally:
            selection.blockSignals(False)
        self.devices_view.viewport().update()
        self._refresh_send()
        return selected_count

    def busy_allowed(self) -> bool:
        """`show_busy` lúc này có chạy không (đã đóng, hay chưa qua `BUSY_REPEAT_MS` → False)."""
        if self._resolved:
            return False
        last = self._busy_at
        return last is None or (_clock() - last) * 1000 >= BUSY_REPEAT_MS

    def show_busy(self) -> bool:
        """Yêu cầu gửi khác tới khi hộp đang mở: đưa hộp lên trước, câu bận, tính lại hạn chờ.

        Tối đa một lần mỗi `BUSY_REPEAT_MS`; bị bỏ (im lặng) → False."""
        if not self.busy_allowed():
            return False
        self._busy_at = _clock()
        self._notice = True
        self.notice.show_message(InfoLevel.INFO, busy_notice)
        self._update_description()
        self._rearm()
        self.raise_()
        self.activateWindow()
        return True

    # -- Qt ---------------------------------------------------------------------------------------

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.WindowActivate and self._arm_on_activate and not self._resolved:
            self._arm_on_activate = False
            self._start_arm()
        return super().event(event)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()

    def done(self, result: int) -> None:
        self._resolved = True
        self._arm_timer.stop()
        super().done(result)

    def retranslate(self) -> None:
        title = picker_title(len(self._paths))
        t = QCoreApplication.translate
        self._update_options_toggle_text()
        self.exclude_junk_check.setText(
            t("SendPicker", "Bỏ qua thư mục tạm/build (node_modules, .venv, build, __pycache__…)")
        )
        self.zip_bundle_check.setText(
            t("SendPicker", "Đóng gói thành 1 tệp .zip trước khi gửi (tăng tốc khi gửi nhiều tệp nhỏ)")
        )
        self.setWindowTitle(title)
        self.setAccessibleName(title)
        self.title_label.setText(title)
        caption = files_label()
        self.files_caption.setText(caption)
        self.files_view.setAccessibleName(caption)
        t = QCoreApplication.translate
        self.add_files_button.setText(t("SendPicker", "Thêm file…"))
        self.remove_file_button.setText(t("SendPicker", "Bỏ mục chọn"))
        caption = devices_label()
        self.devices_caption.setText(caption)
        self.devices_view.setAccessibleName(caption)
        self.multi_hint_label.setText(multi_hint_text())
        self.empty_label.setText(empty_text())
        self.discover_button.setText(discover_text())
        self.discover_button.setAccessibleName(discover_text())
        self.warning_label.setText(warning_text())
        self.web_guest_button.setText(web_guest_text())
        self.web_guest_button.setAccessibleName(web_guest_text())
        self.cancel_button.setText(cancel_text())
        self.cancel_button.setAccessibleName(cancel_text())
        self._fill_files()
        self._rows = None
        self._sync_devices()
        self._refresh_send()
        self._update_description()

    # -- Bên trong -------------------------------------------------------------------------------

    def _update_description(self) -> None:
        parts = [warning_text()]
        if self._notice and self.notice.isVisibleTo(self):
            parts.append(self.notice.title)
        self.setAccessibleDescription(" ".join(parts))

    def _on_notice_dismissed(self) -> None:
        self._notice = False
        self._update_description()

    def _on_options_toggled(self, expanded: bool) -> None:
        self.options_box.setVisible(expanded)
        self._update_options_toggle_text()

    def _update_options_toggle_text(self) -> None:
        t = QCoreApplication.translate
        expanded = self.options_toggle_button.isChecked()
        label = t("SendPicker", "Tùy chọn nâng cao ▾") if expanded else t("SendPicker", "Tùy chọn nâng cao ▸")
        self.options_toggle_button.setText(label)
        self.options_toggle_button.setAccessibleName(label)

    def _on_file_selection_changed(self) -> None:
        self.remove_file_button.setEnabled(len(self._paths) > 1 and bool(self.files_view.selectedItems()))

    def _on_remove_selected_file(self) -> None:
        if len(self._paths) <= 1:
            return
        row = self.files_view.currentRow()
        if not 0 <= row < len(self._paths):
            return
        self._paths = (*self._paths[:row], *self._paths[row + 1 :])
        self.retranslate()
        self._fit_files_height()

    def _on_add_files(self) -> None:
        old, self._add_dialog = self._add_dialog, None
        if old is not None:
            old.close()
            old.deleteLater()
        dlg = QFileDialog(self)
        dlg.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dlg.setWindowTitle(QCoreApplication.translate("SendPicker", "Chọn thêm file"))

        def _picked(files: list[str]) -> None:
            seen = {str(p) for p in self._paths}
            added = [Path(f) for f in files if f and f not in seen]
            if added:
                self._paths = (*self._paths, *added)
                self.retranslate()
                self._fit_files_height()

        dlg.filesSelected.connect(_picked)
        dlg.finished.connect(lambda _code, d=dlg: d.deleteLater())
        self._add_dialog = dlg
        dlg.open()

    def _fill_files(self) -> None:
        view = self.files_view
        view.clear()
        shown = self._paths[:FILES_PREVIEW_LIMIT]
        for path in shown:
            name = texts.file_label(path.name or str(path))
            folder = send.printable(str(path.parent))
            item = QListWidgetItem(name)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            item.setData(_SECONDARY_ROLE, folder)
            item.setData(_ELIDE_ROLE, Qt.TextElideMode.ElideMiddle)
            item.setData(Qt.ItemDataRole.ToolTipRole, safe_tooltip(send.printable(str(path))))
            item.setData(Qt.ItemDataRole.AccessibleTextRole, file_row_accessible(name, folder))
            view.addItem(item)
        hidden = len(self._paths) - len(shown)
        if hidden > 0:
            more = QCoreApplication.translate("SendPicker", "… và %n mục khác", None, hidden)
            more_item = QListWidgetItem(more)
            more_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            view.addItem(more_item)
        self._on_file_selection_changed()

    def _fit_files_height(self) -> None:
        view = self.files_view
        rows = max(1, min(FILES_MAX_ROWS, view.count()))
        view.setFixedHeight(rows * _row_height(view) + 2 * view.frameWidth())

    def _sync_devices(self) -> None:
        """Dựng lại danh sách máy khi tập máy, tên hay trạng thái đổi; giữ các máy đang chọn nếu còn."""
        rows = tuple(
            (
                view.device_id,
                texts.peer_label(view.name, view.device_id),
                is_online(view),
                view.os,
            )
            for view in self._model.devices()
        )
        if rows != self._rows:
            old_order = [row[0] for row in self._rows or ()]
            selected_set = set(self.selected_devices())
            self._rebuild_devices(rows)
            new_order = [row[0] for row in rows]
            if any(
                device_id in old_order
                and device_id in new_order
                and old_order.index(device_id) != new_order.index(device_id)
                for device_id in selected_set
            ):
                self._rearm()  # máy đang chọn đổi chỗ: hàng dưới con trỏ có thể đã là máy khác
        self._apply_empty(not rows)
        self._refresh_send()

    def _rebuild_devices(self, rows: tuple[tuple[str, str, bool, str | None], ...]) -> None:
        view = self.devices_view
        selected = set(self.selected_devices())
        current_item = view.currentItem()
        current = current_item.data(_DEVICE_ID_ROLE) if current_item is not None else None
        self._rows = rows
        selection = view.selectionModel()
        selection.blockSignals(True)
        try:
            view.clear()
            for device_id, name, online, os_name in rows:
                presence = texts.presence_online() if online else texts.presence_offline()
                item = QListWidgetItem(name)
                item.setData(_DEVICE_ID_ROLE, device_id)
                item.setData(_SECONDARY_ROLE, presence)
                item.setData(_AVATAR_KIND_ROLE, avatar_kind_for_os(os_name))
                item.setData(_PRESENCE_ROLE, Presence.ONLINE if online else Presence.OFFLINE)
                item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{name}. {presence}")
                item.setData(Qt.ItemDataRole.ToolTipRole, safe_tooltip(f"{name}\n{presence}"))
                view.addItem(item)
                if device_id == current:
                    view.setCurrentItem(item, QItemSelectionModel.SelectionFlag.NoUpdate)
                if device_id in selected:
                    item.setSelected(True)
        finally:
            selection.blockSignals(False)
        view.viewport().update()

    def _apply_empty(self, empty: bool) -> None:
        """Danh sách máy hay trạng thái rỗng; đổi khi hộp đang mở thì đặt lại tiêu điểm (D4)."""
        many_devices = not empty and len(self._rows or ()) >= 2
        if empty == self._empty:
            self.select_all_button.setVisible(many_devices)
            self.multi_hint_label.setVisible(not empty and self._multi)
            return
        first = self._empty is None
        had_focus = (
            self.devices_view.hasFocus()
            or self.select_all_button.hasFocus()
            or self.discover_button.hasFocus()
        )
        self._empty = empty
        self.devices_caption.setVisible(not empty)
        self.select_all_button.setVisible(many_devices)
        self.multi_hint_label.setVisible(not empty and self._multi)
        self.devices_view.setVisible(not empty)
        self.empty_label.setVisible(empty)
        self.discover_button.setVisible(empty)
        if not first and (had_focus or self.focusWidget() is None):
            (self.discover_button if empty else self.devices_view).setFocus()

    def _toggle_select_all(self) -> None:
        count = self.devices_view.count()
        if count == 0:
            return
        all_selected = len(self.selected_devices()) == count
        selection = self.devices_view.selectionModel()
        selection.blockSignals(True)
        try:
            for row in range(count):
                item = self.devices_view.item(row)
                if item is not None:
                    item.setSelected(not all_selected)
        finally:
            selection.blockSignals(False)
        self.devices_view.viewport().update()
        self._refresh_send()

    def _refresh_send(self) -> None:
        ids = self.selected_devices()
        count = len(ids)
        enabled = self._armed and not self._resolved and count > 0
        self.send_button.setEnabled(enabled)
        send_label = send_many_text(count) if count >= 2 else send_text()
        self.send_button.setText(send_label)
        self.send_button.setAccessibleName(send_label)
        total = self.devices_view.count()
        toggle_label = clear_selection_text() if total > 0 and count == total else select_all_text()
        self.select_all_button.setText(toggle_label)
        self.select_all_button.setAccessibleName(toggle_label)

    def _start_arm(self) -> None:
        if self._arm_delay <= 0:
            self._on_armed()
        else:
            self._arm_timer.start(self._arm_delay)

    def _rearm(self) -> None:
        self._armed = False
        self._arm_timer.stop()
        self._refresh_send()
        if self.isActiveWindow():
            self._arm_on_activate = False
            self._start_arm()
        else:
            self._arm_on_activate = True

    def _on_armed(self) -> None:
        if self._resolved:
            return
        self._armed = True
        self._refresh_send()

    def _on_send(self) -> None:
        ids = self.selected_devices()
        if self._resolved or not self._armed or not ids:
            return
        paths = self._paths
        self.done(QDialog.DialogCode.Accepted.value)
        if len(ids) == 1:
            self.confirmed.emit(ids[0], paths)
        else:
            self.confirmed_many.emit(ids, paths)

    def _on_discover(self) -> None:
        if self._resolved:
            return
        self.done(QDialog.DialogCode.Rejected.value)
        self.discover_requested.emit()

    def _on_web_guest(self) -> None:
        if self._resolved:
            return
        paths = self._paths
        self.done(QDialog.DialogCode.Rejected.value)
        self.web_guest_requested.emit(paths)


# ---- Controller ------------------------------------------------------------------------------


class SendPickerController(QObject):
    """Một hộp “Gửi n file tới…” cùng lúc, và một yêu cầu chờ khi node chưa sẵn sàng (docstring module)."""

    send_confirmed = Signal(str, object)  # device_id, tuple[Path, ...]
    send_many_confirmed = Signal(object, object)  # tuple[str, ...], tuple[Path, ...]
    discover_requested = Signal()
    web_guest_requested = Signal(object)  # tuple[Path, ...]

    def __init__(self, window: MainWindow, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._window = window
        self._ready = False
        self._dialog: SendPickerDialog | None = None
        self._pending: tuple[Path, ...] | None = None
        self._pending_multi = False
        self.last_exclude_junk: bool = False
        self.last_zip_bundle: bool = False

    @property
    def dialog(self) -> SendPickerDialog | None:
        return self._dialog

    @property
    def pending(self) -> tuple[Path, ...] | None:
        return self._pending

    @property
    def ready(self) -> bool:
        return self._ready

    def request(self, paths: Sequence[Path], *, multi: bool = False) -> bool:
        """Yêu cầu mở hộp cho `paths`; True khi được nhận (mở ngay hay giữ chờ), False khi bị bỏ."""
        files = tuple(Path(p) for p in paths)
        if not files:
            return False
        dialog = self._dialog
        if dialog is not None:
            if dialog.busy_allowed():  # giới hạn tần suất: không đưa cửa sổ lên liên tục
                self._window.bring_to_front()
                dialog.show_busy()
            return False
        if self._pending is not None:
            return False
        if not self._ready:
            self._pending = files
            self._pending_multi = bool(multi)
            return True
        self._open(files, multi=bool(multi))
        return True

    def set_ready(self, ready: bool) -> None:
        """Node chạy và đã có ảnh chụp thiết bị (True): mở hộp cho yêu cầu chờ. False: đóng hộp."""
        self._ready = ready
        if not ready:
            self._close_dialog()
            return
        pending, self._pending = self._pending, None
        pending_multi, self._pending_multi = self._pending_multi, False
        if pending is not None and self._dialog is None:
            self._open(pending, multi=pending_multi)

    def discard_pending(self) -> None:
        """Bỏ yêu cầu chờ mà không báo (node không khởi động được)."""
        self._pending = None
        self._pending_multi = False

    def close_all(self) -> None:
        """Đóng hộp và bỏ yêu cầu chờ (Thoát, `shutdown`); gọi lặp không sao."""
        self._pending = None
        self._pending_multi = False
        self._close_dialog()

    def _open(self, paths: tuple[Path, ...], *, multi: bool = False) -> None:
        window = self._window
        window.bring_to_front()
        dialog = SendPickerDialog(paths, window.conversations.model, window, multi=multi)
        dialog.confirmed.connect(functools.partial(self._relay_confirmed, dialog))
        dialog.confirmed_many.connect(functools.partial(self._relay_confirmed_many, dialog))
        dialog.discover_requested.connect(self.discover_requested)
        dialog.web_guest_requested.connect(self.web_guest_requested)
        dialog.finished.connect(functools.partial(self._on_finished, dialog))
        self._dialog = dialog
        dialog.open()

    def _relay_confirmed(self, dialog: SendPickerDialog, device_id: str, paths: object) -> None:
        self.last_exclude_junk = dialog.exclude_junk_check.isChecked()
        self.last_zip_bundle = dialog.zip_bundle_check.isChecked()
        self.send_confirmed.emit(device_id, paths)

    def _relay_confirmed_many(self, dialog: SendPickerDialog, device_ids: object, paths: object) -> None:
        self.last_exclude_junk = dialog.exclude_junk_check.isChecked()
        self.last_zip_bundle = dialog.zip_bundle_check.isChecked()
        self.send_many_confirmed.emit(device_ids, paths)

    def _on_finished(self, dialog: SendPickerDialog, _result: int) -> None:
        if self._dialog is dialog:
            self._dialog = None
        dialog.deleteLater()

    def _close_dialog(self) -> None:
        dialog, self._dialog = self._dialog, None
        if dialog is not None:
            dialog.reject()
            dialog.deleteLater()
