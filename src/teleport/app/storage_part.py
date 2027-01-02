"""Quản lý thư mục tạm và tệp `.part` (`TransferTemp`, `PartFile`) cho `teleport.app.storage`."""

from __future__ import annotations

import errno
import logging
import os
import stat
import sys
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from teleport.app.storage_fs import (
    _check_key,
    _close_quietly,
    _DirRef,
    _fs_type_of,
    _guard,
    _hash_blocks,
    _identity,
    _is_link,
    _read_exact_at,
    _retry_on_permission,
    _same_identity,
)
from teleport.app.storage_resume import (
    ResumeLog,
    _MemoryResumeLog,
)
from teleport.app.storage_types import (
    _DIR_NOFOLLOW_FLAGS,
    _PART_FLAGS,
    _PRIVATE,
    ResumeMode,
    StorageError,
    UnsafeReceiveDirError,
    WriteGapError,
)
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, block_count, block_length
from teleport.core.messages import MAX_OFFER_FILES
from teleport.core.resume_state import (
    MAX_RECORD_BLOCKS,
    TransferRecord,
    encode_clear,
    encode_clear_all,
    encode_mark,
)

if TYPE_CHECKING:
    from teleport.app.storage import ReceiveDir

log = logging.getLogger("teleport.app.storage")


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
                return _TempDir(path, None, _guard(path))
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
    """Thư mục tạm `<thư mục nhận>/.teleport/<transfer_id>/` của một lượt nhận.

    Chỉ `ReceiveDir.create_temp` hay `open_for_resume` tạo. POSIX: giữ fd của thư mục tới
    `remove_temp`, `close_temp` hay `ReceiveDir.close`, mọi thao tác bên trong đi qua fd này.
    Windows: giữ handle canh của `.teleport` và của chính thư mục suốt thời gian đó.
    """

    def __init__(
        self,
        key: object,
        owner: ReceiveDir,
        transfer_id: str,
        path: Path,
        fd: int | None,
        record: TransferRecord,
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
        # Windows: (handle canh `.teleport`, handle canh `<transfer_id>`), fd do `_hold_dir` trả.
        self._root_guard = guards[0] if guards is not None else None
        self._dir_guard = guards[1] if guards is not None else None
        self._dir_identity = dir_identity
        self._parts: dict[int, PartFile] = {}  # mọi .part đã tạo, kể cả đã finalize
        self._taken_cache: dict[str, set[str]] = {}  # cache dedupe_key từng thư mục đích trong lượt
        self._verified_fd: int | None = None  # fd append-only cho verified.log (lô > 16 file)
        self._verified_log_bytes: int = 0
        self._fs_type_probed = False
        self._fs_type: str | None = None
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
    def record(self) -> TransferRecord:
        """Nội dung hiện tại của `transfer.json` (`finalize` cập nhật sau bước 7)."""
        return self._record

    @property
    def closed(self) -> bool:
        """True sau `remove_temp`, `close_temp` hoặc `ReceiveDir.close`."""
        return self._closed

    def create_part(self, file_index: int, size: int, *, fast_small: bool = False) -> PartFile:
        """Tạo `<file_index>.part` rỗng bằng `O_EXCL` (quyền `0o666`, umask áp) và nhật ký `.state`.

        Khi `fast_small=True` và file chỉ gồm tối đa 1 khối (`size <= BLOCK_SIZE`), dùng nhật ký
        trong RAM (`_MemoryResumeLog`) để bỏ tạo/fsync/xóa `<file_index>.state` trên đĩa; sập giữa
        chừng thì file nhỏ sẽ được nhận lại an toàn mà không ghi đè file đích.
        """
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
        use_fast = bool(fast_small) and count <= 1
        try:
            if size > BLOCK_SIZE:
                import teleport.app.storage as _storage

                if not self._fs_type_probed:
                    self._fs_type_probed = True
                    self._fs_type = _fs_type_of(str(self._path))
                _storage._preallocate_extent(fd, size, self._fs_type)
            identity = _identity(os.fstat(fd))
            known = True
            resume_log: ResumeLog | _MemoryResumeLog = (
                _MemoryResumeLog(self, file_index, size, count)
                if use_fast
                else ResumeLog._create(self, file_index, size, count)
            )
        except BaseException:
            _close_quietly(fd)
            if known:
                self._owner._unlink_own(self, name, identity)
            raise
        part = PartFile(
            _PRIVATE,
            self,
            file_index,
            size,
            count,
            fd,
            identity,
            resume_log,
            fast_small=use_fast,
        )
        self._parts[file_index] = part
        return part

    def _ref(self) -> _DirRef:
        if sys.platform != "win32" and self._fd is None:
            raise ValueError("TransferTemp đã đóng")
        return _DirRef(str(self._path), self._fd)

    def _check_dir(self) -> None:
        """Windows: còn giữ handle canh, và `<transfer_id>` vẫn là thư mục cũ, không phải liên kết.

        Sai → `UnsafeReceiveDirError` (không có handle canh thì không xóa, cắt hay thay file theo
        tên, A1). POSIX: không làm gì (mọi thao tác đi qua fd của thư mục).
        """
        if sys.platform != "win32":
            return
        if self._dir_guard is None or self._root_guard is None:
            raise UnsafeReceiveDirError(f"lượt {self._transfer_id}: không còn handle canh của thư mục tạm")
        st = os.lstat(self._path)
        # `st_ino` = 0 (hệ file không có danh tính): chỉ dựa vào handle canh.
        same = st.st_ino == 0 or _same_identity(self._dir_identity, st)
        if _is_link(st) or not stat.S_ISDIR(st.st_mode) or not same:
            raise UnsafeReceiveDirError(f"lượt {self._transfer_id}: thư mục tạm đã bị thay")

    def _fd_or_raise(self) -> int:
        fd = self._fd
        if fd is None:
            raise ValueError("TransferTemp đã đóng")
        return fd

    def _close_verified_log(self) -> None:
        vfd, self._verified_fd = self._verified_fd, None
        if vfd is not None:
            _close_quietly(vfd)

    def _close_dir_handle(self) -> None:
        """Đóng fd (POSIX) hay handle canh (Windows) của chính thư mục; giữ handle canh `.teleport`."""
        self._close_verified_log()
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


class PartFile:
    """File đang nhận của một file trong `offer`: `.part` và nhật ký `.state` (`log`).

    Chỉ `TransferTemp.create_part` hay `ReceiveDir.open_for_resume` tạo. `mode`
    (`ResumeMode`): `NORMAL` / `REUSE_PLACEHOLDER` có `.part`; `VERIFY_TARGET` không có fd
    `.part` (`write_at`, `sync`, `commit` → ValueError) và `reread` đọc file đích.
    """

    def __init__(
        self,
        key: object,
        temp: TransferTemp,
        file_index: int,
        size: int,
        count: int,
        fd: int | None,
        identity: tuple[int, int] | None,
        resume_log: ResumeLog | _MemoryResumeLog,
        *,
        mode: ResumeMode = ResumeMode.NORMAL,
        end: int = 0,
        own_part: bool = True,
        target_name: str | None = None,
        target_identity: tuple[int, int] | None = None,
        fast_small: bool = False,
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
        self._log: ResumeLog | _MemoryResumeLog = resume_log
        self._mode = mode
        self._end = end  # byte cuối của phần đã ghi: write_at không ghi khối bắt đầu sau đây
        self._synced_end = -1  # byte cuối đã fsync qua commit(); tránh fsync lặp ở _flush_part
        self._fast_small = fast_small
        self._own_part = own_part  # `.part` do PartFile này tạo hay mở (VERIFY_TARGET: không có)
        # REUSE_PLACEHOLDER: tên và danh tính file giữ chỗ; VERIFY_TARGET: của file đích.
        self._target_name = target_name
        self._target_identity = target_identity
        self._sync_failed = False  # một lần `fsync` `.part` lỗi: không bao giờ nối `MARK` nữa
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
    def log(self) -> ResumeLog | _MemoryResumeLog:
        """Nhật ký `<file_index>.state` của file này (hoặc nhật ký RAM với `fast_small`)."""
        return self._log

    @property
    def mode(self) -> ResumeMode:
        return self._mode

    @property
    def closed(self) -> bool:
        return self._closed

    def try_enable_sparse(self) -> bool:
        """Bật cờ sparse cho `.part` (Windows NTFS dùng `FSCTL_SET_SPARSE`; POSIX hỗ trợ tự nhiên)."""
        fd = self._fd
        if fd is None or self._closed:
            return False
        if sys.platform != "win32":
            return True
        try:
            import ctypes
            import ctypes.wintypes as wt
            import msvcrt

            handle = wt.HANDLE(msvcrt.get_osfhandle(fd))
            returned = wt.DWORD(0)
            ok = ctypes.windll.kernel32.DeviceIoControl(
                handle,
                0x000900C4,  # FSCTL_SET_SPARSE
                None,
                0,
                None,
                0,
                ctypes.byref(returned),
                None,
            )
            return bool(ok)
        except Exception:
            return False

    def write_at(self, index: int, data: bytes | bytearray | memoryview, *, allow_gap: bool = False) -> None:
        """Ghi khối `index` (đủ `block_length(size, index)` byte) tại `index × BLOCK_SIZE`.

        Đã đóng (hay `VERIFY_TARGET`), `index` ngoài 0…`block_count` − 1, `data` không phải
        `bytes`/`bytearray`/`memoryview` liền, sai độ dài → ValueError, file không đổi. Khối bắt
        đầu sau cuối phần đã ghi → `WriteGapError` trước mọi I/O (trừ khi `allow_gap=True` cho
        Smart Delta đã bật sparse). Ghi thiếu thì ghi tiếp tới đủ; không chép `data`. OSError bay ra.
        """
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
            if not allow_gap and offset > self._end:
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
                    self._synced_end = -1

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
        """Làm bền dữ liệu đã ghi (`_full_fsync`). Đã đóng → ValueError; lỗi `fsync` → OSError.

        Lỗi thì từ đó `commit` không bao giờ nối `MARK` nữa.
        """
        import teleport.app.storage as _storage

        fd = self._fd
        if fd is None:
            raise ValueError("PartFile đã đóng")
        try:
            _storage._full_fsync(fd)
        except OSError:
            self._sync_failed = True
            raise

    def commit(self, blocks: Sequence[tuple[int, bytes]], *, defer_small_sync: bool = False) -> None:
        """`SyncPart`: `fsync` `.part` → nối `MARK` các khối `blocks` (`(index, sha256)`) → `fsync` `.state`.

        Mỗi `MARK` tối đa 65 535 khối; `blocks` rỗng → chỉ `fsync` `.part`. Bên gọi (engine) chỉ
        đưa khối đã ghi xong. Một lần `fsync` `.part` lỗi thì không bao giờ nối `MARK` nữa:
        lỗi đó bay ra (OSError), mọi `commit` sau → `StorageError` (protocol mục 4.3). Đã đóng (hay
        `VERIFY_TARGET`), `blocks` sai → ValueError, không I/O. Khi `defer_small_sync=True` trên
        tệp `fast_small` (`_MemoryResumeLog`), bước `fsync` `.part` được hoãn sang pha `finalize`
        (nơi các tệp nhỏ cùng lô được `fsync` song song trước khi đổi tên).
        """
        import teleport.app.storage as _storage

        fd = self._fd
        if fd is None or self._closed:
            raise ValueError("PartFile đã đóng")
        items = self._check_blocks(blocks)
        if self._sync_failed:
            raise StorageError(f"{self._label()}: fsync .part đã lỗi, không đánh dấu khối nữa")
        if defer_small_sync and self._fast_small:
            return
        try:
            _storage._full_fsync(fd)
        except OSError:
            self._sync_failed = True
            raise
        self._synced_end = self._end
        if not items or self._fast_small:
            return
        for start in range(0, len(items), MAX_RECORD_BLOCKS):
            self._log.append(encode_mark(items[start : start + MAX_RECORD_BLOCKS]))
        self._log.sync()

    def clear(self, indices: Sequence[int] | None) -> None:
        """`ClearBlocks`: nối `CLEAR` các khối `indices` (mỗi bản ghi tối đa 65 535), `None` → `CLEAR_ALL`.

        Không `fsync` (mất `CLEAR` thì lượt đọc lại cuối bắt lại, architecture mục 4). `indices`
        rỗng → không làm gì. Đã đóng, chỉ số sai → ValueError, không I/O.
        """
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
        """Đọc lại từ đĩa; trả hash SHA-256 của từng khối nối liền (32 × `block_count` byte).

        Nguồn theo `mode`: `VERIFY_TARGET` đọc file đích trong thư mục nhận (chỉ đọc, `O_NOFOLLOW`,
        phải là file thường đúng `size`, cùng danh tính lúc `open_for_resume`; không thì mọi khối có
        hash 0), không cắt, không ghi; còn lại đọc `.part`: dài hơn `size` → cắt về `size` rồi
        `fsync`. Khối đọc thiếu (kể cả nằm hẳn sau cuối file) giữ 32 byte 0, nên luôn bị coi là
        sai. Đọc bằng một bộ đệm 1 khối dùng lại (mvp N3). Không tính Merkle root. `stop` đã đặt
        trước khi đọc một khối → `RereadStopped`. Đã đóng, `stop` không phải `threading.Event` →
        ValueError.
        """
        import teleport.app.storage as _storage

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
            _storage._full_fsync(fd)
        self._end = min(st_size, self._size)
        return _hash_blocks(fd, self._size, self._block_count, stop, self._label())

    def drop_target(self) -> None:
        """`VERIFY_TARGET` mà file đích sai: ghi lại header `.state`, rồi tạo `.part` rỗng mới (`O_EXCL`).

        Header bền trước (quên `TARGET` + `RESERVED`, file đích không còn được coi là của mình),
        `.part` tạo sau: sập ở giữa thì lần sau rơi vào dòng “thiếu `.part`” của bảng, không bao giờ
        còn `.part` cạnh `TARGET` + `RESERVED` cũ. Từ đó `mode` = `NORMAL`, phần đã ghi rỗng; không
        đụng file đích (bên gọi báo mọi khối sai, và tới bước đổi tên thì chọn tên mới). `mode` khác
        hay đã đóng → ValueError; `.part` đã có → FileExistsError; lỗi đĩa → OSError.
        """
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
            self._closed = True  # không còn nguồn để đọc lại: PartFile này hết dùng được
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
        """Kiểm `(index, sha256)` trước mọi I/O: chỉ số trong file (bộ đọc coi index ≥ số khối là hỏng)."""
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
        except TypeError as e:  # không lặp được, hay phần tử không phải cặp
            raise ValueError("blocks phải là các cặp (index, sha256)") from e
        return items

    def _label(self) -> str:
        """Nhãn cho log và thông điệp lỗi: chỉ `transfer_id` và `file_index`, không bao giờ tên file."""
        return f"lượt {self._temp.transfer_id}, file {self._file_index}"
