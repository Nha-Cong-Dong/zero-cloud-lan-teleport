"""Đọc file nguồn của bên gửi: kiểm trước khi gửi `offer`, đọc từng khối, kiểm lại lúc xác minh.

- `prepare_sources(paths)` kiểm các file người dùng chọn và dựng `FileEntry` cho `offer`
  (tên qua `core.filenames.prepare_outgoing_name`, `mtime` qua `core.transfer.mtime_ms`). Mở thử
  từng file rồi đóng ngay: không giữ handle nào.
- `SourceReader` đọc khối `index` tại `index × BLOCK_SIZE` và băm SHA-256 (hợp đồng `SendBlocks`,
  docstring `core/transfer.py` mục 3). File không còn là file thường, size/mtime khác `offer`
  lúc mở, hay đọc thiếu byte → `SourceChanged`.
- `check_source(path, leaves)` cho `CheckSource`: `stat` theo đường dẫn và tính Merkle root.

Toàn bộ API là đồng bộ (chặn), chỉ gọi trong thread (`app.diskio.DiskExecutor`), không bao giờ
trên event loop. Lỗi I/O thật → `OSError` nguyên trạng, trừ `prepare_sources` (đổi thành
`SourceError` có `kind`). Module không có câu chữ cho người dùng.

Log và tên file (mvp N9): thông điệp của các ngoại lệ module này tự tạo (`SourceError`,
`SourceChanged`, ValueError, TypeError) không chứa tên hay đường dẫn file; đường dẫn chỉ nằm ở
thuộc tính `SourceError.path`. `OSError` bay ra nguyên trạng (kể cả `SourceError.__cause__`) thì
**có thể** mang đường dẫn trong `str(e)` / `e.filename`, nên bên gọi (`app.transfers`) chỉ log
`type(e).__name__` và `errno`, không log `str(e)` hay traceback, kể cả ở mức DEBUG.

Bẫy:
- `SourceReader` không thread-safe: không gọi `close()` song song với `read_block()`/`open()`
  đang chạy ở thread khác. Bên gọi (`app.transfers`) chỉ đóng sau `DiskJob.settled()` của mọi việc đọc.
- Windows: trong lúc một `SourceReader` mở (một kết nối dữ liệu đang gửi), file nguồn không xóa
  hay đổi tên được. Chấp nhận: handle chỉ mở trong lúc một `SendBlocks` chạy.
- POSIX: mở một FIFO để đọc sẽ chặn tới khi có bên ghi, nên mọi lần mở dùng `O_NONBLOCK`, kiểm
  `S_ISREG` bằng `fstat` trên chính fd đó, rồi mới bỏ `O_NONBLOCK` (`_open_regular`). Đường dẫn
  bị đổi thành FIFO giữa lúc `stat` và lúc mở vì vậy không làm thread treo.

Seam cho test (biến cấp module, đọc lúc dùng): `MAX_FILE_SIZE`.
"""

from __future__ import annotations

import hashlib
import io
import os
import stat
import sys
import threading
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import TracebackType
from typing import Self

from teleport.core import blocks
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, block_count, block_length
from teleport.core.compression import INCOMPRESSIBLE_EXTS
from teleport.core.filenames import (
    OutgoingNameError,
    prepare_outgoing_name,
    prepare_outgoing_rel_path,
)
from teleport.core.merkle import merkle_root
from teleport.core.messages import MAX_OFFER_FILES, FileEntry, MessageError
from teleport.core.transfer import mtime_ms

MAX_FILE_SIZE = blocks.MAX_FILE_SIZE  # protocol §3.3; test patch nhỏ lại để thử TOO_LARGE

# Thư mục tạm/build/cache phổ biến trong dự án phần mềm (KHÔNG bao gồm `.git`).
PROJECT_JUNK_DIRS: frozenset[str] = frozenset(
    {
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "build",
        "dist",
        ".gradle",
        ".next",
        ".nuxt",
        "target",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".parcel-cache",
        ".turbo",
    }
)


class SourceErrorKind(StrEnum):
    """Lý do một file nguồn không gửi được."""

    NOT_FOUND = "not_found"
    NOT_A_FILE = "not_a_file"  # thư mục, thiết bị, pipe…
    PERMISSION = "permission"
    TOO_LARGE = "too_large"  # lớn hơn `MAX_FILE_SIZE`
    BAD_NAME = "bad_name"  # tên rỗng hay có ký tự cấm (`OutgoingNameError`)
    OS_ERROR = "os_error"


class SourceError(Exception):
    """Một file nguồn không gửi được; `__cause__` là lỗi gốc (nếu có).

    `size` chỉ có với `TOO_LARGE`; `errno` là errno của OSError gốc (nếu có).
    """

    def __init__(
        self, path: Path, kind: SourceErrorKind, *, size: int | None = None, errno: int | None = None
    ) -> None:
        super().__init__(f"file nguồn không gửi được: {kind.value}")
        self.path = path
        self.kind = kind
        self.size = size
        self.errno = errno


class SourceChanged(Exception):
    """File nguồn không còn là file thường, đọc thiếu byte, hay size/mtime khác manifest."""


@dataclass(frozen=True, slots=True)
class SourceFile:
    """Một file nguồn đã kiểm, kèm mục của nó trong `offer`."""

    path: Path  # tuyệt đối (os.path.abspath, không resolve symlink)
    entry: FileEntry  # name = prepare_outgoing_name(path.name), size, mtime = mtime_ms(st_mtime_ns)


def _is_entry_junction(entry: os.DirEntry[str]) -> bool:
    checker = getattr(entry, "is_junction", None)
    if checker is None:
        return False
    try:
        return bool(checker())
    except OSError:
        return False


def _dir_identity_of(path: str) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    if st.st_ino == 0:
        return None
    return (st.st_dev, st.st_ino)


def _walk_dir_scandir(
    root: str,
    *,
    exclude_project_junk: bool = False,
) -> list[tuple[str, bool, os.stat_result]]:
    """Duyệt đệ quy thư mục bằng `os.scandir` (tận dụng cache metadata của OS), giữ thứ tự tên.

    Chặn Windows NTFS Directory Junction (vì `is_dir(follow_symlinks=False)` trả `True` trên
    Windows 3.12+), theo dõi `(st_dev, st_ino)` chống vòng lặp, và cắt sớm ngay khi vượt
    `MAX_OFFER_FILES` để không quét vô tận.
    """
    collected: list[tuple[str, bool, os.stat_result]] = []
    visited_dirs: set[tuple[int, int]] = set()
    root_id = _dir_identity_of(root)
    if root_id is not None:
        visited_dirs.add(root_id)
    stack: list[str] = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                entries = sorted(it, key=lambda e: e.name)
        except PermissionError as e:
            raise SourceError(Path(current), SourceErrorKind.PERMISSION, errno=e.errno) from e
        except FileNotFoundError as e:
            raise SourceError(Path(current), SourceErrorKind.NOT_FOUND, errno=e.errno) from e
        except OSError as e:
            raise SourceError(Path(current), SourceErrorKind.OS_ERROR, errno=e.errno) from e

        subdirs: list[str] = []
        files: list[tuple[str, os.stat_result]] = []
        for entry in entries:
            if _is_entry_junction(entry):
                raise SourceError(Path(entry.path), SourceErrorKind.NOT_A_FILE)
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError as e:
                raise SourceError(Path(entry.path), SourceErrorKind.OS_ERROR, errno=e.errno) from e
            if is_dir:
                if exclude_project_junk and entry.name.lower() in PROJECT_JUNK_DIRS:
                    continue
                sub_id = _dir_identity_of(entry.path)
                if sub_id is not None:
                    if sub_id in visited_dirs:
                        raise SourceError(Path(entry.path), SourceErrorKind.NOT_A_FILE)
                    visited_dirs.add(sub_id)
                subdirs.append(entry.path)
            else:
                try:
                    st = entry.stat(follow_symlinks=True)
                except (FileNotFoundError, NotADirectoryError) as e:
                    raise SourceError(Path(entry.path), SourceErrorKind.NOT_FOUND, errno=e.errno) from e
                except PermissionError as e:
                    raise SourceError(Path(entry.path), SourceErrorKind.PERMISSION, errno=e.errno) from e
                except OSError as e:
                    raise SourceError(Path(entry.path), SourceErrorKind.OS_ERROR, errno=e.errno) from e
                if not stat.S_ISREG(st.st_mode):
                    raise SourceError(Path(entry.path), SourceErrorKind.NOT_A_FILE)
                if st.st_size > MAX_FILE_SIZE:
                    raise SourceError(Path(entry.path), SourceErrorKind.TOO_LARGE, size=st.st_size)
                files.append((entry.path, st))
                if len(collected) + len(files) > MAX_OFFER_FILES:
                    raise ValueError(f"số lượng file vượt quá giới hạn {MAX_OFFER_FILES}")

        if not subdirs and not files:
            try:
                dir_st = os.stat(current)
            except OSError as e:
                raise SourceError(Path(current), SourceErrorKind.OS_ERROR, errno=e.errno) from e
            collected.append((current, True, dir_st))
            if len(collected) > MAX_OFFER_FILES:
                raise ValueError(f"số lượng file vượt quá giới hạn {MAX_OFFER_FILES}")
            continue

        for file_path, file_st in files:
            collected.append((file_path, False, file_st))
        if len(collected) > MAX_OFFER_FILES:
            raise ValueError(f"số lượng file vượt quá giới hạn {MAX_OFFER_FILES}")
        for sub in reversed(subdirs):
            stack.append(sub)
    return collected


# Ngưỡng số mục trong một thư mục mà pha chuẩn bị bỏ qua bước mở đọc thử từng tệp (`_open_regular`)
# để tránh trình diệt virus (như Windows Defender) quét hàng chục nghìn lần open/close gây treo lâu.
# Lỗi quyền đọc của từng tệp (nếu có) vẫn được phát hiện khi mở thực sự lúc truyền.
_PROBE_READ_DIR_LIMIT = 500


def prepare_sources(
    paths: Sequence[str | os.PathLike[str]],
    allow_dirs: bool = False,
    *,
    base_dir: Path | None = None,
    exclude_project_junk: bool = False,
) -> list[SourceFile]:
    """Kiểm các file sẽ gửi theo thứ tự và dựng `SourceFile`; ném lỗi đầu tiên gặp.

    `paths` là một chuỗi/bytes/`PathLike` đơn lẻ, không phải dãy, hay phần tử không phải
    `str`/`PathLike[str]` → TypeError. Số path ngoài 1…`MAX_OFFER_FILES`, hay hai path chỉ cùng
    một file (cùng `os.path.normcase(abspath)`, hoặc cùng `(st_dev, st_ino)` khi `st_ino` ≠ 0)
    → ValueError. Từng file: không có → `NOT_FOUND`; không phải file thường → `NOT_A_FILE`
    (trừ khi `allow_dirs=True` và là thư mục); lớn hơn `MAX_FILE_SIZE` → `TOO_LARGE` (kèm `size`);
    tên không gửi được → `BAD_NAME`; mở đọc thử bị từ chối → `PERMISSION`; OSError khác → `OS_ERROR`
    (đều là `SourceError`). Không giữ handle nào sau khi trả về.
    """
    if isinstance(paths, str | bytes | os.PathLike) or not isinstance(paths, Sequence):
        raise TypeError("paths phải là một dãy đường dẫn, không phải một đường dẫn")
    items = list(paths)
    if not 1 <= len(items) <= MAX_OFFER_FILES:
        raise ValueError(f"số file phải trong 1…{MAX_OFFER_FILES}")
    absolute: list[Path] = []
    names: set[str] = set()
    for item in items:
        if not isinstance(item, str | os.PathLike):
            raise TypeError("mỗi đường dẫn phải là str hoặc os.PathLike[str]")
        raw = os.fspath(item)
        if not isinstance(raw, str):
            raise TypeError("mỗi đường dẫn phải là str hoặc os.PathLike[str]")
        text = os.path.abspath(raw)
        key = os.path.normcase(text)
        if key in names:
            raise ValueError("một file được chọn hai lần")
        names.add(key)
        absolute.append(Path(text))
    identities: set[tuple[int, int]] = set()
    result: list[SourceFile] = []
    for path in absolute:
        st = _stat_source(path, allow_dirs=allow_dirs)
        if stat.S_ISDIR(st.st_mode):
            parent_dir = path.parent
            walked = _walk_dir_scandir(os.fspath(path), exclude_project_junk=exclude_project_junk)
            probe_read = len(walked) <= _PROBE_READ_DIR_LIMIT
            for item_path_str, is_dir, item_st in walked:
                item_path = Path(item_path_str)
                rel = os.path.relpath(item_path_str, parent_dir).replace("\\", "/")
                if not is_dir and item_st.st_ino:
                    identity = (item_st.st_dev, item_st.st_ino)
                    if identity in identities:
                        raise ValueError("một file được chọn hai lần")
                    identities.add(identity)
                entry = _entry_for_rel(item_path, item_st, rel, is_dir=is_dir, probe_read=probe_read)
                result.append(SourceFile(item_path, entry))
                if len(result) > MAX_OFFER_FILES:
                    raise ValueError(f"số file phải trong 1…{MAX_OFFER_FILES}")
        else:
            if st.st_ino:
                identity = (st.st_dev, st.st_ino)
                if identity in identities:
                    raise ValueError("một file được chọn hai lần")
                identities.add(identity)
            if base_dir is not None:
                base_abs = os.path.abspath(os.fspath(base_dir))
                try:
                    rel_raw = os.path.relpath(path, base_abs).replace("\\", "/")
                except ValueError:
                    rel_raw = ""
                if rel_raw and not rel_raw.startswith("../") and rel_raw != "..":
                    result.append(SourceFile(path, _entry_for_rel(path, st, rel_raw, is_dir=False)))
                else:
                    result.append(SourceFile(path, _entry_for(path, st)))
            else:
                result.append(SourceFile(path, _entry_for(path, st)))
    if not result:
        raise ValueError("danh sách file rỗng")
    return result


def archive_sources_to_zip(
    paths: Sequence[str | os.PathLike[str]],
    dest_zip: Path,
    *,
    exclude_project_junk: bool = False,
) -> Path:
    """Đóng gói các file/thư mục `paths` thành 1 tệp `.zip` chuẩn tốc độ cao (tăng tốc gửi nhiều file nhỏ)."""
    items = prepare_sources(paths, allow_dirs=True, exclude_project_junk=exclude_project_junk)
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, mode="w", allowZip64=True) as zf:
        for src in items:
            arcname = src.entry.rel_path or src.entry.name
            if src.entry.is_dir:
                dir_arc = arcname if arcname.endswith("/") else arcname + "/"
                zf.writestr(zipfile.ZipInfo(dir_arc), b"")
                continue
            ext = src.path.suffix.lower()
            comp = zipfile.ZIP_STORED if ext in INCOMPRESSIBLE_EXTS else zipfile.ZIP_DEFLATED
            zf.write(
                src.path,
                arcname=arcname,
                compress_type=comp,
                compresslevel=1 if comp == zipfile.ZIP_DEFLATED else None,
            )
    return dest_zip


def _stat_source(path: Path, allow_dirs: bool = False) -> os.stat_result:
    """`stat` một file nguồn: phải là file thường (hoặc thư mục khi allow_dirs), không quá `MAX_FILE_SIZE`."""
    try:
        st = os.stat(path)
    except (FileNotFoundError, NotADirectoryError) as e:
        raise SourceError(path, SourceErrorKind.NOT_FOUND, errno=e.errno) from e
    except PermissionError as e:
        raise SourceError(path, SourceErrorKind.PERMISSION, errno=e.errno) from e
    except OSError as e:
        raise SourceError(path, SourceErrorKind.OS_ERROR, errno=e.errno) from e
    if allow_dirs and stat.S_ISDIR(st.st_mode):
        return st
    if not stat.S_ISREG(st.st_mode):
        raise SourceError(path, SourceErrorKind.NOT_A_FILE)
    if st.st_size > MAX_FILE_SIZE:
        raise SourceError(path, SourceErrorKind.TOO_LARGE, size=st.st_size)
    return st


def _entry_for_rel(
    path: Path,
    st: os.stat_result,
    rel: str,
    is_dir: bool = False,
    *,
    probe_read: bool = True,
) -> FileEntry:
    """Tên gửi đi và đường dẫn tương đối; mở đọc thử khi `probe_read=True` để báo sớm lỗi quyền."""
    try:
        clean_name = prepare_outgoing_name(path.name)
        clean_rel = prepare_outgoing_rel_path(rel)
        size = 0 if is_dir else st.st_size
        entry = FileEntry(clean_name, size, mtime_ms(st.st_mtime_ns), rel_path=clean_rel, is_dir=is_dir)
    except (OutgoingNameError, MessageError) as e:
        raise SourceError(path, SourceErrorKind.BAD_NAME) from e
    if not is_dir and probe_read:
        try:
            with _open_regular(path):
                pass
        except SourceChanged as e:
            raise SourceError(path, SourceErrorKind.NOT_A_FILE) from e
        except PermissionError as e:
            raise SourceError(path, SourceErrorKind.PERMISSION, errno=e.errno) from e
        except FileNotFoundError as e:
            raise SourceError(path, SourceErrorKind.NOT_FOUND, errno=e.errno) from e
        except OSError as e:
            raise SourceError(path, SourceErrorKind.OS_ERROR, errno=e.errno) from e
    return entry


def _entry_for(path: Path, st: os.stat_result) -> FileEntry:
    """Tên gửi đi, rồi mở đọc thử (đóng ngay) để báo sớm file không đọc được."""
    return _entry_for_rel(path, st, "", is_dir=False)


def _iter_set_bits(bits: Bitfield) -> list[int]:
    """Các chỉ số khối có bit = 1 trong `bits`, theo thứ tự tăng dần."""
    n = len(bits)
    indices: list[int] = []
    for byte_index, b in enumerate(bits.to_bytes()):
        if not b:
            continue
        base = byte_index * 8
        for bit in range(min(8, n - base)):
            if b & (0x80 >> bit):
                indices.append(base + bit)
    return indices


def _read_block_digest(file: io.FileIO, file_size: int, index: int) -> tuple[bytearray, bytes]:
    """Đọc khối `index` từ `file` đã mở ở vị trí chuẩn; đọc thiếu → `SourceChanged`."""
    length = block_length(file_size, index)
    payload = bytearray(length)
    file.seek(index * BLOCK_SIZE)
    got = 0
    with memoryview(payload) as view:
        while got < length:
            n = file.readinto(view[got:])
            if not n:
                break
            got += n
    if got < length:
        raise SourceChanged("file nguồn ngắn hơn manifest")
    return payload, hashlib.sha256(payload).digest()


def _read_block_bytes_digest(
    file: io.FileIO,
    file_size: int,
    index: int,
    read_lock: threading.Lock | None = None,
) -> tuple[bytes, bytes]:
    """Đọc khối `index` và trả `bytes` bất biến cùng SHA-256 để tránh copy 1 MiB khi ghi mạng.

    Khi nhiều thread đọc trước trên cùng một `SourceReader`, khóa chỉ bao quanh `seek+read`
    (POSIX dùng `os.pread` không cần khóa) và nhả khóa trước khi băm SHA-256 để băm song song.
    """
    length = block_length(file_size, index)
    offset = index * BLOCK_SIZE
    chunks: list[bytes] = []
    got = 0
    if sys.platform != "win32" and hasattr(os, "pread"):
        fd = file.fileno()
        while got < length:
            piece = os.pread(fd, length - got, offset + got)
            if not piece:
                break
            chunks.append(piece)
            got += len(piece)
    elif read_lock is not None:
        with read_lock:
            file.seek(offset)
            while got < length:
                piece = file.read(length - got)
                if not piece:
                    break
                chunks.append(piece)
                got += len(piece)
    else:
        file.seek(offset)
        while got < length:
            piece = file.read(length - got)
            if not piece:
                break
            chunks.append(piece)
            got += len(piece)
    if got < length:
        raise SourceChanged("file nguồn ngắn hơn manifest")
    data = chunks[0] if len(chunks) == 1 else b"".join(chunks)
    return data, hashlib.sha256(data).digest()


def read_small_file_once(path: Path, entry: FileEntry) -> tuple[bytes, bytes]:
    """Đọc trọn file nhỏ (`0 < size <= BLOCK_SIZE`) trong 1 lệnh đĩa: mở → stat → đọc → băm → đóng."""
    if not isinstance(entry, FileEntry):
        raise TypeError("entry phải là FileEntry")
    if entry.is_dir or not 0 < entry.size <= BLOCK_SIZE:
        raise ValueError("read_small_file_once chỉ áp dụng cho file thường 1 khối")
    with _open_regular(path) as file:
        st = os.fstat(file.fileno())
        if st.st_size != entry.size or mtime_ms(st.st_mtime_ns) != entry.mtime:
            raise SourceChanged("file nguồn đã đổi kích thước hay thời gian sửa")
        return _read_block_bytes_digest(file, entry.size, 0)


def check_source(
    path: Path,
    leaves: bytes | bytearray,
    is_dir: bool = False,
    *,
    unhashed: Bitfield | None = None,
) -> tuple[int, int, bytes]:
    """Kết quả cho `CheckSource`: `(size, mtime_ms, merkle_root(leaves))` của file nguồn.

    `stat` theo đường dẫn (theo symlink). Không còn là file thường (hoặc thư mục khi is_dir=True)
    → `SourceChanged`; OSError (kể cả không còn file) bay ra nguyên trạng. `leaves` là của engine: chỉ đọc.
    Khi `unhashed` khác None (lượt khôi phục có khối bỏ qua), đọc và băm bù đúng các khối đó
    trên bản sao cục bộ của `leaves` trước khi tính `merkle_root`.
    """
    if is_dir or unhashed is None:
        st = os.stat(path)
        if is_dir:
            if not stat.S_ISDIR(st.st_mode):
                raise SourceChanged("thư mục nguồn không còn là thư mục")
            return 0, mtime_ms(st.st_mtime_ns), merkle_root(leaves)
        if not stat.S_ISREG(st.st_mode):
            raise SourceChanged("file nguồn không còn là file thường")
        return st.st_size, mtime_ms(st.st_mtime_ns), merkle_root(leaves)
    with _open_regular(path) as file:
        st = os.fstat(file.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise SourceChanged("file nguồn không còn là file thường")
        size = st.st_size
        n = block_count(size)
        if len(unhashed) != n or len(leaves) != DIGEST_SIZE * n:
            raise SourceChanged("file nguồn đã đổi kích thước")
        full_leaves = bytearray(leaves)
        for index in _iter_set_bits(unhashed):
            _, digest = _read_block_digest(file, size, index)
            start = index * DIGEST_SIZE
            full_leaves[start : start + DIGEST_SIZE] = digest
        return size, mtime_ms(st.st_mtime_ns), merkle_root(full_leaves)


def _open_regular(path: Path) -> io.FileIO:
    """Mở `path` để đọc; không phải file thường → `SourceChanged` (không giữ fd). OSError bay ra.

    POSIX mở bằng `O_NONBLOCK` (FIFO không làm chặn), kiểm `fstat`, rồi bỏ `O_NONBLOCK`. Windows mở
    thẳng; mở một thư mục báo PermissionError nên khi mở lỗi thì `stat` lại để phân biệt.
    """
    if sys.platform == "win32":
        try:
            file = io.FileIO(path, "r")
        except OSError as e:
            if not _is_regular_or_missing(path):
                raise SourceChanged("file nguồn không còn là file thường") from e
            raise
        try:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise SourceChanged("file nguồn không còn là file thường")
        except BaseException:
            file.close()
            raise
        return file
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SourceChanged("file nguồn không còn là file thường")
        os.set_blocking(fd, True)
        return io.FileIO(fd, "r", closefd=True)
    except BaseException:
        os.close(fd)
        raise


def _is_regular_or_missing(path: Path) -> bool:
    """False khi `path` còn tồn tại mà không phải file thường; lỗi `stat` → True (giữ lỗi gốc)."""
    try:
        st = os.stat(path)
    except OSError:
        return True
    return stat.S_ISREG(st.st_mode)


class SourceReader:
    """Handle đọc một file nguồn trong lúc một `SendBlocks` chạy. Chỉ `SourceReader.open` tạo.

    Không thread-safe (docstring module, mục Bẫy). Dùng được với `with`.
    """

    def __init__(self, path: Path, entry: FileEntry, file: io.FileIO | None) -> None:
        self._path = path
        self._entry = entry
        self._file: io.FileIO | None = file
        self._block_count = block_count(entry.size)
        self._closed = False
        self._read_lock = threading.Lock()

    @classmethod
    def open(cls, path: Path, entry: FileEntry) -> SourceReader:
        """Mở `path` để đọc và so với `entry` (mục trong `offer`).

        Không phải file thường (FIFO không làm chặn; Windows: kể cả khi mở bị từ chối vì đó là thư
        mục), hay `size`/`mtime` (ms) khác `entry` → `SourceChanged` (handle đã đóng). OSError khác
        khi mở bay ra nguyên trạng.
        """
        if not isinstance(entry, FileEntry):
            raise TypeError("entry phải là FileEntry")
        if entry.is_dir:
            try:
                st = os.stat(path)
                if not stat.S_ISDIR(st.st_mode):
                    raise SourceChanged("thư mục nguồn không còn là thư mục")
            except OSError as e:
                raise SourceChanged("không thể truy cập thư mục nguồn") from e
            return cls(path, entry, None)
        file = _open_regular(path)
        try:
            st = os.fstat(file.fileno())
            if st.st_size != entry.size or mtime_ms(st.st_mtime_ns) != entry.mtime:
                raise SourceChanged("file nguồn đã đổi kích thước hay thời gian sửa")
        except BaseException:
            file.close()
            raise
        return cls(path, entry, file)

    @property
    def path(self) -> Path:
        return self._path

    @property
    def entry(self) -> FileEntry:
        return self._entry

    @property
    def closed(self) -> bool:
        return self._closed

    def read_block(self, index: int) -> tuple[bytearray, bytes]:
        """Đọc khối `index` (`block_length(size, index)` byte tại `index × BLOCK_SIZE`).

        Trả `(payload, sha256(payload))`; payload là `bytearray` mới (bên gọi giữ). Đã đóng hay
        `index` ngoài 0…`block_count` − 1 → ValueError. Đọc thiếu (file bị cắt) → `SourceChanged`.
        OSError bay ra nguyên trạng.
        """
        if self._closed:
            raise ValueError("SourceReader đã đóng")
        if self._entry.is_dir:
            raise ValueError("thư mục không có khối dữ liệu")
        file = self._file
        if file is None:
            raise ValueError("SourceReader đã đóng")
        if type(index) is not int or not 0 <= index < self._block_count:
            raise ValueError(f"index phải là số nguyên 0…{self._block_count - 1}")
        return _read_block_digest(file, self._entry.size, index)

    def read_block_bytes(self, index: int) -> tuple[bytes, bytes]:
        """Tương tự `read_block` nhưng trả `bytes` bất biến cho fast-path ghi mạng không copy."""
        if self._closed:
            raise ValueError("SourceReader đã đóng")
        if self._entry.is_dir:
            raise ValueError("thư mục không có khối dữ liệu")
        file = self._file
        if file is None:
            raise ValueError("SourceReader đã đóng")
        if type(index) is not int or not 0 <= index < self._block_count:
            raise ValueError(f"index phải là số nguyên 0…{self._block_count - 1}")
        return _read_block_bytes_digest(file, self._entry.size, index, self._read_lock)

    def close(self) -> None:
        """Đóng handle. Gọi lại được."""
        self._closed = True
        file, self._file = self._file, None
        if file is not None:
            file.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


# Tham chiếu gốc để fast-path trong `transfers_stream` tự động lùi về seam khi test monkeypatch.
_ORIG_SOURCE_OPEN = SourceReader.open
_ORIG_SOURCE_READ_BLOCK = SourceReader.read_block
