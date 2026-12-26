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
    assert not b.resend_button.isHidden()
    assert list(b._drag_paths()) == [src]
    sent: list[list[Path]] = []
    b.resend_clicked.connect(sent.append)
    b.resend_button.click()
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
    imgs = [tmp_path / f"img_{i}.png" for i in range(5)]

    # Mô phỏng FileDone gọi lặp cho 3 ảnh đầu: không được nhân đôi thành 4 ô.
    for p in imgs[:2]:
        b.add_grid_thumbnail(pix, p, total=2)
    for p in imgs[:3]:
        b.add_grid_thumbnail(pix, p, total=3)
    assert len(b.thumb_grid._tiles) == 3
    assert b.thumb_grid._tiles[2]._extra_count == 0
    for idx, tile in enumerate(b.thumb_grid._tiles):
        pos = b.thumb_grid._grid.getItemPosition(b.thumb_grid._grid.indexOf(tile))
        assert pos[0] == idx // 2 and pos[1] == idx % 2

    # Thêm ảnh thứ 4 và báo tổng 5 ảnh -> 4 ô, ô cuối hiện +1.
    b.add_grid_thumbnail(pix, imgs[3], total=5)
    b.add_grid_thumbnail(pix, imgs[4], total=5)
    assert len(b.thumb_grid._tiles) == 4
    assert b.thumb_grid._tiles[3]._extra_count == 1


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
    assert not b_in._actions_bar.isHidden()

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
