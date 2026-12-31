"""Lời mời trong luồng (`OfferPanel`) và bong bóng truyền file (`TransferBubble`)."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QMetaMethod, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QMenu, QPushButton, QVBoxLayout, QWidget

from teleport.app.transfers import (
    Direction,
    FileDone,
    OfferReceived,
    TransferFinished,
    TransferInfo,
    TransferKey,
    TransferProgress,
    TransferResult,
    TransferStatus,
)
from teleport.ui import chat_motion, icons, offer, shell, texts, theme
from teleport.ui.buttons import AnimatedButton
from teleport.ui.chat_bubbles_base import (
    _CHANGE_DIR_RESULTS,
    BubbleBar,
    BubbleContext,
    _Bubble,
    _button,
    _format_file_list,
    _icon_action,
    _label,
    _peer_text,
    _routed_subfolder,
    _SpeedSparkline,
    _weak_call,
    change_dir_text,
    clock_text,
    file_icon,
    files_text,
    full_timestamp_text,
    set_tone,
)
from teleport.ui.offer import OfferEntry, OfferPhase
from teleport.ui.thumbnails import is_visual_media
from teleport.ui.transfers_view import (
    _FLOWING_STATUSES,
    _WAITING_STATUSES,
    BAR_MAX,
    STALL_TEXT_AFTER,
    Kind,
    bar_value,
    delta_saved_text,
    done_text,
    percent_text,
    progress_text,
    reconnecting_text,
    result_kind,
    result_message,
    result_status,
    resumed_text,
    routed_to_text,
    saved_as_text,
    short_status,
    stalled_text,
    status_kind,
    swarm_group_text,
    unreachable_text,
    verifying_text,
    waiting_detail,
)
from teleport.ui.widgets import BubbleEmphasis, IconButton, safe_tooltip
from teleport.ui.widgets import Direction as Side


class OfferPanel(QWidget):
    """Phần trả lời lời mời nhận file trong bong bóng (xem docstring module, “Lời mời nhận file”)."""

    answer_clicked = Signal(bool)  # accept
    always_toggled = Signal(bool)
    change_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("offerPanel")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumWidth(308)
        self._entry: OfferEntry | None = None
        self._receive_dir: Path | None = None
        self._pending: Path | None = None
        self._answered = False  # đã bấm Nhận / Từ chối: hai nút tắt tới khi panel bị gỡ
        # Chữ máy kia (tên file, tên máy) và đường dẫn: không ép bong bóng rộng quá luồng
        # (`offer.PeerTextLabel`).
        self.files_label = _peer_text("offerPanelFiles")
        self.note_label = _peer_text("offerPanelDisconnected")
        self.save_label = _peer_text("offerPanelSaveTo")
        self.change_button = QPushButton(self)
        self.change_button.setObjectName("offerChangeDir")
        self.change_button.setProperty("bubbleAction", "true")
        self.change_button.setFixedHeight(26)
        self.dir_note = _label(wrap=True, caption=True, tone="muted")
        self.dir_note.setObjectName("offerPanelDirNote")
        self.always_check = QCheckBox(self)
        self.always_check.setObjectName("offerAlways")
        self.reject_button = AnimatedButton("", self)
        self.reject_button.setObjectName("offerReject")
        self.accept_button = AnimatedButton("", self, primary=True)
        self.accept_button.setObjectName("offerAccept")
        self.accept_button.setProperty(theme.PRIMARY_PROPERTY, True)
        for button in (self.change_button, self.reject_button, self.accept_button):
            button.setAutoDefault(False)
        for widget in (self.change_button, self.always_check, self.reject_button, self.accept_button):
            widget.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # Tab do `ui.chat` (roving tabindex)
        self.change_button.clicked.connect(self.change_clicked)
        self.always_check.toggled.connect(lambda on: self.always_toggled.emit(bool(on)))
        self.reject_button.clicked.connect(lambda: self._on_answer(False))
        self.accept_button.clicked.connect(lambda: self._on_answer(True))

        save_row = QHBoxLayout()
        save_row.setContentsMargins(0, 0, 0, 0)
        save_row.setSpacing(theme.SPACING[1])
        save_row.addWidget(self.save_label, 1)
        save_row.addWidget(self.change_button, 0, Qt.AlignmentFlag.AlignVCenter)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 0)
        buttons.setSpacing(theme.SPACING[1])
        buttons.addStretch(1)
        buttons.addWidget(self.reject_button)
        buttons.addWidget(self.accept_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.files_label)
        layout.addWidget(self.note_label)
        layout.addLayout(save_row)
        layout.addWidget(self.dir_note)
        layout.addWidget(self.always_check)
        layout.addLayout(buttons)
        for label in (self.files_label, self.note_label, self.dir_note):
            label.setVisible(False)
        self.retranslate()

    @property
    def entry(self) -> OfferEntry | None:
        return self._entry

    def set_entry(self, entry: OfferEntry, receive_dir: Path | None, pending: Path | None) -> None:
        """Lời mời (`entry`), thư mục nhận và thư mục đang đổi sang (None: không đổi)."""
        self._entry = entry
        self._receive_dir = receive_dir
        self._pending = pending
        self.retranslate()

    def set_receive_dir(self, receive_dir: Path | None, pending: Path | None) -> None:
        """Thư mục nhận và thư mục đang đổi sang (dòng “Lưu vào”, nút Nhận / Đổi…)."""
        self._receive_dir = receive_dir
        self._pending = pending
        self._refresh_state()

    def focus_widgets(self) -> list[QWidget]:
        """Các ô nhận Tab đang hiện và bật, theo thứ tự: Đổi…, ô tick, Từ chối, Nhận."""
        widgets: list[QWidget] = [
            self.change_button,
            self.always_check,
            self.reject_button,
            self.accept_button,
        ]
        return [w for w in widgets if not w.isHidden() and w.isEnabled()]

    def retranslate(self) -> None:
        """Dựng lại mọi chữ theo lời mời, thư mục và trạng thái đã lưu."""
        self.change_button.setText(offer.change_text())
        self.change_button.setAccessibleName(offer.change_name())
        always = offer.always_text()
        self.always_check.setText(always)
        self.always_check.setAccessibleName(always)
        for button, text in (
            (self.reject_button, offer.reject_text()),
            (self.accept_button, offer.accept_text()),
        ):
            button.setText(text)
            button.setAccessibleName(text)
        entry = self._entry
        if entry is not None:
            item = entry.offer
            count = len(item.files)
            if count > 1:
                text = " · ".join(texts.file_label(name) for name in item.names[: offer.LIST_MAX])
                rest = count - min(count, offer.LIST_MAX)
                if rest > 0:
                    text = f"{text} {offer.more_text(rest)}" if text else offer.more_text(rest)
                self.files_label.setText(text)
            self.files_label.setVisible(count > 1)
            peer = texts.peer_label(item.device_name, item.key.device_id)
            self.note_label.setText(offer.disconnected_text(peer))
        self._refresh_state()

    def _refresh_state(self) -> None:
        save = offer.save_line(self._receive_dir, self._pending)
        self.save_label.setText(save or "")
        self.save_label.setVisible(save is not None)
        changing = self._pending is not None
        self.change_button.setVisible(self._receive_dir is not None)
        self.change_button.setEnabled(not changing)
        hint = offer.pending_accept_hint() if changing else ""
        self.dir_note.setText(hint)
        self.dir_note.setVisible(changing)
        self.accept_button.setAccessibleDescription(hint)
        self.accept_button.setEnabled(not changing and not self._answered)
        self.reject_button.setEnabled(not self._answered)
        entry = self._entry
        if entry is None:
            return
        self.note_label.setVisible(not entry.connected)
        if self.always_check.isChecked() != entry.always:
            with QSignalBlocker(self.always_check):
                self.always_check.setChecked(entry.always)

    def _on_answer(self, accept: bool) -> None:
        if self._answered:
            return
        self._answered = True
        bubble = self.parentWidget()
        while bubble is not None and not isinstance(bubble, _Bubble):
            bubble = bubble.parentWidget()
        if bubble is not None:
            bubble.setFocus(Qt.FocusReason.OtherFocusReason)  # nút sắp tắt rồi bị gỡ
        self.accept_button.setEnabled(False)
        self.reject_button.setEnabled(False)
        self.answer_clicked.emit(accept)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


class TransferBubble(_Bubble):
    """Bong bóng của một lượt trong phiên (xem docstring module)."""

    cancel_clicked = Signal()
    pause_clicked = Signal()
    resume_clicked = Signal()
    prioritize_clicked = Signal()
    open_clicked = Signal()
    open_file_clicked = Signal()
    export_receipt_clicked = Signal()
    resend_clicked = Signal()
    offer_answer = Signal(bool)  # Nhận / Từ chối trong panel lời mời
    offer_always = Signal(bool)  # ô “Luôn nhận” trong panel
    offer_change = Signal()  # “Đổi…” trong panel
    change_dir_clicked = Signal()  # “Đổi thư mục nhận” (spec D4 mục 5.2)
    files_list_requested = Signal()

    def __init__(
        self,
        key: TransferKey,
        parent: QWidget | None = None,
        *,
        at: float = 0.0,
        context: Callable[[TransferBubble], BubbleContext] | None = None,
    ) -> None:
        super().__init__(Side.OUT if key.direction is Direction.SEND else Side.IN, parent, at=at)
        self.key = key
        self.finished = False
        self.kind = Kind.WAITING
        self.status = TransferStatus.WAITING
        self.info: TransferInfo | None = None
        self.file_count = 0
        self.total_bytes = 0
        self.first_name: str | None = None  # tên file đầu (chưa qua `file_label`)
        self.offer_name: str | None = None  # tên máy trong `OfferReceived` (dự phòng)
        self.offer_names: tuple[str, ...] = ()
        self.resumed = False
        self.unreachable = False
        self.progress: TransferProgress | None = None
        self.shown_bytes = 0  # byte hiển thị (thanh, %), chỉ tăng
        self.stalled_shown = False
        self.result: TransferFinished | None = None
        self.last_path: Path | None = None  # `FileDone.path` cuối (bên nhận)
        # Mọi `FileDone.path` bên nhận, tối đa `shell.REVEAL_MAX_ITEMS` cuối (“Hiện trong thư mục”).
        self.saved_paths: tuple[Path, ...] = ()
        # Tối đa 8 đường dẫn ảnh/video đầu tiên của lượt nhận (không bị cắt sau 32 tệp).
        self.preview_media_paths: tuple[Path, ...] = ()
        self.source_paths: tuple[Path, ...] = ()
        self.renamed: dict[int, str] = {}
        self._resend_known = False
        self._resend_used = False
        self._receipt_available = False
        self._files_expanded = False
        self.finished_receive_dir: Path | None = None  # thư mục nhận lúc lượt kết thúc
        self._current_receive_dir: Path | None = None
        self._summary_key: tuple[object, ...] | None = None
        self._context = context
        self.offer_panel: OfferPanel | None = None
        self._offer_flashed = False  # viền đã nháy cho lời mời (tối đa một lần mỗi bong bóng)
        self._controls_mode = "head"  # "head" | "status" | "file_card"

        self.pause_button = IconButton(
            "pause", QCoreApplication.translate("Chat", "Tạm dừng"), self, show_text=False
        )
        self.pause_button.setObjectName("pauseBubbleButton")
        self.pause_button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.pause_button.setVisible(False)
        self.pause_button.clicked.connect(self._on_pause_toggle)
        self.head.addWidget(self.pause_button, 0, Qt.AlignmentFlag.AlignTop)
        self.cancel_button = IconButton("dismiss", QCoreApplication.translate("Chat", "Hủy"), self)
        self.cancel_button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.cancel_button.clicked.connect(self._on_cancel)
        self.head.addWidget(self.cancel_button, 0, Qt.AlignmentFlag.AlignTop)
        self.progress_bar = BubbleBar(self)
        self.progress_bar.display_fraction = _weak_call(self._bar_fraction)
        self.progress_bar.shimmer_phase = _weak_call(self._bar_shimmer)
        self.sparkline = _SpeedSparkline(self)
        self.files_list_label = _label(wrap=True, caption=True, tone="muted")
        self.files_list_label.setObjectName("bubbleFilesList")
        self.files_list_label.setVisible(False)
        self._can_open_folder = False
        self._can_open_file = False
        self._can_toggle_files = False
        self._can_export_receipt = False
        self.resend_button = _button(self, accent=True)
        self.resend_button.clicked.connect(self._on_resend)
        self.change_dir_button = _button(self, accent=True)
        self.change_dir_button.setObjectName("changeReceiveDirBubbleButton")
        self.change_dir_button.clicked.connect(self.change_dir_clicked)
        self.status_row.addWidget(self.resend_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.status_row.addWidget(self.change_dir_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.more_button = _icon_action("more_horizontal", self)
        self.more_button.setObjectName("moreTransferBubbleButton")
        self.more_button.setVisible(True)
        self.more_button.clicked.connect(self._open_more_menu)
        self.more_button.focus_changed.connect(lambda _on: self._on_hover_changed())
        self._actions_bar = QWidget(self)
        self._actions_bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        buttons = QHBoxLayout(self._actions_bar)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        buttons.addWidget(self.more_button)
        self._actions_bar.setVisible(False)
        self.extension_slot = QVBoxLayout()
        self.extension_slot.setContentsMargins(0, 0, 0, 0)
        body = self.body()
        body.addWidget(self.progress_bar)
        body.addWidget(self._status_bar)
        body.addWidget(self.detail_label)
        body.addWidget(self.sparkline)
        body.addWidget(self.files_list_label)
        body.addLayout(self.extension_slot)
        self.set_side_actions(self._actions_bar)
        self.icon_label.set_icon("document")
        self._render()

    # -- Dữ liệu ----------------------------------------------------------------------------------

    def context(self) -> BubbleContext:
        if self._context is not None:
            return self._context(self)
        return BubbleContext(texts.peer_label(self.offer_name, self.key.device_id))

    def set_info(self, info: TransferInfo) -> None:
        self.info = info
        self.status = info.status
        self.file_count = len(info.files)
        self.total_bytes = info.total_bytes
        self.first_name = info.names[0] if info.names else None

    def original_name(self, index: int) -> str | None:
        """Tên gốc (đã làm sạch) của file thứ `index`: `info.names`, không có thì tên trong `offer`."""
        names = self.info.names if self.info is not None and self.info.names else self.offer_names
        return names[index] if 0 <= index < len(names) else None

    def raise_shown(self, shown: int, total: int, *, animate: bool = True) -> None:
        """Nâng `shown_bytes` lên `shown` (kẹp trong 0…`total`); không bao giờ hạ, thanh không lùi.

        `animate`: thanh vẽ trượt tới giá trị mới (`ThreadMotion.progress`); ảnh chụp truyền False."""
        self.shown_bytes = max(self.shown_bytes, min(max(0, shown), max(0, total)))
        value = bar_value(self.shown_bytes, total)
        old = self.progress_bar.value()
        if value > old:
            self.progress_bar.setValue(value)
            motion = self.motion
            if animate and motion is not None:
                motion.progress(self, self.progress_bar, old, value)

    def _bar_fraction(self) -> float | None:
        motion = self.motion
        st = None if motion is None else motion.state(self)
        if st is None or st.bar is None:
            return None
        return st.bar.value_at(chat_motion._now()) / BAR_MAX

    def _bar_shimmer(self) -> float | None:
        motion = self.motion
        return None if motion is None else motion.shimmer_phase(self)

    def set_resendable(self, on: bool) -> None:
        """Bên điều phối đã nhớ (True) hay bỏ (False) đường dẫn nguồn của lượt này cho “Gửi lại”."""
        self._resend_known = bool(on)
        self._update_resend()

    def resendable(self) -> bool:
        """Nút “Gửi lại” đang được phép hiện."""
        result = None if self.result is None else self.result.result
        return (
            self.key.direction is Direction.SEND
            and self.finished
            and result not in (None, TransferResult.DONE, TransferResult.UNPAIRED)
            and self._resend_known
        )

    def set_current_receive_dir(self, path: Path | None) -> None:
        """Thư mục nhận hiện tại: quyết định nút “Đổi thư mục nhận” (xem docstring module)."""
        self._current_receive_dir = path
        self._update_change_dir()

    def change_dir_available(self) -> bool:
        """Nút “Đổi thư mục nhận” đang được phép hiện."""
        return (
            self.key.direction is Direction.RECEIVE
            and self.finished
            and self.result is not None
            and self.result.result in _CHANGE_DIR_RESULTS
            and self.finished_receive_dir is not None
            and self.finished_receive_dir == self._current_receive_dir
        )

    def focus_buttons(self) -> list[QWidget]:
        candidates: list[QWidget] = [
            self.pause_button,
            self.cancel_button,
            self.resend_button,
            self.change_dir_button,
        ]
        if not self._actions_bar.isHidden() and self.more_button.isEnabled():
            candidates.append(self.more_button)
        for i in range(self.extension_slot.count()):
            item = self.extension_slot.itemAt(i)
            widget = item.widget() if item is not None else None
            if widget is None or widget.isHidden():
                continue
            focus_widgets = getattr(widget, "focus_widgets", None)
            if callable(focus_widgets):
                candidates.extend(focus_widgets())
            else:
                candidates.append(widget)
        return [w for w in candidates if not w.isHidden() and w.isEnabled()]

    # -- Lời mời nhận file ------------------------------------------------------------------------

    def set_offer(
        self, entry: OfferEntry | None, receive_dir: Path | None = None, pending: Path | None = None
    ) -> bool:
        """Lời mời của bong bóng (xem docstring module); True nếu vừa thêm hay gỡ panel."""
        changed = False
        flash = False
        if entry is not None and entry.phase is OfferPhase.PENDING and not self.finished:
            panel = self.offer_panel
            if panel is None:
                panel = OfferPanel(self)
                panel.answer_clicked.connect(self.offer_answer)
                panel.always_toggled.connect(self.offer_always)
                panel.change_clicked.connect(self.offer_change)
                self.extension_slot.addWidget(panel)
                self.offer_panel = panel
                changed = True
                flash = not self._offer_flashed
                self._offer_flashed = True  # đặt cả khi không được hoạt ảnh: không nháy muộn
            panel.set_entry(entry, receive_dir, pending)
            self.cancel_button.setVisible(False)
            self.pause_button.setVisible(False)
            self.progress_bar.setVisible(False)
        else:
            panel = self.offer_panel
            if panel is not None:
                self.offer_panel = None
                self.extension_slot.removeWidget(panel)
                panel.hide()
                panel.setParent(None)
                panel.deleteLater()
                changed = True
            self.cancel_button.setVisible(not self.finished)
            self.progress_bar.setVisible(not self.finished)
            self._update_pause_button()
        if changed:
            if self.offer_panel is not None and self._has_thumb and self.thumb_label.is_file_card():
                self.set_thumbnail(None)
            elif self.offer_panel is None and self.file_count == 1:
                self._render()
                if flash and self.motion is not None:
                    self.motion.offer(self)
                return changed
            self._update_file_list()
            self.render_status()
        if flash and self.motion is not None:
            self.motion.offer(self)  # sau `render_status`: viền ATTENTION đã có
        return changed

    def set_offer_dir(self, receive_dir: Path | None, pending: Path | None) -> None:
        """Thư mục nhận / đang đổi sang cho dòng “Lưu vào” của panel (không có panel → bỏ qua)."""
        if self.offer_panel is not None:
            self.offer_panel.set_receive_dir(receive_dir, pending)

    # -- Sự kiện của lượt -------------------------------------------------------------------------

    def apply_status(self, info: TransferInfo) -> None:
        """`TransferStatusChanged`."""
        if self.finished:
            return
        self.set_info(info)
        self.raise_shown(info.done_bytes + info.unsynced_bytes, info.total_bytes)
        # Engine báo `DataUnreachable` TRƯỚC `StatusChanged(RECONNECTING)` của cùng lần thất bại:
        # RECONNECTING không xóa câu tường lửa. Câu lượt khôi phục chỉ mất khi dữ liệu chảy lại.
        if info.status is not TransferStatus.RECONNECTING:
            self.unreachable = False
        if info.status in _FLOWING_STATUSES:
            self.resumed = False
        self._render()

    def apply_offer(self, update: OfferReceived) -> None:
        if self.finished:
            return
        self.offer_name = update.device_name
        self.offer_names = tuple(update.names)
        if self.info is None:
            self.status = TransferStatus.WAITING
            self.file_count = len(update.files)
            self.total_bytes = update.total_bytes
            self.first_name = update.names[0] if update.names else None
        self._render()

    def apply_file_done(self, update: FileDone) -> None:
        if self.finished or update.path is None:
            return
        self.last_path = update.path
        if self.key.direction is Direction.RECEIVE:
            self.saved_paths = (*self.saved_paths, update.path)[-shell.REVEAL_MAX_ITEMS :]
            from teleport.ui.chat_bubbles_base import THUMB_GRID_MAX_TILES
            from teleport.ui.thumbnails import is_visual_media

            if len(self.preview_media_paths) < THUMB_GRID_MAX_TILES and is_visual_media(update.path):
                self.preview_media_paths = (*self.preview_media_paths, update.path)
        # Trùng tên có sẵn thì file được lưu với tên khác (protocol.md §4.4). `FileDone.name` bên nhận
        # ĐÃ là tên lưu cuối: so với tên gốc (đã làm sạch) trong `info.names`, dự phòng tên của `offer`.
        original = self.original_name(update.file_index)
        if original is not None and update.path.name != original:
            self.renamed[update.file_index] = update.path.name
        else:
            self.renamed.pop(update.file_index, None)

    def apply_resumed(self, info: TransferInfo) -> None:
        if self.finished:
            return
        self.set_info(info)
        self.resumed = True
        self.raise_shown(info.done_bytes + info.unsynced_bytes, info.total_bytes)
        self._render()

    def apply_unreachable(self) -> None:
        if self.finished:
            return
        self.unreachable = True
        self.render_status()

    def apply_progress(self, update: TransferProgress) -> None:
        """Một nhịp tiến độ: chỉ `setValue` / `setText` tại chỗ (xem docstring module)."""
        if self.finished:
            return
        info = update.info
        self.info = info
        self.progress = update
        old_shown = self.shown_bytes
        self.raise_shown(update.shown_bytes, info.total_bytes)
        speed = float(update.bytes_per_second)
        active_speed = speed if math.isfinite(speed) and speed > 0 else 0.0
        # Ẩn biểu đồ đường tốc độ để bong bóng gọn gàng cho người dùng phổ thông.
        self.sparkline.setVisible(False)
        motion = self.motion
        if motion is not None:
            motion.set_shimmer(
                self,
                self.progress_bar,
                info.status is TransferStatus.TRANSFERRING and active_speed > 0,
            )
        # App phát tiến độ mỗi nhịp cả khi RECONNECTING đứng yên: chỉ khi dữ liệu thật sự chảy mới bỏ
        # câu tường lửa / câu lượt khôi phục.
        flowing = self.shown_bytes > old_shown or info.status is TransferStatus.TRANSFERRING
        cleared = flowing and (self.resumed or self.unreachable)
        if cleared:
            self.resumed = False
            self.unreachable = False
        if cleared or info.status is not self.status:
            self.status = info.status
            self.render_status()
        elif self.status not in _WAITING_STATUSES and not (self.resumed or self.unreachable):
            if self._is_stalled() is not self.stalled_shown:
                self.render_status()  # đổi loại câu: cập nhật cả trình đọc màn hình
            else:
                detail = self._active_detail(self.context().peer)
                if detail != self.detail_label.text():
                    self.detail_label.setText(detail)
                inline_card = self._is_inline_file_card_active()
                if inline_card:
                    if not self.detail_label.isHidden():
                        self.detail_label.setVisible(False)
                    self._sync_inline_file_card_text(self.status_label.text(), detail)
                elif self.detail_label.isHidden() == bool(detail):
                    self.detail_label.setVisible(bool(detail))
                self._update_summary()

    def finish(self, update: TransferFinished) -> bool:
        """`TransferFinished`; True nếu bong bóng vừa kết thúc (SUSPENDED và sự kiện muộn → False)."""
        if update.result is TransferResult.SUSPENDED or self.finished:
            return False
        self.set_info(update.info)
        self.finished = True
        self.result = update
        receive_dir = self.context().receive_dir
        self.finished_receive_dir = receive_dir
        self._current_receive_dir = receive_dir
        if update.result is TransferResult.DONE:
            self.progress_bar.setValue(BAR_MAX)
        self.progress_bar.setVisible(False)
        self.sparkline.setVisible(False)
        self.cancel_button.setEnabled(False)
        self.cancel_button.setVisible(False)
        self.pause_button.setEnabled(False)
        self.pause_button.setVisible(False)
        self._can_open_folder = (
            update.result is TransferResult.DONE
            and self.key.direction is Direction.RECEIVE
            and self.last_path is not None
        )
        self.set_offer(None)  # lượt kết thúc: lời mời (nếu còn) không còn gì để trả lời
        self._render()
        motion = self.motion
        if motion is not None:
            motion.stop_progress(self)
            if self.kind is Kind.DONE:
                motion.done(self)
            elif self.kind is Kind.ERROR:
                motion.fail(self)
        return True

    # -- Vẽ chữ -----------------------------------------------------------------------------------

    def _title(self) -> str:
        if self.file_count == 1 and self.first_name is not None:
            return texts.file_label(self.first_name)
        return files_text(self.file_count)

    def _status(self, ctx: BubbleContext) -> tuple[Kind, str, str]:
        """(loại, nhãn ngắn, dòng phụ)."""
        peer = ctx.peer
        direction = self.key.direction
        if self.result is not None:
            result = self.result.result
            if result is TransferResult.DONE:
                t = QCoreApplication.translate
                parts: list[str] = []
                if direction is Direction.RECEIVE:
                    parts.append(
                        saved_as_text([self.renamed[i] for i in sorted(self.renamed)])
                        if self.renamed
                        else done_text()
                    )
                    routed = (
                        _routed_subfolder(self.last_path, self.finished_receive_dir, self.first_name)
                        if self.file_count == 1
                        else None
                    )
                    if routed:
                        parts.append(routed_to_text(routed))
                else:
                    parts.append(done_text())
                if self.result.delta_reused_bytes > 0:
                    parts.append(delta_saved_text(self.result.delta_reused_bytes))
                if (
                    self.info is not None
                    and self.info.swarm_group_id is not None
                    and self.info.swarm_peers > 0
                ):
                    parts.append(swarm_group_text(self.info.swarm_peers))
                label = t("Chat", "Đã lưu") if direction is Direction.RECEIVE else t("Chat", "Đã gửi")
                return Kind.DONE, label, " · ".join(parts)
            return (
                result_kind(result),
                result_status(result),
                result_message(self.result, peer, self.finished_receive_dir),
            )
        if self.unreachable:
            return (
                Kind.RECONNECTING,
                short_status(direction, TransferStatus.RECONNECTING),
                unreachable_text(peer),
            )
        if self.resumed:
            return Kind.WAITING, short_status(direction, TransferStatus.WAITING), resumed_text(peer)
        waiting = waiting_detail(direction, self.status, peer, connected=ctx.connected)
        detail = waiting if waiting is not None else self._active_detail(peer)
        return status_kind(self.status), short_status(direction, self.status), detail

    def _active_detail(self, peer: str) -> str:
        status = self.status
        if status is TransferStatus.VERIFYING:
            return verifying_text(self.info)
        percent = percent_text(self.shown_bytes, self.total_bytes)
        if status is TransferStatus.RECONNECTING:
            return reconnecting_text(percent, peer)
        progress = self.progress
        if progress is None:
            return ""
        if self._is_stalled():
            base = stalled_text(percent, self.key.direction, peer)
        else:
            base = progress_text(progress, self.shown_bytes)
        if self.info is not None and self.file_count > 1 and self.info.names:
            idx = min(max(self.info.file_index, 0), self.file_count - 1)
            cur_name = texts.file_label(self.info.names[idx])
            file_part = texts.fill(
                QCoreApplication.translate("Chat", "file {index}/{total} · {name}"),
                index=str(idx + 1),
                total=str(self.file_count),
                name=cur_name,
            )
            base = f"{file_part} · {base}" if base else file_part
        if self.info is not None and self.info.swarm_group_id is not None and self.info.swarm_peers > 0:
            group = swarm_group_text(self.info.swarm_peers)
            return f"{base} · {group}" if base else group
        return base

    def _is_stalled(self) -> bool:
        progress = self.progress
        return (
            self.status is TransferStatus.TRANSFERRING
            and progress is not None
            and progress.idle_seconds >= STALL_TEXT_AFTER
        )

    def render_status(self) -> None:
        """Vẽ lại icon, nhãn trạng thái, dòng phụ và câu tóm tắt."""
        ctx = self.context()
        self.stalled_shown = self._is_stalled()
        kind, status, detail = self._status(ctx)
        self.kind = kind
        if kind is Kind.ERROR:
            emphasis = BubbleEmphasis.DANGER
        elif self.offer_panel is not None:
            emphasis = BubbleEmphasis.ATTENTION
        else:
            emphasis = BubbleEmphasis.NONE
        self.set_emphasis(emphasis)
        if kind is Kind.DONE:
            self.status_icon.set_icon("checkmark", "success")
            set_tone(self.status_label, "success")
        elif kind is Kind.ERROR:
            self.status_icon.set_icon("warning", "danger")
            set_tone(self.status_label, "danger")
        elif kind is Kind.CANCELLED:
            self.status_icon.set_icon("dismiss", "danger")
            set_tone(self.status_label, "danger")
        elif kind in (Kind.ACTIVE, Kind.RECONNECTING):
            self.status_icon.set_icon(None)
            set_tone(self.status_label, "accent")
        else:
            self.status_icon.set_icon(None)
            set_tone(self.status_label, None)
        set_tone(self.detail_label, None if kind is Kind.ERROR else "muted")
        self.status_label.setText(status)
        self.detail_label.setText(detail)
        if kind is Kind.DONE:
            # Ẩn dòng “Đã lưu / Đã gửi” và chi tiết kỹ thuật khi đã xong để thẻ gọn như bản Web;
            # chỉ giữ dòng phụ khi file thường bị đổi tên (ảnh thuần ẩn hẳn để giữ khung không viền),
            # chi tiết đầy đủ đưa vào tooltip.
            self._status_bar.setVisible(False)
            self.status_icon.setVisible(False)
            self.status_label.setVisible(False)
            show_rename = bool(self.renamed) and not (
                self._is_single_media_bubble() or self._is_photo_grid_only()
            )
            self.detail_label.setVisible(show_rename)
            self.setToolTip(safe_tooltip(detail) if detail else "")
            if self._is_single_media_bubble() or self._is_photo_grid_only():
                self._sync_thumb_header()
        elif self.offer_panel is not None:
            # Lời mời chờ xác nhận: ẩn thanh tiến trình trống và cặp dòng "Đang chờ / Đang chờ bạn trả lời"
            # để thẻ gọn gàng theo chiều dọc; nội dung trạng thái vẫn giữ cho trình đọc màn hình.
            self._status_bar.setVisible(False)
            self.status_icon.setVisible(False)
            self.status_label.setVisible(False)
            self.detail_label.setVisible(False)
            self.progress_bar.setVisible(False)
            self.setToolTip("")
        elif self._is_inline_file_card_active():
            # File đơn đang truyền: gom trạng thái, thanh tiến trình và nút điều khiển vào trong thẻ ngang.
            self._status_bar.setVisible(False)
            self.status_icon.setVisible(False)
            self.status_label.setVisible(False)
            self.detail_label.setVisible(False)
            self._sync_inline_file_card_text(status, detail)
            self._sync_thumb_header()
        else:
            self._status_bar.setVisible(True)
            self.status_label.setVisible(True)
            self.detail_label.setVisible(bool(detail))
            self.setToolTip("")
        self.progress_bar.setAccessibleDescription(status)
        self._update_summary(ctx, kind, status, detail)

    def _update_summary(
        self,
        ctx: BubbleContext | None = None,
        kind: Kind | None = None,
        status: str | None = None,
        detail: str | None = None,
    ) -> None:
        """Câu tóm tắt cho trình đọc màn hình; chỉ đặt khi phần không theo nhịp tốc độ đổi."""
        if ctx is None or kind is None or status is None or detail is None:
            ctx = self.context()
            kind, status, detail = self._status(ctx)
        t = QCoreApplication.translate
        moving = (
            not self.finished
            and kind in (Kind.ACTIVE, Kind.RECONNECTING)
            and not (self.unreachable or self.resumed)
        )
        percent = None
        if moving and self.total_bytes > 0 and self.status is not TransferStatus.VERIFYING:
            percent = min(99, self.shown_bytes * 100 // self.total_bytes)
        # Câu tốc độ theo nhịp không vào tên; câu đứng yên (“Đang chờ dữ liệu…”) thì vào, vì đó là đổi
        # loại câu và không đổi theo nhịp (dữ liệu không chạy nên % không đổi).
        tail = detail if not moving or self.stalled_shown else ""
        asking = self.offer_panel is not None
        key = (kind, status, percent, tail, ctx.peer, self._title(), self.total_bytes, asking)
        if key == self._summary_key:
            return
        self._summary_key = key
        if self.key.direction is Direction.SEND:
            who = texts.fill(t("Chat", "Gửi tới {name}"), name=ctx.peer)
        else:
            who = texts.fill(t("Chat", "Nhận từ {name}"), name=ctx.peer)
        parts = [who, f"{self._title()}, {texts.format_size(max(0, self.total_bytes))}", status]
        if percent is not None:
            parts.append(f"{percent}%")
        if tail:
            parts.append(tail)
        when = clock_text(self.at)
        if when:
            parts.append(when)
        if asking:
            parts.append(t("Chat", "Lời mời nhận file. Dùng Tab để tới nút Nhận hay Từ chối."))
        self.set_summary(". ".join(p.rstrip(".") for p in parts if p) + ".")

    def refresh_text(self) -> None:
        """Dựng lại mọi chữ (tiêu đề, cỡ, nút, trạng thái)."""
        self._render()

    def _render(self) -> None:
        t = QCoreApplication.translate
        if not hasattr(self, "key"):
            return  # `ChatBubble.__init__` gọi trước khi lớp con dựng xong
        title = self._title()
        self.title_label.set_full_text(title)
        size = texts.format_size(max(0, self.total_bytes))
        self.size_label.setText(size)
        hover_ts = full_timestamp_text(self.at)
        tip_parts = [p for p in (size if self._has_thumb else "", hover_ts) if p]
        self.setToolTip(" · ".join(tip_parts))
        names = self.info.names if self.info is not None else self.offer_names
        single_name = names[0] if self.file_count == 1 and names else None
        self.icon_label.set_icon(file_icon(names, self.file_count), file_name=single_name)
        self.progress_bar.setAccessibleName(t("Chat", "Tiến độ"))
        self.cancel_button.set_label(t("Chat", "Hủy"))
        self.cancel_button.setAccessibleDescription(title)
        for button, text in (
            (self.resend_button, t("Chat", "Gửi lại")),
            (self.change_dir_button, change_dir_text()),
            (self.more_button, t("Chat", "Thao tác khác")),
        ):
            button.setText(text)
            button.setAccessibleName(text)
            button.setAccessibleDescription(title)
        show_single_file_card = self.offer_panel is None and self.file_count == 1
        if not show_single_file_card:
            if self._has_thumb and self.thumb_label.is_file_card():
                self.set_thumbnail(None)
        elif not self._has_thumb or self.thumb_label.is_file_card():
            single_path = self.last_path or (self.source_paths[0] if self.source_paths else None)
            fallback_name = single_path.name if single_path is not None else ""
            card_name = single_name or self.first_name or fallback_name
            if card_name and not is_visual_media(single_path or Path(card_name)):
                self.set_file_card(single_path, card_name, size)
        self._summary_key = None
        self.render_status()
        self._update_pause_button()
        self._update_open_file()
        self._update_resend()
        self._update_change_dir()
        self._update_file_list()
        self._update_receipt()
        self._sync_actions_bar()
        self._sync_thumb_header()
        self._sync_warm_mono_palette()

    def _is_inline_file_card_active(self) -> bool:
        """True khi đang truyền 1 file thường và gộp tiến trình + nút điều khiển vào thẻ file ngang."""
        return (
            not self.finished
            and self.offer_panel is None
            and self._is_single_media_bubble()
            and self.thumb_label.is_file_card()
        )

    def _sync_inline_file_card_text(self, status: str, detail: str) -> None:
        """Cập nhật dòng phụ và tooltip trên thẻ file ngang khi đang truyền."""
        if not self.thumb_label.is_file_card():
            return
        size = self.size_label.text()
        inline = detail or status
        subtitle = f"{size} · {inline}" if size and inline else (inline or size)
        card_name = self.thumb_label._file_card_name or self._title()
        self.thumb_label.set_file_card(card_name, subtitle)
        tip = f"{card_name} · {subtitle}" if subtitle else card_name
        hover_ts = full_timestamp_text(self.at)
        if hover_ts:
            tip = f"{tip}\n{hover_ts}"
        self.setToolTip(safe_tooltip(tip))

    def _sync_inline_file_card_insets(self) -> None:
        if self._controls_mode != "file_card":
            return
        btn_count = int(not self.pause_button.isHidden()) + int(not self.cancel_button.isHidden())
        right = 0 if btn_count == 0 else (38 if btn_count == 1 else 70)
        bottom = 9 if not self.progress_bar.isHidden() else 0
        self.thumb_label.set_file_card_insets(right=right, bottom=bottom)

    def _sync_media_controls(self, *, in_status_row: bool) -> None:
        target = (
            "file_card" if self._is_inline_file_card_active() else ("status" if in_status_row else "head")
        )
        if target == self._controls_mode:
            if target == "file_card":
                self._sync_inline_file_card_insets()
            return
        # Qt ẩn widget khi đổi parent qua `addWidget`/`insertWidget`; lưu và khôi phục lại trạng thái hiện.
        pause_shown = not self.pause_button.isHidden()
        cancel_shown = not self.cancel_button.isHidden()
        bar_shown = not self.progress_bar.isHidden()
        if self._controls_mode == "file_card":
            self.thumb_label.detach_file_card_controls(
                (self.pause_button, self.cancel_button), self.progress_bar
            )
            self.progress_bar.setFixedHeight(BubbleBar.HEIGHT)
            body = self.body()
            if body.indexOf(self.progress_bar) < 0:
                idx = body.indexOf(self._status_bar)
                body.insertWidget(idx if idx >= 0 else 3, self.progress_bar)
        elif self._controls_mode == "status":
            self.status_row.removeWidget(self.pause_button)
            self.status_row.removeWidget(self.cancel_button)
        else:
            self.head.removeWidget(self.pause_button)
            self.head.removeWidget(self.cancel_button)

        if target == "file_card":
            self.body().removeWidget(self.progress_bar)
            self.progress_bar.setFixedHeight(4)
            self.progress_bar.setMaximumWidth(16777215)
            self.thumb_label.attach_file_card_controls(
                (self.pause_button, self.cancel_button), self.progress_bar
            )
        elif target == "status":
            self.status_row.addWidget(self.pause_button, 0, Qt.AlignmentFlag.AlignVCenter)
            self.status_row.addWidget(self.cancel_button, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            self.head.addWidget(self.pause_button, 0, Qt.AlignmentFlag.AlignTop)
            self.head.addWidget(self.cancel_button, 0, Qt.AlignmentFlag.AlignTop)
        self.pause_button.setVisible(pause_shown)
        self.cancel_button.setVisible(cancel_shown)
        self.progress_bar.setVisible(bar_shown)
        self._controls_mode = target
        self._sync_inline_file_card_insets()

    def _can_delete(self) -> bool:
        return self.finished

    def _on_hover_changed(self) -> None:
        show = self.offer_panel is None and (
            self._hovered or self._row_hovered or self._menu_open or self._has_focus_within()
        )
        self.set_side_actions_visible(show)

    def _open_more_menu(self) -> None:
        pos = self.more_button.mapToGlobal(self.more_button.rect().bottomLeft())
        self._popup_actions_menu(pos)

    def remove_path_item(self, path: Path, index: int = -1) -> bool:
        """Gỡ một ảnh/file cụ thể khỏi bong bóng phiên nhiều file; trả False nếu không còn file nào."""
        if self.file_count <= 1:
            return False
        key_cf = str(path).casefold()
        if self.key.direction is Direction.RECEIVE:
            cands = (
                list(self.saved_paths) if self.saved_paths else ([self.last_path] if self.last_path else [])
            )
        else:
            cands = list(self.source_paths) if self.source_paths else list(self.thumb_grid.paths())
        pos = next((i for i, p in enumerate(cands) if str(p).casefold() == key_cf), -1)
        if pos < 0 and 0 <= index < len(cands):
            pos = index
        if pos >= 0:
            cands.pop(pos)
        if self.key.direction is Direction.RECEIVE:
            self.saved_paths = tuple(cands)
            self.preview_media_paths = tuple(
                p for p in self.preview_media_paths if str(p).casefold() != key_cf
            )
            self.last_path = cands[-1] if cands else None
        else:
            self.source_paths = tuple(cands)
        drop_i = pos if pos >= 0 else index
        if self.offer_names and 0 <= drop_i < len(self.offer_names):
            self.offer_names = tuple(n for i, n in enumerate(self.offer_names) if i != drop_i)
        if self.info is not None:
            removed_size = 0
            if 0 <= drop_i < len(self.info.files):
                removed_size = max(0, int(self.info.files[drop_i].size))
            new_names = (
                tuple(n for i, n in enumerate(self.info.names) if i != drop_i)
                if 0 <= drop_i < len(self.info.names)
                else self.info.names
            )
            new_files = (
                tuple(f for i, f in enumerate(self.info.files) if i != drop_i)
                if 0 <= drop_i < len(self.info.files)
                else self.info.files
            )
            if new_names != self.info.names or new_files != self.info.files:
                new_total = max(0, self.info.total_bytes - removed_size)
                new_done = min(new_total, self.info.done_bytes)
                self.info = dataclasses.replace(
                    self.info,
                    names=new_names,
                    files=new_files,
                    total_bytes=new_total,
                    done_bytes=new_done,
                )
                self.total_bytes = new_total
        self.file_count = max(1, self.file_count - 1)
        if self.file_count == 1 and cands:
            self.first_name = cands[0].name
        elif self.info is not None and self.info.names:
            self.first_name = self.info.names[0]
        elif self.offer_names:
            self.first_name = self.offer_names[0]
        self._has_thumb = False
        self._thumb_path = None
        self._has_grid_thumb = False
        self.thumb_label.clear()
        self.thumb_label.setVisible(False)
        self.thumb_grid.clear_grid()
        self._reset_size_inline()
        self._render()
        return True

    def _sync_actions_bar(self) -> None:
        self._on_hover_changed()

    def can_open_folder(self) -> bool:
        return self._can_open_folder

    def can_open_file(self) -> bool:
        return self._can_open_file

    def can_toggle_files(self) -> bool:
        return self._can_toggle_files

    def can_export_receipt(self) -> bool:
        return self._can_export_receipt

    def set_receipt_available(self, available: bool) -> None:
        self._receipt_available = bool(available)
        self._update_receipt()
        self._sync_actions_bar()

    def searchable_text(self) -> str:
        names = self.info.names if self.info is not None else self.offer_names
        return " ".join(
            p for p in (self._title(), *names, self.status_label.text(), self.detail_label.text()) if p
        ).casefold()

    def set_source_paths(self, paths: Sequence[Path]) -> None:
        self.source_paths = tuple(paths)
        if (
            self.finished
            and self.file_count == 1
            and len(self.source_paths) == 1
            and self.offer_panel is None
            and not is_visual_media(self.source_paths[0])
            and (not self._has_thumb or self.thumb_label.is_file_card())
        ):
            p = self.source_paths[0]
            self.set_file_card(p, self.first_name or p.name, self.size_label.text())
        self._update_open_file()
        self._update_file_list()

    def _update_open_file(self) -> None:
        if self.key.direction is Direction.RECEIVE:
            can_open = (
                self.finished
                and self.result is not None
                and self.result.result is TransferResult.DONE
                and self.file_count == 1
                and self.last_path is not None
                and shell.is_safe_to_open(self.last_path)
            )
        else:
            src = self.source_paths[0] if self.file_count == 1 and len(self.source_paths) == 1 else None
            can_open = src is not None and src.is_file() and shell.is_safe_to_open(src)
        self._can_open_file = can_open
        self._sync_actions_bar()

    def _update_receipt(self) -> None:
        can_export = (
            self._receipt_available
            and self.finished
            and self.result is not None
            and self.result.result is TransferResult.DONE
        )
        self._can_export_receipt = can_export
        self._sync_actions_bar()

    def _toggle_file_list(self) -> None:
        if self.isSignalConnected(QMetaMethod.fromSignal(self.files_list_requested)):
            self.files_list_requested.emit()
            return
        self._files_expanded = not self._files_expanded
        self._update_file_list()

    def _files_toggle_text(self) -> str:
        t = QCoreApplication.translate
        if self.file_count == 1:
            return t("Chat", "Xem chi tiết tệp")
        return (
            t("Chat", "Ẩn danh sách")
            if self._files_expanded
            else t("Chat", "Xem %n file", None, self.file_count)
        )

    def _update_file_list(self) -> None:
        names = self.info.names if self.info is not None and self.info.names else self.offer_names
        has_items = (
            bool(names) or bool(self.saved_paths) or bool(self.source_paths) or self.last_path is not None
        )
        can_toggle = self.offer_panel is None and self.file_count >= 1 and has_items
        self._can_toggle_files = can_toggle
        if not can_toggle:
            self.files_list_label.setVisible(False)
            self._sync_actions_bar()
            return
        if self._files_expanded and self.file_count > 1:
            self.files_list_label.setText(_format_file_list(names, self.file_count))
        self.files_list_label.setVisible(self._files_expanded and self.file_count > 1)
        self._sync_actions_bar()
        self._sync_thumb_header()

    def _update_resend(self) -> None:
        self.resend_button.setVisible(self.resendable())
        self._sync_actions_bar()

    def _update_change_dir(self) -> None:
        self.change_dir_button.setVisible(self.change_dir_available())
        self._sync_actions_bar()

    def _drag_paths(self) -> Sequence[Path]:
        if not self.finished or self.result is None or self.result.result is not TransferResult.DONE:
            return ()
        if self.saved_paths:
            return self.saved_paths
        return (self.last_path,) if self.last_path is not None else ()

    def _populate_context_menu(self, menu: object) -> None:
        if not isinstance(menu, QMenu):
            return
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        if (
            not self.finished
            and self.key.direction is Direction.SEND
            and self.status is TransferStatus.QUEUED
        ):
            act = QAction(
                icons.icon("arrow_upload", 20, tok.text, tok.text_muted),
                t("Chat", "Ưu tiên gửi trước"),
                menu,
            )
            act.triggered.connect(self.prioritize_clicked)
            menu.addAction(act)
        if self._can_open_file:
            act = QAction(icons.icon("document", 20, tok.text, tok.text_muted), t("Chat", "Mở file"), menu)
            act.triggered.connect(self.open_file_clicked.emit)
            menu.addAction(act)
        if self._can_open_folder:
            act = QAction(
                icons.icon("folder_open", 20, tok.text, tok.text_muted),
                t("Chat", "Hiện trong thư mục"),
                menu,
            )
            act.triggered.connect(self.open_clicked.emit)
            menu.addAction(act)
        if self._can_toggle_files:
            act = QAction(
                icons.icon("document", 20, tok.text, tok.text_muted), self._files_toggle_text(), menu
            )
            act.triggered.connect(self._toggle_file_list)
            menu.addAction(act)
        if self.resendable():
            act = QAction(
                icons.icon("arrow_clockwise", 20, tok.text, tok.text_muted),
                t("Chat", "Gửi lại"),
                menu,
            )
            act.triggered.connect(self._on_resend)
            menu.addAction(act)
        if self.change_dir_available():
            act = QAction(
                icons.icon("folder_open", 20, tok.text, tok.text_muted),
                change_dir_text(),
                menu,
            )
            act.triggered.connect(self.change_dir_clicked.emit)
            menu.addAction(act)
        if self._can_export_receipt:
            act = QAction(
                icons.icon("document_pdf", 20, tok.text, tok.text_muted),
                t("Chat", "Xuất biên lai…"),
                menu,
            )
            act.triggered.connect(self.export_receipt_clicked.emit)
            menu.addAction(act)

    def _update_pause_button(self) -> None:
        can_pause = (
            not self.finished
            and self.offer_panel is None
            and self.status
            in (TransferStatus.TRANSFERRING, TransferStatus.RECONNECTING, TransferStatus.PAUSED)
        )
        t = QCoreApplication.translate
        paused = self.status is TransferStatus.PAUSED
        self.pause_button.set_icon_name("play" if paused else "pause")
        self.pause_button.set_label(t("Chat", "Tiếp tục") if paused else t("Chat", "Tạm dừng"))
        self.pause_button.setEnabled(can_pause)
        self.pause_button.setVisible(can_pause)
        self._sync_inline_file_card_insets()

    def _on_pause_toggle(self) -> None:
        if self.finished or self.offer_panel is not None:
            return
        if self.status is TransferStatus.PAUSED:
            self.resume_clicked.emit()
        else:
            self.pause_clicked.emit()

    def _on_cancel(self) -> None:
        if not self.finished and self.offer_panel is None:  # lời mời chỉ trả lời bằng Nhận / Từ chối
            self.cancel_clicked.emit()

    def _on_resend(self) -> None:
        if not self.resendable():
            return
        self.resend_clicked.emit()
