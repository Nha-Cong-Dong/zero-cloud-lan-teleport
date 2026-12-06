"""Các kiểu dữ liệu, sự kiện, hành động và bản chụp khôi phục cho máy trạng thái truyền file (sans-IO)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from teleport.core.bitfield import Bitfield
from teleport.core.filenames import dedupe_offer_names, dedupe_offer_paths
from teleport.core.messages import (
    Accept,
    Cancel,
    Complete,
    DataOpen,
    DeltaMatch,
    DeltaProbe,
    FileEntry,
    Offer,
    Reject,
    Resume,
    Verified,
)


class Direction(StrEnum):
    """Chiều của lượt truyền, nhìn từ máy này."""

    SEND = "send"
    RECEIVE = "receive"


class TransferStatus(StrEnum):
    """Trạng thái của lượt chưa kết thúc (mvp F5)."""

    QUEUED = "queued"  # chờ lượt trước cùng thiết bị, cùng chiều
    WAITING = "waiting"  # chờ máy kia hay người dùng trả lời `offer`
    TRANSFERRING = "transferring"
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


TransferMessage = Offer | Accept | Reject | Resume | Complete | Verified | Cancel | DeltaProbe | DeltaMatch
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
