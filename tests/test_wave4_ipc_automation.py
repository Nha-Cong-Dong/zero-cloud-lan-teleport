"""Kiểm thử Wave 4 Core/App/IPC: exclude_patterns, watch_state.json, tệp 0 byte và lệnh IPC mở rộng."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from teleport.app.diskio import DiskExecutor
from teleport.app.ipc import IpcServer, try_connect_ipc
from teleport.app.watch import WatchPortalService
from teleport.core.routing import (
    RoutingRule,
    match_routing_rule,
    routing_rule_from_dict,
    routing_rule_to_dict,
)
from teleport.core.routing import (
    test_routing_rules as run_routing_test,
)
from teleport.core.watch import WatchPortalRule, WatchTracker, watch_portal_from_dict, watch_portal_to_dict

DEV_A = "a" * 32


def test_routing_exclude_patterns_roundtrip_and_dry_run(tmp_path: Path) -> None:
    dest = str(tmp_path / "docs")
    rule = RoutingRule(
        id="r1",
        name="Docs",
        destination=dest,
        patterns=("*.pdf", "*.txt"),
        exclude_patterns=("*_draft.pdf",),
    )
    encoded = routing_rule_to_dict(rule)
    assert encoded["exclude_patterns"] == ["*_draft.pdf"]
    assert routing_rule_from_dict(encoded) == rule

    assert match_routing_rule([rule], device_id=DEV_A, filename="report.pdf") == rule
    assert match_routing_rule([rule], device_id=DEV_A, filename="report_draft.pdf") is None
    assert run_routing_test([rule], filename="notes.txt") == rule
    assert run_routing_test([rule], filename="notes_draft.pdf") is None


def test_watch_exclude_patterns_zero_byte_and_persist_state(tmp_path: Path) -> None:
    src = str(tmp_path / "outbox")
    rule = WatchPortalRule(
        id="w1",
        name="Outbox",
        source_dir=src,
        device_id=DEV_A,
        patterns=("*.py", "*.txt"),
        exclude_patterns=("*_ignore.txt",),
        persist_state=True,
    )
    encoded = watch_portal_to_dict(rule)
    assert encoded["exclude_patterns"] == ["*_ignore.txt"]
    assert encoded["persist_state"] is True
    assert watch_portal_from_dict(encoded) == rule

    tracker = WatchTracker([rule])
    # Seed ban đầu
    assert tracker.scan("w1", {"old.txt": (10, 1)}, now=0.0, stability=1.0) == []
    # Tệp 0 byte hợp lệ (__init__.py) được chấp nhận, tệp khớp exclude bị bỏ qua
    snap = {"old.txt": (10, 1), "__init__.py": (0, 2), "x_ignore.txt": (20, 2)}
    assert tracker.scan("w1", snap, now=1.0, stability=1.0) == []
    assert tracker.scan("w1", snap, now=2.1, stability=1.0) == ["__init__.py"]

    exported = tracker.export_state()
    assert "w1" in exported and "__init__.py" in exported["w1"]

    # Khôi phục sang tracker mới: không gửi lại file đã gửi và phát hiện ngay file mới
    tracker2 = WatchTracker([rule])
    tracker2.load_state(exported)
    snap2 = dict(snap, **{"fresh.txt": (5, 3)})
    assert tracker2.scan("w1", snap2, now=10.0, stability=1.0) == []
    assert tracker2.scan("w1", snap2, now=11.1, stability=1.0) == ["fresh.txt"]


@pytest.mark.asyncio
async def test_watch_service_persists_watch_state_json(tmp_path: Path) -> None:
    src = tmp_path / "watch_src"
    src.mkdir()
    (src / "seed.txt").write_text("seed", encoding="utf-8")
    state_file = tmp_path / "watch_state.json"

    sent: list[list[Path]] = []

    async def fake_send(_dev: str, paths: list[Path], **_kw: object) -> object:
        sent.append(list(paths))
        return MagicMock(transfer_id="1" * 32)

    disk = DiskExecutor()
    try:
        rule = WatchPortalRule(
            id="wp1",
            name="Persist",
            source_dir=str(src),
            device_id=DEV_A,
            persist_state=True,
        )
        svc = WatchPortalService(
            executor=disk,
            is_trusted=lambda _d: True,
            is_connected=lambda _d: True,
            send_files=fake_send,
            stability=0.0,
            state_path=state_file,
        )
        svc.set_rules([rule])
        await svc.scan_once()
        await svc.close()
        assert state_file.is_file()

        # Tạo file mới lúc app tắt, mở lại service -> nhờ watch_state.json sẽ đẩy ngay file mới này
        (src / "added_offline.txt").write_bytes(b"")  # 0-byte file!
        svc2 = WatchPortalService(
            executor=disk,
            is_trusted=lambda _d: True,
            is_connected=lambda _d: True,
            send_files=fake_send,
            stability=0.0,
            state_path=state_file,
        )
        svc2.set_rules([rule])
        await svc2.scan_once()
        await asyncio.sleep(0.01)
        await svc2.scan_once()
        await svc2.close()
        assert any(p.name == "added_offline.txt" for batch in sent for p in batch)
    finally:
        disk.shutdown()


@pytest.mark.asyncio
async def test_ipc_wave4_commands_pause_chat_history_routing_watch(tmp_path: Path) -> None:
    """IPC server & client xử lý đầy đủ pause/resume, chat_send, history, routing và watch."""
    from teleport.core.transfer import Direction, TransferKey

    key = TransferKey(DEV_A, Direction.SEND, "1234" + "0" * 28)
    fake_info = MagicMock(key=key)

    node = MagicMock()
    node.identity.device_id = "f" * 32
    node.name = "Host-PC"
    node.port = 9999
    node.devices.return_value = [SimpleNamespace(device_id=DEV_A, name="Phone-A", paired=True)]
    node.transfers.transfers.return_value = [fake_info]
    node.transfers.pause_transfer.return_value = True
    node.transfers.resume_transfer.return_value = True
    node.transfers.history.return_value = []
    node.transfers.clear_history.return_value = None
    node.send_chat_text = AsyncMock(return_value="msg001")
    node.chat_history.return_value = []
    node.clear_chat_history.return_value = None
    node.clipboard = MagicMock()
    from teleport.app.clipboard import ClipPushResult

    node.clipboard.push_now = AsyncMock(return_value=ClipPushResult.SENT)
    node.settings.routing_rules = ()
    node.settings.watch_portals = ()
    node.watch_portals_paused = False

    def _set_routing(rules: tuple[RoutingRule, ...]) -> None:
        node.settings.routing_rules = tuple(rules)

    def _set_watch(portals: tuple[WatchPortalRule, ...]) -> None:
        node.settings.watch_portals = tuple(portals)

    node.set_routing_rules.side_effect = _set_routing
    node.set_watch_portals.side_effect = _set_watch

    srv = IpcServer(tmp_path, node)
    await srv.start()
    client = await try_connect_ipc(tmp_path)
    assert client is not None
    try:
        p_res = await client.pause_transfer("1234")
        assert p_res["status"] == "ok" and p_res["changed"] is True
        r_res = await client.resume_transfer("1234")
        assert r_res["status"] == "ok" and r_res["changed"] is True

        c_res = await client.chat_send("Phone-A", "Xin chào!")
        assert c_res["status"] == "ok" and c_res["msg_id"] == "msg001"

        h_res = await client.history_list(10)
        assert h_res["status"] == "ok" and h_res["entries"] == []
        hc_res = await client.history_clear()
        assert hc_res["status"] == "ok"

        cp_res = await client.clipboard_push("Phone-A")
        assert cp_res["status"] == "ok" and cp_res["result"] == "sent"

        dest_dir = str((tmp_path / "dest").resolve())
        ra = await client.routing_add(
            {"id": "r1", "name": "PDF", "destination": dest_dir, "patterns": ["*.pdf"]}
        )
        assert ra["status"] == "ok"
        rl = await client.routing_list()
        assert len(rl["routing_rules"]) == 1
        rr = await client.routing_remove("r1")
        assert rr["status"] == "ok" and len(node.settings.routing_rules) == 0

        src_dir = str((tmp_path / "src").resolve())
        wa = await client.watch_add({"id": "w1", "name": "Auto", "source_dir": src_dir, "device_id": DEV_A})
        assert wa["status"] == "ok"
        wl = await client.watch_list()
        assert len(wl["watch_portals"]) == 1
        wr = await client.watch_remove("w1")
        assert wr["status"] == "ok" and len(node.settings.watch_portals) == 0
    finally:
        await client.close()
        await srv.close()
