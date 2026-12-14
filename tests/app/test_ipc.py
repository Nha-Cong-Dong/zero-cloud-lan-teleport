"""Kiểm thử tự động cho module IPC CLI ↔ GUI Daemon (`teleport.app.ipc`)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from teleport import __version__
from teleport.app.ipc import (
    IPC_INFO_FILE,
    IpcAuthError,
    IpcClient,
    IpcInfo,
    IpcServer,
    read_ipc_info,
    try_connect_ipc,
)


@pytest.fixture
def mock_node():
    node = MagicMock()
    node.identity.device_id = "test_device_id_12345"
    node.name = "TestPC"
    node.port = 47474
    node.devices.return_value = []
    return node


def test_ipc_info_serialization():
    info = IpcInfo(port=45678, token="abc123token", pid=9999)
    raw = info.to_json()
    loaded = IpcInfo.from_json(raw)

    assert loaded.port == 45678
    assert loaded.token == "abc123token"
    assert loaded.pid == 9999
    assert loaded.version == __version__
    assert loaded.proto == 1


@pytest.mark.asyncio
async def test_ipc_server_lifecycle_and_ping(tmp_path: Path, mock_node):
    server = IpcServer(tmp_path, mock_node)
    await server.start()

    try:
        assert server.port is not None
        assert server.port > 0

        info = read_ipc_info(tmp_path)
        assert info is not None
        assert info.port == server.port
        assert info.token == server._token

        client = IpcClient(info)
        await client.connect()
        try:
            resp = await client.ping()
            assert resp["status"] == "ok"
            assert resp["device_id"] == "test_device_id_12345"
            assert resp["name"] == "TestPC"
            assert resp["version"] == __version__
        finally:
            await client.close()
    finally:
        await server.close()

    assert not (tmp_path / IPC_INFO_FILE).exists()


@pytest.mark.asyncio
async def test_ipc_auth_failure_wrong_token(tmp_path: Path, mock_node):
    server = IpcServer(tmp_path, mock_node)
    await server.start()

    try:
        fake_info = IpcInfo(port=server.port, token="wrong_token_hex_999", pid=1111)
        client = IpcClient(fake_info)
        with pytest.raises(IpcAuthError):
            await client.connect()
        await client.close()
    finally:
        await server.close()


@pytest.mark.asyncio
async def test_ipc_list_devices(tmp_path: Path, mock_node):
    device_mock = MagicMock()
    device_mock.device_id = "peer_98765"
    device_mock.name = "Laptop_Peer"
    device_mock.online = True
    device_mock.paired = True
    device_mock.trusted = True
    device_mock.os = "windows"
    device_mock.addresses = ("192.168.1.100",)
    device_mock.port = 47474
    device_mock.last_address = ("192.168.1.100", 47474)

    mock_node.devices.return_value = [device_mock]

    server = IpcServer(tmp_path, mock_node)
    await server.start()

    try:
        client = await try_connect_ipc(tmp_path)
        assert client is not None
        try:
            res = await client.list_devices()
            assert res.get("status") == "ok"
            assert res.get("self", {}).get("name") == "TestPC"
            devs = res.get("devices", [])
            assert len(devs) == 1
            assert devs[0]["device_id"] == "peer_98765"
            assert devs[0]["name"] == "Laptop_Peer"
            assert devs[0]["online"] is True
            assert devs[0]["addresses"] == ["192.168.1.100"]
        finally:
            await client.close()
    finally:
        await server.close()


@pytest.mark.asyncio
async def test_try_connect_ipc_stale_file_cleanup(tmp_path: Path):
    # Ghi tệp ipc.json với port chết (không có listener)
    stale_info = IpcInfo(port=59999, token="dead_token", pid=99999)
    info_file = tmp_path / IPC_INFO_FILE
    info_file.write_text(stale_info.to_json(), encoding="utf-8")

    client = await try_connect_ipc(tmp_path)
    assert client is None
    # Tệp mồ côi phải tự động bị dọn dẹp
    assert not info_file.exists()


@pytest.mark.asyncio
async def test_ipc_server_close_does_not_hang_with_open_client(tmp_path: Path, mock_node):
    """Đóng IpcServer khi còn client đang mở kết nối không bị treo."""
    server = IpcServer(tmp_path, mock_node)
    await server.start()

    client = await try_connect_ipc(tmp_path)
    assert client is not None
    try:
        pong = await client.ping()
        assert pong["status"] == "ok"
        await asyncio.wait_for(server.close(), timeout=2.0)
        assert not (tmp_path / IPC_INFO_FILE).exists()
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_ipc_send_streams_real_transfer_progress_and_filters_direction(tmp_path: Path):
    from teleport.app.transfers import (
        Direction,
        TransferFinished,
        TransferInfo,
        TransferKey,
        TransferProgress,
        TransferResult,
        TransferStatus,
    )
    from teleport.core.messages import FileEntry

    listeners: list = []

    class _DummyTransfers:
        rate_limit: int | None = None

        def transfers(self):
            return []

        def add_event_listener(self, cb):
            listeners.append(cb)

        def remove_event_listener(self, cb):
            listeners.remove(cb)

        async def send(self, device_id, paths, **kwargs):
            return await fake_send(device_id, paths, **kwargs)

    node = MagicMock()
    node.identity.device_id = "11" * 16
    node.name = "SenderPC"
    node.port = 47474
    node.devices.return_value = []
    node.transfers = _DummyTransfers()

    peer_id = "22" * 16
    tid_send = "aa" * 16
    tid_recv = "bb" * 16
    send_key = TransferKey(peer_id, Direction.SEND, tid_send)
    recv_key = TransferKey(peer_id, Direction.RECEIVE, tid_recv)
    entry = FileEntry("demo.bin", 1000, 0)
    send_info = TransferInfo(
        key=send_key,
        status=TransferStatus.TRANSFERRING,
        files=(entry,),
        names=("demo.bin",),
        file_index=0,
        done_bytes=500,
        unsynced_bytes=0,
        total_bytes=1000,
    )
    recv_info = TransferInfo(
        key=recv_key,
        status=TransferStatus.TRANSFERRING,
        files=(entry,),
        names=("demo.bin",),
        file_index=0,
        done_bytes=1000,
        unsynced_bytes=0,
        total_bytes=1000,
    )

    async def fake_send(device_id, paths, **kwargs):
        assert kwargs.get("use_delta") is False

        async def _emit_later():
            await asyncio.sleep(0.02)
            # Lượt RECEIVE cùng peer không được kết thúc nhầm lệnh send
            for cb in list(listeners):
                cb(TransferFinished(recv_info, TransferResult.DONE, False, None, None, None))
                cb(
                    TransferProgress(
                        info=send_info,
                        bytes_per_second=12345.0,
                        eta=0.1,
                        shown_bytes=600,
                        idle_seconds=0.0,
                    )
                )
                cb(TransferFinished(send_info, TransferResult.DONE, False, None, None, None))

        bg_task = asyncio.create_task(_emit_later())
        bg_task.add_done_callback(lambda _t: None)
        return send_key

    sample = tmp_path / "demo.bin"
    sample.write_bytes(b"x" * 100)

    server = IpcServer(tmp_path, node)
    await server.start()
    events: list[dict] = []
    try:
        client = await try_connect_ipc(tmp_path)
        assert client is not None
        try:
            ok = await client.send(
                [sample],
                [peer_id],
                rate_limit=128 * 1024,
                on_event=events.append,
                use_delta=False,
                address=("192.168.1.9", 47474),
            )
            assert ok is True
        finally:
            await client.close()
    finally:
        await server.close()

    node.connect_hint.assert_called_once_with(peer_id, ["192.168.1.9"], 47474)
    assert node.transfers.rate_limit is None  # đã khôi phục sau khi kết thúc
    assert listeners == []  # đã gỡ sạch listener
    prog = [e for e in events if e.get("event") == "progress"]
    assert len(prog) == 1
    assert prog[0]["bytes_sent"] == 600
    assert prog[0]["total_bytes"] == 1000
    assert prog[0]["speed"] == 12345.0
    fin = [e for e in events if e.get("event") == "finished"]
    assert len(fin) == 1
    assert fin[0]["transfer_id"] == tid_send


@pytest.mark.asyncio
async def test_ipc_unpair_resolves_device_name_and_prefix(tmp_path: Path):
    from teleport.app.devices import DeviceView

    peer_id = "aa" * 16
    node = MagicMock()
    node.identity.device_id = "11" * 16
    node.name = "Host"
    node.port = 47474
    node.devices.return_value = [
        DeviceView(peer_id, "May-Khach", "windows", True, True, True, ("127.0.0.1",), 47474)
    ]

    async def fake_unpair(did: str):
        assert did == peer_id
        return type("TD", (), {"device_id": peer_id, "name": "May-Khach"})()

    node.unpair.side_effect = fake_unpair

    server = IpcServer(tmp_path, node)
    await server.start()
    try:
        client = await try_connect_ipc(tmp_path)
        assert client is not None
        try:
            res = await client.unpair("May-Khach")
            assert res["status"] == "ok"
            assert res["device_id"] == peer_id
            missing = await client.unpair("khong-ton-tai")
            assert missing["error"] == "device_not_found"
        finally:
            await client.close()
    finally:
        await server.close()
