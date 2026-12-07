"""Hằng số bố cục và hàm tiện ích nền cho hệ thành phần `teleport.ui.widgets`."""

from __future__ import annotations

import html
import weakref
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QWidget
from shiboken6 import isValid

ICON_BUTTON_SIZE = 36  # px, cạnh của nút chỉ có icon (vùng chạm ≥ 24, WCAG 2.5.8)
_ICON_SIZE = 20  # px, icon của nút và của InfoBar
_BADGE_DOT = 8  # px, chấm của StatusBadge
_EMPTY_BADGE = 56  # px, vòng tròn icon của EmptyState
_EMPTY_MAX_WIDTH = 440  # px, khối nội dung của EmptyState
BUBBLE_MAX_RATIO = 0.62
_OFFLINE_ICON_OPACITY = 0.6
_TEXT_FLAGS = Qt.TextInteractionFlag.TextSelectableByMouse  # như nhãn của `main_window`
_PALETTE_EVENTS = (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange)


def safe_tooltip(text: str) -> str:
    """Tooltip hiện đúng nguyên chữ `text`: ép rich text, thoát `<` `>` `&`, giữ xuống dòng.

    Tooltip của Qt tự đoán rich text, nên mọi tooltip chứa chữ của máy khác phải qua hàm này.
    """
    return "<qt>" + html.escape(text).replace("\n", "<br>") + "</qt>"


def _plain_label(parent: QWidget | None = None) -> QLabel:
    label = QLabel(parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _demibold(font: QFont) -> QFont:
    result = QFont(font)
    result.setWeight(QFont.Weight.DemiBold)
    return result


def _repolish(widget: QWidget) -> None:
    """Áp lại stylesheet sau khi đổi dynamic property của widget đã polish."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


def _set_shown(widget: QWidget, shown: bool) -> None:
    """Ẩn/hiện `widget` theo nội dung mà không bao giờ biến widget chưa có cha thành cửa sổ riêng.

    Có cha (hoặc đã hiện): `setVisible(shown)`. Chưa có cha và chưa hiện: hiện thì chỉ bỏ cờ “ẩn tường
    minh” (không gọi `show`), nên widget hiện theo cha khi được đặt vào layout của một widget sắp hiện,
    hoặc khi bên gọi tự `show()`; ẩn thì `setVisible(False)` (không mở cửa sổ nào).
    """
    if shown and widget.parentWidget() is None and not widget.isVisible():
        widget.setAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide, False)
        return
    widget.setVisible(shown)


def _weak(method: Callable[..., Any]) -> Callable[..., None]:
    """Bọc phương thức của một QObject bằng tham chiếu yếu (xem sổ đăng ký ở `ui/motion.py`)."""
    ref = weakref.WeakMethod(method)

    def call(*args: Any) -> None:
        bound = ref()
        if bound is not None and isValid(getattr(bound, "__self__", None)):
            bound(*args)

    return call


def _unit(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 1.0
    return max(0.0, min(1.0, number))


def _check_label(label: str) -> None:
    if not label.strip():
        raise ValueError("IconButton cần nhãn không rỗng")
