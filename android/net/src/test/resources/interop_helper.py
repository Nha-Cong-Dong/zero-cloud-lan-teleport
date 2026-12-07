"""Script trợ giúp kiểm thử liên thông trực tiếp Python ↔ Kotlin cho G2."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from teleport.core.messages import PROTOCOL_VERSION, ChatText, ConnectionKind, Hello, PairRequest
from teleport.core.pairing import (
    Close,
    DeviceCert,
    InitiatorSession,
    MessageReceived,
    Outcome,
    ResponderSession,
    SavePeer,
    SendMessage,
    ShowCode,
    Start,
    UserDecision,
)
from teleport.net.connection import (
    ConnectError,
    Connection,
    ConnectionLostError,
    ControlChannel,
    Listener,
    open_control,
    open_pairing,
)
from teleport.trust.identity import (
    InvalidCertificate,
    load_or_create_identity,
    load_pairing_signer,
    peer_cert_from_pem,
    verify_pairing_proof,
)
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


async def _run_python_server(home_dir: Path) -> None:
    identity = load_or_create_identity(home_dir)
    store = TrustStore.load(home_dir)
    active_controls: set[Connection] = set()
    paired_done = asyncio.Event()
    loop = asyncio.get_running_loop()

    async def handle_conn(conn: Connection) -> None:
        if conn.kind is ConnectionKind.PAIRING:
            await _handle_server_pairing(conn, identity, store, listener, paired_done, loop)
            return
        if conn.kind is ConnectionKind.CONTROL:
            active_controls.add(conn)
            try:
                async def send_reply(msg: object) -> None:
                    if isinstance(msg, ChatText):
                        _emit({"event": "server_received_chat", "text": msg.text})
                        reply_id = "f" * 32
                        await conn.send(ChatText(msg_id=reply_id, text="Chào Kotlin từ Python"))

                tasks: set[asyncio.Task[None]] = set()

                def on_msg(msg: object) -> None:
                    if isinstance(msg, ChatText):
                        t = asyncio.create_task(send_reply(msg))
                        tasks.add(t)
                        t.add_done_callback(tasks.discard)

                reason = await ControlChannel(conn).run(on_msg)
                _emit({"event": "server_control_ended", "reason": reason.value})
            finally:
                active_controls.discard(conn)

    listener = Listener(
        identity=identity,
        hello=_hello(identity.device_id, "PythonServer"),
        trusted_certs=store.cert_pems(),
        is_trusted=store.is_trusted,
        on_connection=handle_conn,
    )
    port = await listener.start("127.0.0.1", 0)
    _emit(
        {
            "event": "ready",
            "port": port,
            "device_id": identity.device_id,
            "cert_pem": identity.cert_pem(),
        }
    )

    try:
        while True:
            line = await asyncio.to_thread(sys.stdin.readline)
            if not line:
                break
            cmd = line.strip()
            if cmd == "UNPAIR_ALL":
                for dev in list(store.devices()):
                    store.remove(dev.device_id)
                listener.update_trusted(store.cert_pems())
                for c in list(active_controls):
                    c.abort()
                _emit({"event": "unpaired"})
            elif cmd == "QUIT":
                break
    finally:
        await listener.close()


async def _handle_server_pairing(
    conn: Connection,
    identity: object,
    store: TrustStore,
    listener: Listener,
    paired_done: asyncio.Event,
    loop: asyncio.AbstractEventLoop,
) -> None:
    req = conn.opening
    assert isinstance(req, PairRequest)
    peer_device_cert: DeviceCert | None = None
    try:
        pc = peer_cert_from_pem(req.cert)
        peer_device_cert = DeviceCert(pc.device_id, pc.fingerprint, pc.pem)
    except InvalidCertificate:
        peer_device_cert = None

    def verify(payload: bytes, sig: bytes) -> bool:
        assert peer_device_cert is not None
        return verify_pairing_proof(peer_cert_from_pem(peer_device_cert.pem), payload, sig)

    session = ResponderSession(
        local=DeviceCert(identity.device_id, identity.fingerprint, identity.cert_pem()),  # type: ignore[attr-defined]
        peer=peer_device_cert,
        peer_hello=conn.peer.hello,
        nonce=os.urandom(32),
        verify_proof=verify,
    )
    await _drive_pairing_session(conn, session, store, "Responder", loop)
    listener.update_trusted(store.cert_pems())
    _emit({"event": "responder_trust_updated"})
    paired_done.set()


async def _run_python_client(home_dir: Path, port: int, server_name: str) -> None:
    identity = load_or_create_identity(home_dir)
    signer = load_pairing_signer(identity)
    store = TrustStore.load(home_dir)
    loop = asyncio.get_running_loop()

    pair_conn = await open_pairing(["127.0.0.1"], port, _hello(identity.device_id, "PythonClient"))
    assert pair_conn.peer.cert is not None
    server_cert = pair_conn.peer.cert
    session = InitiatorSession(
        local=DeviceCert(identity.device_id, identity.fingerprint, identity.cert_pem()),
        peer=DeviceCert(server_cert.device_id, server_cert.fingerprint, server_cert.pem),
        peer_hello=pair_conn.peer.hello,
        nonce=os.urandom(32),
        sign_proof=signer.sign,
    )
    await _drive_pairing_session(pair_conn, session, store, server_name, loop)
    # Chờ phía server đóng gọn kết nối ghép đôi (đã cập nhật danh sách tin cậy) trước khi mở control.
    try:
        while await pair_conn.receive() is not None:
            pass
    except ConnectionLostError:
        pass
    await pair_conn.close()

    ctrl = await open_control(
        ["127.0.0.1"],
        port,
        identity,
        _hello(identity.device_id, "PythonClient"),
        server_cert.pem,
    )
    chat_reply = asyncio.Event()
    await ctrl.send(ChatText(msg_id="d" * 32, text="Chào Kotlin từ Python client"))

    def on_msg(msg: object) -> None:
        if isinstance(msg, ChatText):
            _emit({"event": "client_received_chat", "text": msg.text})
            chat_reply.set()

    reason = await ControlChannel(ctrl).run(on_msg)
    _emit({"event": "client_control_ended", "reason": reason.value})

    await asyncio.sleep(0.1)
    try:
        retry = await open_control(
            ["127.0.0.1"],
            port,
            identity,
            _hello(identity.device_id, "PythonClient"),
            server_cert.pem,
        )
        await retry.close()
        _emit({"event": "reconnect_unexpected_success"})
    except ConnectError as exc:
        _emit({"event": "reconnect_blocked", "error": type(exc).__name__})


async def _drive_pairing_session(
    conn: Connection,
    session: InitiatorSession | ResponderSession,
    store: TrustStore,
    tag: str,
    loop: asyncio.AbstractEventLoop,
) -> None:
    done = False

    async def process(actions: list[object]) -> None:
        nonlocal done
        should_confirm = False
        for act in actions:
            if isinstance(act, SendMessage):
                await conn.send(act.message)
            elif isinstance(act, ShowCode):
                _emit({"event": "show_code", "role": tag, "code": act.code})
                should_confirm = True
            elif isinstance(act, SavePeer):
                store.add(peer_cert_from_pem(act.peer.pem), act.name)
                _emit({"event": "paired", "role": tag, "peer_id": act.peer.device_id})
            elif isinstance(act, Close):
                if act.outcome is not Outcome.PAIRED:
                    raise RuntimeError(f"ghép đôi thất bại: {act.outcome.value}")
                done = True
        if should_confirm:
            await process(session.handle(UserDecision(accepted=True), loop.time()))

    await process(session.handle(Start(), loop.time()))
    while not done:
        msg = await conn.receive()
        if msg is None:
            raise RuntimeError("EOF trong lúc ghép đôi")
        await process(session.handle(MessageReceived(message=msg), loop.time()))


def main() -> None:
    mode = sys.argv[1]
    home = Path(sys.argv[2])
    if mode == "server":
        asyncio.run(_run_python_server(home))
    elif mode == "client":
        port = int(sys.argv[3])
        asyncio.run(_run_python_client(home, port, "KotlinServer"))
    else:
        raise SystemExit(f"chế độ không hợp lệ: {mode}")


if __name__ == "__main__":
    main()
