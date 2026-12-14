"""Kiểm thử Wave 4 UI: lịch sử clipboard RAM, ảnh ClipboardNote, ReceiptViewerDialog, dry-run routing."""

from __future__ import annotations

import datetime
import hashlib
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QPushButton

from teleport.app import receipts as app_receipts
from teleport.app.clipboard import LocalClipboardHistory
from teleport.core.merkle import merkle_root
from teleport.core.messages import ClipKind
from teleport.core.receipts import ReceiptFile
from teleport.core.routing import RoutingRule
from teleport.core.transfer import Direction
from teleport.trust.identity import load_or_create_identity
from teleport.ui.chat_bubbles_items import ClipboardNote
from teleport.ui.clipboard_history import ClipboardHistoryDialog
from teleport.ui.radar import DeviceListModel
from teleport.ui.receipt_dialog import ReceiptViewerDialog
from teleport.ui.settings import SettingsPage


def _sample_png_bytes() -> bytes:
    img = QImage(16, 16, QImage.Format.Format_ARGB32)
    img.fill(0xFF22AA66)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buf, "PNG")
    return bytes(buf.data().data())


def test_local_clipboard_history_ram_caps_search_and_privacy() -> None:
    """Bộ đệm clipboard RAM giới hạn 25 mục / 32 MiB, lọc được và repr không lộ nội dung (mvp N9)."""
    hist = LocalClipboardHistory(max_items=3, max_bytes=2048)
    e1 = hist.add(
        kind=ClipKind.TEXT, direction="in", peer_id="a" * 32, peer_name="PC-A", size=10, text="secret-token-1"
    )
    assert e1 is not None
    assert "secret-token-1" not in repr(e1)
    hist.add(
        kind=ClipKind.TEXT, direction="in", peer_id="a" * 32, peer_name="PC-A", size=10, text="secret-token-1"
    )
    assert len(hist.entries()) == 1  # chống trùng mục liên tiếp

    hist.add(
        kind=ClipKind.TEXT,
        direction="in",
        peer_id="b" * 32,
        peer_name="Laptop-B",
        size=12,
        text="hello world",
    )
    hist.add(
        kind=ClipKind.TEXT,
        direction="out",
        peer_id="b" * 32,
        peer_name="Laptop-B",
        size=12,
        text="third item",
    )
    hist.add(
        kind=ClipKind.TEXT, direction="in", peer_id="c" * 32, peer_name="Phone-C", size=12, text="fourth item"
    )
    assert len(hist.entries()) == 3
    assert [e.text for e in hist.entries()] == ["fourth item", "third item", "hello world"]
    assert len(hist.search("laptop")) == 2
    assert len(hist.search("fourth")) == 1
    hist.clear()
    assert hist.entries() == () and hist.total_bytes == 0


def test_clipboard_history_dialog_and_image_note(qtbot) -> None:
    """Hộp thoại lịch sử clipboard tìm kiếm, chép lại văn bản/ảnh và ClipboardNote hiện thumbnail ảnh."""
    png = _sample_png_bytes()
    hist = LocalClipboardHistory()
    hist.add(
        kind=ClipKind.TEXT, direction="in", peer_id="a" * 32, peer_name="Alice", size=9, text="copy-me!!"
    )
    hist.add(
        kind=ClipKind.PNG,
        direction="in",
        peer_id="b" * 32,
        peer_name="Bob",
        size=len(png),
        image_png=png,
        image_size=(16, 16),
    )

    dlg = ClipboardHistoryDialog(hist)
    qtbot.addWidget(dlg)
    dlg.show()
    assert len(dlg._rows) == 2

    dlg.search_edit.setText("Alice")
    assert len(dlg._rows) == 1
    copy_btn = dlg._rows[0].findChild(QPushButton, "clipboardHistoryCopyButton")
    assert copy_btn is not None
    copy_btn.click()
    cb = QApplication.clipboard()
    assert cb is not None and cb.text() == "copy-me!!"

    dlg.clear_button.click()
    assert hist.entries() == ()
    dlg.close()

    # ClipboardNote với ảnh PNG hiện thumbnail + nút Chép lại
    note = ClipboardNote(
        "b" * 32,
        ok=True,
        kind=ClipKind.PNG,
        size=len(png),
        image_size=(16, 16),
        image_png=png,
        peer="Bob",
    )
    qtbot.addWidget(note)
    assert note.thumb_label is not None
    assert not note.copy_button.isHidden()
    note.copy_button.click()
    assert cb is not None and not cb.image().isNull()


def test_receipt_viewer_dialog_displays_details_and_verifies_folder(qtbot, tmp_path: Path) -> None:
    """ReceiptViewerDialog hiển thị chi tiết chữ ký, danh sách file và đối chiếu thư mục."""
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    files_dir = tmp_path / "files"
    files_dir.mkdir()
    sample = files_dir / "doc.txt"
    sample.write_bytes(b"verified-body")

    ident = load_or_create_identity(cfg)
    mroot = merkle_root(hashlib.sha256(b"verified-body").digest()).hex()
    rec = app_receipts.create_receipt(
        ident,
        transfer_id="cc" * 16,
        direction=Direction.RECEIVE,
        completed_at=datetime.datetime(2026, 12, 1, 10, 0, 0, tzinfo=datetime.UTC),
        peer_device_id="dd" * 16,
        peer_name="Peer-Z",
        files=(ReceiptFile(name="doc.txt", size=13, merkle_root=mroot),),
    )
    rpath = app_receipts.save_receipt(
        app_receipts.receipt_path_for(cfg, "cc" * 16, Direction.RECEIVE),
        rec,
    )
    trusted = app_receipts.known_trusted_fingerprints(cfg)
    ver = app_receipts.verify_receipt(rpath, trusted_fingerprints=trusted)
    dlg = ReceiptViewerDialog(config_dir=cfg, receipt_path=rpath, verification=ver)
    qtbot.addWidget(dlg)
    dlg.show()
    assert dlg.files_tree.topLevelItemCount() == 1
    assert dlg.files_tree.topLevelItem(0).text(0) == "doc.txt"
    assert dlg.verify_folder_btn.isEnabled()

    dlg._start_folder_verify(str(files_dir))
    qtbot.waitUntil(lambda: dlg.verify_folder_btn.isEnabled(), timeout=5000)
    assert "1/1" in dlg.folder_result_label.text()
    dlg.close()


def test_settings_routing_dry_run_bar_and_exclude_patterns(qtbot, tmp_path: Path) -> None:
    """Thanh thử quy tắc (dry-run) cập nhật trực tiếp theo exclude_patterns."""
    model = DeviceListModel()
    page = SettingsPage(model)
    qtbot.addWidget(page)
    dest = tmp_path / "videos"
    dest.mkdir()
    rule = RoutingRule(
        id="r1",
        name="Video",
        destination=str(dest),
        patterns=("*.mp4", "*.mkv"),
        exclude_patterns=("draft_*",),
    )
    page.set_routing_rules([rule])
    assert not page.routing_test_bar.isHidden()

    page.routing_test_input.setText("clip.mp4")
    assert "Video" in page.routing_test_result.text()

    page.routing_test_input.setText("draft_clip.mp4")
    assert "Video" not in page.routing_test_result.text()
    page.close()
