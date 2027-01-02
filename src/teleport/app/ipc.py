"""Kênh giao tiếp liên tiến trình (IPC) cục bộ giữa CLI và Node Daemon.

Cho phép các lệnh dòng lệnh (như `teleport send`, `teleport list`, `teleport unpair`)
giao tiếp trực tiếp với tiến trình Node đang chạy nền (GUI hoặc daemon) mà không bị
xung đột khóa độc quyền `node.lock`.

Bảo mật cục bộ:
- Chỉ lắng nghe trên giao diện nội bộ `127.0.0.1` (IPv4 loopback).
- Cổng được cấp phát động ngẫu nhiên (port 0).
- Xác thực bằng mã thông báo bảo mật ngẫu nhiên 32-byte (auth token).
- Tệp `ipc.json` lưu trong thư mục cấu hình cá nhân của người dùng,
  được ghi nguyên tử và dọn dẹp sạch sẽ khi tiến trình kết thúc.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import re
import secrets
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from teleport import __version__
from teleport.atomic import write_atomic

if TYPE_CHECKING:
    from teleport.app.node import Node

log = logging.getLogger(__name__)

IPC_INFO_FILE = "ipc.json"
IPC_VERSION = 1
IPC_HANDSHAKE_TIMEOUT = 5.0
IPC_COMMAND_TIMEOUT = 10.0
IPC_TRANSFER_CANCEL_TIMEOUT = 65.0
IPC_CLOSE_TIMEOUT = 1.0
IPC_MAX_LINE_BYTES = 131_072  # 128 KiB trần cho một thông điệp JSON
IPC_MAX_CONCURRENT_CLIENTS = 32
IPC_IDLE_TIMEOUT = 300.0
_TRANSFER_QUERY_RE = re.compile(r"^[0-9a-f]{4,32}$")


async def _close_writer(writer: asyncio.StreamWriter, timeout: float = IPC_CLOSE_TIMEOUT) -> None:
    """Đóng StreamWriter có giới hạn thời gian; quá hạn thì abort transport."""
    with contextlib.suppress(Exception):
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), timeout=timeout)
        except TimeoutError:
            transport = getattr(writer, "transport", None)
            if transport is not None:
                transport.abort()


@dataclass(frozen=True, slots=True)
class IpcInfo:
    """Thông tin kết nối IPC được lưu trong thư mục cấu hình."""

    port: int
    token: str
    pid: int
    version: str = __version__
    proto: int = IPC_VERSION

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, data: str | bytes) -> IpcInfo:
        obj = json.loads(data)
        return cls(
            port=int(obj["port"]),
            token=str(obj["token"]),
            pid=int(obj["pid"]),
            version=str(obj.get("version", "")),
            proto=int(obj.get("proto", IPC_VERSION)),
        )


class IpcAuthError(Exception):
    """Mã xác thực IPC không hợp lệ hoặc bị từ chối."""


class IpcProtocolError(Exception):
    """Lỗi định dạng giao thức IPC hoặc thông điệp không hợp lệ."""


class IpcClientError(Exception):
    """Lỗi phía client IPC."""


class IpcServer:
    """Máy chủ IPC chạy trên tiến trình giữ node.lock để nhận lệnh từ CLI."""

    def __init__(self, config_dir: Path, node: Node) -> None:
        self._config_dir = Path(config_dir)
        self._node = node
        self._token = secrets.token_hex(32)
        self._server: asyncio.Server | None = None
        self._info_path = self._config_dir / IPC_INFO_FILE
        self._closing = False
        self._active_connections: set[asyncio.Task[None]] = set()
        self._active_writers: set[asyncio.StreamWriter] = set()
        self._rate_override_base: int | None = None
        self._rate_override_count: int = 0
        self._pending_pairings: dict[int, dict[str, Any]] = {}
        self._pairing_timer: asyncio.TimerHandle | None = None

    def record_pairing_prompt(self, prompt: Any) -> None:
        """Ghi nhận một phiên ghép đôi đang chờ xác nhận mã SAS qua IPC (cho headless daemon)."""
        self._pending_pairings[int(prompt.session_id)] = {
            "session_id": int(prompt.session_id),
            "peer_device_id": str(getattr(prompt, "peer_device_id", "")),
            "peer_name": str(getattr(prompt, "peer_name", "")),
            "sas": str(getattr(prompt, "code", "")),
            "incoming": bool(getattr(prompt, "incoming", True)),
        }

    def clear_pairing_prompt(self, session_id: int) -> None:
        """Xóa phiên ghép đôi đã kết thúc khỏi hàng đợi chờ xác nhận."""
        self._pending_pairings.pop(int(session_id), None)

    def _cancel_pairing_timer(self) -> None:
        timer, self._pairing_timer = self._pairing_timer, None
        if timer is not None:
            timer.cancel()

    def _close_pairing_window(self) -> None:
        self._pairing_timer = None
        if not self._closing and self._node._running:
            with contextlib.suppress(Exception):
                self._node.pairing.accepting = False

    @property
    def port(self) -> int | None:
        if self._server is None or not self._server.sockets:
            return None
        return self._server.sockets[0].getsockname()[1]

    async def start(self) -> None:
        """Khởi động máy chủ IPC loopback và ghi tệp thông tin kết nối."""
        if self._server is not None:
            return

        self._server = await asyncio.start_server(
            self._handle_client,
            host="127.0.0.1",
            port=0,
            limit=IPC_MAX_LINE_BYTES,
        )
        port = self.port
        assert port is not None, "Server socket must have a valid port"

        info = IpcInfo(
            port=port,
            token=self._token,
            pid=os.getpid(),
        )
        write_atomic(self._info_path, info.to_json().encode("utf-8"))
        log.debug("IPC server da lang nghe tai 127.0.0.1:%d (PID %d)", port, info.pid)

    async def close(self) -> None:
        """Đóng máy chủ IPC và dọn dẹp tệp cấu hình."""
        self._closing = True
        self._cancel_pairing_timer()
        self._pending_pairings.clear()
        server, self._server = self._server, None
        if server is not None:
            server.close()

        for writer in list(self._active_writers):
            with contextlib.suppress(Exception):
                writer.close()

        # Hủy các task đang phục vụ client
        tasks = list(self._active_connections)
        for task in tasks:
            task.cancel()
        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=IPC_CLOSE_TIMEOUT)
            for task in pending:
                task.cancel()
        for writer in list(self._active_writers):
            transport = getattr(writer, "transport", None)
            if transport is not None:
                with contextlib.suppress(Exception):
                    transport.abort()
        self._active_connections.clear()
        self._active_writers.clear()

        if server is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(server.wait_closed(), timeout=IPC_CLOSE_TIMEOUT)

        # Dọn dẹp tệp ipc.json
        try:
            if self._info_path.exists():
                self._info_path.unlink(missing_ok=True)
        except OSError as e:
            log.debug("Khong the xoa tep %s: %s", self._info_path, e)

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Xử lý một kết nối client từ tiến trình CLI."""
        if len(self._active_writers) >= IPC_MAX_CONCURRENT_CLIENTS:
            with contextlib.suppress(Exception):
                writer.close()
            return
        task = asyncio.current_task()
        if task is not None:
            self._active_connections.add(task)
            task.add_done_callback(self._active_connections.discard)
        self._active_writers.add(writer)

        try:
            # 1. Xác thực handshake
            line = await asyncio.wait_for(reader.readline(), timeout=IPC_HANDSHAKE_TIMEOUT)
            if not line or len(line) > IPC_MAX_LINE_BYTES:
                return

            try:
                auth_data = json.loads(line.decode("utf-8").strip())
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                log.debug("Tu choi ket noi IPC: du lieu auth khong hop le (%s)", type(exc).__name__)
                return

            auth_token = auth_data.get("auth") if isinstance(auth_data, dict) else None
            if not isinstance(auth_token, str) or not hmac.compare_digest(auth_token, self._token):
                log.warning("Tu choi ket noi IPC: sai auth token")
                return

            writer.write(json.dumps({"status": "ok", "msg": "authenticated"}).encode("utf-8") + b"\n")
            await asyncio.wait_for(writer.drain(), timeout=10.0)

            # 2. Vòng lặp nhận và xử lý lệnh
            while not self._closing:
                try:
                    line = await asyncio.wait_for(reader.readline(), timeout=IPC_IDLE_TIMEOUT)
                except TimeoutError:
                    break
                if not line:
                    break
                if len(line) > IPC_MAX_LINE_BYTES:
                    writer.write(json.dumps({"error": "message_too_large"}).encode("utf-8") + b"\n")
                    await asyncio.wait_for(writer.drain(), timeout=10.0)
                    break

                try:
                    cmd_obj = json.loads(line.decode("utf-8").strip())
                except Exception as e:
                    await self._write_json(writer, {"error": "invalid_json", "detail": str(e)})
                    break
                if not isinstance(cmd_obj, dict):
                    await self._write_json(
                        writer, {"error": "invalid_request", "detail": "request must be a JSON object"}
                    )
                    continue

                await self._dispatch_command(cmd_obj, writer)

        except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError):
            pass
        except Exception as e:
            log.debug("Loi xu ly ket noi IPC: %s", e, exc_info=True)
        finally:
            self._active_writers.discard(writer)
            await _close_writer(writer)

    async def _dispatch_command(self, cmd_obj: dict[str, Any], writer: asyncio.StreamWriter) -> None:
        """Điều phối và thực thi lệnh từ CLI."""
        cmd = cmd_obj.get("command")
        if cmd == "ping":
            resp = {
                "status": "ok",
                "device_id": self._node.identity.device_id,
                "name": self._node.name,
                "version": __version__,
                "pid": os.getpid(),
            }
            writer.write(json.dumps(resp).encode("utf-8") + b"\n")
            await asyncio.wait_for(writer.drain(), timeout=10.0)

        elif cmd == "list":
            self_port = self._node.port if isinstance(self._node.port, int) else 0
            self_data = {
                "device_id": str(self._node.identity.device_id),
                "name": str(self._node.name),
                "port": self_port,
            }
            devices_data = []
            for d in self._node.devices():
                devices_data.append(
                    {
                        "device_id": str(d.device_id),
                        "name": str(d.name),
                        "os": d.os,
                        "paired": bool(getattr(d, "paired", False) or getattr(d, "trusted", False)),
                        "online": bool(getattr(d, "online", False)),
                        "addresses": list(getattr(d, "addresses", ())),
                        "port": getattr(d, "port", None),
                    }
                )
            writer.write(
                json.dumps({"status": "ok", "self": self_data, "devices": devices_data}).encode("utf-8")
                + b"\n"
            )
            await asyncio.wait_for(writer.drain(), timeout=10.0)

        elif cmd == "unpair":
            from teleport.app.devices import AmbiguousDevice, DeviceNotFound, resolve_device

            target = cmd_obj.get("target")
            if not isinstance(target, str) or not target.strip():
                writer.write(json.dumps({"error": "missing_target"}).encode("utf-8") + b"\n")
                await asyncio.wait_for(writer.drain(), timeout=10.0)
                return

            paired_views = [d for d in self._node.devices() if getattr(d, "paired", False)]
            resolved_id = target.strip()
            if paired_views and not any(d.device_id == resolved_id for d in paired_views):
                try:
                    resolved = resolve_device(resolved_id, paired_views)
                    resolved_id = resolved.device_id
                except DeviceNotFound:
                    writer.write(
                        json.dumps(
                            {
                                "error": "device_not_found",
                                "target": target,
                                "known": [{"device_id": d.device_id, "name": d.name} for d in paired_views],
                            },
                            ensure_ascii=False,
                        ).encode("utf-8")
                        + b"\n"
                    )
                    await asyncio.wait_for(writer.drain(), timeout=10.0)
                    return
                except AmbiguousDevice as e:
                    writer.write(
                        json.dumps(
                            {
                                "error": "ambiguous_device",
                                "target": target,
                                "candidates": [
                                    {"device_id": c.device_id, "name": c.name} for c in e.candidates
                                ],
                            },
                            ensure_ascii=False,
                        ).encode("utf-8")
                        + b"\n"
                    )
                    await asyncio.wait_for(writer.drain(), timeout=10.0)
                    return

            try:
                removed = await self._node.unpair(resolved_id)
                writer.write(
                    json.dumps(
                        {"status": "ok", "device_id": removed.device_id, "name": removed.name},
                        ensure_ascii=False,
                    ).encode("utf-8")
                    + b"\n"
                )
            except KeyError:
                writer.write(
                    json.dumps({"error": "device_not_found", "target": target}, ensure_ascii=False).encode(
                        "utf-8"
                    )
                    + b"\n"
                )
            except Exception as e:
                err_payload = {"error": "unpair_failed", "detail": str(e)}
                writer.write(json.dumps(err_payload, ensure_ascii=False).encode("utf-8") + b"\n")
            await asyncio.wait_for(writer.drain(), timeout=10.0)

        elif cmd == "send":
            paths = [Path(p) for p in cmd_obj.get("paths", [])]
            target_ids = cmd_obj.get("targets", [])
            rate_limit = cmd_obj.get("rate_limit")
            use_swarm = bool(cmd_obj.get("use_swarm", True))
            raw_delta = cmd_obj.get("use_delta")
            use_delta = None if raw_delta is None else bool(raw_delta)
            raw_address = cmd_obj.get("address")
            address: tuple[str, int] | None = None
            if (
                isinstance(raw_address, list)
                and len(raw_address) == 2
                and isinstance(raw_address[0], str)
                and type(raw_address[1]) is int
            ):
                address = (raw_address[0], raw_address[1])

            if not paths or not target_ids:
                writer.write(json.dumps({"error": "invalid_send_args"}).encode("utf-8") + b"\n")
                await asyncio.wait_for(writer.drain(), timeout=10.0)
                return

            # Thực hiện gửi file qua Node và stream sự kiện về client
            await self._handle_send_request(
                paths,
                target_ids,
                rate_limit,
                use_swarm,
                writer,
                use_delta=use_delta,
                address=address,
            )

        elif cmd == "list_transfers":
            from teleport.app.transfers import Direction

            rd = self._node.transfers.receive_dir
            devices_by_id = {d.device_id: d.name for d in self._node.devices()}
            items = []
            for info in self._node.transfers.transfers():
                key = info.key
                item_promised = (
                    max(0, info.total_bytes - info.done_bytes - info.unsynced_bytes)
                    if key.direction is Direction.RECEIVE
                    else 0
                )
                items.append(
                    {
                        "direction": key.direction.value,
                        "device_id": key.device_id,
                        "device_name": devices_by_id.get(key.device_id, key.device_id[:8]),
                        "transfer_id": key.transfer_id,
                        "state": info.status.value,
                        "files_total": len(info.files),
                        "files_done": info.file_index,
                        "bytes_done": info.done_bytes,
                        "total_bytes": info.total_bytes,
                        "promised_bytes": item_promised,
                    }
                )
            resp = {
                "status": "ok",
                "promised_bytes": self._node.transfers.promised_bytes(),
                "receive_dir": str(rd) if rd is not None else "",
                "transfers": items,
            }
            writer.write(json.dumps(resp, ensure_ascii=False).encode("utf-8") + b"\n")
            await asyncio.wait_for(writer.drain(), timeout=10.0)

        elif cmd == "cancel_transfer":
            raw_cancel_all = cmd_obj.get("cancel_all", False)
            if type(raw_cancel_all) is not bool:
                writer.write(
                    json.dumps(
                        {"error": "invalid_target", "message": "cancel_all phải là kiểu bool."},
                        ensure_ascii=False,
                    ).encode("utf-8")
                    + b"\n"
                )
                await asyncio.wait_for(writer.drain(), timeout=10.0)
                return
            cancel_all = raw_cancel_all
            target = cmd_obj.get("target")
            if cancel_all and target is not None:
                writer.write(
                    json.dumps(
                        {
                            "error": "invalid_target",
                            "message": "Không được truyền đồng thời cancel_all và target.",
                        },
                        ensure_ascii=False,
                    ).encode("utf-8")
                    + b"\n"
                )
                await asyncio.wait_for(writer.drain(), timeout=10.0)
                return
            all_transfers = list(self._node.transfers.transfers())
            if cancel_all:
                targets = all_transfers
            else:
                if not isinstance(target, str):
                    writer.write(json.dumps({"error": "invalid_target"}).encode("utf-8") + b"\n")
                    await asyncio.wait_for(writer.drain(), timeout=10.0)
                    return
                query = target.strip().lower()
                if not _TRANSFER_QUERY_RE.fullmatch(query):
                    writer.write(json.dumps({"error": "invalid_target"}).encode("utf-8") + b"\n")
                    await asyncio.wait_for(writer.drain(), timeout=10.0)
                    return
                matches = [t for t in all_transfers if t.key.transfer_id.lower().startswith(query)]
                if not matches:
                    writer.write(
                        json.dumps({"error": "transfer_not_found", "target": target}).encode("utf-8") + b"\n"
                    )
                    await asyncio.wait_for(writer.drain(), timeout=10.0)
                    return
                if len(matches) > 1:
                    writer.write(
                        json.dumps(
                            {
                                "error": "ambiguous_transfer",
                                "target": target,
                                "matches": [m.key.transfer_id for m in matches],
                            }
                        ).encode("utf-8")
                        + b"\n"
                    )
                    await asyncio.wait_for(writer.drain(), timeout=10.0)
                    return
                targets = matches

            devices_by_id = {d.device_id: d.name for d in self._node.devices()}
            results = await asyncio.gather(
                *(self._node.transfers.cancel_transfer(info.key, wait_disk=True) for info in targets)
            )
            cancelled = [
                {
                    "direction": info.key.direction.value,
                    "device_id": info.key.device_id,
                    "device_name": devices_by_id.get(info.key.device_id, info.key.device_id[:8]),
                    "transfer_id": info.key.transfer_id,
                }
                for info, ok in zip(targets, results, strict=True)
                if ok
            ]
            writer.write(
                json.dumps({"status": "ok", "cancelled": cancelled}, ensure_ascii=False).encode("utf-8")
                + b"\n"
            )
            await asyncio.wait_for(writer.drain(), timeout=10.0)

        elif cmd in ("pause_transfer", "resume_transfer"):
            target = cmd_obj.get("target")
            if not isinstance(target, str) or not _TRANSFER_QUERY_RE.fullmatch(target.strip().lower()):
                await self._write_json(writer, {"error": "invalid_target"})
                return
            query = target.strip().lower()
            t_matches = [
                t for t in self._node.transfers.transfers() if t.key.transfer_id.lower().startswith(query)
            ]
            if not t_matches:
                await self._write_json(writer, {"error": "transfer_not_found", "target": target})
                return
            if len(t_matches) > 1:
                await self._write_json(
                    writer,
                    {
                        "error": "ambiguous_transfer",
                        "target": target,
                        "matches": [m.key.transfer_id for m in t_matches],
                    },
                )
                return
            info = t_matches[0]
            ok = (
                self._node.transfers.pause_transfer(info.key)
                if cmd == "pause_transfer"
                else self._node.transfers.resume_transfer(info.key)
            )
            await self._write_json(
                writer,
                {
                    "status": "ok",
                    "changed": bool(ok),
                    "transfer_id": info.key.transfer_id,
                    "device_id": info.key.device_id,
                    "direction": info.key.direction.value,
                },
            )

        elif cmd == "chat_send":
            from teleport.app.devices import AmbiguousDevice, DeviceNotFound, resolve_device

            target = cmd_obj.get("target")
            text = cmd_obj.get("text")
            if (
                not isinstance(target, str)
                or not target.strip()
                or not isinstance(text, str)
                or not text.strip()
            ):
                await self._write_json(writer, {"error": "invalid_args"})
                return
            paired_views = [d for d in self._node.devices() if getattr(d, "paired", False)]
            resolved_id = target.strip()
            if paired_views and not any(d.device_id == resolved_id for d in paired_views):
                try:
                    resolved_id = resolve_device(resolved_id, paired_views).device_id
                except DeviceNotFound:
                    await self._write_json(writer, {"error": "device_not_found", "target": target})
                    return
                except AmbiguousDevice as e:
                    cands = [{"device_id": c.device_id, "name": c.name} for c in e.candidates]
                    await self._write_json(
                        writer,
                        {"error": "ambiguous_device", "target": target, "candidates": cands},
                    )
                    return
            try:
                msg_id = await self._node.send_chat_text(resolved_id, text, queue_if_offline=True)
                delivery = (
                    "queued"
                    if any(
                        e.msg_id == msg_id and e.status == "queued"
                        for e in self._node.chat_history(resolved_id)
                    )
                    else "sent"
                )
                await self._write_json(
                    writer,
                    {"status": "ok", "device_id": resolved_id, "msg_id": msg_id, "delivery": delivery},
                )
            except Exception as e:
                await self._write_json(writer, {"error": "chat_send_failed", "detail": str(e)})

        elif cmd == "history_list":
            limit = cmd_obj.get("limit", 50)
            max_items = limit if isinstance(limit, int) and limit > 0 else 50
            entries = self._node.transfers.history()[:max_items]
            hist_items: list[dict[str, Any]] = [
                {
                    "transfer_id": e.transfer_id,
                    "device_id": e.device_id,
                    "device_name": e.device_name,
                    "direction": e.direction,
                    "result": e.result,
                    "total_bytes": e.total_bytes,
                    "file_count": e.file_count,
                    "files": list(e.names),
                    "finished_at": e.finished_at.isoformat(),
                }
                for e in entries
            ]
            await self._write_json(writer, {"status": "ok", "entries": hist_items})

        elif cmd == "history_clear":
            try:
                self._node.transfers.clear_history()
                with contextlib.suppress(Exception):
                    self._node.clear_chat_history()
                await self._write_json(writer, {"status": "ok"})
            except Exception as e:
                await self._write_json(writer, {"error": "history_clear_failed", "detail": str(e)})

        elif cmd == "clipboard_push":
            from teleport.app.devices import AmbiguousDevice, DeviceNotFound, resolve_device

            target = cmd_obj.get("target")
            if not isinstance(target, str) or not target.strip():
                await self._write_json(writer, {"error": "missing_target"})
                return
            clip = getattr(self._node, "clipboard", None)
            if clip is None:
                await self._write_json(writer, {"error": "clipboard_unavailable"})
                return
            paired_views = [d for d in self._node.devices() if getattr(d, "paired", False)]
            resolved_id = target.strip()
            if paired_views and not any(d.device_id == resolved_id for d in paired_views):
                try:
                    resolved_id = resolve_device(resolved_id, paired_views).device_id
                except DeviceNotFound:
                    await self._write_json(writer, {"error": "device_not_found", "target": target})
                    return
                except AmbiguousDevice as e:
                    cands = [{"device_id": c.device_id, "name": c.name} for c in e.candidates]
                    await self._write_json(
                        writer,
                        {"error": "ambiguous_device", "target": target, "candidates": cands},
                    )
                    return
            try:
                res = await clip.push_now(resolved_id)
                await self._write_json(
                    writer,
                    {"status": "ok", "device_id": resolved_id, "result": res.value},
                )
            except Exception as e:
                await self._write_json(writer, {"error": "clipboard_push_failed", "detail": str(e)})

        elif cmd == "routing_list":
            from teleport.core.routing import routing_rule_to_dict

            routing_items = [routing_rule_to_dict(r) for r in self._node.settings.routing_rules]
            await self._write_json(writer, {"status": "ok", "routing_rules": routing_items})

        elif cmd == "routing_add":
            from teleport.core.routing import MAX_ROUTING_RULES, routing_rule_from_dict, routing_rule_to_dict

            raw_rule = cmd_obj.get("rule")
            try:
                rule = routing_rule_from_dict(raw_rule)
                r_cur = self._node.settings.routing_rules
                if len(r_cur) >= MAX_ROUTING_RULES:
                    await self._write_json(writer, {"error": "limit_reached"})
                else:
                    self._node.set_routing_rules((*r_cur, rule))
                    await self._write_json(writer, {"status": "ok", "added": routing_rule_to_dict(rule)})
            except Exception as e:
                await self._write_json(writer, {"error": "invalid_rule", "detail": str(e)})

        elif cmd == "routing_remove":
            from teleport.core.routing import routing_rule_to_dict

            r_query = str(cmd_obj.get("rule_id", "")).strip()
            if not r_query:
                await self._write_json(writer, {"error": "invalid_rule_id"})
                return
            r_cur = self._node.settings.routing_rules
            r_matches = [r for r in r_cur if r.id == r_query] or [
                r for r in r_cur if r.id.startswith(r_query)
            ]
            if not r_matches:
                await self._write_json(writer, {"error": "not_found"})
            elif len(r_matches) > 1:
                await self._write_json(writer, {"error": "ambiguous"})
            else:
                r_removed = r_matches[0]
                self._node.set_routing_rules(tuple(r for r in r_cur if r is not r_removed))
                await self._write_json(writer, {"status": "ok", "removed": routing_rule_to_dict(r_removed)})

        elif cmd == "watch_list":
            from teleport.core.watch import watch_portal_to_dict

            watch_items = [watch_portal_to_dict(w) for w in self._node.settings.watch_portals]
            await self._write_json(
                writer,
                {
                    "status": "ok",
                    "watch_portals": watch_items,
                    "paused": bool(self._node.watch_portals_paused),
                },
            )

        elif cmd == "watch_add":
            from teleport.core.watch import MAX_WATCH_PORTALS, watch_portal_from_dict, watch_portal_to_dict

            raw_portal = cmd_obj.get("portal")
            try:
                portal = watch_portal_from_dict(raw_portal)
                w_cur = self._node.settings.watch_portals
                if len(w_cur) >= MAX_WATCH_PORTALS:
                    await self._write_json(writer, {"error": "limit_reached"})
                else:
                    self._node.set_watch_portals((*w_cur, portal))
                    await self._write_json(writer, {"status": "ok", "added": watch_portal_to_dict(portal)})
            except Exception as e:
                await self._write_json(writer, {"error": "invalid_portal", "detail": str(e)})

        elif cmd == "watch_remove":
            from teleport.core.watch import watch_portal_to_dict

            w_query = str(cmd_obj.get("portal_id", "")).strip()
            if not w_query:
                await self._write_json(writer, {"error": "invalid_portal_id"})
                return
            w_cur = self._node.settings.watch_portals
            w_matches = [w for w in w_cur if w.id == w_query] or [
                w for w in w_cur if w.id.startswith(w_query)
            ]
            if not w_matches:
                await self._write_json(writer, {"error": "not_found"})
            elif len(w_matches) > 1:
                await self._write_json(writer, {"error": "ambiguous"})
            else:
                w_removed = w_matches[0]
                self._node.set_watch_portals(tuple(w for w in w_cur if w is not w_removed))
                await self._write_json(
                    writer,
                    {"status": "ok", "removed": watch_portal_to_dict(w_removed)},
                )

        elif cmd == "daemon_status":
            from teleport import __version__ as _app_version
            from teleport.net.discovery import local_ipv4_addresses

            try:
                addrs = list(await asyncio.to_thread(local_ipv4_addresses))
            except Exception:
                addrs = []
            connected = sorted(self._node.connected_devices())
            trusted = self._node.store.devices()
            sync_pairs = getattr(self._node.settings, "sync_pairs", ())
            await self._write_json(
                writer,
                {
                    "status": "ok",
                    "version": _app_version,
                    "device_id": self._node.identity.device_id,
                    "name": self._node.name,
                    "port": self._node.port,
                    "addresses": addrs,
                    "connected_peers": connected,
                    "trusted_count": len(trusted),
                    "allow_relay": bool(getattr(self._node, "_allow_relay", False)),
                    "pairing_accepting": bool(self._node.pairing.accepting),
                    "pending_pairings": len(self._pending_pairings),
                    "watch_portals_count": len(self._node.settings.watch_portals),
                    "sync_pairs_count": len(sync_pairs),
                },
            )

        elif cmd == "pairing_open":
            from teleport.net.discovery import local_ipv4_addresses

            raw_timeout = cmd_obj.get("timeout", 120)
            if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, int | float):
                await self._write_json(writer, {"error": "invalid_timeout"})
            else:
                timeout_s = max(10.0, min(float(raw_timeout), 300.0))
                try:
                    self._node.pairing.accepting = True
                except Exception as e:
                    await self._write_json(writer, {"error": "pairing_unavailable", "detail": str(e)})
                else:
                    self._cancel_pairing_timer()
                    loop = asyncio.get_running_loop()
                    self._pairing_timer = loop.call_later(timeout_s, self._close_pairing_window)
                    try:
                        addrs = list(await asyncio.to_thread(local_ipv4_addresses))
                    except Exception:
                        addrs = []
                    await self._write_json(
                        writer,
                        {
                            "status": "ok",
                            "timeout": timeout_s,
                            "port": self._node.port,
                            "device_id": self._node.identity.device_id,
                            "name": self._node.name,
                            "addresses": addrs,
                        },
                    )

        elif cmd == "pairing_close":
            self._cancel_pairing_timer()
            with contextlib.suppress(Exception):
                self._node.pairing.accepting = False
            await self._write_json(writer, {"status": "ok"})

        elif cmd == "pairing_pending":
            await self._write_json(
                writer,
                {
                    "status": "ok",
                    "accepting": bool(self._node.pairing.accepting),
                    "sessions": list(self._pending_pairings.values()),
                },
            )

        elif cmd == "pairing_decide":
            raw_sid = cmd_obj.get("session_id")
            accept = cmd_obj.get("accept")
            if type(raw_sid) is not int or type(accept) is not bool:
                await self._write_json(writer, {"error": "invalid_params"})
            else:
                ok = self._node.pairing.decide(raw_sid, accept)
                self._pending_pairings.pop(raw_sid, None)
                if ok:
                    await self._write_json(
                        writer, {"status": "ok", "session_id": raw_sid, "accepted": accept}
                    )
                else:
                    await self._write_json(writer, {"error": "session_not_found"})

        elif cmd == "sync_list":
            pairs = self._node.settings.sync_pairs
            await self._write_json(
                writer,
                {"status": "ok", "sync_pairs": [p.to_dict() for p in pairs]},
            )

        elif cmd == "sync_add":
            from teleport.core.sync import MAX_SYNC_PAIRS, SyncPairRule

            raw_pair = cmd_obj.get("pair")
            if not isinstance(raw_pair, dict):
                await self._write_json(writer, {"error": "invalid_pair"})
            else:
                try:
                    pair = SyncPairRule.from_dict(raw_pair)
                    s_cur = self._node.settings.sync_pairs
                    if len(s_cur) >= MAX_SYNC_PAIRS:
                        await self._write_json(writer, {"error": "limit_reached"})
                    else:
                        self._node.set_sync_pairs((*s_cur, pair))
                        await self._write_json(writer, {"status": "ok", "added": pair.to_dict()})
                except Exception as e:
                    await self._write_json(writer, {"error": "invalid_pair", "detail": str(e)})

        elif cmd == "sync_remove":
            s_query = str(cmd_obj.get("rule_id", "")).strip()
            if not s_query:
                await self._write_json(writer, {"error": "invalid_rule_id"})
                return
            s_cur = self._node.settings.sync_pairs
            s_matches = [s for s in s_cur if s.id == s_query] or [
                s for s in s_cur if s.id.startswith(s_query)
            ]
            if not s_matches:
                await self._write_json(writer, {"error": "not_found"})
            elif len(s_matches) > 1:
                await self._write_json(writer, {"error": "ambiguous"})
            else:
                s_removed = s_matches[0]
                self._node.set_sync_pairs(tuple(s for s in s_cur if s is not s_removed))
                await self._write_json(writer, {"status": "ok", "removed": s_removed.to_dict()})

        elif cmd == "sync_trigger":
            rid = str(cmd_obj.get("rule_id", "")).strip()
            if rid:
                summary = await self._node.trigger_sync(rid)
                await self._write_json(
                    writer,
                    {
                        "status": "ok",
                        "results": [
                            {
                                "rule_id": summary.rule_id,
                                "pushed": summary.pushed,
                                "pulled": summary.pulled,
                                "conflicts": summary.conflicts,
                                "deleted_local": summary.deleted_local,
                                "deleted_remote": summary.deleted_remote,
                                "error": summary.error,
                            }
                        ],
                    },
                )
            else:
                sync_results: list[dict[str, Any]] = []
                for p in self._node.settings.sync_pairs:
                    if p.enabled:
                        s = await self._node.trigger_sync(p.id)
                        sync_results.append(
                            {
                                "rule_id": s.rule_id,
                                "pushed": s.pushed,
                                "pulled": s.pulled,
                                "conflicts": s.conflicts,
                                "deleted_local": s.deleted_local,
                                "deleted_remote": s.deleted_remote,
                                "error": s.error,
                            }
                        )
                await self._write_json(writer, {"status": "ok", "results": sync_results})

        else:
            await self._write_json(writer, {"error": "unknown_command", "command": cmd})

    @staticmethod
    async def _write_json(writer: asyncio.StreamWriter, payload: dict[str, Any]) -> None:
        writer.write(json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n")
        await asyncio.wait_for(writer.drain(), timeout=10.0)

    async def _handle_send_request(
        self,
        paths: list[Path],
        target_ids: list[str],
        rate_limit: int | None,
        use_swarm: bool,
        writer: asyncio.StreamWriter,
        *,
        use_delta: bool | None = None,
        address: tuple[str, int] | None = None,
    ) -> None:
        """Bắt đầu truyền file qua TransferManager của Node và stream tiến độ tới CLI."""
        from teleport.app.transfers import (
            DataUnreachable,
            Direction,
            FileDone,
            OfferReceived,
            TransferFinished,
            TransferProgress,
            TransferResult,
            TransferResumed,
            TransferStatusChanged,
            TransferUpdate,
        )

        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=128)
        done_targets: set[str] = set()
        target_set = set(target_ids)
        existing_send_keys: set[tuple[str, str]] = set()
        with contextlib.suppress(Exception):
            for info in self._node.transfers.transfers():
                if info.key.direction is Direction.SEND and info.key.device_id in target_set:
                    existing_send_keys.add((info.key.device_id, info.key.transfer_id))
        tracked_keys: set[tuple[str, str]] = set()
        keys_locked = False

        def on_transfer_event(update: TransferUpdate) -> None:
            if isinstance(update, DataUnreachable):
                if update.device_id in target_set:
                    with contextlib.suppress(asyncio.QueueFull):
                        queue.put_nowait({"event": "unreachable", "device_id": update.device_id})
                return

            if isinstance(update, OfferReceived | FileDone):
                key = update.key
            elif isinstance(
                update,
                TransferStatusChanged | TransferProgress | TransferFinished | TransferResumed,
            ):
                key = update.info.key
            else:
                return

            if key.direction is not Direction.SEND or key.device_id not in target_set:
                return
            pair = (key.device_id, key.transfer_id)
            if keys_locked:
                if pair not in tracked_keys:
                    return
            elif pair in existing_send_keys:
                return

            if isinstance(update, TransferFinished):
                ev_name = "finished"
            elif isinstance(update, TransferProgress):
                ev_name = "progress"
            elif isinstance(update, FileDone):
                ev_name = "file_done"
            elif isinstance(update, OfferReceived):
                ev_name = "offer"
            else:
                ev_name = "status"

            data: dict[str, Any] = {
                "event": ev_name,
                "device_id": key.device_id,
                "transfer_id": key.transfer_id,
            }
            if isinstance(update, TransferProgress):
                data["bytes_sent"] = update.shown_bytes
                data["total_bytes"] = update.info.total_bytes
                data["speed"] = update.bytes_per_second
                data["file_index"] = update.info.file_index
            elif hasattr(update, "bytes_sent"):
                data["bytes_sent"] = getattr(update, "bytes_sent", 0)
                data["total_bytes"] = getattr(update, "total_bytes", 0)
                data["speed"] = getattr(update, "speed", 0.0)
                data["file_index"] = getattr(update, "file_index", 0)
            if isinstance(update, TransferFinished):
                res = update.result
                data["result"] = res.value if isinstance(res, TransferResult) else str(res)
                data["success"] = res is TransferResult.DONE
                data["reason"] = update.reason
                data["by_peer"] = update.by_peer

            if ev_name == "finished":
                # Không bao giờ nuốt sự kiện kết thúc `finished` khi hàng đầy: xả bớt `progress` cũ.
                while queue.full():
                    try:
                        dropped = queue.get_nowait()
                        if dropped.get("event") == "finished":
                            queue.put_nowait(dropped)
                            break
                    except asyncio.QueueEmpty:
                        break
                with contextlib.suppress(asyncio.QueueFull):
                    queue.put_nowait(data)
            else:
                with contextlib.suppress(asyncio.QueueFull):
                    queue.put_nowait(data)

        # Đăng ký listener độc lập trên TransferManager thật (không ghi đè giữa nhiều phiên IPC)
        from teleport.app.transfers import TransferManager

        transfers_mgr = self._node.transfers
        has_listener_api = isinstance(transfers_mgr, TransferManager) or (
            hasattr(transfers_mgr, "add_event_listener")
            and getattr(type(transfers_mgr), "add_event_listener", None) is not None
            and not hasattr(transfers_mgr, "assert_called")
        )
        original_callback = None
        if has_listener_api:
            transfers_mgr.add_event_listener(on_transfer_event)
        else:
            original_callback = transfers_mgr._on_event

            def wrapped_callback(update: TransferUpdate) -> None:
                if original_callback is not None:
                    with contextlib.suppress(Exception):
                        original_callback(update)
                on_transfer_event(update)

            transfers_mgr._on_event = wrapped_callback

        applied_rate = False
        if rate_limit is not None:
            try:
                if self._rate_override_count == 0:
                    self._rate_override_base = transfers_mgr.rate_limit
                transfers_mgr.rate_limit = rate_limit
                self._rate_override_count += 1
                applied_rate = True
            except Exception as e:
                log.debug("không áp dụng được rate_limit qua IPC: %s", type(e).__name__)

        try:
            if address is not None and len(target_ids) == 1:
                with contextlib.suppress(Exception):
                    self._node.connect_hint(target_ids[0], [address[0]], address[1])

            if len(target_ids) >= 2:
                try:
                    send_kwargs: dict[str, Any] = {"allow_dirs": True, "use_swarm": use_swarm}
                    if use_delta is not None:
                        send_kwargs["use_delta"] = use_delta
                    keys = await transfers_mgr.send_group(target_ids, paths, **send_kwargs)
                    if isinstance(keys, list | tuple):
                        for k in keys:
                            if hasattr(k, "device_id") and hasattr(k, "transfer_id"):
                                tracked_keys.add((k.device_id, k.transfer_id))
                    keys_locked = bool(tracked_keys)
                    for tid in target_ids:
                        writer.write(
                            json.dumps({"event": "started", "device_id": tid}).encode("utf-8") + b"\n"
                        )
                    await asyncio.wait_for(writer.drain(), timeout=10.0)
                except Exception as e:
                    for tid in target_ids:
                        writer.write(
                            json.dumps(
                                {"event": "failed_to_start", "device_id": tid, "error": str(e)}
                            ).encode("utf-8")
                            + b"\n"
                        )
                        done_targets.add(tid)
                    await asyncio.wait_for(writer.drain(), timeout=10.0)
            else:
                for tid in target_ids:
                    try:
                        send_kwargs = {"allow_dirs": True}
                        if use_delta is not None:
                            send_kwargs["use_delta"] = use_delta
                        k = await transfers_mgr.send(tid, paths, **send_kwargs)
                        if hasattr(k, "device_id") and hasattr(k, "transfer_id"):
                            tracked_keys.add((k.device_id, k.transfer_id))
                        keys_locked = bool(tracked_keys)
                        writer.write(
                            json.dumps({"event": "started", "device_id": tid}).encode("utf-8") + b"\n"
                        )
                        await asyncio.wait_for(writer.drain(), timeout=10.0)
                    except Exception as e:
                        writer.write(
                            json.dumps(
                                {"event": "failed_to_start", "device_id": tid, "error": str(e)}
                            ).encode("utf-8")
                            + b"\n"
                        )
                        await asyncio.wait_for(writer.drain(), timeout=10.0)
                        done_targets.add(tid)

            # Stream các sự kiện cho tới khi tất cả các target hoàn thành
            while len(done_targets) < len(target_ids):
                item = await queue.get()
                if keys_locked and "transfer_id" in item:
                    pair = (item.get("device_id", ""), item.get("transfer_id", ""))
                    if pair not in tracked_keys:
                        continue
                writer.write(json.dumps(item).encode("utf-8") + b"\n")
                await asyncio.wait_for(writer.drain(), timeout=10.0)

                if item.get("event") in ("finished", "settled", "rejected", "cancelled"):
                    done_targets.add(item["device_id"])

            writer.write(json.dumps({"event": "all_done", "status": "ok"}).encode("utf-8") + b"\n")
            await asyncio.wait_for(writer.drain(), timeout=10.0)

        except Exception as e:
            writer.write(json.dumps({"event": "error", "message": str(e)}).encode("utf-8") + b"\n")
            await asyncio.wait_for(writer.drain(), timeout=10.0)
        finally:
            if has_listener_api:
                transfers_mgr.remove_event_listener(on_transfer_event)
            else:
                transfers_mgr._on_event = original_callback
            if applied_rate:
                self._rate_override_count = max(0, self._rate_override_count - 1)
                if self._rate_override_count == 0:
                    with contextlib.suppress(Exception):
                        transfers_mgr.rate_limit = self._rate_override_base
                    self._rate_override_base = None


class IpcClient:
    """Client kết nối tới IpcServer của Node daemon từ tiến trình CLI."""

    def __init__(self, info: IpcInfo) -> None:
        self._info = info
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None

    async def connect(self) -> None:
        """Kết nối tới máy chủ IPC và thực hiện xác thực handshake."""
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", self._info.port, limit=IPC_MAX_LINE_BYTES),
            timeout=IPC_HANDSHAKE_TIMEOUT,
        )
        self._reader = reader
        self._writer = writer

        # Gửi handshake
        auth_msg = json.dumps({"auth": self._info.token}).encode("utf-8") + b"\n"
        writer.write(auth_msg)
        await asyncio.wait_for(writer.drain(), timeout=10.0)

        # Đọc xác nhận
        resp_line = await asyncio.wait_for(reader.readline(), timeout=IPC_HANDSHAKE_TIMEOUT)
        if not resp_line:
            raise IpcAuthError("Server ngat ket noi trong luc handshake")

        resp = json.loads(resp_line.decode("utf-8").strip())
        if resp.get("status") != "ok":
            raise IpcAuthError(f"Handshake that bai: {resp}")

    async def close(self) -> None:
        """Đóng kết nối client."""
        if self._writer is not None:
            await _close_writer(self._writer)
            self._writer = None
            self._reader = None

    async def ping(self) -> dict[str, Any]:
        """Gửi lệnh ping kiểm tra tình trạng daemon."""
        return await self._call({"command": "ping"})

    async def list_devices(self) -> dict[str, Any]:
        """Lấy danh sách thiết bị và thông tin node đang có trong daemon."""
        return await self._call({"command": "list"})

    async def unpair(self, target: str) -> dict[str, Any]:
        """Yêu cầu daemon hủy ghép đôi thiết bị."""
        return await self._call({"command": "unpair", "target": target})

    async def list_transfers(self) -> dict[str, Any]:
        """Lấy danh sách lượt truyền đang mở và tổng dung lượng đã hứa nhận từ daemon."""
        return await self._call({"command": "list_transfers"})

    async def cancel_transfer(self, target: str | None = None, *, cancel_all: bool = False) -> dict[str, Any]:
        """Yêu cầu daemon hủy một hoặc toàn bộ lượt truyền đang mở."""
        return await self._call(
            {"command": "cancel_transfer", "target": target, "cancel_all": cancel_all},
            timeout=IPC_TRANSFER_CANCEL_TIMEOUT,
        )

    async def pause_transfer(self, target: str) -> dict[str, Any]:
        """Tạm dừng một lượt truyền đang chạy qua daemon."""
        return await self._call({"command": "pause_transfer", "target": target})

    async def resume_transfer(self, target: str) -> dict[str, Any]:
        """Tiếp tục một lượt truyền đang tạm dừng qua daemon."""
        return await self._call({"command": "resume_transfer", "target": target})

    async def chat_send(self, target: str, text: str) -> dict[str, Any]:
        """Gửi tin nhắn văn bản tới thiết bị đã ghép đôi qua daemon (tự xếp hàng nếu ngoại tuyến)."""
        return await self._call({"command": "chat_send", "target": target, "text": text})

    async def history_list(self, limit: int = 50) -> dict[str, Any]:
        """Đọc danh sách lịch sử truyền gần nhất từ daemon."""
        return await self._call({"command": "history_list", "limit": int(limit)})

    async def history_clear(self) -> dict[str, Any]:
        """Xóa sạch lịch sử truyền và tin nhắn qua daemon."""
        return await self._call({"command": "history_clear"})

    async def clipboard_push(self, target: str) -> dict[str, Any]:
        """Đẩy ngay nội dung clipboard hiện tại sang thiết bị đích qua daemon."""
        return await self._call({"command": "clipboard_push", "target": target})

    async def routing_list(self) -> dict[str, Any]:
        return await self._call({"command": "routing_list"})

    async def routing_add(self, rule: dict[str, object]) -> dict[str, Any]:
        return await self._call({"command": "routing_add", "rule": rule})

    async def routing_remove(self, rule_id: str) -> dict[str, Any]:
        return await self._call({"command": "routing_remove", "rule_id": rule_id})

    async def watch_list(self) -> dict[str, Any]:
        return await self._call({"command": "watch_list"})

    async def watch_add(self, portal: dict[str, object]) -> dict[str, Any]:
        return await self._call({"command": "watch_add", "portal": portal})

    async def watch_remove(self, portal_id: str) -> dict[str, Any]:
        return await self._call({"command": "watch_remove", "portal_id": portal_id})

    async def daemon_status(self) -> dict[str, Any]:
        return await self._call({"command": "daemon_status"})

    async def pairing_open(self, timeout: float = 120.0) -> dict[str, Any]:
        return await self._call({"command": "pairing_open", "timeout": timeout})

    async def pairing_close(self) -> dict[str, Any]:
        return await self._call({"command": "pairing_close"})

    async def pairing_pending(self) -> dict[str, Any]:
        return await self._call({"command": "pairing_pending"})

    async def pairing_decide(self, session_id: int, accept: bool) -> dict[str, Any]:
        return await self._call({"command": "pairing_decide", "session_id": session_id, "accept": accept})

    async def sync_list(self) -> dict[str, Any]:
        return await self._call({"command": "sync_list"})

    async def sync_add(self, pair: dict[str, object]) -> dict[str, Any]:
        return await self._call({"command": "sync_add", "pair": pair})

    async def sync_remove(self, rule_id: str) -> dict[str, Any]:
        return await self._call({"command": "sync_remove", "rule_id": rule_id})

    async def sync_trigger(self, rule_id: str = "", *, timeout: float = 60.0) -> dict[str, Any]:
        return await self._call({"command": "sync_trigger", "rule_id": rule_id}, timeout=timeout)

    async def send(
        self,
        paths: Sequence[Path | str],
        targets: list[str],
        rate_limit: int | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        *,
        use_swarm: bool = True,
        use_delta: bool | None = None,
        address: tuple[str, int] | None = None,
    ) -> bool:
        """Gửi yêu cầu truyền file qua daemon và stream sự kiện."""
        if self._reader is None or self._writer is None:
            raise IpcClientError("Client chua duoc ket noi")

        cmd: dict[str, Any] = {
            "command": "send",
            "paths": [str(Path(p).resolve()) for p in paths],
            "targets": targets,
            "rate_limit": rate_limit,
            "use_swarm": use_swarm,
        }
        if use_delta is not None:
            cmd["use_delta"] = bool(use_delta)
        if address is not None:
            cmd["address"] = [address[0], address[1]]
        self._writer.write(json.dumps(cmd).encode("utf-8") + b"\n")
        await asyncio.wait_for(self._writer.drain(), timeout=10.0)

        success = True
        saw_all_done = False
        while True:
            line = await self._reader.readline()
            if not line:
                break
            ev = json.loads(line.decode("utf-8").strip())
            if on_event is not None:
                on_event(ev)

            if ev.get("event") == "all_done":
                saw_all_done = True
                break
            if ev.get("event") in ("failed_to_start", "error"):
                success = False

        return success and saw_all_done

    async def _call(self, msg: dict[str, Any], *, timeout: float = IPC_COMMAND_TIMEOUT) -> dict[str, Any]:
        """Gửi một lệnh request-response đơn giản."""
        if self._reader is None or self._writer is None:
            raise IpcClientError("Client chua duoc ket noi")
        self._writer.write(json.dumps(msg).encode("utf-8") + b"\n")
        await asyncio.wait_for(self._writer.drain(), timeout=10.0)

        line = await asyncio.wait_for(self._reader.readline(), timeout=timeout)
        if not line:
            raise IpcProtocolError("Server dong ket noi bat ngo")
        return json.loads(line.decode("utf-8").strip())


def read_ipc_info(config_dir: Path) -> IpcInfo | None:
    """Đọc tệp ipc.json từ thư mục cấu hình nếu tồn tại và hợp lệ."""
    path = Path(config_dir) / IPC_INFO_FILE
    if not path.is_file():
        return None
    try:
        content = path.read_bytes()
        return IpcInfo.from_json(content)
    except Exception as e:
        log.debug("Khong the doc %s: %s", path, e)
        return None


async def try_connect_ipc(config_dir: Path) -> IpcClient | None:
    """Thử kết nối tới daemon IPC đang chạy trong config_dir.

    Nếu kết nối hoặc handshake thất bại (daemon đã chết, tệp rác), dọn dẹp và trả về None.
    """
    info = read_ipc_info(config_dir)
    if info is None:
        return None

    client = IpcClient(info)
    try:
        await client.connect()
        # Thử ping xác nhận
        await client.ping()
        return client
    except Exception as e:
        log.debug("Khong the ket noi toi IPC daemon (port %d, PID %d): %s", info.port, info.pid, e)
        await client.close()
        # Chỉ dọn tệp ipc.json mồ côi khi lỗi từ chối kết nối (tránh xóa nhầm khi daemon chỉ tạm bận/timeout)
        # và nội dung tệp vẫn khớp bản vừa đọc.
        if isinstance(e, ConnectionRefusedError) and read_ipc_info(config_dir) == info:
            with contextlib.suppress(OSError):
                (Path(config_dir) / IPC_INFO_FILE).unlink(missing_ok=True)
        return None
