"""Tiện ích hệ thống tệp, kiểm tra liên kết và thao tác an toàn cấp thấp cho `teleport.app.storage`."""

from __future__ import annotations

import contextlib
import ctypes
import datetime
import errno
import hashlib
import io
import logging
import os
import queue
import re
import secrets
import stat
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

from teleport.app.storage_types import (
    _ATOMIC_TMP_FLAGS,
    _CHMOD_IGNORED_ERRNOS,
    _DIR_FLAGS,
    _DIR_NOFOLLOW_FLAGS,
    _FILE_MODE,
    _FULLFSYNC_UNSUPPORTED_ERRNOS,
    _MOUNT_ESCAPE_RE,
    _PRIVATE,
    _READ_FLAGS,
    _REPARSE_TAG_NAME_SURROGATE,
    _STATE_FILE_MODE,
    _STATE_NAME_RE,
    _UNSAFE_OPEN_ERRNOS,
    FAT_FS_TYPES,
    MOVEFILE_REPLACE_EXISTING,
    MOVEFILE_WRITE_THROUGH,
    TEMP_PATH_RESERVE,
    TRANSFER_RECORD_NAME,
    WINDOWS_MAX_PATH,
    NotResumableError,
    PathLimits,
    PathTooLongError,
    RereadStopped,
    UnsafeReceiveDirError,
    VolumeInfo,
)
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, block_length
from teleport.core.filenames import MAX_NAME_BYTES
from teleport.core.messages import validate_transfer_id

if sys.platform == "win32":
    import msvcrt
    from ctypes import wintypes
elif sys.platform == "darwin":
    import fcntl

if TYPE_CHECKING:
    from teleport.app.storage_part import PartFile, TransferTemp

log = logging.getLogger("teleport.app.storage")


def _check_key(key: object) -> None:
    if key is not _PRIVATE:
        raise TypeError("không tạo trực tiếp: dùng ReceiveDir.open, create_temp, create_part")


def _units(path: str) -> int:
    """Độ dài `path` theo đơn vị của `PathLimits.max_path`."""
    if sys.platform == "win32":
        return len(path.encode("utf-16-le", "surrogatepass")) // 2
    return len(os.fsencode(path))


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


def _is_transfer_id(name: str) -> bool:
    try:
        validate_transfer_id(name)
    except ValueError:
        return False
    return True


def _retry_on_permission(action: Callable[[], None]) -> None:
    """Chạy `action`; `PermissionError` → ngủ REPLACE_DELAY rồi thử lại, tối đa REPLACE_ATTEMPTS lần."""
    import teleport.app.storage as _storage

    attempts = max(1, _storage.REPLACE_ATTEMPTS)
    for attempt in range(attempts):
        try:
            action()
            return
        except PermissionError:
            if attempt >= attempts - 1:
                raise
            time.sleep(_storage.REPLACE_DELAY)


_PREALLOCATE_HEADROOM = 256 * 1024 * 1024  # chừa ít nhất 256 MiB trống cho metadata và hệ thống


def _preallocate_extent(fd: int, size: int, fs_type: str | None) -> None:
    """Cấp phát sẵn extent trên đĩa cho file `.part` lớn (> 1 MiB) mà **không** đổi EOF.

    Giữ nguyên `st_size == 0` để bất biến `PartFile._end` / `WriteGapError` và phục hồi sau
    sập không bị ảnh hưởng. Chỉ áp dụng trên hệ file hỗ trợ (bỏ qua FAT/exFAT để tránh
    zero-fill đồng bộ) và khi phân vùng còn đủ dung lượng trống kèm khoảng dự phòng; mọi lỗi
    đều bỏ qua êm vì đây chỉ là gợi ý tối ưu hiệu năng.
    """
    if size <= BLOCK_SIZE:
        return
    if fs_type is not None and fs_type.lower() in FAT_FS_TYPES:
        return
    try:
        if sys.platform == "win32":
            if fs_type is None or fs_type.lower() != "ntfs":
                return
            handle = msvcrt.get_osfhandle(fd)
            info = _FileAllocationInfo(AllocationSize=size)
            _SetFileInformationByHandle(
                wintypes.HANDLE(handle),
                _FILE_ALLOCATION_INFO_CLASS,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
        elif sys.platform == "linux":
            # Tránh gọi fallocate khi vượt dung lượng trống: trên ext4, fallocate(FALLOC_FL_KEEP_SIZE)
            # có thể giữ lại các extent đã cấp dở dù trả ENOSPC, làm cạn sạch phân vùng.
            st = os.fstatvfs(fd)
            if size + _PREALLOCATE_HEADROOM > st.f_bavail * st.f_frsize:
                return
            # FALLOC_FL_KEEP_SIZE = 0x01: cấp extent không đổi st_size.
            libc = ctypes.CDLL(None, use_errno=True)
            falloc = getattr(libc, "fallocate64", None) or getattr(libc, "fallocate", None)
            if falloc is not None:
                falloc.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_int64, ctypes.c_int64)
                falloc.restype = ctypes.c_int
                if falloc(fd, 0x01, 0, size) != 0:
                    os.ftruncate(fd, 0)
        elif sys.platform == "darwin":
            st = os.fstatvfs(fd)
            if size + _PREALLOCATE_HEADROOM > st.f_bavail * st.f_frsize:
                return
            # F_PREALLOCATE (42): cấp phát vùng liên tiếp từ EOF, không đổi st_size.
            import struct as _struct

            f_preallocate = 42
            f_allocatecontig = 0x02
            f_allocateall = 0x04
            f_peofposmode = 3
            req = _struct.pack("IIqqq", f_allocatecontig | f_allocateall, f_peofposmode, 0, size, 0)
            try:
                fcntl.fcntl(fd, f_preallocate, req)
            except OSError:
                req_any = _struct.pack("IIqqq", f_allocateall, f_peofposmode, 0, size, 0)
                fcntl.fcntl(fd, f_preallocate, req_any)
    except Exception:
        log.debug("cấp phát trước extent %d byte thất bại, tiếp tục ghi thường", size, exc_info=True)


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
    """POSIX: làm bền mục của thư mục `fd` (qua `_full_fsync`); lỗi bỏ qua, log DEBUG. Windows: không làm gì.

    Một số hệ file (SMB…) không `fsync` được thư mục, như `teleport.atomic`.
    """
    import teleport.app.storage as _storage

    if sys.platform == "win32":
        return
    try:
        _storage._full_fsync(fd)
    except OSError as e:
        log.debug("fsync thư mục lỗi (%s), bỏ qua", _errno_name(e))


def _utc_now() -> datetime.datetime:
    """Giờ tường UTC cho `done_at` của `transfer.json` (seam cho test)."""
    return datetime.datetime.now(datetime.UTC)


def _after_target(target: Path) -> None:
    """Seam cho test: bước 1 của “Kết thúc một file” — `TARGET` của ứng viên `target` đã bền."""


def _after_reserve(target: Path) -> None:
    """Seam cho test: chạy sau khi file giữ chỗ đã bền, trước bước kiểm lại và đổi tên."""


def _after_reserved(target: Path) -> None:
    """Seam cho test: bước 4 — `RESERVED` của `target` đã bền, chưa đổi tên."""


def _after_replace(target: Path) -> None:
    """Seam cho test: bước 6 — file đã mang tên thật `target` và thư mục nhận đã `fsync`."""


def _after_record(target: Path) -> None:
    """Seam cho test: bước 7 — `transfer.json` đã ghi file `target` là `verified`, `.state` còn."""


def _before_atomic_replace(directory: Path, name: str) -> None:
    """Seam cho test: `_write_atomic_in` đã ghi và `fsync` file tạm của `name`, chưa đổi tên."""


def _path_limits(root: str) -> PathLimits:
    """Giới hạn độ dài đường dẫn và tên của thư mục `root` (architecture mục 4 “Thư mục nhận”)."""
    if sys.platform == "win32":
        return PathLimits(WINDOWS_MAX_PATH, MAX_NAME_BYTES)
    max_path = 1023
    max_name = MAX_NAME_BYTES
    try:
        value = os.pathconf(root, "PC_PATH_MAX")
        if value > 1:
            max_path = value - 1
    except (OSError, ValueError):
        pass
    try:
        value = os.pathconf(root, "PC_NAME_MAX")
        if value >= 1:
            max_name = min(MAX_NAME_BYTES, value)
    except (OSError, ValueError):
        pass
    return PathLimits(max_path, max_name)


def _unescape_mount_field(field: str) -> str:
    """Giải mã escape bát phân `\\NNN` của mountinfo (`\\040` dấu cách…); escape sai để nguyên."""

    def decode(match: re.Match[str]) -> str:
        value = int(match.group(1), 8)
        # Byte ≥ 0x80 giữ ở dạng surrogateescape, như os.fsdecode.
        return chr(value) if value < 0x80 else chr(0xDC00 + value)

    return _MOUNT_ESCAPE_RE.sub(decode, field)


def _parse_mountinfo(text: str, path: str) -> str | None:
    """`fstype` của mount point dài nhất chứa `path` trong nội dung `/proc/self/mountinfo`.

    Mỗi dòng: `id parent major:minor root mountpoint options [tùy chọn…] - fstype source superopts`.
    Mount point khớp khi bằng `path`, là `/`, hoặc là tiền tố của `path` theo ranh giới thành phần
    (`/mnt/usb` không khớp `/mnt/usb2/x`). Trùng mount point thì dòng sau thắng (mount sau che
    mount trước). Dòng hỏng bị bỏ qua; không khớp dòng nào → None. Không bao giờ raise.
    """
    best: str | None = None
    best_len = -1
    for line in text.split("\n"):
        fields = line.split(" ")
        try:
            separator = fields.index("-", 6)
        except ValueError:
            continue
        if separator + 1 >= len(fields) or not fields[separator + 1]:
            continue
        mount = _unescape_mount_field(fields[4])
        if not mount.startswith("/") or len(mount) < best_len:
            continue
        if mount == path or mount == "/" or path.startswith(mount + "/"):
            best, best_len = fields[separator + 1], len(mount)
    return best


if sys.platform == "win32":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _GetVolumePathNameW = _kernel32.GetVolumePathNameW
    _GetVolumePathNameW.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    _GetVolumePathNameW.restype = wintypes.BOOL

    _GetVolumeInformationW = _kernel32.GetVolumeInformationW
    _GetVolumeInformationW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
        wintypes.LPWSTR,
        wintypes.DWORD,
    )
    _GetVolumeInformationW.restype = wintypes.BOOL

    _SetFileAttributesW = _kernel32.SetFileAttributesW
    _SetFileAttributesW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD)
    _SetFileAttributesW.restype = wintypes.BOOL

    _MoveFileExW = _kernel32.MoveFileExW
    _MoveFileExW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD)
    _MoveFileExW.restype = wintypes.BOOL

    _CreateFileW = _kernel32.CreateFileW
    _CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    _CreateFileW.restype = wintypes.HANDLE

    _CloseHandle = _kernel32.CloseHandle
    _CloseHandle.argtypes = (wintypes.HANDLE,)
    _CloseHandle.restype = wintypes.BOOL

    _GetFileInformationByHandleEx = _kernel32.GetFileInformationByHandleEx
    _GetFileInformationByHandleEx.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    _GetFileInformationByHandleEx.restype = wintypes.BOOL

    _SetFileInformationByHandle = _kernel32.SetFileInformationByHandle
    _SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    _SetFileInformationByHandle.restype = wintypes.BOOL

    class _FileAttributeTagInfo(ctypes.Structure):
        _fields_ = (("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD))

    class _FileAllocationInfo(ctypes.Structure):
        _fields_ = (("AllocationSize", ctypes.c_int64),)

    _FS_NAME_CHARS = 261  # MAX_PATH + 1, như tài liệu GetVolumeInformationW
    _FILE_LIST_DIRECTORY = 0x0001
    _FILE_SHARE_READ = 0x1
    _FILE_SHARE_WRITE = 0x2
    _OPEN_EXISTING = 3
    _FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
    _FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    _FILE_ALLOCATION_INFO_CLASS = 5  # FileAllocationInfo (cấp phát extent, giữ nguyên EOF)
    _FILE_ATTRIBUTE_TAG_INFO_CLASS = 9  # FileAttributeTagInfo
    _INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    def _windows_fs_type(path: str) -> str | None:
        size = 2 * len(path) + 64  # đủ cho đường dẫn dài, kể cả dấu `\` cuối
        volume = ctypes.create_unicode_buffer(size)
        if not _GetVolumePathNameW(path, volume, size):
            return None
        fs_name = ctypes.create_unicode_buffer(_FS_NAME_CHARS)
        if not _GetVolumeInformationW(volume.value, None, 0, None, None, None, fs_name, _FS_NAME_CHARS):
            return None
        return fs_name.value or None

    def _move_file_ex(src: str, dst: str, flags: int) -> None:
        """`MoveFileExW`; lỗi → OSError từ `ctypes.WinError` (WinError 5/32 → PermissionError)."""
        if not _MoveFileExW(src, dst, flags):
            raise ctypes.WinError(ctypes.get_last_error())

    def _set_hidden(path: str, attributes: int) -> None:
        """Thêm FILE_ATTRIBUTE_HIDDEN, giữ các thuộc tính khác; lỗi → log DEBUG."""
        if not _SetFileAttributesW(path, attributes | stat.FILE_ATTRIBUTE_HIDDEN):
            log.debug("không đặt được thuộc tính ẩn cho .teleport (WinError %d)", ctypes.get_last_error())

    def _hold_dir(path: str) -> int:
        """Lấy “handle canh” của thư mục `path`; trả fd (đóng bằng `os.close`).

        `CreateFileW(FILE_LIST_DIRECTORY, FILE_SHARE_READ | FILE_SHARE_WRITE,
        FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT)`: không chia sẻ quyền xóa, nên
        khi handle còn mở không ai đổi tên, xóa hay thay thư mục đó (kể cả bằng junction); file bên
        trong vẫn tạo, đổi tên, xóa được. Kiểm trên chính handle (không `lstat` lại sau đó): không
        phải thư mục hay là reparse point name-surrogate → `UnsafeReceiveDirError`; lỗi mở → OSError.
        Chương trình khác (antivirus, trình lập chỉ mục) đang mở thư mục mà không chia sẻ ghi →
        `PermissionError` (WinError 32): thử lại như `_retry_on_permission`.
        """
        import teleport.app.storage as _storage

        attempts = max(1, _storage.REPLACE_ATTEMPTS)
        for attempt in range(attempts):
            handle = _CreateFileW(
                path,
                _FILE_LIST_DIRECTORY,
                _FILE_SHARE_READ | _FILE_SHARE_WRITE,
                None,
                _OPEN_EXISTING,
                _FILE_FLAG_BACKUP_SEMANTICS | _FILE_FLAG_OPEN_REPARSE_POINT,
                None,
            )
            if handle is not None and handle != _INVALID_HANDLE_VALUE:
                break
            error = ctypes.WinError(ctypes.get_last_error())
            if not isinstance(error, PermissionError) or attempt >= attempts - 1:
                raise error
            time.sleep(_storage.REPLACE_DELAY)
        try:
            info = _FileAttributeTagInfo()
            if not _GetFileInformationByHandleEx(
                handle, _FILE_ATTRIBUTE_TAG_INFO_CLASS, ctypes.byref(info), ctypes.sizeof(info)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            if not info.FileAttributes & stat.FILE_ATTRIBUTE_DIRECTORY:
                raise UnsafeReceiveDirError("mục trong cây .teleport không phải thư mục")
            if info.FileAttributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and (
                info.ReparseTag & _REPARSE_TAG_NAME_SURROGATE
            ):
                raise UnsafeReceiveDirError("mục trong cây .teleport là liên kết")
            return msvcrt.open_osfhandle(handle, os.O_RDONLY)
        except BaseException:
            _CloseHandle(handle)
            raise

elif sys.platform == "darwin":

    class _StatFs(ctypes.Structure):
        # struct statfs bố cục 64-bit inode (<sys/mount.h>, MFSTYPENAMELEN 16, MAXPATHLEN 1024).
        _fields_ = (
            ("f_bsize", ctypes.c_uint32),
            ("f_iosize", ctypes.c_int32),
            ("f_blocks", ctypes.c_uint64),
            ("f_bfree", ctypes.c_uint64),
            ("f_bavail", ctypes.c_uint64),
            ("f_files", ctypes.c_uint64),
            ("f_ffree", ctypes.c_uint64),
            ("f_fsid", ctypes.c_int32 * 2),
            ("f_owner", ctypes.c_uint32),
            ("f_type", ctypes.c_uint32),
            ("f_flags", ctypes.c_uint32),
            ("f_fssubtype", ctypes.c_uint32),
            ("f_fstypename", ctypes.c_char * 16),
            ("f_mntonname", ctypes.c_char * 1024),
            ("f_mntfromname", ctypes.c_char * 1024),
            ("f_flags_ext", ctypes.c_uint32),
            ("f_reserved", ctypes.c_uint32 * 7),
        )

    def _darwin_fs_type(path: str) -> str | None:
        libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
        try:
            statfs = getattr(libc, "statfs$INODE64")  # x86_64
        except AttributeError:
            statfs = libc.statfs  # arm64: bố cục 64-bit inode là mặc định
        statfs.argtypes = (ctypes.c_char_p, ctypes.POINTER(_StatFs))
        statfs.restype = ctypes.c_int
        buf = _StatFs()
        if statfs(os.fsencode(path), ctypes.byref(buf)) != 0:
            return None
        name: bytes = buf.f_fstypename
        return name.decode("utf-8", "replace") or None


def _guard(path: str) -> int:
    """Windows: handle canh của thư mục `path` qua seam `_hold_dir` (đọc lúc dùng). Nơi khác không gọi."""
    import teleport.app.storage as _storage

    if sys.platform == "win32":
        return _storage._hold_dir(path)
    raise AssertionError("handle canh chỉ có trên Windows")


def _fs_type_of(path: str) -> str | None:
    """Tên hệ file chứa `path` như hệ điều hành báo; không nhận ra hay lỗi → None. Không raise."""
    import teleport.app.storage as _storage

    try:
        if sys.platform == "win32":
            return _windows_fs_type(path)
        if sys.platform == "darwin":
            return _darwin_fs_type(path)
        if sys.platform.startswith("linux"):
            with open(_storage._MOUNTINFO_PATH, encoding="utf-8", errors="surrogateescape") as f:
                return _storage._parse_mountinfo(f.read(), path)
    except Exception as e:
        log.debug("không nhận ra hệ file: %s", type(e).__name__)
    return None


def volume_info(path: str | os.PathLike[str]) -> VolumeInfo:
    """Hệ file và dung lượng trống của ổ chứa `path` (ke_hoach mục 8, dòng FAT32).

    Hệ file thuộc `FAT_FS_TYPES` → `max_file_size = FAT_MAX_FILE_SIZE`; `exfat`, `fuseblk` và
    hệ file không nhận ra → None (lỗi `EFBIG` đi theo lỗi ghi đĩa). Lỗi đọc dung lượng → OSError.
    """
    import teleport.app.storage as _storage

    try:
        real = os.path.realpath(path)
    except (OSError, ValueError):
        fs_type = None
    else:
        fs_type = _storage._fs_type_of(real)
    if fs_type is not None:
        fs_type = fs_type.strip().lower() or None
    max_file_size = _storage.FAT_MAX_FILE_SIZE if fs_type in FAT_FS_TYPES else None
    free = _storage.shutil.disk_usage(path).free
    return VolumeInfo(fs_type=fs_type, max_file_size=max_file_size, free_bytes=free)


# --- thao tác theo tên trong một thư mục đã mở ------------------------------------------------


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
        # fd mới cho mỗi lần liệt kê: fd nhân bản dùng chung vị trí đọc thư mục.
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


_HASH_PARALLEL_MIN_BLOCKS = 16
_HASH_POOL_WORKERS = min(3, max(1, (os.cpu_count() or 1) // 2))
_hash_pool: ThreadPoolExecutor | None = None
_hash_pool_lock = threading.Lock()


def _get_hash_pool() -> ThreadPoolExecutor:
    """Trả về pool băm SHA-256 dùng chung (khởi tạo lười, không tạo thread lúc rảnh)."""
    global _hash_pool
    pool = _hash_pool
    if pool is None:
        with _hash_pool_lock:
            pool = _hash_pool
            if pool is None:
                pool = ThreadPoolExecutor(
                    max_workers=_HASH_POOL_WORKERS,
                    thread_name_prefix="teleport.hash",
                )
                _hash_pool = pool
    return pool


def _hash_blocks(fd: int, size: int, count: int, stop: threading.Event | None, label: str) -> bytearray:
    """Hash SHA-256 của từng khối đọc từ `fd` (từ đầu), nối liền; khối đọc thiếu giữ 32 byte 0.

    Tệp ≥ 16 khối trên máy đa nhân dùng đọc đĩa tuần tự kết hợp băm SHA-256 song song trên
    tối đa 4 thread với vòng đệm tĩnh ≤ 4 MiB (giữ mvp N3 và tránh random seek HDD).
    """
    result = bytearray(DIGEST_SIZE * count)
    if not count:
        return result
    os.lseek(fd, 0, os.SEEK_SET)
    if count < _HASH_PARALLEL_MIN_BLOCKS or _HASH_POOL_WORKERS <= 1:
        buffer = bytearray(BLOCK_SIZE)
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
                    break  # hết file: khối này và mọi khối sau giữ 32 byte 0
                start = DIGEST_SIZE * i
                result[start : start + DIGEST_SIZE] = hashlib.sha256(view[:length]).digest()
        return result

    pool = _get_hash_pool()
    free_bufs: queue.SimpleQueue[bytearray] = queue.SimpleQueue()
    for _ in range(_HASH_POOL_WORKERS):
        free_bufs.put(bytearray(BLOCK_SIZE))
    in_flight: deque[tuple[int, Future[bytes]]] = deque()

    def _hash_and_release(buf: bytearray, length: int) -> bytes:
        try:
            return hashlib.sha256(memoryview(buf)[:length]).digest()
        finally:
            free_bufs.put(buf)

    try:
        with io.FileIO(fd, "r", closefd=False) as reader:
            for i in range(count):
                _check_stop(stop, label)
                while in_flight and in_flight[0][1].done():
                    done_idx, done_fut = in_flight.popleft()
                    start = DIGEST_SIZE * done_idx
                    result[start : start + DIGEST_SIZE] = done_fut.result()
                buf = free_bufs.get()
                length = block_length(size, i)
                got = 0
                with memoryview(buf) as view:
                    while got < length:
                        n = reader.readinto(view[got:length])
                        if not n:
                            break
                        got += n
                if got < length:
                    free_bufs.put(buf)
                    break  # hết file: khối này và mọi khối sau giữ 32 byte 0
                in_flight.append((i, pool.submit(_hash_and_release, buf, length)))
        while in_flight:
            _check_stop(stop, label)
            done_idx, done_fut = in_flight.popleft()
            start = DIGEST_SIZE * done_idx
            result[start : start + DIGEST_SIZE] = done_fut.result()
    finally:
        for _, fut in in_flight:
            fut.cancel()
        for _, fut in in_flight:
            if not fut.cancelled():
                with contextlib.suppress(BaseException):
                    fut.result()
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
    """Ghi nguyên tử file `name` (`transfer.json` hay `<i>.state`) trong thư mục tạm của `temp`.

    Tạo `"{name}.{16 hex}.tmp"` bằng `O_CREAT | O_EXCL | O_NOFOLLOW` (quyền `0o600`), ghi các
    đoạn, `fsync`, đóng; seam `_before_atomic_replace`; đổi tên đè lên `name` (POSIX `os.replace`
    qua `dir_fd` của thư mục tạm; Windows kiểm `<transfer_id>` còn là thư mục cũ, không phải liên
    kết, rồi `MoveFileExW(REPLACE_EXISTING | WRITE_THROUGH)`), thử lại khi `PermissionError`;
    POSIX `fsync` thư mục tạm (`_fsync_dir`). Trả danh tính file mới (None khi `st_ino` = 0).

    Bên gọi phải đóng mọi handle tới `name` trước. `name` khác hai dạng trên → ValueError. Lỗi →
    xóa file tạm (bỏ qua lỗi xóa), ném OSError nguyên trạng: `name` hoặc là bản cũ, hoặc đã là
    bản mới. Windows không giữ được handle canh → `UnsafeReceiveDirError`, không làm gì (A1).
    """
    import teleport.app.storage as _storage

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
            _storage._full_fsync(fd)
            identity = _identity(os.fstat(fd))
        finally:
            os.close(fd)
        _storage._before_atomic_replace(temp.path, name)
        if sys.platform == "win32":
            temp._check_dir()
            src, dst = ref.join(tmp), ref.join(name)
            flags = MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH
            _retry_on_permission(lambda: _storage._move_file_ex(src, dst, flags))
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
        _storage._fsync_dir(temp._fd_or_raise())
    return identity


def _check_root_length(root: str) -> PathLimits:
    import teleport.app.storage as _storage

    limits = _storage._path_limits(root)
    if _units(root) + TEMP_PATH_RESERVE > limits.max_path:
        raise PathTooLongError("đường dẫn thư mục nhận quá dài: không còn chỗ cho file tạm và tên file")
    return limits


def _raise_if_unsafe_open(e: OSError) -> None:
    if e.errno in _UNSAFE_OPEN_ERRNOS:
        raise UnsafeReceiveDirError("cây .teleport có liên kết hoặc mục không phải thư mục") from e


def _open_dir_nofollow(entry: str, dir_fd: int) -> int:
    """POSIX: mở thư mục con `entry` của `dir_fd` bằng `O_NOFOLLOW`; liên kết → `UnsafeReceiveDirError`."""
    try:
        return os.open(entry, _DIR_NOFOLLOW_FLAGS, dir_fd=dir_fd)
    except OSError as e:
        _raise_if_unsafe_open(e)
        raise


def _fchmod_tolerant(fd: int, mode: int) -> None:
    """POSIX `fchmod`; hệ file không hỗ trợ quyền (EPERM, ENOTSUP…) → bỏ qua, log DEBUG."""
    if sys.platform == "win32":
        return
    try:
        os.fchmod(fd, mode)
    except OSError as e:
        if e.errno not in _CHMOD_IGNORED_ERRNOS:
            raise
        log.debug("không chmod được .teleport (%s), bỏ qua", _errno_name(e))


def _set_mtime(target: int | Path, mtime_ms: int, part: PartFile) -> None:
    """`atime` = giờ hiện tại, `mtime` = `mtime_ms`; mọi lỗi (kể cả tràn `time_t`/FILETIME) bỏ qua."""
    try:
        os.utime(target, ns=(time.time_ns(), mtime_ms * 1_000_000))
    except (OSError, OverflowError, ValueError) as e:
        log.debug("%s: không đặt được mtime (%s)", part._label(), type(e).__name__)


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
