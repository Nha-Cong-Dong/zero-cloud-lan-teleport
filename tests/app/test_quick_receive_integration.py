"""Kiểm thử tích hợp đầu-cuối chế độ nhận tạm thời một lần (`quick-recv-v1`) trên loopback."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from teleport.app.node import Node
from teleport.app.transfers import OfferReceived, TransferFinished, TransferResult, TransferUpdate

pytestmark = pytest.mark.asyncio


async def test_quick_receive_end_to_end_unpaired_and_one_shot(tmp_path: Path):
    """Hai node chưa ghép đôi gửi/nhận tệp qua `quick-recv-v1`, không ghi `trusted.json`, tự tắt."""
    dir_a = tmp_path / "node_a"
    dir_b = tmp_path / "node_b"
    recv_b = tmp_path / "recv_b"
    recv_b.mkdir()
    src_file = tmp_path / "tai_lieu_nhanh.bin"
    payload = b"ZCL-Teleport-Quick-Receive-Payload-" * 4096
    src_file.write_bytes(payload)

    b_offers: list[OfferReceived] = []
    b_done = asyncio.Event()
    a_done = asyncio.Event()
    b_results: list[TransferFinished] = []
    a_results: list[TransferFinished] = []

    node_b: Node | None = None

    def on_b_event(ev: TransferUpdate) -> None:
        if isinstance(ev, OfferReceived):
            b_offers.append(ev)
            assert ev.auto_accepted is False  # Nhận tạm không bao giờ tự động nhận
            assert node_b is not None
            assert node_b.transfers.is_quick_peer(ev.key.device_id)
            node_b.transfers.decide(ev.key, True)
        elif isinstance(ev, TransferFinished):
            b_results.append(ev)
            b_done.set()

    def on_a_event(ev: TransferUpdate) -> None:
        if isinstance(ev, TransferFinished):
            a_results.append(ev)
            a_done.set()

    node_a = Node(
        dir_a,
        name="May Gui",
        port=0,
        mdns=None,
        on_transfer_event=on_a_event,
    )
    node_b = Node(
        dir_b,
        name="May Nhan",
        port=0,
        mdns=None,
        receive_dir=recv_b,
        auto_accept=True,  # Kể cả khi bật auto_accept, nhận tạm vẫn phải hỏi!
        on_transfer_event=on_b_event,
    )

    async with node_a, node_b:
        assert node_a.store.devices() == []
        assert node_b.store.devices() == []
        assert node_b.port is not None

        # Khi chưa bật nhận tạm → gửi nhanh phải thất bại
        with pytest.raises((RuntimeError, OSError)):
            await node_a.quick_receive.send_quick(
                ["127.0.0.1"],
                node_b.port,
                node_b.identity.device_id,
                [src_file],
            )

        # Bật nhận tạm thời (one_shot=True)
        st = node_b.quick_receive.enable(ttl=120.0, one_shot=True)
        assert st.active is True

        key = await node_a.quick_receive.send_quick(
            ["127.0.0.1"],
            node_b.port,
            node_b.identity.device_id,
            [src_file],
        )
        assert key.device_id == node_b.identity.device_id

        await asyncio.wait_for(asyncio.gather(a_done.wait(), b_done.wait()), timeout=15.0)

        assert len(b_offers) == 1
        assert b_offers[0].device_name == "May Gui"
        assert len(a_results) == 1 and a_results[0].result is TransferResult.DONE
        assert len(b_results) == 1 and b_results[0].result is TransferResult.DONE

        # Kiểm tra tệp nhận nguyên vẹn
        received = list(recv_b.rglob("tai_lieu_nhanh.bin"))
        assert len(received) == 1
        assert received[0].read_bytes() == payload

        # Không lưu vào trusted.json của cả hai máy
        assert node_a.store.devices() == []
        assert node_b.store.devices() == []

        # One-shot đã tự tắt chế độ nhận tạm thời
        assert node_b.quick_receive.is_active() is False
