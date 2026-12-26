"""Kiểm thử tính năng chọn lọc tệp khi nhận (`selective-v1`)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from teleport.app.node import DeviceConnected, Node, NodeEvent
from teleport.app.settings import Settings
from teleport.app.transfers import (
    Direction,
    OfferReceived,
    TransferFinished,
    TransferResult,
    TransferUpdate,
)
from teleport.core.messages import (
    CAP_SELECTIVE_V1,
    Accept,
    MessageError,
    parse_message,
    to_dict,
)
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem
from teleport.trust.store import TrustStore


def test_accept_message_file_indices_roundtrip_and_validation() -> None:
    """`Accept` không có `file_indices` giữ nguyên wire format; có `file_indices` phải tăng nghiêm ngặt."""
    plain = Accept("a" * 32)
    assert to_dict(plain) == {"type": "accept", "transfer_id": "a" * 32}
    assert parse_message(to_dict(plain)) == plain

    sel = Accept("a" * 32, file_indices=(0, 2, 5))
    wire = to_dict(sel)
    assert wire == {"type": "accept", "transfer_id": "a" * 32, "file_indices": [0, 2, 5]}
    assert parse_message(wire) == sel

    for bad in ([], [2, 1], [1, 1], [-1], [True]):
        with pytest.raises(MessageError):
            Accept("a" * 32, file_indices=bad)  # type: ignore[arg-type]


async def _wait_until(cond: object, timeout: float = 15.0) -> None:
    assert callable(cond)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if cond():
            return
        await asyncio.sleep(0.02)
    raise TimeoutError("quá hạn chờ điều kiện")


@pytest.mark.asyncio
async def test_selective_v1_receive_subset_between_two_nodes(tmp_path: Path) -> None:
    """Máy A gửi 3 tệp, máy B chỉ chọn nhận tệp 0 và 2; cả 2 phía đều DONE và chỉ lưu đúng 2 tệp."""
    dir_a = tmp_path / "node_a"
    dir_b = tmp_path / "node_b"
    recv_b = tmp_path / "recv_b"
    src_dir = tmp_path / "src"
    dir_a.mkdir()
    dir_b.mkdir()
    recv_b.mkdir()
    src_dir.mkdir()

    id_a = load_or_create_identity(dir_a)
    id_b = load_or_create_identity(dir_b)
    TrustStore.load(dir_a).add(peer_cert_from_pem(id_b.cert_pem()), "Node B")
    TrustStore.load(dir_b).add(peer_cert_from_pem(id_a.cert_pem()), "Node A")
    Settings(create_subfolder=False).save(dir_b)

    f0 = src_dir / "keep_first.txt"
    f1 = src_dir / "skip_middle.bin"
    f2 = src_dir / "keep_last.txt"
    f0.write_bytes(b"first-file-content-" * 100)
    f1.write_bytes(b"should-not-be-saved-" * 1000)
    f2.write_bytes(b"last-file-content-" * 100)

    offers_b: list[OfferReceived] = []
    done_a: list[TransferFinished] = []
    done_b: list[TransferFinished] = []

    def on_a(ev: TransferUpdate) -> None:
        if isinstance(ev, TransferFinished):
            done_a.append(ev)

    def on_b(ev: TransferUpdate) -> None:
        if isinstance(ev, OfferReceived):
            offers_b.append(ev)
        elif isinstance(ev, TransferFinished):
            done_b.append(ev)

    connected = asyncio.Event()

    def on_node_a(ev: NodeEvent) -> None:
        if isinstance(ev, DeviceConnected) and ev.device.device_id == id_b.device_id:
            connected.set()

    node_a = Node(
        dir_a,
        name="Node A",
        port=0,
        mdns=None,
        auto_accept=False,
        on_event=on_node_a,
        on_transfer_event=on_a,
    )
    node_b = Node(
        dir_b,
        name="Node B",
        port=0,
        mdns=None,
        receive_dir=recv_b,
        auto_accept=False,
        on_transfer_event=on_b,
    )

    async with node_a, node_b:
        assert CAP_SELECTIVE_V1 in node_a._hello.capabilities
        node_b.connect_hint(id_a.device_id, ("127.0.0.1",), node_a.port)
        await asyncio.wait_for(connected.wait(), timeout=10.0)

        await node_a.transfers.send(id_b.device_id, [f0, f1, f2])
        await _wait_until(lambda: len(offers_b) == 1)

        offer = offers_b[0]
        assert offer.key.direction is Direction.RECEIVE
        assert len(offer.files) == 3

        # Chỉ chọn nhận tệp chỉ số 0 và 2
        node_b.transfers.decide(offer.key, True, file_indices=(0, 2))

        await _wait_until(lambda: len(done_a) == 1 and len(done_b) == 1)
        assert done_a[0].result is TransferResult.DONE
        assert done_b[0].result is TransferResult.DONE

        assert (recv_b / "keep_first.txt").read_bytes() == f0.read_bytes()
        assert not (recv_b / "skip_middle.bin").exists()
        assert (recv_b / "keep_last.txt").read_bytes() == f2.read_bytes()
