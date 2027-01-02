"""Hằng số, kiểu dữ liệu, cache khối và tiện ích ZIP cho `teleport.net.web_guest`."""

from __future__ import annotations

import asyncio
import datetime
import os
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from teleport.core.filenames import sanitize_filename, sanitize_rel_path
from teleport.net.web_design_tokens import WEB_THEME_CSS
from teleport.net.web_guest_assets import WEB_GUEST_LOGO_SVG
from teleport.net.web_hub_assets import WEB_ICON_192_PNG, WEB_ICON_512_PNG, WEB_MANIFEST_JSON

DEFAULT_INACTIVITY_TIMEOUT = 600.0  # 10 phút
CHUNK_SIZE = 256 * 1024  # 256 KiB (khớp _HOST_CACHE_CHUNK, tối ưu Wi-Fi)
WEB_READER_LIMIT = 256 * 1024
WEB_WRITE_HIGH = 512 * 1024
WEB_WRITE_LOW = 128 * 1024
KEEP_ALIVE_TIMEOUT = 15.0
KEEP_ALIVE_MAX_REQUESTS = 100
_MAX_CONCURRENT_CLIENTS = 64
_MAX_HTTP_HEADER_BYTES = 16 * 1024
_HTTP_BODY_READ_TIMEOUT = 30.0
UPLOAD_PROGRESS_MIN_INTERVAL = 0.2  # 200 ms tối thiểu giữa hai callback tiến độ upload
UPLOAD_PROGRESS_MIN_BYTES = 1024 * 1024  # hoặc tối đa mỗi 1 MiB
DOWNLOAD_PROGRESS_MIN_INTERVAL = 0.2  # 200 ms tối thiểu giữa hai callback tiến độ tải xuống
DOWNLOAD_PROGRESS_MIN_BYTES = 1024 * 1024  # hoặc tối đa mỗi 1 MiB
EXTEND_MIN_REMAINING_SECONDS = 300.0  # khách chỉ gia hạn được khi còn <= 5 phút
EXTEND_RATE_LIMIT_SECONDS = 60.0  # mỗi IP gia hạn tối đa 1 lần / 60 giây
RESUMABLE_UPLOAD_THRESHOLD = 8 * 1024 * 1024  # 8 MiB: ngưỡng kích hoạt upload phân mảnh nối tiếp
RESUMABLE_CHUNK_SIZE = 4 * 1024 * 1024  # 4 MiB mỗi mảnh
MAX_RESUMABLE_CHUNK_BYTES = 16 * 1024 * 1024  # trần an toàn cho mỗi yêu cầu chunk
RESUMABLE_SESSION_TTL = 1800.0  # 30 phút giữ tệp tạm chờ nối tiếp
MAX_RESUMABLE_UPLOADS = 32  # tối đa 32 phiên upload dở đồng thời trên toàn máy chủ
MAX_FAILED_AUTH_ATTEMPTS = 5
AUTH_LOCKOUT_SECONDS = 300.0
_MAX_TRACKED_AUTH_IPS = 1024
_ZIP_MAX_UINT16 = 0xFFFF
_ZIP_MAX_UINT32 = 0xFFFFFFFF

MAX_TEXT_BYTES = 64 * 1024  # 64 KiB mỗi tin nhắn văn bản
MAX_TEXT_HISTORY = 50
MAX_UPLOAD_HISTORY = 100
TEXT_RATE_LIMIT_WINDOW = 10.0
TEXT_RATE_LIMIT_MAX = 20
ONE_SHOT_STOP_DELAY = 0.2
UPLOAD_APPROVAL_TIMEOUT = 120.0
MAX_AUTH_BODY_BYTES = 256
HOST_CHUNK_CACHE_MAX_BYTES = 8 * 1024 * 1024  # 8 MiB cache RAM dùng chung khi N khách tải cùng file
_HOST_CACHE_CHUNK = 256 * 1024  # 256 KiB mỗi khối cache của máy chủ
_ALLOWED_THEMES = frozenset({"system", "light", "dark"})
_ALLOWED_ACCENTS = frozenset({"mint", "ocean", "violet", "rose", "amber", "graphite"})
_MAX_HUB_JSON_BYTES = 128 * 1024
_PUBLIC_STATIC: dict[str, tuple[str, bytes]] = {
    "/logo.svg": ("image/svg+xml; charset=utf-8", WEB_GUEST_LOGO_SVG),
    "/theme.css": ("text/css; charset=utf-8", WEB_THEME_CSS.encode("utf-8")),
    "/manifest.webmanifest": ("application/manifest+json; charset=utf-8", WEB_MANIFEST_JSON),
    "/icon-192.png": ("image/png", WEB_ICON_192_PNG),
    "/icon-512.png": ("image/png", WEB_ICON_512_PNG),
}


class GuestScope(StrEnum):
    """Phạm vi quyền của phiên chế độ khách."""

    BOTH = "both"
    RECEIVE_ONLY = "receive_only"
    SEND_ONLY = "send_only"
    DROP_ONLY = "drop_only"


@dataclass
class ResumableUploadSession:
    """Trạng thái một phiên tải lên phân mảnh có thể nối tiếp sau đứt kết nối / chạy nền."""

    upload_id: str
    peer_id: str
    client_ip: str
    display_name: str
    final_path: Path
    temp_path: Path
    total_size: int
    hasher: Any
    created_at: float
    updated_at: float
    received_bytes: int = 0
    last_prog_t: float = 0.0
    last_prog_bytes: int = 0
    batch_id: str | None = None
    cancelled: bool = False
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class _HostChunkCache:
    """Bộ đệm LRU có trần bytes cho các mảnh tệp máy chủ đang phục vụ đa máy."""

    def __init__(self, max_bytes: int = HOST_CHUNK_CACHE_MAX_BYTES) -> None:
        self._max_bytes = max(0, max_bytes)
        self._entries: OrderedDict[tuple[str, int, int, int], bytes] = OrderedDict()
        self._total = 0

    def get(self, key: tuple[str, int, int, int]) -> bytes | None:
        val = self._entries.get(key)
        if val is not None:
            self._entries.move_to_end(key)
        return val

    def put(self, key: tuple[str, int, int, int], data: bytes) -> None:
        if self._max_bytes <= 0 or len(data) > self._max_bytes:
            return
        old = self._entries.pop(key, None)
        if old is not None:
            self._total -= len(old)
        while self._entries and (self._total + len(data)) > self._max_bytes:
            _, evicted = self._entries.popitem(last=False)
            self._total -= len(evicted)
        self._entries[key] = data
        self._total += len(data)

    def clear(self) -> None:
        self._entries.clear()
        self._total = 0

    @property
    def total_bytes(self) -> int:
        return self._total


def _dos_timestamp(mtime: float) -> tuple[int, int]:
    """Chuyển epoch timestamp sang cặp (dos_time, dos_date) cho định dạng ZIP."""
    dt = datetime.datetime.fromtimestamp(mtime)
    year = max(1980, dt.year) - 1980
    dos_time = (dt.hour << 11) | (dt.minute << 5) | (dt.second // 2)
    dos_date = (year << 9) | (dt.month << 5) | dt.day
    return dos_time, dos_date


def _is_reparse_or_symlink(path: Path) -> bool:
    """True nếu đường dẫn là symlink, junction hoặc điểm nối (reparse point) trên Windows."""
    try:
        if path.is_symlink():
            return True
        is_junc = getattr(path, "is_junction", None)
        if callable(is_junc) and is_junc():
            return True
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & 0x400:
            return True
    except OSError:
        return True
    return False


def _safe_dir_size(path: Path) -> int:
    """Tính tổng dung lượng các tệp thường nằm trong `path`, bỏ qua symlink."""
    try:
        root_resolved = path.resolve()
    except OSError:
        return 0
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs if not _is_reparse_or_symlink(Path(root) / d)]
        for fname in files:
            fpath = Path(root) / fname
            try:
                if _is_reparse_or_symlink(fpath) or not fpath.is_file():
                    continue
                if not fpath.resolve().is_relative_to(root_resolved):
                    continue
                total += fpath.stat().st_size
            except OSError:
                continue
    return total


def _collect_zip_files(items: list[tuple[str, Path, bool]]) -> list[tuple[str, Path]]:
    """Thu thập danh sách cặp `(arcname, file_path)` không trùng lặp từ tệp và thư mục chia sẻ."""
    entries: list[tuple[str, Path]] = []
    used_arcnames: set[str] = set()

    def _unique_arcname(candidate: str) -> str:
        norm = candidate.replace("\\", "/").strip("/")
        if norm not in used_arcnames:
            used_arcnames.add(norm)
            return norm
        if "/" in norm:
            parent, leaf = norm.rsplit("/", 1)
            prefix = f"{parent}/"
        else:
            prefix = ""
            leaf = norm
        stem, suffix = os.path.splitext(leaf)
        counter = 1
        while True:
            alt = f"{prefix}{stem} ({counter}){suffix}"
            if alt not in used_arcnames:
                used_arcnames.add(alt)
                return alt
            counter += 1

    for name, path, is_dir in items:
        clean_root = sanitize_filename(name)
        if not is_dir:
            if path.is_file():
                entries.append((_unique_arcname(clean_root), path))
            continue
        if not path.is_dir():
            continue
        try:
            root_resolved = path.resolve()
        except OSError:
            continue
        for root, dirs, files in os.walk(path, followlinks=False):
            dirs[:] = [d for d in dirs if not _is_reparse_or_symlink(Path(root) / d)]
            dirs.sort()
            files.sort()
            for fname in files:
                fpath = Path(root) / fname
                try:
                    if _is_reparse_or_symlink(fpath) or not fpath.is_file():
                        continue
                    if not fpath.resolve().is_relative_to(root_resolved):
                        continue
                except OSError:
                    continue
                rel = os.path.relpath(fpath, path).replace("\\", "/")
                clean_rel = sanitize_rel_path(f"{clean_root}/{rel}")
                entries.append((_unique_arcname(clean_rel), fpath))
    return entries
