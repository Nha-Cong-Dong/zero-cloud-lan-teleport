"""Luồng tin nhắn và quản lý thứ tự, cuộn, ghim cuối luồng cho `teleport.ui.chat`."""

from __future__ import annotations

import bisect
from collections.abc import Callable, Sequence
from enum import StrEnum
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    QPoint,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QFocusEvent,
    QKeyEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from teleport.app.transfers import (
    TransferInfo,
    TransferKey,
    TransferUpdate,
)
from teleport.ui import send, theme
from teleport.ui.chat_bubbles import (
    ClipboardNote,
    HistoryBubble,
    PendingBubble,
    TextBubble,
    TimeSeparator,
    TransferBubble,
    message_gap,
    needs_separator,
    separator_text,
)
from teleport.ui.chat_motion import ThreadMotion
from teleport.ui.widgets import (
    BubbleRow,
    ChatBubble,
)
from teleport.ui.widgets import Direction as Side

_PAGE_STEP = 5  # bong bóng mỗi lần PageUp / PageDown
_MARGIN = theme.SPACING[3]
_PALETTE_EVENTS = (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange)
_NAV_KEYS = frozenset(
    {
        Qt.Key.Key_Up,
        Qt.Key.Key_Down,
        Qt.Key.Key_Home,
        Qt.Key.Key_End,
        Qt.Key.Key_PageUp,
        Qt.Key.Key_PageDown,
    }
)
# Lý do tiêu điểm làm khung cuộn đi theo bong bóng (điều hướng phím); các lý do khác thì không.
_SCROLL_FOCUS_REASONS = frozenset(
    {
        Qt.FocusReason.TabFocusReason,
        Qt.FocusReason.BacktabFocusReason,
        Qt.FocusReason.OtherFocusReason,
    }
)

Bubble = TransferBubble | HistoryBubble | PendingBubble | ClipboardNote | TextBubble


class HistoryState(StrEnum):
    """Trạng thái lịch sử của một luồng."""

    NONE = "none"
    LOADING = "loading"
    LOADED = "loaded"
    FAILED = "failed"


def _key_of(update: TransferUpdate) -> TransferKey | None:
    key = getattr(update, "key", None)
    if isinstance(key, TransferKey):
        return key
    info = getattr(update, "info", None)
    return info.key if isinstance(info, TransferInfo) else None


def _event_paths(event: QDragEnterEvent | QDragMoveEvent | QDropEvent) -> list[Path]:
    mime = event.mimeData()
    if mime is None or not mime.hasUrls():
        return []
    return send.local_paths(mime.urls())


def _item_side(bubble: Bubble) -> Side:
    return bubble.direction if isinstance(bubble, ChatBubble) else Side.IN


class _Item:
    """Một bong bóng trong luồng: dòng mốc (ẩn khi không cần) + hàng của bong bóng."""

    __slots__ = ("at", "bubble", "layout", "separator", "seq", "wrapper")

    def __init__(self, bubble: Bubble, at: float, seq: int, parent: QWidget) -> None:
        self.bubble = bubble
        self.at = at
        self.seq = seq
        self.wrapper = QWidget(parent)
        layout = QVBoxLayout(self.wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.SPACING[1])
        self.layout = layout
        self.separator = TimeSeparator(self.wrapper)
        self.separator.setVisible(False)
        layout.addWidget(self.separator)
        if isinstance(bubble, ChatBubble):
            layout.addWidget(BubbleRow(bubble, self.wrapper))
        else:  # `ClipboardNote`: dòng mảnh căn trái
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(bubble, 3)
            row.addStretch(2)
            layout.addLayout(row)

    @property
    def order(self) -> tuple[float, int]:
        return (self.at, self.seq)


class ChatThread(QWidget):
    """Luồng bong bóng của một máy (xem docstring module, “Luồng”, “Cuộn”, “Bàn phím”)."""

    unseen_changed = Signal(int)  # số bong bóng mới chưa thấy (0: đã ở cuối)
    scrolled_up_changed = Signal(bool)  # True khi cuộn lên cách đáy > 200 px

    def __init__(
        self,
        device_id: str,
        parent: QWidget | None = None,
        *,
        exit_next: Callable[[], QWidget | None] | None = None,
        exit_prev: Callable[[], QWidget | None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("chatThread")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.device_id = device_id
        self.history_state = HistoryState.NONE
        self._items: list[_Item] = []
        self._current: Bubble | None = None
        self._pinned = True
        self._scrolled_far_up = False
        self._unseen = 0
        self._search_query = ""
        self._counted: set[Bubble] = set()  # bong bóng đang nằm trong số đếm “lượt mới”
        self._last_session_at = float("-inf")
        self._exit_next = exit_next
        self._exit_prev = exit_prev
        self.motion = ThreadMotion(self, host=self._motion_host)

        self._container = QWidget()
        self._container.setObjectName("chatThreadContent")
        self._container.setAutoFillBackground(False)
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(_MARGIN, theme.SPACING[2], _MARGIN, theme.SPACING[2])
        self._layout.setSpacing(0)
        self.history_note = TimeSeparator(self._container)
        self.history_note.setVisible(False)
        self._layout.addWidget(self.history_note)
        self._layout.addStretch(1)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        # Lề trên cố định của khung nhìn: cuộn tới đâu, bong bóng hay dòng mốc trên cùng cũng không dính
        # sát đường kẻ dưới đầu luồng.
        self.scroll_area.setViewportMargins(0, theme.SPACING[1], 0, 0)
        self.scroll_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll_area.setWidget(self._container)
        viewport = self.scroll_area.viewport()
        if viewport is not None:
            viewport.setAutoFillBackground(False)  # nền `surface` của khung phải
        self._container.setAutoFillBackground(False)
        bar = self.scroll_area.verticalScrollBar()
        bar.valueChanged.connect(self._on_scrolled)
        bar.rangeChanged.connect(self._on_range)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.scroll_area)

    # -- API ------------------------------------------------------------------------------------

    def bubbles(self) -> list[Bubble]:
        """Bong bóng (kể cả note clipboard) theo thứ tự hiển thị, cũ trên cùng."""
        return [item.bubble for item in self._items]

    def has_bubbles(self) -> bool:
        return bool(self._items)

    def bubble_for(self, key: TransferKey) -> Bubble | None:
        for item in self._items:
            bubble = item.bubble
            if isinstance(bubble, TransferBubble | HistoryBubble) and bubble.key == key:
                return bubble
        return None

    def keys(self) -> set[TransferKey]:
        """Khóa của mọi bong bóng có lượt (của phiên và lịch sử; bỏ bong bóng tạm và note clipboard)."""
        return {i.bubble.key for i in self._items if isinstance(i.bubble, TransferBubble | HistoryBubble)}

    def history_bubbles(self) -> list[HistoryBubble]:
        return [i.bubble for i in self._items if isinstance(i.bubble, HistoryBubble)]

    def text_bubble_for(self, msg_id: str) -> TextBubble | None:
        if not msg_id:
            return None
        for item in self._items:
            bubble = item.bubble
            if isinstance(bubble, TextBubble) and bubble.msg_id == msg_id:
                return bubble
        return None

    def text_msg_ids(self) -> set[str]:
        return {i.bubble.msg_id for i in self._items if isinstance(i.bubble, TextBubble) and i.bubble.msg_id}

    def is_scrolled_far_up(self) -> bool:
        return self._scrolled_far_up

    def separators(self) -> list[TimeSeparator]:
        """Các dòng mốc đang hiện, theo thứ tự (test)."""
        return [i.separator for i in self._items if not i.separator.isHidden()]

    def is_pinned(self) -> bool:
        return self._pinned

    def unseen(self) -> int:
        return self._unseen

    def scroll_to_bottom(self) -> None:
        """Cuộn xuống cuối, ghim lại và bỏ đếm “lượt mới”."""
        self._pinned = True
        bar = self.scroll_area.verticalScrollBar()
        bar.setValue(bar.maximum())
        self._set_unseen(0)
        self._set_scrolled_far_up(False)

    def session_at(self) -> float:
        """`at` cho bong bóng mới của phiên: không bao giờ trước bong bóng phiên cuối (đồng hồ lùi)."""
        import teleport.ui.chat as _chat

        at = max(_chat._wall_now(), self._last_session_at)
        self._last_session_at = at
        return at

    def add(self, bubble: Bubble, seq: int, *, new: bool, reveal: bool = False) -> None:
        """Chèn `bubble` theo (`at`, `seq`); `new`: bong bóng mới của phiên (có thể bật “↓ Mới”);
        `reveal`: mờ dần khi bong bóng ở cuối và luồng đang ghim (xem docstring module, “Chuyển động”)."""
        item = _Item(bubble, bubble.at, seq, self._container)
        index = bisect.bisect_right([i.order for i in self._items], item.order)
        self._items.insert(index, item)
        self._layout.insertWidget(index + 1, item.wrapper)
        bubble.installEventFilter(self)
        self._attach_motion(bubble)
        item.wrapper.setVisible(self._matches_search(bubble))
        self.refresh_separators()
        last = index == len(self._items) - 1
        if new and last and not self._pinned:
            self._counted.add(bubble)
            self._set_unseen(self._unseen + 1)
        if reveal and last and self._pinned:
            self.motion.reveal(bubble)

    def add_many(self, bubbles: Sequence[tuple[Bubble, int]]) -> None:
        """Chèn hàng loạt (lịch sử; không bật “↓ Mới”): ẩn nội dung trong lúc chèn để Qt không hiện,
        đánh bóng và sắp lại từng hàng; chữ mốc tính một lần sau khi chèn xong.

        Đang ghim thì `_on_range` giữ ở cuối; đang cuộn giữa chừng thì giữ nội dung đang xem: nhớ
        bong bóng đầu tiên còn trong khung và khoảng cách của nó tới mép trên, chèn xong thì dựng lại
        bố cục ngay (không chờ vòng lặp) và đặt lại `value` cho đúng khoảng cách đó."""
        if not bubbles:
            return
        container = self._container
        bar = self.scroll_area.verticalScrollBar()
        anchor: QWidget | None = None
        offset = 0
        if not self._pinned and container.isVisible():
            value = bar.value()
            # Neo vào chính bong bóng, không vào hàng bọc: dòng mốc phía trên nó có thể hiện/ẩn.
            anchor = next((it.bubble for it in self._items if it.wrapper.geometry().bottom() >= value), None)
            if anchor is not None:
                offset = anchor.mapTo(container, QPoint(0, 0)).y() - value
        focus = self.window().focusWidget()
        # Ẩn nội dung đang chứa tiêu điểm sẽ đẩy tiêu điểm đi: khi đó chỉ tắt vẽ lại.
        hide = container.isVisible() and not (focus is not None and container.isAncestorOf(focus))
        container.setUpdatesEnabled(False)
        if hide:
            container.hide()
        try:
            orders = [item.order for item in self._items]
            for bubble, seq in bubbles:
                item = _Item(bubble, bubble.at, seq, container)
                index = bisect.bisect_right(orders, item.order)
                orders.insert(index, item.order)
                self._items.insert(index, item)
                self._layout.insertWidget(index + 1, item.wrapper)
                bubble.installEventFilter(self)
                self._attach_motion(bubble)
                if not hide:
                    item.wrapper.setVisible(self._matches_search(bubble))
            self.refresh_separators()
        finally:
            if hide:
                container.show()
                self._apply_search_filter()
            if self._pinned:
                self._layout.activate()
                QCoreApplication.sendPostedEvents(container, QEvent.Type.LayoutRequest)
                bar.setValue(bar.maximum())
            container.setUpdatesEnabled(True)
        if anchor is not None:
            # Chạy ngay bố cục đang chờ (chỉ LayoutRequest, không DeferredDelete) để đọc vị trí mới của
            # bong bóng neo; an toàn trong slot: chỉ `resizeEvent` và signal thanh cuộn chạy lại.
            QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
            bar.setValue(anchor.mapTo(container, QPoint(0, 0)).y() - offset)

    def remove(self, bubble: Bubble) -> bool:
        """Gỡ `bubble` (không có → False); tính lại mốc của bong bóng đứng sau nó."""
        index = next((i for i, it in enumerate(self._items) if it.bubble is bubble), -1)
        if index < 0:
            return False
        item = self._items.pop(index)
        bubble.removeEventFilter(self)
        self.motion.forget(bubble)
        if isinstance(bubble, TransferBubble | HistoryBubble | PendingBubble | ClipboardNote | TextBubble):
            bubble.motion = None
        if self._current is bubble:
            self._current = None
        if bubble in self._counted:
            self._counted.discard(bubble)
            self._set_unseen(self._unseen - 1)
        self._layout.removeWidget(item.wrapper)
        item.wrapper.setParent(None)
        item.wrapper.deleteLater()
        import teleport.ui.chat as _chat

        if self._search_query:
            self.refresh_separators()
        else:
            self._fix_separator(index, _chat._wall_now())
        return True

    def trim(self, limit: int) -> list[Bubble]:
        """Gỡ bong bóng đã kết thúc cũ nhất tới khi còn ≤ `limit`; không gỡ lượt đang chạy."""
        removed: list[Bubble] = []
        while len(self._items) > limit:
            victim = next((i.bubble for i in self._items if getattr(i.bubble, "finished", False)), None)
            if victim is None:
                break
            self.remove(victim)
            removed.append(victim)
        return removed

    def unload_history(self, *, include_finished_session: bool = False) -> bool:
        """Gỡ mọi `HistoryBubble` và `TextBubble` lịch sử theo lô (tùy chọn kèm bong bóng phiên đã xong)."""
        to_remove: list[_Item] = []
        kept: list[_Item] = []
        for item in self._items:
            bubble = item.bubble
            is_hist = isinstance(bubble, HistoryBubble) or (
                isinstance(bubble, TextBubble) and bubble.from_history
            )
            is_session_done = include_finished_session and (
                isinstance(bubble, TextBubble) or (isinstance(bubble, TransferBubble) and bubble.finished)
            )
            if is_hist or is_session_done:
                to_remove.append(item)
            else:
                kept.append(item)
        if to_remove:
            container = self._container
            container.setUpdatesEnabled(False)
            try:
                self._items = kept
                for item in to_remove:
                    bubble = item.bubble
                    bubble.removeEventFilter(self)
                    self.motion.forget(bubble)
                    if isinstance(
                        bubble, TransferBubble | HistoryBubble | PendingBubble | ClipboardNote | TextBubble
                    ):
                        bubble.motion = None
                    if self._current is bubble:
                        self._current = None
                    if bubble in self._counted:
                        self._counted.discard(bubble)
                        self._set_unseen(self._unseen - 1)
                    self._layout.removeWidget(item.wrapper)
                    item.wrapper.setParent(None)
                    item.wrapper.deleteLater()
                self.refresh_separators()
            finally:
                container.setUpdatesEnabled(True)
        self.history_state = HistoryState.NONE
        self.history_note.setVisible(False)
        return bool(to_remove)

    def set_history_failed(self) -> None:
        self.history_state = HistoryState.FAILED
        self.history_note.setText(QCoreApplication.translate("Chat", "Không đọc được lịch sử với máy này."))
        self.history_note.setVisible(True)

    def refresh_separators(self) -> None:
        """Tính lại chữ mọi dòng mốc (luồng hiện, đổi ngôn ngữ, lọc tìm kiếm)."""
        import teleport.ui.chat as _chat

        now = _chat._wall_now()
        prev_at: float | None = None
        prev_side: Side | None = None
        for item in self._items:
            if not self._matches_search(item.bubble):
                item.separator.setVisible(False)
                item.layout.setContentsMargins(0, 0, 0, 0)
                continue
            side = _item_side(item.bubble)
            shown = needs_separator(prev_at, item.at)
            if shown:
                item.separator.setText(separator_text(item.at, now))
            item.separator.setVisible(shown)
            top_gap = message_gap(prev_at, prev_side, item.at, side)
            item.layout.setContentsMargins(0, top_gap, 0, 0)
            prev_at = item.at
            prev_side = side
        if self.history_state is HistoryState.FAILED:
            self.history_note.setText(
                QCoreApplication.translate("Chat", "Không đọc được lịch sử với máy này.")
            )

    def set_search_filter(self, query: str) -> int:
        """Lọc bong bóng theo `query`; trả số kết quả khớp (hoặc -1 nếu `query` rỗng)."""
        cleaned = query.strip().casefold()
        self._search_query = cleaned
        matched = self._apply_search_filter()
        self.refresh_separators()
        return -1 if not cleaned else matched

    def _matches_search(self, bubble: Bubble) -> bool:
        if not self._search_query:
            return True
        fn = getattr(bubble, "searchable_text", None)
        haystack = fn() if callable(fn) else ""
        return self._search_query in haystack

    def _apply_search_filter(self) -> int:
        matched = 0
        for item in self._items:
            ok = self._matches_search(item.bubble)
            item.wrapper.setVisible(ok)
            if ok:
                matched += 1
        return matched

    def focus_current(self, reason: Qt.FocusReason = Qt.FocusReason.OtherFocusReason) -> bool:
        """Đặt tiêu điểm vào bong bóng hiện hành (mặc định mới nhất); không có bong bóng → False."""
        if not self._items:
            return False
        current = self._current if self._current is not None else self._items[-1].bubble
        current.setFocus(reason)
        return True

    def current_bubble(self) -> Bubble | None:
        return self._current

    # -- Bên trong ------------------------------------------------------------------------------

    def _attach_motion(self, bubble: Bubble) -> None:
        if isinstance(bubble, TransferBubble | HistoryBubble | PendingBubble | ClipboardNote | TextBubble):
            bubble.motion = self.motion

    def _motion_host(self, widget: QWidget) -> tuple[QWidget, int] | None:
        """Hàng (`_Item.wrapper`) nhận hiệu ứng của `widget` và `still_top` (dòng mốc đang hiện + giãn
        dòng: phần không rung); không còn trong luồng → None."""
        for item in self._items:
            if item.bubble is widget:
                separator = item.separator
                layout = item.layout
                top_margin = layout.contentsMargins().top()
                spacing = layout.spacing()
                sep_h = 0 if separator.isHidden() else separator.height() + max(0, spacing)
                return item.wrapper, top_margin + sep_h
        return None

    def _fix_separator(self, index: int, now: float) -> None:
        if not 0 <= index < len(self._items):
            return
        item = self._items[index]
        prev_item = self._items[index - 1] if index > 0 else None
        prev_at = prev_item.at if prev_item is not None else None
        prev_side = _item_side(prev_item.bubble) if prev_item is not None else None
        side = _item_side(item.bubble)
        shown = needs_separator(prev_at, item.at)
        if shown:
            item.separator.setText(separator_text(item.at, now))
        item.separator.setVisible(shown)
        item.layout.setContentsMargins(0, message_gap(prev_at, prev_side, item.at, side), 0, 0)

    def _set_unseen(self, count: int) -> None:
        count = max(count, 0)
        if count == 0:
            self._counted.clear()
        if count != self._unseen:
            self._unseen = count
            self.unseen_changed.emit(count)

    def _set_scrolled_far_up(self, value: bool) -> None:
        if value != self._scrolled_far_up:
            self._scrolled_far_up = value
            self.scrolled_up_changed.emit(value)

    def _on_scrolled(self, value: int) -> None:
        bar = self.scroll_area.verticalScrollBar()
        import teleport.ui.chat as _chat

        gap = bar.maximum() - value
        self._pinned = gap <= _chat.PIN_SLACK
        self._set_scrolled_far_up(gap > 200)
        if self._pinned:
            self._set_unseen(0)

    def _on_range(self, _minimum: int, maximum: int) -> None:
        if self._pinned:
            self.scroll_area.verticalScrollBar().setValue(maximum)

    def _index_of(self, widget: QWidget | None) -> int:
        """Chỉ số của bong bóng chứa `widget` (chính nó hay con của nó); không có → -1."""
        while widget is not None and widget is not self:
            for index, item in enumerate(self._items):
                if item.bubble is widget:
                    return index
            widget = widget.parentWidget()
        return -1

    def _move_current(self, index: int) -> None:
        if not self._items:
            return
        index = min(max(index, 0), len(self._items) - 1)
        self._items[index].bubble.setFocus(Qt.FocusReason.OtherFocusReason)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if isinstance(watched, QWidget) and event.type() == QEvent.Type.FocusIn:
            index = self._index_of(watched)
            if index >= 0:
                self._current = self._items[index].bubble
                # Chỉ cuộn theo tiêu điểm khi điều hướng bằng phím (Tab/Backtab/Other từ
                # `_move_current`, `focus_current`); cửa sổ được kích hoạt lại, hộp thoại/menu đóng
                # hay bấm chuột không được giật khung cuộn khỏi chỗ đang đọc.
                if isinstance(event, QFocusEvent) and event.reason() in _SCROLL_FOCUS_REASONS:
                    self.scroll_area.ensureWidgetVisible(self._items[index].wrapper, 0, theme.SPACING[1])
        elif event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            key = event.key()
            index = self._index_of(watched if isinstance(watched, QWidget) else None)
            if (
                index >= 0
                and key in _NAV_KEYS
                and not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            ):
                target = {
                    Qt.Key.Key_Up: index - 1,
                    Qt.Key.Key_Down: index + 1,
                    Qt.Key.Key_Home: 0,
                    Qt.Key.Key_End: len(self._items) - 1,
                    Qt.Key.Key_PageUp: index - _PAGE_STEP,
                    Qt.Key.Key_PageDown: index + _PAGE_STEP,
                }[Qt.Key(key)]
                self._move_current(target)
                return True
        return super().eventFilter(watched, event)

    def focusNextPrevChild(self, next: bool) -> bool:
        focus = self.window().focusWidget()
        index = self._index_of(focus)
        if index < 0:
            return super().focusNextPrevChild(next)
        bubble = self._items[index].bubble
        chain: list[QWidget] = [bubble, *bubble.focus_buttons()]
        position = chain.index(focus) if focus in chain else 0
        step = 1 if next else -1
        if 0 <= position + step < len(chain):
            reason = Qt.FocusReason.TabFocusReason if next else Qt.FocusReason.BacktabFocusReason
            chain[position + step].setFocus(reason)
            return True
        exit_to = self._exit_next if next else self._exit_prev
        target = exit_to() if exit_to is not None else None
        if target is not None:
            target.setFocus(Qt.FocusReason.TabFocusReason if next else Qt.FocusReason.BacktabFocusReason)
            return True
        return super().focusNextPrevChild(next)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh_separators()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.refresh_separators()


class _ThreadStack(QStackedWidget):
    """`threads`: điểm dừng Tab duy nhất của luồng; nhận tiêu điểm thì chuyển sang bong bóng hiện hành."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chatThreads")
        # Chỉ Tab, không ClickFocus: bấm thanh cuộn hay chỗ trống trong luồng không được kéo tiêu điểm
        # về đây (focusInEvent sẽ cuộn tới bong bóng hiện hành, giật khung cuộn khỏi chỗ đang đọc).
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        if event.reason() is Qt.FocusReason.MouseFocusReason:
            return
        thread = self.currentWidget()
        if isinstance(thread, ChatThread):
            thread.focus_current(event.reason())
