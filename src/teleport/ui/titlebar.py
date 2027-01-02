"""Thanh điều khiển cửa sổ tích hợp Kiểu B (Windows 10/11) — tràn mép trên và bo góc mềm mại.

Trên nền tảng Qt `"windows"`, giữ nguyên khung native (`WS_CAPTION | WS_THICKFRAME | WS_MAXIMIZEBOX |
WS_MINIMIZEBOX`) để bảo toàn đổ bóng DWM, Aero Snap, phím `Win + Mũi tên` và Snap Layouts, đặt
`DWMWA_WINDOW_CORNER_PREFERENCE = DWMWCP_ROUND` để 4 góc cửa sổ bo tròn chuẩn Windows 11, đồng thời
chặn `WM_NCCALCSIZE`, `WM_NCPAINT`, `WM_NCACTIVATE` và `WM_NCHITTEST` trong `nativeEvent` của
`MainWindow` để giao diện app tràn liền mạch lên sát mép trên cửa sổ.

Ngoài Windows (Linux, macOS, hoặc `offscreen` trong test mặc định), module ở trạng thái ngủ: không
chạm HWND, ẩn cụm nút điều khiển và giữ lề chừa `0`, không làm thay đổi bố cục sẵn có. Seam: `_qt_platform`.
"""

from __future__ import annotations

import contextlib
import ctypes
import functools
import logging
import math
import sys
from collections.abc import Callable
from typing import Any

import shiboken6
from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSlider,
    QAbstractSpinBox,
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QMenuBar,
    QPlainTextEdit,
    QScrollBar,
    QTabBar,
    QTextEdit,
    QWidget,
)

from teleport.ui import theme

log = logging.getLogger(__name__)

BUTTON_WIDTH = 44
BUTTON_HEIGHT = 32
CONTROLS_MARGIN_END = 4
CONTROLS_WIDTH = BUTTON_WIDTH * 3 + CONTROLS_MARGIN_END
CONTROLS_HEIGHT = BUTTON_HEIGHT
HEADER_RIGHT_INSET = CONTROLS_WIDTH + 6
TOP_DRAG_BAND = 38
HEADER_DRAG_BAND = 56
RESIZE_BORDER = 6

_NATIVE_EVENT_TYPE = b"windows_generic_MSG"

# Hằng số Win32
_WM_GETMINMAXINFO = 0x0024
_WM_NCCALCSIZE = 0x0083
_WM_NCHITTEST = 0x0084
_WM_NCPAINT = 0x0085
_WM_NCACTIVATE = 0x0086
_WM_NCMOUSEMOVE = 0x00A0
_WM_NCLBUTTONDOWN = 0x00A1
_WM_NCLBUTTONUP = 0x00A2
_WM_NCLBUTTONDBLCLK = 0x00A3
_WM_SYSCOMMAND = 0x0112
_WM_LBUTTONUP = 0x0202
_WM_NCMOUSELEAVE = 0x02A2
_WM_MOUSELEAVE = 0x02A3

_SC_MINIMIZE = 0xF020
_SC_MAXIMIZE = 0xF030
_SC_RESTORE = 0xF120

_MONITOR_DEFAULTTONEAREST = 2

_HTCLIENT = 1
_HTCAPTION = 2
_HTMAXBUTTON = 9
_HTLEFT = 10
_HTRIGHT = 11
_HTTOP = 12
_HTTOPLEFT = 13
_HTTOPRIGHT = 14
_HTBOTTOM = 15
_HTBOTTOMLEFT = 16
_HTBOTTOMRIGHT = 17

_SM_CXSIZEFRAME = 32
_SM_CYSIZEFRAME = 33
_SM_CXPADDEDBORDER = 92

_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020

_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWCP_DONOTROUND = 1
_DWMWCP_ROUND = 2

_INTERACTIVE_TYPES: tuple[type[QWidget], ...] = (
    QAbstractButton,
    QLineEdit,
    QTextEdit,
    QPlainTextEdit,
    QComboBox,
    QAbstractSpinBox,
    QAbstractSlider,
    QScrollBar,
    QTabBar,
    QMenu,
    QMenuBar,
)

_HEADER_OBJECT_NAMES = frozenset(("sidebarHeader", "chatHeader"))


def _default_qt_platform() -> str:
    return QGuiApplication.platformName()


_qt_platform: Callable[[], str] = _default_qt_platform


def is_supported() -> bool:
    """True khi đang chạy trên Windows thật (Qt platform `"windows"`)."""
    try:
        return sys.platform == "win32" and _qt_platform() == "windows"
    except Exception:
        return False


# ---- Win32 ctypes helpers ------------------------------------------------------------------------

if sys.platform == "win32":
    from ctypes import wintypes as _wintypes

    class _MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", _wintypes.HWND),
            ("message", _wintypes.UINT),
            ("wParam", _wintypes.WPARAM),
            ("lParam", _wintypes.LPARAM),
            ("time", _wintypes.DWORD),
            ("pt", _wintypes.POINT),
        ]

    class _NCCALCSIZE_PARAMS(ctypes.Structure):
        _fields_ = [
            ("rgrc", _wintypes.RECT * 3),
            ("lppos", ctypes.c_void_p),
        ]

    class _MINMAXINFO(ctypes.Structure):
        _fields_ = [
            ("ptReserved", _wintypes.POINT),
            ("ptMaxSize", _wintypes.POINT),
            ("ptMaxPosition", _wintypes.POINT),
            ("ptMinTrackSize", _wintypes.POINT),
            ("ptMaxTrackSize", _wintypes.POINT),
        ]

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", _wintypes.DWORD),
            ("rcMonitor", _wintypes.RECT),
            ("rcWork", _wintypes.RECT),
            ("dwFlags", _wintypes.DWORD),
        ]

    class _MARGINS(ctypes.Structure):
        _fields_ = [(name, ctypes.c_int) for name in ("left", "right", "top", "bottom")]
else:
    _wintypes: Any = None
    _MSG: Any = None
    _NCCALCSIZE_PARAMS: Any = None
    _MINMAXINFO: Any = None
    _MONITORINFO: Any = None
    _MARGINS: Any = None


@functools.cache
def _user32() -> Any:
    if sys.platform == "win32":
        from ctypes import POINTER, wintypes

        u32 = ctypes.WinDLL("user32")
        u32.IsZoomed.argtypes = [wintypes.HWND]
        u32.IsZoomed.restype = wintypes.BOOL
        u32.IsIconic.argtypes = [wintypes.HWND]
        u32.IsIconic.restype = wintypes.BOOL
        u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u32.PostMessageW.restype = wintypes.BOOL
        u32.GetWindowRect.argtypes = [wintypes.HWND, POINTER(wintypes.RECT)]
        u32.GetWindowRect.restype = wintypes.BOOL
        u32.ScreenToClient.argtypes = [wintypes.HWND, POINTER(wintypes.POINT)]
        u32.ScreenToClient.restype = wintypes.BOOL
        u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u32.MonitorFromWindow.restype = wintypes.HMONITOR
        u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, POINTER(_MONITORINFO)]
        u32.GetMonitorInfoW.restype = wintypes.BOOL
        u32.GetSystemMetrics.argtypes = [ctypes.c_int]
        u32.GetSystemMetrics.restype = ctypes.c_int
        u32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        u32.SetWindowPos.restype = wintypes.BOOL
        if hasattr(u32, "GetDpiForWindow"):
            u32.GetDpiForWindow.argtypes = [wintypes.HWND]
            u32.GetDpiForWindow.restype = wintypes.UINT
        if hasattr(u32, "GetSystemMetricsForDpi"):
            u32.GetSystemMetricsForDpi.argtypes = [ctypes.c_int, wintypes.UINT]
            u32.GetSystemMetricsForDpi.restype = ctypes.c_int
        return u32
    raise OSError("chỉ có trên Windows")


def _monitor_rects(hwnd: int) -> tuple[Any, Any] | None:
    """Trả `(rcMonitor, rcWork)` của màn hình chứa `hwnd` (chỉ Windows)."""
    if sys.platform == "win32":
        u32 = _user32()
        monitor = u32.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST)
        if not monitor:
            return None
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not u32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        return info.rcMonitor, info.rcWork
    return None


@functools.cache
def _dwmapi() -> Any:
    if sys.platform == "win32":
        from ctypes import c_long, c_uint32, c_void_p

        dwm = ctypes.WinDLL("dwmapi")
        dwm.DwmExtendFrameIntoClientArea.argtypes = [c_void_p, c_void_p]
        dwm.DwmExtendFrameIntoClientArea.restype = c_long
        dwm.DwmSetWindowAttribute.argtypes = [c_void_p, c_uint32, c_void_p, c_uint32]
        dwm.DwmSetWindowAttribute.restype = c_long
        return dwm
    raise OSError("chỉ có trên Windows")


def _system_metric(hwnd: int, index: int) -> int:
    if sys.platform == "win32":
        u32 = _user32()
        if hasattr(u32, "GetDpiForWindow") and hasattr(u32, "GetSystemMetricsForDpi"):
            dpi = int(u32.GetDpiForWindow(hwnd))
            if dpi > 0:
                return int(u32.GetSystemMetricsForDpi(index, dpi))
        return int(u32.GetSystemMetrics(index))
    return 0


def _extend_top_shadow(hwnd: int) -> None:
    """Mở rộng khung DWM 1 px phía trên để giữ đổ bóng và bo góc khi không bật Mica."""
    if sys.platform == "win32":
        try:
            margins = _MARGINS(0, 0, 1, 0)
            _dwmapi().DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
        except Exception:
            log.debug("DwmExtendFrameIntoClientArea(top=1) lỗi", exc_info=True)


def _extend_full_frame(hwnd: int) -> None:
    """Khôi phục khung DWM toàn cửa sổ (-1) cho Mica sau khi đổi kiểu cửa sổ (F11)."""
    if sys.platform == "win32":
        try:
            margins = _MARGINS(-1, -1, -1, -1)
            _dwmapi().DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))
        except Exception:
            log.debug("DwmExtendFrameIntoClientArea(-1) lỗi", exc_info=True)


def _set_rounded_corners(hwnd: int, rounded: bool) -> None:
    """Bật/tắt bo tròn 4 góc cửa sổ chuẩn Windows 11 (`DWMWA_WINDOW_CORNER_PREFERENCE`)."""
    if sys.platform == "win32":
        try:
            pref = ctypes.c_int(_DWMWCP_ROUND if rounded else _DWMWCP_DONOTROUND)
            _dwmapi().DwmSetWindowAttribute(
                hwnd,
                _DWMWA_WINDOW_CORNER_PREFERENCE,
                ctypes.byref(pref),
                ctypes.sizeof(pref),
            )
        except Exception:
            log.debug("DwmSetWindowAttribute(CORNER_PREFERENCE) lỗi", exc_info=True)


def _post_syscommand(window: QWidget, command: int) -> bool:
    """Gửi `WM_SYSCOMMAND` bất đồng bộ để Windows chạy hiệu ứng thu nhỏ/phóng to gốc."""
    if (
        sys.platform == "win32"
        and is_supported()
        and window.testAttribute(Qt.WidgetAttribute.WA_WState_Created)
    ):
        hwnd = int(window.winId())
        if hwnd:
            try:
                return bool(_user32().PostMessageW(hwnd, _WM_SYSCOMMAND, command, 0))
            except Exception:
                log.debug("PostMessageW(WM_SYSCOMMAND, 0x%X) lỗi", command, exc_info=True)
    return False


def _trigger_frame_changed(hwnd: int) -> None:
    if sys.platform == "win32":
        try:
            _user32().SetWindowPos(
                hwnd,
                0,
                0,
                0,
                0,
                0,
                _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE | _SWP_FRAMECHANGED,
            )
        except Exception:
            log.debug("SetWindowPos(SWP_FRAMECHANGED) lỗi", exc_info=True)


# ---- Cụm nút điều khiển cửa sổ -------------------------------------------------------------------


class _CaptionButton(QAbstractButton):
    """Nút điều khiển cửa sổ vẽ nét đơn với nền hover bo tròn mềm mại."""

    def __init__(self, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind  # "minimize" | "maximize" | "restore" | "close"
        self._hovered = False
        self._native_hovered = False
        self._native_pressed = False
        self.setFixedSize(BUTTON_WIDTH, BUTTON_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)

    @property
    def kind(self) -> str:
        return self._kind

    def set_kind(self, kind: str) -> None:
        if self._kind != kind:
            self._kind = kind
            self.update()

    def set_native_hovered(self, hovered: bool) -> None:
        if self._native_hovered != hovered:
            self._native_hovered = hovered
            self.update()

    def set_native_pressed(self, pressed: bool) -> None:
        if self._native_pressed != pressed:
            self._native_pressed = pressed
            self.update()

    @property
    def native_pressed(self) -> bool:
        return self._native_pressed

    def event(self, event: QEvent) -> bool:
        kind = event.type()
        if kind == QEvent.Type.HoverEnter:
            self._hovered = True
            self.update()
        elif kind == QEvent.Type.HoverLeave:
            self._hovered = False
            self.update()
        return super().event(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            tokens = theme.tokens_for(self)
            dark = theme.is_dark_palette(self.palette())
            hovered = self._hovered or self._native_hovered
            pressed = self.isDown() or self._native_pressed
            is_close = self._kind == "close"

            if pressed or hovered:
                if pressed:
                    bg = tokens.danger.darker(112) if is_close else QColor(tokens.text)
                    if not is_close:
                        bg.setAlpha(32 if dark else 24)
                else:
                    bg = QColor(tokens.danger) if is_close else QColor(tokens.text)
                    if not is_close:
                        bg.setAlpha(20 if dark else 14)
                pill = QRectF(self.rect()).adjusted(3.0, 3.0, -3.0, -3.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bg)
                painter.drawRoundedRect(pill, 7.0, 7.0)

            win = self.window()
            active = win.isActiveWindow() if win is not None else True
            if is_close and (hovered or pressed):
                fg = tokens.surface if dark else tokens.surface_raised
            elif active:
                fg = tokens.text
            else:
                fg = tokens.text_muted

            pen = QPen(fg, 1.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)

            cx = self.width() / 2.0
            cy = self.height() / 2.0

            if self._kind == "minimize":
                painter.drawLine(QPointF(cx - 5.0, cy), QPointF(cx + 5.0, cy))
            elif self._kind == "maximize":
                painter.drawRoundedRect(QRectF(cx - 4.75, cy - 4.75, 9.5, 9.5), 1.8, 1.8)
            elif self._kind == "restore":
                front = QRectF(cx - 5.0, cy - 3.0, 8.0, 8.0)
                painter.drawRoundedRect(front, 1.6, 1.6)
                back = QPainterPath()
                back.moveTo(cx - 3.0, cy - 3.0)
                back.lineTo(cx - 3.0, cy - 4.2)
                back.quadTo(cx - 3.0, cy - 5.0, cx - 2.1, cy - 5.0)
                back.lineTo(cx + 4.1, cy - 5.0)
                back.quadTo(cx + 5.0, cy - 5.0, cx + 5.0, cy - 4.1)
                back.lineTo(cx + 5.0, cy + 2.1)
                back.quadTo(cx + 5.0, cy + 3.0, cx + 4.2, cy + 3.0)
                back.lineTo(cx + 3.0, cy + 3.0)
                painter.drawPath(back)
            elif self._kind == "close":
                painter.drawLine(QPointF(cx - 4.5, cy - 4.5), QPointF(cx + 4.5, cy + 4.5))
                painter.drawLine(QPointF(cx + 4.5, cy - 4.5), QPointF(cx - 4.5, cy + 4.5))
        finally:
            painter.end()


class WindowControls(QWidget):
    """Cụm nút Thu nhỏ / Phóng to (Khôi phục) / Đóng bo tròn nổi ở góc trên bên phải cửa sổ chính."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.setObjectName("windowControls")
        self._window = window
        self.setFixedSize(CONTROLS_WIDTH, CONTROLS_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.minimize_button = _CaptionButton("minimize", self)
        self.minimize_button.setObjectName("windowMinimizeButton")
        self.minimize_button.clicked.connect(self.minimize_window)

        self.maximize_button = _CaptionButton("maximize", self)
        self.maximize_button.setObjectName("windowMaximizeButton")
        self.maximize_button.clicked.connect(self.toggle_maximize)

        self.close_button = _CaptionButton("close", self)
        self.close_button.setObjectName("windowCloseButton")
        self.close_button.clicked.connect(window.close)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, CONTROLS_MARGIN_END, 0)
        layout.setSpacing(0)
        layout.addWidget(self.minimize_button)
        layout.addWidget(self.maximize_button)
        layout.addWidget(self.close_button)
        self._layout = layout

        self.retranslate()
        self.sync_window_state()

    def minimize_window(self) -> None:
        if not shiboken6.isValid(self._window):
            return
        if not _post_syscommand(self._window, _SC_MINIMIZE):
            self._window.showMinimized()

    def toggle_maximize(self) -> None:
        if not shiboken6.isValid(self._window):
            return
        if self._window.isMaximized():
            if not _post_syscommand(self._window, _SC_RESTORE):
                self._window.showNormal()
        else:
            if not _post_syscommand(self._window, _SC_MAXIMIZE):
                self._window.showMaximized()

    def sync_window_state(self, *, maximized: bool | None = None) -> None:
        is_max = self._window.isMaximized() if maximized is None else bool(maximized)
        margin_end = 0 if is_max else CONTROLS_MARGIN_END
        width = BUTTON_WIDTH * 3 + margin_end
        resized = self.width() != width or self.height() != CONTROLS_HEIGHT
        if resized:
            self.setFixedSize(width, CONTROLS_HEIGHT)
        margins_changed = self._layout.contentsMargins().right() != margin_end
        if margins_changed:
            self._layout.setContentsMargins(0, 0, margin_end, 0)
        if resized or margins_changed:
            self._layout.activate()
        self.maximize_button.set_kind("restore" if is_max else "maximize")
        t = QCoreApplication.translate
        max_label = t("TitleBar", "Khôi phục") if is_max else t("TitleBar", "Phóng to")
        self.maximize_button.setToolTip(max_label)
        self.maximize_button.setAccessibleName(max_label)

    def retranslate(self) -> None:
        t = QCoreApplication.translate
        min_label = t("TitleBar", "Thu nhỏ")
        close_label = t("TitleBar", "Đóng")
        self.minimize_button.setToolTip(min_label)
        self.minimize_button.setAccessibleName(min_label)
        self.close_button.setToolTip(close_label)
        self.close_button.setAccessibleName(close_label)
        self.sync_window_state()


# ---- Bộ điều phối khung cửa sổ tích hợp ----------------------------------------------------------


def _is_interactive_widget(widget: QWidget | None, stop_at: QWidget) -> bool:
    cur = widget
    while cur is not None and cur is not stop_at:
        if isinstance(cur, _INTERACTIVE_TYPES):
            return True
        if cur.cursor().shape() == Qt.CursorShape.PointingHandCursor:
            return True
        cur = cur.parentWidget()
    return False


def _is_in_header_widget(widget: QWidget | None, stop_at: QWidget) -> bool:
    cur = widget
    while cur is not None and cur is not stop_at:
        if cur.objectName() in _HEADER_OBJECT_NAMES or type(cur).__name__ == "PageHeader":
            return True
        cur = cur.parentWidget()
    return False


class WindowChrome:
    """Quản lý thanh điều khiển Kiểu B và bo góc Windows 11 cho `MainWindow`."""

    def __init__(self, window: QWidget, *, on_insets_changed: Callable[[], None] | None = None) -> None:
        self._window = window
        self._on_insets_changed = on_insets_changed
        self._enabled = is_supported()
        self._fullscreen = False
        self._frame_applied_hwnd: int | None = None
        self._last_insets: tuple[int, int] | None = None
        self._last_rounded: bool | None = None
        self.controls = WindowControls(window)
        self.controls.setVisible(False)

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def active(self) -> bool:
        """True khi cụm nút tùy biến đang hiện (Windows và không ở toàn màn hình F11)."""
        return self._enabled and not self._fullscreen

    def set_fullscreen(self, fullscreen: bool, *, sync: bool = True) -> None:
        """Đánh dấu chế độ toàn màn hình F11 để ẩn nút cửa sổ và không giới hạn vào `rcWork`."""
        value = bool(fullscreen)
        if self._fullscreen != value:
            self._fullscreen = value
            if sync:
                self.sync_layout()

    def right_inset(self) -> int:
        return HEADER_RIGHT_INSET if self.active else 0

    def top_inset(self) -> int:
        return CONTROLS_HEIGHT if self.active else 0

    def _sync_corners(self, hwnd: int) -> None:
        rounded = not self._fullscreen and not self._window.isMaximized()
        if rounded != self._last_rounded:
            self._last_rounded = rounded
            _set_rounded_corners(hwnd, rounded)

    def apply_on_show(self, *, mica_active: bool) -> None:
        if not self._enabled:
            return
        if self._window.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            hwnd = int(self._window.winId())
            if hwnd and hwnd != self._frame_applied_hwnd:
                self._frame_applied_hwnd = hwnd
                if not mica_active:
                    _extend_top_shadow(hwnd)
                self._last_rounded = None
                self._sync_corners(hwnd)
                _trigger_frame_changed(hwnd)
        self.sync_layout()

    def refresh_frame(self, *, mica_active: bool) -> None:
        """Ép Windows tính lại `WM_NCCALCSIZE`, bo góc và khung DWM sau khi đổi kiểu cửa sổ (F11)."""
        if not self._enabled or not shiboken6.isValid(self._window):
            return
        if self._window.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            hwnd = int(self._window.winId())
            if hwnd:
                if mica_active:
                    _extend_full_frame(hwnd)
                else:
                    _extend_top_shadow(hwnd)
                self._last_rounded = None
                self._sync_corners(hwnd)
                _trigger_frame_changed(hwnd)

    def ensure_shadow(self, *, mica_active: bool) -> None:
        """Giữ đổ bóng DWM khi Mica bị tắt động trong lúc chạy."""
        if not self._enabled or mica_active:
            return
        if self._window.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            hwnd = int(self._window.winId())
            if hwnd:
                _extend_top_shadow(hwnd)

    def _is_window_maximized(self) -> bool:
        if self._window.isMaximized():
            return True
        if (
            sys.platform == "win32"
            and self._enabled
            and self._window.testAttribute(Qt.WidgetAttribute.WA_WState_Created)
        ):
            hwnd = int(self._window.winId())
            if hwnd:
                with contextlib.suppress(Exception):
                    return bool(_user32().IsZoomed(hwnd))
        return False

    def _position_controls(self, *, maximized: bool) -> None:
        self.controls.sync_window_state(maximized=maximized)
        controls_w = self.controls.width()
        x = 0 if self._window.isRightToLeft() else max(0, self._window.width() - controls_w)
        y = 0 if maximized else 2
        self.controls.move(x, y)
        self.controls.raise_()

    def sync_layout(self) -> None:
        if not shiboken6.isValid(self._window) or not shiboken6.isValid(self.controls):
            return
        shown = self.active
        self.controls.maximize_button.set_native_hovered(False)
        self.controls.maximize_button.set_native_pressed(False)
        self.controls.setVisible(shown)
        if shown:
            self._position_controls(maximized=self._is_window_maximized())
        if self._enabled and self._window.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            hwnd = int(self._window.winId())
            if hwnd:
                self._sync_corners(hwnd)
        insets = (self.right_inset(), self.top_inset())
        if self._on_insets_changed is not None and insets != self._last_insets:
            self._last_insets = insets
            self._on_insets_changed()

    def retranslate(self) -> None:
        self.controls.retranslate()

    def update_activation(self) -> None:
        if self._enabled and shiboken6.isValid(self.controls):
            self.controls.maximize_button.set_native_hovered(False)
            self.controls.maximize_button.set_native_pressed(False)
            self.controls.update()
            for btn in (
                self.controls.minimize_button,
                self.controls.maximize_button,
                self.controls.close_button,
            ):
                btn.update()

    def is_draggable_at(self, local_pos: QPoint) -> bool:
        """True nếu tọa độ logic `local_pos` thuộc vùng kéo thanh tiêu đề (`HTCAPTION`)."""
        if not self.active:
            return False
        y = local_pos.y()
        if y < 0 or y >= HEADER_DRAG_BAND:
            return False
        if self.controls.isVisible() and self.controls.geometry().contains(local_pos):
            return False
        child = self._window.childAt(local_pos)
        if _is_interactive_widget(child, self._window):
            return False
        if y < TOP_DRAG_BAND:
            return True
        return _is_in_header_widget(child, self._window)

    def _button_rect_in_window(self, button: _CaptionButton) -> QRect:
        origin = button.mapTo(self._window, QPoint(0, 0))
        return QRect(origin, button.size())

    def handle_native_event(
        self,
        event_type: QByteArray | bytes | bytearray | memoryview,
        message: int,
    ) -> tuple[bool, int] | None:
        """Xử lý tin Win32 cho thanh tiêu đề tích hợp; trả `None` nếu không chặn."""
        if sys.platform != "win32":
            return None
        if not self._enabled:
            return None
        raw = event_type.data() if isinstance(event_type, QByteArray) else bytes(event_type)
        if raw != _NATIVE_EVENT_TYPE:
            return None
        try:
            msg = _MSG.from_address(int(message))
            kind = int(msg.message)
            if kind == _WM_GETMINMAXINFO:
                return self._handle_getminmaxinfo(msg)
            if kind == _WM_NCCALCSIZE:
                return self._handle_nccalcsize(msg)
            if kind == _WM_NCPAINT and not self._fullscreen:
                return True, 0
            if kind == _WM_NCACTIVATE and not self._fullscreen:
                hwnd = int(msg.hwnd)
                if not _user32().IsIconic(hwnd):
                    return True, 1
                return None
            if kind == _WM_NCHITTEST:
                return self._handle_nchittest(msg)
            if kind in (_WM_NCMOUSEMOVE, _WM_NCLBUTTONDBLCLK) and int(msg.wParam) == _HTMAXBUTTON:
                return True, 0
            if kind == _WM_NCLBUTTONDOWN and int(msg.wParam) == _HTMAXBUTTON:
                self.controls.maximize_button.set_native_pressed(True)
                return True, 0
            if kind == _WM_NCLBUTTONUP and int(msg.wParam) == _HTMAXBUTTON:
                was_pressed = self.controls.maximize_button.native_pressed
                self.controls.maximize_button.set_native_pressed(False)
                self.controls.maximize_button.set_native_hovered(False)
                if was_pressed:
                    self.controls.toggle_maximize()
                return True, 0
            if kind in (_WM_NCMOUSELEAVE, _WM_MOUSELEAVE, _WM_LBUTTONUP):
                self.controls.maximize_button.set_native_hovered(False)
                self.controls.maximize_button.set_native_pressed(False)
                return None
        except Exception:
            log.debug("Xử lý tin native thanh tiêu đề lỗi", exc_info=True)
        return None

    def _min_track_size_px(self) -> tuple[int, int]:
        """Tính kích thước tối thiểu theo pixel vật lý cho `WM_GETMINMAXINFO`."""
        min_w = int(self._window.minimumWidth())
        min_h = int(self._window.minimumHeight())
        if min_w <= 0 or min_h <= 0:
            hint = self._window.minimumSizeHint()
            if min_w <= 0 and hint.width() > 0:
                min_w = int(hint.width())
            if min_h <= 0 and hint.height() > 0:
                min_h = int(hint.height())
        dpr = max(1.0, float(self._window.devicePixelRatioF() or 1.0))
        return (
            round(min_w * dpr) if min_w > 0 else 0,
            round(min_h * dpr) if min_h > 0 else 0,
        )

    def _handle_getminmaxinfo(self, msg: Any) -> tuple[bool, int] | None:
        if sys.platform != "win32":
            return None
        if self._fullscreen:
            return None
        rects = _monitor_rects(int(msg.hwnd))
        if rects is None:
            return None
        rc_monitor, rc_work = rects
        work_bottom = int(rc_work.bottom)
        if (
            int(rc_work.left) == int(rc_monitor.left)
            and int(rc_work.top) == int(rc_monitor.top)
            and int(rc_work.right) == int(rc_monitor.right)
            and work_bottom == int(rc_monitor.bottom)
        ):
            work_bottom -= 1
        mmi = _MINMAXINFO.from_address(int(msg.lParam))
        mmi.ptMaxPosition.x = int(rc_work.left) - int(rc_monitor.left)
        mmi.ptMaxPosition.y = int(rc_work.top) - int(rc_monitor.top)
        mmi.ptMaxSize.x = int(rc_work.right) - int(rc_work.left)
        mmi.ptMaxSize.y = work_bottom - int(rc_work.top)
        min_px_w, min_px_h = self._min_track_size_px()
        if min_px_w > 0:
            mmi.ptMinTrackSize.x = max(int(mmi.ptMinTrackSize.x), min_px_w)
        if min_px_h > 0:
            mmi.ptMinTrackSize.y = max(int(mmi.ptMinTrackSize.y), min_px_h)
        return True, 0

    def _handle_nccalcsize(self, msg: Any) -> tuple[bool, int] | None:
        if sys.platform != "win32":
            return None
        if not msg.wParam:
            return True, 0
        if self._fullscreen:
            return True, 0
        hwnd = int(msg.hwnd)
        if _user32().IsZoomed(hwnd):
            params = _NCCALCSIZE_PARAMS.from_address(int(msg.lParam))
            rects = _monitor_rects(hwnd)
            if rects is not None:
                rc_monitor, rc_work = rects
                work_bottom = int(rc_work.bottom)
                if (
                    int(rc_work.left) == int(rc_monitor.left)
                    and int(rc_work.top) == int(rc_monitor.top)
                    and int(rc_work.right) == int(rc_monitor.right)
                    and work_bottom == int(rc_monitor.bottom)
                ):
                    work_bottom -= 1
                params.rgrc[0].left = int(rc_work.left)
                params.rgrc[0].top = int(rc_work.top)
                params.rgrc[0].right = int(rc_work.right)
                params.rgrc[0].bottom = work_bottom
            else:
                pad = _system_metric(hwnd, _SM_CXPADDEDBORDER)
                fx = _system_metric(hwnd, _SM_CXSIZEFRAME) + pad
                fy = _system_metric(hwnd, _SM_CYSIZEFRAME) + pad
                rect = params.rgrc[0]
                rect.left += fx
                rect.right -= fx
                rect.top += fy
                rect.bottom -= fy
        return True, 0

    def _handle_nchittest(self, msg: Any) -> tuple[bool, int] | None:
        if sys.platform != "win32":
            return None
        if self._fullscreen:
            return None
        hwnd = int(msg.hwnd)
        lparam = int(msg.lParam)
        screen_x = ctypes.c_short(lparam & 0xFFFF).value
        screen_y = ctypes.c_short((lparam >> 16) & 0xFFFF).value

        client_pt = _wintypes.POINT(screen_x, screen_y)
        if not _user32().ScreenToClient(hwnd, ctypes.byref(client_pt)):
            return None

        dpr = max(1.0, float(self._window.devicePixelRatioF() or 1.0))
        local_x = math.floor(int(client_pt.x) / dpr)
        local_y = math.floor(int(client_pt.y) / dpr)
        zoomed = bool(_user32().IsZoomed(hwnd))
        if zoomed:
            # Khi phóng to, kẹp phần dư 1 px do DPI lẻ ở mép phải/đáy để điểm góc (width-1, 0)
            # luôn rơi đúng vào nút Đóng thay vì lọt ra ngoài thành HTCAPTION (Fitts's Law).
            max_x = max(0, self._window.width() - 1)
            max_y = max(0, self._window.height() - 1)
            if 0 <= local_x <= self._window.width():
                local_x = min(local_x, max_x)
            if 0 <= local_y <= self._window.height():
                local_y = min(local_y, max_y)
            if self.controls.isVisible() and (
                self.controls.y() != 0 or self.controls.width() != BUTTON_WIDTH * 3
            ):
                self._position_controls(maximized=True)
        local_pos = QPoint(local_x, local_y)

        if not zoomed:
            win_rect = _wintypes.RECT()
            if not _user32().GetWindowRect(hwnd, ctypes.byref(win_rect)):
                return None
            rel_x = screen_x - int(win_rect.left)
            rel_y = screen_y - int(win_rect.top)
            win_w = int(win_rect.right) - int(win_rect.left)
            win_h = int(win_rect.bottom) - int(win_rect.top)
            border = max(RESIZE_BORDER, round(RESIZE_BORDER * dpr))
            top_border = max(3, round(3 * dpr)) if self.controls.geometry().contains(local_pos) else border
            left = rel_x < border
            right = rel_x >= win_w - border
            top = rel_y < top_border
            bottom = rel_y >= win_h - border
            if top and left:
                self._clear_max_hover()
                return True, _HTTOPLEFT
            if top and right:
                self._clear_max_hover()
                return True, _HTTOPRIGHT
            if bottom and left:
                self._clear_max_hover()
                return True, _HTBOTTOMLEFT
            if bottom and right:
                self._clear_max_hover()
                return True, _HTBOTTOMRIGHT
            if left:
                self._clear_max_hover()
                return True, _HTLEFT
            if right:
                self._clear_max_hover()
                return True, _HTRIGHT
            if top:
                self._clear_max_hover()
                return True, _HTTOP
            if bottom:
                self._clear_max_hover()
                return True, _HTBOTTOM

        if self.controls.isVisible():
            max_rect = self._button_rect_in_window(self.controls.maximize_button)
            if max_rect.contains(local_pos):
                self.controls.maximize_button.set_native_hovered(True)
                return True, _HTMAXBUTTON
            self._clear_max_hover()
            if self.controls.geometry().contains(local_pos):
                return True, _HTCLIENT
        else:
            self._clear_max_hover()

        if self.is_draggable_at(local_pos):
            return True, _HTCAPTION
        return True, _HTCLIENT

    def _clear_max_hover(self) -> None:
        self.controls.maximize_button.set_native_hovered(False)
