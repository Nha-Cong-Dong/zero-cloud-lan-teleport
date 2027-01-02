"""Hằng số, ngoại lệ và kiểu dữ liệu cho `teleport.app.storage`."""

from __future__ import annotations

import errno
import os
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from teleport import atomic
from teleport.core.bitfield import Bitfield
from teleport.core.resume_state import TransferRecord

if TYPE_CHECKING:
    from teleport.app.storage_part import PartFile, TransferTemp


FAT_MAX_FILE_SIZE = (1 << 32) - 1  # protocol mục 3.3 (`reject.file_too_large`, FAT32)
# Tên hệ file (chữ thường) có trần FAT_MAX_FILE_SIZE (architecture mục 4 “Thư mục nhận”).
FAT_FS_TYPES = frozenset({"fat", "fat12", "fat16", "fat32", "vfat", "msdos", "umsdos"})
# MAX_PATH 260 trừ ký tự NUL, đơn vị UTF-16 code unit; áp cả khi máy đã bật long path.
WINDOWS_MAX_PATH = 259
# Phần độ dài thư mục nhận phải chừa (architecture mục 4 “Thư mục nhận”): file dài nhất của thư mục
# tạm, `<root>\.teleport\<transfer_id>\transfer.json.<16 hex>.tmp`, dài root + 78 ≤ 259; chặt hơn
# thư mục `<root>\.teleport\<transfer_id>` (root + 43 ≤ MAX_PATH − 12 − 1 = 247, CreateDirectoryW
# chừa chỗ cho tên 8.3) và `.part` dài nhất (root + 52 ≤ 259).
TEMP_PATH_RESERVE = 78
REPLACE_ATTEMPTS = atomic.REPLACE_ATTEMPTS  # protocol mục 4.4; đọc lúc dùng (test vá)
REPLACE_DELAY = atomic.REPLACE_DELAY
MAX_NAME_CANDIDATES = 100_000  # trần an toàn nội bộ khi chọn tên (docstring module)
# Thư mục lượt không còn hoạt động: dọn sau 7 ngày nếu không phải lượt của máy này (architecture
# mục 4 “Dọn tạm”); giây, đọc lúc dùng.
TEMP_RETENTION = 7 * 24 * 3600.0
STATE_READ_CHUNK = 1 << 20  # cỡ đoạn khi đọc lại hay gộp `.state`; đọc lúc dùng (test vá)
TRANSFER_RECORD_NAME = "transfer.json"
VERIFIED_LOG_NAME = "verified.log"
VERIFIED_CHECKPOINT_INTERVAL = 16
MAX_VERIFIED_LOG_BYTES = 65_536
# Cờ của MoveFileExW (chỉ dùng trên Windows; architecture mục 4, ghi chú nền tảng).
MOVEFILE_REPLACE_EXISTING = 0x1
MOVEFILE_WRITE_THROUGH = 0x8

_MOUNTINFO_PATH = "/proc/self/mountinfo"

# Bố cục `<transfer_id>/` (architecture mục 4; `file_index` 0…999_999). Luôn `fullmatch`; lớp
# `[0-9]` chứ không `\d` (khớp cả chữ số Unicode).
_LAYOUT_RE = re.compile(
    r"transfer\.json|verified\.log|(0|[1-9][0-9]{0,5})\.(part|state)"
    r"|(transfer\.json|(0|[1-9][0-9]{0,5})\.state)\.[0-9a-f]{16}\.tmp"
)
_LAYOUT_TMP_RE = re.compile(r"(transfer\.json|(0|[1-9][0-9]{0,5})\.state)\.[0-9a-f]{16}\.tmp")
_STATE_NAME_RE = re.compile(r"(0|[1-9][0-9]{0,5})\.state")
_PART_NAME_RE = re.compile(r"(0|[1-9][0-9]{0,5})\.part")

# Cờ nào hệ điều hành không có thì lấy 0. Windows bắt buộc O_BINARY.
_O_BINARY = getattr(os, "O_BINARY", 0)
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
# Mở file có sẵn để kiểm (rồi `fstat`): FIFO cài sẵn không làm `open` treo thread đĩa. Với file
# thường cờ này không có tác dụng.
_O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_DIR_FLAGS = os.O_RDONLY | _O_DIRECTORY | _O_CLOEXEC
_DIR_NOFOLLOW_FLAGS = _DIR_FLAGS | _O_NOFOLLOW
_PART_FLAGS = os.O_RDWR | os.O_CREAT | os.O_EXCL | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC
_PART_REOPEN_FLAGS = os.O_RDWR | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC | _O_NONBLOCK
_RESERVE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC
_ATOMIC_TMP_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_BINARY | _O_CLOEXEC
_APPEND_FLAGS = os.O_WRONLY | os.O_APPEND | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC | _O_NONBLOCK
_VERIFIED_LOG_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_APPEND | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC
_READ_FLAGS = os.O_RDONLY | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC | _O_NONBLOCK

# Chỉ dùng trên Linux/macOS. Windows tạo `.teleport` và `<transfer_id>` không truyền mode: từ
# Python 3.12.4 (CVE-2024-4030), `os.mkdir(path, 0o700)` gắn một DACL được bảo vệ (chỉ SYSTEM,
# Administrators, OWNER RIGHTS); `.part` kế thừa DACL đó và `MoveFileExW` giữ nguyên nó khi đổi
# tên, nên file nhận xong không kế thừa ACL của thư mục nhận như file tải về thường. Trên Windows
# dữ liệu đang nhận được che bằng ACL của chính thư mục nhận.
_TEMP_DIR_MODE = 0o700
_FILE_MODE = 0o666  # umask vẫn áp: file nhận xong mang quyền như file tải về thường
_STATE_FILE_MODE = 0o600  # `transfer.json`, `.state`: chỉ chủ đọc được

# Mở thư mục bằng O_NOFOLLOW | O_DIRECTORY: symlink → ELOOP, không phải thư mục → ENOTDIR.
_UNSAFE_OPEN_ERRNOS = frozenset({errno.ELOOP, errno.ENOTDIR})
# fchmod lỗi trên hệ file không hỗ trợ quyền POSIX (vfat, exfat, ntfs-3g, cifs): bỏ qua.
_CHMOD_IGNORED_ERRNOS = frozenset({errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EROFS, errno.EINVAL})
# Hệ file từ chối tên (APFS: code point lạ; vfat không UTF-8; tên quá dài) → tên dự phòng.
_NAME_REJECTED_ERRNOS = frozenset({errno.EILSEQ, errno.EINVAL, errno.ENAMETOOLONG})
# F_FULLFSYNC không được hỗ trợ (ví dụ SMB) → lùi về os.fsync.
_FULLFSYNC_UNSUPPORTED_ERRNOS = frozenset({errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOTTY})

# Reparse point có bit name-surrogate (symlink, junction) mới là liên kết; OneDrive Files
# On-Demand gắn reparse point không có bit này cho thư mục bình thường.
_REPARSE_TAG_NAME_SURROGATE = 0x20000000

_MOUNT_ESCAPE_RE = re.compile(r"\\([0-3][0-7]{2})")

_PRIVATE = object()  # constructor của các lớp dưới đây không phải API công khai


class StorageError(Exception):
    """Lỗi của tầng lưu file nhận; `__cause__` giữ `OSError` gốc nếu có."""


class UnsafeReceiveDirError(StorageError):
    """Cây `.teleport` có symlink/junction, mục không phải thư mục, hay chủ không hợp lệ."""


class PathTooLongError(StorageError):
    """Đường dẫn thư mục nhận quá dài: không còn chỗ cho file tạm hay tên file."""


class TempExistsError(StorageError):
    """`.teleport/<transfer_id>` đã có mà không dùng lại được, hay đang được dùng; nội dung cũ không đổi."""


class ReceiveDirMissingError(StorageError):
    """Thư mục nhận đã mất sau `open` và không tạo lại được (thư mục cha cũng không còn, hay tên bị chiếm)."""


class NameUnavailableError(StorageError):
    """Hệ file từ chối cả tên dự phòng, hoặc đã thử quá `MAX_NAME_CANDIDATES` tên."""


class RereadStopped(StorageError):
    """`reread` hay `open_for_resume` bị dừng bằng `stop`."""


class WriteGapError(StorageError):
    """Ghi khối này sẽ tạo lỗ sau cuối phần đã ghi của `.part`; file không đổi."""


class NotResumableError(StorageError):
    """`open_for_resume` từ chối lượt này (liên kết, file lạ, bản ghi đổi, đang bận…); đĩa không đổi."""


class TempKind(StrEnum):
    """Loại thư mục lượt mà `scan_temps` thấy (architecture mục 4 “Khôi phục”)."""

    RUNNING = "running"  # `transfer.json` hợp lệ, của máy này, máy gửi còn tin cậy, chưa xong
    DONE = "done"  # như trên, đã xong (`done_at`)
    OTHER_NODE = "other_node"  # `transfer.json` hợp lệ của máy nhận khác (dùng chung thư mục nhận)
    ORPHAN = "orphan"  # không có `transfer.json`, hay máy gửi không còn tin cậy
    BROKEN = "broken"  # `transfer.json` hỏng, vượt trần, là liên kết hay không phải file thường


class ResumeMode(StrEnum):
    """Nguồn và bước bắt đầu của `PartFile` (bảng “Phục hồi tên đích”)."""

    NORMAL = "normal"  # `.part` thường; `finalize` từ bước 1
    VERIFY_TARGET = "verify_target"  # không có `.part`: đọc lại file đích; `finalize` từ bước 6
    REUSE_PLACEHOLDER = "reuse_placeholder"  # dùng lại file giữ chỗ đã có; `finalize` từ bước 5


@dataclass(frozen=True, slots=True)
class VolumeInfo:
    """Hệ file và dung lượng trống của ổ chứa thư mục nhận."""

    # Tên hệ file chữ thường như OS báo ("ntfs", "fat32", "vfat", "msdos", "exfat", "apfs",
    # "ext4", "fuseblk"…); None = không nhận ra.
    fs_type: str | None
    max_file_size: int | None  # FAT_MAX_FILE_SIZE với hệ file FAT; None = không có giới hạn đã biết
    free_bytes: int  # shutil.disk_usage(root).free


@dataclass(frozen=True, slots=True)
class PathLimits:
    """Giới hạn độ dài đo lúc mở thư mục nhận."""

    max_path: int  # đường dẫn đầy đủ tối đa, không tính NUL; Windows: UTF-16 code unit, POSIX: byte
    max_name_bytes: int  # tên tối đa, byte UTF-8, ≤ 255


@dataclass(frozen=True, slots=True)
class TempScan:
    """Một thư mục lượt trong `.teleport` (`ReceiveDir.scan_temps`).

    `record`: `transfer.json` đã giải mã (None khi không có hay hỏng); `last_activity`: “hoạt
    động cuối” theo giờ tường (giây từ epoch, architecture mục 4 “Dọn tạm”), None nếu không đọc được.
    """

    transfer_id: str
    kind: TempKind
    record: TransferRecord | None
    last_activity: float | None


@dataclass(frozen=True, slots=True)
class ResumeHandle:
    """Lượt nhận đã mở lại bằng `ReceiveDir.open_for_resume`.

    `bits`, `leaves`: khối đã có và hash từng khối (khối bit 0 có hash 0) sau khi đã tắt mọi khối
    không nằm trọn trong `.part`; `part_blocks`: số khối đầu nằm trọn trong `.part` (`n` nếu
    `.part` đủ `size`, hay ở `VERIFY_TARGET`). `temp.record` là `record`.
    """

    temp: TransferTemp
    record: TransferRecord
    file_index: int
    part: PartFile
    bits: Bitfield
    leaves: bytearray
    part_blocks: int
    mode: ResumeMode
    last_activity: float
