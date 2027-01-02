"""Lõi đồng bộ thư mục 2 chiều 1↔1 trên LAN (sans-IO thuần).

Không chạm đĩa, không mở mạng. Module định nghĩa:
- `SyncPairRule`: cấu hình cặp thư mục đồng bộ 1↔1 với một thiết bị tin cậy.
- `SyncEntry`: siêu dữ liệu một tệp trong manifest của mỗi phía.
- `reconcile_manifests`: hợp nhất 3 chiều `(local, remote, base)` tất định, tuyệt đối không
  ghi đè khi có xung đột (tạo bản `.conflict-<peer>-<timestamp>`).
"""

from __future__ import annotations

import fnmatch
import os
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath

from teleport.core.filenames import is_device_name
from teleport.core.messages import MessageError, validate_device_id
from teleport.core.watch import IGNORED_PREFIXES, IGNORED_TEMP_SUFFIXES

MAX_SYNC_PAIRS = 16
MAX_SYNC_FILES = 20_000
MAX_RULE_NAME_LEN = 64
MAX_PATTERNS_PER_RULE = 32
MAX_PATTERN_LEN = 128
MAX_LOCAL_DIR_LEN = 32767

_RULE_ID_RE = re.compile(r"[a-zA-Z0-9_-]{1,32}")
_SHA256_HEX_RE = re.compile(r"[0-9a-f]{64}")
_SAFE_TAG_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cs"})
_FORBIDDEN_CHARS = frozenset(
    "\u2028\u2029\u200b\ufeff\u2060\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
)


class SyncActionKind(StrEnum):
    """Hành động cần thực thi sau khi đối chiếu 3 chiều `(local, remote, base)`."""

    PUSH = "push"
    PULL = "pull"
    DELETE_LOCAL = "delete_local"
    DELETE_REMOTE = "delete_remote"
    CONFLICT = "conflict"


def _check_rule_id(value: object) -> str:
    if not isinstance(value, str) or _RULE_ID_RE.fullmatch(value) is None:
        raise ValueError("id cặp đồng bộ phải gồm 1–32 ký tự chữ, số, `-` hoặc `_`")
    return value


def _check_rule_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("tên cặp đồng bộ phải là chuỗi")
    cleaned = value.strip()
    if not 1 <= len(cleaned) <= MAX_RULE_NAME_LEN:
        raise ValueError(f"tên cặp đồng bộ phải dài 1–{MAX_RULE_NAME_LEN} ký tự")
    for ch in cleaned:
        if ch in _FORBIDDEN_CHARS or unicodedata.category(ch) in _FORBIDDEN_CATEGORIES:
            raise ValueError("tên cặp đồng bộ chứa ký tự không được phép")
    return cleaned


def _check_local_dir(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("local_dir phải là chuỗi")
    if not value or "\x00" in value or len(value) > MAX_LOCAL_DIR_LEN or not os.path.isabs(value):
        raise ValueError("local_dir phải là đường dẫn tuyệt đối hợp lệ")
    return value


def _check_patterns(value: object) -> tuple[str, ...]:
    if isinstance(value, str | bytes | bytearray) or not isinstance(value, Sequence):
        raise ValueError("exclude_patterns phải là dãy chuỗi")
    if len(value) > MAX_PATTERNS_PER_RULE:
        raise ValueError(f"mỗi cặp đồng bộ tối đa {MAX_PATTERNS_PER_RULE} mẫu loại trừ")
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            raise ValueError("mỗi mẫu loại trừ phải là chuỗi")
        pat = item.strip()
        if not pat or len(pat) > MAX_PATTERN_LEN or "\x00" in pat:
            raise ValueError(f"mẫu loại trừ phải dài 1–{MAX_PATTERN_LEN} ký tự và không chứa NUL")
        key = pat.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(pat)
    return tuple(cleaned)


_WINDOWS_BAD_CHARS = frozenset('<>:"|?*')


def normalize_sync_rel_path(rel_path: str) -> str:
    """Chuẩn hóa đường dẫn tương đối POSIX; chặn thoát gốc, ADS (`:`), tên thiết bị Windows."""
    if not isinstance(rel_path, str) or not rel_path or "\x00" in rel_path:
        raise ValueError("rel_path không hợp lệ")
    if rel_path.startswith(("/", "\\")):
        raise ValueError(f"rel_path không được bắt đầu bằng dấu gạch chéo: {rel_path!r}")
    norm = rel_path.replace("\\", "/").strip("/")
    parts = norm.split("/")
    if not norm or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"rel_path không an toàn: {rel_path!r}")
    for part in parts:
        if any(ch in _WINDOWS_BAD_CHARS or ch in _FORBIDDEN_CHARS or ord(ch) < 0x20 for ch in part):
            raise ValueError(f"rel_path chứa ký tự không được phép: {rel_path!r}")
        if part.endswith((".", " ")):
            raise ValueError(f"rel_path không được kết thúc bằng dấu chấm hoặc khoảng trắng: {rel_path!r}")
        if is_device_name(part):
            raise ValueError(f"rel_path chứa tên thiết bị Windows bị cấm: {rel_path!r}")
    return "/".join(parts)


def should_ignore_sync_path(rel_path: str, exclude_patterns: Sequence[str] = ()) -> bool:
    """True nếu bất kỳ thành phần nào của `rel_path` là tệp ẩn/tạm hoặc khớp `exclude_patterns`."""
    try:
        norm = normalize_sync_rel_path(rel_path)
    except ValueError:
        return True
    parts = norm.split("/")
    for part in parts:
        if any(part.startswith(prefix) for prefix in IGNORED_PREFIXES):
            return True
        low = part.casefold()
        if any(low.endswith(suffix) for suffix in IGNORED_TEMP_SUFFIXES):
            return True
    leaf = parts[-1].casefold()
    norm_low = norm.casefold()
    for pat in exclude_patterns:
        pat_low = pat.replace("\\", "/").casefold()
        if "/" in pat_low:
            if fnmatch.fnmatchcase(norm_low, pat_low):
                return True
        elif fnmatch.fnmatchcase(leaf, pat_low) or any(
            fnmatch.fnmatchcase(p.casefold(), pat_low) for p in parts
        ):
            return True
    return False


def make_conflict_rel_path(rel_path: str, peer_label: str, timestamp_tag: str = "") -> str:
    """Tạo tên tệp xung đột cùng thư mục để bảo toàn bản cục bộ, không ghi đè."""
    norm = normalize_sync_rel_path(rel_path)
    p = PurePosixPath(norm)
    safe_peer = _SAFE_TAG_RE.sub("-", peer_label.strip()).strip("-")[:16] or "peer"
    safe_ts = _SAFE_TAG_RE.sub("", timestamp_tag.strip())[:16]
    suffix_tag = f".conflict-{safe_peer}-{safe_ts}" if safe_ts else f".conflict-{safe_peer}"
    new_name = f"{p.stem}{suffix_tag}{p.suffix}"
    return new_name if str(p.parent) == "." else f"{p.parent.as_posix()}/{new_name}"


@dataclass(frozen=True, slots=True)
class SyncPairRule:
    """Cấu hình một cặp đồng bộ thư mục 2 chiều 1↔1 với một máy tin cậy."""

    id: str
    name: str
    local_dir: str
    peer_device_id: str
    sync_deletes: bool = False
    exclude_patterns: tuple[str, ...] = ()
    enabled: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _check_rule_id(self.id))
        object.__setattr__(self, "name", _check_rule_name(self.name))
        object.__setattr__(self, "local_dir", _check_local_dir(self.local_dir))
        try:
            checked_dev = validate_device_id(self.peer_device_id)
        except MessageError as e:
            raise ValueError(str(e)) from None
        object.__setattr__(self, "peer_device_id", checked_dev)
        if type(self.sync_deletes) is not bool:
            raise ValueError("sync_deletes phải là bool")
        if type(self.enabled) is not bool:
            raise ValueError("enabled phải là bool")
        object.__setattr__(self, "exclude_patterns", _check_patterns(self.exclude_patterns))

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "name": self.name,
            "local_dir": self.local_dir,
            "peer_device_id": self.peer_device_id,
            "sync_deletes": self.sync_deletes,
            "exclude_patterns": list(self.exclude_patterns),
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> SyncPairRule:
        raw_pats = data.get("exclude_patterns", ())
        pats = tuple(raw_pats) if isinstance(raw_pats, list | tuple) else ()
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            local_dir=str(data.get("local_dir", "")),
            peer_device_id=str(data.get("peer_device_id", "")),
            sync_deletes=bool(data.get("sync_deletes", False)),
            exclude_patterns=pats,
            enabled=bool(data.get("enabled", True)),
        )


@dataclass(frozen=True, slots=True)
class SyncEntry:
    """Bản ghi trạng thái một tệp trong manifest đồng bộ."""

    rel_path: str
    size: int
    mtime_ns: int
    sha256: str
    deleted: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "rel_path", normalize_sync_rel_path(self.rel_path))
        if type(self.size) is not int or self.size < 0:
            raise ValueError("size phải là số nguyên không âm")
        if type(self.mtime_ns) is not int or self.mtime_ns < 0:
            raise ValueError("mtime_ns phải là số nguyên không âm")
        if type(self.deleted) is not bool:
            raise ValueError("deleted phải là bool")
        if not self.deleted and (
            not isinstance(self.sha256, str) or _SHA256_HEX_RE.fullmatch(self.sha256) is None
        ):
            raise ValueError("sha256 phải là chuỗi hex 64 ký tự thường")

    def to_dict(self) -> dict[str, object]:
        return {
            "rel_path": self.rel_path,
            "size": self.size,
            "mtime_ns": self.mtime_ns,
            "sha256": self.sha256,
            "deleted": self.deleted,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> SyncEntry:
        size = data.get("size", 0)
        mtime_ns = data.get("mtime_ns", 0)
        if type(size) is not int or type(mtime_ns) is not int:
            raise ValueError("size và mtime_ns phải là số nguyên")
        return cls(
            rel_path=str(data.get("rel_path", "")),
            size=size,
            mtime_ns=mtime_ns,
            sha256=str(data.get("sha256", "")),
            deleted=bool(data.get("deleted", False)),
        )


@dataclass(frozen=True, slots=True)
class SyncAction:
    """Một quyết định đồng bộ cụ thể cho đường dẫn `rel_path`."""

    kind: SyncActionKind
    rel_path: str
    local_entry: SyncEntry | None = None
    remote_entry: SyncEntry | None = None
    conflict_rel_path: str | None = None


def _is_present(entry: SyncEntry | None) -> bool:
    return entry is not None and not entry.deleted


def _same_content(a: SyncEntry | None, b: SyncEntry | None) -> bool:
    if not _is_present(a) and not _is_present(b):
        return True
    if not _is_present(a) or not _is_present(b):
        return False
    assert a is not None and b is not None
    return a.size == b.size and a.sha256 == b.sha256


def reconcile_manifests(
    local: Mapping[str, SyncEntry],
    remote: Mapping[str, SyncEntry],
    base: Mapping[str, SyncEntry],
    *,
    peer_label: str = "peer",
    sync_deletes: bool = False,
    timestamp_tag: str = "",
) -> list[SyncAction]:
    """Đối chiếu 3 chiều `(local, remote, base)` và trả danh sách `SyncAction` đã sắp xếp.

    Nguyên tắc an toàn:
    1. Không bao giờ ghi đè khi cả hai bên đều thay đổi khác nội dung → phát `CONFLICT`.
    2. Chỉ xóa tệp khi `sync_deletes=True` và phía còn lại chưa sửa đổi so với `base`.
    3. Kết quả tất định theo thứ tự từ điển của `rel_path`.
    """
    all_paths = sorted(set(local) | set(remote) | set(base))
    actions: list[SyncAction] = []

    for rel in all_paths:
        loc = local.get(rel)
        rem = remote.get(rel)
        bas = base.get(rel)

        # Hai phía giống hệt nhau (cùng nội dung hoặc cùng không tồn tại)
        if _same_content(loc, rem):
            continue

        loc_present = _is_present(loc)
        rem_present = _is_present(rem)
        bas_present = _is_present(bas)

        loc_changed = not _same_content(loc, bas)
        rem_changed = not _same_content(rem, bas)

        # Trường hợp 1: cả hai phía đều có tệp nhưng khác nội dung
        if loc_present and rem_present:
            if loc_changed and not rem_changed:
                actions.append(SyncAction(SyncActionKind.PUSH, rel, loc, rem))
            elif rem_changed and not loc_changed:
                actions.append(SyncAction(SyncActionKind.PULL, rel, loc, rem))
            else:
                # Cả hai đều đổi (hoặc cùng tạo mới khác nội dung mà không có base)
                conflict_path = make_conflict_rel_path(rel, peer_label, timestamp_tag)
                actions.append(SyncAction(SyncActionKind.CONFLICT, rel, loc, rem, conflict_path))
            continue

        # Trường hợp 2: chỉ phía local có tệp, phía remote không có
        if loc_present and not rem_present:
            if bas_present and not loc_changed:
                # Remote đã xóa tệp sau mốc base, còn local chưa sửa
                if sync_deletes:
                    actions.append(SyncAction(SyncActionKind.DELETE_LOCAL, rel, loc, rem))
                # Nếu tắt sync_deletes: giữ nguyên tệp cục bộ, không tự xóa
            else:
                # Tệp mới ở local hoặc local đã sửa sau khi remote xóa → đẩy lên remote
                actions.append(SyncAction(SyncActionKind.PUSH, rel, loc, rem))
            continue

        # Trường hợp 3: chỉ phía remote có tệp, phía local không có
        if rem_present and not loc_present:
            if bas_present and not rem_changed:
                # Local đã xóa tệp sau mốc base, còn remote chưa sửa
                if sync_deletes:
                    actions.append(SyncAction(SyncActionKind.DELETE_REMOTE, rel, loc, rem))
            else:
                # Tệp mới ở remote hoặc remote đã sửa sau khi local xóa → kéo về local
                actions.append(SyncAction(SyncActionKind.PULL, rel, loc, rem))
            continue

    return actions
