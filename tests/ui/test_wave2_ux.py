"""Kiểm thử tính năng Đợt 2: chat bền, link bấm được, nháp, unread/pin/nickname, pause-v1, kéo thả."""

from __future__ import annotations

import datetime
from pathlib import Path

from PySide6.QtCore import Qt

from teleport.app.devices import DeviceView
from teleport.app.transfers import Direction, TransferKey, TransferResult, TransferStatus
from teleport.core.chat_history import ChatDeliveryStatus, ChatDirection, ChatMessageEntry
from teleport.core.history import HistoryEntry
from teleport.core.messages import MAX_CHAT_TEXT_BYTES
from teleport.ui.chat import ChatView
from teleport.ui.chat_bubbles_items import HistoryBubble, TextBubble
from teleport.ui.conversations import NICKNAME_ROLE, PINNED_ROLE, UNREAD_ROLE, ConversationModel
from teleport.ui.floating_bubble import FloatingBubble
from teleport.ui.radar import DeviceListModel

DEV_A = "a" * 32
DEV_B = "b" * 32


def _view(did: str, name: str, *, os_name: str = "windows", online: bool = True) -> DeviceView:
    return DeviceView(
        device_id=did,
        name=name,
        paired=True,
        online=online,
        connected=online,
        addresses=("192.168.1.10",),
        port=47474,
        os=os_name,
    )


def test_text_bubble_linkifies_urls_and_handles_status_retry(qtbot) -> None:
    b = TextBubble(
        DEV_A,
        text="Xem https://example.com/a(1). Hoặc <script>x</script>",
        outgoing=True,
        msg_id="1" * 32,
        status="failed",
    )
    qtbot.addWidget(b)
    assert b.message_label.textFormat() == Qt.TextFormat.RichText
    assert b.message_label.openExternalLinks()
    assert 'href="https://example.com/a(1)"' in b.message_label.text()
    assert "&lt;script&gt;" in b.message_label.text()
    assert not b.retry_button.isHidden()

    retries: list[int] = []
    b.retry_clicked.connect(lambda: retries.append(1))
    b.retry_button.click()
    assert retries == [1]

    b.set_status("sent")
    assert b.retry_button.isHidden()
    assert b.status_label.isHidden()


def test_chat_view_preserves_draft_per_device_and_byte_counter(qtbot) -> None:
    devices = DeviceListModel()
    devices.reset([_view(DEV_A, "May A"), _view(DEV_B, "May B")])
    view = ChatView(devices)
    qtbot.addWidget(view)

    view.set_device(DEV_A)
    view.composer.text_input.setPlainText("Nháp cho A")
    view.set_device(DEV_B)
    assert view.composer.text_input.toPlainText() == ""
    view.composer.text_input.setPlainText("x" * int(MAX_CHAT_TEXT_BYTES * 0.9))
    assert not view.composer.byte_counter.isHidden()
    view.set_device(DEV_A)
    assert view.composer.text_input.toPlainText() == "Nháp cho A"


def test_chat_view_merges_persisted_chat_and_transfer_history(qtbot) -> None:
    devices = DeviceListModel()
    devices.reset([_view(DEV_A, "May A")])
    view = ChatView(devices)
    qtbot.addWidget(view)
    view.set_device(DEV_A)
    thread = view._threads[DEV_A]
    from teleport.ui.chat_thread import HistoryState

    thread.history_state = HistoryState.LOADING
    t1 = datetime.datetime(2026, 12, 13, 9, 0, 0, tzinfo=datetime.UTC)
    t2 = datetime.datetime(2026, 12, 13, 9, 5, 0, tzinfo=datetime.UTC)
    chat = ChatMessageEntry(
        msg_id="2" * 32,
        device_id=DEV_A,
        direction=ChatDirection.RECEIVE,
        text="Tin cũ đã lưu",
        created_at=t1,
        status=ChatDeliveryStatus.RECEIVED,
    )
    hist = HistoryEntry(
        transfer_id="3" * 32,
        device_id=DEV_A,
        device_name="May A",
        direction=Direction.RECEIVE,
        names=("doc.pdf",),
        file_count=1,
        done_bytes=1234,
        total_bytes=1234,
        result=TransferResult.DONE,
        finished_at=t2,
        saved_path=None,
    )
    view.load_history(DEV_A, (hist,), (chat,))
    bubbles = thread.bubbles()
    assert len(bubbles) == 2
    assert isinstance(bubbles[0], TextBubble) and bubbles[0].text == "Tin cũ đã lưu"
    assert isinstance(bubbles[1], HistoryBubble)


def test_conversation_model_unread_pin_nickname_and_android_avatar(qtbot) -> None:
    devices = DeviceListModel()
    devices.reset([_view(DEV_A, "Alpha", os_name="windows"), _view(DEV_B, "Zeta", os_name="android")])
    model = ConversationModel(devices)
    model.set_device_meta(pinned={DEV_B: True}, nicknames={DEV_B: "Điện thoại chính"})
    model.increment_unread(DEV_B)

    assert model.index(0, 0).data(PINNED_ROLE) is True
    assert model.index(0, 0).data(NICKNAME_ROLE) == "Điện thoại chính"
    assert model.index(0, 0).data(Qt.ItemDataRole.DisplayRole) == "Điện thoại chính"
    assert model.index(0, 0).data(UNREAD_ROLE) == 1
    model.clear_unread(DEV_B)
    assert model.index(0, 0).data(UNREAD_ROLE) == 0


def test_history_bubble_persistent_resend_and_drag_paths(qtbot, tmp_path: Path) -> None:
    src = tmp_path / "photo.png"
    src.write_bytes(b"\x89PNG\r\n\x1a\n")
    entry = HistoryEntry(
        transfer_id="4" * 32,
        device_id=DEV_A,
        device_name="May A",
        direction=Direction.SEND,
        names=("photo.png",),
        file_count=1,
        done_bytes=8,
        total_bytes=8,
        result=TransferResult.DONE,
        finished_at=datetime.datetime(2026, 12, 13, 10, 0, 0, tzinfo=datetime.UTC),
        saved_path=None,
        source_paths=(str(src),),
    )
    b = HistoryBubble(entry)
    qtbot.addWidget(b)
    assert b.resend_button.isHidden()
    assert b.can_resend()
    assert list(b._drag_paths()) == [src]
    sent: list[list[Path]] = []
    b.resend_clicked.connect(sent.append)
    [resend_act] = [a for a in b.build_actions_menu().actions() if a.text().replace("&", "") == "Gửi lại"]
    resend_act.trigger()
    assert sent == [[src]]


def test_floating_bubble_rich_context_menu(qtbot) -> None:
    bubble = FloatingBubble()
    qtbot.addWidget(bubble)
    bubble.set_targets_provider(lambda: [(DEV_A, "May A"), (DEV_B, "May B")])
    bubble.set_device(DEV_A, "May A")
    bubble._rebuild_switch_menu()
    texts_list = [a.text() for a in bubble.context_actions() if not a.isSeparator()]
    assert texts_list[0] == "Ẩn bong bóng"
    assert "Mở cửa sổ chính" in texts_list
    assert "Tạm dừng nhận" in texts_list
    assert "Luôn hiện bong bóng" in texts_list
    assert [a.text() for a in bubble._switch_menu.actions()] == ["May A", "May B"]
    bubble.dispose()


def test_transfer_bubble_pause_resume_and_prioritize(qtbot) -> None:
    from teleport.app.transfers import TransferInfo
    from teleport.core.messages import FileEntry
    from teleport.ui.chat_bubbles_transfer import TransferBubble

    k = TransferKey(DEV_A, Direction.SEND, "5" * 32)
    b = TransferBubble(k)
    qtbot.addWidget(b)
    info = TransferInfo(k, TransferStatus.TRANSFERRING, (FileEntry("a.bin", 100, 0),), ("a.bin",), 0, 10, 100)
    b.apply_status(info)
    assert not b.pause_button.isHidden()
    assert b.pause_button.icon_name == "pause"

    pauses: list[int] = []
    resumes: list[int] = []
    b.pause_clicked.connect(lambda: pauses.append(1))
    b.resume_clicked.connect(lambda: resumes.append(1))
    b.pause_button.click()
    assert pauses == [1]

    b.apply_status(
        TransferInfo(k, TransferStatus.PAUSED, (FileEntry("a.bin", 100, 0),), ("a.bin",), 0, 10, 100)
    )
    assert b.pause_button.icon_name == "play"
    b.pause_button.click()
    assert resumes == [1]


def test_thumb_grid_deduplicates_paths_and_uses_single_row(qtbot, tmp_path: Path) -> None:
    from PySide6.QtGui import QColor, QPixmap

    from teleport.ui.chat_bubbles_transfer import TransferBubble

    k = TransferKey(DEV_A, Direction.RECEIVE, "6" * 32)
    b = TransferBubble(k)
    qtbot.addWidget(b)
    pix = QPixmap(64, 32)
    pix.fill(QColor(40, 120, 90))
    imgs = [tmp_path / f"img_{i}.png" for i in range(10)]

    # Mô phỏng FileDone gọi lặp cho 3 ảnh đầu: không nhân đôi và xếp ngang 1 hàng (3 ảnh).
    for p in imgs[:2]:
        b.add_grid_thumbnail(pix, p, total=2)
    for p in imgs[:3]:
        b.add_grid_thumbnail(pix, p, total=3)
    assert len(b.thumb_grid._tiles) == 3
    assert b.thumb_grid.row_counts() == (3,)
    assert b.thumb_grid._tiles[2]._extra_count == 0

    # 4–5 ảnh vẫn xếp ngang 1 hàng khi khung đủ rộng; thu hẹp thì tự chia cân đối 3+2.
    b.add_grid_thumbnail(pix, imgs[3], total=5)
    b.add_grid_thumbnail(pix, imgs[4], total=5)
    assert len(b.thumb_grid._tiles) == 5
    assert b.thumb_grid.row_counts() == (5,)
    b.thumb_grid.set_max_width(360)
    assert b.thumb_grid.row_counts() == (3, 2)
    b.thumb_grid.set_max_width(640)
    assert b.thumb_grid.row_counts() == (5,)

    # Đủ 8+ ảnh (tổng 10) -> tối đa 8 ô chia 2 hàng 4×2, ô thứ 8 phủ +2.
    for p in imgs[5:]:
        b.add_grid_thumbnail(pix, p, total=10)
    assert len(b.thumb_grid._tiles) == 8
    assert b.thumb_grid.row_counts() == (4, 4)
    assert b.thumb_grid._tiles[7]._extra_count == 2

    # Hai bản sao cùng một đường dẫn ở 2 slot riêng vẫn hiển thị đủ 2 ô ảnh.
    b_dup = TransferBubble(TransferKey(DEV_A, Direction.SEND, "7" * 32))
    qtbot.addWidget(b_dup)
    b_dup.add_grid_thumbnail(pix, imgs[0], total=2, slot=0)
    b_dup.add_grid_thumbnail(pix, imgs[0], total=2, slot=1)
    assert len(b_dup.thumb_grid._tiles) == 2
    assert b_dup.thumb_grid.row_counts() == (2,)
    assert not b_dup.thumb_grid.isHidden()


def test_text_bubble_wraps_long_unbroken_token(qtbot) -> None:
    b = TextBubble(DEV_A, text="1" * 140, outgoing=True, msg_id="7" * 32)
    qtbot.addWidget(b)
    b.show()
    qtbot.wait(10)
    assert b.message_label.heightForWidth(180) > 40


def test_chat_header_and_info_panel_show_phone_avatar_for_android(qtbot) -> None:
    from teleport.ui.widgets import AvatarKind

    devices = DeviceListModel()
    devices.reset([_view(DEV_A, "WinPC", os_name="windows"), _view(DEV_B, "Redmi", os_name="android")])
    view = ChatView(devices)
    qtbot.addWidget(view)

    view.set_device(DEV_B)
    assert view.header.avatar.kind is AvatarKind.PHONE
    assert view.info_panel.avatar.kind is AvatarKind.PHONE

    view.set_device(DEV_A)
    assert view.header.avatar.kind is AvatarKind.DESKTOP
    assert view.info_panel.avatar.kind is AvatarKind.DESKTOP


def test_chat_view_staging_tray_batches_files_and_text_on_send(qtbot, tmp_path: Path) -> None:
    devices = DeviceListModel()
    devices.reset([_view(DEV_A, "May A"), _view(DEV_B, "May B")])
    view = ChatView(devices)
    qtbot.addWidget(view)
    view.set_device(DEV_A)

    f1 = tmp_path / "Screenshot 2026-02-09 211420.png"
    f2 = tmp_path / "Screenshot 2026-02-11 150044.png"
    f3 = tmp_path / "doc.pdf"
    for f in (f1, f2, f3):
        f.write_bytes(b"ok")

    assert view.stage_paths(DEV_A, [f1, f2]) == 2
    assert view.stage_paths(DEV_A, [f2, f3]) == 1  # chống trùng
    assert not view.composer.staging_tray.isHidden()
    assert view.staged_paths(DEV_A) == (f1, f2, f3)

    # Đổi máy không làm mất khay chờ của DEV_A.
    view.set_device(DEV_B)
    assert view.composer.staging_tray.isHidden()
    view.set_device(DEV_A)
    assert not view.composer.staging_tray.isHidden()

    view.remove_staged_path(DEV_A, f2)
    assert view.staged_paths(DEV_A) == (f1, f3)

    sent_files: list[tuple[str, list[Path]]] = []
    sent_texts: list[tuple[str, str]] = []
    view.send_files_requested.connect(lambda d, ps: sent_files.append((d, list(ps))))
    view.send_text_requested.connect(lambda d, txt: sent_texts.append((d, txt)))

    view.composer.text_input.setPlainText("Gửi gộp 1 lượt")
    view.composer.send_text_button.click()

    assert sent_files == [(DEV_A, [f1, f3])]
    assert sent_texts == [(DEV_A, "Gửi gộp 1 lượt")]
    assert view.staged_paths(DEV_A) == ()
    assert view.composer.staging_tray.isHidden()


def test_ctrl_v_in_text_input_stages_image_and_non_image_files(qtbot, monkeypatch, tmp_path: Path) -> None:
    from PySide6.QtCore import QMimeData, Qt, QUrl
    from PySide6.QtGui import QColor, QImage

    import teleport.ui.chat as chat_mod

    devices = DeviceListModel()
    devices.reset([_view(DEV_A, "May A")])
    view = ChatView(devices)
    qtbot.addWidget(view)
    view.show()
    qtbot.waitExposed(view)
    view.set_device(DEV_A)
    view.composer.text_input.setFocus(Qt.FocusReason.OtherFocusReason)

    sent_files: list[tuple[str, list[Path]]] = []
    view.send_files_requested.connect(lambda d, ps: sent_files.append((d, list(ps))))

    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(QColor("#22aa88"))
    img_mime = QMimeData()
    img_mime.setImageData(img)
    monkeypatch.setattr(chat_mod, "_clipboard_mime", lambda: img_mime)
    qtbot.keyClick(view.composer.text_input, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)

    apk = tmp_path / "ui-debug.apk"
    apk.write_bytes(b"apk")
    apk_mime = QMimeData()
    apk_mime.setUrls([QUrl.fromLocalFile(str(apk))])
    monkeypatch.setattr(chat_mod, "_clipboard_mime", lambda: apk_mime)
    qtbot.keyClick(view.composer.text_input, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)

    # Cả ảnh lẫn file khác ảnh đều xếp chờ trong khay (không gửi ngay) và vẽ sạch không lỗi icon.
    assert sent_files == []
    staged = view.staged_paths(DEV_A)
    assert len(staged) == 2
    assert staged[0].suffix.lower() == ".png"
    assert staged[1] == apk
    view.composer.staging_tray.repaint()

    view.composer.send_text_button.click()
    assert len(sent_files) == 1
    assert sent_files[0][0] == DEV_A and list(sent_files[0][1]) == list(staged)


def test_clipboard_history_dialog_inserts_text_and_image(qtbot) -> None:
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QPushButton

    from teleport.app.clipboard import LocalClipboardHistory
    from teleport.core.messages import ClipKind
    from teleport.ui.clipboard_history import ClipboardHistoryDialog

    hist = LocalClipboardHistory()
    hist.add(kind=ClipKind.TEXT, direction="in", peer_id=DEV_A, peer_name="May A", size=8, text="xin chao")
    img = QImage(16, 16, QImage.Format.Format_ARGB32)
    img.fill(QColor("#336699"))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buf, "PNG")  # type: ignore[call-overload]
    png_bytes = bytes(buf.data().data())
    hist.add(
        kind=ClipKind.PNG,
        direction="in",
        peer_id=DEV_A,
        peer_name="May A",
        size=len(png_bytes),
        image_png=png_bytes,
        image_size=(16, 16),
    )

    dlg = ClipboardHistoryDialog(hist, allow_insert=True)
    qtbot.addWidget(dlg)
    got_texts: list[str] = []
    got_imgs: list[bytes] = []
    dlg.insert_text_requested.connect(got_texts.append)
    dlg.insert_image_requested.connect(got_imgs.append)

    btns = [b for b in dlg.findChildren(QPushButton) if b.objectName() == "clipboardHistoryInsertButton"]
    assert len(btns) == 2
    btns[0].click()
    btns[1].click()
    assert got_imgs == [png_bytes]
    assert got_texts == ["xin chao"]


def test_done_history_bubble_hides_redundant_saved_status(qtbot, tmp_path: Path) -> None:
    import datetime

    from teleport.app.transfers import Direction, TransferResult
    from teleport.core.history import HistoryEntry
    from teleport.ui.chat_bubbles import HistoryBubble

    saved = tmp_path / "photo.jpg"
    saved.write_bytes(b"jpg")
    entry_in = HistoryEntry(
        direction=Direction.RECEIVE,
        device_id=DEV_A,
        device_name="May A",
        transfer_id="a" * 32,
        file_count=1,
        total_bytes=1234,
        done_bytes=1234,
        names=("photo.jpg",),
        result=TransferResult.DONE.value,
        finished_at=datetime.datetime(2026, 12, 14, 10, 0, tzinfo=datetime.UTC),
        saved_path=str(saved),
    )
    b_in = HistoryBubble(entry_in, receive_dir=tmp_path)
    qtbot.addWidget(b_in)
    assert b_in.status_label.text() == "Đã lưu"
    assert b_in.status_label.isHidden()
    assert b_in._status_bar.isHidden()
    assert b_in._actions_bar.isHidden()
    assert b_in.can_open_folder()

    entry_out = HistoryEntry(
        direction=Direction.SEND,
        device_id=DEV_A,
        device_name="May A",
        transfer_id="b" * 32,
        file_count=1,
        total_bytes=5678,
        done_bytes=5678,
        names=("ui-debug.apk",),
        result=TransferResult.DONE.value,
        finished_at=datetime.datetime(2026, 12, 14, 10, 1, tzinfo=datetime.UTC),
        saved_path=None,
    )
    b_out = HistoryBubble(entry_out)
    qtbot.addWidget(b_out)
    assert b_out.status_label.text() == "Đã gửi"
    assert b_out.status_label.isHidden()
    assert b_out.can_toggle_files()
    assert b_out._actions_bar.isHidden()


def test_text_bubble_long_unbroken_text_has_compact_height_and_footer_copy_button(qtbot) -> None:
    from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

    from teleport.ui.widgets_display import BubbleRow

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    container = QWidget()
    layout = QVBoxLayout(container)
    long_text = "hêakkzkzkzkzkzjxnchxjskzjxjxjxjzjznzjzjzkzkzoKsoah" * 9
    bubble = TextBubble(DEV_A, text=long_text, outgoing=True, at=1_700_000_000.0)
    row = BubbleRow(bubble, container)
    layout.addWidget(row)
    layout.addStretch(1)
    scroll.setWidget(container)
    qtbot.addWidget(scroll)
    scroll.resize(900, 700)
    scroll.show()
    qtbot.waitExposed(scroll)
    qtbot.wait(20)

    msg_rect = bubble.message_label.geometry()
    expected_msg_h = bubble.message_label.heightForWidth(msg_rect.width())

    # Không thừa khoảng trống dọc và không cắt cụt dòng văn bản; giờ gửi ẩn vào tooltip khi di chuột.
    assert abs(msg_rect.height() - expected_msg_h) <= 4
    assert bubble.time_label.isHidden()
    assert bubble.toolTip()
    assert bubble.height() <= expected_msg_h + 32
    # Nút sao chép nằm gọn ở thanh nút tròn bên cạnh thẻ bong bóng (ẩn lúc nghỉ, hiện khi di chuột).
    # Xóa trạng thái hover giả nếu con trỏ ảo trên CI (Xvfb/offscreen) tình cờ nằm trong khung khi show().
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendEvent(bubble, QEvent(QEvent.Type.Leave))
    bubble.set_row_hovered(False)
    assert bubble.copy_button.parentWidget().parentWidget() is bubble
    assert bubble.copy_button.parentWidget().isHidden()


def test_text_bubble_delete_button_and_chat_view_removal(qtbot) -> None:
    from teleport.ui.chat import ChatView
    from teleport.ui.radar import DeviceListModel

    devices = DeviceListModel()
    view = ChatView(devices)
    qtbot.addWidget(view)
    view.set_device(DEV_A)

    m1 = "1" * 32
    m2 = "2" * 32
    b1 = view.add_text_message(DEV_A, "Tin nhắn 1", outgoing=True, msg_id=m1)
    b2 = view.add_text_message(DEV_A, "Tin nhắn 2", outgoing=False, msg_id=m2)

    deleted: list[tuple[str, str, bool]] = []
    view.delete_text_requested.connect(lambda d, m, out: deleted.append((d, m, out)))

    b1.delete_button.click()
    assert deleted == [(DEV_A, m1, True)]
    thread = view._threads[DEV_A]
    assert thread.text_bubble_for(m1) is None
    assert thread.text_bubble_for(m2) is b2

    b2.delete_button.click()
    assert deleted == [(DEV_A, m1, True), (DEV_A, m2, False)]
    assert not thread.has_bubbles()


def test_text_bubble_right_click_no_black_focus_ring_and_has_delete(qtbot) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QContextMenuEvent, QFocusEvent
    from PySide6.QtWidgets import QApplication, QMenu

    from teleport.ui import theme

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    theme.apply(app)

    bubble = TextBubble(DEV_A, text="Tin nhắn kiểm tra chuột phải", outgoing=True, msg_id="a" * 32)
    qtbot.addWidget(bubble)
    bubble.resize(420, 120)
    bubble.show()
    qtbot.waitExposed(bubble)

    lbl = bubble.message_label
    pos = lbl.rect().center()
    gpos = lbl.mapToGlobal(pos)
    ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, gpos)
    QApplication.sendEvent(lbl, ev)
    qtbot.wait(10)

    # Chuột phải mở menu: phải đặt mouseFocus="true" để không hiện viền đen QLabel:focus.
    assert lbl.property(theme.MOUSE_FOCUS_PROPERTY) == "true"
    assert not theme.shows_focus_ring(lbl)

    # Menu chuột phải phải chứa mục "Xóa tin nhắn".
    menus = [
        w
        for w in QApplication.topLevelWidgets()
        if isinstance(w, QMenu) and w.objectName() == "textContextMenu"
    ]
    assert menus
    actions = [a.text() for a in menus[-1].actions() if not a.isSeparator()]
    assert "Xóa tin nhắn" in actions

    # Khi menu đóng và trả focus qua PopupFocusReason, vẫn giữ mouseFocus="true".
    QApplication.sendEvent(lbl, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.PopupFocusReason))
    QApplication.sendEvent(lbl, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.PopupFocusReason))
    assert lbl.property(theme.MOUSE_FOCUS_PROPERTY) == "true"
    assert not theme.shows_focus_ring(lbl)
    menus[-1].close()


def test_chat_history_remove_single_entry() -> None:
    import datetime

    from teleport.core.chat_history import (
        ChatDeliveryStatus,
        ChatDirection,
        ChatMessageEntry,
        remove_chat_entry,
    )

    now = datetime.datetime(2026, 4, 1, 12, 0, tzinfo=datetime.UTC)
    e1 = ChatMessageEntry("1" * 32, DEV_A, ChatDirection.SEND, "Một", now, ChatDeliveryStatus.SENT)
    e2 = ChatMessageEntry("2" * 32, DEV_A, ChatDirection.RECEIVE, "Hai", now, ChatDeliveryStatus.RECEIVED)
    e3 = ChatMessageEntry("3" * 32, DEV_A, ChatDirection.SEND, "Ba", now, ChatDeliveryStatus.QUEUED)

    after = remove_chat_entry([e1, e2, e3], DEV_A, "2" * 32, ChatDirection.RECEIVE)
    assert [e.msg_id for e in after] == ["1" * 32, "3" * 32]
    # Sai direction thì không xóa
    unchanged = remove_chat_entry(after, DEV_A, "1" * 32, ChatDirection.RECEIVE)
    assert [e.msg_id for e in unchanged] == ["1" * 32, "3" * 32]
    # Không truyền direction thì xóa theo (device_id, msg_id)
    after2 = remove_chat_entry(after, DEV_A, "3" * 32)
    assert [e.msg_id for e in after2] == ["1" * 32]


def test_chat_composer_input_height_matches_adjacent_buttons(qtbot) -> None:
    from PySide6.QtWidgets import QApplication

    from teleport.ui import theme
    from teleport.ui.chat_chrome import ChatComposer

    app = QApplication.instance()
    assert app is not None
    theme.set_preference(app, theme.Mode.LIGHT, "graphite")
    composer = ChatComposer()
    qtbot.addWidget(composer)
    composer.show()
    qtbot.wait(10)
    assert abs(composer.text_input.height() - composer.send_button.height()) <= 4
    assert composer.text_input.height() <= 42


def test_text_bubble_and_single_photo_survive_all_12_theme_accent_switches(qtbot, tmp_path: Path) -> None:
    import datetime

    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtWidgets import QApplication

    from teleport.ui import theme
    from teleport.ui.chat_bubbles import HistoryBubble

    app = QApplication.instance()
    assert app is not None
    theme.set_preference(app, theme.Mode.DARK, "graphite")
    b_in = TextBubble(DEV_A, text="Tin nhận https://in.example", outgoing=False, at=1_798_260_000.0)
    b_out = TextBubble(DEV_A, text="Tin gửi https://out.example", outgoing=True, at=1_798_260_000.0)
    photo = tmp_path / "photo.png"
    photo.write_bytes(b"ok")
    entry = HistoryEntry(
        transfer_id="9" * 32,
        device_id=DEV_A,
        device_name="Phone",
        direction=Direction.RECEIVE,
        names=("photo.png",),
        file_count=1,
        done_bytes=2,
        total_bytes=2,
        result=TransferResult.DONE,
        finished_at=datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.UTC),
        saved_path=str(photo),
        source_paths=(),
    )
    hb = HistoryBubble(entry)
    pix = QPixmap(80, 60)
    pix.fill(QColor(60, 110, 160))
    hb.set_thumbnail(pix, photo)
    for w in (b_in, b_out, hb):
        qtbot.addWidget(w)
        w.show()
    qtbot.wait(10)

    try:
        for mode in (theme.Mode.DARK, theme.Mode.LIGHT):
            for acc in theme.ACCENTS:
                theme.set_preference(app, mode, acc)
                QApplication.processEvents()
                expected_warm = mode is theme.Mode.DARK and acc == "graphite"
                assert b_in.message_label.property("onLightOut") is None
                assert (b_out.message_label.property("onLightOut") == "true") == expected_warm
                assert hb.icon_label.isHidden()
    finally:
        theme._reset_for_tests()
        theme.apply(app)


def test_shared_photo_grid_never_shows_1970_heading(qtbot, tmp_path: Path) -> None:
    import os

    from PySide6.QtWidgets import QLabel

    from teleport.ui.device_panel import DeviceInfoPanel

    photo = tmp_path / "epoch_zero.jpg"
    photo.write_bytes(b"img")
    os.utime(photo, (0, 0))
    panel = DeviceInfoPanel()
    qtbot.addWidget(panel)

    # Có mốc bubble.at hợp lệ: phải nhóm theo năm 2026, không bao giờ ra 1970.
    panel.set_shared_items(photos=[(photo, 1_798_260_000.0)], files=(), links=())
    texts_with_at = [lbl.text() for lbl in panel.media_list_host.findChildren(QLabel)]
    assert any("2026" in s for s in texts_with_at)
    assert all("1970" not in s for s in texts_with_at)

    # Không có bubble.at và mtime = 0: bỏ tiêu đề tháng thay vì hiển thị Tháng 1 năm 1970.
    panel.set_shared_items(photos=[photo], files=(), links=())
    texts_no_at = [lbl.text() for lbl in panel.media_list_host.findChildren(QLabel)]
    assert all("1970" not in s for s in texts_no_at)


def test_core_history_remove_entry_and_single_item() -> None:
    import datetime

    from teleport.core.history import remove_entry, remove_entry_item

    now = datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.UTC)
    e_single = HistoryEntry(
        direction=Direction.RECEIVE,
        device_id=DEV_A,
        device_name="Phone",
        transfer_id="1" * 32,
        file_count=1,
        total_bytes=100,
        done_bytes=100,
        names=("doc.pdf",),
        result=TransferResult.DONE,
        finished_at=now,
        saved_path="C:/recv/doc.pdf",
        saved_paths=("C:/recv/doc.pdf",),
    )
    e_batch = HistoryEntry(
        direction=Direction.RECEIVE,
        device_id=DEV_A,
        device_name="Phone",
        transfer_id="2" * 32,
        file_count=3,
        total_bytes=300,
        done_bytes=300,
        names=("a.jpg", "b.jpg", "c.jpg"),
        result=TransferResult.DONE,
        finished_at=now,
        saved_path="C:/recv/a.jpg",
        saved_paths=("C:/recv/a.jpg", "C:/recv/b.jpg", "C:/recv/c.jpg"),
    )

    # Xóa 1 ảnh đầu trong nhóm 3 ảnh: file_count còn 2, saved_path đổi sang ảnh kế tiếp.
    after_one = remove_entry_item(
        (e_single, e_batch), Direction.RECEIVE, DEV_A, "2" * 32, path="C:/recv/a.jpg"
    )
    assert len(after_one) == 2
    batch2 = after_one[1]
    assert batch2.file_count == 2
    assert batch2.names == ("b.jpg", "c.jpg")
    assert batch2.saved_paths == ("C:/recv/b.jpg", "C:/recv/c.jpg")
    assert batch2.saved_path == "C:/recv/b.jpg"

    # Xóa trọn mục file đơn.
    after_single = remove_entry(after_one, Direction.RECEIVE, DEV_A, "1" * 32)
    assert [e.transfer_id for e in after_single] == ["2" * 32]

    # Xóa dần 2 ảnh cuối trong nhóm: xóa ảnh cuối cùng sẽ bỏ trọn mục khỏi lịch sử.
    after_two = remove_entry_item(after_single, Direction.RECEIVE, DEV_A, "2" * 32, index=0)
    assert len(after_two) == 1
    assert after_two[0].file_count == 1
    after_last = remove_entry_item(after_two, Direction.RECEIVE, DEV_A, "2" * 32, index=0)
    assert after_last == ()


def test_chat_view_delete_photo_file_and_batch_item(qtbot, tmp_path: Path) -> None:
    import datetime

    from PySide6.QtGui import QColor, QImage

    from teleport.ui.chat_bubbles import HistoryBubble
    from teleport.ui.thumbnails import QuickPreviewDialog

    p1 = tmp_path / "p1.png"
    p2 = tmp_path / "p2.png"
    doc = tmp_path / "notes.pdf"
    img = QImage(32, 32, QImage.Format.Format_RGB32)
    img.fill(QColor(80, 120, 180))
    assert img.save(str(p1))
    assert img.save(str(p2))
    doc.write_bytes(b"%PDF-1.4")

    now = datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.UTC)
    e_doc = HistoryEntry(
        direction=Direction.RECEIVE,
        device_id=DEV_A,
        device_name="Phone",
        transfer_id="a" * 32,
        file_count=1,
        total_bytes=8,
        done_bytes=8,
        names=("notes.pdf",),
        result=TransferResult.DONE,
        finished_at=now,
        saved_path=str(doc),
        saved_paths=(str(doc),),
    )
    e_photos = HistoryEntry(
        direction=Direction.RECEIVE,
        device_id=DEV_A,
        device_name="Phone",
        transfer_id="b" * 32,
        file_count=2,
        total_bytes=64,
        done_bytes=64,
        names=("p1.png", "p2.png"),
        result=TransferResult.DONE,
        finished_at=now,
        saved_path=str(p1),
        saved_paths=(str(p1), str(p2)),
    )

    from teleport.ui.chat import ChatView
    from teleport.ui.radar import DeviceListModel

    model = DeviceListModel()
    view = ChatView(model)
    qtbot.addWidget(view)
    with qtbot.waitSignal(view.history_needed, timeout=2000):
        view.set_device(DEV_A)
    view.load_history(DEV_A, [e_doc, e_photos])

    deleted_transfers: list[tuple[str, str, str]] = []
    deleted_items: list[tuple[str, str, str, str, int]] = []
    view.delete_transfer_requested.connect(lambda d, dr, t: deleted_transfers.append((d, dr, t)))
    view.delete_transfer_item_requested.connect(lambda d, dr, t, p, i: deleted_items.append((d, dr, t, p, i)))

    thread = view.thread_for(DEV_A)
    assert thread is not None
    bubbles = [b for b in thread.bubbles() if isinstance(b, HistoryBubble)]
    assert len(bubbles) == 2
    b_doc = next(b for b in bubbles if b.entry.transfer_id == "a" * 32)
    b_photos = next(b for b in bubbles if b.entry.transfer_id == "b" * 32)

    # Xóa 1 ảnh trong nhóm 2 ảnh: còn 1 ảnh trong bong bóng và phát tín hiệu xóa mục con.
    b_photos.delete_item_clicked.emit(p1, 0)
    assert len(deleted_items) == 1
    assert deleted_items[0][:3] == (DEV_A, "receive", "b" * 32)
    assert b_photos.entry.file_count == 1
    assert b_photos.entry.saved_paths == (str(p2),)

    # Xóa file đơn qua mục Xóa trong menu ⋯ của bong bóng.
    [del_act] = [a for a in b_doc.build_actions_menu().actions() if a.text().replace("&", "") == "Xóa file"]
    del_act.trigger()
    assert (DEV_A, "receive", "a" * 32) in deleted_transfers
    assert len(thread.bubbles()) == 1

    # Xóa ảnh qua QuickPreviewDialog (ảnh cuối -> đóng dialog và xóa bong bóng).
    dlg = QuickPreviewDialog(
        p2, view, paths=[p2], on_delete=lambda p: view._delete_transfer_item(b_photos, p, 0)
    )
    qtbot.addWidget(dlg)
    dlg.delete_button.click()
    assert (DEV_A, "receive", "b" * 32) in deleted_transfers
    assert len(thread.bubbles()) == 0


def test_text_bubble_hover_and_right_click_zero_geometry_flicker(qtbot) -> None:
    """Di chuột, chuột phải và rời chuột trên tin nhắn dài không làm thẻ nhảy cỡ hay giật chớp."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QContextMenuEvent, QEnterEvent
    from PySide6.QtWidgets import QApplication, QMenu

    from teleport.ui import theme
    from teleport.ui.chat import ChatView
    from teleport.ui.radar import DeviceListModel

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    theme.set_preference(app, theme.Mode.DARK, "graphite")
    try:
        view = ChatView(DeviceListModel())
        qtbot.addWidget(view)
        view.set_device(DEV_A)
        view.resize(1100, 700)
        view.show()
        qtbot.waitExposed(view)

        b_out = view.add_text_message(DEV_A, "f" * 600, outgoing=True, msg_id="1" * 32, status="queued")
        b_in = view.add_text_message(DEV_A, "g" * 600, outgoing=False, msg_id="2" * 32, status="sent")
        for _ in range(6):
            QApplication.processEvents()
        qtbot.wait(50)
        for _ in range(6):
            QApplication.processEvents()

        for bubble in (b_out, b_in):
            row = bubble.parentWidget()
            assert row is not None
            base_w = bubble._card.width()
            base_h = bubble._card.height()
            base_edge = (
                bubble.mapTo(row, bubble._card.geometry().topRight()).x()
                if bubble.outgoing
                else bubble.mapTo(row, bubble._card.geometry().topLeft()).x()
            )
            base_hfw = row.heightForWidth(row.width())

            for _ in range(3):
                QApplication.sendEvent(
                    bubble, QEnterEvent(QPointF(100, 40), QPointF(100, 40), QPointF(100, 40))
                )
                assert bubble._card.width() == base_w
                assert bubble._card.height() == base_h
                QApplication.processEvents()
                assert bubble._card.width() == base_w
                assert bubble._card.height() == base_h
                assert row.heightForWidth(row.width()) == base_hfw
                edge = (
                    bubble.mapTo(row, bubble._card.geometry().topRight()).x()
                    if bubble.outgoing
                    else bubble.mapTo(row, bubble._card.geometry().topLeft()).x()
                )
                assert edge == base_edge

                pos = bubble.message_label.rect().center()
                QApplication.sendEvent(
                    bubble.message_label,
                    QContextMenuEvent(
                        QContextMenuEvent.Reason.Mouse, pos, bubble.message_label.mapToGlobal(pos)
                    ),
                )
                QApplication.sendEvent(bubble, QEvent(QEvent.Type.Leave))
                assert bubble._card.width() == base_w
                assert bubble._card.height() == base_h
                QApplication.processEvents()
                assert bubble._card.width() == base_w
                assert bubble._card.height() == base_h
                assert round(bubble.bubble_rect().width()) == base_w
                assert row.heightForWidth(row.width()) == base_hfw
                for w in QApplication.topLevelWidgets():
                    if isinstance(w, QMenu) and w.objectName() == "textContextMenu":
                        w.close()
    finally:
        theme._reset_for_tests()
        theme.apply(app)


def test_trash_icon_outermost_and_photo_right_click_zero_jump(qtbot, tmp_path) -> None:
    """Nút thùng rác luôn nằm ngoài cùng 2 bên; chuột phải vào ảnh không làm giật hay dịch chuyển."""
    import datetime

    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QColor, QContextMenuEvent, QEnterEvent, QImage
    from PySide6.QtWidgets import QApplication, QMenu

    from teleport.ui import theme
    from teleport.ui.chat import ChatView
    from teleport.ui.chat_bubbles import HistoryBubble
    from teleport.ui.radar import DeviceListModel

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    theme.set_preference(app, theme.Mode.DARK, "graphite")
    try:
        img_paths = []
        for idx in range(3):
            p = tmp_path / f"photo_{idx}.png"
            img = QImage(320, 240, QImage.Format.Format_RGB32)
            img.fill(QColor(60 + idx * 40, 120, 180))
            assert img.save(str(p))
            img_paths.append(p)

        view = ChatView(DeviceListModel())
        qtbot.addWidget(view)
        with qtbot.waitSignal(view.history_needed, timeout=2000):
            view.set_device(DEV_A)
        view.resize(1100, 700)
        view.show()
        qtbot.waitExposed(view)

        # 1. Vị trí thùng rác ngoài cùng trên TextBubble (mình gửi: trái; máy kia: phải)
        t_out = view.add_text_message(DEV_A, "Tin gửi đi", outgoing=True, msg_id="a" * 32)
        t_in = view.add_text_message(DEV_A, "Tin nhận về", outgoing=False, msg_id="b" * 32)
        lay_out = t_out._actions_bar.layout()
        lay_in = t_in._actions_bar.layout()
        assert lay_out is not None and lay_in is not None
        assert lay_out.itemAt(0).widget() is t_out.delete_button
        assert lay_in.itemAt(lay_in.count() - 1).widget() is t_in.delete_button

        # 2. Vị trí thùng rác ngoài cùng + chuột phải không giật trên HistoryBubble ảnh (gửi & nhận)
        now = datetime.datetime(2026, 12, 26, 14, 0, tzinfo=datetime.UTC)
        e_out = HistoryEntry(
            direction=Direction.SEND,
            device_id=DEV_A,
            device_name="Redmi Note 13",
            transfer_id="1" * 32,
            result=TransferResult.DONE,
            finished_at=now,
            names=tuple(p.name for p in img_paths),
            file_count=len(img_paths),
            total_bytes=3000,
            done_bytes=3000,
            saved_path=None,
            source_paths=tuple(str(p) for p in img_paths),
        )
        e_in = HistoryEntry(
            direction=Direction.RECEIVE,
            device_id=DEV_A,
            device_name="Redmi Note 13",
            transfer_id="2" * 32,
            result=TransferResult.DONE,
            finished_at=now + datetime.timedelta(seconds=1),
            names=(img_paths[0].name,),
            file_count=1,
            total_bytes=1000,
            done_bytes=1000,
            saved_path=str(img_paths[0]),
            saved_paths=(str(img_paths[0]),),
        )
        view.load_history(DEV_A, [e_out, e_in])
        for _ in range(6):
            QApplication.processEvents()
        qtbot.wait(50)
        for _ in range(6):
            QApplication.processEvents()

        hb_out = next(
            b
            for b in view.thread_for(DEV_A).bubbles()
            if isinstance(b, HistoryBubble) and b.entry.transfer_id == "1" * 32
        )
        hb_in = next(
            b
            for b in view.thread_for(DEV_A).bubbles()
            if isinstance(b, HistoryBubble) and b.entry.transfer_id == "2" * 32
        )
        hlay_out = hb_out._actions_bar.layout()
        hlay_in = hb_in._actions_bar.layout()
        assert hlay_out is not None and hlay_in is not None
        assert hlay_out.count() == 1 and hlay_out.itemAt(0).widget() is hb_out.more_button
        assert hlay_in.count() == 1 and hlay_in.itemAt(0).widget() is hb_in.more_button

        # Hover rồi chuột phải vào bong bóng ảnh + Qt gửi Leave khi mở QMenu -> không nhảy geometry
        for hb in (hb_out, hb_in):
            row = hb.parentWidget()
            assert row is not None
            QApplication.sendEvent(hb, QEnterEvent(QPointF(80, 40), QPointF(80, 40), QPointF(80, 40)))
            QApplication.processEvents()
            assert not hb._actions_bar.isHidden()
            card_geo = hb._card.geometry()
            card_pos_in_row = hb.mapTo(row, card_geo.topLeft())

            pos = hb._card.rect().center()
            QApplication.sendEvent(
                hb, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, hb.mapToGlobal(pos))
            )
            QApplication.sendEvent(hb, QEvent(QEvent.Type.Leave))
            QApplication.processEvents()

            # Khi menu đang mở, nút ⋯ không bị giấu vội và thẻ ảnh không dịch chuyển 1 pixel nào
            assert not hb._actions_bar.isHidden()
            assert hb._card.size() == card_geo.size()
            assert hb.mapTo(row, hb._card.geometry().topLeft()) == card_pos_in_row

            for w in QApplication.topLevelWidgets():
                if isinstance(w, QMenu) and w.objectName() == "transferBubbleContextMenu":
                    w.close()
            QApplication.processEvents()
    finally:
        theme._reset_for_tests()
        theme.apply(app)


def test_received_photo_batch_renamed_hides_detail_and_stays_frameless(qtbot, tmp_path: Path) -> None:
    """Nhận lô ảnh bị đổi tên / tiết kiệm delta vẫn ẩn dòng chữ phụ và giữ khung ảnh không viền."""
    from PySide6.QtGui import QColor, QImage, QPixmap
    from PySide6.QtWidgets import QApplication

    from teleport.app.transfers import (
        Direction,
        FileDone,
        TransferFinished,
        TransferInfo,
        TransferKey,
        TransferResult,
        TransferStatus,
        TransferStatusChanged,
    )
    from teleport.core.messages import FileEntry
    from teleport.ui import theme
    from teleport.ui.chat import ChatView, TransferBubble

    app = QApplication.instance()
    assert isinstance(app, QApplication)
    theme._reset_for_tests()
    theme.apply(app)
    try:
        orig_names = ("1000018421.png", "a.png", "b.png", "c.png")
        img_paths: list[Path] = []
        for idx in range(4):
            p = tmp_path / (f"1000018421 ({idx + 1}).png" if idx == 0 else orig_names[idx])
            im = QImage(32, 32, QImage.Format.Format_RGB32)
            im.fill(QColor(110 + idx * 15, 130, 170))
            assert im.save(str(p), "PNG")
            img_paths.append(p)

        view = ChatView(DeviceListModel())
        qtbot.addWidget(view)
        view.set_device(DEV_A)
        view.resize(900, 620)
        view.show()

        k = TransferKey(DEV_A, Direction.RECEIVE, "9" * 32)
        entries = tuple(FileEntry(n, 1_000_000, 1_700_000_000_000) for n in orig_names)
        info_active = TransferInfo(
            key=k,
            status=TransferStatus.TRANSFERRING,
            files=entries,
            names=orig_names,
            file_index=0,
            done_bytes=0,
            total_bytes=4_000_000,
            unsynced_bytes=0,
        )
        info_done = TransferInfo(
            key=k,
            status=TransferStatus.VERIFYING,
            files=entries,
            names=orig_names,
            file_index=3,
            done_bytes=4_000_000,
            total_bytes=4_000_000,
            unsynced_bytes=0,
        )
        view.handle(TransferStatusChanged(info_active))
        for idx, p in enumerate(img_paths):
            view.handle(FileDone(key=k, file_index=idx, name=orig_names[idx], path=p))
        view.handle(
            TransferFinished(
                info=info_done,
                result=TransferResult.DONE,
                by_peer=False,
                reason=None,
                file_index=3,
                reject=None,
                delta_reused_bytes=1_600_000,
            )
        )
        b = next(
            row
            for row in view.thread_for(DEV_A).bubbles()
            if isinstance(row, TransferBubble) and row.key == k
        )
        pix = QPixmap(64, 64)
        pix.fill(QColor(120, 140, 180))
        for idx, p in enumerate(img_paths):
            b.add_grid_thumbnail(pix, p, 4, slot=idx)
        QApplication.processEvents()

        assert b.detail_label.isHidden()
        assert b._is_clean_photo_bubble()
        assert not b._draws_card_frame()
        assert "1000018421 (1).png" in b.toolTip()
    finally:
        theme._reset_for_tests()
        theme.apply(app)


def test_sending_video_transfer_bubble_shows_video_thumbnail_and_single_file_detail_dialog(
    qtbot, tmp_path: Path
) -> None:
    """Gửi/gửi lại video đơn phải hiện khung ảnh thu nhỏ video ngay cả khi đang truyền;
    gửi 1 file bất kỳ phải có nút ... mở hộp thoại chi tiết tệp giống nhóm nhiều file."""
    from PySide6.QtWidgets import QFrame

    from teleport.app.transfers import TransferInfo, TransferStatus, TransferStatusChanged
    from teleport.core.messages import FileEntry
    from teleport.ui.chat import ChatView
    from teleport.ui.radar import DeviceListModel

    video = tmp_path / "video.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    design = tmp_path / "aophong.ai"
    design.write_bytes(b"%!PS-Adobe-3.0")

    view = ChatView(DeviceListModel())
    qtbot.addWidget(view)
    view.set_device(DEV_A)
    view.show()

    k_vid = TransferKey(DEV_A, Direction.SEND, "1" * 32)
    view.handle(
        TransferStatusChanged(
            TransferInfo(
                key=k_vid,
                status=TransferStatus.RECONNECTING,
                files=(FileEntry("video.mp4", 1_900_000_000, 1_700_000_000_000),),
                names=("video.mp4",),
                file_index=0,
                done_bytes=0,
                total_bytes=1_900_000_000,
                unsynced_bytes=0,
            )
        )
    )
    view.request_thumbnails_for(k_vid, (video,))
    b_vid = view.row(k_vid)
    assert b_vid is not None
    assert b_vid.source_paths == (video,)
    assert b_vid._has_thumb
    assert b_vid.thumb_label._is_video
    assert not b_vid.thumb_label.isHidden()

    k_doc = TransferKey(DEV_A, Direction.SEND, "2" * 32)
    view.handle(
        TransferStatusChanged(
            TransferInfo(
                key=k_doc,
                status=TransferStatus.TRANSFERRING,
                files=(FileEntry("aophong.ai", 1_200_000, 1_700_000_000_000),),
                names=("aophong.ai",),
                file_index=0,
                done_bytes=0,
                total_bytes=1_200_000,
                unsynced_bytes=0,
            )
        )
    )
    view.request_thumbnails_for(k_doc, (design,))
    b_doc = view.row(k_doc)
    assert b_doc is not None
    assert b_doc.can_toggle_files()
    assert b_doc.can_open_file()
    [detail_act] = [
        a for a in b_doc.build_actions_menu().actions() if a.text().replace("&", "") == "Xem chi tiết tệp"
    ]
    detail_act.trigger()
    dlg = view._group_files_dialog
    assert dlg is not None and dlg.objectName() == "chatGroupFilesDialog"
    rows = [w for w in dlg.findChildren(QFrame) if w.objectName() == "groupFileRow"]
    assert len(rows) == 1
    assert dlg.title_label.text() == "Chi tiết tệp đã gửi"
    dlg.close()
