"""Kiểm thử bảng thông tin bên phải luồng chat (`teleport.ui.device_panel`, `ChatView.info_panel`)."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from teleport.app.devices import DeviceView

PEER_ID = "a71c04d2" + "e" * 24


def _device(*, name: str = "Laptop-Minh", online: bool = True, os_name: str = "windows") -> DeviceView:
    return DeviceView(
        device_id=PEER_ID,
        name=name,
        paired=True,
        online=online,
        connected=online,
        addresses=("192.168.1.42",) if online else (),
        port=47474 if online else 0,
        os=os_name,
    )


def test_device_info_panel_displays_device_accordion_and_signals(qtbot) -> None:
    from teleport.ui.device_panel import DeviceInfoPanel
    from teleport.ui.widgets import Presence

    panel = DeviceInfoPanel()
    qtbot.addWidget(panel)
    panel.show()

    panel.set_device("Laptop-Minh", "Đang kết nối", Presence.ONLINE, key=PEER_ID, os_name="windows")
    assert panel.name_label.text() == "Laptop-Minh"
    assert panel.name_label.textFormat() == Qt.TextFormat.PlainText
    assert panel.status_label.text() == "Đang kết nối"
    assert PEER_ID[:8] not in panel.meta_label.text()
    assert "Windows" in panel.meta_label.text()

    # Hai nhóm đều mở sẵn và thu gọn/mở rộng được
    assert panel.prefs_section.expanded
    assert panel.security_section.expanded
    panel.security_section.header.click()
    QApplication.processEvents()
    assert not panel.security_section.expanded
    assert not panel.security_section.body.isVisible()
    panel.security_section.header.click()
    QApplication.processEvents()
    assert panel.security_section.expanded
    assert panel.security_section.body.isVisible()

    # Phát các signal thao tác (không trùng lặp với ChatComposer / chân trang)
    calls: list[object] = []
    panel.search_requested.connect(lambda: calls.append("search"))
    panel.retry_connect_requested.connect(lambda: calls.append("retry"))
    panel.device_settings_requested.connect(lambda: calls.append("settings"))
    panel.connect_ip_requested.connect(lambda: calls.append("connect_ip"))
    panel.clear_history_requested.connect(lambda: calls.append("clear"))
    panel.unpair_requested.connect(lambda: calls.append("unpair"))
    panel.clipboard_toggled.connect(lambda on: calls.append(("clip", on)))
    panel.auto_accept_toggled.connect(lambda on: calls.append(("auto", on)))
    panel.floating_bubble_toggled.connect(lambda on: calls.append(("bubble", on)))

    panel.quick_search_action.button.click()
    panel.quick_retry_action.button.click()
    panel.quick_settings_action.button.click()
    panel.connect_ip_row.click()
    panel.clear_history_row.click()
    panel.unpair_row.click()
    panel.clipboard_switch.click()
    panel.auto_accept_switch.click()
    panel.floating_bubble_switch.click()

    assert calls == [
        "search",
        "retry",
        "settings",
        "connect_ip",
        "clear",
        "unpair",
        ("clip", True),
        ("auto", True),
        ("bubble", True),
    ]


def test_chat_view_right_panel_responsive_sync_and_toggle(qtbot) -> None:
    from teleport.ui.chat import ChatView
    from teleport.ui.radar import DeviceListModel

    model = DeviceListModel()
    model.reset([_device()])
    view = ChatView(model)
    qtbot.addWidget(view)

    # Mặc định tắt quick_actions -> info_panel ẩn dù rộng
    view.resize(900, 620)
    view.show()
    view.set_device(PEER_ID)
    QApplication.processEvents()
    assert view.info_panel.isHidden()

    # Bật quick_actions: cột phải mở mặc định khi cửa sổ đủ rộng, header giữ Tìm kiếm & Thông tin
    view.set_quick_actions_available(True)
    QApplication.processEvents()
    assert not view.info_panel.isHidden()
    assert view.header.info_button.isChecked()
    assert not view.header.info_button.isHidden()
    assert not view.header.search_button.isHidden()
    assert view.header.clipboard_button.isHidden()
    assert view.header.auto_accept_button.isHidden()
    assert view.header.more_button.isHidden()
    assert view.info_panel.name_label.text() == "Laptop-Minh"

    # Đồng bộ 2 chiều giữa ChatHeader và DeviceInfoPanel
    clip_events: list[tuple[str, bool]] = []
    unpair_events: list[str] = []
    view.header_clipboard_toggled.connect(lambda d, on: clip_events.append((d, on)))
    view.unpair_requested.connect(unpair_events.append)

    view.info_panel.clipboard_switch.click()
    assert clip_events == [(PEER_ID, True)]
    assert view.header.clipboard_button.isChecked()

    view.info_panel.unpair_row.click()
    assert unpair_events == [PEER_ID]

    # Bấm nút info ở header để thu gọn cột phải -> giữ Tìm kiếm & Thông tin, ẩn nút phụ thừa
    view.header.info_button.click()
    QApplication.processEvents()
    assert view.info_panel.isHidden()
    assert not view.header.info_button.isChecked()
    assert view.header.clipboard_button.isHidden()
    assert view.header.auto_accept_button.isHidden()
    assert not view.header.search_button.isHidden()
    assert view.header.more_button.isHidden()

    # Thu nhỏ dưới ngưỡng tự động rồi bấm mở lại ở kích thước vừa (>= 660 px)
    view.resize(700, 620)
    QApplication.processEvents()
    assert view.info_panel.isHidden()
    view.header.info_button.click()
    QApplication.processEvents()
    assert not view.info_panel.isHidden()
    assert view.header.clipboard_button.isHidden()

    # Rất hẹp (< 660 px): luôn tự ẩn để bảo vệ luồng chat
    view.resize(640, 620)
    QApplication.processEvents()
    assert view.info_panel.isHidden()
    assert view.header.clipboard_button.isHidden()


def test_device_info_panel_per_device_receive_dir(qtbot, tmp_path) -> None:
    """DeviceInfoPanel hiển thị và phát signal đổi/đặt lại thư mục nhận riêng theo từng máy."""
    from PySide6.QtWidgets import QApplication

    from teleport.ui.chat import ChatView
    from teleport.ui.radar import DeviceListModel

    model = DeviceListModel()
    model.reset([_device()])
    view = ChatView(model)
    qtbot.addWidget(view)
    view.resize(1040, 620)
    view.set_quick_actions_available(True)
    view.set_device(PEER_ID)
    view.show()
    QApplication.processEvents()

    assert "mặc định" in view.info_panel.receive_dir_value_label.text().lower()
    assert not view.info_panel.receive_dir_reset_btn.isVisibleTo(view.info_panel)

    custom_dir = str(tmp_path / "recv_minh")
    view.set_device_quick_state(PEER_ID, clipboard=False, auto_accept=False, receive_dir=custom_dir)
    assert view.info_panel.receive_dir_value_label.text() == custom_dir
    assert view.info_panel.receive_dir_reset_btn.isVisibleTo(view.info_panel)

    req_calls: list[bool] = []
    changed_events: list[tuple[str, object]] = []
    view.info_panel.device_receive_dir_requested.connect(lambda: req_calls.append(True))
    view.header_receive_dir_changed.connect(lambda d, p: changed_events.append((d, p)))

    view.info_panel.receive_dir_change_btn.click()
    assert req_calls == [True]
    if view._device_dir_dialog is not None:
        view._device_dir_dialog.close()

    view.info_panel.receive_dir_reset_btn.click()
    assert changed_events == [(PEER_ID, None)]
    assert "mặc định" in view.info_panel.receive_dir_value_label.text().lower()
    assert not view.info_panel.receive_dir_reset_btn.isVisibleTo(view.info_panel)


def test_device_info_panel_scales_to_thousands_of_shared_items(qtbot, tmp_path) -> None:
    """Hàng nghìn ảnh/file/liên kết được phân trang ở cột phải và mở ảo hóa qua SharedMediaDialog."""
    import datetime

    from PySide6.QtWidgets import QPushButton

    from teleport.ui.device_panel import DeviceInfoPanel, _SharedPhotoTile

    panel = DeviceInfoPanel()
    qtbot.addWidget(panel)

    ts_dec = datetime.datetime(2026, 12, 15, 10, 0).timestamp()
    ts_nov = datetime.datetime(2026, 11, 10, 10, 0).timestamp()
    photos = [(tmp_path / f"img_{i:04d}.jpg", ts_dec if i < 1500 else ts_nov) for i in range(2500)]
    files = [(f"report_{i:04d}.pdf", tmp_path / f"report_{i:04d}.pdf") for i in range(1500)]
    links = [f"https://example.com/item/{i}" for i in range(600)]

    panel.set_shared_items(photos=photos, files=files, links=links)

    # Cột phải chỉ dựng trang đầu (24 ô ảnh), không tạo 2.500 widget con.
    tiles = panel.media_list_host.findChildren(_SharedPhotoTile)
    assert len(tiles) == 24
    assert not panel.media_view_all_btn.isHidden()
    assert panel.media_month_combo.count() == 3  # Tất cả + Tháng 12 + Tháng 11

    # Bấm "Xem thêm" nạp thêm đúng 1 trang (+24 -> 48 ô).
    more_btn = panel.media_list_host.findChild(QPushButton, "sharedMediaLoadMoreBtn")
    assert more_btn is not None
    more_btn.click()
    QApplication.processEvents()
    assert len(panel.media_list_host.findChildren(_SharedPhotoTile)) == 48

    # Lọc theo tháng 11 trên cột phải.
    panel.media_month_combo.setCurrentIndex(2)
    QApplication.processEvents()
    assert "1.000" in panel.media_count_label.text()

    # Chuyển tab File: chỉ dựng 15 dòng đầu và lọc nhanh theo tên.
    panel.media_files_btn.click()
    QApplication.processEvents()
    assert "1.500" in panel.media_count_label.text()
    panel.media_filter_edit.setText("report_0042")
    QApplication.processEvents()
    assert "1 file" in panel.media_count_label.text()

    # Mở hộp thoại ảo hóa "Xem tất cả" chứa trọn bộ 2.500 ảnh / 1.500 file / 600 liên kết.
    panel.media_photos_btn.click()
    panel.media_view_all_btn.click()
    QApplication.processEvents()
    dlg = panel._shared_dialog
    assert dlg is not None
    assert dlg.photo_model.rowCount() == 2500

    dlg.month_combo.setCurrentIndex(2)
    assert dlg.photo_model.rowCount() == 1000

    dlg.select_tab("files")
    assert dlg.row_model.rowCount() == 1500
    dlg.filter_edit.setText("report_1499")
    assert dlg.row_model.rowCount() == 1

    dlg.select_tab("links")
    dlg.filter_edit.clear()
    assert dlg.row_model.rowCount() == 600
    dlg.close()
