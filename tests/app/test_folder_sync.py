"""Kiểm thử lõi và ứng dụng đồng bộ thư mục 2 chiều 1↔1 trên LAN (`core/sync.py`, `app/sync.py`)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from teleport.app.node import DeviceConnected, Node, NodeEvent
from teleport.app.settings import Settings
from teleport.app.sync import (
    SyncStateStore,
    apply_local_sync_actions,
    plan_sync_round,
    scan_sync_dir,
)
from teleport.app.transfers import TransferFinished, TransferResult, TransferUpdate
from teleport.core.sync import (
    SyncActionKind,
    SyncEntry,
    SyncPairRule,
    reconcile_manifests,
    should_ignore_sync_path,
)
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem
from teleport.trust.store import TrustStore


def test_reconcile_three_way_push_pull_delete_and_conflict() -> None:
    """Đối chiếu 3 chiều xử lý đúng push, pull, xung đột không ghi đè và cờ sync_deletes."""
    h1 = "1" * 64
    h2 = "2" * 64
    h3 = "3" * 64

    base = {
        "same.txt": SyncEntry("same.txt", 10, 100, h1),
        "edited_local.txt": SyncEntry("edited_local.txt", 10, 100, h1),
        "edited_remote.txt": SyncEntry("edited_remote.txt", 10, 100, h1),
        "both_edited.txt": SyncEntry("both_edited.txt", 10, 100, h1),
        "deleted_on_remote.txt": SyncEntry("deleted_on_remote.txt", 10, 100, h1),
    }
    local = {
        "same.txt": SyncEntry("same.txt", 10, 100, h1),
        "edited_local.txt": SyncEntry("edited_local.txt", 12, 200, h2),
        "edited_remote.txt": SyncEntry("edited_remote.txt", 10, 100, h1),
        "both_edited.txt": SyncEntry("both_edited.txt", 15, 250, h2),
        "deleted_on_remote.txt": SyncEntry("deleted_on_remote.txt", 10, 100, h1),
        "new_local.txt": SyncEntry("new_local.txt", 5, 300, h3),
    }
    remote = {
        "same.txt": SyncEntry("same.txt", 10, 100, h1),
        "edited_local.txt": SyncEntry("edited_local.txt", 10, 100, h1),
        "edited_remote.txt": SyncEntry("edited_remote.txt", 14, 210, h2),
        "both_edited.txt": SyncEntry("both_edited.txt", 16, 260, h3),
        "new_remote.txt": SyncEntry("new_remote.txt", 8, 310, h3),
    }

    # Mặc định sync_deletes=False: không xóa deleted_on_remote.txt
    acts_safe = reconcile_manifests(local, remote, base, peer_label="LaptopB", timestamp_tag="20261226")
    by_path = {a.rel_path: a for a in acts_safe}
    assert set(by_path) == {
        "edited_local.txt",
        "edited_remote.txt",
        "both_edited.txt",
        "new_local.txt",
        "new_remote.txt",
    }
    assert by_path["edited_local.txt"].kind is SyncActionKind.PUSH
    assert by_path["new_local.txt"].kind is SyncActionKind.PUSH
    assert by_path["edited_remote.txt"].kind is SyncActionKind.PULL
    assert by_path["new_remote.txt"].kind is SyncActionKind.PULL
    assert by_path["both_edited.txt"].kind is SyncActionKind.CONFLICT
    assert by_path["both_edited.txt"].conflict_rel_path == "both_edited.conflict-LaptopB-20261226.txt"

    # Bật sync_deletes=True: phát DELETE_LOCAL cho tệp đã bị xóa ở remote
    acts_del = reconcile_manifests(
        local, remote, base, peer_label="LaptopB", sync_deletes=True, timestamp_tag="20261226"
    )
    assert any(
        a.rel_path == "deleted_on_remote.txt" and a.kind is SyncActionKind.DELETE_LOCAL for a in acts_del
    )


def test_scan_sync_dir_excludes_and_conflict_preservation(tmp_path: Path) -> None:
    """Quét thư mục bỏ qua tệp ẩn/loại trừ; apply_local_sync_actions tạo bản sao xung đột an toàn."""
    assert should_ignore_sync_path(".DS_Store")
    assert should_ignore_sync_path("sub/temp.part")
    assert should_ignore_sync_path("build/app.o", exclude_patterns=("*.o",))
    assert not should_ignore_sync_path("docs/readme.md", exclude_patterns=("*.o",))

    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    cfg_a = tmp_path / "cfg_a"
    dir_a.mkdir()
    dir_b.mkdir()
    cfg_a.mkdir()

    (dir_a / "notes.txt").write_text("v1", encoding="utf-8")
    (dir_a / ".hidden").write_text("skip", encoding="utf-8")
    (dir_a / "cache.tmp").write_text("skip", encoding="utf-8")
    (dir_b / "notes.txt").write_text("v1", encoding="utf-8")

    store = SyncStateStore(cfg_a)
    peer_id = "a" * 32
    rule = SyncPairRule(
        id="work-sync",
        name="Thư mục làm việc",
        local_dir=str(dir_a),
        peer_device_id=peer_id,
        sync_deletes=True,
        exclude_patterns=("*.log",),
    )

    # Mốc base ban đầu khớp nhau
    base_manifest = scan_sync_dir(dir_a, exclude_patterns=rule.exclude_patterns)
    assert set(base_manifest) == {"notes.txt"}
    store.save_base(rule.id, base_manifest)

    # Cả 2 bên đều sửa notes.txt khác nội dung -> xung đột
    (dir_a / "notes.txt").write_text("sua-ben-A", encoding="utf-8")
    (dir_b / "notes.txt").write_text("sua-ben-B", encoding="utf-8")
    remote_manifest = scan_sync_dir(dir_b, exclude_patterns=rule.exclude_patterns)

    plan = plan_sync_round(rule, remote_manifest, store, peer_label="MayB", timestamp_tag="20261226")
    assert len(plan.conflicts) == 1
    saved, deleted = apply_local_sync_actions(dir_a, plan.actions)
    assert deleted == []
    assert len(saved) == 1
    assert saved[0].name == "notes.conflict-MayB-20261226.txt"
    assert saved[0].read_text(encoding="utf-8") == "sua-ben-A"


@pytest.mark.asyncio
async def test_folder_sync_push_over_two_real_nodes(tmp_path: Path) -> None:
    """Lập kế hoạch đồng bộ 1↔1 và đẩy các tệp mới/thay đổi qua 2 Node ZCL Teleport thật."""
    home_a = tmp_path / "home_a"
    home_b = tmp_path / "home_b"
    sync_a = tmp_path / "sync_a"
    sync_b = tmp_path / "sync_b"
    for d in (home_a, home_b, sync_a, sync_b):
        d.mkdir()

    id_a = load_or_create_identity(home_a)
    id_b = load_or_create_identity(home_b)
    TrustStore.load(home_a).add(peer_cert_from_pem(id_b.cert_pem()), "NodeB")
    TrustStore.load(home_b).add(peer_cert_from_pem(id_a.cert_pem()), "NodeA")
    Settings(create_subfolder=False).save(home_b)

    (sync_a / "report.txt").write_text("hello-sync-lan", encoding="utf-8")

    store_a = SyncStateStore(home_a)
    rule_a = SyncPairRule(
        id="pair-1",
        name="Dự án",
        local_dir=str(sync_a),
        peer_device_id=id_b.device_id,
    )
    remote_manifest = scan_sync_dir(sync_b)
    plan = plan_sync_round(rule_a, remote_manifest, store_a, peer_label="NodeB")
    assert plan.push_paths == ("report.txt",)

    connected = asyncio.Event()
    done_a: asyncio.Future[TransferFinished] = asyncio.get_running_loop().create_future()
    done_b: asyncio.Future[TransferFinished] = asyncio.get_running_loop().create_future()

    def on_node_a(ev: NodeEvent) -> None:
        if isinstance(ev, DeviceConnected) and ev.device.device_id == id_b.device_id:
            connected.set()

    def on_a(ev: TransferUpdate) -> None:
        if isinstance(ev, TransferFinished) and not done_a.done():
            done_a.set_result(ev)

    def on_b(ev: TransferUpdate) -> None:
        if isinstance(ev, TransferFinished) and not done_b.done():
            done_b.set_result(ev)

    node_a = Node(home_a, name="NodeA", port=0, mdns=None, on_event=on_node_a, on_transfer_event=on_a)
    node_b = Node(
        home_b,
        name="NodeB",
        port=0,
        mdns=None,
        receive_dir=sync_b,
        auto_accept=True,
        on_transfer_event=on_b,
    )

    async with node_a, node_b:
        node_b.connect_hint(id_a.device_id, ("127.0.0.1",), node_a.port)
        await asyncio.wait_for(connected.wait(), timeout=10.0)

        files_to_send = [sync_a / rel for rel in plan.push_paths]
        await node_a.transfers.send(id_b.device_id, files_to_send)
        res_a, res_b = await asyncio.wait_for(asyncio.gather(done_a, done_b), timeout=15.0)
        assert res_a.result is TransferResult.DONE
        assert res_b.result is TransferResult.DONE

    # Sau khi đẩy xong, cập nhật base manifest và xác nhận 2 thư mục đã đồng nhất hoàn toàn
    after_b = scan_sync_dir(sync_b)
    store_a.save_base(rule_a.id, after_b)
    plan2 = plan_sync_round(rule_a, after_b, store_a, peer_label="NodeB")
    assert plan2.actions == ()
    assert (sync_b / "report.txt").read_text(encoding="utf-8") == "hello-sync-lan"
