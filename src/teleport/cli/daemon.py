"""Chế độ máy chủ không màn hình (`teleport daemon ...`).

Chạy `Node` nền lâu dài với `enable_ipc=True`, không đọc `stdin` (an toàn cho `systemd`
và container), xử lý gọn `SIGTERM`/`SIGINT`, và hỗ trợ ghép đôi qua IPC (mở cửa sổ ghép đôi
tạm thời, xem và xác nhận mã SAS từ xa qua SSH).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import signal
import sys
from pathlib import Path
from typing import Any

from teleport.app.ipc import IpcClientError, IpcProtocolError, try_connect_ipc
from teleport.app.node import ConfigDirError, Node, ReceiveDirChoice
from teleport.app.pairing import PairingFinished, PairingPrompt
from teleport.app.storage import PathTooLongError, UnsafeReceiveDirError
from teleport.cli.messages import _NODE_LOCKED_HINT, _config, _utc_now
from teleport.cli.runtime import _mdns_options
from teleport.core.links import format_host_port
from teleport.core.qr import encode_qr, render_ascii
from teleport.lock import NodeLockedError
from teleport.trust.identity import IdentityError
from teleport.trust.store import TrustStoreError


def _emit_daemon_log(log_format: str, event_name: str, **fields: Any) -> None:
    if log_format == "json":
        payload = {"time": _utc_now(), "event": event_name, **fields}
        print(json.dumps(payload, ensure_ascii=False), flush=True)
    else:
        detail = " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)
        print(f"[daemon] {event_name}" + (f" ({detail})" if detail else ""), flush=True)


def cmd_daemon_run(args: argparse.Namespace) -> int:
    """Chạy tiến trình dịch vụ không màn hình (`teleport daemon run`)."""
    log_format = getattr(args, "log_format", "plain")
    if getattr(args, "json", False):
        log_format = "json"
    try:
        config_dir = _config(args)
    except ConfigDirError as e:
        print(f"Lỗi thư mục cấu hình: {e}", file=sys.stderr, flush=True)
        return 1

    receive_arg = getattr(args, "dir", None)
    receive_dir: Path | ReceiveDirChoice = Path(receive_arg) if receive_arg else ReceiveDirChoice.SAVED
    auto_accept = bool(getattr(args, "auto_accept", False))
    allow_relay = bool(getattr(args, "allow_relay", False))

    async def _body() -> int:
        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
            sig = getattr(signal, sig_name, None)
            if sig is None:
                continue
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except (NotImplementedError, RuntimeError):
                with contextlib.suppress(ValueError, OSError):
                    signal.signal(sig, lambda *_a: loop.call_soon_threadsafe(stop_event.set))

        node_ref: list[Node] = []

        def on_pairing_prompt(prompt: PairingPrompt) -> None:
            if node_ref and node_ref[0]._ipc is not None:
                node_ref[0]._ipc.record_pairing_prompt(prompt)
            _emit_daemon_log(
                log_format,
                "pairing_prompt",
                session_id=prompt.session_id,
                peer=prompt.peer_name,
                sas=prompt.code,
            )

        def on_pairing_finished(finished: PairingFinished) -> None:
            if node_ref and node_ref[0]._ipc is not None:
                node_ref[0]._ipc.clear_pairing_prompt(finished.session_id)
            _emit_daemon_log(
                log_format,
                "pairing_finished",
                session_id=finished.session_id,
                outcome=finished.outcome.value,
            )

        node = Node(
            config_dir,
            name=args.name,
            port=args.port,
            host=args.host,
            accept_pairing=False,
            on_pairing_prompt=on_pairing_prompt,
            on_pairing_finished=on_pairing_finished,
            mdns=_mdns_options(args, advertise=True),
            auto_connect=True,
            receive_dir=receive_dir,
            auto_accept=auto_accept,
            enable_ipc=True,
            allow_relay=allow_relay,
            on_transfer_event=lambda ev: _emit_daemon_log(
                log_format,
                "transfer",
                kind=type(ev).__name__,
                transfer_id=(
                    ev.info.key.transfer_id
                    if hasattr(ev, "info") and hasattr(ev.info, "key")
                    else (ev.key.transfer_id if hasattr(ev, "key") else None)
                ),
            ),
        )
        node_ref.append(node)
        try:
            await node.start()
        except NodeLockedError:
            print(f"Lỗi: {_NODE_LOCKED_HINT}", file=sys.stderr, flush=True)
            return 1
        except (
            ConfigDirError,
            IdentityError,
            TrustStoreError,
            PathTooLongError,
            UnsafeReceiveDirError,
            OSError,
            ValueError,
        ) as e:
            print(f"Lỗi khởi động dịch vụ: {e}", file=sys.stderr, flush=True)
            return 1

        _emit_daemon_log(
            log_format,
            "started",
            device_id=node.identity.device_id,
            name=node.name,
            port=node.port,
            auto_accept=auto_accept,
            allow_relay=allow_relay,
        )
        try:
            await stop_event.wait()
        finally:
            _emit_daemon_log(log_format, "stopping")
            await node.close()
            _emit_daemon_log(log_format, "stopped")
        return 0

    try:
        return asyncio.run(_body())
    except KeyboardInterrupt:
        return 0


async def _with_ipc(args: argparse.Namespace, coro_fn: Any) -> int:
    try:
        config_dir = _config(args)
    except ConfigDirError as e:
        print(f"Lỗi thư mục cấu hình: {e}", file=sys.stderr, flush=True)
        return 1
    client = await try_connect_ipc(config_dir)
    if client is None:
        print(
            "Không tìm thấy dịch vụ ZCL Teleport đang chạy nền (hãy chạy `teleport daemon run`).",
            file=sys.stderr,
            flush=True,
        )
        return 1
    try:
        return int(await coro_fn(client))
    except TimeoutError:
        print("Quá thời gian chờ phản hồi từ dịch vụ nền.", file=sys.stderr, flush=True)
        return 1
    except (IpcClientError, IpcProtocolError) as e:
        print(f"Lỗi giao tiếp IPC: {e}", file=sys.stderr, flush=True)
        return 1
    finally:
        await client.close()


def cmd_daemon_status(args: argparse.Namespace) -> int:
    async def _run(client: Any) -> int:
        res = await client.daemon_status()
        if getattr(args, "json", False):
            print(json.dumps(res, ensure_ascii=False), flush=True)
            return 0
        port = res.get("port")
        addrs = res.get("addresses") or []
        formatted = ", ".join(format_host_port(a, port) for a in addrs if port) or f":{port}"
        print(f"ZCL Teleport Daemon v{res.get('version')} — đang chạy", flush=True)
        print(f"  Tên máy: {res.get('name')} ({str(res.get('device_id', ''))[:8]})", flush=True)
        print(f"  Lắng nghe: {formatted}", flush=True)
        print(
            f"  Thiết bị: {len(res.get('connected_peers') or [])} đang kết nối / "
            f"{res.get('trusted_count', 0)} đã ghép đôi",
            flush=True,
        )
        print(
            f"  Truyền tiếp (relay): {'bật' if res.get('allow_relay') else 'tắt'} | "
            f"Nhận ghép đôi: {'đang mở' if res.get('pairing_accepting') else 'đóng'}",
            flush=True,
        )
        print(
            f"  Watch Portal: {res.get('watch_portals_count', 0)} | "
            f"Đồng bộ 2 chiều: {res.get('sync_pairs_count', 0)}",
            flush=True,
        )
        return 0

    return asyncio.run(_with_ipc(args, _run))


def cmd_daemon_pair_open(args: argparse.Namespace) -> int:
    async def _run(client: Any) -> int:
        timeout = float(getattr(args, "timeout", 120.0))
        res = await client.pairing_open(timeout=timeout)
        if res.get("error"):
            print(
                f"Lỗi mở cửa sổ ghép đôi: {res.get('detail') or res.get('error')}",
                file=sys.stderr,
                flush=True,
            )
            return 1
        if getattr(args, "json", False):
            print(json.dumps(res, ensure_ascii=False), flush=True)
            return 0
        port = int(res.get("port") or 47474)
        addrs = res.get("addresses") or []
        print(
            f"Đã mở cửa sổ nhận ghép đôi trong {int(res.get('timeout', timeout))} giây (cổng {port}).",
            flush=True,
        )
        for addr in addrs:
            print(f"  Địa chỉ kết nối: {format_host_port(addr, port)}", flush=True)
        if getattr(args, "qr", False) and addrs:
            ep = format_host_port(addrs[0], port)
            qr = encode_qr(f"teleport://pair/{ep}", level="L")
            print(render_ascii(qr, border=2), flush=True)
        print(
            "Khi máy kia gửi yêu cầu, chạy `teleport daemon pair-list` và "
            "`teleport daemon pair-accept <session_id>` sau khi đối chiếu mã SAS.",
            flush=True,
        )
        return 0

    return asyncio.run(_with_ipc(args, _run))


def cmd_daemon_pair_close(args: argparse.Namespace) -> int:
    async def _run(client: Any) -> int:
        res = await client.pairing_close()
        if getattr(args, "json", False):
            print(json.dumps(res, ensure_ascii=False), flush=True)
        else:
            print("Đã đóng cửa sổ nhận ghép đôi.", flush=True)
        return 0

    return asyncio.run(_with_ipc(args, _run))


def cmd_daemon_pair_list(args: argparse.Namespace) -> int:
    async def _run(client: Any) -> int:
        res = await client.pairing_pending()
        if getattr(args, "json", False):
            print(json.dumps(res, ensure_ascii=False), flush=True)
            return 0
        sessions = res.get("sessions") or []
        if not sessions:
            print("Không có yêu cầu ghép đôi nào đang chờ.", flush=True)
            return 0
        for s in sessions:
            print(
                f'- Phiên {s["session_id"]} | Máy: "{s["peer_name"]}" '
                f"({str(s['peer_device_id'])[:8]}) | Mã xác nhận (SAS): {s['sas']}",
                flush=True,
            )
        return 0

    return asyncio.run(_with_ipc(args, _run))


def _cmd_daemon_pair_decide(args: argparse.Namespace, accept: bool) -> int:
    async def _run(client: Any) -> int:
        sid = int(args.session_id)
        res = await client.pairing_decide(sid, accept)
        if res.get("error"):
            print(f"Không tìm thấy phiên ghép đôi {sid}.", file=sys.stderr, flush=True)
            return 1
        if getattr(args, "json", False):
            print(json.dumps(res, ensure_ascii=False), flush=True)
        else:
            action = "chấp nhận" if accept else "từ chối"
            print(f"Đã {action} phiên ghép đôi {sid}.", flush=True)
        return 0

    return asyncio.run(_with_ipc(args, _run))


def cmd_daemon_pair_accept(args: argparse.Namespace) -> int:
    return _cmd_daemon_pair_decide(args, True)


def cmd_daemon_pair_reject(args: argparse.Namespace) -> int:
    return _cmd_daemon_pair_decide(args, False)
