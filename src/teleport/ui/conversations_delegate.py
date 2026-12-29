"""Delegate tự vẽ hàng cuộc trò chuyện và view `_ConversationView` cho `teleport.ui.conversations`."""

from __future__ import annotations

import contextlib
import weakref
from collections.abc import Callable, Iterable
from enum import StrEnum
from typing import Any

from PySide6.QtCore import (
    QAbstractItemModel,
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFocusEvent,
    QFont,
    QFontMetrics,
    QHideEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)
from shiboken6 import isValid

from teleport.app.devices import DeviceView
from teleport.ui import icons, motion, send, theme
from teleport.ui.radar import (
    DEVICE_ID_ROLE,
    DEVICE_ROLE,
    can_receive_files,
)
from teleport.ui.widgets import AvatarKind, Presence, paint_avatar

_Index = QModelIndex | QPersistentModelIndex
_ENTER_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
_PALETTE_EVENTS = (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange)

# Hằng số hình học & role đồng bộ với `conversations.py`.
PRESENCE_ROLE = Qt.ItemDataRole.UserRole + 20
STATUS_ROLE = Qt.ItemDataRole.UserRole + 21
TONE_ROLE = Qt.ItemDataRole.UserRole + 22
TIME_ROLE = Qt.ItemDataRole.UserRole + 23
UNREAD_ROLE = Qt.ItemDataRole.UserRole + 24
PINNED_ROLE = Qt.ItemDataRole.UserRole + 25
NICKNAME_ROLE = Qt.ItemDataRole.UserRole + 26

MIN_ROW_HEIGHT = 64
ROW_GAP = 2
AVATAR_SIZE = 42
COMPACT_CELL = 48
_PADDING = 10
_AVATAR_GAP = 12
_TIME_GAP = 8
_LINE_GAP = 3
_WARNING_ICON = 16
_WARNING_SOURCE = 20
_DROP_GLOW_MAX = 1.0


class StatusTone(StrEnum):
    """Mức của dòng phụ: màu chữ (và icon cảnh báo) do delegate chọn."""

    NORMAL = "normal"
    BUSY = "busy"
    WARNING = "warning"
    DANGER = "danger"


def _drop_text(count: int) -> str:
    from teleport.ui.conversations import drop_text

    return drop_text(count)


def _role_presence(index: _Index) -> Presence:
    # Qua `QVariant`, `StrEnum` có thể về thành `str` thường: dựng lại enum.
    try:
        return Presence(index.data(PRESENCE_ROLE))
    except ValueError:
        return Presence.NONE


def _role_tone(index: _Index) -> StatusTone:
    try:
        return StatusTone(index.data(TONE_ROLE))
    except ValueError:
        return StatusTone.NORMAL


def _row_cell(rect: QRectF, compact: bool) -> QRectF:
    """Ô mang nền của một hàng: dạng đầy đủ là `rect` thu `ROW_GAP/2` trên dưới; thu gọn là ô
    `COMPACT_CELL` căn giữa."""
    row = QRectF(rect).adjusted(0, ROW_GAP / 2, 0, -ROW_GAP / 2)
    if not compact:
        return row
    center = row.center()
    return QRectF(center.x() - COMPACT_CELL / 2, center.y() - COMPACT_CELL / 2, COMPACT_CELL, COMPACT_CELL)


def _mix(a: QColor, b: QColor) -> QColor:
    return QColor((a.red() + b.red()) // 2, (a.green() + b.green()) // 2, (a.blue() + b.blue()) // 2)


class ConversationDelegate(QStyledItemDelegate):
    """Vẽ một hàng của danh sách cuộc trò chuyện (xem docstring module)."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.compact = False
        self._name_font = QFont()
        self._caption_font = QFont()
        self._row_height = MIN_ROW_HEIGHT + ROW_GAP
        self.set_base_font(QFont())

    def set_base_font(self, base: QFont) -> None:
        """Dựng font tên, font dòng phụ và chiều cao hàng từ font thân `base` (font của danh sách)."""
        name = theme.font_for(theme.TextStyle.SECTION, base)
        if base.pointSizeF() > 0:
            name.setPointSizeF(base.pointSizeF())
        elif base.pixelSize() > 0:
            name.setPixelSize(base.pixelSize())
        name.setWeight(QFont.Weight.DemiBold)
        self._name_font = name
        self._caption_font = theme.font_for(theme.TextStyle.CAPTION, base)
        text = QFontMetrics(name).lineSpacing() + QFontMetrics(self._caption_font).lineSpacing() + 16
        self._row_height = max(MIN_ROW_HEIGHT, text) + ROW_GAP

    def row_height(self) -> int:
        """Chiều cao một hàng, kể cả khe giữa hai hàng."""
        return self._row_height

    @property
    def name_font(self) -> QFont:
        return QFont(self._name_font)

    @property
    def caption_font(self) -> QFont:
        return QFont(self._caption_font)

    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        return QSize(COMPACT_CELL, self._row_height)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        widget = option.widget
        t = theme.tokens_for(widget)
        dark = theme.is_dark_palette(QApplication.palette())
        state = option.state
        selected = bool(state & QStyle.StateFlag.State_Selected)
        hovered = bool(state & QStyle.StateFlag.State_MouseOver)
        focused = bool(state & QStyle.StateFlag.State_HasFocus)
        drop_count = 0
        if isinstance(widget, _ConversationView) and widget.is_drop_index(index):
            drop_count = max(1, widget.drop_count())
        if selected:
            background: QColor | None = t.selected
        elif hovered:
            background = _mix(t.sidebar, t.selected)
        else:
            background = None
        ring = background if background is not None else t.sidebar
        if selected and isinstance(widget, _ConversationView):
            background = None  # view vẽ nền hàng được chọn (thanh chọn trượt); vành avatar giữ `ring`

        cell = _row_cell(QRectF(option.rect), self.compact)
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            presence = _role_presence(index)
            if background is not None:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(background)
                painter.drawRoundedRect(cell, theme.RADIUS_BLOCK, theme.RADIUS_BLOCK)
            view = widget if isinstance(widget, _ConversationView) else None
            glow = view.drop_glow(index) * _DROP_GLOW_MAX if view is not None else 0.0
            if glow > 0.0 and not selected:
                overlay = QColor(t.accent_subtle)
                overlay.setAlphaF(overlay.alphaF() * min(1.0, glow))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(overlay)
                painter.drawRoundedRect(cell, theme.RADIUS_BLOCK, theme.RADIUS_BLOCK)
                ring = theme.blend(ring, t.accent_subtle, glow)
            previous, progress = view.presence_fade(index) if view is not None else (None, 1.0)
            dpr = widget.devicePixelRatioF() if widget is not None else 1.0
            if self.compact:
                self._paint_compact(painter, cell, index, presence, ring, t, dpr, previous, progress)
            else:
                self._paint_full(painter, cell, index, presence, ring, t, dpr, drop_count, previous, progress)
            if drop_count:
                pen = QPen(t.text if selected else t.accent_strong, 2)
                pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(cell.adjusted(1, 1, -1, -1), theme.RADIUS_BLOCK, theme.RADIUS_BLOCK)
            elif focused and (
                widget is None or widget.window().testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange)
            ):
                painter.setPen(QPen(theme.focus_ring_color(dark), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(cell.adjusted(1, 1, -1, -1), theme.RADIUS_BLOCK, theme.RADIUS_BLOCK)
        finally:
            painter.restore()

    # -- Bên trong ------------------------------------------------------------------------------

    @staticmethod
    def _avatar_kind_for(index: _Index) -> AvatarKind:
        view = index.data(DEVICE_ROLE)
        if isinstance(view, DeviceView) and (view.os or "").lower() in ("android", "ios"):
            return AvatarKind.PHONE
        return AvatarKind.DESKTOP

    @staticmethod
    def _avatar(
        painter: QPainter,
        rect: QRectF,
        presence: Presence,
        ring: QColor,
        t: theme.Tokens,
        dpr: float,
        previous: Presence | None = None,
        progress: float = 1.0,
        kind: AvatarKind = AvatarKind.DESKTOP,
    ) -> None:
        paint_avatar(
            painter,
            rect,
            kind=kind,
            presence=presence,
            emphasis=False,
            ring=ring,
            tokens=t,
            dpr=dpr,
            previous=previous,
            progress=progress,
        )

    @staticmethod
    def _warning_icon(painter: QPainter, rect: QRectF, color: QColor, dpr: float) -> None:
        # `warning` chỉ có cỡ 20 trong `icons.SIZES`: vẽ pixmap 20 thu vào ô 16×16.
        pm = icons.pixmap("warning", _WARNING_SOURCE, color, dpr)
        if not pm.isNull():
            painter.drawPixmap(rect, pm, QRectF(pm.rect()))

    def _paint_full(
        self,
        painter: QPainter,
        rect: QRectF,
        index: _Index,
        presence: Presence,
        ring: QColor,
        t: theme.Tokens,
        dpr: float,
        drop_count: int,
        previous: Presence | None = None,
        progress: float = 1.0,
    ) -> None:
        avatar = QRectF(rect.left() + _PADDING, rect.center().y() - AVATAR_SIZE / 2, AVATAR_SIZE, AVATAR_SIZE)
        self._avatar(
            painter,
            avatar,
            presence,
            ring,
            t,
            dpr,
            previous,
            progress,
            kind=self._avatar_kind_for(index),
        )

        painter.save()
        if presence is Presence.OFFLINE and not drop_count:
            painter.setOpacity(0.65)

        name_metrics = QFontMetrics(self._name_font)
        caption_metrics = QFontMetrics(self._caption_font)
        name_h = name_metrics.lineSpacing()
        caption_h = caption_metrics.lineSpacing()
        left = avatar.right() + _AVATAR_GAP
        right = rect.right() - _PADDING
        top = rect.center().y() - (name_h + _LINE_GAP + caption_h) / 2

        when = index.data(TIME_ROLE)
        when = when if isinstance(when, str) else ""
        name_right = right
        if when:
            width = caption_metrics.horizontalAdvance(when)
            painter.setFont(self._caption_font)
            painter.setPen(t.text_muted)
            painter.drawText(
                QRectF(right - width, top, width, name_h),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                when,
            )
            name_right = right - width - _TIME_GAP
        pinned = bool(index.data(PINNED_ROLE))
        if pinned and name_right - left > 18:
            # Dấu ghim nét đơn tối giản (không dùng emoji)
            px = name_right - 9.0
            py = top + name_h / 2.0
            painter.save()
            painter.setPen(QPen(t.accent_text, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(int(px - 3), int(py - 4), int(px + 3), int(py - 4))
            painter.drawLine(int(px), int(py - 4), int(px), int(py + 4))
            painter.restore()
            name_right -= 14.0
        name = index.data(Qt.ItemDataRole.DisplayRole)
        name = name if isinstance(name, str) else ""
        name_width = max(0.0, name_right - left)
        painter.setFont(self._name_font)
        painter.setPen(t.text)
        painter.drawText(
            QRectF(left, top, name_width, name_h),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            name_metrics.elidedText(name, Qt.TextElideMode.ElideRight, int(name_width)),
        )

        line = QRectF(left, top + name_h + _LINE_GAP, max(0.0, right - left), caption_h)
        if drop_count:
            text, color, icon_color = _drop_text(drop_count), t.accent_text, None
        else:
            status = index.data(STATUS_ROLE)
            text = status if isinstance(status, str) else ""
            tone = _role_tone(index)
            if tone is StatusTone.BUSY:
                color, icon_color = t.accent_text, None
            elif tone is StatusTone.WARNING:
                color, icon_color = t.text, t.warning
            elif tone is StatusTone.DANGER:
                color, icon_color = t.text, t.danger
            else:
                color, icon_color = t.text_muted, None
        if icon_color is not None:
            icon = QRectF(line.left(), line.center().y() - _WARNING_ICON / 2, _WARNING_ICON, _WARNING_ICON)
            self._warning_icon(painter, icon, icon_color, dpr)
            line.setLeft(line.left() + _WARNING_ICON + 4)
        unread_raw = index.data(UNREAD_ROLE)
        unread = int(unread_raw) if isinstance(unread_raw, int) and unread_raw > 0 else 0
        if unread and not drop_count and line.width() > 36:
            badge_text = "99+" if unread > 99 else str(unread)
            badge_w = max(18.0, float(caption_metrics.horizontalAdvance(badge_text) + 10))
            badge_h = 18.0
            badge_rect = QRectF(line.right() - badge_w, line.center().y() - badge_h / 2.0, badge_w, badge_h)
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(t.accent)
            painter.drawRoundedRect(badge_rect, badge_h / 2.0, badge_h / 2.0)
            painter.setPen(t.accent_text)
            painter.setFont(self._caption_font)
            painter.drawText(badge_rect, int(Qt.AlignmentFlag.AlignCenter), badge_text)
            painter.restore()
            line.setRight(badge_rect.left() - 6.0)
        painter.setFont(self._caption_font)
        painter.setPen(color)
        painter.drawText(
            line,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            caption_metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(max(0.0, line.width()))),
        )
        painter.restore()

    def _paint_compact(
        self,
        painter: QPainter,
        cell: QRectF,
        index: _Index,
        presence: Presence,
        ring: QColor,
        t: theme.Tokens,
        dpr: float,
        previous: Presence | None = None,
        progress: float = 1.0,
    ) -> None:
        avatar = QRectF(
            cell.center().x() - AVATAR_SIZE / 2, cell.center().y() - AVATAR_SIZE / 2, AVATAR_SIZE, AVATAR_SIZE
        )
        busy = 1.0 if presence is Presence.BUSY else 0.0
        if previous is not None and previous is not presence and progress < 1.0:
            # Vào BUSY: vòng hiện dần theo progress; rời BUSY: mờ dần theo 1 − progress.
            was_busy = 1.0 if previous is Presence.BUSY else 0.0
            busy = was_busy + (busy - was_busy) * max(0.0, progress)
        if busy > 0.0:
            painter.save()
            if busy < 1.0:
                painter.setOpacity(painter.opacity() * busy)
            painter.setPen(QPen(t.accent_strong, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(avatar.adjusted(-2, -2, 2, 2))
            painter.restore()
        self._avatar(
            painter,
            avatar,
            presence,
            ring,
            t,
            dpr,
            previous,
            progress,
            kind=self._avatar_kind_for(index),
        )
        unread_raw = index.data(UNREAD_ROLE)
        unread = int(unread_raw) if isinstance(unread_raw, int) and unread_raw > 0 else 0
        if unread:
            dot = QRectF(cell.right() - 10, cell.top() + 2, 8, 8)
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(t.accent_strong)
            painter.drawEllipse(dot)
            painter.restore()
        tone = _role_tone(index)
        if tone in (StatusTone.WARNING, StatusTone.DANGER):
            color = t.danger if tone is StatusTone.DANGER else t.warning
            icon = QRectF(cell.right() - _WARNING_ICON, cell.top(), _WARNING_ICON, _WARNING_ICON)
            self._warning_icon(painter, icon, color, dpr)


# ---- View ----------------------------------------------------------------------------------------


class _ConversationView(QListView):
    """`QListView` của danh sách cuộc trò chuyện (xem docstring module, “View”)."""

    menu_requested = Signal(QModelIndex, QPoint)  # hàng (có thể không hợp lệ), vị trí toàn màn hình
    files_dropped = Signal(QModelIndex, list)  # hàng (có thể không hợp lệ), list[QUrl]
    row_double_clicked = Signal(QModelIndex)  # bấm đúp chuột trái lên hàng
    row_entered = Signal(QModelIndex)  # Enter / Return trên hàng hiện hành (không tính phím tự lặp)
    metrics_changed = Signal()  # font đổi: chiều cao hàng có thể đổi

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("conversationList")
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setMouseTracking(True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setTabKeyNavigation(False)  # Tab do `focusNextPrevChild` xử lý
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        # Bề ngang tối thiểu là ô thu gọn, không phải `minimumSizeHint` của QAbstractScrollArea (rộng hơn
        # chỗ của cột trái thu gọn khi `sidebar_scroll` hiện thanh cuộn dọc).
        self.setMinimumWidth(COMPACT_CELL)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
        self._drop_index = QPersistentModelIndex()  # hàng đang được kéo file qua (tô viền)
        self._drop_id: str | None = None  # device_id của hàng đó (chỉ mục bền có thể mất hiệu lực)
        self._drop_count = 0
        self._drag_pos: QPoint | None = None  # vị trí kéo cuối (viewport) khi đang có file kéo qua
        self._drop_glow: dict[str, float] = {}  # device_id → mức sáng ∈ [0, 1] (spec G5 mục 3.2)
        self._presence_seen: dict[str, Presence] = {}  # device_id → presence lần cuối thấy
        self._presence_fade: dict[str, tuple[Presence, float]] = {}  # device_id → (cũ, tiến độ)
        self._watched_model: QAbstractItemModel | None = None
        # Nền hàng được chọn, trượt giữa các hàng (spec G3); vẽ trong paintEvent.
        self.selection_indicator = motion.SlidingRect(self.viewport(), motion.NORMAL)
        self._slide_pending = False  # người dùng vừa đổi lựa chọn: lần vẽ tới trượt
        self._layout_dirty = False  # hàng dời chỗ / đổi cỡ: lần vẽ tới nhảy thẳng

    # -- Thanh chọn -----------------------------------------------------------------------------

    def note_selection_changed(self) -> None:
        """Lựa chọn đổi: lần vẽ tới trượt nền tới hàng mới (chỉ khi view đang hiện)."""
        self._slide_pending = self.isVisible()
        self.viewport().update()

    def note_layout_changed(self) -> None:
        """Hàng dời chỗ hay đổi cỡ (sắp lại, thêm/bớt, thu gọn): lần vẽ tới nhảy thẳng."""
        self._layout_dirty = True
        self.viewport().update()

    def _selected_cell(self) -> QRectF | None:
        selection = self.selectionModel()
        if selection is None:
            return None
        for index in selection.selectedIndexes():
            if index.isValid():
                rect = self.visualRect(index)
                if rect.isValid():
                    return _row_cell(QRectF(rect), self._compact_delegate())
        return None

    def _compact_delegate(self) -> bool:
        delegate = self.itemDelegate()
        return bool(getattr(delegate, "compact", False))

    def paintEvent(self, event: QPaintEvent) -> None:
        indicator = self.selection_indicator
        indicator.move_to(self._selected_cell(), animate=self._slide_pending and not self._layout_dirty)
        self._slide_pending = False
        self._layout_dirty = False
        rect = indicator.rect
        if rect is not None:
            t = theme.tokens_for(self)
            painter = QPainter(self.viewport())
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(t.selected)
                painter.drawRoundedRect(rect, theme.RADIUS_BLOCK, theme.RADIUS_BLOCK)
            finally:
                painter.end()
        super().paintEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._layout_dirty = True

    # -- Model ----------------------------------------------------------------------------------

    def setModel(self, model: QAbstractItemModel | None) -> None:
        old = self._watched_model
        if old is not None and isValid(old):
            for signal, slot in self._model_slots(old):
                with contextlib.suppress(RuntimeError, TypeError):
                    signal.disconnect(slot)
        self._watched_model = None
        super().setModel(model)
        if model is not None:
            for signal, slot in self._model_slots(model):
                signal.connect(slot)
            self._watched_model = model
        self._sync_presence(None, animate=False)

    def _model_slots(self, model: QAbstractItemModel) -> list[tuple[Any, Callable[..., None]]]:
        return [
            (model.dataChanged, self._on_data_changed),
            (model.rowsInserted, self._on_rows_inserted),
            (model.rowsRemoved, self._on_rows_removed),
            (model.layoutChanged, self._on_layout_changed),
            (model.modelReset, self._on_model_reset),
        ]

    def _on_data_changed(self, top: QModelIndex, bottom: QModelIndex, roles: Any = None) -> None:
        if roles and PRESENCE_ROLE not in list(roles):
            return
        if not top.isValid() or not bottom.isValid():
            return
        self._sync_presence(range(top.row(), bottom.row() + 1), animate=True)

    def _on_rows_inserted(self, *_args: object) -> None:
        self._sync_presence(None, animate=True)

    def _on_rows_removed(self, *_args: object) -> None:
        self._sync_presence(None, animate=True)

    def _on_layout_changed(self, *_args: object) -> None:
        self._sync_presence(None, animate=True)

    def _on_model_reset(self) -> None:
        self._sync_presence(None, animate=False)

    # -- Chấm trạng thái (spec G5 mục 3.3) ------------------------------------------------------

    def presence_fade(self, index: _Index) -> tuple[Presence | None, float]:
        """(presence cũ, tiến độ) khi chấm của hàng đang chuyển màu; không thì (None, 1.0)."""
        device_id = index.data(DEVICE_ID_ROLE)
        fade = self._presence_fade.get(device_id) if isinstance(device_id, str) else None
        return (fade[0], fade[1]) if fade is not None else (None, 1.0)

    def _sync_presence(self, rows: Iterable[int] | None, *, animate: bool) -> None:
        """Ghi presence của các hàng `rows` (None: mọi hàng, rồi quên máy không còn)."""
        model = self.model()
        count = model.rowCount() if model is not None else 0
        seen: set[str] = set()
        for row in range(count) if rows is None else rows:
            if model is None or not 0 <= row < count:
                continue
            index = model.index(row, 0)
            device_id = index.data(DEVICE_ID_ROLE)
            if not isinstance(device_id, str):
                continue
            seen.add(device_id)
            presence = _role_presence(index)
            old = self._presence_seen.get(device_id)
            self._presence_seen[device_id] = presence
            if old is None or old is presence:
                continue
            token = motion.FAST if animate and self.isVisible() else motion.INSTANT
            if token is motion.FAST:
                self._presence_fade[device_id] = (old, 0.0)
            motion.animate_value(
                self,
                0.0,
                1.0,
                token,
                _presence_setter(self, device_id, old),
                key=f"presence:{device_id}",
                on_finished=_presence_finisher(self, device_id),
            )
        if rows is None:
            for device_id in [d for d in self._presence_seen if d not in seen]:
                del self._presence_seen[device_id]
                self._end_fades(device_id)
            self.viewport().update()

    def _end_fades(self, device_id: str) -> None:
        """Nhảy thẳng mọi hoạt ảnh của một máy tới cuối rồi quên nó."""
        motion.animate_value(self, 1.0, 1.0, motion.INSTANT, _noop, key=f"presence:{device_id}")
        motion.animate_value(self, 0.0, 0.0, motion.INSTANT, _noop, key=f"dropglow:{device_id}")
        self._presence_fade.pop(device_id, None)
        self._drop_glow.pop(device_id, None)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if "_drop_glow" not in self.__dict__:  # đang hủy (xem `motion.Loop`)
            return
        for device_id in {*self._drop_glow, *self._presence_fade}:
            motion.animate_value(self, 1.0, 1.0, motion.INSTANT, _noop, key=f"presence:{device_id}")
            motion.animate_value(self, 0.0, 0.0, motion.INSTANT, _noop, key=f"dropglow:{device_id}")
        self._drop_glow.clear()
        self._presence_fade.clear()
        self._drop_id = None  # hiện lại mà vẫn kéo trên hàng cũ thì `_set_drop` cho hàng sáng lại

    # -- Mức sáng khi kéo qua (spec G5 mục 3.2) -------------------------------------------------

    def drop_glow(self, index: _Index) -> float:
        """Mức sáng ∈ [0, 1] của hàng vì có file kéo qua (0 khi không có)."""
        device_id = index.data(DEVICE_ID_ROLE)
        return self._drop_glow.get(device_id, 0.0) if isinstance(device_id, str) else 0.0

    def _fade_glow(self, device_id: str, end: float) -> None:
        token = motion.FAST if self.isVisible() else motion.INSTANT
        # Ghi id ngay (giá trị hiện tại): hoạt ảnh mới chưa phát `valueChanged`, mà `hideEvent` chỉ huỷ
        # hoạt ảnh của id có trong dict.
        current = self._drop_glow.setdefault(device_id, 0.0)
        motion.animate_value(
            self,
            current,
            end,
            token,
            _glow_setter(self, device_id),
            key=f"dropglow:{device_id}",
            on_finished=_glow_finisher(self, device_id),
        )

    # -- Kéo thả --------------------------------------------------------------------------------

    def drop_target(self) -> str | None:
        """device_id của hàng đang được tô vì có file kéo qua; không có → None."""
        if not self._drop_index.isValid():
            return None
        device_id = self._drop_index.data(DEVICE_ID_ROLE)
        return device_id if isinstance(device_id, str) else None

    def drop_count(self) -> int:
        """Số file đang kéo qua hàng được tô (0 khi không có)."""
        return self._drop_count if self._drop_index.isValid() else 0

    def is_drop_index(self, index: _Index) -> bool:
        return self._drop_index.isValid() and QPersistentModelIndex(index) == self._drop_index

    def preview_drop(self, device_id: str | None, count: int) -> None:
        """Tô hàng của `device_id` như đang có `count` file kéo qua (None: bỏ tô); cùng đường với kéo."""
        index = QModelIndex()
        model = self.model()
        if device_id is not None and model is not None:
            for row in range(model.rowCount()):
                candidate = model.index(row, 0)
                if candidate.data(DEVICE_ID_ROLE) == device_id:
                    index = candidate
                    break
        if index.isValid():
            view = index.data(DEVICE_ROLE)
            if not isinstance(view, DeviceView) or not can_receive_files(view):
                index = QModelIndex()
        self._set_drop(index, count)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if _has_local_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        count = len(send.local_paths(_event_urls(event)))
        if not count:
            self._drag_pos = None
            self._set_drop(QModelIndex(), 0)
            event.ignore()
            return
        self._drag_pos = event.position().toPoint()
        self._drop_count = count
        if not self._update_drop_index():
            # Không truyền vùng cho `ignore`: hàng có thể dời chỗ trong lúc kéo (danh sách sắp theo hoạt
            # động), nên mỗi lần chuột di đều phải xét lại.
            event.ignore()
            return
        event.acceptProposedAction()

    def refresh_drop_target(self) -> None:
        """Model đổi hàng trong lúc đang kéo (sắp lại, thêm, bỏ): tô lại đúng hàng dưới con trỏ."""
        if self._drag_pos is not None:
            self.executeDelayedItemsLayout()  # vị trí hàng mới, trước khi `indexAt`
            self._update_drop_index()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drag_pos = None
        self._set_drop(QModelIndex(), 0)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drag_pos = None
        self._set_drop(QModelIndex(), 0)
        urls = _event_urls(event)
        if not send.local_paths(urls):
            event.ignore()
            return
        index = self.indexAt(event.position().toPoint())
        event.acceptProposedAction()
        self.files_dropped.emit(QModelIndex(index), urls)

    def _update_drop_index(self) -> bool:
        """Tô hàng dưới `_drag_pos` (không đổi hàng đang chọn); False nếu hàng đó không nhận thả được."""
        index = self.indexAt(self._drag_pos) if self._drag_pos is not None else QModelIndex()
        if index.isValid():
            view = index.data(DEVICE_ROLE)
            if not isinstance(view, DeviceView) or not can_receive_files(view):
                self._set_drop(QModelIndex(), self._drop_count)
                return False
        self._set_drop(index, self._drop_count)
        return True

    def _set_drop(self, index: _Index, count: int) -> None:
        persistent = QPersistentModelIndex(index)
        device_id = persistent.data(DEVICE_ID_ROLE) if persistent.isValid() else None
        device_id = device_id if isinstance(device_id, str) else None
        if device_id != self._drop_id:
            old_id, self._drop_id = self._drop_id, device_id
            if old_id is not None:
                self._fade_glow(old_id, 0.0)
            if device_id is not None:
                self._fade_glow(device_id, 1.0)
        if persistent == self._drop_index and count == self._drop_count:
            return
        self._drop_index = persistent
        self._drop_count = count if persistent.isValid() else 0
        self.viewport().update()

    # -- Chuột, phím ----------------------------------------------------------------------------

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        super().mouseDoubleClickEvent(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        index = self.indexAt(event.position().toPoint())
        if index.isValid():
            self.row_double_clicked.emit(index)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key, modifiers = event.key(), event.modifiers()
        if key in _ENTER_KEYS and self.currentIndex().isValid():
            if not event.isAutoRepeat():  # giữ phím: mỗi lần nhấn thật chỉ một lần
                self.row_entered.emit(self.currentIndex())
            event.accept()
            return
        # Phím Menu / Shift+F10 xử lý ngay (nhận rồi thì Qt không sinh thêm QContextMenuEvent), để chạy
        # giống nhau trên mọi hệ điều hành và cả khi phím được gửi thẳng tới widget.
        if key == Qt.Key.Key_Menu or (
            key == Qt.Key.Key_F10 and modifiers & Qt.KeyboardModifier.ShiftModifier
        ):
            self._request_keyboard_menu()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if event.reason() == QContextMenuEvent.Reason.Keyboard:
            self._request_keyboard_menu()
        else:
            pos = event.pos()
            index = self.indexAt(pos)
            if index.isValid():
                self.setCurrentIndex(index)
            self.menu_requested.emit(QModelIndex(index), self.viewport().mapToGlobal(pos))
        event.accept()

    def _request_keyboard_menu(self) -> None:
        index = self.currentIndex()
        pos = self.visualRect(index).center() if index.isValid() else QPoint(0, 0)
        self.menu_requested.emit(QModelIndex(index), self.viewport().mapToGlobal(pos))

    def focusNextPrevChild(self, next: bool) -> bool:
        model = self.model()
        current = self.currentIndex()
        # Qt gọi hàm này trên widget đang có tiêu điểm khi nhấn Tab (không dùng `hasFocus()`: cửa sổ chưa
        # được kích hoạt thì `hasFocus()` là False dù danh sách đang là widget tiêu điểm của nó).
        if self.window().focusWidget() is self and model is not None and current.isValid():
            target = current.row() + (1 if next else -1)
            if 0 <= target < model.rowCount():
                self._move_current(model.index(target, 0))
                return True
        return super().focusNextPrevChild(next)

    def _move_current(self, index: QModelIndex) -> None:
        """Đổi hàng hiện hành mà không đổi lựa chọn: Tab chỉ đi qua, máy được chọn chỉ đổi bằng chuột,
        mũi tên hay thả file (nếu không, Tab đi ngang cột trái là đổi cuộc trò chuyện)."""
        selection = self.selectionModel()
        if selection is not None:
            selection.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.NoUpdate)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        model = self.model()
        if model is None or model.rowCount() == 0:
            return
        if event.reason() == Qt.FocusReason.TabFocusReason:
            self._move_current(model.index(0, 0))
        elif event.reason() == Qt.FocusReason.BacktabFocusReason:
            self._move_current(model.index(model.rowCount() - 1, 0))
        elif not self.currentIndex().isValid():
            self._move_current(model.index(0, 0))

    def row_rect(self, index: QModelIndex) -> QRect:
        """`visualRect` sau khi chạy layout đang hoãn (hàng vừa dời chỗ)."""
        self.executeDelayedItemsLayout()
        return self.visualRect(index)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.metrics_changed.emit()
        elif event.type() in _PALETTE_EVENTS:
            self.viewport().update()


# Callback đưa vào `motion` chỉ giữ tham chiếu yếu tới view (xem sổ đăng ký ở `ui/motion.py`).


def _noop(_value: object) -> None:
    pass


def _live(ref: weakref.ref[_ConversationView]) -> _ConversationView | None:
    view = ref()
    return view if view is not None and isValid(view) else None


def _glow_setter(view: _ConversationView, device_id: str) -> Callable[[Any], None]:
    ref = weakref.ref(view)

    def set_glow(value: Any) -> None:
        current = _live(ref)
        if current is None:
            return
        try:
            level = max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            level = 0.0
        current._drop_glow[device_id] = level
        current.viewport().update()

    return set_glow


def _glow_finisher(view: _ConversationView, device_id: str) -> Callable[[], None]:
    ref = weakref.ref(view)

    def finished() -> None:
        current = _live(ref)
        if current is not None and current._drop_glow.get(device_id, 0.0) <= 0.0:
            current._drop_glow.pop(device_id, None)

    return finished


def _presence_setter(view: _ConversationView, device_id: str, previous: Presence) -> Callable[[Any], None]:
    ref = weakref.ref(view)

    def set_progress(value: Any) -> None:
        current = _live(ref)
        if current is None:
            return
        try:
            progress = max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            progress = 1.0
        current._presence_fade[device_id] = (previous, progress)
        current.viewport().update()

    return set_progress


def _presence_finisher(view: _ConversationView, device_id: str) -> Callable[[], None]:
    ref = weakref.ref(view)

    def finished() -> None:
        current = _live(ref)
        if current is not None:
            current._presence_fade.pop(device_id, None)
            current.viewport().update()

    return finished


def _event_urls(event: QDragEnterEvent | QDragMoveEvent | QDropEvent) -> list[QUrl]:
    mime = event.mimeData()
    return list(mime.urls()) if mime is not None and mime.hasUrls() else []


def _has_local_files(event: QDragEnterEvent | QDragMoveEvent | QDropEvent) -> bool:
    return bool(send.local_paths(_event_urls(event)))


# ---- ConversationList ----------------------------------------------------------------------------
