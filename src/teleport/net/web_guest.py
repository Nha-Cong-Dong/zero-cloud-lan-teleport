"""Máy chủ HTTP nội bộ siêu nhẹ phục vụ Chế độ khách qua trình duyệt Web (v1.3.0).

Không sử dụng bất kỳ framework web nặng nề nào bên ngoài (chỉ dùng `asyncio.start_server`),
giữ ứng dụng gọn nhẹ, bảo toàn tính tương thích bản quyền GPLv3.

Bảo mật nhiều lớp:
1. Chỉ phục vụ trong mạng nội bộ (kiểm tra `ipaddress.is_private` hoặc loopback).
2. Yêu cầu mã thông báo bảo mật 1 lần (`token`) so sánh hằng thời gian trên mọi yêu cầu,
   tự động khóa IP tạm thời nếu nhập sai quá nhiều lần.
3. Chống ghi đè và tấn công đường dẫn (Path Traversal) qua `teleport.core.filenames`.
4. Truyền và nhận dữ liệu dạng luồng byte (streaming 64 KiB, hỗ trợ nén ZIP trực tiếp trên
   luồng tải về), bộ nhớ RAM không tăng theo kích thước tệp.
5. Tự động đóng phiên sau thời gian không hoạt động (mặc định 10 phút).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import ipaddress
import json
import logging
import mimetypes
import secrets
import shutil
import time
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING, Any

from teleport.core.doc_preview import classify_file_kind, is_readable_document, is_video_name
from teleport.core.filenames import sanitize_filename
from teleport.net import web_guest_auth as _auth
from teleport.net import web_guest_files as _files
from teleport.net import web_guest_hub as _hub
from teleport.net.connection_types import _configure_tcp_socket
from teleport.net.web_design_tokens import WEB_DEFAULT_ACCENT, WEB_SURFACE_DARK, WEB_SURFACE_LIGHT
from teleport.net.web_guest_assets import WEB_GUEST_PIN_HTML
from teleport.net.web_guest_types import (
    _ALLOWED_ACCENTS as _ALLOWED_ACCENTS,
)
from teleport.net.web_guest_types import (
    _ALLOWED_THEMES as _ALLOWED_THEMES,
)
from teleport.net.web_guest_types import (
    _HOST_CACHE_CHUNK as _HOST_CACHE_CHUNK,
)
from teleport.net.web_guest_types import (
    _MAX_CONCURRENT_CLIENTS as _MAX_CONCURRENT_CLIENTS,
)
from teleport.net.web_guest_types import (
    _MAX_HTTP_HEADER_BYTES as _MAX_HTTP_HEADER_BYTES,
)
from teleport.net.web_guest_types import (
    _MAX_HUB_JSON_BYTES as _MAX_HUB_JSON_BYTES,
)
from teleport.net.web_guest_types import (
    _MAX_TRACKED_AUTH_IPS as _MAX_TRACKED_AUTH_IPS,
)
from teleport.net.web_guest_types import (
    _PUBLIC_STATIC as _PUBLIC_STATIC,
)
from teleport.net.web_guest_types import (
    _ZIP_MAX_UINT32 as _ZIP_MAX_UINT32,
)
from teleport.net.web_guest_types import (
    AUTH_LOCKOUT_SECONDS as AUTH_LOCKOUT_SECONDS,
)
from teleport.net.web_guest_types import (
    CHUNK_SIZE as CHUNK_SIZE,
)
from teleport.net.web_guest_types import (
    DEFAULT_INACTIVITY_TIMEOUT as DEFAULT_INACTIVITY_TIMEOUT,
)
from teleport.net.web_guest_types import (
    HOST_CHUNK_CACHE_MAX_BYTES as HOST_CHUNK_CACHE_MAX_BYTES,
)
from teleport.net.web_guest_types import (
    KEEP_ALIVE_MAX_REQUESTS as KEEP_ALIVE_MAX_REQUESTS,
)
from teleport.net.web_guest_types import (
    KEEP_ALIVE_TIMEOUT as KEEP_ALIVE_TIMEOUT,
)
from teleport.net.web_guest_types import (
    MAX_AUTH_BODY_BYTES as MAX_AUTH_BODY_BYTES,
)
from teleport.net.web_guest_types import (
    MAX_FAILED_AUTH_ATTEMPTS as MAX_FAILED_AUTH_ATTEMPTS,
)
from teleport.net.web_guest_types import (
    MAX_RESUMABLE_CHUNK_BYTES as MAX_RESUMABLE_CHUNK_BYTES,
)
from teleport.net.web_guest_types import (
    MAX_RESUMABLE_UPLOADS as MAX_RESUMABLE_UPLOADS,
)
from teleport.net.web_guest_types import (
    MAX_TEXT_BYTES as MAX_TEXT_BYTES,
)
from teleport.net.web_guest_types import (
    MAX_TEXT_HISTORY as MAX_TEXT_HISTORY,
)
from teleport.net.web_guest_types import (
    MAX_UPLOAD_HISTORY as MAX_UPLOAD_HISTORY,
)
from teleport.net.web_guest_types import (
    ONE_SHOT_STOP_DELAY as ONE_SHOT_STOP_DELAY,
)
from teleport.net.web_guest_types import (
    RESUMABLE_CHUNK_SIZE as RESUMABLE_CHUNK_SIZE,
)
from teleport.net.web_guest_types import (
    RESUMABLE_SESSION_TTL as RESUMABLE_SESSION_TTL,
)
from teleport.net.web_guest_types import (
    RESUMABLE_UPLOAD_THRESHOLD as RESUMABLE_UPLOAD_THRESHOLD,
)
from teleport.net.web_guest_types import (
    TEXT_RATE_LIMIT_MAX as TEXT_RATE_LIMIT_MAX,
)
from teleport.net.web_guest_types import (
    TEXT_RATE_LIMIT_WINDOW as TEXT_RATE_LIMIT_WINDOW,
)
from teleport.net.web_guest_types import (
    UPLOAD_APPROVAL_TIMEOUT as UPLOAD_APPROVAL_TIMEOUT,
)
from teleport.net.web_guest_types import (
    WEB_READER_LIMIT as WEB_READER_LIMIT,
)
from teleport.net.web_guest_types import (
    WEB_WRITE_HIGH as WEB_WRITE_HIGH,
)
from teleport.net.web_guest_types import (
    WEB_WRITE_LOW as WEB_WRITE_LOW,
)
from teleport.net.web_guest_types import (
    GuestScope as GuestScope,
)
from teleport.net.web_guest_types import (
    ResumableUploadSession as ResumableUploadSession,
)
from teleport.net.web_guest_types import (
    _collect_zip_files as _collect_zip_files,
)
from teleport.net.web_guest_types import (
    _dos_timestamp as _dos_timestamp,
)
from teleport.net.web_guest_types import (
    _HostChunkCache as _HostChunkCache,
)
from teleport.net.web_guest_types import (
    _safe_dir_size as _safe_dir_size,
)
from teleport.net.web_hub import WebHubState

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger("teleport.net.web_guest")
_CGNAT_NETWORK = ipaddress.IPv4Network("100.64.0.0/10")
_HTTP_HEADER_TIMEOUT = 15.0
_MAX_HTTP_HEADERS = 64


class WebGuestHttpServer:
    """Máy chủ HTTP/1.1 bất đồng bộ siêu nhẹ cho chế độ khách điện thoại."""

    def __init__(
        self,
        token: str,
        upload_dir: Path,
        device_name: str = "Teleport Host",
        inactivity_timeout: float = DEFAULT_INACTIVITY_TIMEOUT,
        on_upload_start: Callable[[str, int], None] | None = None,
        on_upload_progress: Callable[[str, int, int], None] | None = None,
        on_upload_complete: Callable[[str, int, Path], None] | None = None,
        on_session_timeout: Callable[[], None] | None = None,
        max_failed_attempts: int = MAX_FAILED_AUTH_ATTEMPTS,
        auth_lockout_seconds: float = AUTH_LOCKOUT_SECONDS,
        scope: GuestScope = GuestScope.BOTH,
        one_shot: bool = False,
        on_text_received: Callable[[str], None] | None = None,
        on_clients_changed: Callable[[int], None] | None = None,
        on_peers_changed: Callable[[list[dict[str, Any]]], None] | None = None,
        on_peer_text_received: Callable[[str, str, str], None] | None = None,
        on_peer_upload_complete: Callable[[str, str, str, int, Path], None] | None = None,
        on_peer_upload_aborted: Callable[[str, str, str], None] | None = None,
        pin: str | None = None,
        theme: str = "system",
        accent: str = WEB_DEFAULT_ACCENT,
        auto_accept: bool = True,
        on_upload_request: Callable[[str, str, str, str, int], None] | None = None,
        on_download_start: Callable[[str, str, str, int], None] | None = None,
        on_download_progress: Callable[[str, str, int, int], None] | None = None,
        on_download_complete: Callable[[str, str, str, int], None] | None = None,
        on_session_extended: Callable[[float | None], None] | None = None,
        font_bytes: bytes | None = None,
    ) -> None:
        self.token = token
        self.session_id: str = secrets.token_hex(8)
        self.pin: str | None = pin.strip() if isinstance(pin, str) and pin.strip() else None
        raw_theme = theme.strip().lower() if isinstance(theme, str) else "system"
        self.theme: str = raw_theme if raw_theme in _ALLOWED_THEMES else "system"
        raw_accent = accent.strip().lower() if isinstance(accent, str) else WEB_DEFAULT_ACCENT
        self.accent: str = raw_accent if raw_accent in _ALLOWED_ACCENTS else WEB_DEFAULT_ACCENT
        self._font_bytes: bytes | None = font_bytes
        self.upload_dir = upload_dir
        self.device_name = device_name
        self.inactivity_timeout = inactivity_timeout
        self.max_failed_attempts = max(1, max_failed_attempts)
        self.auth_lockout_seconds = max(0.0, auth_lockout_seconds)
        self.scope = GuestScope(scope)
        if type(one_shot) is not bool:
            raise TypeError("one_shot phải là bool")
        self.one_shot = one_shot

        self.on_upload_start = on_upload_start
        self.on_upload_progress = on_upload_progress
        self.on_upload_complete = on_upload_complete
        self.on_session_timeout = on_session_timeout
        self.on_text_received = on_text_received
        self.on_clients_changed = on_clients_changed
        self.on_peers_changed = on_peers_changed
        self.on_peer_text_received = on_peer_text_received
        self.on_peer_upload_complete = on_peer_upload_complete
        self.on_peer_upload_aborted = on_peer_upload_aborted
        self.auto_accept: bool = bool(auto_accept)
        self.on_upload_request = on_upload_request
        self.on_download_start = on_download_start
        self.on_download_progress = on_download_progress
        self.on_download_complete = on_download_complete
        self.on_session_extended = on_session_extended

        self.shared_files: dict[str, tuple[str, Path, int]] = {}
        self._shared_dirs: set[str] = set()
        self._shared_targets: dict[str, str | None] = {}
        self._shared_created_at: dict[str, float] = {}
        self._shared_batches: dict[str, str | None] = {}
        self._failed_auth: dict[str, tuple[int, float]] = {}
        self._extend_rate: dict[str, float] = {}
        self._active_upload_cancels: set[str] = set()
        self._texts: list[dict[str, Any]] = []
        self._text_rate: dict[str, list[float]] = {}
        self._text_seq: int = 0
        self._uploads: list[dict[str, Any]] = []
        self._upload_seq: int = 0
        self._consumed: bool = False
        self._one_shot_in_progress: bool = False
        self._one_shot_resumable_id: str | None = None
        self._inflight_upload_bytes: int = 0
        self._server: asyncio.Server | None = None
        self._port: int = 0
        self._last_activity = time.monotonic()
        self._warning_sent = False
        self._gzip_cache: dict[str, bytes] = {}
        self._etag_cache: dict[str, str] = {}
        self._resumable_uploads: dict[str, ResumableUploadSession] = {}
        self._active_transfers: int = 0
        self._watchdog_task: asyncio.Task[None] | None = None
        self._one_shot_task: asyncio.Task[None] | None = None
        self._bg_tasks: set[asyncio.Task[None]] = set()
        self._active_connections: set[asyncio.StreamWriter] = set()
        self._sse_writers: set[asyncio.StreamWriter] = set()
        self._keep_alive_writers: set[asyncio.StreamWriter] = set()
        self._last_notified_clients: int = 0
        self._hub = WebHubState(isolate_peers=(self.scope is GuestScope.DROP_ONLY))
        self._chunk_cache = _HostChunkCache()
        self._pending_uploads: dict[str, asyncio.Future[bool]] = {}
        self._peer_upload_dirs: dict[str, Path] = {}
        self._closed = False

    def set_peer_upload_dir(self, peer_id: str, path: Path | None) -> None:
        """Đặt hoặc gỡ (`None`) thư mục nhận riêng cho một thiết bị trình duyệt."""
        if path is None:
            self._peer_upload_dirs.pop(peer_id, None)
            return
        resolved = path if path.is_absolute() else path.resolve()
        resolved.mkdir(parents=True, exist_ok=True)
        self._peer_upload_dirs[peer_id] = resolved

    def upload_dir_for(self, peer_id: str | None) -> Path:
        """Trả thư mục nhận áp dụng cho `peer_id` (mặc định là `self.upload_dir`)."""
        if peer_id and peer_id in self._peer_upload_dirs:
            return self._peer_upload_dirs[peer_id]
        if self.scope is GuestScope.DROP_ONLY:
            peer = self._hub.get_peer(peer_id) if peer_id else None
            raw_name = peer.name if peer is not None and peer.name.strip() else "Khách"
            safe_sub = sanitize_filename(raw_name).strip(". ") or "Khach"
            base = self.upload_dir.resolve()
            candidate = (base / safe_sub).resolve()
            if candidate.is_relative_to(base):
                candidate.mkdir(parents=True, exist_ok=True)
                return candidate
        return self.upload_dir

    def remaining_seconds(self) -> float | None:
        """Số giây còn lại trước khi tự tắt (None nếu đã đặt không tự tắt)."""
        if self.inactivity_timeout <= 0:
            return None
        return max(0.0, self.inactivity_timeout - (time.monotonic() - self._last_activity))

    def expires_at(self) -> float | None:
        """Mốc thời gian Unix (giây) dự kiến hết hạn phiên, hoặc None nếu không tự tắt."""
        rem = self.remaining_seconds()
        return None if rem is None else time.time() + rem

    def set_inactivity_timeout(self, seconds: float) -> None:
        """Đổi thời hạn tự tắt phiên (`<= 0` = không tự tắt) và đẩy thông tin mới tới trình duyệt."""
        self.inactivity_timeout = float(seconds)
        self._last_activity = time.monotonic()
        self._warning_sent = False
        self._broadcast_event(
            "session_extended",
            {
                "inactivity_timeout": self.inactivity_timeout,
                "expires_at": self.expires_at(),
                "remaining": self.remaining_seconds(),
            },
        )

    def extend_session(self, extra_seconds: float = 600.0) -> dict[str, Any]:
        """Gia hạn phiên thêm `extra_seconds` giây và báo cho mọi trình duyệt đang mở."""
        rem = self.remaining_seconds() or 0.0
        self._last_activity = time.monotonic()
        if self.inactivity_timeout > 0:
            self.inactivity_timeout = min(24 * 3600.0, rem + max(60.0, float(extra_seconds)))
        self._warning_sent = False
        next_rem = self.remaining_seconds()
        payload = {
            "ok": True,
            "inactivity_timeout": self.inactivity_timeout,
            "expires_at": self.expires_at(),
            "remaining": next_rem,
        }
        self._broadcast_event("session_extended", payload)
        if self.on_session_extended is not None:
            try:
                self.on_session_extended(next_rem)
            except Exception as e:
                log.error("Lỗi callback gia hạn phiên: %s", e)
        return payload

    def cancel_upload(self, upload_id: str) -> bool:
        """Chủ máy chủ động hủy một phiên tải lên đang chạy hoặc chờ duyệt."""
        uid = upload_id.strip()
        if not uid:
            return False
        if len(self._active_upload_cancels) >= 1024:
            self._active_upload_cancels.clear()
        self._active_upload_cancels.add(uid)
        matched = False
        fut = self._pending_uploads.get(uid)
        if fut is not None and not fut.done():
            fut.set_result(False)
            matched = True
        sess = self._resumable_uploads.pop(uid, None)
        if sess is not None:
            matched = True
            sess.cancelled = True
            if self._one_shot_resumable_id == uid:
                self._one_shot_resumable_id = None
                self._release_one_shot_claim()
            if not sess.lock.locked():
                with contextlib.suppress(OSError):
                    if sess.temp_path.exists():
                        sess.temp_path.unlink()
            else:
                with contextlib.suppress(RuntimeError):
                    t = asyncio.create_task(self._cleanup_cancelled_session(sess))
                    self._bg_tasks.add(t)
                    t.add_done_callback(self._bg_tasks.discard)
            if self.on_peer_upload_aborted:
                with contextlib.suppress(Exception):
                    self.on_peer_upload_aborted(sess.peer_id, sess.display_name, "cancelled")
        return matched

    async def _cleanup_cancelled_session(self, sess: ResumableUploadSession) -> None:
        """Chờ luồng ghi mảnh đóng tay cầm tệp rồi xóa tệp tạm `.part` an toàn trên Windows."""
        async with sess.lock:
            with contextlib.suppress(OSError):
                if sess.temp_path.exists():
                    sess.temp_path.unlink()

    def _remaining_resumable_bytes(self) -> int:
        return sum(
            max(0, s.total_size - s.received_bytes)
            for s in self._resumable_uploads.values()
            if not s.cancelled
        )

    def _try_reserve_upload_space(self, target_dir: Path, needed_bytes: int) -> bool:
        """Kiểm tra và giữ chỗ dung lượng đĩa nguyên tử (chống TOCTOU giữa nhiều upload song song)."""
        if needed_bytes <= 0:
            return True
        try:
            free_bytes = shutil.disk_usage(target_dir).free
        except OSError:
            return True
        committed = self._inflight_upload_bytes + self._remaining_resumable_bytes()
        if free_bytes - committed < needed_bytes:
            return False
        self._inflight_upload_bytes += needed_bytes
        return True

    def _release_upload_space(self, amount: int) -> None:
        if amount > 0:
            self._inflight_upload_bytes = max(0, self._inflight_upload_bytes - amount)

    def _text_owner_peer_id(self, headers: dict[str, str], peer_id: str, client_ip: str) -> str:
        """Chuẩn hóa định danh chủ sở hữu khác `None` cho tin nhắn văn bản của khách."""
        cookie_pid = self._cookie_peer_id(headers)
        if cookie_pid is not None:
            return cookie_pid
        if self.scope is GuestScope.DROP_ONLY:
            return peer_id
        digest = hashlib.sha256(f"{self.session_id}:{client_ip}".encode()).hexdigest()[:16]
        return f"anon-{digest}"

    def _try_claim_one_shot(self) -> bool:
        """Giữ chỗ nguyên tử (đồng bộ, không `await`) trước khi bắt đầu tải/upload/preview 1 lượt."""
        if not self.one_shot:
            return True
        if self._consumed or self._one_shot_in_progress:
            return False
        self._one_shot_in_progress = True
        return True

    def _release_one_shot_claim(self) -> None:
        """Nhả giữ chỗ 1 lượt nếu yêu cầu thất bại sớm trước khi gửi/lưu dữ liệu gốc."""
        if not self._consumed:
            self._one_shot_in_progress = False

    def set_auto_accept(self, enabled: bool) -> None:
        """Bật hoặc tắt chế độ tự động nhận file từ trình duyệt."""
        self.auto_accept = bool(enabled)
        self._broadcast_event("auto_accept", {"auto_accept": self.auto_accept})

    def set_appearance(self, theme: str, accent: str) -> None:
        """Cập nhật giao diện sáng/tối và màu nhấn rồi đẩy trực tiếp tới các trình duyệt đang mở."""
        raw_theme = theme.strip().lower() if isinstance(theme, str) else "system"
        next_theme = raw_theme if raw_theme in _ALLOWED_THEMES else "system"
        raw_accent = accent.strip().lower() if isinstance(accent, str) else WEB_DEFAULT_ACCENT
        next_accent = raw_accent if raw_accent in _ALLOWED_ACCENTS else WEB_DEFAULT_ACCENT
        if next_theme == self.theme and next_accent == self.accent:
            return
        self.theme = next_theme
        self.accent = next_accent
        self._broadcast_event("appearance", {"theme": self.theme, "accent": self.accent})

    def _inject_appearance(self, html: str) -> bytes:
        """Tiêm sẵn `data-theme`, `data-accent` và `theme-color` khớp máy chủ trước khi tải JS."""
        attrs = f' data-accent="{self.accent}"'
        if self.theme in ("light", "dark"):
            attrs += f' data-theme="{self.theme}"'
        out = html.replace('<html lang="vi">', f'<html lang="vi"{attrs}>', 1)
        if self.theme == "light":
            out = out.replace(
                f'<meta name="theme-color" id="themeColorMeta" content="{WEB_SURFACE_DARK}">',
                f'<meta name="theme-color" id="themeColorMeta" content="{WEB_SURFACE_LIGHT}">',
                1,
            )
        return out.encode("utf-8")

    async def _send_error(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        headers: dict[str, str],
        path: str,
        message: str,
        *,
        json_error: bool = False,
    ) -> None:
        """Gửi lỗi dạng trang HTML tiếng Việt gọn khi mở bằng trình duyệt, hoặc JSON/text cho API."""
        accept = headers.get("accept", "").lower()
        wants_html = "text/html" in accept and not path.startswith("/api/")
        if wants_html:
            safe = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            page = (
                '<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                "<title>ZCL Teleport</title><style>"
                "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
                f"background:{WEB_SURFACE_LIGHT};color:#241E1A;margin:0;min-height:100vh;display:flex;"
                "align-items:center;justify-content:center;padding:20px;}"
                f"@media(prefers-color-scheme:dark){{body{{background:{WEB_SURFACE_DARK};color:#F8F6F0;}}"
                ".card{background:#2A2820;border-color:#4D4A3D;}}"
                ".card{max-width:380px;width:100%;background:#FFFFFF;border:1px solid #E6DFD5;"
                "border-radius:12px;padding:24px;text-align:center;line-height:1.5;}"
                "h1{font-size:1.1rem;margin:0 0 8px;}p{margin:0;font-size:0.94rem;opacity:0.85;}"
                '</style></head><body><div class="card"><h1>ZCL Teleport</h1>'
                f"<p>{safe}</p></div></body></html>"
            )
            await self._send_response(writer, status, "text/html; charset=utf-8", page.encode("utf-8"))
            return
        if json_error:
            await self._send_response(
                writer,
                status,
                "application/json; charset=utf-8",
                json.dumps({"ok": False, "error": message}, ensure_ascii=False).encode("utf-8"),
            )
            return
        await self._send_response(writer, status, "text/plain; charset=utf-8", f"{message}\n".encode())

    def resolve_upload_request(self, upload_id: str, accept: bool) -> bool:
        """Phản hồi yêu cầu gửi tệp đang chờ xác nhận từ người dùng."""
        fut = self._pending_uploads.pop(upload_id, None)
        if fut is None or fut.done():
            return False
        fut.set_result(bool(accept))
        self._last_activity = time.monotonic()
        return True

    @property
    def port(self) -> int:
        return self._port

    @property
    def active_clients(self) -> int:
        return len(self._sse_writers)

    def _notify_clients_changed(self) -> None:
        count = len(self._sse_writers)
        if count == self._last_notified_clients:
            return
        self._last_notified_clients = count
        if self.on_clients_changed:
            with contextlib.suppress(Exception):
                self.on_clients_changed(count)

    def _notify_peers_changed(self) -> None:
        if self.on_peers_changed:
            with contextlib.suppress(Exception):
                self.on_peers_changed(self._hub.list_online_peers())

    def _notify_files_updated(self, target_peer_id: str | None = None) -> None:
        if target_peer_id is not None:
            self._hub.send_to_peer(
                target_peer_id,
                "files_updated",
                {"files": self._get_files_meta(target_peer_id)},
            )
            return
        peer_writers: set[asyncio.StreamWriter] = set()
        for info in self._hub.list_online_peers():
            pid = str(info["id"])
            peer = self._hub.get_peer(pid)
            if peer is not None:
                peer_writers.update(peer.writers)
            self._hub.send_to_peer(pid, "files_updated", {"files": self._get_files_meta(pid)})
        # Gửi tới các SSE writer ẩn danh chưa gắn vào WebPeer (ví dụ client test thuần)
        if any(w not in peer_writers for w in self._sse_writers):
            frame = (
                "event: files_updated\n"
                f"data: {json.dumps({'files': self._get_files_meta(None)}, ensure_ascii=False)}\n\n"
            ).encode()
            for w in list(self._sse_writers):
                if w not in peer_writers and not w.is_closing():
                    with contextlib.suppress(Exception):
                        w.write(frame)

    def add_shared_file(
        self,
        path: Path,
        *,
        peer_id: str | None = None,
        precomputed_size: int | None = None,
        batch_id: str | None = None,
    ) -> str:
        """Đưa một tệp hoặc thư mục trên máy tính vào danh sách chia sẻ cho điện thoại tải về."""
        if path.is_file():
            is_dir = False
            size = precomputed_size if precomputed_size is not None else path.stat().st_size
        elif path.is_dir():
            is_dir = True
            size = precomputed_size if precomputed_size is not None else _safe_dir_size(path)
        else:
            raise FileNotFoundError(f"Tệp hoặc thư mục không tồn tại: {path}")

        file_id = hashlib.sha256(
            f"{path.name}:{size}:{time.time()}:{secrets.token_hex(4)}".encode()
        ).hexdigest()[:12]
        self.shared_files[file_id] = (path.name, path, size)
        self._shared_targets[file_id] = peer_id or None
        self._shared_created_at[file_id] = time.time()
        self._shared_batches[file_id] = batch_id or None
        if is_dir:
            self._shared_dirs.add(file_id)
        else:
            self._shared_dirs.discard(file_id)
        self._notify_files_updated(self._shared_targets[file_id])
        return file_id

    async def add_shared_file_async(
        self,
        path: Path,
        *,
        peer_id: str | None = None,
        batch_id: str | None = None,
    ) -> str:
        """Phiên bản bất đồng bộ: tính tổng dung lượng thư mục ngoài event loop."""
        if path.is_dir():
            size = await asyncio.to_thread(_safe_dir_size, path)
            return self.add_shared_file(path, peer_id=peer_id, precomputed_size=size, batch_id=batch_id)
        return self.add_shared_file(path, peer_id=peer_id, batch_id=batch_id)

    add_shared_path = add_shared_file

    def remove_shared_file(self, file_id: str) -> None:
        """Bỏ một tệp hoặc thư mục khỏi danh sách chia sẻ."""
        if file_id in self.shared_files:
            target = self._shared_targets.pop(file_id, None)
            del self.shared_files[file_id]
            self._shared_dirs.discard(file_id)
            self._shared_created_at.pop(file_id, None)
            self._shared_batches.pop(file_id, None)
            self._notify_files_updated(target)

    def _get_files_meta(self, peer_id: str | None = None) -> list[dict[str, Any]]:
        if self.scope in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY):
            return []
        result: list[dict[str, Any]] = []
        for fid, (name, _, size) in self.shared_files.items():
            if self._shared_targets.get(fid) not in (None, peer_id):
                continue
            is_dir = fid in self._shared_dirs
            mime = (mimetypes.guess_type(name)[0] or "").lower()
            is_img = (not is_dir) and mime.startswith("image/") and mime != "image/svg+xml"
            is_vid = (not is_dir) and (mime.startswith("video/") or is_video_name(name))
            is_med = (not is_dir) and (
                is_vid
                or mime
                in {
                    "video/mp4",
                    "video/webm",
                    "audio/mpeg",
                    "audio/ogg",
                    "audio/wav",
                    "audio/x-wav",
                    "audio/mp4",
                    "audio/aac",
                }
            )
            result.append(
                {
                    "id": fid,
                    "name": name,
                    "size": size,
                    "created_at": self._shared_created_at.get(fid, 0.0),
                    "batch_id": self._shared_batches.get(fid) or "",
                    "is_dir": is_dir,
                    "is_image": is_img,
                    "is_video": is_vid,
                    "is_media": is_med,
                    "is_pdf": (not is_dir) and name.lower().endswith(".pdf"),
                    "is_doc_preview": (not is_dir) and is_readable_document(name),
                    "file_kind": classify_file_kind(name, is_dir=is_dir),
                }
            )
        return result

    async def start(self, host: str = "0.0.0.0", port: int = 0) -> int:
        """Khởi động máy chủ HTTP trên cổng ngẫu nhiên hoặc chỉ định."""
        self._server = await asyncio.start_server(self._handle_client, host, port, limit=WEB_READER_LIMIT)
        sockets = self._server.sockets
        if not sockets:
            raise RuntimeError("Không thể gắn socket cho máy chủ Web khách")
        self._port = sockets[0].getsockname()[1]
        self._last_activity = time.monotonic()
        self._watchdog_task = asyncio.create_task(self._watchdog_loop())
        log.info("Máy chủ Web khách đã mở trên %s:%d", host, self._port)
        return self._port

    def push_text(self, text: str, *, peer_id: str | None = None) -> dict[str, Any]:
        """Máy tính gửi văn bản hoặc liên kết sang trình duyệt khách theo thời gian thực."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("văn bản không được rỗng")
        if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
            raise ValueError(f"văn bản vượt quá {MAX_TEXT_BYTES} byte")
        return self._append_text("host", text, peer_id=peer_id)

    def _get_texts_for(self, peer_id: str | None = None) -> list[dict[str, Any]]:
        return [m for m in self._texts if m.get("peer_id") in (None, peer_id)]

    def _get_uploads_for(self, peer_id: str | None = None) -> list[dict[str, Any]]:
        if not peer_id:
            return []
        return [u for u in self._uploads if u.get("peer_id") == peer_id]

    def _record_upload(
        self,
        *,
        peer_id: str,
        name: str,
        rel_path: str,
        size: int,
        batch_id: str | None = None,
    ) -> dict[str, Any]:
        self._upload_seq += 1
        item: dict[str, Any] = {
            "id": f"u{self._upload_seq}",
            "name": name,
            "rel_path": rel_path,
            "size": size,
            "created_at": round(time.time(), 3),
            "peer_id": peer_id,
            "batch_id": batch_id or None,
        }
        self._uploads.append(item)
        if len(self._uploads) > MAX_UPLOAD_HISTORY:
            del self._uploads[: len(self._uploads) - MAX_UPLOAD_HISTORY]
        return item

    def _delete_text(self, text_id: str, *, peer_id: str | None) -> tuple[int, str | None]:
        """Xóa tin nhắn văn bản nếu thuộc sở hữu của `peer_id`. Trả về `(status_code, error)`."""
        idx = next((i for i, m in enumerate(self._texts) if m.get("id") == text_id), -1)
        if idx < 0:
            return 404, "Không tìm thấy tin nhắn"
        item = self._texts[idx]
        owner = item.get("peer_id")
        if item.get("sender") == "host" or owner is None or not peer_id or owner != peer_id:
            return 403, "Không có quyền xóa tin nhắn này"
        del self._texts[idx]
        self._last_activity = time.monotonic()
        self._hub.send_to_peer(owner, "text_deleted", {"id": text_id})
        return 200, None

    def _append_text(self, sender: str, text: str, *, peer_id: str | None = None) -> dict[str, Any]:
        self._text_seq += 1
        item: dict[str, Any] = {
            "id": str(self._text_seq),
            "sender": sender,
            "text": text,
            "created_at": round(time.time(), 3),
            "peer_id": peer_id,
        }
        self._texts.append(item)
        if len(self._texts) > MAX_TEXT_HISTORY:
            del self._texts[: len(self._texts) - MAX_TEXT_HISTORY]
        self._last_activity = time.monotonic()
        if peer_id is not None:
            self._hub.send_to_peer(peer_id, "text_message", {"item": item})
        else:
            self._broadcast_event("text_message", {"item": item})
        return item

    def _consume_one_shot(self) -> None:
        if not self.one_shot or self._consumed:
            return
        self._consumed = True
        self._one_shot_in_progress = False
        self._one_shot_resumable_id = None
        self._broadcast_event("session_expired", {"reason": "one_shot"})
        if self.on_session_timeout:
            try:
                self.on_session_timeout()
            except Exception as e:
                log.error("Lỗi callback kết thúc one-shot: %s", e)
        if not self._closed and self._one_shot_task is None:
            self._one_shot_task = asyncio.create_task(self._stop_after_one_shot())

    async def _stop_after_one_shot(self) -> None:
        try:
            await asyncio.sleep(ONE_SHOT_STOP_DELAY)
            await self.stop()
        except asyncio.CancelledError:
            pass

    async def stop(self, *, reason: str = "closed") -> None:
        """Dừng máy chủ và đóng toàn bộ kết nối đang mở."""
        if self._closed:
            return
        self._closed = True

        current = asyncio.current_task()
        if self._one_shot_task and self._one_shot_task is not current:
            self._one_shot_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._one_shot_task

        if self._watchdog_task and self._watchdog_task is not current:
            self._watchdog_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._watchdog_task

        if self._server:
            self._server.close()

        for fut in list(self._pending_uploads.values()):
            if not fut.done():
                fut.set_result(False)
        self._pending_uploads.clear()

        # Báo ngay tới các trình duyệt đang mở trước khi đóng kết nối SSE
        if not self._consumed and self._sse_writers:
            self._broadcast_event("session_expired", {"reason": reason})
            for writer in list(self._sse_writers):
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(writer.drain(), timeout=0.15)

        # Đóng toàn bộ socket khách (gồm kết nối SSE giữ mở) trước wait_closed() của Python 3.12+
        for writer in list(self._active_connections):
            with contextlib.suppress(Exception):
                writer.close()
        for writer in list(self._active_connections):
            with contextlib.suppress(Exception):
                await asyncio.wait_for(writer.wait_closed(), timeout=0.5)
        self._active_connections.clear()
        self._sse_writers.clear()
        self._chunk_cache.clear()
        self._active_upload_cancels.clear()
        self._cleanup_resumable_uploads(expired_only=False)
        self._hub.cleanup_all()
        self._notify_clients_changed()

        if self._server:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._server.wait_closed(), timeout=1.0)
        log.info("Đã tắt máy chủ Web khách")

    def _cleanup_resumable_uploads(self, *, expired_only: bool = True) -> None:
        """Xóa các phiên upload phân mảnh đã hết hạn (hoặc toàn bộ khi đóng server)."""
        if not self._resumable_uploads:
            return
        now = time.monotonic()
        for uid in list(self._resumable_uploads.keys()):
            sess = self._resumable_uploads.get(uid)
            if sess is None:
                continue
            if expired_only and (now - sess.updated_at) < RESUMABLE_SESSION_TTL:
                continue
            if sess.lock.locked():
                continue
            self._resumable_uploads.pop(uid, None)
            if self._one_shot_resumable_id == uid:
                self._one_shot_resumable_id = None
                self._release_one_shot_claim()
            with contextlib.suppress(OSError):
                if sess.temp_path.exists():
                    sess.temp_path.unlink()

    async def _watchdog_loop(self) -> None:
        """Bộ đếm thời gian tự động hủy phiên sau thời hạn không hoạt động."""
        while not self._closed:
            step = 5.0
            if self.inactivity_timeout > 0:
                step = min(5.0, max(0.05, self.inactivity_timeout / 2.0))
            await asyncio.sleep(step)
            self._cleanup_resumable_uploads(expired_only=True)
            self._hub._prune_expired_buffers()
            if self.inactivity_timeout <= 0:
                continue
            if self._active_transfers > 0:
                self._last_activity = time.monotonic()
                self._warning_sent = False
                continue
            idle = time.monotonic() - self._last_activity
            remaining = self.inactivity_timeout - idle
            if remaining <= 0:
                log.info("Máy chủ Web khách hết hạn do không có kết nối sau %.0f giây", idle)
                if self.on_session_timeout:
                    try:
                        self.on_session_timeout()
                    except Exception as e:
                        log.error("Lỗi callback hết hạn phiên: %s", e)
                await self.stop(reason="timeout")
                break
            if remaining <= 120.0 and not self._warning_sent:
                self._warning_sent = True
                self._broadcast_event(
                    "session_warning",
                    {"remaining": int(remaining), "expires_at": self.expires_at()},
                )
            elif remaining > 120.0:
                self._warning_sent = False

    def _broadcast_event(self, event: str, data: dict[str, Any]) -> None:
        """Gửi thông báo Server-Sent Events tới các trình duyệt đang mở."""
        if not self._sse_writers:
            return
        payload = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()
        dead = []
        for writer in self._sse_writers:
            try:
                writer.write(payload)
            except Exception:
                dead.append(writer)
        for w in dead:
            self._sse_writers.discard(w)
        if dead:
            self._notify_clients_changed()

    async def _close_writer(
        self,
        writer: asyncio.StreamWriter,
        timeout: float = 0.5,
        *,
        reader: asyncio.StreamReader | None = None,
    ) -> None:
        """Đóng StreamWriter có giới hạn thời gian; quá hạn thì abort transport."""
        if reader is not None and not self._closed:
            with contextlib.suppress(Exception):
                if not writer.is_closing() and writer.can_write_eof():
                    # RFC 9112 §9.6: đóng nửa ghi (FIN) trước rồi rút bớt byte client đang gửi dở
                    # để tránh TCP RST xóa mất phản hồi HTTP khi từ chối sớm (vd: 403 upload).
                    writer.write_eof()
                    deadline = time.monotonic() + min(timeout, 0.5)
                    drained = 0
                    while drained < 65536:
                        remain = deadline - time.monotonic()
                        if remain <= 0:
                            break
                        try:
                            chunk = await asyncio.wait_for(reader.read(4096), timeout=remain)
                        except (TimeoutError, OSError):
                            break
                        if not chunk:
                            break
                        drained += len(chunk)
        with contextlib.suppress(Exception):
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=timeout)
            except TimeoutError:
                transport = getattr(writer, "transport", None)
                if transport is not None:
                    transport.abort()

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if len(self._active_connections) >= _MAX_CONCURRENT_CLIENTS:
            await self._send_response(
                writer,
                503,
                "text/plain; charset=utf-8",
                b"Too Many Connections\n",
                extra_headers={"Connection": "close"},
            )
            await self._close_writer(writer)
            return
        self._active_connections.add(writer)
        peer = writer.get_extra_info("peername")
        if not peer:
            await self._close_writer(writer)
            self._active_connections.discard(writer)
            return

        client_ip = peer[0]
        _configure_tcp_socket(writer.get_extra_info("socket"))
        set_limits = getattr(writer.transport, "set_write_buffer_limits", None)
        if callable(set_limits):
            with contextlib.suppress(Exception):
                set_limits(high=WEB_WRITE_HIGH, low=WEB_WRITE_LOW)
        try:
            ip_obj = ipaddress.ip_address(client_ip)
            # Chỉ chấp nhận kết nối từ mạng nội bộ, loopback hoặc dải CGNAT (100.64.0.0/10)
            is_cgnat = isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NETWORK
            if not (ip_obj.is_private or ip_obj.is_loopback or is_cgnat):
                log.warning("Từ chối kết nối ngoài mạng nội bộ từ IP: %s", client_ip)
                await self._send_response(
                    writer,
                    403,
                    "text/plain; charset=utf-8",
                    "Từ chối: Chỉ cho phép kết nối trong mạng nội bộ.\n".encode(),
                )
                return

            for req_idx in range(KEEP_ALIVE_MAX_REQUESTS):
                if self._closed or writer.is_closing():
                    break
                self._keep_alive_writers.discard(writer)
                header_timeout = _HTTP_HEADER_TIMEOUT if req_idx == 0 else KEEP_ALIVE_TIMEOUT

                # Đọc dòng yêu cầu đầu tiên và tiêu đề với giới hạn thời gian và số lượng
                try:
                    async with asyncio.timeout(header_timeout):
                        req_line_bytes = await reader.readline()
                        if not req_line_bytes:
                            break
                        req_line = req_line_bytes.decode("latin1", errors="replace").strip()
                        parts = req_line.split()
                        if len(parts) < 2:
                            await self._send_response(writer, 400, "text/plain", b"Bad Request\n")
                            break

                        method, raw_path = parts[0].upper(), parts[1]
                        http_ver = parts[2].upper() if len(parts) >= 3 else "HTTP/1.0"
                        parsed_url = urllib.parse.urlsplit(raw_path)
                        path = parsed_url.path
                        query = urllib.parse.parse_qs(parsed_url.query)

                        headers: dict[str, str] = {}
                        header_count = 0
                        header_bytes = len(req_line_bytes)
                        conflicting_cl = False
                        if header_bytes > _MAX_HTTP_HEADER_BYTES:
                            await self._send_response(
                                writer, 431, "text/plain", b"Request Header Too Large\n"
                            )
                            return
                        while True:
                            line_bytes = await reader.readline()
                            if not line_bytes or line_bytes in (b"\r\n", b"\n"):
                                break
                            header_count += 1
                            header_bytes += len(line_bytes)
                            if header_count > _MAX_HTTP_HEADERS or header_bytes > _MAX_HTTP_HEADER_BYTES:
                                await self._send_response(writer, 431, "text/plain", b"Too Many Headers\n")
                                return
                            line = line_bytes.decode("latin1", errors="replace").strip()
                            if ":" in line:
                                k, v = line.split(":", 1)
                                kl = k.strip().lower()
                                vl = v.strip()
                                if kl == "content-length" and kl in headers and headers[kl] != vl:
                                    conflicting_cl = True
                                headers[kl] = vl
                        if conflicting_cl or ("transfer-encoding" in headers and "content-length" in headers):
                            await self._send_response(
                                writer,
                                400,
                                "text/plain",
                                b"Bad Request\n",
                                extra_headers={"Connection": "close"},
                            )
                            break
                except TimeoutError:
                    break

                self._last_activity = time.monotonic()

                conn_hdr = headers.get("connection", "").lower()
                wants_keep_alive = (http_ver == "HTTP/1.1" and "close" not in conn_hdr) or (
                    http_ver == "HTTP/1.0" and "keep-alive" in conn_hdr
                )
                has_te = "transfer-encoding" in headers
                raw_cl_hdr = headers.get("content-length", "").strip()
                has_nonzero_cl = bool(raw_cl_hdr) and raw_cl_hdr != "0"
                allow_keep_alive = (
                    wants_keep_alive
                    and not has_te
                    and req_idx + 1 < KEEP_ALIVE_MAX_REQUESTS
                    and not self.one_shot
                    and (
                        (
                            method == "GET"
                            and not has_nonzero_cl
                            and (
                                path in _PUBLIC_STATIC
                                or path
                                in (
                                    "/bricolage.ttf",
                                    "/theme.css",
                                    "/hub.css",
                                    "/hub.js",
                                    "/api/info",
                                    "/api/texts",
                                    "/api/upload/status",
                                )
                                or path.startswith(("/api/download/", "/api/shared/", "/api/preview/"))
                            )
                        )
                        or (
                            method == "POST"
                            and path
                            in (
                                "/api/upload",
                                "/api/upload/init",
                                "/api/upload/chunk",
                                "/api/upload/finish",
                                "/api/upload/cancel",
                            )
                            and "content-length" in headers
                        )
                    )
                )
                if allow_keep_alive:
                    self._keep_alive_writers.add(writer)

                # Tài nguyên tĩnh công khai (logo, manifest, biểu tượng PWA & font tiêu đề)
                if method == "GET" and path in _PUBLIC_STATIC:
                    mime, payload_bytes = _PUBLIC_STATIC[path]
                    etag = self._etag_cache.get(path)
                    if etag is None:
                        etag = f'"{hashlib.sha256(payload_bytes).hexdigest()[:16]}"'
                        self._etag_cache[path] = etag
                    if headers.get("if-none-match", "").strip() == etag:
                        await self._send_response(
                            writer,
                            304,
                            mime,
                            b"",
                            extra_headers={"Cache-Control": "public, max-age=3600", "ETag": etag},
                        )
                    else:
                        await self._send_response(
                            writer,
                            200,
                            mime,
                            payload_bytes,
                            extra_headers={"Cache-Control": "public, max-age=3600", "ETag": etag},
                        )
                    if writer not in self._keep_alive_writers:
                        break
                    continue
                if method == "GET" and path == "/bricolage.ttf":
                    if self._font_bytes:
                        etag = self._etag_cache.get("/bricolage.ttf")
                        if etag is None:
                            etag = f'"{hashlib.sha256(self._font_bytes).hexdigest()[:16]}"'
                            self._etag_cache["/bricolage.ttf"] = etag
                        if headers.get("if-none-match", "").strip() == etag:
                            await self._send_response(
                                writer,
                                304,
                                "font/ttf",
                                b"",
                                extra_headers={"Cache-Control": "public, max-age=86400", "ETag": etag},
                            )
                        else:
                            await self._send_response(
                                writer,
                                200,
                                "font/ttf",
                                self._font_bytes,
                                extra_headers={"Cache-Control": "public, max-age=86400", "ETag": etag},
                            )
                    else:
                        await self._send_response(writer, 404, "text/plain", b"Not Found\n")
                    if writer not in self._keep_alive_writers:
                        break
                    continue

                # Xác thực qua PIN 6 số (khi có bật `pin`) hoặc kiểm tra token
                cookie_token = self._extract_cookie(headers, "teleport_token")
                if method == "POST" and path == "/api/auth" and self.pin is not None:
                    await self._handle_post_auth(client_ip, headers, reader, writer)
                    break

                if (
                    method == "GET"
                    and path in ("/", "/index.html")
                    and self.pin is not None
                    and "token" not in query
                ):
                    if self._is_ip_locked(client_ip):
                        log.warning("IP %s bị tạm khóa do nhập sai mã kết nối nhiều lần", client_ip)
                        await self._send_error(
                            writer,
                            429,
                            headers,
                            path,
                            "Bạn đã nhập sai mã kết nối quá nhiều lần. Vui lòng thử lại sau.",
                        )
                        break
                    if not self._token_matches(cookie_token):
                        if self._consumed:
                            await self._send_error(
                                writer,
                                410,
                                headers,
                                path,
                                "Phiên chỉ dùng 1 lượt đã kết thúc.",
                                json_error=True,
                            )
                            break
                        await self._send_response(
                            writer,
                            200,
                            "text/html; charset=utf-8",
                            self._inject_appearance(WEB_GUEST_PIN_HTML),
                            extra_headers={"Cache-Control": "no-store"},
                        )
                        break
                    req_token = cookie_token
                else:
                    req_token = query.get("token", [""])[0] or cookie_token

                auth_error = self._verify_client_auth(client_ip, req_token)
                if auth_error is not None:
                    if auth_error == 429:
                        log.warning("IP %s bị tạm khóa do nhập sai mã kết nối nhiều lần", client_ip)
                        await self._send_error(
                            writer,
                            429,
                            headers,
                            path,
                            "Bạn đã nhập sai mã kết nối quá nhiều lần. Vui lòng thử lại sau.",
                        )
                    else:
                        log.warning("Yêu cầu từ %s có mã token không hợp lệ hoặc bị thiếu", client_ip)
                        await self._send_error(
                            writer,
                            403,
                            headers,
                            path,
                            "Liên kết không hợp lệ hoặc đã hết hạn. Hãy quét lại mã QR trên máy chia sẻ.",
                        )
                    break

                # Xử lý các tuyến đường
                if method != "OPTIONS" and self._consumed:
                    await self._send_error(
                        writer,
                        410,
                        headers,
                        path,
                        "Phiên chỉ dùng 1 lượt đã kết thúc.",
                        json_error=True,
                    )
                    break

                peer_id = self._resolve_peer_id(headers)

                if method == "GET":
                    await self._handle_get(client_ip, peer_id, path, query, headers, reader, writer)
                elif method == "POST":
                    await self._handle_post(client_ip, peer_id, path, query, headers, reader, writer)
                elif method == "DELETE":
                    await self._handle_delete(client_ip, peer_id, path, headers, writer)
                elif method == "OPTIONS":
                    await self._send_response(
                        writer,
                        200,
                        "text/plain",
                        b"",
                        extra_headers={"Allow": "GET, POST, DELETE, OPTIONS"},
                    )
                else:
                    await self._send_response(writer, 405, "text/plain", b"Method Not Allowed\n")

                if (
                    writer in self._sse_writers
                    or writer not in self._keep_alive_writers
                    or self._consumed
                    or self._closed
                    or writer.is_closing()
                ):
                    break

        except Exception as e:
            log.error("Lỗi xử lý yêu cầu HTTP từ %s: %s", client_ip, e)
        finally:
            self._keep_alive_writers.discard(writer)
            if writer not in self._sse_writers:
                await self._close_writer(writer, reader=reader)
                self._active_connections.discard(writer)

    _extract_cookie = staticmethod(_auth._extract_cookie)
    _cookie_peer_id = staticmethod(_auth._cookie_peer_id)
    _resolve_peer_id = staticmethod(_auth._resolve_peer_id)
    _token_matches = _auth._token_matches
    _is_ip_locked = _auth._is_ip_locked
    _record_auth_failure = _auth._record_auth_failure
    _verify_client_auth = _auth._verify_client_auth
    _handle_post_auth = _auth._handle_post_auth
    _send_json = _auth._send_json
    _read_json_body = _auth._read_json_body
    _iter_request_body = _auth._iter_request_body
    _send_response = _auth._send_response

    _handle_get = _files._handle_get
    _serve_file_download = _files._serve_file_download
    _serve_zip_stream = _files._serve_zip_stream
    _resolve_upload_target = _files._resolve_upload_target
    _check_text_rate = _files._check_text_rate
    _handle_post_text = _files._handle_post_text
    _handle_post = _files._handle_post
    _handle_delete = _files._handle_delete
    _handle_resumable_init = _files._handle_resumable_init
    _handle_resumable_status = _files._handle_resumable_status
    _handle_resumable_chunk = _files._handle_resumable_chunk
    _handle_resumable_finish = _files._handle_resumable_finish
    _handle_resumable_cancel = _files._handle_resumable_cancel
    _resolve_unique_path = _files._resolve_unique_path

    _handle_hub_post = _hub._handle_hub_post
    _handle_relay_offer = _hub._handle_relay_offer
    _handle_relay_offer_group = _hub._handle_relay_offer_group
    _handle_relay_upload = _hub._handle_relay_upload
    _handle_relay_download = _hub._handle_relay_download
    _handle_relay_cancel = _hub._handle_relay_cancel
    _handle_relay_reoffer = _hub._handle_relay_reoffer
