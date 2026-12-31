"""Kiểm thử Pha 4: Đồng bộ thư mục hai chiều liên tục E2E giữa hai `Node` mTLS."""

from __future__ import annotations

import asyncio

from teleport.app.ipc import try_connect_ipc
from teleport.app.node import Node
from teleport.cli.parser import build_parser
from teleport.core.sync import SyncPairRule
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem
from teleport.trust.store import TrustStore


def test_sync_cli_parser_subcommands():
    parser = build_parser()
    for argv in (
        ["sync", "list", "--json"],
        [
            "sync",
            "add",
            "--id",
            "docs",
            "--name",
            "Tai lieu",
            "--dir",
            "/tmp/a",
            "--to",
            "NAS",
            "--sync-deletes",
        ],
        ["sync", "remove", "docs"],
        ["sync", "now", "docs"],
        ["sync", "now"],
    ):
        args = parser.parse_args(argv)
        assert callable(args.handler)


async def test_two_node_bidirectional_folder_sync_and_conflict(tmp_path):
    cfg_a, cfg_b = tmp_path / "cfg_a", tmp_path / "cfg_b"
    dir_a, dir_b = tmp_path / "sync_a", tmp_path / "sync_b"
    dir_a.mkdir()
    dir_b.mkdir()

    id_a = load_or_create_identity(cfg_a)
    id_b = load_or_create_identity(cfg_b)
    TrustStore.load(cfg_a).add(peer_cert_from_pem(id_b.cert_pem()), "NAS")
    TrustStore.load(cfg_b).add(peer_cert_from_pem(id_a.cert_pem()), "Desktop")

    # Tệp ban đầu khác nhau ở hai phía
    (dir_a / "alpha.txt").write_text("noi-dung-tu-A", encoding="utf-8")
    (dir_b / "notes").mkdir()
    (dir_b / "notes" / "beta.txt").write_text("noi-dung-tu-B", encoding="utf-8")

    node_a = Node(cfg_a, host="127.0.0.1", port=0, auto_connect=False, enable_ipc=True)
    node_b = Node(cfg_b, host="127.0.0.1", port=0, auto_connect=False)

    await node_a.start()
    await node_b.start()
    try:
        assert node_b.port is not None
        rule_a = SyncPairRule(
            id="pair-1",
            name="Shared",
            local_dir=str(dir_a),
            peer_device_id=id_b.device_id,
            sync_deletes=True,
        )
        rule_b = SyncPairRule(
            id="pair-1",
            name="Shared",
            local_dir=str(dir_b),
            peer_device_id=id_a.device_id,
            sync_deletes=True,
        )
        node_a.set_sync_pairs((rule_a,))
        node_b.set_sync_pairs((rule_b,))

        res = await node_a.connect_address(id_b.device_id, "127.0.0.1", node_b.port)
        assert res.name == "OK"

        # 1. Vòng đồng bộ 2 chiều đầu tiên (kích hoạt qua IPC của node A)
        ipc = await try_connect_ipc(cfg_a)
        assert ipc is not None
        try:
            trig = await ipc.sync_trigger("pair-1")
            assert trig["status"] == "ok"
        finally:
            await ipc.close()

        # Chờ tệp kéo về và đẩy đi ghi xong nguyên tử trên đĩa
        for _ in range(40):
            if (dir_a / "notes" / "beta.txt").is_file() and (dir_b / "alpha.txt").is_file():
                break
            await asyncio.sleep(0.05)

        assert (dir_a / "notes" / "beta.txt").read_text(encoding="utf-8") == "noi-dung-tu-B"
        assert (dir_b / "alpha.txt").read_text(encoding="utf-8") == "noi-dung-tu-A"

        # Chốt lại base manifest sạch ở cả hai phía
        await node_a.trigger_sync("pair-1")
        await node_b.trigger_sync("pair-1")

        # 2. Xung đột phiên bản: cả A và B cùng sửa alpha.txt
        (dir_a / "alpha.txt").write_text("ban-sua-cua-A-v2", encoding="utf-8")
        (dir_b / "alpha.txt").write_text("ban-sua-cua-B-v2", encoding="utf-8")

        summary = await node_a.trigger_sync("pair-1")
        assert summary.conflicts == 1

        # Chờ bản từ B kéo về ghi vào alpha.txt và kiểm tra bản .conflict-* giữ nội dung của A
        for _ in range(40):
            conflicts = list(dir_a.glob("alpha.conflict-*.txt"))
            if conflicts and (dir_a / "alpha.txt").read_text(encoding="utf-8") == "ban-sua-cua-B-v2":
                break
            await asyncio.sleep(0.05)

        conflict_files = list(dir_a.glob("alpha.conflict-*.txt"))
        assert len(conflict_files) == 1
        assert conflict_files[0].read_text(encoding="utf-8") == "ban-sua-cua-A-v2"
        assert (dir_a / "alpha.txt").read_text(encoding="utf-8") == "ban-sua-cua-B-v2"

        # 3. Lan truyền xóa an toàn (sync_deletes=True): B xóa notes/beta.txt -> A xóa theo
        await node_a.trigger_sync("pair-1")
        await node_b.trigger_sync("pair-1")
        (dir_b / "notes" / "beta.txt").unlink()
        await node_b.trigger_sync("pair-1")

        for _ in range(40):
            if not (dir_a / "notes" / "beta.txt").exists():
                break
            await asyncio.sleep(0.05)
        assert not (dir_a / "notes" / "beta.txt").exists()
    finally:
        await node_a.close()
        await node_b.close()
