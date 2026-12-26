"""Đồng bộ clipboard, nhắn tin nhanh và menu khay cho `GuiApp`."""

from __future__ import annotations

import functools
import logging.handlers
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from teleport.app.clipboard import ClipboardEvent, ClipOutcome, ClipPushResult
from teleport.core.chat_history import ChatDirection
from teleport.core.messages import MAX_CHAT_TEXT_BYTES, ClipKind
from teleport.ui import sounds, texts
from teleport.ui.app_selftest import (
    _push_clipboard,
    _retry_chat_text,
    _retry_clipboard,
    _send_chat_text,
    _set_receiving_paused,
)
from teleport.ui.bridge import NodeHost
from teleport.ui.chat import save_png_bytes_to_temp
from teleport.ui.clipboard_history import ClipboardHistoryDialog
from teleport.ui.conversations import is_online
from teleport.ui.main_window import Page
from teleport.ui.sounds import SoundCue
from teleport.ui.tray import ClipNotice, ClipNoticeKind, SendTarget
from teleport.ui.widgets import InfoLevel

if TYPE_CHECKING:
    from teleport.ui.app import GuiApp

log = logging.getLogger("teleport.ui.app")


def _peer_label(self: GuiApp, device_id: str) -> str:
    view = self.window.devices.device(device_id)
    return texts.peer_label(None if view is None else view.name, device_id)


def _on_clipboard_event(self: GuiApp, host: NodeHost, event: object) -> None:
    """Sự kiện của `app.clipboard` (đã về thread Qt): khay và luồng chat (docstring module)."""
    if host is not self.host or self._quitting or not isinstance(event, ClipboardEvent):
        return
    outcome = event.outcome
    if outcome is ClipOutcome.TOO_LARGE:
        self.tray.flash_clipboard(ClipNotice(ClipNoticeKind.TOO_LARGE))
        return
    if outcome not in (ClipOutcome.RECEIVED, ClipOutcome.WRITE_FAILED) or event.device_id is None:
        return
    ok = outcome is ClipOutcome.RECEIVED
    if ok:
        sounds.play(
            SoundCue.CLIPBOARD_SYNC,
            window_visible=self.window.isVisible() and not self.window.isMinimized(),
        )
    device_id = event.device_id
    kind = ClipNoticeKind.RECEIVED if ok else ClipNoticeKind.WRITE_FAILED
    self.tray.flash_clipboard(ClipNotice(kind, self._peer_label(device_id)))
    take_payload = getattr(host, "take_clipboard_payload", None)
    raw_payload = take_payload(event.clip_id) if ok and callable(take_payload) else None
    full_text = raw_payload if isinstance(raw_payload, str) else event.preview
    image_png = raw_payload if isinstance(raw_payload, bytes) else None
    if ok and event.kind is not None:
        self.clipboard_history.add(
            kind=event.kind,
            direction="in",
            peer_id=device_id,
            peer_name=self._peer_label(device_id),
            size=event.size,
            text=full_text if event.kind is ClipKind.TEXT else None,
            image_png=image_png if event.kind is ClipKind.PNG else None,
            image_size=event.image_size,
        )
        dlg = self._clipboard_history_dialog
        if dlg is not None and dlg.isVisible():
            dlg.refresh()
    self.transfers.view.show_clipboard(
        device_id,
        ok=ok,
        kind=event.kind,
        size=event.size,
        preview=event.preview,
        image_size=event.image_size,
        copy_text=full_text,
        image_png=image_png,
    )


def _open_clipboard_history(self: GuiApp) -> None:
    """Mở hộp thoại lịch sử clipboard cục bộ trong RAM (không chặn)."""
    dlg = self._clipboard_history_dialog
    if dlg is None:
        dlg = ClipboardHistoryDialog(self.clipboard_history, self.window, allow_insert=True)
        dlg.insert_text_requested.connect(self._on_clipboard_insert_text)
        dlg.insert_image_requested.connect(self._on_clipboard_insert_image)
        dlg.insert_paths_requested.connect(self._on_clipboard_insert_paths)
        self._clipboard_history_dialog = dlg
    can_insert = (
        self.window.current_page is Page.WEB_GUEST and getattr(self, "web_guest_page", None) is not None
    ) or self.transfers.view.device_id() is not None
    dlg.set_allow_insert(can_insert)
    dlg.refresh()
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()


def _on_clipboard_insert_text(self: GuiApp, text: str) -> None:
    if not text:
        return
    web_page = getattr(self, "web_guest_page", None)
    if self.window.current_page is Page.WEB_GUEST and web_page is not None:
        web_page.insert_text_into_composer(text)
        return
    if self.transfers.view.device_id() is not None:
        self.transfers.view.insert_text_into_composer(text)


def _on_clipboard_insert_image(self: GuiApp, png_data: bytes) -> None:
    img_path = save_png_bytes_to_temp(png_data)
    if img_path is None:
        return
    _on_clipboard_insert_paths(self, [img_path])


def _on_clipboard_insert_paths(self: GuiApp, paths: list[Path]) -> None:
    if not paths:
        return
    web_page = getattr(self, "web_guest_page", None)
    if self.window.current_page is Page.WEB_GUEST and web_page is not None:
        web_page.stage_paths(paths)
        return
    device_id = self.transfers.view.device_id()
    if device_id is not None:
        self.transfers.view.stage_paths(device_id, paths)


def _on_clipboard_retry(self: GuiApp, device_id: str) -> None:
    """“Thử lại” của note clipboard: ghi lại clip lỗi gần nhất của máy đó trên thread node."""
    host = self.host
    if host is None or self._quitting or not host.running:
        self.transfers.view.finish_clipboard_retry(device_id, available=True)
        return
    host.submit(
        functools.partial(_retry_clipboard, device_id=device_id),
        functools.partial(self._on_clipboard_retry_done, host, device_id),
    )


def _on_clipboard_retry_done(self: GuiApp, host: NodeHost, device_id: str, result: object) -> None:
    if host is not self.host or self._quitting:
        return
    if isinstance(result, BaseException):
        log.debug("không thử lại được việc chép clipboard: %s", type(result).__name__)
    available = result is not ClipOutcome.NOTHING_TO_RETRY
    self.transfers.view.finish_clipboard_retry(device_id, available=available)


def _on_push_clipboard(self: GuiApp, device_id: str) -> None:
    """Nút “Gửi clipboard” trong luồng chat: đọc và gửi ngay clipboard tới `device_id`."""
    host = self.host
    if host is None or self._quitting or not host.running:
        self.transfers.view.show_notice(
            lambda: texts.fill(
                QCoreApplication.translate("GuiApp", "Chưa gửi được clipboard vì {name} chưa kết nối."),
                name=self._peer_label(device_id),
            ),
            level=InfoLevel.WARNING,
        )
        return
    host.submit(
        functools.partial(_push_clipboard, device_id=device_id),
        functools.partial(self._on_push_clipboard_done, host, device_id),
    )


def _on_push_clipboard_done(self: GuiApp, host: NodeHost, device_id: str, result: object) -> None:
    if host is not self.host or self._quitting:
        return
    t = QCoreApplication.translate
    if isinstance(result, BaseException):
        log.debug("không gửi được clipboard: %s", type(result).__name__)
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Không đọc hoặc gửi được clipboard lúc này."),
            level=InfoLevel.WARNING,
        )
        return
    push = result if isinstance(result, ClipPushResult) else ClipPushResult.FAILED
    if push is ClipPushResult.SENT:
        win = getattr(self, "window", None)
        sounds.play(
            SoundCue.CLIPBOARD_SYNC,
            window_visible=bool(win is not None and win.isVisible() and not win.isMinimized()),
        )
        self.transfers.view.show_notice(
            lambda: texts.fill(
                t("GuiApp", "Đã gửi clipboard tới {name}."),
                name=self._peer_label(device_id),
            ),
            level=InfoLevel.SUCCESS,
        )
    elif push is ClipPushResult.NOT_CONNECTED:
        self.transfers.view.show_notice(
            lambda: texts.fill(
                t("GuiApp", "Chưa gửi được clipboard vì {name} chưa kết nối."),
                name=self._peer_label(device_id),
            ),
            level=InfoLevel.WARNING,
        )
    elif push is ClipPushResult.NOT_ENABLED:
        clipboard = QApplication.clipboard()
        has_image = clipboard is not None and not clipboard.image().isNull()
        if has_image:
            self.transfers.view.show_notice(
                lambda: texts.fill(
                    t(
                        "GuiApp",
                        "Đồng bộ clipboard chưa bật cho {name}. Bạn vẫn có thể gửi ảnh đang có trong "
                        "clipboard như file ảnh.",
                    ),
                    name=self._peer_label(device_id),
                ),
                lambda: t("GuiApp", "Gửi ảnh ngay"),
                functools.partial(self._on_send_clipboard_image, device_id),
                level=InfoLevel.INFO,
            )
        else:
            self.transfers.view.show_notice(
                lambda: texts.fill(
                    t(
                        "GuiApp",
                        "Hãy bật “Đồng bộ clipboard” cho {name} để gửi nội dung trong khay nhớ tạm.",
                    ),
                    name=self._peer_label(device_id),
                ),
                lambda: t("GuiApp", "Mở Cài đặt"),
                lambda: self._open_clipboard_settings(device_id),
                level=InfoLevel.INFO,
            )
    elif push is ClipPushResult.EMPTY:
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Clipboard hiện đang trống."),
            level=InfoLevel.INFO,
        )
    elif push is ClipPushResult.SENSITIVE:
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Clipboard đang chứa nội dung nhạy cảm nên không thể gửi."),
            level=InfoLevel.WARNING,
        )
    elif push is ClipPushResult.TOO_LARGE:
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Nội dung clipboard quá lớn nên không thể gửi."),
            level=InfoLevel.WARNING,
        )
    elif push is ClipPushResult.UNSUPPORTED:
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Chỉ hỗ trợ gửi nhanh văn bản hoặc ảnh từ clipboard."),
            level=InfoLevel.INFO,
        )
    else:
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Không đọc hoặc gửi được clipboard lúc này."),
            level=InfoLevel.WARNING,
        )


def _on_send_chat_text(self: GuiApp, device_id: str, text: str) -> None:
    """Gửi tin nhắn văn bản trực tiếp tới thiết bị đã ghép đôi `device_id`."""
    cleaned = text.strip()
    if not cleaned:
        return
    t = QCoreApplication.translate
    encoded_len = len(cleaned.encode("utf-8"))
    if encoded_len > MAX_CHAT_TEXT_BYTES:
        self.transfers.view.show_notice(
            lambda: texts.fill(
                t("GuiApp", "Tin nhắn quá dài (tối đa {limit} KiB UTF-8). Hãy rút gọn hoặc gửi dạng file."),
                limit=str(MAX_CHAT_TEXT_BYTES // 1024),
            ),
            level=InfoLevel.WARNING,
        )
        return
    host = self.host
    if host is None or self._quitting or not host.running:
        self.transfers.view.show_notice(
            lambda: texts.fill(
                t("GuiApp", "Chưa gửi được tin nhắn vì {name} chưa kết nối."),
                name=self._peer_label(device_id),
            ),
            level=InfoLevel.WARNING,
        )
        return
    host.submit(
        functools.partial(_send_chat_text, device_id=device_id, text=cleaned),
        functools.partial(self._on_send_chat_text_done, host, device_id, cleaned),
    )


def _on_send_chat_text_done(self: GuiApp, host: NodeHost, device_id: str, text: str, result: object) -> None:
    if host is not self.host or self._quitting:
        return
    t = QCoreApplication.translate
    if isinstance(result, BaseException):
        log.debug("không gửi được tin nhắn: %s", type(result).__name__)
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Không gửi được tin nhắn lúc này."),
            level=InfoLevel.WARNING,
        )
        return
    msg_id: str | None = None
    status = "sent"
    if isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], str):
        msg_id, status = result[0], str(result[1])
    elif isinstance(result, str):
        msg_id = result
    if msg_id is not None:
        self.transfers.view.add_text_message(device_id, text, outgoing=True, msg_id=msg_id, status=status)
        if (
            self.transfers.view.device_id() == device_id
            and self.transfers.view.composer.text_input.text().strip() == text
        ):
            self.transfers.view.composer.text_input.clear()
        return
    self.transfers.view.show_notice(
        lambda: texts.fill(
            t("GuiApp", "Chưa gửi được tin nhắn vì {name} chưa kết nối."),
            name=self._peer_label(device_id),
        ),
        level=InfoLevel.WARNING,
    )


def _on_retry_chat_text(self: GuiApp, device_id: str, msg_id: str) -> None:
    """Thử gửi lại tin nhắn văn bản lỗi/đang chờ."""
    host = self.host
    if host is None or self._quitting or not host.running:
        return
    host.submit(
        functools.partial(_retry_chat_text, device_id=device_id, msg_id=msg_id),
        functools.partial(self._on_retry_chat_text_done, host, device_id, msg_id),
    )


def _on_retry_chat_text_done(
    self: GuiApp, host: NodeHost, device_id: str, msg_id: str, result: object
) -> None:
    if host is not self.host or self._quitting:
        return
    if isinstance(result, BaseException):
        self.transfers.view.update_text_status(device_id, msg_id, "failed")
        return
    self.transfers.view.update_text_status(device_id, msg_id, "sent" if result else "queued")


def _on_delete_chat_text(self: GuiApp, device_id: str, msg_id: str, outgoing: bool) -> None:
    """Xóa một tin nhắn văn bản khỏi lịch sử cục bộ của `device_id`."""
    host = self.host
    if host is None or self._quitting or not host.running:
        return
    direction = ChatDirection.SEND if outgoing else ChatDirection.RECEIVE
    host.call(lambda node: node.delete_chat_message(device_id, msg_id, direction))


def _on_delete_transfer(self: GuiApp, device_id: str, direction: str, transfer_id: str) -> None:
    """Xóa một lượt gửi/nhận ảnh hoặc file khỏi lịch sử cục bộ (không xóa file gốc trên đĩa)."""
    host = self.host
    if host is None or self._quitting or not host.running:
        return
    host.call(lambda node: node.delete_transfer_history(device_id, direction, transfer_id))


def _on_delete_transfer_item(
    self: GuiApp,
    device_id: str,
    direction: str,
    transfer_id: str,
    path: str,
    index: int,
) -> None:
    """Xóa một ảnh hoặc file cụ thể trong lượt truyền nhiều mục khỏi lịch sử cục bộ."""
    host = self.host
    if host is None or self._quitting or not host.running:
        return
    idx = index if index >= 0 else None
    host.call(
        lambda node: node.delete_transfer_history_item(
            device_id, direction, transfer_id, path=path or None, index=idx
        )
    )


def _send_targets(self: GuiApp) -> list[SendTarget]:
    """Máy cho menu con “Gửi file…” của khay: thứ tự danh sách cuộc trò chuyện (chỉ máy đã ghép đôi)."""
    return [
        SendTarget(view.device_id, texts.peer_label(view.name, view.device_id), is_online(view))
        for view in self.window.conversations.model.devices()
    ]


def _on_tray_send(self: GuiApp, device_id: str) -> None:
    """Chọn một máy ở “Gửi file…” của khay: hiện cửa sổ, mở cuộc trò chuyện, mở hộp chọn file."""
    if self._quitting:
        return
    self.window.bring_to_front()
    if self.window.open_conversation(device_id):  # False: máy vừa bị hủy ghép đôi
        self.transfers.pick_and_send(device_id)


def _on_tray_discover(self: GuiApp) -> None:
    """“Tìm máy mới…” của khay (chưa ghép đôi máy nào): hiện cửa sổ, mở trang DISCOVER."""
    if self._quitting:
        return
    self.window.bring_to_front()
    self.window.open_page(Page.DISCOVER)


def _on_pause_toggled(self: GuiApp, paused: bool) -> None:
    """Người dùng bấm “Tạm dừng nhận”: đổi qua node; chưa có node đang chạy thì trả dấu chọn về cũ."""
    host = self.host
    if host is None or self._quitting or not host.running:
        self.tray.set_receiving_paused(self._paused_confirmed)
        return
    self._pause_seq += 1
    seq = self._pause_seq
    host.call(
        lambda node: _set_receiving_paused(node, paused),
        functools.partial(self._on_pause_done, host, seq),
    )


def _on_pause_done(self: GuiApp, host: NodeHost, seq: int, result: object) -> None:
    """Node trả việc tạm dừng nhận: chỉ yêu cầu mới nhất được áp vào khay và huy hiệu."""
    if host is not self.host or self._quitting:
        return
    latest = seq == self._pause_seq
    if isinstance(result, bool):
        self._paused_confirmed = result
        if latest:
            self._apply_paused(result)
        return
    if isinstance(result, BaseException):
        log.warning("không đổi được việc tạm dừng nhận: %s", type(result).__name__)
    if latest:
        self._apply_paused(self._paused_confirmed)


def _apply_paused(self: GuiApp, paused: bool) -> None:
    self.tray.set_receiving_paused(paused)
    self.window.set_receiving_paused(paused)


def _reset_pause(self: GuiApp) -> None:
    """Host mới, `start_failed`, Thoát: node mới nhận lại (tạm dừng chỉ trong phiên); khay chưa chạy."""
    self._pause_seq += 1  # bỏ kết quả của yêu cầu đang chờ
    self._paused_confirmed = False
    self._apply_paused(False)
    self.tray.set_has_receive_dir(False)
    self.tray.set_running(False)
