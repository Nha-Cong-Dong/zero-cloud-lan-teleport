"""Kiểm thử hộp thoại kết nối trực tiếp (`teleport.ui.direct_link_dialog.DirectLinkDialog`)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from teleport.core.direct_link import DirectEndpoint, encode_direct_uri
from teleport.ui.direct_link_dialog import DirectLinkDialog

_SAMPLE_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
    '<rect width="24" height="24" fill="#ffffff"/>'
    '<rect x="4" y="4" width="16" height="16" fill="#000000"/>'
    "</svg>"
)


def _sample_endpoint(ssid: str = "ZCL-Direct-A1") -> DirectEndpoint:
    return DirectEndpoint(
        ssid=ssid,
        passphrase="password1234",
        ipv4="192.168.49.1",
        port=47474,
    )


class _FakeDirectHost:
    """Giả lập `NodeHost` giữ hàng đợi `call`/`submit` để điều khiển thứ tự callback tùy ý."""

    def __init__(self) -> None:
        self.calls: list[tuple[Callable[..., Any], Callable[[Any], None] | None]] = []
        self.submits: list[tuple[Callable[..., Any], Callable[[Any], None] | None]] = []
        self.stop_reasons: list[str] = []

    def call(self, fn: Callable[..., Any], on_done: Callable[[Any], None] | None = None) -> None:
        self.calls.append((fn, on_done))

    def submit(self, coro_fn: Callable[..., Any], on_done: Callable[[Any], None] | None = None) -> None:
        self.submits.append((coro_fn, on_done))

    def run_stop_submits(self) -> None:
        """Chạy mọi coroutine dừng đã gửi (on_done is None) để ghi nhận `stop_direct_mode`."""
        reasons = self.stop_reasons

        class _Node:
            async def stop_direct_mode(self, reason: str) -> None:
                reasons.append(reason)

        remaining = []
        for coro_fn, on_done in self.submits:
            if on_done is None:
                asyncio.run(coro_fn(_Node()))
            else:
                remaining.append((coro_fn, on_done))
        self.submits = remaining


def test_direct_link_independent_sequences_do_not_drop_callbacks_or_lock_buttons(qapp, qtbot) -> None:
    """Tách `_host_seq`/`_scan_seq`/`_connect_seq`: quét USB xen ngang không làm rơi callback host/connect."""
    host = _FakeDirectHost()
    dlg = DirectLinkDialog(host)  # type: ignore[arg-type]
    qtbot.addWidget(dlg)
    dlg.show()

    # 1) Bắt đầu phát Wi-Fi tạm -> trong lúc chờ, refresh_usb_status() chạy xen ngang.
    dlg._start_host_btn.click()
    assert not dlg._start_host_btn.isEnabled()
    assert dlg._stop_host_btn.isEnabled()
    assert len(host.submits) == 1
    _host_coro, host_done = host.submits.pop(0)

    dlg.refresh_usb_status()
    _scan_fn, scan_done = host.calls[-1]
    assert scan_done is not None
    scan_done(("192.168.42.10",))
    assert "192.168.42.10" in dlg._usb_banner.text()

    # Callback host về sau -> KHÔNG bị bỏ rơi dù _scan_seq vừa tăng.
    ep = _sample_endpoint()
    assert host_done is not None
    host_done((ep, _SAMPLE_SVG))
    assert dlg._host_running is True
    assert dlg._uri_field.text() == encode_direct_uri(ep)
    assert dlg._copy_uri_btn.isEnabled()
    assert dlg._stop_host_btn.isEnabled()

    # 2) Kết nối client -> trong lúc chờ, refresh_usb_status() chạy xen ngang -> nút Kết nối vẫn mở lại.
    dlg._client_uri_input.setText(encode_direct_uri(ep))
    dlg._connect_btn.click()
    assert not dlg._connect_btn.isEnabled()
    _conn_coro, conn_done = host.submits.pop(0)

    dlg.refresh_usb_status()
    assert conn_done is not None
    conn_done(RuntimeError("Không tìm thấy Wi-Fi tạm"))
    assert dlg._connect_btn.isEnabled()
    assert "Không tìm thấy Wi-Fi tạm" in dlg._status_label.text()

    dlg.close()


def test_direct_link_stop_and_close_while_starting_prevents_hotspot_leak(qapp, qtbot) -> None:
    """Dừng hoặc đóng hộp thoại trong lúc đang bật Wi-Fi tạm phải dọn điểm phát nếu callback về trễ."""
    host = _FakeDirectHost()
    dlg = DirectLinkDialog(host)  # type: ignore[arg-type]
    qtbot.addWidget(dlg)
    dlg.show()

    # Trường hợp 1: Bấm "Dừng phát" ngay khi đang khởi tạo điểm phát.
    dlg._start_host_btn.click()
    _host_coro, host_done = host.submits.pop(0)
    dlg._stop_host_btn.click()
    host.run_stop_submits()
    assert "user_stopped" in host.stop_reasons
    assert dlg._start_host_btn.isEnabled()
    assert not dlg._stop_host_btn.isEnabled()

    # Điểm phát vừa khởi tạo xong về trễ -> phải tự gửi lệnh dừng để không rò Wi-Fi tạm.
    assert host_done is not None
    host_done((_sample_endpoint(), _SAMPLE_SVG))
    host.run_stop_submits()
    assert "canceled_while_starting" in host.stop_reasons
    assert dlg._host_running is False
    assert dlg._start_host_btn.isEnabled()

    # Trường hợp 2: Đóng hộp thoại khi đang khởi tạo điểm phát -> gửi lệnh dừng và mở lại bình thường.
    host.stop_reasons.clear()
    dlg._start_host_btn.click()
    _host_coro2, host_done2 = host.submits.pop(0)
    dlg.close()
    host.run_stop_submits()
    assert "user_stopped" in host.stop_reasons
    assert host_done2 is not None
    host_done2((_sample_endpoint("ZCL-Direct-B2"), _SAMPLE_SVG))
    host.run_stop_submits()
    assert "canceled_while_starting" in host.stop_reasons

    # Mở lại hộp thoại (WA_DeleteOnClose=False) hoạt động sạch sẽ, không bị kẹt cờ _closed.
    dlg.show()
    assert dlg._closed is False
    assert dlg._start_host_btn.isEnabled()
    assert dlg._connect_btn.isEnabled()
    dlg._start_host_btn.click()
    _host_coro3, host_done3 = host.submits.pop(0)
    assert host_done3 is not None
    host_done3((_sample_endpoint("ZCL-Direct-C3"), _SAMPLE_SVG))
    assert dlg._host_running is True
    assert "ZCL-Direct-C3" in dlg._status_label.text()
    dlg.close()
