"""Kiểm thử Pha 3: Headless Daemon, IPC status và luồng ghép đôi không màn hình."""

from __future__ import annotations

import asyncio

from teleport.app.ipc import try_connect_ipc
from teleport.app.node import Node
from teleport.app.pairing import PairingFinished, PairingPrompt
from teleport.cli.parser import build_parser


def test_daemon_cli_parser_subcommands():
    parser = build_parser()
    for argv in (
        ["daemon", "run", "--auto-accept", "--allow-relay", "--log-format", "json"],
        ["daemon", "status", "--json"],
        ["daemon", "pair-open", "--timeout", "90", "--qr"],
        ["daemon", "pair-close"],
        ["daemon", "pair-list"],
        ["daemon", "pair-accept", "1"],
        ["daemon", "pair-reject", "1"],
    ):
        args = parser.parse_args(argv)
        assert callable(args.handler)


async def test_daemon_ipc_status_and_pairing_window(tmp_path):
    """Kiểm chứng IPC `daemon_status`, `pairing_open` / `pairing_close` và luồng ghép đôi qua IPC."""
    daemon_dir = tmp_path / "daemon"
    client_dir = tmp_path / "client"

    node_ref: list[Node] = []
    prompt_seen = asyncio.Event()

    def on_prompt(prompt: PairingPrompt) -> None:
        if node_ref and node_ref[0]._ipc is not None:
            node_ref[0]._ipc.record_pairing_prompt(prompt)
        prompt_seen.set()

    def on_finished(fin: PairingFinished) -> None:
        if node_ref and node_ref[0]._ipc is not None:
            node_ref[0]._ipc.clear_pairing_prompt(fin.session_id)

    daemon_node = Node(
        daemon_dir,
        name="Home-NAS",
        host="127.0.0.1",
        port=0,
        accept_pairing=False,
        on_pairing_prompt=on_prompt,
        on_pairing_finished=on_finished,
        auto_connect=False,
        enable_ipc=True,
        allow_relay=True,
    )
    node_ref.append(daemon_node)
    await daemon_node.start()
    try:
        ipc = await try_connect_ipc(daemon_dir)
        assert ipc is not None
        try:
            st = await ipc.daemon_status()
            assert st["status"] == "ok"
            assert st["name"] == "Home-NAS"
            assert st["allow_relay"] is True
            assert st["pairing_accepting"] is False

            opened = await ipc.pairing_open(timeout=30)
            assert opened["status"] == "ok"
            assert opened["port"] == daemon_node.port
            assert daemon_node.pairing.accepting is True

            # Khởi tạo một máy khách ghép đôi tới daemon qua địa chỉ loopback
            client_prompt = asyncio.Event()
            client_sid: list[int] = []

            def on_client_prompt(p: PairingPrompt) -> None:
                client_sid.append(p.session_id)
                client_prompt.set()

            client_node = Node(
                client_dir,
                name="Laptop",
                host="127.0.0.1",
                port=0,
                accept_pairing=False,
                on_pairing_prompt=on_client_prompt,
                auto_connect=False,
            )
            await client_node.start()
            try:
                assert daemon_node.port is not None
                pair_task = asyncio.create_task(
                    client_node.pairing.pair_with(["127.0.0.1"], daemon_node.port)
                )
                await asyncio.wait_for(asyncio.gather(prompt_seen.wait(), client_prompt.wait()), timeout=5.0)

                pending = await ipc.pairing_pending()
                assert pending["status"] == "ok"
                assert len(pending["sessions"]) == 1
                daemon_sid = pending["sessions"][0]["session_id"]

                # Chấp nhận cả hai phía (daemon qua IPC, client qua PairingService)
                client_node.pairing.decide(client_sid[0], True)
                decided = await ipc.pairing_decide(daemon_sid, True)
                assert decided["status"] == "ok"

                result = await asyncio.wait_for(pair_task, timeout=5.0)
                assert result.outcome.name == "PAIRED"
                assert any(d.name == "Laptop" for d in daemon_node.store.devices())
            finally:
                await client_node.close()

            closed = await ipc.pairing_close()
            assert closed["status"] == "ok"
            assert daemon_node.pairing.accepting is False
        finally:
            await ipc.close()
    finally:
        await daemon_node.close()
