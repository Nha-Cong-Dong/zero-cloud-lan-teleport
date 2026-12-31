"""Dịch nhãn, đồng bộ danh sách thiết bị, thứ tự Tab và tô lại giao diện cho `SettingsPage`."""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, QLocale, Qt
from PySide6.QtWidgets import QApplication, QWidget

import teleport
from teleport.app import autostart
from teleport.ui import i18n, icons, shortcuts, texts, theme
from teleport.ui.send import printable
from teleport.ui.settings_widgets import (
    _NAV_ICON,
    NAV_SECTIONS,
    SECTION_ICONS,
    Section,
    TrustedDeviceRow,
    UpdateUiState,
    _repolish,
    autostart_state_hint,
    hidden_text,
    page_title,
    section_title,
    trusted_devices,
)
from teleport.ui.widgets import safe_tooltip

if TYPE_CHECKING:
    from teleport.ui.settings import SettingsPage


def _update_retention_suffix(self: SettingsPage) -> None:
    """Chữ đơn vị quanh số của ô ngày theo giá trị đang có (English “1 day” / “2 days”): dịch câu
    đếm “%n ngày” rồi tách phần trước/sau số làm tiền tố/hậu tố của ô."""
    value = self.retention_spin.value()
    full = QCoreApplication.translate("Settings", "%n ngày", "đơn vị của ô số ngày", value)
    before, found, after = full.partition(str(value))
    self.retention_spin.setPrefix(before if found else "")
    self.retention_spin.setSuffix(after if found else "")


def retranslate(self: SettingsPage) -> None:
    t = QCoreApplication.translate
    title = page_title()
    self.header.set_title(title)
    self.setAccessibleName(title)
    self.nav.setAccessibleName(t("Settings", "Các mục cài đặt"))
    for index, section in enumerate(NAV_SECTIONS):
        item = self.nav.item(index)
        if item is not None:
            item.setText(section_title(section))
        self._section_titles[section].setText(section_title(section))
        self._section_widgets[section].setAccessibleName(section_title(section))

    self.name_row.set_text(t("Settings", "Tên máy"), self.hint_for_name())
    self.name_edit.setPlaceholderText(t("Settings", "Tên máy"))
    if self._name_error is not None:
        self.set_name_error(self._name_error)
    self.receive_row.set_text(t("Settings", "Thư mục nhận"))
    self.open_dir_button.setText(t("Settings", "Mở"))
    self.open_dir_button.setAccessibleName(t("Settings", "Mở thư mục nhận"))
    self.change_dir_button.setText(t("Settings", "Đổi…"))
    self.change_dir_button.setAccessibleName(t("Settings", "Đổi thư mục nhận"))
    self.create_subfolder_row.set_text(
        t("Settings", "Tạo thư mục con cho mỗi lần nhận"),
        t("Settings", "Tự động gom file vào thư mục riêng theo tên máy gửi và thời gian nhận."),
    )
    os_name = autostart.os_display_name()
    self.autostart_row.set_text(
        texts.fill(t("Settings", "Khởi động cùng {os}"), os=os_name),
        texts.fill(
            t("Settings", "Teleport chạy ở khay hệ thống khi bạn đăng nhập {os}, sẵn sàng nhận file."),
            os=os_name,
        ),
    )
    self.visible_row.set_text(
        t("Settings", "Cho máy chưa ghép đôi thấy máy này"),
        t(
            "Settings",
            "Máy đã ghép đôi tự kết nối được khi ít nhất một trong hai máy đang hiện, "
            "hoặc khi hai máy đã từng kết nối và địa chỉ không đổi.",
        ),
    )
    self.stealth_row.set_text(
        t("Settings", "Chế độ ẩn hoàn toàn trong mạng"),
        t(
            "Settings",
            "Tắt phát tín hiệu tự tìm máy trong mạng nội bộ. Máy đã ghép đôi vẫn kết nối được "
            "khi biết địa chỉ.",
        ),
    )
    self.history_row.set_text(
        t("Settings", "Lịch sử truyền file"),
        t(
            "Settings",
            "Teleport chỉ lưu tên file, cỡ và kết quả của các lượt truyền trên máy này, không lưu nội dung.",
        ),
    )
    self.clear_history_button.setText(t("Settings", "Xóa toàn bộ lịch sử…"))
    intro = t(
        "Settings",
        "Bật “Tự động nhận file” để không cần xác nhận mỗi lần gửi từ máy đó. "
        "Clipboard chỉ đồng bộ khi cả hai máy cùng bật.",
    )
    self.devices_intro.setText(intro)
    self.clipboard_limit_hint.setText(
        t(
            "Settings",
            "Trên môi trường hiển thị hiện tại, máy chỉ tự gửi nội dung vừa sao chép "
            "khi cửa sổ ZCL Teleport đang mở hoặc vừa được bấm chọn.",
        )
    )
    self.device_list.setAccessibleName(section_title(Section.DEVICES))
    empty_action = t("Settings", "Tìm máy mới")
    self.devices_empty.set_content(
        "shield_checkmark",
        t("Settings", "Chưa ghép đôi với máy nào"),
        t("Settings", "Ghép đôi để gửi file qua lại với máy khác trong mạng."),
        action=empty_action,
    )
    self.devices_empty.action_button.setAccessibleName(empty_action)
    self.rate_row.set_text(
        t("Settings", "Giới hạn tốc độ gửi"), t("Settings", "Áp dụng cho mọi lượt gửi từ máy này.")
    )
    self.rate_checkbox.retranslate()
    self.rate_checkbox.setAccessibleName(t("Settings", "Giới hạn tốc độ gửi"))
    self.rate_spin.setSuffix(t("Settings", " MB/s"))
    self.rate_spin.setAccessibleName(t("Settings", "Tốc độ gửi tối đa (MB/s)"))
    retention_hint = t(
        "Settings",
        "Phần nhận dở không còn lượt nào chờ nối lại sẽ tự xóa sau số ngày này.",
    )
    self.retention_row.set_text(t("Settings", "Dọn phần nhận dở sau"), retention_hint)
    self._update_retention_suffix()
    self.delta_row.set_text(
        t("Settings", "Truyền thông minh phần thay đổi (Delta)"),
        t(
            "Settings",
            "Chỉ gửi phần dữ liệu thay đổi khi máy nhận đã có file tương tự.",
        ),
    )
    self.adv_transfer_heading.setText(t("Settings", "TRUYỀN FILE & RIÊNG TƯ MẠNG"))
    self.adv_automation_heading.setText(t("Settings", "TỰ ĐỘNG HÓA"))
    self.adv_diag_heading.setText(t("Settings", "CHẨN ĐOÁN & ỨNG DỤNG"))
    self.delta_switch.setAccessibleName(t("Settings", "Truyền thông minh phần thay đổi (Delta)"))
    self.add_routing_button.setText(t("Settings", "Thêm quy tắc…"))
    self.add_routing_button.setAccessibleName(t("Settings", "Thêm quy tắc phân loại thư mục nhận"))
    self.add_watch_button.setText(t("Settings", "Thêm cổng đẩy…"))
    self.add_watch_button.setAccessibleName(t("Settings", "Thêm cổng đẩy thư mục tự động"))
    # Dấu thập phân của ô tốc độ theo ngôn ngữ giao diện (“2,5” / “2.5”), không theo hệ điều hành.
    self.rate_spin.setLocale(QLocale(i18n.current_language()))
    self.export_row.set_text(
        t("Settings", "Xuất nhật ký lỗi"),
        t(
            "Settings",
            "Gói nhật ký lỗi thành file zip để gửi kèm khi cần hỗ trợ "
            "(không chứa nội dung file hay clipboard).",
        ),
    )
    self._update_export_text()
    self.issues_row.set_text(
        t("Settings", "Góp ý và báo lỗi"),
        t(
            "Settings",
            "Mở trang GitHub Issues trên trình duyệt để gửi góp ý hoặc báo lỗi "
            "(có thể đính kèm file nhật ký đã xuất ở trên).",
        ),
    )
    self.issues_button.setText(t("Settings", "Mở trang báo lỗi…"))
    self.issues_button.setAccessibleName(t("Settings", "Góp ý và báo lỗi"))
    self.version_row.set_text(
        t("Settings", "Phiên bản"),
        texts.fill(
            t("Settings", "ZCL Teleport {version}"),
            version=teleport.__version__,
        ),
    )
    self.license_label.setText(t("Settings", "Phần mềm tự do theo GNU GPL phiên bản 3."))
    self.notices_button.setText(t("Settings", "Thông báo bên thứ ba"))
    self.notices_button.setAccessibleName(t("Settings", "Thông báo bên thứ ba"))
    self._update_update_ui()
    self.verify_receipt_row.set_text(
        t("Settings", "Biên lai truyền file"),
        t("Settings", "Xác minh chữ ký số và tính toàn vẹn của file biên lai đã lưu."),
    )
    self.verify_receipt_button.setText(t("Settings", "Kiểm tra biên lai…"))
    self.verify_receipt_button.setAccessibleName(t("Settings", "Kiểm tra biên lai"))
    self.shortcuts_toggle_button.setText(t("Settings", "Xem phím tắt"))
    self.shortcuts_toggle_button.setAccessibleName(t("Settings", "Xem bảng phím tắt"))
    self._update_shortcuts_table()
    self._update_visibility_texts()
    self._update_autostart()
    self._update_receive_dir()
    self._rebuild_pending_receives()
    self._rebuild_routing_rules()
    self._rebuild_watch_portals()
    self._update_tab_order()
    for row in self._rows.values():
        row.retranslate()


def _update_update_ui(self: SettingsPage) -> None:
    t = QCoreApplication.translate
    hint = t("Settings", "Chỉ kiểm tra khi bạn bấm nút. Ứng dụng không tự kết nối mạng.")
    self.update_row.set_text(t("Settings", "Cập nhật"), hint)

    state = self._update_state
    info = self._update_info
    progress = self._update_progress
    tone = "muted"
    status_text = ""

    self.check_update_button.setAccessibleName(t("Settings", "Kiểm tra cập nhật"))
    self.check_update_button.setAccessibleDescription(hint)
    self.download_update_button.setAccessibleName(t("Settings", "Tải bản cập nhật"))
    self.download_update_button.setAccessibleDescription(hint)

    self.check_update_button.setText(t("Settings", "Kiểm tra"))
    self.download_update_button.setVisible(False)
    self.cancel_update_button.setVisible(False)
    self.cancel_update_button.setText(t("Settings", "Hủy tải"))
    self.open_release_button.setVisible(False)
    self.open_release_button.setText(t("Settings", "Xem chi tiết"))
    if state is UpdateUiState.CHECKING:
        self.check_update_button.setEnabled(False)
        self.check_update_button.setText(t("Settings", "Đang kiểm tra…"))
    elif state is UpdateUiState.DOWNLOADING:
        self.check_update_button.setEnabled(False)
        self.check_update_button.setText(t("Settings", "Kiểm tra lại"))
        self.download_update_button.setVisible(True)
        self.download_update_button.setEnabled(False)
        self.download_update_button.setText(t("Settings", "Đang tải…"))
        self.cancel_update_button.setVisible(True)
        self.cancel_update_button.setEnabled(True)
        if progress is not None and progress[1] > 0:
            status_text = texts.fill(
                t("Settings", "Đang tải bản cập nhật ({done} / {total})…"),
                done=texts.format_size(progress[0]),
                total=texts.format_size(progress[1]),
            )
        else:
            status_text = t("Settings", "Đang tải bản cập nhật…")
    elif state is UpdateUiState.UP_TO_DATE:
        self.check_update_button.setEnabled(True)
        self.check_update_button.setText(t("Settings", "Kiểm tra lại"))
        status_text = t("Settings", "Bạn đang dùng phiên bản mới nhất.")
    elif state is UpdateUiState.AVAILABLE:
        self.check_update_button.setEnabled(True)
        self.check_update_button.setText(t("Settings", "Kiểm tra lại"))
        self.download_update_button.setVisible(True)
        self.download_update_button.setEnabled(True)
        self.download_update_button.setText(t("Settings", "Tải về"))
        self.open_release_button.setVisible(bool(info is not None and info.release_url))
        status_text = (
            texts.fill(t("Settings", "Đã có bản {version}."), version=info.version)
            if info is not None
            else t("Settings", "Đã có bản cập nhật mới.")
        )
    elif state is UpdateUiState.READY:
        self.check_update_button.setEnabled(True)
        self.check_update_button.setText(t("Settings", "Kiểm tra lại"))
        self.download_update_button.setVisible(True)
        self.download_update_button.setEnabled(True)
        self.download_update_button.setText(t("Settings", "Cài đặt ngay"))
        self.open_release_button.setVisible(bool(info is not None and info.release_url))
        status_text = t("Settings", "Đã tải xong bộ cài cập nhật.")
    elif state is UpdateUiState.ERROR:
        self.check_update_button.setEnabled(True)
        self.check_update_button.setText(t("Settings", "Thử lại"))
        self.open_release_button.setVisible(bool(info is not None and info.release_url))
        status_text = t("Settings", "Không thể kiểm tra hoặc tải bản cập nhật. Hãy thử lại sau.")
        tone = "warning"
    else:
        self.check_update_button.setEnabled(True)
        self.check_update_button.setText(t("Settings", "Kiểm tra"))

    self.update_status_label.setText(status_text)
    self.update_status_label.setVisible(bool(status_text))
    notes_text = ""
    if state in (UpdateUiState.AVAILABLE, UpdateUiState.READY) and info is not None and info.release_notes:
        raw_notes = " ".join(info.release_notes.split())
        notes_text = raw_notes[:240].rstrip() + ("…" if len(raw_notes) > 240 else "")
    self.update_notes_label.setText(notes_text)
    self.update_notes_label.setVisible(bool(notes_text))
    if self.update_status_label.property(theme.TONE_PROPERTY) != tone:
        self.update_status_label.setProperty(theme.TONE_PROPERTY, tone)
        _repolish(self.update_status_label)


def _update_visibility_texts(self: SettingsPage) -> None:
    self.name_row.set_text(QCoreApplication.translate("Settings", "Tên máy"), self.hint_for_name())
    if self._name_error is not None:
        self.set_name_error(self._name_error)
    hidden = hidden_text()
    self.hidden_label.setText(hidden)
    self.hidden_label.setVisible(not self._visible)
    base = QCoreApplication.translate(
        "Settings",
        "Máy đã ghép đôi tự kết nối được khi ít nhất một trong hai máy đang hiện, "
        "hoặc khi hai máy đã từng kết nối và địa chỉ không đổi.",
    )
    self.visible_switch.setAccessibleDescription(base if self._visible else f"{base} {hidden}")


def _update_autostart(self: SettingsPage) -> None:
    state = self._autostart
    try:
        supported = autostart.supported()
    except Exception:
        supported = False
    shown = supported and state is not autostart.AutostartState.UNSUPPORTED
    self.autostart_row.setVisible(shown)
    extra = autostart_state_hint(state)
    self.autostart_state_label.setText(extra)
    self.autostart_state_label.setVisible(bool(extra))
    base = QCoreApplication.translate(
        "Settings", "Teleport chạy ở khay hệ thống khi bạn đăng nhập Windows, sẵn sàng nhận file."
    )
    self.autostart_switch.setAccessibleDescription(f"{base} {extra}" if extra else base)


def _update_receive_dir(self: SettingsPage) -> None:
    t = QCoreApplication.translate
    label = self.receive_dir_label
    tone = "muted"
    if self._pending is not None:
        text = texts.fill(t("Settings", "Đang đổi sang {path}…"), path=printable(str(self._pending)))
    elif self._receive_dir is not None:
        text = printable(str(self._receive_dir))
    elif self._unavailable is not None:
        text = texts.fill(
            t("Settings", "Không nhận file: không mở được {path}"), path=printable(str(self._unavailable))
        )
        tone = "warning"
    else:
        text = ""
    label.set_full_text(text)
    label.setToolTip(safe_tooltip(text) if text else "")
    label.setAccessibleName(t("Settings", "Thư mục nhận"))
    label.setAccessibleDescription(text)
    label.setVisible(bool(text))
    if label.property(theme.TONE_PROPERTY) != tone:
        label.setProperty(theme.TONE_PROPERTY, tone)
        _repolish(label)
    self.open_dir_button.setVisible(self._receive_dir is not None)
    self.open_dir_button.setAccessibleDescription(text)
    self.change_dir_button.setAccessibleDescription(text)


def _update_shortcuts_table(self: SettingsPage) -> None:
    t = QCoreApplication.translate
    label = t("Settings", "Phím tắt")
    hint = t("Settings", "Dùng Teleport không cần chuột. Danh sách chỉ để xem, không đổi được phím.")
    self.shortcuts_row.set_text(label, hint)
    table = self.shortcuts_table
    table.setAccessibleName(label)
    table.setAccessibleDescription(hint)
    table.set_rows(shortcuts.table_rows(), (t("Settings", "Thao tác"), t("Settings", "Phím")))


def _update_export_text(self: SettingsPage) -> None:
    t = QCoreApplication.translate
    text = t("Settings", "Đang xuất…") if self._export_running else t("Settings", "Xuất log…")
    self.export_button.setText(text)
    self.export_button.setAccessibleName(t("Settings", "Xuất log"))


# ---- Bên trong: thiết bị -------------------------------------------------------------------


def _sync_devices(self: SettingsPage) -> None:
    if "_rows" not in self.__dict__:  # đang hủy
        return
    views = trusted_devices(self.model.devices())
    new_order = [v.device_id for v in views]
    focus = QApplication.focusWidget()
    focused_id = next(
        (i for i, row in self._rows.items() if focus is not None and row.isAncestorOf(focus)), None
    )
    removed = [i for i in self._order if i not in new_order]
    move_focus = focused_id is not None and focused_id in removed
    target_id: str | None = None  # hàng nhận tiêu điểm; None (khi `move_focus`) = nút màn rỗng
    if focused_id is not None and move_focus:
        old = self._order
        position = old.index(focused_id)
        after = [i for i in old[position + 1 :] if i in new_order]
        before = [i for i in old[:position] if i in new_order]
        target_id = after[0] if after else (before[-1] if before else None)
    for device_id in removed:
        row = self._rows.pop(device_id)
        self._device_layout.removeWidget(row)
        row.hide()
        row.deleteLater()
    for view in views:
        existing = self._rows.get(view.device_id)
        if existing is None:
            created = TrustedDeviceRow(view, self.device_list)
            created.ask_toggled.connect(self.ask_toggled)
            created.clipboard_toggled.connect(self.clipboard_toggled)
            created.unpair_requested.connect(self.unpair_requested)
            created.set_ask(self._ask_of(view.device_id))
            created.set_clipboard(self._clipboard_of(view.device_id))
            created.set_receive_dir(self._receive_dir_of(view.device_id))
            self._rows[view.device_id] = created
        elif existing.view != view:
            existing.set_view(view)
    for index, device_id in enumerate(new_order):
        row = self._rows[device_id]
        if self._device_layout.indexOf(row) != index:
            self._device_layout.removeWidget(row)
            self._device_layout.insertWidget(index, row)
        row.show()
    self._order = new_order
    empty = not new_order
    self.device_list.setVisible(not empty)
    self.devices_intro.setVisible(not empty)
    self.clipboard_limit_hint.setVisible(self._clipboard_background_limited and not empty)
    self.devices_empty.setVisible(empty)
    self._update_tab_order()
    if move_focus:
        widget: QWidget = (
            self._rows[target_id].ask_checkbox if target_id is not None else self.devices_empty.focus_target()
        )
        widget.setFocus(Qt.FocusReason.OtherFocusReason)


# ---- Bên trong: thứ tự Tab -----------------------------------------------------------------


def _update_tab_order(self: SettingsPage) -> None:
    bar = self.info_bar
    chain: list[QWidget] = [
        self.header.back_button,
        self.nav,
        bar.title_label,
        bar.text_label,
        bar.action_button,
        bar.close_button,
        self.name_edit,
        self.open_dir_button,
        self.change_dir_button,
        self.create_subfolder_switch,
        self.autostart_switch,
        *self.appearance.focus_widgets(),
        self.visible_switch,
        self.stealth_switch,
        self.clear_history_button,
    ]
    for row in self.device_rows():
        chain.extend(row.focus_widgets())
    chain += [
        self.devices_empty.action_button,
        self.rate_checkbox,
        self.rate_spin,
        self.retention_spin,
        self.cancel_all_pending_button,
        *self._pending_cancel_buttons,
        self.delta_switch,
        self.add_routing_button,
        *self._routing_controls,
        self.watch_pause_button,
        self.add_watch_button,
        *self._watch_controls,
        self.verify_receipt_button,
        self.export_button,
        self.issues_button,
        self.shortcuts_toggle_button,
        self.shortcuts_table,
        self.notices_button,
        self.check_update_button,
        self.download_update_button,
    ]
    for first, second in itertools.pairwise(chain):
        QWidget.setTabOrder(first, second)


def _restyle(self: SettingsPage) -> None:
    """Màu của cột mục và icon theo token (đổi lại khi đổi sáng/tối)."""
    t = theme.tokens_for(self)
    dark = theme.is_dark_palette(QApplication.palette())
    ring = theme.focus_ring_color(dark).name()
    self.nav.setStyleSheet(
        f"QListWidget#settingsNav {{ background: {t.sidebar.name()}; border: none;"
        f" border-right: 1px solid {t.border.name()}; padding: 12px 10px; outline: 0; }}"
        f" QListWidget#settingsNav::item {{ color: {t.text.name()};"
        f" border-radius: {theme.RADIUS_CARD}px;"
        # Lề trái thêm 2 px bù cho vạch 4 px cũ: chữ và icon không dời. Vạch nhấn do `_NavList` vẽ.
        f" padding: 0px 12px 0px 14px;"
        " border: 2px solid transparent; }"
        f" QListWidget#settingsNav::item:hover {{ background: {t.selected.name()}; }}"
        f" QListWidget#settingsNav::item:selected {{ background: {t.selected.name()};"
        f" color: {t.text.name()}; }}"
        # Tiêu điểm bàn phím: vòng đều 2 px quanh mục đang chọn (vạch nhấn vẽ đè lên).
        f" QListWidget#settingsNav::item:selected:focus {{ border-color: {ring}; }}"
    )
    for index, section in enumerate(NAV_SECTIONS):
        item = self.nav.item(index)
        if item is not None:
            item.setIcon(icons.icon(SECTION_ICONS[section], _NAV_ICON, t.text, t.text_muted))
