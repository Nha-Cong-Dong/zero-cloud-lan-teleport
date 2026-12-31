"""Các hàm dựng bố cục từng mục (`_add_section`, `_build_*`) cho `SettingsPage`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from teleport.app import settings as app_settings
from teleport.ui import theme
from teleport.ui.appearance import AppearanceSection
from teleport.ui.settings_widgets import (
    CONTENT_MAX_WIDTH,
    RATE_DEFAULT_MB,
    RATE_MAX_MB,
    RATE_MIN_MB,
    ROW_SPACING,
    SECTION_MARGIN,
    Section,
    _CommitSpin,
    _DecimalSpin,
    _ElidedLabel,
    _NameField,
    _plain,
    _ShortcutTable,
    default_retention_days,
)
from teleport.ui.widgets import EmptyState, SettingsRow, ToggleSwitch

if TYPE_CHECKING:
    from teleport.ui.settings import SettingsPage


def _add_section(self: SettingsPage, section: Section) -> None:
    scroll = QScrollArea(self.sections)
    scroll.setObjectName(f"settingsSection_{section.value}")
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    viewport_host = QWidget()
    viewport_host.setObjectName(f"settingsHost_{section.value}")
    viewport_host.setAutoFillBackground(False)
    content = QWidget(viewport_host)
    content.setObjectName(f"settingsContent_{section.value}")
    content.setMaximumWidth(CONTENT_MAX_WIDTH)
    content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    content.setAutoFillBackground(False)
    layout = QVBoxLayout(content)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(ROW_SPACING)
    title = _plain(content, object_name=f"settingsTitle_{section.value}")
    title.setFont(theme.font_for(theme.TextStyle.TITLE, title.font()))
    layout.addWidget(title)
    layout.addSpacing(theme.SPACING[1])
    host_layout = QHBoxLayout(viewport_host)
    host_layout.setContentsMargins(SECTION_MARGIN, theme.SPACING[3], SECTION_MARGIN, SECTION_MARGIN)
    host_layout.setSpacing(0)
    host_layout.addStretch(1)
    host_layout.addWidget(content, 1000)
    host_layout.addStretch(1)
    scroll.setWidget(viewport_host)
    viewport = scroll.viewport()
    if viewport is not None:
        viewport.setAutoFillBackground(False)
    self.sections.addWidget(scroll)
    self._section_widgets[section] = scroll
    self._section_contents[section] = content
    self._section_titles[section] = title
    self._section_layouts[section] = layout


def _row(self: SettingsPage, section: Section, object_name: str) -> SettingsRow:
    row = SettingsRow(self._section_contents[section], object_name=object_name)
    self._section_layouts[section].addWidget(row)
    return row


def _build_general(self: SettingsPage) -> None:
    self.name_row = self._row(Section.GENERAL, "nameRow")
    self.name_edit = _NameField(self.name_row)
    self.name_edit.setObjectName("deviceNameEdit")
    self.name_edit.setMinimumWidth(240)
    self.name_edit.editingFinished.connect(self._on_name_finished)
    self.name_edit.textEdited.connect(lambda _text: self.set_name_error(None))
    self.name_edit.reverted.connect(lambda: self.set_name_error(None))
    self.name_row.set_control(self.name_edit)
    self.name_error = _plain(self.name_row, object_name="deviceNameError")
    self.name_error.setProperty(theme.TONE_PROPERTY, "danger")
    self.name_error.setVisible(False)
    self.name_row.add_line(self.name_error)

    self.receive_row = self._row(Section.GENERAL, "receiveDirRow")
    self.receive_dir_label = _ElidedLabel(Qt.TextElideMode.ElideMiddle, self.receive_row)
    self.receive_dir_label.setObjectName("receiveDirLabel")
    self.receive_dir_label.setProperty(theme.TONE_PROPERTY, "muted")
    self.receive_row.add_line(self.receive_dir_label)
    buttons = QWidget(self.receive_row)
    buttons_layout = QHBoxLayout(buttons)
    buttons_layout.setContentsMargins(0, 0, 0, 0)
    buttons_layout.setSpacing(theme.SPACING[1])
    self.open_dir_button = QPushButton(buttons)
    self.open_dir_button.setObjectName("openReceiveDir")
    self.change_dir_button = QPushButton(buttons)
    self.change_dir_button.setObjectName("changeReceiveDir")
    self.change_dir_button.setVisible(False)
    buttons_layout.addWidget(self.open_dir_button)
    buttons_layout.addWidget(self.change_dir_button)
    buttons.setProperty("keepAccessible", True)
    self.receive_row.set_control(buttons)
    self.open_dir_button.clicked.connect(self._on_open_dir)
    self.change_dir_button.clicked.connect(self.change_receive_dir_requested)

    self.create_subfolder_row = self._row(Section.GENERAL, "createSubfolderRow")
    self.create_subfolder_switch = ToggleSwitch(self.create_subfolder_row)
    self.create_subfolder_switch.setObjectName("createSubfolderSwitch")
    self.create_subfolder_switch.setChecked(True)
    self.create_subfolder_switch.clicked.connect(
        lambda checked: self.create_subfolder_toggled.emit(bool(checked))
    )
    self.create_subfolder_row.set_control(self.create_subfolder_switch)

    self.autostart_row = self._row(Section.GENERAL, "autostartRow")
    self.autostart_switch = ToggleSwitch(self.autostart_row)
    self.autostart_switch.setObjectName("autostartSwitch")
    self.autostart_switch.clicked.connect(lambda checked: self.autostart_toggled.emit(bool(checked)))
    self.autostart_row.set_control(self.autostart_switch)
    self.autostart_state_label = _plain(self.autostart_row, object_name="autostartState")
    self.autostart_state_label.setProperty(theme.TONE_PROPERTY, "warning")
    self.autostart_state_label.setVisible(False)
    self.autostart_row.add_line(self.autostart_state_label)
    self._section_layouts[Section.GENERAL].addStretch(1)


def _build_appearance(self: SettingsPage) -> None:
    layout = self._section_layouts[Section.APPEARANCE]
    self.appearance = AppearanceSection(self._section_contents[Section.APPEARANCE])
    self.appearance.theme_selected.connect(self.theme_selected)
    self.appearance.accent_selected.connect(self.accent_selected)
    self.appearance.language_selected.connect(self.language_selected)
    self.appearance.sound_mode_selected.connect(self.sound_mode_selected)
    self.appearance.sound_volume_selected.connect(self.sound_volume_selected)
    self.appearance.auto_dismiss_notices_toggled.connect(self.auto_dismiss_notices_toggled)
    self.appearance.tray_notifications_toggled.connect(self.tray_notifications_toggled)
    layout.addWidget(self.appearance)
    layout.addStretch(1)


def _build_devices(self: SettingsPage) -> None:
    content = self._section_contents[Section.DEVICES]
    layout = self._section_layouts[Section.DEVICES]
    self._clipboard_background_limited = False
    self.devices_intro = _plain(content, object_name="trustedIntro")
    self.devices_intro.setProperty(theme.TONE_PROPERTY, "muted")
    layout.addWidget(self.devices_intro)
    self.clipboard_limit_hint = _plain(content, object_name="clipboardBackgroundHint")
    self.clipboard_limit_hint.setProperty(theme.TONE_PROPERTY, "muted")
    self.clipboard_limit_hint.setVisible(False)
    layout.addWidget(self.clipboard_limit_hint)
    self.device_list = QWidget(content)
    self.device_list.setObjectName("trustedDeviceList")
    self._device_layout = QVBoxLayout(self.device_list)
    self._device_layout.setContentsMargins(0, 0, 0, 0)
    self._device_layout.setSpacing(ROW_SPACING)
    layout.addWidget(self.device_list)
    self.devices_empty = EmptyState(content)
    self.devices_empty.setObjectName("trustedEmpty")
    self.devices_empty.action_triggered.connect(self.discover_requested)
    layout.addWidget(self.devices_empty)

    # Quyền riêng tư cốt lõi nằm ngay dưới danh sách thiết bị (khớp 4 mục bản Android).
    self.visible_row = self._row(Section.DEVICES, "visibleRow")
    self.visible_switch = ToggleSwitch(self.visible_row)
    self.visible_switch.setObjectName("visibleSwitch")
    self.visible_switch.setChecked(True)
    self.visible_switch.clicked.connect(self._on_visible_clicked)
    self.visible_row.set_control(self.visible_switch)
    self.hidden_label = _plain(self.visible_row, object_name="hiddenNotice")
    self.hidden_label.setProperty(theme.TONE_PROPERTY, "warning")
    self.hidden_label.setVisible(False)
    self.visible_row.add_line(self.hidden_label)

    self.history_row = self._row(Section.DEVICES, "historyRow")
    self.clear_history_button = QPushButton(self.history_row)
    self.clear_history_button.setObjectName("clearHistoryButton")
    self.clear_history_button.clicked.connect(self.clear_history_requested)
    self.history_row.set_control(self.clear_history_button)
    layout.addStretch(1)


def _sub_heading(parent: QWidget, object_name: str) -> QLabel:
    lbl = _plain(parent, object_name=object_name)
    lbl.setProperty(theme.TONE_PROPERTY, "muted")
    font = theme.font_for(theme.TextStyle.CAPTION, lbl.font())
    font.setWeight(QFont.Weight.DemiBold)
    lbl.setFont(font)
    lbl.setContentsMargins(2, theme.SPACING[2], 0, 0)
    return lbl


def _build_advanced(self: SettingsPage) -> None:
    adv_content = self._section_contents[Section.ADVANCED]
    adv_layout = self._section_layouts[Section.ADVANCED]

    # Chia mục Nâng cao thành 3 nhóm rõ ràng (Truyền file · Tự động hóa · Chẩn đoán & Ứng dụng)
    self.adv_transfer_heading = _sub_heading(adv_content, "advTransferHeading")
    adv_layout.addWidget(self.adv_transfer_heading)

    # Các tùy chọn chuyên sâu gom vào mục Nâng cao để người dùng phổ thông không bị rối.
    self.stealth_row = self._row(Section.ADVANCED, "stealthRow")
    self.stealth_switch = ToggleSwitch(self.stealth_row)
    self.stealth_switch.setObjectName("stealthSwitch")
    self.stealth_switch.setChecked(False)
    self.stealth_switch.clicked.connect(self._on_stealth_clicked)
    self.stealth_row.set_control(self.stealth_switch)

    self.rate_row = self._row(Section.ADVANCED, "rateRow")
    box = QWidget(self.rate_row)
    box_layout = QHBoxLayout(box)
    box_layout.setContentsMargins(0, 0, 0, 0)
    box_layout.setSpacing(theme.SPACING[1])
    self.rate_checkbox = ToggleSwitch(box)
    self.rate_checkbox.setObjectName("rateCheckbox")
    self.rate_spin = _DecimalSpin(box)
    self.rate_spin.setObjectName("rateSpin")
    self.rate_spin.setDecimals(1)
    self.rate_spin.setRange(RATE_MIN_MB, RATE_MAX_MB)
    self.rate_spin.setSingleStep(1.0)
    self.rate_spin.setValue(RATE_DEFAULT_MB)
    self.rate_spin.setEnabled(False)
    self.rate_spin.setAccelerated(True)
    box_layout.addWidget(self.rate_checkbox)
    box_layout.addWidget(self.rate_spin)
    box.setProperty("keepAccessible", True)
    self.rate_row.set_control(box)
    self.rate_checkbox.clicked.connect(self._on_rate_checkbox)
    self._rate_commit = _CommitSpin(self.rate_spin, self._commit_rate)

    self.retention_row = self._row(Section.ADVANCED, "retentionRow")
    self.retention_spin = QSpinBox(self.retention_row)
    self.retention_spin.setObjectName("retentionSpin")
    self.retention_spin.setRange(app_settings.MIN_RETENTION_DAYS, app_settings.MAX_RETENTION_DAYS)
    self.retention_spin.setValue(default_retention_days())
    self.retention_spin.valueChanged.connect(self._update_retention_suffix)
    self.retention_row.set_control(self.retention_spin)
    self._retention_commit = _CommitSpin(self.retention_spin, self._commit_retention)

    self.pending_row = self._row(Section.ADVANCED, "pendingTransfersRow")
    self.cancel_all_pending_button = QPushButton(self.pending_row)
    self.cancel_all_pending_button.setObjectName("cancelAllPendingButton")
    self.cancel_all_pending_button.setProperty("keepAccessible", True)
    self.cancel_all_pending_button.setVisible(False)
    self.cancel_all_pending_button.clicked.connect(self.cancel_all_pending_requested)
    self.pending_row.set_control(self.cancel_all_pending_button)
    self.pending_list = QWidget(adv_content)
    self.pending_list.setObjectName("pendingTransfersList")
    self._pending_layout = QVBoxLayout(self.pending_list)
    self._pending_layout.setContentsMargins(0, 0, 0, 0)
    self._pending_layout.setSpacing(ROW_SPACING)
    self.pending_list.setVisible(False)
    adv_layout.addWidget(self.pending_list)

    self.delta_row = self._row(Section.ADVANCED, "deltaSyncRow")
    self.delta_switch = ToggleSwitch(self.delta_row)
    self.delta_switch.setObjectName("deltaSyncSwitch")
    self.delta_switch.setChecked(True)
    self.delta_switch.clicked.connect(self._on_delta_clicked)
    self.delta_row.set_control(self.delta_switch)

    self.adv_automation_heading = _sub_heading(adv_content, "advAutomationHeading")
    adv_layout.addWidget(self.adv_automation_heading)

    self.routing_row = self._row(Section.ADVANCED, "routingRulesRow")
    self.add_routing_button = QPushButton(self.routing_row)
    self.add_routing_button.setObjectName("addRoutingRuleButton")
    self.add_routing_button.clicked.connect(self._open_add_routing_dialog)
    self.routing_row.set_control(self.add_routing_button)
    self.routing_list = QWidget(adv_content)
    self.routing_list.setObjectName("routingRulesList")
    self._routing_layout = QVBoxLayout(self.routing_list)
    self._routing_layout.setContentsMargins(0, 0, 0, 0)
    self._routing_layout.setSpacing(ROW_SPACING)
    self.routing_list.setVisible(False)
    adv_layout.addWidget(self.routing_list)

    self.routing_test_bar = QFrame(adv_content)
    self.routing_test_bar.setObjectName("routingTestBar")
    self.routing_test_bar.setProperty(theme.SURFACE_PROPERTY, "raised")
    rt_lay = QHBoxLayout(self.routing_test_bar)
    rt_lay.setContentsMargins(theme.SPACING[3], theme.SPACING[1], theme.SPACING[3], theme.SPACING[1])
    rt_lay.setSpacing(theme.SPACING[2])
    self.routing_test_input = QLineEdit(self.routing_test_bar)
    self.routing_test_input.setObjectName("routingTestInput")
    self.routing_test_input.setClearButtonEnabled(True)
    self.routing_test_input.textChanged.connect(self._update_routing_dry_run)
    self.routing_test_result = _plain(self.routing_test_bar, object_name="routingTestResult")
    self.routing_test_result.setProperty(theme.TONE_PROPERTY, "muted")
    rt_lay.addWidget(self.routing_test_input, 1)
    rt_lay.addWidget(self.routing_test_result, 1)
    self.routing_test_bar.setVisible(False)
    adv_layout.addWidget(self.routing_test_bar)

    self.watch_row = self._row(Section.ADVANCED, "watchPortalsRow")
    watch_controls = QWidget(self.watch_row)
    watch_box = QHBoxLayout(watch_controls)
    watch_box.setContentsMargins(0, 0, 0, 0)
    watch_box.setSpacing(theme.SPACING[1])
    self.watch_pause_button = QPushButton(watch_controls)
    self.watch_pause_button.setObjectName("pauseWatchPortalsButton")
    self.watch_pause_button.setCheckable(True)
    self.watch_pause_button.setVisible(False)
    self.watch_pause_button.clicked.connect(self._on_watch_pause_clicked)
    self.add_watch_button = QPushButton(watch_controls)
    self.add_watch_button.setObjectName("addWatchPortalButton")
    self.add_watch_button.clicked.connect(self._open_add_watch_dialog)
    watch_box.addWidget(self.watch_pause_button)
    watch_box.addWidget(self.add_watch_button)
    watch_controls.setProperty("keepAccessible", True)
    self.watch_row.set_control(watch_controls)
    self.watch_list = QWidget(adv_content)
    self.watch_list.setObjectName("watchPortalsList")
    self._watch_layout = QVBoxLayout(self.watch_list)
    self._watch_layout.setContentsMargins(0, 0, 0, 0)
    self._watch_layout.setSpacing(ROW_SPACING)
    self.watch_list.setVisible(False)
    adv_layout.addWidget(self.watch_list)

    self.adv_diag_heading = _sub_heading(adv_content, "advDiagHeading")
    adv_layout.addWidget(self.adv_diag_heading)

    self.verify_receipt_row = self._row(Section.ADVANCED, "verifyReceiptRow")
    self.verify_receipt_button = QPushButton(self.verify_receipt_row)
    self.verify_receipt_button.setObjectName("verifyReceiptButton")
    self.verify_receipt_button.clicked.connect(self.verify_receipt_requested)
    self.verify_receipt_row.set_control(self.verify_receipt_button)

    self.export_row = self._row(Section.ADVANCED, "exportRow")
    self.export_button = QPushButton(self.export_row)
    self.export_button.setObjectName("exportLogsButton")
    self.export_button.clicked.connect(self.export_logs_requested)
    self.export_row.set_control(self.export_button)

    self.issues_row = self._row(Section.ADVANCED, "issuesRow")
    self.issues_button = QPushButton(self.issues_row)
    self.issues_button.setObjectName("openIssuesButton")
    self.issues_button.clicked.connect(self.open_issues_requested)
    self.issues_row.set_control(self.issues_button)

    self.shortcuts_row = self._row(Section.ADVANCED, "shortcutsRow")
    self.shortcuts_toggle_button = QPushButton(self.shortcuts_row)
    self.shortcuts_toggle_button.setObjectName("shortcutsToggleButton")
    self.shortcuts_toggle_button.setCheckable(True)
    self.shortcuts_row.set_control(self.shortcuts_toggle_button)
    self.shortcuts_table = _ShortcutTable(self.shortcuts_row)
    self.shortcuts_table.setVisible(False)
    self.shortcuts_toggle_button.toggled.connect(self.shortcuts_table.setVisible)
    self.shortcuts_row.add_line(self.shortcuts_table)

    self.version_row = self._row(Section.ADVANCED, "versionRow")
    self.license_label = _plain(self.version_row, object_name="licenseLabel")
    self.license_label.setProperty(theme.TONE_PROPERTY, "muted")
    self.version_row.add_line(self.license_label)
    self.notices_button = QPushButton(self.version_row)
    self.notices_button.setObjectName("noticesButton")
    self.notices_button.clicked.connect(self._on_notices)
    if self._notices is not None:
        self.version_row.set_control(self.notices_button)
    else:
        self.notices_button.setVisible(False)

    self.update_row = self._row(Section.ADVANCED, "updateRow")
    update_controls = QWidget(self.update_row)
    update_layout = QHBoxLayout(update_controls)
    update_layout.setContentsMargins(0, 0, 0, 0)
    update_layout.setSpacing(theme.SPACING[1])
    self.check_update_button = QPushButton(update_controls)
    self.check_update_button.setObjectName("checkUpdateButton")
    self.check_update_button.clicked.connect(self.check_update_requested)
    self.download_update_button = QPushButton(update_controls)
    self.download_update_button.setObjectName("downloadUpdateButton")
    self.download_update_button.setProperty(theme.PRIMARY_PROPERTY, True)
    self.download_update_button.setVisible(False)
    self.download_update_button.clicked.connect(self.download_update_requested)
    self.cancel_update_button = QPushButton(update_controls)
    self.cancel_update_button.setObjectName("cancelUpdateButton")
    self.cancel_update_button.setVisible(False)
    self.cancel_update_button.clicked.connect(self.cancel_update_requested)
    self.open_release_button = QPushButton(update_controls)
    self.open_release_button.setObjectName("openReleaseNotesButton")
    self.open_release_button.setVisible(False)
    self.open_release_button.clicked.connect(self.open_release_notes_requested)
    update_layout.addWidget(self.check_update_button)
    update_layout.addWidget(self.download_update_button)
    update_layout.addWidget(self.cancel_update_button)
    update_layout.addWidget(self.open_release_button)
    update_controls.setProperty("keepAccessible", True)
    self.update_row.set_control(update_controls)
    self.update_status_label = _plain(self.update_row, object_name="updateStatusLabel")
    self.update_status_label.setProperty(theme.TONE_PROPERTY, "muted")
    self.update_status_label.setVisible(False)
    self.update_row.add_line(self.update_status_label)
    self.update_notes_label = _plain(self.update_row, object_name="updateNotesLabel")
    self.update_notes_label.setProperty(theme.TONE_PROPERTY, "muted")
    self.update_notes_label.setVisible(False)
    self.update_row.add_line(self.update_notes_label)

    adv_layout.addStretch(1)
