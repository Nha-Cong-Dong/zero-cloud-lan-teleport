"""Kiểm thử cấu hình socket TCP, giới hạn bộ đệm DATA, ghi/đọc nhanh và gối đầu băm (Pha 1)."""

from __future__ import annotations

import asyncio
import hashlib
import socket

import pytest

from teleport.core.blocks import BLOCK_SIZE
from teleport.core.messages import PROTOCOL_VERSION, DataOpen, Hello
from teleport.core.ratelimit import CHUNK_SIZE, MAX_RECOMMENDED_BURST, recommended_burst
from teleport.net import connection
from teleport.net.connection import Listener, open_control, open_data
from teleport.net.connection_types import (
    DATA_READER_LIMIT,
    DATA_WRITE_HIGH,
    DATA_WRITE_LOW,
    LISTENER_READER_LIMIT,
)
from teleport.trust.identity import load_or_create_identity

pytestmark = [
    pytest.mark.usefixtures("no_leaks"),
    pytest.mark.filterwarnings("error::ResourceWarning"),
    pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning"),
]


def _hello(identity) -> Hello:
    return Hello(
        protocol=PROTOCOL_VERSION,
        device_id=identity.device_id,
        name="Node",
        app_version="1.12.0",
        os="windows",
    )


def test_recommended_burst_bounds():
    assert recommended_burst(CHUNK_SIZE) == CHUNK_SIZE
    assert recommended_burst(1_000_000) == CHUNK_SIZE
    assert recommended_burst(5_000_000) == 150_000
    assert recommended_burst(100_000_000) == MAX_RECOMMENDED_BURST


@pytest.mark.integration
async def test_tcp_nodelay_and_data_buffer_tuning_only_for_data(tmp_path):
    """TCP_NODELAY bật cho mọi kết nối TCP; chỉ DATA được nới giới hạn bộ đệm sau mTLS."""
    id_srv = load_or_create_identity(tmp_path / "srv")
    id_cli = load_or_create_identity(tmp_path / "cli")
    srv_hello = _hello(id_srv)
    cli_hello = _hello(id_cli)

    accepted: list[connection.Connection] = []
    ready = asyncio.Event()
    release = asyncio.Event()

    async def on_conn(conn: connection.Connection) -> None:
        accepted.append(conn)
        ready.set()
        await release.wait()

    listener = Listener(
        id_srv,
        srv_hello,
        [id_cli.cert_pem()],
        lambda fp: fp == id_cli.fingerprint,
        on_conn,
    )
    port = await listener.start("127.0.0.1", 0)
    try:
        # 1. Kết nối CONTROL: TCP_NODELAY bật, không nới write_buffer_limits lên DATA_WRITE_HIGH
        ctl = await open_control(["127.0.0.1"], port, id_cli, cli_hello, id_srv.cert_pem())
        await asyncio.wait_for(ready.wait(), 5)
        srv_ctl = accepted[-1]
        cli_sock = ctl._writer.get_extra_info("socket")
        srv_sock = srv_ctl._writer.get_extra_info("socket")
        assert cli_sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY) != 0
        assert srv_sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY) != 0
        assert ctl._writer.transport.get_write_buffer_limits() != (DATA_WRITE_LOW, DATA_WRITE_HIGH)
        assert srv_ctl._writer.transport.get_write_buffer_limits() != (DATA_WRITE_LOW, DATA_WRITE_HIGH)
        # Bảo mật: num_tickets vẫn luôn = 0 trên server context
        assert listener._ctx.num_tickets == 0
        release.set()
        await ctl.close()
        await asyncio.sleep(0.05)

        # 2. Kết nối DATA: TCP_NODELAY bật và nới giới hạn đọc/ghi cho cả hai phía
        ready.clear()
        release.clear()
        opening = DataOpen(transfer_id="a" * 32, file_index=0, resume_seq=1)
        data_cli = await open_data("127.0.0.1", port, id_cli, cli_hello, id_srv.cert_pem(), opening)
        await asyncio.wait_for(ready.wait(), 5)
        srv_data = accepted[-1]
        assert data_cli._writer.get_extra_info("socket").getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
        assert srv_data._writer.get_extra_info("socket").getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
        assert data_cli._reader._limit == DATA_READER_LIMIT
        assert srv_data._reader._limit == LISTENER_READER_LIMIT
        assert data_cli._writer.transport.get_write_buffer_limits() == (DATA_WRITE_LOW, DATA_WRITE_HIGH)
        assert srv_data._writer.transport.get_write_buffer_limits() == (DATA_WRITE_LOW, DATA_WRITE_HIGH)

        # Ghi khối 1 MiB qua nhánh nhanh `on_bytes` không copy thừa
        payload = bytes(range(256)) * (BLOCK_SIZE // 256)
        digest = hashlib.sha256(payload).digest()
        counted: list[int] = []
        recv_task = asyncio.create_task(srv_data.read_block(size=BLOCK_SIZE))
        await data_cli.write_block(0, digest, payload, on_bytes=counted.append)
        assert sum(counted) == BLOCK_SIZE
        assert len(counted) == 4  # 4 đoạn 256 KiB thay vì 16 đoạn 64 KiB
        got = await asyncio.wait_for(recv_task, 5)
        assert got is not None
        assert got[0].index == 0 and got[0].sha256 == digest and bytes(got[1]) == payload

        release.set()
        await data_cli.close()
    finally:
        release.set()
        await listener.close()


@pytest.mark.asyncio
async def test_control_channel_rtt_and_active_probe(tmp_path):
    """Pha 6: `ControlChannel` đo RTT, siết keepalive khi truyền file và phát hiện đứt câm."""
    from teleport.net.connection import CloseReason, ControlChannel

    id_srv = load_or_create_identity(tmp_path / "srv_rtt")
    id_cli = load_or_create_identity(tmp_path / "cli_rtt")
    srv_hello = Hello(PROTOCOL_VERSION, id_srv.device_id, "Server", "1.12.0", "windows")
    cli_hello = Hello(PROTOCOL_VERSION, id_cli.device_id, "Client", "1.12.0", "windows")

    srv_ready: asyncio.Future = asyncio.get_running_loop().create_future()
    release = asyncio.Event()

    async def on_conn(conn):
        if not srv_ready.done():
            srv_ready.set_result(conn)
        await release.wait()

    listener = Listener(
        id_srv,
        srv_hello,
        [id_cli.cert_pem()],
        lambda fp: fp == id_cli.fingerprint,
        on_conn,
    )
    port = await listener.start("127.0.0.1", 0)
    try:
        cli = await open_control(["127.0.0.1"], port, id_cli, cli_hello, id_srv.cert_pem())
        srv = await asyncio.wait_for(srv_ready, 5)
        ch_s = ControlChannel(srv, ping_interval=10.0, dead_after=30.0)
        ch_c = ControlChannel(cli, ping_interval=10.0, dead_after=30.0)
        is_active = True
        ch_c.set_active_mode(lambda: is_active)

        task_s = asyncio.create_task(ch_s.run(lambda _m: None))
        task_c = asyncio.create_task(ch_c.run(lambda _m: None))
        try:
            await asyncio.sleep(0.05)
            ch_c.probe_now(deadline_after=2.0)
            for _ in range(40):
                if ch_c.rtt_ms is not None:
                    break
                await asyncio.sleep(0.05)
            assert ch_c.rtt_ms is not None and ch_c.rtt_ms >= 0.0

            # Dừng phía server để giả lập đứt câm Wi-Fi, thăm dò hạn ngắn 0.35 s → kết thúc nhanh
            task_s.cancel()
            await asyncio.gather(task_s, return_exceptions=True)
            ch_c.probe_now(deadline_after=0.35)
            reason = await asyncio.wait_for(task_c, 3.0)
            assert reason in (
                CloseReason.KEEPALIVE,
                CloseReason.PEER_CLOSED,
                CloseReason.CONNECTION_LOST,
            )
        finally:
            task_s.cancel()
            task_c.cancel()
            await asyncio.gather(task_s, task_c, return_exceptions=True)
    finally:
        release.set()
        await listener.close()
