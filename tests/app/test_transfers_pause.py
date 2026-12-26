"""Kiểm thử định tuyến `pause-v1` trên `app.transfers` giữa hai `Node` thật."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import pytest

from teleport.app.node import Node
from teleport.app.node_types import DeviceConnected
from teleport.app.settings import Settings
from teleport.app.transfers_types import (
    _TRANSFER_MESSAGE_TYPES as APP_TRANSFER_MESSAGE_TYPES,
)
from teleport.app.transfers_types import (
    TransferFinished,
    TransferResult,
    TransferStatusChanged,
    TransferUpdate,
)
from teleport.core.messages import TransferPause, TransferResume
from teleport.core.transfer import Direction, TransferKey, TransferStatus
from teleport.core.transfer_types import (
    _TRANSFER_MESSAGE_TYPES as CORE_TRANSFER_MESSAGE_TYPES,
)
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem
from teleport.trust.store import TrustStore


def test_app_transfer_message_types_match_core() -> None:
    """`_TRANSFER_MESSAGE_TYPES` ở `app` không được bỏ sót bất kỳ loại nào của `core`."""
    assert TransferPause in APP_TRANSFER_MESSAGE_TYPES
    assert TransferResume in APP_TRANSFER_MESSAGE_TYPES
    assert set(CORE_TRANSFER_MESSAGE_TYPES).issubset(set(APP_TRANSFER_MESSAGE_TYPES))


@pytest.mark.asyncio
async def test_pause_and_resume_between_two_real_nodes(tmp_path: Path) -> None:
    """Máy nhận bấm tạm dừng (`pause-v1`), máy gửi nhận `TransferPause` chuyển `PAUSED` rồi tiếp tục."""
    home_a = tmp_path / "node_a"
    home_b = tmp_path / "node_b"
    recv_b = tmp_path / "recv_b"
    src_file = tmp_path / "sample_4m.bin"
    payload = bytes((i * 31) & 0xFF for i in range(4 * 1024 * 1024))
    src_file.write_bytes(payload)

    id_a = load_or_create_identity(home_a)
    id_b = load_or_create_identity(home_b)
    TrustStore.load(home_a).add(peer_cert_from_pem(id_b.cert_pem()), "NodeB")
    TrustStore.load(home_b).add(peer_cert_from_pem(id_a.cert_pem()), "NodeA")
    Settings(create_subfolder=False).save(home_b)

    b_connected = asyncio.Event()
    a_paused = asyncio.Event()
    b_transferring = asyncio.Event()
    b_paused = asyncio.Event()
    a_done: asyncio.Future[TransferFinished] = asyncio.get_running_loop().create_future()
    b_done: asyncio.Future[TransferFinished] = asyncio.get_running_loop().create_future()

    def on_a_transfer(ev: TransferUpdate) -> None:
        if isinstance(ev, TransferStatusChanged) and ev.info.status is TransferStatus.PAUSED:
            a_paused.set()
        elif isinstance(ev, TransferFinished) and not a_done.done():
            a_done.set_result(ev)

    def on_b_event(ev: object) -> None:
        if isinstance(ev, DeviceConnected) and ev.device.device_id == id_a.device_id:
            b_connected.set()

    def on_b_transfer(ev: TransferUpdate) -> None:
        if isinstance(ev, TransferStatusChanged):
            if ev.info.status is TransferStatus.TRANSFERRING:
                b_transferring.set()
            elif ev.info.status is TransferStatus.PAUSED:
                b_paused.set()
        elif isinstance(ev, TransferFinished) and not b_done.done():
            b_done.set_result(ev)

    node_a = Node(
        config_dir=home_a,
        name="NodeA",
        host="127.0.0.1",
        port=0,
        mdns=None,
        auto_connect=False,
        rate_limit=1_048_576,
        on_transfer_event=on_a_transfer,
    )
    node_b = Node(
        config_dir=home_b,
        name="NodeB",
        host="127.0.0.1",
        port=0,
        mdns=None,
        auto_connect=False,
        receive_dir=recv_b,
        auto_accept=True,
        on_event=on_b_event,
        on_transfer_event=on_b_transfer,
    )
    await node_a.start()
    await node_b.start()
    try:
        assert node_a.port is not None
        node_b.connect_hint(id_a.device_id, ["127.0.0.1"], node_a.port)
        await asyncio.wait_for(b_connected.wait(), timeout=10.0)

        send_key = await node_a.transfers.send(id_b.device_id, [src_file])
        await asyncio.wait_for(b_transferring.wait(), timeout=10.0)

        recv_key = TransferKey(id_a.device_id, Direction.RECEIVE, send_key.transfer_id)
        assert node_b.transfers.pause_transfer(recv_key)
        await asyncio.wait_for(b_paused.wait(), timeout=10.0)
        await asyncio.wait_for(a_paused.wait(), timeout=10.0)

        assert node_b.transfers.resume_transfer(recv_key)
        fin_a = await asyncio.wait_for(a_done, timeout=20.0)
        fin_b = await asyncio.wait_for(b_done, timeout=20.0)
        assert fin_a.result is TransferResult.DONE
        assert fin_b.result is TransferResult.DONE

        saved = recv_b / src_file.name
        assert saved.is_file()
        assert hashlib.sha256(saved.read_bytes()).digest() == hashlib.sha256(payload).digest()
    finally:
        await node_b.close()
        await node_a.close()
