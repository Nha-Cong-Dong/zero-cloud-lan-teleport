"""Phiên kết nối dữ liệu bền vững (`stream-v1`) và đa luồng TCP (`multi-stream-v1`) ở tầng `app`.

- `_StreamSendSession`: đọc đĩa tuần tự 1 nguồn với đọc trước + bảo vệ độ lệch (`MAX_REORDER_WINDOW`),
  phân phối khối theo kiểu work-stealing cho `1..K` worker TCP dùng khung `0x04` (`write_stream_block`).
- `_StreamRecvSession`: `1..K` worker đọc khối `0x04` gối đầu với `to_thread(_sha256)`, gom qua bộ đệm
  sắp thứ tự `_FileReorder` có trần bộ nhớ dùng chung `TOTAL_INFLIGHT_BLOCKS` (16 MiB), rồi giao vào
  `TransferEngine.stream_block_received` theo đúng thứ tự khối tăng dần để `PartFile.write_at` luôn tuần tự.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from teleport.app import sources
from teleport.app.diskio import DiskJob, DiskTimeout
from teleport.app.sources import SourceChanged, SourceReader
from teleport.app.transfers_data import _acquire_send_slot, _close_reader, _record_sent_bytes
from teleport.app.transfers_types import (
    _DataSlot,
    _error_label,
    _job_result,
    _JobDropped,
    _sha256,
)
from teleport.core.blocks import BLOCK_SIZE, BlockError, StreamBlockHeader
from teleport.core.compression import ZSTD_AVAILABLE, AdaptiveCompressor
from teleport.core.messages import CAP_ZSTD_V1, DataStreamOpen
from teleport.core.transfer import (
    MAX_REORDER_WINDOW,
    STREAM_OPEN_STAGGER,
    STREAM_STALL_TIMEOUT,
    TOTAL_INFLIGHT_BLOCKS,
    CloseDataStreams,
    Direction,
    OpenDataStream,
    StreamRecvReady,
    StreamSendFile,
    TransferKey,
)
from teleport.net.connection import (
    Connection,
    ConnectionLostError,
    IdentityMismatch,
    ValidatedFileSizes,
    VersionMismatch,
)

if TYPE_CHECKING:
    from teleport.app.transfers import TransferManager

log = logging.getLogger("teleport.app.transfers")

# (file_index, block_index, payload, sha256)
_SendItem = tuple[int, int, bytes | bytearray, bytes]

# Trần hàng đọc trước bên gửi cho `stream-v1`/`multi-stream-v1`.
STREAM_READY_QUEUE_BLOCKS = 8
_SEND_READAHEAD = 2  # số khối đọc trước tối đa cho tệp lớn để nuôi đủ 3 luồng TCP


@dataclass(slots=True, eq=False)
class _FileReorder:
    """Bộ đệm sắp thứ tự khối cho một file ở bên nhận (đảm bảo ghi đĩa tuần tự tuyệt đối)."""

    file_index: int
    size: int
    missing: deque[int]
    missing_set: set[int]
    buf: dict[int, tuple[bytes | bytearray, bytes]] = field(default_factory=dict)


@dataclass(slots=True, eq=False)
class _StreamSendSession:
    device_id: str
    transfer_id: str
    seq: int = 0
    closed: bool = False
    target_streams: int = 1
    conns: dict[int, Connection] = field(default_factory=dict)
    conn_dones: dict[int, asyncio.Event] = field(default_factory=dict)
    opened_ids: set[int] = field(default_factory=set)
    file_queue: deque[StreamSendFile] = field(default_factory=deque)
    file_wake: asyncio.Event = field(default_factory=asyncio.Event)
    retry_queue: deque[_SendItem] = field(default_factory=deque)
    ready_queue: deque[_SendItem] = field(default_factory=deque)
    send_wake: asyncio.Event = field(default_factory=asyncio.Event)
    inflight: dict[int, set[int]] = field(default_factory=dict)
    skew_wake: asyncio.Event = field(default_factory=asyncio.Event)
    reader_task: asyncio.Task[None] | None = None
    worker_tasks: dict[int, asyncio.Task[None]] = field(default_factory=dict)
    opener_tasks: set[asyncio.Task[None]] = field(default_factory=set)
    compressor: AdaptiveCompressor | None = None


@dataclass(slots=True, eq=False)
class _StreamRecvSession:
    device_id: str
    transfer_id: str
    file_sizes: ValidatedFileSizes
    seq: int = 0
    closed: bool = False
    target_streams: int = 1
    conns: dict[int, Connection] = field(default_factory=dict)
    conn_dones: dict[int, asyncio.Event] = field(default_factory=dict)
    opened_ids: set[int] = field(default_factory=set)
    reorders: dict[int, _FileReorder] = field(default_factory=dict)
    reorder_count: int = 0
    active_reads: int = 0
    active_hashes: int = 0
    last_progress: float = 0.0
    had_stream_drop: bool = False
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    worker_tasks: dict[int, asyncio.Task[None]] = field(default_factory=dict)
    opener_tasks: set[asyncio.Task[None]] = field(default_factory=set)
    stall_task: asyncio.Task[None] | None = None


def _get_or_create_send_session(
    self: TransferManager, device_id: str, transfer_id: str
) -> _StreamSendSession:
    pair = (device_id, transfer_id)
    session = self._stream_sends.get(pair)
    if session is None or session.closed:
        compressor: AdaptiveCompressor | None = None
        if ZSTD_AVAILABLE and CAP_ZSTD_V1 in self._peer_caps.get(device_id, ()):
            files = self._sources.get(pair)
            if files:
                compressor = AdaptiveCompressor([(s.entry.name, s.entry.size) for s in files])
        session = _StreamSendSession(device_id=device_id, transfer_id=transfer_id, compressor=compressor)
        self._stream_sends[pair] = session
    return session


def _get_or_create_recv_session(
    self: TransferManager, device_id: str, transfer_id: str
) -> _StreamRecvSession | None:
    pair = (device_id, transfer_id)
    session = self._stream_recvs.get(pair)
    if session is not None and not session.closed:
        return session
    offer = self._engine.offer_of(TransferKey(device_id, Direction.RECEIVE, transfer_id))
    if offer is None:
        return None
    session = _StreamRecvSession(
        device_id=device_id,
        transfer_id=transfer_id,
        file_sizes=ValidatedFileSizes([f.size for f in offer.files]),
        last_progress=self._loop.time(),
    )
    self._stream_recvs[pair] = session
    return session


def _notify_stream_recv_room(self: TransferManager, pair: tuple[str, str]) -> None:
    """Đánh thức phiên nhận luồng khi `_DiskLane` vừa ghi xong một khối."""
    session = self._stream_recvs.get(pair)
    if session is not None and not session.closed:
        session.wake.set()


def _remaining_unread_blocks(session: _StreamRecvSession) -> int:
    """Số khối còn chờ từ mạng mà chưa nằm trong `buf` và chưa được worker nào đọc xong để băm.

    Chú ý: KHÔNG trừ `session.active_reads` vì với đa luồng TCP (`multi-stream-v1`), bên nhận
    không biết khối kế tiếp sẽ đến trên socket nào — trừ `active_reads` sẽ chặn worker trên luồng
    đang giữ khối cuối gây deadlock chờ `IdleTimeout` 30 s.
    """
    needed = sum(max(0, len(rb.missing) - len(rb.buf)) for rb in session.reorders.values())
    return max(0, needed - session.active_hashes)


def _has_stream_budget(
    self: TransferManager, session: _StreamRecvSession, pair: tuple[str, str], *, extra: int = 0
) -> bool:
    import teleport.app.transfers as _transfers

    lane = self._lanes.get(pair)
    pending_w = 0 if (lane is None or lane.failed or lane.closing) else lane.pending_writes
    cap = _transfers.WRITE_QUEUE_BLOCKS
    used = session.reorder_count + pending_w + session.active_hashes + session.active_reads + extra
    if pending_w == 0 and session.reorder_count > 0:
        cap = max(cap, TOTAL_INFLIGHT_BLOCKS)
    return used < cap


async def _wait_stream_budget(
    self: TransferManager, session: _StreamRecvSession, conn: Connection, *, extra: int = 0
) -> None:
    pair = (session.device_id, session.transfer_id)
    while not session.closed and not conn.closed:
        if _remaining_unread_blocks(session) > 0 and _has_stream_budget(self, session, pair, extra=extra):
            return
        session.wake.clear()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(session.wake.wait(), timeout=0.5)


def _is_control_client(self: TransferManager, device_id: str) -> bool:
    ctl = self._controls.get(device_id)
    return ctl is not None and not ctl.conn.is_server


def _maybe_open_extra_streams(
    self: TransferManager,
    session: _StreamSendSession | _StreamRecvSession,
    *,
    is_send: bool,
) -> None:
    """Mở rải các luồng phụ `1..target_streams-1` (cách nhau `STREAM_OPEN_STAGGER`) trên phía client."""
    if session.closed or self._closing or session.seq <= 0:
        return
    if session.target_streams <= 1 or not _is_control_client(self, session.device_id):
        return
    if 0 not in session.conns:
        return
    if is_send and self._bucket is not None:
        return
    ctl = self._controls.get(session.device_id)
    if ctl is None:
        return
    for sid in range(1, session.target_streams):
        if sid in session.opened_ids or sid in session.conns:
            continue
        session.opened_ids.add(sid)
        delay = sid * STREAM_OPEN_STAGGER
        msg = DataStreamOpen(session.transfer_id, sid, session.seq)
        task = self._spawn(
            _open_stream_conn_task(
                self,
                session.device_id,
                ctl.control_id,
                msg,
                delay=delay,
                is_primary=False,
                is_send=is_send,
            ),
            f"transfer-stream-open {session.transfer_id[:8]}-{sid}",
        )
        session.opener_tasks.add(task)
        task.add_done_callback(session.opener_tasks.discard)


def _handle_open_data_stream(self: TransferManager, a: OpenDataStream) -> None:
    """Thực thi hành động `OpenDataStream` (luồng chính `stream_id = 0`) từ phía client."""
    ctl = self._controls.get(a.device_id)
    device = self._store.get(a.device_id)
    if self._closing or ctl is None or ctl.control_id != a.control_id or device is None:
        self._call(self._engine.outgoing_stream_failed, a.device_id, a.control_id, a.message)
        return
    pair = (a.device_id, a.message.transfer_id)
    is_send = (
        pair in self._sources
        or self._engine.info(TransferKey(a.device_id, Direction.SEND, a.message.transfer_id)) is not None
    )
    if is_send:
        session: _StreamSendSession | _StreamRecvSession | None = _get_or_create_send_session(
            self, a.device_id, a.message.transfer_id
        )
    else:
        session = _get_or_create_recv_session(self, a.device_id, a.message.transfer_id)
    if session is None:
        self._call(self._engine.outgoing_stream_failed, a.device_id, a.control_id, a.message)
        return
    session.seq = a.message.seq
    session.opened_ids.add(a.message.stream_id)
    task = self._spawn(
        _open_stream_conn_task(
            self,
            a.device_id,
            a.control_id,
            a.message,
            delay=0.0,
            is_primary=a.message.stream_id == 0,
            is_send=is_send,
        ),
        f"transfer-stream-open {a.message.transfer_id[:8]}-{a.message.stream_id}",
    )
    session.opener_tasks.add(task)
    task.add_done_callback(session.opener_tasks.discard)


async def _open_stream_conn_task(
    self: TransferManager,
    device_id: str,
    control_id: int,
    opening: DataStreamOpen,
    *,
    delay: float,
    is_primary: bool,
    is_send: bool,
) -> None:
    import teleport.app.transfers as _transfers

    if delay > 0.0:
        await asyncio.sleep(delay)
    ctl = self._controls.get(device_id)
    device = self._store.get(device_id)
    if self._closing or ctl is None or ctl.control_id != control_id or device is None:
        if is_primary:
            self._call(self._engine.outgoing_stream_failed, device_id, control_id, opening)
        return
    peer = ctl.conn.peer
    try:
        conn = await _transfers.open_data(
            peer.address, peer.port, self._identity, self._hello, device.cert_pem, opening
        )
    except (IdentityMismatch, VersionMismatch) as e:
        log.warning("kết nối dữ liệu tới %s: %s, đóng kết nối điều khiển", device_id[:8], type(e).__name__)
        ctl_now = self._controls.get(device_id)
        if ctl_now is not None and ctl_now.control_id == control_id:
            ctl_now.conn.abort()
        if is_primary:
            self._call(self._engine.outgoing_stream_failed, device_id, control_id, opening)
        return
    except (ValueError, TypeError):
        log.exception("lỗi khi mở luồng dữ liệu tới %s", device_id[:8])
        if is_primary:
            self._call(self._engine.outgoing_stream_failed, device_id, control_id, opening)
        return
    except Exception as e:
        log.debug(
            "mở luồng dữ liệu %s#%d tới %s thất bại (%s)",
            opening.transfer_id[:8],
            opening.stream_id,
            device_id[:8],
            type(e).__name__,
        )
        if is_primary:
            self._call(self._engine.outgoing_stream_failed, device_id, control_id, opening)
        return
    if self._closing:
        conn.abort()
        if is_primary:
            self._call(self._engine.outgoing_stream_failed, device_id, control_id, opening)
        return
    ctl_now = self._controls.get(device_id)
    if ctl_now is None or ctl_now.control_id != control_id:
        conn.abort()
        if is_primary:
            self._call(self._engine.outgoing_stream_failed, device_id, control_id, opening)
        return
    done = _attach_stream_conn(self, device_id, opening, conn)
    if done is None:
        conn.abort()
        if is_primary:
            self._call(self._engine.outgoing_stream_failed, device_id, control_id, opening)
        return
    if is_primary:
        self._call(self._engine.outgoing_stream_opened, device_id, control_id, opening)
        pair = (device_id, opening.transfer_id)
        sess: _StreamSendSession | _StreamRecvSession | None = (
            self._stream_sends.get(pair) if is_send else self._stream_recvs.get(pair)
        )
        if sess is not None:
            _maybe_open_extra_streams(self, sess, is_send=is_send)
    await done.wait()


async def _serve_stream_data(self: TransferManager, conn: Connection, opening: DataStreamOpen) -> None:
    """Xử lý kết nối `DataStreamOpen` đi vào ở phía server."""
    if self._closing or conn.peer.cert is None:
        conn.abort()
        return
    device_id = conn.peer.cert.device_id
    done = _attach_stream_conn(self, device_id, opening, conn)
    if done is None:
        conn.abort()
        return
    try:
        await done.wait()
    finally:
        if not conn.closed:
            conn.abort()


def _attach_stream_conn(
    self: TransferManager,
    device_id: str,
    opening: DataStreamOpen,
    conn: Connection,
) -> asyncio.Event | None:
    """Gắn kết nối `DataStreamOpen` vào đúng phiên gửi hoặc phiên nhận của lượt."""
    tid = opening.transfer_id
    sid = opening.stream_id
    send_info = self._engine.info(TransferKey(device_id, Direction.SEND, tid))
    recv_info = self._engine.info(TransferKey(device_id, Direction.RECEIVE, tid))

    if send_info is not None:
        session_s = _get_or_create_send_session(self, device_id, tid)
        if session_s.seq and opening.seq < session_s.seq:
            return None
        session_s.seq = max(session_s.seq, opening.seq)
        old_conn = session_s.conns.pop(sid, None)
        old_done = session_s.conn_dones.pop(sid, None)
        old_worker = session_s.worker_tasks.pop(sid, None)
        if old_worker is not None and not old_worker.done():
            old_worker.cancel()
        if old_conn is not None:
            old_conn.abort()
        if old_done is not None:
            old_done.set()
        done = asyncio.Event()
        session_s.conns[sid] = conn
        session_s.conn_dones[sid] = done
        worker = self._spawn(
            _send_stream_worker(self, session_s, sid, conn, done),
            f"transfer-stream-send {tid[:8]}-{sid}",
        )
        session_s.worker_tasks[sid] = worker
        return done

    if recv_info is not None:
        session_r = _get_or_create_recv_session(self, device_id, tid)
        if session_r is None:
            return None
        if session_r.seq and opening.seq < session_r.seq:
            return None
        session_r.seq = max(session_r.seq, opening.seq)
        old_conn = session_r.conns.pop(sid, None)
        old_done = session_r.conn_dones.pop(sid, None)
        old_worker = session_r.worker_tasks.pop(sid, None)
        if old_worker is not None and not old_worker.done():
            old_worker.cancel()
        if old_conn is not None:
            old_conn.abort()
        if old_done is not None:
            old_done.set()
        done = asyncio.Event()
        session_r.conns[sid] = conn
        session_r.conn_dones[sid] = done
        worker = self._spawn(
            _recv_stream_worker(self, session_r, sid, conn, done),
            f"transfer-stream-recv {tid[:8]}-{sid}",
        )
        session_r.worker_tasks[sid] = worker
        if session_r.stall_task is None or session_r.stall_task.done():
            session_r.stall_task = self._spawn(
                _recv_stall_watchdog(self, session_r),
                f"transfer-stream-watch {tid[:8]}",
            )
        return done

    return None


def _handle_stream_send_file(self: TransferManager, a: StreamSendFile) -> None:
    if self._closing:
        return
    session = _get_or_create_send_session(self, a.device_id, a.transfer_id)
    if session.seq == 0:
        session.seq = a.seq
    session.target_streams = max(session.target_streams, a.streams)
    session.file_queue.append(a)
    session.file_wake.set()
    if session.reader_task is None or session.reader_task.done():
        session.reader_task = self._spawn(
            _send_reader_loop(self, session),
            f"transfer-stream-read {a.transfer_id[:8]}",
        )
    _maybe_open_extra_streams(self, session, is_send=True)


def _handle_stream_recv_ready(self: TransferManager, a: StreamRecvReady) -> None:
    if self._closing:
        return
    session = _get_or_create_recv_session(self, a.device_id, a.transfer_id)
    if session is None:
        return
    session.target_streams = max(session.target_streams, a.streams)
    miss = list(a.have.missing())
    rb = session.reorders.get(a.file_index)
    if rb is None:
        session.reorders[a.file_index] = _FileReorder(
            file_index=a.file_index,
            size=a.size,
            missing=deque(miss),
            missing_set=set(miss),
        )
    else:
        # Đặt lại danh sách khối thiếu khi Resume mới chạy (sau sự cố, delta, hoặc mất khối)
        session.reorder_count -= len(rb.buf)
        rb.buf.clear()
        rb.missing = deque(miss)
        rb.missing_set = set(miss)
    session.last_progress = self._loop.time()
    session.wake.set()
    if miss and (session.stall_task is None or session.stall_task.done()):
        session.stall_task = self._spawn(
            _recv_stall_watchdog(self, session),
            f"transfer-stream-watch {a.transfer_id[:8]}",
        )
    _maybe_open_extra_streams(self, session, is_send=False)


def _handle_close_data_streams(self: TransferManager, a: CloseDataStreams) -> None:
    _close_stream_pair(self, (a.device_id, a.transfer_id), before_seq=a.before_seq)


def _close_stream_pair(
    self: TransferManager, pair: tuple[str, str], *, before_seq: int | None = None
) -> None:
    send_s = self._stream_sends.get(pair)
    if send_s is not None and (before_seq is None or send_s.seq < before_seq):
        self._stream_sends.pop(pair, None)
        _teardown_send_session(send_s)
    recv_s = self._stream_recvs.get(pair)
    if recv_s is not None and (before_seq is None or recv_s.seq < before_seq):
        self._stream_recvs.pop(pair, None)
        _teardown_recv_session(recv_s)


def _close_all_streams(self: TransferManager, device_id: str | None = None) -> None:
    for pair in list(self._stream_sends):
        if device_id is None or pair[0] == device_id:
            _teardown_send_session(self._stream_sends.pop(pair))
    for pair in list(self._stream_recvs):
        if device_id is None or pair[0] == device_id:
            _teardown_recv_session(self._stream_recvs.pop(pair))


def _teardown_send_session(session: _StreamSendSession) -> None:
    if session.closed:
        return
    session.closed = True
    session.file_wake.set()
    session.skew_wake.set()
    session.send_wake.set()
    for conn in list(session.conns.values()):
        conn.abort()
    session.conns.clear()
    for done in list(session.conn_dones.values()):
        done.set()
    session.conn_dones.clear()
    for task in list(session.opener_tasks):
        task.cancel()
    session.opener_tasks.clear()
    if session.reader_task is not None:
        session.reader_task.cancel()
    for task in list(session.worker_tasks.values()):
        task.cancel()
    session.worker_tasks.clear()
    session.file_queue.clear()
    session.retry_queue.clear()
    session.ready_queue.clear()


def _teardown_recv_session(session: _StreamRecvSession) -> None:
    if session.closed:
        return
    session.closed = True
    session.wake.set()
    for conn in list(session.conns.values()):
        conn.abort()
    session.conns.clear()
    for done in list(session.conn_dones.values()):
        done.set()
    session.conn_dones.clear()
    for task in list(session.opener_tasks):
        task.cancel()
    session.opener_tasks.clear()
    if session.stall_task is not None:
        session.stall_task.cancel()
    for task in list(session.worker_tasks.values()):
        task.cancel()
    session.worker_tasks.clear()
    session.reorders.clear()
    session.reorder_count = 0


async def _send_reader_loop(self: TransferManager, session: _StreamSendSession) -> None:
    """Đọc đĩa tuần tự qua từng file trong `file_queue` và cấp khối cho các worker TCP."""
    import teleport.app.transfers as _transfers

    pair = (session.device_id, session.transfer_id)
    try:
        while not session.closed and not self._closing:
            if not session.file_queue:
                session.file_wake.clear()
                if session.closed:
                    break
                await session.file_wake.wait()
                continue
            action = session.file_queue.popleft()
            files = self._sources.get(pair)
            if files is None or not 0 <= action.file_index < len(files):
                continue
            source = files[action.file_index]
            open_job: DiskJob[SourceReader] | None = None
            ahead_jobs: deque[tuple[int, DiskJob[tuple[bytes | bytearray, bytes]]]] = deque()
            small_job: DiskJob[tuple[bytes, bytes]] | None = None
            unpatched_source = (
                sources.SourceReader.open == sources._ORIG_SOURCE_OPEN
                and sources.SourceReader.read_block is sources._ORIG_SOURCE_READ_BLOCK
            )
            try:
                # Đường đi nhanh 1-shot cho tệp nhỏ ≤ 1 MiB chưa có khối nào: gộp mở/stat/đọc/băm/đóng
                # vào đúng 1 lệnh DiskExecutor thay vì 4 lượt qua vòng lặp sự kiện.
                if (
                    unpatched_source
                    and not source.entry.is_dir
                    and 0 < source.entry.size <= BLOCK_SIZE
                    and action.have.count() == 0
                ):
                    small_job = self._executor.submit(sources.read_small_file_once, source.path, source.entry)
                    payload, digest = await _job_result(small_job, _transfers.DISK_OP_TIMEOUT)
                    small_job = None
                    if session.closed:
                        break
                    while not session.closed and len(session.ready_queue) >= STREAM_READY_QUEUE_BLOCKS:
                        session.skew_wake.clear()
                        await session.skew_wake.wait()
                    if session.closed:
                        break
                    session.inflight.setdefault(action.file_index, set()).add(0)
                    session.ready_queue.append((action.file_index, 0, payload, digest))
                    session.send_wake.set()
                    del payload
                    continue

                open_job = self._executor.submit(sources.SourceReader.open, source.path, source.entry)
                reader = await _job_result(open_job, _transfers.DISK_OP_TIMEOUT)
                use_bytes_fast = type(reader).read_block is sources._ORIG_SOURCE_READ_BLOCK
                read_fn = reader.read_block_bytes if use_bytes_fast else reader.read_block
                readahead_depth = _SEND_READAHEAD if use_bytes_fast else 1
                missing = action.have.missing()
                while len(ahead_jobs) < readahead_depth and not session.closed:
                    nxt = next(missing, None)
                    if nxt is None:
                        break
                    ahead_jobs.append((nxt, self._executor.submit(read_fn, nxt)))
                while ahead_jobs and not session.closed:
                    idx, cur_job = ahead_jobs.popleft()
                    payload_blk, digest = await _job_result(cur_job, _transfers.DISK_OP_TIMEOUT)
                    while len(ahead_jobs) < readahead_depth and not session.closed:
                        following = next(missing, None)
                        if following is None:
                            break
                        ahead_jobs.append((following, self._executor.submit(read_fn, following)))
                    if session.closed:
                        break
                    # Bảo vệ độ lệch tối đa giữa các luồng TCP và giới hạn hàng đợi đọc trước.
                    while not session.closed:
                        active = session.inflight.get(action.file_index)
                        skew_ok = not active or idx < min(active) + MAX_REORDER_WINDOW
                        if skew_ok and len(session.ready_queue) < STREAM_READY_QUEUE_BLOCKS:
                            break
                        session.skew_wake.clear()
                        await session.skew_wake.wait()
                    if session.closed:
                        break
                    session.inflight.setdefault(action.file_index, set()).add(idx)
                    session.ready_queue.append((action.file_index, idx, payload_blk, digest))
                    session.send_wake.set()
                    del payload_blk
            except SourceChanged:
                if not session.closed:
                    self._call(
                        self._engine.source_failed,
                        session.device_id,
                        session.transfer_id,
                        action.file_index,
                        True,
                    )
                break
            except (OSError, DiskTimeout, _JobDropped) as e:
                if not session.closed:
                    log.info(
                        "đọc file nguồn stream lượt %s, file %d lỗi: %s",
                        session.transfer_id[:8],
                        action.file_index,
                        _error_label(e),
                    )
                    self._call(
                        self._engine.source_failed,
                        session.device_id,
                        session.transfer_id,
                        action.file_index,
                        False,
                    )
                break
            finally:
                if small_job is not None:
                    small_job.cancel()
                if open_job is not None:
                    pending: list[DiskJob[object]] = [open_job]
                    pending.extend(job for _, job in ahead_jobs)
                    self._spawn(
                        _close_reader(self, open_job, pending), "transfer-stream-source-close", disk=True
                    )
    except asyncio.CancelledError:
        pass
    except Exception:
        log.exception("lỗi luồng đọc nguồn stream lượt %s", session.transfer_id[:8])


async def _send_stream_worker(
    self: TransferManager,
    session: _StreamSendSession,
    sid: int,
    conn: Connection,
    done: asyncio.Event,
) -> None:
    """Worker ghi các khung `0x04` lên kết nối TCP `sid` cho đến khi phiên hoặc kết nối đóng."""
    pair = (session.device_id, session.transfer_id)
    before_chunk = functools.partial(self._count_chunk, pair)
    on_bytes = functools.partial(_record_sent_bytes, self, pair)
    dummy_slot = _DataSlot(-1 - sid, session.device_id, conn)
    limited = False
    current_item: _SendItem | None = None
    try:
        limited = await _acquire_send_slot(self, dummy_slot)
        while not session.closed and not conn.closed:
            if session.retry_queue:
                item = session.retry_queue.popleft()
            elif session.ready_queue:
                item = session.ready_queue.popleft()
                session.skew_wake.set()
            else:
                session.send_wake.clear()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(session.send_wake.wait(), timeout=0.5)
                continue
            current_item = item
            file_index, idx, payload, digest = item
            wire_payload: bytes | bytearray = payload
            is_compressed = False
            if session.compressor is not None:
                comp = await asyncio.to_thread(session.compressor.try_compress, file_index, payload)
                if comp is not None:
                    wire_payload = comp
                    is_compressed = True
            if self._bucket is None:
                await conn.write_stream_block(
                    file_index,
                    idx,
                    digest,
                    wire_payload,
                    compressed=is_compressed,
                    on_bytes=None if is_compressed else on_bytes,
                )
                if is_compressed:
                    on_bytes(len(payload))
            else:
                await conn.write_stream_block(
                    file_index,
                    idx,
                    digest,
                    wire_payload,
                    compressed=is_compressed,
                    before_chunk=before_chunk,
                )
                if is_compressed and len(payload) > len(wire_payload):
                    on_bytes(len(payload) - len(wire_payload))
            current_item = None
            active = session.inflight.get(file_index)
            if active is not None:
                active.discard(idx)
                if not active:
                    session.inflight.pop(file_index, None)
            session.skew_wake.set()
            del payload
            if not session.closed:
                self._call(
                    self._engine.stream_block_read,
                    session.device_id,
                    session.transfer_id,
                    file_index,
                    idx,
                    digest,
                )
    except ConnectionLostError:
        if current_item is not None and not session.closed:
            session.retry_queue.appendleft(current_item)
            session.send_wake.set()
            session.skew_wake.set()
    except asyncio.CancelledError:
        pass
    except Exception:
        log.exception("lỗi worker gửi stream %s#%d", session.transfer_id[:8], sid)
    finally:
        if limited:
            self._send_slots.release()
        if session.conns.get(sid) is conn:
            del session.conns[sid]
        if session.conn_dones.get(sid) is done:
            del session.conn_dones[sid]
        if session.worker_tasks.get(sid) is asyncio.current_task():
            del session.worker_tasks[sid]
        conn.abort()
        done.set()

    if not session.closed and not self._closing and not session.conns and not session.opener_tasks:
        self._call(self._engine.stream_send_disconnected, session.device_id, session.transfer_id)


def _commit_stream_block(
    self: TransferManager,
    session: _StreamRecvSession,
    file_index: int,
    index: int,
    payload: bytes | bytearray,
    digest: bytes,
) -> None:
    if session.closed:
        return
    key = (session.device_id, session.transfer_id, file_index, index)
    self._payloads[key] = payload
    try:
        self._call(
            self._engine.stream_block_received,
            session.device_id,
            session.transfer_id,
            file_index,
            index,
            digest,
        )
    finally:
        self._payloads.pop(key, None)


async def _deliver_verified_stream_block(
    self: TransferManager,
    session: _StreamRecvSession,
    conn: Connection,
    header: StreamBlockHeader,
    payload: bytes | bytearray,
    digest: bytes,
) -> bool:
    """Đưa khối đã kiểm hash vào bộ đệm sắp thứ tự và xả tuần tự cho `TransferEngine`."""
    if digest != header.sha256:
        return False
    if session.closed:
        return True
    rb = session.reorders.get(header.file_index)
    if rb is None or not rb.missing or header.index not in rb.missing_set:
        return True
    # Chặn luồng nhanh nếu vượt quá cửa sổ lệch MAX_REORDER_WINDOW (backpressure TCP tự nhiên).
    while (
        not session.closed
        and not conn.closed
        and rb.missing
        and header.index != rb.missing[0]
        and len(rb.buf) >= MAX_REORDER_WINDOW
    ):
        session.wake.clear()
        await session.wake.wait()
        rb = session.reorders.get(header.file_index)
        if rb is None:
            return True
    if session.closed or conn.closed:
        return True
    rb = session.reorders.get(header.file_index)
    if rb is None or not rb.missing or header.index not in rb.missing_set:
        return True

    if header.index == rb.missing[0]:
        rb.missing.popleft()
        rb.missing_set.discard(header.index)
        _commit_stream_block(self, session, header.file_index, header.index, payload, digest)
        session.last_progress = self._loop.time()
        while not session.closed and rb.missing and rb.missing[0] in rb.buf:
            nxt = rb.missing.popleft()
            rb.missing_set.discard(nxt)
            b_payload, b_digest = rb.buf.pop(nxt)
            session.reorder_count -= 1
            _commit_stream_block(self, session, header.file_index, nxt, b_payload, b_digest)
            del b_payload
        session.wake.set()
    else:
        if header.index not in rb.buf:
            rb.buf[header.index] = (payload, digest)
            session.reorder_count += 1
    return True


async def _recv_stream_worker(
    self: TransferManager,
    session: _StreamRecvSession,
    sid: int,
    conn: Connection,
    done: asyncio.Event,
) -> None:
    """Worker nhận khung `0x04` trên luồng `sid`, gối đầu đọc mạng với băm SHA-256 ngoài loop."""
    pair = (session.device_id, session.transfer_id)
    bad_file: int | None = None
    hit_bad = False
    pending_hash: tuple[StreamBlockHeader, bytes | bytearray, asyncio.Task[bytes]] | None = None
    read_task: asyncio.Task[tuple[StreamBlockHeader, bytes | bytearray] | None] | None = None
    try:
        while not session.closed and not conn.closed:
            if pending_hash is None:
                if read_task is None:
                    await _wait_stream_budget(self, session, conn)
                    if session.closed or conn.closed:
                        break
                    session.active_reads += 1
                    read_task = asyncio.create_task(conn.read_stream_block(file_sizes=session.file_sizes))
                try:
                    frame = await read_task
                except BlockError:
                    hit_bad = True
                    break
                finally:
                    read_task = None
                    session.active_reads = max(0, session.active_reads - 1)
                if frame is None:
                    break
                hdr, payload = frame
                session.active_hashes += 1
                pending_hash = (hdr, payload, asyncio.create_task(asyncio.to_thread(_sha256, payload)))
                del frame, payload
                continue

            if (
                read_task is None
                and _remaining_unread_blocks(session) > 0
                and _has_stream_budget(self, session, pair)
            ):
                session.active_reads += 1
                read_task = asyncio.create_task(conn.read_stream_block(file_sizes=session.file_sizes))

            hash_task = pending_hash[2]
            if read_task is None:
                prev_hdr, prev_payload, _ = pending_hash
                pending_hash = None
                digest = await hash_task
                session.active_hashes -= 1
                ok = await _deliver_verified_stream_block(self, session, conn, prev_hdr, prev_payload, digest)
                del prev_payload
                if not session.closed:
                    session.wake.set()
                if not ok:
                    hit_bad = True
                    bad_file = prev_hdr.file_index
                    break
                continue

            done_set, _ = await asyncio.wait({read_task, hash_task}, return_when=asyncio.FIRST_COMPLETED)
            if hash_task in done_set:
                prev_hdr, prev_payload, _ = pending_hash
                pending_hash = None
                digest = await hash_task
                session.active_hashes -= 1
                ok = await _deliver_verified_stream_block(self, session, conn, prev_hdr, prev_payload, digest)
                del prev_payload
                if not session.closed:
                    session.wake.set()
                if not ok:
                    hit_bad = True
                    bad_file = prev_hdr.file_index
                    break
                if session.closed or conn.closed:
                    break

            if read_task in done_set:
                try:
                    frame = await read_task
                except BlockError:
                    read_task = None
                    session.active_reads = max(0, session.active_reads - 1)
                    if pending_hash is not None:
                        prev_hdr, prev_payload, prev_task = pending_hash
                        pending_hash = None
                        digest = await prev_task
                        session.active_hashes -= 1
                        await _deliver_verified_stream_block(
                            self, session, conn, prev_hdr, prev_payload, digest
                        )
                        del prev_payload
                    hit_bad = True
                    break
                except ConnectionLostError:
                    read_task = None
                    session.active_reads = max(0, session.active_reads - 1)
                    if pending_hash is not None:
                        prev_hdr, prev_payload, prev_task = pending_hash
                        pending_hash = None
                        digest = await prev_task
                        session.active_hashes -= 1
                        ok = await _deliver_verified_stream_block(
                            self, session, conn, prev_hdr, prev_payload, digest
                        )
                        del prev_payload
                        if not ok:
                            hit_bad = True
                            bad_file = prev_hdr.file_index
                    break
                read_task = None
                session.active_reads = max(0, session.active_reads - 1)
                if pending_hash is not None:
                    prev_hdr, prev_payload, prev_task = pending_hash
                    pending_hash = None
                    digest = await prev_task
                    session.active_hashes -= 1
                    ok = await _deliver_verified_stream_block(
                        self, session, conn, prev_hdr, prev_payload, digest
                    )
                    del prev_payload
                    if not ok:
                        hit_bad = True
                        bad_file = prev_hdr.file_index
                        break
                    if session.closed or conn.closed:
                        break
                if frame is None:
                    break
                hdr, payload = frame
                session.active_hashes += 1
                pending_hash = (hdr, payload, asyncio.create_task(asyncio.to_thread(_sha256, payload)))
                del frame, payload
    except ConnectionLostError:
        pass
    except asyncio.CancelledError:
        pass
    except Exception:
        log.exception("lỗi worker nhận stream %s#%d", session.transfer_id[:8], sid)
    finally:
        if read_task is not None:
            if not read_task.done():
                read_task.cancel()
            with contextlib.suppress(BaseException):
                await read_task
            session.active_reads = max(0, session.active_reads - 1)
        if pending_hash is not None:
            if not pending_hash[2].done():
                pending_hash[2].cancel()
            with contextlib.suppress(BaseException):
                await pending_hash[2]
            session.active_hashes = max(0, session.active_hashes - 1)
        if session.conns.get(sid) is conn:
            del session.conns[sid]
        if session.conn_dones.get(sid) is done:
            del session.conn_dones[sid]
        if session.worker_tasks.get(sid) is asyncio.current_task():
            del session.worker_tasks[sid]
        session.wake.set()
        conn.abort()
        done.set()

    if session.closed or self._closing:
        return
    if hit_bad:
        self._call(self._engine.stream_block_bad, session.device_id, session.transfer_id, bad_file)
    else:
        session.had_stream_drop = True
        if not session.conns:
            # Toàn bộ kết nối dữ liệu của phiên đã đứt khi lượt nhận vẫn còn sống: xin đồng bộ lại.
            info = self._engine.info(TransferKey(session.device_id, Direction.RECEIVE, session.transfer_id))
            if info is not None and info.done_bytes < info.total_bytes:
                self._call(self._engine.stream_recover_recv, session.device_id, session.transfer_id)


async def _recv_stall_watchdog(self: TransferManager, session: _StreamRecvSession) -> None:
    """Phát hiện lỗ hổng hoặc khối đuôi bị treo trong đa luồng TCP để xin `Resume` bù."""
    import teleport.core.transfer as _core_transfer

    try:
        while not session.closed and not self._closing:
            await asyncio.sleep(0.5)
            if session.closed or self._closing:
                return
            info = self._engine.info(TransferKey(session.device_id, Direction.RECEIVE, session.transfer_id))
            if info is None or info.done_bytes >= info.total_bytes:
                continue
            has_missing = any(rb.missing for rb in session.reorders.values())
            idle = self._loop.time() - session.last_progress
            stalled_drop = session.had_stream_drop and has_missing and idle >= 1.0
            stalled_hole = session.reorder_count > 0 and idle >= STREAM_STALL_TIMEOUT
            stalled_no_conn = has_missing and not session.conns and idle >= _core_transfer.DATA_OPEN_WAIT
            if stalled_drop or stalled_hole or stalled_no_conn:
                log.info(
                    "phát hiện luồng nhận %s bị treo (drop=%s, hole=%d, conns=%d, idle=%.1fs), đồng bộ lại",
                    session.transfer_id[:8],
                    session.had_stream_drop,
                    session.reorder_count,
                    len(session.conns),
                    idle,
                )
                self._call(self._engine.stream_recover_recv, session.device_id, session.transfer_id)
                return
    except asyncio.CancelledError:
        pass
