"""Kiểm thử tự động cho hộp thoại Chế độ khách (teleport.ui.web_guest_dialog)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from teleport.app.web_guest import GuestSessionInfo
from teleport.core.qr import encode_qr, render_ascii, render_svg
from teleport.net.web_guest import GuestScope
from teleport.ui.web_guest_dialog import WebGuestDialog, qr_matrix_to_pixmap


def test_qr_matrix_to_pixmap(qapp: object) -> None:
    matrix = encode_qr("http://192.168.1.5:8080")
    pixmap = qr_matrix_to_pixmap(matrix, module_size=4, border=2)
    assert not pixmap.isNull()
    assert pixmap.width() > 0
    assert pixmap.height() == pixmap.width()


def test_web_guest_dialog_ui(qtbot: pytest.FixtureRequest) -> None:
    mock_node = MagicMock()
    mock_node.guest_session_info = None

    dialog = WebGuestDialog(node=mock_node)
    dialog.show()

    url = "http://192.168.1.15:54321/?token=abc123xyz"
    matrix = encode_qr(url)
    info = GuestSessionInfo(
        token="abc123xyz",
        port=54321,
        local_ip="192.168.1.15",
        url=url,
        qr_matrix=matrix,
        qr_ascii=render_ascii(matrix),
        qr_svg=render_svg(matrix),
    )

    dialog.set_session_info(info)

    assert dialog.url_label.text() == url
    assert not dialog.qr_label.pixmap().isNull()

    # Thử copy URL
    dialog._copy_url()
    assert "Đã chép" in dialog.copy_btn.text()

    # Thử cập nhật tiến độ
    dialog.update_progress("photo.jpg", 500, 1000)
    assert dialog.progress_container.isVisible()
    assert dialog.progress_bar.value() == 50
    assert "photo.jpg" in dialog.progress_label.text()

    # Thử sự kiện hoàn tất nhận
    dialog.upload_completed.emit("photo.jpg", 1000, "/tmp/photo.jpg")
    assert dialog.progress_bar.value() == 100
    assert "Đã nhận thành công" in dialog.progress_label.text()

    dialog.accept()


def test_web_guest_dialog_with_host(qtbot: pytest.FixtureRequest) -> None:
    mock_host = MagicMock()
    mock_host.running = True

    dialog = WebGuestDialog(host=mock_host)
    assert mock_host.submit.called

    dialog.session_failed.emit("Cổng mạng bị chiếm")
    assert "Cổng mạng bị chiếm" in dialog.subtitle.text()

    dialog.close()


def test_web_guest_dialog_scope_text_and_wifi_qr(qtbot: pytest.FixtureRequest) -> None:
    mock_node = MagicMock()
    mock_node._guest_manager = MagicMock()
    mock_host = MagicMock()
    mock_host.running = True

    # Phần scope & one-shot khởi động lại phiên khi đổi lựa chọn
    dialog = WebGuestDialog(host=mock_host)
    qtbot.addWidget(dialog)
    dialog.show()
    initial_calls = mock_host.submit.call_count
    assert initial_calls >= 1

    idx = dialog.scope_combo.findData(GuestScope.SEND_ONLY)
    assert idx >= 0
    dialog.scope_combo.setCurrentIndex(idx)
    dialog.one_shot_check.setChecked(True)
    assert mock_host.submit.call_count >= initial_calls + 2

    # Gửi chữ qua host.call và nhận chữ từ signal text_received
    dialog.text_input.setText("https://local.test")
    dialog.send_text_btn.click()
    assert mock_host.call.called
    assert dialog.text_input.text() == ""

    dialog.text_received.emit("Ghi chú từ điện thoại")
    assert dialog.received_text_container.isVisible()
    assert "Ghi chú từ điện thoại" in dialog.received_text_label.text()

    # Bảng Wi-Fi QR nội tuyến
    assert not dialog.wifi_panel.isVisible()
    dialog.wifi_qr_btn.click()
    assert dialog.wifi_panel.isVisible()
    dialog.wifi_ssid_input.setText("Teleport-WiFi")
    dialog.wifi_password_input.setText("12345678")
    dialog.wifi_generate_btn.click()
    assert not dialog.wifi_qr_label.pixmap().isNull()

    dialog.close()

    # Test node trực tiếp không qua host
    direct = WebGuestDialog(node=mock_node)
    qtbot.addWidget(direct)
    direct.text_input.setText("Gửi trực tiếp")
    direct.send_text_btn.click()
    mock_node._guest_manager.send_text.assert_called_once_with("Gửi trực tiếp")
    direct.close()


def test_web_guest_page_non_blocking_workflow(qtbot: pytest.FixtureRequest, tmp_path) -> None:
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent
    from PySide6.QtWidgets import QPushButton

    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True

    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.show()

    f_txt = tmp_path / "doc.txt"
    f_txt.write_text("xin chao", encoding="utf-8")
    f_exe = tmp_path / "tool.exe"
    f_exe.write_bytes(b"MZ")
    folder = tmp_path / "photos"
    folder.mkdir()

    # Kéo thả tệp & thư mục vào trang
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(f_txt)), QUrl.fromLocalFile(str(folder))])
    drop_ev = QDropEvent(
        QPointF(10.0, 10.0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    page.dropEvent(drop_ev)
    assert set(page.shared_paths) == {f_txt, folder}

    # Đảm bảo phiên khởi động không chặn và nhận GuestSessionInfo
    page.ensure_started()
    assert mock_host.submit.called
    url = "http://192.168.1.20:51234/?token=tok2"
    matrix = encode_qr(url)
    info = GuestSessionInfo(
        token="tok2",
        port=51234,
        local_ip="192.168.1.20",
        url=url,
        qr_matrix=matrix,
        qr_ascii=render_ascii(matrix),
        qr_svg=render_svg(matrix),
        short_url="http://192.168.1.20:51234",
        pin="482910",
    )
    page.session_started.emit(info, [("id-txt", f_txt, False), ("id-dir", folder, True)])
    assert not hasattr(page, "url_label")
    assert not hasattr(page, "copy_btn")
    assert page.short_url_label.text() == "http://192.168.1.20:51234"
    assert page.pin_label.text() == "482 910"
    assert page.short_access_box.isVisibleTo(page)
    assert page.copy_short_btn.isEnabled()

    # Gỡ 1 tệp đang chia sẻ
    page.remove_shared_path(f_txt)
    assert page.shared_paths == (folder,)
    assert mock_host.call.called

    # Đổi scope khi đang chạy -> cảnh báo QR cũ hết hạn + gọi submit khởi động lại
    submits_before = mock_host.submit.call_count
    idx = page.scope_combo.findData(GuestScope.SEND_ONLY)
    assert idx >= 0
    page.scope_combo.setCurrentIndex(idx)
    assert page.info_bar.is_open
    assert mock_host.submit.call_count > submits_before

    # Nhận 1 tệp an toàn (.txt) -> có nút Mở file + Hiện trong thư mục
    page.upload_completed.emit("doc.txt", 8, str(f_txt))
    open_btns = page.received_list_widget.findChildren(QPushButton, "webGuestOpenReceivedBtn")
    reveal_btns = page.received_list_widget.findChildren(QPushButton, "webGuestRevealReceivedBtn")
    assert len(open_btns) == 1
    assert len(reveal_btns) == 1

    # Nhận 1 tệp thực thi (.exe) -> không thêm nút Mở file cho .exe
    page.upload_completed.emit("tool.exe", 2, str(f_exe))
    open_btns2 = page.received_list_widget.findChildren(QPushButton, "webGuestOpenReceivedBtn")
    reveal_btns2 = page.received_list_widget.findChildren(QPushButton, "webGuestRevealReceivedBtn")
    assert len(open_btns2) == 1
    assert len(reveal_btns2) == 2

    # Tin nhắn 2 chiều + nút Chép chữ
    page.text_input.setText("Lien ket thu")
    page.send_text_btn.click()
    page.text_received.emit("Tra loi tu dien thoai")
    assert len(page.text_entries) == 2
    copy_item_btns = page.text_list_widget.findChildren(QPushButton, "webGuestCopyTextItemBtn")
    assert len(copy_item_btns) == 2

    page.stop_session()
    assert not page.session_active
    page.close_dialogs()


def test_web_guest_page_clients_status_sounds_and_drop(
    qtbot: pytest.FixtureRequest, tmp_path, monkeypatch
) -> None:
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent

    from teleport.ui import sounds
    from teleport.ui.sounds import SoundCue
    from teleport.ui.web_guest_page import WebGuestPage

    played: list[SoundCue] = []
    monkeypatch.setattr(sounds, "play", lambda cue: played.append(cue) or True)

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.show()

    # Chưa khởi động phiên: hiện minh họa thay cho QR
    assert page.idle_illustration.isVisibleTo(page)
    assert not page.qr_label.isVisibleTo(page)

    page.ensure_started()
    url = "http://192.168.1.20:51234/?token=tok3"
    matrix = encode_qr(url)
    info = GuestSessionInfo(
        token="tok3",
        port=51234,
        local_ip="192.168.1.20",
        url=url,
        qr_matrix=matrix,
        qr_ascii=render_ascii(matrix),
        qr_svg=render_svg(matrix),
    )
    page.session_started.emit(info, [])
    assert page.qr_label.isVisibleTo(page)
    assert not page.idle_illustration.isVisibleTo(page)
    assert page.status_badge.isVisibleTo(page)

    # Khách kết nối 0 -> 1 phát GUEST_CONNECTED
    page.clients_changed.emit(1)
    assert SoundCue.GUEST_CONNECTED in played

    # Kéo thả file phát DROP_LOCK và tắt DropOverlay
    f_txt = tmp_path / "drop.txt"
    f_txt.write_text("ok", encoding="utf-8")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(f_txt))])
    pos = QPointF(page.rect().center())
    enter = QDragEnterEvent(
        pos,
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    page.dragEnterEvent(enter)
    assert enter.isAccepted()
    assert page._drop_overlay.shown
    drop = QDropEvent(
        pos,
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    page.dropEvent(drop)
    assert not page._drop_overlay.shown
    assert SoundCue.DROP_LOCK in played

    # Tải lên xong phát TRANSFER_DONE
    page.upload_completed.emit("drop.txt", 2, str(f_txt))
    assert SoundCue.TRANSFER_DONE in played

    page.stop_session()
    page.close_dialogs()


def test_web_guest_page_separates_chats_per_peer(qtbot: pytest.FixtureRequest, tmp_path) -> None:
    """WebGuestPage phải tách riêng khung chat và huy hiệu chưa đọc cho từng thiết bị kết nối."""
    from PySide6.QtWidgets import QLabel, QPushButton

    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.show()
    page.ensure_started()

    page.peers_changed.emit(
        [
            {"id": "peer_a", "name": "Edge · Windows", "ip": "192.168.1.10", "online": True},
            {"id": "peer_b", "name": "Chrome · Android", "ip": "192.168.1.11", "online": True},
        ]
    )

    peer_btns = page.peer_list_widget.findChildren(QPushButton, "webGuestPeerItemBtn")
    assert len(peer_btns) == 2
    assert page.chat_peer_title.text() == "Edge · Windows"

    # Gửi và nhận tin nhắn ở peer_a (đang mở)
    page.text_input.setText("Chào Edge")
    page.send_text_btn.click()
    page.peer_text_received.emit("peer_a", "Edge · Windows", "Edge đáp")

    # Thiết bị B gửi tin & tệp trong lúc đang xem thiết bị A -> KHÔNG đổ chung vào chat của A
    f_b = tmp_path / "tu_android.txt"
    f_b.write_text("android", encoding="utf-8")
    page.peer_text_received.emit("peer_b", "Chrome · Android", "Tin riêng từ Android")
    page.peer_upload_completed.emit("peer_b", "Chrome · Android", "tu_android.txt", 7, str(f_b))

    labels_a = [lbl.text() for lbl in page.chat_list_widget.findChildren(QLabel)]
    assert any("Chào Edge" in txt for txt in labels_a)
    assert any("Edge đáp" in txt for txt in labels_a)
    assert not any("Tin riêng từ Android" in txt for txt in labels_a)
    assert not any("tu_android.txt" in txt for txt in labels_a)

    # Cột trái hiện số tin chưa đọc trên thiết bị B
    peer_btns = page.peer_list_widget.findChildren(QPushButton, "webGuestPeerItemBtn")
    assert "(2)" in peer_btns[1].text()

    # Chuyển sang thiết bị B -> hiện đúng luồng chat của B, xóa số chưa đọc và ẩn tin của A
    peer_btns[1].click()
    assert page.chat_peer_title.text() == "Chrome · Android"
    labels_b = [lbl.text() for lbl in page.chat_list_widget.findChildren(QLabel)]
    assert any("Tin riêng từ Android" in txt for txt in labels_b)
    assert any("tu_android.txt" in txt for txt in labels_b)
    assert not any("Chào Edge" in txt for txt in labels_b)
    peer_btns_after = page.peer_list_widget.findChildren(QPushButton, "webGuestPeerItemBtn")
    assert "(2)" not in peer_btns_after[1].text()

    page.stop_session()
    page.close_dialogs()


def test_web_guest_page_auto_accept_toggle_and_approval_cards(qtbot: pytest.FixtureRequest, tmp_path) -> None:
    """Toggle `Tự động nhận file` không khởi động lại phiên và thẻ chờ hỗ trợ Chấp nhận/Từ chối."""
    from PySide6.QtWidgets import QFrame, QLabel, QPushButton

    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.show()
    page.ensure_started()

    assert page.auto_accept_check.isChecked() is True
    submits_before = mock_host.submit.call_count
    calls_before = mock_host.call.call_count

    # Tắt tự động nhận file -> KHÔNG khởi động lại phiên, chỉ gọi host.call cập nhật
    page.auto_accept_check.setChecked(False)
    assert page.auto_accept_check.isChecked() is False
    assert mock_host.submit.call_count == submits_before
    assert not page.info_bar.is_open
    assert mock_host.call.call_count == calls_before + 1

    # 1. Yêu cầu đầu tiên -> Từ chối
    page.upload_requested.emit("up-1", "peer_a", "Edge · Windows", "tu_choi.zip", 2048)
    accept_btns = page.chat_list_widget.findChildren(QPushButton, "webGuestAcceptUploadBtn")
    reject_btns = page.chat_list_widget.findChildren(QPushButton, "webGuestRejectUploadBtn")
    assert len(accept_btns) == 1
    assert len(reject_btns) == 1

    reject_btns[0].click()
    assert mock_host.call.call_count == calls_before + 2
    assert page.chat_list_widget.findChildren(QPushButton, "webGuestAcceptUploadBtn") == []
    labels1 = [lbl.text() for lbl in page.chat_list_widget.findChildren(QLabel)]
    assert any("Đã từ chối" in txt for txt in labels1)

    # 2. Yêu cầu thứ hai -> Chấp nhận rồi hoàn tất nhận file (xóa bong bóng chờ, thay bằng file đã nhận)
    page.upload_requested.emit("up-2", "peer_a", "Edge · Windows", "anh_dep.png", 4096)
    accept_btns2 = page.chat_list_widget.findChildren(QPushButton, "webGuestAcceptUploadBtn")
    assert len(accept_btns2) == 1
    accept_btns2[0].click()
    assert mock_host.call.call_count == calls_before + 3
    labels2 = [lbl.text() for lbl in page.chat_list_widget.findChildren(QLabel)]
    assert any("Đang nhận…" in txt for txt in labels2)

    saved_file = tmp_path / "anh_dep.png"
    saved_file.write_bytes(b"PNG")
    page.peer_upload_completed.emit("peer_a", "Edge · Windows", "anh_dep.png", 4096, str(saved_file))
    pending_rows = page.chat_list_widget.findChildren(QFrame, "webGuestPendingUploadRow")
    received_rows = page.chat_list_widget.findChildren(QFrame, "webGuestReceivedRow")
    # Chỉ còn lại bong bóng chờ cũ của up-1 (Đã từ chối), up-2 đã được thay bằng webGuestReceivedRow
    assert len(pending_rows) == 1
    assert len(received_rows) == 1

    page.stop_session()
    page.close_dialogs()


def test_web_guest_page_composer_multiline_autogrow(qtbot: pytest.FixtureRequest) -> None:
    """Ô nhập ở `WebGuestPage` xuống dòng bằng `Shift+Enter`, nở cao lên và thu gọn sau khi gửi."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel

    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.resize(960, 640)
    page.show()
    page.ensure_started()
    page.peers_changed.emit(
        [{"id": "peer_a", "name": "Edge · Windows", "ip": "192.168.1.10", "online": True}]
    )

    inp = page.text_input
    inp.setFocus()
    base_h = inp.height()

    QTest.keyClicks(inp, "Hang 1")
    QTest.keyClick(inp, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClicks(inp, "Hang 2")
    assert inp.text() == "Hang 1\nHang 2"
    assert inp.height() > base_h

    QTest.keyClick(inp, Qt.Key.Key_Return)
    assert inp.text() == ""
    assert inp.height() == base_h
    assert any("Hang 1\nHang 2" in lbl.text() for lbl in page.chat_list_widget.findChildren(QLabel))

    page.stop_session()
    page.close_dialogs()


def test_web_guest_page_groups_many_received_images(qtbot: pytest.FixtureRequest, tmp_path) -> None:
    """Gửi nhiều ảnh liên tiếp qua Web Guest phải gom thành 1 bong bóng album kèm nút bung/thu gọn."""
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFrame, QPushButton

    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.show()
    page.ensure_started()
    page.peers_changed.emit(
        [{"id": "peer_a", "name": "Chrome · Android", "ip": "192.168.1.2", "online": True}]
    )

    for idx in range(10):
        img_path = tmp_path / f"img_{idx}.jpg"
        img = QImage(16, 16, QImage.Format.Format_RGB32)
        img.fill(0x228855)
        img.save(str(img_path), "JPG")
        page.peer_upload_completed.emit(
            "peer_a", "Chrome · Android", img_path.name, img_path.stat().st_size, str(img_path)
        )

    assert len(page.received_entries) == 10
    group_rows = page.chat_list_widget.findChildren(QFrame, "webGuestReceivedGroupRow")
    single_rows = page.chat_list_widget.findChildren(QFrame, "webGuestReceivedRow")
    assert len(group_rows) == 1
    assert len(single_rows) == 0

    reveal_group_btns = page.chat_list_widget.findChildren(QPushButton, "webGuestRevealGroupBtn")
    toggle_btns = page.chat_list_widget.findChildren(QPushButton, "webGuestToggleGroupBtn")
    assert len(reveal_group_btns) == 1
    assert len(toggle_btns) == 1
    assert "(10)" in toggle_btns[0].text()

    # Mở rộng rồi thu gọn danh sách
    toggle_btns[0].click()
    toggle_btns_expanded = page.chat_list_widget.findChildren(QPushButton, "webGuestToggleGroupBtn")
    assert len(toggle_btns_expanded) == 1
    assert "Thu gọn" in toggle_btns_expanded[0].text()

    toggle_btns_expanded[0].click()
    toggle_btns_collapsed = page.chat_list_widget.findChildren(QPushButton, "webGuestToggleGroupBtn")
    assert "(10)" in toggle_btns_collapsed[0].text()

    page.stop_session()
    page.close_dialogs()


def test_web_guest_page_parallel_upload_progress(qtbot: pytest.FixtureRequest, tmp_path) -> None:
    """Thanh tiến độ tổng hợp đúng nhiều tệp tải lên song song và chỉ ẩn khi tất cả hoàn tất."""
    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.show()
    page.ensure_started()
    page.peers_changed.emit(
        [{"id": "peer_a", "name": "Chrome · Android", "ip": "192.168.1.2", "online": True}]
    )

    page.upload_progress.emit("a.jpg", 50, 100)
    page.upload_progress.emit("b.jpg", 50, 100)
    assert page.progress_container.isVisibleTo(page)
    assert page.progress_bar.value() == 50
    assert "2 tệp" in page.progress_label.text()

    f_a = tmp_path / "a.jpg"
    f_b = tmp_path / "b.jpg"
    f_a.write_bytes(b"a" * 100)
    f_b.write_bytes(b"b" * 100)

    # Tệp đầu xong, tệp thứ hai đang chạy -> vẫn giữ thanh tiến độ
    page.peer_upload_completed.emit("peer_a", "Chrome · Android", "a.jpg", 100, str(f_a))
    assert page.progress_container.isVisibleTo(page)
    assert "b.jpg" in page.progress_label.text()

    # Tệp thứ hai xong -> mới ẩn thanh tiến độ
    page.peer_upload_completed.emit("peer_a", "Chrome · Android", "b.jpg", 100, str(f_b))
    assert not page.progress_container.isVisibleTo(page)

    page.stop_session()
    page.close_dialogs()


def test_web_guest_page_groups_many_shared_paths(qtbot: pytest.FixtureRequest, tmp_path) -> None:
    """Chọn chia sẻ nhiều tệp cùng lúc phải gom thành 1 bong bóng và cho phép gỡ cả nhóm."""
    from PySide6.QtWidgets import QFrame, QPushButton

    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.show()
    page.ensure_started()

    files = []
    for idx in range(4):
        f = tmp_path / f"share_{idx}.txt"
        f.write_text(f"data {idx}", encoding="utf-8")
        files.append(f)

    assert page.add_shared_paths(files) == 4
    group_rows = page.chat_list_widget.findChildren(QFrame, "webGuestSharedGroupRow")
    single_rows = page.chat_list_widget.findChildren(QFrame, "webGuestSharedRow")
    assert len(group_rows) == 1
    assert len(single_rows) == 0

    rm_all_btns = page.chat_list_widget.findChildren(QPushButton, "webGuestRemoveSharedGroupBtn")
    assert len(rm_all_btns) == 1
    rm_all_btns[0].click()
    assert page.shared_paths == ()
    assert page.chat_list_widget.findChildren(QFrame, "webGuestSharedGroupRow") == []

    page.stop_session()
    page.close_dialogs()


def test_web_guest_page_per_peer_receive_dir(qtbot: pytest.FixtureRequest, tmp_path) -> None:
    """Cột phải WebGuestPage cho phép đổi và đặt lại thư mục nhận riêng theo từng thiết bị."""
    from pathlib import Path

    from PySide6.QtWidgets import QPushButton

    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.show()
    page.ensure_started()

    # Chưa chọn thiết bị -> nút Đổi… bị vô hiệu
    assert not page.peer_recv_dir_change_btn.isEnabled()
    assert not page.peer_recv_dir_reset_btn.isVisible()

    page.peers_changed.emit(
        [
            {"id": "peer_a", "name": "Edge · Windows", "ip": "192.168.1.10", "online": True},
            {"id": "peer_b", "name": "Chrome · Android", "ip": "192.168.1.11", "online": True},
        ]
    )
    assert page.peer_recv_dir_change_btn.isEnabled()
    assert "mặc định" in page.peer_recv_dir_value.text().lower()

    dir_a = tmp_path / "dir_a"
    dir_a.mkdir()
    page.set_peer_receive_dir("peer_a", dir_a)
    assert page.peer_recv_dir_value.text() == str(dir_a)
    assert page.peer_recv_dir_reset_btn.isVisibleTo(page)
    assert mock_host.call.called

    # Chuyển sang peer_b -> hiển thị mặc định chung (không lẫn với peer_a)
    peer_btns = page.peer_list_widget.findChildren(QPushButton, "webGuestPeerItemBtn")
    peer_btns[1].click()
    assert "mặc định" in page.peer_recv_dir_value.text().lower()
    assert not page.peer_recv_dir_reset_btn.isVisibleTo(page)

    # Quay lại peer_a -> vẫn giữ đúng dir_a và nút Mặc định xóa về chung
    peer_btns = page.peer_list_widget.findChildren(QPushButton, "webGuestPeerItemBtn")
    peer_btns[0].click()
    assert Path(page.peer_recv_dir_value.text()) == dir_a
    page.peer_recv_dir_reset_btn.click()
    assert "mặc định" in page.peer_recv_dir_value.text().lower()
    assert not page.peer_recv_dir_reset_btn.isVisibleTo(page)

    page.stop_session()
    page.close_dialogs()


def test_web_guest_group_expanded_scroll_isolation_and_elided_names(
    qtbot: pytest.FixtureRequest, tmp_path
) -> None:
    """Danh sách mở rộng không làm lăn khung chat ngoài và không để tên file dài đẩy che nút."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QImage, QWheelEvent
    from PySide6.QtWidgets import QApplication, QFrame, QPushButton, QScrollArea

    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.resize(1100, 700)
    page.show()
    page.ensure_started()
    page.peers_changed.emit(
        [{"id": "peer_a", "name": "Chrome · Android", "ip": "192.168.1.2", "online": True}]
    )

    for idx in range(8):
        long_name = f"Messenger_creation_{'A' * 60}_{idx}.jpeg"
        img_path = tmp_path / long_name
        img = QImage(16, 16, QImage.Format.Format_RGB32)
        img.fill(0x228855)
        img.save(str(img_path), "JPG")
        page.peer_upload_completed.emit(
            "peer_a", "Chrome · Android", long_name, img_path.stat().st_size, str(img_path)
        )

    toggle_btns = page.chat_list_widget.findChildren(QPushButton, "webGuestToggleGroupBtn")
    assert len(toggle_btns) == 1
    toggle_btns[0].click()
    QApplication.processEvents()

    group_row = page.chat_list_widget.findChild(QFrame, "webGuestReceivedGroupRow")
    assert group_row is not None
    inner_scrolls = group_row.findChildren(QScrollArea)
    assert len(inner_scrolls) == 1
    inner_scroll = inner_scrolls[0]
    assert inner_scroll.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff

    # Gửi sự kiện lăn chuột vào vùng cuộn con -> phải được chấp nhận (không truyền lên chat_scroll)
    wheel = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    inner_scroll.wheelEvent(wheel)
    assert wheel.isAccepted()

    # Các nút Mở file / Hiện trong thư mục trong danh sách con phải nằm trọn trong khung nhìn
    vp_width = inner_scroll.viewport().width()
    action_btns = [b for b in inner_scroll.findChildren(QPushButton)]
    assert len(action_btns) >= 8
    for btn in action_btns:
        assert btn.geometry().right() <= vp_width + 4

    page.stop_session()
    page.close_dialogs()


def test_web_guest_peer_card_new_message_notification(qtbot: pytest.FixtureRequest) -> None:
    """Thẻ thiết bị hiện huy hiệu chưa đọc và hiệu ứng nhấp nháy khi có tin nhắn mới."""
    from PySide6.QtWidgets import QPushButton

    from teleport.ui.web_guest_page import WebGuestPage, _PeerItemButton

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.resize(1100, 700)
    page.show()
    page.ensure_started()
    page.peers_changed.emit(
        [
            {"id": "peer_a", "name": "Edge · Windows", "ip": "192.168.1.10", "online": True},
            {"id": "peer_b", "name": "Chrome · Android", "ip": "192.168.1.2", "online": True},
        ]
    )

    # Tin từ thiết bị khác chưa chọn: tăng số chưa đọc, giữ "(1)" cho accessibility và bật hiệu ứng
    page.peer_text_received.emit("peer_b", "Chrome · Android", "Tin mới từ Android")
    peer_btns = page.peer_list_widget.findChildren(QPushButton, "webGuestPeerItemBtn")
    assert len(peer_btns) == 2
    btn_b = peer_btns[1]
    assert isinstance(btn_b, _PeerItemButton)
    assert btn_b.unread_count == 1
    assert "(1)" in btn_b.text()
    assert btn_b.flash_level > 0.0
    assert page._peer_flash_timer.isActive()
    assert not btn_b.grab().isNull()

    # Tin từ thiết bị đang mở: vẫn bật chấm/viền nhấp nháy báo có tin mới dù unread == 0
    page.peer_text_received.emit("peer_a", "Edge · Windows", "Tin mới ngay trên luồng đang xem")
    peer_btns = page.peer_list_widget.findChildren(QPushButton, "webGuestPeerItemBtn")
    btn_a = peer_btns[0]
    assert isinstance(btn_a, _PeerItemButton)
    assert btn_a.unread_count == 0
    assert btn_a.flash_level > 0.0
    assert not btn_a.grab().isNull()

    # Chọn sang thiết bị B -> xóa số chưa đọc và tắt hiệu ứng nhấp nháy của B
    btn_b.click()
    peer_btns_after = page.peer_list_widget.findChildren(QPushButton, "webGuestPeerItemBtn")
    btn_b_after = peer_btns_after[1]
    assert isinstance(btn_b_after, _PeerItemButton)
    assert btn_b_after.unread_count == 0
    assert "(1)" not in btn_b_after.text()
    assert btn_b_after.flash_level == 0.0

    page.stop_session()
    assert not page._peer_flash_timer.isActive()
    page.close_dialogs()


def test_web_guest_peer_receive_dir_picker_uses_native_dialog(
    qtbot: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hộp chọn thư mục nhận cho máy Web Guest mở ở chế độ File Explorer gốc (không `NonModal`)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog

    import teleport.ui.web_guest_page as wgp
    from teleport.ui.web_guest_page import WebGuestPage

    created: list[QFileDialog] = []
    opened: list[QFileDialog] = []

    def _factory(parent=None) -> QFileDialog:
        dlg = QFileDialog(parent)
        created.append(dlg)
        return dlg

    monkeypatch.setattr(wgp, "file_dialog_factory", _factory)
    monkeypatch.setattr(QFileDialog, "open", lambda self: opened.append(self))

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.peers_changed.emit(
        [{"id": "peer_a", "name": "Chrome · Android", "ip": "192.168.1.2", "online": True}]
    )

    page.peer_recv_dir_change_btn.click()
    assert len(created) == 1
    dlg = created[0]
    assert opened == [dlg]
    assert not dlg.testOption(QFileDialog.Option.DontUseNativeDialog)
    assert dlg.windowModality() != Qt.WindowModality.NonModal
    page.close_dialogs()


def test_narrow_window_layout_no_horizontal_scroll_or_composer_overlap(qapp, qtbot, tmp_path: Path) -> None:
    """Khi thu nhỏ cửa sổ về 720x460, khung chat không cuộn ngang và thanh nhập tin không bị chèn nút."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage

    from teleport.ui.web_guest_page import WebGuestPage

    mock_host = MagicMock()
    mock_host.running = True
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.attach_host(mock_host)
    page.peers_changed.emit(
        [{"id": "peer_a", "name": "Chrome · Android", "ip": "192.168.1.2", "online": True}]
    )
    page.show()
    page.resize(720, 460)
    qtbot.wait(30)

    for idx in range(3):
        img_path = tmp_path / f"shot_{idx}.png"
        img = QImage(80, 80, QImage.Format.Format_RGBA8888)
        img.fill(QColor(20, 120, 200))
        assert img.save(str(img_path), "PNG")
        page.peer_upload_completed.emit("peer_a", "Chrome · Android", img_path.name, 1024, img_path)

    qtbot.wait(30)

    assert page.chat_scroll.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert page.left_panel.width() <= 170
    assert page.right_panel.width() <= 232
    assert page.send_text_btn.geometry().right() <= page.composer.rect().right()
    assert page.text_input.geometry().right() < page.send_text_btn.geometry().left()
    assert page.session_toggle_btn.geometry().right() <= page.right_panel.rect().right()
    page.close_dialogs()
