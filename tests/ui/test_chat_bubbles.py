"""Bong bóng của luồng chat `teleport.ui.chat_bubbles` (spec B3 mục 4, mục 9 thắng; T-B: B1–B7).

Viết từ spec, không từ code.

- B1: ba hàm thuần `file_icon`, `needs_separator`, `separator_text`.
- B2–B7: `TransferBubble` dựng qua `ChatView.handle` (mục 5: `ChatView` giữ API của `TransfersView`;
  `view.row(key)` chỉ trả bong bóng của phiên, 9.11). Sự kiện giả dựng bằng dataclass thật của
  `teleport.app.transfers` / `teleport.core.transfer` (không socket).

Seam: `teleport.ui.chat._wall_now` (9.13, đọc lúc gọi) cho `at` của bong bóng phiên;
`teleport.ui.chat.open_url`
(mục 2: seam dời từ `transfers_view` sang `chat`).

Chữ: câu mvp mục 8 lấy bằng chính hàm chữ thuần còn lại trong `ui/transfers_view.py` (`result_message`,
`result_status`, `done_text`) vì spec nói “giữ nguyên chữ”; chữ mới của B3 (“Đã lưu”, “Đã gửi”, “Gửi lại”,
“Hôm nay …”) chép từ spec.
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QWidget

PEER_ID = "a71c04d2" + "e" * 24
OTHER_ID = "0f0f0f0f" + "1" * 24
PEER = "PC-Nha"
OTHER = "Laptop-Minh"

# ---- Chữ mới của B3 (spec mục 4, 9.8) -----------------------------------------------------------
SAVED = "Đã lưu"
SENT = "Đã gửi"
OPEN_FOLDER = "Hiện trong thư mục"  # spec-f4 mục 2.4 (trước: “Mở thư mục”)
RESEND = "Gửi lại"
CANCEL = "Hủy"

# Giờ địa phương cố định cho các bong bóng của phiên.
NOW = datetime.datetime(2026, 10, 31, 10, 40).timestamp()
MiB = 2**20


# =================================================================================================
# Hàm phụ trợ (định nghĩa tại chỗ: không import conftest)
# =================================================================================================


class Clock:
    """Đồng hồ treo tường giả cho seam `chat._wall_now`."""

    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def key(direction: str = "send", transfer_id: str = "c" * 32, device_id: str = PEER_ID):
    from teleport.core.transfer import Direction, TransferKey

    return TransferKey(device_id, Direction(direction), transfer_id)


def entry(index: int, name: str, size: int):
    from teleport.core.messages import FileEntry, MessageError

    try:
        return FileEntry(name, size, 1_700_000_000_000)
    except MessageError:
        return FileEntry(f"raw{index}.bin", size, 1_700_000_000_000)


def info(k, status="transferring", files=(("video.mp4", 1000 * MiB),), done=0, total=None, unsynced=0):
    from teleport.core.transfer import TransferInfo, TransferStatus

    entries = tuple(entry(i, n, s) for i, (n, s) in enumerate(files))
    return TransferInfo(
        key=k,
        status=TransferStatus(status),
        files=entries,
        names=tuple(n for n, _ in files),
        file_index=0,
        done_bytes=done,
        total_bytes=sum(s for _, s in files) if total is None else total,
        unsynced_bytes=unsynced,
    )


def status_changed(k, status: str, **kw):
    from teleport.app.transfers import TransferStatusChanged

    return TransferStatusChanged(info(k, status, **kw))


def progress(k, shown: int, total: int = 1000 * MiB, bps: float = 85.2 * MiB, eta=62.0, **kw):
    from teleport.app.transfers import TransferProgress

    return TransferProgress(
        info(k, kw.pop("status", "transferring"), total=total, **kw),
        bps,
        eta,
        shown_bytes=shown,
        idle_seconds=0.0,
    )


def finished(k, result: str, *, by_peer: bool = False, status: str = "transferring", **kw):
    from teleport.app.transfers import TransferFinished, TransferResult

    return TransferFinished(
        info=info(k, status, **kw),
        result=TransferResult(result),
        by_peer=by_peer,
        reason=None,
        file_index=0,
        reject=None,
    )


def file_done(k, path: Path | None, index: int = 0, name: str = "video.mp4"):
    from teleport.app.transfers import FileDone

    return FileDone(key=k, file_index=index, name=name, path=path)


def dview(device_id: str, name: str, *, online: bool = True, connected: bool = True):
    from teleport.app.devices import DeviceView

    return DeviceView(
        device_id=device_id,
        name=name,
        os="windows",
        paired=True,
        online=online,
        connected=connected,
        addresses=("192.0.2.7",) if online else (),
        port=47474 if online else None,
    )


def label_texts(widget) -> list[str]:
    """Chữ mọi `QLabel` đang hiện (so với `widget`) bên trong `widget`."""
    return [lb.text() for lb in widget.findChildren(QLabel) if lb.isVisibleTo(widget) and lb.text()]


def bubble_text(bubble) -> str:
    """Mọi chữ hiện trên bong bóng, cộng tên đầy đủ của tiêu đề (tiêu đề có thể bị cắt giữa)."""
    parts = label_texts(bubble)
    full = bubble.title_label.accessibleName()
    if full:
        parts.append(full)
    return "\n".join(parts)


def shown(widget, root) -> bool:
    return widget.isVisibleTo(root)


def plain(text: str) -> str:
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&")


def settle() -> None:
    for _ in range(3):
        QApplication.processEvents()


@pytest.fixture
def clock(monkeypatch):
    from teleport.ui import chat

    c = Clock(NOW)
    monkeypatch.setattr(chat, "_wall_now", c)
    return c


@pytest.fixture
def view(qtbot, clock):
    """`ChatView` đứng riêng, hai máy đã ghép đôi trong `DeviceListModel`, đang mở luồng của PC-Nha."""
    from teleport.ui.chat import ChatView
    from teleport.ui.radar import DeviceListModel

    devices = DeviceListModel()
    devices.reset([dview(PEER_ID, PEER), dview(OTHER_ID, OTHER)])
    v = ChatView(devices)
    v._test_devices = devices  # type: ignore[attr-defined]  # giữ model sống cùng view
    qtbot.addWidget(v)
    v.set_device_names({PEER_ID: PEER, OTHER_ID: OTHER})
    v.set_connected(PEER_ID, True)
    v.set_device(PEER_ID)
    v.resize(720, 560)
    v.show()
    qtbot.waitExposed(v)
    v.cancels = []  # type: ignore[attr-defined]
    v.resends = []  # type: ignore[attr-defined]
    v.cancel_requested.connect(v.cancels.append)
    v.resend_requested.connect(v.resends.append)
    return v


# =================================================================================================
# B1 hàm thuần
# =================================================================================================


@pytest.mark.parametrize(
    ("names", "count", "expected"),
    [
        (["phim.mp4"], 1, "video"),
        (["anh.jpg"], 1, "image"),
        (["anh.png"], 1, "image"),
        (["bai-hat.mp3"], 1, "music_note_2"),
        (["bao-cao.pdf"], 1, "document_pdf"),
        (["du-an.zip"], 1, "folder_zip"),
        (["ghi-chu.txt"], 1, "document"),
        (["khong-duoi"], 1, "document"),
        (["phim.mp4", "anh.jpg"], 2, "document"),
        (["phim.mp4"], 3, "document"),  # >1 file (names có thể bị cắt) → document
        ([], 1, "document"),
    ],
)
def test_b1_file_icon_by_extension_and_count(names, count, expected):
    from teleport.ui.chat_bubbles import file_icon

    assert file_icon(names, count) == expected


def test_b1_file_icon_names_exist_at_20_px():
    """Mọi icon `file_icon` trả về đều có sẵn ở cỡ 20 (9.18: cỡ khác → KeyError)."""
    from teleport.ui import icons
    from teleport.ui.chat_bubbles import file_icon

    for name in ("a.mp4", "a.jpg", "a.mp3", "a.pdf", "a.zip", "a.txt"):
        icon = file_icon([name], 1)
        assert 20 in icons.SIZES[icon], icon


def _local(y, mo, d, h, mi) -> float:
    return datetime.datetime(y, mo, d, h, mi).timestamp()


def test_b1_separator_gap_is_one_hour():
    from teleport.ui.chat_bubbles import SEPARATOR_GAP

    assert SEPARATOR_GAP == 3600.0


@pytest.mark.parametrize(
    ("prev", "at", "expected"),
    [
        (None, _local(2026, 10, 31, 10, 0), True),
        (_local(2026, 10, 31, 10, 0), _local(2026, 10, 31, 10, 59), False),  # 59 phút
        (_local(2026, 10, 31, 10, 0), _local(2026, 10, 31, 11, 0), True),  # đúng 60 phút
        (_local(2026, 10, 31, 10, 0), _local(2026, 10, 31, 11, 1), True),  # 61 phút
        (_local(2026, 10, 31, 23, 50), _local(2026, 11, 1, 0, 5), True),  # qua ngày, 15 phút
        (_local(2026, 10, 31, 0, 0), _local(2026, 10, 31, 0, 0), False),  # cùng lúc
    ],
)
def test_b1_needs_separator(prev, at, expected):
    from teleport.ui.chat_bubbles import needs_separator

    assert needs_separator(prev, at) is expected


def test_b1_message_gap_by_time_and_sender():
    from teleport.ui.chat_bubbles import (
        MESSAGE_GAP_NORMAL,
        MESSAGE_GAP_SEPARATOR,
        MESSAGE_GAP_TIGHT,
        MESSAGE_GAP_WIDE,
        message_gap,
    )
    from teleport.ui.widgets import Direction

    t0 = _local(2026, 10, 31, 10, 0)
    # Tin đầu tiên → 0
    assert message_gap(None, None, t0, Direction.OUT) == 0
    # Cùng phía gửi sát nhau (≤ 2 phút) → dính gần
    assert message_gap(t0, Direction.OUT, t0 + 30.0, Direction.OUT) == MESSAGE_GAP_TIGHT
    assert message_gap(t0, Direction.OUT, t0 + 120.0, Direction.OUT) == MESSAGE_GAP_TIGHT
    # Đổi người gửi trong 2 phút → khoảng cách vừa
    assert message_gap(t0, Direction.OUT, t0 + 30.0, Direction.IN) == MESSAGE_GAP_NORMAL
    # Cùng phía nhưng cách 2–15 phút → khoảng cách vừa
    assert message_gap(t0, Direction.OUT, t0 + 300.0, Direction.OUT) == MESSAGE_GAP_NORMAL
    # Cách nhau ≥ 15 phút (dưới 1 giờ) → tách xa
    assert message_gap(t0, Direction.OUT, t0 + 900.0, Direction.OUT) == MESSAGE_GAP_WIDE
    assert message_gap(t0, Direction.OUT, t0 + 1800.0, Direction.IN) == MESSAGE_GAP_WIDE
    # Cách ≥ 1 giờ (có mốc thời gian) → khoảng đệm trước mốc
    assert message_gap(t0, Direction.OUT, t0 + 3600.0, Direction.OUT) == MESSAGE_GAP_SEPARATOR


@pytest.mark.parametrize(
    ("at", "expected"),
    [
        (_local(2026, 10, 31, 10, 40), "Hôm nay 10:40"),
        (_local(2026, 10, 31, 0, 5), "Hôm nay 00:05"),
        (_local(2026, 10, 30, 21, 3), "Hôm qua 21:03"),
        (_local(2026, 10, 28, 21, 3), "28/10 21:03"),
        (_local(2025, 10, 28, 21, 3), "28/10/2025 21:03"),
        (_local(2026, 11, 2, 8, 0), "02/11 08:00"),  # ngày sau hôm nay → dạng ngày
        (_local(2027, 1, 2, 8, 0), "02/01/2027 08:00"),
    ],
)
def test_b1_separator_text(at, expected):
    from teleport.ui.chat_bubbles import separator_text

    now = _local(2026, 10, 31, 10, 45)
    assert separator_text(at, now) == expected


@pytest.mark.parametrize("bad", [1e20, -1e20, float("nan")])
def test_b1_separator_text_bad_time_is_empty(bad):
    from teleport.ui.chat_bubbles import separator_text

    assert separator_text(bad, NOW) == ""
    assert separator_text(NOW, bad) == ""


# =================================================================================================
# Dựng bong bóng: chiều, tên thuộc tính, nút
# =================================================================================================


def test_send_bubble_is_out_receive_bubble_is_in(view):
    from teleport.ui.chat_bubbles import TransferBubble
    from teleport.ui.widgets import Direction as Side

    s, r = key("send"), key("receive", "d" * 32)
    view.handle(status_changed(s, "transferring"))
    view.handle(status_changed(r, "transferring"))
    assert isinstance(view.row(s), TransferBubble) and isinstance(view.row(r), TransferBubble)
    assert view.row(s).direction is Side.OUT
    assert view.row(r).direction is Side.IN


def test_bubble_has_spec_attributes_and_cancel_but_no_pause(view):
    from PySide6.QtWidgets import QAbstractButton, QVBoxLayout

    from teleport.ui.widgets import IconButton

    k = key("send")
    view.handle(status_changed(k, "transferring"))
    b = view.row(k)
    assert b.key == k and b.finished is False
    for name in ("icon_label", "title_label", "size_label", "status_label", "detail_label"):
        assert isinstance(getattr(b, name), QLabel), name
    assert isinstance(b.cancel_button, IconButton) and b.cancel_button.icon_name == "dismiss"
    assert plain(b.cancel_button.label) == CANCEL
    assert shown(b.cancel_button, view)
    assert isinstance(b.extension_slot, QVBoxLayout) and b.extension_slot.count() == 0
    visible = [
        plain(x.text() or x.accessibleName()) for x in b.findChildren(QAbstractButton) if shown(x, view)
    ]
    assert isinstance(b.pause_button, IconButton) and b.pause_button.icon_name == "pause"
    assert shown(b.pause_button, view)
    assert all("⏸" not in t for t in visible), visible  # không dùng emoji
    assert "Tạm dừng" in visible and CANCEL in visible, visible
    b.cancel_button.click()
    assert view.cancels == [k]


def test_title_has_no_peer_suffix_and_full_name_in_accessible_name(view):
    """9.8 (i): tiêu đề bỏ “· tới X / · từ X”; tên đầy đủ ở accessibleName của tiêu đề."""
    from teleport.ui.texts import file_label

    name = "bao-cao-" * 20 + ".docx"
    s, r = key("send"), key("receive", "d" * 32)
    view.handle(status_changed(s, "transferring", files=((name, 10),)))
    view.handle(status_changed(r, "transferring", files=((name, 10),)))
    for k in (s, r):
        b = view.row(k)
        assert b.title_label.accessibleName() == file_label(name)
        assert f"tới {PEER}" not in b.title_label.text() and f"từ {PEER}" not in b.title_label.text()
        assert b.title_label.textFormat() == Qt.TextFormat.PlainText


def test_title_many_files_is_count(view):
    files = (("a.bin", 10), ("b.bin", 10), ("c.bin", 10))
    k = key("send")
    view.handle(status_changed(k, "transferring", files=files))
    assert view.row(k).title_label.accessibleName() == "3 file"


def test_transferring_status_and_detail_keep_existing_text(view):
    """Dòng 3 giữ chữ hiện có: “Đang gửi” + “42,0% · 85,2 MB/s · còn 1 phút”."""
    from teleport.core.transfer import Direction, TransferStatus
    from teleport.ui.transfers_view import short_status

    k = key("send")
    view.handle(status_changed(k, "transferring"))
    view.handle(progress(k, 420 * MiB))
    b = view.row(k)
    assert b.status_label.text() == short_status(Direction.SEND, TransferStatus.TRANSFERRING)
    assert b.detail_label.text().startswith("42,0% · 85,2 MB/s · còn "), b.detail_label.text()


def test_queued_send_shows_waiting(view):
    k = key("send")
    view.handle(status_changed(k, "queued"))
    assert "Đang chờ" in bubble_text(view.row(k))


def test_offer_waiting_for_answer_shows_waiting_for_you(view):
    """Mục 4: lời mời chưa trả lời → bong bóng IN “Đang chờ bạn trả lời”, không có nút Nhận/Từ chối."""
    from PySide6.QtWidgets import QAbstractButton

    from teleport.app.transfers import OfferReceived
    from teleport.ui.widgets import Direction as Side

    k = key("receive")
    files = (entry(0, "video.mp4", 1000),)
    view.handle(OfferReceived(k, PEER, files, ("video.mp4",), 1000, False))
    b = view.row(k)
    assert b.direction is Side.IN
    assert "Đang chờ bạn trả lời" in bubble_text(b)
    texts = [plain(x.text()) for x in b.findChildren(QAbstractButton) if shown(x, view)]
    assert "Nhận" not in texts and "Từ chối" not in texts
    assert b.extension_slot.count() == 0


# =================================================================================================
# B2 tiến độ không lùi, chặn 99,9%, thanh ẩn khi kết thúc
# =================================================================================================


def test_b2_progress_never_goes_back(view):
    k = key("receive")
    view.handle(status_changed(k, "transferring"))
    view.handle(progress(k, 500 * MiB))
    b = view.row(k)
    assert b.progress_bar.value() == 500
    view.handle(progress(k, 300 * MiB))
    assert b.progress_bar.value() == 500, "thanh lùi khi progress mới nhỏ hơn"
    view.handle(status_changed(k, "reconnecting", done=0))
    assert b.progress_bar.value() == 500, "thanh lùi khi sang RECONNECTING"
    view.handle(status_changed(k, "verifying", done=100 * MiB))
    assert b.progress_bar.value() == 500, "thanh lùi khi sang VERIFYING"


def test_b2_progress_capped_at_99_9_before_done(view):
    k = key("send")
    view.handle(status_changed(k, "transferring", total=1_000_000))
    view.handle(progress(k, 1_000_000, total=1_000_000))
    b = view.row(k)
    assert b.detail_label.text().startswith("99,9%"), b.detail_label.text()
    assert "100" not in re.findall(r"\d+", b.detail_label.text().split("%")[0])


def test_b2_bar_scale_is_bar_max_and_bubble_bar(view):
    from PySide6.QtWidgets import QProgressBar

    from teleport.ui.chat_bubbles import BubbleBar
    from teleport.ui.transfers_view import BAR_MAX

    k = key("send")
    view.handle(status_changed(k, "transferring"))
    settle()
    bar = view.row(k).progress_bar
    assert isinstance(bar, BubbleBar) and isinstance(bar, QProgressBar)
    assert (bar.minimum(), bar.maximum()) == (0, BAR_MAX)
    assert bar.height() == 6, bar.height()  # mục 4: cao 6 px


@pytest.mark.parametrize("result", ["done", "disk_failed", "cancelled_user"])
def test_b2_bar_and_cancel_hidden_when_finished(view, result):
    k = key("receive")
    view.handle(status_changed(k, "transferring"))
    b = view.row(k)
    assert shown(b.progress_bar, view)
    view.handle(finished(k, result, status="verifying"))
    assert b.finished is True
    assert not shown(b.progress_bar, view), "dòng 2 chỉ khi chưa kết thúc"
    assert not shown(b.cancel_button, view), "nút ✕ chỉ khi chưa xong"


def test_b2_finished_bubble_ignores_late_events(view):
    k = key("send")
    view.handle(status_changed(k, "transferring"))
    view.handle(finished(k, "expired", status="reconnecting"))
    b = view.row(k)
    before = (b.status_label.text(), b.detail_label.text())
    view.handle(progress(k, 900 * MiB))
    view.handle(status_changed(k, "transferring"))
    view.handle(finished(k, "done"))
    assert view.row(k) is b
    assert (b.status_label.text(), b.detail_label.text()) == before


def test_b2_suspended_keeps_bubble(view):
    k = key("receive")
    view.handle(status_changed(k, "transferring"))
    b = view.row(k)
    before = (b.status_label.text(), b.detail_label.text())
    view.handle(finished(k, "suspended"))
    assert view.row(k) is b and b.finished is False
    assert (b.status_label.text(), b.detail_label.text()) == before


# =================================================================================================
# B3 DONE nhận / gửi
# =================================================================================================


def test_b3_done_receive_says_saved_and_opens_parent_folder(view, monkeypatch, tmp_path):
    from PySide6.QtCore import QUrl

    from teleport.ui import chat
    from teleport.ui.transfers_view import done_text

    opened: list = []
    monkeypatch.setattr(chat, "open_url", lambda url: opened.append(QUrl(url)) or True)
    folder = tmp_path / "nhan"
    files = (("a.bin", 5), ("b.bin", 5))
    k = key("receive")
    view.handle(status_changed(k, "transferring", files=files))
    b = view.row(k)
    assert not b.can_open_folder()
    view.handle(file_done(k, tmp_path / "cu" / "a.bin", 0, "a.bin"))
    view.handle(file_done(k, folder / "b.bin", 1, "b.bin"))
    view.handle(finished(k, "done", status="verifying", files=files))
    assert b.status_label.text() == SAVED
    assert done_text() in b.detail_label.text()
    assert b.can_open_folder()
    menu = b.build_actions_menu()
    open_acts = [a for a in menu.actions() if plain(a.text()) == OPEN_FOLDER]
    assert len(open_acts) == 1
    open_acts[0].trigger()
    assert len(opened) == 1 and opened[0].isLocalFile()
    assert Path(opened[0].toLocalFile()) == folder


def test_b3_done_receive_renamed_keeps_saved_as_sentence(view, tmp_path):
    from teleport.ui.transfers_view import saved_as_text

    k = key("receive")
    files = (("video.mp4", 5),)
    view.handle(status_changed(k, "transferring", files=files))
    view.handle(file_done(k, tmp_path / "video (1).mp4", 0, "video.mp4"))
    view.handle(finished(k, "done", status="verifying", files=files))
    b = view.row(k)
    assert b.status_label.text() == SAVED
    assert saved_as_text(["video (1).mp4"]) in bubble_text(b)


def test_b3_done_send_says_sent_without_open_folder(view):
    from teleport.ui.transfers_view import done_text

    k = key("send")
    view.handle(status_changed(k, "transferring"))
    view.handle(finished(k, "done", status="verifying"))
    b = view.row(k)
    assert b.status_label.text() == SENT
    assert done_text() in b.detail_label.text()
    assert not b.can_open_folder()
    assert not any(plain(a.text()) == OPEN_FOLDER for a in b.build_actions_menu().actions())


def test_b3_done_has_no_danger_border(view):
    from teleport.ui.widgets import BubbleEmphasis

    k = key("receive")
    view.handle(status_changed(k, "transferring"))
    view.handle(finished(k, "done", status="verifying"))
    assert view.row(k).emphasis is BubbleEmphasis.NONE


# =================================================================================================
# B4 ERROR / CANCELLED
# =================================================================================================


@pytest.mark.parametrize(
    ("direction", "result", "by_peer"),
    [
        ("send", "source_changed", False),
        ("send", "expired", False),
        ("receive", "disk_failed", False),
        ("receive", "corrupt", False),
        ("send", "peer_error", True),
    ],
)
def test_b4_error_has_danger_border_and_full_section_8_sentence(view, direction, result, by_peer):
    from teleport.app.transfers import TransferResult
    from teleport.ui.texts import peer_label
    from teleport.ui.transfers_view import Kind, result_kind, result_message
    from teleport.ui.widgets import BubbleEmphasis

    assert result_kind(TransferResult(result)) is Kind.ERROR  # ca kiểm đúng loại ERROR
    k = key(direction)
    view.handle(status_changed(k, "transferring"))
    fin = finished(k, result, by_peer=by_peer)
    view.handle(fin)
    b = view.row(k)
    assert b.emphasis is BubbleEmphasis.DANGER
    sentence = result_message(fin, peer_label(PEER, PEER_ID), None)
    assert sentence and sentence in bubble_text(b), bubble_text(b)


@pytest.mark.parametrize(
    ("direction", "result", "by_peer", "status"),
    [
        ("send", "cancelled_user", False, "transferring"),
        ("send", "cancelled_user", True, "transferring"),
        ("receive", "cancelled_user", True, "transferring"),
        ("send", "rejected_user", True, "waiting"),
        ("receive", "rejected_user", False, "waiting"),
    ],
)
def test_b4_cancelled_or_rejected_has_no_emphasis(view, direction, result, by_peer, status):
    from teleport.app.transfers import TransferResult
    from teleport.ui.transfers_view import Kind, result_kind
    from teleport.ui.widgets import BubbleEmphasis

    assert result_kind(TransferResult(result)) is Kind.CANCELLED
    k = key(direction)
    view.handle(status_changed(k, status))
    view.handle(finished(k, result, by_peer=by_peer, status=status))
    b = view.row(k)
    assert b.emphasis is BubbleEmphasis.NONE, "viền DANGER chỉ cho Kind.ERROR (8.11)"
    assert b.kind is Kind.CANCELLED


# =================================================================================================
# B5 “Gửi lại”: đủ 4 điều kiện, mọi thứ tự
# =================================================================================================

RESEND_CASES = [
    # (chiều, kết quả, set_resendable(True)?, nút phải hiện?)
    ("send", "cancelled_user", True, True),
    ("send", "rejected_user", True, True),
    ("send", "expired", True, True),
    ("send", "source_changed", True, True),
    ("send", "rejected_not_receiving", True, True),
    ("send", "done", True, False),
    ("send", "unpaired", True, False),
    ("send", "expired", False, False),
    ("receive", "expired", True, False),
    ("receive", "cancelled_user", True, False),
]


@pytest.mark.parametrize(("direction", "result", "resendable", "expected"), RESEND_CASES)
@pytest.mark.parametrize("order", ["resendable_first", "finished_first"])
def test_b5_resend_button_only_when_all_four_conditions(view, direction, result, resendable, expected, order):
    k = key(direction)
    view.handle(status_changed(k, "transferring"))
    b = view.row(k)
    if order == "resendable_first" and resendable:
        view.set_resendable(k, True)
        assert not shown(b.resend_button, view), "chưa kết thúc: không có “Gửi lại”"
    view.handle(finished(k, result, by_peer=result.startswith("rejected_")))
    if order == "finished_first" and resendable:
        view.set_resendable(k, True)
    assert shown(b.resend_button, view) is expected
    if expected:
        assert plain(b.resend_button.text()) == RESEND


def test_b5_resend_not_shown_while_running_even_if_resendable(view):
    k = key("send")
    view.handle(status_changed(k, "transferring"))
    view.set_resendable(k, True)
    assert not shown(view.row(k).resend_button, view)


def test_b5_resend_click_emits_once_then_hidden_when_turned_off(view):
    k = key("send")
    view.handle(status_changed(k, "transferring"))
    view.handle(finished(k, "expired", status="reconnecting"))
    view.set_resendable(k, True)
    b = view.row(k)
    b.resend_button.click()
    assert view.resends == [k]
    view.set_resendable(k, False)
    assert not shown(b.resend_button, view)
    assert view.resends == [k]


def test_b5_set_resendable_for_unknown_key_is_harmless(view):
    view.set_resendable(key("send", "9" * 32), True)
    assert view.rows() == []


# =================================================================================================
# B6 tên độc
# =================================================================================================

HOSTILE_DEVICE = "<b>x</b>‮\x1b[31m\n" + "M" * 40
HOSTILE_FILES = [
    "<b>x</b>.txt",
    "a\x07b\x1b[2J.txt",
    "‮gnp.exe",
    "x" * 251 + ".bin",  # 255 ký tự
]


@pytest.mark.parametrize("name", HOSTILE_FILES)
@pytest.mark.parametrize("direction", ["send", "receive"])
def test_b6_hostile_names_are_plain_text_and_grab_works(qtbot, view, name, direction):
    from teleport.ui.texts import file_label, peer_label

    view.set_device_names({PEER_ID: HOSTILE_DEVICE})
    k = key(direction)
    view.handle(status_changed(k, "transferring", files=((name, 10),)))
    view.handle(progress(k, 3, total=10, files=((name, 10),)))
    d = key(direction, "d" * 32)
    view.handle(status_changed(d, "transferring", files=((name, 10),)))
    view.handle(finished(d, "cancelled_user", by_peer=True, files=((name, 10),)))
    settle()
    for b in (view.row(k), view.row(d)):
        assert b.title_label.accessibleName() == file_label(name)
        for lb in b.findChildren(QLabel):
            if lb.text():  # nhãn chỉ có pixmap (icon) không mang chữ
                assert lb.textFormat() == Qt.TextFormat.PlainText, lb.text()
            assert not any(ord(c) < 0x20 for c in lb.text()), repr(lb.text())
            assert "‮" not in lb.text()
        assert "‮" not in b.accessibleName()
        assert peer_label(HOSTILE_DEVICE, PEER_ID) in b.accessibleName(), b.accessibleName()
        for w in [b, *b.findChildren(QWidget)]:
            assert "<b>" not in w.toolTip(), w.toolTip()
        image = b.grab()
        assert not image.isNull()
    assert not view.grab().isNull()


# =================================================================================================
# B7 accessibleName
# =================================================================================================


@pytest.mark.parametrize(("direction", "phrase"), [("send", "Gửi tới"), ("receive", "Nhận từ")])
def test_b7_accessible_name_has_direction_peer_status_percent_and_time(view, direction, phrase):
    from teleport.core.transfer import Direction, TransferStatus
    from teleport.ui.transfers_view import short_status

    k = key(direction)
    view.handle(status_changed(k, "transferring"))
    view.handle(progress(k, 420 * MiB))
    name = view.row(k).accessibleName()
    assert f"{phrase} {PEER}" in name, name
    assert short_status(Direction(direction), TransferStatus.TRANSFERRING) in name, name
    assert "42%" in name, name
    assert "10:40" in name, name  # giờ của bong bóng (`_wall_now` lúc thấy lần đầu)


def test_b7_accessible_name_not_updated_on_speed_ticks(view):
    k = key("send")
    view.handle(status_changed(k, "transferring"))
    view.handle(progress(k, 420 * MiB, bps=10 * MiB, eta=100.0))
    b = view.row(k)
    first = b.accessibleName()
    view.handle(progress(k, 420 * MiB, bps=90 * MiB, eta=10.0))
    view.handle(progress(k, 425 * MiB, bps=50 * MiB, eta=30.0))  # 42,5% → vẫn 42% nguyên
    assert b.accessibleName() == first, "tốc độ / ETA đổi: không cập nhật tên trợ năng"
    view.handle(progress(k, 431 * MiB, bps=50 * MiB, eta=30.0))
    assert b.accessibleName() != first and "43%" in b.accessibleName()


def test_b7_accessible_name_updates_on_status_kind_change(view):
    k = key("send")
    view.handle(status_changed(k, "transferring"))
    before = view.row(k).accessibleName()
    view.handle(finished(k, "done", status="verifying"))
    after = view.row(k).accessibleName()
    assert after != before and SENT in after, after


def test_b7_accessible_name_has_long_status_not_description(view):
    """9.6: trạng thái dài vào accessibleName (qua `set_summary`), không vào accessibleDescription."""
    from teleport.ui.texts import peer_label
    from teleport.ui.transfers_view import result_message

    k = key("send")
    view.handle(status_changed(k, "transferring"))
    fin = finished(k, "source_changed")
    view.handle(fin)
    b = view.row(k)
    sentence = result_message(fin, peer_label(PEER, PEER_ID), None)
    assert sentence not in b.accessibleDescription()


# =================================================================================================
# Trợ năng của bong bóng (mục 7, 9.5, 9.10)
# =================================================================================================


def test_bubbles_and_their_buttons_are_not_tab_stops(view):
    from PySide6.QtWidgets import QAbstractButton

    k = key("receive")
    view.handle(status_changed(k, "transferring"))
    b = view.row(k)
    assert not (b.focusPolicy() & Qt.FocusPolicy.TabFocus)
    for btn in b.findChildren(QAbstractButton):
        assert not (btn.focusPolicy() & Qt.FocusPolicy.TabFocus), btn
    assert b.cancel_button.accessibleName()


def test_time_separator_is_caption_muted_no_focus(view):
    from teleport.ui import theme
    from teleport.ui.chat_bubbles import TimeSeparator

    view.handle(status_changed(key("send"), "transferring"))
    seps = view.thread_for(PEER_ID).findChildren(TimeSeparator)
    assert seps, "bong bóng đầu tiên của luồng có dòng mốc (prev None)"
    for s in seps:
        assert s.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert s.property(theme.TONE_PROPERTY) == "muted"
        assert s.alignment() & Qt.AlignmentFlag.AlignHCenter
        assert s.textFormat() == Qt.TextFormat.PlainText


@pytest.mark.parametrize("dark", [False, True], ids=["sang", "toi"])
def test_bubble_bar_paints_track_and_accent_strong(qtbot, ui_theme, dark):
    """9.3: rãnh token `track`, phần đã chạy `accent_strong`."""
    from teleport.ui.chat_bubbles import BubbleBar
    from teleport.ui.transfers_view import BAR_MAX

    tok = ui_theme(dark)
    bar = BubbleBar()
    qtbot.addWidget(bar)
    bar.setRange(0, BAR_MAX)
    bar.setValue(BAR_MAX // 2)
    bar.resize(200, 6)
    bar.show()
    qtbot.waitExposed(bar)
    image = bar.grab().toImage()
    y = image.height() // 2

    def close(a, b) -> bool:
        return (
            abs(a.red() - b.red()) <= 12
            and abs(a.green() - b.green()) <= 12
            and abs(a.blue() - b.blue()) <= 12
        )

    left = image.pixelColor(image.width() // 4, y)
    right = image.pixelColor(image.width() * 3 // 4, y)
    assert close(left, tok.accent_strong), left.name()
    assert close(right, tok.track), right.name()


# =================================================================================================
# Đợt 1 v1.7.0: Delta savings, thư mục phân loại, Mở file an toàn, xem danh sách file, biên lai,
# và nút Chép lại ở ClipboardNote
# =================================================================================================


def test_delta_savings_and_routed_subfolder_in_done_bubble(view, tmp_path):
    from teleport.app.transfers import TransferFinished, TransferResult

    receive_dir = tmp_path / "Nhan"
    routed_dir = receive_dir / "HinhAnh"
    routed_dir.mkdir(parents=True)
    saved = routed_dir / "anh.png"
    saved.write_bytes(b"png")

    view.set_receive_dir(receive_dir)
    k = key("receive")
    inf = info(k, "transferring", files=(("anh.png", 50 * MiB),))
    view.handle(status_changed(k, "transferring", files=(("anh.png", 50 * MiB),)))
    view.handle(file_done(k, saved, 0, "anh.png"))
    view.handle(
        TransferFinished(
            info=inf,
            result=TransferResult.DONE,
            by_peer=False,
            reason=None,
            file_index=0,
            reject=None,
            delta_reused_bytes=20 * MiB,
        )
    )
    b = view.row(k)
    detail = b.detail_label.text()
    assert "HinhAnh" in detail
    assert "20" in detail and ("MiB" in detail or "MB" in detail)
    assert "HinhAnh" in b.toolTip()
    # Thẻ hoàn tất giữ gọn như bản Web: ẩn dòng “Đã lưu” và dòng chi tiết kỹ thuật.
    assert b.status_label.isHidden()
    assert b.detail_label.isHidden()


@pytest.mark.parametrize(
    ("filename", "expect_open_file"),
    [("report.pdf", True), ("photo.PNG", True), ("installer.exe", False), ("script.ps1", False)],
)
def test_open_file_button_blocks_dangerous_extensions(view, tmp_path, filename, expect_open_file):
    receive_dir = tmp_path / "Nhan"
    receive_dir.mkdir()
    saved = receive_dir / filename
    saved.write_bytes(b"data")

    view.set_receive_dir(receive_dir)
    k = key("receive")
    view.handle(status_changed(k, "transferring", files=((filename, 1024),)))
    view.handle(file_done(k, saved, 0, filename))
    view.handle(finished(k, "done", files=((filename, 1024),)))
    b = view.row(k)
    assert b.can_open_folder()
    assert b.can_open_file() is expect_open_file
    menu_texts = [plain(a.text()) for a in b.build_actions_menu().actions() if not a.isSeparator()]
    assert ("Mở file" in menu_texts) is expect_open_file
    assert OPEN_FOLDER in menu_texts


def test_multifile_expand_toggle_hidden_while_offer_panel_open(view):
    from teleport.app.transfers import OfferReceived
    from teleport.ui.offer import OfferBook

    book = OfferBook()
    view.set_offer_book(book)
    k = key("receive")
    files = (("a.txt", 10), ("b.txt", 20), ("c.txt", 30))
    upd = OfferReceived(
        key=k,
        device_name=PEER,
        files=tuple(entry(i, n, s) for i, (n, s) in enumerate(files)),
        names=tuple(n for n, _ in files),
        total_bytes=60,
        auto_accepted=False,
    )
    book.add(upd)
    view.handle(upd)
    b = view.row(k)
    assert b.offer_panel is not None
    # Khi đang còn lời mời thì chỉ giữ nút của OfferPanel (không hiện nút ⋯ hay xem danh sách tệp).
    assert not b.can_toggle_files()
    assert not shown(b.more_button, view)
    view.handle(finished(k, "done", files=files))
    assert b.offer_panel is None
    assert b.can_toggle_files()
    assert not b.files_list_label.isVisibleTo(view)
    menu = b.build_actions_menu()
    files_acts = [a for a in menu.actions() if "3" in plain(a.text())]
    assert len(files_acts) == 1
    files_acts[0].trigger()
    # Bấm xem danh sách tệp trong menu `⋯` mở hộp thoại danh sách tệp thống nhất.
    assert not b.files_list_label.isVisibleTo(view)
    dlg = view._group_files_dialog
    assert dlg is not None and dlg.isVisible()
    row_texts = " ".join(lbl.text() for lbl in dlg.findChildren(QLabel))
    assert "a.txt" in row_texts and "c.txt" in row_texts
    dlg.close()


def test_history_bubble_receipt_button_and_safe_open_file(qtbot, tmp_path):
    import datetime

    from teleport.core.history import HistoryEntry
    from teleport.ui.chat_bubbles import HistoryBubble

    rdir = tmp_path / "Nhan"
    rdir.mkdir()
    safe_file = rdir / "doc.pdf"
    exe_file = rdir / "app.exe"
    safe_file.write_bytes(b"pdf")
    exe_file.write_bytes(b"mz")
    now = datetime.datetime(2026, 11, 1, 9, 0, tzinfo=datetime.UTC)

    done_entry = HistoryEntry(
        device_id=PEER_ID,
        device_name=PEER,
        direction="receive",
        transfer_id="a" * 32,
        names=("doc.pdf",),
        file_count=1,
        total_bytes=100,
        done_bytes=100,
        result="done",
        finished_at=now,
        saved_path=str(safe_file),
    )
    b_done = HistoryBubble(done_entry, receive_dir=rdir)
    qtbot.addWidget(b_done)
    assert b_done.can_open_file()
    assert not b_done.can_export_receipt()
    b_done.set_receipt_available(True)
    assert b_done.can_export_receipt()
    menu_texts = [plain(a.text()) for a in b_done.build_actions_menu().actions() if not a.isSeparator()]
    assert "Mở file" in menu_texts
    assert "Xuất biên lai…" in menu_texts

    exe_entry = HistoryEntry(
        device_id=PEER_ID,
        device_name=PEER,
        direction="receive",
        transfer_id="b" * 32,
        names=("app.exe",),
        file_count=1,
        total_bytes=100,
        done_bytes=0,
        result="cancelled_user",
        finished_at=now,
        saved_path=str(exe_file),
    )
    b_exe = HistoryBubble(exe_entry, receive_dir=rdir)
    qtbot.addWidget(b_exe)
    b_exe.set_receipt_available(True)
    assert not b_exe.can_open_file()
    assert not b_exe.can_export_receipt()


def test_more_button_only_visible_on_hover_and_history_done_keeps_resend_in_menu(qtbot, tmp_path):
    import datetime

    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QEnterEvent

    from teleport.core.history import HistoryEntry
    from teleport.ui.chat_bubbles import HistoryBubble

    src = tmp_path / "GEMINI.md"
    src.write_text("# hello", encoding="utf-8")
    now = datetime.datetime(2026, 11, 1, 9, 0, tzinfo=datetime.UTC)

    done_entry = HistoryEntry(
        device_id=PEER_ID,
        device_name=PEER,
        direction="send",
        transfer_id="c" * 32,
        names=("GEMINI.md",),
        file_count=1,
        total_bytes=7,
        done_bytes=7,
        result="done",
        finished_at=now,
        saved_path=None,
        source_paths=(str(src),),
    )
    b_done = HistoryBubble(done_entry)
    qtbot.addWidget(b_done)
    b_done.show()
    # Mặc định chưa di chuột: nút ⋯ ẩn; đã gửi thành công nên không hiện nút "Gửi lại" bên ngoài/trong.
    assert b_done._actions_bar.isHidden()
    assert b_done.resend_button.isHidden()
    # Di chuột vào: hiện đúng 1 nút ⋯ bên cạnh bong bóng; menu ⋯ có đủ Mở file, Gửi lại, Xóa.
    b_done.enterEvent(QEnterEvent(QPointF(), QPointF(), QPointF()))
    assert not b_done._actions_bar.isHidden()
    assert b_done.more_button.isVisibleTo(b_done)
    menu_texts = [plain(a.text()) for a in b_done.build_actions_menu().actions() if not a.isSeparator()]
    assert "Mở file" in menu_texts
    assert RESEND in menu_texts
    b_done.leaveEvent(QEvent(QEvent.Type.Leave))
    assert b_done._actions_bar.isHidden()
    # Di chuột vào vùng hàng BubbleRow bên cạnh bong bóng cũng hiện nút ⋯ ngay.
    b_done.set_row_hovered(True)
    assert not b_done._actions_bar.isHidden()
    assert b_done.more_button.isVisibleTo(b_done)
    b_done.set_row_hovered(False)
    assert b_done._actions_bar.isHidden()

    # Mục lỗi còn file nguồn: nút "Gửi lại" ngang hàng bên phải trạng thái và không có khung bọc ngoài.
    err_entry = HistoryEntry(
        device_id=PEER_ID,
        device_name=PEER,
        direction="send",
        transfer_id="d" * 32,
        names=("GEMINI.md",),
        file_count=1,
        total_bytes=7,
        done_bytes=0,
        result="disconnected",
        finished_at=now,
        saved_path=None,
        source_paths=(str(src),),
    )
    b_err = HistoryBubble(err_entry)
    qtbot.addWidget(b_err)
    b_err.show()
    assert not b_err.resend_button.isHidden()
    assert b_err.resend_button.parentWidget() is b_err._status_bar
    assert b_err.status_row.indexOf(b_err.resend_button) > b_err.status_row.indexOf(b_err.status_label)
    assert not b_err._draws_card_frame()


def test_clipboard_note_copy_button_copies_text(qtbot):
    from teleport.core.messages import ClipKind
    from teleport.ui.chat_bubbles import ClipboardNote

    note = ClipboardNote(
        PEER_ID,
        ok=True,
        kind=ClipKind.TEXT,
        size=11,
        preview="hello world",
        copy_text="hello world",
        peer=PEER,
    )
    qtbot.addWidget(note)
    assert not note.copy_button.isHidden()
    assert "Chép lại" in note.copy_button.text()
    note.copy_button.click()
    assert QApplication.clipboard().text() == "hello world"
    assert "Đã chép" in note.copy_button.text()


def test_clicking_blocked_extension_file_card_reveals_in_folder_without_error(view, tmp_path, monkeypatch):
    """Ấn thẻ file có đuôi bị chặn thực thi (.jar) mở thư mục chứa thay vì báo lỗi mất thư mục."""
    import teleport.ui.shell as shell_mod

    mods_dir = tmp_path / "Mods"
    mods_dir.mkdir()
    jar = mods_dir / "architectury-9.2.14-forge.jar"
    jar.write_bytes(b"PK\x03\x04")

    revealed: list[tuple[tuple[Path, ...], Path | None]] = []
    executed: list[Path] = []

    def _fake_show(files, root, *, open_url, folder=None):
        revealed.append((tuple(files), root))
        return True

    def _fake_open_file(path, root, *, open_url):
        executed.append(path)
        return True

    monkeypatch.setattr(shell_mod, "show_in_folder", _fake_show)
    monkeypatch.setattr(shell_mod, "open_file_in_os", _fake_open_file)

    k = key("send")
    view.handle(status_changed(k, "transferring", files=((jar.name, 567_000),)))
    view.handle(finished(k, "done", files=((jar.name, 567_000),)))
    b = view.row(k)
    b.set_source_paths((jar,))
    assert b.thumb_label.is_file_card()

    b.thumbnail_clicked.emit(jar)
    assert executed == []
    assert revealed == [((jar,), mods_dir)]
    assert view.info_bar.isHidden()


def test_active_single_file_transfer_uses_frameless_file_card(view, tmp_path):
    """Đang gửi file thường dùng thẻ ngang tích hợp tiến trình và nút điều khiển ngay trong thẻ."""
    from teleport.ui.chat_bubbles_media import THUMB_FILE_CARD_HEIGHT

    doc = tmp_path / "GEMINI.md"
    doc.write_text("# ZCL", encoding="utf-8")

    k = key("send")
    view.handle(status_changed(k, "reconnecting", files=((doc.name, 6600),)))
    b = view.row(k)
    b.set_source_paths((doc,))
    assert b.thumb_label.is_file_card()
    assert not b.thumb_label.isHidden()
    assert b.thumb_label.width() > b.thumb_label.height()
    assert b.thumb_label.height() == THUMB_FILE_CARD_HEIGHT
    assert not b._draws_card_frame()
    assert b._head_bar.isHidden()
    assert b._status_bar.isHidden()
    assert b.detail_label.isHidden()
    assert b.pause_button.parentWidget() is b.thumb_label
    assert b.cancel_button.parentWidget() is b.thumb_label
    assert b.progress_bar.parentWidget() is b.thumb_label
    assert shown(b.pause_button, view)
    assert shown(b.cancel_button, view)
    assert shown(b.progress_bar, view)
    assert b.thumb_label._file_card_right_inset > 0
    assert b.thumb_label._file_card_bottom_inset > 0

    view.handle(finished(k, "done", files=((doc.name, 6600),)))
    assert b.thumb_label.is_file_card()
    assert not b.thumb_label.isHidden()
    assert b.thumb_label.height() == THUMB_FILE_CARD_HEIGHT
    assert b.thumb_label._file_card_right_inset == 0
    assert b.thumb_label._file_card_bottom_inset == 0
    assert b.progress_bar.parentWidget() is not b.thumb_label
    assert b._is_clean_photo_bubble()
    assert not b._draws_card_frame()
    assert b._head_bar.isHidden()


def test_dark_graphite_frameless_file_card_keeps_light_control_icons(view, tmp_path, monkeypatch):
    """Nền tối + tông graphite không đảo icon tạm dừng/hủy sang màu tối trên thẻ tệp không khung."""
    from teleport.ui import theme as theme_mod

    monkeypatch.setattr(theme_mod, "is_dark_palette", lambda _pal=None: True)
    monkeypatch.setattr(theme_mod, "current_accent", lambda: "graphite")

    doc = tmp_path / "1.cpp"
    doc.write_text("int main() {}", encoding="utf-8")

    k = key("send")
    view.handle(status_changed(k, "reconnecting", files=((doc.name, 1700),)))
    b = view.row(k)
    b.set_source_paths((doc,))
    assert not b._draws_card_frame()
    assert not b._is_warm_mono_out()
    assert b.pause_button._icon_color is None
    assert b.cancel_button._icon_color is None


def test_active_single_photo_moves_controls_into_status_row(view, tmp_path):
    """Đang gửi ảnh đơn ẩn tiêu đề thừa, bỏ khung ngoài và đặt nút tạm dừng/hủy ở hàng trạng thái."""
    img = tmp_path / "photo.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")

    k = key("send")
    view.handle(status_changed(k, "transferring", files=((img.name, 12_000),)))
    b = view.row(k)
    b.reserve_thumbnail(img)
    assert not b._draws_card_frame()
    assert b._head_bar.isHidden()
    assert b.status_row.indexOf(b.pause_button) >= 0
    assert b.status_row.indexOf(b.cancel_button) >= 0


def test_copy_image_action_in_chat_bubble_menu(qtbot, tmp_path):
    """Chuột phải / menu ⋯ trên bong bóng ảnh có thao tác 'Sao chép ảnh' chép đúng vào clipboard."""
    import datetime

    from PySide6.QtGui import QGuiApplication, QImage, QPixmap

    from teleport.core.history import HistoryEntry
    from teleport.ui.chat_bubbles import HistoryBubble

    img_path = tmp_path / "sample.png"
    img = QImage(24, 16, QImage.Format.Format_RGB32)
    img.fill(0xFF336699)
    assert img.save(str(img_path))

    entry = HistoryEntry(
        device_id=PEER_ID,
        device_name=PEER,
        direction="receive",
        transfer_id="e" * 32,
        names=("sample.png",),
        file_count=1,
        total_bytes=120,
        done_bytes=120,
        result="done",
        finished_at=datetime.datetime(2026, 11, 1, 9, 0, tzinfo=datetime.UTC),
        saved_path=str(img_path),
    )
    b = HistoryBubble(entry, receive_dir=tmp_path)
    qtbot.addWidget(b)
    b.set_thumbnail(QPixmap.fromImage(img), img_path)

    menu = b.build_actions_menu()
    copy_acts = [a for a in menu.actions() if plain(a.text()) == "Sao chép ảnh"]
    assert len(copy_acts) == 1
    copy_acts[0].trigger()
    clip = QGuiApplication.clipboard()
    assert clip is not None
    try:
        copied = clip.image()
        assert not copied.isNull() and copied.width() == 24 and copied.height() == 16
    finally:
        clip.clear()
