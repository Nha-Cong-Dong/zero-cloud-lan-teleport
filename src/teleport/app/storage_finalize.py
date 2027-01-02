"""Đưa tệp đã hoàn tất từ `.part` ra thư mục nhận (`ReceiveDir.finalize`)."""

from __future__ import annotations

import contextlib
import logging
import os
import stat
import struct
import sys
from collections.abc import Sequence
from concurrent.futures import Future
from pathlib import Path
from typing import TYPE_CHECKING

from teleport.app.storage_fs import (
    _HASH_POOL_WORKERS,
    _errno_name,
    _get_hash_pool,
    _has_reparse_point,
    _identity,
    _is_link,
    _is_plain_file,
    _raise_if_unsafe_open,
    _retry_on_permission,
    _same_identity,
    _set_mtime,
    _units,
    _write_all,
    _write_atomic_in,
)
from teleport.app.storage_part import (
    PartFile,
    TransferTemp,
)
from teleport.app.storage_types import (
    _DIR_FLAGS,
    _DIR_NOFOLLOW_FLAGS,
    _FILE_MODE,
    _NAME_REJECTED_ERRNOS,
    _READ_FLAGS,
    _RESERVE_FLAGS,
    _STATE_FILE_MODE,
    _VERIFIED_LOG_FLAGS,
    MAX_VERIFIED_LOG_BYTES,
    MOVEFILE_REPLACE_EXISTING,
    MOVEFILE_WRITE_THROUGH,
    TRANSFER_RECORD_NAME,
    VERIFIED_CHECKPOINT_INTERVAL,
    VERIFIED_LOG_NAME,
    NameUnavailableError,
    PathTooLongError,
    ResumeMode,
    StorageError,
    UnsafeReceiveDirError,
)
from teleport.core.filenames import (
    FALLBACK_MAX_BYTES,
    dedupe_key,
    fallback_filename,
    fit_filename,
    numbered,
    sanitize_rel_path,
)
from teleport.core.resume_state import (
    RECORD_RESERVED,
    StateError,
    TransferRecord,
    encode_reserved,
    encode_transfer_record,
)

if TYPE_CHECKING:
    from teleport.app.storage import ReceiveDir

log = logging.getLogger("teleport.app.storage")


def finalize(
    self: ReceiveDir,
    part: PartFile,
    name: str,
    *,
    mtime_ms: int | None = None,
    rel_path: str = "",
    is_dir: bool = False,
    allow_skip: bool = False,
) -> Path:
    """Đổi `.part` đã kiểm xong sang tên thật trong thư mục nhận; trả đường dẫn file cuối.

    Theo architecture mục 4 “Kết thúc một file”, bước bắt đầu suy từ `part.mode`:

    - `NORMAL` (bước 1–8): đặt `mtime`, `fsync` `.part` rồi đóng nó; chọn tên không trùng file
      nào đã có (NFC + casefold, cắt cho vừa giới hạn đường dẫn); với mỗi ứng viên thật sự thử
      giữ chỗ: nối `TARGET` + `fsync` `.state`, giữ chỗ bằng `O_CREAT | O_EXCL`, làm bền tên đó,
      kiểm lại file giữ chỗ (khác đi → để nguyên, chọn tên mới), nối `RESERVED` + `fsync`, kiểm
      lại file giữ chỗ và `.part`, đổi tên đè lên chính file giữ chỗ (`PermissionError` → thử
      lại); hệ file từ chối tên → tên dự phòng ASCII; ứng viên `encode_target` từ chối bị bỏ.
    - `REUSE_PLACEHOLDER`: tên lấy từ `TARGET` đã lưu (không dùng `name`); file giữ chỗ còn
      nguyên (file thường, 0 byte, cùng danh tính) → bước 5–8; khác đi → nối lại `TARGET` tên
      đó (quên `RESERVED`) rồi chạy như `NORMAL`.
    - `VERIFY_TARGET`: file đích còn là file thường, đúng `size`, cùng danh tính → bước 6–8;
      khác → `StorageError`.

    Sau đổi tên: `fsync` thư mục nhận (6), `transfer.json` với `verified` = `file_index` + 1
    (và `done_at` nếu là file cuối) (7), đóng nhật ký và xóa `.state` (8, lỗi chỉ log DEBUG).

    Lỗi sau khi giữ chỗ mà chưa đổi tên xong → xóa file giữ chỗ nếu nó vẫn là của mình (0 byte,
    cùng danh tính); nếu `RESERVED` đã có thể bền thì trước đó nối lại `TARGET` tên đó + `fsync`
    (không ghi được → để nguyên file giữ chỗ). Lỗi sau bước 5 → OSError, file đã mang tên thật
    giữ nguyên. `part` đã đóng từ bước `fsync`, nên không finalize lại được. Dùng sai API
    (kể cả `transfer.json` chưa ghi đủ các file trước) → ValueError (`name` không phải chuỗi →
    TypeError); `.part` khác kích thước hay bị thay → `StorageError`; hết tên →
    `NameUnavailableError`; không còn chỗ cho tên → `PathTooLongError`; lỗi đĩa → OSError.
    """
    import teleport.app.storage as _storage

    self._ensure_open()
    if not isinstance(part, PartFile) or part._temp._owner is not self:
        raise ValueError("part không thuộc ReceiveDir này")
    if part._closed or part._finalized:
        raise ValueError("part đã đóng hoặc đã finalize")
    if mtime_ms is not None and (type(mtime_ms) is not int or mtime_ms < 0):
        raise ValueError("mtime_ms phải là None hoặc số nguyên ≥ 0")
    if not isinstance(name, str):
        raise TypeError("name phải là chuỗi")
    if allow_skip:
        if part._temp._record.verified > part.file_index:
            raise ValueError("transfer.json đã ghi qua file này rồi")
    elif part._temp._record.verified != part.file_index:
        raise ValueError("transfer.json chưa ghi đủ các file trước file này")
    if is_dir:
        clean_rel = sanitize_rel_path(rel_path) if rel_path else fit_filename(name)
        dir_path = _ensure_safe_dir(self, clean_rel)
        if mtime_ms is not None:
            try:
                if sys.platform == "win32":
                    st = os.lstat(dir_path)
                    if _is_link(st) or not stat.S_ISDIR(st.st_mode):
                        raise UnsafeReceiveDirError("thư mục đích đã bị đổi thành liên kết")
                    s = mtime_ms / 1000.0
                    os.utime(dir_path, (s, s))
                else:
                    dfd = _open_rel_dir_fd(self, clean_rel, create=False)
                    try:
                        s = mtime_ms / 1000.0
                        os.utime(dfd, (s, s))
                    finally:
                        os.close(dfd)
            except UnsafeReceiveDirError:
                raise
            except OSError:
                pass
        part._close_quietly()
        part._finalized = True
        try:
            if part._path.exists():
                part._path.unlink()
        except OSError:
            pass
        self._sync_root()
        self._record_verified(part)
        self._drop_state(part)
        return dir_path
    if part.mode is ResumeMode.VERIFY_TARGET:
        candidate = part._target_name
        assert candidate is not None
        if not self._target_intact(part):
            raise StorageError(f"{part._label()}: file đích đã bị thay, không ghi là verified")
        part._closed = True
        part._finalized = True
    else:
        fd = part._fd
        if fd is None:
            raise ValueError("part đã đóng hoặc đã finalize")
        if os.fstat(fd).st_size != part.size:
            raise StorageError(f"{part._label()}: .part không đúng kích thước, không đổi tên")
        self._flush_part(part, fd, mtime_ms)  # F1
        reused: str | None = None
        if part.mode is ResumeMode.REUSE_PLACEHOLDER:
            reused = self._reuse_reserved(part)  # bước 5
        if reused is None:
            prefix = ""
            target_name = name
            dir_part: str | None = None
            if rel_path:
                clean_rel = sanitize_rel_path(rel_path)
                if "/" in clean_rel:
                    dir_part, base = clean_rel.rsplit("/", 1)
                    _ensure_safe_dir(self, dir_part)
                    prefix = dir_part + "/"
                    target_name = base
                else:
                    target_name = clean_rel
            taken = part._temp._taken_cache.get(prefix)
            if taken is None:
                entries = _list_dir_in_root(self, dir_part) if dir_part is not None else self._list_root()
                taken = {dedupe_key(entry) for entry in entries}
                part._temp._taken_cache[prefix] = taken
            reused = self._place(part, target_name, taken, prefix=prefix)  # bước 1–5
            taken.add(dedupe_key(reused.rsplit("/", 1)[-1]))
        candidate = reused
    path = self._root / candidate
    self._sync_root()  # bước 6
    _storage._after_replace(path)
    self._record_verified(part)  # bước 7
    _storage._after_record(path)
    self._drop_state(part)  # bước 8
    return path


def finalize_small_batch(
    self: ReceiveDir,
    items: Sequence[tuple[PartFile, str, int | None, str]],
    *,
    allow_skip: bool = False,
) -> list[Path]:
    """Đưa một lô tệp nhỏ `fast_small` (`NORMAL`, tăng dần) ra thư mục nhận trong 1 rào cản bền.

    Thứ tự đảm bảo an toàn mất điện cứng:
    1. `fsync` song song mọi `.part` trên `_get_hash_pool()` trước khi đổi tên (không bao giờ tạo
       tệp đích 0 byte hay hỏng nội dung nếu mất điện giữa lô).
    2. Giữ chỗ `O_CREAT | O_EXCL` và đổi tên nguyên tử cho từng tệp; chỉ tệp cuối lô dùng
       `MOVEFILE_WRITE_THROUGH` trên Windows (xả journal NTFS 1 lượt), POSIX bỏ `_sync_root()` giữa lô.
       Nếu lỗi giữa lô sau khi đã đổi tên ≥ 1 tệp, ghi bền ngay `verified` cho phần đã xong rồi mới
       ném lỗi để tránh lệch tiến độ giữa đĩa và `transfer.json`.
    3. Một lần `_sync_root()` (POSIX) + một lần ghi bền trạng thái `verified` cho cả lô.
    """
    import teleport.app.storage as _storage

    self._ensure_open()
    if not items:
        return []
    if len(items) == 1:
        part0, name0, mtime0, rel0 = items[0]
        return [
            self.finalize(part0, name0, mtime_ms=mtime0, rel_path=rel0, is_dir=False, allow_skip=allow_skip)
        ]

    temp = items[0][0]._temp
    expected_idx = temp._record.verified
    for part, name, mtime_ms, _rel_path in items:
        if not isinstance(part, PartFile) or part._temp is not temp or part._temp._owner is not self:
            raise ValueError("mọi part trong lô phải thuộc cùng một TransferTemp và ReceiveDir")
        if not part._fast_small or part.mode is not ResumeMode.NORMAL:
            raise ValueError("finalize_small_batch chỉ áp dụng cho tệp fast_small ở chế độ NORMAL")
        if part._closed or part._finalized or part._fd is None:
            raise ValueError("part đã đóng hoặc đã finalize")
        if mtime_ms is not None and (type(mtime_ms) is not int or mtime_ms < 0):
            raise ValueError("mtime_ms phải là None hoặc số nguyên ≥ 0")
        if not isinstance(name, str):
            raise TypeError("name phải là chuỗi")
        if allow_skip:
            if part.file_index < expected_idx:
                raise ValueError("các tệp trong lô phải có file_index tăng nghiêm ngặt từ verified")
            expected_idx = part.file_index + 1
        else:
            if part.file_index != expected_idx:
                raise ValueError("các tệp trong lô phải có file_index liên tiếp từ verified")
            expected_idx += 1
        if os.fstat(part._fd).st_size != part.size:
            raise StorageError(f"{part._label()}: .part không đúng kích thước, không đổi tên")

    # Bước 1: đặt mtime (POSIX) và `fsync` song song các `.part` chưa bền, rồi đóng toàn bộ fd.
    if sys.platform != "win32":
        for part, _name, mtime_ms, _rel_path in items:
            if mtime_ms is not None and part._fd is not None:
                _set_mtime(part._fd, mtime_ms, part)
    to_sync: list[tuple[PartFile, int]] = []
    for part, _name, _mtime_ms, _rel_path in items:
        fd = part._fd
        assert fd is not None
        already_synced = part._synced_end == part.size and not part._sync_failed
        if not already_synced:
            to_sync.append((part, fd))
    try:
        if len(to_sync) >= 2 and _HASH_POOL_WORKERS > 1:
            pool = _get_hash_pool()
            futs: list[tuple[PartFile, Future[None]]] = [
                (part, pool.submit(_storage._full_fsync, fd)) for part, fd in to_sync
            ]
            first_err: BaseException | None = None
            for part, fut in futs:
                try:
                    fut.result()
                    part._synced_end = part.size
                except BaseException as exc:
                    part._sync_failed = True
                    if first_err is None:
                        first_err = exc
            if first_err is not None:
                raise first_err
        else:
            for part, fd in to_sync:
                try:
                    _storage._full_fsync(fd)
                    part._synced_end = part.size
                except OSError:
                    part._sync_failed = True
                    raise
    finally:
        for part, _name, _mtime_ms, _rel_path in items:
            part._close_fd()

    if sys.platform == "win32":
        for part, _name, mtime_ms, _rel_path in items:
            if not self._part_unchanged(part):
                raise StorageError(f"{part._label()}: .part đã bị thay, không đổi tên")
            if mtime_ms is not None:
                _set_mtime(part._path, mtime_ms, part)

    # Bước 2: đổi tên không ghi đè cho cả lô (chỉ tệp cuối dùng WRITE_THROUGH trên Windows).
    paths: list[Path] = []
    completed_parts: list[PartFile] = []
    last_pos = len(items) - 1
    batch_checkpoint = VERIFIED_CHECKPOINT_INTERVAL * 4
    try:
        for i, (part, name, _mtime_ms, rel_path) in enumerate(items):
            prefix = ""
            target_name = name
            dir_part: str | None = None
            if rel_path:
                clean_rel = sanitize_rel_path(rel_path)
                if "/" in clean_rel:
                    dir_part, base = clean_rel.rsplit("/", 1)
                    _ensure_safe_dir(self, dir_part)
                    prefix = dir_part + "/"
                    target_name = base
                else:
                    target_name = clean_rel
            taken = temp._taken_cache.get(prefix)
            if taken is None:
                entries = _list_dir_in_root(self, dir_part) if dir_part is not None else self._list_root()
                taken = {dedupe_key(entry) for entry in entries}
                temp._taken_cache[prefix] = taken
            candidate = self._place(
                part,
                target_name,
                taken,
                prefix=prefix,
                write_through=(i == last_pos),
                sync_dir=False,
            )
            taken.add(dedupe_key(candidate.rsplit("/", 1)[-1]))
            path = self._root / candidate
            paths.append(path)
            completed_parts.append(part)
            _storage._after_replace(path)
    except BaseException:
        if completed_parts:
            with contextlib.suppress(OSError, StorageError, ValueError):
                self._sync_root()
                _commit_verified(self, temp, completed_parts[-1], checkpoint_interval=batch_checkpoint)
            for done_part in completed_parts:
                self._drop_state(done_part)
        raise

    # Bước 3: 1 lần đồng bộ thư mục (POSIX) + 1 lần ghi bền trạng thái `verified` cho cả lô.
    self._sync_root()
    _commit_verified(self, temp, completed_parts[-1], checkpoint_interval=batch_checkpoint)
    _storage._after_record(paths[-1])
    for part, _name, _mtime_ms, _rel_path in items:
        self._drop_state(part)
    return paths


def _flush_part(self: ReceiveDir, part: PartFile, fd: int, mtime_ms: int | None) -> None:
    """F1: đặt `mtime`, `fsync` rồi đóng `.part` (Windows: đặt `mtime` sau khi đóng và kiểm lại).

    Từ đây `part` đã đóng, dù thành công hay lỗi.
    """
    import teleport.app.storage as _storage

    already_synced = part._fast_small and part._synced_end == part.size and not part._sync_failed
    if sys.platform == "win32":
        try:
            if not already_synced:
                _storage._full_fsync(fd)
        finally:
            part._close_fd()
        if not self._part_unchanged(part):
            raise StorageError(f"{part._label()}: .part đã bị thay, không đổi tên")
        if mtime_ms is not None:
            _set_mtime(part._path, mtime_ms, part)
        return
    try:
        if mtime_ms is not None:
            _set_mtime(fd, mtime_ms, part)
        if not already_synced:
            _storage._full_fsync(fd)
    finally:
        part._close_fd()


def _list_root(self: ReceiveDir) -> list[str]:
    """F2: tên mọi mục của thư mục nhận (file, thư mục, link). Lỗi → OSError."""
    if sys.platform == "win32":
        return os.listdir(self._root_str)
    # fd mới cho mỗi lần liệt kê: fd nhân bản dùng chung vị trí đọc thư mục, hai thread liệt
    # kê trên cùng root_fd sẽ làm nhau bỏ sót mục.
    fd = os.open(".", _DIR_FLAGS, dir_fd=self._root_fd_or_raise())
    try:
        return os.listdir(fd)
    finally:
        os.close(fd)


def _place(
    self: ReceiveDir,
    part: PartFile,
    name: str,
    taken: set[str],
    *,
    prefix: str = "",
    write_through: bool = True,
    sync_dir: bool = True,
) -> str:
    """Bước 1–5: chọn tên, `TARGET`, giữ chỗ, kiểm lại, `RESERVED`, đổi tên. Trả tên cuối."""
    import teleport.app.storage as _storage

    fallback = False
    n = 0
    tried = 0
    refreshed = False
    while True:
        tried += 1
        if tried > _storage.MAX_NAME_CANDIDATES:
            raise NameUnavailableError(f"{part._label()}: đã thử quá {_storage.MAX_NAME_CANDIDATES} tên")
        candidate = self._candidate(name, n, prefix=prefix, fallback=fallback)
        cand_base = candidate.rsplit("/", 1)[-1]
        key = dedupe_key(cand_base)
        if key in taken:
            n += 1
            continue
        try:
            intent = _storage.encode_target(cand_base)
        except StateError:
            # Tên không qua được luật của `TARGET` (đổi đi khi làm sạch lại): bỏ ứng viên này.
            taken.add(key)
            n += 1
            continue
        part.log.append(intent)  # bước 1
        part.log.sync()
        _storage._after_target(self._root / candidate)
        try:
            fd = self._open_in_root(candidate, _RESERVE_FLAGS)  # bước 2
        except FileExistsError:
            taken.add(key)
            if not refreshed:
                refreshed = True
                try:
                    cur = _list_dir_in_root(self, prefix.rstrip("/")) if prefix else self._list_root()
                    taken.update(dedupe_key(e) for e in cur)
                except OSError:
                    pass
            n += 1
            continue
        except PermissionError:
            # Windows báo EACCES khi tên là thư mục hay file đang chờ xóa.
            if not self._exists_in_root(candidate):
                raise
            taken.add(key)
            if not refreshed:
                refreshed = True
                try:
                    cur = _list_dir_in_root(self, prefix.rstrip("/")) if prefix else self._list_root()
                    taken.update(dedupe_key(e) for e in cur)
                except OSError:
                    pass
            n += 1
            continue
        except OSError as e:
            if e.errno not in _NAME_REJECTED_ERRNOS:
                raise
            if fallback:
                raise NameUnavailableError(f"{part._label()}: hệ file từ chối cả tên dự phòng") from e
            log.info("%s: hệ file từ chối tên (%s), dùng tên dự phòng", part._label(), _errno_name(e))
            fallback = True
            n = 0
            continue
        if self._reserve_and_replace(part, candidate, fd, write_through=write_through, sync_dir=sync_dir):
            return candidate
        taken.add(key)  # F7: file giữ chỗ đã khác đi → để nguyên, chọn tên mới
        n += 1


def _candidate(self: ReceiveDir, name: str, n: int, *, prefix: str = "", fallback: bool) -> str:
    """Ứng viên thứ `n`, cắt cho vừa giới hạn đường dẫn (architecture mục 4 “Thư mục nhận”)."""
    budget = self._limits.max_name_bytes
    if fallback:
        budget = min(budget, FALLBACK_MAX_BYTES)
    while budget >= 1:
        try:
            if fallback:
                base = fallback_filename(name, budget)
                cand_base = base if n == 0 else numbered(base, n, max_bytes=budget)
            else:
                cand_base = fit_filename(name, budget) if n == 0 else numbered(name, n, max_bytes=budget)
        except ValueError as e:
            raise PathTooLongError("đường dẫn thư mục nhận quá dài: không còn chỗ cho tên file") from e
        candidate = prefix + cand_base
        excess = _units(os.path.join(self._root_str, candidate)) - self._limits.max_path
        if excess <= 0:
            return candidate
        budget -= max(1, excess)
    raise PathTooLongError("đường dẫn thư mục nhận quá dài: không còn chỗ cho tên file")


def _reserve_and_replace(
    self: ReceiveDir,
    part: PartFile,
    candidate: str,
    fd: int,
    *,
    write_through: bool = True,
    sync_dir: bool = True,
) -> bool:
    """Bước 3–5 với file giữ chỗ vừa tạo (`fd`). False: file giữ chỗ đã khác đi, chọn tên mới.

    Lỗi khi chưa đổi tên xong → xóa file giữ chỗ nếu nó vẫn là của mình (sau khi đã quên
    `RESERVED` nếu nó có thể đã bền), rồi lỗi bay ra.
    """
    import teleport.app.storage as _storage

    identity: tuple[int, int] | None = None
    known = False  # đã ghi nhận được danh tính (có thể là None khi hệ file không có st_ino)
    reserved = False  # `RESERVED` có thể đã nằm trong `.state`
    renamed = False
    target = self._root / candidate
    try:
        try:
            identity = _identity(os.fstat(fd))
            known = True
            if sys.platform == "win32" and not part._fast_small:
                os.fsync(fd)  # FlushFileBuffers trên handle của chính file giữ chỗ (khi có .state)
        finally:
            os.close(fd)
        if sync_dir:
            self._sync_root()  # bước 3 (POSIX)
        _storage._after_reserve(target)
        if not self._reserve_intact(candidate, identity):  # F7
            return False
        cand_base = candidate.rsplit("/", 1)[-1]
        intent = encode_reserved(cand_base)
        part.log._make_room(RECORD_RESERVED)  # gộp (nếu cần) trước: lỗi ở đây chưa ghi `RESERVED`
        reserved = True
        part.log.append(intent)  # bước 4
        part.log.sync()
        _storage._after_reserved(target)
        if not self._reserve_intact(candidate, identity):  # F7 lần hai, sau khi `RESERVED` bền
            self._forget_reserved(part, candidate)
            return False
        if not self._part_unchanged(part):  # F7b
            raise StorageError(f"{part._label()}: .part đã bị thay, không đổi tên")
        self._replace(part, candidate, write_through=write_through)  # bước 5
        renamed = True
        part._finalized = True
        return True
    except BaseException:
        if known and not renamed:
            self._discard_reserve(part, candidate, identity, reserved=reserved)
        raise


def _reuse_reserved(self: ReceiveDir, part: PartFile) -> str | None:
    """`REUSE_PLACEHOLDER`, bước 5: đổi tên đè lên file giữ chỗ đã lưu; nó đã khác đi → None.

    Khác đi thì nối lại `TARGET` tên đó (quên `RESERVED`) trước khi bên gọi chọn tên mới.
    """
    candidate = part._target_name
    identity = part._target_identity
    assert candidate is not None
    renamed = False
    try:
        if not self._reserve_intact(candidate, identity):
            self._forget_reserved(part, candidate)
            return None
        if not self._part_unchanged(part):
            raise StorageError(f"{part._label()}: .part đã bị thay, không đổi tên")
        self._replace(part, candidate)
        renamed = True
        part._finalized = True
        return candidate
    except BaseException:
        if not renamed:
            self._discard_reserve(part, candidate, identity, reserved=True)
        raise


def _forget_reserved(part: PartFile, candidate: str) -> None:
    """Nối lại `TARGET` cùng tên + `fsync`: đọc lại sẽ quên `RESERVED` trước đó."""
    import teleport.app.storage as _storage

    cand_base = candidate.rsplit("/", 1)[-1]
    part.log.append(_storage.encode_target(cand_base))
    part.log.sync()


def _reserve_intact(self: ReceiveDir, candidate: str, identity: tuple[int, int] | None) -> bool:
    """File giữ chỗ còn là file thường, 0 byte, cùng danh tính."""
    try:
        st = self._lstat_in_root(candidate)
    except FileNotFoundError:
        return False
    return stat.S_ISREG(st.st_mode) and st.st_size == 0 and _same_identity(identity, st)


def _target_intact(self: ReceiveDir, part: PartFile) -> bool:
    """`VERIFY_TARGET`: file đích còn là file thường, đúng `size`, cùng danh tính lúc mở lại."""
    assert part._target_name is not None
    try:
        st = self._lstat_in_root(part._target_name)
    except FileNotFoundError:
        return False
    return _is_plain_file(st) and st.st_size == part.size and _same_identity(part._target_identity, st)


def _discard_reserve(
    self: ReceiveDir, part: PartFile, candidate: str, identity: tuple[int, int] | None, *, reserved: bool
) -> None:
    """Dọn file giữ chỗ khi lỗi trước lúc đổi tên xong, chỉ khi nó vẫn là của mình. Không ném OSError.

    `reserved`: `RESERVED` có thể đã bền → phải quên nó (nối lại `TARGET`) trước khi xóa; không
    ghi được `.state` thì để nguyên file giữ chỗ.
    """
    try:
        if not self._reserve_intact(candidate, identity):
            return
        # Không có danh tính (st_ino = 0) thì không phân biệt được file giữ chỗ với file 0 byte
        # vừa nhận, khi lỗi bay ra sau lúc đổi tên thật mà trước khi kịp đặt cờ `renamed`
        # (ví dụ KeyboardInterrupt). `.part` đã rời thư mục tạm → coi như đã đổi tên, không xóa.
        # Không kiểm được (lỗi khác FileNotFoundError) → cũng không xóa.
        if identity is None and not self._part_present(part):
            return
        if reserved:
            try:
                self._forget_reserved(part, candidate)
            except (OSError, StorageError, ValueError) as e:
                log.debug(
                    "%s: không quên được RESERVED, để nguyên file giữ chỗ (%s)",
                    part._label(),
                    type(e).__name__,
                )
                return
        if sys.platform == "win32":
            entry_dir = os.path.dirname(candidate)
            if entry_dir:
                _assert_safe_rel_dir_win(self, entry_dir, create=False)
            path = os.path.join(self._root_str, candidate)
            _retry_on_permission(lambda: os.unlink(path))
        else:
            if "/" in candidate:
                entry_dir, base = candidate.rsplit("/", 1)
                pfd = _open_rel_dir_fd(self, entry_dir, create=False)
                try:
                    _retry_on_permission(lambda: os.unlink(base, dir_fd=pfd))
                finally:
                    os.close(pfd)
            else:
                root_fd = self._root_fd_or_raise()
                _retry_on_permission(lambda: os.unlink(candidate, dir_fd=root_fd))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        log.debug("%s: không xóa được file giữ chỗ (%s)", part._label(), type(e).__name__)


def _part_present(self: ReceiveDir, part: PartFile) -> bool:
    """`.part` còn trong thư mục tạm (mục bất kỳ). Lỗi khác FileNotFoundError → OSError/ValueError."""
    try:
        part._temp._ref().lstat(part._name)
    except FileNotFoundError:
        return False
    return True


def _part_unchanged(self: ReceiveDir, part: PartFile) -> bool:
    """`.part` còn là file thường, đúng `size` byte, cùng danh tính; Windows: không là reparse point."""
    try:
        st = part._temp._ref().lstat(part._name)
    except FileNotFoundError:
        return False
    return (
        stat.S_ISREG(st.st_mode)
        and st.st_size == part.size
        and _same_identity(part._identity, st)
        and not _has_reparse_point(st)
    )


def _replace(self: ReceiveDir, part: PartFile, candidate: str, *, write_through: bool = True) -> None:
    """Bước 5: đổi tên `.part` đè lên file giữ chỗ; `PermissionError` → thử lại."""
    import teleport.app.storage as _storage

    if sys.platform == "win32":
        entry_dir = os.path.dirname(candidate)
        if entry_dir:
            _assert_safe_rel_dir_win(self, entry_dir, create=False)
        src = str(part._path)
        dst = os.path.join(self._root_str, candidate)
        try:
            if _is_link(os.lstat(dst)):
                raise UnsafeReceiveDirError("file đích là liên kết")
        except FileNotFoundError:
            pass
        flags = MOVEFILE_REPLACE_EXISTING | (MOVEFILE_WRITE_THROUGH if write_through else 0)
        _retry_on_permission(lambda: _storage._move_file_ex(src, dst, flags))
        return
    temp_fd = part._temp._fd_or_raise()
    if "/" in candidate:
        entry_dir, base = candidate.rsplit("/", 1)
        pfd = _open_rel_dir_fd(self, entry_dir, create=False)
        try:
            _retry_on_permission(lambda: os.replace(part._name, base, src_dir_fd=temp_fd, dst_dir_fd=pfd))
        finally:
            os.close(pfd)
        return
    root_fd = self._root_fd_or_raise()
    _retry_on_permission(lambda: os.replace(part._name, candidate, src_dir_fd=temp_fd, dst_dir_fd=root_fd))


def _commit_verified(
    self: ReceiveDir,
    temp: TransferTemp,
    last_part: PartFile,
    *,
    checkpoint_interval: int,
) -> None:
    """Ghi bền tiến độ `verified` vào `verified.log` hoặc checkpoint về `transfer.json`.

    Luôn checkpoint khi vượt qua mốc bội `checkpoint_interval`, khi `verified.log` sắp chạm trần
    `MAX_VERIFIED_LOG_BYTES`, hoặc khi tệp cuối cùng (toàn lượt hoặc của `selected_indices`) hoàn tất.
    """
    import teleport.app.storage as _storage

    old = temp._record
    total = len(old.offer.files)
    selected = old.selected_indices
    if selected is not None and last_part.file_index >= selected[-1]:
        verified = total
    else:
        verified = last_part.file_index + 1
    done = verified == total
    new = TransferRecord(
        receiver=old.receiver,
        sender=old.sender,
        offer=old.offer,
        verified=verified,
        done_at=_storage._utc_now() if done else None,
        subfolder=old.subfolder,
        selected_indices=selected,
    )
    crossed_checkpoint = (verified // checkpoint_interval) != (old.verified // checkpoint_interval)
    use_append_log = (
        not done
        and total > checkpoint_interval
        and not crossed_checkpoint
        and (temp._verified_log_bytes + 4) <= MAX_VERIFIED_LOG_BYTES
    )
    if use_append_log:
        temp._check_dir()
        if temp._verified_fd is None:
            temp._verified_fd = temp._ref().open(
                VERIFIED_LOG_NAME, _VERIFIED_LOG_FLAGS, mode=_STATE_FILE_MODE
            )
            try:
                temp._verified_log_bytes = os.fstat(temp._verified_fd).st_size
            except OSError:
                temp._verified_log_bytes = 0
        if (temp._verified_log_bytes + 4) <= MAX_VERIFIED_LOG_BYTES:
            _write_all(temp._verified_fd, struct.pack(">I", verified))
            _storage._full_fsync(temp._verified_fd)
            temp._verified_log_bytes += 4
            temp._record = new
            return
    temp._record_identity = _write_atomic_in(temp, TRANSFER_RECORD_NAME, [encode_transfer_record(new)])
    temp._record = new
    temp._verified_log_bytes = 0
    if temp._verified_fd is not None:
        temp._close_verified_log()
        with contextlib.suppress(OSError):
            temp._ref().unlink(VERIFIED_LOG_NAME)


def _record_verified(self: ReceiveDir, part: PartFile) -> None:
    """Bước 7: ghi nhận `verified = file_index + 1` (`done_at` khi là file cuối)."""
    _commit_verified(self, part._temp, part, checkpoint_interval=VERIFIED_CHECKPOINT_INTERVAL)


def _drop_state(self: ReceiveDir, part: PartFile) -> None:
    """Bước 8: đóng nhật ký, xóa `<file_index>.state` nếu nó vẫn là của mình; lỗi chỉ log DEBUG."""
    part.log.close()
    if part._fast_small:
        return
    self._unlink_own(part._temp, part.log._name, part.log._identity)


def _unlink_own(self: ReceiveDir, temp: TransferTemp, name: str, identity: tuple[int, int] | None) -> None:
    """Xóa file thường `name` trong thư mục tạm nếu cùng danh tính; không ném OSError."""
    try:
        ref = temp._ref()
        temp._check_dir()
        st = ref.lstat(name)
        if not _is_plain_file(st) or not _same_identity(identity, st):
            return
        ref.unlink(name)
    except FileNotFoundError:
        pass
    except (OSError, StorageError, ValueError) as e:
        log.debug("lượt %s: không xóa được %s (%s)", temp.transfer_id, name, type(e).__name__)


def _sync_root(self: ReceiveDir) -> None:
    """POSIX: `fsync` thư mục nhận (`_fsync_dir`, lỗi bỏ qua). Windows: không làm gì."""
    import teleport.app.storage as _storage

    if sys.platform == "win32":
        return
    _storage._fsync_dir(self._root_fd_or_raise())


def _split_rel_segments(rel_dir: str) -> list[str]:
    segs = [s for s in rel_dir.replace("\\", "/").split("/") if s]
    for seg in segs:
        if seg in (".", "..") or "\x00" in seg:
            raise UnsafeReceiveDirError(f"đường dẫn con không hợp lệ: {rel_dir!r}")
    return segs


def _assert_safe_rel_dir_win(self: ReceiveDir, rel_dir: str, *, create: bool = False) -> Path:
    """Windows: duyệt từng cấp thư mục con, chặn symlink/junction và xác minh `realpath` nằm trong gốc."""
    segs = _split_rel_segments(rel_dir)
    root_real = os.path.normcase(os.path.realpath(self._root_str))
    cur = self._root_str
    for seg in segs:
        cur = os.path.join(cur, seg)
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            if not create:
                raise
            with contextlib.suppress(FileExistsError):
                os.mkdir(cur)
            st = os.lstat(cur)
        if _is_link(st) or not stat.S_ISDIR(st.st_mode):
            raise UnsafeReceiveDirError("thư mục con trong thư mục nhận là liên kết hoặc không phải thư mục")
    cur_real = os.path.normcase(os.path.realpath(cur))
    if cur_real != root_real and not cur_real.startswith(root_real + os.sep):
        raise UnsafeReceiveDirError("thư mục con thoát ra ngoài thư mục nhận")
    return Path(cur)


def _open_rel_dir_fd(self: ReceiveDir, rel_dir: str, *, create: bool = False) -> int:
    """POSIX: mở từng thành phần thư mục con từ `root_fd` bằng `O_NOFOLLOW | O_DIRECTORY`."""
    segs = _split_rel_segments(rel_dir)
    cur_fd = os.open(".", _DIR_FLAGS, dir_fd=self._root_fd_or_raise())
    for seg in segs:
        try:
            nxt = os.open(seg, _DIR_NOFOLLOW_FLAGS, dir_fd=cur_fd)
        except FileNotFoundError:
            if not create:
                os.close(cur_fd)
                raise
            with contextlib.suppress(FileExistsError):
                os.mkdir(seg, dir_fd=cur_fd)
            try:
                nxt = os.open(seg, _DIR_NOFOLLOW_FLAGS, dir_fd=cur_fd)
            except OSError as e:
                os.close(cur_fd)
                _raise_if_unsafe_open(e)
                raise
        except OSError as e:
            os.close(cur_fd)
            _raise_if_unsafe_open(e)
            raise
        os.close(cur_fd)
        cur_fd = nxt
    return cur_fd


def _ensure_safe_dir(self: ReceiveDir, rel_dir: str) -> Path:
    """Tạo (nếu chưa có) và xác minh mọi cấp thư mục con trong `ReceiveDir` không qua symlink/junction."""
    if sys.platform == "win32":
        return _assert_safe_rel_dir_win(self, rel_dir, create=True)
    fd = _open_rel_dir_fd(self, rel_dir, create=True)
    os.close(fd)
    return self._root / rel_dir


def _list_dir_in_root(self: ReceiveDir, rel_dir: str) -> list[str]:
    """Liệt kê tên mục của thư mục con `rel_dir` mà không đi theo symlink/junction."""
    if sys.platform == "win32":
        safe = _assert_safe_rel_dir_win(self, rel_dir, create=False)
        return os.listdir(safe)
    fd = _open_rel_dir_fd(self, rel_dir, create=False)
    try:
        return os.listdir(fd)
    finally:
        os.close(fd)


def _open_in_root(self: ReceiveDir, entry: str, flags: int) -> int:
    create_parents = bool(flags & os.O_CREAT)
    if sys.platform == "win32":
        entry_dir = os.path.dirname(entry)
        if entry_dir:
            _assert_safe_rel_dir_win(self, entry_dir, create=create_parents)
        full = os.path.join(self._root_str, entry)
        if not (flags & os.O_EXCL):
            try:
                if _is_link(os.lstat(full)):
                    raise UnsafeReceiveDirError("tệp đích trong thư mục nhận là liên kết")
            except FileNotFoundError:
                pass
        return os.open(full, flags, _FILE_MODE)
    if "/" in entry:
        entry_dir, base = entry.rsplit("/", 1)
        pfd = _open_rel_dir_fd(self, entry_dir, create=create_parents)
        try:
            return os.open(base, flags, _FILE_MODE, dir_fd=pfd)
        finally:
            os.close(pfd)
    return os.open(entry, flags, _FILE_MODE, dir_fd=self._root_fd_or_raise())


def _lstat_in_root(self: ReceiveDir, entry: str) -> os.stat_result:
    if sys.platform == "win32":
        entry_dir = os.path.dirname(entry)
        if entry_dir:
            _assert_safe_rel_dir_win(self, entry_dir, create=False)
        return os.lstat(os.path.join(self._root_str, entry))
    if "/" in entry:
        entry_dir, base = entry.rsplit("/", 1)
        pfd = _open_rel_dir_fd(self, entry_dir, create=False)
        try:
            return os.lstat(base, dir_fd=pfd)
        finally:
            os.close(pfd)
    return os.lstat(entry, dir_fd=self._root_fd_or_raise())


def _exists_in_root(self: ReceiveDir, entry: str) -> bool:
    try:
        self._lstat_in_root(entry)
    except OSError:
        return False
    return True


def _open_target_readonly(self: ReceiveDir, part: PartFile) -> int | None:
    """`VERIFY_TARGET`: mở file đích chỉ đọc (`O_NOFOLLOW`); không còn là file đã nhớ → None."""
    assert part._target_name is not None
    try:
        if sys.platform == "win32":
            if not _is_plain_file(self._lstat_in_root(part._target_name)):
                return None
        fd = self._open_in_root(part._target_name, _READ_FLAGS)
    except OSError as e:
        log.debug("%s: không mở được file đích (%s)", part._label(), type(e).__name__)
        return None
    try:
        st = os.fstat(fd)
        if (
            not stat.S_ISREG(st.st_mode)
            or st.st_size != part.size
            or not _same_identity(part._target_identity, st)
        ):
            os.close(fd)
            return None
    except BaseException:
        os.close(fd)
        raise
    return fd
