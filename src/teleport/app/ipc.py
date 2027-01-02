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
        from teleport.app.ipc_handlers import COMMAND_HANDLERS

        cmd = cmd_obj.get("command")
        handler = COMMAND_HANDLERS.get(cmd) if isinstance(cmd, str) else None
        if handler is None:
            await self._write_json(writer, {"error": "unknown_command", "command": cmd})
            return
        await handler(self, cmd_obj, writer)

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
