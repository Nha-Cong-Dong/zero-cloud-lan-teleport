"""Thanh thông báo (`InfoBar`), màn rỗng (`EmptyState`) và đầu trang (`PageHeader`)."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from enum import StrEnum

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAccessible, QAccessibleEvent, QColor, QHideEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from teleport.ui import i18n, icons, motion, shortcuts, texts, theme
from teleport.ui.buttons import AnimatedButton
from teleport.ui.illustrations import Illustration, scene_for_icon
from teleport.ui.texts import Text
from teleport.ui.theme import Tokens
from teleport.ui.widgets_base import (
    _EMPTY_BADGE,
    _EMPTY_MAX_WIDTH,
    _ICON_SIZE,
    _PALETTE_EVENTS,
    _TEXT_FLAGS,
    _demibold,
    _plain_label,
    _set_shown,
)
from teleport.ui.widgets_display import IconButton


class InfoLevel(StrEnum):
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"


_INFO_ICONS = {
    InfoLevel.INFO: "info",
    InfoLevel.SUCCESS: "checkmark_circle",
    InfoLevel.WARNING: "warning",
    InfoLevel.ERROR: "error_circle",
}

AUTO_DISMISS_SUCCESS_MS = 4000
AUTO_DISMISS_INFO_MS = 4500
AUTO_DISMISS_WARNING_MS = 6000
AUTO_DISMISS_ERROR_MS = 7000
AUTO_DISMISS_ACTION_MIN_MS = 7000
_AUTO_DISMISS_RESUME_MS = 2000
_auto_dismiss_enabled: bool = True


def auto_dismiss_enabled() -> bool:
    """Chế độ tự động tắt thanh thông báo hiện tại."""
    return _auto_dismiss_enabled


def set_auto_dismiss_enabled(enabled: bool) -> None:
    """Bật/tắt chế độ tự động tắt thanh thông báo trong ứng dụng."""
    global _auto_dismiss_enabled
    _auto_dismiss_enabled = bool(enabled)


def _resolve_auto_dismiss_ms(
    level: InfoLevel,
    *,
    action: Text | None,
    closable: bool,
    override_ms: int | None,
) -> int:
    if override_ms == 0 or not _auto_dismiss_enabled or not closable:
        return 0
    if override_ms is not None and override_ms > 0:
        return int(override_ms)
    base = {
        InfoLevel.SUCCESS: AUTO_DISMISS_SUCCESS_MS,
        InfoLevel.INFO: AUTO_DISMISS_INFO_MS,
        InfoLevel.WARNING: AUTO_DISMISS_WARNING_MS,
        InfoLevel.ERROR: AUTO_DISMISS_ERROR_MS,
    }[level]
    return max(base, AUTO_DISMISS_ACTION_MIN_MS) if action is not None else base


def _info_colors(t: Tokens, level: InfoLevel) -> tuple[QColor, QColor]:
    """(nền, viền và icon) của mức `level`."""
    return {
        InfoLevel.INFO: (t.accent_subtle, t.accent_strong),
        InfoLevel.SUCCESS: (t.success_bg, t.success),
        InfoLevel.WARNING: (t.warning_bg, t.warning),
        InfoLevel.ERROR: (t.danger_bg, t.danger),
    }[level]


def _level_name(level: InfoLevel) -> str:
    if level is InfoLevel.SUCCESS:
        return QCoreApplication.translate("Widgets", "Thành công")
    if level is InfoLevel.WARNING:
        return QCoreApplication.translate("Widgets", "Cảnh báo")
    if level is InfoLevel.ERROR:
        return QCoreApplication.translate("Widgets", "Lỗi")
    return QCoreApplication.translate("Widgets", "Thông tin")


class InfoBar(QFrame):
    """Thanh thông báo bốn mức; ẩn cho tới `show_message` (xem docstring module)."""

    action_triggered = Signal()
    dismissed = Signal()

    def __init__(self, parent: QWidget | None = None, *, floating: bool = False) -> None:
        super().__init__(parent)
        self._floating = bool(floating)
        self._on_reposition: Callable[[], None] | None = None
        self._level = InfoLevel.INFO
        self._title = ""
        self._text = ""
        self._sources: tuple[Text, Text, Text | None] = ("", "", None)
        self._language = ""  # ngôn ngữ lúc hiện câu đang có
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(_ICON_SIZE, _ICON_SIZE)
        self.title_label = _plain_label(self)
        if not self._floating:
            self.title_label.setFont(_demibold(self.title_label.font()))
        self.text_label = _plain_label(self)
        if self._floating:
            self.text_label.setProperty(theme.TONE_PROPERTY, "muted")
        for label in (self.title_label, self.text_label):
            label.setWordWrap(True)
            label.setTextInteractionFlags(_TEXT_FLAGS)
            label.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.action_button = QPushButton(self)
        if self._floating:
            self.action_button.setProperty("bubbleAction", "true")
        self.action_button.clicked.connect(self.action_triggered)
        self.close_button = IconButton(
            "dismiss", QCoreApplication.translate("Widgets", "Đóng thông báo"), self
        )
        if self._floating:
            self.close_button.setFixedSize(26, 26)
        self.close_button.clicked.connect(self._on_close)

        text_column = QVBoxLayout()
        text_column.setContentsMargins(0, 0, 0, 0)
        text_column.setSpacing(2)
        text_column.addWidget(self.title_label)
        text_column.addWidget(self.text_label)
        grid = QGridLayout(self)
        if self._floating:
            grid.setContentsMargins(14, 10, 10, 10)
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(2)
            grid.addWidget(self.icon_label, 0, 0, Qt.AlignmentFlag.AlignVCenter)
            grid.addLayout(text_column, 0, 1, Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(self.action_button, 0, 2, Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(self.close_button, 0, 3, Qt.AlignmentFlag.AlignVCenter)
            grid.setColumnStretch(1, 1)
        else:
            grid.setContentsMargins(theme.SPACING[2], theme.SPACING[1], theme.SPACING[1], theme.SPACING[1])
            grid.setHorizontalSpacing(theme.SPACING[1] + 2)
            grid.setVerticalSpacing(theme.SPACING[1])
            grid.addWidget(self.icon_label, 0, 0, Qt.AlignmentFlag.AlignTop)
            grid.addLayout(text_column, 0, 1)
            grid.addWidget(self.close_button, 0, 2, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(self.action_button, 1, 1, Qt.AlignmentFlag.AlignLeft)
            grid.setColumnStretch(1, 1)

        self.action_button.setVisible(False)
        self.setVisible(False)
        self._open = False  # trạng thái logic (`is_open`), đổi ngay
        self._auto_ms = 0
        self._hovered = False
        self._auto_timer = QTimer(self)
        self._auto_timer.setSingleShot(True)
        self._auto_timer.timeout.connect(self._on_auto_dismiss)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        for child in (self.title_label, self.text_label, self.action_button, self.close_button):
            child.installEventFilter(self)
        self._height = motion.HeightAnimator(self)
        self._refresh_icon()
        self.retranslate()

    @property
    def is_open(self) -> bool:
        """Thanh đang mở (đổi ngay khi gọi `show_message` / `clear`, không chờ hoạt ảnh)."""
        return self._open

    def auto_dismiss_active(self) -> bool:
        """Đồng hồ đếm ngược tự động tắt thanh thông báo đang chạy hay không."""
        return self._auto_timer.isActive()

    @property
    def level(self) -> InfoLevel:
        return self._level

    @property
    def title(self) -> str:
        return self._title

    @property
    def text(self) -> str:
        return self._text

    def set_reposition_callback(self, callback: Callable[[], None] | None) -> None:
        """Gắn hàm căn vị trí khi `InfoBar` chạy ở chế độ toast nổi (`floating=True`)."""
        self._on_reposition = callback

    def position_floating(
        self,
        *,
        bottom_anchor: QWidget | None = None,
        margin_bottom: int = 12,
        margin_x: int = 16,
        max_width: int = 480,
    ) -> None:
        """Đặt toast nổi căn giữa ngang ngay phía trên `bottom_anchor` (hoặc đáy widget cha)."""
        if not self._floating:
            return
        parent = self.parentWidget()
        if parent is None:
            return
        pw = parent.width()
        ph = parent.height()
        if pw <= 0 or ph <= 0:
            return
        avail_w = min(max_width, max(160, pw - 2 * margin_x))
        # Tính bề rộng gọn theo nội dung thực tế thay vì kéo hết bề ngang khung chat.
        fm_title = self.title_label.fontMetrics()
        text_w = fm_title.horizontalAdvance(self._title)
        if self._text:
            text_w = max(text_w, self.text_label.fontMetrics().horizontalAdvance(self._text))
        extra_w = 14 + _ICON_SIZE + 10 + 10 + 8
        if not self.action_button.isHidden():
            extra_w += self.action_button.sizeHint().width() + 10
        if not self.close_button.isHidden():
            extra_w += self.close_button.width() + 10
        w = min(avail_w, max(180, text_w + extra_w + 8))
        lay = self.layout()
        if lay is not None:
            lay.activate()
        h = self.heightForWidth(w)
        if h <= 0:
            h = self.sizeHint().height()
        h = max(40, h)
        bottom_y = ph - margin_bottom
        if bottom_anchor is not None and not bottom_anchor.isHidden():
            anchor_top = bottom_anchor.geometry().top()
            if anchor_top > 0:
                bottom_y = min(bottom_y, anchor_top - margin_bottom)
        x = max(margin_x, (pw - w) // 2)
        y = max(margin_bottom, bottom_y - h)
        self.setGeometry(x, y, w, h)
        self.raise_()

    def show_message(
        self,
        level: InfoLevel,
        title: Text,
        text: Text = "",
        *,
        action: Text | None = None,
        closable: bool = True,
        auto_dismiss_ms: int | None = None,
    ) -> None:
        """Hiện thông báo; `action` là chữ của nút ở hàng dưới (None: không có nút).

        Thanh chưa có cha thì không tự mở thành cửa sổ riêng (`_set_shown`): đặt vào layout trước rồi
        mới gọi, hoặc tự `show()`.
        """
        was_open = self._open
        old_action = None if self.action_button.isHidden() else self.action_button.text()
        old_key = (self._level, self._title, self._text, old_action)
        self._level = InfoLevel(level)
        self._sources = (title, text, action)
        self._language = i18n.current_language()
        self._apply_sources()
        self.action_button.setVisible(action is not None)
        self.close_button.setVisible(closable)
        self._refresh_icon()
        self.retranslate()
        self._open = True
        new_action = None if self.action_button.isHidden() else self.action_button.text()
        new_key = (self._level, self._title, self._text, new_action)
        parent = self.parentWidget()
        if self._floating:
            if parent is not None:
                self.setVisible(True)
                if self._on_reposition is not None:
                    self._on_reposition()
                else:
                    self.position_floating()
                self.raise_()
            else:
                _set_shown(self, True)
        elif parent is None:
            _set_shown(self, True)
        else:
            token = motion.NORMAL if parent.isVisible() else motion.INSTANT
            if self.isHidden() and self._height.expanded:  # bị ẩn từ ngoài: mở lại hẳn
                self._height.expand(token)
            else:  # đang mở và đứng yên: chỉ đổi nội dung
                self._height.set_expanded(True, token)
        self._auto_timer.stop()
        self._auto_ms = _resolve_auto_dismiss_ms(
            self._level, action=action, closable=closable, override_ms=auto_dismiss_ms
        )
        if self._auto_ms > 0 and not self._is_paused():
            self._auto_timer.start(self._auto_ms)
        self.update()
        # Cố gắng tốt nhất: có HĐH không chuyển Alert tới trình đọc màn hình; tên mức vẫn ở accessibleName.
        # Chỉ phát Alert khi thanh vừa mở hoặc nội dung/mức thay đổi thực sự để tránh phát âm lặp lại.
        if not was_open or new_key != old_key:
            with contextlib.suppress(Exception):
                QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.Alert))

    def clear(self) -> None:
        """Đóng thanh (`is_open` False ngay), không phát `dismissed`."""
        self._close()

    def retranslate(self) -> None:
        self.close_button.set_label(QCoreApplication.translate("Widgets", "Đóng thông báo"))
        self.setAccessibleName(f"{_level_name(self._level)}: {self._title}")
        self.setAccessibleDescription(self._text)

    def _apply_sources(self) -> None:
        title, text, action = self._sources
        self._title, self._text = texts.resolve(title), texts.resolve(text)
        self.title_label.setText(self._title)
        self.text_label.setText(self._text)
        self.text_label.setVisible(bool(self._text))
        self.action_button.setText(texts.resolve(action) if action is not None else "")

    def _retranslate_message(self) -> None:
        """Sau `LanguageChange`: câu dựng bằng hàm thì dịch lại; câu dịch sẵn của ngôn ngữ cũ thì ẩn."""
        language = i18n.current_language()
        if not self.is_open or self._language == language:
            return
        if all(callable(source) or not source for source in self._sources):
            self._language = language
            self._apply_sources()
            self.retranslate()
            if self._floating and self._on_reposition is not None:
                self._on_reposition()
        else:
            self.clear()

    def _on_close(self) -> None:
        self._close()
        self.dismissed.emit()

    def _close(self) -> None:
        self._auto_timer.stop()
        self._auto_ms = 0
        self._open = False
        self._move_focus_out()
        if self._floating:
            self.setVisible(False)
            return
        if self.parentWidget() is None:  # mở bằng `_set_shown`, không qua animator: đóng tức thì
            self._height.collapse(motion.INSTANT)
            return
        token = motion.INSTANT if self.isWindow() or not self.isVisible() else motion.NORMAL
        self._height.set_expanded(False, token)  # đang thu dở thì không chạy lại

    def _has_focus_inside(self) -> bool:
        focus = QApplication.focusWidget()
        return focus is not None and (focus is self or self.isAncestorOf(focus))

    def _is_paused(self) -> bool:
        return self._hovered or self._has_focus_inside()

    def _maybe_resume_auto_dismiss(self) -> None:
        if "_auto_timer" not in self.__dict__:
            return
        if (
            self._open
            and self._auto_ms > 0
            and _auto_dismiss_enabled
            and not self._is_paused()
            and self.isVisible()
        ):
            self._auto_timer.start(min(self._auto_ms, _AUTO_DISMISS_RESUME_MS))

    def _on_auto_dismiss(self) -> None:
        if not self._open or self._is_paused():
            return
        self._on_close()

    def event(self, event: QEvent) -> bool:
        if "_auto_timer" in self.__dict__:
            etype = event.type()
            if etype in (QEvent.Type.HoverEnter, QEvent.Type.Enter):
                self._hovered = True
                self._auto_timer.stop()
            elif etype in (QEvent.Type.HoverLeave, QEvent.Type.Leave):
                self._hovered = False
                self._maybe_resume_auto_dismiss()
        return super().event(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if "_auto_timer" in self.__dict__:
            etype = event.type()
            if etype == QEvent.Type.FocusIn:
                self._auto_timer.stop()
            elif etype == QEvent.Type.FocusOut:
                QTimer.singleShot(0, self, self._maybe_resume_auto_dismiss)
        return super().eventFilter(watched, event)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if "_auto_timer" in self.__dict__:
            self._auto_timer.stop()
            self._hovered = False

    def _move_focus_out(self) -> None:
        """Tiêu điểm đang trong thanh → widget kế tiếp ngoài thanh trong chuỗi Tab của cùng cửa sổ (hiện,
        bật, nhận Tab); không có thì bỏ tiêu điểm. Thanh đang thu về vẫn hiện nên phải dời trước."""
        focus = self.window().focusWidget()
        if focus is None or not (focus is self or self.isAncestorOf(focus)):
            return
        window = self.window()
        tab = Qt.FocusPolicy.TabFocus.value
        candidate = focus.nextInFocusChain()
        seen = 0
        while candidate is not None and candidate is not focus and seen < 10_000:
            seen += 1
            if (
                candidate is not self
                and not self.isAncestorOf(candidate)
                and candidate.window() is window
                and candidate.isVisible()
                and candidate.isEnabled()
                and candidate.focusPolicy().value & tab
            ):
                candidate.setFocus(Qt.FocusReason.TabFocusReason)
                return
            candidate = candidate.nextInFocusChain()
        focus.clearFocus()

    def _refresh_icon(self) -> None:
        t = theme.tokens_for(self)
        color = _info_colors(t, self._level)[1]
        self.icon_label.setPixmap(
            icons.pixmap(_INFO_ICONS[self._level], _ICON_SIZE, color, self.devicePixelRatioF())
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        if self._floating:
            background = t.surface_raised
            edge = t.border_strong
        else:
            background, edge = _info_colors(t, self._level)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self._floating:
                # Bóng đổ nhẹ dẫn xuất từ token màu để toast tách khỏi nền luồng chat.
                dark = theme.is_dark_palette(self.palette())
                shadow = QColor(t.surface if dark else t.text)
                shadow.setAlpha(110 if dark else 28)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(shadow)
                painter.drawRoundedRect(
                    QRectF(self.rect()).adjusted(1.5, 2.5, -1.5, -0.5),
                    theme.RADIUS_CARD,
                    theme.RADIUS_CARD,
                )
            painter.setPen(QPen(edge, 1))
            painter.setBrush(background)
            inset = 2.0 if self._floating else 0.5
            bottom_inset = 3.0 if self._floating else 0.5
            rect = QRectF(self.rect()).adjusted(inset, 0.5, -inset, -bottom_inset)
            painter.drawRoundedRect(rect, theme.RADIUS_CARD, theme.RADIUS_CARD)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        # Phòng thủ: đang dựng, hay đang hủy mà GC đã dọn thuộc tính Python trong khi đối tượng C++ còn
        # chờ `deleteLater` và vẫn nhận sự kiện (từng gặp khi `HeightAnimator._widget` giữ mạnh thanh,
        # tạo vòng tham chiếu; nay animator chỉ giữ tham chiếu yếu): bỏ qua.
        if "_height" not in self.__dict__:
            return
        if event.type() in (*_PALETTE_EVENTS, QEvent.Type.DevicePixelRatioChange):
            self._refresh_icon()
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()
            self._retranslate_message()


# ---- EmptyState --------------------------------------------------------------------------------


class _IconBadge(QWidget):
    """Vòng tròn 56 px nền `accent_subtle`, icon `accent_text` ở giữa."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.icon_name = "info"
        self.setFixedSize(_EMPTY_BADGE, _EMPTY_BADGE)

    def icon_size(self) -> int:
        return 24 if 24 in icons.SIZES[self.icon_name] else 20

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        size = self.icon_size()
        pm = icons.pixmap(self.icon_name, size, t.accent_text, self.devicePixelRatioF())
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(t.accent_subtle)
            painter.drawEllipse(QRectF(0, 0, _EMPTY_BADGE, _EMPTY_BADGE))
            if not pm.isNull():
                offset = (_EMPTY_BADGE - size) / 2
                painter.drawPixmap(QPointF(offset, offset), pm)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in _PALETTE_EVENTS:
            self.update()


class EmptyState(QWidget):
    """Màn rỗng căn giữa: icon, tiêu đề, mô tả, nút chính, nút phụ tùy chọn và khe nội dung mở rộng."""

    action_triggered = Signal()
    secondary_action_triggered = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = ""
        self.content = QWidget(self)
        self.content.setObjectName("emptyStateContent")
        # Căn giữa bằng stretch hai bên, không dùng cờ căn lề: có cờ căn lề thì Qt đặt khối theo sizeHint
        # và bỏ qua heightForWidth của nhãn xuống dòng, khoảng cách bị ép và chữ bị cắt.
        self.content.setMaximumWidth(_EMPTY_MAX_WIDTH)
        self.content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        self.icon_badge = _IconBadge(self.content)
        self.illustration = Illustration(parent=self.content)  # trang trí, ẩn tới khi icon có cảnh
        self.illustration.setVisible(False)
        self.title_label = _plain_label(self.content)
        self.title_label.setFont(theme.font_for(theme.TextStyle.SECTION, self.title_label.font()))
        self.text_label = _plain_label(self.content)
        self.text_label.setProperty(theme.TONE_PROPERTY, "muted")
        for label in (self.title_label, self.text_label):
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            label.setTextInteractionFlags(_TEXT_FLAGS)
            label.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.action_button = AnimatedButton("", self.content, primary=True)
        self.action_button.setObjectName("emptyActionButton")
        self.action_button.setProperty(theme.PRIMARY_PROPERTY, True)
        self.action_button.clicked.connect(self.action_triggered)
        self.secondary_button = AnimatedButton("", self.content)
        self.secondary_button.setObjectName("emptySecondaryButton")
        self.secondary_button.clicked.connect(self.secondary_action_triggered)
        self.secondary_button.setVisible(False)

        self._extra_host = QWidget(self.content)
        self._extra_host.setObjectName("emptyExtraHost")
        self.extra_layout = QVBoxLayout(self._extra_host)
        self.extra_layout.setContentsMargins(0, theme.SPACING[2], 0, 0)
        self.extra_layout.setSpacing(theme.SPACING[1])
        self._extra_host.setVisible(False)

        column = QVBoxLayout(self.content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.icon_badge, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self.illustration, 0, Qt.AlignmentFlag.AlignHCenter)  # chỉ một trong hai hiện
        column.addSpacing(theme.SPACING[3])
        column.addWidget(self.title_label)
        column.addSpacing(theme.SPACING[1])
        column.addWidget(self.text_label)
        self._button_gap = theme.SPACING[3]
        column.addSpacing(self._button_gap)
        buttons_row = QHBoxLayout()
        buttons_row.setContentsMargins(0, 0, 0, 0)
        buttons_row.setSpacing(theme.SPACING[1])
        buttons_row.addStretch(1)
        buttons_row.addWidget(self.action_button)
        buttons_row.addWidget(self.secondary_button)
        buttons_row.addStretch(1)
        column.addLayout(buttons_row)
        column.addWidget(self._extra_host)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(self.content, 1000)  # lấy hết chỗ tới 360 px, phần thừa chia đều hai stretch
        row.addStretch(1)
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

        self.text_label.setVisible(False)
        self.action_button.setVisible(False)
        self.setFocusProxy(self.focus_target())

    def set_content(self, icon_name: str, title: str, text: str = "", *, action: str | None = None) -> None:
        """Đặt nội dung; `action` là chữ của nút chính (None: không có nút); icon lạ → KeyError.

        Icon có cảnh minh họa (`illustrations.scene_for_icon`) thì hiện minh họa thay vòng tròn icon."""
        icons.SIZES[icon_name]  # tên lạ → KeyError
        self.icon_badge.icon_name = icon_name
        self.icon_badge.update()
        scene = scene_for_icon(icon_name)
        if scene is not None:
            self.illustration.set_scene(scene)  # đặt cảnh trước khi hiện: hiện lần đầu mới chạy
        self.icon_badge.setVisible(scene is None)
        self.illustration.setVisible(scene is not None)
        self._title = title
        self.title_label.setText(title)
        self.text_label.setText(text)
        self.text_label.setVisible(bool(text))
        self.action_button.setText(action or "")
        self.action_button.setVisible(action is not None)
        self.setAccessibleName(title)
        self.setFocusProxy(self.focus_target())

    def set_secondary_action(self, text: str | None) -> None:
        """Đặt chữ nút phụ cạnh nút chính (None: ẩn nút phụ)."""
        self.secondary_button.setText(text or "")
        self.secondary_button.setVisible(bool(text))
        if text:
            self.secondary_button.setAccessibleName(text)

    def add_extra_widget(self, widget: QWidget) -> None:
        """Gắn widget phụ dưới hàng nút (thẻ phát hiện máy sống, thẻ khởi đầu)."""
        self.extra_layout.addWidget(widget)
        self._extra_host.setVisible(True)

    def focus_target(self) -> QWidget:
        """Nút chính nếu đang có, không thì tiêu đề."""
        return self.action_button if not self.action_button.isHidden() else self.title_label

    def retranslate(self) -> None:
        """Chữ do bên gọi dịch (`set_content`); không có chữ đặt sẵn."""

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


# ---- PageHeader --------------------------------------------------------------------------------


class PageHeader(QWidget):
    """Đầu trang: nút “Quay lại”, tiêu đề, chỗ cho widget bên phải; đường kẻ dưới."""

    back_requested = Signal()

    def __init__(self, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.back_button = IconButton(
            "chevron_left",
            QCoreApplication.translate("Widgets", "Quay lại"),
            self,
            shortcut=shortcuts.sequence(shortcuts.Shortcut.BACK),
            show_text=True,
        )
        self.back_button.clicked.connect(self.back_requested)
        self.title_label = _plain_label(self)
        self.title_label.setFont(theme.font_for(theme.TextStyle.SECTION, self.title_label.font()))
        self.title_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # tên trang đã đọc qua tên của trang
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(theme.SPACING[3], 12, theme.SPACING[3], 12)
        self._layout.setSpacing(theme.SPACING[1])
        self._layout.addWidget(self.back_button)
        self._layout.addWidget(self.title_label, 1)
        self._chrome_right_inset = 0
        self.set_title(title)

    def set_chrome_right_inset(self, inset: int) -> None:
        """Chừa khoảng trống bên phải cho cụm nút cửa sổ khi tích hợp thanh tiêu đề."""
        value = max(0, int(inset))
        if self._chrome_right_inset != value:
            self._chrome_right_inset = value
            self._layout.setContentsMargins(theme.SPACING[3], 12, theme.SPACING[3] + value, 12)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)
        self.title_label.setAccessibleName(title)

    def add_trailing(self, widget: QWidget) -> None:
        """Thêm `widget` vào cuối hàng, bên phải tiêu đề (ví dụ ô “Nhập IP…”)."""
        self._layout.addWidget(widget)

    def retranslate(self) -> None:
        self.back_button.set_label(QCoreApplication.translate("Widgets", "Quay lại"))

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        try:
            inset = 16
            if self.width() > inset * 2:
                edge = QColor(theme.tokens_for(self).border)
                edge.setAlpha(155)
                pen = QPen(edge, 1.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                y = self.height() - 1
                painter.drawLine(inset, y, self.width() - inset, y)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in _PALETTE_EVENTS:
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


def style_confirm_box(
    box: QMessageBox,
    parent: QWidget | None,
    *,
    action_button: QAbstractButton | None = None,
    danger: bool = False,
) -> None:
    """Đồng bộ giao diện `QMessageBox`: bỏ icon hệ thống, chuẩn hóa cỡ chữ, làm tối nền và tô nút chính."""
    box.setProperty(theme.CONFIRM_BOX_PROPERTY, True)
    box_style = box.style()
    if box_style is not None:
        box_style.unpolish(box)
        box_style.polish(box)
    box.update()
    box.setIcon(QMessageBox.Icon.NoIcon)
    body_font = theme.font_for(theme.TextStyle.BODY, QApplication.font())
    box.setFont(body_font)
    for child in (*box.findChildren(QLabel), *box.findChildren(QCheckBox)):
        child.setFont(body_font)
    motion.dim_parent_on_show(box, parent)
    if action_button is not None:
        action_button.setProperty(theme.DANGER_PROPERTY if danger else theme.PRIMARY_PROPERTY, True)
        st = action_button.style()
        if st is not None:
            st.unpolish(action_button)
            st.polish(action_button)
        action_button.update()
