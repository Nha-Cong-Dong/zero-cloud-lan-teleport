"""Các kiểu kết quả, sự kiện giao diện, hàng đợi và hàm phụ trợ cho `teleport.app.transfers`."""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import hashlib
import logging
import math
import os
import sys
import threading
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from teleport.app import delta, outbox, receipts, routing, sources, tombstones
from teleport.app.diskio import DiskExecutor, DiskJob
from teleport.app.sources import SourceFile, SourceReader
from teleport.app.storage import PartFile, ReceiveDir, ResumeMode, TempScan, TransferTemp
from teleport.app.swarm import SwarmReadReq
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import DIGEST_SIZE
from teleport.core.filenames import fit_filename
from teleport.core.merkle import merkle_root
from teleport.core.messages import (
    CancelReason,
    FileEntry,
    Reject,
    RejectReason,
)
from teleport.core.outbox import OutboxRecord
from teleport.core.receipts import ReceiptFile
from teleport.core.swarm import SwarmControlMessage
from teleport.core.transfer import (
    ClearBlocks,
    CreateTemp,
    DataUnreachable,
    Direction,
    DiskOp,
    FailureDetail,
    Finalize,
    OpenPart,
    Outcome,
    PrepareDelta,
    Reread,
    RestoredTombstone,
    SyncPart,
    TransferEnded,
    TransferInfo,
    TransferKey,
    TransferMessage,
    WriteBlock,
)
from teleport.net.connection import Connection, ConnectionLostError
from teleport.trust.identity import Identity

CONTROL_SEND_QUEUE_MAX = 4096
_TASK_NAME = "teleport.node"

log = logging.getLogger("teleport.app.transfers")


def _seam(name: str, default: Any) -> Any:
    """Đọc seam/hằng từ `teleport.app.transfers` nếu đã nạp để mọi `monkeypatch` đều có hiệu lực."""
    mod = sys.modules.get("teleport.app.transfers")
    if mod is not None:
        return getattr(mod, name, default)
    return default


def make_transfer_subfolder_name(
    device_name: str | None,
    timestamp: datetime.datetime | None = None,
) -> str:
    """Tạo tên thư mục con theo định dạng: `Tên thiết bị (YYYY-MM-DD HH-MM)`."""
    ts = timestamp or datetime.datetime.now()
    time_str = ts.strftime("%Y-%m-%d %H-%M")
    base_name = device_name.strip() if device_name and device_name.strip() else "Thiết bị"
    safe_name = fit_filename(base_name, 40)
    return fit_filename(f"{safe_name} ({time_str})")


# ---- Kết quả và sự kiện cho giao diện ------------------------------------------------------


class TransferResult(StrEnum):
    """Kết quả cuối của một lượt (`TransferFinished.result`)."""

    DONE = "done"
    REJECTED_USER = "rejected_user"
    REJECTED_NO_SPACE = "rejected_no_space"
    REJECTED_FILE_TOO_LARGE = "rejected_file_too_large"
    REJECTED_BUSY = "rejected_busy"
    REJECTED_NOT_RECEIVING = "rejected_not_receiving"
    REJECTED_OTHER = "rejected_other"
    UNPAIRED = "unpaired"
    SUSPENDED = "suspended"
    CANCELLED_USER = "cancelled_user"
    SOURCE_CHANGED = "source_changed"
    EXPIRED = "expired"
    DISK_FAILED = "disk_failed"
    TEMP_EXISTS = "temp_exists"
    RECEIVE_DIR_MISSING = "receive_dir_missing"
    CORRUPT = "corrupt"
    PROTOCOL_ERROR = "protocol_error"
    SOURCE_READ_FAILED = "source_read_failed"
    PEER_ERROR = "peer_error"
    UNKNOWN_TRANSFER = "unknown_transfer"
    CANCELLED_OTHER = "cancelled_other"


@dataclass(frozen=True, slots=True)
class OfferReceived:
    """Có `offer` cần trả lời (`decide`), hoặc đã tự nhận (`auto_accepted`)."""

    key: TransferKey
    device_name: str | None
    files: tuple[FileEntry, ...]
    names: tuple[str, ...]
    total_bytes: int
    auto_accepted: bool


@dataclass(frozen=True, slots=True)
class TransferStatusChanged:
    info: TransferInfo


@dataclass(frozen=True, slots=True)
class TransferProgress:
    """Tiến độ một lượt, xét mỗi `PROGRESS_INTERVAL`."""

    info: TransferInfo
    bytes_per_second: float
    eta: float | None
    shown_bytes: int
    idle_seconds: float


@dataclass(frozen=True, slots=True)
class FileDone:
    """Một file đã xong. `path`: bên nhận là đường dẫn file cuối; bên gửi là None."""

    key: TransferKey
    file_index: int
    name: str
    path: Path | None


@dataclass(frozen=True, slots=True)
class TransferFinished:
    """Lượt kết thúc (đúng một lần mỗi lượt); `info` là bản chụp cuối."""

    info: TransferInfo
    result: TransferResult
    by_peer: bool
    reason: str | None
    file_index: int | None
    reject: Reject | None
    payload_sent: int = 0
    delta_reused_bytes: int = 0


@dataclass(frozen=True, slots=True)
class TransferResumed:
    """Lượt nhận dở được khôi phục khi khởi động; đang chờ máy gửi nối lại."""

    info: TransferInfo


TransferUpdate = (
    OfferReceived
    | TransferStatusChanged
    | TransferProgress
    | FileDone
    | TransferFinished
    | TransferResumed
    | DataUnreachable
)

_REJECT_RESULTS: dict[str, TransferResult] = {
    RejectReason.USER: TransferResult.REJECTED_USER,
    RejectReason.NO_SPACE: TransferResult.REJECTED_NO_SPACE,
    RejectReason.FILE_TOO_LARGE: TransferResult.REJECTED_FILE_TOO_LARGE,
    RejectReason.BUSY: TransferResult.REJECTED_BUSY,
    RejectReason.NOT_RECEIVING: TransferResult.REJECTED_NOT_RECEIVING,
}

_ERROR_RESULTS: dict[FailureDetail | None, TransferResult] = {
    FailureDetail.DISK: TransferResult.DISK_FAILED,
    FailureDetail.TEMP_EXISTS: TransferResult.TEMP_EXISTS,
    FailureDetail.RECEIVE_DIR_MISSING: TransferResult.RECEIVE_DIR_MISSING,
    FailureDetail.CORRUPT_BLOCKS: TransferResult.CORRUPT,
    FailureDetail.VERIFY_FAILED: TransferResult.CORRUPT,
    FailureDetail.PROTOCOL: TransferResult.PROTOCOL_ERROR,
    FailureDetail.SOURCE_READ: TransferResult.SOURCE_READ_FAILED,
}


def _result_of(ended: TransferEnded, unpaired: bool) -> TransferResult:
    """`TransferEnded` → `TransferResult`. Lượt bị hủy vì hủy ghép đôi xét trước mọi thứ khác."""
    if unpaired:
        return TransferResult.UNPAIRED
    if ended.outcome is Outcome.SUSPENDED:
        return TransferResult.SUSPENDED
    if ended.outcome is Outcome.DONE:
        return TransferResult.DONE
    reason = ended.reason or ""
    if ended.outcome is Outcome.REJECTED:
        return _REJECT_RESULTS.get(reason, TransferResult.REJECTED_OTHER)
    if reason == CancelReason.USER:
        return TransferResult.CANCELLED_USER
    if reason == CancelReason.SOURCE_CHANGED:
        return TransferResult.SOURCE_CHANGED
    if reason == CancelReason.EXPIRED:
        return TransferResult.EXPIRED
    if reason == CancelReason.ERROR:
        if ended.by_peer:
            return TransferResult.PEER_ERROR
        return _ERROR_RESULTS.get(ended.detail, TransferResult.CANCELLED_OTHER)
    if reason == CancelReason.UNKNOWN_TRANSFER and ended.by_peer:
        return TransferResult.UNKNOWN_TRANSFER
    return TransferResult.CANCELLED_OTHER


async def preview_sources(
    paths: Sequence[str | os.PathLike[str]],
    *,
    allow_dirs: bool = False,
) -> list[SourceFile]:
    """Kiểm các file sẽ gửi như `TransferManager.send` (`sources.prepare_sources`), không cần node."""
    executor = DiskExecutor(1, name="teleport.preview")
    try:
        if allow_dirs:
            job = executor.submit(sources.prepare_sources, paths, allow_dirs)
        else:
            job = executor.submit(sources.prepare_sources, paths)
        try:
            return await job.result(None)
        except asyncio.CancelledError:
            job.cancel()
            raise
    finally:
        executor.shutdown()


# ---- Việc đĩa --------------------------------------------------------------------------------


class ReceiveDirBusy(Exception):
    """Không đổi được thư mục nhận: còn lượt nhận đã chấp nhận, hàng đĩa còn sống, hay đang xóa."""


class _JobDropped(Exception):
    """Việc đĩa bị `DiskExecutor.shutdown()` bỏ trước khi chạy (không phải task này bị hủy)."""


async def _job_result[T](job: DiskJob[T], timeout: float | None) -> T:
    """`job.result(timeout)`; việc bị bỏ khi shutdown → `_JobDropped` thay cho CancelledError."""
    try:
        return await job.result(timeout)
    except asyncio.CancelledError:
        task = asyncio.current_task()
        if (task is not None and task.cancelling()) or job.started:
            raise
        raise _JobDropped("việc đĩa bị bỏ khi đóng") from None


async def _late_result[T](job: DiskJob[T]) -> T | None:
    """Kết quả của một việc đã `done` (kể cả việc đã quá hạn); lỗi hay bị bỏ → None."""
    try:
        return await job.result(None)
    except asyncio.CancelledError:
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise
        return None
    except Exception:
        return None


def _sha256(data: bytes | bytearray) -> bytes:
    return hashlib.sha256(data).digest()


def _reread_compare(
    part: PartFile, leaves: bytearray, stop: threading.Event
) -> tuple[list[int], bytes | None]:
    """(thread) Đọc lại `.part`, so hash từng khối với `leaves` → `(bad, root)` cho `reread_done`."""
    digests = part.reread(stop=stop)
    if digests == leaves:
        return [], merkle_root(leaves)
    n = len(leaves) // DIGEST_SIZE
    if part.mode is ResumeMode.VERIFY_TARGET:
        part.drop_target()
        return list(range(n)), None
    have, want = memoryview(digests), memoryview(leaves)
    bad = [
        i
        for i in range(n)
        if have[i * DIGEST_SIZE : (i + 1) * DIGEST_SIZE] != want[i * DIGEST_SIZE : (i + 1) * DIGEST_SIZE]
    ]
    if not bad:
        bad = list(range(n))
    return bad, None


def _encode_and_save(config_dir: Path, items: tuple[RestoredTombstone, ...], wall_now: float) -> None:
    """(thread) Đổi tuổi ra mốc giờ tường, mã hóa và ghi `tombstones.json`."""
    tombstones.save(config_dir, tombstones.to_records(items, wall_now))


def _save_outbox_records(config_dir: Path, items: tuple[OutboxRecord, ...]) -> None:
    """(thread) Mã hóa và ghi `outbox.json`."""
    outbox.save(config_dir, items)


def _verify_outbox_entry(record: OutboxRecord) -> list[SourceFile] | None:
    """(thread) Kiểm lại file nguồn của một `OutboxRecord` trên đĩa."""
    return outbox.verify_record_sources(record)


def _save_delta_index_store(config_dir: Path, store: delta.DeltaIndexStore) -> None:
    """(thread) Ghi nguyên tử `delta_index.json`."""
    store.save(config_dir)


def _deliver_routed_and_prune(
    src_path: Path,
    dest_dir: Path,
    *,
    name: str,
    rel_path: str,
    mtime_ms: int,
    is_dir: bool,
    subfolder_dir: Path | None,
) -> Path:
    """(thread) Chuyển tệp nhận xong sang thư mục quy tắc và dọn thư mục con ngày-giờ nếu rỗng."""
    routed = routing.deliver_to_routed_dir(
        src_path,
        dest_dir,
        name=name,
        rel_path=rel_path,
        mtime_ms=mtime_ms,
        is_dir=is_dir,
    )
    if subfolder_dir is not None and subfolder_dir.is_dir():
        with contextlib.suppress(OSError):
            for dirpath, _dirnames, _filenames in os.walk(subfolder_dir, topdown=False, followlinks=False):
                with contextlib.suppress(OSError):
                    os.rmdir(dirpath)
    return routed


def _load_delta_index_store(config_dir: Path) -> delta.DeltaIndexStore:
    """(thread) Đọc `delta_index.json`."""
    return delta.DeltaIndexStore.load(config_dir)


def _find_basis_with_size(
    entry: FileEntry,
    dest_dir: Path | None,
    index_store: delta.DeltaIndexStore,
    subfolder: str | None,
) -> tuple[Path, int] | None:
    """(thread) Tìm bản nền cục bộ hợp lệ kèm kích thước theo byte."""
    basis = delta.find_basis_file(entry, dest_dir, index_store, subfolder=subfolder)
    if basis is None:
        return None
    try:
        size = os.lstat(basis).st_size
    except OSError:
        return None
    return (basis, size) if size > 0 else None


def _create_and_save_receipt(
    identity: Identity,
    path: Path,
    transfer_id: str,
    direction: Direction,
    completed_at: datetime.datetime,
    peer_device_id: str,
    peer_name: str,
    files: tuple[ReceiptFile, ...],
) -> Path:
    """(thread) Ký và ghi nguyên tử biên lai truyền tệp."""
    receipt = receipts.create_receipt(
        identity,
        transfer_id=transfer_id,
        direction=direction,
        completed_at=completed_at,
        peer_device_id=peer_device_id,
        peer_name=peer_name,
        files=files,
    )
    return receipts.save_receipt(path, receipt)


def _recency(scan: TempScan) -> tuple[bool, float, str]:
    """Khóa so “gần nhất” giữa các lượt RUNNING cùng máy gửi."""
    last = scan.last_activity
    return (last is not None, 0.0 if last is None else last, scan.transfer_id)


def _positive_seconds(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{name} phải là số giây")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} phải là số hữu hạn > 0")
    return float(value)


def _error_label(e: BaseException) -> str:
    """Loại lỗi cho log, kèm `errno` nếu có; không bao giờ `str(e)` (mvp N9)."""
    number = getattr(e, "errno", None)
    return type(e).__name__ if number is None else f"{type(e).__name__} errno={number}"


_DISK_OPS: dict[type, DiskOp] = {
    CreateTemp: DiskOp.CREATE_TEMP,
    OpenPart: DiskOp.OPEN_PART,
    PrepareDelta: DiskOp.OPEN_PART,
    WriteBlock: DiskOp.WRITE,
    SyncPart: DiskOp.SYNC,
    ClearBlocks: DiskOp.SYNC,
    Reread: DiskOp.REREAD,
    Finalize: DiskOp.FINALIZE,
}

_LaneAction = CreateTemp | OpenPart | PrepareDelta | WriteBlock | SyncPart | ClearBlocks | Reread | Finalize


class _DeltaAborted(Exception):
    """Mất kết nối điều khiển, đóng lane hoặc quá hạn khi đang dò khối delta."""


@dataclass(eq=False)
class _DiskLane:
    """Hàng FIFO đĩa của một lượt nhận (hợp đồng `core/transfer.py` mục 5)."""

    device_id: str
    transfer_id: str
    rd: ReceiveDir | None = None
    ops: deque[tuple[_LaneAction, bytes | bytearray | None]] = field(default_factory=deque)
    read_ops: deque[SwarmReadReq] = field(default_factory=deque)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    stop: threading.Event = field(default_factory=threading.Event)
    temp: TransferTemp | None = None
    parts: dict[int, PartFile] = field(default_factory=dict)
    pending_writes: int = 0
    failed: bool = False
    closing: bool = False
    suspended: bool = False
    abandoned: bool = False
    keep_record: bool = False
    jobs: set[DiskJob[Any]] = field(default_factory=set)
    create_job: DiskJob[TransferTemp] | None = None
    finalize_job: DiskJob[Path] | None = None
    waiters: set[asyncio.Event] = field(default_factory=set)
    delta_waiters: dict[tuple[int, int], asyncio.Future[tuple[int, ...] | None]] = field(default_factory=dict)
    delta_pending_files: set[int] = field(default_factory=set)
    swarm_origin: str | None = None
    swarm_group: str | None = None
    swarm_join_pending: tuple[str, str, Bitfield | None] | None = None
    done: asyncio.Event = field(default_factory=asyncio.Event)
    subfolder: str = ""


@dataclass(eq=False)
class _DirUse:
    """Ai đang dùng một `ReceiveDir` (`_retire_receive_dir` chỉ đóng nó khi không còn ai)."""

    users: int = 0
    jobs: set[DiskJob[Any]] = field(default_factory=set)
    idle: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass(eq=False)
class _ProgressState:
    """Trạng thái báo tiến độ của một lượt (`_progress`)."""

    shown: int
    raw: int
    active_at: float
    reported: tuple[int, int] | None = None


# ---- Kết nối ---------------------------------------------------------------------------------


@dataclass(eq=False)
class _DataSlot:
    """Một kết nối dữ liệu engine đang theo dõi (`data_id`)."""

    data_id: int
    device_id: str
    conn: Connection
    task: asyncio.Task[None] | None = None
    closed: bool = False
    engine_closed: bool = False
    done: asyncio.Event = field(default_factory=asyncio.Event)
    wake: asyncio.Event = field(default_factory=asyncio.Event)


class _Outbox:
    """Hàng gửi FIFO có trần của một kết nối điều khiển, một task gửi."""

    def __init__(self, device_id: str, conn: Connection) -> None:
        self._device_id = device_id
        self._conn = conn
        self._queue: deque[TransferMessage | SwarmControlMessage] = deque()
        self._wake = asyncio.Event()
        self.idle = asyncio.Event()
        self.idle.set()
        self.closed = False
        self._sending = False
        self._task = asyncio.create_task(self._run(), name=f"{_TASK_NAME}.transfer-outbox {device_id[:8]}")

    @property
    def task(self) -> asyncio.Task[None]:
        return self._task

    def put(self, msg: TransferMessage | SwarmControlMessage) -> None:
        if self.closed:
            return
        max_queue = _seam("CONTROL_SEND_QUEUE_MAX", CONTROL_SEND_QUEUE_MAX)
        if self._sending and len(self._queue) >= max_queue:
            log.warning(
                "hàng gửi tới %s quá %d message, cắt kết nối điều khiển",
                self._device_id[:8],
                max_queue,
            )
            self._conn.abort()
            self.close()
            return
        self._queue.append(msg)
        self.idle.clear()
        self._wake.set()

    def close(self) -> None:
        """Bỏ hàng, dừng task gửi (đổi hay mất kết nối điều khiển, hoặc node đóng)."""
        self.closed = True
        self._queue.clear()
        self.idle.set()
        self._task.cancel()

    async def _run(self) -> None:
        try:
            while True:
                while not self._queue:
                    self.idle.set()
                    self._wake.clear()
                    await self._wake.wait()
                msg = self._queue.popleft()
                self._sending = True
                try:
                    await self._conn.send(msg)
                except ConnectionLostError:
                    return
                except ValueError:
                    log.exception("không gửi được message %s tới %s", type(msg).__name__, self._device_id[:8])
                finally:
                    self._sending = False
        finally:
            self.closed = True
            self._queue.clear()
            self.idle.set()


@dataclass(eq=False)
class _ReadJobs:
    """Việc đĩa của một `SendBlocks` chưa chắc đã xong: mở file nguồn, khối đang chờ, khối đọc trước."""

    open: DiskJob[SourceReader] | None = None
    current: DiskJob[tuple[bytearray, bytes]] | None = None
    ahead: DiskJob[tuple[bytearray, bytes]] | None = None


@dataclass(eq=False)
class _Control:
    control_id: int
    conn: Connection
    outbox: _Outbox
