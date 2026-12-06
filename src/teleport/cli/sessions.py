"""Quản lý stdin, tín hiệu ngắt và phiên truyền file (`send` / `receive`) cho `teleport.cli`."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import functools
import glob
import logging
import math
import os
import shutil
import signal
import sys
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from pathlib import Path
from typing import Any, TextIO

from teleport.app import node as app_node  # close_time_limit đọc lúc dùng (test vá)
from teleport.app import transfers as app_transfers  # preview_sources đọc lúc dùng
from teleport.app.devices import (
    AmbiguousDevice,
    DeviceNotFound,
    parse_manual_address,
)
from teleport.app.ipc import try_connect_ipc
from teleport.app.node import (
    ChatTextReceived,
    ConfigDirError,
    ConnectFailed,
    DeviceConnected,
    DeviceDisconnected,
    MdnsOptions,
    Node,
    NodeEvent,
    ReceiveDirChoice,
    ReceiveDirUnavailable,
    find_trusted,
)
from teleport.app.transfers import (
    DataUnreachable,
    Direction,
    FileDone,
    OfferReceived,
    SourceError,
    TransferFinished,
    TransferInfo,
    TransferKey,
    TransferProgress,
    TransferResult,
    TransferResumed,
    TransferStatus,
    TransferStatusChanged,
    TransferUpdate,
)
from teleport.cli.messages import (
    _ANY_HOST,
    _ASK_RECEIVE,
    _CANCELLED,
    _GLOB_CHARS,
    _NODE_LOCKED_HINT,
    _RECONNECTING,
    _STDIN_CLOSED,
    _STOPPING,
    _config,
    _config_dir_error,
    _cut,
    _dir_label,
    _duplicate_error,
    _error_text,
    _file_at,
    _file_label,
    _name_label,
    _no_discovery_message,
    _Output,
    _peer_label,
    _percent_tenths,
    _print_event,
    _printable,
    _reconnect_unreachable_message,
    _rejected_no_answer,
    _rejected_stopping,
    _source_error,
    _trusted_lookup_error,
    _unreachable_data_message,
    _valid_host,
    connect_failed_message,
    parse_rate,
    receive_dir_error_message,
    transfer_result_message,
    transfer_resumed_message,
)
from teleport.core.display import format_duration, format_size, text_width
from teleport.core.links import ConnectResult, is_saveable
from teleport.core.messages import MAX_OFFER_FILES, MessageError, validate_device_name
from teleport.lock import NodeLockedError
from teleport.paths import default_receive_dir
from teleport.trust.identity import IdentityError
from teleport.trust.store import TrustedDevice, TrustStoreError

Lines = asyncio.Queue[tuple[float, str | None]]

_MAX_QUEUED_LINES = 100
_MAX_LINE_BYTES = 4096
_TTY_EOF_DELAY = 0.3
_YES = frozenset({"c", "co", "y", "yes"})
_NO = frozenset({"k", "khong", "n", "no"})

_SEND_CONNECT_TIMEOUT = 20.0
_PLAIN_PROGRESS_INTERVAL = 10.0
_OFFER_LIST_MAX = 10

_HIDDEN_WARNING = (
    "Cảnh báo: máy này đang ẩn (đã tắt “Cho máy chưa ghép đôi thấy máy này” trong cài đặt) nên không "
    "quảng bá trong mạng; máy đã ghép đôi tự kết nối được với máy này khi máy kia đang hiện, hoặc khi hai "
    "máy đã từng kết nối và địa chỉ không đổi."
)

log = logging.getLogger("teleport.cli")


def _cli_attr(name: str, default: Any) -> Any:
    """Đọc seam/hằng từ `teleport.cli` nếu đã nạp để mọi `monkeypatch` trên `cli` đều có hiệu lực."""
    mod = sys.modules.get("teleport.cli")
    if mod is not None:
        return getattr(mod, name, default)
    return default


def _mdns_options(args: argparse.Namespace, *, advertise: bool) -> MdnsOptions | None:
    """Luật bật mDNS: có `--mdns-interface`, hoặc nghe trên mọi địa chỉ (`--host` mặc định)."""
    interfaces = getattr(args, "mdns_interface", None)
    if interfaces:
        advertised = tuple(getattr(args, "advertise_address", None) or ()) or None
        return MdnsOptions(advertise=advertise, interfaces=tuple(interfaces), advertise_addresses=advertised)
    if getattr(args, "host", _ANY_HOST) == _ANY_HOST:
        return MdnsOptions(advertise=advertise)
    return None


class StdinReader:
    """Thread daemon tên "teleport-stdin": đọc stdin bằng `os.read`, tách dòng, đưa vào `lines`."""

    def __init__(self, loop: asyncio.AbstractEventLoop, lines: Lines) -> None:
        self._loop = loop
        self._lines = lines

    def start(self) -> None:
        try:
            fd = sys.stdin.fileno() if sys.stdin is not None else None
        except (AttributeError, OSError, ValueError):
            fd = None
        if fd is None:
            self._post(None)
            return
        threading.Thread(target=self._run, args=(fd,), name="teleport-stdin", daemon=True).start()

    def _run(self, fd: int) -> None:
        buf = bytearray()
        skipping = False
        while True:
            try:
                chunk = os.read(fd, 1024)
            except OSError:
                chunk = b""
            if not chunk:
                if buf and not skipping:
                    self._post(bytes(buf))
                if _isatty(fd):
                    time.sleep(_TTY_EOF_DELAY)
                self._post(None)
                return
            buf += chunk
            while (end := buf.find(b"\n")) >= 0:
                line = bytes(buf[:end])
                del buf[: end + 1]
                if skipping:
                    skipping = False
                elif not self._post(line):
                    return
            if len(buf) > _MAX_LINE_BYTES:
                buf.clear()
                skipping = True

    def _post(self, line: bytes | None) -> bool:
        """Đưa một dòng sang loop; False khi loop đã đóng (thread nên dừng)."""
        read_at = time.perf_counter()
        text = None if line is None else line.decode("utf-8", errors="replace").rstrip("\r")
        try:
            self._loop.call_soon_threadsafe(self._put, read_at, text)
        except RuntimeError:
            return False
        return True

    def _put(self, read_at: float, text: str | None) -> None:
        if text is not None and self._lines.qsize() >= _MAX_QUEUED_LINES:
            return
        self._lines.put_nowait((read_at, text))


def _isatty(fd: int) -> bool:
    try:
        return os.isatty(fd)
    except OSError:
        return False


def _terminal_width() -> int:
    """Số cột của terminal (seam cho test)."""
    return shutil.get_terminal_size().columns


def offer_prompt_lines(offer: OfferReceived, *, peer_name: str | None, receive_dir: Path | None) -> list[str]:
    """Các dòng của lời hỏi nhận file trước câu “Nhận? [c/k]: ” (docs/mvp.md mục 7.3, bản CLI)."""
    p = _peer_label(peer_name, offer.key.device_id)
    n = len(offer.files)
    lines = [f"“{p}” muốn gửi {n} file ({format_size(offer.total_bytes)}):"]
    limit = _cli_attr("_OFFER_LIST_MAX", _OFFER_LIST_MAX)
    shown = [
        (_file_label(name), format_size(entry.size))
        for name, entry in zip(offer.names[:limit], offer.files[:limit], strict=False)
    ]
    column = max((text_width(name) for name, _ in shown), default=0) + 4
    for name, size in shown:
        lines.append(f"  {name}{' ' * (column - text_width(name))}{size}")
    if n > len(shown):
        lines.append(f"  … và {n - len(shown)} file khác")
    lines.append(f"Lưu vào: {_dir_label(receive_dir)}")
    return lines


def progress_line(update: TransferProgress, *, peer_name: str | None, width: int | None) -> str:
    """Dòng tiến độ: `  42,0% · 3,4 GB / 8,4 GB · 85,2 MB/s · còn 1 phút 2 giây · video.mp4 (1/3)`."""
    info = update.info
    tenths = _percent_tenths(info.done_bytes, info.total_bytes)
    speed = update.bytes_per_second
    speed_bytes = int(speed) if math.isfinite(speed) and speed > 0 else 0
    eta = update.eta
    remaining = (
        "đang tính thời gian còn lại"
        if eta is None or not math.isfinite(eta)
        else f"còn {format_duration(eta)}"
    )
    parts = [
        f"{tenths // 10},{tenths % 10}%",
        f"{format_size(max(0, info.done_bytes))} / {format_size(max(0, info.total_bytes))}",
        f"{format_size(speed_bytes)}/s",
        remaining,
    ]
    n = len(info.names)
    if n:
        i = min(max(info.file_index, 0), n - 1)
        parts.append(f"{_file_label(info.names[i])} ({i + 1}/{n})")
    prefix = "" if peer_name is None else f"{_peer_label(peer_name, info.key.device_id)}: "
    line = "  " + prefix + " · ".join(parts)
    return line if width is None else _cut(line, width - 1)


class Interrupts:
    """Ctrl+C của `send` / `receive`: lần đầu đặt `stop` (dừng có trật tự), lần hai đặt `hard`."""

    def __init__(self) -> None:
        self.stop = asyncio.Event()
        self.hard = asyncio.Event()

    def press(self) -> None:
        if self.stop.is_set():
            self.hard.set()
        else:
            self.stop.set()


class _Session:
    """Trạng thái chung của một lần chạy `send` / `receive`: node (task làm việc không sở hữu nó)."""

    def __init__(self) -> None:
        self.node: Node | None = None
        self.stopping = False

    def on_stop(self) -> None:
        """Ctrl+C lần đầu (trước khi in “Đang dừng…”)."""
        self.stopping = True

    def after_stopping(self) -> None:
        """Đã in “Đang dừng…”, trước khi hủy task làm việc và đóng node."""


async def _close_node(node: Node, interrupts: Interrupts) -> None:
    """`node.close()` có trật tự trong task riêng, tối đa `close_time_limit()` giây."""
    closing = asyncio.create_task(node.close(), name="teleport.cli.close")
    hard = asyncio.create_task(interrupts.hard.wait(), name="teleport.cli.hard")
    try:
        await asyncio.wait(
            {closing, hard}, timeout=app_node.close_time_limit(), return_when=asyncio.FIRST_COMPLETED
        )
    finally:
        hard.cancel()
        if not closing.done():
            closing.cancel()
        await asyncio.wait({closing, hard})
    if not closing.cancelled() and (error := closing.exception()) is not None:
        log.error("đóng node lỗi: %s", type(error).__name__)


async def _supervise(
    work: Coroutine[Any, Any, int], session: _Session, output: _Output, interrupts: Interrupts
) -> int | None:
    """Chạy `work` tới khi xong hoặc tới lần Ctrl+C đầu, rồi đóng node."""
    task = asyncio.create_task(work, name="teleport.cli.work")
    stop = asyncio.create_task(interrupts.stop.wait(), name="teleport.cli.stop")
    try:
        await asyncio.wait({task, stop}, return_when=asyncio.FIRST_COMPLETED)
        if not task.done():
            session.on_stop()
            output.text(_STOPPING)
            session.after_stopping()
            task.cancel()
            await asyncio.wait({task})
    finally:
        stop.cancel()
        if not task.done():
            task.cancel()
            await asyncio.wait({task})
        await asyncio.wait({stop})
        if session.node is not None:
            await _close_node(session.node, interrupts)
    if task.cancelled():
        return None
    return task.result()


def _check_node_args(args: argparse.Namespace, output: _Output) -> bool:
    """`--host`, `--name` của `send` / `receive`; sai → in lỗi, False (mã thoát 2)."""
    host = getattr(args, "host", _ANY_HOST)
    if not _valid_host(host):
        output.error("invalid_address", f"Địa chỉ lắng nghe không hợp lệ: {host!r}")
        return False
    name = getattr(args, "name", None)
    if name is not None:
        try:
            validate_device_name(name)
        except MessageError as e:
            output.error("invalid_name", f"Tên thiết bị không hợp lệ: {e}")
            return False
    return True


async def _start_transfer_node(node: Node, output: _Output) -> int | None:
    """`node.start()` của `send` / `receive`; lỗi → in lỗi, trả mã thoát. Thành công → None."""
    try:
        await node.start()
    except NodeLockedError:
        output.error("node_locked", "Teleport đang chạy với thư mục cấu hình này.", extra=[_NODE_LOCKED_HINT])
        return 1
    except IdentityError as e:
        output.error("identity_error", str(e))
        return 1
    except TrustStoreError as e:
        output.error("trust_store_error", str(e))
        return 1
    except ConfigDirError as e:
        _config_dir_error(output, e.path, e.error)
        return 1
    except ReceiveDirUnavailable as e:
        lines = receive_dir_error_message(e)
        output.error("receive_dir_error", lines[0], extra=lines[1:], path=str(e.path))
        return 1
    except OSError as e:
        output.error("port_unavailable", f"Không mở được cổng để lắng nghe: {e}")
        return 1
    return None


def _key_of(update: TransferUpdate) -> TransferKey | None:
    if isinstance(update, OfferReceived | FileDone):
        return update.key
    if isinstance(update, TransferStatusChanged | TransferProgress | TransferFinished | TransferResumed):
        return update.info.key
    return None


def _transfer_fields(key: TransferKey) -> dict[str, Any]:
    return {"transfer_id": key.transfer_id, "direction": key.direction.value, "device_id": key.device_id}


class _TransferPrinter:
    """In sự kiện của lượt truyền ở chế độ text và JSON."""

    def __init__(
        self,
        output: _Output,
        *,
        name_of: Callable[[str], str | None],
        receive_dir: Callable[[], Path | None],
        prefix: bool,
    ) -> None:
        self._output = output
        self._name_of = name_of
        self._receive_dir = receive_dir
        self._prefix = prefix
        self._file_counts: dict[TransferKey, int] = {}
        self._plain_at: dict[TransferKey, float] = {}
        self._printed_done: dict[TransferKey, int] = {}

    def _peer(self, device_id: str) -> str:
        return _peer_label(self._name_of(device_id), device_id)

    def note_files(self, key: TransferKey, count: int) -> None:
        self._file_counts[key] = count

    def handle(self, update: TransferUpdate) -> None:
        if isinstance(update, TransferStatusChanged):
            self.status(update.info)
        elif isinstance(update, TransferResumed):
            self._resumed(update.info)
        elif isinstance(update, TransferProgress):
            self._progress(update)
        elif isinstance(update, FileDone):
            self._file_done(update)
        elif isinstance(update, TransferFinished):
            self.finished(update)
        elif isinstance(update, DataUnreachable):
            self._unreachable(update.device_id)

    def status(self, info: TransferInfo, *, quiet_reconnecting: bool = False) -> None:
        """Trạng thái mới của lượt."""
        key = info.key
        self.note_files(key, len(info.files))
        out = self._output
        out.event("status", **_transfer_fields(key), status=info.status.value)
        sending = key.direction is Direction.SEND
        status = info.status
        if status is TransferStatus.QUEUED and sending:
            out.text(f"Đang chờ {self._peer(key.device_id)} nhận xong lượt trước…")
        elif status is TransferStatus.WAITING and sending:
            out.text(f"Đang chờ {self._peer(key.device_id)} trả lời…")
        elif status is TransferStatus.RECONNECTING:
            if not quiet_reconnecting:
                out.text(_RECONNECTING)
        elif status is TransferStatus.VERIFYING:
            out.text(f"Đang kiểm tra {_file_at(info, None)}…")

    def _resumed(self, info: TransferInfo) -> None:
        """Lượt nhận dở được khôi phục khi khởi động."""
        key = info.key
        self.note_files(key, len(info.files))
        name = self._name_of(key.device_id)
        receive_dir = self._receive_dir()
        out = self._output
        out.text(transfer_resumed_message(info, peer_name=name))
        out.event(
            "restored",
            **_transfer_fields(key),
            device_name=name,
            files=[{"name": n, "size": e.size} for n, e in zip(info.names, info.files, strict=False)],
            total_bytes=info.total_bytes,
            done_bytes=info.done_bytes,
            file_index=info.file_index,
            file_count=len(info.files),
            receive_dir=None if receive_dir is None else str(receive_dir),
        )

    def _progress(self, update: TransferProgress) -> None:
        info = update.info
        key = info.key
        self.note_files(key, len(info.files))
        if self._printed_done.get(key) == info.done_bytes:
            return
        self._printed_done[key] = info.done_bytes
        out = self._output
        speed = update.bytes_per_second
        eta = update.eta
        out.event(
            "progress",
            **_transfer_fields(key),
            done_bytes=info.done_bytes,
            total_bytes=info.total_bytes,
            percent=_percent_tenths(info.done_bytes, info.total_bytes) / 10,
            bytes_per_second=int(speed) if math.isfinite(speed) and speed > 0 else 0,
            eta_seconds=eta if eta is not None and math.isfinite(eta) else None,
            file_index=info.file_index,
            file_count=len(info.files),
        )
        if out.json:
            return
        peer = (self._name_of(key.device_id) or key.device_id[:8]) if self._prefix else None
        if out.tty:
            width = _cli_attr("_terminal_width", _terminal_width)()
            out.progress(progress_line(update, peer_name=peer, width=width))
            return
        now = time.monotonic()
        last = self._plain_at.get(key)
        plain_interval = _cli_attr("_PLAIN_PROGRESS_INTERVAL", _PLAIN_PROGRESS_INTERVAL)
        if last is None or now - last >= plain_interval:
            self._plain_at[key] = now
            out.text(progress_line(update, peer_name=peer, width=None))

    def _file_done(self, update: FileDone) -> None:
        key = update.key
        out = self._output
        path = None if update.path is None else str(update.path)
        out.event(
            "file_done", **_transfer_fields(key), file_index=update.file_index, name=update.name, path=path
        )
        if key.direction is Direction.SEND:
            count = self._file_counts.get(key)
            total = "?" if count is None else str(count)
            out.text(f"Đã gửi {_file_label(update.name)} ({update.file_index + 1}/{total}).")
        else:
            out.text(f"Đã lưu: {_printable(path if path is not None else update.name)}")

    def finished(self, finished: TransferFinished, *, lines: list[str] | None = None) -> None:
        """Kết quả của lượt: câu và sự kiện JSON `result`."""
        info = finished.info
        key = info.key
        self._file_counts.pop(key, None)
        self._plain_at.pop(key, None)
        self._printed_done.pop(key, None)
        name = self._name_of(key.device_id)
        message = transfer_result_message(finished, peer_name=name, receive_dir=self._receive_dir())
        out = self._output
        out.text(*(message if lines is None else lines))
        sent = {"payload_sent": finished.payload_sent} if key.direction is Direction.SEND else {}
        out.event(
            "result",
            **_transfer_fields(key),
            device_name=name,
            result=finished.result.value,
            by_peer=finished.by_peer,
            reason=finished.reason,
            file_index=finished.file_index,
            files_done=info.file_index,
            file_count=len(info.files),
            done_bytes=info.done_bytes,
            total_bytes=info.total_bytes,
            **sent,
            message=" ".join(message),
        )

    def _unreachable(self, device_id: str) -> None:
        message = _unreachable_data_message(self._peer(device_id))
        self._output.text(message)
        self._output.event("data_unreachable", device_id=device_id, message=message)


# ---- send ------------------------------------------------------------------------------------


class _SendSession(_Session):
    """Trạng thái của `send`: ghi kết quả ngay trong callback, để Ctrl+C tới sau vẫn trả đúng mã."""

    def __init__(self, output: _Output, *, prefix: bool = False) -> None:
        super().__init__()
        self.output = output
        self.device_ids: set[str] = set()
        self.peer_names: dict[str, str] = {}
        self.connected_ids: set[str] = set()
        self.failures: dict[str, ConnectFailed] = {}
        self.sending_ids: set[str] = set()
        self.offered_ids: set[str] = set()
        self.results: dict[str, TransferFinished] = {}
        self.wake_events: dict[str, asyncio.Event] = {}
        self.done_events: dict[str, asyncio.Event] = {}
        self.done = asyncio.Event()
        self.printer = _TransferPrinter(
            output,
            name_of=lambda dev_id: self.peer_names.get(dev_id),
            receive_dir=lambda: None,
            prefix=prefix,
        )

    @property
    def result(self) -> TransferFinished | None:
        """Kết quả tổng thể: nếu có bất kỳ thất bại nào thì trả về nó; nếu đều DONE thì trả về 1 cái."""
        if not self.results:
            return None
        for res in self.results.values():
            if res.result is not TransferResult.DONE:
                return res
        return next(iter(self.results.values()))

    @property
    def device_id(self) -> str:
        return next(iter(self.device_ids)) if self.device_ids else ""

    @device_id.setter
    def device_id(self, val: str) -> None:
        if val:
            self.device_ids.add(val)
            self.wake_events.setdefault(val, asyncio.Event())
            self.done_events.setdefault(val, asyncio.Event())

    @property
    def peer_name(self) -> str | None:
        return self.peer_names.get(self.device_id)

    @peer_name.setter
    def peer_name(self, val: str | None) -> None:
        if val and self.device_id:
            self.peer_names[self.device_id] = val

    @property
    def connected(self) -> bool:
        return self.device_id in self.connected_ids

    @property
    def failure(self) -> ConnectFailed | None:
        return self.failures.get(self.device_id)

    @property
    def sending(self) -> bool:
        return self.device_id in self.sending_ids

    @property
    def wake(self) -> asyncio.Event:
        return self.wake_events.setdefault(self.device_id, asyncio.Event())

    def register_device(self, device_id: str, name: str) -> None:
        self.device_ids.add(device_id)
        self.peer_names[device_id] = name
        self.wake_events.setdefault(device_id, asyncio.Event())
        self.done_events.setdefault(device_id, asyncio.Event())

    def on_event(self, event: NodeEvent) -> None:
        if isinstance(event, ChatTextReceived):
            return
        view = event.device
        dev_id = view.device_id
        if dev_id not in self.device_ids:
            return
        wake = self.wake_events.get(dev_id)
        if isinstance(event, DeviceConnected):
            self.connected_ids.add(dev_id)
            if wake:
                wake.set()
        elif isinstance(event, ConnectFailed):
            peer_name = self.peer_names.get(dev_id, dev_id[:8])
            if dev_id in self.sending_ids and event.result is ConnectResult.UNREACHABLE:
                self.output.text(_reconnect_unreachable_message(_peer_label(peer_name, dev_id)))
            elif dev_id in self.sending_ids:
                self.output.text(
                    *connect_failed_message(
                        view,
                        event.result,
                        address=event.address,
                        port=event.port,
                        actual_device_id=event.actual_device_id,
                        actual_name=event.actual_name,
                    )
                )
            elif dev_id not in self.failures:
                self.failures[dev_id] = event
                if wake:
                    wake.set()

    def on_transfer_event(self, update: TransferUpdate) -> None:
        if isinstance(update, DataUnreachable):
            if update.device_id in self.device_ids:
                self.printer.handle(update)
            return
        key = _key_of(update)
        if key is None or key.direction is not Direction.SEND or key.device_id not in self.device_ids:
            return
        dev_id = key.device_id
        peer_name = self.peer_names.get(dev_id, dev_id[:8])
        if dev_id not in self.offered_ids and isinstance(
            update, TransferStatusChanged | TransferProgress | TransferFinished
        ):
            self.offered_ids.add(dev_id)
            info = update.info
            self.output.event(
                "offer",
                **_transfer_fields(key),
                device_name=peer_name,
                files=[{"name": n, "size": e.size} for n, e in zip(info.names, info.files, strict=False)],
                total_bytes=info.total_bytes,
            )
        self.printer.handle(update)
        if isinstance(update, TransferFinished) and dev_id not in self.results:
            self.results[dev_id] = update
            done = self.done_events.get(dev_id)
            if done:
                done.set()
            if len(self.results) >= len(self.device_ids):
                self.done.set()


def _expand_sources(paths: Sequence[str]) -> tuple[list[str], str | None]:
    """Windows: đường dẫn không tồn tại mà có `*?[` thì mở rộng bằng `glob` (sắp xếp)."""
    if sys.platform != "win32":
        return list(paths), None
    result: list[str] = []
    for path in paths:
        if _GLOB_CHARS.isdisjoint(path) or os.path.lexists(path):
            result.append(path)
            continue
        matches = sorted(glob.glob(path))
        if not matches:
            return result, path
        result.extend(matches)
    return result, None


async def run_send(
    args: argparse.Namespace, lines: Lines, out: TextIO, err: TextIO, *, interrupts: Interrupts | None = None
) -> int:
    """`teleport send <file...> --to <thiết bị>`: 0 khi gửi xong, 1 lỗi lúc chạy hay bị hủy, 2 cú pháp sai."""
    interrupts = interrupts if interrupts is not None else Interrupts()
    output = _Output(out, err, bool(getattr(args, "json", False)))
    session = _SendSession(output)
    code = await _supervise(_send_main(args, output, session), session, output, interrupts)
    if session.result is not None:
        return 0 if session.result.result is TransferResult.DONE else 1
    if code is None:
        output.text(_CANCELLED)
        output.event("error", error="cancelled", message=_CANCELLED)
        return 1
    return code


async def _run_send_ipc(
    ipc_client: Any,
    output: _Output,
    session: _SendSession,
    args: argparse.Namespace,
    paths: Sequence[str | Path],
    devices: list[TrustedDevice],
    files: list[Any],
    total: int,
    rate: int | None,
) -> int:
    """Truyền file thông qua daemon IPC đang chạy nền."""
    try:
        for dev in devices:
            session.register_device(dev.device_id, dev.name)
        session.printer._prefix = len(devices) > 1

        if rate is not None:
            output.text(f"Giới hạn tốc độ gửi: {format_size(rate, trim=True)}/s.")

        for dev in devices:
            d_name = _name_label(dev.name)
            output.text(
                f"Đang gửi {len(files)} file ({format_size(total)}) tới “{d_name}” qua tiến trình nền…"
            )
            output.event("connecting", device_id=dev.device_id, name=dev.name)

        def on_ipc_event(ev: dict[str, Any]) -> None:
            ev_name = ev.get("event")
            dev_id = ev.get("device_id", "")
            d_name = session.peer_names.get(dev_id, dev_id[:8])

            if ev_name == "started":
                output.event("started", device_id=dev_id)
            elif ev_name == "progress":
                bytes_sent = ev.get("bytes_sent", 0)
                tot = ev.get("total_bytes", total)
                spd = ev.get("speed", 0.0)
                if output.json:
                    output.event(
                        "progress",
                        device_id=dev_id,
                        bytes_sent=bytes_sent,
                        total_bytes=tot,
                        speed=spd,
                    )
                else:
                    pct = int(bytes_sent * 100 / tot) if tot > 0 else 0
                    prefix = f"[{_name_label(d_name)}] " if len(devices) > 1 else ""
                    msg = (
                        f"\r{prefix}Đang gửi: {pct}% "
                        f"({format_size(bytes_sent)} / {format_size(tot)}) - {format_size(int(spd))}/s"
                    )
                    print(msg, end="", flush=True)
            elif ev_name == "finished":
                is_done = ev.get("success", False)
                if not output.json:
                    print()
                if is_done:
                    output.text(
                        f"Đã gửi xong {len(files)} file ({format_size(total)}) tới “{_name_label(d_name)}”."
                    )
                    output.event("finished", device_id=dev_id, result="done", total_bytes=total)
                    session.results[dev_id] = TransferFinished(
                        info=None,  # type: ignore[arg-type]
                        result=TransferResult.DONE,
                        by_peer=False,
                        reason=None,
                        file_index=None,
                        reject=None,
                    )
                else:
                    reason = ev.get("reason", ev.get("result", "failed"))
                    output.error(
                        "transfer_failed",
                        f"Lượt gửi tới “{_name_label(d_name)}” thất bại: {reason}",
                    )
                    session.results[dev_id] = TransferFinished(
                        info=None,  # type: ignore[arg-type]
                        result=TransferResult.PEER_ERROR,
                        by_peer=False,
                        reason=str(reason),
                        file_index=None,
                        reject=None,
                    )
            elif ev_name in ("failed_to_start", "error"):
                err_text = ev.get("error", ev.get("message", "unknown_error"))
                output.error("send_error", f"Lỗi gửi file qua tiến trình nền: {err_text}")

        use_swarm = not bool(getattr(args, "no_swarm", False))
        success = await ipc_client.send(
            paths=paths,
            targets=[dev.device_id for dev in devices],
            rate_limit=rate,
            on_event=on_ipc_event,
            use_swarm=use_swarm,
        )
        return 0 if success else 1
    finally:
        await ipc_client.close()


async def _send_main(args: argparse.Namespace, output: _Output, session: _SendSession) -> int:
    """Phần việc của `send` (task con, bị hủy khi Ctrl+C); node được `_supervise` đóng."""
    rate: int | None = None
    if args.limit_rate is not None:
        try:
            rate = parse_rate(args.limit_rate)
        except ValueError:
            output.error(
                "invalid_rate",
                f"Tốc độ không hợp lệ: “{_printable(args.limit_rate)}”. "
                "Hãy nhập ví dụ 20M (20 MB/s) hoặc 512K; tối thiểu 64K.",
            )
            return 2
    endpoint: tuple[str, int] | None = None
    if args.address is not None:
        try:
            endpoint = parse_manual_address(args.address)
        except ValueError:
            output.error(
                "invalid_address",
                f"{_printable(args.address.strip())} không phải địa chỉ IPv4 hợp lệ. "
                "Hãy nhập ví dụ 192.168.1.5 hoặc 192.168.1.5:47474.",
            )
            return 2
    if not _check_node_args(args, output):
        return 2
    paths, unmatched = _expand_sources(args.files)
    if unmatched is not None:
        output.error("source_not_found", f"Không tìm thấy file {_printable(os.path.abspath(unmatched))}.")
        return 1
    if len(paths) > MAX_OFFER_FILES:
        output.error("too_many_files", f"Mỗi lần gửi được tối đa {MAX_OFFER_FILES} file.")
        return 2
    queries: list[str] = []
    for item in args.to:
        for q in item.split(","):
            q = q.strip()
            if q:
                queries.append(q)
    if not queries:
        output.error("missing_target", "Cần chỉ định ít nhất một thiết bị nhận qua `--to`.")
        return 2
    if endpoint is not None and len(queries) > 1:
        output.error(
            "invalid_address_multiple",
            "Chỉ được dùng `--address` khi gửi tới duy nhất 1 thiết bị.",
        )
        return 2

    devices: list[TrustedDevice] = []
    seen_ids: set[str] = set()
    for q in queries:
        try:
            dev = find_trusted(_config(args), q)
        except ConfigDirError as e:
            _config_dir_error(output, e.path, e.error)
            return 1
        except TrustStoreError as e:
            output.error("trust_store_error", str(e))
            return 1
        except (DeviceNotFound, AmbiguousDevice) as e:
            _trusted_lookup_error(output, q, e)
            return 1
        if dev.device_id not in seen_ids:
            devices.append(dev)
            seen_ids.add(dev.device_id)

    try:
        files = await app_transfers.preview_sources(paths, allow_dirs=True)
    except SourceError as e:
        return _source_error(output, e)
    except ValueError:
        return _duplicate_error(output)
    total = sum(f.entry.size for f in files)

    connect_ipc = _cli_attr("try_connect_ipc", try_connect_ipc)
    ipc_client = await connect_ipc(_config(args))
    if ipc_client is not None:
        return await _run_send_ipc(ipc_client, output, session, args, paths, devices, files, total, rate)

    for dev in devices:
        session.register_device(dev.device_id, dev.name)
    session.printer._prefix = len(devices) > 1

    mdns = _mdns_options(args, advertise=False)
    for dev in devices:
        d_name = _name_label(dev.name)
        if mdns is None and endpoint is None and not _has_saved_address(dev):
            output.error("discovery_error", _no_discovery_message(d_name, "đang tắt"))
            return 1

    port = getattr(args, "port", None)
    stealth = True if getattr(args, "stealth", False) else None
    delta_sync = False if getattr(args, "no_delta", False) else None
    swarm_enabled = not bool(getattr(args, "no_swarm", False))
    node_cls = _cli_attr("Node", Node)
    node = node_cls(
        _config(args),
        name=getattr(args, "name", None),
        port=0 if port is None else port,
        host=getattr(args, "host", _ANY_HOST),
        accept_pairing=False,
        mdns=mdns,
        auto_connect=True,
        auto_connect_to={dev.device_id for dev in devices},
        stealth=stealth,
        delta_sync=delta_sync,
        swarm_enabled=swarm_enabled,
        on_event=session.on_event,
        rate_limit=rate,
        on_transfer_event=session.on_transfer_event,
    )
    session.node = node
    code = await _start_transfer_node(node, output)
    if code is not None:
        return code

    for dev in devices:
        curr = node.store.get(dev.device_id)
        if curr is None:
            _trusted_lookup_error(output, dev.device_id, DeviceNotFound(dev.device_id, node.store.devices()))
            return 1
        session.register_device(curr.device_id, curr.name)

    if not node.visible:
        output.text(_HIDDEN_WARNING)

    for dev in devices:
        curr = node.store.get(dev.device_id)
        assert curr is not None
        d_name = _name_label(curr.name)
        if endpoint is not None:
            node.connect_hint(curr.device_id, [endpoint[0]], endpoint[1])
            output.text(f"Đang kết nối tới “{d_name}” tại {endpoint[0]}:{endpoint[1]}…")
        elif not node.discovery_active and _has_saved_address(curr):
            output.text(f"Đang kết nối tới “{d_name}” ở địa chỉ đã kết nối lần trước…")
        elif not node.discovery_active:
            reason = node.discovery_error
            err_msg = _no_discovery_message(d_name, "?" if reason is None else _error_text(reason))
            output.error("discovery_error", err_msg)
            return 1
        else:
            output.text(f"Đang tìm “{d_name}” trong mạng…")

    rate = node.transfers.rate_limit
    if rate is not None:
        output.text(f"Giới hạn tốc độ gửi: {format_size(rate, trim=True)}/s.")

    for dev in devices:
        curr = node.store.get(dev.device_id)
        assert curr is not None
        output.event(
            "connecting",
            device_id=curr.device_id,
            name=curr.name,
            address=None if endpoint is None else f"{endpoint[0]}:{endpoint[1]}",
            file_count=len(files),
            total_bytes=total,
            rate_limit=rate,
        )

    wait_coros = [
        _wait_connected(node, output, session, _name_label(d.name), d.device_id, endpoint) for d in devices
    ]
    wait_results = await asyncio.gather(*wait_coros)
    for res in wait_results:
        if res is not None:
            return res

    if len(devices) >= 2:
        for dev in devices:
            d_name = _name_label(dev.name)
            output.text(f"Đã kết nối với “{d_name}”. Gửi {len(files)} file ({format_size(total)}).")
            session.sending_ids.add(dev.device_id)
        try:
            await node.transfers.send_group(
                [dev.device_id for dev in devices],
                paths,
                allow_dirs=True,
                use_swarm=swarm_enabled,
            )
        except SourceError as e:
            return _source_error(output, e)
        except ValueError:
            return _duplicate_error(output)
        except (RuntimeError, KeyError):
            return 1
        for dev in devices:
            dev_done = session.done_events.get(dev.device_id)
            if dev_done:
                await dev_done.wait()
        for dev in devices:
            fin_res = session.results.get(dev.device_id)
            if not (fin_res and fin_res.result is TransferResult.DONE):
                return 1
        return 0

    async def _send_to(dev: TrustedDevice) -> int:
        d_name = _name_label(dev.name)
        output.text(f"Đã kết nối với “{d_name}”. Gửi {len(files)} file ({format_size(total)}).")
        session.sending_ids.add(dev.device_id)
        try:
            await node.transfers.send(dev.device_id, paths, allow_dirs=True)
        except SourceError as e:
            return _source_error(output, e)
        except ValueError:
            return _duplicate_error(output)
        except (RuntimeError, KeyError):
            return 1
        dev_done = session.done_events.get(dev.device_id)
        if dev_done:
            await dev_done.wait()
        res = session.results.get(dev.device_id)
        return 0 if (res and res.result is TransferResult.DONE) else 1

    send_tasks = [_send_to(d) for d in devices]
    send_codes = await asyncio.gather(*send_tasks)
    for c in send_codes:
        if c != 0:
            return c
    return 0


def _has_saved_address(device: TrustedDevice) -> bool:
    """Thiết bị có địa chỉ đã lưu mà node tự thử được (không phải địa chỉ Internet công khai)."""
    return device.last_address is not None and is_saveable(device.last_address[0])


async def _wait_connected(
    node: Node,
    output: _Output,
    session: _SendSession,
    name: str,
    device_id: str,
    endpoint: tuple[str, int] | None,
) -> int | None:
    """Chờ kết nối điều khiển tới máy nhận."""
    loop = asyncio.get_running_loop()
    connect_timeout = _cli_attr("_SEND_CONNECT_TIMEOUT", _SEND_CONNECT_TIMEOUT)
    deadline = None if endpoint is not None else loop.time() + connect_timeout
    wake = session.wake_events.setdefault(device_id, asyncio.Event())
    while True:
        if device_id in session.connected_ids or device_id in node.connected_devices():
            return None
        failure = session.failures.get(device_id)
        if failure is not None:
            if failure.result is ConnectResult.UNREACHABLE and endpoint is not None:
                lines = [
                    f"Không kết nối được tới {endpoint[0]}:{endpoint[1]}. Hãy kiểm tra Teleport đang chạy "
                    "trên máy đó, hai máy dùng chung một mạng, và tường lửa cho phép Teleport."
                ]
            else:
                lines = connect_failed_message(
                    failure.device,
                    failure.result,
                    address=failure.address,
                    port=failure.port,
                    actual_device_id=failure.actual_device_id,
                    actual_name=failure.actual_name,
                )
            fields: dict[str, Any] = {
                "result": failure.result.value,
                "device_id": device_id,
            }
            if failure.address is not None:
                fields["address"] = failure.address
            if failure.actual_device_id is not None:
                fields["actual_device_id"] = failure.actual_device_id
            if failure.actual_name is not None:
                fields["actual_name"] = failure.actual_name
            output.error("connect_failed", lines[0], extra=lines[1:], **fields)
            return 1
        timeout = None if deadline is None else deadline - loop.time()
        if timeout is not None and timeout <= 0:
            view = next((v for v in node.devices() if v.device_id == device_id), None)
            if view is not None and view.online:
                lines = connect_failed_message(view, ConnectResult.UNREACHABLE)
                output.error(
                    "connect_failed",
                    lines[0],
                    extra=lines[1:],
                    result=ConnectResult.UNREACHABLE.value,
                    device_id=device_id,
                )
            else:
                output.error(
                    "not_seen",
                    f"Không thấy {name} trong mạng. Hãy kiểm tra máy đó đang chạy `teleport receive` và hai "
                    "máy dùng chung một mạng; nếu mạng chặn mDNS, hãy thêm `--address <ip[:cổng]>`.",
                    device_id=device_id,
                )
            return 1
        wake.clear()
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(timeout):
                await wake.wait()


# ---- receive ---------------------------------------------------------------------------------


class _ReceiveSession(_Session):
    """Lời hỏi nhận file và in sự kiện của `receive`."""

    def __init__(self, output: _Output) -> None:
        super().__init__()
        self.output = output
        self.printer = _TransferPrinter(
            output, name_of=self._name_of, receive_dir=self._receive_dir, prefix=True
        )
        self._pending: list[Callable[[], None]] | None = []
        self._muted = False
        self.started = False
        self._queue: deque[tuple[OfferReceived, float]] = deque()
        self._current: OfferReceived | None = None
        self._shown_at = 0.0
        self._stdin_closed = False
        self._told_closed = False
        self._offered: set[TransferKey] = set()
        self._resumed: set[TransferKey] = set()
        self._quiet_reconnect: set[TransferKey] = set()
        self._shown: set[TransferKey] = set()
        self._eof_rejected: set[TransferKey] = set()

    def _name_of(self, device_id: str) -> str | None:
        if self.node is None:
            return None
        try:
            device = self.node.store.get(device_id)
        except RuntimeError:
            return None
        return None if device is None else device.name

    def _receive_dir(self) -> Path | None:
        if self.node is None:
            return None
        try:
            return self.node.transfers.receive_dir
        except RuntimeError:
            return None

    def _later(self, fn: Callable[[], None]) -> None:
        if self._muted:
            return
        if self._pending is not None:
            self._pending.append(fn)
        else:
            fn()

    def ready(self) -> None:
        """Đã in phần đầu: in các sự kiện đã giữ lại."""
        pending, self._pending = self._pending, None
        for fn in pending or ():
            fn()

    def after_stopping(self) -> None:
        if self.started:
            self.ready()
            return
        self._pending = None
        self._muted = True

    def on_event(self, event: NodeEvent) -> None:
        if isinstance(event, DeviceConnected | DeviceDisconnected | ConnectFailed):
            self._later(functools.partial(_print_event, self.output, event))

    def on_transfer_event(self, update: TransferUpdate) -> None:
        self._later(functools.partial(self._handle, update))

    def _handle(self, update: TransferUpdate) -> None:
        if isinstance(update, DataUnreachable):
            self.printer.handle(update)
            return
        key = _key_of(update)
        if key is None or key.direction is not Direction.RECEIVE:
            return
        if isinstance(update, OfferReceived):
            self._offered.add(key)
            self._offer(update)
        elif isinstance(update, TransferResumed):
            if key in self._resumed or key in self._offered:
                return
            self._resumed.add(key)
            self._quiet_reconnect.add(key)
            self.printer.handle(update)
        elif isinstance(update, TransferFinished):
            self._offered.discard(key)
            self._resumed.discard(key)
            self._quiet_reconnect.discard(key)
            self._finished(update)
        elif isinstance(update, TransferStatusChanged):
            if key not in self._offered and key not in self._resumed:
                return
            reconnecting = update.info.status is TransferStatus.RECONNECTING
            quiet = reconnecting and key in self._quiet_reconnect
            if not reconnecting:
                self._quiet_reconnect.discard(key)
            self.printer.status(update.info, quiet_reconnecting=quiet)
        else:
            self.printer.handle(update)

    def _offer(self, offer: OfferReceived) -> None:
        self.printer.note_files(offer.key, len(offer.files))
        receive_dir = self._receive_dir()
        self.output.event(
            "offer",
            **_transfer_fields(offer.key),
            device_name=offer.device_name,
            files=[{"name": n, "size": e.size} for n, e in zip(offer.names, offer.files, strict=False)],
            total_bytes=offer.total_bytes,
            auto_accepted=offer.auto_accepted,
            receive_dir=None if receive_dir is None else str(receive_dir),
        )
        if offer.auto_accepted:
            self.output.text(*offer_prompt_lines(offer, peer_name=offer.device_name, receive_dir=receive_dir))
            return
        self._queue.append((offer, time.perf_counter()))
        if self._stdin_closed:
            self._reject_all()
        else:
            self._next()

    def on_stop(self) -> None:
        super().on_stop()
        self.output.close_question()

    def _next(self) -> None:
        """Mở lời hỏi kế tiếp nếu đang không hỏi gì và chưa dừng."""
        if self.stopping or self._current is not None or not self._queue:
            return
        offer, emitted_at = self._queue.popleft()
        self._current = offer
        self._shown.add(offer.key)
        if self.output.json:
            self._shown_at = emitted_at
            return
        self._shown_at = time.perf_counter()
        lines = offer_prompt_lines(offer, peer_name=offer.device_name, receive_dir=self._receive_dir())
        self.output.text(*lines)
        self.output.ask(_ASK_RECEIVE)

    def _decide(self, offer: OfferReceived, accept: bool) -> None:
        if self.node is not None:
            self.node.transfers.decide(offer.key, accept)

    def feed(self, read_at: float, line: str | None) -> None:
        """Một dòng từ stdin (`None` = EOF)."""
        if line is None:
            self._stdin_closed = True
            self._reject_all()
            return
        offer = self._current
        if offer is None or read_at < self._shown_at:
            return
        self.output.answered()
        answer = line.strip().casefold()
        if answer.isascii() and (answer in _YES or answer in _NO):
            self._current = None
            self._decide(offer, answer in _YES)
            self._next()
        elif not self.output.json:
            self.output.text("Hãy gõ c (nhận) hoặc k (từ chối).")
            self.output.ask(_ASK_RECEIVE)

    def _reject_all(self) -> None:
        """stdin đã đóng: từ chối lời hỏi đang mở và mọi lời hỏi đang chờ."""
        offers = [] if self._current is None else [self._current]
        offers += [offer for offer, _ in self._queue]
        self._current = None
        self._queue.clear()
        self.output.close_question()
        if not offers:
            return
        if not self._told_closed:
            self._told_closed = True
            self.output.text(_STDIN_CLOSED)
        for offer in offers:
            self._eof_rejected.add(offer.key)
            self._decide(offer, False)

    def _finished(self, finished: TransferFinished) -> None:
        key = finished.info.key
        reopen = False
        if self._current is not None and self._current.key == key:
            self._current = None
            self.output.close_question()
            reopen = True
        elif any(offer.key == key for offer, _ in self._queue):
            self._queue = deque((offer, at) for offer, at in self._queue if offer.key != key)
        shown = key in self._shown
        self._shown.discard(key)
        eof = key in self._eof_rejected
        self._eof_rejected.discard(key)
        lines: list[str] | None = None
        if (
            finished.result is TransferResult.REJECTED_USER
            and not finished.by_peer
            and (eof or self.stopping)
        ):
            if shown:
                lines = []
            else:
                n = len(finished.info.files)
                s = _peer_label(self._name_of(key.device_id), key.device_id)
                lines = [_rejected_no_answer(n, s) if eof else _rejected_stopping(n, s)]
        self.printer.finished(finished, lines=lines)
        if reopen:
            self._next()


async def run_receive(
    args: argparse.Namespace, lines: Lines, out: TextIO, err: TextIO, *, interrupts: Interrupts | None = None
) -> int:
    """`teleport receive`: nhận file tới khi Ctrl+C (mã 0); lỗi khởi động → 1, tham số sai → 2."""
    interrupts = interrupts if interrupts is not None else Interrupts()
    output = _Output(out, err, bool(getattr(args, "json", False)))
    session = _ReceiveSession(output)
    code = await _supervise(_receive_main(args, lines, output, session), session, output, interrupts)
    if code is not None:
        return code
    output.text("Đã dừng.")
    output.event("stopped")
    return 0


async def _receive_main(
    args: argparse.Namespace, lines: Lines, output: _Output, session: _ReceiveSession
) -> int:
    """Phần việc của `receive` (task con, bị hủy khi Ctrl+C); chỉ trả về khi lỗi khởi động."""
    if not _check_node_args(args, output):
        return 2
    auto_accept = bool(getattr(args, "yes", False))
    raw_dir = getattr(args, "dir", None)
    receive_dir: Path | ReceiveDirChoice = (
        Path(os.path.abspath(os.path.expanduser(raw_dir))) if raw_dir else ReceiveDirChoice.SAVED
    )
    mdns = _mdns_options(args, advertise=True)
    stealth = True if getattr(args, "stealth", False) else None
    delta_sync = False if getattr(args, "no_delta", False) else None
    swarm_enabled = not bool(getattr(args, "no_swarm", False))
    node_cls = _cli_attr("Node", Node)
    node = node_cls(
        _config(args),
        name=getattr(args, "name", None),
        port=getattr(args, "port", None),
        host=getattr(args, "host", _ANY_HOST),
        accept_pairing=False,
        mdns=mdns,
        auto_connect=True,
        stealth=stealth,
        delta_sync=delta_sync,
        swarm_enabled=swarm_enabled,
        on_event=session.on_event,
        receive_dir=receive_dir,
        auto_accept=auto_accept,
        on_transfer_event=session.on_transfer_event,
    )
    session.node = node
    code = await _start_transfer_node(node, output)
    if code is not None:
        return code
    error = node.receive_dir_error
    root = node.transfers.receive_dir
    if error is not None or root is None:
        if error is None:
            error = ReceiveDirUnavailable(default_receive_dir())
        message = receive_dir_error_message(error)
        output.error("receive_dir_error", message[0], extra=message[1:], path=str(error.path))
        return 1
    session.started = True
    addresses = await node.local_addresses()
    port = node.port
    discovery_error = node.discovery_error
    output.event(
        "receiving",
        name=node.name,
        device_id=node.identity.device_id,
        port=port,
        addresses=list(addresses),
        receive_dir=str(root),
        auto_accept=auto_accept,
        discovery=node.discovery_active,
        discovery_error=None if discovery_error is None else _error_text(discovery_error),
        visible=node.visible,
    )
    text = [
        "Teleport đang chờ nhận file.",
        f"  Tên:      {node.name}",
        f"  Mã máy:   {node.identity.device_id[:8]}",
        f"  Lưu vào:  {_printable(str(root))}",
    ]
    if auto_accept:
        text.append("Cảnh báo: đang tự nhận mọi file từ mọi thiết bị đã ghép đôi, không hỏi trước (`--yes`).")
    if not node.visible:
        text.append(_HIDDEN_WARNING)
    if mdns is not None and discovery_error is not None:
        text.append(
            f"Cảnh báo: chưa quảng bá được qua mDNS ({_error_text(discovery_error)}); máy khác vẫn gửi được "
            "bằng `teleport send … --address <IP của máy này>`."
        )
    if not node.store.devices():
        text.append(
            "Máy này chưa ghép đôi với thiết bị nào nên chưa nhận được file. Hãy ghép đôi trước: "
            "`teleport listen` trên một máy, `teleport pair` trên máy kia."
        )
    text.append("Nhấn Ctrl+C để dừng.")
    output.text(*text)
    session.ready()
    if auto_accept:
        await asyncio.Event().wait()
    while True:
        read_at, line = await lines.get()
        session.feed(read_at, line)


def _install_interrupts(loop: asyncio.AbstractEventLoop, interrupts: Interrupts) -> Callable[[], None]:
    """Gắn Ctrl+C vào `interrupts.press` trên loop."""
    previous: list[tuple[int, Any]] = []
    if sys.platform == "win32":

        def handler(signum: int, frame: object) -> None:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(interrupts.press)

        for name in ("SIGINT", "SIGBREAK"):
            sig = getattr(signal, name, None)
            if sig is None:
                continue
            with contextlib.suppress(ValueError, OSError):
                previous.append((sig, signal.signal(sig, handler)))
    else:
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                old = signal.getsignal(sig)
                loop.add_signal_handler(sig, interrupts.press)
            except (ValueError, RuntimeError, OSError):
                continue
            previous.append((sig, old))

    def restore() -> None:
        for sig, old in previous:
            with contextlib.suppress(ValueError, OSError, TypeError):
                signal.signal(sig, old)

    return restore


TransferRunFn = Callable[..., Awaitable[int]]


async def _transfer_main(
    args: argparse.Namespace, run: TransferRunFn, interrupts: Interrupts, *, stdin: bool
) -> int:
    lines: Lines = asyncio.Queue()
    if stdin:
        reader_cls = _cli_attr("StdinReader", StdinReader)
        reader_cls(asyncio.get_running_loop(), lines).start()
    return await run(args, lines, sys.stdout, sys.stderr, interrupts=interrupts)


def _run_transfer_command(args: argparse.Namespace, run: TransferRunFn, *, stdin: bool) -> int:
    """Chạy `send` / `receive` trong event loop riêng, Ctrl+C qua `Interrupts`."""
    interrupts = Interrupts()
    restore: Callable[[], None] = _no_restore
    try:
        with asyncio.Runner() as runner:
            restore = _install_interrupts(runner.get_loop(), interrupts)
            return runner.run(_transfer_main(args, run, interrupts, stdin=stdin))
    finally:
        restore()


def _no_restore() -> None:
    return None
