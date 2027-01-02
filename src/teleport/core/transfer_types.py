"""Kiểu dữ liệu, hằng số, thông điệp/hành động và hàm thuần cho `teleport.core.transfer`."""

from __future__ import annotations

import bisect
import hashlib
import json
import math
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum, StrEnum

from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE
from teleport.core.filenames import dedupe_offer_names, dedupe_offer_paths
from teleport.core.messages import (
    MAX_SAFE_INTEGER,
    Accept,
    Cancel,
    Complete,
    DataOpen,
    DataStreamOpen,
    DeltaMatch,
    DeltaProbe,
    FileEntry,
    Offer,
    OfferChunk,
    Reject,
    RejectReason,
    Resume,
    TransferPause,
    TransferResume,
    Verified,
)

# Đọc lúc dùng để test chỉnh được bằng monkeypatch. Thời gian tính bằng giây.
SYNC_EVERY = 24  # protocol §4.3: `fsync` `.part` mỗi 24 khối (và khi đủ file)
DELTA_MIN_FILE_SIZE = BLOCK_SIZE + 1  # file ≤ 1 MiB (1 khối) bỏ qua dò delta để tránh tốn RTT Wi-Fi
PIPE_MAX_FILES = 64  # stream-v1: số file mở song song tối đa trong cửa sổ pipeline
SMALL_FINALIZE_BATCH = 64  # số tệp nhỏ `fast_small` tối đa gộp chung 1 rào cản fsync + checkpoint
PIPE_MAX_BYTES = (
    24 * 1024 * 1024
)  # stream-v1: trần tổng kích thước file mở song song trong pipeline (ảnh/tệp vừa; không phải RAM)
MULTI_STREAM_MIN_BYTES = 16 * 1024 * 1024  # multi-stream-v1: ngưỡng kích hoạt ≥ 2 luồng TCP
MULTI_STREAM_LARGE_BYTES = 64 * 1024 * 1024  # multi-stream-v1: ngưỡng kích hoạt 3 luồng TCP
DEFAULT_LARGE_STREAMS = 3  # multi-stream-v1: số luồng mặc định cho file ≥ 64 MiB (an toàn AdmissionGate)
MAX_REORDER_WINDOW = 16  # multi-stream-v1: trần lệch khối tối đa trong bộ đệm sắp thứ tự
TOTAL_INFLIGHT_BLOCKS = 24  # trần chung (reorder + hàng ghi + băm) giữ RAM < 50 MB (mvp N3)
STREAM_OPEN_STAGGER = 0.05  # giây rải khi mở luồng TCP phụ (an toàn với PRIORITY_BURST_PER_IP = 4)
STREAM_STALL_TIMEOUT = 8.0  # giây phát hiện lỗ hổng treo trong multi-stream để xin Resume bù
MAX_BAD_BLOCKS = 3  # protocol §4.2: lần khối sai liên tiếp thứ 4 → hủy
MAX_VERIFY_FAILURES = 3  # protocol §4.4 bước 5: lần đọc lại / Merkle sai thứ 4 → hủy
MAX_QUEUED_OFFERS = 8  # protocol §3.3, §4.1: `offer` chưa trả lời mỗi thiết bị
MAX_PENDING_DATA = 2  # protocol §4.1: kết nối dữ liệu chờ `resume` mỗi thiết bị
DATA_OPEN_WAIT = 10.0  # protocol §4.1: chờ `resume` khớp `data_open`
DATA_RETRY_BASE = 1.0  # protocol §4.1 → lịch §6.2: 1, 2, 4… giây
DATA_RETRY_MAX = 30.0  # … tối đa 30 s
DATA_FAIL_REPORT_AFTER = 3  # protocol §4.1: báo tường lửa sau 3 lần mở thất bại liên tiếp
RECONNECT_GRACE = 86400.0  # protocol §6.2: chờ nối lại kết nối điều khiển tối đa 24 h
# protocol §6.3: giữ bia mộ / `reject` / lượt đã xong. Phải dài hơn hạn nối lại của máy kia: máy
# đó tính hạn từ lúc nó phát hiện mất kết nối (muộn hơn máy này tới `keepalive.DEAD_AFTER`) và
# còn thử lại theo lịch §6.2, nên bằng đúng `RECONNECT_GRACE` thì `offer` gửi lại sát mốc bị coi
# là mới (`receive --yes` nhận lại lượt đã hủy). Một giờ dư phủ cả hai độ lệch. Vá
# `RECONNECT_GRACE` bằng monkeypatch không đổi hằng này (tính lúc import).
REMEMBER_TTL = RECONNECT_GRACE + 3600.0
MAX_REMEMBERED = 1024  # protocol §6.3: số mục nhớ tối đa mỗi thiết bị

_MAX_RETRY_EXPONENT = 20  # chặn số mũ của lịch thử lại, như `core.links`


class Direction(StrEnum):
    """Chiều của lượt truyền, nhìn từ máy này."""

    SEND = "send"
    RECEIVE = "receive"


class TransferStatus(StrEnum):
    """Trạng thái của lượt chưa kết thúc (mvp F5)."""

    QUEUED = "queued"  # chờ lượt trước cùng thiết bị, cùng chiều
    WAITING = "waiting"  # chờ máy kia hay người dùng trả lời `offer`
    TRANSFERRING = "transferring"
    PAUSED = "paused"  # người dùng chủ động tạm dừng lượt truyền (`pause-v1`)
    VERIFYING = "verifying"  # bên nhận đang đọc lại hay đổi tên
    RECONNECTING = "reconnecting"  # mất kết nối điều khiển, hoặc không mở được kết nối dữ liệu


class Outcome(StrEnum):
    DONE = "done"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    SUSPENDED = "suspended"  # `suspend_receiving`: lượt nhận dừng, thư mục tạm giữ cho lần chạy sau


class FailureDetail(StrEnum):
    """Nguyên nhân cụ thể của `cancel{error}` do máy này phát hiện."""

    DISK = "disk"
    TEMP_EXISTS = "temp_exists"  # thư mục tạm của lượt đã có sẵn mà không dùng tiếp được
    RECEIVE_DIR_MISSING = "receive_dir_missing"  # thư mục nhận đã mất và không tạo lại được
    CORRUPT_BLOCKS = "corrupt_blocks"
    VERIFY_FAILED = "verify_failed"
    PROTOCOL = "protocol"
    SOURCE_READ = "source_read"


# Nguyên nhân chỉ `storage_failed` với `CREATE_TEMP` mới mang.
_CREATE_TEMP_DETAILS = frozenset({FailureDetail.TEMP_EXISTS, FailureDetail.RECEIVE_DIR_MISSING})


class DiskOp(StrEnum):
    """Thao tác đĩa bị lỗi, báo qua `storage_failed`."""

    CREATE_TEMP = "create_temp"
    OPEN_PART = "open_part"
    WRITE = "write"
    SYNC = "sync"
    REREAD = "reread"
    FINALIZE = "finalize"


class TransferIdInUse(ValueError):
    """`send()`: `transfer_id` đã có trong bảng của thiết bị đó (protocol §6.3, gạch “Khóa”)."""


TransferMessage = (
    Offer
    | OfferChunk
    | Accept
    | Reject
    | Resume
    | Complete
    | Verified
    | Cancel
    | DeltaProbe
    | DeltaMatch
    | TransferPause
    | TransferResume
)
_TRANSFER_MESSAGE_TYPES = (
    Offer,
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


def _clean_offer_names(files: Sequence[FileEntry]) -> tuple[str, ...]:
    if any(bool(e.rel_path) for e in files):
        return tuple(dedupe_offer_paths([e.rel_path if e.rel_path else e.name for e in files]))
    return tuple(dedupe_offer_names([e.name for e in files]))


@dataclass(frozen=True, slots=True)
class TransferKey:
    """Khóa của lượt truyền (protocol §6.3): thiết bị, chiều, `transfer_id`."""

    device_id: str
    direction: Direction
    transfer_id: str


@dataclass(frozen=True, slots=True)
class TransferInfo:
    """Bản chụp một lượt truyền cho giao diện / CLI.

    `done_bytes`: bên nhận là byte đã bền (file đã `verified` cộng các khối đã `synced` của file
    hiện tại, nhảy bậc theo lô `SyncPart`); bên gửi là byte đã gửi. Lịch sử, resume và CLI dùng
    trường này. `unsynced_bytes` chỉ để hiển thị: bên nhận là byte các khối của file hiện tại đã
    phát `WriteBlock` mà chưa `synced`, bên gửi luôn 0. `done_bytes + unsynced_bytes` ≤
    `total_bytes` nhưng có thể giảm (nối lại bỏ các khối chưa sync, đọc lại thấy khối sai).
    """

    key: TransferKey
    status: TransferStatus  # trong `TransferEnded`: trạng thái ngay trước khi kết thúc
    files: tuple[FileEntry, ...]
    names: tuple[str, ...]  # bên nhận: tên đã làm sạch và khử trùng; bên gửi: tên trong `offer`
    file_index: int  # bên nhận: file hiện tại (0…n); bên gửi: số file đã được `verified`
    done_bytes: int
    total_bytes: int
    unsynced_bytes: int = 0
    delta_reused_bytes: int = 0
    swarm_group_id: str | None = None
    swarm_peers: int = 0


# ---- Sự kiện báo giao diện -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StatusChanged:
    key: TransferKey
    status: TransferStatus


@dataclass(frozen=True, slots=True)
class FileVerified:
    """Một file đã xong. `name`: bên nhận là tên thật cuối cùng; bên gửi là tên trong `offer`."""

    key: TransferKey
    file_index: int
    name: str


@dataclass(frozen=True, slots=True)
class TransferEnded:
    """Lượt kết thúc (đúng một lần mỗi lượt). `info` là bản chụp cuối; `file_index` < n hoặc None."""

    key: TransferKey
    outcome: Outcome
    reason: str | None
    by_peer: bool
    detail: FailureDetail | None
    file_index: int | None
    reject: Reject | None
    info: TransferInfo
    delta_reused_bytes: int = 0


@dataclass(frozen=True, slots=True)
class DataUnreachable:
    """Mở kết nối dữ liệu thất bại `DATA_FAIL_REPORT_AFTER` lần liên tiếp (báo tường lửa, mvp mục 8)."""

    device_id: str


TransferEvent = StatusChanged | FileVerified | TransferEnded | DataUnreachable


# ---- Hành động --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SendMessage:
    """Gửi `message` trên kết nối điều khiển `control_id` nếu nó vẫn là kết nối hiện tại; không thì bỏ."""

    device_id: str
    control_id: int
    message: TransferMessage


@dataclass(frozen=True, slots=True)
class OpenData:
    """Mở kết nối dữ liệu tới địa chỉ và cổng của kết nối điều khiển `control_id`, gửi `message`."""

    device_id: str
    control_id: int
    message: DataOpen


@dataclass(frozen=True, slots=True)
class CloseData:
    """Đóng ngay (abort) kết nối dữ liệu `data_id`. Engine đã quên kết nối này."""

    device_id: str
    data_id: int


@dataclass(frozen=True, slots=True)
class SendBlocks:
    """Bên gửi ghi khung cho mọi khối **không** có trong `have`, tăng dần; `have` là bản sao riêng."""

    device_id: str
    data_id: int
    transfer_id: str
    file_index: int
    size: int
    have: Bitfield


@dataclass(frozen=True, slots=True)
class ReceiveBlocks:
    """Bên nhận đọc khung khối trên `data_id` (file `size` byte)."""

    device_id: str
    data_id: int
    transfer_id: str
    file_index: int
    size: int


@dataclass(frozen=True, slots=True)
class OpenDataStream:
    """Mở kết nối dữ liệu bền vững `DataStreamOpen` cho lượt `stream-v1` / `multi-stream-v1`."""

    device_id: str
    control_id: int
    message: DataStreamOpen


@dataclass(frozen=True, slots=True)
class StreamSendFile:
    """Đẩy yêu cầu gửi các khối thiếu của `file_index` vào phiên luồng bền vững của lượt."""

    device_id: str
    transfer_id: str
    file_index: int
    seq: int
    size: int
    have: Bitfield
    streams: int = 1


@dataclass(frozen=True, slots=True)
class StreamRecvReady:
    """Báo phiên luồng nhận rằng `file_index` đã sẵn sàng nhận khung `0x04` cho các khối thiếu."""

    device_id: str
    transfer_id: str
    file_index: int
    size: int
    have: Bitfield
    streams: int = 1


@dataclass(frozen=True, slots=True)
class CloseDataStreams:
    """Đóng/cắt kết nối `DataStreamOpen` của lượt `(device_id, transfer_id)`.

    `before_seq` khác None: chỉ đóng phiên có `seq < before_seq` để tránh cắt nhầm luồng mới đã kịp
    mở trước khi gói `Resume` tương ứng tới trên kênh điều khiển.
    """

    device_id: str
    transfer_id: str
    before_seq: int | None = None


@dataclass(frozen=True, slots=True)
class CreateTemp:
    """Tạo `.teleport/<transfer_id>/` và ghi `transfer.json` từ `offer`; thư mục đã có thì lỗi."""

    device_id: str
    transfer_id: str
    offer: Offer


@dataclass(frozen=True, slots=True)
class OpenPart:
    """Tạo `<file_index>.part` rỗng cho file `size` byte và header `<file_index>.state`."""

    device_id: str
    transfer_id: str
    file_index: int
    size: int


@dataclass(frozen=True, slots=True)
class WriteBlock:
    """Ghi payload vừa nhận của khối `index` vào `.part`, ở vị trí `index × BLOCK_SIZE`."""

    device_id: str
    transfer_id: str
    file_index: int
    index: int


@dataclass(frozen=True, slots=True)
class SyncPart:
    """`fsync` `.part` (gồm mọi `WriteBlock` trước nó), nối `MARK` của lô vào `.state`, `fsync` nó.

    `blocks` là `(index, sha256)` của lô; `synced` chỉ sau khi `MARK` đã bền.
    """

    device_id: str
    transfer_id: str
    file_index: int
    token: int
    blocks: tuple[tuple[int, bytes], ...]


@dataclass(frozen=True, slots=True)
class ClearBlocks:
    """Nối `CLEAR` các khối `indices` (tăng dần) vào `.state`; `indices` None → `CLEAR_ALL`.

    Không báo kết quả; lỗi ghi → `storage_failed(op=SYNC)` như lỗi ghi `.state` khác.
    """

    device_id: str
    transfer_id: str
    file_index: int
    indices: tuple[int, ...] | None


@dataclass(frozen=True, slots=True)
class Reread:
    """Đọc lại `.part`, so với `leaves` (chính bytearray của engine, không được sửa)."""

    device_id: str
    transfer_id: str
    file_index: int
    leaves: bytearray


@dataclass(frozen=True, slots=True)
class Finalize:
    """Đổi tên không ghi đè sang `name` hoặc `name (n)`; đặt `mtime` (ms), `utime` lỗi thì bỏ qua."""

    device_id: str
    transfer_id: str
    file_index: int
    name: str
    mtime: int
    rel_path: str = ""
    is_dir: bool = False


@dataclass(frozen=True, slots=True)
class RemoveTemp:
    """Xóa thư mục tạm `.teleport/<transfer_id>/` mà chính lượt này đã tạo (không có thì bỏ qua).

    `keep_record` (lượt DONE): giữ `transfer.json` để trả lời `offer`/`complete` gửi lại sau khi
    khởi động lại (protocol §6.3); bản ghi đó được dọn sau `REMEMBER_TTL`.
    """

    device_id: str
    transfer_id: str
    keep_record: bool = False


@dataclass(frozen=True, slots=True)
class SuspendTemp:
    """Tạm dừng lượt nhận (`suspend_receiving`): chạy nốt thao tác ghi đứng trước (bỏ `Finalize` /
    `Reread` chưa bắt đầu), rồi chỉ đóng handle.

    Không xóa gì: `.part`, `.state`, `transfer.json` giữ nguyên cho lần `restore` sau.
    """

    device_id: str
    transfer_id: str


@dataclass(frozen=True, slots=True)
class CheckSpace:
    """Lấy dung lượng trống và `max_file_size` của thư mục nhận, rồi `space_checked`.

    `check_id`: số engine cấp cho lần kiểm này (tăng dần); bên gọi trả lại nó trong
    `space_checked` để kết quả của lần kiểm cũ (trước `recheck_space`) bị bỏ.
    """

    device_id: str
    transfer_id: str
    total_size: int
    check_id: int = 0


@dataclass(frozen=True, slots=True)
class AskUser:
    """Hỏi người dùng (hoặc tự nhận nếu đang `--yes`), rồi `decide`. `names` đã làm sạch."""

    device_id: str
    transfer_id: str
    offer: Offer
    names: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CheckSource:
    """`stat` file nguồn và `merkle_root(leaves)` trong luồng riêng; `leaves` bất biến."""

    device_id: str
    transfer_id: str
    file_index: int
    leaves: bytearray
    unhashed: Bitfield | None = None


@dataclass(frozen=True, slots=True)
class CheckDelta:
    """Bên gửi băm lại các khối trong `hashes` từ file nguồn để trả lời `delta_probe`."""

    device_id: str
    transfer_id: str
    file_index: int
    seq: int
    hashes: tuple[tuple[int, str], ...]


@dataclass(frozen=True, slots=True)
class PrepareDelta:
    """Bên nhận tìm bản nền cục bộ, gửi `delta_probe` và chép các khối khớp vào `.part`."""

    device_id: str
    transfer_id: str
    file_index: int
    entry: FileEntry


@dataclass(frozen=True, slots=True)
class DeltaMatched:
    """Thông báo `delta_match` từ bên gửi cho lượt đang chờ trong `PrepareDelta`."""

    device_id: str
    transfer_id: str
    file_index: int
    seq: int
    matched: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class TombstonesChanged:
    """Bảng bia mộ đã đổi (thêm, ghi đè, bị đẩy ra, hay cờ `unsent` đổi): lưu lại `tombstones.json`.

    Tối đa một lần mỗi lời gọi. Chụp `export_tombstones` ngoài lúc thực hiện danh sách hành động
    (hợp đồng mục 12). Bia mộ hết TTL không sinh hành động này: bộ đọc bỏ mục quá `REMEMBER_TTL`.
    """


@dataclass(frozen=True, slots=True)
class Report:
    """Báo giao diện / CLI."""

    event: TransferEvent


TransferAction = (
    SendMessage
    | OpenData
    | CloseData
    | SendBlocks
    | ReceiveBlocks
    | OpenDataStream
    | StreamSendFile
    | StreamRecvReady
    | CloseDataStreams
    | CreateTemp
    | OpenPart
    | WriteBlock
    | SyncPart
    | ClearBlocks
    | Reread
    | Finalize
    | SuspendTemp
    | RemoveTemp
    | CheckSpace
    | AskUser
    | CheckSource
    | CheckDelta
    | PrepareDelta
    | DeltaMatched
    | TombstonesChanged
    | Report
)


# ---- Dữ liệu khôi phục (`restore`, `export_tombstones`) -----------------------------------


@dataclass(frozen=True, slots=True)
class RestoredReceive:
    """Lượt nhận dở đọc lại từ đĩa (`transfer.json` + `.state` của file hiện tại).

    `file_index` < số file (các file trước đã `verified`). `bits` (đúng `block_count(size)` bit) và
    `leaves` (32 byte mỗi khối, hash của khối có bit bật) là trạng thái file hiện tại sau khi
    đọc lại `.state`. `part_blocks`: số khối đầu nằm trọn trong `.part`; mọi bit từ đó trở đi
    phải tắt (app đã xóa bit khối không nằm trọn trong `.part`). `age`: giây từ hoạt động cuối.
    """

    device_id: str
    offer: Offer
    file_index: int
    bits: Bitfield
    leaves: bytes | bytearray
    part_blocks: int
    age: float
    selected_indices: tuple[int, ...] | None = None


@dataclass(frozen=True, slots=True)
class RestoredTombstone:
    """Một bia mộ (protocol §6.3): `age` là giây từ lúc lập hay ghi đè."""

    device_id: str
    direction: Direction
    transfer_id: str
    reason: str
    unsent: bool
    age: float


@dataclass(frozen=True, slots=True)
class RestoredDone:
    """Lượt nhận đã `verified` mọi file (`transfer.json` có `done_at`); `age` là giây từ `done_at`."""

    device_id: str
    offer: Offer
    age: float


@dataclass(frozen=True, slots=True)
class RestoredSend:
    """Lượt gửi chưa kết thúc đọc lại từ `outbox.json`.

    `roots`: cặp `(file_index, merkle_root_bytes)` của các file đã từng gửi `complete` mà chưa
    nhận `verified`. `age`: giây từ lúc tạo lượt (hoặc hoạt động cuối).
    """

    device_id: str
    offer: Offer
    age: float
    roots: tuple[tuple[int, bytes], ...] = ()


# ---- Hàm thuần -------------------------------------------------------------------------------


def check_offer(offer: Offer, *, free_bytes: int | None, max_file_size: int | None) -> Reject | None:
    """`reject` tự động cho `offer` theo chỗ trống, hay None nếu nhận được (protocol §3.3).

    `file_too_large` (file vi phạm đầu tiên) được xét trước `no_space`. `free_bytes` /
    `max_file_size` là None khi không biết. `offer` không phải `Offer` → TypeError; giới hạn
    không phải `int` ≥ 0 (bool bị từ chối) → ValueError.
    """
    if not isinstance(offer, Offer):
        raise TypeError("offer phải là Offer")
    free_bytes = _check_optional_size("free_bytes", free_bytes)
    max_file_size = _check_optional_size("max_file_size", max_file_size)
    if max_file_size is not None:
        for index, entry in enumerate(offer.files):
            if entry.size > max_file_size:
                return Reject(
                    offer.transfer_id,
                    RejectReason.FILE_TOO_LARGE,
                    file_index=index,
                    max_size=max_file_size,
                )
    total = sum(entry.size for entry in offer.files)
    if free_bytes is not None and total > free_bytes:
        return Reject(
            offer.transfer_id,
            RejectReason.NO_SPACE,
            needed=total,
            available=min(free_bytes, MAX_SAFE_INTEGER),
        )
    return None


def mtime_ms(ns: int) -> int:
    """`st_mtime_ns` → `mtime` trên dây: mili giây, âm thành 0, trần `MAX_SAFE_INTEGER`.

    `ns` không phải `int` (bool bị từ chối) → TypeError. Dùng cho cả `offer` lẫn kiểm nguồn.
    """
    if isinstance(ns, bool) or not isinstance(ns, int):
        raise TypeError("ns phải là số nguyên nano giây")
    return max(0, min(ns // 1_000_000, MAX_SAFE_INTEGER))


def _retry_delay(k: int) -> float:
    """Lịch thử lại (protocol §6.2): 1, 2, 4, 8, 16, 30, 30… giây (k ≥ 1)."""
    import teleport.core.transfer as _transfer

    exponent = min(max(k, 1) - 1, _MAX_RETRY_EXPONENT)
    return min(_transfer.DATA_RETRY_BASE * 2**exponent, _transfer.DATA_RETRY_MAX)


def _manifest_digest(offer: Offer) -> bytes:
    """Dấu vân manifest: SHA-256 của JSON chuẩn hóa `[block_size, [[name, size, mtime], …]]`."""
    manifest = [offer.block_size, [[f.name, f.size, f.mtime] for f in offer.files]]
    text = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).digest()


def _block_len(size: int, index: int) -> int:
    """Độ dài khối `index` của file `size` byte (không kiểm tham số: đường đi của từng khối)."""
    return min(BLOCK_SIZE, size - index * BLOCK_SIZE)


def _copy_bitfield(bits: Bitfield) -> Bitfield:
    return Bitfield.from_base64(bits.to_base64(), len(bits))


def _finite_float(value: int | float) -> float | None:
    """`value` đổi sang float nếu hữu hạn; None nếu vô hạn, NaN hay số nguyên quá lớn cho float."""
    try:
        result = float(value)
    except OverflowError:
        return None
    return result if math.isfinite(result) else None


def _check_id(name: str, value: object) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} phải là số nguyên ≥ 1")
    return value


def _check_bool(name: str, value: object) -> bool:
    if type(value) is not bool:
        raise TypeError(f"{name} phải là bool")
    return value


def _check_range(name: str, value: object, hi: int) -> int:
    if type(value) is not int or not 0 <= value <= hi:
        raise ValueError(f"{name} phải là số nguyên 0…{hi}")
    return value


def _check_digest(name: str, value: object) -> bytes:
    if not isinstance(value, bytes) or len(value) != DIGEST_SIZE:
        raise ValueError(f"{name} phải là đúng {DIGEST_SIZE} byte")
    return value


def _check_optional_size(name: str, value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} phải là số nguyên ≥ 0 hoặc None")
    return value


def _check_age(name: str, value: object) -> float:
    """Tuổi của dữ liệu khôi phục: số giây hữu hạn ≥ 0 (bool bị từ chối)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{name} phải là số giây")
    result = _finite_float(value)
    if result is None or result < 0:
        raise ValueError(f"{name} phải là số hữu hạn ≥ 0")
    return result


def _check_items[T](name: str, items: object, cls: type[T]) -> tuple[T, ...]:
    """Dãy (list/tuple) các `cls` của `restore`; kiểu khác → TypeError."""
    if not isinstance(items, list | tuple):
        raise TypeError(f"{name} phải là list hoặc tuple")
    for item in items:
        if not isinstance(item, cls):
            raise TypeError(f"{name} chỉ chứa {cls.__name__}")
    return tuple(items)


def _check_bad(bad: object) -> tuple[int, ...]:
    """Chỉ số khối sai của `reread_done`: list/tuple các `int` ≥ 0 tăng ngặt."""
    if not isinstance(bad, list | tuple):
        raise ValueError("bad phải là list hoặc tuple các chỉ số khối")
    previous = -1
    for index in bad:
        if type(index) is not int or index <= previous:
            raise ValueError("bad phải gồm các số nguyên ≥ 0 tăng ngặt")
        previous = index
    return tuple(bad)


# ---- Trạng thái nội bộ -----------------------------------------------------------------------


class _Default(Enum):
    """Giá trị “dùng `file_index` mặc định” của lượt khi kết thúc (mục 3.9 của spec)."""

    INDEX = 0


class _ConnKind(StrEnum):
    PENDING = "pending"  # bên gửi là server: đã nhận `data_open`, chờ `resume` khớp
    SERVING = "serving"  # bên gửi: đang ghi khối
    RECEIVING = "receiving"  # bên nhận: đang đọc khối


@dataclass(slots=True, eq=False)
class _DataConn:
    data_id: int
    device_id: str
    key: TransferKey
    kind: _ConnKind
    file_index: int
    seq: int  # `resume_seq` mà kết nối phục vụ
    deadline: float = 0.0  # PENDING: hạn chờ `resume`
    cursor: int = -1  # RECEIVING: chỉ số khối cuối đã nhận trên kết nối này
    progressed: bool = False  # RECEIVING: đã mang ít nhất một khối mới


@dataclass(slots=True)
class _Tombstone:
    """Lượt đã hủy hay thất bại. `unsent`: lập lúc không có kết nối điều khiển, chưa gửi `cancel`."""

    reason: str
    unsent: bool
    written_at: float
    order: int


@dataclass(slots=True)
class _RejectMemo:
    """`reject` đã gửi (chiều RECEIVE), để gửi lại đúng nó cho `offer` gửi lại."""

    reject: Reject
    written_at: float
    order: int


@dataclass(slots=True)
class _DoneMemo:
    """Lượt nhận đã `verified` mọi file (chiều RECEIVE)."""

    n_files: int
    manifest_digest: bytes
    written_at: float
    order: int


_Memo = _Tombstone | _RejectMemo | _DoneMemo


class _Memory:
    """Bảng nhớ lượt đã kết thúc của một thiết bị: chỗ duy nhất giữ bia mộ, `reject` đã nhớ và
    lượt đã xong (protocol §6.3). Tối đa `MAX_REMEMBERED` mục; thêm hay ghi đè thì mục thành mới
    nhất; mục có `now − written_at ≥ REMEMBER_TTL` coi như không có và bị xóa lúc tra.

    `now` không giảm, và `restore` chèn mục khôi phục theo tuổi giảm dần với `written_at = now − tuổi`
    ≤ `now`, nên thứ tự trong `OrderedDict` cũng là thứ tự `written_at`.
    """

    __slots__ = ("_entries",)

    def __init__(self) -> None:
        self._entries: OrderedDict[tuple[Direction, str], _Memo] = OrderedDict()

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, direction: Direction, transfer_id: str, now: float) -> _Memo | None:
        import teleport.core.transfer as _transfer

        key = (direction, transfer_id)
        memo = self._entries.get(key)
        if memo is not None and now - memo.written_at >= _transfer.REMEMBER_TTL:
            del self._entries[key]
            return None
        return memo

    def put(self, direction: Direction, transfer_id: str, memo: _Memo) -> bool:
        """Thêm hay ghi đè; True nếu tập bia mộ đổi (bia mộ thêm, bị thay hay bị đẩy ra)."""
        import teleport.core.transfer as _transfer

        key = (direction, transfer_id)
        old = self._entries.pop(key, None)
        changed = isinstance(memo, _Tombstone) or isinstance(old, _Tombstone)
        self._entries[key] = memo
        while len(self._entries) > max(_transfer.MAX_REMEMBERED, 0):
            _, evicted = self._entries.popitem(last=False)
            changed = changed or isinstance(evicted, _Tombstone)
        return changed

    def tombstone(self, transfer_id: str, now: float) -> _Tombstone | None:
        """Bia mộ mới nhất của `transfer_id`, xét cả hai chiều."""
        found: _Tombstone | None = None
        for direction in Direction:
            memo = self.get(direction, transfer_id, now)
            if isinstance(memo, _Tombstone) and (found is None or memo.order > found.order):
                found = memo
        return found

    def knows(self, transfer_id: str, now: float) -> bool:
        return any(self.get(direction, transfer_id, now) is not None for direction in Direction)

    def take_unsent(self, now: float) -> list[tuple[str, str]]:
        """`(transfer_id, lý do)` của mọi bia mộ `unsent`, theo thứ tự ghi; xóa cờ của chúng."""
        self.prune(now)
        result: list[tuple[str, str]] = []
        for (_, transfer_id), memo in self._entries.items():
            if isinstance(memo, _Tombstone) and memo.unsent:
                memo.unsent = False
                result.append((transfer_id, memo.reason))
        return result

    def prune(self, now: float) -> None:
        """Bỏ các mục đã hết TTL (nằm ở đầu bảng)."""
        import teleport.core.transfer as _transfer

        while self._entries:
            key, memo = next(iter(self._entries.items()))
            if now - memo.written_at < _transfer.REMEMBER_TTL:
                return
            del self._entries[key]

    def tombstones(self, now: float) -> list[tuple[Direction, str, _Tombstone]]:
        """Bia mộ còn hạn theo thứ tự ghi, không sửa bảng (truy vấn thuần)."""
        import teleport.core.transfer as _transfer

        return [
            (direction, transfer_id, memo)
            for (direction, transfer_id), memo in self._entries.items()
            if isinstance(memo, _Tombstone) and now - memo.written_at < _transfer.REMEMBER_TTL
        ]


@dataclass(slots=True, eq=False)
class _SendFile:
    """Trạng thái một file ở bên gửi, cấp ở `resume` đầu tiên của file, giải phóng khi `verified`."""

    n: int
    sent: Bitfield  # khối đã qua `block_read` ít nhất một lần (hoặc đã có sẵn lúc khôi phục)
    leaves: bytearray  # hash lần đọc đầu, bất biến sau khi ghi
    sent_count: int = 0
    sent_bytes: int = 0
    root: bytes | None = None
    checking: bool = False  # đang có `CheckSource`
    unhashed: Bitfield | None = None  # các khối đã nạp từ `have` lúc khôi phục, chưa băm lại
    seeded: bool = True  # False khi file của lượt khôi phục chưa qua lần `resume` đầu tiên


@dataclass(slots=True, eq=False)
class _Latest:
    """`resume` mới nhất của một lượt trên kết nối điều khiển hiện tại (bên gửi)."""

    file_index: int
    seq: int
    have: Bitfield
    full: bool


@dataclass(slots=True, eq=False)
class _Send:
    key: TransferKey
    offer: Offer
    names: tuple[str, ...]
    total_size: int
    verified: bytearray  # 1 byte mỗi file: 1 = đã `verified`
    accepted: bool = False
    verified_count: int = 0
    verified_bytes: int = 0
    states: dict[int, _SendFile] = field(default_factory=dict)
    swarm_bytes: dict[int, int] = field(default_factory=dict)
    served: bool = False  # đã từng cấp trạng thái file (đã phục vụ một `resume`)
    restored: bool = False
    expire_restored: bool = False
    latest: _Latest | None = None
    conn: _DataConn | None = None  # kết nối đang phục vụ
    retry_at: float | None = None  # lịch mở lại kết nối dữ liệu
    retry_msg: DataOpen | None = None
    idle_rounds: int = 0
    reported: TransferStatus | None = None
    delta_reused_bytes: int = 0
    paused: bool = False
    stream_mode: bool = False
    stream_seq: int = 0
    stream_files_sent: set[int] = field(default_factory=set)
    stream_retry_msg: DataStreamOpen | None = None
    selected_indices: frozenset[int] | None = None


@dataclass(slots=True, eq=False)
class _PipeFile:
    """Trạng thái một file nằm trong cửa sổ pipeline `stream-v1` của lượt nhận."""

    file_index: int
    size: int
    n: int
    bits: Bitfield
    leaves: bytearray
    have_count: int = 0
    have_bytes: int = 0
    pending: set[int] = field(default_factory=set)
    pending_bytes: int = 0
    unbatched: list[tuple[int, bytes]] = field(default_factory=list)
    batches: dict[int, list[tuple[int, bytes]]] = field(default_factory=dict)
    hw: int = -1
    root: bytes | None = None
    bad_count: int = 0
    verify_failures: int = 0
    rereading: bool = False
    reread_ok: bool = False
    finalizing: bool = False
    delta_pending: bool = False
    resume_sent: bool = False
    streams: int = 1


class _Phase(StrEnum):
    QUEUED = "queued"  # trong hàng `offer`, chưa tới lượt
    CHECKING = "checking"  # đầu hàng, đã phát `CheckSpace`
    ASKING = "asking"  # đầu hàng, đã phát `AskUser`
    RUNNING = "running"  # đã chấp nhận


@dataclass(slots=True, eq=False)
class _Recv:
    key: TransferKey
    offer: Offer
    names: tuple[str, ...]
    total_size: int
    phase: _Phase = _Phase.QUEUED
    check_id: int = 0  # `CheckSpace` mới nhất của lượt; kết quả mang số khác bị bỏ
    rechecking: bool = False  # ASKING: đang kiểm lại trên thư mục nhận mới (`recheck_space`)
    accept_pending: bool = False  # người dùng đã bấm Nhận trong lúc `rechecking`
    owns_temp: bool = False
    created: bool = False  # đã `temp_created` (hay từ `restore`): được gửi `accept`/`resume`
    expire_restored: bool = False  # từ `restore` với tuổi ≥ `RECONNECT_GRACE`: hết hạn ở `control_up`
    file_index: int = 0
    verified_bytes: int = 0
    # File hiện tại (mục 3.6–3.8 của spec).
    n_f: int = 0
    size_f: int = 0
    bits: Bitfield = field(default_factory=lambda: Bitfield(0))
    leaves: bytearray = field(default_factory=bytearray)
    have_count: int = 0
    have_bytes: int = 0
    pending: set[int] = field(default_factory=set)  # đã `WriteBlock` mà chưa `synced`
    pending_bytes: int = 0
    unbatched: list[tuple[int, bytes]] = field(default_factory=list)
    batches: dict[int, list[tuple[int, bytes]]] = field(default_factory=dict)  # token → lô
    hw: int = -1  # khối cao nhất đã phát `WriteBlock`
    root: bytes | None = None  # từ `complete`
    bad_count: int = 0
    verify_failures: int = 0
    idle_rounds: int = 0
    want_resume: bool = False  # cần gửi `resume` khi lô cuối `synced`
    sent_resume: bool = False  # đã gửi `resume` trên kết nối điều khiển hiện tại
    paused: bool = False  # người dùng chủ động tạm dừng lượt nhận
    # (file, seq, đủ bit) của `resume` đang có hiệu lực trên kết nối hiện tại; None từ lúc xin
    # `resume` mới (kể cả khi còn chờ `fsync`) để `data_open` của `resume` cũ bị từ chối.
    last_resume: tuple[int, int, bool] | None = None
    resume_at: float | None = None  # lịch xin `resume`
    open_wait_at: float | None = None  # máy này là server: hạn chờ `data_open` của `resume` vừa gửi
    rereading: bool = False
    finalizing: bool = False
    delta_pending: bool = False
    delta_reused_bytes: int = 0
    swarm_active: bool = False
    conn: _DataConn | None = None  # kết nối đang nhận
    reported: TransferStatus | None = None
    stream_mode: bool = False
    stream_seq: int = 0
    stream_retry_msg: DataStreamOpen | None = None
    pipe: dict[int, _PipeFile] = field(default_factory=dict)
    early_roots: dict[int, bytes] = field(default_factory=dict)
    pipe_next: int = 0
    next_finalize: int = 0
    selected_indices: tuple[int, ...] | None = None

    def is_selected(self, index: int) -> bool:
        if self.selected_indices is None:
            return 0 <= index < len(self.offer.files)
        pos = bisect.bisect_left(self.selected_indices, index)
        return pos < len(self.selected_indices) and self.selected_indices[pos] == index

    def first_selected_index(self) -> int:
        if self.selected_indices:
            return self.selected_indices[0]
        return 0

    def next_selected_index(self, after: int) -> int | None:
        if self.selected_indices is None:
            nxt = after + 1
            return nxt if nxt < len(self.offer.files) else None
        pos = bisect.bisect_right(self.selected_indices, after)
        return self.selected_indices[pos] if pos < len(self.selected_indices) else None

    def make_accept(self) -> Accept:
        if self.selected_indices is None:
            return Accept(self.key.transfer_id)
        n = len(self.offer.files)
        # Nếu danh sách chỉ số JSON có nguy cơ vượt khung điều khiển (1 MiB), chuyển sang
        # `file_bitfield` base64 (~167 KiB cho hẳn 1 000 000 tệp).
        if len(self.selected_indices) > n // 2:
            selected_set = frozenset(self.selected_indices)
            excluded = tuple(i for i in range(n) if i not in selected_set)
            if not excluded:
                return Accept(self.key.transfer_id)
            if len(excluded) <= 60_000:
                return Accept(self.key.transfer_id, excluded_indices=excluded)
        elif len(self.selected_indices) <= 60_000:
            return Accept(self.key.transfer_id, file_indices=self.selected_indices)
        bf = Bitfield(n)
        for idx in self.selected_indices:
            bf.set(idx)
        return Accept(self.key.transfer_id, file_bitfield=bf.to_base64())


_Transfer = _Send | _Recv


@dataclass(slots=True, eq=False)
class _Peer:
    """Trạng thái của một thiết bị: luật cắt ngang của mọi lượt với nó."""

    device_id: str
    control: tuple[int, bool] | None = None  # (control_id, máy này là client)
    caps: frozenset[str] = frozenset()
    next_seq: int = 1  # bên nhận
    max_seq: int = 0  # bên gửi
    pending: list[_DataConn] = field(default_factory=list)  # chờ `resume` (≤ MAX_PENDING_DATA)
    memory: _Memory = field(default_factory=_Memory)
    transfers: dict[tuple[Direction, str], _Transfer] = field(default_factory=dict)  # thứ tự tạo
    offers: list[_Recv] = field(default_factory=list)  # hàng `offer` chưa trả lời, đầu hàng trước
    running: _Recv | None = None  # lượt nhận đang chạy
    offline_since: float | None = None
    open_failures: int = 0
    unreachable_reported: bool = False
