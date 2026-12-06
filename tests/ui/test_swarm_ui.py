"""Kiểm thử giao diện PySide6 cho Chuyền tay nội bộ (Pha 2): điều phối nhiều máy & bong bóng nhóm."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

DEV_B = "b" * 32
DEV_C = "c" * 32
DEV_D = "d" * 32
GID = "1" * 32
TID_B = "2" * 32
MiB = 1024 * 1024


class _FakeTransfers:
    def __init__(self) -> None:
        self.sent_single: list[tuple[str, list[Path]]] = []
        self.sent_group: list[tuple[list[str], list[Path]]] = []

    def send(self, device_id: str, paths, allow_dirs: bool = False):
        self.sent_single.append((device_id, [Path(p) for p in paths]))
        return SimpleNamespace(kind="single")

    def send_group(self, device_ids, paths, allow_dirs: bool = False):
        self.sent_group.append((list(device_ids), [Path(p) for p in paths]))
        return SimpleNamespace(kind="group")


class _FakeHost:
    def __init__(self, cfg_dir: Path) -> None:
        from teleport.ui.bridge import NodeOptions

        self.options = NodeOptions(config_dir=cfg_dir, receive_dir=cfg_dir / "recv", mdns=None)
        self.calls: list = []
        self.submits: list = []

    def call(self, fn, on_done=None) -> None:
        self.calls.append((fn, on_done))

    def submit(self, fn, on_done=None) -> None:
        self.submits.append((fn, on_done))


def test_swarm_group_text_and_bubble_rendering(qtbot) -> None:
    from teleport.app.transfers import (
        TransferFinished,
        TransferInfo,
        TransferKey,
        TransferProgress,
        TransferResult,
        TransferStatus,
    )
    from teleport.core.messages import FileEntry
    from teleport.core.transfer import Direction
    from teleport.ui.chat_bubbles import BubbleContext, TransferBubble
    from teleport.ui.transfers_view import swarm_group_text

    assert swarm_group_text(4) == "Chuyền tay nhóm 4 máy"

    key = TransferKey(DEV_B, Direction.SEND, TID_B)
    info = TransferInfo(
        key=key,
        status=TransferStatus.TRANSFERRING,
        files=(FileEntry("clip.mov", 10 * MiB, 1000),),
        names=("clip.mov",),
        file_index=0,
        done_bytes=4 * MiB,
        total_bytes=10 * MiB,
        swarm_group_id=GID,
        swarm_peers=4,
    )
    bubble = TransferBubble(
        key,
        context=lambda _b: BubbleContext(peer="Máy B", connected=True, receive_dir=None),
    )
    qtbot.addWidget(bubble)
    bubble.set_info(info)
    bubble.apply_progress(TransferProgress(info, 2 * MiB, 3.0, 4 * MiB, 0.0))
    assert "Chuyền tay nhóm 4 máy" in bubble.detail_label.text()

    done_info = TransferInfo(
        key=key,
        status=TransferStatus.TRANSFERRING,
        files=(FileEntry("clip.mov", 10 * MiB, 1000),),
        names=("clip.mov",),
        file_index=1,
        done_bytes=10 * MiB,
        total_bytes=10 * MiB,
        swarm_group_id=GID,
        swarm_peers=4,
    )
    bubble.finish(TransferFinished(done_info, TransferResult.DONE, False, None, None, None, 3 * MiB))
    assert "Chuyền tay nhóm 4 máy" in bubble.detail_label.text()


def test_transfers_controller_request_send_many_uses_send_group(qtbot, monkeypatch, tmp_path: Path) -> None:
    from teleport.app.devices import DeviceView
    from teleport.ui.main_window import MainWindow
    from teleport.ui.transfers import TransfersController
    from teleport.ui.tray import Tray

    monkeypatch.setattr(Tray, "show_message", lambda self, text, folder=None: None)
    window = MainWindow()
    qtbot.addWidget(window)
    tray = Tray()
    ctl = TransfersController(window, tray, parent=None)
    host = _FakeHost(tmp_path / "cfg")
    ctl.attach(host)
    try:
        views = [
            DeviceView(
                device_id=did,
                name=name,
                os="windows",
                paired=True,
                online=True,
                connected=True,
                addresses=("192.0.2.7",),
                port=47474,
            )
            for did, name in ((DEV_B, "B"), (DEV_C, "C"), (DEV_D, "D"))
        ]
        window.devices.reset(views)
        paths = [tmp_path / "video.mp4"]
        ctl.request_send_many([DEV_B, DEV_C, DEV_D], paths)

        assert len(host.submits) == 1
        fake_node = SimpleNamespace(transfers=_FakeTransfers())
        fn, _on_done = host.submits.pop()
        fn(fake_node)
        assert fake_node.transfers.sent_group == [([DEV_B, DEV_C, DEV_D], paths)]
        assert fake_node.transfers.sent_single == []

        # Gửi 1 máy vẫn qua `send` thông thường
        ctl.request_send_many([DEV_B], paths)
        assert len(host.submits) == 1
        fn1, _ = host.submits.pop()
        fn1(fake_node)
        assert len(fake_node.transfers.sent_single) == 1
        assert fake_node.transfers.sent_single[0][0] == DEV_B
    finally:
        ctl.close_all()
        tray.dispose()
