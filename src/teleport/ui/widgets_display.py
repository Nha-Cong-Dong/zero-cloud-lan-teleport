"""Nút icon, badge trạng thái, avatar thiết bị và khung bong bóng chat cho `teleport.ui.widgets`."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QHideEvent,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QStyle,
    QStyleOptionToolButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from teleport.ui import icons, motion, theme
from teleport.ui.buttons import ButtonLevels, strip_interaction_state
from teleport.ui.theme import Tokens
from teleport.ui.widgets_base import (
    _BADGE_DOT,
    _ICON_SIZE,
    _OFFLINE_ICON_OPACITY,
    _PALETTE_EVENTS,
    BUBBLE_MAX_RATIO,
    ICON_BUTTON_SIZE,
    _check_label,
    _demibold,
    _plain_label,
    _repolish,
    _set_shown,
    _unit,
    _weak,
    safe_tooltip,
)


class IconButton(QToolButton):
    """Nút icon có tên cho trình đọc màn hình và tooltip bắt buộc (xem docstring module)."""

    def __init__(
        self,
        icon_name: str,
        label: str,
        parent: QWidget | None = None,
        *,
        shortcut: QKeySequence | None = None,
        show_text: bool = False,
    ) -> None:
        # Kiểm trước `super().__init__`: ném lỗi sau đó thì nút C++ nằm lại trong `parent` như widget mồ côi.
        icons.file_name(icon_name, _ICON_SIZE)  # tên lạ → KeyError ngay khi dựng
        _check_label(label)
        super().__init__(parent)
        self._icon_name = icon_name
        self._label = ""
        self._shortcut = QKeySequence(shortcut) if shortcut is not None else None
        self.setProperty(theme.ICON_BUTTON_PROPERTY, True)
        self.setProperty(theme.ICON_BUTTON_TEXT_PROPERTY, bool(show_text))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAutoRaise(True)
        self.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
        if show_text:
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.setMinimumHeight(ICON_BUTTON_SIZE)
        else:
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            self.setFixedSize(ICON_BUTTON_SIZE, ICON_BUTTON_SIZE)
        self._show_text = show_text
        self._icon_color: QColor | None = None
        self._icon_key: tuple[str, int, int] | None = None
        self._icon_dirty = False
        self._levels = ButtonLevels(self)
        self.set_label(label)
        self._refresh_icon()

    def hover_level(self) -> float:
        return self._levels.hover

    def press_level(self) -> float:
        return self._levels.press

    @property
    def icon_name(self) -> str:
        return self._icon_name

    @property
    def label(self) -> str:
        return self._label

    def set_label(self, label: str) -> None:
        """Đổi nhãn (tên cho trình đọc màn hình, tooltip, chữ khi `show_text`); rỗng → ValueError."""
        _check_label(label)
        self._label = label
        self.setAccessibleName(label)
        if self._show_text:
            self.setText(label)
        self._update_tooltip()

    def set_icon_name(self, name: str) -> None:
        """Đổi icon (ví dụ ⏸ ↔ ▶); tên lạ → KeyError."""
        icons.file_name(name, _ICON_SIZE)
        self._icon_name = name
        self._refresh_icon()

    def retranslate(self) -> None:
        """Nhãn do bên gọi dịch (`set_label`); ở đây chỉ dựng lại tooltip (tên phím có thể đổi)."""
        self._update_tooltip()

    def _update_tooltip(self) -> None:
        text = self._label
        if self._shortcut is not None and not self._shortcut.isEmpty():
            text = f"{text} ({self._shortcut.toString(QKeySequence.SequenceFormat.NativeText)})"
        self.setToolTip(safe_tooltip(text))

    def set_icon_color(self, color: QColor | None) -> None:
        """Ghi đè màu icon khi nút nằm trên bề mặt tương phản đảo (None = theo token mặc định)."""
        if color != self._icon_color:
            self._icon_color = color
            self._refresh_icon()

    def _refresh_icon(self) -> None:
        self._icon_dirty = False
        t = theme.tokens_for(self)
        fg = self._icon_color if self._icon_color is not None else t.text
        key = (self._icon_name, fg.rgba(), t.text_muted.rgba())
        if key == self._icon_key:
            return
        self._icon_key = key
        self.setIcon(icons.icon(self._icon_name, _ICON_SIZE, fg, t.text_muted))

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)  # type: ignore[arg-type]
        if self._icon_dirty:
            self._refresh_icon()

    def event(self, event: QEvent) -> bool:
        levels = self.__dict__.get("_levels")  # None khi đang dựng hay đang hủy
        if levels is not None:
            levels.on_event(event)
        return super().event(event)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._levels.reset()

    def paintEvent(self, event: QPaintEvent) -> None:
        opt = QStyleOptionToolButton()
        self.initStyleOption(opt)
        opt.state = strip_interaction_state(opt.state)
        painter = QPainter(self)
        try:
            h, p = self._levels.hover, self._levels.press
            if (h > 0.0 or p > 0.0) and self.isEnabled():
                t = theme.tokens_for(self)
                clear = QColor(t.selected)
                clear.setAlpha(0)
                color = theme.blend(theme.blend(clear, t.selected, h), t.border, p)
                painter.save()
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                radius = (
                    min(self.width(), self.height()) / 2.0
                    if self.property("sideCircleAction") == "true"
                    else float(theme.RADIUS_CONTROL)
                )
                painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
                painter.restore()
            self.style().drawComplexControl(QStyle.ComplexControl.CC_ToolButton, opt, painter, self)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if "_show_text" not in self.__dict__:  # đang dựng, hay đang hủy (GC đã dọn thuộc tính Python)
            return
        if event.type() in _PALETTE_EVENTS:
            if self.isVisible():
                self._refresh_icon()
                self.update()
            else:
                self._icon_dirty = True
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


# ---- StatusBadge -------------------------------------------------------------------------------


class BadgeTone(StrEnum):
    SUCCESS = "success"
    BUSY = "busy"
    WARNING = "warning"
    MUTED = "muted"


# tone của badge → `TONE_PROPERTY` của nhãn
_BADGE_LABEL_TONE = {
    BadgeTone.SUCCESS: "success",
    BadgeTone.BUSY: "accent",
    BadgeTone.WARNING: "warning",
    BadgeTone.MUTED: "muted",
}


class _BadgeDot(QWidget):
    """Chấm 8 px của `StatusBadge`."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.tone = BadgeTone.MUTED
        self.previous: BadgeTone | None = None  # kiểu cũ khi đang mờ chéo
        self.progress = 1.0
        self.setFixedSize(_BADGE_DOT, _BADGE_DOT)

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            previous, m = self.previous, self.progress
            if previous is None or previous is self.tone or m >= 1.0:
                self._paint_tone(painter, self.tone, t)  # đường tĩnh
            else:
                m = max(0.0, m)
                painter.setOpacity(1.0 - m)
                self._paint_tone(painter, previous, t)
                painter.setOpacity(m)
                self._paint_tone(painter, self.tone, t)
        finally:
            painter.end()

    @staticmethod
    def _paint_tone(painter: QPainter, tone: BadgeTone, t: Tokens) -> None:
        rect = QRectF(0, 0, _BADGE_DOT, _BADGE_DOT)
        if tone is BadgeTone.MUTED:
            painter.setPen(QPen(t.offline, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(rect.adjusted(1, 1, -1, -1))
        else:
            color = {
                BadgeTone.SUCCESS: t.success,
                BadgeTone.BUSY: t.accent_strong,
                BadgeTone.WARNING: t.warning,
            }[tone]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(rect)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in _PALETTE_EVENTS:
            self.update()


class StatusBadge(QWidget):
    """Trạng thái bằng chấm và chữ (“Sẵn sàng nhận”, “Đang truyền”…); chữ rỗng thì ẩn."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tone = BadgeTone.MUTED
        self._text = ""
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.SPACING[0])
        self.dot = _BadgeDot(self)
        self.label = _plain_label(self)
        self.label.setFont(_demibold(theme.font_for(theme.TextStyle.CAPTION, self.label.font())))
        self.label.setProperty(theme.TONE_PROPERTY, _BADGE_LABEL_TONE[self._tone])
        layout.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.label, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addStretch(1)
        self.setVisible(False)

    @property
    def tone(self) -> BadgeTone:
        return self._tone

    @property
    def text(self) -> str:
        return self._text

    def dot_progress(self) -> float:
        """Tiến độ mờ chéo của chấm (1 khi đứng yên)."""
        return self.dot.progress

    def set_status(self, tone: BadgeTone, text: str) -> None:
        """Đặt trạng thái; `text` rỗng thì ẩn cả badge, có chữ thì hiện lại.

        Badge chưa có cha thì không tự mở thành cửa sổ riêng (`_set_shown`): đặt vào layout trước rồi
        mới gọi, hoặc tự `show()`. Tone đổi khi badge đang hiện: chấm mờ chéo (`motion.FAST`).
        """
        new_tone = BadgeTone(tone)
        old_tone = self._tone
        visible = self.isVisible()  # trước `_set_shown`
        self._tone = new_tone
        self._text = text
        self.dot.tone = new_tone
        if new_tone is not old_tone:
            if visible:
                self.dot.previous = old_tone
                self.dot.progress = 0.0
                token = motion.FAST
            else:
                token = motion.INSTANT
            motion.animate_value(
                self,
                self.dot.progress,
                1.0,
                token,
                _weak(self._set_dot_progress),
                key="tone",
                on_finished=_weak(self._end_dot_fade),
            )
        self.dot.update()
        self.label.setText(text)
        self.label.setProperty(theme.TONE_PROPERTY, _BADGE_LABEL_TONE[self._tone])
        _repolish(self.label)
        self.setAccessibleName(text)
        _set_shown(self, bool(text))

    def retranslate(self) -> None:
        """Chữ do bên gọi dịch (`set_status`); không có chữ đặt sẵn."""

    def _set_dot_progress(self, value: Any) -> None:
        self.dot.progress = _unit(value)
        self.dot.update()

    def _end_dot_fade(self) -> None:
        self.dot.previous = None
        self.dot.progress = 1.0
        self.dot.update()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


# ---- Avatar ------------------------------------------------------------------------------------


class Presence(StrEnum):
    ONLINE = "online"
    BUSY = "busy"
    OFFLINE = "offline"
    NONE = "none"


class AvatarKind(StrEnum):
    """Loại máy; giá trị trùng tên icon trong `icons.NAMES`."""

    DESKTOP = "desktop"
    LAPTOP = "laptop"
    PHONE = "phone"


_RING_TOKENS = frozenset({"surface", "sidebar", "surface_raised", "selected"})


def _dot_style(presence: Presence, tokens: Tokens) -> tuple[QColor, float, float]:
    """(màu ruột, độ rỗng, alpha) của chấm. NONE: alpha 0, màu ruột do bên chuyển tới/từ quyết định."""
    if presence is Presence.ONLINE:
        return QColor(tokens.success), 0.0, 1.0
    if presence is Presence.BUSY:
        return QColor(tokens.accent_strong), 0.0, 1.0
    if presence is Presence.OFFLINE:
        return QColor(tokens.offline), 1.0, 1.0
    return QColor(tokens.offline), 0.0, 0.0


def _icon_opacity(presence: Presence) -> float:
    return _OFFLINE_ICON_OPACITY if presence is Presence.OFFLINE else 1.0


def paint_avatar(
    painter: QPainter,
    rect: QRectF,
    *,
    kind: AvatarKind,
    presence: Presence,
    emphasis: bool,
    ring: QColor,
    tokens: Tokens,
    dpr: float,
    previous: Presence | None = None,
    progress: float = 1.0,
) -> None:
    """Vẽ avatar (hình tròn, icon loại máy, chấm trạng thái) vào `rect`; dùng chung cho delegate.

    Hình tròn đường kính `min(rect.width, rect.height)`, căn giữa `rect`. `ring` là màu nền nằm sau
    avatar (vành của chấm). `previous` / `progress`: đang chuyển màu chấm từ `previous` (xem docstring
    module); mặc định vẽ hình tĩnh. Lưu và khôi phục trạng thái của `painter`.
    """
    d = min(rect.width(), rect.height())
    if d <= 0:
        return
    if previous is not None and Presence(previous) is not presence and progress < 1.0:
        _paint_avatar_fading(
            painter,
            rect,
            d,
            kind,
            Presence(previous),
            presence,
            max(0.0, progress),
            emphasis,
            ring,
            tokens,
            dpr,
        )
        return
    circle = QRectF(rect.center().x() - d / 2, rect.center().y() - d / 2, d, d)
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if emphasis:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(tokens.accent)
            painter.drawEllipse(circle)
            icon_color = tokens.accent_text
        else:
            painter.setPen(QPen(tokens.border, 1))
            painter.setBrush(tokens.surface_raised)
            painter.drawEllipse(circle.adjusted(0.5, 0.5, -0.5, -0.5))
            icon_color = tokens.text_muted

        icon_name = str(AvatarKind(kind))
        size = 24 if d >= 44 and 24 in icons.SIZES[icon_name] else 20
        pm = icons.pixmap(icon_name, size, icon_color, dpr)
        if not pm.isNull():
            painter.save()
            if presence is Presence.OFFLINE:
                painter.setOpacity(_OFFLINE_ICON_OPACITY)
            center = circle.center()
            painter.drawPixmap(QPointF(center.x() - size / 2, center.y() - size / 2), pm)
            painter.restore()

        if presence is not Presence.NONE:
            dot = max(9, round(d * 0.29))
            # Lệch ra ngoài hình tròn 1 px như mockup, nhưng không ra khỏi `rect` (sẽ bị cắt).
            right = min(circle.right() + 1, rect.right())
            bottom = min(circle.bottom() + 1, rect.bottom())
            outer = QRectF(right - dot, bottom - dot, dot, dot)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ring)
            painter.drawEllipse(outer)
            inner = outer.adjusted(2, 2, -2, -2)
            if presence is Presence.OFFLINE:
                painter.setBrush(tokens.offline)
                painter.drawEllipse(inner)
                painter.setBrush(ring)
                painter.drawEllipse(inner.adjusted(2, 2, -2, -2))
            else:
                painter.setBrush(tokens.success if presence is Presence.ONLINE else tokens.accent_strong)
                painter.drawEllipse(inner)
    finally:
        painter.restore()


def _paint_avatar_fading(
    painter: QPainter,
    rect: QRectF,
    d: float,
    kind: AvatarKind,
    previous: Presence,
    presence: Presence,
    m: float,
    emphasis: bool,
    ring: QColor,
    tokens: Tokens,
    dpr: float,
) -> None:
    """`paint_avatar` giữa lúc chuyển chấm `previous` → `presence` ở mức `m` ∈ [0, 1)."""
    circle = QRectF(rect.center().x() - d / 2, rect.center().y() - d / 2, d, d)
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if emphasis:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(tokens.accent)
            painter.drawEllipse(circle)
            icon_color = tokens.accent_text
        else:
            painter.setPen(QPen(tokens.border, 1))
            painter.setBrush(tokens.surface_raised)
            painter.drawEllipse(circle.adjusted(0.5, 0.5, -0.5, -0.5))
            icon_color = tokens.text_muted

        icon_name = str(AvatarKind(kind))
        size = 24 if d >= 44 and 24 in icons.SIZES[icon_name] else 20
        pm = icons.pixmap(icon_name, size, icon_color, dpr)
        if not pm.isNull():
            painter.save()
            start, end = _icon_opacity(previous), _icon_opacity(presence)
            icon_opacity = start + (end - start) * m
            if icon_opacity < 1.0:
                painter.setOpacity(icon_opacity)
            center = circle.center()
            painter.drawPixmap(QPointF(center.x() - size / 2, center.y() - size / 2), pm)
            painter.restore()

        fill_prev, hole_prev, alpha_prev = _dot_style(previous, tokens)
        fill_cur, hole_cur, alpha_cur = _dot_style(presence, tokens)
        if previous is Presence.NONE:
            fill_prev = fill_cur
        if presence is Presence.NONE:
            fill_cur = fill_prev
        alpha = alpha_prev + (alpha_cur - alpha_prev) * m
        if alpha <= 0.0:
            return
        hole = hole_prev + (hole_cur - hole_prev) * m
        dot = max(9, round(d * 0.29))
        right = min(circle.right() + 1, rect.right())
        bottom = min(circle.bottom() + 1, rect.bottom())
        outer = QRectF(right - dot, bottom - dot, dot, dot)
        painter.setOpacity(painter.opacity() * alpha)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ring)
        painter.drawEllipse(outer)
        inner = outer.adjusted(2, 2, -2, -2)
        painter.setBrush(theme.blend(fill_prev, fill_cur, m))
        painter.drawEllipse(inner)
        if hole > 0.0:
            hole_color = QColor(ring)
            hole_color.setAlphaF(ring.alphaF() * hole)
            painter.setBrush(hole_color)
            painter.drawEllipse(inner.adjusted(2, 2, -2, -2))
    finally:
        painter.restore()


def avatar_kind_for_os(os_name: str | None) -> AvatarKind:
    """Ánh xạ chuỗi hệ điều hành trên dây (`windows`/`macos`/`linux`/`android`/`ios`) sang `AvatarKind`."""
    low = (os_name or "").strip().lower()
    if low in ("android", "ios"):
        return AvatarKind.PHONE
    if low == "macos":
        return AvatarKind.LAPTOP
    return AvatarKind.DESKTOP


class DeviceAvatar(QWidget):
    """Avatar tròn cỡ cố định; chỉ để trang trí trừ khi bên gọi đặt tên (`set_label`)."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        diameter: int = 38,
        kind: AvatarKind = AvatarKind.DESKTOP,
        presence: Presence = Presence.NONE,
        emphasis: bool = False,
        ring: str = "surface",
    ) -> None:
        if diameter < 24:
            raise ValueError(f"đường kính avatar phải ≥ 24: {diameter}")
        self._check_ring(ring)
        super().__init__(parent)
        self._diameter = diameter
        self._kind = AvatarKind(kind)
        self._presence = Presence(presence)
        self._previous: Presence | None = None  # chấm cũ khi đang chuyển màu
        self._progress = 1.0
        self._emphasis = emphasis
        self._ring = ring
        self.setFixedSize(diameter, diameter)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    @staticmethod
    def _check_ring(ring: str) -> None:
        if ring not in _RING_TOKENS:
            raise ValueError(f"ring phải là một trong {sorted(_RING_TOKENS)}: {ring!r}")

    @property
    def diameter(self) -> int:
        return self._diameter

    @property
    def kind(self) -> AvatarKind:
        return self._kind

    @property
    def presence(self) -> Presence:
        return self._presence

    @property
    def emphasis(self) -> bool:
        return self._emphasis

    @property
    def ring(self) -> str:
        return self._ring

    def set_kind(self, kind: AvatarKind) -> None:
        self._kind = AvatarKind(kind)
        self.update()

    def set_presence(self, presence: Presence, *, animate: bool = True) -> None:
        """Đổi chấm; khác giá trị cũ, `animate` và avatar đang hiện thì chuyển màu (`motion.FAST`)."""
        new = Presence(presence)
        old = self._presence
        if new is old:
            return
        self._presence = new
        if animate and self.isVisible():
            self._previous = old
            self._progress = 0.0
            token = motion.FAST
        else:
            token = motion.INSTANT
        motion.animate_value(
            self,
            self._progress,
            1.0,
            token,
            _weak(self._set_progress),
            key="presence",
            on_finished=_weak(self._end_fade),
        )
        self.update()

    def presence_progress(self) -> float:
        """Tiến độ chuyển màu chấm (1 khi đứng yên)."""
        return self._progress

    def _set_progress(self, value: Any) -> None:
        self._progress = _unit(value)
        self.update()

    def _end_fade(self) -> None:
        self._previous = None
        self._progress = 1.0
        self.update()

    def set_emphasis(self, emphasis: bool) -> None:
        self._emphasis = emphasis
        self.update()

    def set_ring(self, ring: str) -> None:
        self._check_ring(ring)
        self._ring = ring
        self.update()

    def set_label(self, text: str) -> None:
        """Tên cho trình đọc màn hình và tooltip (chữ thuần)."""
        self.setAccessibleName(text)
        self.setToolTip(safe_tooltip(text) if text else "")

    def retranslate(self) -> None:
        """Không có chữ đặt sẵn."""

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        painter = QPainter(self)
        try:
            paint_avatar(
                painter,
                QRectF(self.rect()),
                kind=self._kind,
                presence=self._presence,
                emphasis=self._emphasis,
                ring=getattr(t, self._ring),
                tokens=t,
                dpr=self.devicePixelRatioF(),
                previous=self._previous,
                progress=self._progress,
            )
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in _PALETTE_EVENTS:
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


# ---- Bong bóng chat ----------------------------------------------------------------------------


class Direction(StrEnum):
    OUT = "out"
    IN = "in"


class BubbleEmphasis(StrEnum):
    NONE = "none"
    ATTENTION = "attention"  # lời mời cần trả lời
    DANGER = "danger"  # lỗi / đã hủy


def bubble_path(rect: QRectF, direction: Direction) -> QPainterPath:
    """Hình bong bóng: chữ nhật bo `RADIUS_BUBBLE`, góc dưới phía người gửi bo `RADIUS_BUBBLE_TAIL`
    (OUT: góc dưới phải, IN: góc dưới trái)."""
    big, tail = float(theme.RADIUS_BUBBLE), float(theme.RADIUS_BUBBLE_TAIL)
    limit = min(rect.width(), rect.height()) / 2
    big, tail = min(big, limit), min(tail, limit)
    top_left = top_right = big
    bottom_right = tail if direction is Direction.OUT else big
    bottom_left = tail if direction is Direction.IN else big
    x, y, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    path = QPainterPath()
    path.moveTo(x + top_left, y)
    path.lineTo(r - top_right, y)
    path.arcTo(QRectF(r - 2 * top_right, y, 2 * top_right, 2 * top_right), 90, -90)
    path.lineTo(r, b - bottom_right)
    path.arcTo(QRectF(r - 2 * bottom_right, b - 2 * bottom_right, 2 * bottom_right, 2 * bottom_right), 0, -90)
    path.lineTo(x + bottom_left, b)
    path.arcTo(QRectF(x, b - 2 * bottom_left, 2 * bottom_left, 2 * bottom_left), 270, -90)
    path.lineTo(x, y + top_left)
    path.arcTo(QRectF(x, y, 2 * top_left, 2 * top_left), 180, -90)
    path.closeSubpath()
    return path


class ChatBubble(QFrame):
    """Bong bóng của luồng chat; nội dung đặt qua `body()` (xem docstring module)."""

    def __init__(
        self,
        direction: Direction,
        parent: QWidget | None = None,
        *,
        emphasis: BubbleEmphasis = BubbleEmphasis.NONE,
    ) -> None:
        super().__init__(parent)
        self._direction = Direction(direction)
        self._emphasis = BubbleEmphasis(emphasis)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._side_widget: QWidget | None = None
        self._outer = QHBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 0)
        self._outer.setSpacing(0)
        self._card = QWidget(self)
        self._card.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._body = QVBoxLayout(self._card)
        self._body.setContentsMargins(10, 8, 10, 8)
        self._body.setSpacing(6)
        self._outer.addWidget(self._card, 1)
        self.retranslate()

    @property
    def direction(self) -> Direction:
        return self._direction

    @property
    def emphasis(self) -> BubbleEmphasis:
        return self._emphasis

    def set_emphasis(self, emphasis: BubbleEmphasis) -> None:
        self._emphasis = BubbleEmphasis(emphasis)
        self.update()

    def body(self) -> QVBoxLayout:
        """Layout nội dung của bong bóng (lề 10/8/10/8, giãn dòng 6)."""
        return self._body

    def set_side_actions(self, widget: QWidget) -> None:
        """Đặt khung nút thao tác tròn nổi bên cạnh thẻ bong bóng (vẫn là con của `self`)."""
        self._side_widget = widget
        widget.setParent(self)
        self._outer.setSpacing(6)
        if self._direction is Direction.OUT:
            self._outer.insertWidget(0, widget, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            self._outer.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_card_max_width(self, card_cap: int) -> None:
        """Khóa bề ngang tối đa của `_card` theo `card_cap` để ẩn/hiện nút bên cạnh không làm nhảy dòng."""
        cap = max(1, int(card_cap))
        if self._card.maximumWidth() != cap:
            self._card.setMaximumWidth(cap)

    def _side_content_width(self, *, extra_widgets: tuple[QWidget, ...] = ()) -> int:
        if self._side_widget is None:
            return 0
        lay = self._side_widget.layout()
        if lay is None:
            return max(0, self._side_widget.sizeHint().width())
        extra_set = set(extra_widgets)
        widths: list[int] = []
        for i in range(lay.count()):
            item = lay.itemAt(i)
            w = item.widget() if item is not None else None
            if w is not None and (
                not w.isHidden() or w in extra_set or w.sizePolicy().retainSizeWhenHidden()
            ):
                clamped = max(w.minimumWidth(), min(w.maximumWidth(), w.sizeHint().width()))
                widths.append(max(0, clamped))
        if not widths:
            return 0
        m = lay.contentsMargins()
        return m.left() + m.right() + sum(widths) + max(0, lay.spacing()) * (len(widths) - 1)

    def side_actions_extra_width(
        self,
        *,
        assume_visible: bool = False,
        extra_widgets: tuple[QWidget, ...] = (),
    ) -> int:
        """Bề ngang phần nút nổi bên cạnh (0 nếu không có hay đang ẩn) để `BubbleRow` không bóp thẻ chính."""
        if self._side_widget is None or (self._side_widget.isHidden() and not assume_visible):
            return 0
        width = self._side_content_width(extra_widgets=extra_widgets)
        return (width + self._outer.spacing()) if width > 0 else 0

    def notify_side_actions_changed(
        self,
        *,
        assume_visible: bool = False,
        extra_widgets: tuple[QWidget, ...] = (),
    ) -> None:
        """Đồng bộ ngay `maximumWidth` với `BubbleRow` khi ẩn/hiện cụm nút bên cạnh để tránh giật chớp."""
        parent = self.parentWidget()
        sync = getattr(parent, "sync_bubble_width", None)
        if callable(sync):
            sync(assume_visible=assume_visible, extra_widgets=extra_widgets)

    def set_side_actions_visible(self, visible: bool) -> None:
        """Ẩn/hiện cụm nút bên cạnh theo đúng thứ tự với `maximumWidth` để không nhảy khung hình."""
        if self._side_widget is None or (not self._side_widget.isHidden()) == visible:
            return
        if visible:
            self.notify_side_actions_changed(assume_visible=True)
            self._side_widget.setVisible(True)
        else:
            self._side_widget.setVisible(False)
            self.notify_side_actions_changed()

    def bubble_rect(self) -> QRectF:
        """Vùng vẽ nền/viền bong bóng: luôn ôm đúng `_card`, không loang sang vùng nút bên cạnh."""
        geo = self._card.geometry()
        if geo.width() > 0 and geo.height() > 0:
            return QRectF(geo)
        return QRectF(self.rect())

    def set_summary(self, text: str) -> None:
        """Câu tóm tắt cho trình đọc màn hình (ví dụ “Đang gửi phim-4k.mkv, 62%”)."""
        self.setAccessibleName(text)

    def motion_paint(self) -> tuple[QColor | None, float]:
        """Móc vẽ chuyển động, đọc lúc vẽ: (màu phủ lên nền hay None, độ dày thêm px của viền nhấn).
        Mặc định `(None, 0.0)`: vẽ y như không có chuyển động (lớp con ở `ui.chat_bubbles` ghi đè)."""
        return None, 0.0

    def retranslate(self) -> None:
        if self._direction is Direction.OUT:
            self.setAccessibleDescription(QCoreApplication.translate("Widgets", "Gửi đi"))
        else:
            self.setAccessibleDescription(QCoreApplication.translate("Widgets", "Nhận vào"))

    def _bubble_fill(self, t: theme.Tokens) -> QColor:
        if self._emphasis is BubbleEmphasis.DANGER:
            return t.danger_bg
        if self._direction is Direction.OUT:
            return t.bubble_out
        return t.bubble_in

    def _draws_card_frame(self) -> bool:
        """Lớp con trả False cho bong bóng ảnh thuần không khung nền/viền bên ngoài."""
        return True

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        base_rect = self.bubble_rect()
        tint, extra = self.motion_paint()
        if not self._draws_card_frame():
            if tint is not None:
                clip = QPainterPath()
                clip.addRoundedRect(base_rect.adjusted(0.5, 0.5, -0.5, -0.5), 12.0, 12.0)
                painter = QPainter(self)
                try:
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                    painter.fillPath(clip, tint)
                finally:
                    painter.end()
            return
        pen_color: QColor | None
        if self._emphasis is BubbleEmphasis.ATTENTION:
            pen_color, width = t.accent_strong, 2
        elif self._emphasis is BubbleEmphasis.DANGER:
            pen_color, width = t.danger, 2
        elif self._direction is Direction.IN:
            pen_color, width = t.border, 1
        else:
            pen_color, width = None, 0
        inset = width / 2 if width else 0.5
        path = bubble_path(base_rect.adjusted(inset, inset, -inset, -inset), self._direction)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(self._bubble_fill(t))
            painter.setPen(QPen(pen_color, width) if pen_color is not None else Qt.PenStyle.NoPen)
            painter.drawPath(path)
            if tint is not None:  # phủ màu lên nền rồi vẽ lại viền cho viền giữ nguyên màu
                painter.fillPath(path, tint)
                if pen_color is not None:
                    painter.strokePath(path, QPen(pen_color, width))
            if extra > 0 and pen_color is not None and self._emphasis is not BubbleEmphasis.NONE:
                # Phần dày thêm là vòng thứ hai thụt vào trong: nền và viền gốc không “thở”.
                ring = width + extra / 2
                inner = bubble_path(base_rect.adjusted(ring, ring, -ring, -ring), self._direction)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(pen_color, extra))
                painter.drawPath(inner)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in _PALETTE_EVENTS:
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


class BubbleRow(QWidget):
    """Một hàng của luồng: bong bóng sát phải (OUT) hay sát trái (IN), rộng tối đa 62% hàng."""

    def __init__(self, bubble: ChatBubble, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bubble = bubble
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        if bubble.direction is Direction.OUT:
            layout.addStretch(1)
            layout.addWidget(bubble)
        else:
            layout.addWidget(bubble)
            layout.addStretch(1)

    def enterEvent(self, event: object) -> None:
        set_hover = getattr(self._bubble, "set_row_hovered", None)
        if callable(set_hover):
            set_hover(True)
        super().enterEvent(event)  # type: ignore[arg-type]

    def leaveEvent(self, event: QEvent) -> None:
        set_hover = getattr(self._bubble, "set_row_hovered", None)
        if callable(set_hover):
            set_hover(False)
        super().leaveEvent(event)

    @property
    def bubble(self) -> ChatBubble:
        return self._bubble

    def hasHeightForWidth(self) -> bool:
        return self._bubble.hasHeightForWidth()

    def heightForWidth(self, width: int) -> int:
        if not self._bubble.hasHeightForWidth():
            return super().heightForWidth(width)
        card_cap = max(1, round(width * BUBBLE_MAX_RATIO))
        extra = self._bubble.side_actions_extra_width()
        max_w = min(width, card_cap + extra) if extra > 0 else card_cap
        hint_w = max(self._bubble.minimumSizeHint().width(), self._bubble.sizeHint().width())
        target_w = max(1, min(max_w, hint_w) if hint_w > 0 else max_w)
        return self._bubble.heightForWidth(target_w)

    def sync_bubble_width(
        self,
        row_w: int | None = None,
        *,
        assume_visible: bool = False,
        extra_widgets: tuple[QWidget, ...] = (),
    ) -> None:
        """Cập nhật bề ngang tối đa của bong bóng và thẻ nội dung đồng bộ với nút bên cạnh."""
        width = self.width() if row_w is None else row_w
        if width <= 0:
            return
        card_cap = max(1, round(width * BUBBLE_MAX_RATIO))
        self._bubble.set_card_max_width(card_cap)
        extra = self._bubble.side_actions_extra_width(
            assume_visible=assume_visible, extra_widgets=extra_widgets
        )
        max_w = min(width, card_cap + extra) if extra > 0 else card_cap
        if self._bubble.maximumWidth() != max_w:
            self._bubble.setMaximumWidth(max_w)
            lay = self.layout()
            if lay is not None:
                lay.activate()
        sync_card = getattr(self._bubble, "set_available_card_width", None)
        if callable(sync_card):
            sync_card(card_cap)

    def resizeEvent(self, event: QResizeEvent) -> None:
        self.sync_bubble_width(event.size().width())
        super().resizeEvent(event)
