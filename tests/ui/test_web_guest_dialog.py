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
    """Ảnh đơn/nhóm ảnh hiển thị không viền, file thường tên 1 dòng và nút tròn nằm ngoài bong bóng."""
    from pathlib import Path

    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFrame, QLabel, QPushButton

    page = WebGuestPage()
    qtbot.addWidget(page)  # type: ignore[attr-defined]
    page.resize(1024, 700)
    page.show()

    base = Path(str(tmp_path))
    doc = base / "Bao cao 2026-02-09 final.pdf"
    doc.write_bytes(b"%PDF-1.4\n0")
    f1 = base / "Screenshot 2026-02-09 211420.png"
    f2 = base / "Screenshot 2026-02-11 150044.png"
    for f in (f1, f2):
        im = QImage(40, 40, QImage.Format.Format_RGB32)
        im.fill(0xFF228866)
        assert im.save(str(f))

    # File thường: thẻ file pastel bo góc đồng bộ Peer Chat, 1 nút ⋯ ẩn mặc định gom thao tác vào menu.
    assert page.add_shared_paths([doc]) == 1
    doc_frame = page.chat_list_widget.findChild(QFrame, "webGuestSharedRow")
    assert doc_frame is not None
    doc_card = doc_frame.findChild(QLabel, "webGuestSingleFile")
    assert doc_card is not None
    assert doc.name in doc_card.accessibleName()
    more_btn = doc_frame.findChild(QPushButton, "webGuestSingleMoreBtn")
    assert more_btn is not None and more_btn.width() == 28 and more_btn.height() == 28
    assert doc_frame._actions_bar is not None and doc_frame._actions_bar.isHidden()
    doc_menu_texts = [
        a.text().replace("&", "") for a in doc_frame.build_actions_menu().actions() if not a.isSeparator()
    ]
    assert "Bỏ" in doc_menu_texts
    page.remove_shared_path(doc)

    # 1 ảnh đơn: hiển thị ảnh không viền đồng bộ Peer Chat, menu ⋯ có Sao chép ảnh & Bỏ.
    assert page.add_shared_paths([f1]) == 1
    shared_frame = page.chat_list_widget.findChild(QFrame, "webGuestSharedRow")
    assert shared_frame is not None
    assert shared_frame.findChild(QLabel, "webGuestSinglePhoto") is not None
    assert shared_frame.findChild(QPushButton, "webGuestSingleMoreBtn") is not None
    img_menu_texts = [
        a.text().replace("&", "") for a in shared_frame.build_actions_menu().actions() if not a.isSeparator()
    ]
    assert "Sao chép ảnh" in img_menu_texts
    assert "Bỏ" in img_menu_texts

    # Xếp chờ 2 ảnh rồi bấm Gửi -> gom chung 1 lượt (nhóm >= 2 ảnh, lưới ảnh không viền).
    page.remove_shared_path(f1)
    assert page.stage_paths([f1, f2]) == 2
    assert not page.staging_tray.isHidden()
    assert page.staged_paths() == (f1, f2)
    page._send_text()
    assert page.staging_tray.isHidden()
    assert page.shared_paths == (f1, f2)
    group_frame = page.chat_list_widget.findChild(QFrame, "webGuestSharedGroupRow")
    assert group_frame is not None
    assert group_frame.findChild(QPushButton, "webGuestToggleSharedGroupBtn") is not None
    grp_menu_texts = [
        a.text().replace("&", "") for a in group_frame.build_actions_menu().actions() if not a.isSeparator()
    ]
    assert "Bỏ tất cả" in grp_menu_texts
    page.close()


def test_web_guest_resend_same_photos_and_independent_remove(
    qtbot: pytest.FixtureRequest, tmp_path: object
) -> None:
    """Gửi lại ảnh đã gửi trước đó tạo bong bóng mới độc lập, không bị mất khỏi khay đính kèm."""
    from pathlib import Path

    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFrame

    page = WebGuestPage()
    qtbot.addWidget(page)  # type: ignore[attr-defined]
    page.resize(1024, 700)
    page.show()

    base = Path(str(tmp_path))
    f1 = base / "pic_a.png"
    f2 = base / "pic_b.png"
    for f, color in ((f1, 0xFF2255AA), (f2, 0xFFCC6633)):
        im = QImage(48, 48, QImage.Format.Format_RGB32)
        im.fill(color)
        assert im.save(str(f))

    # Lượt 1: gửi 2 ảnh
    assert page.stage_paths([f1, f2]) == 2
    page._send_text()
    assert page.staging_tray.isHidden()
    assert page.shared_paths == (f1, f2)

    # Lượt 2: chọn lại chính 2 ảnh đó rồi bấm Gửi -> không bị nuốt hay biến mất
    assert page.stage_paths([f1, f2]) == 2
    page._send_text()
    assert page.staging_tray.isHidden()
    assert page.shared_paths == (f1, f2, f1, f2)
    groups = [
        w for w in page.chat_list_widget.findChildren(QFrame) if w.objectName() == "webGuestSharedGroupRow"
    ]
    assert len(groups) == 2

    # Gỡ nhóm thứ 2 qua mục "Bỏ tất cả" trong menu ⋯ -> nhóm thứ 1 vẫn giữ nguyên
    [rm_act] = [
        a for a in groups[1].build_actions_menu().actions() if a.text().replace("&", "") == "Bỏ tất cả"
    ]
    rm_act.trigger()
    assert page.shared_paths == (f1, f2)
    groups_after = [
        w for w in page.chat_list_widget.findChildren(QFrame) if w.objectName() == "webGuestSharedGroupRow"
    ]
    assert len(groups_after) == 1
    page.close()


def test_web_guest_photo_group_opens_album_grid_and_single_opens_image(
    qtbot: pytest.FixtureRequest, tmp_path: object
) -> None:
    """Bấm nhóm nhiều ảnh mở tab lưới toàn bộ ảnh; bấm ảnh đơn mở thẳng ảnh đó."""
    from pathlib import Path

    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFrame, QLabel

    from teleport.ui.chat_bubbles_base import _ThumbGrid, _ThumbLabel

    page = WebGuestPage()
    qtbot.addWidget(page)  # type: ignore[attr-defined]
    page.resize(1100, 720)
    page.show()

    base = Path(str(tmp_path))
    imgs: list[Path] = []
    for i in range(11):
        p = base / f"img_{i:02d}.png"
        im = QImage(64, 64, QImage.Format.Format_RGB32)
        im.fill(0xFF204060 + i * 0x0A0804)
        assert im.save(str(p))
        imgs.append(p)

    # 1 ảnh đơn -> bấm vào mở thẳng ảnh (view_stack index 0)
    assert page.add_shared_paths([imgs[0]]) == 1
    single_row = page.chat_list_widget.findChild(QFrame, "webGuestSharedRow")
    assert single_row is not None
    thumb = single_row.findChild(QLabel, "webGuestSinglePhoto")
    assert isinstance(thumb, _ThumbLabel)
    thumb.clicked.emit()
    dlg_single = page._preview_dialog
    assert dlg_single is not None
    assert dlg_single.view_stack.currentIndex() == 0
    assert dlg_single.current_path == imgs[0]
    dlg_single.close()

    # Nhóm 10 ảnh (+2 trên lưới 8 ô) -> bấm vào mở tab "Tất cả ảnh" hiển thị đủ 10 ảnh
    batch = imgs[1:]
    assert page.add_shared_paths(batch) == 10
    group_row = page.chat_list_widget.findChild(QFrame, "webGuestSharedGroupRow")
    assert group_row is not None
    grid = group_row.findChild(_ThumbGrid)
    assert grid is not None
    grid.tile_clicked.emit(batch[0])
    dlg_album = page._preview_dialog
    assert dlg_album is not None
    assert dlg_album.view_stack.currentIndex() == 1
    assert dlg_album.grid_button.isChecked()
    assert len(dlg_album._paths) == 10

    # Xóa 1 ảnh ngay trong tab lưới -> còn 9 ảnh trong dialog và 10 ảnh tổng cộng trên trang
    dlg_album._delete_path(batch[0])
    assert len(dlg_album._paths) == 9
    assert len(page.shared_paths) == 10
    dlg_album.close()

    # Menu ⋯ mở hộp thoại danh sách tệp riêng (không làm bong bóng phình to gây giật khung chat)
    group_row2 = page.chat_list_widget.findChild(QFrame, "webGuestSharedGroupRow")
    assert group_row2 is not None
    [list_act] = [
        a
        for a in group_row2.build_actions_menu().actions()
        if a.text().replace("&", "").startswith("Xem danh sách")
    ]
    list_act.trigger()
    list_dlg = page._group_list_dialog
    assert list_dlg is not None and list_dlg.objectName() == "webGuestGroupFilesDialog"
    rows = [w for w in list_dlg.findChildren(QFrame) if w.objectName() == "groupFileRow"]
    assert len(rows) == 9
    # Tab chi tiết ảnh có nút "Sao chép ảnh" trực tiếp trên dòng ảnh
    from PySide6.QtWidgets import QPushButton

    assert rows[0].findChild(QPushButton, "groupFileCopyImageBtn") is not None
    list_dlg.close()

    # Chia sẻ 1 file đơn lẻ (ví dụ .ai) cũng có menu ⋯ mở hộp thoại chi tiết tệp đồng bộ
    ai_file = tmp_path / "aophong.ai"
    ai_file.write_bytes(b"%!PS-Adobe-3.0")
    page.add_shared_paths([ai_file])
    single_row = page.chat_list_widget.findChild(QFrame, "webGuestSharedRow")
    assert single_row is not None
    [detail_act] = [
        a
        for a in single_row.build_actions_menu().actions()
        if a.text().replace("&", "") == "Xem chi tiết tệp"
    ]
    detail_act.trigger()
    single_dlg = page._group_list_dialog
    assert single_dlg is not None and single_dlg.objectName() == "webGuestGroupFilesDialog"
    single_rows = [w for w in single_dlg.findChildren(QFrame) if w.objectName() == "groupFileRow"]
    assert len(single_rows) == 1
    assert single_dlg.title_label.text() == "Chi tiết tệp chia sẻ"
    single_dlg.close()

    # Bảng màu và _TeleportStyle vẽ QToolTip rõ màu ở cả Sáng/Tối (tránh nền đen chữ đen trên Windows)
    from PySide6.QtGui import QPalette

    from teleport.ui import theme

    for dark in (False, True):
        pal = theme.palette(dark)
        tok = theme.tokens(dark)
        assert pal.color(QPalette.ColorRole.ToolTipBase) == tok.surface_raised
        assert pal.color(QPalette.ColorRole.ToolTipText) == tok.text
    page.close()


def test_web_guest_callbacks_suppress_runtime_error_after_delete(
    qapp, qtbot, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mọi callback từ luồng nền/asyncio đều không làm crash `RuntimeError` nếu `WebGuestPage` đã bị hủy."""
    import asyncio
    from pathlib import Path

    import shiboken6

    from teleport.ui import web_guest_session as wgs

    captured_kwargs: dict[str, object] = {}

    class _FakeManager:
        def __init__(self, **kwargs: object) -> None:
            captured_kwargs.update(kwargs)

        def available_interfaces(self) -> list[tuple[str, str]]:
            return [("Wi-Fi", "192.168.1.10")]

        async def start_session(self, **_kw: object) -> GuestSessionInfo:
            return GuestSessionInfo(
                token="tok",
                port=7777,
                local_ip="192.168.1.10",
                url="http://192.168.1.10:7777/?token=tok",
                qr_matrix=encode_qr("http://192.168.1.10:7777/?token=tok"),
                qr_ascii="",
                qr_svg="",
                scope=GuestScope.BOTH,
                one_shot=False,
                short_url="http://192.168.1.10:7777",
                pin="111222",
            )

        def set_peer_upload_dir(self, _pid: str, _pdir: Path) -> None:
            pass

        def shared_files_snapshot(self) -> list[tuple[str, str, Path, int, bool]]:
            return []

    monkeypatch.setattr(wgs, "WebGuestManager", _FakeManager)

    submitted: list[tuple[object, object]] = []

    class _FakeHost:
        def submit(self, coro_fn: object, on_done: object = None) -> None:
            submitted.append((coro_fn, on_done))

        def call(self, fn: object, on_done: object = None) -> None:
            del fn, on_done

    class _FakeNode:
        name = "MayPC"
        create_subfolder = False
        _guest_manager: object = None

        class transfers:
            receive_dir = tmp_path

        async def stop_guest_session(self) -> None:
            pass

    page = WebGuestPage()
    page.attach_host(_FakeHost())  # type: ignore[arg-type]
    page._start_host_session()
    assert len(submitted) == 1
    coro_fn, on_done = submitted[0]

    # Chạy coroutine khởi tạo trên vòng lặp tạm để đăng ký đầy đủ 12 callback vào _FakeManager.
    result = asyncio.run(coro_fn(_FakeNode()))  # type: ignore[operator]

    # Giả lập tình huống widget bị hủy (hoặc emit ném RuntimeError ngay trong lúc callback tới).
    shiboken6.delete(page)
    assert not shiboken6.isValid(page)

    captured_kwargs["on_upload_progress"]("a.bin", 1, 10)  # type: ignore[operator]
    captured_kwargs["on_upload_request"]("u1", "p1", "Phone", "a.bin", 10)  # type: ignore[operator]
    captured_kwargs["on_peer_upload_complete"]("p1", "Phone", "a.bin", 10, tmp_path / "a.bin")  # type: ignore[operator]
    captured_kwargs["on_peer_upload_aborted"]("p1", "a.bin", "cancel")  # type: ignore[operator]
    captured_kwargs["on_peer_text_received"]("p1", "Phone", "hi")  # type: ignore[operator]
    captured_kwargs["on_peers_changed"]([])  # type: ignore[operator]
    captured_kwargs["on_session_timeout"]()  # type: ignore[operator]
    captured_kwargs["on_clients_changed"](1)  # type: ignore[operator]
    captured_kwargs["on_download_start"]("f1", "a.bin", "p1", 10)  # type: ignore[operator]
    captured_kwargs["on_download_progress"]("f1", "p1", 5, 10)  # type: ignore[operator]
    captured_kwargs["on_download_complete"]("f1", "a.bin", "p1", 10)  # type: ignore[operator]
    captured_kwargs["on_session_extended"](300.0)  # type: ignore[operator]
    on_done(result)  # type: ignore[operator]


def test_app_shutdown_stops_web_guest_before_host_stop(
    qapp, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`GuiApp.shutdown()` dừng phiên Web Guest TRƯỚC khi gọi `host.stop()` để không rò socket."""
    from teleport.ui.app import GuiApp

    cfg = tmp_path / "cfg"
    cfg.mkdir()
    app_ctrl = GuiApp(qapp, cfg)
    order: list[str] = []

    class _FakeHost:
        running = False

        def stop(self) -> None:
            order.append("host.stop")

        def join(self, _timeout: float = 0.0) -> bool:
            order.append("host.join")
            return True

        def call(self, _fn: object, _on_done: object = None) -> None:
            pass

        def submit(self, _fn: object, _on_done: object = None) -> None:
            pass

    app_ctrl.host = _FakeHost()  # type: ignore[assignment]
    orig_stop_session = app_ctrl.web_guest_page.stop_session

    def _tracked_stop_session() -> None:
        order.append("web_guest.stop_session")
        orig_stop_session()

    monkeypatch.setattr(app_ctrl.web_guest_page, "stop_session", _tracked_stop_session)
    try:
        app_ctrl.shutdown()
    finally:
        app_ctrl.window.hide()
        app_ctrl.window.deleteLater()
        qapp.processEvents()

    assert "web_guest.stop_session" in order
    assert "host.stop" in order
    assert order.index("web_guest.stop_session") < order.index("host.stop")
