"""Hằng số, kiểu sự kiện/kết quả, trạng thái nội bộ và hàm phụ trợ cho `teleport.app.transfers`."""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import hashlib
import logging
import math
import os
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from teleport.app import delta, outbox, receipts, routing, sources, tombstones
from teleport.app.diskio import DiskExecutor, DiskJob
from teleport.app.sources import SourceFile, SourceReader
from teleport.app.storage import PartFile, ReceiveDir, ResumeMode, TempScan, TransferTemp
from teleport.app.swarm import SwarmReadReq
from teleport.core import ratelimit
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import DIGEST_SIZE
from teleport.core.filenames import fit_filename
from teleport.core.merkle import merkle_root
from teleport.core.messages import (
    Accept,
    Cancel,
    CancelReason,
    Complete,
    DeltaMatch,
    DeltaProbe,
    FileEntry,
    Offer,
    OfferAssembler,
    OfferChunk,
    Reject,
    RejectReason,
    Resume,
    SwarmHashes,
    SwarmHave,
    SwarmJoin,
    SwarmLeave,
    SwarmPull,
    SwarmPullReject,
    SwarmState,
    TransferPause,
    TransferResume,
    Verified,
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
    TransferAction,
    TransferEnded,
    TransferInfo,
    TransferKey,
    TransferMessage,
    WriteBlock,
)
from teleport.net.connection import Connection, ConnectionLostError
from teleport.trust.identity import Identity

log = logging.getLogger("teleport.app.transfers")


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


# architecture §5 (bảng số của truyền file). Đọc lúc dùng: test vá bằng monkeypatch.
# Hạn đĩa: danh sách đủ các thao tác ở bảng architecture §5.
DISK_OP_TIMEOUT = 60.0  # một thao tác đĩa (tạo thư mục tạm, ghi/đọc khối, đọc/ghi `tombstones.json`…)
DISK_SYNC_TIMEOUT = 120.0  # `fsync`, `finalize`, đọc lại; quét, mở lại mỗi lượt khi khôi phục; dọn tạm
REREAD_BLOCK_TIMEOUT = 1.0  # đọc lại: cộng thêm mỗi khối
CONTROL_SEND_QUEUE_MAX = 4096  # message chờ gửi trên một kết nối điều khiển; tràn → cắt kết nối đó
CANCEL_FLUSH_TIMEOUT = 0.5  # `Node.close`: chờ đẩy hết `cancel` ra kết nối điều khiển
CLOSE_DISK_WAIT = 2.0  # `Node.close`: chờ các hàng đĩa xong `RemoveTemp` / `SuspendTemp`
TOMBSTONE_FLUSH_TIMEOUT = 2.0  # `Node.close`: chờ ghi nốt `tombstones.json`
TOMBSTONE_MIN_INTERVAL = 1.0  # giây tối thiểu giữa hai lần ghi `tombstones.json`
DELTA_INDEX_MIN_INTERVAL = (
    2.0  # giây tối thiểu giữa hai lần ghi `delta_index.json` khi đang truyền nhiều file
)
CLEANUP_INTERVAL = 24 * 3600.0  # `Node`: nhịp hẹn giờ dọn tạm (`cleanup_temps`)
MAX_LIMITED_SENDS = 8  # có giới hạn tốc độ: số `SendBlocks` chạy cùng lúc
MIN_RATE_LIMIT = ratelimit.CHUNK_SIZE  # byte/giây: mỗi lần chờ một đoạn ≤ 1 s
PROGRESS_INTERVAL = 1.0  # giây giữa hai lần báo tiến độ
SPEED_WINDOW = 5.0  # tốc độ tính trên các mẫu trong 5 s gần nhất
WRITE_QUEUE_BLOCKS = 12  # protocol §4.3: khối đã nhận chờ ghi đĩa tối đa (hấp thụ trễ fsync trên Wi-Fi)
DELTA_PROBE_TIMEOUT = 15.0  # giây chờ phản hồi `delta_match` cho mỗi lô dò delta
SWARM_MIN_BYTES = 16 * 1024 * 1024  # kích hoạt Chuyền tay nội bộ khi tổng cỡ >= 16 MiB và >= 2 peer hỗ trợ

_TASK_NAME = "teleport.node"

# Đuôi đĩa (`TransferManager._shutdown_disk`): chu kỳ kiểm lại thread đĩa còn bận (`wait_idle` buộc
# có hạn); không phải hạn chờ, đuôi chờ tới khi mọi thread xong.
_TAIL_IDLE_POLL = 1.0

# Tham chiếu mạnh tới task đuôi đĩa và task đĩa còn chạy sau khi executor đã dừng: `Node` có thể đã
# bỏ `TransferManager` (`_abort_start`), mà event loop chỉ giữ tham chiếu yếu tới task.
_detached_tasks: set[asyncio.Task[Any]] = set()


def _keep_detached(task: asyncio.Task[Any]) -> None:
    """Giữ `task` tới khi xong; dọn task đã xong hay thuộc loop đã đóng (callback không chạy nữa)."""
    stale = [t for t in _detached_tasks if t.done() or t.get_loop().is_closed()]
    _detached_tasks.difference_update(stale)
    if task in _detached_tasks or task.done():
        return
    _detached_tasks.add(task)
    task.add_done_callback(_detached_tasks.discard)


# Giờ tường (seam cho test, đọc lúc dùng): tuổi khi khôi phục, mốc `at` của bia mộ, `cleanup`.
_wall_time = time.time

_TRANSFER_MESSAGE_TYPES = (
    Offer,
    OfferChunk,
    Accept,
    Reject,
    Resume,
    Complete,
    Verified,
    Cancel,
    DeltaProbe,
    DeltaMatch,
    TransferPause,
    TransferResume,
)
_SWARM_MESSAGE_TYPES = (
    SwarmJoin,
    SwarmLeave,
    SwarmHashes,
    SwarmState,
    SwarmHave,
    SwarmPull,
    SwarmPullReject,
)

# Lời gọi engine bị hoãn (phương thức, đối số, đối số từ khóa); `now` thêm lúc thật sự gọi.
_Deferred = tuple[Callable[..., list[TransferAction]], tuple[Any, ...], dict[str, Any]]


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
    UNPAIRED = "unpaired"  # máy này hủy ghép đôi khi lượt chưa kết thúc
    SUSPENDED = "suspended"  # lượt nhận tạm dừng khi node đóng có trật tự; khôi phục ở lần chạy sau
    CANCELLED_USER = "cancelled_user"
    SOURCE_CHANGED = "source_changed"
    EXPIRED = "expired"  # mất kết nối điều khiển quá `RECONNECT_GRACE` (24 h, protocol §6.2)
    DISK_FAILED = "disk_failed"
    TEMP_EXISTS = "temp_exists"  # thư mục tạm của lượt đã có sẵn mà không dùng tiếp được
    RECEIVE_DIR_MISSING = "receive_dir_missing"  # thư mục nhận đã mất và không tạo lại được
    CORRUPT = "corrupt"  # khối sai quá trần, hoặc đọc lại / Merkle sai quá trần
    PROTOCOL_ERROR = "protocol_error"
    SOURCE_READ_FAILED = "source_read_failed"
    PEER_ERROR = "peer_error"  # máy kia gửi `cancel{error}`
    UNKNOWN_TRANSFER = "unknown_transfer"  # máy kia không biết lượt này (ví dụ đã khởi động lại)
    CANCELLED_OTHER = "cancelled_other"


@dataclass(frozen=True, slots=True)
class OfferReceived:
    """Có `offer` cần trả lời (`decide`), hoặc đã tự nhận (`auto_accepted`)."""

    key: TransferKey
    device_name: str | None  # tên trong trusted.json, chưa qua `display_name`
    files: tuple[FileEntry, ...]
    names: tuple[str, ...]  # đã làm sạch và khử trùng trong `offer`
    total_bytes: int
    auto_accepted: bool


@dataclass(frozen=True, slots=True)
class TransferStatusChanged:
    info: TransferInfo
    source_paths: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class TransferProgress:
    """Tiến độ một lượt, xét mỗi `PROGRESS_INTERVAL`.

    Phát khi `shown_bytes` hoặc `info.done_bytes` đổi so với lần phát trước của lượt (lần đầu thấy
    lượt luôn phát), hoặc mỗi nhịp khi lượt đã được phát ít nhất một lần và đang TRANSFERRING /
    RECONNECTING, kể cả khi đứng yên (để giao diện biết dữ liệu ngừng chảy). QUEUED / WAITING /
    VERIFYING không đổi thì không phát.

    - `info.done_bytes` vẫn là byte đã bền (`TransferInfo`); CLI, lịch sử và resume dùng nó.
    - `shown_bytes`: byte để hiển thị, `min(total, max(lần trước, done_bytes + unsynced_bytes))`;
      không bao giờ giảm trong một lượt, 0 ≤ `shown_bytes` ≤ `total_bytes`.
    - `idle_seconds`: số giây từ nhịp cuối mà `done_bytes + unsynced_bytes` (chưa kẹp) khác nhịp
      trước, tăng hay giảm đều tính (lần đầu thấy lượt là mốc); 0.0 nếu vừa đổi ở nhịp này. Nên dữ
      liệu chảy lại cho byte đã tính (gửi lại khối sau nối lại) không bị báo là đứng yên dù
      `shown_bytes` chưa tăng.
    - `bytes_per_second`: theo `shown_bytes` trên các mẫu trong `SPEED_WINDOW` (đứng yên quá cửa
      sổ thì 0.0); `eta` (giây) = (total − shown) / tốc độ, None khi tốc độ bằng 0.
    """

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
    """Lượt kết thúc (đúng một lần mỗi lượt); `info` là bản chụp cuối.

    `payload_sent` (bên gửi): tổng byte payload đã giao cho kết nối dữ liệu qua `write_block`,
    mọi file, mọi kết nối, kể cả khung ghi dở, không tính header. Là cận trên: mỗi lần đứt có thể
    tính thừa tối đa một đoạn `_SEND_CHUNK` của `teleport.net.connection` (đếm trước khi ghi đoạn
    đó). Bên nhận: 0.
    """

    info: TransferInfo
    result: TransferResult
    by_peer: bool
    reason: str | None
    file_index: int | None
    reject: Reject | None
    payload_sent: int = 0
    delta_reused_bytes: int = 0
    source_paths: tuple[Path, ...] = ()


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
    """Kiểm các file sẽ gửi như `TransferManager.send` (`sources.prepare_sources`), không cần node.

    Chạy trên một `DiskExecutor` một thread dùng một lần (thread daemon), không hạn (ổ mạng có
    thể treo: bên gọi hủy được). Lỗi như `send`: `SourceError`, ValueError (0 hoặc quá
    `MAX_OFFER_FILES` file, một file chọn hai lần), TypeError. Bị hủy → bỏ việc nếu chưa chạy;
    thread đang chạy thì chạy nốt rồi tự thoát. Không giữ handle nào sau khi trả về.
    """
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
    """Không đổi được thư mục nhận: còn lượt nhận đã chấp nhận (kể cả chờ nối lại, lượt khôi
    phục), hàng đĩa còn sống, hay lượt thừa của khôi phục đang được xóa. `offer` chưa nhận
    (xếp hàng, kiểm chỗ trống, chờ hỏi) không làm bận."""


class _JobDropped(Exception):
    """Việc đĩa bị `DiskExecutor.shutdown()` bỏ trước khi chạy (không phải task này bị hủy)."""


async def _job_result[T](job: DiskJob[T], timeout: float | None) -> T:
    """`job.result(timeout)`; việc bị bỏ khi shutdown → `_JobDropped` thay cho CancelledError.

    Phân biệt bằng trạng thái của task đang chờ (`cancelling()`), không dựa vào CancelledError.
    """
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
    """(thread) Đọc lại `.part`, so hash từng khối với `leaves` → `(bad, root)` cho `reread_done`.

    `leaves` là bytearray của engine: chỉ đọc (engine không sửa nó lúc VERIFYING). Lượt khôi phục
    ở `VERIFY_TARGET` (đọc file đích thay `.part`) mà file đích không khớp: bỏ file đích (để
    nguyên trên đĩa, `PartFile.drop_target`), mọi khối là sai, nhận lại vào `.part` mới và tên mới.
    Lỗi (kể cả của `drop_target`) bay ra: bên gọi báo `storage_failed(REREAD)`.
    """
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
    if not bad:  # phòng thủ: độ dài khác nhau mà mọi khối so được đều khớp
        bad = list(range(n))
    return bad, None


def _encode_and_save(config_dir: Path, items: tuple[RestoredTombstone, ...], wall_now: float) -> None:
    """(thread) Đổi tuổi ra mốc giờ tường, mã hóa và ghi `tombstones.json` (qua thuộc tính module)."""
    tombstones.save(config_dir, tombstones.to_records(items, wall_now))


def _save_outbox_records(config_dir: Path, items: tuple[OutboxRecord, ...]) -> None:
    """(thread) Mã hóa và ghi `outbox.json` (qua thuộc tính module)."""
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
    root_dir: Path | None = None,
) -> Path:
    """(thread) Chuyển tệp nhận xong sang thư mục quy tắc và dọn thư mục con ngày-giờ nếu rỗng."""
    if root_dir is not None:
        with contextlib.suppress(OSError):
            if dest_dir.resolve() == root_dir.resolve():
                return src_path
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
    """Khóa so “gần nhất” giữa các lượt RUNNING cùng máy gửi.

    Hoạt động cuối lớn hơn là gần hơn (None là cũ nhất); bằng nhau thì `transfer_id` lớn hơn.
    """
    last = scan.last_activity
    return (last is not None, 0.0 if last is None else last, scan.transfer_id)


def _positive_seconds(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{name} phải là số giây")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} phải là số hữu hạn > 0")
    return float(value)


def _error_label(e: BaseException) -> str:
    """Loại lỗi cho log, kèm `errno` nếu có; không bao giờ `str(e)` (có thể mang đường dẫn, mvp N9)."""
    number = getattr(e, "errno", None)
    return type(e).__name__ if number is None else f"{type(e).__name__} errno={number}"


_DISK_OPS: dict[type, DiskOp] = {
    CreateTemp: DiskOp.CREATE_TEMP,
    OpenPart: DiskOp.OPEN_PART,
    PrepareDelta: DiskOp.OPEN_PART,
    WriteBlock: DiskOp.WRITE,
    SyncPart: DiskOp.SYNC,
    ClearBlocks: DiskOp.SYNC,  # lỗi ghi `.state` như lỗi ghi `.state` khác (`ClearBlocks` docstring)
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
    # Thư mục nhận chụp đồng bộ lúc dựng hàng; mọi việc đĩa của hàng dùng nó (không đọc lại
    # `TransferManager._receive_dir`, có thể đã đổi). None: không có thư mục nhận (hàng lỗi ngay).
    rd: ReceiveDir | None = None
    ops: deque[tuple[_LaneAction, bytes | bytearray | None]] = field(default_factory=deque)
    read_ops: deque[SwarmReadReq] = field(default_factory=deque)
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    stop: threading.Event = field(default_factory=threading.Event)  # dừng `Reread` đang chạy
    temp: TransferTemp | None = None
    parts: dict[int, PartFile] = field(default_factory=dict)
    pending_writes: int = 0  # `WriteBlock` đang giữ payload, chưa ghi xong (kể cả đang chạy)
    failed: bool = False
    closing: bool = False  # `RemoveTemp`, `SuspendTemp` hay lượt đã kết thúc: không báo engine nữa
    # `SuspendTemp`: thao tác đứng trước (trừ `Finalize` / `Reread` chưa chạy) vẫn chạy để `MARK`
    # bền, rồi chỉ đóng handle, không xóa.
    suspended: bool = False
    # Node đóng quá hạn hay bị hủy (`_close_lane(abandon=True)`): bỏ mọi thao tác chưa bắt đầu, dọn
    # chỉ đóng handle (`close_temp`), không bao giờ xóa.
    abandoned: bool = False
    keep_record: bool = False  # `RemoveTemp(keep_record=True)` (lượt DONE): giữ `transfer.json`
    jobs: set[DiskJob[Any]] = field(default_factory=set)  # việc đã giao mà chưa `done`
    create_job: DiskJob[TransferTemp] | None = None
    finalize_job: DiskJob[Path] | DiskJob[list[Path]] | None = None  # `Finalize` đã giao, chưa xong
    waiters: set[asyncio.Event] = field(default_factory=set)  # bên đọc khung chờ chỗ trong hàng ghi
    delta_waiters: dict[tuple[int, int], asyncio.Future[tuple[int, ...] | None]] = field(default_factory=dict)
    delta_pending_files: set[int] = field(default_factory=set)
    swarm_origin: str | None = None
    swarm_group: str | None = None
    swarm_join_pending: tuple[str, str, Bitfield | None] | None = None
    done: asyncio.Event = field(default_factory=asyncio.Event)  # đặt khi `_run_lane` kết thúc
    subfolder: str = ""


@dataclass(eq=False)
class _DirUse:
    """Ai đang dùng một `ReceiveDir` (`_retire_receive_dir` chỉ đóng nó khi không còn ai).

    `users`: task đã chụp thư mục này (hàng đĩa, dọn tạm, kiểm chỗ trống, `discard_temp`, đóng
    handle của khôi phục), đăng ký đồng bộ lúc chụp, trả khi task xong. `jobs`: việc đĩa đã giao
    với thư mục này mà có thể chưa `settled` (task chờ nó có thể đã thôi chờ vì quá hạn).
    """

    users: int = 0
    jobs: set[DiskJob[Any]] = field(default_factory=set)
    idle: asyncio.Event = field(default_factory=asyncio.Event)  # đặt khi `users` về 0


@dataclass(eq=False)
class _ProgressState:
    """Trạng thái báo tiến độ của một lượt (`_progress`)."""

    shown: int  # `shown_bytes` hiện tại: không bao giờ giảm
    raw: int  # `done_bytes + unsynced_bytes` ở nhịp trước (chưa kẹp, có thể giảm)
    active_at: float  # `loop.time()` lần cuối `raw` đổi (lần đầu thấy lượt là mốc)
    reported: tuple[int, int] | None = None  # (`shown`, `done_bytes`) lần phát gần nhất; None: chưa phát


# ---- Kết nối ---------------------------------------------------------------------------------


@dataclass(eq=False)
class _DataSlot:
    """Một kết nối dữ liệu engine đang theo dõi (`data_id`)."""

    data_id: int
    device_id: str
    conn: Connection
    task: asyncio.Task[None] | None = None  # `SendBlocks` / `ReceiveBlocks`
    closed: bool = False
    engine_closed: bool = False  # engine đã phát `CloseData` (đã quên kết nối): không báo lại
    done: asyncio.Event = field(default_factory=asyncio.Event)
    wake: asyncio.Event = field(default_factory=asyncio.Event)  # bên đọc khung đang chờ chỗ ghi


class _Outbox:
    """Hàng gửi FIFO có trần của một kết nối điều khiển, một task gửi.

    Trần chỉ xét khi đang có message gửi dở (máy kia chưa đọc): loạt message của một lời gọi engine
    xếp vào lúc hàng đang rảnh (ví dụ `offer` của mọi lượt khi đồng bộ lại, protocol §6.3) không bị
    tính là tràn, nên số lượt dở với một thiết bị lớn hơn trần không làm kết nối mới bị cắt lặp mãi.
    """

    def __init__(self, device_id: str, conn: Connection) -> None:
        self._device_id = device_id
        self._conn = conn
        self._queue: deque[
            TransferMessage | SwarmControlMessage | tuple[TransferMessage | SwarmControlMessage, ...]
        ] = deque()
        self._wake = asyncio.Event()
        self.idle = asyncio.Event()  # hàng rỗng và không có message đang gửi
        self.idle.set()
        self.closed = False
        self._sending = False  # task gửi đang có một message gửi dở
        self._task = asyncio.create_task(self._run(), name=f"{_TASK_NAME}.transfer-outbox {device_id[:8]}")

    @property
    def task(self) -> asyncio.Task[None]:
        return self._task

    def put(self, msg: TransferMessage | SwarmControlMessage) -> None:
        self._enqueue(msg)

    def put_batch(self, msgs: tuple[TransferMessage | SwarmControlMessage, ...]) -> None:
        """Xếp một chuỗi bản tin gắn liền nhau (như Offer + các OfferChunk) thành 1 mục hàng đợi."""
        if not msgs:
            return
        if len(msgs) == 1:
            self._enqueue(msgs[0])
            return
        self._enqueue(msgs)

    def _enqueue(
        self,
        item: TransferMessage | SwarmControlMessage | tuple[TransferMessage | SwarmControlMessage, ...],
    ) -> None:
        import teleport.app.transfers as _transfers

        if self.closed:
            return
        if self._sending and len(self._queue) >= _transfers.CONTROL_SEND_QUEUE_MAX:
            # Máy kia gửi liên tục mà không đọc: hàng phình mãi. Cắt kết nối → mất kết nối điều
            # khiển, nối lại và đồng bộ lại như thường (architecture §5).
            log.warning(
                "hàng gửi tới %s quá %d message, cắt kết nối điều khiển",
                self._device_id[:8],
                _transfers.CONTROL_SEND_QUEUE_MAX,
            )
            self._conn.abort()
            self.close()
            return
        self._queue.append(item)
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
                item = self._queue.popleft()
                msgs = item if isinstance(item, tuple) else (item,)
                self._sending = True
                try:
                    for msg in msgs:
                        if self.closed:
                            return
                        await self._conn.send(msg)
                except ConnectionLostError:
                    return
                except ValueError:
                    log.exception(
                        "không gửi được message tới %s, cắt kết nối để đồng bộ lại",
                        self._device_id[:8],
                    )
                    self._conn.abort()
                    return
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
    offer_assembler: OfferAssembler = field(default_factory=OfferAssembler)


def _swarm_origin_end_reason(result: TransferResult) -> str:
    if result is TransferResult.DONE:
        return "done"
    if result is TransferResult.SOURCE_CHANGED:
        return "source_changed"
    if result is TransferResult.SUSPENDED:
        return "suspended"
    if result in (TransferResult.CANCELLED_USER, TransferResult.REJECTED_USER):
        return "user"
    return "error"


def _swarm_recv_end_reason(result: TransferResult) -> str:
    if result is TransferResult.DONE:
        return "done"
    if result is TransferResult.SUSPENDED:
        return "suspended"
    if result in (
        TransferResult.CANCELLED_USER,
        TransferResult.REJECTED_USER,
        TransferResult.REJECTED_NO_SPACE,
        TransferResult.REJECTED_FILE_TOO_LARGE,
        TransferResult.REJECTED_BUSY,
        TransferResult.REJECTED_NOT_RECEIVING,
        TransferResult.REJECTED_OTHER,
    ):
        return "cancelled"
    return "error"
