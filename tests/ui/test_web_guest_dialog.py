"""Kiểm thử tự động cho trang Chế độ khách qua trình duyệt (`teleport.ui.web_guest_page`)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PySide6.QtGui import QPixmap

from teleport.app.web_guest import GuestSessionInfo
from teleport.core.qr import encode_qr
from teleport.net.web_guest import GuestScope
from teleport.ui.web_guest_page import WebGuestPage, _load_web_font_bytes, qr_matrix_to_pixmap


def test_qr_matrix_to_pixmap_and_font_bytes(qtbot: pytest.FixtureRequest) -> None:
    """Chuyển đổi ma trận QR sang QPixmap và đọc được font tiêu đề cho Web UI."""
    matrix = encode_qr("http://192.168.1.5:7777/?token=abc")
    pix = qr_matrix_to_pixmap(matrix)
    assert isinstance(pix, QPixmap)
    assert not pix.isNull()
    assert pix.width() > 0 and pix.height() > 0
    font_bytes = _load_web_font_bytes()
    assert font_bytes is not None and len(font_bytes) > 1024


def test_web_guest_page_session_options_collapsed_and_wifi_qr(qtbot: pytest.FixtureRequest) -> None:
    """Mặt tiền trang Web Guest ẩn tùy chọn nâng cao mặc định và tạo được QR Wi-Fi."""
    page = WebGuestPage()
    qtbot.addWidget(page)  # type: ignore[attr-defined]
    page.show()

    # Tùy chọn phiên đóng mặc định để mặt tiền chỉ còn QR + địa chỉ + PIN
    assert page.options_panel.isHidden()
    assert not page.options_toggle_btn.isChecked()

    page.options_toggle_btn.setChecked(True)
    assert not page.options_panel.isHidden()

    # Tạo QR Wi-Fi trong khối tùy chọn
    page.wifi_qr_btn.setChecked(True)
    page.wifi_ssid_input.setText("CafeLAN")
    page.wifi_password_input.setText("secret123")
    page.wifi_generate_btn.click()
    assert not page.wifi_qr_label.pixmap().isNull()

    # Khởi động giả lập một phiên và kiểm tra hiển thị PIN + địa chỉ ngắn
    host = MagicMock()
    page.attach_host(host)
    info = GuestSessionInfo(
        token="tok123",
        port=7777,
        local_ip="192.168.1.10",
        url="http://192.168.1.10:7777/?token=tok123",
        qr_matrix=encode_qr("http://192.168.1.10:7777/?token=tok123"),
        qr_ascii="",
        qr_svg="",
        scope=GuestScope.BOTH,
        one_shot=False,
        short_url="http://192.168.1.10:7777",
        pin="123456",
    )
    page._on_session_started(info, [])
    assert page.short_url_label.text() == "http://192.168.1.10:7777"
    assert page.pin_label.text() == "123 456"
    page.close()


def test_web_guest_page_wave3_controls_links_and_layout(
    qtbot: pytest.FixtureRequest, tmp_path: object
) -> None:
    """Kiểm tra nút chép PIN, chọn IP/thời hạn, ẩn/hiện mật khẩu Wi-Fi, URL bấm được và bố cục hẹp."""
    from pathlib import Path

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage
    from PySide6.QtWidgets import QLabel, QLineEdit

    page = WebGuestPage()
    qtbot.addWidget(page)  # type: ignore[attr-defined]
    page.resize(820, 680)
    page.show()

    # 0 thiết bị -> tự thu cột trái; màn < 900 px -> hiện nút đóng/mở cột QR phải
    assert page.left_panel.isHidden()
    assert not page.right_panel_toggle_btn.isHidden()
    page.right_panel_toggle_btn.click()
    assert page.right_panel.isHidden()
    page.right_panel_toggle_btn.click()
    assert not page.right_panel.isHidden()

    # Mật khẩu Wi-Fi bật/tắt ẩn và checkbox Hidden SSID
    assert page.wifi_password_input.echoMode() == QLineEdit.EchoMode.Password
    page.wifi_password_toggle_btn.setChecked(True)
    assert page.wifi_password_input.echoMode() == QLineEdit.EchoMode.Normal
    page.wifi_hidden_check.setChecked(True)
    page.wifi_ssid_input.setText("HiddenNet")
    page.wifi_password_input.setText("pass1234")
    page.wifi_generate_btn.click()
    assert not page.wifi_qr_label.pixmap().isNull()

    # Khởi tạo phiên, kiểm tra chép PIN, đếm ngược, chọn IP
    host = MagicMock()
    page.attach_host(host)
    info = GuestSessionInfo(
        token="tok456",
        port=7777,
        local_ip="192.168.1.10",
        url="http://192.168.1.10:7777/?token=tok456",
        qr_matrix=encode_qr("http://192.168.1.10:7777/?token=tok456"),
        qr_ascii="",
        qr_svg="",
        scope=GuestScope.BOTH,
        one_shot=False,
        short_url="http://192.168.1.10:7777",
        pin="654321",
    )
    page._on_session_started(info, [])
    page._on_interfaces_loaded([("Wi-Fi", "192.168.1.10"), ("Ethernet", "10.0.0.5")])
    assert not page.ip_combo.isHidden()
    assert page.ip_combo.count() == 2
    assert not page.countdown_widget.isHidden()
    page._copy_pin()
    cb = QGuiApplication.clipboard()
    assert cb is not None and cb.text() == "654321"

    # Tin nhắn có URL hiển thị dạng RichText mở được trình duyệt
    page._on_text_received("Xem https://example.com/file nhé")
    labels = page.chat_list_widget.findChildren(QLabel)
    assert any(
        lbl.textFormat() == Qt.TextFormat.RichText and "https://example.com/file" in lbl.text()
        for lbl in labels
    )

    # Ảnh PC chia sẻ hiện ô thumbnail
    base = Path(str(tmp_path))
    img_path = base / "sample.png"
    img = QImage(32, 32, QImage.Format.Format_RGB32)
    img.fill(0xFF336699)
    assert img.save(str(img_path))
    assert page.add_shared_paths([img_path]) == 1
    assert page.shared_paths == (img_path,)
    page.close()


def test_web_guest_single_line_elided_filename_and_staging_tray(
    qtbot: pytest.FixtureRequest, tmp_path: object
) -> None:
    """Tên ảnh có dấu cách hiển thị 1 dòng gọn không xuống dòng và khay chờ gom 1 lượt chia sẻ."""
    from pathlib import Path

    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFrame, QLabel

    page = WebGuestPage()
    qtbot.addWidget(page)  # type: ignore[attr-defined]
    page.resize(1024, 700)
    page.show()

    base = Path(str(tmp_path))
    f1 = base / "Screenshot 2026-02-09 211420.png"
    f2 = base / "Screenshot 2026-02-11 150044.png"
    for f in (f1, f2):
        im = QImage(40, 40, QImage.Format.Format_RGB32)
        im.fill(0xFF228866)
        assert im.save(str(f))

    # 1 ảnh đơn: tên không wordWrap, nút Bỏ gọn trong bong bóng.
    assert page.add_shared_paths([f1]) == 1
    shared_frame = page.chat_list_widget.findChild(QFrame, "webGuestSharedRow")
    assert shared_frame is not None
    name_labels = [lbl for lbl in shared_frame.findChildren(QLabel) if lbl.text() == f1.name]
    assert len(name_labels) == 1
    assert not name_labels[0].wordWrap()

    # Xếp chờ 2 ảnh rồi bấm Gửi -> gom chung 1 lượt (nhóm >= 2 ảnh).
    page.remove_shared_path(f1)
    assert page.stage_paths([f1, f2]) == 2
    assert not page.staging_tray.isHidden()
    assert page.staged_paths() == (f1, f2)
    page._send_text()
    assert page.staging_tray.isHidden()
    assert page.shared_paths == (f1, f2)
    group_frame = page.chat_list_widget.findChild(QFrame, "webGuestSharedGroupRow")
    assert group_frame is not None
    page.close()
