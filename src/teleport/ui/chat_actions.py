"""Thông báo, kéo thả/dán, hành động mở file, panel và điều hướng bàn phím của `ChatView`."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QCoreApplication,
    QMetaMethod,
    QMimeData,
    Qt,
)
from PySide6.QtGui import (
    QPixmap,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QWidget,
)
from shiboken6 import isValid

from teleport.app.devices import DeviceView
from teleport.app.transfers import (
    Direction,
)
from teleport.core.doc_preview import is_readable_document
from teleport.ui import i18n, send, shell, shortcuts, texts, theme
from teleport.ui.chat_bubbles import (
    HistoryBubble,
    TransferBubble,
)
from teleport.ui.chat_bubbles_base import THUMB_GRID_MAX_TILES, _unc_share
from teleport.ui.chat_chrome import (
    PasteOutcome,
    paste_no_device_text,
    paste_not_files_text,
    paste_settings_text,
)
from teleport.ui.chat_thread import (
    ChatThread,
    HistoryState,
)
from teleport.ui.conversations import failure_text
from teleport.ui.file_preview import DocumentPreviewDialog, GroupFileItem, GroupFilesDialog
from teleport.ui.radar import can_receive_files, drop_hint_text
from teleport.ui.send import printable
from teleport.ui.shortcuts import Shortcut
from teleport.ui.thumbnails import (
    QuickPreviewDialog,
    is_video_thumbnailable,
    is_visual_media,
)
from teleport.ui.widgets import (
    InfoLevel,
    Presence,
)

if TYPE_CHECKING:
    from teleport.ui.chat import ChatView


def show_notice(
    self,
    text: texts.Text,
    action_text: texts.Text | None = None,
    on_action: Callable[[], None] | None = None,
    *,
    level: InfoLevel = InfoLevel.INFO,
) -> None:
    """Hiện `text` ở `info_bar` (thay thông báo cũ); rỗng → ẩn. `action_text` và `on_action` cùng có
    → nút hành động; bấm thì ẩn thông báo rồi gọi `on_action`.

    `text`, `action_text` là `texts.Text`: đổi ngôn ngữ thì câu dựng bằng hàm được dịch lại, câu dịch
    sẵn (chuỗi) thì thanh bị ẩn, không còn câu của ngôn ngữ cũ (như `widgets.InfoBar`)."""
    with self._changes():
        self._mark_changed()
        if not texts.resolve(text):
            self.hide_notice()
            return
        has_action = bool(action_text) and on_action is not None
        self._notice_callback = on_action if has_action else None
        self._notice_sources = (text, action_text if has_action else None)
        self._notice_language = i18n.current_language()
        self.info_bar.show_message(level, text, action=action_text if has_action else None)
        self._apply_notice_accessibility()


def _apply_notice_accessibility(self: ChatView) -> None:
    """Tên/mô tả trợ năng cho các ô nhận Tab của thanh (InfoBar chỉ đặt tên cho chính nó)."""
    source, action_source = self._notice_sources
    text = texts.resolve(source)
    action_text = texts.resolve(action_source) if action_source else ""
    bar = self.info_bar
    bar.title_label.setAccessibleName(QCoreApplication.translate("Chat", "Thông báo"))
    bar.title_label.setAccessibleDescription(text)
    bar.action_button.setAccessibleName(action_text)
    bar.action_button.setAccessibleDescription(text if action_text else "")


def _retranslate_notice(self: ChatView) -> None:
    """Sau `LanguageChange`: câu dựng bằng hàm thì dịch lại tên trợ năng (chữ do `InfoBar` tự dịch);
    câu dịch sẵn của ngôn ngữ cũ thì ẩn thông báo (`InfoBar` cũng tự ẩn, thứ tự sự kiện không quan
    trọng)."""
    language = i18n.current_language()
    if not self._notice_sources[0] or self._notice_language == language:
        return
    if all(callable(source) or not source for source in self._notice_sources):
        self._notice_language = language
        self._apply_notice_accessibility()
    else:
        self.hide_notice()


def hide_notice(self: ChatView) -> None:
    with self._changes():
        self._mark_changed()
        self._notice_callback = None
        self._notice_sources = ("", None)
        self.info_bar.clear()


def notice_text(self: ChatView) -> str:
    """Chữ của thông báo đang hiện; không có → “”."""
    return self.info_bar.title if self.info_bar.is_open else ""


def notice_action_text(self: ChatView) -> str | None:
    """Chữ của nút hành động của thông báo đang hiện; không có → None."""
    if not self.notice_text() or self.info_bar.action_button.isHidden():
        return None
    return self.info_bar.action_button.text()


def preview_drop(self: ChatView, count: int | None) -> None:
    """Hiện lớp thả như đang kéo `count` file (None: ẩn); cùng đường với kéo thật."""
    if count is None or self._device_id is None:
        self._drop_overlay.dismiss()
        return
    name = self._peer(self._device_id, None)
    self._drop_overlay.setGeometry(self.threads.geometry())
    self._drop_overlay.raise_()
    self._drop_overlay.show_text(
        texts.fill(
            QCoreApplication.translate("Chat", "Thả để gửi %n file tới {name}", None, max(0, count)),
            name=name,
        ),
        target=name,
    )


def drop_paths(self: ChatView, paths: list[Path]) -> bool:
    """Thả (hay dán) `paths` vào luồng đang mở; True nếu đã phát `send_files_requested`.

    Chưa chọn máy → gợi ý thả; máy có trong model mà không gửi tới được → bỏ qua."""
    if not paths:
        return False
    device_id = self._device_id
    if device_id is None:
        self.drop_hint_requested.emit(drop_hint_text())
        return False
    view = self._devices.device(device_id)
    if view is not None and not can_receive_files(view):
        return False
    self.send_files_requested.emit(device_id, list(paths))
    return True


def stage_drop_paths(self: ChatView, paths: list[Path]) -> bool:
    """Xếp chờ các file/thư mục vừa thả vào khay đính kèm để gửi gộp 1 lượt khi bấm Gửi."""
    if not paths:
        return False
    device_id = self._device_id
    if device_id is None:
        self.drop_hint_requested.emit(drop_hint_text())
        return False
    view = self._devices.device(device_id)
    if view is not None and not can_receive_files(view):
        return False
    self.stage_paths(device_id, paths)
    return True


# ---- Dán file -------------------------------------------------------------------------------


def paste_from_clipboard(self: ChatView) -> PasteOutcome | None:
    """Dán file đã chép (phím Dán): `ChatView` không hiện → None; còn lại `paste_mime` với nội
    dung clipboard."""
    if not self.isVisible():
        return None
    import teleport.ui.chat as _chat

    return self.paste_mime(_chat._clipboard_mime())


def paste_mime(self: ChatView, mime: QMimeData | None) -> PasteOutcome:
    """Gửi các file trong `mime` tới máy đang chọn (xem docstring module, “Dán file”)."""
    device_id = self._device_id
    if device_id is None:
        self.drop_hint_requested.emit(paste_no_device_text())
        return PasteOutcome.NO_DEVICE
    paths = send.clipboard_paths(mime)
    if not paths:
        self.show_notice(
            lambda: paste_not_files_text(self._peer(device_id, None)),
            paste_settings_text,
            lambda: self.clipboard_settings_requested.emit(device_id),
            level=InfoLevel.INFO,
        )
        return PasteOutcome.NOT_FILES
    return PasteOutcome.SENT if self.drop_paths(paths) else PasteOutcome.BLOCKED


def _cancel_clicked(self: ChatView, bubble: TransferBubble) -> None:
    if not bubble.finished and bubble.offer_panel is None and self._bubbles.get(bubble.key) is bubble:
        self.cancel_requested.emit(bubble.key)


def _pause_clicked(self: ChatView, bubble: TransferBubble) -> None:
    if not bubble.finished and bubble.offer_panel is None and self._bubbles.get(bubble.key) is bubble:
        self.pause_requested.emit(bubble.key)


def _resume_clicked(self: ChatView, bubble: TransferBubble) -> None:
    if not bubble.finished and bubble.offer_panel is None and self._bubbles.get(bubble.key) is bubble:
        self.resume_requested.emit(bubble.key)


def _prioritize_clicked(self: ChatView, bubble: TransferBubble) -> None:
    if not bubble.finished and self._bubbles.get(bubble.key) is bubble:
        self.prioritize_requested.emit(bubble.key)


def _resend_clicked(self: ChatView, bubble: TransferBubble) -> None:
    if self._bubbles.get(bubble.key) is bubble:
        self.resend_requested.emit(bubble.key)


def _resend_history_clicked(self: ChatView, device_id: str, paths: list[Path]) -> None:
    if paths:
        self.send_files_requested.emit(device_id, paths)


def _open_transfer(self: ChatView, bubble: TransferBubble) -> None:
    """“Hiện trong thư mục” của bong bóng nhận xong: chọn sẵn các file đã lưu (`ui.shell`)."""
    if bubble.last_path is None:
        return
    files = bubble.saved_paths or (bubble.last_path,)
    self._reveal(files, bubble.finished_receive_dir)


def _open_transfer_file(self: ChatView, bubble: TransferBubble) -> None:
    if bubble.key.direction is Direction.SEND:
        target = bubble.source_paths[0] if bubble.source_paths else None
    else:
        target = bubble.last_path
    if target is None:
        return
    if is_readable_document(target.name) and target.is_file():
        self._open_document_preview(target)
        return
    root = bubble.finished_receive_dir if bubble.key.direction is Direction.RECEIVE else None
    self._open_single_file(target, root)


def _open_history(self: ChatView, bubble: HistoryBubble) -> None:
    """“Hiện trong thư mục” của mục lịch sử (nút chỉ hiện khi `can_open_saved`)."""
    saved = bubble.entry.saved_path
    if saved and bubble.folder() is not None and not bubble.open_button.isHidden():
        self._reveal((Path(saved),), self._receive_dir)


def _open_history_file(self: ChatView, bubble: HistoryBubble) -> None:
    if bubble.open_file_button.isHidden():
        return
    if bubble.key.direction is Direction.SEND:
        raw = bubble.entry.source_paths[0] if bubble.entry.source_paths else ""
    else:
        raw = bubble.entry.saved_path or ""
    if not raw:
        return
    p = Path(raw)
    if is_readable_document(p.name) and p.is_file():
        self._open_document_preview(p)
        return
    root = self._receive_dir if bubble.key.direction is Direction.RECEIVE else None
    self._open_single_file(p, root)


def _open_single_file(self: ChatView, path: Path, root: Path | None) -> None:
    import teleport.ui.chat as _chat

    if not shell.is_safe_to_open(path):
        # Đuôi thực thi/kịch bản (.jar, .exe, .bat, ...): không tự chạy, chỉ hiện trong thư mục chứa.
        reveal_root = root
        if reveal_root is None and not str(path).startswith(("\\\\", "//")):
            reveal_root = (
                self._receive_dir
                if self._receive_dir is not None and shell.is_within(path, self._receive_dir)
                else path.parent
            )
        self._reveal((path,), reveal_root)
        return
    if shell.open_file_in_os(path, root, open_url=lambda url: _chat.open_url(url)):
        return
    self._folder_warning(path.parent)


def _bubble_target_card_width(
    self: ChatView, bubble: HistoryBubble | TransferBubble | None = None
) -> int | None:
    """Ước lượng bề ngang thẻ bong bóng theo khung luồng đích để lưới ảnh không nhảy cỡ khi hiện."""
    from teleport.ui.widgets import BUBBLE_MAX_RATIO

    vp_w = 0
    thread = None
    if bubble is not None:
        thread = self._threads.get(bubble.key.device_id)
    if thread is None:
        thread = self._current_thread()
    if thread is not None:
        vp = thread.scroll_area.viewport()
        if vp is not None:
            vp_w = vp.width()
    if vp_w <= 0:
        vp_w = self.threads.width()
    if vp_w <= 64:
        return None
    row_w = max(180, vp_w - 2 * theme.SPACING[3])
    return max(180, round(row_w * BUBBLE_MAX_RATIO))


def _request_bubble_thumb(self: ChatView, bubble: TransferBubble | HistoryBubble, path: Path) -> None:
    dpr = float(self.devicePixelRatioF() or 1.0)
    card_w = _bubble_target_card_width(self, bubble)
    if card_w is not None:
        bubble.set_available_card_width(card_w)
    if (
        self._thumbs.cached(path, size=280, dpr=dpr) is None
        and not str(path).startswith(("\\\\", "//"))
        and path.is_file()
    ):
        bubble.reserve_thumbnail(path)

    def on_ready(pix: QPixmap | None) -> None:
        if isValid(bubble):
            bubble.set_thumbnail(pix, path)

    self._thumbs.request(
        path,
        on_ready,
        size=280,
        dpr=dpr,
    )


def _request_bubble_grid_thumbs(
    self: ChatView,
    bubble: TransferBubble | HistoryBubble,
    paths: Sequence[Path],
    *,
    total_hint: int | None = None,
) -> None:
    items = list(paths)
    if len(items) < 2:
        return
    if bubble._has_thumb:
        bubble.set_thumbnail(None)
    dpr = float(self.devicePixelRatioF() or 1.0)
    total = total_hint if total_hint is not None and total_hint > len(items) else len(items)
    card_w = _bubble_target_card_width(self, bubble)
    if card_w is not None:
        bubble.set_available_card_width(card_w)
    bubble.reserve_grid_thumbnails(items, total)
    for idx, item_path in enumerate(items[:THUMB_GRID_MAX_TILES]):
        if not (item_path.is_absolute() and is_visual_media(item_path)):
            continue
        if bubble.thumb_grid.slot_has_pixmap(idx):
            continue

        def _on_tile(pix: QPixmap | None, p: Path = item_path, tot: int = total, s: int = idx) -> None:
            if isValid(bubble):
                bubble.add_grid_thumbnail(pix, p, tot, slot=s)

        self._thumbs.request(item_path, _on_tile, size=180, dpr=dpr)


def _collect_preview_gallery(self: ChatView) -> list[Path]:
    """Thu thập danh sách ảnh/video hiện có trong luồng đang mở (theo thứ tự cũ → mới)."""
    thread = self._threads.get(self._device_id) if self._device_id is not None else None
    source_bubbles = thread.bubbles() if thread is not None else self.rows()
    gallery: list[Path] = []
    for b in source_bubbles:
        if isinstance(b, HistoryBubble):
            if b.entry.saved_paths:
                cands = [Path(s) for s in b.entry.saved_paths]
            elif b.entry.saved_path:
                cands = [Path(b.entry.saved_path)]
            elif b.entry.source_paths:
                cands = [Path(s) for s in b.entry.source_paths]
            else:
                cands = []
        elif isinstance(b, TransferBubble):
            raw = b.saved_paths or b.source_paths or b.thumb_grid.paths()
            cands = list(raw) if raw else ([b.last_path] if b.last_path else [])
        else:
            continue
        for p in cands:
            if is_visual_media(p) and p.is_file():
                gallery.append(p)
    return gallery


def _bubble_batch_paths(bubble: HistoryBubble | TransferBubble) -> list[Path]:
    """Trả toàn bộ đường dẫn tệp hiện có trên đĩa của một bong bóng theo đúng thứ tự."""
    if isinstance(bubble, HistoryBubble):
        raw = bubble.entry.saved_paths or bubble.entry.source_paths
        return [Path(s) for s in raw if Path(s).is_file()]
    raw_t = bubble.saved_paths or bubble.source_paths or bubble.thumb_grid.paths()
    return [p for p in raw_t if p.is_file()]


def _find_batch_images(
    self: ChatView, path: Path, *, source_bubble: HistoryBubble | TransferBubble | None = None
) -> list[Path]:
    """Nếu `path` thuộc bong bóng nhiều mục, trả toàn bộ mục của lô đó (ảnh/video và tệp khác)."""
    if source_bubble is not None and isValid(source_bubble):
        cands = _bubble_batch_paths(source_bubble)
        if len(cands) >= 2 and path in cands:
            return cands
    thread = self._threads.get(self._device_id) if self._device_id is not None else None
    source_bubbles = thread.bubbles() if thread is not None else self.rows()
    for b in source_bubbles:
        if not isinstance(b, HistoryBubble | TransferBubble):
            continue
        cands = _bubble_batch_paths(b)
        if len(cands) >= 2 and path in cands:
            return cands
    return []


def _find_bubble_for_path(
    self: ChatView, path: Path | None, *, name: str = ""
) -> tuple[HistoryBubble | TransferBubble, Path, int] | None:
    """Tìm bong bóng đã kết thúc sở hữu `path` (hoặc tên file `name`) trong luồng hiện tại."""
    thread = self._threads.get(self._device_id) if self._device_id is not None else None
    source_bubbles = list(reversed(thread.bubbles())) if thread is not None else list(reversed(self.rows()))
    target_cf = str(path).casefold() if path is not None else ""
    name_cf = name.casefold()
    for b in source_bubbles:
        if isinstance(b, HistoryBubble):
            raw = (
                b.entry.saved_paths
                or ([b.entry.saved_path] if b.entry.saved_path else ())
                or b.entry.source_paths
            )
            cands = [Path(s) for s in raw]
            names = b.entry.names
        elif isinstance(b, TransferBubble) and b.finished:
            raw_t = b.saved_paths or b.source_paths or b.thumb_grid.paths()
            cands = list(raw_t) if raw_t else ([b.last_path] if b.last_path else [])
            names = b.info.names if b.info is not None and b.info.names else b.offer_names
        else:
            continue
        if target_cf:
            for idx, cand in enumerate(cands):
                if str(cand).casefold() == target_cf:
                    return (b, cand, idx)
        if name_cf:
            for idx, cand in enumerate(cands):
                if cand.name.casefold() == name_cf:
                    return (b, cand, idx)
            for idx, fname in enumerate(names):
                if fname.replace("\\", "/").rsplit("/", 1)[-1].casefold() == name_cf:
                    return (b, Path(fname), idx)
    return None


def _delete_preview_path(
    self: ChatView, path: Path, *, source_bubble: HistoryBubble | TransferBubble | None = None
) -> bool:
    if source_bubble is not None and isValid(source_bubble):
        return self._delete_transfer_item(source_bubble, path, -1)
    found = _find_bubble_for_path(self, path)
    if found is None:
        return False
    bubble, matched_path, idx = found
    return self._delete_transfer_item(bubble, matched_path, idx)


def _open_non_visual_file(self: ChatView, path: Path) -> None:
    if not path.is_file():
        return
    from teleport.core.doc_preview import is_readable_document

    if is_readable_document(path.name):
        self._open_document_preview(path)
    else:
        self._open_single_file(path, None)


def _open_thumb_preview(
    self: ChatView,
    path: Path,
    *,
    batch_override: list[Path] | None = None,
    start_in_grid: bool | None = None,
    source_bubble: HistoryBubble | TransferBubble | None = None,
) -> None:
    batch = (
        batch_override
        if batch_override is not None
        else _find_batch_images(self, path, source_bubble=source_bubble)
    )
    if not batch and not is_visual_media(path):
        if path.is_file():
            _open_non_visual_file(self, path)
        elif source_bubble is not None and isValid(source_bubble):
            self._open_bubble_files_dialog(source_bubble)
        return
    if is_video_thumbnailable(path) and not batch and shell.is_safe_to_open(path) and path.is_file():
        self._open_single_file(path, None)
        return
    old = self._preview_dialog
    if old is not None and isValid(old):
        old.close()
    gallery = batch if batch else _collect_preview_gallery(self)
    open_grid = bool(batch) if start_in_grid is None else bool(start_in_grid)
    initial_path = path
    if not is_visual_media(initial_path):
        initial_path = next((p for p in gallery if is_visual_media(p)), path)

    def _on_delete(p: Path) -> bool:
        return _delete_preview_path(self, p, source_bubble=source_bubble)

    dlg = QuickPreviewDialog(
        initial_path,
        self,
        paths=gallery,
        on_open=lambda p: self._open_single_file(p, None),
        on_open_file=lambda p: _open_non_visual_file(self, p),
        on_reveal=lambda p: self._reveal((p,), self._receive_dir),
        on_delete=_on_delete,
        thumbs=self._thumbs,
        start_in_grid=open_grid,
    )
    self._preview_dialog = dlg
    dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_preview(target))
    dlg.showMaximized()
    dlg.raise_()
    dlg.activateWindow()


def _clear_preview(self: ChatView, dlg: QuickPreviewDialog) -> None:
    if self._preview_dialog is dlg:
        self._preview_dialog = None


def _open_document_preview(self: ChatView, path: Path) -> None:
    old = self._doc_preview_dialog
    if old is not None and isValid(old):
        old.close()
    dlg = DocumentPreviewDialog(
        path,
        self.window(),
        on_open=lambda p: self._open_single_file(p, None),
        on_reveal=lambda p: self._reveal((p,), self._receive_dir),
    )
    self._doc_preview_dialog = dlg
    dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_doc_preview(target))
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()


def _clear_doc_preview(self: ChatView, dlg: DocumentPreviewDialog) -> None:
    if self._doc_preview_dialog is dlg:
        self._doc_preview_dialog = None


def _clear_group_files_dialog(self: ChatView, dlg: GroupFilesDialog) -> None:
    if self._group_files_dialog is dlg:
        self._group_files_dialog = None


def _open_bubble_files_dialog(self: ChatView, bubble: HistoryBubble | TransferBubble) -> None:
    """Mở hộp thoại danh sách tệp đồng nhất (giống Web & Web khách) thay vì xổ chữ ngay trong bong bóng."""
    old = self._group_files_dialog
    if old is not None and isValid(old):
        old.close()

    t = QCoreApplication.translate
    outgoing = bubble.key.direction is Direction.SEND
    paths: list[Path] = []
    names: list[str] = []
    if isinstance(bubble, HistoryBubble):
        raw_p = (
            bubble.entry.source_paths
            if outgoing
            else (bubble.entry.saved_paths or ([bubble.entry.saved_path] if bubble.entry.saved_path else ()))
        )
        paths = [Path(s) for s in raw_p]
        names = list(bubble.entry.names)
        if not paths and not outgoing and bubble.entry.saved_path and names:
            parent = Path(bubble.entry.saved_path).parent
            paths = [parent / n for n in names]
    else:
        raw_t = (
            bubble.source_paths
            if outgoing
            else (bubble.saved_paths or ((bubble.last_path,) if bubble.last_path is not None else ()))
        )
        paths = list(raw_t)
        names = list(
            bubble.info.names if bubble.info is not None and bubble.info.names else bubble.offer_names
        )

    total_items = max(len(paths), len(names))
    items: list[GroupFileItem] = []
    for idx in range(total_items):
        p = paths[idx] if idx < len(paths) else None
        raw_name = names[idx] if idx < len(names) else (p.name if p is not None else "")
        disp_name = texts.file_label(raw_name)
        sz = 0
        is_dir = False
        meta = ""
        if p is not None and p.exists():
            is_dir = p.is_dir()
            if not is_dir:
                try:
                    sz = max(0, p.stat().st_size)
                    meta = texts.format_size(sz)
                except OSError:
                    meta = ""
            else:
                meta = t("Chat", "Thư mục")
        items.append(
            GroupFileItem(
                name=disp_name,
                meta=meta,
                path=p,
                size_bytes=sz,
                is_dir=is_dir,
                key=str(idx),
                can_open=p is not None and not is_dir and shell.is_safe_to_open(p),
                can_reveal=p is not None and p.exists(),
                can_delete=isinstance(bubble, HistoryBubble) or bubble.finished,
            )
        )
    if not items:
        return

    existing_paths = [it.path for it in items if it.path is not None and it.path.exists()]

    def _title(n: int) -> str:
        if n == 1:
            return t("Chat", "Chi tiết tệp đã gửi") if outgoing else t("Chat", "Chi tiết tệp đã nhận")
        return (
            t("Chat", "Danh sách tệp đã gửi (%n)", None, n)
            if outgoing
            else t("Chat", "Danh sách tệp đã nhận (%n)", None, n)
        )

    def _on_del(it: GroupFileItem) -> bool:
        if not isValid(bubble):
            return False
        if (isinstance(bubble, HistoryBubble) and bubble.entry.file_count <= 1) or (
            isinstance(bubble, TransferBubble) and bubble.file_count <= 1
        ):
            bubble.delete_clicked.emit()
            return True
        target = it.path if it.path is not None else Path(it.name)
        idx_i = items.index(it) if it in items else (int(it.key) if it.key.isdigit() else 0)
        ok = self._delete_transfer_item(bubble, target, idx_i)
        if ok and it in items:
            items.remove(it)
        return ok

    footer_label = ""
    footer_cb: Callable[[list[GroupFileItem]], None] | None = None
    if existing_paths:
        if outgoing and self._device_id is not None:
            footer_label = t("Chat", "Gửi lại")
            dev_id = self._device_id

            def _resend_all(cur_items: list[GroupFileItem]) -> None:
                rem = [it.path for it in cur_items if it.path is not None and it.path.exists()]
                if rem:
                    self._resend_history_clicked(dev_id, rem)

            footer_cb = _resend_all
        else:
            footer_label = t("Chat", "Hiện trong thư mục")

            def _reveal_all(cur_items: list[GroupFileItem]) -> None:
                rem = tuple(it.path for it in cur_items if it.path is not None and it.path.exists())
                if rem:
                    self._reveal(rem, self._receive_dir)

            footer_cb = _reveal_all

    dlg = GroupFilesDialog(
        items=items,
        title_builder=_title,
        thumbs=self._thumbs,
        parent=self.window(),
        on_preview_media=lambda p, batch: self._open_thumb_preview(
            p, batch_override=batch, start_in_grid=False
        ),
        on_preview_doc=self._open_document_preview,
        on_open_file=lambda p: self._open_single_file(p, None),
        on_reveal_file=lambda p: self._reveal((p,), self._receive_dir),
        on_delete_item=_on_del,
        footer_action_label=footer_label,
        on_footer_action=footer_cb,
        object_name="chatGroupFilesDialog",
    )
    self._group_files_dialog = dlg
    dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_group_files_dialog(target))
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()


def _on_header_clipboard_toggled(self: ChatView, on: bool) -> None:
    if self._device_id is not None:
        self._device_clip_enabled[self._device_id] = bool(on)
        auto = self._device_auto_accept.get(self._device_id, False)
        self.header.set_quick_state(clipboard=bool(on), auto_accept=auto)
        self.info_panel.set_quick_state(clipboard=bool(on), auto_accept=auto)
        self.header_clipboard_toggled.emit(self._device_id, bool(on))


def _on_header_auto_accept_toggled(self: ChatView, on: bool) -> None:
    if self._device_id is not None:
        self._device_auto_accept[self._device_id] = bool(on)
        clip = self._device_clip_enabled.get(self._device_id, False)
        self.header.set_quick_state(clipboard=clip, auto_accept=bool(on))
        self.info_panel.set_quick_state(clipboard=clip, auto_accept=bool(on))
        self.header_auto_accept_toggled.emit(self._device_id, bool(on))


def _on_header_search_toggled(self: ChatView, on: bool) -> None:
    if on:
        self.open_search()
    else:
        self.close_search()


def _on_header_info_toggled(self: ChatView, on: bool) -> None:
    self._info_user_pref = bool(on)
    self._sync_info_panel()


def _on_panel_unpair(self: ChatView) -> None:
    if self._device_id is not None:
        self.unpair_requested.emit(self._device_id)


def _refresh_shared_media(self: ChatView) -> None:
    """Thu thập ảnh, file và liên kết trong cuộc trò chuyện hiện tại để hiển thị ở `DeviceInfoPanel`."""
    import re

    from teleport.ui.chat_bubbles import HistoryBubble, TextBubble, TransferBubble
    from teleport.ui.chat_bubbles_items import _strip_url_trailing

    if self._device_id is None:
        self.info_panel.set_shared_items(photos=(), files=(), links=())
        return
    thread = self._threads.get(self._device_id)
    if thread is None:
        self.info_panel.set_shared_items(photos=(), files=(), links=())
        return
    photos: list[tuple[Path, float]] = []
    files: list[tuple[str, Path | None]] = []
    links: list[str] = []
    seen_photos: set[str] = set()
    seen_links: set[str] = set()
    url_re = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)

    def _is_local_file(p: Path) -> bool:
        return _unc_share(str(p)) is None and p.is_file()

    def _local_exists(p: Path) -> bool:
        return _unc_share(str(p)) is None and p.exists()

    for b in reversed(thread.bubbles()):
        if isinstance(b, TextBubble):
            for match in url_re.findall(b.text):
                core, _tail = _strip_url_trailing(match)
                if core and core not in seen_links:
                    seen_links.add(core)
                    links.append(core)
        elif isinstance(b, HistoryBubble):
            if b.entry.saved_paths:
                cands = [Path(p) for p in b.entry.saved_paths]
            elif b.entry.saved_path:
                cands = [Path(b.entry.saved_path)]
            elif b.entry.source_paths:
                cands = [Path(p) for p in b.entry.source_paths]
            else:
                cands = []
            for p in cands:
                if is_visual_media(p) and _is_local_file(p):
                    key = str(p).casefold()
                    if key not in seen_photos:
                        seen_photos.add(key)
                        photos.append((p, b.at))
                else:
                    files.append((p.name, p if _local_exists(p) else None))
        elif isinstance(b, TransferBubble):
            cands = (
                list(b.saved_paths)
                if b.saved_paths
                else ([b.last_path] if b.last_path else list(b.source_paths))
            )
            for p in cands:
                if is_visual_media(p) and _is_local_file(p):
                    key = str(p).casefold()
                    if key not in seen_photos:
                        seen_photos.add(key)
                        photos.append((p, b.at))
                else:
                    files.append((p.name, p if _local_exists(p) else None))
    self.info_panel.set_shared_items(photos=photos, files=files, links=links)


def _on_shared_file_clicked(self: ChatView, path: Path) -> None:
    if is_readable_document(path.name) and path.is_file():
        self._open_document_preview(path)
        return
    if is_video_thumbnailable(path) and shell.is_safe_to_open(path) and path.is_file():
        self._open_single_file(path, None)
        return
    self._reveal((path,), self._receive_dir)


def _on_delete_shared_photo(self: ChatView, path: Path) -> None:
    _delete_preview_path(self, path)


def _on_delete_shared_file(self: ChatView, name: str, path: object) -> None:
    found = _find_bubble_for_path(self, path if isinstance(path, Path) else None, name=name)
    if found is None:
        return
    bubble, matched_path, idx = found
    self._delete_transfer_item(bubble, matched_path, idx)


def _on_shared_link_clicked(self: ChatView, url: str) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    QDesktopServices.openUrl(QUrl(url))


def _sync_info_panel(self: ChatView, *, refresh_media: bool = True) -> None:
    narrow = self.width() < self._MANUAL_PANEL_MIN_WIDTH
    if not (self._quick_actions_available and self._device_id is not None):
        shown = False
    elif self._info_user_pref is not None:
        shown = self._info_user_pref and not narrow
    else:
        # Mặc định mở ngăn thông tin khi cửa sổ đủ rộng để hiện ngay cột chi tiết bên phải.
        shown = not narrow
    visibility_changed = self.info_panel.isHidden() == shown
    if visibility_changed:
        self.info_panel.setVisible(shown)
    if shown and (refresh_media or visibility_changed):
        thread = self._current_thread()
        waiting_first_load = (
            thread is not None
            and not thread.has_bubbles()
            and (thread.history_state is HistoryState.LOADING or self._history_pending())
        )
        if not waiting_first_load:
            _refresh_shared_media(self)
    self.header.set_narrow_more_visible(narrow)
    self.header.set_info_active(shown)


def _on_header_connect_ip(self: ChatView) -> None:
    if self._device_id is not None:
        self.header_connect_ip_requested.emit(self._device_id)


def _on_header_retry_connect(self: ChatView) -> None:
    if self._device_id is not None:
        self.header_retry_connect_requested.emit(self._device_id)


def _on_header_send_clip_image(self: ChatView) -> None:
    if self._device_id is not None:
        self.header_send_clipboard_image_requested.emit(self._device_id)


def _on_header_device_settings(self: ChatView) -> None:
    if self._device_id is not None:
        self.header_device_settings_requested.emit(self._device_id)


def _on_header_clear_history(self: ChatView) -> None:
    if self._device_id is not None:
        self.header_clear_history_requested.emit(self._device_id)


def _on_header_floating_bubble_toggled(self: ChatView, checked: bool) -> None:
    if self._device_id is not None:
        self.header_floating_bubble_toggled.emit(self._device_id, bool(checked))


def _clear_device_dir_dialog(self: ChatView, dlg: QFileDialog) -> None:
    if self._device_dir_dialog is dlg:
        self._device_dir_dialog = None


def _on_header_receive_dir_requested(self: ChatView) -> None:
    device_id = self._device_id
    if device_id is None:
        return
    old = self._device_dir_dialog
    if old is not None and isValid(old):
        old.close()
    dlg = QFileDialog(self)
    dlg.setObjectName("chatDeviceReceiveDirDialog")
    dlg.setWindowTitle(QCoreApplication.translate("Chat", "Chọn thư mục nhận cho máy này"))
    dlg.setFileMode(QFileDialog.FileMode.Directory)
    dlg.setOption(QFileDialog.Option.ShowDirsOnly, True)
    dlg.setWindowModality(Qt.WindowModality.WindowModal)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    cur = self._device_receive_dirs.get(device_id)
    if cur:
        dlg.setDirectory(cur)
    elif self._receive_dir is not None:
        dlg.setDirectory(str(self._receive_dir))
    self._device_dir_dialog = dlg

    def _on_selected(folder: str, did: str = device_id) -> None:
        if folder:
            self._device_receive_dirs[did] = folder
            if did == self._device_id:
                self.info_panel.set_receive_dir(folder)
            self.header_receive_dir_changed.emit(did, folder)

    dlg.fileSelected.connect(_on_selected)
    dlg.finished.connect(lambda _res=0, target=dlg: self._clear_device_dir_dialog(target))
    dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_device_dir_dialog(target))
    dlg.open()


def _on_header_receive_dir_reset(self: ChatView) -> None:
    if self._device_id is None:
        return
    self._device_receive_dirs.pop(self._device_id, None)
    self.info_panel.set_receive_dir(None)
    self.header_receive_dir_changed.emit(self._device_id, None)


def _on_search_query(self: ChatView, query: str) -> None:
    thread = self._current_thread()
    if thread is None:
        self.search_bar.set_count(-1)
        return
    self.search_bar.set_count(thread.set_search_filter(query))


def _reveal(self: ChatView, files: Sequence[Path], root: Path | None) -> None:
    """`shell.show_in_folder`; không mở được (kể cả dự phòng) → câu cảnh báo với thư mục cha."""
    import teleport.ui.chat as _chat

    if shell.show_in_folder(files, root, open_url=lambda url: _chat.open_url(url)):
        return
    self._folder_warning(files[-1].parent)


def _folder_warning(self: ChatView, folder: Path) -> None:
    self.show_notice(
        texts.fill(
            QCoreApplication.translate(
                "Chat",
                "Không mở được thư mục {path}. Thư mục có thể đã bị xóa, đổi tên hay nằm trên ổ đã rút ra.",
            ),
            path=printable(str(folder)),
        ),
        level=InfoLevel.WARNING,
    )


def _on_notice_action(self: ChatView) -> None:
    with self._changes():
        callback = self._notice_callback
        self.hide_notice()
        if callback is not None:
            callback()


def _on_notice_dismissed(self: ChatView) -> None:
    title = self.info_bar.title
    self._notice_callback = None
    self._notice_sources = ("", None)
    self._mark_changed()
    if title:
        self.notice_dismissed.emit(title)


def _schedule_history(self: ChatView) -> None:
    thread = self._current_thread()
    if thread is not None and thread.history_state is HistoryState.NONE:
        self._history_timer.start()


def _history_pending(self: ChatView) -> bool:
    """Đang chờ debounce để nạp lịch sử và có người nạp (không chớp màn rỗng)."""
    return self._history_timer.isActive() and self.isSignalConnected(
        QMetaMethod.fromSignal(self.history_needed)
    )


def _request_history(self: ChatView) -> None:
    thread = self._current_thread()
    if thread is None or thread.history_state is not HistoryState.NONE:
        return
    if not self.isSignalConnected(QMetaMethod.fromSignal(self.history_needed)):
        thread.history_state = HistoryState.LOADED  # không ai nạp: coi như không có lịch sử
        self._update_page()
        return
    thread.history_state = HistoryState.LOADING
    self.history_needed.emit(thread.device_id)
    self._update_page()


def _update_page(self: ChatView) -> None:
    """Chọn trang của `threads`, bật/tắt nút gửi, phím Chọn file, điểm dừng Tab của luồng."""
    device_id = self._device_id
    thread = self._current_thread()
    if device_id is None or thread is None:
        target: QWidget = self.placeholder
    elif (
        thread.has_bubbles()
        or thread.history_state in (HistoryState.LOADING, HistoryState.FAILED)
        or self._history_pending()
    ):
        target = thread
    else:
        target = self.empty_state
    if self.threads.currentWidget() is not target:
        self.threads.setCurrentWidget(target)
    has_bubbles = thread is not None and thread.has_bubbles() and target is thread
    self.threads.setFocusPolicy(Qt.FocusPolicy.TabFocus if has_bubbles else Qt.FocusPolicy.NoFocus)
    enabled = device_id is not None
    self.composer.send_button.setEnabled(enabled)
    self.composer.more_send_button.setEnabled(enabled)
    self.composer.send_folder_button.setEnabled(enabled)
    self.composer.send_multi_button.setEnabled(enabled)
    self.composer.push_clipboard_button.setEnabled(enabled)
    self.composer.text_input.setEnabled(enabled)
    self.composer.send_text_button.setEnabled(enabled)
    self._pick_action.setEnabled(enabled)
    self._set_new_count(thread.unseen() if thread is not None else 0)


def _apply_thread_names(self: ChatView, thread: ChatThread) -> None:
    name = self._peer(thread.device_id, None)
    thread.scroll_area.setAccessibleName(
        texts.fill(QCoreApplication.translate("Chat", "Các lượt gửi nhận với {name}"), name=name)
    )


def _on_devices_changed(self: ChatView, *_args: object) -> None:
    self._update_header()


def _update_header(self: ChatView) -> None:
    t = QCoreApplication.translate
    for thread in self._threads.values():
        self._apply_thread_names(thread)
    device_id = self._device_id
    self.header.setVisible(device_id is not None)
    if device_id is None:
        self.composer.set_hint("", offline=False)
        return
    view = self._devices.device(device_id)
    name = self._peer(device_id, None)
    status, presence = self._header_status(view)
    self.header.set_device(
        name,
        status,
        presence,
        key=device_id,
        os_name=None if view is None else view.os,
    )
    self.info_panel.set_floating_bubble(
        self._floating_bubble_device is not None and device_id == self._floating_bubble_device
    )
    self.info_panel.set_device(
        name,
        status,
        presence,
        key=device_id,
        os_name=None if view is None else view.os,
    )
    offline = view is not None and not view.online and not view.connected
    self.composer.set_hint("", offline=offline)
    self.empty_state.set_content(
        "attach",
        texts.fill(t("Chat", "Kéo file vào đây để gửi cho {name}"), name=name),
        texts.fill(
            t("Chat", "Nhấn {key} để dán file"),
            key=shortcuts.key_text(Shortcut.PASTE_FILES),
        ),
    )
    self.empty_state.setAccessibleName(
        f"{self.empty_state.title_label.text()}. {self.empty_state.text_label.text()}"
    )
    self.empty_state.title_label.setAccessibleName(self.empty_state.title_label.text())
    self.empty_state.text_label.setAccessibleName(self.empty_state.text_label.text())


def _header_status(self: ChatView, view: DeviceView | None) -> tuple[str, Presence]:
    t = QCoreApplication.translate
    if view is None:
        return "", Presence.NONE
    online = view.online or view.connected
    failure = self._devices.shown_failure(view)
    if failure is not None:
        head = failure_text(failure)
    elif online:
        head = t("Chat", "Trực tuyến")
    else:
        head = t("Chat", "Ngoại tuyến")
    parts = [head]
    os_label = texts.os_label(view.os)
    if os_label:
        parts.append(os_label)
    if online and view.addresses:
        parts.append(printable(str(view.addresses[0])))
    return " · ".join(parts), Presence.ONLINE if online else Presence.OFFLINE


def _request_pick(self: ChatView) -> None:
    if self._device_id is not None:
        self.pick_files_requested.emit(self._device_id)


def _request_pick_folder(self: ChatView) -> None:
    if self._device_id is not None:
        self.pick_folder_requested.emit(self._device_id)


def _request_push_clipboard(self: ChatView) -> None:
    if self._device_id is not None:
        self.push_clipboard_requested.emit(self._device_id)


def _request_send_text(self: ChatView) -> None:
    if self._device_id is None:
        return
    device_id = self._device_id
    staged = list(self.staged_paths(device_id))
    text = self.composer.text_input.text().strip()
    if staged:
        self.clear_staged(device_id)
        self.send_files_requested.emit(device_id, staged)
    if text:
        self.send_text_requested.emit(device_id, text)


def _on_pick_shortcut(self: ChatView) -> None:
    if self._device_id is not None and self.isVisible():
        self.pick_files_requested.emit(self._device_id)


def _paste_media_or_files(
    self: ChatView,
    *,
    stage: bool = True,
    mime: QMimeData | None = None,
) -> bool:
    import teleport.ui.chat as _chat

    data = _chat._clipboard_mime() if mime is None else mime
    if data is None:
        return False
    paths = send.clipboard_paths(data)
    if paths:
        if self._device_id is None:
            self.drop_hint_requested.emit(paste_no_device_text())
            return True
        view = self._devices.device(self._device_id)
        if view is not None and not can_receive_files(view):
            return True
        if stage:
            self.stage_paths(self._device_id, paths)
        else:
            self.drop_paths(paths)
        return True
    if data.hasImage():
        img_path = _chat.save_clipboard_image(data)
        if img_path is not None:
            if self._device_id is None:
                self.drop_hint_requested.emit(paste_no_device_text())
                return True
            view = self._devices.device(self._device_id)
            if view is not None and not can_receive_files(view):
                return True
            if stage:
                self.stage_paths(self._device_id, [img_path])
            else:
                self.drop_paths([img_path])
            return True
    return False


def _handle_text_input_paste(self: ChatView, source: QMimeData) -> bool:
    return self._paste_media_or_files(stage=True, mime=source)


def insert_text_into_composer(self: ChatView, text: str) -> None:
    if not text:
        return
    self.composer.text_input.insertPlainText(text)
    self.composer.text_input.setFocus(Qt.FocusReason.OtherFocusReason)


def paste_clipboard_into_composer(self: ChatView) -> bool:
    """Dán ảnh, file (vào khay xếp chờ) hoặc chữ (vào ô nhập) từ clipboard hiện tại."""
    import teleport.ui.chat as _chat

    if self._paste_media_or_files(stage=True):
        return True
    mime = _chat._clipboard_mime()
    if mime is not None and mime.hasText():
        txt = mime.text()
        if txt.strip():
            self.insert_text_into_composer(txt)
            return True
    self.show_notice(
        lambda: QCoreApplication.translate("Chat", "Bộ nhớ tạm hiện đang trống."),
        level=InfoLevel.INFO,
    )
    return False


def _on_paste_shortcut(self: ChatView) -> None:
    if self.isVisible() and self._paste_media_or_files(stage=True):
        return
    self.paste_from_clipboard()


def _focus_after_thread(self: ChatView) -> QWidget | None:
    if not self.new_button.isHidden() and self.new_button.isVisible():
        return self.new_button
    button = self.composer.send_button
    return button if button.isVisible() and button.isEnabled() else None


def _focus_before_thread(self: ChatView) -> QWidget | None:
    """Widget nhận Tab đứng trước `threads` trong chuỗi Tab (Shift+Tab từ bong bóng)."""
    widget = self.threads.previousInFocusChain()
    window = self.window()
    for _ in range(512):
        if widget is None or widget is window or widget is self.threads:
            return None
        if (
            not self.threads.isAncestorOf(widget)
            and widget.focusPolicy() & Qt.FocusPolicy.TabFocus
            and widget.isVisible()
            and widget.isEnabled()
        ):
            return widget
        widget = widget.previousInFocusChain()
    return None
