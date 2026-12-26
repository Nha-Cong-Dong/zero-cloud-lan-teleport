"""Script trợ giúp kiểm thử truyền tệp thực hai chiều Kotlin ↔ Python cho G3."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import uuid
from pathlib import Path

from teleport.app.node import Node
from teleport.app.node_types import DeviceConnected
from teleport.app.settings import Settings
from teleport.app.transfers_types import FileDone, TransferFinished, TransferStatusChanged, TransferUpdate
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, block_count, block_length
from teleport.core.merkle import MerkleStream
from teleport.core.messages import (
    PROTOCOL_VERSION,
    Accept,
    Complete,
    ConnectionKind,
    DataOpen,
    FileEntry,
    Hello,
    Offer,
    Resume,
    Verified,
)
from teleport.core.transfer import Direction, TransferKey, TransferStatus
from teleport.net.connection import Connection, ConnectionLostError, ControlChannel, Listener
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem
from teleport.trust.store import TrustStore


def _emit(payload: dict[str, object]) -> None:
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def _hello(device_id: str, name: str) -> Hello:
    return Hello(
        protocol=PROTOCOL_VERSION,
        device_id=device_id,
        name=name,
        app_version="1.9.0",
        os="linux",
        capabilities=["swarm-v1"],
    )


async def _run_server_receives(home_dir: Path, kt_pem: str, recv_out: Path) -> None:
    identity = load_or_create_identity(home_dir)
    store = TrustStore.load(home_dir)
    store.add(peer_cert_from_pem(kt_pem), "KotlinNode")
    state: dict[str, object] = {"tasks": set()}

    async def handle_conn(conn: Connection) -> None:
        if conn.kind is ConnectionKind.CONTROL:
            await ControlChannel(conn).run(lambda m: _on_recv_ctrl(conn, m, state, recv_out))
            return
        if conn.kind is ConnectionKind.DATA:
            await _read_incoming_blocks(conn, state)

    await _serve_until_quit(identity, store, handle_conn)


async def _run_server_sends(home_dir: Path, kt_pem: str, send_file: Path) -> None:
    identity = load_or_create_identity(home_dir)
    store = TrustStore.load(home_dir)
    store.add(peer_cert_from_pem(kt_pem), "KotlinNode")
    state: dict[str, object] = {"resume_ev": asyncio.Event(), "tasks": set()}

    async def handle_conn(conn: Connection) -> None:
        if conn.kind is ConnectionKind.CONTROL:
            state["ctrl_conn"] = conn
            _spawn(state, _offer_file_when_ready(conn, send_file, state))
            await ControlChannel(conn).run(lambda m: _on_send_ctrl(m, state))
            return
        if conn.kind is ConnectionKind.DATA:
            opening = conn.opening
            assert isinstance(opening, DataOpen)
            await _stream_outgoing_blocks(conn, opening, send_file, state)

    await _serve_until_quit(identity, store, handle_conn)


async def _serve_until_quit(
    identity: object,
    store: TrustStore,
    handle_conn: object,
) -> None:
    listener = Listener(
        identity=identity,  # type: ignore[arg-type]
        hello=_hello(identity.device_id, "PythonAppServer"),  # type: ignore[attr-defined]
        trusted_certs=store.cert_pems(),
        is_trusted=store.is_trusted,
        on_connection=handle_conn,  # type: ignore[arg-type]
    )
    port = await listener.start("127.0.0.1", 0)
    _emit(
        {
            "event": "ready",
            "port": port,
            "device_id": identity.device_id,  # type: ignore[attr-defined]
            "cert_pem": identity.cert_pem(),  # type: ignore[attr-defined]
        }
    )
    try:
        while True:
            line = await asyncio.to_thread(sys.stdin.readline)
            if not line or line.strip() == "QUIT":
                break
    finally:
        await listener.close()


def _on_recv_ctrl(
    conn: Connection,
    msg: object,
    state: dict[str, object],
    recv_out: Path,
) -> None:
    if isinstance(msg, Offer):
        entry = msg.files[0]
        count = block_count(entry.size)
        bf = Bitfield(count)
        state["recv_tid"] = msg.transfer_id
        state["recv_size"] = entry.size
        state["recv_buf"] = bytearray(entry.size)
        state["recv_bf"] = bf
        state["recv_leaves"] = [b""] * count
        _spawn(state, _send_accept_and_resume(conn, msg.transfer_id, bf))
    elif isinstance(msg, Complete) and msg.transfer_id == state.get("recv_tid"):
        _spawn(state, _verify_and_ack(conn, msg, state, recv_out))


def _spawn(state: dict[str, object], coro: object) -> None:
    tasks = state["tasks"]
    assert isinstance(tasks, set)
    task = asyncio.create_task(coro)  # type: ignore[arg-type]
    tasks.add(task)
    task.add_done_callback(tasks.discard)


async def _send_accept_and_resume(conn: Connection, tid: str, bf: Bitfield) -> None:
    await conn.send(Accept(transfer_id=tid))
    await conn.send(Resume(transfer_id=tid, file_index=0, seq=1, bitfield=bf.to_base64()))


async def _read_incoming_blocks(conn: Connection, state: dict[str, object]) -> None:
    file_size = state["recv_size"]
    buf = state["recv_buf"]
    bf = state["recv_bf"]
    leaves = state["recv_leaves"]
    assert (
        isinstance(file_size, int)
        and isinstance(buf, bytearray)
        and isinstance(bf, Bitfield)
        and isinstance(leaves, list)
    )
    while True:
        try:
            blk = await conn.read_block(size=file_size)
        except ConnectionLostError:
            if not bf.all_set():
                raise
            break
        if blk is None:
            break
        header, payload = blk
        if hashlib.sha256(payload).digest() != header.sha256:
            raise RuntimeError("Sai SHA-256 khối nhận từ Kotlin")
        offset = header.index * BLOCK_SIZE
        buf[offset : offset + header.length] = payload
        leaves[header.index] = header.sha256
        bf.set(header.index)
    ev = state.get("recv_data_ev")
    if isinstance(ev, asyncio.Event):
        ev.set()


async def _verify_and_ack(
    conn: Connection,
    msg: Complete,
    state: dict[str, object],
    recv_out: Path,
) -> None:
    bf = state["recv_bf"]
    assert isinstance(bf, Bitfield)
    if not bf.all_set():
        ev = asyncio.Event()
        state["recv_data_ev"] = ev
        await ev.wait()
    leaves = state["recv_leaves"]
    assert isinstance(leaves, list)
    stream = MerkleStream()
    for leaf in leaves:
        stream.feed(leaf)
    if stream.root().hex() != msg.merkle_root:
        raise RuntimeError(f"Lệch Merkle root: {stream.root().hex()} != {msg.merkle_root}")
    buf = state["recv_buf"]
    assert isinstance(buf, bytearray)
    recv_out.write_bytes(bytes(buf))
    await conn.send(Verified(transfer_id=msg.transfer_id, file_index=0))
    _emit({"event": "python_received_ok", "sha256": hashlib.sha256(bytes(buf)).hexdigest()})


def _on_send_ctrl(msg: object, state: dict[str, object]) -> None:
    if isinstance(msg, Resume) and msg.transfer_id == state.get("send_tid"):
        state["send_resume"] = msg
        ev = state["resume_ev"]
        assert isinstance(ev, asyncio.Event)
        ev.set()
    elif isinstance(msg, Verified) and msg.transfer_id == state.get("send_tid"):
        _emit({"event": "python_sent_verified", "transfer_id": msg.transfer_id})


async def _offer_file_when_ready(conn: Connection, send_file: Path, state: dict[str, object]) -> None:
    await asyncio.sleep(0.1)
    size = send_file.stat().st_size
    tid = uuid.uuid4().hex
    state["send_tid"] = tid
    await conn.send(
        Offer(
            transfer_id=tid,
            block_size=BLOCK_SIZE,
            files=[FileEntry(name=send_file.name, size=size, mtime=0, rel_path=send_file.name, is_dir=False)],
        )
    )


async def _stream_outgoing_blocks(
    conn: Connection,
    opening: DataOpen,
    send_file: Path,
    state: dict[str, object],
) -> None:
    ev = state["resume_ev"]
    assert isinstance(ev, asyncio.Event)
    if "send_resume" not in state:
        await ev.wait()
    resume = state["send_resume"]
    assert isinstance(resume, Resume)
    if resume.seq != opening.resume_seq:
        raise RuntimeError(f"Lệch resume_seq: {resume.seq} != {opening.resume_seq}")
    raw = send_file.read_bytes()
    n = block_count(len(raw))
    bf = Bitfield.from_base64(resume.bitfield, n)
    stream = MerkleStream()
    for i in range(n):
        start = i * BLOCK_SIZE
        chunk = raw[start : start + block_length(len(raw), i)]
        digest = hashlib.sha256(chunk).digest()
        stream.feed(digest)
        if i not in bf:
            await conn.write_block(i, digest, chunk)
    await conn.close()
    ctrl = state["ctrl_conn"]
    assert isinstance(ctrl, Connection)
    await ctrl.send(Complete(transfer_id=opening.transfer_id, file_index=0, merkle_root=stream.root().hex()))


async def _run_python_node(
    home_dir: Path,
    kt_pem: str,
    recv_dir: Path,
    rate_limit: int | None,
) -> None:
    load_or_create_identity(home_dir)
    store = TrustStore.load(home_dir)
    store.add(peer_cert_from_pem(kt_pem), "KotlinNode")
    Settings(create_subfolder=False).save(home_dir)
    recv_dir.mkdir(parents=True, exist_ok=True)
    saved_files: dict[str, dict[str, str]] = {}

    def on_event(ev: object) -> None:
        if isinstance(ev, DeviceConnected):
            _emit({"event": "peer_connected", "device_id": ev.device.device_id})

    def on_transfer(ev: TransferUpdate) -> None:
        if isinstance(ev, TransferStatusChanged):
            if ev.info.status is TransferStatus.PAUSED:
                _emit(
                    {
                        "event": "transfer_paused",
                        "transfer_id": ev.info.key.transfer_id,
                        "direction": ev.info.key.direction.value,
                    }
                )
        elif isinstance(ev, FileDone):
            if ev.path is not None:
                bucket = saved_files.setdefault(ev.key.transfer_id, {})
                bucket[ev.name] = str(ev.path)
        elif isinstance(ev, TransferFinished):
            _emit(
                {
                    "event": "transfer_finished",
                    "transfer_id": ev.info.key.transfer_id,
                    "direction": ev.info.key.direction.value,
                    "result": ev.result.value,
                    "files": saved_files.pop(ev.info.key.transfer_id, {}),
                }
            )

    node = Node(
        config_dir=home_dir,
        name="PythonRealNode",
        host="127.0.0.1",
        port=0,
        mdns=None,
        auto_connect=False,
        receive_dir=recv_dir,
        auto_accept=True,
        rate_limit=rate_limit,
        on_event=on_event,
        on_transfer_event=on_transfer,
    )
    await node.start()
    _emit(
        {
            "event": "ready",
            "port": node.port,
            "device_id": node.identity.device_id,
            "cert_pem": node.identity.cert_pem(),
        }
    )
    try:
        while True:
            line = await asyncio.to_thread(sys.stdin.readline)
            if not line:
                break
            cmd_text = line.strip()
            if cmd_text == "QUIT":
                break
            if not cmd_text.startswith("{"):
                continue
            cmd = json.loads(cmd_text)
            action = cmd.get("cmd")
            if action == "send":
                key = await node.transfers.send(cmd["device_id"], [Path(p) for p in cmd["paths"]])
                _emit({"event": "send_started", "transfer_id": key.transfer_id})
            elif action == "pause":
                key = TransferKey(cmd["transfer_id"], Direction(cmd["direction"]))
                _emit({"event": "pause_ack", "ok": node.transfers.pause_transfer(key)})
            elif action == "resume":
                key = TransferKey(cmd["transfer_id"], Direction(cmd["direction"]))
                _emit({"event": "resume_ack", "ok": node.transfers.resume_transfer(key)})
    finally:
        await node.close()


def main() -> None:
    mode = sys.argv[1]
    home = Path(sys.argv[2])
    kt_pem = Path(sys.argv[3]).read_text(encoding="utf-8")
    target = Path(sys.argv[4])
    if mode == "python_server_receives":
        asyncio.run(_run_server_receives(home, kt_pem, target))
    elif mode == "python_server_sends":
        asyncio.run(_run_server_sends(home, kt_pem, target))
    elif mode == "python_node":
        rate_limit = int(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[5] != "0" else None
        asyncio.run(_run_python_node(home, kt_pem, target, rate_limit))
    else:
        raise SystemExit(f"chế độ lạ: {mode}")


if __name__ == "__main__":
    main()
