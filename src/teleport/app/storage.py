"""Lưu file nhận an toàn: thư mục tạm `.teleport`, `.part`, `.state`, `transfer.json`, đổi tên không ghi đè.

Bố cục và các luật ở docs/architecture.md mục 4 (“Thư mục nhận”, `transfer.json`, `.state`, “Kết
thúc một file”, “Phục hồi tên đích”), luật đổi tên ở docs/protocol.md mục 4.4:

    <thư mục nhận>/.teleport/<transfer_id>/transfer.json
    <thư mục nhận>/.teleport/<transfer_id>/<file_index>.part
    <thư mục nhận>/.teleport/<transfer_id>/<file_index>.state

Chỉ các tên khớp `_LAYOUT_RE` (kể cả file tạm `*.<16 hex>.tmp` của `_write_atomic_in`) là của
Teleport; mọi thao tác xóa theo tên chỉ xóa file thường khớp regex này, không đệ quy, không theo
liên kết.

- `ReceiveDir.open(root)` mở thư mục nhận (tạo nếu chưa có). Thư mục nhận được phép là symlink
  hay junction; luật cấm liên kết chỉ áp trong cây `.teleport`. `.teleport` (`0o700` trên
  Linux/macOS; Windows: ẩn khi vừa tạo, ACL kế thừa từ thư mục nhận) được tạo ở lần
  `create_temp` đầu tiên và không bao giờ bị xóa ở đây.
- `create_temp(transfer_id, record)` tạo `<transfer_id>` và ghi `transfer.json` bền trước khi trả
  về. Thư mục nhận bị xóa sau `open` thì tạo lại trước (chỉ thư mục đó, không tạo thư mục cha:
  `ReceiveDirMissingError`). Thư mục có sẵn mà rỗng (hay chỉ có `.tmp` của bố cục) được dùng lại; còn lại →
  `TempExistsError`, không đụng nội dung cũ. `TransferTemp.create_part` tạo `<i>.part` bằng
  `O_EXCL` và header `<i>.state`.
- `PartFile.write_at` ghi một khối đúng vị trí và không bao giờ tạo lỗ sau cuối phần đã ghi
  (`WriteGapError`); `commit` làm bền `.part` rồi nối `MARK` vào `.state` và làm bền nó (`sync`
  dùng `F_FULLFSYNC` trên macOS); `clear` nối `CLEAR`/`CLEAR_ALL`; `reread` trả hash SHA-256 của
  từng khối đọc lại từ đĩa bằng một bộ đệm 1 khối (mvp N3) và cắt `.part` thừa.
- `ResumeLog` (`PartFile.log`): nhật ký `.state` chỉ ghi thêm; tự gộp khi dài quá (dựa trên cận
  trên độ dài bản gọn, nên không bao giờ vượt `max_state_length`), gộp trước khi nối
  `TARGET`/`RESERVED` khi số bản ghi tên gần trần.
- `finalize` theo đúng 8 bước của “Kết thúc một file”: `TARGET`, giữ chỗ bằng `O_CREAT | O_EXCL`,
  `fsync` thư mục, `RESERVED`, đổi tên đè lên chính file giữ chỗ, `fsync` thư mục, `transfer.json`
  với `verified` mới, xóa `.state`. Chọn tên so trùng NFC + casefold trên mọi OS, cắt tên cho vừa
  giới hạn đường dẫn, tên dự phòng ASCII khi hệ file từ chối tên. Không bao giờ ghi đè hay xóa
  file không phải của mình.
- `scan_temps` xếp loại các thư mục lượt; `open_for_resume` mở lại một lượt đang chạy (pha 1 chỉ
  đọc, pha 2 sửa đĩa theo bảng “Phục hồi tên đích”, không băm file lúc khởi động).
- `remove_temp` xóa các `.part` do lượt tạo (cùng danh tính), các file khác của bố cục, rồi
  `<transfer_id>` khi đã rỗng; không bao giờ ném `OSError`. `close_temp` chỉ đóng handle.
  `cleanup` dọn thư mục lượt cũ theo ba ngưỡng; `discard_temp` xóa ngay một lượt nhận dở của
  máy này (không xét ngưỡng).
- `volume_info` nhận ra hệ file FAT (trần kích thước file ở protocol mục 3.3) và dung lượng trống.

Toàn bộ API là đồng bộ (chặn), gọi từ thread; executor và hạn cho mỗi lần ghi hay `fsync` do
`app/transfers.py` quyết. `ReceiveDir` an toàn khi nhiều thread gọi song song cho các lượt khác
nhau (một `transfer_id` chỉ được một lời gọi `create_temp`, `open_for_resume`, `cleanup` hay
`discard_temp` giữ tại một thời điểm: tập `_busy`); một `TransferTemp` và các `PartFile` của nó chỉ
được một thread dùng tại một thời điểm. `remove_temp`, `close_temp` và `close` đòi không thread
nào đang dùng các `PartFile` mà chúng đóng (đóng fd giữa lúc thread khác ghi có thể làm thread đó
ghi vào một fd khác vừa được cấp lại cùng số).

Lỗi: dùng sai API → `ValueError` (riêng `name` không phải chuỗi → `TypeError`); lỗi I/O thật
→ `OSError` nguyên trạng; các tình huống riêng → lớp con của `StorageError` (không lớp nào là
con của `OSError`). Module không có câu chữ cho người dùng, và log không bao giờ chứa tên file
nhận được hay nội dung file (mvp N9): chỉ `transfer_id`, `file_index`, loại lỗi và `errno`.

Nhánh POSIX (`sys.platform != "win32"`) làm mọi thao tác trong thư mục nhận qua `dir_fd` và
`O_NOFOLLOW`; nhánh Windows dùng đường dẫn đầy đủ và `MoveFileExW`, và giữ “handle canh” (`_hold_dir`:
`FILE_FLAG_OPEN_REPARSE_POINT`, không `FILE_SHARE_DELETE`) tới `.teleport` và `<transfer_id>` suốt
đời một `TransferTemp`, nên không ai đổi tên, xóa hay thay hai thư mục đó bằng junction được. Không
có đường lùi từ POSIX sang nhánh đường dẫn: `os.replace` không có trong `os.supports_dir_fd` dù
vẫn nhận `src_dir_fd`/`dst_dir_fd`.

Bẫy:
- Windows: thiếu `O_BINARY` thì CRT đổi `\n` thành `\r\n`. Không xóa hay đổi tên được file
  đang mở, nên mọi handle đóng trước khi đổi tên (cả fd nối thêm của `ResumeLog` trước khi gộp);
  antivirus giữ file → thử lại khi gặp `PermissionError`. `O_EXCL` lên tên là thư mục hay file
  đang chờ xóa có thể báo `PermissionError` thay vì `FileExistsError`. Đặt `mtime` khi handle ghi
  còn mở có thể bị NTFS đặt lại lúc đóng, nên đặt sau khi đóng. `os.mkdir(path, 0o700)` gắn DACL
  được bảo vệ mà file nhận xong mang theo khi đổi tên, nên cây `.teleport` tạo không truyền mode
  (`_TEMP_DIR_MODE`). Đường dẫn file cuối luôn ≤ `WINDOWS_MAX_PATH`, không dùng `\\?\\`, kể cả
  khi máy đã bật long path. Reparse point không phải name-surrogate (OneDrive Files On-Demand)
  không bị coi là liên kết. Handle canh của `<transfer_id>` phải đóng trước `rmdir` của chính nó.
- `st_ino` = 0 (FAT, ổ mạng): không có danh tính, chỉ so loại file và kích thước. Cờ `renamed`
  của `finalize`, cùng bước kiểm `.part` đã rời thư mục tạm hay chưa, chặn việc xóa nhầm file
  0 byte vừa nhận.
- Ghi xa sau cuối file trên NTFS hay FAT/exFAT bắt hệ điều hành ghi số 0 cho cả khoảng trống, lâu
  và không hủy được: `write_at` từ chối trước mọi I/O (`WriteGapError`).
- `MAX_PATH` / `PC_PATH_MAX` chỉ đo lúc `open`. Mỗi `finalize` liệt kê lại cả thư mục nhận.
- `_LAYOUT_RE` luôn dùng `fullmatch` (`$` của `re.match` khớp cả trước `\n` cuối).
- Không dùng `os.readinto` (chỉ có từ Python 3.14).

Giới hạn đã biết:
- Windows không có `dir_fd`: giữa bước kiểm `.teleport` và lúc lấy được handle canh, một tiến
  trình có quyền ghi vào thư mục nhận vẫn đua được (handle canh tự kiểm lại, nên chỉ làm lượt
  lỗi). File của nạn nhân vẫn không bao giờ bị xóa, ghi đè hay sửa (tạo bằng `O_EXCL`, xóa thì so
  danh tính trước), và `.part` được kiểm lại danh tính trước khi đổi tên. Không lấy được handle
  canh thì mọi thao tác xóa, cắt hay thay file theo tên trong thư mục đó không chạy (A1).
- POSIX: `ReceiveDir` giữ fd của thư mục nhận tới `close()`, nên chưa tháo được ổ USB khi
  `ReceiveDir` còn mở.
- POSIX: chủ hợp lệ của cây `.teleport` là euid hoặc chủ thư mục nhận; `chmod` lỗi trên hệ file
  không hỗ trợ (vfat, exfat, ntfs-3g, cifs mount theo uid cố định) thì bỏ qua. Chạy bằng root
  trên NFS có `root_squash` vẫn có thể bị từ chối.
- Dùng lại thư mục chỉ có `.tmp` (H2) có thể đua với node khác dùng chung thư mục nhận; mtime
  trên FAT chỉ chính xác tới 2 s; mtime ở tương lai thì `cleanup` không dọn.
- `MAX_NAME_CANDIDATES` chỉ là trần an toàn nội bộ chặn vòng lặp vô hạn khi chọn tên, không phải
  số của sản phẩm.

Seam cho test (biến cấp module, đọc lúc dùng): `REPLACE_ATTEMPTS`, `REPLACE_DELAY`,
`STATE_READ_CHUNK`, `_fs_type_of`, `_MOUNTINFO_PATH`, `_parse_mountinfo`, `_path_limits`,
`_after_target`, `_after_reserve`, `_after_reserved`, `_after_replace`, `_after_record`,
`_before_atomic_replace`, `_move_file_ex` và `_hold_dir` (chỉ Windows), `_full_fsync`,
`_fsync_dir`, `_preallocate_extent`, `_utc_now`. Thư viện chuẩn luôn được gọi qua module (`os.open`,
`os.replace`, `shutil.disk_usage`, `time.sleep`…). `core.transfer.RECONNECT_GRACE` / `REMEMBER_TTL`
đọc lúc dùng.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import shutil as shutil
import stat
import sys
import threading
from pathlib import Path

from teleport.app import (
    storage_finalize as _finalize,
)
from teleport.app import (
    storage_recovery as _recovery,
)
from teleport.app.storage_fs import (
    _after_record as _after_record,
)
from teleport.app.storage_fs import (
    _after_replace as _after_replace,
)
from teleport.app.storage_fs import (
    _after_reserve as _after_reserve,
)
from teleport.app.storage_fs import (
    _after_reserved as _after_reserved,
)
from teleport.app.storage_fs import (
    _after_target as _after_target,
)
from teleport.app.storage_fs import (
    _before_atomic_replace as _before_atomic_replace,
)
from teleport.app.storage_fs import (
    _check_key as _check_key,
)
from teleport.app.storage_fs import (
    _check_root_length as _check_root_length,
)
from teleport.app.storage_fs import (
    _check_stop as _check_stop,
)
from teleport.app.storage_fs import (
    _clear_bits_from as _clear_bits_from,
)
from teleport.app.storage_fs import (
    _close_quietly as _close_quietly,
)
from teleport.app.storage_fs import (
    _DirRef as _DirRef,
)
from teleport.app.storage_fs import (
    _errno_name as _errno_name,
)
from teleport.app.storage_fs import (
    _fchmod_tolerant as _fchmod_tolerant,
)
from teleport.app.storage_fs import (
    _fs_type_of as _fs_type_of,
)
from teleport.app.storage_fs import (
    _fsync_dir as _fsync_dir,
)
from teleport.app.storage_fs import (
    _full_fsync as _full_fsync,
)
from teleport.app.storage_fs import (
    _guard as _guard,
)
from teleport.app.storage_fs import (
    _has_reparse_point as _has_reparse_point,
)
from teleport.app.storage_fs import (
    _hash_blocks as _hash_blocks,
)
from teleport.app.storage_fs import (
    _identity as _identity,
)
from teleport.app.storage_fs import (
    _is_link as _is_link,
)
from teleport.app.storage_fs import (
    _is_plain_file as _is_plain_file,
)
from teleport.app.storage_fs import (
    _is_transfer_id as _is_transfer_id,
)
from teleport.app.storage_fs import (
    _open_dir_nofollow as _open_dir_nofollow,
)
from teleport.app.storage_fs import (
    _parse_mountinfo as _parse_mountinfo,
)
from teleport.app.storage_fs import (
    _path_limits as _path_limits,
)
from teleport.app.storage_fs import (
    _preallocate_extent as _preallocate_extent,
)
from teleport.app.storage_fs import (
    _raise_if_unsafe_open as _raise_if_unsafe_open,
)
from teleport.app.storage_fs import (
    _read_exact_at as _read_exact_at,
)
from teleport.app.storage_fs import (
    _read_limited as _read_limited,
)
from teleport.app.storage_fs import (
    _refused as _refused,
)
from teleport.app.storage_fs import (
    _retry_on_permission as _retry_on_permission,
)
from teleport.app.storage_fs import (
    _same_identity as _same_identity,
)
from teleport.app.storage_fs import (
    _set_mtime as _set_mtime,
)
from teleport.app.storage_fs import (
    _unescape_mount_field as _unescape_mount_field,
)
from teleport.app.storage_fs import (
    _units as _units,
)
from teleport.app.storage_fs import (
    _utc_now as _utc_now,
)
from teleport.app.storage_fs import (
    _write_all as _write_all,
)
from teleport.app.storage_fs import (
    _write_atomic_in as _write_atomic_in,
)
from teleport.app.storage_fs import (
    read_verified_file_block as read_verified_file_block,
)
from teleport.app.storage_fs import (
    volume_info as volume_info,
)
from teleport.app.storage_part import (
    PartFile as PartFile,
)
from teleport.app.storage_part import (
    TransferTemp as TransferTemp,
)
from teleport.app.storage_part import (
    _TempDir as _TempDir,
)
from teleport.app.storage_part import (
    _TempRoot as _TempRoot,
)
from teleport.app.storage_resume import ResumeLog as ResumeLog
from teleport.app.storage_types import (
    _APPEND_FLAGS as _APPEND_FLAGS,
)
from teleport.app.storage_types import (
    _ATOMIC_TMP_FLAGS as _ATOMIC_TMP_FLAGS,
)
from teleport.app.storage_types import (
    _CHMOD_IGNORED_ERRNOS as _CHMOD_IGNORED_ERRNOS,
)
from teleport.app.storage_types import (
    _DIR_FLAGS as _DIR_FLAGS,
)
from teleport.app.storage_types import (
    _DIR_NOFOLLOW_FLAGS as _DIR_NOFOLLOW_FLAGS,
)
from teleport.app.storage_types import (
    _FILE_MODE as _FILE_MODE,
)
from teleport.app.storage_types import (
    _FULLFSYNC_UNSUPPORTED_ERRNOS as _FULLFSYNC_UNSUPPORTED_ERRNOS,
)
from teleport.app.storage_types import (
    _LAYOUT_RE as _LAYOUT_RE,
)
from teleport.app.storage_types import (
    _LAYOUT_TMP_RE as _LAYOUT_TMP_RE,
)
from teleport.app.storage_types import (
    _MOUNT_ESCAPE_RE as _MOUNT_ESCAPE_RE,
)
from teleport.app.storage_types import (
    _MOUNTINFO_PATH as _MOUNTINFO_PATH,
)
from teleport.app.storage_types import (
    _NAME_REJECTED_ERRNOS as _NAME_REJECTED_ERRNOS,
)
from teleport.app.storage_types import (
    _O_BINARY as _O_BINARY,
)
from teleport.app.storage_types import (
    _O_CLOEXEC as _O_CLOEXEC,
)
from teleport.app.storage_types import (
    _O_DIRECTORY as _O_DIRECTORY,
)
from teleport.app.storage_types import (
    _O_NOFOLLOW as _O_NOFOLLOW,
)
from teleport.app.storage_types import (
    _O_NONBLOCK as _O_NONBLOCK,
)
from teleport.app.storage_types import (
    _PART_FLAGS as _PART_FLAGS,
)
from teleport.app.storage_types import (
    _PART_REOPEN_FLAGS as _PART_REOPEN_FLAGS,
)
from teleport.app.storage_types import (
    _PRIVATE as _PRIVATE,
)
from teleport.app.storage_types import (
    _READ_FLAGS as _READ_FLAGS,
)
from teleport.app.storage_types import (
    _REPARSE_TAG_NAME_SURROGATE as _REPARSE_TAG_NAME_SURROGATE,
)
from teleport.app.storage_types import (
    _RESERVE_FLAGS as _RESERVE_FLAGS,
)
from teleport.app.storage_types import (
    _STATE_FILE_MODE as _STATE_FILE_MODE,
)
from teleport.app.storage_types import (
    _STATE_NAME_RE as _STATE_NAME_RE,
)
from teleport.app.storage_types import (
    _TEMP_DIR_MODE as _TEMP_DIR_MODE,
)
from teleport.app.storage_types import (
    _UNSAFE_OPEN_ERRNOS as _UNSAFE_OPEN_ERRNOS,
)
from teleport.app.storage_types import (
    FAT_FS_TYPES as FAT_FS_TYPES,
)
from teleport.app.storage_types import (
    FAT_MAX_FILE_SIZE as FAT_MAX_FILE_SIZE,
)
from teleport.app.storage_types import (
    MAX_NAME_CANDIDATES as MAX_NAME_CANDIDATES,
)
from teleport.app.storage_types import (
    MOVEFILE_REPLACE_EXISTING as MOVEFILE_REPLACE_EXISTING,
)
from teleport.app.storage_types import (
    MOVEFILE_WRITE_THROUGH as MOVEFILE_WRITE_THROUGH,
)
from teleport.app.storage_types import (
    REPLACE_ATTEMPTS as REPLACE_ATTEMPTS,
)
from teleport.app.storage_types import (
    REPLACE_DELAY as REPLACE_DELAY,
)
from teleport.app.storage_types import (
    STATE_READ_CHUNK as STATE_READ_CHUNK,
)
from teleport.app.storage_types import (
    TEMP_PATH_RESERVE as TEMP_PATH_RESERVE,
)
from teleport.app.storage_types import (
    TEMP_RETENTION as TEMP_RETENTION,
)
from teleport.app.storage_types import (
    TRANSFER_RECORD_NAME as TRANSFER_RECORD_NAME,
)
from teleport.app.storage_types import (
    WINDOWS_MAX_PATH as WINDOWS_MAX_PATH,
)
from teleport.app.storage_types import (
    NameUnavailableError as NameUnavailableError,
)
from teleport.app.storage_types import (
    NotResumableError as NotResumableError,
)
from teleport.app.storage_types import (
    PathLimits as PathLimits,
)
from teleport.app.storage_types import (
    PathTooLongError as PathTooLongError,
)
from teleport.app.storage_types import (
    ReceiveDirMissingError as ReceiveDirMissingError,
)
from teleport.app.storage_types import (
    RereadStopped as RereadStopped,
)
from teleport.app.storage_types import (
    ResumeHandle as ResumeHandle,
)
from teleport.app.storage_types import (
    ResumeMode as ResumeMode,
)
from teleport.app.storage_types import (
    StorageError as StorageError,
)
from teleport.app.storage_types import (
    TempExistsError as TempExistsError,
)
from teleport.app.storage_types import (
    TempKind as TempKind,
)
from teleport.app.storage_types import (
    TempScan as TempScan,
)
from teleport.app.storage_types import (
    UnsafeReceiveDirError as UnsafeReceiveDirError,
)
from teleport.app.storage_types import (
    VolumeInfo as VolumeInfo,
)
from teleport.app.storage_types import (
    WriteGapError as WriteGapError,
)
from teleport.core.filenames import TEMP_DIR_NAME
from teleport.core.messages import validate_transfer_id
from teleport.core.resume_state import COMPACT_WINDOW_BLOCKS as COMPACT_WINDOW_BLOCKS
from teleport.core.resume_state import TransferRecord, encode_transfer_record
from teleport.core.resume_state import encode_target as encode_target

if sys.platform == "win32":
    from teleport.app.storage_fs import (
        _FILE_ATTRIBUTE_TAG_INFO_CLASS as _FILE_ATTRIBUTE_TAG_INFO_CLASS,
    )
    from teleport.app.storage_fs import (
        _FILE_FLAG_BACKUP_SEMANTICS as _FILE_FLAG_BACKUP_SEMANTICS,
    )
    from teleport.app.storage_fs import (
        _FILE_FLAG_OPEN_REPARSE_POINT as _FILE_FLAG_OPEN_REPARSE_POINT,
    )
    from teleport.app.storage_fs import (
        _FILE_LIST_DIRECTORY as _FILE_LIST_DIRECTORY,
    )
    from teleport.app.storage_fs import (
        _FILE_SHARE_READ as _FILE_SHARE_READ,
    )
    from teleport.app.storage_fs import (
        _FILE_SHARE_WRITE as _FILE_SHARE_WRITE,
    )
    from teleport.app.storage_fs import (
        _FS_NAME_CHARS as _FS_NAME_CHARS,
    )
    from teleport.app.storage_fs import (
        _INVALID_HANDLE_VALUE as _INVALID_HANDLE_VALUE,
    )
    from teleport.app.storage_fs import (
        _OPEN_EXISTING as _OPEN_EXISTING,
    )
    from teleport.app.storage_fs import (
        _CloseHandle as _CloseHandle,
    )
    from teleport.app.storage_fs import (
        _CreateFileW as _CreateFileW,
    )
    from teleport.app.storage_fs import (
        _FileAttributeTagInfo as _FileAttributeTagInfo,
    )
    from teleport.app.storage_fs import (
        _GetFileInformationByHandleEx as _GetFileInformationByHandleEx,
    )
    from teleport.app.storage_fs import (
        _GetVolumeInformationW as _GetVolumeInformationW,
    )
    from teleport.app.storage_fs import (
        _GetVolumePathNameW as _GetVolumePathNameW,
    )
    from teleport.app.storage_fs import (
        _hold_dir as _hold_dir,
    )
    from teleport.app.storage_fs import (
        _kernel32 as _kernel32,
    )
    from teleport.app.storage_fs import (
        _move_file_ex as _move_file_ex,
    )
    from teleport.app.storage_fs import (
        _MoveFileExW as _MoveFileExW,
    )
    from teleport.app.storage_fs import (
        _set_hidden as _set_hidden,
    )
    from teleport.app.storage_fs import (
        _SetFileAttributesW as _SetFileAttributesW,
    )
    from teleport.app.storage_fs import (
        _windows_fs_type as _windows_fs_type,
    )
elif sys.platform == "darwin":
    from teleport.app.storage_fs import (
        _darwin_fs_type as _darwin_fs_type,
    )
    from teleport.app.storage_fs import (
        _StatFs as _StatFs,
    )

log = logging.getLogger("teleport.app.storage")


class ReceiveDir:
    """Thư mục nhận đã mở. Chỉ tạo bằng `ReceiveDir.open`; dùng với `with` để đóng fd."""

    def __init__(self, key: object, root: str, limits: PathLimits, root_fd: int | None) -> None:
        _check_key(key)
        self._root = Path(root)
        self._root_str = str(self._root)
        self._limits = limits
        self._root_fd = root_fd  # POSIX: fd của thư mục nhận, giữ tới close()
        # POSIX: fd của thư mục nhận cũ (đã bị xóa) sau `_restore_root`; thread khác có thể còn dùng
        # nên chỉ đóng ở close().
        self._retired_root_fds: list[int] = []
        self._root_lock = threading.Lock()  # một `_restore_root` tại một thời điểm
        self._lock = threading.Lock()  # chỉ khóa sổ sách; I/O nằm ngoài khóa
        self._closed = False
        self._temps: set[TransferTemp] = set()  # temp còn mở, để close() đóng fd
        # `transfer_id` đang được `create_temp`, `open_for_resume` hay `cleanup` làm việc.
        self._busy: set[str] = set()

    @classmethod
    def open(cls, root: str | os.PathLike[str]) -> ReceiveDir:
        """Mở thư mục nhận `root` (tạo nếu chưa có, kể cả thư mục cha, quyền theo umask).

        `root` được phép là symlink hay junction. Không phải thư mục → NotADirectoryError; lỗi
        tạo → OSError. Quá dài so với giới hạn đường dẫn (phải chừa `TEMP_PATH_RESERVE`) →
        `PathTooLongError`. Không tạo `.teleport`; nếu đã có mà là liên kết, không phải thư mục
        hay sai chủ → `UnsafeReceiveDirError`.
        """
        try:
            root_str = os.fspath(root)
        except TypeError as e:
            raise ValueError("root phải là đường dẫn") from e
        if not isinstance(root_str, str):
            raise ValueError("root phải là đường dẫn dạng chuỗi")
        root_str = os.path.abspath(root_str)
        if not os.path.isdir(root_str):
            _check_root_length(root_str)  # kiểm trước khi tạo: không tạo thư mục không dùng được
            with contextlib.suppress(FileExistsError):  # có mà không phải thư mục: báo ngay dưới đây
                os.makedirs(root_str, exist_ok=True)
            if not os.path.isdir(root_str):
                raise NotADirectoryError(errno.ENOTDIR, "thư mục nhận không phải là thư mục", root_str)
        limits = _check_root_length(root_str)
        root_fd = None
        if sys.platform != "win32":
            root_fd = os.open(root_str, _DIR_FLAGS)
        receive_dir = cls(_PRIVATE, root_str, limits, root_fd)
        try:
            receive_dir._check_existing_temp_root()
        except BaseException:
            receive_dir.close()
            raise
        return receive_dir

    @property
    def root(self) -> Path:
        """Đường dẫn tuyệt đối (`os.path.abspath`) của thư mục nhận; không resolve symlink."""
        return self._root

    @property
    def limits(self) -> PathLimits:
        return self._limits

    @property
    def closed(self) -> bool:
        return self._closed

    def volume_info(self) -> VolumeInfo:
        """`volume_info` của thư mục nhận. Đã đóng → ValueError; lỗi đọc dung lượng → OSError."""
        import teleport.app.storage as _storage

        self._ensure_open()
        return _storage.volume_info(self._root)

    def create_temp(self, transfer_id: str, record: TransferRecord) -> TransferTemp:
        """Tạo `.teleport/<transfer_id>/` (`0o700`) và ghi `transfer.json` bền (architecture mục 4).

        Kiểm trước mọi I/O: `transfer_id` đúng 32 ký tự hex thường (kiểm lại ở đây vì nó thành tên
        thư mục; `teleport.core.messages.validate_transfer_id`, sai → `MessageError`, lớp con của
        ValueError); `record` là `TransferRecord` của đúng lượt này, `verified` = 0, chưa có
        `done_at` (sai → ValueError). Lượt đang được tạo, mở lại hay dọn trong `ReceiveDir` này,
        hay đã có temp mở cùng `transfer_id` → `TempExistsError`.

        Thư mục nhận đã mất sau `open` (người dùng xóa) → tạo lại trước (`_restore_root`); không
        tạo lại được → `ReceiveDirMissingError`.

        Thư mục đã có (H2): là thư mục thật, đúng chủ, rỗng hay chỉ có file thường khớp dạng
        `.tmp` của bố cục → xóa chúng rồi tạo lại; còn lại (có `.part`, `transfer.json`, file lạ,
        liên kết, `<transfer_id>` là file) → `TempExistsError`, không đụng gì. POSIX: `fsync`
        thư mục nhận khi vừa tạo `.teleport`, `fsync` `.teleport` sau khi tạo `<transfer_id>`;
        `transfer.json` ghi bằng `_write_atomic_in`, nên đã bền khi hàm trả về. Liên kết hay sai
        chủ ở `.teleport` → `UnsafeReceiveDirError`; lỗi đĩa → OSError (đã dọn đúng những gì
        hàm này tạo).
        """
        self._ensure_open()
        validate_transfer_id(transfer_id)
        if not isinstance(record, TransferRecord):
            raise ValueError("record phải là TransferRecord")
        if record.offer.transfer_id != transfer_id:
            raise ValueError("record.offer.transfer_id khác transfer_id")
        if record.verified != 0 or record.done_at is not None:
            raise ValueError("record của lượt mới phải có verified = 0 và chưa có done_at")
        data = encode_transfer_record(record)  # StateError (ValueError) trước mọi I/O
        self._claim(transfer_id, TempExistsError(f"thư mục tạm của lượt {transfer_id} đang được dùng"))
        try:
            self._restore_root()
            if sys.platform == "win32":
                temp = self._create_temp_windows(transfer_id, record, data)
                parent_fd = None
            else:
                temp, parent_fd = self._create_temp_posix(transfer_id, record, data)
            try:
                with self._lock:
                    closed = self._closed
                    if not closed:
                        self._temps.add(temp)
                if closed:
                    self._abandon_new_temp(temp, parent_fd)
                    raise ValueError("ReceiveDir đã đóng")
            finally:
                if parent_fd is not None:
                    _close_quietly(parent_fd)
            return temp
        finally:
            self._release(transfer_id)

    def close(self) -> None:
        """Đóng mọi fd (thư mục nhận, `TransferTemp`, `PartFile` còn mở); không xóa gì. Gọi lại được.

        Điều kiện trước: không thread nào đang dùng `ReceiveDir` hay các `PartFile` của nó.
        """
        with self._lock:
            if self._closed:
                return
            self._closed = True
            temps = list(self._temps)
            self._temps.clear()
        for temp in temps:
            temp._close_quietly()
        fd, self._root_fd = self._root_fd, None
        if fd is not None:
            _close_quietly(fd)
        retired, self._retired_root_fds = self._retired_root_fds, []
        for fd in retired:
            _close_quietly(fd)

    def __enter__(self) -> ReceiveDir:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _in_use(self, transfer_id: str) -> bool:
        """Gọi khi giữ `_lock`."""
        return transfer_id in self._busy or any(t.transfer_id == transfer_id for t in self._temps)

    def _claim(self, transfer_id: str, error: StorageError) -> None:
        with self._lock:
            if self._closed:
                raise ValueError("ReceiveDir đã đóng")
            if self._in_use(transfer_id):
                raise error
            self._busy.add(transfer_id)

    def _release(self, transfer_id: str) -> None:
        with self._lock:
            self._busy.discard(transfer_id)

    def _ensure_open(self) -> None:
        with self._lock:
            if self._closed:
                raise ValueError("ReceiveDir đã đóng")

    def _root_fd_or_raise(self) -> int:
        fd = self._root_fd
        if fd is None:
            raise ValueError("ReceiveDir đã đóng")
        return fd

    def _restore_root(self) -> None:
        """Thư mục nhận đã mất sau `open` (người dùng xóa khi app đang chạy) → tạo lại nó.

        Chỉ tạo đúng thư mục nhận (`os.mkdir`, quyền theo umask như `open`), không tạo thư mục
        cha: cha không còn thường là ổ đã rút. POSIX: thư mục vừa tạo nằm khác ổ với thư mục
        cũ (điểm gắn USB cố định còn lại sau khi ổ bị tháo) → xóa nó đi, không nhận vào ổ hệ
        thống. Cha không còn hay không phải thư mục, tên bị một thứ không phải thư mục chiếm (kể
        cả symlink/junction có đích đã mất: đích không được tạo lại) → `ReceiveDirMissingError`.
        POSIX: fd cũ trỏ vào thư mục đã xóa, nên mở fd mới khi tên trỏ tới thư mục khác fd đang
        giữ (kể cả khi người dùng tự tạo lại); fd cũ đóng ở close(), vì thread khác có thể còn
        dùng. Giới hạn đã biết: một `finalize` đang chạy ở thread khác có thể đọc fd cũ ở bước
        đầu và fd mới ở bước sau; `O_EXCL` và so danh tính vẫn chặn ghi đè hay xóa nhầm, cùng
        lắm sót một file giữ chỗ 0 byte trong thư mục cũ.
        """
        with self._root_lock:
            if sys.platform == "win32":
                self._restore_root_windows()
                return
            parent, name = os.path.split(self._root_str)
            if not name:
                return  # gốc ổ (`/`): không xóa được, không có gì để tạo lại
            held = os.fstat(self._root_fd_or_raise())
            # Mọi thao tác lên thư mục nhận đi qua fd của thư mục cha (luật `dir_fd` của nhánh
            # POSIX): kiểm, tạo và mở cùng một thư mục cha, không đua với việc đổi tên cha.
            try:
                parent_fd = os.open(parent, _DIR_FLAGS)
            except (FileNotFoundError, NotADirectoryError) as e:
                raise ReceiveDirMissingError("thư mục cha của thư mục nhận không còn") from e
            try:
                new_fd = self._reopen_root_posix(parent_fd, name, held)
            finally:
                os.close(parent_fd)
            if new_fd is None:
                return
            with self._lock:
                closed = self._closed
                if not closed:
                    old_fd, self._root_fd = self._root_fd, new_fd
                    if old_fd is not None:
                        self._retired_root_fds.append(old_fd)
            if closed:
                _close_quietly(new_fd)
                raise ValueError("ReceiveDir đã đóng")

    def _restore_root_windows(self) -> None:
        if os.path.isdir(self._root_str):
            return
        try:
            os.mkdir(self._root_str)
        except FileExistsError:
            pass  # người dùng hay tiến trình khác vừa tạo lại: kiểm dưới đây
        except (FileNotFoundError, NotADirectoryError) as e:
            raise ReceiveDirMissingError("thư mục cha của thư mục nhận không còn") from e
        else:
            log.info("thư mục nhận đã bị xóa khi đang chạy, đã tạo lại")
        if not os.path.isdir(self._root_str):
            raise ReceiveDirMissingError("tên thư mục nhận đã bị một mục không phải thư mục chiếm")

    def _reopen_root_posix(self, parent_fd: int, name: str, held: os.stat_result) -> int | None:
        """POSIX: tên `name` trong `parent_fd` vẫn là thư mục fd đang giữ → None; không thì tạo lại
        (nếu mất) và trả fd mới của nó. Thư mục vừa tạo nằm khác ổ với thư mục cũ → xóa, lỗi."""

        def lookup() -> os.stat_result | None:
            try:
                return os.stat(name, dir_fd=parent_fd)  # theo liên kết: thư mục nhận được là symlink
            except (FileNotFoundError, NotADirectoryError):
                return None

        st = lookup()
        if (
            st is not None
            and stat.S_ISDIR(st.st_mode)
            and (st.st_dev, st.st_ino) == (held.st_dev, held.st_ino)
        ):
            return None
        created = False
        if st is None:
            try:
                os.mkdir(name, dir_fd=parent_fd)
                created = True
            except FileExistsError:
                pass  # người dùng hay tiến trình khác vừa tạo lại, hay symlink treo: kiểm dưới đây
            st = lookup()
        if st is None or not stat.S_ISDIR(st.st_mode):
            raise ReceiveDirMissingError("tên thư mục nhận đã bị một mục không phải thư mục chiếm")
        new_fd = os.open(name, _DIR_FLAGS, dir_fd=parent_fd)
        if created and os.fstat(new_fd).st_dev != held.st_dev:
            os.close(new_fd)
            with contextlib.suppress(OSError):
                os.rmdir(name, dir_fd=parent_fd)
            raise ReceiveDirMissingError("thư mục nhận tạo lại nằm khác ổ với thư mục cũ")
        if created:
            log.info("thư mục nhận đã bị xóa khi đang chạy, đã tạo lại")
        return new_fd

    def _owner_ok(self, st: os.stat_result) -> bool:
        """POSIX: chủ hợp lệ là euid hoặc chủ của thư mục nhận (USB mount theo uid cố định)."""
        if sys.platform == "win32":
            return True
        return st.st_uid in {os.geteuid(), os.fstat(self._root_fd_or_raise()).st_uid}

    def _check_existing_temp_root(self) -> None:
        """Lúc `open`: `.teleport` đã có thì phải là thư mục thật, chủ hợp lệ. Không tạo, không chmod."""
        if sys.platform == "win32":
            self._windows_temp_root(create=False)
            return
        fd = self._open_temp_root(create=False)
        if fd is not None:
            os.close(fd)

    def _open_temp_root(self, *, create: bool) -> int | None:
        """POSIX: mở `.teleport` bằng `O_NOFOLLOW` qua fd của thư mục nhận; trả fd (bên gọi đóng).

        Chưa có: `create` → tạo (`0o700`), `fsync` thư mục nhận, rồi mở lại; không thì trả None.
        Liên kết, không phải thư mục hay sai chủ → `UnsafeReceiveDirError`. `create` còn chỉnh
        quyền về `0o700`.
        """
        import teleport.app.storage as _storage

        root_fd = self._root_fd_or_raise()
        try:
            fd = os.open(TEMP_DIR_NAME, _DIR_NOFOLLOW_FLAGS, dir_fd=root_fd)
        except FileNotFoundError:
            if not create:
                return None
            # Tiến trình khác vừa tạo chen cũng được: bước mở dưới đây kiểm lại.
            try:
                os.mkdir(TEMP_DIR_NAME, _TEMP_DIR_MODE, dir_fd=root_fd)
            except FileExistsError:
                pass
            else:
                _storage._fsync_dir(root_fd)  # M7: tên `.teleport` bền trước khi có gì bên trong
            fd = _open_dir_nofollow(TEMP_DIR_NAME, root_fd)
        except OSError as e:
            _raise_if_unsafe_open(e)
            raise
        try:
            st = os.fstat(fd)
            if not self._owner_ok(st):
                raise UnsafeReceiveDirError(".teleport thuộc người dùng khác")
            if create and stat.S_IMODE(st.st_mode) != _TEMP_DIR_MODE:
                _fchmod_tolerant(fd, _TEMP_DIR_MODE)
        except BaseException:
            os.close(fd)
            raise
        return fd

    def _windows_temp_root(self, *, create: bool) -> str | None:
        """Windows: kiểm (và tạo nếu `create`) `.teleport`; trả đường dẫn, chưa có mà không tạo → None."""
        path = os.path.join(self._root_str, TEMP_DIR_NAME)
        created = False
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            if not create:
                return None
            try:
                os.mkdir(path)  # không truyền mode: xem _TEMP_DIR_MODE
                created = True
            except FileExistsError:
                pass
            st = os.lstat(path)
        if _is_link(st) or not stat.S_ISDIR(st.st_mode):
            raise UnsafeReceiveDirError(".teleport là liên kết hoặc không phải thư mục")
        if sys.platform == "win32" and created:
            try:
                _set_hidden(path, st.st_file_attributes)
            except Exception as e:
                log.debug("không đặt được thuộc tính ẩn cho .teleport: %s", type(e).__name__)
        return path

    def _open_temp_root_ref(self) -> _TempRoot | None:
        """Mở `.teleport` để liệt kê và mở các thư mục lượt; chưa có → None.

        Windows: giữ handle canh của `.teleport` (không lấy được → None: không làm gì, A1).
        """
        if sys.platform == "win32":
            path = self._windows_temp_root(create=False)
            if path is None:
                return None
            try:
                guard = _guard(path)
            except (OSError, StorageError) as e:
                log.debug("không giữ được handle canh của .teleport (%s)", type(e).__name__)
                return None
            return _TempRoot(self, path, None, guard)
        fd = self._open_temp_root(create=False)
        if fd is None:
            return None
        return _TempRoot(self, os.path.join(self._root_str, TEMP_DIR_NAME), fd, None)

    def _create_temp_posix(
        self, transfer_id: str, record: TransferRecord, data: bytes
    ) -> tuple[TransferTemp, int]:
        """POSIX: tạo `<transfer_id>` (H2, M7), ghi `transfer.json`; trả temp và fd của `.teleport`."""
        import teleport.app.storage as _storage

        temp_root_fd = self._open_temp_root(create=True)
        assert temp_root_fd is not None
        try:
            self._make_temp_dir_posix(temp_root_fd, transfer_id)
            _storage._fsync_dir(temp_root_fd)  # M7
            try:
                fd = _open_dir_nofollow(transfer_id, temp_root_fd)
                try:
                    if not self._owner_ok(os.fstat(fd)):
                        raise UnsafeReceiveDirError(
                            f"thư mục tạm của lượt {transfer_id} thuộc người dùng khác"
                        )
                except BaseException:
                    os.close(fd)
                    raise
            except BaseException:
                self._rmdir_quietly(transfer_id, temp_root_fd)
                raise
            temp = TransferTemp(_PRIVATE, self, transfer_id, self._temp_path(transfer_id), fd, record)
            self._write_first_record(temp, data, temp_root_fd)
        except BaseException:
            os.close(temp_root_fd)
            raise
        return temp, temp_root_fd

    def _make_temp_dir_posix(self, temp_root_fd: int, transfer_id: str) -> None:
        try:
            os.mkdir(transfer_id, _TEMP_DIR_MODE, dir_fd=temp_root_fd)
            return
        except FileExistsError:
            pass
        # H2: thư mục sót lại mà rỗng (hay chỉ có `.tmp` của bố cục) → xóa rồi tạo lại.
        try:
            fd = os.open(transfer_id, _DIR_NOFOLLOW_FLAGS, dir_fd=temp_root_fd)
        except OSError as e:
            raise TempExistsError(f"thư mục tạm của lượt {transfer_id} đã có") from e
        try:
            if not self._owner_ok(os.fstat(fd)):
                raise TempExistsError(f"thư mục tạm của lượt {transfer_id} đã có")
            self._clear_reusable(_DirRef("", fd), transfer_id)
        finally:
            os.close(fd)
        try:
            os.rmdir(transfer_id, dir_fd=temp_root_fd)
        except FileNotFoundError:
            pass
        except OSError as e:
            raise TempExistsError(f"thư mục tạm của lượt {transfer_id} đã có") from e
        try:
            os.mkdir(transfer_id, _TEMP_DIR_MODE, dir_fd=temp_root_fd)
        except FileExistsError as e:
            raise TempExistsError(f"thư mục tạm của lượt {transfer_id} đã có") from e

    def _clear_reusable(self, ref: _DirRef, transfer_id: str) -> None:
        """H2: chỉ có file thường dạng `.tmp` của bố cục → xóa chúng; còn lại → `TempExistsError`."""
        names = ref.listdir()
        for entry in names:
            if _LAYOUT_TMP_RE.fullmatch(entry) is None:
                raise TempExistsError(f"thư mục tạm của lượt {transfer_id} đã có")
            try:
                st = ref.lstat(entry)
            except FileNotFoundError:
                continue
            if not _is_plain_file(st):
                raise TempExistsError(f"thư mục tạm của lượt {transfer_id} đã có")
        for entry in names:
            with contextlib.suppress(FileNotFoundError):
                ref.unlink(entry)

    def _create_temp_windows(self, transfer_id: str, record: TransferRecord, data: bytes) -> TransferTemp:
        """Windows: canh `.teleport`, tạo `<transfer_id>` (H2), canh nó, ghi `transfer.json`."""
        root_path = self._windows_temp_root(create=True)
        assert root_path is not None
        root_guard = _guard(root_path)
        try:
            path = str(self._temp_path(transfer_id))
            try:
                os.mkdir(path)  # không truyền mode: xem _TEMP_DIR_MODE
            except FileExistsError:
                self._reuse_windows(path, transfer_id)
            try:
                dir_guard = _guard(path)
            except BaseException:
                self._rmdir_quietly(transfer_id, None)
                raise
            try:
                dir_identity = _identity(os.fstat(dir_guard))
            except BaseException:
                _close_quietly(dir_guard)
                self._rmdir_quietly(transfer_id, None)
                raise
        except BaseException:
            _close_quietly(root_guard)
            raise
        temp = TransferTemp(
            _PRIVATE,
            self,
            transfer_id,
            Path(path),
            None,
            record,
            guards=(root_guard, dir_guard),
            dir_identity=dir_identity,
        )
        self._write_first_record(temp, data, None)
        return temp

    def _reuse_windows(self, path: str, transfer_id: str) -> None:
        """Windows, H2: dọn và tạo lại `<transfer_id>` có sẵn nếu dùng lại được."""
        try:
            guard = _guard(path)
        except (OSError, StorageError) as e:
            raise TempExistsError(f"thư mục tạm của lượt {transfer_id} đã có") from e
        try:
            self._clear_reusable(_DirRef(path, None), transfer_id)
        finally:
            _close_quietly(guard)
        try:
            _retry_on_permission(lambda: os.rmdir(path))
        except FileNotFoundError:
            pass
        except OSError as e:
            raise TempExistsError(f"thư mục tạm của lượt {transfer_id} đã có") from e
        try:
            os.mkdir(path)
        except FileExistsError as e:
            raise TempExistsError(f"thư mục tạm của lượt {transfer_id} đã có") from e

    def _write_first_record(self, temp: TransferTemp, data: bytes, temp_root_fd: int | None) -> None:
        """Ghi `transfer.json` đầu tiên; lỗi → dọn thư mục vừa tạo rồi lỗi bay ra."""
        try:
            temp._record_identity = _write_atomic_in(temp, TRANSFER_RECORD_NAME, [data])
        except BaseException:
            self._abandon_new_temp(temp, temp_root_fd, record_written=False)
            raise

    def _abandon_new_temp(
        self, temp: TransferTemp, temp_root_fd: int | None, *, record_written: bool = True
    ) -> None:
        """Dọn thư mục lượt vừa tạo (`transfer.json` của mình, rồi thư mục khi rỗng); không ném OSError."""
        if record_written:
            self._unlink_own(temp, TRANSFER_RECORD_NAME, temp._record_identity)
        temp._close_dir_handle()
        self._rmdir_quietly(temp.transfer_id, temp_root_fd)
        temp._close_quietly()

    def _rmdir_quietly(self, transfer_id: str, temp_root_fd: int | None) -> None:
        """`rmdir .teleport/<transfer_id>` (không đệ quy, không theo liên kết); lỗi chỉ log DEBUG."""
        try:
            if sys.platform == "win32":
                path = str(self._temp_path(transfer_id))
                if _is_link(os.lstat(path)):
                    return
                _retry_on_permission(lambda: os.rmdir(path))
            else:
                assert temp_root_fd is not None
                os.rmdir(transfer_id, dir_fd=temp_root_fd)
        except FileNotFoundError:
            pass
        except OSError as e:
            log.debug("lượt %s: không xóa được thư mục tạm (%s)", transfer_id, type(e).__name__)

    def _temp_path(self, transfer_id: str) -> Path:
        return self._root / TEMP_DIR_NAME / transfer_id

    # ---- Gắn từ _finalize ----
    finalize = _finalize.finalize
    finalize_small_batch = _finalize.finalize_small_batch
    _flush_part = _finalize._flush_part
    _list_root = _finalize._list_root
    _place = _finalize._place
    _candidate = _finalize._candidate
    _reserve_and_replace = _finalize._reserve_and_replace
    _reuse_reserved = _finalize._reuse_reserved
    _forget_reserved = staticmethod(_finalize._forget_reserved)
    _reserve_intact = _finalize._reserve_intact
    _target_intact = _finalize._target_intact
    _discard_reserve = _finalize._discard_reserve
    _part_present = _finalize._part_present
    _part_unchanged = _finalize._part_unchanged
    _replace = _finalize._replace
    _record_verified = _finalize._record_verified
    _drop_state = _finalize._drop_state
    _unlink_own = _finalize._unlink_own
    _sync_root = _finalize._sync_root
    _open_in_root = _finalize._open_in_root
    _lstat_in_root = _finalize._lstat_in_root
    _exists_in_root = _finalize._exists_in_root
    _open_target_readonly = _finalize._open_target_readonly
    # ---- Gắn từ _recovery ----
    remove_temp = _recovery.remove_temp
    close_temp = _recovery.close_temp
    scan_temps = _recovery.scan_temps
    open_for_resume = _recovery.open_for_resume
    cleanup = _recovery.cleanup
    discard_temp = _recovery.discard_temp
    _remove_part = _recovery._remove_part
    _remove_layout = staticmethod(_recovery._remove_layout)
    _remove_temp_dir = _recovery._remove_temp_dir
    _temp_dir_gone = _recovery._temp_dir_gone
    _cleanup_one = _recovery._cleanup_one
    _discard_one = _recovery._discard_one
    _read_record = _recovery._read_record
    _inspect = _recovery._inspect
    _last_activity = staticmethod(_recovery._last_activity)
    _open_existing_temp = _recovery._open_existing_temp
    _open_for_resume = _recovery._open_for_resume
    _resume_in = _recovery._resume_in
    _lstat_member = staticmethod(_recovery._lstat_member)
    _replay_state = staticmethod(_recovery._replay_state)
    _remove_stale = staticmethod(_recovery._remove_stale)
