"""Công tắc bật/tắt, hàng cài đặt, nhóm chọn một và ô nhập tin nhắn."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QObject, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QHideEvent,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QResizeEvent,
    QTextOption,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QRadioButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.ui import motion, sounds, theme
from teleport.ui.sounds import SoundCue
from teleport.ui.widgets_base import _PALETTE_EVENTS, _demibold, _plain_label, _repolish

TOGGLE_TRACK = QSize(44, 24)  # px, rãnh của công tắc
_TOGGLE_KNOB_MARGIN = 3  # px, từ mép rãnh tới núm
_TOGGLE_TEXT_GAP = 10  # px, từ rãnh tới chữ “Bật”/“Tắt”
_TOGGLE_RING = 2  # px, vòng tiêu điểm (ngoài rãnh, trong vùng của widget)
_TOGGLE_DISABLED_OPACITY = 0.55
# (token, token nền) phải ≥ 3:1 (WCAG 1.4.11) ở cả hai chế độ.
TOGGLE_CONTRAST_PAIRS = (("border_strong", "surface"), ("accent_strong", "surface"))
_PLAIN_KEYS = (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier)


def toggle_state_text(checked: bool) -> str:
    """Chữ trạng thái cạnh công tắc (“Bật” / “Tắt”)."""
    if checked:
        return QCoreApplication.translate("Widgets", "Bật")
    return QCoreApplication.translate("Widgets", "Tắt")


class ToggleSwitch(QAbstractButton):
    """Công tắc bật/tắt tự vẽ có chữ trạng thái (xem docstring module)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._knob = 1.0 if self.isChecked() else 0.0
        self._knob_target = self._knob
        self.toggled.connect(self._sync_knob)
        self.clicked.connect(self._on_user_clicked)
        self.retranslate()

    def _on_user_clicked(self) -> None:
        win = self.window()
        sounds.play(
            SoundCue.TOGGLE_TICK,
            window_visible=self.isVisible() and (win is None or not win.isMinimized()),
        )

    def knob_position(self) -> float:
        """Vị trí núm đang vẽ: 0 = tắt (trái), 1 = bật (phải)."""
        return self._knob

    def checkStateSet(self) -> None:
        # Gọi trong `setChecked` và `click()` từ code, kể cả khi đang chặn signal (`toggled` không phát).
        # Bấm bằng chuột hay Space thì Qt đi qua `QAbstractButtonPrivate::click` (đặt `blockRefresh`) và
        # bỏ qua hàm này (đã thử: PySide6 6.12), nên `toggled` cũng gọi `_sync_knob`.
        super().checkStateSet()
        self._sync_knob()

    def _sync_knob(self, *_args: object) -> None:
        """Chạy núm tới vị trí của `isChecked()`; đích không đổi thì không làm gì."""
        target = 1.0 if self.isChecked() else 0.0
        animated = self.isVisible() and not self.signalsBlocked()
        if target == self._knob_target and (animated or self._knob == target):
            return
        self._knob_target = target
        token = motion.NORMAL if animated else motion.INSTANT
        motion.animate_value(self, self._knob, target, token, self._set_knob, key="knob")
        self.update()

    def _set_knob(self, value: object) -> None:
        try:
            knob = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            knob = 1.0 if self.isChecked() else 0.0
        self._knob = max(0.0, min(1.0, knob))
        self.update()

    def state_text(self) -> str:
        """Chữ đang hiện cạnh rãnh."""
        return toggle_state_text(self.isChecked())

    def _text_width(self) -> int:
        metrics = QFontMetrics(self.font())
        return max(
            metrics.horizontalAdvance(toggle_state_text(True)),
            metrics.horizontalAdvance(toggle_state_text(False)),
        )

    def sizeHint(self) -> QSize:
        height = max(TOGGLE_TRACK.height() + 2 * _TOGGLE_RING, QFontMetrics(self.font()).height())
        width = 2 * _TOGGLE_RING + TOGGLE_TRACK.width() + _TOGGLE_TEXT_GAP + self._text_width()
        return QSize(width, height)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def hitButton(self, pos: QPoint) -> bool:
        return self.rect().contains(pos)

    def track_rect(self) -> QRectF:
        """Rãnh trong widget: sát trái (chừa vòng tiêu điểm), căn giữa theo chiều dọc."""
        top = (self.height() - TOGGLE_TRACK.height()) / 2
        return QRectF(_TOGGLE_RING, top, TOGGLE_TRACK.width(), TOGGLE_TRACK.height())

    def retranslate(self) -> None:
        """Chữ trạng thái đổi theo ngôn ngữ; tên và mô tả trợ năng do bên gọi đặt."""
        self.updateGeometry()
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and event.modifiers() in _PLAIN_KEYS
            and not event.isAutoRepeat()
        ):
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        dark = theme.is_dark_palette(QApplication.palette())
        track = self.track_rect()
        radius = track.height() / 2
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if theme.shows_focus_ring(self):
                half = _TOGGLE_RING / 2
                ring = track.adjusted(-half, -half, half, half)
                painter.setPen(QPen(theme.focus_ring_color(dark), _TOGGLE_RING))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(ring, radius + half, radius + half)
            painter.save()
            if not self.isEnabled():
                painter.setOpacity(_TOGGLE_DISABLED_OPACITY)
            k = self._knob
            off_track = t.track if dark else t.surface_raised
            if k >= 1.0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(t.accent_strong)
                painter.drawRoundedRect(track, radius, radius)
            elif k <= 0.0:
                painter.setPen(QPen(t.border_strong, 1.25))
                painter.setBrush(off_track)
                painter.drawRoundedRect(track.adjusted(0.6, 0.6, -0.6, -0.6), radius - 0.6, radius - 0.6)
            else:  # đang trượt: nền chuyển dần, viền mờ dần
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(theme.blend(off_track, t.accent_strong, k))
                painter.drawRoundedRect(track, radius, radius)
                edge = QColor(t.border_strong)
                edge.setAlphaF(edge.alphaF() * (1.0 - k))
                painter.setPen(QPen(edge, 1.25))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(track.adjusted(0.6, 0.6, -0.6, -0.6), radius - 0.6, radius - 0.6)
            knob_off = t.text if dark else t.text_muted
            knob_on = t.surface if dark else t.surface_raised
            knob_color = theme.blend(knob_off, knob_on, k)
            d = track.height() - 2 * _TOGGLE_KNOB_MARGIN
            left = track.left() + _TOGGLE_KNOB_MARGIN
            x = left + (track.right() - _TOGGLE_KNOB_MARGIN - d - left) * k
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(knob_color)
            painter.drawEllipse(QRectF(x, track.top() + _TOGGLE_KNOB_MARGIN, d, d))
            painter.restore()
            group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
            painter.setPen(QApplication.palette().color(group, QPalette.ColorRole.WindowText))
            left = track.right() + _TOGGLE_TEXT_GAP
            text_rect = QRectF(left, 0, max(0.0, self.width() - left), self.height())
            painter.drawText(
                text_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                self.state_text(),
            )
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in _PALETTE_EVENTS:
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()
        elif event.type() == QEvent.Type.FontChange:
            self.updateGeometry()


# ---- SettingsRow -------------------------------------------------------------------------------

LABEL_MIN_WIDTH = 240  # px: cột chữ của hàng hẹp hơn thì control xuống hàng dưới


def _row_label(parent: QWidget, object_name: str) -> QLabel:
    label = _plain_label(parent)
    if object_name:
        label.setObjectName(object_name)
    label.setWordWrap(True)
    label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return label


class SettingsRow(QFrame):
    """Một hàng cài đặt: nhãn, gợi ý, các dòng phụ, control bên phải (hẹp thì xuống dưới)."""

    def __init__(self, parent: QWidget | None = None, *, object_name: str = "") -> None:
        super().__init__(parent)
        if object_name:
            self.setObjectName(object_name)
        self.setProperty(theme.SURFACE_PROPERTY, "raised")
        # Không cao hơn cần: QBoxLayout chia chỗ thừa cho hàng có nhãn xuống dòng (heightForWidth).
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.label = _row_label(self, f"{object_name}Label" if object_name else "")
        self.label.setFont(_demibold(self.label.font()))
        self.hint_label = _row_label(self, f"{object_name}Hint" if object_name else "")
        self.hint_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.hint_label.font()))
        self.hint_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.hint_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.hint_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._control: QWidget | None = None
        self._narrow: bool | None = None

        self._text_column = QVBoxLayout()
        self._text_column.setContentsMargins(0, 0, 0, 0)
        self._text_column.setSpacing(4)
        self._text_column.addWidget(self.label)
        self._text_column.addWidget(self.hint_label)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(20, 16, 20, 16)
        self._grid.setHorizontalSpacing(theme.SPACING[4])
        self._grid.setVerticalSpacing(theme.SPACING[1])
        self._grid.addLayout(self._text_column, 0, 0)
        self._grid.setColumnStretch(0, 1)
        self.hint_label.setVisible(False)

    @property
    def control(self) -> QWidget | None:
        return self._control

    @property
    def narrow(self) -> bool:
        """Control đang nằm dưới cột chữ."""
        return bool(self._narrow)

    def set_text(self, label: str, hint: str = "") -> None:
        """Nhãn và gợi ý; control (nếu có) mang tên trợ năng = nhãn, mô tả = gợi ý."""
        self.label.setText(label)
        self.hint_label.setText(hint)
        self.hint_label.setVisible(bool(hint))
        self.setAccessibleName(label)
        control = self._control
        if control is not None and not control.property("keepAccessible"):
            control.setAccessibleName(label)
            control.setAccessibleDescription(hint)

    def add_line(self, widget: QWidget) -> None:
        """Thêm một dòng dưới gợi ý (dòng phụ, lỗi), trong cột chữ."""
        self._text_column.addWidget(widget)

    def set_control(self, widget: QWidget) -> None:
        self._control = widget
        self._narrow = None
        self._place_control()

    def _control_width(self) -> int:
        control = self._control
        if control is None:
            return 0
        hint = control.sizeHint().width()
        return max(hint, control.minimumWidth())

    def _place_control(self) -> None:
        control = self._control
        if control is None:
            return
        margins = self._grid.contentsMargins()
        inner = self.width() - margins.left() - margins.right()
        narrow = inner - self._control_width() - self._grid.horizontalSpacing() < LABEL_MIN_WIDTH
        if narrow == self._narrow:
            return
        self._narrow = narrow
        self._grid.removeWidget(control)
        if narrow:
            self._grid.addWidget(control, 1, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        else:
            self._grid.addWidget(control, 0, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_control()


# ---- RovingGroup, SegmentedControl -------------------------------------------------------------

_PREV_KEYS = (Qt.Key.Key_Left, Qt.Key.Key_Up)
_NEXT_KEYS = (Qt.Key.Key_Right, Qt.Key.Key_Down)
# (token chữ/viền, token nền, ngưỡng) của `SegmentedControl`, phải đạt với mọi màu nhấn × sáng/tối:
# chữ nút thường trên nền khung và nền hover; chữ nút chọn trên nền nhấn; viền khung trên nền cửa sổ và
# nền nổi (WCAG 1.4.11); viền tiêu điểm (`text` = `focus_ring_color`) trên nền nhấn.
SEGMENT_CONTRAST_PAIRS: tuple[tuple[str, str, float], ...] = (
    ("text", "surface_raised", theme.MIN_CONTRAST),
    ("text", "selected", theme.MIN_CONTRAST),
    ("accent_text", "accent", theme.MIN_CONTRAST),
    ("border_strong", "surface", 3.0),
    ("border_strong", "surface_raised", 3.0),
    ("text", "accent", 3.0),
)


class RovingGroup(QObject):
    """Nhóm nút chọn một: Tab vào nút đang chọn, mũi tên đi và chọn (xem docstring module)."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._buttons: list[QAbstractButton] = []
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

    @property
    def group(self) -> QButtonGroup:
        return self._group

    def buttons(self) -> list[QAbstractButton]:
        return list(self._buttons)

    def add(self, button: QAbstractButton) -> None:
        button.setCheckable(True)
        self._group.addButton(button, len(self._buttons))
        self._buttons.append(button)
        button.installEventFilter(self)
        button.toggled.connect(lambda _checked: self.sync_focus())
        self.sync_focus()

    def checked_index(self) -> int:
        """Vị trí nút đang chọn, -1 khi chưa nút nào."""
        return self._group.checkedId()

    def set_checked(self, index: int) -> None:
        """Chọn nút `index` (không phát `clicked`); ngoài khoảng thì bỏ chọn cả nhóm."""
        if 0 <= index < len(self._buttons):
            self._buttons[index].setChecked(True)
        else:
            self._group.setExclusive(False)
            for button in self._buttons:
                button.setChecked(False)
            self._group.setExclusive(True)
        self.sync_focus()

    def sync_focus(self) -> None:
        """Chỉ nút đang chọn (không có thì nút đầu) nhận Tab."""
        current = max(0, self.checked_index())
        for index, button in enumerate(self._buttons):
            policy = Qt.FocusPolicy.StrongFocus if index == current else Qt.FocusPolicy.ClickFocus
            if button.focusPolicy() != policy:
                button.setFocusPolicy(policy)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and isinstance(watched, QAbstractButton)
            and watched in self._buttons
            and event.modifiers() in _PLAIN_KEYS
        ):
            target = self._target(self._buttons.index(watched), event.key(), watched)
            if target is not None:
                self._move_to(target, event.key())
                return True
        return False

    def _target(self, index: int, key: int, button: QAbstractButton) -> int | None:
        count = len(self._buttons)
        if key == Qt.Key.Key_Home:
            return 0
        if key == Qt.Key.Key_End:
            return count - 1
        step = -1 if key in _PREV_KEYS else 1 if key in _NEXT_KEYS else 0
        if step == 0:
            return None
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and button.isRightToLeft():
            step = -step
        return (index + step) % count

    def _move_to(self, index: int, key: int) -> None:
        button = self._buttons[index]
        if not button.isEnabled():
            return
        backwards = key in (Qt.Key.Key_Left, Qt.Key.Key_Up, Qt.Key.Key_Home)
        reason = Qt.FocusReason.BacktabFocusReason if backwards else Qt.FocusReason.TabFocusReason
        if not button.isChecked():
            button.click()
        button.setFocus(reason)


class SegmentedControl(QFrame):
    """Nhóm nút chọn một nằm liền nhau (xem docstring module). Chữ do bên gọi đặt (`set_texts`)."""

    value_selected = Signal(object)

    def __init__(self, values: Sequence[object], parent: QWidget | None = None) -> None:
        if not values:
            raise ValueError("SegmentedControl cần ít nhất một giá trị")
        super().__init__(parent)
        self.setProperty(theme.SEGMENTED_PROPERTY, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._values = tuple(values)
        self._value: object = self._values[0]
        self._roving = RovingGroup(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        last = len(self._values) - 1
        for index in range(len(self._values)):
            button = QRadioButton(self)
            position = "first" if index == 0 else "last" if index == last else "middle"
            button.setProperty(theme.SEGMENT_PROPERTY, position)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            layout.addWidget(button)
            self._roving.add(button)
        self._roving.group.idClicked.connect(self._on_clicked)
        self._indicator_index = -1  # nút mà khối chọn đang hướng tới
        self._slide_from: QRectF | None = None  # rect lúc bắt đầu trượt (None: không trượt)
        self._slide_t = 1.0
        self._sliding_button: QRadioButton | None = None  # nút mang SEGMENT_SLIDING_PROPERTY
        self._roving.group.idToggled.connect(self._on_id_toggled)
        self.set_value(self._values[0])

    def values(self) -> tuple[object, ...]:
        return self._values

    def buttons(self) -> list[QRadioButton]:
        return [b for b in self._roving.buttons() if isinstance(b, QRadioButton)]

    def button(self, value: object) -> QRadioButton:
        """Nút của `value`; giá trị lạ → `ValueError`."""
        return self.buttons()[self._values.index(value)]

    def value(self) -> object:
        return self._value

    def checked_button(self) -> QRadioButton | None:
        index = self._roving.checked_index()
        return self.buttons()[index] if index >= 0 else None

    def set_value(self, value: object) -> None:
        """Chọn `value` (không phát `value_selected`); giá trị lạ → nút đầu."""
        index = self._values.index(value) if value in self._values else 0
        self._value = self._values[index]
        self._roving.set_checked(index)

    def set_texts(self, texts: Sequence[str]) -> None:
        """Chữ của từng nút theo thứ tự giá trị; tên trợ năng của nút = chữ."""
        for button, text in zip(self.buttons(), texts, strict=True):
            button.setText(text)
            button.setAccessibleName(text)

    def _on_clicked(self, index: int) -> None:
        value = self._values[index]
        if value == self._value:
            return
        self._value = value
        self.value_selected.emit(value)

    # ---- Khối chọn -----------------------------------------------------------------------------

    def indicator_rect(self) -> QRectF:
        """Rect khối chọn đang vẽ (tọa độ của khung); chưa chọn nút nào → rỗng."""
        index = self._indicator_index
        buttons = self.buttons()
        if not 0 <= index < len(buttons):
            return QRectF()
        target = QRectF(buttons[index].geometry())
        start = self._slide_from
        if start is None:
            return target
        t = self._slide_t
        return QRectF(
            start.x() + (target.x() - start.x()) * t,
            start.y() + (target.y() - start.y()) * t,
            start.width() + (target.width() - start.width()) * t,
            start.height() + (target.height() - start.height()) * t,
        )

    def _on_id_toggled(self, _index: int, _checked: bool) -> None:
        new = self._roving.checked_index()
        if new == self._indicator_index:
            return
        start = self.indicator_rect()
        old = self._indicator_index
        self._indicator_index = new
        self._clear_sliding()
        if old < 0 or new < 0 or not self.isVisible() or not motion.should_animate() or start.isEmpty():
            self._jump_indicator()
            return
        self._slide_from = start
        self._slide_t = 0.0
        if self.isEnabled():
            button = self.buttons()[new]
            button.setProperty(theme.SEGMENT_SLIDING_PROPERTY, True)
            _repolish(button)
            self._sliding_button = button
        motion.animate_value(
            self, 0.0, 1.0, motion.NORMAL, self._set_slide, key="indicator", on_finished=self._end_slide
        )
        self.update()

    def _set_slide(self, value: object) -> None:
        try:
            t = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            t = 1.0
        self._slide_t = max(0.0, min(1.0, t))
        self.update()

    def _jump_indicator(self) -> None:
        """Khối về thẳng nút đang chọn (dừng hoạt ảnh đang chạy, gỡ property trượt)."""
        motion.animate_value(
            self, 1.0, 1.0, motion.INSTANT, self._set_slide, key="indicator", on_finished=self._end_slide
        )

    def _end_slide(self) -> None:
        self._slide_from = None
        self._slide_t = 1.0
        self._clear_sliding()
        self.update()

    def _clear_sliding(self) -> None:
        button = self._sliding_button
        self._sliding_button = None
        if button is not None and isValid(button):
            button.setProperty(theme.SEGMENT_SLIDING_PROPERTY, None)
            _repolish(button)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if self._slide_from is not None or self._sliding_button is not None:
            self._jump_indicator()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        rect = self.indicator_rect()
        if rect.isEmpty():
            return
        t = theme.tokens_for(self)
        fill, edge = (t.accent, t.accent_strong) if self.isEnabled() else (t.selected, t.border)
        radius = max(0, theme.RADIUS_CONTROL - 2)
        width = 2  # = viền của nút `segment` trong `theme.stylesheet`
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(edge)
            painter.drawRoundedRect(rect, radius, radius)
            painter.setBrush(fill)
            inner = rect.adjusted(width, width, -width, -width)
            painter.drawRoundedRect(inner, max(0, radius - width), max(0, radius - width))
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (*_PALETTE_EVENTS, QEvent.Type.EnabledChange):
            self.update()


class ChatInputEdit(QPlainTextEdit):
    """Ô nhập tin nhắn tự giãn chiều cao khi xuống dòng (`Shift+Enter` xuống dòng, `Enter` gửi)."""

    returnPressed = Signal()
    height_changed = Signal(int)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        min_lines: int = 1,
        max_lines: int = 5,
    ) -> None:
        super().__init__(parent)
        self._min_lines = max(1, min_lines)
        self._max_lines = max(self._min_lines, max_lines)
        self._last_height = 0
        self._paste_handler: Callable[[QMimeData], bool] | None = None
        self.setProperty(theme.CHAT_INPUT_PROPERTY, "true")
        self.setTabChangesFocus(True)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(1.0)
        self.textChanged.connect(self._sync_height)
        self.document().documentLayout().documentSizeChanged.connect(self._sync_height)
        self._sync_height()

    def text(self) -> str:
        """Trả về toàn bộ văn bản thuần trong ô nhập (tương thích `QLineEdit.text()`)."""
        return self.toPlainText()

    def setText(self, value: str) -> None:
        """Đặt toàn bộ văn bản thuần trong ô nhập (tương thích `QLineEdit.setText()`)."""
        self.setPlainText(value)

    def set_paste_handler(self, handler: Callable[[QMimeData], bool] | None) -> None:
        """Gắn hàm chặn dán ảnh/file (trả True nếu đã đưa vào khay xếp chờ)."""
        self._paste_handler = handler

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and isinstance(event, QKeyEvent)
            and event.matches(QKeySequence.StandardKey.Paste)
        ):
            event.accept()
            return True
        return super().event(event)

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        if self._paste_handler is not None and (source.hasImage() or source.hasUrls()):
            return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        if self._paste_handler is not None and self._paste_handler(source):
            return
        super().insertFromMimeData(source)

    def _sync_height(self, *_args: object) -> None:
        if not self.toPlainText():
            raw_lines = self._min_lines
        else:
            doc_h = self.document().documentLayout().documentSize().height()
            raw_lines = max(self._min_lines, math.ceil(doc_h - 1e-4))
        clamped = min(raw_lines, self._max_lines)
        policy = (
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if raw_lines > self._max_lines
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        if self.verticalScrollBarPolicy() != policy:
            self.setVerticalScrollBarPolicy(policy)
        line_h = max(16, self.fontMetrics().lineSpacing())
        doc_margin = math.ceil(self.document().documentMargin() * 2)
        cm = self.contentsMargins()
        v_frame = cm.top() + cm.bottom()
        if v_frame <= 0:
            v_frame = self.frameWidth() * 2
        pad = doc_margin + v_frame + 2
        single_h = max(34, line_h + pad)
        target_h = single_h + (clamped - 1) * line_h
        if target_h != self._last_height:
            self._last_height = target_h
            self.setFixedHeight(target_h)
            self.updateGeometry()
            self.height_changed.emit(target_h)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._sync_height()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._sync_height()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            if mods == Qt.KeyboardModifier.NoModifier:
                event.accept()
                self.returnPressed.emit()
                return
            if mods == Qt.KeyboardModifier.ShiftModifier:
                self.insertPlainText("\n")
                event.accept()
                return
        super().keyPressEvent(event)
