"""Bong bóng thả file nổi luôn trên màn hình (`FloatingBubble`).

Hiển thị một nút tròn nhỏ (`56×56` px, hình tròn `52` px) bám mép trái/phải màn hình, luôn nổi
trên các cửa sổ khác mà không cướp tiêu điểm hay chạy timer nền (`mvp N3`). Người dùng có thể kéo
thả file/thư mục trực tiếp vào bong bóng để gửi, kéo thả để đổi vị trí (tự hút vào mép gần nhất),
bấm chuột trái để mở cửa sổ chính, hoặc chuột phải để mở menu ngữ cảnh.
"""

from __future__ import annotations

import ctypes
import logging
import math
import sys
import weakref
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QRectF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QContextMenuEvent,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QEnterEvent,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from teleport.ui import icons, logo, motion, send, texts, theme, widgets
from teleport.ui.placement import ScreenArea, screens_now
from teleport.ui.widgets import AvatarKind, Presence, paint_avatar

log = logging.getLogger(__name__)

BUBBLE_SIZE = 56
CIRCLE_DIAMETER = 52
EDGE_MARGIN = 12
DRAG_THRESHOLD = 6
TAG_GAP = 8
TAG_MAX_WIDTH = 200
POPUP_SLIDE_PX = 32

EVENT_SYSTEM_FOREGROUND = 0x0003
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010


def _qt_platform() -> str:
    """Tên backend Qt hiện tại (viết thường); tách seam để test `offscreen` bỏ qua hook native."""
    app = QApplication.instance()
    if not isinstance(app, QGuiApplication):
        return ""
    return app.platformName().lower()


def _screen_distance_sq(x: int, y: int, screen: ScreenArea) -> int:
    dx = max(screen.x - x, 0, x - (screen.x + screen.width - 1))
    dy = max(screen.y - y, 0, y - (screen.y + screen.height - 1))
    return dx * dx + dy * dy


def _target_screen(cx: int, cy: int, screens: Sequence[ScreenArea]) -> ScreenArea:
    for screen in screens:
        if screen.x <= cx < screen.x + screen.width and screen.y <= cy < screen.y + screen.height:
            return screen
    return min(screens, key=lambda s: _screen_distance_sq(cx, cy, s))


def default_position(screens: Sequence[ScreenArea]) -> tuple[int, int]:
    """Vị trí mặc định của bong bóng: góc dưới bên phải màn hình chính."""
    if not screens:
        return (EDGE_MARGIN, EDGE_MARGIN)
    primary = screens[0]
    x = max(primary.x + EDGE_MARGIN, primary.x + primary.width - BUBBLE_SIZE - EDGE_MARGIN)
    y = max(primary.y + EDGE_MARGIN, primary.y + primary.height - BUBBLE_SIZE - EDGE_MARGIN)
    return (x, y)


def snap_to_edge(x: int, y: int, screens: Sequence[ScreenArea]) -> tuple[int, int]:
    """Hút bong bóng vào mép trái hoặc phải của màn hình chứa tâm (hoặc màn hình gần nhất)."""
    if not screens:
        return (max(EDGE_MARGIN, x), max(EDGE_MARGIN, y))
    cx = x + BUBBLE_SIZE // 2
    cy = y + BUBBLE_SIZE // 2
    screen = _target_screen(cx, cy, screens)
    left_x = screen.x + EDGE_MARGIN
    right_x = max(left_x, screen.x + screen.width - BUBBLE_SIZE - EDGE_MARGIN)
    snapped_x = left_x if cx <= screen.x + screen.width / 2 else right_x
    min_y = screen.y + EDGE_MARGIN
    max_y = max(min_y, screen.y + screen.height - BUBBLE_SIZE - EDGE_MARGIN)
    snapped_y = min(max(y, min_y), max_y)
    return (snapped_x, snapped_y)


class _TopmostGuard:
    """Giữ cửa sổ nổi trên cùng bằng sự kiện chuyển cửa sổ của hệ điều hành (0% CPU khi rảnh)."""

    def __init__(self) -> None:
        self._hook: Any = None
        self._callback: Any = None
        self._user32: Any = None
        self._widget_ref: weakref.ref[QWidget] | None = None

    def install(self, widget: QWidget) -> None:
        if self._hook is not None:
            self._widget_ref = weakref.ref(widget)
            return
        if sys.platform != "win32" or _qt_platform() != "windows":
            self._widget_ref = weakref.ref(widget)
            return
        win_hook_ctor = getattr(ctypes, "WINFUNCTYPE", None)
        if win_hook_ctor is None:
            return
        from ctypes import wintypes

        self._widget_ref = weakref.ref(widget)
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.SetWindowPos.argtypes = [
                wintypes.HWND,
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            user32.SetWindowPos.restype = wintypes.BOOL
            proc_type = win_hook_ctor(
                None,
                wintypes.HANDLE,
                wintypes.DWORD,
                wintypes.HWND,
                wintypes.LONG,
                wintypes.LONG,
                wintypes.DWORD,
                wintypes.DWORD,
            )
            user32.SetWinEventHook.argtypes = [
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HMODULE,
                proc_type,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.DWORD,
            ]
            user32.SetWinEventHook.restype = wintypes.HANDLE
            user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
            user32.UnhookWinEvent.restype = wintypes.BOOL

            guard_ref = weakref.ref(self)

            def _on_event(
                _hook: Any,
                _event: int,
                _hwnd: Any,
                _id_object: int,
                _id_child: int,
                _thread: int,
                _time: int,
            ) -> None:
                guard = guard_ref()
                if guard is None:
                    return
                target = guard._widget_ref() if guard._widget_ref is not None else None
                if target is not None:
                    guard.raise_topmost(target)

            callback = proc_type(_on_event)
            hook = user32.SetWinEventHook(
                EVENT_SYSTEM_FOREGROUND,
                EVENT_SYSTEM_FOREGROUND,
                None,
                callback,
                0,
                0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS,
            )
            if hook:
                self._user32 = user32
                self._callback = callback
                self._hook = hook
        except Exception:
            log.debug("không gắn được hook nổi trên cùng", exc_info=True)
            self._hook = None
            self._callback = None
            self._user32 = None

    def raise_topmost(self, widget: QWidget) -> None:
        if not shiboken6.isValid(widget) or not widget.isVisible():
            return
        if sys.platform != "win32" or _qt_platform() != "windows":
            return
        user32 = self._user32
        if user32 is None:
            return
        try:
            hwnd = int(widget.winId())
            user32.SetWindowPos(
                hwnd,
                HWND_TOPMOST,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        except Exception:
            log.debug("không nâng được thứ tự Z của bong bóng", exc_info=True)

    def uninstall(self) -> None:
        hook = self._hook
        user32 = self._user32
        self._hook = None
        self._callback = None
        self._user32 = None
        self._widget_ref = None
        if hook and user32 is not None:
            try:
                user32.UnhookWinEvent(hook)
            except Exception:
                log.debug("gỡ hook nổi trên cùng lỗi", exc_info=True)


def animate_popup_from_bubble(
    window: QWidget,
    origin: QPoint | None = None,
    *,
    reveal: Callable[[], None] | None = None,
) -> None:
    """Hiệu ứng lướt mượt từ phía bong bóng (`origin`) khi mở cửa sổ, không đổi kích thước để tránh giật."""
    # Không đổi `windowOpacity` lên cửa sổ đang bật nền trong suốt Mica (backdrop.py: Mica sẽ hỏng).
    translucent = window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    if not motion.should_animate() or _qt_platform() == "offscreen":
        if reveal is not None:
            reveal()
        if not translucent:
            window.setWindowOpacity(1.0)
        return
    if not translucent:
        window.setWindowOpacity(0.0)
    try:
        if reveal is not None:
            reveal()
        if not window.isMaximized() and not window.isFullScreen():
            target_pos = window.pos()
            tc = window.geometry().center()
            if origin is not None:
                vx = origin.x() - tc.x()
                vy = origin.y() - tc.y()
                dist = math.hypot(vx, vy)
                if dist > 0.0:
                    dx = round(vx / dist * POPUP_SLIDE_PX)
                    dy = round(vy / dist * POPUP_SLIDE_PX)
                else:
                    dx, dy = 0, POPUP_SLIDE_PX // 2
            else:
                dx, dy = 0, POPUP_SLIDE_PX // 2
            start_pos = QPoint(target_pos.x() + dx, target_pos.y() + dy)
            motion.animate(window, "pos", target_pos, motion.NORMAL, start=start_pos)
    except Exception:
        if not translucent:
            window.setWindowOpacity(1.0)
        raise
    if not translucent:
        motion.fade_in_window(window, motion.FAST)


class _BubbleNameTag(QWidget):
    """Nhãn nổi nhỏ hiện tên máy bên cạnh bong bóng khi rê chuột vào."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setObjectName("floatingBubbleNameTag")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._text = ""

    @property
    def text(self) -> str:
        return self._text

    def set_text(self, text: str) -> None:
        font = theme.font_for(theme.TextStyle.CAPTION)
        font.setWeight(QFont.Weight.Medium)
        self.setFont(font)
        metrics = QFontMetrics(font)
        elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, TAG_MAX_WIDTH)
        self._text = elided
        w = max(48, metrics.horizontalAdvance(elided) + 20)
        h = max(26, metrics.height() + 10)
        self.setFixedSize(w, h)
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        if not self._text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        t = theme.tokens_for(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2.0
        painter.setBrush(t.surface_raised)
        painter.setPen(QPen(t.border_strong, 1.0))
        painter.drawRoundedRect(rect, radius, radius)
        painter.setFont(self.font())
        painter.setPen(t.text)
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), self._text)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ApplicationPaletteChange,
        ):
            self.update()
        super().changeEvent(event)


class FloatingBubble(QWidget):
    """Bong bóng thả file nổi mini, bám mép màn hình và luôn ở trên cùng."""

    files_dropped = Signal(list)  # list[Path]
    open_requested = Signal()
    hide_requested = Signal()
    position_changed = Signal(int, int)
    switch_device_requested = Signal(str)
    pause_receiving_toggled = Signal(bool)
    always_visible_toggled = Signal(bool)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        screens_fn: Callable[[], list[ScreenArea]] | None = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setObjectName("floatingBubble")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAcceptDrops(True)
        self.setFixedSize(BUBBLE_SIZE, BUBBLE_SIZE)

        self._screens = screens_now if screens_fn is None else screens_fn
        self._guard = _TopmostGuard()
        self._hovered = False
        self._drag_active = False
        self._progress: int | None = None
        self._device_id: str | None = None
        self._device_name: str | None = None
        self._presence: Presence = Presence.OFFLINE
        self._avatar_kind: AvatarKind = AvatarKind.DESKTOP
        self._press_global: QPoint | None = None
        self._press_pos = QPoint()
        self._dragging = False
        self._disposed = False
        self._name_tag = _BubbleNameTag(self)

        self._menu = QMenu(self)
        self._menu.setObjectName("floatingBubbleMenu")
        theme.style_menu(self._menu)
        self._hide_action = QAction(self._menu)
        self._hide_action.triggered.connect(self.hide_requested)
        self._menu.addAction(self._hide_action)
        self._menu.addSeparator()
        self._open_action = QAction(self._menu)
        self._open_action.triggered.connect(self.open_requested)
        self._menu.addAction(self._open_action)
        self._switch_menu = QMenu(self._menu)
        theme.style_menu(self._switch_menu)
        self._switch_menu_action = self._menu.addMenu(self._switch_menu)
        self._pause_action = QAction(self._menu)
        self._pause_action.setCheckable(True)
        self._pause_action.triggered.connect(self.pause_receiving_toggled)
        self._menu.addAction(self._pause_action)
        self._always_visible_action = QAction(self._menu)
        self._always_visible_action.setCheckable(True)
        self._always_visible_action.triggered.connect(self.always_visible_toggled)
        self._menu.addAction(self._always_visible_action)
        self._targets_provider: Callable[[], list[tuple[str, str]]] | None = None

        self.retranslate()

    @property
    def name_tag(self) -> _BubbleNameTag:
        """Nhãn tên máy hiển thị cạnh bong bóng khi rê chuột vào."""
        return self._name_tag

    @property
    def progress(self) -> int | None:
        """Tiến độ tổng đang vẽ quanh viền bong bóng (0–100 hoặc None)."""
        return self._progress

    @property
    def device_id(self) -> str | None:
        """Mã thiết bị đang gắn vào bong bóng (None = chế độ chung)."""
        return self._device_id

    def _name_tag_visible(self) -> bool:
        return shiboken6.isValid(self._name_tag) and self._name_tag.isVisible()

    def set_device(
        self,
        device_id: str | None,
        name: str | None = None,
        presence: Presence = Presence.OFFLINE,
        *,
        kind: AvatarKind = AvatarKind.DESKTOP,
    ) -> None:
        """Gắn hoặc gỡ thiết bị hiển thị avatar, chấm trạng thái và đích gửi mặc định."""
        self._device_id = device_id
        self._device_name = name if device_id is not None else None
        self._presence = presence if device_id is not None else Presence.OFFLINE
        self._avatar_kind = kind
        self._update_tooltip()
        if not self._disposed and self._name_tag_visible():
            self._show_name_tag(animate=False)
        self.update()

    def context_actions(self) -> list[QAction]:
        """Các mục menu ngữ cảnh của bong bóng theo thứ tự hiển thị."""
        return list(self._menu.actions())

    def show_bubble(self, pos: tuple[int, int] | None = None) -> None:
        """Hiện bong bóng tại vị trí đã lưu (hút mép hiện tại) hoặc góc dưới phải màn hình chính."""
        screens = self._screens()
        x, y = default_position(screens) if pos is None else snap_to_edge(pos[0], pos[1], screens)
        self.move(x, y)
        self.show()
        self._guard.install(self)
        self._guard.raise_topmost(self)

    def hide_bubble(self) -> None:
        """Ẩn bong bóng và gỡ hook hệ điều hành."""
        self._drag_active = False
        self._hovered = False
        self._dragging = False
        self._press_global = None
        self._hide_name_tag()
        self._menu.close()
        self._guard.uninstall()
        self.hide()

    def set_progress(self, value: int | None) -> None:
        """Cập nhật vòng tiến độ tổng quanh bong bóng (None = ẩn vòng)."""
        clamped = None if value is None else max(0, min(100, int(value)))
        if clamped == self._progress:
            return
        self._progress = clamped
        self._update_tooltip()
        if not self._disposed and self._name_tag_visible():
            self._show_name_tag(animate=False)
        self.update()

    def set_targets_provider(self, provider: Callable[[], list[tuple[str, str]]] | None) -> None:
        self._targets_provider = provider

    def set_menu_flags(
        self, *, receiving_paused: bool | None = None, always_visible: bool | None = None
    ) -> None:
        if receiving_paused is not None:
            self._pause_action.setChecked(bool(receiving_paused))
        if always_visible is not None:
            self._always_visible_action.setChecked(bool(always_visible))

    def _rebuild_switch_menu(self) -> None:
        self._switch_menu.clear()
        targets = self._targets_provider() if self._targets_provider is not None else []
        if not targets:
            empty_label = QCoreApplication.translate("FloatingBubble", "Chưa có thiết bị đã ghép đôi")
            empty = QAction(empty_label, self._switch_menu)
            empty.setEnabled(False)
            self._switch_menu.addAction(empty)
            return
        for dev_id, label in targets:
            act = QAction(label, self._switch_menu)
            act.setCheckable(True)
            act.setChecked(dev_id == self._device_id)
            act.triggered.connect(lambda _=False, i=dev_id: self.switch_device_requested.emit(i))
            self._switch_menu.addAction(act)

    def retranslate(self) -> None:
        """Cập nhật chữ theo ngôn ngữ hiện tại."""
        t = QCoreApplication.translate
        self.setAccessibleName(texts.APP_NAME)
        self.setAccessibleDescription(
            t("FloatingBubble", "Kéo thả file vào đây để gửi nhanh qua mạng nội bộ")
        )
        self._hide_action.setText(t("FloatingBubble", "Ẩn bong bóng"))
        self._open_action.setText(t("FloatingBubble", "Mở cửa sổ chính"))
        self._switch_menu.setTitle(t("FloatingBubble", "Chuyển thiết bị gắn"))
        self._pause_action.setText(t("FloatingBubble", "Tạm dừng nhận"))
        self._always_visible_action.setText(t("FloatingBubble", "Luôn hiện bong bóng"))
        self._update_tooltip()
        if not self._disposed and self._name_tag_visible():
            self._show_name_tag(animate=False)

    def dispose(self) -> None:
        """Giải phóng hook và đóng menu trước khi thoát ứng dụng."""
        self._disposed = True
        self.hide_bubble()
        if shiboken6.isValid(self._name_tag):
            self._name_tag.close()

    # ---- Sự kiện Qt -----------------------------------------------------------------------------

    def enterEvent(self, event: QEnterEvent) -> None:
        self._hovered = True
        self._show_name_tag(animate=True)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._hide_name_tag()
        self.update()
        super().leaveEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ApplicationPaletteChange,
        ):
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()
        super().changeEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._hide_name_tag()
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._press_pos = self.pos()
            self._dragging = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press_global is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.globalPosition().toPoint() - self._press_global
            if not self._dragging and delta.manhattanLength() >= DRAG_THRESHOLD:
                self._dragging = True
            if self._dragging:
                self.move(self._press_pos + delta)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._press_global is not None:
            was_dragging = self._dragging
            self._press_global = None
            self._dragging = False
            if was_dragging:
                sx, sy = snap_to_edge(self.x(), self.y(), self._screens())
                self._move_snapped(sx, sy)
                self.position_changed.emit(sx, sy)
            else:
                self.open_requested.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self._hide_name_tag()
        self._rebuild_switch_menu()
        self._menu.popup(event.globalPos())
        event.accept()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime is not None and mime.hasUrls() and send.local_paths(mime.urls()):
            self._hide_name_tag()
            self._drag_active = True
            self.update()
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        if self._drag_active:
            self._drag_active = False
            self.update()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        was_active = self._drag_active
        self._drag_active = False
        if was_active:
            self.update()
        mime = event.mimeData()
        paths: list[Path] = send.local_paths(mime.urls()) if mime is not None and mime.hasUrls() else []
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        self.files_dropped.emit(paths)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        t = theme.tokens_for(self)
        inset = (BUBBLE_SIZE - CIRCLE_DIAMETER) / 2.0
        circle_rect = QRectF(inset, inset, float(CIRCLE_DIAMETER), float(CIRCLE_DIAMETER))

        if self._drag_active:
            fill = t.accent_subtle
            border_color = t.accent_strong
            border_width = 2.0
        elif self._hovered:
            fill = t.surface_raised
            border_color = t.accent_strong
            border_width = 1.5
        else:
            fill = t.surface_raised
            border_color = t.border_strong
            border_width = 1.2

        painter.setBrush(fill)
        painter.setPen(QPen(border_color, border_width))
        painter.drawEllipse(circle_rect)

        if self._progress is not None:
            ring_rect = QRectF(1.5, 1.5, BUBBLE_SIZE - 3.0, BUBBLE_SIZE - 3.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(t.track, 2.5))
            painter.drawEllipse(ring_rect)
            if self._progress > 0:
                arc_pen = QPen(t.accent_strong, 2.5)
                arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(arc_pen)
                span_angle = -round(self._progress / 100.0 * 360.0 * 16.0)
                painter.drawArc(ring_rect, 90 * 16, span_angle)

        dpr = float(self.devicePixelRatioF() or 1.0)
        if self._drag_active:
            pm = icons.pixmap("arrow_upload", 20, t.accent_text, dpr)
            if not pm.isNull():
                x = (BUBBLE_SIZE - 20) // 2
                y = (BUBBLE_SIZE - 20) // 2
                painter.drawPixmap(x, y, 20, 20, pm)
        elif self._device_id is not None:
            avatar_rect = circle_rect.adjusted(2.0, 2.0, -2.0, -2.0)
            paint_avatar(
                painter,
                avatar_rect,
                kind=self._avatar_kind,
                presence=self._presence,
                emphasis=False,
                ring=t.surface_raised,
                tokens=t,
                dpr=dpr,
            )
        else:
            pm = logo.pixmap(28, dpr)
            if not pm.isNull():
                x = (BUBBLE_SIZE - 28) // 2
                y = (BUBBLE_SIZE - 28) // 2
                painter.drawPixmap(x, y, 28, 28, pm)

    # ---- Bên trong -----------------------------------------------------------------------------

    def _move_snapped(self, sx: int, sy: int) -> None:
        if motion.should_animate():
            motion.animate(self, "pos", QPoint(sx, sy), motion.FAST)
        else:
            self.move(sx, sy)

    def _display_target(self) -> str:
        return self._device_name or texts.APP_NAME

    def _name_tag_text(self) -> str:
        label = self._display_target()
        if self._progress is None:
            return label
        return f"{label} · {self._progress}%"

    def _show_name_tag(self, *, animate: bool) -> None:
        if self._disposed or not self.isVisible() or self._dragging or not shiboken6.isValid(self._name_tag):
            return
        self._name_tag.set_text(self._name_tag_text())
        screens = self._screens()
        cx = self.x() + BUBBLE_SIZE // 2
        cy = self.y() + BUBBLE_SIZE // 2
        if screens:
            screen = _target_screen(cx, cy, screens)
            on_right = cx > screen.x + screen.width / 2
            tx = self.x() - self._name_tag.width() - TAG_GAP if on_right else self.x() + BUBBLE_SIZE + TAG_GAP
            tx = min(
                max(tx, screen.x + EDGE_MARGIN),
                max(screen.x + EDGE_MARGIN, screen.x + screen.width - self._name_tag.width() - EDGE_MARGIN),
            )
            ty = self.y() + (BUBBLE_SIZE - self._name_tag.height()) // 2
            ty = min(
                max(ty, screen.y + EDGE_MARGIN),
                max(screen.y + EDGE_MARGIN, screen.y + screen.height - self._name_tag.height() - EDGE_MARGIN),
            )
        else:
            tx = self.x() + BUBBLE_SIZE + TAG_GAP
            ty = self.y() + (BUBBLE_SIZE - self._name_tag.height()) // 2
        self._name_tag.move(tx, ty)
        was_visible = self._name_tag.isVisible()
        self._name_tag.show()
        self._name_tag.raise_()
        if animate and not was_visible:
            motion.fade_in_window(self._name_tag, motion.FAST)

    def _hide_name_tag(self) -> None:
        if shiboken6.isValid(self._name_tag) and self._name_tag.isVisible():
            self._name_tag.hide()

    def _update_tooltip(self) -> None:
        t = QCoreApplication.translate
        label = self._display_target()
        if self._progress is None:
            tip = t("FloatingBubble", "{app} — Kéo thả file để gửi").format(app=label)
        else:
            tip = t("FloatingBubble", "{app} — Đang truyền {pct}%").format(
                app=label,
                pct=self._progress,
            )
        self.setToolTip(widgets.safe_tooltip(tip))
