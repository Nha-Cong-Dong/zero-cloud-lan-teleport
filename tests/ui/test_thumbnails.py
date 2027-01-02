"""Kiểm thử `teleport.ui.thumbnails.ThumbnailLoader` (giải mã nền, LRU cache, giới hạn kích thước)."""

from __future__ import annotations

from PySide6.QtGui import QColor, QImage, QPixmap

from teleport.ui import thumbnails
from teleport.ui.thumbnails import ThumbnailLoader


def _make_png(path, width: int = 240, height: int = 160) -> None:
    img = QImage(width, height, QImage.Format.Format_RGBA8888)
    img.fill(QColor(30, 144, 255))
    assert img.save(str(path), "PNG")


def test_thumbnail_loader_decodes_async_caches_and_scales(qapp, qtbot, tmp_path):
    p = tmp_path / "photo.png"
    _make_png(p, 320, 160)
    loader = ThumbnailLoader(limit=4)
    try:
        got: list[QPixmap | None] = []
        loader.request(p, got.append, size=72)
        qtbot.waitUntil(lambda: len(got) == 1, timeout=3000)
        pix = got[0]
        assert isinstance(pix, QPixmap) and not pix.isNull()
        assert max(pix.width(), pix.height()) <= 72

        # Lần hai trả ngay từ đệm (đồng bộ).
        second: list[QPixmap | None] = []
        loader.request(p, second.append, size=72)
        assert len(second) == 1 and second[0] is not None
        assert loader.cached(p, 72) is not None
    finally:
        loader.shutdown()


def test_thumbnail_loader_lru_evicts_oldest_and_skips_non_images(qapp, qtbot, tmp_path):
    p1, p2, p3 = tmp_path / "a.png", tmp_path / "b.png", tmp_path / "c.png"
    for p in (p1, p2, p3):
        _make_png(p, 100, 100)
    txt = tmp_path / "note.txt"
    txt.write_text("hi", encoding="utf-8")

    loader = ThumbnailLoader(limit=2)
    try:
        called = 0

        def on_txt(_pix):
            nonlocal called
            called += 1

        loader.request(txt, on_txt)
        assert called == 0

        res: list = []
        for p in (p1, p2):
            loader.request(p, res.append, size=48)
        qtbot.waitUntil(lambda: len(res) == 2, timeout=3000)
        # Truy cập lại p1 để p2 trở thành mục cũ nhất -> nạp p3 sẽ đẩy p2.
        loader.request(p1, lambda _pix: None, size=48)
        loader.request(p3, res.append, size=48)
        qtbot.waitUntil(lambda: len(res) == 3, timeout=3000)
        assert loader.cached(p1, 48) is not None
        assert loader.cached(p2, 48) is None
        assert loader.cached(p3, 48) is not None
    finally:
        loader.shutdown()


def test_thumbnail_loader_respects_max_file_bytes(qapp, qtbot, tmp_path, monkeypatch):
    p = tmp_path / "big.png"
    _make_png(p, 120, 120)
    monkeypatch.setattr(thumbnails, "THUMB_MAX_FILE_BYTES", 10)
    loader = ThumbnailLoader()
    try:
        got: list = []
        loader.request(p, got.append)
        qtbot.waitUntil(lambda: len(got) == 1, timeout=3000)
        assert got == [None]
        assert loader.cached(p) is None
    finally:
        loader.shutdown()


def test_quick_preview_dialog_and_bubble_thumbnail_click(qapp, qtbot, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtTest import QTest

    from teleport.core.transfer import Direction, TransferKey
    from teleport.ui.chat_bubbles import TransferBubble
    from teleport.ui.thumbnails import QuickPreviewDialog

    img_path = tmp_path / "pic.png"
    _make_png(img_path, 300, 200)

    opened: list[object] = []
    dlg = QuickPreviewDialog(img_path, on_open=opened.append)
    qtbot.addWidget(dlg)
    assert dlg.windowModality() == Qt.WindowModality.NonModal
    dlg.show()
    dlg.resize(520, 380)
    qtbot.waitUntil(lambda: not dlg._loading, timeout=3000)
    pix = dlg.image_label.pixmap()
    assert pix is not None and not pix.isNull()
    assert not dlg.name_label.isVisible()
    assert not dlg.info_panel.isVisible()
    assert "pic.png" in dlg.info_details_label.text()
    dlg.info_button.click()
    assert dlg.info_panel.isVisible()
    dlg.toggle_info_panel()
    assert not dlg.info_panel.isVisible()

    dlg.open_button.click()
    assert opened == [img_path]

    esc = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(esc)
    assert esc.isAccepted()
    assert not dlg.isVisible()

    # File thiếu/lỗi hiện câu thông báo
    bad = QuickPreviewDialog(tmp_path / "missing.png")
    qtbot.addWidget(bad)
    assert bad.image_label.text() != ""
    assert not bad.open_button.isVisible()

    # Bấm thumb trên TransferBubble phát thumbnail_clicked
    k = TransferKey("d1" * 16, Direction.RECEIVE, "a" * 32)
    bubble = TransferBubble(k)
    qtbot.addWidget(bubble)
    thumb = QPixmap(48, 48)
    thumb.fill(QColor(10, 20, 30))
    bubble.set_thumbnail(thumb, img_path)
    bubble.show()
    clicks: list[object] = []
    bubble.thumbnail_clicked.connect(clicks.append)
    QTest.mouseClick(bubble.thumb_label, Qt.MouseButton.LeftButton)
    assert clicks == [img_path]


def test_quick_preview_zoom_and_fullscreen(qapp, qtbot, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent

    from teleport.ui.thumbnails import QuickPreviewDialog

    img_path = tmp_path / "zoom_pic.png"
    _make_png(img_path, 400, 300)

    dlg = QuickPreviewDialog(img_path)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.resize(760, 540)
    qtbot.waitUntil(lambda: not dlg._loading, timeout=3000)
    qtbot.wait(20)

    assert dlg.zoom_out_button.isVisible()
    assert dlg.zoom_reset_button.isVisible()
    assert dlg.zoom_slider.isVisible()
    assert dlg.zoom_in_button.isVisible()
    assert dlg.fullscreen_button.isVisible()
    assert dlg.rotate_button.isVisible()
    assert dlg.copy_button.isVisible()
    assert not dlg.reveal_button.isVisible()
    assert not dlg.prev_button.isVisible()
    assert not dlg.next_button.isVisible()
    assert "PNG" in dlg.info_details_label.text()
    assert "400 × 300" in dlg.info_details_label.text()
    assert dlg.meta_label.text() == ""
    assert dlg.zoom_factor == 1.0
    base_w = dlg.image_label.pixmap().width()

    # Phóng to bằng nút +, đặt lại 100%, thu nhỏ bằng nút - và đồng bộ thanh trượt
    dlg.zoom_in_button.click()
    assert dlg.zoom_factor > 1.0
    assert dlg.image_label.pixmap().width() > base_w
    assert dlg.zoom_reset_button.text() != "100%"
    assert dlg.zoom_slider.value() == round(dlg.zoom_factor * 100)

    dlg.zoom_slider.setValue(200)
    assert abs(dlg.zoom_factor - 2.0) < 1e-6
    assert dlg.zoom_reset_button.text() == "200%"

    dlg.zoom_reset_button.click()
    assert dlg.zoom_factor == 1.0
    assert dlg.zoom_reset_button.text() == "100%"
    assert dlg.zoom_slider.value() == 100

    dlg.zoom_out_button.click()
    assert dlg.zoom_factor < 1.0

    plus = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Plus, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(plus)
    assert plus.isAccepted()
    assert abs(dlg.zoom_factor - 1.0) < 1e-6

    minus = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Minus, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(minus)
    assert minus.isAccepted()
    assert dlg.zoom_factor < 1.0

    zero = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_0, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(zero)
    assert zero.isAccepted()
    assert dlg.zoom_factor == 1.0

    # Xoay phải bằng nút và phím R -> đổi kích thước ảnh + copy đúng ảnh đã xoay
    dlg.rotate_button.click()
    assert dlg.rotation_degrees == 90
    assert "300 × 400" in dlg.info_details_label.text()

    r_ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_R, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(r_ev)
    assert r_ev.isAccepted()
    assert dlg.rotation_degrees == 180
    assert "400 × 300" in dlg.info_details_label.text()

    dlg.rotate_button.click()
    assert dlg.rotation_degrees == 270
    assert "300 × 400" in dlg.info_details_label.text()

    # Bật toàn màn hình rồi bấm Esc để thoát toàn màn hình (không đóng cửa sổ)
    dlg.fullscreen_button.click()
    qtbot.wait(30)
    assert dlg.isFullScreen()

    esc = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(esc)
    qtbot.wait(30)
    assert esc.isAccepted()
    assert not dlg.isFullScreen()
    assert dlg.isVisible()

    # Sao chép ảnh đã xoay vào clipboard qua nút và Ctrl+C
    clip = qapp.clipboard()
    clip.clear()
    dlg.copy_button.click()
    copied_img = clip.image()
    assert not copied_img.isNull()
    assert (copied_img.width(), copied_img.height()) == (300, 400)
    assert dlg.copy_button.label == "Đã sao chép"

    clip.clear()
    copy_ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    dlg.keyPressEvent(copy_ev)
    assert copy_ev.isAccepted()
    assert not clip.image().isNull()

    # Ảnh lỗi -> ẩn thanh điều khiển ảnh
    bad = QuickPreviewDialog(tmp_path / "missing.png")
    qtbot.addWidget(bad)
    assert not bad.rotate_button.isVisible()
    assert not bad.copy_button.isVisible()
    assert not bad.zoom_in_button.isVisible()
    assert not bad.zoom_slider.isVisible()
    assert not bad.fullscreen_button.isVisible()


def test_quick_preview_gallery_navigation_and_reveal(qapp, qtbot, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent

    from teleport.ui.thumbnails import QuickPreviewDialog

    p1 = tmp_path / "one.png"
    p2 = tmp_path / "two.png"
    p3 = tmp_path / "three.png"
    _make_png(p1, 200, 120)
    _make_png(p2, 320, 240)
    _make_png(p3, 180, 180)

    revealed: list[object] = []
    dlg = QuickPreviewDialog(p1, paths=[p1, p2, p3], on_reveal=revealed.append)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.resize(760, 540)
    qtbot.waitUntil(lambda: not dlg._loading, timeout=3000)
    qtbot.wait(20)

    assert dlg.reveal_button.isVisible()
    assert dlg.prev_button.isVisible()
    assert dlg.next_button.isVisible()
    assert not dlg.prev_button.isEnabled()
    assert dlg.next_button.isEnabled()
    assert "1 / 3" in dlg.meta_label.text()

    dlg.next_button.click()
    qtbot.waitUntil(lambda: not dlg._loading, timeout=3000)
    assert dlg.current_path == p2
    assert dlg.prev_button.isEnabled()
    assert dlg.next_button.isEnabled()
    assert "2 / 3" in dlg.meta_label.text()
    assert "320 × 240" in dlg.info_details_label.text()

    right_ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(right_ev)
    assert right_ev.isAccepted()
    assert dlg.current_path == p3
    assert not dlg.next_button.isEnabled()
    assert "3 / 3" in dlg.meta_label.text()

    dlg.reveal_button.click()
    assert revealed == [p3]

    left_ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier)
    dlg.keyPressEvent(left_ev)
    assert left_ev.isAccepted()
    assert dlg.current_path == p2

    dlg.prev_button.click()
    assert dlg.current_path == p1
    assert not dlg.prev_button.isEnabled()


def test_quick_preview_opens_with_theme_applied(qapp, qtbot, tmp_path):
    """Mở `QuickPreviewDialog` khi đã áp theme ứng dụng không bị `AttributeError` trong `changeEvent`."""
    from teleport.ui import theme
    from teleport.ui.thumbnails import QuickPreviewDialog

    theme.apply(qapp)
    img_path = tmp_path / "themed.png"
    _make_png(img_path, 240, 160)

    dlg = QuickPreviewDialog(img_path, paths=[img_path])
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitUntil(lambda: not dlg._loading, timeout=3000)
    qtbot.wait(20)

    assert dlg.isVisible()
    assert not dlg.image_label.pixmap().isNull()


def test_quick_preview_nav_buttons_stay_pinned_to_viewport_edges(qapp, qtbot, tmp_path):
    """Nút < / > luôn căn giữa theo chiều dọc ở hai mép trái/phải khung ảnh kể cả khi mở từ lưới
    hay bật bảng thông số hoặc đổi kích thước cửa sổ."""
    from teleport.ui.thumbnails import QuickPreviewDialog

    p1 = tmp_path / "p1.png"
    p2 = tmp_path / "p2.png"
    p3 = tmp_path / "p3.png"
    for p in (p1, p2, p3):
        _make_png(p, 400, 300)

    dlg = QuickPreviewDialog(p2, paths=[p1, p2, p3], start_in_grid=True)
    qtbot.addWidget(dlg)
    dlg.resize(1000, 720)
    dlg.show()
    qtbot.wait(30)

    # Chuyển từ tab "Tất cả ảnh" sang xem ảnh đơn -> nút < / > phải căn đúng 2 mép trái/phải
    dlg._open_from_grid(1)
    qtbot.waitUntil(lambda: not dlg._loading, timeout=3000)
    qtbot.wait(30)
    vp = dlg.scroll_area.viewport().geometry()
    assert dlg.prev_button.isVisible()
    assert dlg.next_button.isVisible()
    assert dlg.prev_button.x() == vp.left() + 14
    assert dlg.next_button.x() == vp.left() + vp.width() - dlg.next_button.width() - 14
    assert abs(dlg.prev_button.y() - (vp.top() + (vp.height() - dlg.prev_button.height()) // 2)) <= 2

    # Mở bảng thông số làm thu hẹp chiều cao khung ảnh -> nút < / > tự căn giữa dọc lại
    dlg.toggle_info_panel()
    qtbot.wait(30)
    vp2 = dlg.scroll_area.viewport().geometry()
    assert vp2.height() < vp.height()
    assert abs(dlg.prev_button.y() - (vp2.top() + (vp2.height() - dlg.prev_button.height()) // 2)) <= 2
    assert dlg.next_button.x() == vp2.left() + vp2.width() - dlg.next_button.width() - 14

    # Phóng to cửa sổ -> nút > bám đúng mép phải mới
    dlg.resize(1280, 800)
    qtbot.wait(30)
    vp3 = dlg.scroll_area.viewport().geometry()
    assert vp3.width() > vp2.width()
    assert dlg.next_button.x() == vp3.left() + vp3.width() - dlg.next_button.width() - 14


def test_quick_preview_async_small_image_no_error_flash_and_close_shuts_down(
    qapp, qtbot, tmp_path, monkeypatch
):
    """Ảnh <= 2 MiB giải mã ngoài UI thread, không chớp lỗi giả khi tải và đóng dọn sạch pool/thumbs."""
    import threading

    from teleport.ui.thumbnails import QuickPreviewDialog

    img_path = tmp_path / "small.png"
    _make_png(img_path, 160, 120)
    assert img_path.stat().st_size < 2 * 1024 * 1024

    decode_threads: list[threading.Thread] = []
    started = threading.Event()
    release = threading.Event()
    orig_decode = QuickPreviewDialog._decode_source_image

    def _blocked_decode(path):
        decode_threads.append(threading.current_thread())
        started.set()
        release.wait(timeout=3.0)
        return orig_decode(path)

    monkeypatch.setattr(QuickPreviewDialog, "_decode_source_image", staticmethod(_blocked_decode))

    dlg = QuickPreviewDialog(img_path)
    qtbot.addWidget(dlg)
    dlg.show()
    assert started.wait(timeout=3.0)
    # Trong lúc đang giải mã nền: không được hiện thông báo lỗi giả.
    assert dlg._loading is True
    assert dlg.image_label.text() == ""
    assert decode_threads and decode_threads[0] is not threading.main_thread()

    release.set()
    qtbot.waitUntil(lambda: not dlg._loading, timeout=3000)
    assert not dlg.image_label.pixmap().isNull()

    # Đóng cửa sổ phải đánh dấu _closed, bridge.closing và gọi _thumbs.shutdown() khi tự sở hữu thumbs.
    shutdown_called = False
    orig_shutdown = dlg._thumbs.shutdown

    def _track_shutdown() -> None:
        nonlocal shutdown_called
        shutdown_called = True
        orig_shutdown()

    monkeypatch.setattr(dlg._thumbs, "shutdown", _track_shutdown)
    dlg.close()
    assert dlg._closed is True
    assert dlg._preview_bridge.closing is True
    assert shutdown_called is True

    # Callback muộn sau khi đóng không được làm lỗi hay đụng vào widget đã hủy.
    dlg._on_async_source_loaded(dlg._load_gen, QImage(10, 10, QImage.Format.Format_RGBA8888))
