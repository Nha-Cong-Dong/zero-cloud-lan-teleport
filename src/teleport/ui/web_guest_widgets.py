"""Các widget phụ và hàm tiện ích cho trang Chia sẻ qua trình duyệt (`WebGuestPage`)."""

from __future__ import annotations

import functools
import importlib.resources
import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QPoint,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QContextMenuEvent,
    QFocusEvent,
    QGuiApplication,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QWidget,
)

from teleport.ui import theme
from teleport.ui.chat_bubbles_base import (
    THUMB_FILE_CARD_HEIGHT,
    THUMB_FILE_CARD_WIDTH,
    THUMB_SINGLE_HEIGHT,
    THUMB_SINGLE_WIDTH,
    _BubbleIconAction,
    _ThumbGrid,
    _ThumbLabel,
)
from teleport.ui.widgets import (
    AvatarKind,
    BubbleEmphasis,
    ChatBubble,
    Direction,
    Presence,
    paint_avatar,
)

if TYPE_CHECKING:
    from teleport.app.node import Node


@functools.lru_cache(maxsize=1)
def _load_web_font_bytes() -> bytes | None:
    """Đọc tệp font tiêu đề Bricolage Grotesque đóng gói trong `teleport.ui.assets.fonts` để phục vụ Web."""
    try:
        ref = importlib.resources.files("teleport.ui").joinpath("assets/fonts/BricolageGrotesque.ttf")
        return ref.read_bytes()
    except OSError:
        return None


def qr_matrix_to_pixmap(matrix: list[list[bool]], module_size: int = 6, border: int = 4) -> QPixmap:
    """Chuyển đổi ma trận QR boolean sang QPixmap để hiển thị trong giao diện Qt."""
    size = len(matrix)
    full_size = (size + 2 * border) * module_size
    img = QImage(full_size, full_size, QImage.Format.Format_RGB32)
    tok = theme.tokens(dark=False)
    img.fill(tok.surface_raised)
    painter = QPainter(img)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(tok.text))
    for r in range(size):
        for c in range(size):
            if matrix[r][c]:
                painter.drawRect(
                    (c + border) * module_size,
                    (r + border) * module_size,
                    module_size,
                    module_size,
                )
    painter.end()
    return QPixmap.fromImage(img)


def _guest_appearance(node: Node) -> tuple[str, str]:
    settings_obj = getattr(node, "_settings", None)
    ui_theme = getattr(settings_obj, "theme", None) or theme.current_mode().setting_value or "system"
    ui_accent = getattr(settings_obj, "accent", None) or theme.current_accent()
    return ui_theme, ui_accent


def _format_pin(pin: str) -> str:
    clean = pin.strip()
    if len(clean) == 6 and clean.isdigit():
        return f"{clean[:3]} {clean[3:]}"
    return clean


log = logging.getLogger(__name__)

_RECEIVED_GROUP_WINDOW = 30.0
_SHARED_GROUP_WINDOW = 5.0
_GROUP_MIN_ITEMS = 2
_DONE_SOUND_INTERVAL = 1.5


class _HoverActionRow(QWidget):
    """Hàng bong bóng tin nhắn: ẩn nút sao chép khi nghỉ, hiện khi di chuột hoặc đang báo “Đã chép”."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._action_btn: QWidget | None = None
        self._hovered = False
        self._pinned = False

    def bind_action(self, btn: QWidget) -> None:
        self._action_btn = btn
        pol = btn.sizePolicy()
        pol.setRetainSizeWhenHidden(True)
        btn.setSizePolicy(pol)
        btn.setVisible(False)

    def set_pinned(self, pinned: bool) -> None:
        self._pinned = bool(pinned)
        self._sync_action_visibility()

    def _sync_action_visibility(self) -> None:
        if self._action_btn is not None:
            self._action_btn.setVisible(self._hovered or self._pinned)

    def enterEvent(self, event: object) -> None:
        self._hovered = True
        self._sync_action_visibility()
        super().enterEvent(event)  # type: ignore[arg-type]

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._sync_action_visibility()
        super().leaveEvent(event)


class _InnerScrollArea(QScrollArea):
    """Vùng cuộn con cho danh sách mở rộng; giữ lăn chuột bên trong, không cuộn lây ra khung chat."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; }")

    def wheelEvent(self, event: QWheelEvent) -> None:
        super().wheelEvent(event)
        event.accept()


class _ElidedLabel(QLabel):
    """Nhãn một dòng tự cắt gọn giữa (`ElideMiddle`), không xuống dòng khi tên có dấu cách."""

    def __init__(
        self,
        text: str = "",
        parent: QWidget | None = None,
        *,
        max_hint_width: int = 280,
        muted: bool = False,
        inverted: bool = False,
    ) -> None:
        super().__init__(text, parent)
        self._max_hint_width = max(80, int(max_hint_width))
        self._muted = bool(muted)
        self._inverted = bool(inverted)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        adv = self.fontMetrics().horizontalAdvance(self.text()) + 4
        return QSize(min(max(48, adv), self._max_hint_width), base.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(48, super().sizeHint().height())

    def paintEvent(self, _event: QPaintEvent) -> None:
        tok = theme.tokens_for(self)
        painter = QPainter(self)
        try:
            painter.setFont(self.font())
            if self._inverted:
                pen_col = QColor(tok.surface)
                if self._muted:
                    pen_col.setAlpha(186)
            else:
                pen_col = tok.text_muted if self._muted else tok.text
            painter.setPen(pen_col)
            text = self.fontMetrics().elidedText(
                self.text(), Qt.TextElideMode.ElideMiddle, max(0, self.width())
            )
            painter.drawText(
                self.rect(),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                text,
            )
        finally:
            painter.end()


class _WebGuestCardBubble(ChatBubble):
    """Bong bóng chat Web Guest dùng chung hình dáng, ảnh không viền và nút tròn bên ngoài của Peer Chat."""

    clicked = Signal()

    def __init__(
        self,
        direction: Direction,
        parent: QWidget | None = None,
        *,
        borderless: bool = False,
        emphasis: BubbleEmphasis = BubbleEmphasis.NONE,
    ) -> None:
        super().__init__(direction, parent, emphasis=emphasis)
        self._borderless = bool(borderless)
        self._clickable = False
        self._hovered = False
        self._row_hovered = False
        self._menu_open = False
        self._photo_label: _ThumbLabel | None = None
        self._photo_grid: _ThumbGrid | None = None
        self._menu_builder: Callable[[QMenu, tuple[Path, int] | None], None] | None = None
        self.more_button: _BubbleIconAction | None = None
        self._actions_bar: QWidget | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if self._borderless:
            self.body().setContentsMargins(0, 0, 0, 0)
            self.body().setSpacing(0)

    def set_clickable(self, enabled: bool) -> None:
        self._clickable = bool(enabled)
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._clickable else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            self._clickable
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _draws_card_frame(self) -> bool:
        return not self._borderless

    def is_warm_mono_out(self) -> bool:
        return (
            self.direction is Direction.OUT
            and self.emphasis is not BubbleEmphasis.DANGER
            and theme.is_dark_palette(QGuiApplication.palette())
            and theme.current_accent() == "graphite"
        )

    def _bubble_fill(self, t: theme.Tokens) -> QColor:
        if self.is_warm_mono_out():
            return t.text
        return super()._bubble_fill(t)

    def bind_media(
        self,
        *,
        photo_label: _ThumbLabel | None = None,
        photo_grid: _ThumbGrid | None = None,
    ) -> None:
        self._photo_label = photo_label
        self._photo_grid = photo_grid

    def set_available_card_width(self, card_width: int) -> None:
        margins = self.body().contentsMargins()
        inner_w = max(180, int(card_width) - margins.left() - margins.right())
        if self._photo_grid is not None:
            self._photo_grid.set_max_width(inner_w)
        if self._photo_label is not None:
            if self._photo_label.is_file_card():
                w = min(THUMB_FILE_CARD_WIDTH, inner_w)
                h = THUMB_FILE_CARD_HEIGHT
            else:
                w = min(THUMB_SINGLE_WIDTH, inner_w)
                h = max(100, round(w * THUMB_SINGLE_HEIGHT / THUMB_SINGLE_WIDTH))
            if self._photo_label.width() != w or self._photo_label.height() != h:
                self._photo_label.setFixedSize(w, h)

    def set_actions_menu_builder(
        self,
        builder: Callable[[QMenu, tuple[Path, int] | None], None],
        *,
        more_obj_name: str = "webGuestMoreBubbleButton",
    ) -> None:
        """Gắn đúng 1 nút tròn `⋯` ẩn/hiện khi di chuột cả hàng và dùng chung menu với chuột phải."""
        self._menu_builder = builder
        if self.more_button is None:
            t = QCoreApplication.translate
            more_btn = _BubbleIconAction("more_horizontal", self)
            more_btn.setObjectName(more_obj_name)
            label = t("Chat", "Thao tác khác")
            more_btn.setText(label)
            more_btn.setAccessibleName(label)
            more_btn.setVisible(True)
            more_btn.clicked.connect(self._open_more_menu)
            more_btn.focus_changed.connect(lambda _on: self._sync_hover_actions())
            bar = QWidget(self)
            bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            lay = QHBoxLayout(bar)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(6)
            lay.addWidget(more_btn, 0, Qt.AlignmentFlag.AlignVCenter)
            bar.setVisible(False)
            self.more_button = more_btn
            self._actions_bar = bar
            self.set_side_actions(bar)
        else:
            self.more_button.setObjectName(more_obj_name)

    def _has_focus_within(self) -> bool:
        if self.hasFocus():
            return True
        fw = QApplication.focusWidget()
        return fw is not None and self.isAncestorOf(fw)

    def _sync_hover_actions(self) -> None:
        if self._actions_bar is None:
            return
        show = self._hovered or self._row_hovered or self._menu_open or self._has_focus_within()
        self.set_side_actions_visible(show)

    def set_row_hovered(self, hovered: bool) -> None:
        if self._row_hovered == hovered:
            return
        self._row_hovered = hovered
        self._sync_hover_actions()

    def enterEvent(self, event: object) -> None:
        self._hovered = True
        self._sync_hover_actions()
        super().enterEvent(event)  # type: ignore[arg-type]

    def leaveEvent(self, event: QEvent) -> None:
        if not self._menu_open:
            self._hovered = False
            self._sync_hover_actions()
        super().leaveEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self._sync_hover_actions()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._sync_hover_actions()

    def _on_context_menu_closed(self) -> None:
        self._menu_open = False
        self._hovered = self.underMouse()
        parent = self.parentWidget()
        self._row_hovered = parent.underMouse() if parent is not None else False
        self._sync_hover_actions()

    def build_actions_menu(self, *, hit_tile: tuple[Path, int] | None = None) -> QMenu:
        menu = QMenu(self)
        menu.setObjectName("webGuestBubbleContextMenu")
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        theme.style_menu(menu)
        if self._menu_builder is not None:
            self._menu_builder(menu, hit_tile)
        return menu

    def _popup_actions_menu(self, global_pos: QPoint, *, hit_tile: tuple[Path, int] | None = None) -> None:
        if self._menu_builder is None:
            return
        menu = self.build_actions_menu(hit_tile=hit_tile)
        if not menu.actions():
            menu.deleteLater()
            return
        self._menu_open = True
        menu.aboutToHide.connect(self._on_context_menu_closed)
        menu.popup(global_pos)

    def _open_more_menu(self) -> None:
        if self.more_button is None:
            return
        pos = self.more_button.mapToGlobal(self.more_button.rect().bottomLeft())
        self._popup_actions_menu(pos)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if self._menu_builder is None:
            super().contextMenuEvent(event)
            return
        hit_tile = (
            self._photo_grid.tile_at_global(event.globalPos())
            if self._photo_grid is not None and not self._photo_grid.isHidden()
            else None
        )
        self._popup_actions_menu(event.globalPos(), hit_tile=hit_tile)
        event.accept()

    def set_side_buttons(self, buttons: Sequence[QWidget]) -> None:
        if not buttons:
            return
        bar = QWidget(self)
        bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for btn in buttons:
            btn.setParent(bar)
            btn.setVisible(True)
            lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.set_side_actions(bar)


def _plain_label(text: str = "", parent: QWidget | None = None, *, object_name: str = "") -> QLabel:
    label = QLabel(text, parent)
    if object_name:
        label.setObjectName(object_name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _safe_path_size(path: Path) -> int:
    try:
        if path.is_file():
            return path.stat().st_size
    except OSError:
        return 0
    return 0


class _SidebarFrame(QFrame):
    """Khung cột trái ưu tiên độ rộng cấu hình nhưng vẫn cho phép cửa sổ thu hẹp."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preferred_width = 340
        self.setMinimumWidth(160)
        self.setMaximumWidth(340)

    def set_preferred_width(self, width: int) -> None:
        if self._preferred_width == width:
            return
        self._preferred_width = width
        self.setMinimumWidth(min(160, width))
        self.setMaximumWidth(width)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        return QSize(self._preferred_width, base.height())

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        return QSize(160, base.height())


_PEER_FLASH_DURATION_S = 1.8
_PEER_FLASH_PULSES = 2
_PEER_FLASH_TICK_MS = 33
_TEXT_SOUND_MIN_INTERVAL_S = 0.5


class _PeerItemButton(QPushButton):
    """Nút thiết bị cột trái có avatar tròn, chấm trạng thái và hai dòng chữ đồng bộ MainWindow."""

    def __init__(
        self,
        *,
        title: str,
        subtitle: str,
        online: bool,
        selected: bool,
        unread: int = 0,
        flash_level: float = 0.0,
        parent: QWidget | None = None,
    ) -> None:
        text = f"{title} ({unread})\n{subtitle}" if unread > 0 else f"{title}\n{subtitle}"
        super().__init__(text, parent)
        self._title = title
        self._subtitle = subtitle
        self._online = online
        self._selected = selected
        self._unread = max(0, int(unread))
        self._flash_level = max(0.0, min(1.0, float(flash_level)))
        self.setObjectName("webGuestPeerItemBtn")
        self.setMinimumHeight(56)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    @property
    def unread_count(self) -> int:
        """Số tin nhắn chưa đọc hiện trên thẻ thiết bị."""
        return self._unread

    @property
    def flash_level(self) -> float:
        """Cường độ hiệu ứng nhấp nháy báo tin mới hiện tại (`0.0..1.0`)."""
        return self._flash_level

    def set_flash_level(self, level: float) -> None:
        """Cập nhật cường độ nhấp nháy báo tin mới (`0.0..1.0`)."""
        clamped = max(0.0, min(1.0, float(level)))
        if abs(clamped - self._flash_level) < 0.005:
            return
        self._flash_level = clamped
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        tok = theme.tokens_for(self)
        hovered = self.underMouse() and not self._selected
        if self._selected:
            bg = QColor(tok.selected)
            border = QColor(Qt.GlobalColor.transparent)
        elif hovered:
            bg = theme.blend(tok.sidebar, tok.selected, 0.55)
            border = QColor(Qt.GlobalColor.transparent)
        else:
            bg = QColor(Qt.GlobalColor.transparent)
            border = QColor(Qt.GlobalColor.transparent)

        ring = bg if bg.alpha() > 0 else QColor(tok.sidebar)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            path = QPainterPath()
            path.addRoundedRect(rect, 10.0, 10.0)
            if bg.alpha() > 0:
                painter.fillPath(path, bg)
            if self._flash_level > 0.0:
                flash_fill = QColor(tok.accent_strong)
                flash_fill.setAlpha(int(46 * self._flash_level))
                painter.fillPath(path, flash_fill)
                painter.setPen(QPen(QColor(tok.accent_strong), 1.0 + 1.2 * self._flash_level))
                painter.drawPath(path)
            elif border.alpha() > 0:
                painter.setPen(QPen(border, 1.0))
                painter.drawPath(path)

            av_size = 36.0
            av_x = 12.0
            av_y = (self.height() - av_size) / 2.0
            paint_avatar(
                painter,
                QRectF(av_x, av_y, av_size, av_size),
                kind=AvatarKind.DESKTOP,
                presence=Presence.ONLINE if self._online else Presence.OFFLINE,
                emphasis=False,
                ring=ring,
                tokens=tok,
                dpr=self.devicePixelRatioF(),
            )

            badge_font = theme.font_for(theme.TextStyle.CAPTION, self.font())
            badge_font.setBold(True)
            pill_w = 0.0
            pill_h = 20.0
            badge_txt = ""
            if self._unread > 0:
                badge_txt = "99+" if self._unread > 99 else str(self._unread)
                painter.setFont(badge_font)
                pill_w = max(20.0, float(painter.fontMetrics().horizontalAdvance(badge_txt) + 12))
                badge_reserve = pill_w + 8.0
            elif self._flash_level > 0.0:
                badge_reserve = 20.0
            else:
                badge_reserve = 0.0

            text_x = av_x + av_size + 12.0
            text_w = max(24.0, self.width() - text_x - 12.0 - badge_reserve)
            title_font = theme.font_for(theme.TextStyle.BODY, self.font())
            title_font.setBold(True)
            sub_font = theme.font_for(theme.TextStyle.CAPTION, self.font())

            title_col = QColor(tok.text)
            sub_col = QColor(tok.text_muted)

            painter.setFont(title_font)
            fm_t = painter.fontMetrics()
            elided_t = fm_t.elidedText(self._title, Qt.TextElideMode.ElideRight, int(text_w))

            painter.setFont(sub_font)
            fm_s = painter.fontMetrics()
            elided_s = fm_s.elidedText(self._subtitle, Qt.TextElideMode.ElideRight, int(text_w))

            total_h = fm_t.height() + 2 + fm_s.height()
            top_y = max(6.0, (self.height() - total_h) / 2.0)

            painter.setFont(title_font)
            painter.setPen(title_col)
            painter.drawText(
                QRectF(text_x, top_y, text_w, float(fm_t.height())),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided_t,
            )

            painter.setFont(sub_font)
            painter.setPen(sub_col)
            painter.drawText(
                QRectF(text_x, top_y + fm_t.height() + 2.0, text_w, float(fm_s.height())),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided_s,
            )

            if self._unread > 0:
                pill_x = self.width() - 12.0 - pill_w
                pill_y = (self.height() - pill_h) / 2.0
                pill_rect = QRectF(pill_x, pill_y, pill_w, pill_h)
                if self._flash_level > 0.0:
                    grow = 4.0 * (1.0 - self._flash_level)
                    halo_rect = pill_rect.adjusted(-grow, -grow, grow, grow)
                    halo_col = QColor(tok.danger)
                    halo_col.setAlpha(int(95 * self._flash_level))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(halo_col)
                    painter.drawRoundedRect(
                        halo_rect,
                        (pill_h + 2.0 * grow) / 2.0,
                        (pill_h + 2.0 * grow) / 2.0,
                    )
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(tok.danger))
                painter.drawRoundedRect(pill_rect, pill_h / 2.0, pill_h / 2.0)
                painter.setFont(badge_font)
                painter.setPen(QColor(tok.danger_bg))
                painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, badge_txt)
            elif self._flash_level > 0.0:
                dot_cx = self.width() - 18.0
                dot_cy = self.height() / 2.0
                halo_r = 4.0 + 5.0 * (1.0 - self._flash_level)
                halo_col = QColor(tok.danger)
                halo_col.setAlpha(int(120 * self._flash_level))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo_col)
                painter.drawEllipse(QRectF(dot_cx - halo_r, dot_cy - halo_r, halo_r * 2.0, halo_r * 2.0))
                painter.setBrush(QColor(tok.danger))
                painter.drawEllipse(QRectF(dot_cx - 4.0, dot_cy - 4.0, 8.0, 8.0))
        finally:
            painter.end()
