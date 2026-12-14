"""Nhật ký bền `.state` (`ResumeLog`) cho `teleport.app.storage`."""

from __future__ import annotations

import itertools
import logging
import os
import stat
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING

from teleport.app.storage_fs import (
    _check_key,
    _close_quietly,
    _same_identity,
    _write_all,
    _write_atomic_in,
)
from teleport.app.storage_types import (
    _APPEND_FLAGS,
    _PRIVATE,
    _READ_FLAGS,
    _STATE_FILE_MODE,
    StorageError,
)
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE
from teleport.core.resume_state import (
    HEADER_SIZE,
    MAX_NAME_RECORDS,
    RECORD_MARK,
    RECORD_RESERVED,
    RECORD_TARGET,
    StateError,
    StateScan,
    StateWindowCollector,
    check_header,
    compact_length_for,
    compact_records,
    encode_header,
    encode_reserved,
    iter_window_marks,
    max_state_length,
    needs_compaction,
)

if TYPE_CHECKING:
    from teleport.app.storage_part import TransferTemp

log = logging.getLogger("teleport.app.storage")


class _MemoryResumeLog:
    """Nhật ký trong RAM cho file nhỏ 1 khối (`<= BLOCK_SIZE`) bỏ tạo/fsync/xóa `<i >.state` trên đĩa."""

    def __init__(self, temp: TransferTemp, file_index: int, size: int, count: int) -> None:
        self._temp = temp
        self._file_index = file_index
        self._size = size
        self._count = count
        self._name = f"{file_index}.state"
        self._identity: tuple[int, int] | None = None
        self._length = HEADER_SIZE
        self._name_records = 0
        self._target: str | None = None
        self._reserved: str | None = None
        self._closed = False

    @property
    def length(self) -> int:
        return self._length

    @property
    def name_records(self) -> int:
        return self._name_records

    @property
    def target(self) -> str | None:
        return self._target

    @property
    def reserved(self) -> str | None:
        return self._reserved

    def _make_room(self, _rec_type: int) -> None:
        return

    def append(self, record: bytes | bytearray | memoryview) -> None:
        if self._closed:
            raise ValueError("ResumeLog đã đóng")
        self._length += len(record)

    def sync(self) -> None:
        if self._closed:
            raise ValueError("ResumeLog đã đóng")

    def rewrite_header(self, *, target: str | None = None) -> None:
        self._length = HEADER_SIZE
        self._target = target
        self._reserved = target

    def close(self) -> None:
        self._closed = True

    def _close_quietly(self) -> None:
        self._closed = True


class ResumeLog:
    """Nhật ký `<file_index>.state` của một file (architecture mục 4), mở để nối thêm. Lấy qua `PartFile.log`.

    - `append(record)`: nối một bản ghi (đã mã hóa bằng `core.resume_state`) vào cuối file. Trước
      khi nối `TARGET`/`RESERVED` mà số bản ghi tên ≥ `MAX_NAME_RECORDS` − 2 thì gộp trước. Sau
      mỗi bản ghi, nếu độ dài > 2 × cận trên độ dài bản gọn + 64 KiB (`needs_compaction`) thì gộp.
      Cận trên tính từ số khối đã đánh dấu (bit lúc mở + khối trong các `MARK` đã nối, ≤ số khối)
      và tên `TARGET`/`RESERVED` cuối (`compact_length_for`); nó ≤ cỡ gọn lớn nhất, nên nhật ký
      không bao giờ vượt `max_state_length`.
    - `sync()`: `fsync` `.state`.
    - `rewrite_header(target=None)`: thay cả file bằng header (kèm `TARGET` + `RESERVED` của
      `target` nếu có) trong một lần ghi nguyên tử.
    - `compact()`: gộp `.state` dạng streaming theo từng cửa sổ `COMPACT_WINDOW_BLOCKS` (lượt 1
      quét `StateScan`, lượt 2 gom hash từng cửa sổ qua `StateWindowCollector`) rồi ghi bản gọn
      nguyên tử (`_write_atomic_in`, theo đoạn), không nạp bảng hash toàn file vào RAM.

    Ghi thiếu thì ghi tiếp tới đủ; `OSError` khi ghi hay `fsync` làm nhật ký hỏng: mọi `append`,
    `sync`, `compact` sau → `StorageError`, không bao giờ nối sau một bản ghi có thể đã cụt (lần
    mở lại đọc lại và cắt). Khi thay file (gộp, ghi lại header) fd nối thêm được đóng trước và mở
    lại sau, so danh tính với file vừa ghi. Đã đóng → ValueError.
    """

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
        self._marked = marked  # cận trên số khối có bit bật (đếm cả khối đánh dấu lại)
        self._target = target  # tên `TARGET` cuối
        self._reserved = reserved  # tên `RESERVED` trùng `TARGET` cuối (None nếu chưa giữ chỗ)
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
        import teleport.app.storage as _storage

        name = f"{file_index}.state"
        fd = cls._open_append(temp, name, identity)
        try:
            if truncate:
                os.ftruncate(fd, good_end)
                _storage._full_fsync(fd)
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
        import teleport.app.storage as _storage

        chunks = [encode_header(transfer_id, file_index, size)]
        if target is not None:
            chunks += [_storage.encode_target(target), encode_reserved(target)]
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
        """Nối một bản ghi; có thể gộp trước (bản ghi tên gần trần) hay sau (`needs_compaction`).

        Đã đóng hay bản ghi rỗng → ValueError; nhật ký hỏng → `StorageError`; lỗi ghi → OSError
        (nhật ký hỏng từ đó).
        """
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
        """Trước khi nối bản ghi loại `kind`: bản ghi tên mà số bản ghi tên ≥ `MAX_NAME_RECORDS` − 2 → gộp.

        Lỗi ở đây xảy ra trước khi ghi byte nào của bản ghi đó (`finalize` dựa vào điều này để biết
        `RESERVED` chưa thể nằm trong `.state`). Đã đóng → ValueError; hỏng → `StorageError`.
        """
        self._writable()
        if kind in (RECORD_TARGET, RECORD_RESERVED) and self._name_records >= MAX_NAME_RECORDS - 2:
            self.compact()

    def sync(self) -> None:
        """`fsync` `.state`. Đã đóng → ValueError; hỏng → `StorageError`; lỗi → OSError (hỏng từ đó)."""
        import teleport.app.storage as _storage

        fd = self._writable()
        try:
            _storage._full_fsync(fd)
        except OSError:
            self._broken = True
            raise

    def rewrite_header(self, *, target: str | None = None) -> None:
        """Thay `.state` bằng header (kèm `TARGET` + `RESERVED` của `target`) trong một lần ghi nguyên tử.

        Quên mọi bản ghi cũ. Đã đóng → ValueError; tên sai luật `encode_target` → `StateError`;
        lỗi đĩa → OSError (nhật ký hỏng). Thành công thì nhật ký hết hỏng.
        """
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
        import teleport.app.storage as _storage

        self._writable()
        self._close_fd()
        read_fd: int | None = None
        try:
            read_fd = self._temp._ref().open(self._name, _READ_FLAGS)
            st = os.fstat(read_fd)
            if not stat.S_ISREG(st.st_mode) or not _same_identity(self._identity, st):
                raise StorageError(f"lượt {self._temp.transfer_id}: .state đã bị thay")
            chunk_size = max(1, _storage.STATE_READ_CHUNK)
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
                    chunks.append(_storage.encode_target(scan.target))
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
                import teleport.app.storage as _storage

                nonlocal read_fd
                try:
                    yield encode_header(self._temp.transfer_id, self._file_index, self._size)
                    if scan.target is not None:
                        yield _storage.encode_target(scan.target)
                        if scan.reserved:
                            yield encode_reserved(scan.target)
                    carry = bytearray()
                    for lo in range(start, stop, _storage.COMPACT_WINDOW_BLOCKS):
                        hi = min(lo + _storage.COMPACT_WINDOW_BLOCKS, stop)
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

    # --- nội bộ ---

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
