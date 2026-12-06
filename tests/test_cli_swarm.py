"""Kiểm thử cờ CLI `--no-swarm` và điều phối `send_group` qua IPC daemon."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from teleport.app.ipc import IpcClient, IpcServer, read_ipc_info
from teleport.app.node import Node
from teleport.app.transfers import (
    TransferFinished,
    TransferInfo,
    TransferKey,
    TransferResult,
    TransferStatus,
)
from teleport.cli.parser import build_parser
from teleport.core.messages import FileEntry
from teleport.core.transfer import Direction


def test_cli_parser_has_no_swarm_flags() -> None:
    parser = build_parser()
    args_send = parser.parse_args(["send", "--to", "may-b,may-c", "--no-swarm", "data.iso"])
    assert args_send.no_swarm is True

    args_send_default = parser.parse_args(["send", "--to", "may-b", "data.iso"])
    assert args_send_default.no_swarm is False

    args_recv = parser.parse_args(["receive", "--no-swarm"])
    assert args_recv.no_swarm is True


@pytest.mark.asyncio
async def test_ipc_multi_target_routes_through_send_group(tmp_path: Path, monkeypatch) -> None:
    node = Node(tmp_path / "daemon", port=0, mdns=None)
    await node.start()
    try:
        recorded: list[tuple[list[str], bool]] = []
        target_b = "b" * 32
        target_c = "c" * 32
        src_file = tmp_path / "movie.mkv"
        src_file.write_bytes(b"payload")
        loop = asyncio.get_running_loop()

        async def fake_send_group(device_ids, paths, *, allow_dirs=False, use_swarm=True):
            ids = list(device_ids)
            recorded.append((ids, use_swarm))
            keys = [TransferKey(d, Direction.SEND, f"{idx:032x}") for idx, d in enumerate(ids)]

            def _emit_done() -> None:
                cb = node.transfers._on_event
                if cb is None:
                    return
                for key in keys:
                    info = TransferInfo(
                        key=key,
                        status=TransferStatus.TRANSFERRING,
                        files=(FileEntry("movie.mkv", 7, 1000),),
                        names=("movie.mkv",),
                        file_index=0,
                        done_bytes=7,
                        total_bytes=7,
                    )
                    cb(TransferFinished(info, TransferResult.DONE, False, None, None, None))

            loop.call_soon(_emit_done)
            return keys

        monkeypatch.setattr(node.transfers, "send_group", fake_send_group)
        single_mock = AsyncMock()
        monkeypatch.setattr(node.transfers, "send", single_mock)

        ipc = IpcServer(tmp_path / "daemon", node)
        await ipc.start()
        info = read_ipc_info(tmp_path / "daemon")
        assert info is not None
        try:
            client = IpcClient(info)
            await client.connect()
            try:
                ok1 = await client.send([src_file], [target_b, target_c], use_swarm=True)
                ok2 = await client.send([src_file], [target_b, target_c], use_swarm=False)
                assert ok1 is True
                assert ok2 is True
            finally:
                await client.close()
        finally:
            await ipc.close()
        assert recorded == [([target_b, target_c], True), ([target_b, target_c], False)]
        single_mock.assert_not_awaited()
    finally:
        await node.close()
