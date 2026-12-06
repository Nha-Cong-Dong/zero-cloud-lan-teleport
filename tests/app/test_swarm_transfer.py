"""Kiểm thử end-to-end Chuyền tay nội bộ (LAN Swarm) qua nhiều `Node` thật trên 127.0.0.1."""

from __future__ import annotations

import asyncio
import hashlib
import os
from pathlib import Path

import pytest
from support import wait_until

from teleport.app import transfers as app_transfers
from teleport.app.delta import DELTA_INDEX_FILE
from teleport.app.swarm import SWARM_CACHE_MAX_BLOCKS
from teleport.app.transfers import OfferReceived, TransferFinished, TransferResult
from teleport.core.blocks import BLOCK_SIZE
from teleport.net import connection as net_conn

pytestmark = [
    pytest.mark.usefixtures("no_leaks"),
    pytest.mark.integration,
    pytest.mark.filterwarnings("error::ResourceWarning"),
    pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning"),
]

LOCAL = "127.0.0.1"
MiB = 1024 * 1024


class _EventBox:
    def __init__(self) -> None:
        self.updates: list = []
        self.finished: dict[str, TransferFinished] = {}
        self.offers: list[OfferReceived] = []

    def on_event(self, upd) -> None:
        self.updates.append(upd)
        if isinstance(upd, TransferFinished):
            self.finished[upd.info.key.transfer_id] = upd
        elif isinstance(upd, OfferReceived):
            self.offers.append(upd)

    async def wait_finished(self, tid: str, timeout: float = 35.0) -> TransferFinished:
        await wait_until(lambda: tid in self.finished, timeout, f"chưa xong lượt {tid[:8]}")
        return self.finished[tid]


def _make_deterministic(path: Path, size: int, salt: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if size == 0:
        path.write_bytes(b"")
        return path
    buf = bytearray()
    blk = 0
    while len(buf) < size:
        seed = hashlib.sha256(salt + blk.to_bytes(4, "big")).digest()
        chunk = (seed * ((min(BLOCK_SIZE, size - len(buf)) // len(seed)) + 1))[
            : min(BLOCK_SIZE, size - len(buf))
        ]
        buf.extend(chunk)
        blk += 1
    path.write_bytes(bytes(buf))
    return path


async def _connect_mesh(nodes: list, pairs: list[tuple[int, int]]) -> None:
    for i, j in pairs:
        a, b = nodes[i], nodes[j]
        a.connect_hint(b.id, [LOCAL], b.port)
    for i, j in pairs:
        a, b = nodes[i], nodes[j]
        await wait_until(
            lambda a=a, b=b: b.id in a.connected_devices() and a.id in b.connected_devices(),
            15,
            f"chưa nối control {a.label} <-> {b.label}",
        )


async def test_swarm_five_nodes_multi_file_reduces_origin_upload(
    node_factory, trust_each_other, monkeypatch, tmp_path: Path, fast
) -> None:
    """1 nguồn A gửi thư mục nhiều file (kèm file 0 byte) tới 4 máy B, C, D, E:
    - Cả 4 máy nhận đủ file khớp SHA-256 tuyệt đối.
    - Tổng `payload_sent` từ A << 4x tổng dung lượng (nhờ peer chuyền tay cho nhau).
    - Đệm RAM dùng chung giữ trần <= SWARM_CACHE_MAX_BLOCKS * BLOCK_SIZE.
    """
    monkeypatch.setattr(net_conn, "DRAIN_TIMEOUT", fast.TRANSFER_DRAIN_TIMEOUT)
    monkeypatch.setattr(app_transfers, "SWARM_MIN_BYTES", 2 * MiB)

    labels = ["A", "B", "C", "D", "E"]
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            trust_each_other(labels[i], labels[j], name_a=labels[i], name_b=labels[j])

    boxes = {lbl: _EventBox() for lbl in labels}
    nodes = []
    recv_dirs: dict[str, Path] = {}
    for lbl in labels:
        rdir = tmp_path / f"recv-{lbl}"
        recv_dirs[lbl] = rdir
        h = await node_factory(
            lbl,
            node_kwargs={
                "receive_dir": None if lbl == "A" else rdir,
                "auto_accept": lbl != "A",
                "on_transfer_event": boxes[lbl].on_event,
            },
        )
        h.node.set_create_subfolder(False)
        nodes.append(h)

    # Nối full mesh giữa 5 node
    mesh = [(i, j) for i in range(5) for j in range(i + 1, 5)]
    await _connect_mesh(nodes, mesh)

    src_dir = tmp_path / "pack"
    f0 = _make_deterministic(src_dir / "alpha.bin", 3 * MiB, b"alpha")
    f1 = _make_deterministic(src_dir / "sub" / "beta.bin", 3 * MiB + 12345, b"beta")
    _make_deterministic(src_dir / "empty.txt", 0, b"empty")
    total_size = f0.stat().st_size + f1.stat().st_size

    keys = await nodes[0].transfers.send_group(
        [nodes[i].id for i in range(1, 5)],
        [src_dir],
        allow_dirs=True,
    )
    assert len(keys) == 4
    # Mọi lượt đều mang chung một `swarm_group_id`
    infos = [nodes[0].transfers.get(k) for k in keys]
    gids = {i.swarm_group_id for i in infos if i is not None}
    assert len(gids) == 1 and None not in gids

    total_origin_sent = 0
    for idx, key in enumerate(keys, start=1):
        fin_a = await boxes["A"].wait_finished(key.transfer_id)
        fin_r = await boxes[labels[idx]].wait_finished(key.transfer_id)
        assert fin_a.result is TransferResult.DONE
        assert fin_r.result is TransferResult.DONE
        total_origin_sent += fin_a.payload_sent
        assert (recv_dirs[labels[idx]] / "pack" / "alpha.bin").read_bytes() == f0.read_bytes()
        assert (recv_dirs[labels[idx]] / "pack" / "sub" / "beta.bin").read_bytes() == f1.read_bytes()
        assert (recv_dirs[labels[idx]] / "pack" / "empty.txt").read_bytes() == b""

    # Không có Chuyền tay sẽ tốn 4.0 * total_size; với Chuyền tay nội bộ tổng A phát phải << 2.2x
    assert total_origin_sent < total_size * 2.2
    for h in nodes:
        assert h.transfers._swarm_cache.cached_bytes <= (SWARM_CACHE_MAX_BLOCKS + 8) * BLOCK_SIZE


async def test_trust_ring_blocks_unpaired_peers_and_falls_back_to_origin(
    node_factory, trust_each_other, monkeypatch, tmp_path: Path, fast
) -> None:
    """A ghép đôi với B và C, nhưng B KHÔNG ghép đôi với C -> B và C không trao đổi trực tiếp,
    cả hai vẫn nhận đủ từ A."""
    monkeypatch.setattr(net_conn, "DRAIN_TIMEOUT", fast.TRANSFER_DRAIN_TIMEOUT)
    monkeypatch.setattr(app_transfers, "SWARM_MIN_BYTES", 2 * MiB)

    trust_each_other("A", "B", name_a="A", name_b="B")
    trust_each_other("A", "C", name_a="A", name_b="C")

    opened_targets: list[tuple[str, str]] = []
    orig_open = app_transfers.open_data

    async def spy_open_data(address, port, identity, hello, expected_cert_pem, opening):
        if hasattr(opening, "group_id"):
            from teleport.trust.identity import peer_cert_from_pem

            opened_targets.append((identity.device_id, peer_cert_from_pem(expected_cert_pem).device_id))
        return await orig_open(address, port, identity, hello, expected_cert_pem, opening)

    monkeypatch.setattr(app_transfers, "open_data", spy_open_data)

    boxes = {lbl: _EventBox() for lbl in ("A", "B", "C")}
    recv_b, recv_c = tmp_path / "recv-B", tmp_path / "recv-C"
    node_a = await node_factory(
        "A", node_kwargs={"receive_dir": None, "on_transfer_event": boxes["A"].on_event}
    )
    node_b = await node_factory(
        "B",
        node_kwargs={
            "receive_dir": recv_b,
            "auto_accept": True,
            "on_transfer_event": boxes["B"].on_event,
        },
    )
    node_b.node.set_create_subfolder(False)
    node_c = await node_factory(
        "C",
        node_kwargs={
            "receive_dir": recv_c,
            "auto_accept": True,
            "on_transfer_event": boxes["C"].on_event,
        },
    )
    node_c.node.set_create_subfolder(False)
    await _connect_mesh([node_a, node_b, node_c], [(0, 1), (0, 2)])

    src = _make_deterministic(tmp_path / "trust.bin", 3 * MiB, b"trust")
    keys = await node_a.transfers.send_group([node_b.id, node_c.id], [src])
    for key, lbl, rdir in zip(keys, ("B", "C"), (recv_b, recv_c), strict=True):
        assert (await boxes["A"].wait_finished(key.transfer_id)).result is TransferResult.DONE
        assert (await boxes[lbl].wait_finished(key.transfer_id)).result is TransferResult.DONE
        assert (rdir / "trust.bin").read_bytes() == src.read_bytes()

    # Mọi kết nối swarm chỉ mở tới/từ A, không bao giờ B<->C
    assert node_b.id not in node_c.transfers._swarm._controls
    assert node_c.id not in node_b.transfers._swarm._controls
    for src_id, dst_id in opened_targets:
        assert node_a.id in (src_id, dst_id)


async def test_mid_transfer_peer_drop_late_accept_and_mixed_legacy(
    node_factory, trust_each_other, monkeypatch, tmp_path: Path, fast
) -> None:
    """- D hỗ trợ `swarm_enabled=False` (giả lập v1.x) chạy chung nhóm với B, C vẫn nhận đủ 1-1.
    - B đóng đột ngột giữa chừng (gập máy); C nhấn Nhận muộn vẫn nhận đủ từ A.
    """
    monkeypatch.setattr(net_conn, "DRAIN_TIMEOUT", fast.TRANSFER_DRAIN_TIMEOUT)
    monkeypatch.setattr(app_transfers, "SWARM_MIN_BYTES", 2 * MiB)

    for i, lbl1 in enumerate(("A", "B", "C", "D")):
        for lbl2 in ("A", "B", "C", "D")[i + 1 :]:
            trust_each_other(lbl1, lbl2, name_a=lbl1, name_b=lbl2)

    boxes = {lbl: _EventBox() for lbl in ("A", "B", "C", "D")}
    rdirs = {lbl: tmp_path / f"r-{lbl}" for lbl in ("B", "C", "D")}
    node_a = await node_factory(
        "A", node_kwargs={"receive_dir": None, "on_transfer_event": boxes["A"].on_event}
    )
    node_b = await node_factory(
        "B",
        node_kwargs={
            "receive_dir": rdirs["B"],
            "auto_accept": True,
            "on_transfer_event": boxes["B"].on_event,
        },
    )
    node_b.node.set_create_subfolder(False)
    node_c = await node_factory(
        "C",
        node_kwargs={
            "receive_dir": rdirs["C"],
            "auto_accept": False,
            "on_transfer_event": boxes["C"].on_event,
        },
    )
    node_c.node.set_create_subfolder(False)
    node_d = await node_factory(
        "D",
        node_kwargs={
            "receive_dir": rdirs["D"],
            "auto_accept": True,
            "swarm_enabled": False,
            "on_transfer_event": boxes["D"].on_event,
        },
    )
    node_d.node.set_create_subfolder(False)
    await _connect_mesh(
        [node_a, node_b, node_c, node_d],
        [(0, 1), (0, 2), (0, 3), (1, 2)],
    )

    src = _make_deterministic(tmp_path / "drop.bin", 4 * MiB, b"drop")
    # Giảm tốc độ A nhẹ để kịp ngắt B giữa lúc truyền
    node_a.transfers.rate_limit = 2 * MiB
    keys = await node_a.transfers.send_group([node_b.id, node_c.id, node_d.id], [src])

    # D không hỗ trợ `swarm-v1` nên A không gắn swarm cho D
    assert node_a.transfers.get(keys[2]).swarm_group_id is None
    assert node_a.transfers.get(keys[0]).swarm_group_id is not None

    # C nhận offer muộn 0.35s mới bấm Nhận
    await wait_until(lambda: len(boxes["C"].offers) >= 1, 10, "C chưa nhận offer")
    await asyncio.sleep(0.35)
    # Tắt ngang B giữa chừng
    await node_b.node.close()
    # Giờ C bấm Nhận dù B vừa rớt!
    node_c.transfers.decide(boxes["C"].offers[0].key, True)
    node_a.transfers.rate_limit = None

    assert (await boxes["C"].wait_finished(keys[1].transfer_id)).result is TransferResult.DONE
    assert (await boxes["D"].wait_finished(keys[2].transfer_id)).result is TransferResult.DONE
    assert (rdirs["C"] / "drop.bin").read_bytes() == src.read_bytes()
    assert (rdirs["D"] / "drop.bin").read_bytes() == src.read_bytes()


async def test_corrupt_relay_block_is_rejected_and_delta_swarm_synergy_and_no_swarm(
    node_factory, trust_each_other, monkeypatch, tmp_path: Path, fast
) -> None:
    """1) Peer B bơm sai byte trên `SwarmDataOpen` -> C loại B và lấy sạch từ A.
    2) Smart Delta + Swarm: C có sẵn 3/5 khối cũ -> C tái sử dụng và bơm ngược giúp B.
    3) `use_swarm=False` gửi chuẩn 1-1 (`swarm_group_id is None`).
    """
    monkeypatch.setattr(net_conn, "DRAIN_TIMEOUT", fast.TRANSFER_DRAIN_TIMEOUT)
    monkeypatch.setattr(app_transfers, "SWARM_MIN_BYTES", 2 * MiB)

    for i, l1 in enumerate(("A", "B", "C")):
        for l2 in ("A", "B", "C")[i + 1 :]:
            trust_each_other(l1, l2, name_a=l1, name_b=l2)

    boxes = {lbl: _EventBox() for lbl in ("A", "B", "C")}
    rdir_b, rdir_c = tmp_path / "rb", tmp_path / "rc"
    node_a = await node_factory(
        "A", node_kwargs={"receive_dir": None, "on_transfer_event": boxes["A"].on_event}
    )
    node_b = await node_factory(
        "B",
        node_kwargs={
            "receive_dir": rdir_b,
            "auto_accept": True,
            "delta_sync": True,
            "on_transfer_event": boxes["B"].on_event,
        },
    )
    node_b.node.set_create_subfolder(False)
    node_c = await node_factory(
        "C",
        node_kwargs={
            "receive_dir": rdir_c,
            "auto_accept": True,
            "delta_sync": True,
            "on_transfer_event": boxes["C"].on_event,
        },
    )
    node_c.node.set_create_subfolder(False)
    await _connect_mesh([node_a, node_b, node_c], [(0, 1), (0, 2), (1, 2)])

    # C nhận sẵn phiên bản v1 của `sync.bin` (5 MiB)
    v1_blocks = [os.urandom(BLOCK_SIZE) for _ in range(5)]
    src = tmp_path / "sync.bin"
    src.write_bytes(b"".join(v1_blocks))
    k_seed = await node_a.transfers.send(node_c.id, [src])
    assert (await boxes["C"].wait_finished(k_seed.transfer_id)).result is TransferResult.DONE
    await wait_until(lambda: (node_c.dir / DELTA_INDEX_FILE).is_file(), 5, "chưa ghi delta index")

    # V2: đổi 2 khối giữa (index 1 và 3), giữ 0, 2, 4 -> delta + swarm chạy chung
    v2_blocks = list(v1_blocks)
    v2_blocks[1] = b"Z" * BLOCK_SIZE
    v2_blocks[3] = b"Y" * BLOCK_SIZE
    v2_bytes = b"".join(v2_blocks)
    src.write_bytes(v2_bytes)

    # Đầu độc nhẹ `write_swarm_block` 1 lần khi B phục vụ khối cho C -> C phải bắt & bỏ khối hỏng đó
    orig_write = net_conn.Connection.write_swarm_block
    poisoned_once = False

    async def malicious_write(self, file_index, index, sha256, payload, *, before_chunk=None):
        nonlocal poisoned_once
        if (
            not poisoned_once
            and isinstance(payload, (bytes, bytearray))
            and len(payload) > 8
            and self.peer.hello.device_id == node_c.id
        ):
            # Giả mạo 1 byte payload từ peer đẩy sang C -> C phải bắt lỗi hash và kéo lại bản sạch
            poisoned_once = True
            bad = bytearray(payload)
            bad[0] ^= 0xFF
            return await orig_write(self, file_index, index, sha256, bad, before_chunk=before_chunk)
        return await orig_write(self, file_index, index, sha256, payload, before_chunk=before_chunk)

    monkeypatch.setattr(net_conn.Connection, "write_swarm_block", malicious_write)

    keys2 = await node_a.transfers.send_group([node_b.id, node_c.id], [src])
    fin_b = await boxes["B"].wait_finished(keys2[0].transfer_id)
    fin_c = await boxes["C"].wait_finished(keys2[1].transfer_id)
    assert poisoned_once
    assert fin_b.result is TransferResult.DONE
    assert fin_c.result is TransferResult.DONE
    assert fin_c.delta_reused_bytes == 3 * BLOCK_SIZE
    assert (rdir_b / "sync.bin").read_bytes() == v2_bytes
    assert (rdir_c / "sync (1).bin").read_bytes() == v2_bytes

    # `--no-swarm` (`use_swarm=False`): gửi 1-1 thuần không tạo group
    keys_nosw = await node_a.transfers.send_group([node_b.id, node_c.id], [src], use_swarm=False)
    for key in keys_nosw:
        fin_a = await boxes["A"].wait_finished(key.transfer_id)
        assert fin_a.info.swarm_group_id is None
        assert fin_a.result is TransferResult.DONE
