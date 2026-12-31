"""Kênh keepalive (`ControlChannel` và `_PendingPong`) trên kết nối điều khiển."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from teleport.core.framing import FramingError, encode_message
from teleport.core.keepalive import (
    ACTIVE_DEAD_AFTER,
    ACTIVE_PING_INTERVAL,
    DEAD_AFTER,
    PING_INTERVAL,
    PROBE_DEAD_AFTER,
    Keepalive,
    KeepaliveAction,
)
from teleport.core.messages import (
    MAX_SAFE_INTEGER,
    ConnectionKind,
    Message,
    MessageError,
    Ping,
    Pong,
    UnknownMessageType,
    to_dict,
)
from teleport.net.connection_types import CloseReason, ConnectionLostError

if TYPE_CHECKING:
    from teleport.net.connection import Connection

log = logging.getLogger("teleport.net.connection")


def _lost_reason(conn: Connection) -> CloseReason:
    return CloseReason.LOCAL if conn._close_called else CloseReason.CONNECTION_LOST


async def _after_send_lost(conn: Connection) -> CloseReason:
    """Keepalive / `_pong_loop` gửi hỏng: kết nối hỏng thì kết thúc với lý do mất kết nối.

    Chỉ chiều gửi khóa (máy kia đã đóng gọn, `closed` vẫn False) thì thôi gửi và chờ tới
    khi bị hủy, để vòng đọc trả nốt các message đã đệm rồi kết thúc với `PEER_CLOSED`;
    vòng đọc không chờ socket nữa (EOF đã tới) nên không cần keepalive.
    """
    if conn.closed or not conn._send_closed:
        return _lost_reason(conn)
    await asyncio.get_running_loop().create_future()  # chỉ kết thúc khi `run` hủy task này
    raise AssertionError("không tới được")


class _PendingPong:
    """Ô giữ `t` của `ping` mới nhất chưa trả (protocol mục 2.3).

    `ping` tới dồn thì ghi đè `t`, nên mỗi kết nối có tối đa một `pong` chờ gửi và lũ
    `ping` không làm RAM tăng. Mỗi lần `put` tăng `_gen`; `pong` chỉ tính là đã trả khi
    gửi xong `t` của đúng lần `put` mới nhất (`ping` tới trong lúc đang gửi thì còn chờ).
    """

    __slots__ = ("_gen", "_sent_gen", "_t", "wakeup")

    def __init__(self) -> None:
        self._t = 0
        self._gen = 0  # số lần put
        self._sent_gen = 0  # `_gen` của pong gửi xong gần nhất
        self.wakeup = asyncio.Event()  # được set mỗi lần put

    def put(self, t: int) -> None:
        self._t = t
        self._gen += 1
        self.wakeup.set()

    def take(self) -> tuple[int, int] | None:
        """`(gen, t)` của pong đang chờ; None nếu không có. Không xóa ô: gửi xong mới gọi `sent`."""
        return None if self._gen == self._sent_gen else (self._gen, self._t)

    def sent(self, gen: int) -> None:
        self._sent_gen = max(self._sent_gen, gen)


class ControlChannel:
    """Chạy một kết nối điều khiển: đọc message, trả `pong`, gửi `ping` đúng hạn, phát hiện chết.

    Dùng một lần: `run(on_message)` chạy tới khi kết nối kết thúc và luôn đóng kết nối.
    Ba task con: vòng đọc, keepalive và `_pong_loop`; `pong` gửi ở task riêng để một lần
    gửi lớn đang giữ khóa gửi không chặn vòng đọc.
    """

    def __init__(
        self, conn: Connection, *, ping_interval: float = PING_INTERVAL, dead_after: float = DEAD_AFTER
    ) -> None:
        """`conn.kind` khác CONTROL → ValueError; tham số thời gian kiểm như `Keepalive`."""
        import teleport.net.connection as _conn

        if not isinstance(conn, _conn.Connection):
            raise TypeError("conn phải là Connection")
        if conn.kind not in (ConnectionKind.CONTROL, ConnectionKind.QUICK_CONTROL):
            raise ValueError("ControlChannel chỉ dùng cho kết nối điều khiển")
        Keepalive(0.0, ping_interval=ping_interval, dead_after=dead_after)  # chỉ để kiểm tham số
        self._conn = conn
        self._ping_interval = ping_interval
        self._dead_after = dead_after
        self._started = False
        self._active_mode: Callable[[], bool] | None = None
        self._keepalive: Keepalive | None = None
        self._wakeup: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._last_ping_t: int | None = None
        self._last_ping_at: float = 0.0
        self._rtt_ms: float | None = None

    @property
    def connection(self) -> Connection:
        return self._conn

    @property
    def rtt_ms(self) -> float | None:
        """Độ trễ khứ hồi EWMA (ms) đo từ cặp `ping`/`pong`; None nếu chưa có mẫu."""
        return self._rtt_ms

    def set_active_mode(self, active_mode: Callable[[], bool] | None) -> None:
        """Gắn hàm cho biết có lượt truyền file đang chạy để rút ngắn nhịp keepalive qua Wi-Fi."""
        self._active_mode = active_mode
        self.notify_activity_changed()

    def notify_activity_changed(self) -> None:
        """Đánh thức vòng keepalive khi trạng thái có/hết lượt truyền thay đổi."""
        if self._wakeup is not None:
            self._wakeup.set()

    def probe_now(self, *, deadline_after: float = PROBE_DEAD_AFTER) -> None:
        """Gửi ngay `ping` thăm dò và rút ngắn hạn chờ phản hồi sau khi đổi mạng/thức dậy."""
        ka = self._keepalive
        loop = self._loop
        if ka is None or loop is None or ka.dead:
            return
        ka.probe_now(loop.time(), deadline_after=deadline_after)
        if self._wakeup is not None:
            self._wakeup.set()

    async def run(self, on_message: Callable[[Message], None]) -> CloseReason:
        """Chạy tới khi kết nối kết thúc; trả lý do. Kết nối luôn được đóng khi `run` trả về.

        `on_message` là hàm đồng bộ, được gọi đúng thứ tự nhận cho mọi message hợp lệ (kể
        cả `ping`: `pong` của nó đã được *xếp lịch* cho `_pong_loop` trước khi gọi, nhưng
        có thể chưa gửi); việc lâu thì tự tạo task. `ping` dồn khi `pong` chưa gửi được
        thì gộp: chỉ trả `t` của `ping` mới nhất (protocol mục 2.3). `on_message` raise →
        đóng kết nối rồi raise lại. Nhiều task con cùng xong thì ưu tiên kết quả của vòng
        đọc, rồi keepalive, rồi `_pong_loop`. Lúc dọn, còn `pong` chờ mà kết nối chưa hỏng
        thì gửi nốt rồi mới đóng gọn; cả hai dùng chung một hạn `CLOSE_TIMEOUT` (tổng thời
        gian dọn ≤ `CLOSE_TIMEOUT`), quá hạn thì abort. Gọi lần hai → RuntimeError.
        `ping` / `pong` gửi hỏng vì máy kia đã đóng gọn (chỉ khóa chiều gửi, xem
        `Connection.send`) không kết thúc `run`: vòng đọc giao nốt các message đã đệm rồi
        kết thúc với `PEER_CLOSED`.
        Bị hủy lần nữa trong lúc dọn → abort kết nối ngay; các task con kết thúc ở vòng
        lặp kế tiếp.
        """
        import teleport.net.connection as _conn

        if self._started:
            raise RuntimeError("ControlChannel.run chỉ gọi được một lần")
        self._started = True
        conn = self._conn
        if conn.closed:
            return CloseReason.LOCAL

        loop = asyncio.get_running_loop()
        keepalive = Keepalive(loop.time(), ping_interval=self._ping_interval, dead_after=self._dead_after)
        wakeup = asyncio.Event()
        self._loop = loop
        self._keepalive = keepalive
        self._wakeup = wakeup
        pending = _PendingPong()
        conn._on_sent = lambda: keepalive.sent(loop.time())
        conn._on_received = lambda: keepalive.received(loop.time())
        task_name = _conn._TASK_NAME
        timer = asyncio.create_task(self._keepalive_loop(keepalive, wakeup), name=f"{task_name}.keepalive")
        reader = asyncio.create_task(
            self._read_loop(on_message, pending, keepalive), name=f"{task_name}.reader"
        )
        ponger = asyncio.create_task(self._pong_loop(pending), name=f"{task_name}.pong")
        tasks = (reader, timer, ponger)  # thứ tự ưu tiên kết quả
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            # Vòng đọc đứng đầu vì nó mang lỗi của on_message.
            return next(task for task in tasks if task in done).result()
        finally:
            # Gỡ móc và hủy task trước mọi await: bị hủy thêm lần nữa trong lúc dọn thì
            # keepalive cũng không còn gắn vào kết nối.
            conn._on_sent = None
            conn._on_received = None
            self._keepalive = None
            self._wakeup = None
            self._loop = None
            for task in tasks:
                task.cancel()
            close_timeout = _conn.CLOSE_TIMEOUT
            try:
                await asyncio.wait(tasks)
                # Gửi nốt pong và đóng gọn dùng chung **một** hạn CLOSE_TIMEOUT, để cả việc
                # dọn không lâu hơn thời gian `Listener.close` / node chờ một kết nối.
                async with asyncio.timeout(close_timeout):
                    await self._flush_pong(pending)
                    await conn.close()
            except TimeoutError:
                log.debug("%r: dọn quá %.1f s, abort", conn, close_timeout)
                conn._abort()
            except BaseException:
                # Bị hủy lần nữa trong lúc dọn: không await thêm, đóng ngay rồi để lỗi bay ra.
                # Các task con đã bị hủy và kết thúc ở vòng lặp kế tiếp.
                conn._abort()
                raise

    async def _flush_pong(self, pending: _PendingPong) -> None:
        """Gửi nốt `pong` còn chờ nếu kết nối chưa hỏng; lỗi gửi thì bỏ qua. Hạn do `run` đặt."""
        if pending.take() is None or self._conn.closed:
            return
        try:
            await self._send_pong(pending)
        except ConnectionLostError:
            log.debug("%r: không gửi nốt được pong lúc đóng", self._conn)

    async def _send_pong(self, pending: _PendingPong) -> None:
        """Gửi một `pong`; `t` chỉ được đọc khi đã giữ khóa gửi, nên luôn là `t` mới nhất.

        Chờ khóa trong lúc `ping` mới tới thì pong này mang luôn `t` mới: không bao giờ có
        một pong mang `t` cũ đang chờ khóa cộng một pong chờ nữa. Lỗi gửi → ConnectionLostError.
        """
        claimed: list[int] = []  # `gen` của pong đã lấy ra để gửi

        def frame() -> bytes | None:
            item = pending.take()
            if item is None:
                return None
            gen, t = item
            claimed.append(gen)
            return encode_message(to_dict(Pong(t=t)))

        await self._conn._send_frame(frame)
        if claimed:
            pending.sent(claimed[0])

    async def _keepalive_loop(self, keepalive: Keepalive, wakeup: asyncio.Event) -> CloseReason:
        loop = asyncio.get_running_loop()
        while True:
            now = loop.time()
            if self._active_mode is not None:
                active = False
                try:
                    active = bool(self._active_mode())
                except Exception:
                    active = False
                if active:
                    eff_ping = min(self._ping_interval, ACTIVE_PING_INTERVAL)
                    eff_dead = min(self._dead_after, ACTIVE_DEAD_AFTER)
                else:
                    eff_ping = self._ping_interval
                    eff_dead = self._dead_after
                if eff_ping < eff_dead:
                    keepalive.set_intervals(now, ping_interval=eff_ping, dead_after=eff_dead)
            action = keepalive.poll(now)
            if action is KeepaliveAction.DEAD:
                log.debug("%r: không nhận được gì, keepalive coi là mất", self._conn)
                return CloseReason.KEEPALIVE
            if action is KeepaliveAction.SEND_PING:
                t = int(time.monotonic() * 1000) % (MAX_SAFE_INTEGER + 1)
                self._last_ping_t = t
                self._last_ping_at = loop.time()
                try:
                    await self._conn.send(Ping(t=t))
                except ConnectionLostError:
                    return await _after_send_lost(self._conn)
                continue
            wakeup.clear()
            delay = max(0.0, keepalive.next_wakeup() - loop.time())
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(wakeup.wait(), timeout=delay)

    async def _pong_loop(self, pending: _PendingPong) -> CloseReason:
        """Gửi `pong` cho `ping` mới nhất chưa trả; chỉ kết thúc khi gửi thất bại."""
        while True:
            await pending.wakeup.wait()
            pending.wakeup.clear()
            if pending.take() is None:
                continue
            try:
                await self._send_pong(pending)
            except ConnectionLostError:
                return await _after_send_lost(self._conn)

    async def _read_loop(
        self, on_message: Callable[[Message], None], pending: _PendingPong, keepalive: Keepalive
    ) -> CloseReason:
        conn = self._conn
        loop = asyncio.get_running_loop()
        while True:
            try:
                msg = await conn.receive()
            except ConnectionLostError:
                return _lost_reason(conn)
            except UnknownMessageType as e:
                # Bản mới hơn gửi message mới: bỏ qua (protocol mục 3.3). Cắt ngắn vì `type` do máy kia đặt.
                log.debug("%r: bỏ qua %.80s", conn, e)
                continue
            except (FramingError, MessageError) as e:
                log.debug("%r: lỗi giao thức (%s), đóng", conn, type(e).__name__)
                return CloseReason.PROTOCOL_ERROR
            if msg is None:
                return CloseReason.PEER_CLOSED
            if isinstance(msg, Ping):
                pending.put(msg.t)  # xếp lịch pong trước on_message; không await ở đây
            elif isinstance(msg, Pong) and self._last_ping_t is not None and msg.t == self._last_ping_t:
                sample_ms = max(0.0, (loop.time() - self._last_ping_at) * 1000.0)
                self._rtt_ms = keepalive.record_rtt(sample_ms)
                self._last_ping_t = None
            on_message(msg)
