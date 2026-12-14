"""Lượt nhận dở, quy tắc phân loại thư mục nhận và cổng đẩy tự động cho `SettingsPage`."""

from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.core.routing import RoutingRule, parse_patterns, test_routing_rules
from teleport.core.watch import WatchPortalRule
from teleport.ui import texts, theme
from teleport.ui.settings_widgets import (
    FILE_TYPE_PRESETS,
    _blocked,
    _ElidedLabel,
    _plain,
    _preset_label,
    pending_status_text,
    trusted_devices,
)
from teleport.ui.widgets import InfoLevel, ToggleSwitch

if TYPE_CHECKING:
    from teleport.ui.settings import SettingsPage


def _rebuild_pending_receives(self: SettingsPage) -> None:
    t = QCoreApplication.translate
    for w in self._pending_rows:
        self._pending_layout.removeWidget(w)
        w.hide()
        w.deleteLater()
    self._pending_rows.clear()
    self._pending_cancel_buttons.clear()

    count = len(self._pending_receives)
    if count == 0:
        hint = t("Settings", "Không có lượt nhận đang chờ hoặc dở dang.")
        self.cancel_all_pending_button.setVisible(False)
        self.pending_list.setVisible(False)
    else:
        count_text = t("Settings", "%n lượt nhận đang chờ hoặc dở dang", None, count)
        promised_text = texts.fill(
            t("Settings", "Đang giữ chỗ {size}."), size=texts.format_size(self._promised_bytes)
        )
        hint = f"{count_text} · {promised_text}"
        self.cancel_all_pending_button.setVisible(True)
        self.pending_list.setVisible(True)
        for item in self._pending_receives:
            row = QFrame(self.pending_list)
            row.setObjectName("pendingReceiveRow")
            row.setProperty(theme.SURFACE_PROPERTY, "raised")
            row.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            peer = texts.peer_label(item.device_name, item.device_id)
            files_text = t("Settings", "%n file", None, item.files_total)
            head_text = f"{peer} · {files_text}"
            done_text = texts.format_size(item.done_bytes)
            total_text = texts.format_size(item.total_bytes)
            status_text = pending_status_text(item.status)
            detail_text = f"{done_text} / {total_text} · {status_text}"

            left = QVBoxLayout()
            left.setContentsMargins(0, 0, 0, 0)
            left.setSpacing(2)
            head_label = _ElidedLabel(Qt.TextElideMode.ElideRight, row)
            head_label.setObjectName("pendingReceiveTitle")
            font = head_label.font()
            font.setWeight(font.Weight.DemiBold)
            head_label.setFont(font)
            head_label.set_full_text(head_text)
            detail_label = _plain(row, object_name="pendingReceiveDetail")
            detail_label.setProperty(theme.TONE_PROPERTY, "muted")
            detail_label.setText(detail_text)
            left.addWidget(head_label)
            left.addWidget(detail_label)

            open_btn = QPushButton(row)
            open_btn.setObjectName("openPendingChatButton")
            open_btn.setText(t("Settings", "Mở trò chuyện"))
            open_btn.setAccessibleName(texts.fill(t("Settings", "Mở cuộc trò chuyện với {name}"), name=peer))
            open_btn.clicked.connect(functools.partial(self.open_pending_chat_requested.emit, item.device_id))

            cancel_btn = QPushButton(row)
            cancel_btn.setObjectName("cancelPendingButton")
            cancel_btn.setText(t("Settings", "Hủy"))
            cancel_btn.setAccessibleName(texts.fill(t("Settings", "Hủy lượt nhận từ {name}"), name=peer))
            cancel_btn.setAccessibleDescription(f"{head_text} - {detail_text}")
            cancel_btn.clicked.connect(
                functools.partial(self.cancel_pending_requested.emit, item.device_id, item.transfer_id)
            )

            box = QHBoxLayout(row)
            box.setContentsMargins(theme.SPACING[3], theme.SPACING[1], theme.SPACING[3], theme.SPACING[1])
            box.setSpacing(theme.SPACING[2])
            box.addLayout(left, 1)
            box.addWidget(open_btn, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            box.addWidget(cancel_btn, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            self._pending_layout.addWidget(row)
            self._pending_rows.append(row)
            self._pending_cancel_buttons.append(cancel_btn)

    self.pending_row.set_text(t("Settings", "Lượt nhận đang chờ"), hint)
    self.cancel_all_pending_button.setText(t("Settings", "Hủy tất cả"))
    self.cancel_all_pending_button.setAccessibleName(t("Settings", "Hủy tất cả lượt nhận dở"))
    self.cancel_all_pending_button.setAccessibleDescription(hint)


def _device_label(self: SettingsPage, device_id: str) -> str:
    for view in self.model.devices():
        if view.device_id == device_id:
            return texts.peer_label(view.name, device_id)
    return texts.peer_label(self._device_names.get(device_id, ""), device_id)


def _paired_choices(self: SettingsPage) -> list[tuple[str, str]]:
    seen: dict[str, str] = {}
    for view in trusted_devices(self.model.devices()):
        seen[view.device_id] = texts.peer_label(view.name, view.device_id)
    for device_id in self._device_settings:
        if device_id not in seen:
            seen[device_id] = texts.peer_label(self._device_names.get(device_id, ""), device_id)
    return sorted(seen.items(), key=lambda pair: (pair[1].casefold(), pair[0]))


def _clear_rule_cards(
    self,
    layout: QVBoxLayout,
    rows: list[QFrame],
    controls: list[QWidget],
) -> None:
    for row in rows:
        layout.removeWidget(row)
        row.hide()
        row.setParent(None)
        row.deleteLater()
    rows.clear()
    controls.clear()


def _add_rule_card(
    self,
    container: QWidget,
    layout: QVBoxLayout,
    rows: list[QFrame],
    controls: list[QWidget],
    *,
    row_name: str,
    title: str,
    detail: str,
    enabled: bool,
    toggle_label: str,
    remove_label: str,
    on_toggle: Callable[[bool], None],
    on_remove: Callable[[], None],
    edit_label: str | None = None,
    on_edit: Callable[[], None] | None = None,
) -> None:
    t = QCoreApplication.translate
    row = QFrame(container)
    row.setObjectName(row_name)
    row.setProperty(theme.SURFACE_PROPERTY, "raised")
    row.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    left = QVBoxLayout()
    left.setContentsMargins(0, 0, 0, 0)
    left.setSpacing(2)
    head = _ElidedLabel(Qt.TextElideMode.ElideRight, row)
    head.setObjectName(f"{row_name}Title")
    font = head.font()
    font.setWeight(font.Weight.DemiBold)
    head.setFont(font)
    head.set_full_text(title)
    info = _plain(row, object_name=f"{row_name}Detail")
    info.setProperty(theme.TONE_PROPERTY, "muted")
    info.setText(detail)
    left.addWidget(head)
    left.addWidget(info)

    edit_btn: QPushButton | None = None
    if on_edit is not None:
        edit_btn = QPushButton(row)
        edit_btn.setObjectName(f"{row_name}Edit")
        edit_btn.setText(t("Settings", "Sửa"))
        if edit_label:
            edit_btn.setAccessibleName(edit_label)
        edit_btn.clicked.connect(on_edit)

    toggle = ToggleSwitch(row)
    toggle.setObjectName(f"{row_name}Toggle")
    toggle.setChecked(enabled)
    toggle.setAccessibleName(toggle_label)
    toggle.clicked.connect(lambda checked: on_toggle(bool(checked)))

    remove_btn = QPushButton(row)
    remove_btn.setObjectName(f"{row_name}Remove")
    remove_btn.setText(t("Settings", "Xóa"))
    remove_btn.setAccessibleName(remove_label)
    remove_btn.clicked.connect(on_remove)

    box = QHBoxLayout(row)
    box.setContentsMargins(theme.SPACING[3], theme.SPACING[1], theme.SPACING[3], theme.SPACING[1])
    box.setSpacing(theme.SPACING[2])
    box.addLayout(left, 1)
    if edit_btn is not None:
        box.addWidget(edit_btn, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    box.addWidget(toggle, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    box.addWidget(remove_btn, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    layout.addWidget(row)
    rows.append(row)
    if edit_btn is not None:
        controls.append(edit_btn)
    controls.extend((toggle, remove_btn))


def _rebuild_routing_rules(self: SettingsPage) -> None:
    t = QCoreApplication.translate
    self._clear_rule_cards(self._routing_layout, self._routing_rows, self._routing_controls)
    count = len(self._routing_rules)
    if count == 0:
        hint = t(
            "Settings",
            "Chưa có quy tắc nào. File nhận về có thể được tự động đưa vào thư mục riêng theo tên "
            "file hoặc máy gửi.",
        )
        self.routing_list.setVisible(False)
        self.routing_test_bar.setVisible(False)
    else:
        hint = t("Settings", "%n quy tắc phân loại thư mục nhận đang cấu hình.", None, count)
        self.routing_list.setVisible(True)
        self.routing_test_bar.setVisible(True)
        self.routing_test_input.setPlaceholderText(t("Settings", "Thử tên file (ví dụ: video.mp4, anh.jpg)…"))
        for idx, rule in enumerate(self._routing_rules):
            peer = (
                self._device_label(rule.device_id) if rule.device_id is not None else t("Settings", "Mọi máy")
            )
            pats = ", ".join(rule.patterns) if rule.patterns else t("Settings", "Mọi file")
            excl = (
                f" · {t('Settings', 'trừ')}: {', '.join(rule.exclude_patterns)}"
                if rule.exclude_patterns
                else ""
            )
            detail = f"{rule.destination} · {peer} · {pats}{excl}"
            self._add_rule_card(
                self.routing_list,
                self._routing_layout,
                self._routing_rows,
                self._routing_controls,
                row_name="routingRuleRow",
                title=rule.name,
                detail=detail,
                enabled=rule.enabled,
                toggle_label=texts.fill(t("Settings", "Bật hoặc tắt quy tắc {name}"), name=rule.name),
                remove_label=texts.fill(t("Settings", "Xóa quy tắc {name}"), name=rule.name),
                on_toggle=functools.partial(self._toggle_routing_rule, idx),
                on_remove=functools.partial(self._remove_routing_rule, idx),
                edit_label=texts.fill(t("Settings", "Sửa quy tắc {name}"), name=rule.name),
                on_edit=functools.partial(self._open_edit_routing_dialog, idx),
            )
    self.routing_row.set_text(t("Settings", "Tự phân loại thư mục nhận"), hint)
    self._update_routing_dry_run()


def _update_routing_dry_run(self: SettingsPage, *_args: object) -> None:
    t = QCoreApplication.translate
    sample = self.routing_test_input.text().strip()
    if not sample:
        self.routing_test_result.setText(t("Settings", "Nhập tên file mẫu để xem trước thư mục đích."))
        return
    matched = test_routing_rules(self._routing_rules, filename=sample)
    if matched is None:
        self.routing_test_result.setText(t("Settings", "→ Thư mục nhận mặc định"))
    else:
        self.routing_test_result.setText(f"→ {matched.name} ({matched.destination})")


def _rebuild_watch_portals(self: SettingsPage) -> None:
    t = QCoreApplication.translate
    self._clear_rule_cards(self._watch_layout, self._watch_rows, self._watch_controls)
    count = len(self._watch_portals)
    self.watch_pause_button.setVisible(count > 0)
    pause_text = (
        t("Settings", "Tiếp tục cổng đẩy") if self._watch_portals_paused else t("Settings", "Tạm dừng tất cả")
    )
    self.watch_pause_button.setText(pause_text)
    self.watch_pause_button.setAccessibleName(pause_text)
    with _blocked(self.watch_pause_button):
        self.watch_pause_button.setChecked(self._watch_portals_paused)
    if count == 0:
        hint = t(
            "Settings",
            "Chưa có cổng đẩy nào. Khi có file mới đặt vào thư mục theo dõi, Teleport tự gửi "
            "sang máy đã chọn.",
        )
        self.watch_list.setVisible(False)
    else:
        base_hint = t("Settings", "%n cổng đẩy tự động đang cấu hình.", None, count)
        hint = (
            f"{base_hint} · {t('Settings', 'Đang tạm dừng mọi cổng đẩy tự động.')}"
            if self._watch_portals_paused
            else base_hint
        )
        self.watch_list.setVisible(True)
        for idx, portal in enumerate(self._watch_portals):
            peer = self._device_label(portal.device_id)
            pats = ", ".join(portal.patterns) if portal.patterns else t("Settings", "Mọi file")
            excl = (
                f" · {t('Settings', 'trừ')}: {', '.join(portal.exclude_patterns)}"
                if portal.exclude_patterns
                else ""
            )
            mode = t("Settings", "gồm thư mục con") if portal.recursive else t("Settings", "chỉ cấp ngoài")
            detail = f"{portal.source_dir} → {peer} · {pats}{excl} · {mode}"
            self._add_rule_card(
                self.watch_list,
                self._watch_layout,
                self._watch_rows,
                self._watch_controls,
                row_name="watchPortalRow",
                title=portal.name,
                detail=detail,
                enabled=portal.enabled,
                toggle_label=texts.fill(t("Settings", "Bật hoặc tắt cổng đẩy {name}"), name=portal.name),
                remove_label=texts.fill(t("Settings", "Xóa cổng đẩy {name}"), name=portal.name),
                on_toggle=functools.partial(self._toggle_watch_portal, idx),
                on_remove=functools.partial(self._remove_watch_portal, idx),
                edit_label=texts.fill(t("Settings", "Sửa cổng đẩy {name}"), name=portal.name),
                on_edit=functools.partial(self._open_edit_watch_dialog, idx),
            )
    self.watch_row.set_text(t("Settings", "Cổng đẩy thư mục tự động"), hint)


def _toggle_routing_rule(self: SettingsPage, index: int, enabled: bool) -> None:
    if not (0 <= index < len(self._routing_rules)):
        return
    updated = list(self._routing_rules)
    updated[index] = replace(updated[index], enabled=bool(enabled))
    self.set_routing_rules(updated)
    self.routing_rules_changed.emit(self._routing_rules)


def _remove_routing_rule(self: SettingsPage, index: int) -> None:
    if not (0 <= index < len(self._routing_rules)):
        return
    updated = [rule for idx, rule in enumerate(self._routing_rules) if idx != index]
    self.set_routing_rules(updated)
    self.routing_rules_changed.emit(self._routing_rules)


def _toggle_watch_portal(self: SettingsPage, index: int, enabled: bool) -> None:
    if not (0 <= index < len(self._watch_portals)):
        return
    updated = list(self._watch_portals)
    updated[index] = replace(updated[index], enabled=bool(enabled))
    self.set_watch_portals(updated)
    self.watch_portals_changed.emit(self._watch_portals)


def _remove_watch_portal(self: SettingsPage, index: int) -> None:
    if not (0 <= index < len(self._watch_portals)):
        return
    updated = [portal for idx, portal in enumerate(self._watch_portals) if idx != index]
    self.set_watch_portals(updated)
    self.watch_portals_changed.emit(self._watch_portals)


def _open_dir_picker(self: SettingsPage, parent: QDialog, target_edit: QLineEdit, title: str) -> None:
    old, self._dir_picker = self._dir_picker, None
    if old is not None and isValid(old):
        old.close()
        old.deleteLater()
    picker = QFileDialog(parent, title)
    picker.setFileMode(QFileDialog.FileMode.Directory)
    picker.setOption(QFileDialog.Option.ShowDirsOnly, True)
    current = target_edit.text().strip()
    if current and Path(current).is_dir():
        picker.setDirectory(current)
    picker.fileSelected.connect(target_edit.setText)

    def cleanup(_result: int) -> None:
        if self._dir_picker is picker:
            self._dir_picker = None
        if isValid(picker):
            picker.deleteLater()

    picker.finished.connect(cleanup)
    self._dir_picker = picker
    picker.open()


def _on_watch_pause_clicked(self: SettingsPage, checked: bool) -> None:
    self.set_watch_portals_paused(bool(checked))
    self.watch_portals_paused_toggled.emit(self._watch_portals_paused)


def _open_add_routing_dialog(self: SettingsPage) -> None:
    self._open_rule_dialog(is_watch=False)


def _open_edit_routing_dialog(self: SettingsPage, index: int) -> None:
    if 0 <= index < len(self._routing_rules):
        self._open_rule_dialog(is_watch=False, edit_index=index)


def _open_add_watch_dialog(self: SettingsPage) -> None:
    t = QCoreApplication.translate
    if not self._paired_choices():
        self.show_notice(
            InfoLevel.INFO,
            t("Settings", "Hãy ghép đôi với ít nhất một máy trước khi tạo cổng đẩy tự động."),
        )
        return
    self._open_rule_dialog(is_watch=True)


def _open_edit_watch_dialog(self: SettingsPage, index: int) -> None:
    if 0 <= index < len(self._watch_portals):
        self._open_rule_dialog(is_watch=True, edit_index=index)


def _open_rule_dialog(self: SettingsPage, *, is_watch: bool, edit_index: int | None = None) -> None:
    t = QCoreApplication.translate
    self.close_dialogs()
    existing_watch = (
        self._watch_portals[edit_index]
        if is_watch and edit_index is not None and 0 <= edit_index < len(self._watch_portals)
        else None
    )
    existing_routing = (
        self._routing_rules[edit_index]
        if not is_watch and edit_index is not None and 0 <= edit_index < len(self._routing_rules)
        else None
    )
    is_edit = existing_watch is not None or existing_routing is not None

    dlg = QDialog(self)
    dlg.setObjectName("addWatchPortalDialog" if is_watch else "addRoutingRuleDialog")
    dlg.setWindowModality(Qt.WindowModality.WindowModal)
    if is_edit:
        dlg.setWindowTitle(
            t("Settings", "Sửa cổng đẩy tự động")
            if is_watch
            else t("Settings", "Sửa quy tắc phân loại thư mục nhận")
        )
    else:
        dlg.setWindowTitle(
            t("Settings", "Thêm cổng đẩy tự động")
            if is_watch
            else t("Settings", "Thêm quy tắc phân loại thư mục nhận")
        )
    form = QFormLayout(dlg)
    form.setContentsMargins(theme.SPACING[3], theme.SPACING[3], theme.SPACING[3], theme.SPACING[3])
    form.setSpacing(theme.SPACING[2])

    name_edit = QLineEdit(dlg)
    name_edit.setObjectName("ruleNameEdit")
    name_edit.setPlaceholderText(t("Settings", "Ví dụ: Ảnh chụp, Tài liệu công việc"))
    name_edit.setAccessibleName(t("Settings", "Tên gợi nhớ"))
    form.addRow(t("Settings", "Tên gợi nhớ"), name_edit)

    dir_wrap = QWidget(dlg)
    dir_layout = QHBoxLayout(dir_wrap)
    dir_layout.setContentsMargins(0, 0, 0, 0)
    dir_layout.setSpacing(theme.SPACING[1])
    dir_edit = QLineEdit(dir_wrap)
    dir_edit.setObjectName("rulePathEdit")
    dir_title = t("Settings", "Chọn thư mục theo dõi") if is_watch else t("Settings", "Chọn thư mục đích")
    dir_edit.setAccessibleName(dir_title)
    browse_btn = QPushButton(t("Settings", "Chọn…"), dir_wrap)
    browse_btn.setObjectName("ruleBrowseButton")
    browse_btn.setAccessibleName(dir_title)
    browse_btn.clicked.connect(lambda: self._open_dir_picker(dlg, dir_edit, dir_title))
    dir_layout.addWidget(dir_edit, 1)
    dir_layout.addWidget(browse_btn, 0)
    form.addRow(
        t("Settings", "Thư mục theo dõi") if is_watch else t("Settings", "Thư mục đích"),
        dir_wrap,
    )

    device_combo = QComboBox(dlg)
    device_combo.setObjectName("ruleDeviceCombo")
    device_label = t("Settings", "Máy nhận") if is_watch else t("Settings", "Áp dụng cho máy gửi")
    device_combo.setAccessibleName(device_label)
    if not is_watch:
        device_combo.addItem(t("Settings", "Mọi máy đã ghép đôi"), None)
    for dev_id, label in self._paired_choices():
        device_combo.addItem(label, dev_id)
    form.addRow(device_label, device_combo)

    patterns_edit = QLineEdit(dlg)
    patterns_edit.setObjectName("rulePatternsEdit")
    patterns_edit.setPlaceholderText(t("Settings", "Để trống = mọi file; ví dụ: *.jpg, *.png"))
    patterns_edit.setAccessibleName(t("Settings", "Mẫu tên file"))
    form.addRow(t("Settings", "Mẫu tên file"), patterns_edit)

    exclude_edit = QLineEdit(dlg)
    exclude_edit.setObjectName("ruleExcludeEdit")
    exclude_edit.setPlaceholderText(t("Settings", "Tùy chọn loại trừ; ví dụ: *.tmp, *.bak"))
    exclude_edit.setAccessibleName(t("Settings", "Loại trừ mẫu tên file"))
    form.addRow(t("Settings", "Loại trừ"), exclude_edit)

    presets_wrap = QWidget(dlg)
    presets_wrap.setObjectName("rulePresetsRow")
    presets_grid = QGridLayout(presets_wrap)
    presets_grid.setContentsMargins(0, 0, 0, 0)
    presets_grid.setSpacing(theme.SPACING[1])

    def apply_preset(preset_patterns: tuple[str, ...]) -> None:
        if not preset_patterns:
            patterns_edit.clear()
            return
        try:
            current = list(parse_patterns(patterns_edit.text()))
        except ValueError:
            current = [part.strip() for part in patterns_edit.text().split(",") if part.strip()]
        lower_current = {p.casefold() for p in current}
        if all(p.casefold() in lower_current for p in preset_patterns):
            remove_set = {p.casefold() for p in preset_patterns}
            updated = [p for p in current if p.casefold() not in remove_set]
        else:
            updated = list(current)
            for p in preset_patterns:
                if p.casefold() not in lower_current:
                    updated.append(p)
                    lower_current.add(p.casefold())
        patterns_edit.setText(", ".join(updated))

    for pos, (key, preset_patterns) in enumerate(FILE_TYPE_PRESETS):
        chip = QPushButton(_preset_label(key), presets_wrap)
        chip.setObjectName(f"rulePreset_{key}")
        chip.clicked.connect(functools.partial(apply_preset, preset_patterns))
        presets_grid.addWidget(chip, pos // 3, pos % 3)
    form.addRow(t("Settings", "Chọn nhanh loại file"), presets_wrap)

    recursive_cb: QCheckBox | None = None
    persist_cb: QCheckBox | None = None
    if is_watch:
        recursive_cb = QCheckBox(t("Settings", "Theo dõi cả thư mục con bên trong"), dlg)
        recursive_cb.setObjectName("ruleRecursiveCheckbox")
        recursive_cb.setAccessibleName(t("Settings", "Theo dõi cả thư mục con bên trong"))
        form.addRow("", recursive_cb)
        persist_cb = QCheckBox(t("Settings", "Nhớ file đã gửi sau khi mở lại ứng dụng"), dlg)
        persist_cb.setObjectName("rulePersistCheckbox")
        persist_cb.setAccessibleName(t("Settings", "Nhớ file đã gửi sau khi mở lại ứng dụng"))
        form.addRow("", persist_cb)

    if existing_watch is not None:
        name_edit.setText(existing_watch.name)
        dir_edit.setText(existing_watch.source_dir)
        dev_idx = device_combo.findData(existing_watch.device_id)
        if dev_idx < 0:
            device_combo.addItem(self._device_label(existing_watch.device_id), existing_watch.device_id)
            dev_idx = device_combo.count() - 1
        device_combo.setCurrentIndex(dev_idx)
        patterns_edit.setText(", ".join(existing_watch.patterns))
        exclude_edit.setText(", ".join(existing_watch.exclude_patterns))
        if recursive_cb is not None:
            recursive_cb.setChecked(existing_watch.recursive)
        if persist_cb is not None:
            persist_cb.setChecked(existing_watch.persist_state)
    elif existing_routing is not None:
        name_edit.setText(existing_routing.name)
        dir_edit.setText(existing_routing.destination)
        dev_idx = device_combo.findData(existing_routing.device_id)
        if dev_idx < 0 and existing_routing.device_id is not None:
            device_combo.addItem(self._device_label(existing_routing.device_id), existing_routing.device_id)
            dev_idx = device_combo.count() - 1
        if dev_idx >= 0:
            device_combo.setCurrentIndex(dev_idx)
        patterns_edit.setText(", ".join(existing_routing.patterns))
        exclude_edit.setText(", ".join(existing_routing.exclude_patterns))

    error_label = _plain(dlg, object_name="ruleDialogError")
    error_label.setProperty(theme.TONE_PROPERTY, "danger")
    error_label.setVisible(False)
    form.addRow("", error_label)

    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dlg
    )
    ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
    cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
    ok_text = t("Settings", "Lưu") if is_edit else t("Settings", "Thêm")
    if ok_btn is not None:
        ok_btn.setText(ok_text)
        ok_btn.setAccessibleName(ok_text)
    if cancel_btn is not None:
        cancel_btn.setText(t("Settings", "Hủy"))
        cancel_btn.setAccessibleName(t("Settings", "Hủy"))
    form.addRow(buttons)

    def accept_rule() -> None:
        raw_name = name_edit.text().strip()
        raw_dir = dir_edit.text().strip()
        if not raw_name:
            error_label.setText(t("Settings", "Vui lòng nhập tên gợi nhớ."))
            error_label.setVisible(True)
            return
        if not raw_dir or not Path(raw_dir).is_dir():
            error_label.setText(t("Settings", "Vui lòng chọn một thư mục đang tồn tại."))
            error_label.setVisible(True)
            return
        try:
            patterns = parse_patterns(patterns_edit.text())
            exclude_patterns = parse_patterns(exclude_edit.text())
            chosen_device = device_combo.currentData()
            if is_watch:
                if not isinstance(chosen_device, str) or not chosen_device:
                    error_label.setText(t("Settings", "Vui lòng chọn máy nhận."))
                    error_label.setVisible(True)
                    return
                portal = WatchPortalRule(
                    id=existing_watch.id if existing_watch is not None else uuid4().hex,
                    name=raw_name,
                    source_dir=raw_dir,
                    device_id=chosen_device,
                    patterns=patterns,
                    exclude_patterns=exclude_patterns,
                    recursive=bool(recursive_cb is not None and recursive_cb.isChecked()),
                    persist_state=bool(persist_cb is not None and persist_cb.isChecked()),
                    enabled=existing_watch.enabled if existing_watch is not None else True,
                )
                if existing_watch is not None and edit_index is not None:
                    updated_list = list(self._watch_portals)
                    updated_list[edit_index] = portal
                    updated_portals = tuple(updated_list)
                else:
                    updated_portals = (*self._watch_portals, portal)
                self.set_watch_portals(updated_portals)
                self.watch_portals_changed.emit(self._watch_portals)
            else:
                rule = RoutingRule(
                    id=existing_routing.id if existing_routing is not None else uuid4().hex,
                    name=raw_name,
                    destination=raw_dir,
                    device_id=chosen_device if isinstance(chosen_device, str) else None,
                    patterns=patterns,
                    exclude_patterns=exclude_patterns,
                    enabled=existing_routing.enabled if existing_routing is not None else True,
                )
                if existing_routing is not None and edit_index is not None:
                    updated_r_list = list(self._routing_rules)
                    updated_r_list[edit_index] = rule
                    updated_rules = tuple(updated_r_list)
                else:
                    updated_rules = (*self._routing_rules, rule)
                self.set_routing_rules(updated_rules)
                self.routing_rules_changed.emit(self._routing_rules)
        except ValueError as err:
            error_label.setText(str(err))
            error_label.setVisible(True)
            return
        dlg.accept()

    def finish(_result: int) -> None:
        if self._rule_dialog is dlg:
            self._rule_dialog = None
        if isValid(dlg):
            dlg.deleteLater()

    buttons.accepted.connect(accept_rule)
    buttons.rejected.connect(dlg.reject)
    dlg.finished.connect(finish)
    self._rule_dialog = dlg
    dlg.open()
