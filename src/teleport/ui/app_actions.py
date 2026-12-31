"""Địa chỉ, tường lửa, thư mục nhận, lần chạy đầu và thao tác luồng cho `GuiApp`."""

from __future__ import annotations

import contextlib
import functools
import logging.handlers
import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, Qt, QTimer, QUrl
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox, QWidget

from teleport.app import autostart
from teleport.app import node as app_node
from teleport.app.devices import DeviceView
from teleport.app.firewall import FirewallIssue, check_firewall_status
from teleport.app.settings import DeviceSettings
from teleport.app.transfers import TransferKey
from teleport.trust.identity import CERT_FILE
from teleport.ui import first_run, motion, receive_dir, shell, texts
from teleport.ui import transfers as ui_transfers
from teleport.ui.app_selftest import (
    _first_run_autostart,
    _suggested_receive_dir,
    suggested_device_name,
)
from teleport.ui.bridge import NodeHost
from teleport.ui.firewall import firewall_blocked_notice_text, firewall_guide_action_text
from teleport.ui.first_run import FirstRunChoice, TextSource
from teleport.ui.main_window import Page, ViewState
from teleport.ui.receive_dir import ChangeError
from teleport.ui.settings import Section
from teleport.ui.widgets import InfoLevel, style_confirm_box

if TYPE_CHECKING:
    from teleport.ui.app import GuiApp

log = logging.getLogger("teleport.ui.app")


def _stop_addresses(self: GuiApp) -> None:
    self.address_timer.stop()
    self._address_job = None
    self._last_net_signature = None
    self._firewall_checked_at = 0.0
    self._firewall_checking = False


def _refresh_addresses(self: GuiApp) -> None:
    """Đọc `(local_addresses(), port)` qua `submit`; lần trước chưa xong thì bỏ lần này."""
    import teleport.ui.app as _app

    host = self.host
    if host is None or self._quitting or not host.running:
        return
    job = self._address_job
    if job is not None and not job.done:
        return
    self._address_job = host.submit(_app._read_addresses, functools.partial(self._on_addresses, host))


def _on_addresses(
    self: GuiApp, host: NodeHost, result: tuple[tuple[str, ...], int | None] | BaseException
) -> None:
    if host is not self.host or self._quitting:
        return
    if isinstance(result, BaseException):
        log.warning("không đọc được địa chỉ của máy này: %s", type(result).__name__)
        return
    addresses, port = result
    self.window.set_addresses(addresses, port)
    self.wait_pairing.set_addresses(addresses, port)
    signature = (addresses, port)
    changed = signature != self._last_net_signature
    if changed and self._last_net_signature is not None:
        self._firewall_dismissed = False
    self._last_net_signature = signature
    self._check_firewall(force=changed)


def _check_firewall(self: GuiApp, *, force: bool = True) -> None:
    """Kiểm tra tường lửa ngầm trên Windows (mvp mục 8), báo qua dải thông báo nếu bị chặn."""
    import teleport.ui.app as _app

    if sys.platform != "win32" and _app.check_firewall_status_fn is check_firewall_status:
        return
    if getattr(self, "_firewall_checking", False) is True:
        return
    now = _app._monotonic()
    checked_at = getattr(self, "_firewall_checked_at", 0.0)
    if (
        not force
        and isinstance(checked_at, (int, float))
        and checked_at > 0.0
        and (now - checked_at) < _app.FIREWALL_RECHECK_INTERVAL
    ):
        return
    if hasattr(self, "_firewall_checking"):
        self._firewall_checking = True
    if hasattr(self, "_firewall_checked_at"):
        self._firewall_checked_at = now

    def worker() -> None:
        import teleport.ui.app as _app

        issue = _app.check_firewall_status_fn()
        QTimer.singleShot(0, self, lambda: self._on_firewall_checked(issue))

    _app.threading.Thread(target=worker, daemon=True, name="firewall-check").start()


def _on_chat_notice_dismissed(self: GuiApp, title: str) -> None:
    if self._firewall_notice is not None and title == texts.resolve(self._firewall_notice):
        self._firewall_dismissed = True
    if self._receive_dir_notice is not None and title == texts.resolve(self._receive_dir_notice):
        self._receive_dir_notice = None


def _on_firewall_checked(self: GuiApp, issue: FirewallIssue) -> None:
    if hasattr(self, "_firewall_checking"):
        self._firewall_checking = False
    if self._quitting:
        return
    if issue in (FirewallIssue.PUBLIC_NETWORK, FirewallIssue.BLOCKED):
        prev_issue = getattr(self, "_firewall_issue", None)
        if not isinstance(prev_issue, FirewallIssue):
            prev_issue = None
        dismissed = getattr(self, "_firewall_dismissed", False) is True
        self._firewall_issue = issue
        if dismissed and prev_issue == issue:
            return
        if prev_issue != issue:
            self._firewall_dismissed = False
        text = firewall_blocked_notice_text
        already_showing = (
            self._firewall_notice is not None
            and self.transfers.view.notice_text() == texts.resolve(self._firewall_notice)
        )
        self._firewall_notice = text
        if already_showing:
            return

        def on_action() -> None:
            import teleport.ui.app as _app

            _app.open_firewall_guide_fn(self.window)

        self.transfers.view.show_notice(
            text,
            firewall_guide_action_text,
            on_action,
            level=InfoLevel.WARNING,
        )
    else:
        self._firewall_issue = None
        self._firewall_dismissed = False
        if self._firewall_notice is not None:
            if self.transfers.view.notice_text() == texts.resolve(self._firewall_notice):
                self.transfers.view.hide_notice()
            self._firewall_notice = None


def _app_active(self: GuiApp) -> bool:
    """App đang được dùng: một cửa sổ của app (cửa sổ chính hay một hộp) đang active."""
    return ui_transfers.default_app_active()


def _on_message_clicked(self: GuiApp, folder: object) -> None:
    """Bấm bóng thoại khay: `Reveal` thì hiện các file trong thư mục, `Path` thì mở thư mục, không thì
    đưa cửa sổ và các hộp lên trước."""
    import teleport.ui.app as _app

    if self._quitting:
        return
    if isinstance(folder, shell.Reveal):
        shown = shell.show_in_folder(
            folder.files, folder.root, open_url=lambda url: _app.open_url(url), folder=folder.folder
        )
        if shown is False:
            log.warning("không mở được thư mục nhận")
        return
    if isinstance(folder, Path):
        if _app.open_url(QUrl.fromLocalFile(str(folder))) is False:
            log.warning("không mở được thư mục nhận")
        return
    self.window.bring_to_front()
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, QDialog) and widget.isVisible():
            widget.raise_()
            widget.activateWindow()


def _on_open_receive_dir(self: GuiApp, path: object) -> None:
    """“Mở thư mục” ở chân “Lưu vào”: mở thư mục nhận bằng ứng dụng mặc định; lỗi chỉ ghi log."""
    import teleport.ui.app as _app

    if self._quitting or not isinstance(path, Path):
        return
    if _app.open_url(QUrl.fromLocalFile(str(path))) is False:
        log.warning("không mở được thư mục nhận")


def _on_tray_open_receive_dir(self: GuiApp) -> None:
    path = self.receive_dir_controller.receive_dir
    if path is not None:
        self._on_open_receive_dir(path)


def _on_quick_receive_toggled(self: GuiApp, enabled: bool) -> None:
    host = self.host
    if host is None or self._quitting:
        return
    if enabled:
        host.call(lambda n: n.quick_receive.enable(ttl=300.0, one_shot=True))
    else:
        host.call(lambda n: n.quick_receive.disable())


def _on_quick_receive_changed(self: GuiApp, host: NodeHost, status: object) -> None:
    if host is not self.host or self._quitting:
        return
    active = bool(getattr(status, "active", False))
    self.tray.set_quick_receive(active)


def _on_machine_hidden_toggled(self: GuiApp, hidden: bool) -> None:
    host = self.host
    visible = not bool(hidden)
    if host is None or self._quitting:
        return

    def run(node: app_node.Node) -> None:
        node.set_visible(visible)
        host.apply_pairing_policy(node)

    def done(result: object) -> None:
        if host is not self.host or self._quitting:
            return
        if isinstance(result, BaseException):
            log.warning("không đổi được chế độ ẩn từ thẻ máy: %s", type(result).__name__)
            host.call(lambda node: node.visible, functools.partial(self._on_visible_read, host))
            return
        self.window.set_machine_hidden(not visible)
        self.settings.refresh()

    host.call(run, done)


def _choose_receive_dir(self: GuiApp) -> None:
    """“Đổi…” ở chân “Lưu vào”, hay nút của dải thông báo: mở hộp chọn thư mục nhận."""
    if not self._quitting:
        self.receive_dir_controller.choose(self.window)


def _choose_receive_dir_for_offer(self: GuiApp) -> None:
    """“Đổi…” của hộp hỏi nhận file hay bong bóng lời mời: hộp chọn thư mục, cha là cửa sổ chính
    khi đang hiện và không thu nhỏ (không lấy hộp hỏi làm cha: nó có thể bị xóa khi hộp chọn còn mở)."""
    if self._quitting:
        return
    window = self.window
    parent = window if window.isVisible() and not window.isMinimized() else None
    self.receive_dir_controller.choose(parent)


def _on_always_accept_saved(self: GuiApp, _device_id: str) -> None:
    """Đã lưu “Luôn nhận” cho một máy: trang Cài đặt đang mở thì đọc lại cài đặt theo thiết bị."""
    if self.window.current_page is Page.SETTINGS:
        self.settings.refresh()


def _on_receive_dir_state(self: GuiApp) -> None:
    """Thư mục nhận / thư mục hỏng / thư mục đang đổi sang đổi: cập nhật cửa sổ và gửi/nhận."""
    c = self.receive_dir_controller
    self.window.set_receive_dir(c.receive_dir, c.unavailable)
    self.settings.page.set_receive_dir(c.receive_dir, c.unavailable, c.pending)
    self.window.set_receive_dir_pending(c.pending)
    self.transfers.set_receive_dir(c.receive_dir)
    self.transfers.set_receive_dir_pending(c.pending)
    # Cùng điều kiện huy hiệu “Không nhận file” của thẻ máy này (`MainWindow._apply_receive_dir`).
    self.tray.set_receiving_unavailable(c.receive_dir is None and c.unavailable is not None)
    self.tray.set_has_receive_dir(c.receive_dir is not None)
    if c.unavailable is not None or c.receive_dir is None or c.changing:
        return
    self.transfers.show_receive_dir_error(None)  # đã ổn: gỡ lỗi đổi thư mục ở các hộp hỏi
    # Đã ổn: gỡ câu lỗi thư mục nhận ở trang Cài đặt nếu trang còn hiện đúng câu đó.
    settings_notice, self._settings_dir_notice = self._settings_dir_notice, None
    if settings_notice is not None and self.settings.notice_text() == settings_notice:
        self.settings.page.clear_notice()
    notice = self._receive_dir_notice
    if notice is None:
        return
    # Đã ổn: gỡ câu về thư mục nhận mà app đã hiện, nếu dải chưa bị thông báo khác đè.
    self._receive_dir_notice = None
    if self.transfers.view.notice_text() == texts.resolve(notice):
        self.transfers.view.hide_notice()


def _on_receive_dir_failed(self: GuiApp, code: str, text: str) -> None:
    """Đổi thư mục nhận không được: câu ở dải thông báo (thư mục không dùng được → nút chọn lại).

    Đang ở màn lần chạy đầu (chọn thư mục dành riêng) thì câu hiện ngay dưới hàng thư mục."""
    if self._quitting:
        return
    if self.window.view_state is ViewState.WELCOME:
        self.window.first_run.set_dir_error(text)
        return
    # Hộp hỏi giữ nguồn chữ (mã + thư mục) để đổi ngôn ngữ thì dịch lại câu lỗi.
    path = self.receive_dir_controller.failed_path
    self.transfers.show_receive_dir_error(functools.partial(receive_dir.change_error_text, code, path))
    if code in (ChangeError.UNAVAILABLE, ChangeError.RESERVED):
        self.transfers.view.show_notice(text, receive_dir.choose_other_text(), self._choose_receive_dir)
    else:
        self.transfers.view.show_notice(text)
    self._receive_dir_notice = text
    if self.window.current_page is Page.SETTINGS:  # người dùng bấm “Đổi…” ở trang Cài đặt
        action = None
        if code in (ChangeError.UNAVAILABLE, ChangeError.RESERVED):
            action = (receive_dir.choose_other_text(), self._choose_receive_dir)
        self.settings.show_notice(InfoLevel.ERROR, text, action=action)
        self._settings_dir_notice = text


def _show_receive_dir_unavailable(self: GuiApp, path: Path) -> None:
    """Lúc `started`, thư mục nhận đã lưu không mở được: thanh chân cửa sổ đã cảnh báo, chỉ thêm bóng
    thoại khay khi cửa sổ đang ẩn."""
    if self._quitting:
        return
    if not self.window.isVisible():
        self.tray.show_message(receive_dir.unavailable_tray_text(), critical=True)


def _show_first_run(self: GuiApp, choice: FirstRunChoice | None = None, dir_error: TextSource = "") -> None:
    """Màn lần chạy đầu với giá trị gợi ý tính lại (docstring module); `choice`: lựa chọn trước."""
    config_dir = self._config_dir
    switch, hint = _first_run_autostart(config_dir)
    self.window.show_welcome(
        suggested_device_name(config_dir),
        _suggested_receive_dir(config_dir),
        autostart=switch,
        autostart_hint=hint,
        choice=choice,
        dir_error=dir_error,
    )


def _on_start_requested(self: GuiApp, choice: object) -> None:
    """“Bắt đầu” hợp lệ ở màn lần chạy đầu: người dùng đồng ý chạy Teleport với lựa chọn này."""
    if not isinstance(choice, FirstRunChoice) or self._quitting:
        return
    if self.window.view_state is ViewState.WELCOME:
        self._first_run = choice
        self.start_node()


def _choose_first_run_dir(self: GuiApp) -> None:
    """“Đổi…” ở màn lần chạy đầu: hộp chọn thư mục khi chưa có node."""
    if self._quitting or self.window.view_state is not ViewState.WELCOME:
        return
    self.receive_dir_controller.choose_initial(
        self.window, self.window.first_run.receive_dir, self._config_dir
    )


def _on_first_run_dir_selected(self: GuiApp, path: object) -> None:
    if isinstance(path, Path) and self.window.view_state is ViewState.WELCOME and not self._quitting:
        self.window.first_run.set_receive_dir(path)


def _apply_first_run_autostart(self: GuiApp, enabled: bool) -> bool:
    """Áp lựa chọn tự khởi động của lần chạy đầu (thread Qt); True khi **bật** không được.

    Lỗi chỉ ghi tên loại lỗi (mvp N9) và không chặn gì: node đã chạy."""
    config_dir = self._config_dir
    try:
        current = autostart.state(config_dir)
    except Exception as e:  # `autostart` đã ghi WARNING
        log.debug(
            "không đọc được trạng thái khởi động cùng %s: %s",
            autostart.os_display_name(),
            type(e).__name__,
        )
        current = autostart.AutostartState.OFF
    if enabled:
        if current is autostart.AutostartState.ON:
            return False
        try:
            autostart.enable(config_dir)
        except Exception as e:
            log.warning(
                "không bật được khởi động cùng %s: %s",
                autostart.os_display_name(),
                type(e).__name__,
            )
            return True
        return False
    if current is autostart.AutostartState.ON:
        try:
            autostart.disable(config_dir)
        except Exception as e:
            log.warning(
                "không tắt được khởi động cùng %s: %s",
                autostart.os_display_name(),
                type(e).__name__,
            )
    return False


def _show_autostart_failed(self: GuiApp) -> None:
    if self._quitting:
        return
    self.transfers.view.show_notice(
        first_run.autostart_failed_text(),
        first_run.open_settings_text(),
        self._open_settings_page,
    )


def _open_settings_page(self: GuiApp) -> None:
    self.window.open_page(Page.SETTINGS)


def _open_clipboard_settings(self: GuiApp, device_id: str) -> None:
    """“Mở Cài đặt” của gợi ý khi dán không phải file: mục Thiết bị tin cậy, ô “Đồng bộ clipboard”."""
    if self.window.open_page(Page.SETTINGS):
        self.settings.page.show_section(Section.DEVICES, device_id, focus="clipboard")


def _open_device_settings(self: GuiApp, device_id: str) -> None:
    """Mở trang Cài đặt ngay tới hàng thiết bị tin cậy `device_id`."""
    if self.window.open_page(Page.SETTINGS):
        self.settings.page.show_section(Section.DEVICES, device_id)


def _on_device_settings_synced(self: GuiApp, devices: object) -> None:
    if not isinstance(devices, dict):
        return
    pinned_map: dict[str, bool] = {}
    nickname_map: dict[str, str | None] = {}
    for device_id, setting in devices.items():
        if isinstance(device_id, str) and isinstance(setting, DeviceSettings):
            pinned_map[device_id] = setting.pinned
            nickname_map[device_id] = setting.nickname
            self.transfers.view.set_device_quick_state(
                device_id,
                clipboard=setting.clipboard,
                auto_accept=not setting.ask_before_receive,
                receive_dir=setting.receive_dir,
            )
    self.window.conversations.model.set_device_meta(pinned=pinned_map, nicknames=nickname_map)


def _on_header_clipboard_toggled(self: GuiApp, device_id: str, enabled: bool) -> None:
    host = self.host
    if host is None or self._quitting:
        self.settings.refresh()
        return
    host.call(
        lambda node: node.set_clipboard(device_id, bool(enabled)),
        functools.partial(self._on_header_setting_done, host),
    )


def _on_header_auto_accept_toggled(self: GuiApp, device_id: str, enabled: bool) -> None:
    host = self.host
    if host is None or self._quitting:
        self.settings.refresh()
        return
    host.call(
        lambda node: node.set_ask_before_receive(device_id, not bool(enabled)),
        functools.partial(self._on_header_setting_done, host),
    )


def _on_device_pin_toggled(self: GuiApp, device_id: str, pinned: bool) -> None:
    host = self.host
    if host is None or self._quitting:
        self.settings.refresh()
        return
    host.call(
        lambda node: node.set_device_pinned(device_id, bool(pinned)),
        functools.partial(self._on_header_setting_done, host),
    )


def _on_device_nickname_requested(self: GuiApp, device_id: str) -> None:
    host = self.host
    if host is None or self._quitting:
        return
    t = QCoreApplication.translate
    view = self.window.devices.device(device_id)
    original = texts.peer_label(None if view is None else view.name, device_id)
    current_nick = self.window.conversations.model.nickname(device_id) or ""
    dialog = QInputDialog(self.window)
    dialog.setWindowTitle(t("GuiApp", "Đặt biệt danh"))
    dialog.setLabelText(
        texts.fill(
            t("GuiApp", "Biệt danh cục bộ cho {name} (để trống để dùng tên gốc):"),
            name=original,
        )
    )
    dialog.setTextValue(current_nick)
    dialog.setOkButtonText(t("GuiApp", "Lưu"))
    dialog.setCancelButtonText(t("GuiApp", "Hủy"))

    def _done(code: int) -> None:
        val = dialog.textValue()
        dialog.deleteLater()
        if code != QInputDialog.DialogCode.Accepted or self._quitting or self.host is not host:
            return
        host.call(
            lambda node: node.set_device_nickname(device_id, val),
            functools.partial(self._on_header_setting_done, host),
        )

    dialog.finished.connect(_done)
    dialog.open()


def _on_header_receive_dir_changed(self: GuiApp, device_id: str, path: object) -> None:
    host = self.host
    if host is None or self._quitting:
        self.settings.refresh()
        return
    target = str(path) if isinstance(path, str) and path else None
    host.call(
        lambda node: node.set_device_receive_dir(device_id, target),
        functools.partial(self._on_header_setting_done, host),
    )


def _on_header_setting_done(self: GuiApp, host: NodeHost, result: object) -> None:
    if host is not self.host or self._quitting:
        return
    if isinstance(result, BaseException):
        log.warning("không lưu được cài đặt nhanh của thiết bị: %s", type(result).__name__)
        self.transfers.view.show_notice(
            lambda: QCoreApplication.translate("GuiApp", "Không lưu được cài đặt cho thiết bị này."),
            level=InfoLevel.WARNING,
        )
    self.settings.refresh()


def _on_header_connect_ip(self: GuiApp, _device_id: str) -> None:
    self.transfers.diagnose.open_connect_dialog()


def _on_header_retry_connect(self: GuiApp, _device_id: str) -> None:
    self.transfers.diagnose.retry_current()


def _on_header_clear_history(self: GuiApp, device_id: str) -> None:
    if self._quitting or self.host is None:
        return
    old_box = getattr(self, "_clear_device_history_box", None)
    if isinstance(old_box, QMessageBox):
        old_box.close()
        old_box.deleteLater()
        self._clear_device_history_box = None
    t = QCoreApplication.translate
    win = getattr(self, "window", None)
    view_widget = self.transfers.view if isinstance(self.transfers.view, QWidget) else None
    parent: QWidget | None = win if isinstance(win, QWidget) else view_widget
    box = QMessageBox(parent)
    box.setObjectName("clearDeviceHistoryBox")
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.setWindowTitle(t("GuiApp", "Xóa lịch sử"))
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(
        texts.fill(
            t("GuiApp", "Xóa lịch sử truyền với {name}? Các file đã lưu vẫn giữ nguyên."),
            name=self._peer_label(device_id),
        )
    )
    accept = box.addButton(t("GuiApp", "Xác nhận xóa"), QMessageBox.ButtonRole.DestructiveRole)
    cancel = box.addButton(t("GuiApp", "Hủy"), QMessageBox.ButtonRole.RejectRole)
    style_confirm_box(box, parent, action_button=accept, danger=True)
    motion.fade_in_on_show(box)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)

    def _finished(_result: int) -> None:
        if getattr(self, "_clear_device_history_box", None) is box:
            self._clear_device_history_box = None
        clicked = box.clickedButton()
        box.deleteLater()
        if clicked is accept and not self._quitting:
            self._clear_device_history_now(device_id)

    box.finished.connect(_finished)
    self._clear_device_history_box = box
    box.open()


def _clear_device_history_now(self: GuiApp, device_id: str) -> None:
    host = self.host
    if host is None or self._quitting:
        return

    def _clear(node: app_node.Node) -> None:
        node.transfers.clear_history(device_id)
        node.clear_chat_history(device_id)

    host.call(
        _clear,
        functools.partial(self._on_clear_device_history_done, host, device_id),
    )


def _on_clear_device_history_done(self: GuiApp, host: NodeHost, device_id: str, result: object) -> None:
    if host is not self.host or self._quitting:
        return
    t = QCoreApplication.translate
    if isinstance(result, BaseException):
        log.warning("không xóa được lịch sử với thiết bị: %s", type(result).__name__)
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Không xóa được lịch sử lúc này."),
            level=InfoLevel.ERROR,
        )
        return
    clear_fn = getattr(self.transfers, "clear_history_view", None)
    if callable(clear_fn):
        clear_fn(device_id)
    else:
        self.transfers.view.invalidate_history(device_id, include_finished_session=True)
    self.transfers.view.show_notice(
        lambda: texts.fill(
            t("GuiApp", "Đã xóa lịch sử truyền với {name}."),
            name=self._peer_label(device_id),
        ),
        level=InfoLevel.SUCCESS,
    )


def _on_export_receipt(self: GuiApp, key: object) -> None:
    host = self.host
    if host is None or self._quitting or not host.running or not isinstance(key, TransferKey):
        return
    host.call(
        lambda node: node.receipt_path(key.transfer_id, key.direction),
        functools.partial(self._on_receipt_checked, host, key),
    )


def _on_receipt_checked(self: GuiApp, host: NodeHost, key: TransferKey, result: object) -> None:
    if host is not self.host or self._quitting:
        return
    t = QCoreApplication.translate
    if isinstance(result, BaseException) or not isinstance(result, Path):
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Lượt này chưa có biên lai ký số để xuất."),
            level=InfoLevel.INFO,
        )
        return
    old, self._receipt_dialog = self._receipt_dialog, None
    if old is not None:
        old.close()
        old.deleteLater()
    dialog = ui_transfers.file_dialog_factory(self.window)
    dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
    dialog.setFileMode(QFileDialog.FileMode.AnyFile)
    dialog.setDefaultSuffix("teleport-receipt.json")
    dialog.selectFile(f"{key.transfer_id[:8]}.teleport-receipt.json")
    dialog.setWindowTitle(t("GuiApp", "Xuất biên lai truyền file"))
    dialog.setNameFilter(t("GuiApp", "Biên lai Teleport (*.teleport-receipt.json);;Tất cả (*.*)"))
    dialog.fileSelected.connect(
        lambda dest, k=key, h=host: self._export_receipt_to(h, k, Path(dest)) if dest else None
    )
    dialog.finished.connect(lambda _r, d=dialog: self._on_receipt_dialog_finished(d))
    self._receipt_dialog = dialog
    dialog.open()


def _export_receipt_to(self: GuiApp, host: NodeHost, key: TransferKey, dest: Path) -> None:
    if host is not self.host or self._quitting:
        return
    host.call(
        lambda node: node.export_receipt(key.transfer_id, key.direction, dest),
        functools.partial(self._on_receipt_exported, host),
    )


def _on_receipt_exported(self: GuiApp, host: NodeHost, result: object) -> None:
    if host is not self.host or self._quitting:
        return
    t = QCoreApplication.translate
    if isinstance(result, BaseException):
        log.warning("xuất biên lai thất bại: %s", type(result).__name__)
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Không xuất được biên lai truyền file."),
            level=InfoLevel.ERROR,
        )
        return
    self.transfers.view.show_notice(
        lambda: t("GuiApp", "Đã lưu biên lai truyền file."),
        level=InfoLevel.SUCCESS,
    )


def _on_receipt_dialog_finished(self: GuiApp, dialog: QFileDialog) -> None:
    if self._receipt_dialog is dialog:
        self._receipt_dialog = None
    dialog.deleteLater()


def _on_send_clipboard_image(self: GuiApp, device_id: str) -> None:
    if self._quitting:
        return
    t = QCoreApplication.translate
    clipboard = QApplication.clipboard()
    image = None if clipboard is None else clipboard.image()
    if image is None or image.isNull():
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Clipboard hiện không có ảnh để gửi."),
            level=InfoLevel.INFO,
        )
        return
    tmp_dir = self._config_dir / "tmp_clips"
    try:
        tmp_dir.mkdir(parents=True, exist_ok=True)
        png_path = tmp_dir / f"screenshot-{int(time.time() * 1000)}.png"
        ok = image.save(os.fspath(png_path), "PNG")  # type: ignore[call-overload]
    except OSError:
        ok = False
        png_path = tmp_dir / "screenshot.png"
    if not ok or not png_path.is_file():
        self.transfers.view.show_notice(
            lambda: t("GuiApp", "Không lưu được ảnh từ clipboard để gửi."),
            level=InfoLevel.WARNING,
        )
        return
    self._temp_clip_files.append(png_path)
    self.transfers.request_send(device_id, [png_path])


def _cleanup_ui_wave1(self: GuiApp) -> None:
    from teleport.ui.chat import cleanup_clipboard_images

    dialog, self._receipt_dialog = self._receipt_dialog, None
    if dialog is not None:
        dialog.close()
        dialog.deleteLater()
    cleanup_clipboard_images()
    files, self._temp_clip_files = self._temp_clip_files, []
    for path in files:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        (self._config_dir / "tmp_clips").rmdir()


def _open_web_guest(self: GuiApp, initial_paths: Sequence[Path] = ()) -> None:
    """Mở trang Chế độ khách qua Web QR không chặn để chuyển tệp với điện thoại."""
    if self._quitting or self.host is None or not self.host.running:
        return
    self.window.bring_to_front()
    self.window.open_page(Page.WEB_GUEST)
    self.web_guest_page.ensure_started(initial_paths)


def _on_quick_pair_requested(self: GuiApp, view: object) -> None:
    if not self._quitting and isinstance(view, DeviceView):
        self.pairing.pair_device(view)


def _on_empty_drop_files(self: GuiApp, paths: object) -> None:
    if self._quitting or not isinstance(paths, list):
        return
    valid = [p for p in paths if isinstance(p, Path)]
    if valid:
        self._open_web_guest(valid)


def _on_onboarding_dismissed(self: GuiApp) -> None:
    host = self.host
    if host is None or not host.running or self._quitting:
        return
    host.call(lambda node: node.set_ui_preferences(onboarding_dismissed=True))


def _on_first_run_marked(self: GuiApp, result: object) -> None:
    if self._quitting:
        return
    if isinstance(result, BaseException):
        log.warning("không ghi được đánh dấu lần chạy đầu: %s", type(result).__name__)


def _setup_done(self: GuiApp) -> bool:
    try:
        return (self._config_dir / CERT_FILE).is_file()
    except OSError:
        return False
