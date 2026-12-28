"""Đề nghị nhận, bong bóng truyền/clipboard/văn bản, lịch sử và bộ đếm chưa xem của `ChatView`."""

from __future__ import annotations

import contextlib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QCoreApplication,
    Qt,
)
from PySide6.QtGui import (
    QAccessible,
    QAccessibleEvent,
)

from teleport.app.transfers import (
    DataUnreachable,
    Direction,
    FileDone,
    OfferReceived,
    TransferFinished,
    TransferInfo,
    TransferKey,
    TransferProgress,
    TransferResult,
    TransferResumed,
    TransferStatusChanged,
    TransferUpdate,
)
from teleport.core.chat_history import ChatDirection, ChatMessageEntry
from teleport.core.history import HistoryEntry
from teleport.core.messages import ClipKind
from teleport.ui import texts
from teleport.ui.chat_bubbles import (
    BubbleContext,
    ClipboardNote,
    HistoryBubble,
    PendingBubble,
    TextBubble,
    TransferBubble,
)
from teleport.ui.chat_thread import (
    Bubble,
    ChatThread,
    HistoryState,
)
from teleport.ui.offer import OfferBook
from teleport.ui.thumbnails import (
    is_visual_media,
)

if TYPE_CHECKING:
    from teleport.ui.chat import ChatView


def set_offer_book(self: ChatView, book: OfferBook) -> None:
    """Nối các lời mời của `book` vào bong bóng (xem docstring module, “Lời mời nhận file”)."""
    old = self._offer_book
    if old is book:
        return
    if old is not None:
        for signal, slot in (
            (old.added, self._on_offer_added),
            (old.changed, self._on_offer_changed),
            (old.removed, self._on_offer_removed),
        ):
            with contextlib.suppress(RuntimeError, TypeError):
                signal.disconnect(slot)
    self._offer_book = book
    book.added.connect(self._on_offer_added)
    book.changed.connect(self._on_offer_changed)
    book.removed.connect(self._on_offer_removed)


def _apply_offer(self: ChatView, bubble: TransferBubble, key: TransferKey) -> None:
    book = self._offer_book
    entry = None if book is None else book.entry(key)
    if bubble.set_offer(entry, self._receive_dir, self._receive_dir_pending):
        self._mark_changed()


def _on_offer_added(self: ChatView, key: TransferKey) -> None:
    with self._changes():
        bubble = self._ensure(key)
        self._apply_offer(bubble, key)
    if bubble.offer_panel is not None and key.device_id == self._device_id and self.isVisible():
        # Trình đọc màn hình báo có lời mời mới, không cướp tiêu điểm.
        with contextlib.suppress(Exception):
            QAccessible.updateAccessibility(QAccessibleEvent(bubble, QAccessible.Event.Alert))


def _on_offer_changed(self: ChatView, key: TransferKey) -> None:
    bubble = self._bubbles.get(key)
    if bubble is not None:
        with self._changes():
            self._apply_offer(bubble, key)


def _on_offer_removed(self: ChatView, key: TransferKey) -> None:
    bubble = self._bubbles.get(key)
    if bubble is not None:
        with self._changes():
            if bubble.set_offer(None):
                self._mark_changed()


def _offer_answer(self: ChatView, bubble: TransferBubble, accept: bool) -> None:
    if self._bubbles.get(bubble.key) is bubble:
        self.offer_answer_requested.emit(bubble.key, bool(accept))


def _offer_always(self: ChatView, bubble: TransferBubble, on: bool) -> None:
    if self._bubbles.get(bubble.key) is bubble:
        self.offer_always_toggled.emit(bubble.key, bool(on))


def load_snapshot(self: ChatView, infos: Iterable[TransferInfo]) -> None:
    """Ảnh chụp `transfers()`: thêm bong bóng cho lượt chưa có, bong bóng đã có giữ nguyên."""
    with self._changes():
        self._mark_changed()
        for info in infos:
            if info.key in self._bubbles:
                continue
            bubble = self._add_bubble(info.key, arrive=False)  # không phải mới tới: không mờ dần
            bubble.set_info(info)
            bubble.raise_shown(info.done_bytes + info.unsynced_bytes, info.total_bytes, animate=False)
            bubble.refresh_text()


def remove(self: ChatView, key: TransferKey) -> None:
    """Gỡ bong bóng của `key` (không có → bỏ qua). Sự kiện tới sau sẽ dựng lại: bên gọi tự lọc."""
    with self._changes():
        self._mark_changed()
        bubble = self._bubbles.pop(key, None)
        if bubble is None:
            return
        thread = self._threads.get(key.device_id)
        if thread is not None:
            thread.remove(bubble)
        self._update_page()


def clear(self: ChatView) -> None:
    """Xóa mọi luồng, bong bóng (kể cả tạm), thông báo, trạng thái kết nối (host mới)."""
    with self._changes():
        self._mark_changed()
        self.hide_notice()
        self.close_search()
        self._connected.clear()
        self._bubbles.clear()
        self._pending.clear()
        self._clip_notes.clear()
        self._clip_retrying.clear()
        for thread in self._threads.values():
            self.threads.removeWidget(thread)
            thread.setParent(None)
            thread.deleteLater()
        self._threads.clear()
        self._history_lru.clear()
        self._set_new_count(0)
        if self._device_id is not None:
            self._thread(self._device_id)
            self._schedule_history()
        self._update_page()


def handle(self: ChatView, update: TransferUpdate) -> None:
    """Nhận một `TransferUpdate` của node (đã về thread Qt), định tuyến theo máy."""
    with self._changes():
        self._handle(update)


def _handle(self: ChatView, update: TransferUpdate) -> None:
    if isinstance(update, TransferProgress):
        bubble = self._bubbles.get(update.info.key)
        if bubble is None:
            bubble = self._add_bubble(update.info.key)
            bubble.set_info(update.info)
            bubble.refresh_text()
        bubble.apply_progress(update)
    elif isinstance(update, TransferStatusChanged):
        bubble = self._ensure(update.info.key)
        bubble.apply_status(update.info)
        if update.source_paths and not bubble.source_paths:
            self.request_thumbnails_for(update.info.key, update.source_paths)
    elif isinstance(update, OfferReceived):
        self._ensure(update.key).apply_offer(update)
    elif isinstance(update, FileDone):
        existing = self._bubbles.get(update.key)
        if existing is not None:
            existing.apply_file_done(update)
            if existing.file_count == 1 and update.path is not None and is_visual_media(update.path):
                self._request_bubble_thumb(existing, update.path)
            elif existing.file_count > 1:
                saved = list(existing.saved_paths)
                if len(saved) >= 2:
                    if (
                        len(saved) > len(existing.thumb_grid.paths())
                        or existing.thumb_grid._total != existing.file_count
                    ):
                        self._request_bubble_grid_thumbs(
                            existing,
                            saved,
                            total_hint=existing.file_count,
                        )
                elif len(existing.preview_media_paths) == 1 and not existing._has_thumb:
                    self._request_bubble_thumb(existing, existing.preview_media_paths[0])
    elif isinstance(update, TransferFinished):
        if update.result is TransferResult.SUSPENDED:
            return  # chỉ khi host dừng: giữ bong bóng như cũ
        bubble = self._ensure(update.info.key)
        if update.source_paths and not bubble.source_paths:
            self.request_thumbnails_for(update.info.key, update.source_paths)
        if bubble.finish(update):
            self._mark_changed()
            self._trim(update.info.key.device_id)
            if update.info.key.device_id == self._device_id:
                if not self.search_bar.isHidden():
                    self._on_search_query(self.search_bar.edit.text())
                if update.result is TransferResult.DONE and not self.info_panel.isHidden():
                    self._refresh_shared_media()
    elif isinstance(update, TransferResumed):
        self._ensure(update.info.key).apply_resumed(update.info)
    elif isinstance(update, DataUnreachable):
        for bubble in self._bubbles.values():
            if bubble.key.device_id == update.device_id:
                bubble.apply_unreachable()


# ---- Bong bóng tạm “Đang chuẩn bị…” ---------------------------------------------------------


def add_pending(self: ChatView, device_id: str, paths: Sequence[Path]) -> int:
    """Hiện bong bóng tạm cho lần gửi `paths` tới `device_id`; trả mã tạm (tăng dần)."""
    with self._changes():
        token = self._next_token
        self._next_token += 1
        thread = self._thread(device_id)
        names = [path.name or str(path) for path in paths]
        bubble = PendingBubble(token, names, at=thread.session_at())
        self._pending[token] = (device_id, bubble)
        thread.add(bubble, self._next_seq(), new=True)
        self._mark_changed()
        self._update_page()
        return token


def remove_pending(self: ChatView, token: int) -> None:
    """Gỡ bong bóng tạm `token` (không có → bỏ qua)."""
    with self._changes():
        entry = self._pending.pop(token, None)
        if entry is None:
            return
        device_id, bubble = entry
        thread = self._threads.get(device_id)
        if thread is not None:
            thread.remove(bubble)
        self._mark_changed()
        self._update_page()


def pending_bubbles(self: ChatView) -> list[PendingBubble]:
    return [bubble for _, bubble in self._pending.values()]


# ---- Clipboard (mvp F8) --------------------------------------------------------------------


def show_clipboard(
    self,
    device_id: str,
    *,
    ok: bool,
    kind: ClipKind | str | None,
    size: int,
    preview: str | None = None,
    image_size: tuple[int, int] | None = None,
    copy_text: str | None = None,
    image_png: bytes | None = None,
) -> ClipboardNote:
    """Note clipboard mới nhất của `device_id` (`ok`: đã chép vào máy này); thay note cũ của luồng đó."""
    with self._changes():
        thread = self._thread(device_id)
        old = self._clip_notes.pop(device_id, None)
        focus = self.window().focusWidget()
        had_focus = old is not None and focus is not None and (focus is old or old.isAncestorOf(focus))
        if old is not None:
            thread.remove(old)
        note = ClipboardNote(
            device_id,
            ok=ok,
            kind=kind,
            size=size,
            preview=preview,
            image_size=image_size,
            copy_text=copy_text,
            image_png=image_png,
            peer=self._peer(device_id, None),
            at=thread.session_at(),
        )
        note.retry_clicked.connect(lambda n=note: self._clipboard_retry_clicked(n))
        self._clip_notes[device_id] = note
        self._show_thread_page(thread)
        thread.add(note, self._next_seq(), new=True, reveal=True)
        if ok:
            thread.motion.clipboard_glow(note)
        self._mark_changed()
        self._update_page()
        if had_focus:  # tiêu điểm đang ở note cũ: sang note mới, không rơi khỏi luồng
            note.setFocus(Qt.FocusReason.OtherFocusReason)
        return note


def clipboard_note(self: ChatView, device_id: str) -> ClipboardNote | None:
    """Note clipboard đang hiện trong luồng của `device_id` (không có → None)."""
    return self._clip_notes.get(device_id)


def finish_clipboard_retry(self: ChatView, device_id: str, *, available: bool) -> None:
    """Kết quả “Thử lại”: False (`NOTHING_TO_RETRY`) → câu “không còn để chép lại”; True → bật lại nút
    (kết quả RECEIVED / WRITE_FAILED đã tới bằng `show_clipboard`).

    Kết quả thuộc lần bấm cũ nhất còn chờ của máy đó; note của lần bấm ấy đã bị note mới thay thì bỏ
    (không áp lên note mới)."""
    waiting = self._clip_retrying.get(device_id)
    if not waiting:
        return
    note = waiting.pop(0)
    if not waiting:
        del self._clip_retrying[device_id]
    if self._clip_notes.get(device_id) is not note:
        return
    if available:
        note.set_busy(False)
    else:
        note.set_unavailable()


def _clipboard_retry_clicked(self: ChatView, note: ClipboardNote) -> None:
    if self._clip_notes.get(note.device_id) is not note or note.ok or note.unavailable:
        return
    note.set_busy(True)
    self._clip_retrying.setdefault(note.device_id, []).append(note)
    self.retry_clipboard_requested.emit(note.device_id)


def add_text_message(
    self: ChatView,
    device_id: str,
    text: str,
    *,
    outgoing: bool,
    msg_id: str = "",
    status: str = "sent",
    at: float | None = None,
    from_history: bool = False,
) -> TextBubble:
    """Thêm một bong bóng tin nhắn văn bản vào luồng của `device_id`."""
    with self._changes():
        thread = self._thread(device_id)
        if msg_id:
            existing = thread.text_bubble_for(msg_id)
            if existing is not None:
                existing.set_status(status)
                return existing
        bubble = TextBubble(
            device_id,
            text=text,
            outgoing=outgoing,
            at=thread.session_at() if at is None else at,
            msg_id=msg_id,
            peer=self._peer(device_id, None),
            status=status,
            from_history=from_history,
        )
        bubble.retry_clicked.connect(
            lambda d=device_id, m=msg_id: self.retry_text_requested.emit(d, m) if m else None
        )
        bubble.delete_clicked.connect(lambda b=bubble: self._delete_text_bubble(b))
        self._show_thread_page(thread)
        thread.add(bubble, self._next_seq(), new=not from_history, reveal=not outgoing and not from_history)
        self._mark_changed()
        self._trim(device_id)
        self._update_page()
        if not from_history and device_id == self._device_id:
            if not self.search_bar.isHidden():
                self._on_search_query(self.search_bar.edit.text())
            if not self.info_panel.isHidden():
                self._refresh_shared_media()
        return bubble


def update_text_status(self: ChatView, device_id: str, msg_id: str, status: str) -> None:
    """Cập nhật trạng thái giao (`queued`/`sent`/`failed`) cho bong bóng tin nhắn đã có."""
    thread = self._threads.get(device_id)
    if thread is None:
        return
    bubble = thread.text_bubble_for(msg_id)
    if bubble is not None:
        bubble.set_status(status)


def remove_text_message(
    self: ChatView,
    device_id: str,
    msg_id: str = "",
    *,
    bubble: TextBubble | None = None,
) -> bool:
    """Gỡ một bong bóng tin nhắn văn bản khỏi luồng của `device_id`."""
    thread = self._threads.get(device_id)
    if thread is None:
        return False
    target = bubble if bubble is not None else thread.text_bubble_for(msg_id)
    if target is None:
        return False
    with self._changes():
        removed = thread.remove(target)
        if removed:
            self._mark_changed()
            self._update_page()
            if device_id == self._device_id:
                if not self.search_bar.isHidden():
                    self._on_search_query(self.search_bar.edit.text())
                if not self.info_panel.isHidden():
                    self._refresh_shared_media()
        return removed


def _delete_text_bubble(self: ChatView, bubble: TextBubble) -> None:
    device_id = bubble.device_id
    msg_id = bubble.msg_id
    outgoing = bubble.outgoing
    if self.remove_text_message(device_id, msg_id, bubble=bubble) and msg_id:
        self.delete_text_requested.emit(device_id, msg_id, outgoing)


def remove_transfer_bubble(self: ChatView, bubble: HistoryBubble | TransferBubble) -> bool:
    """Gỡ một bong bóng ảnh/file đã kết thúc khỏi luồng hiện tại và đồng bộ ngăn thông tin."""
    key = bubble.key
    thread = self._threads.get(key.device_id)
    if thread is None:
        return False
    with self._changes():
        removed = thread.remove(bubble)
        if removed:
            if isinstance(bubble, TransferBubble) and self._bubbles.get(key) is bubble:
                del self._bubbles[key]
            self._mark_changed()
            self._update_page()
            if key.device_id == self._device_id:
                if not self.search_bar.isHidden():
                    self._on_search_query(self.search_bar.edit.text())
                if not self.info_panel.isHidden():
                    self._refresh_shared_media()
        return removed


def _delete_transfer_bubble(self: ChatView, bubble: HistoryBubble | TransferBubble) -> None:
    if isinstance(bubble, TransferBubble) and not bubble.finished:
        return
    key = bubble.key
    if self.remove_transfer_bubble(bubble):
        self.delete_transfer_requested.emit(key.device_id, key.direction.value, key.transfer_id)


def _delete_transfer_item(
    self: ChatView,
    bubble: HistoryBubble | TransferBubble,
    path: Path,
    index: int = -1,
) -> bool:
    """Xóa một ảnh/file cụ thể trong bong bóng nhiều mục; nếu là mục cuối thì xóa cả bong bóng."""
    from teleport.core.history import remove_entry_item

    if isinstance(bubble, TransferBubble) and not bubble.finished:
        return False
    key = bubble.key
    if isinstance(bubble, HistoryBubble):
        if bubble.entry.file_count <= 1:
            self._delete_transfer_bubble(bubble)
            return True
        updated = remove_entry_item(
            (bubble.entry,),
            key.direction,
            key.device_id,
            key.transfer_id,
            path=str(path),
            index=index if index >= 0 else None,
        )
        if not updated:
            self._delete_transfer_bubble(bubble)
            return True
        new_entry = updated[0]
        if new_entry == bubble.entry:
            return False
        with self._changes():
            bubble.apply_updated_entry(new_entry)
            if new_entry.file_count == 1:
                raw_single = new_entry.saved_path or (
                    new_entry.source_paths[0] if new_entry.source_paths else None
                )
                if raw_single and Path(raw_single).is_absolute() and is_visual_media(Path(raw_single)):
                    self._request_bubble_thumb(bubble, Path(raw_single))
            else:
                raw_paths = new_entry.saved_paths if new_entry.saved_paths else new_entry.source_paths
                cand_paths = [Path(s) for s in raw_paths]
                vis_paths = [p for p in cand_paths if p.is_absolute() and is_visual_media(p)]
                if len(cand_paths) >= 2:
                    self._request_bubble_grid_thumbs(bubble, cand_paths, total_hint=new_entry.file_count)
                elif len(vis_paths) == 1:
                    self._request_bubble_thumb(bubble, vis_paths[0])
            self._mark_changed()
            if not self.info_panel.isHidden():
                self._refresh_shared_media()
        self.delete_transfer_item_requested.emit(
            key.device_id, key.direction.value, key.transfer_id, str(path), index
        )
        return True

    if bubble.file_count <= 1:
        self._delete_transfer_bubble(bubble)
        return True
    if not bubble.remove_path_item(path, index):
        self._delete_transfer_bubble(bubble)
        return True
    with self._changes():
        rem = bubble.saved_paths if key.direction is Direction.RECEIVE else bubble.source_paths
        if bubble.file_count == 1 and rem:
            single = rem[0]
            if single.is_absolute() and is_visual_media(single):
                self._request_bubble_thumb(bubble, single)
        elif len(rem) >= 2:
            self._request_bubble_grid_thumbs(bubble, list(rem), total_hint=bubble.file_count)
        else:
            vis_rem = [p for p in rem if p.is_absolute() and is_visual_media(p)]
            if len(vis_rem) == 1:
                self._request_bubble_thumb(bubble, vis_rem[0])
        self._mark_changed()
        if not self.info_panel.isHidden():
            self._refresh_shared_media()
    self.delete_transfer_item_requested.emit(
        key.device_id, key.direction.value, key.transfer_id, str(path), index
    )
    return True


# ---- Lịch sử --------------------------------------------------------------------------------


def load_history(
    self: ChatView,
    device_id: str,
    entries: Sequence[HistoryEntry],
    chat_entries: Sequence[ChatMessageEntry] = (),
) -> None:
    """Lịch sử truyền file và tin nhắn văn bản của `device_id`; gộp theo mốc thời gian."""
    thread = self._threads.get(device_id)
    if device_id != self._device_id or thread is None or thread.history_state is not HistoryState.LOADING:
        return
    with self._changes():
        peer = self._peer(device_id, None)
        seen = thread.keys()
        seen_msgs = thread.text_msg_ids()
        combined: list[tuple[float, HistoryEntry | ChatMessageEntry]] = []
        for entry in entries:
            if not isinstance(entry, HistoryEntry) or entry.device_id != device_id:
                continue
            key = TransferKey(entry.device_id, entry.direction, entry.transfer_id)
            if key in seen:
                continue  # trùng khóa với bong bóng đã có (của phiên hay lịch sử)
            seen.add(key)
            combined.append((entry.finished_at.timestamp(), entry))
        for msg in chat_entries:
            if not isinstance(msg, ChatMessageEntry) or msg.device_id != device_id:
                continue
            if msg.msg_id in seen_msgs:
                continue
            seen_msgs.add(msg.msg_id)
            combined.append((msg.created_at.timestamp(), msg))
        # Chỉ dựng phần còn chỗ dưới `MAX_THREAD_BUBBLES` (mới nhất trước): mục cũ hơn sẽ bị `_trim`
        # gỡ ngay, mà gỡ ở phía trên chỗ neo của `add_many` thì luồng đang cuộn lên bị kéo xuống cuối.
        import teleport.ui.chat as _chat

        room = max(0, _chat.MAX_THREAD_BUBBLES - len(thread.bubbles()))
        combined.sort(key=lambda item: item[0], reverse=True)
        batch: list[tuple[Bubble, int]] = []
        for ts, item in combined[:room]:
            if isinstance(item, ChatMessageEntry):
                tb = TextBubble(
                    device_id,
                    text=item.text,
                    outgoing=item.direction is ChatDirection.SEND,
                    at=ts,
                    msg_id=item.msg_id,
                    peer=peer,
                    status=item.status.value,
                    from_history=True,
                )
                tb.retry_clicked.connect(
                    lambda d=device_id, m=item.msg_id: self.retry_text_requested.emit(d, m)
                )
                tb.delete_clicked.connect(lambda b=tb: self._delete_text_bubble(b))
                batch.append((tb, self._next_seq()))
                continue
            bubble = HistoryBubble(item, peer=peer, receive_dir=self._receive_dir)
            bubble.set_receipt_available(self._receipt_export_available)
            bubble.open_clicked.connect(lambda b=bubble: self._open_history(b))
            bubble.open_file_clicked.connect(lambda b=bubble: self._open_history_file(b))
            bubble.resend_clicked.connect(lambda paths, d=device_id: self._resend_history_clicked(d, paths))
            bubble.export_receipt_clicked.connect(lambda k=bubble.key: self.export_receipt_requested.emit(k))
            bubble.thumbnail_clicked.connect(lambda p, b=bubble: self._open_thumb_preview(p, source_bubble=b))
            bubble.files_list_requested.connect(lambda b=bubble: self._open_bubble_files_dialog(b))
            bubble.delete_clicked.connect(lambda b=bubble: self._delete_transfer_bubble(b))
            bubble.delete_item_clicked.connect(lambda p, i, b=bubble: self._delete_transfer_item(b, p, i))
            if item.file_count == 1:
                raw_single = item.saved_path or (item.source_paths[0] if item.source_paths else None)
                if raw_single:
                    single = Path(raw_single)
                    if single.is_absolute() and is_visual_media(single):
                        self._request_bubble_thumb(bubble, single)
            elif item.file_count > 1:
                raw_paths = item.saved_paths if item.saved_paths else item.source_paths
                if raw_paths:
                    cand_paths = [Path(s) for s in raw_paths]
                elif item.direction is Direction.RECEIVE and item.saved_path and item.names:
                    parent = Path(item.saved_path).parent
                    cand_paths = [parent / name for name in item.names]
                else:
                    cand_paths = []
                vis_paths = [p for p in cand_paths if p.is_absolute() and is_visual_media(p)]
                if len(cand_paths) >= 2:
                    self._request_bubble_grid_thumbs(bubble, cand_paths, total_hint=item.file_count)
                elif len(vis_paths) == 1:
                    self._request_bubble_thumb(bubble, vis_paths[0])
            batch.append((bubble, self._next_seq()))
        if batch:
            thread.add_many(batch)
            self._mark_changed()
        thread.history_state = HistoryState.LOADED
        self._history_lru[device_id] = None
        self._history_lru.move_to_end(device_id)
        while len(self._history_lru) > _chat.MAX_CACHED_HISTORY_THREADS:
            evict_id, _ = self._history_lru.popitem(last=False)
            if evict_id == self._device_id:
                self._history_lru[evict_id] = None
                break
            evict_thread = self._threads.get(evict_id)
            if evict_thread is not None and evict_thread.unload_history():
                self._mark_changed()
        self._trim(device_id)
        self._update_page()
        if not self.search_bar.isHidden():
            self._on_search_query(self.search_bar.edit.text())
        if not self.info_panel.isHidden():
            self._refresh_shared_media()


def history_failed(self: ChatView, device_id: str) -> None:
    """Không đọc được lịch sử của `device_id`: dòng mờ ở đầu luồng."""
    thread = self._threads.get(device_id)
    if device_id != self._device_id or thread is None or thread.history_state is not HistoryState.LOADING:
        return
    thread.set_history_failed()
    self._update_page()


def invalidate_history(
    self: ChatView, device_id: str | None, *, include_finished_session: bool = False
) -> None:
    """Gỡ lịch sử của một máy (None: mọi máy), đặt NONE; luồng đang mở thì nạp lại."""
    with self._changes():
        for thread_id, thread in self._threads.items():
            if device_id is None or thread_id == device_id:
                self._history_lru.pop(thread_id, None)
                if include_finished_session:
                    finished_keys = [
                        k for k, b in self._bubbles.items() if k.device_id == thread_id and b.finished
                    ]
                    for k in finished_keys:
                        self._bubbles.pop(k, None)
                if thread.unload_history(include_finished_session=include_finished_session):
                    self._mark_changed()
        if self._device_id is not None and device_id in (None, self._device_id):
            self._schedule_history()
        self._update_page()
        if not self.info_panel.isHidden() and device_id in (None, self._device_id):
            self._refresh_shared_media()


def _thread(self: ChatView, device_id: str) -> ChatThread:
    thread = self._threads.get(device_id)
    if thread is None:
        thread = ChatThread(
            device_id,
            self.threads,
            exit_next=self._focus_after_thread,
            exit_prev=self._focus_before_thread,
        )
        thread.unseen_changed.connect(lambda count, i=device_id: self._on_unseen(i, count))
        thread.scrolled_up_changed.connect(lambda up, i=device_id: self._on_scrolled_up(i, up))
        self._threads[device_id] = thread
        self.threads.addWidget(thread)
        self._apply_thread_names(thread)
    return thread


def _current_thread(self: ChatView) -> ChatThread | None:
    return None if self._device_id is None else self._threads.get(self._device_id)


def _ensure(self: ChatView, key: TransferKey) -> TransferBubble:
    bubble = self._bubbles.get(key)
    return bubble if bubble is not None else self._add_bubble(key)


def _add_bubble(self: ChatView, key: TransferKey, *, arrive: bool = True) -> TransferBubble:
    """Dựng bong bóng của phiên cho `key`; `arrive`: lượt vừa tới (bong bóng nhận thì mờ dần)."""
    thread = self._thread(key.device_id)
    old = thread.bubble_for(key)
    if isinstance(old, HistoryBubble):
        thread.remove(old)  # bong bóng của phiên thay mục lịch sử cùng khóa
    bubble = TransferBubble(key, at=thread.session_at(), context=self._context)
    bubble.set_receipt_available(self._receipt_export_available)
    seq = self._next_seq()
    bubble.setProperty("teleport_seq", seq)
    bubble.cancel_clicked.connect(lambda b=bubble: self._cancel_clicked(b))
    bubble.pause_clicked.connect(lambda b=bubble: self._pause_clicked(b))
    bubble.resume_clicked.connect(lambda b=bubble: self._resume_clicked(b))
    bubble.prioritize_clicked.connect(lambda b=bubble: self._prioritize_clicked(b))
    bubble.open_clicked.connect(lambda b=bubble: self._open_transfer(b))
    bubble.open_file_clicked.connect(lambda b=bubble: self._open_transfer_file(b))
    bubble.export_receipt_clicked.connect(lambda k=bubble.key: self.export_receipt_requested.emit(k))
    bubble.resend_clicked.connect(lambda b=bubble: self._resend_clicked(b))
    bubble.offer_answer.connect(lambda accept, b=bubble: self._offer_answer(b, accept))
    bubble.offer_always.connect(lambda on, b=bubble: self._offer_always(b, on))
    bubble.offer_change.connect(self.change_receive_dir_requested)
    bubble.change_dir_clicked.connect(self.change_receive_dir_requested)
    bubble.thumbnail_clicked.connect(lambda p, b=bubble: self._open_thumb_preview(p, source_bubble=b))
    bubble.files_list_requested.connect(lambda b=bubble: self._open_bubble_files_dialog(b))
    bubble.delete_clicked.connect(lambda b=bubble: self._delete_transfer_bubble(b))
    bubble.delete_item_clicked.connect(lambda p, i, b=bubble: self._delete_transfer_item(b, p, i))
    self._bubbles[key] = bubble
    reveal = arrive and key.direction is Direction.RECEIVE
    if reveal:
        self._show_thread_page(thread)
    thread.add(bubble, seq, new=True, reveal=reveal)
    self._mark_changed()
    self._trim(key.device_id)
    self._update_page()
    return bubble


def _show_thread_page(self: ChatView, thread: ChatThread) -> None:
    """Luồng đang mở mà trang còn là màn rỗng: đổi sang luồng ngay (trước khi chèn bong bóng đầu
    tiên, để nó mờ dần được); `_update_page` sau đó cũng chọn luồng này."""
    if thread.device_id == self._device_id and self.threads.currentWidget() is self.empty_state:
        self.threads.setCurrentWidget(thread)


def _trim(self: ChatView, device_id: str) -> None:
    thread = self._threads.get(device_id)
    if thread is None:
        return
    import teleport.ui.chat as _chat

    for bubble in thread.trim(_chat.MAX_THREAD_BUBBLES):
        if isinstance(bubble, TransferBubble) and self._bubbles.get(bubble.key) is bubble:
            del self._bubbles[bubble.key]
        self._mark_changed()


def _context(self: ChatView, bubble: TransferBubble) -> BubbleContext:
    device_id = bubble.key.device_id
    return BubbleContext(
        peer=self._peer(device_id, bubble.offer_name),
        connected=self._connected.get(device_id, True),
        receive_dir=self._receive_dir,
    )


def _peer(self: ChatView, device_id: str, fallback: str | None) -> str:
    view = self._devices.device(device_id)
    name = self._names.get(device_id) or (view.name if view is not None else None) or fallback
    return texts.peer_label(name, device_id)


def _new_count(self: ChatView) -> int:
    thread = self._current_thread()
    return thread.unseen() if thread is not None else 0


def _set_new_count(self: ChatView, count: int, *, force: bool = False) -> None:
    shown = count > 0
    if shown or force:
        t = QCoreApplication.translate
        self.new_button.set_label(t("Chat", "Mới"))
        self.new_button.setAccessibleName(
            t("Chat", "Có %n lượt mới. Bấm để cuộn xuống cuối", None, max(1, count))
        )
    if self.new_button.isHidden() == shown:
        self.new_button.setVisible(shown)
    thread = self._current_thread()
    show_scroll = not shown and thread is not None and thread.is_scrolled_far_up()
    if self.scroll_bottom_button.isHidden() == show_scroll:
        self.scroll_bottom_button.setVisible(show_scroll)


def _on_unseen(self: ChatView, device_id: str, count: int) -> None:
    if device_id == self._device_id:
        self._set_new_count(count)


def _on_scrolled_up(self: ChatView, device_id: str, _up: bool) -> None:
    if device_id == self._device_id:
        self._set_new_count(self._new_count())


def _on_new_clicked(self: ChatView) -> None:
    thread = self._current_thread()
    if thread is not None:
        thread.scroll_to_bottom()
    self._set_new_count(0)
    self.composer.send_button.setFocus(Qt.FocusReason.OtherFocusReason)
