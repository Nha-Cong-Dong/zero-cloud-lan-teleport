"""Kiểm thử hồi quy cho đợt rà soát giao diện và tính năng Desktop (Đợt 1–4)."""

from __future__ import annotations

import datetime
from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QImage, QImageReader, QPixmap
from PySide6.QtWidgets import QDialog, QToolTip, QWidget

from teleport.app.devices import DeviceView
from teleport.app.transfers import (
    Direction,
    FileDone,
    FileEntry,
    TransferFinished,
    TransferInfo,
    TransferKey,
    TransferResult,
    TransferStatus,
    TransferStatusChanged,
)
from teleport.ui import theme
from teleport.ui.activity import ActivityTracker
from teleport.ui.chat import ChatView
from teleport.ui.chat_bubbles import TransferBubble
from teleport.ui.chat_bubbles_base import THUMB_GRID_MAX_TILES, _ThumbGrid
from teleport.ui.conversations import DeviceListModel
from teleport.ui.device_panel import DeviceInfoPanel
from teleport.ui.file_preview import GroupFileItem, GroupFilesDialog
from teleport.ui.floating_bubble import FloatingBubble, animate_popup_from_bubble
from teleport.ui.home import ThisDevicePopover
from teleport.ui.thumbnails import QuickPreviewDialog, ThumbnailLoader
from teleport.ui.web_guest_page import WebGuestPage

PEER_ID = "aa" * 16


def _save_image(path: Path, fmt: str, w: int = 160, h: int = 120) -> None:
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(40, 120, 210))
    assert img.save(str(path), fmt), f"không lưu được ảnh định dạng {fmt}"


def _make_chat_view(qtbot) -> ChatView:
    model = DeviceListModel()
    model.reset(
        [
            DeviceView(
                device_id=PEER_ID,
                name="Redmi Note 13",
                paired=True,
                online=True,
                connected=True,
                addresses=(),
                port=47474,
                os="android",
            )
        ]
    )
    view = ChatView(model)
    qtbot.addWidget(view)
    view.resize(1100, 720)
    view.set_quick_actions_available(True)
    view.set_device(PEER_ID)
    view.show()
    qtbot.wait(20)
    return view


# ---- Đợt 1: Ảnh thu nhỏ, lưới ảnh & QuickPreviewDialog ----------------------------------------


def test_qimagereader_supports_core_formats_and_loader_decodes_jpg_webp(qapp, qtbot, tmp_path):
    supported = {
        bytes(fmt.data()).decode("ascii", "ignore").lower() for fmt in QImageReader.supportedImageFormats()
    }
    for fmt in ("png", "jpeg", "webp", "gif", "ico"):
        assert fmt in supported

    jpg = tmp_path / "photo.jpg"
    webp = tmp_path / "photo.webp"
    bad = tmp_path / "corrupt.jpg"
    _save_image(jpg, "JPEG")
    _save_image(webp, "WEBP")
    bad.write_bytes(b"not-a-valid-jpeg")

    loader = ThumbnailLoader()
    try:
        got: list[QPixmap | None] = []
        loader.request(jpg, got.append, size=180)
        loader.request(webp, got.append, size=180)
        loader.request(bad, got.append, size=180)
        qtbot.waitUntil(lambda: len(got) == 3, timeout=3000)
        assert loader.cached(jpg, 180) is not None
        assert loader.cached(webp, 180) is not None
        assert loader.cached(bad, 180) is None

        # Lần hai với ảnh hỏng trả None ngay từ negative cache (đồng bộ), không đẩy lại vào pool.
        sync_bad: list[QPixmap | None] = []
        loader.request(bad, sync_bad.append, size=180)
        assert sync_bad == [None]
    finally:
        loader.shutdown()


def test_thumb_grid_reserve_placeholders_single_relayout_and_file_done_past_32(
    qapp, qtbot, tmp_path, monkeypatch
):
    grid = _ThumbGrid()
    qtbot.addWidget(grid)
    relayouts = 0
    orig = grid._relayout_tiles

    def _counted():
        nonlocal relayouts
        relayouts += 1
        orig()

    monkeypatch.setattr(grid, "_relayout_tiles", _counted)
    paths = [tmp_path / f"img_{i}.jpg" for i in range(10)]
    grid.reserve_placeholders(paths, total=10)
    assert relayouts == 1
    assert len(grid.paths()) == THUMB_GRID_MAX_TILES

    # Nhận quá 32 ảnh không được làm lệch 8 ảnh đầu trong preview_media_paths.
    key = TransferKey(PEER_ID, Direction.RECEIVE, "a" * 32)
    bubble = TransferBubble(key)
    qtbot.addWidget(bubble)
    entries = tuple(FileEntry(f"p{i}.jpg", 10, 0) for i in range(40))
    names = tuple(f.name for f in entries)
    info = TransferInfo(key, TransferStatus.TRANSFERRING, entries, names, 0, 0, 400)
    bubble.set_info(info)
    for i in range(40):
        p = tmp_path / f"p{i}.jpg"
        bubble.apply_file_done(FileDone(key, i, p.name, p))
    assert len(bubble.preview_media_paths) == THUMB_GRID_MAX_TILES
    assert [p.name for p in bubble.preview_media_paths] == [f"p{i}.jpg" for i in range(THUMB_GRID_MAX_TILES)]


def test_quick_preview_grid_open_button_video_guards_and_delete_index(qapp, qtbot, tmp_path):
    p1 = tmp_path / "a.png"
    p2 = tmp_path / "b.png"
    p3 = tmp_path / "c.png"
    for p in (p1, p2, p3):
        _save_image(p, "PNG")

    dlg = QuickPreviewDialog(
        p2,
        paths=[p1, p2, p3],
        on_open=lambda _p: None,
        on_delete=lambda _p: True,
        start_in_grid=True,
    )
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.wait(30)
    assert not dlg.open_button.isVisible()

    # Xóa phần tử trước `_index` (p1, index=0 khi đang ở p2 index=1) -> vẫn giữ đúng p2!
    dlg._delete_path(p1)
    assert dlg.current_path == p2

    # Video không cho phép xoay hay sao chép khung hình.
    vid = tmp_path / "clip.mp4"
    vid.write_bytes(b"fake-video-data")
    vdlg = QuickPreviewDialog(vid, on_open=lambda _p: None)
    qtbot.addWidget(vdlg)
    vdlg.rotate_clockwise()
    assert vdlg.rotation_degrees == 0
    assert not vdlg.copy_image()


# ---- Đợt 2: Xóa khung vuông sau tooltip, menu, popover, Mica & WebGuest DropOverlay -----------


def test_tooltip_palette_and_tiplabel_translucent_and_popup_corners(qapp, qtbot):
    theme.apply(qapp, Qt.ColorScheme.Light)
    assert (
        QToolTip.palette().color(QToolTip.palette().ColorRole.ToolTipBase)
        == theme.tokens(False).surface_raised
    )

    host = QWidget()
    qtbot.addWidget(host)
    host.show()
    QToolTip.showText(QPoint(50, 50), "Xem 9 file", host)
    qapp.processEvents()
    tips = [w for w in qapp.topLevelWidgets() if w.inherits("QTipLabel")]
    assert tips, "phải tạo được QTipLabel"
    tip = tips[0]
    assert tip.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert bool(tip.windowFlags() & Qt.WindowType.NoDropShadowWindowHint)
    assert not tip.autoFillBackground()
    QToolTip.hideText()

    bubble = FloatingBubble()
    qtbot.addWidget(bubble)
    assert bubble._menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert bool(bubble._menu.windowFlags() & Qt.WindowType.NoDropShadowWindowHint)

    pop = ThisDevicePopover()
    qtbot.addWidget(pop)
    assert pop.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert bool(pop.windowFlags() & Qt.WindowType.NoDropShadowWindowHint)

    # Cửa sổ đang bật WA_TranslucentBackground (Mica) không bị đặt windowOpacity khác 1.
    mica_win = QWidget()
    qtbot.addWidget(mica_win)
    mica_win.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    mica_win.setWindowOpacity(1.0)
    animate_popup_from_bubble(mica_win, origin=QPoint(10, 10))
    assert mica_win.windowOpacity() == 1.0


def test_web_guest_drop_overlay_geometry_and_resize_no_rebuild(qapp, qtbot, tmp_path, monkeypatch):
    page = WebGuestPage()
    qtbot.addWidget(page)
    page.resize(1100, 720)
    page.show()
    qtbot.wait(20)

    mime = QMimeData()
    sample = tmp_path / "doc.txt"
    sample.write_text("abc", encoding="utf-8")
    mime.setUrls([QUrl.fromLocalFile(str(sample))])
    ev = QDragEnterEvent(
        QPointF(100, 100).toPoint(),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    page.dragEnterEvent(ev)
    assert ev.isAccepted()
    assert page._drop_overlay.geometry() == page.rect()

    rebuilds = 0
    orig_rebuild = page._rebuild_chat_list

    def _counted_rebuild(*args, **kwargs):
        nonlocal rebuilds
        rebuilds += 1
        return orig_rebuild(*args, **kwargs)

    monkeypatch.setattr(page, "_rebuild_chat_list", _counted_rebuild)
    page.resize(1040, 720)
    qtbot.wait(20)
    assert rebuilds == 0


# ---- Đợt 3 & 4: I/O, Liên kết, Cập nhật bảng phải, Xóa lịch sử, Xóa file lẻ, Tìm kiếm --------


def test_device_panel_shared_photo_month_avoids_os_stat(tmp_path):
    missing = tmp_path / "missing.jpg"
    ts = datetime.datetime(2026, 12, 15, 10, 0).timestamp()
    assert DeviceInfoPanel._shared_photo_month(missing, ts) == (2026, 12)
    assert DeviceInfoPanel._shared_photo_month(missing, 0.0) is None


def test_shared_links_preserve_case_and_refresh_live_and_search_sync(qapp, qtbot, tmp_path):
    view = _make_chat_view(qtbot)
    assert not view.info_panel.isHidden()

    url = "https://youtu.be/AbCdEf123XyZ"
    view.add_text_message(PEER_ID, f"Xem clip {url}.", outgoing=True, msg_id="m1")
    assert view.info_panel._shared_links == [url]

    # Tìm kiếm cập nhật số kết quả khi thêm và xóa tin nhắn.
    view.open_search()
    view.search_bar.edit.setText("clip")
    assert "1" in view.search_bar.count_label.text()
    view.add_text_message(PEER_ID, "Clip hai", outgoing=False, msg_id="m2")
    assert "2" in view.search_bar.count_label.text()
    view.remove_text_message(PEER_ID, "m2")
    assert "1" in view.search_bar.count_label.text()

    # TransferFinished(DONE) cập nhật ngay cột phải.
    photo = tmp_path / "cam.png"
    _save_image(photo, "PNG")
    key = TransferKey(PEER_ID, Direction.RECEIVE, "b" * 32)
    info = TransferInfo(
        key, TransferStatus.TRANSFERRING, (FileEntry("cam.png", 10, 0),), ("cam.png",), 0, 0, 10
    )
    view.handle(TransferStatusChanged(info))
    view.handle(FileDone(key, 0, "cam.png", photo))
    view.handle(TransferFinished(info, TransferResult.DONE, False, None, None, None))
    assert any(p == photo for p, _at in view.info_panel._shared_photos)


def test_clear_history_removes_finished_session_bubbles_and_activity(qapp, qtbot):
    view = _make_chat_view(qtbot)
    view.add_text_message(PEER_ID, "Tin nhắn phiên", outgoing=True, msg_id="s1")

    done_key = TransferKey(PEER_ID, Direction.SEND, "c" * 32)
    done_info = TransferInfo(
        done_key, TransferStatus.TRANSFERRING, (FileEntry("a.txt", 5, 0),), ("a.txt",), 0, 0, 5
    )
    view.handle(TransferStatusChanged(done_info))
    view.handle(TransferFinished(done_info, TransferResult.DONE, False, None, None, None))

    active_key = TransferKey(PEER_ID, Direction.SEND, "d" * 32)
    active_info = TransferInfo(
        active_key, TransferStatus.TRANSFERRING, (FileEntry("b.txt", 50, 0),), ("b.txt",), 0, 10, 50
    )
    view.handle(TransferStatusChanged(active_info))

    view.invalidate_history(PEER_ID, include_finished_session=True)
    thread = view.thread_for(PEER_ID)
    assert thread is not None
    remaining = thread.bubbles()
    assert len(remaining) == 1
    assert isinstance(remaining[0], TransferBubble) and remaining[0].key == active_key

    tracker = ActivityTracker()
    tracker.handle(TransferStatusChanged(done_info), 100.0)
    tracker.handle(TransferFinished(done_info, TransferResult.DONE, False, None, None, None), 101.0)
    assert tracker.get(PEER_ID).last is not None
    changed = tracker.clear_finished(PEER_ID)
    assert changed == frozenset({PEER_ID})
    assert tracker.get(PEER_ID).last is None


def test_transfer_bubble_remove_path_item_syncs_info_names_and_group_dialog_batch(qapp, qtbot, tmp_path):
    p1 = tmp_path / "one.png"
    p2 = tmp_path / "two.png"
    p3 = tmp_path / "three.png"
    for p in (p1, p2, p3):
        _save_image(p, "PNG")

    key = TransferKey(PEER_ID, Direction.SEND, "e" * 32)
    bubble = TransferBubble(key)
    qtbot.addWidget(bubble)
    entries = tuple(FileEntry(p.name, 10, 0) for p in (p1, p2, p3))
    names = tuple(p.name for p in (p1, p2, p3))
    info = TransferInfo(key, TransferStatus.TRANSFERRING, entries, names, 0, 0, 30)
    bubble.set_info(info)
    bubble.set_source_paths((p1, p2, p3))
    bubble.finish(TransferFinished(info, TransferResult.DONE, False, None, None, None))

    assert bubble.remove_path_item(p1, 0)
    assert bubble.info is not None
    assert bubble.info.names == ("two.png", "three.png")
    assert len(bubble.info.files) == 2

    # GroupFilesDialog cập nhật media_batch động sau khi xóa 1 ảnh.
    opened_batches: list[list[Path]] = []
    items = [
        GroupFileItem(name=p.name, meta="10 B", path=p, size_bytes=10, key=str(i), can_delete=True)
        for i, p in enumerate((p1, p2, p3))
    ]
    dlg = GroupFilesDialog(
        items=items,
        title_builder=lambda n: f"{n} tệp",
        on_preview_media=lambda _p, batch: opened_batches.append(list(batch)),
        on_delete_item=lambda _it: True,
    )
    qtbot.addWidget(dlg)
    dlg.show()
    # Xóa p1 rồi bấm xem p2 -> batch truyền vào preview không còn p1.
    dlg._items.pop(0)
    preview_btns = [b for b in dlg.findChildren(QWidget) if b.accessibleName() == "Xem ảnh"]
    assert len(preview_btns) >= 2
    preview_btns[1].click()  # type: ignore[attr-defined]
    assert opened_batches and p1 not in opened_batches[-1] and p2 in opened_batches[-1]


def test_web_guest_close_dialogs_closes_all_nonmodal_dialogs(qapp, qtbot):
    page = WebGuestPage()
    qtbot.addWidget(page)
    d1, d2, d3, d4 = (QDialog(page) for _ in range(4))
    for d in (d1, d2, d3, d4):
        d.show()
    page._preview_dialog = d1  # type: ignore[assignment]
    page._doc_preview_dialog = d2  # type: ignore[assignment]
    page._group_list_dialog = d3
    page._qr_zoom_dialog = d4
    page.close_dialogs()
    for d in (d1, d2, d3, d4):
        assert not d.isVisible()
    assert page._preview_dialog is None
    assert page._doc_preview_dialog is None
    assert page._group_list_dialog is None
    assert page._qr_zoom_dialog is None
