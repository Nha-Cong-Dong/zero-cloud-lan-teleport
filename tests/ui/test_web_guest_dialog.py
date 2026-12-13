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
