"""Dọn thư mục tạm và khôi phục lượt nhận dở (`ReceiveDir`)."""

from __future__ import annotations

import contextlib
import logging
import os
import stat
import struct
import sys
import threading
import time
from collections.abc import Collection
from pathlib import Path
from typing import TYPE_CHECKING

from teleport.app.storage_fs import (
    _check_stop,
    _clear_bits_from,
    _close_quietly,
    _DirRef,
    _guard,
    _has_reparse_point,
    _identity,
    _is_link,
    _is_plain_file,
    _is_transfer_id,
    _read_limited,
    _refused,
    _retry_on_permission,
    _same_identity,
    _write_atomic_in,
)
from teleport.app.storage_part import (
    PartFile,
    TransferTemp,
    _TempDir,
    _TempRoot,
)
from teleport.app.storage_resume import (
    ResumeLog,
)
from teleport.app.storage_types import (
    _DIR_NOFOLLOW_FLAGS,
    _LAYOUT_RE,
    _LAYOUT_TMP_RE,
    _PART_FLAGS,
    _PART_NAME_RE,
    _PART_REOPEN_FLAGS,
    _PRIVATE,
    _READ_FLAGS,
    _STATE_NAME_RE,
    MAX_VERIFIED_LOG_BYTES,
    TRANSFER_RECORD_NAME,
    VERIFIED_LOG_NAME,
    NotResumableError,
    ResumeHandle,
    ResumeMode,
    StorageError,
    TempKind,
    TempScan,
)
from teleport.core import transfer as core_transfer
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, block_count
from teleport.core.filenames import sanitize_rel_path
from teleport.core.messages import validate_device_id, validate_transfer_id
from teleport.core.resume_state import (
    HEADER_SIZE,
    MAX_NAME_RECORDS,
    MAX_RECORD_BLOCKS,
    MAX_TRANSFER_RECORD,
    ReplayResult,
    StateError,
    StateReplay,
    TargetRecovery,
    TransferRecord,
    check_header,
    compact_length_for,
    decode_transfer_record,
    encode_clear,
    encode_transfer_record,
    max_state_length,
    needs_compaction,
    recover_target,
)

if TYPE_CHECKING:
    from teleport.app.storage import ReceiveDir

log = logging.getLogger("teleport.app.storage")


def remove_temp(self: ReceiveDir, temp: TransferTemp, *, keep_record: bool = False) -> bool:
    """Xóa thư mục tạm của một lượt (architecture mục 4 “Dọn một lượt”).

    Đóng mọi `PartFile` (và nhật ký `.state`) còn mở của `temp` (điều kiện trước: không thread
    nào đang dùng chúng). `.part` chưa finalize mà còn là file thường cùng danh tính lúc tạo →
    xóa; khác đi → để nguyên. Xóa thêm các file thường khớp bố cục: `.state`, `.tmp` và
    `transfer.json` (trừ khi `keep_record`); file lạ, liên kết, thư mục con để nguyên; không đệ
    quy, không xóa `.teleport`. Rồi `<transfer_id>` khi đã rỗng. Gọi lại được. Trả True khi và
    chỉ khi `<transfer_id>` không còn. Không bao giờ ném OSError (lỗi chỉ ghi log DEBUG).
    `temp` của `ReceiveDir` khác, đã `close_temp`, hay `ReceiveDir` đã đóng → ValueError.
    """
    if not isinstance(temp, TransferTemp) or temp._owner is not self:
        raise ValueError("temp không thuộc ReceiveDir này")
    if type(keep_record) is not bool:
        raise ValueError("keep_record phải là bool")
    self._ensure_open()
    if temp._removed:
        return self._temp_dir_gone(temp)
    if temp._closed:
        raise ValueError("TransferTemp đã đóng")
    for part in temp._parts.values():
        part._close_quietly()
    temp._close_verified_log()
    for part in temp._parts.values():
        if not part._finalized and part._own_part:
            self._remove_part(temp, part)
    try:
        temp._check_dir()  # Windows: không còn handle canh → không xóa theo tên (A1)
        self._remove_layout(temp._ref(), keep_record=keep_record, include_part=False)
    except (OSError, StorageError, ValueError) as e:
        log.debug("lượt %s: không dọn được thư mục tạm (%s)", temp.transfer_id, type(e).__name__)
    temp._close_dir_handle()
    gone = self._remove_temp_dir(temp)
    temp._close_fd_quietly()
    with self._lock:
        self._temps.discard(temp)
    temp._removed = True
    temp._closed = True
    return gone


def close_temp(self: ReceiveDir, temp: TransferTemp) -> None:
    """Chỉ đóng mọi handle của `temp` (`.part`, `.state`, thư mục); không xóa gì. Gọi lại được.

    Điều kiện trước như `remove_temp`. Sau đó `remove_temp(temp)` → ValueError. `temp` của
    `ReceiveDir` khác → ValueError.
    """
    if not isinstance(temp, TransferTemp) or temp._owner is not self:
        raise ValueError("temp không thuộc ReceiveDir này")
    with self._lock:
        self._temps.discard(temp)
    temp._close_quietly()


def scan_temps(self: ReceiveDir, own_device_id: str, trusted_ids: Collection[str]) -> list[TempScan]:
    """Xếp loại mọi thư mục lượt trong `.teleport` (architecture mục 4 “Khôi phục”); chỉ đọc.

    Chỉ xét mục có tên là `transfer_id` hợp lệ và là thư mục thật (POSIX: đúng chủ), không đệ
    quy; `.teleport` chưa có → `[]`. `transfer.json` đọc tối đa `MAX_TRANSFER_RECORD` + 1 byte
    bằng `O_NOFOLLOW`, phải là file thường. `RUNNING`: hợp lệ, `receiver` = `own_device_id`,
    `sender` ∈ `trusted_ids`, chưa xong; `DONE`: như trên, đã xong; `OTHER_NODE`: hợp lệ,
    `receiver` khác; `ORPHAN`: không có `transfer.json` hay `sender` không còn tin cậy;
    `BROKEN`: `transfer.json` hỏng, vượt trần, liên kết, không phải file thường. Sắp theo
    `transfer_id`. `own_device_id` sai → ValueError; `.teleport` không an toàn →
    `UnsafeReceiveDirError`; lỗi liệt kê → OSError.
    """
    self._ensure_open()
    validate_device_id(own_device_id)
    trusted = frozenset(trusted_ids)
    wall_now = time.time()
    root = self._open_temp_root_ref()
    if root is None:
        return []
    results: list[TempScan] = []
    try:
        for transfer_id in sorted(root.names()):
            if not _is_transfer_id(transfer_id):
                continue
            sub = root.open_dir(transfer_id)
            if sub is None:
                continue
            try:
                results.append(self._inspect(sub, transfer_id, own_device_id, trusted, wall_now))
            finally:
                sub.close()
    finally:
        root.close()
    return results


def open_for_resume(self: ReceiveDir, scan: TempScan, *, stop: threading.Event | None = None) -> ResumeHandle:
    """Mở lại lượt nhận đang chạy `scan` (architecture mục 4 “Khôi phục”); không băm file.

    Pha 1, chỉ đọc (`stop` đã đặt → `RereadStopped`; từ chối → `NotResumableError`; đĩa không
    đổi): mở thư mục lượt (không theo liên kết); đọc lại `transfer.json`, phải bằng
    `scan.record`; với file `i = verified`: `.state` hay `.part` là liên kết hay không phải file
    thường → từ chối; đọc lại `.state` theo đoạn `STATE_READ_CHUNK` trong trần
    `max_state_length` (hỏng từ header hay header không khớp → coi như chưa có trạng thái);
    `part_blocks` = số khối nằm trọn trong `.part`; áp bảng “Phục hồi tên đích”
    (`recover_target`; `VERIFY_TARGET` mà chưa đủ bit → `RESTART`).

    Pha 2, sửa đĩa: xóa `.tmp` bố cục sót lại và `<j>.state` của file đã `verified`; không có
    trạng thái dùng được → ghi lại header (`RESTART_REUSE`: kèm `TARGET` + `RESERVED`); không
    thì cắt `.state` về bản ghi tốt cuối + `fsync`; tắt bit các khối ≥ `part_blocks`; theo dòng
    của bảng: giữ hay tạo lại `.part`, nhớ danh tính file giữ chỗ / file đích. Cuối cùng gộp
    (từ bitfield và hash trong RAM) nếu cần, không thì nối `CLEAR` các bit vừa tắt + `fsync`.

    `scan` không phải `RUNNING`, `stop` sai kiểu → ValueError; lượt đang bận → `NotResumableError`;
    lỗi đĩa ở pha 2 → OSError.
    """
    self._ensure_open()
    if not isinstance(scan, TempScan) or scan.kind is not TempKind.RUNNING or scan.record is None:
        raise ValueError("chỉ mở lại được thư mục lượt RUNNING của scan_temps")
    if stop is not None and not isinstance(stop, threading.Event):
        raise ValueError("stop phải là None hoặc threading.Event")
    transfer_id = scan.transfer_id
    validate_transfer_id(transfer_id)
    self._claim(transfer_id, NotResumableError(f"lượt {transfer_id} đang được dùng"))
    try:
        return self._open_for_resume(scan, stop)
    finally:
        self._release(transfer_id)


def cleanup(
    self: ReceiveDir, wall_now: float, *, own_device_id: str, skip: frozenset[str], retention: float
) -> int:
    """Dọn thư mục lượt không còn hoạt động trong `.teleport` (architecture mục 4 “Dọn tạm”).

    Bỏ qua (trước khi mở bất kỳ file nào trong thư mục): `transfer_id` trong `skip`, temp đang
    mở trong `ReceiveDir` này, lượt đang được tạo, mở lại hay dọn. Ngưỡng tính từ “hoạt động
    cuối” (`last_activity`): lượt của máy này (`receiver` = `own_device_id`) chưa xong →
    `core.transfer.RECONNECT_GRACE`, đã xong → `core.transfer.REMEMBER_TTL` (đọc lúc dùng);
    còn lại (node khác, mồ côi, hỏng) → `retention` (thường `TEMP_RETENTION`). Hoạt động cuối ở
    tương lai so với `wall_now` → không dọn. Chỉ xóa file thường khớp bố cục, không theo liên
    kết, không đệ quy; `rmdir` khi rỗng; không bao giờ xóa `.teleport`. Windows không lấy được
    handle canh của một thư mục → bỏ qua nó. Trả số thư mục lượt đã xóa hết.

    Tham số sai → ValueError; `.teleport` không an toàn → `UnsafeReceiveDirError`; lỗi liệt kê
    `.teleport` → OSError (lỗi trong một thư mục lượt chỉ log DEBUG).
    """
    self._ensure_open()
    if type(wall_now) not in (int, float) or wall_now != wall_now:
        raise ValueError("wall_now phải là số giây")
    if type(retention) not in (int, float) or not retention >= 0:
        raise ValueError("retention phải là số giây ≥ 0")
    if not isinstance(skip, frozenset):
        raise ValueError("skip phải là frozenset")
    validate_device_id(own_device_id)
    root = self._open_temp_root_ref()
    if root is None:
        return 0
    removed = 0
    try:
        for transfer_id in sorted(root.names()):
            if not _is_transfer_id(transfer_id) or transfer_id in skip:
                continue
            with self._lock:
                if self._in_use(transfer_id):
                    continue
                self._busy.add(transfer_id)
            try:
                if self._cleanup_one(root, transfer_id, float(wall_now), own_device_id, float(retention)):
                    removed += 1
            except (OSError, StorageError, ValueError) as e:
                log.debug("lượt %s: không dọn được thư mục tạm (%s)", transfer_id, type(e).__name__)
            finally:
                self._release(transfer_id)
    finally:
        root.close()
    return removed


def discard_temp(self: ReceiveDir, transfer_id: str, *, own_device_id: str) -> bool:
    """Xóa ngay thư mục lượt nhận dở `transfer_id` của máy này (architecture mục 4 “Khôi phục”).

    Như `cleanup` cho đúng một thư mục nhưng không xét ngưỡng thời gian: chỉ xóa khi đọc lại
    `transfer.json` thấy hợp lệ, `receiver` = `own_device_id` và chưa xong (`done_at` None).
    Lượt đang mở trong `ReceiveDir` này, đang được tạo, mở lại hay dọn → không làm gì. Chỉ xóa
    file thường khớp bố cục, không theo liên kết, không đệ quy, rồi `rmdir` khi rỗng; không
    bao giờ xóa `.teleport`. Trả True khi chính lần này xóa được `<transfer_id>`.

    Tham số sai → ValueError; `.teleport` không an toàn → `UnsafeReceiveDirError`; lỗi trong
    thư mục lượt chỉ log DEBUG (trả False).
    """
    self._ensure_open()
    validate_transfer_id(transfer_id)
    validate_device_id(own_device_id)
    root = self._open_temp_root_ref()
    if root is None:
        return False
    try:
        with self._lock:
            if self._in_use(transfer_id):
                return False
            self._busy.add(transfer_id)
        try:
            return self._discard_one(root, transfer_id, own_device_id)
        except (OSError, StorageError, ValueError) as e:
            log.debug("lượt %s: không xóa được thư mục tạm (%s)", transfer_id, type(e).__name__)
            return False
        finally:
            self._release(transfer_id)
    finally:
        root.close()


def _remove_part(self: ReceiveDir, temp: TransferTemp, part: PartFile) -> None:
    """Xóa `.part` của mình nếu nó còn là file thường cùng danh tính lúc tạo. Không raise OSError."""
    try:
        ref = temp._ref()
        st = ref.lstat(part._name)
        if _has_reparse_point(st):
            return
        if not stat.S_ISREG(st.st_mode) or not _same_identity(part._identity, st):
            return
        ref.unlink(part._name)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        log.debug("%s: không xóa được .part (%s)", part._label(), type(e).__name__)


def _remove_layout(ref: _DirRef, *, keep_record: bool, include_part: bool) -> None:
    """Xóa file thường khớp bố cục trong `ref` (`.part` chỉ khi `include_part`). Không raise OSError."""
    try:
        names = ref.listdir()
    except OSError as e:
        log.debug("không liệt kê được thư mục tạm (%s)", type(e).__name__)
        return
    for entry in names:
        if _LAYOUT_RE.fullmatch(entry) is None:
            continue
        if entry.endswith(".part") and not include_part:
            continue
        if keep_record and entry == TRANSFER_RECORD_NAME:
            continue
        try:
            if not _is_plain_file(ref.lstat(entry)):
                continue
            ref.unlink(entry)
        except FileNotFoundError:
            pass
        except OSError as e:
            log.debug("không xóa được file trong thư mục tạm (%s)", type(e).__name__)


def _remove_temp_dir(self: ReceiveDir, temp: TransferTemp) -> bool:
    """`rmdir <transfer_id>` (không đệ quy); trả True khi thư mục không còn. Không raise OSError."""
    try:
        if sys.platform == "win32":
            path = str(temp._path)
            st = os.lstat(path)
            if _is_link(st) or not (st.st_ino == 0 or _same_identity(temp._dir_identity, st)):
                return False
            _retry_on_permission(lambda: os.rmdir(path))
            return True
        temp_root_fd = self._open_temp_root(create=False)
        if temp_root_fd is None:
            return True
        try:
            _retry_on_permission(lambda: os.rmdir(temp.transfer_id, dir_fd=temp_root_fd))
        finally:
            os.close(temp_root_fd)
        return True
    except FileNotFoundError:
        return True
    except (OSError, StorageError, ValueError) as e:
        # Thư mục còn file lạ (không rỗng), liên kết, hay lỗi khác: để nguyên.
        log.debug("lượt %s: không xóa được thư mục tạm (%s)", temp.transfer_id, type(e).__name__)
        return False


def _temp_dir_gone(self: ReceiveDir, temp: TransferTemp) -> bool:
    """`<transfer_id>` đã không còn. Không raise OSError; không xác định được → False."""
    try:
        if sys.platform == "win32":
            os.lstat(temp._path)
            return False
        temp_root_fd = self._open_temp_root(create=False)
        if temp_root_fd is None:
            return True
        try:
            os.lstat(temp.transfer_id, dir_fd=temp_root_fd)
        finally:
            os.close(temp_root_fd)
        return False
    except FileNotFoundError:
        return True
    except (OSError, StorageError) as e:
        log.debug("lượt %s: không kiểm được thư mục tạm (%s)", temp.transfer_id, type(e).__name__)
        return False


def _cleanup_one(
    self: ReceiveDir, root: _TempRoot, transfer_id: str, wall_now: float, own: str, retention: float
) -> bool:
    """Dọn một thư mục lượt nếu đã quá ngưỡng; True khi đã xóa hết nó."""
    sub = root.open_dir(transfer_id)
    if sub is None:
        return False
    try:
        scan = self._inspect(sub, transfer_id, own, None, wall_now)
        record = scan.record
        if record is not None and record.receiver == own:
            if record.done_at is not None:
                threshold = float(core_transfer.REMEMBER_TTL)
            else:
                threshold = float(core_transfer.RECONNECT_GRACE)
        else:
            threshold = retention
        last = scan.last_activity
        if last is None or last > wall_now or wall_now - last < threshold:
            return False
        self._remove_layout(sub.ref, keep_record=False, include_part=True)
    finally:
        sub.close()  # Windows: đóng handle canh của `<transfer_id>` trước `rmdir`
    return root.rmdir(transfer_id)


def _discard_one(self: ReceiveDir, root: _TempRoot, transfer_id: str, own: str) -> bool:
    """`discard_temp` cho một thư mục đã giữ trong `_busy`; True khi đã xóa hết nó."""
    sub = root.open_dir(transfer_id)
    if sub is None:
        return False
    try:
        record, broken = self._read_record(sub.ref, transfer_id)
        if broken or record is None or record.receiver != own or record.done_at is not None:
            return False
        self._remove_layout(sub.ref, keep_record=False, include_part=True)
    finally:
        sub.close()  # Windows: đóng handle canh của `<transfer_id>` trước `rmdir`
    return root.rmdir(transfer_id)


def _read_record(self: ReceiveDir, ref: _DirRef, transfer_id: str) -> tuple[TransferRecord | None, bool]:
    """Đọc `transfer.json`; trả (bản ghi, hỏng). Không có → (None, False). Không raise OSError."""
    try:
        st = ref.lstat(TRANSFER_RECORD_NAME)
    except FileNotFoundError:
        return None, False
    except OSError:
        return None, True
    if not _is_plain_file(st):
        return None, True
    try:
        fd = ref.open(TRANSFER_RECORD_NAME, _READ_FLAGS)
    except OSError:
        return None, True
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode) or not _same_identity(_identity(st), fst):
            return None, True
        data = _read_limited(fd, MAX_TRANSFER_RECORD + 1)
    except OSError:
        return None, True
    finally:
        _close_quietly(fd)
    if len(data) > MAX_TRANSFER_RECORD:
        return None, True
    try:
        record = decode_transfer_record(data, dir_name=transfer_id)
    except StateError:
        return None, True
    if record.done_at is None:
        logged = _read_verified_log(ref, len(record.offer.files))
        if logged > record.verified:
            record = TransferRecord(
                receiver=record.receiver,
                sender=record.sender,
                offer=record.offer,
                verified=logged,
                done_at=None,
                subfolder=record.subfolder,
                selected_indices=record.selected_indices,
            )
    return record, False


def _read_verified_log(ref: _DirRef, total_files: int) -> int:
    """Đọc `verified.log` (các mốc 4-byte uint32 big-endian), bỏ phần cụt cuối file; lỗi → 0."""
    try:
        st = ref.lstat(VERIFIED_LOG_NAME)
    except OSError:
        return 0
    if not _is_plain_file(st) or st.st_size < 4 or st.st_size > MAX_VERIFIED_LOG_BYTES:
        return 0
    try:
        fd = ref.open(VERIFIED_LOG_NAME, _READ_FLAGS)
    except OSError:
        return 0
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode) or not _same_identity(_identity(st), fst):
            return 0
        raw = _read_limited(fd, MAX_VERIFIED_LOG_BYTES)
    except OSError:
        return 0
    finally:
        _close_quietly(fd)
    usable = len(raw) - (len(raw) % 4)
    if usable <= 0:
        return 0
    best = 0
    max_valid = max(0, total_files - 1)
    for off in range(0, usable, 4):
        val = struct.unpack_from(">I", raw, off)[0]
        if best < val <= max_valid:
            best = val
    return best


def _inspect(
    self: ReceiveDir,
    sub: _TempDir,
    transfer_id: str,
    own: str,
    trusted: Collection[str] | None,
    wall_now: float,
) -> TempScan:
    """Xếp loại một thư mục lượt và tính hoạt động cuối (`trusted` None: không xét máy gửi)."""
    record, broken = self._read_record(sub.ref, transfer_id)
    if broken:
        kind = TempKind.BROKEN
    elif record is None:
        kind = TempKind.ORPHAN
    elif record.receiver != own:
        kind = TempKind.OTHER_NODE
    elif trusted is not None and record.sender not in trusted:
        kind = TempKind.ORPHAN
    elif record.done_at is not None:
        kind = TempKind.DONE
    else:
        kind = TempKind.RUNNING
    running = record if record is not None and record.receiver == own and record.done_at is None else None
    return TempScan(transfer_id, kind, record, self._last_activity(sub, running, wall_now))


def _last_activity(sub: _TempDir, running: TransferRecord | None, wall_now: float) -> float | None:
    """mtime lớn nhất của file thường khớp bố cục (lượt đang chạy: chỉ `transfer.json`, `.state`
    và `.part` của file hiện tại); không có file nào → mtime thư mục. Bỏ mtime ở tương lai của
    `.part` và `.tmp` (mtime của `.part` có thể là `mtime` từ `offer`). Lỗi → None.
    """
    allowed: set[str] | None = None
    if running is not None:
        current = running.verified
        allowed = {TRANSFER_RECORD_NAME, VERIFIED_LOG_NAME, f"{current}.state", f"{current}.part"}
    best: float | None = None
    try:
        for entry in sub.ref.listdir():
            if _LAYOUT_RE.fullmatch(entry) is None or (allowed is not None and entry not in allowed):
                continue
            try:
                st = sub.ref.lstat(entry)
            except FileNotFoundError:
                continue
            if not _is_plain_file(st):
                continue
            mtime = st.st_mtime
            if mtime > wall_now and entry.endswith((".part", ".tmp")):
                continue
            best = mtime if best is None else max(best, mtime)
        if best is None:
            best = sub.dir_mtime()
    except OSError as e:
        log.debug("không đọc được hoạt động cuối của thư mục tạm (%s)", type(e).__name__)
        return None
    return best


def _open_existing_temp(self: ReceiveDir, scan: TempScan) -> TransferTemp:
    """Mở thư mục lượt có sẵn (không theo liên kết; Windows: handle canh); lỗi → `NotResumableError`."""
    transfer_id = scan.transfer_id
    assert scan.record is not None
    if sys.platform == "win32":
        try:
            root_path = self._windows_temp_root(create=False)
            if root_path is None:
                raise _refused(transfer_id)
            root_guard = _guard(root_path)
        except NotResumableError:
            raise
        except (OSError, StorageError) as e:
            raise _refused(transfer_id) from e
        try:
            path = str(self._temp_path(transfer_id))
            st = os.lstat(path)
            if _is_link(st) or not stat.S_ISDIR(st.st_mode):
                raise _refused(transfer_id)
            dir_guard = _guard(path)
            try:
                dir_identity = _identity(os.fstat(dir_guard))
            except BaseException:
                _close_quietly(dir_guard)
                raise
        except NotResumableError:
            _close_quietly(root_guard)
            raise
        except (OSError, StorageError) as e:
            _close_quietly(root_guard)
            raise _refused(transfer_id) from e
        except BaseException:
            _close_quietly(root_guard)
            raise
        return TransferTemp(
            _PRIVATE,
            self,
            transfer_id,
            Path(path),
            None,
            scan.record,
            guards=(root_guard, dir_guard),
            dir_identity=dir_identity,
        )
    try:
        temp_root_fd = self._open_temp_root(create=False)
    except (OSError, StorageError) as e:
        raise _refused(transfer_id) from e
    if temp_root_fd is None:
        raise _refused(transfer_id)
    try:
        fd = os.open(transfer_id, _DIR_NOFOLLOW_FLAGS, dir_fd=temp_root_fd)
    except OSError as e:
        raise _refused(transfer_id) from e
    finally:
        os.close(temp_root_fd)
    try:
        if not self._owner_ok(os.fstat(fd)):
            raise _refused(transfer_id)
    except BaseException:
        os.close(fd)
        raise
    return TransferTemp(_PRIVATE, self, transfer_id, self._temp_path(transfer_id), fd, scan.record)


def _open_for_resume(self: ReceiveDir, scan: TempScan, stop: threading.Event | None) -> ResumeHandle:
    temp = self._open_existing_temp(scan)
    try:
        handle = self._resume_in(temp, scan, stop)
    except BaseException:
        temp._close_quietly()
        raise
    with self._lock:
        closed = self._closed
        if not closed:
            self._temps.add(temp)
    if closed:
        temp._close_quietly()
        raise ValueError("ReceiveDir đã đóng")
    return handle


def _resume_in(
    self: ReceiveDir, temp: TransferTemp, scan: TempScan, stop: threading.Event | None
) -> ResumeHandle:
    transfer_id = temp.transfer_id
    label = f"lượt {transfer_id}"
    ref = temp._ref()
    # ---- Pha 1: chỉ đọc ----
    record, broken = self._read_record(ref, transfer_id)
    if broken or record is None or record != scan.record or record.done_at is not None:
        raise _refused(transfer_id)
    files = record.offer.files
    if record.selected_indices is not None:
        index = next((i for i in record.selected_indices if i >= record.verified), len(files))
    else:
        index = record.verified
    if index >= len(files):
        raise _refused(transfer_id)
    size = files[index].size
    n = block_count(size)
    state_name, part_name = f"{index}.state", f"{index}.part"
    _check_stop(stop, label)
    state_st = self._lstat_member(ref, state_name, transfer_id)
    part_st = self._lstat_member(ref, part_name, transfer_id)
    replay = None
    state_identity: tuple[int, int] | None = None
    state_size = 0
    if state_st is not None:
        loaded = self._replay_state(ref, state_name, state_st, transfer_id, index, size, n, stop)
        if loaded is not None:
            replay, state_identity, state_size = loaded
    part_exists = part_st is not None
    part_size = part_st.st_size if part_st is not None else 0
    part_blocks = n if part_exists and part_size >= size else part_size // BLOCK_SIZE
    state_target = replay.target if replay is not None else None
    rel_path = files[index].rel_path
    if record.subfolder:
        rel_path = f"{record.subfolder}/{rel_path}" if rel_path else f"{record.subfolder}/{files[index].name}"
    target_prefix = ""
    if rel_path:
        clean_rel = sanitize_rel_path(rel_path)
        if "/" in clean_rel:
            target_prefix = clean_rel.rsplit("/", 1)[0] + "/"
    full_target = (target_prefix + state_target) if state_target is not None else None
    reserved = replay.reserved if replay is not None else False
    target_size: int | None = None
    target_identity: tuple[int, int] | None = None
    if full_target is not None:
        try:
            st = self._lstat_in_root(full_target)
        except FileNotFoundError:
            pass
        except (OSError, StorageError) as e:
            raise _refused(transfer_id) from e
        else:
            if _is_plain_file(st):
                target_size, target_identity = st.st_size, _identity(st)
    recovery = recover_target(
        target=full_target, reserved=reserved, target_size=target_size, part_exists=part_exists, size=size
    )
    bits = replay.bits if replay is not None else Bitfield(n)
    leaves = replay.leaves if replay is not None else bytearray(DIGEST_SIZE * n)
    if recovery is TargetRecovery.VERIFY_TARGET and not bits.all_set():
        recovery = TargetRecovery.RESTART
    _check_stop(stop, label)
    # ---- Pha 2: sửa đĩa ----
    temp._check_dir()
    self._remove_stale(ref, index)
    try:
        vst = ref.lstat(VERIFIED_LOG_NAME)
    except FileNotFoundError:
        vst = None
    except OSError:
        vst = None
    if vst is not None and _is_plain_file(vst):
        temp._record_identity = _write_atomic_in(temp, TRANSFER_RECORD_NAME, [encode_transfer_record(record)])
        temp._record = record
        with contextlib.suppress(OSError):
            ref.unlink(VERIFIED_LOG_NAME)
    keep_part = part_exists and recovery in (TargetRecovery.NEW_NAME, TargetRecovery.REUSE_PLACEHOLDER)
    restart = recovery is not TargetRecovery.VERIFY_TARGET and not keep_part
    if restart:
        bits, leaves, part_blocks = Bitfield(n), bytearray(DIGEST_SIZE * n), 0
    cleared = _clear_bits_from(bits, leaves, part_blocks) if keep_part else []
    if recovery is TargetRecovery.VERIFY_TARGET:
        part_blocks = n
    mode = ResumeMode.NORMAL
    if recovery in (TargetRecovery.REUSE_PLACEHOLDER, TargetRecovery.RESTART_REUSE):
        mode = ResumeMode.REUSE_PLACEHOLDER
    elif recovery is TargetRecovery.VERIFY_TARGET:
        mode = ResumeMode.VERIFY_TARGET
    part_fd: int | None = None
    part_identity: tuple[int, int] | None = None
    end = 0
    log_: ResumeLog | None = None
    try:
        if keep_part:
            assert part_st is not None
            part_fd = ref.open(part_name, _PART_REOPEN_FLAGS)
            fst = os.fstat(part_fd)
            if not stat.S_ISREG(fst.st_mode) or not _same_identity(_identity(part_st), fst):
                raise NotResumableError(f"{label}: .part đã bị thay")
            part_identity, end = _identity(fst), fst.st_size
        if replay is None or restart:
            # Header (kèm `TARGET` + `RESERVED` khi `RESTART_REUSE`) bền trước, `.part` mới tạo
            # sau: sập ở giữa thì lần sau vẫn thiếu `.part` và rơi lại đúng dòng này của bảng,
            # không bao giờ thành “còn `.part`” cạnh `TARGET` + `RESERVED` cũ.
            reuse = state_target if recovery is TargetRecovery.RESTART_REUSE else None
            log_ = ResumeLog._create(temp, index, size, n, target=reuse)
        else:
            log_ = ResumeLog._reopen(
                temp,
                index,
                size,
                n,
                state_identity,
                good_end=replay.good_end,
                truncate=state_size > replay.good_end,
                name_records=replay.name_records,
                marked=bits.count(),
                target=state_target,
                reserved=state_target if reserved else None,
            )
            # `NEW_NAME` mà còn `RESERVED`: file mang tên đích không còn là file giữ chỗ của
            # mình, nên quên `RESERVED` bền ngay (bản gọn không có nó) trước khi trả handle; không
            # thì sau một lần sập nữa, file đó bị ai cắt về 0 byte sẽ bị coi là file giữ chỗ.
            forget = recovery is TargetRecovery.NEW_NAME and reserved
            pending_reserved = state_target if reserved and not forget else None
            if (
                forget
                or log_.name_records >= MAX_NAME_RECORDS - 2
                or needs_compaction(
                    log_.length, compact_length_for(bits.count(), state_target, pending_reserved)
                )
            ):
                log_._write_compact(bits, leaves, state_target, pending_reserved)
            elif cleared:
                for start in range(0, len(cleared), MAX_RECORD_BLOCKS):
                    log_.append(encode_clear(cleared[start : start + MAX_RECORD_BLOCKS]))
                log_.sync()
        if restart:
            part_fd = ref.open(part_name, _PART_FLAGS)
            part_identity = _identity(os.fstat(part_fd))
    except BaseException:
        if log_ is not None:
            log_._close_quietly()
        if part_fd is not None:
            _close_quietly(part_fd)
        raise
    part = PartFile(
        _PRIVATE,
        temp,
        index,
        size,
        n,
        part_fd,
        part_identity,
        log_,
        mode=mode,
        end=end,
        own_part=part_fd is not None,
        target_name=full_target if mode is not ResumeMode.NORMAL else None,
        target_identity=target_identity if mode is not ResumeMode.NORMAL else None,
    )
    temp._parts[index] = part
    last = scan.last_activity if scan.last_activity is not None else time.time()
    return ResumeHandle(temp, record, index, part, bits, leaves, part_blocks, mode, last)


def _lstat_member(ref: _DirRef, name: str, transfer_id: str) -> os.stat_result | None:
    """`lstat` `name` trong thư mục lượt: không có → None; liên kết, không phải file thường → từ chối."""
    try:
        st = ref.lstat(name)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise _refused(transfer_id) from e
    if not _is_plain_file(st):
        raise _refused(transfer_id)
    return st


def _replay_state(
    ref: _DirRef,
    name: str,
    st: os.stat_result,
    transfer_id: str,
    index: int,
    size: int,
    n: int,
    stop: threading.Event | None,
) -> tuple[ReplayResult, tuple[int, int] | None, int] | None:
    """Đọc lại `.state` theo đoạn trong trần; hỏng từ header hay header không khớp → None."""
    import teleport.app.storage as _storage

    try:
        fd = ref.open(name, _READ_FLAGS)
    except OSError as e:
        raise _refused(transfer_id) from e
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode) or not _same_identity(_identity(st), fst):
            raise _refused(transfer_id)
        replay = StateReplay(n, max_length=max_state_length(n))
        head = bytearray()
        try:
            while True:
                _check_stop(stop, f"lượt {transfer_id}, file {index}")
                chunk = os.read(fd, max(1, _storage.STATE_READ_CHUNK))
                if not chunk:
                    break
                if len(head) < HEADER_SIZE:
                    head += chunk[: HEADER_SIZE - len(head)]
                if not replay.feed(chunk):
                    break
            result = replay.finish()
        except StateError:
            return None
        if not check_header(
            head, transfer_id=transfer_id, file_index=index, size=size, block_size=BLOCK_SIZE
        ):
            return None
        return result, _identity(fst), fst.st_size
    except OSError as e:
        raise _refused(transfer_id) from e
    finally:
        _close_quietly(fd)


def _remove_stale(ref: _DirRef, index: int) -> None:
    """Pha 2: xóa `.tmp` bố cục, `<j>.state` khác `index`, và `<j>.part` (j > `index`) sót lại từ pipeline."""
    try:
        names = ref.listdir()
    except OSError as e:
        log.debug("không liệt kê được thư mục tạm (%s)", type(e).__name__)
        return
    for entry in names:
        stale = _LAYOUT_TMP_RE.fullmatch(entry) is not None
        match = _STATE_NAME_RE.fullmatch(entry)
        if match is not None and int(match.group(1)) != index:
            stale = True
        pmatch = _PART_NAME_RE.fullmatch(entry)
        if pmatch is not None and int(pmatch.group(1)) > index:
            stale = True
        if not stale:
            continue
        try:
            if _is_plain_file(ref.lstat(entry)):
                ref.unlink(entry)
        except FileNotFoundError:
            pass
        except OSError as e:
            log.debug("không xóa được file sót trong thư mục tạm (%s)", type(e).__name__)
