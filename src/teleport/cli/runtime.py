"""Vòng đời chạy lệnh bất đồng bộ, đọc `stdin` và điều phối tín hiệu cho CLI."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Coroutine
from typing import TYPE_CHECKING, Any, TextIO

from teleport.app import node as app_node
from teleport.app.node import ConfigDirError, MdnsOptions, Node, NodeEvent, ReceiveDirUnavailable
from teleport.cli.messages import (
    _ANY_HOST,
    _NODE_LOCKED_HINT,
    _STOPPING,
    _config,
    _config_dir_error,
    _Output,
    _print_event,
    _valid_host,
    receive_dir_error_message,
)
from teleport.core.messages import MessageError, validate_device_name
from teleport.lock import NodeLockedError
from teleport.trust.identity import IdentityError
from teleport.trust.store import TrustStoreError

if TYPE_CHECKING:
    from teleport.cli.pair import _Prompter

log = logging.getLogger("teleport.cli")


# (time.perf_counter() lúc đọc, dòng không kèm "\n"); dòng None = EOF
Lines = asyncio.Queue[tuple[float, str | None]]


_MAX_QUEUED_LINES = 100  # hàng đợi stdin đầy thì bỏ dòng mới (người dùng gõ dồn)


_MAX_LINE_BYTES = 4096  # dòng dài hơn bị bỏ (không giữ trong RAM)


# Console Windows: Ctrl+C làm lần đọc stdin đang chờ trả 0 byte, trông như EOF. Chờ một
# chút trước khi báo EOF để lệnh hủy (Ctrl+C) tới trước, thay vì bị coi là “từ chối”.
_TTY_EOF_DELAY = 0.3


_YES = frozenset({"c", "co", "y", "yes"})


_NO = frozenset({"k", "khong", "n", "no"})


def _mdns_options(args: argparse.Namespace, *, advertise: bool) -> MdnsOptions | None:
    """Luật bật mDNS: có `--mdns-interface`, hoặc nghe trên mọi địa chỉ (`--host` mặc định)."""
    interfaces = getattr(args, "mdns_interface", None)
    if interfaces:
        advertised = tuple(getattr(args, "advertise_address", None) or ()) or None
        return MdnsOptions(advertise=advertise, interfaces=tuple(interfaces), advertise_addresses=advertised)
    if getattr(args, "host", _ANY_HOST) == _ANY_HOST:
        return MdnsOptions(advertise=advertise)
    return None


def _make_node(
    args: argparse.Namespace,
    output: _Output,
    prompter: _Prompter,
    *,
    accept_pairing: bool,
    mdns: MdnsOptions | None = None,
    auto_connect: bool = True,
    on_event: Callable[[NodeEvent], None] | None = None,
) -> Node | int:
    """Tạo `Node` từ tham số dòng lệnh; tham số sai → mã thoát 2 (đã in lỗi)."""
    import teleport.cli as _cli

    host = getattr(args, "host", _ANY_HOST)
    if not _valid_host(host):
        output.error("invalid_address", f"Địa chỉ lắng nghe không hợp lệ: {host!r}")
        return 2
    try:
        node = _cli.Node(
            _config(args),
            name=getattr(args, "name", None),
            port=getattr(args, "port", None),
            host=host,
            accept_pairing=accept_pairing,
            on_pairing_prompt=prompter.on_prompt,
            on_pairing_finished=prompter.on_finished,
            mdns=mdns,
            auto_connect=auto_connect,
            on_event=on_event,
        )
    except MessageError as e:
        output.error("invalid_name", f"Tên thiết bị không hợp lệ: {e}")
        return 2
    except ValueError as e:
        output.error("invalid_address", f"Cổng không hợp lệ: {e}")
        return 2
    prompter.node = node
    return node


async def _start(node: Node, output: _Output) -> int | None:
    """`node.start()`; lỗi → in lỗi, trả mã thoát. Thành công → None."""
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
    except OSError as e:  # Node.start: OSError còn lại chỉ đến từ cổng lắng nghe
        output.error("port_unavailable", f"Không mở được cổng để lắng nghe: {e}")
        return 1
    return None


class _EventPrinter:
    """In `NodeEvent` của `listen`; giữ lại các sự kiện tới trước khi in xong phần đầu."""

    def __init__(self, output: _Output) -> None:
        self._output = output
        self._pending: list[NodeEvent] | None = []

    def __call__(self, event: NodeEvent) -> None:
        if self._pending is not None:
            self._pending.append(event)
        else:
            _print_event(self._output, event)

    def ready(self) -> None:
        pending, self._pending = self._pending, None
        for event in pending or ():
            _print_event(self._output, event)


class StdinReader:
    """Thread daemon tên "teleport-stdin": os.read(fd, 1024), tách dòng, giải mã UTF-8 errors="replace",
    đưa (time.perf_counter(), dòng) vào `lines` qua loop.call_soon_threadsafe. EOF/lỗi → (ts, None) rồi dừng.
    Hàng đợi đã có ≥ 100 mục thì bỏ dòng mới. Loop đã đóng (RuntimeError) → thread dừng.
    stdin là None hoặc không có fileno → đưa (ts, None) ngay."""

    def __init__(self, loop: asyncio.AbstractEventLoop, lines: Lines) -> None:
        self._loop = loop
        self._lines = lines

    def start(self) -> None:
        try:
            fd = sys.stdin.fileno() if sys.stdin is not None else None
        except (AttributeError, OSError, ValueError):  # pytest thay stdin bằng object không có fileno
            fd = None
        if fd is None:
            self._post(None)
            return
        threading.Thread(target=self._run, args=(fd,), name="teleport-stdin", daemon=True).start()

    def _run(self, fd: int) -> None:
        buf = bytearray()
        skipping = False  # đang bỏ phần còn lại của một dòng quá dài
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
            return  # EOF luôn được đưa vào, để lời hỏi không treo
        self._lines.put_nowait((read_at, text))


def _isatty(fd: int) -> bool:
    try:
        return os.isatty(fd)
    except OSError:
        return False


RunFn = Callable[[argparse.Namespace, Lines, TextIO, TextIO], Awaitable[int]]


async def _main(args: argparse.Namespace, run: RunFn) -> int:
    import teleport.cli as _cli

    loop = asyncio.get_running_loop()
    lines: Lines = asyncio.Queue()
    _cli.StdinReader(loop, lines).start()
    restore = _handle_ctrl_break(loop, asyncio.current_task())
    try:
        return await run(args, lines, sys.stdout, sys.stderr)
    finally:
        restore()


def _handle_ctrl_break(loop: asyncio.AbstractEventLoop, task: asyncio.Task | None) -> Callable[[], None]:
    """Windows: Ctrl+Break (SIGBREAK) hủy lệnh như Ctrl+C. Trả hàm khôi phục handler cũ."""
    sig = getattr(signal, "SIGBREAK", None)
    if sig is None or task is None:
        return lambda: None

    def handler(signum: int, frame: object) -> None:
        loop.call_soon_threadsafe(task.cancel)

    try:
        previous = signal.signal(sig, handler)
    except (ValueError, OSError):  # không ở thread chính
        return lambda: None

    def restore() -> None:
        signal.signal(sig, previous)

    return restore


def _run_async(args: argparse.Namespace, run: RunFn) -> int | None:
    """Chạy lệnh trong event loop riêng; bị hủy (Ctrl+C, Ctrl+Break) → None."""
    with asyncio.Runner() as runner:
        try:
            return runner.run(_main(args, run))
        except (KeyboardInterrupt, asyncio.CancelledError):
            return None


class Interrupts:
    """Ctrl+C của `send` / `receive`: lần đầu đặt `stop` (dừng có trật tự), lần hai đặt `hard`.

    Handler tín hiệu chỉ gọi `press()` trên event loop (bẫy tín hiệu ở docstring module); test
    gọi `press()` trực tiếp.
    """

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
        self.stopping = False  # đã có Ctrl+C lần đầu: không mở lời hỏi mới

    def on_stop(self) -> None:
        """Ctrl+C lần đầu (trước khi in “Đang dừng…”)."""
        self.stopping = True

    def after_stopping(self) -> None:
        """Đã in “Đang dừng…”, trước khi hủy task làm việc và đóng node."""


async def _close_node(node: Node, interrupts: Interrupts) -> None:
    """`node.close()` có trật tự trong task riêng (không bị hủy), tối đa `close_time_limit()` giây.

    Ctrl+C lần hai hay hết hạn → hủy `close()`: nó tự hủy cứng mọi thứ còn lại rồi nhả khóa.
    """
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
    """Chạy `work` tới khi xong hoặc tới lần Ctrl+C đầu (in “Đang dừng…”, hủy `work`), rồi đóng node.

    Trả mã thoát của `work`; None nếu bị dừng trước khi `work` xong. Lệnh bị hủy từ ngoài
    (test) vẫn đóng node trước khi CancelledError bay ra.
    """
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
    except OSError as e:  # Node.start: OSError còn lại chỉ đến từ cổng lắng nghe
        output.error("port_unavailable", f"Không mở được cổng để lắng nghe: {e}")
        return 1
    return None


def _install_interrupts(loop: asyncio.AbstractEventLoop, interrupts: Interrupts) -> Callable[[], None]:
    """Gắn Ctrl+C (POSIX: SIGINT, SIGTERM; Windows: SIGINT, SIGBREAK) vào `interrupts.press` trên loop.

    Gọi trước `runner.run`; trả hàm khôi phục handler cũ, gọi sau khi đóng Runner. Không ở thread
    chính thì không gắn gì.
    """
    previous: list[tuple[int, Any]] = []
    if sys.platform == "win32":

        def handler(signum: int, frame: object) -> None:
            with contextlib.suppress(RuntimeError):  # loop đã đóng
                loop.call_soon_threadsafe(interrupts.press)

        for name in ("SIGINT", "SIGBREAK"):
            sig = getattr(signal, name, None)
            if sig is None:
                continue
            with contextlib.suppress(ValueError, OSError):  # không ở thread chính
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
    import teleport.cli as _cli

    lines: Lines = asyncio.Queue()
    if stdin:
        _cli.StdinReader(asyncio.get_running_loop(), lines).start()
    return await run(args, lines, sys.stdout, sys.stderr, interrupts=interrupts)


def _run_transfer_command(args: argparse.Namespace, run: TransferRunFn, *, stdin: bool) -> int:
    """Chạy `send` / `receive` trong event loop riêng, Ctrl+C qua `Interrupts` (docstring module)."""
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
