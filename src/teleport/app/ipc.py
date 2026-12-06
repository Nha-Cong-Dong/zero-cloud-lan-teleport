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
            except Exception:
                return

            if auth_data.get("auth") != self._token:
                log.warning("Tu choi ket noi IPC: sai auth token")
                return

            writer.write(json.dumps({"status": "ok", "msg": "authenticated"}).encode("utf-8") + b"\n")
            await writer.drain()

            # 2. Vòng lặp nhận và xử lý lệnh
            while not self._closing:
                line = await reader.readline()
                if not line:
                    break
                if len(line) > IPC_MAX_LINE_BYTES:
                    writer.write(json.dumps({"error": "message_too_large"}).encode("utf-8") + b"\n")
                    await writer.drain()
                    break

                try:
                    cmd_obj = json.loads(line.decode("utf-8").strip())
                except Exception as e:
                    writer.write(
                        json.dumps({"error": "invalid_json", "detail": str(e)}).encode("utf-8") + b"\n"
                    )
                    await writer.drain()
                    break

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
            await writer.drain()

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
            await writer.drain()

        elif cmd == "unpair":
            target = cmd_obj.get("target")
            if not target:
                writer.write(json.dumps({"error": "missing_target"}).encode("utf-8") + b"\n")
                await writer.drain()
                return

            try:
                removed = await self._node.unpair(target)
                writer.write(
                    json.dumps({"status": "ok", "device_id": removed.device_id, "name": removed.name}).encode(
                        "utf-8"
                    )
                    + b"\n"
                )
            except Exception as e:
                writer.write(json.dumps({"error": "unpair_failed", "detail": str(e)}).encode("utf-8") + b"\n")
            await writer.drain()

        elif cmd == "send":
            paths = [Path(p) for p in cmd_obj.get("paths", [])]
            target_ids = cmd_obj.get("targets", [])
            rate_limit = cmd_obj.get("rate_limit")
            use_swarm = bool(cmd_obj.get("use_swarm", True))

            if not paths or not target_ids:
                writer.write(json.dumps({"error": "invalid_send_args"}).encode("utf-8") + b"\n")
                await writer.drain()
                return

            # Thực hiện gửi file qua Node và stream sự kiện về client
            await self._handle_send_request(paths, target_ids, rate_limit, use_swarm, writer)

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
            await writer.drain()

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
                await writer.drain()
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
                await writer.drain()
                return
            all_transfers = list(self._node.transfers.transfers())
            if cancel_all:
                targets = all_transfers
            else:
                if not isinstance(target, str):
                    writer.write(json.dumps({"error": "invalid_target"}).encode("utf-8") + b"\n")
                    await writer.drain()
                    return
                query = target.strip().lower()
                if not _TRANSFER_QUERY_RE.fullmatch(query):
                    writer.write(json.dumps({"error": "invalid_target"}).encode("utf-8") + b"\n")
                    await writer.drain()
                    return
                matches = [t for t in all_transfers if t.key.transfer_id.lower().startswith(query)]
                if not matches:
                    writer.write(
                        json.dumps({"error": "transfer_not_found", "target": target}).encode("utf-8") + b"\n"
                    )
                    await writer.drain()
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
                    await writer.drain()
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
            await writer.drain()

        else:
            writer.write(json.dumps({"error": "unknown_command", "command": cmd}).encode("utf-8") + b"\n")
            await writer.drain()

    async def _handle_send_request(
        self,
        paths: list[Path],
        target_ids: list[str],
        rate_limit: int | None,
        use_swarm: bool,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Bắt đầu truyền file qua TransferManager của Node và stream tiến độ tới CLI."""
        from teleport.app.transfers import (
            DataUnreachable,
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

        def on_transfer_event(update: TransferUpdate) -> None:
            if isinstance(update, DataUnreachable):
                if update.device_id in target_ids:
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

            if key.device_id not in target_ids:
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
            if hasattr(update, "bytes_sent"):
                data["bytes_sent"] = getattr(update, "bytes_sent", 0)
                data["total_bytes"] = getattr(update, "total_bytes", 0)
                data["speed"] = getattr(update, "speed", 0.0)
                data["file_index"] = getattr(update, "file_index", 0)
            if hasattr(update, "result"):
                res = update.result
                data["result"] = res.value if isinstance(res, TransferResult) else str(res)
                data["success"] = res is TransferResult.DONE
                data["reason"] = getattr(update, "reason", None)
                data["by_peer"] = getattr(update, "by_peer", False)

            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(data)

        # Đăng ký listener bọc ngoài để không làm mất callback của Node daemon
        original_callback = self._node.transfers._on_event

        def wrapped_callback(update: TransferUpdate) -> None:
            if original_callback is not None:
                with contextlib.suppress(Exception):
                    original_callback(update)
            on_transfer_event(update)

        self._node.transfers._on_event = wrapped_callback

        try:
            if len(target_ids) >= 2:
                try:
                    await self._node.transfers.send_group(
                        target_ids,
                        paths,
                        allow_dirs=True,
                        use_swarm=use_swarm,
                    )
                    for tid in target_ids:
                        writer.write(
                            json.dumps({"event": "started", "device_id": tid}).encode("utf-8") + b"\n"
                        )
                    await writer.drain()
                except Exception as e:
                    for tid in target_ids:
                        writer.write(
                            json.dumps(
                                {"event": "failed_to_start", "device_id": tid, "error": str(e)}
                            ).encode("utf-8")
                            + b"\n"
                        )
                        done_targets.add(tid)
                    await writer.drain()
            else:
                for tid in target_ids:
                    try:
                        await self._node.transfers.send(
                            tid,
                            paths,
                            allow_dirs=True,
                        )
                        writer.write(
                            json.dumps({"event": "started", "device_id": tid}).encode("utf-8") + b"\n"
                        )
                        await writer.drain()
                    except Exception as e:
                        writer.write(
                            json.dumps(
                                {"event": "failed_to_start", "device_id": tid, "error": str(e)}
                            ).encode("utf-8")
                            + b"\n"
                        )
                        await writer.drain()
                        done_targets.add(tid)

            # Stream các sự kiện cho tới khi tất cả các target hoàn thành
            while len(done_targets) < len(target_ids):
                item = await queue.get()
                writer.write(json.dumps(item).encode("utf-8") + b"\n")
                await writer.drain()

                if item.get("event") in ("finished", "settled", "rejected", "cancelled"):
                    done_targets.add(item["device_id"])

            writer.write(json.dumps({"event": "all_done", "status": "ok"}).encode("utf-8") + b"\n")
            await writer.drain()

        except Exception as e:
            writer.write(json.dumps({"event": "error", "message": str(e)}).encode("utf-8") + b"\n")
            await writer.drain()
        finally:
            self._node.transfers._on_event = original_callback


class IpcClient:
    """Client kết nối tới IpcServer của Node daemon từ tiến trình CLI."""

    def __init__(self, info: IpcInfo) -> None:
        self._info = info
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None

    async def connect(self) -> None:
        """Kết nối tới máy chủ IPC và thực hiện xác thực handshake."""
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", self._info.port),
            timeout=IPC_HANDSHAKE_TIMEOUT,
        )
        self._reader = reader
        self._writer = writer

        # Gửi handshake
        auth_msg = json.dumps({"auth": self._info.token}).encode("utf-8") + b"\n"
        writer.write(auth_msg)
        await writer.drain()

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

    async def send(
        self,
        paths: Sequence[Path | str],
        targets: list[str],
        rate_limit: int | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        *,
        use_swarm: bool = True,
    ) -> bool:
        """Gửi yêu cầu truyền file qua daemon và stream sự kiện."""
        if self._reader is None or self._writer is None:
            raise IpcClientError("Client chua duoc ket noi")

        cmd = {
            "command": "send",
            "paths": [str(Path(p).resolve()) for p in paths],
            "targets": targets,
            "rate_limit": rate_limit,
            "use_swarm": use_swarm,
        }
        self._writer.write(json.dumps(cmd).encode("utf-8") + b"\n")
        await self._writer.drain()

        success = True
        while True:
            line = await self._reader.readline()
            if not line:
                break
            ev = json.loads(line.decode("utf-8").strip())
            if on_event is not None:
                on_event(ev)

            if ev.get("event") == "all_done":
                break
            if ev.get("event") in ("failed_to_start", "error"):
                success = False

        return success

    async def _call(self, msg: dict[str, Any], *, timeout: float = IPC_COMMAND_TIMEOUT) -> dict[str, Any]:
        """Gửi một lệnh request-response đơn giản."""
        if self._reader is None or self._writer is None:
            raise IpcClientError("Client chua duoc ket noi")
        self._writer.write(json.dumps(msg).encode("utf-8") + b"\n")
        await self._writer.drain()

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
        # Dọn dẹp tệp ipc.json mồ côi
        with contextlib.suppress(OSError):
            (Path(config_dir) / IPC_INFO_FILE).unlink(missing_ok=True)
        return None
