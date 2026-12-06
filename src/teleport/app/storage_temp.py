"""Thư mục tạm `.teleport/<transfer_id>/`, tệp `.part` và nhật ký `.state` cho tầng lưu trữ nhận."""

from __future__ import annotations

import datetime
import errno
import hashlib
import io
import itertools
import logging
import os
import re
import secrets
import stat
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from teleport import atomic
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, block_count, block_length
from teleport.core.resume_state import (
    COMPACT_WINDOW_BLOCKS,
    HEADER_SIZE,
    MAX_NAME_RECORDS,
    MAX_RECORD_BLOCKS,
    RECORD_MARK,
    RECORD_RESERVED,
    RECORD_TARGET,
    StateError,
    StateScan,
    StateWindowCollector,
    check_header,
    compact_length_for,
    compact_records,
    encode_clear,
    encode_clear_all,
    encode_header,
    encode_mark,
    encode_reserved,
    encode_target,
    iter_window_marks,
    max_state_length,
    needs_compaction,
)

if TYPE_CHECKING:
    from teleport.app.storage import ReceiveDir

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes
elif sys.platform == "darwin":
    import fcntl

FAT_MAX_FILE_SIZE = (1 << 32) - 1  # protocol mục 3.3 (`reject.file_too_large`, FAT32)
FAT_FS_TYPES = frozenset({"fat", "fat12", "fat16", "fat32", "vfat", "msdos", "umsdos"})
WINDOWS_MAX_PATH = 259
TEMP_PATH_RESERVE = 78
REPLACE_ATTEMPTS = atomic.REPLACE_ATTEMPTS  # protocol mục 4.4; đọc lúc dùng (test vá)
REPLACE_DELAY = atomic.REPLACE_DELAY
MAX_NAME_CANDIDATES = 100_000
TEMP_RETENTION = 7 * 24 * 3600.0
STATE_READ_CHUNK = 1 << 20  # cỡ đoạn khi đọc lại hay gộp `.state`; đọc lúc dùng (test vá)
TRANSFER_RECORD_NAME = "transfer.json"
MOVEFILE_REPLACE_EXISTING = 0x1
MOVEFILE_WRITE_THROUGH = 0x8

_LAYOUT_RE = re.compile(
    r"transfer\.json|(0|[1-9][0-9]{0,2})\.(part|state)"
    r"|(transfer\.json|(0|[1-9][0-9]{0,2})\.state)\.[0-9a-f]{16}\.tmp"
)
_LAYOUT_TMP_RE = re.compile(r"(transfer\.json|(0|[1-9][0-9]{0,2})\.state)\.[0-9a-f]{16}\.tmp")
_STATE_NAME_RE = re.compile(r"(0|[1-9][0-9]{0,2})\.state")

_O_BINARY = getattr(os, "O_BINARY", 0)
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_DIR_FLAGS = os.O_RDONLY | _O_DIRECTORY | _O_CLOEXEC
_DIR_NOFOLLOW_FLAGS = _DIR_FLAGS | _O_NOFOLLOW
_PART_FLAGS = os.O_RDWR | os.O_CREAT | os.O_EXCL | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC
_PART_REOPEN_FLAGS = os.O_RDWR | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC | _O_NONBLOCK
_RESERVE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC
_ATOMIC_TMP_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_BINARY | _O_CLOEXEC
_APPEND_FLAGS = os.O_WRONLY | os.O_APPEND | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC | _O_NONBLOCK
_READ_FLAGS = os.O_RDONLY | _O_BINARY | _O_NOFOLLOW | _O_CLOEXEC | _O_NONBLOCK

_TEMP_DIR_MODE = 0o700
_FILE_MODE = 0o666
_STATE_FILE_MODE = 0o600

_UNSAFE_OPEN_ERRNOS = frozenset({errno.ELOOP, errno.ENOTDIR})
_CHMOD_IGNORED_ERRNOS = frozenset({errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EROFS, errno.EINVAL})
_NAME_REJECTED_ERRNOS = frozenset({errno.EILSEQ, errno.EINVAL, errno.ENAMETOOLONG})
_FULLFSYNC_UNSUPPORTED_ERRNOS = frozenset({errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOTTY})
_REPARSE_TAG_NAME_SURROGATE = 0x20000000

_PRIVATE = object()

log = logging.getLogger("teleport.app.storage")


def _seam(name: str, default: Any) -> Any:
    """Đọc seam/hằng từ `teleport.app.storage` để mọi `monkeypatch` trên `storage` có hiệu lực."""
    mod = sys.modules.get("teleport.app.storage")
    if mod is not None:
        return getattr(mod, name, default)
    return default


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

    RUNNING = "running"
    DONE = "done"
    OTHER_NODE = "other_node"
    ORPHAN = "orphan"
    BROKEN = "broken"


class ResumeMode(StrEnum):
    """Nguồn và bước bắt đầu của `PartFile` (bảng “Phục hồi tên đích”)."""

    NORMAL = "normal"
    VERIFY_TARGET = "verify_target"
    REUSE_PLACEHOLDER = "reuse_placeholder"


@dataclass(frozen=True, slots=True)
class VolumeInfo:
    """Hệ file và dung lượng trống của ổ chứa thư mục nhận."""

    fs_type: str | None
    max_file_size: int | None
    free_bytes: int


@dataclass(frozen=True, slots=True)
class PathLimits:
    """Giới hạn độ dài đo lúc mở thư mục nhận."""

    max_path: int
    max_name_bytes: int


def _check_key(key: object) -> None:
    if key is not _PRIVATE:
        raise TypeError("không tạo trực tiếp: dùng ReceiveDir.open, create_temp, create_part")


def _identity(st: os.stat_result) -> tuple[int, int] | None:
    """Danh tính `(st_dev, st_ino)`; `st_ino` = 0 (FAT, ổ mạng) → None: chỉ so loại file và kích thước."""
    if st.st_ino == 0:
        return None
    return (st.st_dev, st.st_ino)


def _same_identity(identity: tuple[int, int] | None, st: os.stat_result) -> bool:
    return identity is None or (st.st_dev, st.st_ino) == identity


def _is_link(st: os.stat_result) -> bool:
    """Symlink, hoặc (Windows) reparse point name-surrogate như junction."""
    if stat.S_ISLNK(st.st_mode):
        return True
    if sys.platform == "win32":
        return bool(st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT) and bool(
            st.st_reparse_tag & _REPARSE_TAG_NAME_SURROGATE
        )
    return False


def _has_reparse_point(st: os.stat_result) -> bool:
    if sys.platform == "win32":
        return bool(st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return False


def _is_plain_file(st: os.stat_result) -> bool:
    """File thường, không phải liên kết, (Windows) không gắn reparse point nào."""
    return stat.S_ISREG(st.st_mode) and not _has_reparse_point(st)


def _errno_name(e: OSError) -> str:
    return errno.errorcode.get(e.errno, str(e.errno)) if e.errno is not None else "-"


def _retry_on_permission(action: Callable[[], None]) -> None:
    """Chạy `action`; `PermissionError` → ngủ REPLACE_DELAY rồi thử lại, tối đa REPLACE_ATTEMPTS lần."""
    attempts = max(1, _seam("REPLACE_ATTEMPTS", REPLACE_ATTEMPTS))
    delay = _seam("REPLACE_DELAY", REPLACE_DELAY)
    for attempt in range(attempts):
        try:
            action()
            return
        except PermissionError:
            if attempt >= attempts - 1:
                raise
            time.sleep(delay)


def _full_fsync(fd: int) -> None:
    """Làm bền dữ liệu của `fd`: macOS `F_FULLFSYNC` (không hỗ trợ → `os.fsync`), OS khác `os.fsync`."""
    if sys.platform == "darwin":
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except OSError as e:
            if e.errno not in _FULLFSYNC_UNSUPPORTED_ERRNOS:
                raise
    os.fsync(fd)


def _fsync_dir(fd: int) -> None:
    """POSIX: làm bền mục thư mục `fd` (qua `_full_fsync`); lỗi bỏ qua. Windows: không làm gì."""
    if sys.platform == "win32":
        return
    try:
        _seam("_full_fsync", _full_fsync)(fd)
    except OSError as e:
        log.debug("fsync thư mục lỗi (%s), bỏ qua", _errno_name(e))


def _before_atomic_replace(directory: Path, name: str) -> None:
    """Seam cho test: `_write_atomic_in` đã ghi và `fsync` file tạm của `name`, chưa đổi tên."""


if sys.platform == "win32":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _MoveFileExW = _kernel32.MoveFileExW
    _MoveFileExW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD)
    _MoveFileExW.restype = wintypes.BOOL

    def _move_file_ex(src: str, dst: str, flags: int) -> None:
        """`MoveFileExW`; lỗi → OSError từ `ctypes.WinError` (WinError 5/32 → PermissionError)."""
        if not _MoveFileExW(src, dst, flags):
            raise ctypes.WinError(ctypes.get_last_error())


def _utc_now() -> datetime.datetime:
    """Giờ tường UTC cho `done_at` của `transfer.json` (seam cho test)."""
    return datetime.datetime.now(datetime.UTC)


class _DirRef:
    """Thư mục đã mở để thao tác theo tên bên trong.

    POSIX: qua `fd` (`dir_fd`, mọi lần mở thêm `O_NOFOLLOW`); Windows: qua đường dẫn `path`, bên
    gọi giữ handle canh của thư mục đó. Không sở hữu fd: bên gọi đóng.
    """

    __slots__ = ("_fd", "_path")

    def __init__(self, path: str, fd: int | None) -> None:
        self._path = path
        self._fd = fd

    def _dir_fd(self) -> int:
        if self._fd is None:
            raise ValueError("thư mục đã đóng")
        return self._fd

    def join(self, name: str) -> str:
        return os.path.join(self._path, name)

    def lstat(self, name: str) -> os.stat_result:
        if sys.platform == "win32":
            return os.lstat(self.join(name))
        return os.lstat(name, dir_fd=self._dir_fd())

    def open(self, name: str, flags: int, mode: int = _FILE_MODE) -> int:
        if sys.platform == "win32":
            return os.open(self.join(name), flags, mode)
        return os.open(name, flags, mode, dir_fd=self._dir_fd())

    def unlink(self, name: str) -> None:
        """Xóa mục `name` (không theo liên kết); `PermissionError` → thử lại."""
        if sys.platform == "win32":
            path = self.join(name)
            _retry_on_permission(lambda: os.unlink(path))
            return
        fd = self._dir_fd()
        _retry_on_permission(lambda: os.unlink(name, dir_fd=fd))

    def listdir(self) -> list[str]:
        if sys.platform == "win32":
            return os.listdir(self._path)
        fd = os.open(".", _DIR_FLAGS, dir_fd=self._dir_fd())
        try:
            return os.listdir(fd)
        finally:
            os.close(fd)


def _write_all(fd: int, data: bytes | bytearray | memoryview) -> None:
    """Ghi hết `data` vào `fd`; ghi thiếu thì ghi tiếp tới đủ. Lỗi → OSError."""
    with memoryview(data) as raw:
        view = raw if raw.format == "B" and raw.ndim == 1 else raw.cast("B")
        written = 0
        total = view.nbytes
        while written < total:
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError(errno.EIO, "ghi không tiến được")
            written += n


def _read_limited(fd: int, limit: int) -> bytes:
    """Đọc từ `fd` tới hết file hay tới `limit` byte (đủ để biết file dài quá `limit − 1`)."""
    chunks: list[bytes] = []
    got = 0
    while got < limit:
        chunk = os.read(fd, min(limit - got, 1 << 20))
        if not chunk:
            break
        chunks.append(chunk)
        got += len(chunk)
    return b"".join(chunks)


def _refused(transfer_id: str) -> NotResumableError:
    return NotResumableError(f"lượt {transfer_id}: không khôi phục")


def _check_stop(stop: threading.Event | None, what: str) -> None:
    if stop is not None and stop.is_set():
        raise RereadStopped(f"{what}: bị dừng")


def _hash_blocks(fd: int, size: int, count: int, stop: threading.Event | None, label: str) -> bytearray:
    """Hash SHA-256 của từng khối đọc từ `fd` (từ đầu), nối liền; khối đọc thiếu giữ 32 byte 0."""
    result = bytearray(DIGEST_SIZE * count)
    if not count:
        return result
    buffer = bytearray(BLOCK_SIZE)
    os.lseek(fd, 0, os.SEEK_SET)
    with io.FileIO(fd, "r", closefd=False) as reader, memoryview(buffer) as view:
        for i in range(count):
            _check_stop(stop, label)
            length = block_length(size, i)
            got = 0
            while got < length:
                n = reader.readinto(view[got:length])
                if not n:
                    break
                got += n
            if got < length:
                break
            start = DIGEST_SIZE * i
            result[start : start + DIGEST_SIZE] = hashlib.sha256(view[:length]).digest()
    return result


def _clear_bits_from(bits: Bitfield, leaves: bytearray, start: int) -> list[int]:
    """Tắt mọi bit ≥ `start` (hash về 0); trả các chỉ số vừa tắt, tăng dần."""
    cleared: list[int] = []
    raw = bits.to_bytes()
    for byte_index in range(start >> 3, len(raw)):
        byte = raw[byte_index]
        if not byte:
            continue
        base = byte_index * 8
        for bit in range(8):
            i = base + bit
            if i >= start and byte & (0x80 >> bit):
                cleared.append(i)
    for i in cleared:
        bits.clear(i)
        leaves[i * DIGEST_SIZE : (i + 1) * DIGEST_SIZE] = bytes(DIGEST_SIZE)
    return cleared


def _write_atomic_in(
    temp: TransferTemp, name: str, chunks: Iterable[bytes | bytearray | memoryview]
) -> tuple[int, int] | None:
    """Ghi nguyên tử file `name` (`transfer.json` hay `<i>.state`) trong thư mục tạm của `temp`."""
    if name != TRANSFER_RECORD_NAME and _STATE_NAME_RE.fullmatch(name) is None:
        raise ValueError("chỉ ghi nguyên tử transfer.json hay <file_index>.state")
    ref = temp._ref()
    temp._check_dir()
    tmp = f"{name}.{secrets.token_hex(8)}.tmp"
    fd = ref.open(tmp, _ATOMIC_TMP_FLAGS, _STATE_FILE_MODE)
    moved = False
    try:
        try:
            for chunk in chunks:
                _write_all(fd, chunk)
            _seam("_full_fsync", _full_fsync)(fd)
            identity = _identity(os.fstat(fd))
        finally:
            os.close(fd)
        _seam("_before_atomic_replace", _before_atomic_replace)(temp.path, name)
        if sys.platform == "win32":
            temp._check_dir()
            src, dst = ref.join(tmp), ref.join(name)
            flags = MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH
            move_fn = _seam("_move_file_ex", _move_file_ex)
            _retry_on_permission(lambda: move_fn(src, dst, flags))
        else:
            temp_fd = temp._fd_or_raise()
            _retry_on_permission(lambda: os.replace(tmp, name, src_dir_fd=temp_fd, dst_dir_fd=temp_fd))
        moved = True
    except BaseException:
        if not moved:
            try:
                ref.unlink(tmp)
            except (OSError, ValueError) as e:
                log.debug("lượt %s: không xóa được file tạm (%s)", temp.transfer_id, type(e).__name__)
        raise
    if sys.platform != "win32":
        _seam("_fsync_dir", _fsync_dir)(temp._fd_or_raise())
    return identity


class _TempDir:
    """Thư mục lượt mở tạm cho `scan_temps` / `cleanup` (POSIX fd, Windows handle canh)."""

    def __init__(self, path: str, fd: int | None, guard: int | None) -> None:
        self.ref = _DirRef(path, fd)
        self._fd = fd
        self._guard = guard

    def dir_mtime(self) -> float:
        handle = self._fd if self._fd is not None else self._guard
        assert handle is not None
        return os.fstat(handle).st_mtime

    def close(self) -> None:
        for fd in (self._fd, self._guard):
            if fd is not None:
                _close_quietly(fd)
        self._fd = self._guard = None


class _TempRoot:
    """`.teleport` mở để liệt kê và mở các thư mục lượt (POSIX fd, Windows handle canh)."""

    def __init__(self, owner: ReceiveDir, path: str, fd: int | None, guard: int | None) -> None:
        self._owner = owner
        self._path = path
        self._fd = fd
        self._guard = guard

    def names(self) -> list[str]:
        return _DirRef(self._path, self._fd).listdir()

    def open_dir(self, transfer_id: str) -> _TempDir | None:
        """Mở thư mục lượt nếu là thư mục thật (POSIX: đúng chủ; Windows: giữ được handle canh)."""
        path = os.path.join(self._path, transfer_id)
        try:
            if sys.platform == "win32":
                st = os.lstat(path)
                if _is_link(st) or not stat.S_ISDIR(st.st_mode):
                    return None
                guard_fn = _seam("_guard", None)
                assert guard_fn is not None
                return _TempDir(path, None, guard_fn(path))
            assert self._fd is not None
            st = os.lstat(transfer_id, dir_fd=self._fd)
            if not stat.S_ISDIR(st.st_mode):
                return None
            fd = os.open(transfer_id, _DIR_NOFOLLOW_FLAGS, dir_fd=self._fd)
            try:
                if not self._owner._owner_ok(os.fstat(fd)):
                    os.close(fd)
                    return None
            except BaseException:
                os.close(fd)
                raise
            return _TempDir(path, fd, None)
        except (OSError, StorageError) as e:
            log.debug("lượt %s: bỏ qua thư mục tạm (%s)", transfer_id, type(e).__name__)
            return None

    def rmdir(self, transfer_id: str) -> bool:
        """`rmdir` thư mục lượt (không theo liên kết); True khi chính lần này xóa được."""
        try:
            if sys.platform == "win32":
                path = os.path.join(self._path, transfer_id)
                if _is_link(os.lstat(path)):
                    return False
                _retry_on_permission(lambda: os.rmdir(path))
            else:
                assert self._fd is not None
                os.rmdir(transfer_id, dir_fd=self._fd)
            return True
        except OSError as e:
            log.debug("lượt %s: không xóa được thư mục tạm (%s)", transfer_id, type(e).__name__)
            return False

    def close(self) -> None:
        for fd in (self._fd, self._guard):
            if fd is not None:
                _close_quietly(fd)
        self._fd = self._guard = None


class TransferTemp:
    """Thư mục tạm `<thư mục nhận>/.teleport/<transfer_id>/` của một lượt nhận."""

    def __init__(
        self,
        key: object,
        owner: ReceiveDir,
        transfer_id: str,
        path: Path,
        fd: int | None,
        record: Any,
        *,
        guards: tuple[int, int] | None = None,
        dir_identity: tuple[int, int] | None = None,
    ) -> None:
        _check_key(key)
        self._owner = owner
        self._transfer_id = transfer_id
        self._path = path
        self._fd = fd
        self._record = record
        self._record_identity: tuple[int, int] | None = None
        self._root_guard = guards[0] if guards is not None else None
        self._dir_guard = guards[1] if guards is not None else None
        self._dir_identity = dir_identity
        self._parts: dict[int, PartFile] = {}
        self._closed = False
        self._removed = False

    @property
    def transfer_id(self) -> str:
        return self._transfer_id

    @property
    def path(self) -> Path:
        """`<thư mục nhận>/.teleport/<transfer_id>`."""
        return self._path

    @property
    def record(self) -> Any:
        """Nội dung hiện tại của `transfer.json` (`finalize` cập nhật sau bước 7)."""
        return self._record

    @property
    def closed(self) -> bool:
        """True sau `remove_temp`, `close_temp` hoặc `ReceiveDir.close`."""
        return self._closed

    def create_part(self, file_index: int, size: int) -> PartFile:
        """Tạo `<file_index>.part` rỗng bằng `O_EXCL` và header `.state`."""
        from teleport.core.messages import MAX_OFFER_FILES

        if self._closed:
            raise ValueError("TransferTemp đã đóng")
        if type(file_index) is not int or not 0 <= file_index < MAX_OFFER_FILES:
            raise ValueError(f"file_index phải là số nguyên 0…{MAX_OFFER_FILES - 1}")
        count = block_count(size)
        files = self._record.offer.files
        if file_index >= len(files) or size != files[file_index].size:
            raise ValueError(f"file {file_index} không có trong transfer.json hay khác kích thước")
        if file_index in self._parts:
            raise ValueError(f"file_index {file_index} đã dùng trong lượt này")
        name = f"{file_index}.part"
        ref = self._ref()
        self._check_dir()
        fd = ref.open(name, _PART_FLAGS)
        identity: tuple[int, int] | None = None
        known = False
        try:
            identity = _identity(os.fstat(fd))
            known = True
            resume_log = ResumeLog._create(self, file_index, size, count)
        except BaseException:
            _close_quietly(fd)
            if known:
                self._owner._unlink_own(self, name, identity)
            raise
        part = PartFile(_PRIVATE, self, file_index, size, count, fd, identity, resume_log)
        self._parts[file_index] = part
        return part

    def _ref(self) -> _DirRef:
        if sys.platform != "win32" and self._fd is None:
            raise ValueError("TransferTemp đã đóng")
        return _DirRef(str(self._path), self._fd)

    def _check_dir(self) -> None:
        """Windows: còn giữ handle canh, và `<transfer_id>` vẫn là thư mục cũ, không phải liên kết."""
        if sys.platform != "win32":
            return
        if self._dir_guard is None or self._root_guard is None:
            raise UnsafeReceiveDirError(f"lượt {self._transfer_id}: không còn handle canh của thư mục tạm")
        st = os.lstat(self._path)
        same = st.st_ino == 0 or _same_identity(self._dir_identity, st)
        if _is_link(st) or not stat.S_ISDIR(st.st_mode) or not same:
            raise UnsafeReceiveDirError(f"lượt {self._transfer_id}: thư mục tạm đã bị thay")

    def _fd_or_raise(self) -> int:
        fd = self._fd
        if fd is None:
            raise ValueError("TransferTemp đã đóng")
        return fd

    def _close_dir_handle(self) -> None:
        """Đóng fd (POSIX) hay handle canh (Windows) của chính thư mục; giữ handle canh `.teleport`."""
        fd, self._fd = self._fd, None
        if fd is not None:
            _close_quietly(fd)
        guard, self._dir_guard = self._dir_guard, None
        if guard is not None:
            _close_quietly(guard)

    def _close_fd_quietly(self) -> None:
        self._close_dir_handle()
        guard, self._root_guard = self._root_guard, None
        if guard is not None:
            _close_quietly(guard)

    def _close_quietly(self) -> None:
        """Đóng mọi `PartFile` còn mở, nhật ký và fd/handle canh của thư mục; không xóa gì."""
        for part in self._parts.values():
            part._close_quietly()
        self._close_fd_quietly()
        self._closed = True


class ResumeLog:
    """Nhật ký `<file_index>.state` của một file (architecture mục 4), mở để nối thêm."""

    def __init__(
        self,
        key: object,
        temp: TransferTemp,
        file_index: int,
        size: int,
        count: int,
        fd: int,
        identity: tuple[int, int] | None,
        *,
        length: int,
        name_records: int,
        marked: int,
        target: str | None,
        reserved: str | None,
    ) -> None:
        _check_key(key)
        self._temp = temp
        self._file_index = file_index
        self._size = size
        self._count = count
        self._name = f"{file_index}.state"
        self._fd: int | None = fd
        self._identity = identity
        self._length = length
        self._name_records = name_records
        self._marked = marked
        self._target = target
        self._reserved = reserved
        self._broken = False
        self._closed = False

    @classmethod
    def _create(
        cls, temp: TransferTemp, file_index: int, size: int, count: int, *, target: str | None = None
    ) -> ResumeLog:
        """Ghi header (kèm `TARGET` + `RESERVED` nếu `target`) bằng `_write_atomic_in`, mở để nối."""
        chunks = cls._header_chunks(temp.transfer_id, file_index, size, target)
        identity = _write_atomic_in(temp, f"{file_index}.state", chunks)
        fd = cls._open_append(temp, f"{file_index}.state", identity)
        return cls(
            _PRIVATE,
            temp,
            file_index,
            size,
            count,
            fd,
            identity,
            length=sum(len(c) for c in chunks),
            name_records=2 if target is not None else 0,
            marked=0,
            target=target,
            reserved=target,
        )

    @classmethod
    def _reopen(
        cls,
        temp: TransferTemp,
        file_index: int,
        size: int,
        count: int,
        identity: tuple[int, int] | None,
        *,
        good_end: int,
        truncate: bool,
        name_records: int,
        marked: int,
        target: str | None,
        reserved: str | None,
    ) -> ResumeLog:
        """Mở `.state` đã đọc lại để nối; `truncate` → cắt về `good_end` rồi `fsync` trước khi nối."""
        name = f"{file_index}.state"
        fd = cls._open_append(temp, name, identity)
        try:
            if truncate:
                os.ftruncate(fd, good_end)
                _seam("_full_fsync", _full_fsync)(fd)
        except BaseException:
            _close_quietly(fd)
            raise
        return cls(
            _PRIVATE,
            temp,
            file_index,
            size,
            count,
            fd,
            identity,
            length=good_end,
            name_records=name_records,
            marked=marked,
            target=target,
            reserved=reserved,
        )

    @staticmethod
    def _header_chunks(transfer_id: str, file_index: int, size: int, target: str | None) -> list[bytes]:
        chunks = [encode_header(transfer_id, file_index, size)]
        if target is not None:
            enc_target = _seam("encode_target", encode_target)
            chunks += [enc_target(target), encode_reserved(target)]
        return chunks

    @staticmethod
    def _open_append(temp: TransferTemp, name: str, identity: tuple[int, int] | None) -> int:
        """Mở `name` để nối (`O_APPEND | O_NOFOLLOW`); khác danh tính file vừa ghi → `StorageError`."""
        temp._check_dir()
        fd = temp._ref().open(name, _APPEND_FLAGS, _STATE_FILE_MODE)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or not _same_identity(identity, st):
                raise StorageError(f"lượt {temp.transfer_id}: .state đã bị thay")
        except BaseException:
            _close_quietly(fd)
            raise
        return fd

    @property
    def length(self) -> int:
        """Độ dài hiện tại của `.state`, byte (kể cả header)."""
        return self._length

    @property
    def name_records(self) -> int:
        """Số bản ghi `TARGET` + `RESERVED` trong `.state` hiện tại."""
        return self._name_records

    @property
    def closed(self) -> bool:
        return self._closed

    def append(self, record: bytes) -> None:
        """Nối một bản ghi; có thể gộp trước (bản ghi tên gần trần) hay sau (`needs_compaction`)."""
        data = bytes(record)
        if not data:
            raise ValueError("bản ghi rỗng")
        kind = data[0]
        self._make_room(kind)
        fd = self._writable()
        try:
            _write_all(fd, data)
        except OSError:
            self._broken = True
            raise
        self._length += len(data)
        if kind == RECORD_MARK:
            self._marked = min(self._count, self._marked + int.from_bytes(data[1:3], "big"))
        elif kind in (RECORD_TARGET, RECORD_RESERVED):
            name = data[3:-4].decode("utf-8")
            self._name_records += 1
            if kind == RECORD_TARGET:
                self._target, self._reserved = name, None
            elif name == self._target:
                self._reserved = name
        if needs_compaction(self._length, self._estimate()):
            self.compact()

    def _make_room(self, kind: int) -> None:
        """Trước khi nối bản ghi loại `kind`: bản ghi tên mà số bản ghi tên ≥ `MAX_NAME_RECORDS` − 2 → gộp."""
        self._writable()
        if kind in (RECORD_TARGET, RECORD_RESERVED) and self._name_records >= MAX_NAME_RECORDS - 2:
            self.compact()

    def sync(self) -> None:
        """`fsync` `.state`. Đã đóng → ValueError; hỏng → `StorageError`; lỗi → OSError (hỏng từ đó)."""
        fd = self._writable()
        try:
            _seam("_full_fsync", _full_fsync)(fd)
        except OSError:
            self._broken = True
            raise

    def rewrite_header(self, *, target: str | None = None) -> None:
        """Thay `.state` bằng header (kèm `TARGET` + `RESERVED` của `target`) trong một lần ghi nguyên tử."""
        if self._closed:
            raise ValueError("ResumeLog đã đóng")
        chunks = self._header_chunks(self._temp.transfer_id, self._file_index, self._size, target)
        self._replace(
            chunks,
            marked=0,
            target=target,
            reserved=target,
            name_records=2 if target is not None else 0,
        )

    def compact(self) -> None:
        """Ghi lại bản gọn của chính `.state` dạng streaming theo cửa sổ, nguyên tử. Lỗi → nhật ký hỏng."""
        self._writable()
        self._close_fd()
        read_fd: int | None = None
        try:
            read_fd = self._temp._ref().open(self._name, _READ_FLAGS)
            st = os.fstat(read_fd)
            if not stat.S_ISREG(st.st_mode) or not _same_identity(self._identity, st):
                raise StorageError(f"lượt {self._temp.transfer_id}: .state đã bị thay")
            chunk_size = max(1, _seam("STATE_READ_CHUNK", STATE_READ_CHUNK))
            window_blocks = _seam("COMPACT_WINDOW_BLOCKS", COMPACT_WINDOW_BLOCKS)
            enc_target = _seam("encode_target", encode_target)
            scanner = StateScan(self._count, max_length=max_state_length(self._count))
            head = bytearray()
            try:
                while True:
                    chunk = os.read(read_fd, chunk_size)
                    if not chunk:
                        break
                    if len(head) < HEADER_SIZE:
                        head += chunk[: HEADER_SIZE - len(head)]
                    if not scanner.feed(chunk):
                        break
                scan = scanner.finish()
            except StateError as e:
                raise StorageError(f"lượt {self._temp.transfer_id}: .state hỏng") from e
            if not check_header(
                head,
                transfer_id=self._temp.transfer_id,
                file_index=self._file_index,
                size=self._size,
                block_size=BLOCK_SIZE,
            ):
                raise StorageError(f"lượt {self._temp.transfer_id}: header .state không khớp")

            marked = scan.bits.count()
            reserved_name = scan.target if scan.reserved else None
            name_records = (scan.target is not None) + (reserved_name is not None)

            if marked == 0:
                _close_quietly(read_fd)
                read_fd = None
                chunks: list[bytes] = [encode_header(self._temp.transfer_id, self._file_index, self._size)]
                if scan.target is not None:
                    chunks.append(enc_target(scan.target))
                    if scan.reserved:
                        chunks.append(encode_reserved(scan.target))
                self._replace(
                    chunks,
                    marked=0,
                    target=scan.target,
                    reserved=reserved_name,
                    name_records=name_records,
                )
                return

            assert scan.min_marked is not None and scan.max_marked is not None
            start = scan.min_marked
            stop = scan.max_marked + 1
            fd = read_fd

            def stream_compact() -> Iterator[bytes]:
                nonlocal read_fd
                try:
                    yield encode_header(self._temp.transfer_id, self._file_index, self._size)
                    if scan.target is not None:
                        yield enc_target(scan.target)
                        if scan.reserved:
                            yield encode_reserved(scan.target)
                    carry = bytearray()
                    for lo in range(start, stop, window_blocks):
                        hi = min(lo + window_blocks, stop)
                        os.lseek(fd, 0, os.SEEK_SET)
                        collector = StateWindowCollector(self._count, lo, hi, max_length=scan.good_end)
                        remaining = scan.good_end
                        try:
                            while remaining > 0:
                                chunk = os.read(fd, min(chunk_size, remaining))
                                if not chunk:
                                    break
                                remaining -= len(chunk)
                                if not collector.feed(chunk):
                                    break
                            window = collector.finish()
                        except StateError as e:
                            raise StorageError(f"lượt {self._temp.transfer_id}: .state hỏng") from e
                        if window.good_end != scan.good_end:
                            raise StorageError(f"lượt {self._temp.transfer_id}: .state đã bị thay")
                        yield from iter_window_marks(
                            window.bits,
                            window.leaves,
                            lo,
                            carry=carry,
                            flush=(hi == stop),
                        )
                finally:
                    if read_fd is not None:
                        _close_quietly(read_fd)
                        read_fd = None

            self._replace(
                stream_compact(),
                marked=marked,
                target=scan.target,
                reserved=reserved_name,
                name_records=name_records,
            )
        except BaseException:
            self._broken = True
            raise
        finally:
            if read_fd is not None:
                _close_quietly(read_fd)

    def close(self) -> None:
        """Đóng fd. Gọi lại được; không xóa gì."""
        self._closed = True
        self._close_fd()

    def _writable(self) -> int:
        if self._closed:
            raise ValueError("ResumeLog đã đóng")
        if self._broken or self._fd is None:
            raise StorageError(f"lượt {self._temp.transfer_id}, file {self._file_index}: .state hỏng")
        return self._fd

    def _estimate(self) -> int:
        return compact_length_for(min(self._marked, self._count), self._target, self._reserved)

    def _close_fd(self) -> None:
        fd, self._fd = self._fd, None
        if fd is not None:
            _close_quietly(fd)

    def _close_quietly(self) -> None:
        self.close()

    def _write_compact(
        self, bits: Bitfield, leaves: bytearray, target: str | None, reserved: str | None
    ) -> None:
        """Thay `.state` bằng bản gọn của `bits`, `leaves`, `target`, `reserved` (ghi theo đoạn)."""
        header = encode_header(self._temp.transfer_id, self._file_index, self._size)
        records = compact_records(bits, leaves, target, reserved is not None)
        self._replace(
            itertools.chain([header], records),
            marked=bits.count(),
            target=target,
            reserved=reserved,
            name_records=(target is not None) + (reserved is not None),
        )

    def _replace(
        self,
        chunks: Iterable[bytes],
        *,
        marked: int,
        target: str | None,
        reserved: str | None,
        name_records: int,
    ) -> None:
        """Đóng fd nối thêm, ghi nguyên tử `chunks`, mở lại để nối; đặt lại bộ đếm theo đúng file mới."""
        self._close_fd()
        length = 0

        def counted() -> Iterator[bytes]:
            nonlocal length
            for chunk in chunks:
                length += len(chunk)
                yield chunk

        try:
            identity = _write_atomic_in(self._temp, self._name, counted())
            fd = self._open_append(self._temp, self._name, identity)
        except BaseException:
            self._broken = True
            raise
        self._fd, self._identity = fd, identity
        self._length = length
        self._marked = marked
        self._target, self._reserved = target, reserved
        self._name_records = name_records
        self._broken = False


class PartFile:
    """File đang nhận của một file trong `offer`: `.part` và nhật ký `.state` (`log`)."""

    def __init__(
        self,
        key: object,
        temp: TransferTemp,
        file_index: int,
        size: int,
        count: int,
        fd: int | None,
        identity: tuple[int, int] | None,
        resume_log: ResumeLog,
        *,
        mode: ResumeMode = ResumeMode.NORMAL,
        end: int = 0,
        own_part: bool = True,
        target_name: str | None = None,
        target_identity: tuple[int, int] | None = None,
    ) -> None:
        _check_key(key)
        self._temp = temp
        self._file_index = file_index
        self._size = size
        self._block_count = count
        self._name = f"{file_index}.part"
        self._path = temp.path / self._name
        self._fd: int | None = fd
        self._identity = identity
        self._log = resume_log
        self._mode = mode
        self._end = end
        self._own_part = own_part
        self._target_name = target_name
        self._target_identity = target_identity
        self._sync_failed = False
        self._closed = False
        self._finalized = False

    @property
    def file_index(self) -> int:
        return self._file_index

    @property
    def size(self) -> int:
        return self._size

    @property
    def block_count(self) -> int:
        return self._block_count

    @property
    def path(self) -> Path:
        """`<thư mục tạm>/<file_index>.part`."""
        return self._path

    @property
    def log(self) -> ResumeLog:
        """Nhật ký `<file_index>.state` của file này."""
        return self._log

    @property
    def mode(self) -> ResumeMode:
        return self._mode

    @property
    def closed(self) -> bool:
        return self._closed

    def write_at(self, index: int, data: bytes | bytearray | memoryview) -> None:
        """Ghi khối `index` (đủ `block_length(size, index)` byte) tại `index × BLOCK_SIZE`."""
        fd = self._fd
        if fd is None:
            raise ValueError("PartFile đã đóng")
        if type(index) is not int or not 0 <= index < self._block_count:
            raise ValueError(f"index phải là số nguyên 0…{self._block_count - 1}")
        if isinstance(data, (bytes, bytearray)):
            view = memoryview(data)
        elif isinstance(data, memoryview):
            if not data.c_contiguous:
                raise ValueError("memoryview phải liền (C-contiguous)")
            view = data.cast("B")
        else:
            raise ValueError("data phải là bytes, bytearray hoặc memoryview")
        with view:
            total = view.nbytes
            if total != block_length(self._size, index):
                raise ValueError(f"khối {index} phải dài {block_length(self._size, index)} byte")
            offset = index * BLOCK_SIZE
            if offset > self._end:
                raise WriteGapError(f"{self._label()}: khối {index} nằm sau cuối phần đã ghi")
            written = 0
            try:
                if sys.platform == "win32":
                    os.lseek(fd, offset, os.SEEK_SET)
                    while written < total:
                        n = os.write(fd, view[written:])
                        if n <= 0:
                            raise OSError(errno.EIO, "ghi không tiến được")
                        written += n
                else:
                    while written < total:
                        n = os.pwrite(fd, view[written:], offset + written)
                        if n <= 0:
                            raise OSError(errno.EIO, "ghi không tiến được")
                        written += n
            finally:
                if written:
                    self._end = max(self._end, offset + written)

    def read_block(self, index: int) -> bytes:
        """Đọc đúng khối `index` đã ghi trong `.part` (hoặc file đích ở chế độ `VERIFY_TARGET`)."""
        if self._closed:
            raise ValueError("PartFile đã đóng")
        if type(index) is not int or not 0 <= index < self._block_count:
            raise ValueError(f"index phải là số nguyên 0…{self._block_count - 1}")
        length = block_length(self._size, index)
        offset = index * BLOCK_SIZE
        if self._mode is ResumeMode.VERIFY_TARGET:
            fd = self._temp._owner._open_target_readonly(self)
            if fd is None:
                raise OSError(errno.ENOENT, "không mở được file đích")
            try:
                return _read_exact_at(fd, offset, length)
            finally:
                _close_quietly(fd)
        fd = self._fd
        if fd is None:
            raise ValueError("PartFile đã đóng")
        if offset + length > self._end:
            raise OSError(
                errno.ENODATA if hasattr(errno, "ENODATA") else errno.EIO,
                "khối chưa được ghi vào .part",
            )
        return _read_exact_at(fd, offset, length)

    def sync(self) -> None:
        """Làm bền dữ liệu đã ghi (`_full_fsync`). Đã đóng → ValueError; lỗi `fsync` → OSError."""
        fd = self._fd
        if fd is None:
            raise ValueError("PartFile đã đóng")
        try:
            _seam("_full_fsync", _full_fsync)(fd)
        except OSError:
            self._sync_failed = True
            raise

    def commit(self, blocks: Sequence[tuple[int, bytes]]) -> None:
        """`SyncPart`: `fsync` `.part` → nối `MARK` các khối `blocks` → `fsync` `.state`."""
        fd = self._fd
        if fd is None or self._closed:
            raise ValueError("PartFile đã đóng")
        items = self._check_blocks(blocks)
        if self._sync_failed:
            raise StorageError(f"{self._label()}: fsync .part đã lỗi, không đánh dấu khối nữa")
        try:
            _seam("_full_fsync", _full_fsync)(fd)
        except OSError:
            self._sync_failed = True
            raise
        if not items:
            return
        for start in range(0, len(items), MAX_RECORD_BLOCKS):
            self._log.append(encode_mark(items[start : start + MAX_RECORD_BLOCKS]))
        self._log.sync()

    def clear(self, indices: Sequence[int] | None) -> None:
        """`ClearBlocks`: nối `CLEAR` các khối `indices`, `None` → `CLEAR_ALL`."""
        if self._closed:
            raise ValueError("PartFile đã đóng")
        if indices is None:
            self._log.append(encode_clear_all())
            return
        items = list(indices)
        for i in items:
            if type(i) is not int or not 0 <= i < self._block_count:
                raise ValueError(f"chỉ số khối phải là số nguyên 0…{self._block_count - 1}")
        for start in range(0, len(items), MAX_RECORD_BLOCKS):
            self._log.append(encode_clear(items[start : start + MAX_RECORD_BLOCKS]))

    def reread(self, *, stop: threading.Event | None = None) -> bytearray:
        """Đọc lại từ đĩa; trả hash SHA-256 của từng khối nối liền (32 × `block_count` byte)."""
        if self._closed:
            raise ValueError("PartFile đã đóng")
        if stop is not None and not isinstance(stop, threading.Event):
            raise ValueError("stop phải là None hoặc threading.Event")
        if self._mode is ResumeMode.VERIFY_TARGET:
            fd = self._temp._owner._open_target_readonly(self)
            if fd is None:
                return bytearray(DIGEST_SIZE * self._block_count)
            try:
                return _hash_blocks(fd, self._size, self._block_count, stop, self._label())
            finally:
                _close_quietly(fd)
        fd = self._fd
        if fd is None:
            raise ValueError("PartFile đã đóng")
        st_size = os.fstat(fd).st_size
        if st_size > self._size:
            os.ftruncate(fd, self._size)
            _seam("_full_fsync", _full_fsync)(fd)
        self._end = min(st_size, self._size)
        return _hash_blocks(fd, self._size, self._block_count, stop, self._label())

    def drop_target(self) -> None:
        """`VERIFY_TARGET` mà file đích sai: ghi lại header `.state`, rồi tạo `.part` rỗng mới (`O_EXCL`)."""
        if self._closed or self._mode is not ResumeMode.VERIFY_TARGET:
            raise ValueError("drop_target chỉ dùng khi mode là VERIFY_TARGET")
        ref = self._temp._ref()
        self._temp._check_dir()
        self._log.rewrite_header()
        self._target_name = self._target_identity = None
        try:
            fd = ref.open(self._name, _PART_FLAGS)
            try:
                identity = _identity(os.fstat(fd))
            except BaseException:
                _close_quietly(fd)
                raise
        except BaseException:
            self._closed = True
            raise
        self._fd, self._identity, self._own_part = fd, identity, True
        self._mode = ResumeMode.NORMAL
        self._end = 0

    def close(self) -> None:
        """Đóng fd `.part` và nhật ký. Gọi lại được; không xóa gì."""
        self._closed = True
        self._close_fd()
        self._log.close()

    def _close_fd(self) -> None:
        """Đóng fd `.part` (bước F1 của `finalize`); từ đây `closed`. Nhật ký vẫn mở."""
        self._closed = True
        fd, self._fd = self._fd, None
        if fd is not None:
            os.close(fd)

    def _close_quietly(self) -> None:
        self._closed = True
        fd, self._fd = self._fd, None
        if fd is not None:
            _close_quietly(fd)
        self._log._close_quietly()

    def _check_blocks(self, blocks: Sequence[tuple[int, bytes]]) -> list[tuple[int, bytes]]:
        """Kiểm `(index, sha256)` trước mọi I/O."""
        items: list[tuple[int, bytes]] = []
        try:
            for index, digest in blocks:
                if type(index) is not int or not 0 <= index < self._block_count:
                    raise ValueError(f"chỉ số khối phải là số nguyên 0…{self._block_count - 1}")
                if (
                    not isinstance(digest, bytes | bytearray | memoryview)
                    or len(bytes(digest)) != DIGEST_SIZE
                ):
                    raise ValueError(f"sha256 phải là {DIGEST_SIZE} byte")
                items.append((index, bytes(digest)))
        except TypeError as e:
            raise ValueError("blocks phải là các cặp (index, sha256)") from e
        return items

    def _label(self) -> str:
        """Nhãn cho log và thông điệp lỗi: chỉ `transfer_id` và `file_index`, không bao giờ tên file."""
        return f"lượt {self._temp.transfer_id}, file {self._file_index}"


def _read_exact_at(fd: int, offset: int, length: int) -> bytes:
    """Đọc đủ `length` byte tại `offset` của `fd`; thiếu byte thì ném `OSError`."""
    buf = bytearray()
    if sys.platform == "win32":
        os.lseek(fd, offset, os.SEEK_SET)
        while len(buf) < length:
            chunk = os.read(fd, length - len(buf))
            if not chunk:
                raise OSError(errno.EIO, f"đọc thiếu khối: {len(buf)}/{length}")
            buf.extend(chunk)
    else:
        while len(buf) < length:
            chunk = os.pread(fd, length - len(buf), offset + len(buf))
            if not chunk:
                raise OSError(errno.EIO, f"đọc thiếu khối: {len(buf)}/{length}")
            buf.extend(chunk)
    return bytes(buf)


def read_verified_file_block(path: Path, index: int, size: int, expected_digest: bytes) -> bytes | None:
    """Đọc và đối chiếu SHA-256 khối `index` từ file đã hoàn tất `path`; lỗi/sai hash → None."""
    if type(index) is not int or type(size) is not int:
        raise ValueError("index và size phải là số nguyên")
    length = block_length(size, index)
    offset = index * BLOCK_SIZE
    try:
        if sys.platform == "win32" and not _is_plain_file(os.lstat(path)):
            return None
        fd = os.open(path, _READ_FLAGS)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not _is_plain_file(st) or st.st_size != size:
            return None
        data = _read_exact_at(fd, offset, length)
    except OSError:
        return None
    finally:
        _close_quietly(fd)
    if hashlib.sha256(data).digest() != expected_digest:
        return None
    return data


def _close_quietly(fd: int) -> None:
    try:
        os.close(fd)
    except OSError as e:
        log.debug("đóng fd lỗi (%s)", _errno_name(e))
