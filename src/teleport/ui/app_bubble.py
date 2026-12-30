"""Bong bóng thả file nổi và hộp chọn máy gửi nhiều máy cho `GuiApp`."""

from __future__ import annotations

import contextlib
import functools
import logging.handlers
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import QFileDialog, QMenu

from teleport.ui import send, texts
from teleport.ui import transfers as ui_transfers
from teleport.ui.floating_bubble import animate_popup_from_bubble
from teleport.ui.main_window import ViewState
from teleport.ui.widgets import AvatarKind, Presence

if TYPE_CHECKING:
    from teleport.ui.app import GuiApp

log = logging.getLogger("teleport.ui.app")


def _main_window_shown(self: GuiApp) -> bool:
    return self.window.isVisible() and not self.window.isMinimized()


def _sync_floating_bubble_visibility(self: GuiApp, *, window_shown: bool | None = None) -> None:
    if self._quitting:
        return
    shown = self._main_window_shown() if window_shown is None else bool(window_shown)
    always = bool(getattr(self, "_floating_bubble_always_visible", False))
    if self._floating_bubble_enabled and (always or not shown):
        self._sync_floating_bubble_device()
        self.floating_bubble.show_bubble(self._floating_bubble_pos)
    else:
        self.floating_bubble.hide_bubble()


def _apply_floating_bubble(self: GuiApp, enabled: bool) -> None:
    value = bool(enabled)
    self._floating_bubble_enabled = value
    self.tray.set_floating_bubble(value)
    self.transfers.view.set_floating_bubble_device(self._floating_bubble_device if value else None)
    if value:
        self._sync_floating_bubble_device()
    self._sync_floating_bubble_visibility()


def _default_bubble_device(self: GuiApp) -> str | None:
    current = self.window.conversations.current_device()
    if current is not None and current.paired:
        return current.device_id
    return None


def _sync_floating_bubble_device(self: GuiApp, *_args: object) -> None:
    device_id = self._floating_bubble_device
    if device_id is None:
        self.floating_bubble.set_device(None)
        return
    view = self.window.devices.device(device_id)
    if view is None or not view.paired:
        if self._devices_ready:
            self._floating_bubble_device = None
            self.transfers.view.set_floating_bubble_device(None)
            self.floating_bubble.set_device(None)
            self._on_floating_bubble_toggled(False)
        return
    presence = Presence.ONLINE if (view.online or view.connected) else Presence.OFFLINE
    nick = self.window.conversations.model.nickname(view.device_id)
    label = nick if nick else texts.peer_label(view.name, view.device_id)
    kind = AvatarKind.PHONE if (view.os or "").lower() in ("android", "ios") else AvatarKind.DESKTOP
    self.floating_bubble.set_device(
        view.device_id,
        label,
        presence,
        kind=kind,
    )


def _save_bubble_prefs(
    self: GuiApp,
    *,
    enabled: bool | None = None,
    device_id: str | None = None,
    save_device: bool = False,
) -> None:
    host = self.host
    if host is None or not host.running or self._quitting:
        return
    if enabled is not None and save_device:
        host.call(
            lambda node: node.set_ui_preferences(
                floating_bubble=enabled,
                floating_bubble_device=device_id,
            ),
            self._on_bubble_pref_saved,
        )
    elif enabled is not None:
        host.call(
            lambda node: node.set_ui_preferences(floating_bubble=enabled),
            self._on_bubble_pref_saved,
        )


def _on_floating_bubble_toggled(self: GuiApp, enabled: bool) -> None:
    value = bool(enabled)
    if value and self._floating_bubble_device is None:
        self._floating_bubble_device = self._default_bubble_device()
    elif not value:
        self._floating_bubble_device = None
        self.floating_bubble.set_device(None)
    self._apply_floating_bubble(value)
    self._save_bubble_prefs(
        enabled=value,
        device_id=self._floating_bubble_device,
        save_device=True,
    )


def _on_header_floating_bubble_toggled(self: GuiApp, device_id: str, enabled: bool) -> None:
    value = bool(enabled)
    if value:
        self._floating_bubble_device = device_id
    elif self._floating_bubble_device == device_id:
        self._floating_bubble_device = None
        self.floating_bubble.set_device(None)
    self._apply_floating_bubble(value)
    self._save_bubble_prefs(
        enabled=value,
        device_id=self._floating_bubble_device,
        save_device=True,
    )


def _on_floating_bubble_hide_requested(self: GuiApp) -> None:
    self._on_floating_bubble_toggled(False)


def _on_bubble_switch_device(self: GuiApp, device_id: str) -> None:
    self._floating_bubble_device = device_id
    self._apply_floating_bubble(True)
    self._save_bubble_prefs(enabled=True, device_id=device_id, save_device=True)


def _on_bubble_always_visible_toggled(self: GuiApp, always: bool) -> None:
    self._floating_bubble_always_visible = bool(always)
    self.floating_bubble.set_menu_flags(always_visible=self._floating_bubble_always_visible)
    self._sync_floating_bubble_visibility()


def _bubble_targets(self: GuiApp) -> list[tuple[str, str]]:
    model = self.window.conversations.model
    out: list[tuple[str, str]] = []
    for view in model.devices():
        nick = model.nickname(view.device_id)
        out.append((view.device_id, nick if nick else texts.peer_label(view.name, view.device_id)))
    return out


def _on_bubble_open_requested(self: GuiApp) -> None:
    origin = self.floating_bubble.geometry().center()

    def reveal() -> None:
        self.window.bring_to_front()
        if self._floating_bubble_device is not None:
            self.window.open_conversation(self._floating_bubble_device)

    animate_popup_from_bubble(self.window, origin=origin, reveal=reveal)


def _on_bubble_position_changed(self: GuiApp, x: int, y: int) -> None:
    pos = (int(x), int(y))
    self._floating_bubble_pos = pos
    host = self.host
    if host is None or not host.running or self._quitting:
        return
    host.call(
        lambda node: node.set_ui_preferences(floating_bubble_pos=pos),
        self._on_bubble_pref_saved,
    )


def _on_bubble_pref_saved(result: object) -> None:
    if isinstance(result, BaseException):
        log.warning("không lưu được cài đặt bong bóng nổi: %s", type(result).__name__)


def _on_bubble_files_dropped(self: GuiApp, paths: object) -> None:
    if self._quitting or not isinstance(paths, list):
        return
    valid = [p for p in paths if isinstance(p, Path)]
    if not valid:
        return
    device_id = self._floating_bubble_device
    if device_id is not None:
        view = self.window.devices.device(device_id)
        if view is not None and view.paired:
            self.transfers.request_send(device_id, valid)
            return
    if any(v.paired for v in self.window.devices.devices()):
        self.window.bring_to_front()
        self.send_picker.request(valid, multi=True)
        return
    self._open_web_guest(valid)


def open_send_picker(self: GuiApp, paths: Sequence[Path]) -> None:
    """Mở hộp “Gửi n file tới…” cho `paths` (hay giữ chờ tới khi node sẵn sàng); không tự gửi."""
    if self._quitting:
        return
    self.send_picker.request(paths)


def _on_send_requested(self: GuiApp, paths: object) -> None:
    """Lệnh `send` từ bản mở sau: như lệnh `show`, rồi mở hộp gửi."""
    if self._quitting or not isinstance(paths, tuple):
        return
    picker = self.send_picker
    if picker.dialog is None and picker.pending is None:  # bận: hộp tự đưa lên, có giới hạn tần suất
        self.window.bring_to_front()
        if self.window.view_state is ViewState.ERROR:
            self.start_node()
    self.open_send_picker(paths)


def _on_picker_send(self: GuiApp, device_id: str, paths: object) -> None:
    """Bấm Gửi ở hộp gửi: mở cuộc trò chuyện rồi gửi qua đường gửi chung (`request_send`)."""
    if self._quitting or not isinstance(paths, tuple):
        return
    self.window.bring_to_front()
    if not self.window.open_conversation(device_id):  # máy vừa bị hủy ghép đôi
        log.debug("hộp gửi: máy nhận không còn trong danh sách cuộc trò chuyện")
        self.transfers.view.show_notice(send.not_paired_message(self._peer_label(device_id)))
        return
    if self.send_picker.last_exclude_junk or self.send_picker.last_zip_bundle:
        self.transfers.request_send(
            device_id,
            list(paths),
            exclude_project_junk=self.send_picker.last_exclude_junk,
            zip_bundle=self.send_picker.last_zip_bundle,
        )
    else:
        self.transfers.request_send(device_id, list(paths))


def _on_picker_send_many(self: GuiApp, device_ids: object, paths: object) -> None:
    """Bấm Gửi tới nhiều máy: điều phối qua `request_send_many` (tự bật Chuyền tay nhóm)."""
    if self._quitting or not isinstance(device_ids, tuple) or not isinstance(paths, tuple) or not device_ids:
        return
    self.window.bring_to_front()
    valid_ids = [
        d
        for d in device_ids
        if isinstance(d, str) and (view := self.window.devices.device(d)) is not None and view.paired
    ]
    if not valid_ids:
        first = device_ids[0] if isinstance(device_ids[0], str) else ""
        self.transfers.view.show_notice(send.not_paired_message(self._peer_label(first)))
        return
    self.window.open_conversation(valid_ids[0])
    if self.send_picker.last_exclude_junk or self.send_picker.last_zip_bundle:
        self.transfers.request_send_many(
            valid_ids,
            list(paths),
            exclude_project_junk=self.send_picker.last_exclude_junk,
            zip_bundle=self.send_picker.last_zip_bundle,
        )
    else:
        self.transfers.request_send_many(valid_ids, list(paths))


def _on_picker_web_guest(self: GuiApp, paths: object) -> None:
    if self._quitting or not isinstance(paths, tuple):
        return
    self._open_web_guest(paths)


def _open_multi_send_menu(self: GuiApp) -> None:
    """Mở menu chọn file hoặc thư mục để gửi đồng thời nhiều máy (không chặn)."""
    import teleport.ui.app as _app

    if self._quitting:
        return
    old, self._multi_menu = self._multi_menu, None
    if old is not None:
        with contextlib.suppress(RuntimeError):
            old.close()
            old.deleteLater()
    t = QCoreApplication.translate
    menu = QMenu(self.window)
    menu.setObjectName("multiSendMenu")
    _app.theme.style_menu(menu)
    menu.setAccessibleName(t("GuiApp", "Gửi tới nhiều máy"))
    files_action = QAction(t("GuiApp", "Chọn file…"), menu)
    files_action.triggered.connect(lambda _=False: self._pick_multi_send(folders=False))
    folder_action = QAction(t("GuiApp", "Chọn thư mục…"), menu)
    folder_action.triggered.connect(lambda _=False: self._pick_multi_send(folders=True))
    menu.addAction(files_action)
    menu.addAction(folder_action)
    self._multi_menu = menu
    btn = self.transfers.view.composer.send_multi_button
    pos = (
        btn.mapToGlobal(btn.rect().topLeft())
        if btn.isVisibleTo(self.window) and not self.window.conversations.list_view.hasFocus()
        else QCursor.pos()
    )
    menu.popup(pos)


def _pick_multi_send(self: GuiApp, *, folders: bool) -> None:
    """Mở hộp chọn file/thư mục không chặn rồi chuyển vào hộp chọn nhiều máy."""
    if self._quitting:
        return
    old, self._multi_dialog = self._multi_dialog, None
    if old is not None:
        with contextlib.suppress(RuntimeError):
            old.close()
            old.deleteLater()
    t = QCoreApplication.translate
    dialog = ui_transfers.file_dialog_factory(self.window)
    if folders:
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        dialog.setWindowTitle(t("GuiApp", "Chọn thư mục gửi tới nhiều máy"))
        dialog.fileSelected.connect(
            lambda folder: self.send_picker.request([Path(folder)], multi=True) if folder else None
        )
    else:
        dialog.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dialog.setWindowTitle(t("GuiApp", "Chọn file gửi tới nhiều máy"))
        dialog.filesSelected.connect(
            lambda files: self.send_picker.request([Path(f) for f in files if f], multi=True)
        )
    dialog.finished.connect(functools.partial(self._on_multi_dialog_finished, dialog))
    self._multi_dialog = dialog
    dialog.open()


def _on_multi_dialog_finished(self: GuiApp, dialog: QFileDialog, _result: int) -> None:
    if self._multi_dialog is dialog:
        self._multi_dialog = None
    dialog.deleteLater()


def _close_multi_send(self: GuiApp) -> None:
    menu, self._multi_menu = self._multi_menu, None
    if menu is not None:
        with contextlib.suppress(RuntimeError):
            menu.close()
            menu.deleteLater()
    dialog, self._multi_dialog = self._multi_dialog, None
    if dialog is not None:
        with contextlib.suppress(RuntimeError):
            dialog.close()
            dialog.deleteLater()
