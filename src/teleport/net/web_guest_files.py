"""Xử lý GET/POST tải xuống, tải lên, ZIP streaming và tin nhắn văn bản cho `WebGuestHttpServer`."""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import hashlib
import json
import logging
import mimetypes
import os
import secrets
import shutil
import struct
import time
import urllib.parse
import zlib
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO

from teleport.core.doc_preview import (
    MAX_PREVIEW_FILE_BYTES,
    MAX_TEXT_PREVIEW_BYTES,
    parse_document_preview,
)
from teleport.core.filenames import sanitize_filename, sanitize_rel_path
from teleport.net.web_guest_assets import WEB_GUEST_HTML
from teleport.net.web_guest_types import (
    _HOST_CACHE_CHUNK,
    _HTTP_BODY_READ_TIMEOUT,
    _MAX_TRACKED_AUTH_IPS,
    _ZIP_MAX_UINT32,
    CHUNK_SIZE,
    DOWNLOAD_PROGRESS_MIN_BYTES,
    DOWNLOAD_PROGRESS_MIN_INTERVAL,
    EXTEND_MIN_REMAINING_SECONDS,
    EXTEND_RATE_LIMIT_SECONDS,
    KEEP_ALIVE_MAX_REQUESTS,
    KEEP_ALIVE_TIMEOUT,
    MAX_RESUMABLE_CHUNK_BYTES,
    MAX_RESUMABLE_UPLOADS,
    MAX_TEXT_BYTES,
    RESUMABLE_CHUNK_SIZE,
    RESUMABLE_UPLOAD_THRESHOLD,
    TEXT_RATE_LIMIT_MAX,
    TEXT_RATE_LIMIT_WINDOW,
    UPLOAD_APPROVAL_TIMEOUT,
    UPLOAD_PROGRESS_MIN_BYTES,
    UPLOAD_PROGRESS_MIN_INTERVAL,
    WEB_WRITE_HIGH,
    GuestScope,
    ResumableUploadSession,
    _collect_zip_files,
    _dos_timestamp,
)
from teleport.net.web_hub_assets import WEB_HUB_CSS, WEB_HUB_JS


def _open_read_binary(path: Path) -> BinaryIO:
    return path.open("rb")


def _open_write_binary(path: Path) -> BinaryIO:
    return path.open("wb")


def _open_append_binary(path: Path) -> BinaryIO:
    return path.open("ab")


def _create_empty_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb"):
        pass


def _read_at_offset(fh: Any, offset: int, length: int) -> bytes:
    fh.seek(offset)
    return fh.read(length)


def _read_zip_chunk(fh: Any, length: int, crc: int) -> tuple[bytes, int]:
    chunk = fh.read(length)
    if not chunk:
        return b"", crc
    return chunk, zlib.crc32(chunk, crc)


def _write_and_hash(fh: Any, chunk: bytes, hasher: Any) -> None:
    fh.write(chunk)
    hasher.update(chunk)


def _scan_zip_entries(
    entries: list[tuple[str, Path]],
) -> tuple[list[tuple[str, Path, bytes, int, int, int]], int, int, int]:
    valid_entries: list[tuple[str, Path, bytes, int, int, int]] = []
    skipped_large = 0
    planned_offset = 0
    planned_cd = 0
    for arcname, file_path in entries:
        if not file_path.is_file():
            continue
        try:
            st = file_path.stat()
        except OSError:
            continue
        name_bytes = arcname.replace("\\", "/").encode("utf-8")
        local_len = 30 + len(name_bytes) + st.st_size + 16
        if (
            st.st_size > _ZIP_MAX_UINT32
            or planned_offset > _ZIP_MAX_UINT32
            or (planned_offset + local_len > _ZIP_MAX_UINT32)
        ):
            skipped_large += 1
            log.warning("Bỏ qua tệp vượt ngưỡng ZIP 32-bit trong luồng tải ZIP: %s", arcname)
            continue
        dos_time, dos_date = _dos_timestamp(st.st_mtime)
        valid_entries.append((arcname, file_path, name_bytes, st.st_size, dos_time, dos_date))
        planned_offset += local_len
        planned_cd += 46 + len(name_bytes)
    return valid_entries, skipped_large, planned_offset, planned_cd


if TYPE_CHECKING:
    from teleport.net.web_guest import WebGuestHttpServer

log = logging.getLogger("teleport.net.web_guest")

_INLINE_MEDIA_MIMES = frozenset(
    {
        "application/pdf",
        "video/mp4",
        "video/webm",
        "video/quicktime",
        "video/x-matroska",
        "audio/mpeg",
        "audio/ogg",
        "audio/wav",
        "audio/x-wav",
        "audio/mp4",
        "audio/aac",
    }
)
_SSE_KEEPALIVE_SEC = 25.0
_MAX_TREE_ITEMS = 1000


def _read_preview_payload(file_path: Path, filename: str) -> dict[str, object]:
    """(thread) Đọc tối đa dung lượng an toàn của tệp và giải mã sang JSON xem trước."""
    st = file_path.stat()
    ext = file_path.suffix.lower()
    is_ooxml = ext in (".docx", ".xlsx", ".xlsm", ".pptx")
    if is_ooxml and st.st_size > MAX_PREVIEW_FILE_BYTES:
        return {
            "kind": "unsupported",
            "title": filename,
            "error": "too_large",
            "truncated": False,
        }
    limit = MAX_PREVIEW_FILE_BYTES if is_ooxml else MAX_TEXT_PREVIEW_BYTES + 1
    with file_path.open("rb") as fh:
        raw = fh.read(limit)
    return parse_document_preview(filename, raw).to_dict()


def _is_safe_inline_mime(mime_type: str) -> bool:
    low = mime_type.lower()
    if low == "image/svg+xml":
        return False
    return low.startswith("image/") or low in _INLINE_MEDIA_MIMES


def _scan_shared_dir_tree(dir_path: Path) -> tuple[list[dict[str, object]], bool]:
    """(thread) Liệt kê file trong thư mục chia sẻ (tối đa 1000 mục, chặn symlink thoát gốc)."""
    root = dir_path.resolve()
    items: list[dict[str, object]] = []
    truncated = False
    for sub in sorted(dir_path.rglob("*")):
        try:
            if not sub.is_file():
                continue
            resolved = sub.resolve()
            if not resolved.is_relative_to(root):
                continue
            if len(items) >= _MAX_TREE_ITEMS:
                truncated = True
                break
            rel = sub.relative_to(dir_path).as_posix()
            size = sub.stat().st_size
        except OSError:
            continue
        mime = mimetypes.guess_type(sub.name)[0] or "application/octet-stream"
        low = mime.lower()
        items.append(
            {
                "rel_path": rel,
                "name": sub.name,
                "size": size,
                "mime": mime,
                "is_image": low.startswith("image/") and low != "image/svg+xml",
                "is_media": low in _INLINE_MEDIA_MIMES,
            }
        )
    return items, truncated


async def _send_static_asset(
    self: WebGuestHttpServer,
    key: str,
    content_type: str,
    raw_bytes: bytes,
    headers: dict[str, str],
    writer: asyncio.StreamWriter,
) -> None:
    etag = self._etag_cache.get(key)
    if etag is None:
        etag = f'"{hashlib.sha256(raw_bytes).hexdigest()[:16]}"'
        self._etag_cache[key] = etag
    if headers.get("if-none-match", "").strip() == etag:
        await self._send_response(
            writer,
            304,
            content_type,
            b"",
            extra_headers={
                "Cache-Control": "private, max-age=300",
                "ETag": etag,
                "Vary": "Accept-Encoding",
            },
        )
        return
    accept_enc = headers.get("accept-encoding", "").lower()
    if "gzip" in accept_enc:
        gz = self._gzip_cache.get(key)
        if gz is None:
            gz = gzip.compress(raw_bytes, compresslevel=6)
            self._gzip_cache[key] = gz
        await self._send_response(
            writer,
            200,
            content_type,
            gz,
            extra_headers={
                "Cache-Control": "private, max-age=300",
                "Content-Encoding": "gzip",
                "ETag": etag,
                "Vary": "Accept-Encoding",
            },
        )
        return
    await self._send_response(
        writer,
        200,
        content_type,
        raw_bytes,
        extra_headers={
            "Cache-Control": "private, max-age=300",
            "ETag": etag,
            "Vary": "Accept-Encoding",
        },
    )


async def _handle_get(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    path: str,
    query: dict[str, list[str]],
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    if path in ("/", "/index.html"):
        # Trả về giao diện web khách và cấp cookie định danh thiết bị
        self._hub.ensure_peer(peer_id, client_ip)
        body = self._inject_appearance(WEB_GUEST_HTML)
        extra_hdrs: dict[str, str] = {"Cache-Control": "no-store", "Vary": "Accept-Encoding"}
        if "gzip" in headers.get("accept-encoding", "").lower():
            body = gzip.compress(body, compresslevel=6)
            extra_hdrs["Content-Encoding"] = "gzip"
        await self._send_response(
            writer,
            200,
            "text/html; charset=utf-8",
            body,
            extra_headers=extra_hdrs,
            set_cookies=[
                f"teleport_peer={peer_id}; Path=/; HttpOnly; SameSite=Strict",
                f"teleport_token={self.token}; Path=/; HttpOnly; SameSite=Strict",
            ],
        )

    elif path == "/hub.css":
        await _send_static_asset(
            self, "hub.css", "text/css; charset=utf-8", WEB_HUB_CSS.encode("utf-8"), headers, writer
        )

    elif path == "/hub.js":
        await _send_static_asset(
            self,
            "hub.js",
            "application/javascript; charset=utf-8",
            WEB_HUB_JS.encode("utf-8"),
            headers,
            writer,
        )

    elif path == "/api/info":
        # Thông tin phiên và danh sách tệp + thiết bị cùng mạng
        peer = self._hub.ensure_peer(peer_id, client_ip)
        cookie_pid = self._cookie_peer_id(headers)
        data = {
            "session_id": self.session_id,
            "hub_enabled": self.scope is not GuestScope.DROP_ONLY,
            "device_name": self.device_name,
            "files": self._get_files_meta(cookie_pid),
            "scope": self.scope.value,
            "one_shot": self.one_shot,
            "auto_accept": self.auto_accept,
            "inactivity_timeout": self.inactivity_timeout,
            "expires_at": self.expires_at(),
            "remaining": self.remaining_seconds(),
            "texts": self._get_texts_for(cookie_pid),
            "theme": self.theme,
            "accent": self.accent,
            "peer_id": peer_id,
            "peer_name": peer.name,
            "peers": self._hub.list_peers_for(peer_id),
            "resumable_threshold": RESUMABLE_UPLOAD_THRESHOLD,
            "resumable_chunk_size": RESUMABLE_CHUNK_SIZE,
        }
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        await self._send_response(writer, 200, "application/json; charset=utf-8", body)

    elif path.startswith("/api/shared/") and path.endswith("/tree"):
        if self.scope in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY):
            await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
            return
        file_id = path[len("/api/shared/") : -len("/tree")].strip("/")
        if file_id not in self.shared_files or file_id not in self._shared_dirs:
            await self._send_response(writer, 404, "text/plain", b"Not Found\n")
            return
        target_pid = self._shared_targets.get(file_id)
        cookie_pid = self._cookie_peer_id(headers)
        if target_pid is not None and cookie_pid != target_pid:
            await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
            return
        folder_name, folder_path, _ = self.shared_files[file_id]
        if not folder_path.is_dir():
            await self._send_response(writer, 404, "text/plain", b"Directory Missing\n")
            return
        tree_items, truncated = await asyncio.to_thread(_scan_shared_dir_tree, folder_path)
        payload = json.dumps(
            {"id": file_id, "name": folder_name, "files": tree_items, "truncated": truncated},
            ensure_ascii=False,
        ).encode("utf-8")
        await self._send_response(writer, 200, "application/json; charset=utf-8", payload)

    elif path == "/api/texts":
        cookie_pid = self._cookie_peer_id(headers)
        body = json.dumps({"texts": self._get_texts_for(cookie_pid)}, ensure_ascii=False).encode("utf-8")
        await self._send_response(writer, 200, "application/json; charset=utf-8", body)

    elif path == "/api/upload/status":
        await self._handle_resumable_status(peer_id, query, headers, writer)

    elif path == "/api/download-zip":
        if self.scope in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY):
            await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
            return
        cookie_pid = self._cookie_peer_id(headers)
        raw_ids = query.get("ids", [""])[0].strip()
        wanted_ids: set[str] | None = None
        if raw_ids:
            wanted_ids = {part.strip() for part in raw_ids.split(",") if part.strip()}
        items = [
            (name, p, fid in self._shared_dirs)
            for fid, (name, p, _) in self.shared_files.items()
            if self._shared_targets.get(fid) in (None, cookie_pid)
            and (wanted_ids is None or fid in wanted_ids)
        ]
        if not items:
            await self._send_response(writer, 404, "text/plain", b"No Files Shared\n")
            return
        entries = await asyncio.to_thread(_collect_zip_files, items)
        if not entries:
            await self._send_response(writer, 404, "text/plain", b"No Files Available\n")
            return
        await self._serve_zip_stream("teleport-files.zip", entries, writer)
        self._consume_one_shot()

    elif path.startswith("/api/download/"):
        if self.scope in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY):
            await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
            return
        # Tải tệp hoặc thư mục xuống điện thoại
        file_id = path.split("/api/download/", 1)[1].strip("/")
        if file_id not in self.shared_files:
            await self._send_response(writer, 404, "text/plain", b"Not Found\n")
            return
        target_pid = self._shared_targets.get(file_id)
        cookie_pid = self._cookie_peer_id(headers)
        if target_pid is not None and cookie_pid != target_pid:
            await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
            return

        filename, file_path, file_size = self.shared_files[file_id]
        inline_req = query.get("inline", [""])[0] == "1"
        subpath_raw = query.get("subpath", [""])[0].strip()
        if file_id in self._shared_dirs:
            if not file_path.is_dir():
                await self._send_response(writer, 404, "text/plain", b"Directory Missing\n")
                return
            if subpath_raw:
                clean_sub = urllib.parse.unquote(subpath_raw).replace("\\", "/").lstrip("/")
                if ".." in clean_sub.split("/") or "\x00" in clean_sub:
                    await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
                    return
                dir_root = file_path.resolve()
                candidate = (file_path / clean_sub).resolve()
                if not candidate.is_relative_to(dir_root) or not candidate.is_file():
                    await self._send_response(writer, 404, "text/plain", b"File Missing\n")
                    return
                sub_mime = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
                is_inline = inline_req and _is_safe_inline_mime(sub_mime)
                await self._serve_file_download(
                    candidate,
                    candidate.name,
                    candidate.stat().st_size,
                    headers,
                    writer,
                    inline=is_inline,
                    file_id=file_id,
                    peer_id=cookie_pid or peer_id,
                )
                if not is_inline:
                    self._consume_one_shot()
                return
            entries = await asyncio.to_thread(_collect_zip_files, [(filename, file_path, True)])
            if not entries:
                await self._send_response(writer, 404, "text/plain", b"Empty Directory\n")
                return
            zip_name = f"{sanitize_filename(filename)}.zip"
            await self._serve_zip_stream(zip_name, entries, writer)
            self._consume_one_shot()
            return

        if not file_path.is_file():
            await self._send_response(writer, 404, "text/plain", b"File Missing\n")
            return

        mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        is_inline_media = inline_req and _is_safe_inline_mime(mime_type)
        await self._serve_file_download(
            file_path,
            filename,
            file_size,
            headers,
            writer,
            inline=is_inline_media,
            file_id=file_id,
            peer_id=cookie_pid or peer_id,
        )
        if not is_inline_media:
            self._consume_one_shot()

    elif path.startswith("/api/preview/"):
        if self.scope in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY):
            await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
            return
        file_id = path.split("/api/preview/", 1)[1].strip("/")
        if file_id not in self.shared_files or file_id in self._shared_dirs:
            await self._send_response(writer, 404, "text/plain", b"Not Found\n")
            return
        target_pid = self._shared_targets.get(file_id)
        cookie_pid = self._cookie_peer_id(headers)
        if target_pid is not None and cookie_pid != target_pid:
            await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
            return
        filename, file_path, _ = self.shared_files[file_id]
        if not file_path.is_file():
            await self._send_response(writer, 404, "text/plain", b"File Missing\n")
            return
        try:
            preview_data = await asyncio.to_thread(_read_preview_payload, file_path, filename)
        except OSError:
            await self._send_response(writer, 500, "text/plain", b"Preview Error\n")
            return
        await self._send_json(writer, 200, preview_data)

    elif path.startswith("/api/relay/download/"):
        if self.scope is GuestScope.DROP_ONLY:
            await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
            return
        relay_id = path.split("/api/relay/download/", 1)[1].strip("/")
        await self._handle_relay_download(relay_id, peer_id, writer)

    elif path == "/api/events":
        # Server-Sent Events: gửi HTTP header và `init` trước khi gắn vào Hub để tránh
        # broadcast_peers ghi khung SSE đè lên trước dòng trạng thái HTTP/1.1 200 OK.
        peer = self._hub.ensure_peer(peer_id, client_ip)
        header_lines = [
            "HTTP/1.1 200 OK",
            "Content-Type: text/event-stream",
            "Cache-Control: no-cache",
            "Connection: keep-alive",
            "X-Content-Type-Options: nosniff",
            "Referrer-Policy: no-referrer",
            "\r\n",
        ]
        writer.write("\r\n".join(header_lines).encode("latin1"))
        await writer.drain()

        cookie_pid = self._cookie_peer_id(headers)
        # Gửi dữ liệu khởi tạo (gồm danh sách các thiết bị khác đang mở)
        init_data = json.dumps(
            {
                "session_id": self.session_id,
                "hub_enabled": self.scope is not GuestScope.DROP_ONLY,
                "device_name": self.device_name,
                "files": self._get_files_meta(cookie_pid),
                "scope": self.scope.value,
                "one_shot": self.one_shot,
                "auto_accept": self.auto_accept,
                "inactivity_timeout": self.inactivity_timeout,
                "expires_at": self.expires_at(),
                "remaining": self.remaining_seconds(),
                "theme": self.theme,
                "accent": self.accent,
                "texts": self._get_texts_for(cookie_pid),
                "peer_id": peer_id,
                "peer_name": peer.name,
                "peers": self._hub.list_peers_for(peer_id),
            },
            ensure_ascii=False,
        )
        writer.write(f"event: init\ndata: {init_data}\n\n".encode())
        await writer.drain()

        self._sse_writers.add(writer)
        self._hub.attach_sse(peer_id, client_ip, writer)
        self._notify_clients_changed()
        self._notify_peers_changed()

        # Giữ kết nối mở, gửi keepalive SSE mỗi 25s để tránh proxy/mobile cắt nhầm
        try:
            while not self._closed:
                try:
                    chunk = await asyncio.wait_for(reader.read(1), timeout=_SSE_KEEPALIVE_SEC)
                except TimeoutError:
                    writer.write(b": keepalive\n\n")
                    await writer.drain()
                    continue
                if not chunk:
                    break
        except (asyncio.CancelledError, OSError):
            pass
        finally:
            self._sse_writers.discard(writer)
            self._hub.detach_sse(peer_id, writer)
            self._notify_clients_changed()
            self._notify_peers_changed()
            await self._close_writer(writer)
            self._active_connections.discard(writer)

    else:
        await self._send_response(writer, 404, "text/plain", b"Not Found\n")


async def _serve_file_download(
    self: WebGuestHttpServer,
    path: Path,
    filename: str,
    size: int,
    headers: dict[str, str],
    writer: asyncio.StreamWriter,
    *,
    inline: bool = False,
    file_id: str = "",
    peer_id: str = "",
) -> None:
    """Phục vụ tải tệp xuống kèm hỗ trợ HTTP Range ngắt quãng (đọc đĩa ngoài event loop)."""
    st = await asyncio.to_thread(os.stat, path)
    size = st.st_size
    etag = f'"{st.st_mtime_ns:x}-{size:x}"'
    range_header = headers.get("range", "")
    if_range = headers.get("if-range", "").strip()
    start = 0
    end = size - 1

    is_range = False
    allow_range = not if_range or if_range == etag
    if allow_range and range_header.startswith("bytes="):
        spec = range_header[6:].strip()
        if spec and "," not in spec and "-" in spec:
            left_s, right_s = spec.split("-", 1)
            left_s = left_s.strip()
            right_s = right_s.strip()
            try:
                if not left_s and right_s:
                    # Suffix range: bytes=-N (N byte cuối cùng)
                    suffix = int(right_s)
                    if suffix > 0 and size > 0:
                        req_start = max(0, size - suffix)
                        req_end = size - 1
                        start, end = req_start, req_end
                        is_range = True
                elif left_s:
                    req_start = int(left_s)
                    req_end = int(right_s) if right_s else (size - 1)
                    if req_start < 0 or (right_s and req_end < req_start):
                        pass
                    elif size == 0 or req_start >= size:
                        await self._send_response(
                            writer,
                            416,
                            "text/plain; charset=utf-8",
                            b"Range Not Satisfiable\n",
                            extra_headers={"Content-Range": f"bytes */{size}"},
                        )
                        return
                    else:
                        start = req_start
                        end = min(req_end, size - 1)
                        is_range = True
            except ValueError:
                pass

    content_length = max(0, end - start + 1)
    mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    ascii_filename = urllib.parse.quote(filename)
    disp = "inline" if inline else "attachment"
    cd_val = f"{disp}; filename=\"{ascii_filename}\"; filename*=UTF-8''{ascii_filename}"

    status_line = "HTTP/1.1 206 Partial Content" if is_range else "HTTP/1.1 200 OK"
    resp_headers = [
        status_line,
        f"Content-Type: {mime_type}",
        f"Content-Length: {content_length}",
        f"Content-Disposition: {cd_val}",
        f"ETag: {etag}",
        "Accept-Ranges: bytes",
        "X-Content-Type-Options: nosniff",
        "Referrer-Policy: no-referrer",
    ]
    if inline:
        resp_headers.append("Cache-Control: private, max-age=300")
        resp_headers.append("X-Frame-Options: SAMEORIGIN")
    if is_range:
        resp_headers.append(f"Content-Range: bytes {start}-{end}/{size}")
    if writer in self._keep_alive_writers:
        resp_headers.append("Connection: keep-alive")
        resp_headers.append(f"Keep-Alive: timeout={int(KEEP_ALIVE_TIMEOUT)}, max={KEEP_ALIVE_MAX_REQUESTS}")
    else:
        resp_headers.append("Connection: close")
    resp_headers.append("\r\n")

    writer.write("\r\n".join(resp_headers).encode("latin1"))
    await writer.drain()

    # Đọc qua cache khối 256 KiB dùng chung (<= 8 MiB) ngoài event loop, kèm đọc trước 1 khối
    # song song với `writer.drain()` để giữ đầy đường ống TCP trên LAN tốc độ cao.
    path_key = str(path)
    fh: Any = None
    ahead_idx: int | None = None
    ahead_key: tuple[str, int, int, int] | None = None
    ahead_task: asyncio.Task[bytes] | None = None
    self._active_transfers += 1
    track_dl = (not inline) and bool(file_id)
    sent_bytes = 0
    last_dl_t = time.monotonic()
    last_dl_bytes = 0
    if track_dl and self.on_download_start is not None:
        with contextlib.suppress(Exception):
            self.on_download_start(file_id, filename, peer_id, content_length)
    try:
        pos = start
        while pos <= end and not self._closed:
            chunk_idx = pos // _HOST_CACHE_CHUNK
            cache_key = (path_key, st.st_mtime_ns, st.st_size, chunk_idx)
            blk = self._chunk_cache.get(cache_key)
            if blk is None:
                if ahead_task is not None and ahead_idx == chunk_idx:
                    blk = await ahead_task
                    ahead_task = None
                    ahead_idx = None
                    ahead_key = None
                else:
                    if ahead_task is not None:
                        with contextlib.suppress(Exception):
                            await ahead_task
                        ahead_task = None
                        ahead_idx = None
                        ahead_key = None
                    if fh is None:
                        fh = await asyncio.to_thread(_open_read_binary, path)
                    c_start = chunk_idx * _HOST_CACHE_CHUNK
                    c_len = min(_HOST_CACHE_CHUNK, max(0, st.st_size - c_start))
                    blk = await asyncio.to_thread(_read_at_offset, fh, c_start, c_len)
                if not blk:
                    break
                self._chunk_cache.put(cache_key, blk)
            offset = pos - (chunk_idx * _HOST_CACHE_CHUNK)
            take = min(len(blk) - offset, end - pos + 1)
            if take <= 0:
                break
            next_pos = pos + take
            # Đẩy đọc trước khối kế tiếp song song với pha đẩy mạng của khối hiện tại.
            if next_pos <= end and ahead_task is None and not self._closed:
                nxt_idx = next_pos // _HOST_CACHE_CHUNK
                if nxt_idx != chunk_idx:
                    nxt_key = (path_key, st.st_mtime_ns, st.st_size, nxt_idx)
                    if self._chunk_cache.get(nxt_key) is None:
                        if fh is None:
                            fh = await asyncio.to_thread(_open_read_binary, path)
                        n_start = nxt_idx * _HOST_CACHE_CHUNK
                        n_len = min(_HOST_CACHE_CHUNK, max(0, st.st_size - n_start))
                        if n_len > 0:
                            ahead_idx = nxt_idx
                            ahead_key = nxt_key
                            ahead_task = asyncio.create_task(
                                asyncio.to_thread(_read_at_offset, fh, n_start, n_len)
                            )
            payload: bytes | memoryview = (
                blk if (offset == 0 and take == len(blk)) else memoryview(blk)[offset : offset + take]
            )
            writer.write(payload)
            if writer.transport.get_write_buffer_size() >= WEB_WRITE_HIGH:
                await writer.drain()
            self._last_activity = time.monotonic()
            sent_bytes += take
            if track_dl and self.on_download_progress is not None:
                now_dl = time.monotonic()
                if (now_dl - last_dl_t) >= DOWNLOAD_PROGRESS_MIN_INTERVAL or (
                    sent_bytes - last_dl_bytes
                ) >= DOWNLOAD_PROGRESS_MIN_BYTES:
                    last_dl_t = now_dl
                    last_dl_bytes = sent_bytes
                    with contextlib.suppress(Exception):
                        self.on_download_progress(file_id, peer_id, sent_bytes, content_length)
            pos = next_pos
        if not self._closed and not writer.is_closing():
            await writer.drain()
        if pos <= end:
            self._keep_alive_writers.discard(writer)
        elif track_dl and self.on_download_complete is not None:
            with contextlib.suppress(Exception):
                self.on_download_complete(file_id, filename, peer_id, sent_bytes)
    finally:
        self._active_transfers = max(0, self._active_transfers - 1)
        if ahead_task is not None:
            with contextlib.suppress(BaseException):
                prefetched = await ahead_task
                if prefetched and ahead_key is not None:
                    self._chunk_cache.put(ahead_key, prefetched)
        if fh is not None:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(fh.close)


async def _serve_zip_stream(
    self: WebGuestHttpServer,
    zip_filename: str,
    entries: list[tuple[str, Path]],
    writer: asyncio.StreamWriter,
) -> None:
    """Đóng gói và truyền phát nhiều tệp dưới dạng luồng ZIP STORE với RAM O(1) và Content-Length đúng."""
    self._keep_alive_writers.discard(writer)
    valid_entries, skipped_large, planned_offset, planned_cd = await asyncio.to_thread(
        _scan_zip_entries, entries
    )

    total_zip_bytes = planned_offset + planned_cd + 22
    ascii_filename = urllib.parse.quote(zip_filename)
    cd_val = f"attachment; filename=\"{ascii_filename}\"; filename*=UTF-8''{ascii_filename}"
    resp_headers = [
        "HTTP/1.1 200 OK",
        "Content-Type: application/zip",
        f"Content-Length: {total_zip_bytes}",
        f"Content-Disposition: {cd_val}",
        "Cache-Control: no-store",
        "Connection: close",
    ]
    if skipped_large:
        resp_headers.append(f"X-Teleport-Zip-Skipped: {skipped_large}")
    resp_headers.append("\r\n")
    writer.write("\r\n".join(resp_headers).encode("latin1"))
    await writer.drain()

    offset = 0
    central_dir_records: list[bytes] = []

    for _arcname, file_path, name_bytes, expected_size, dos_time, dos_date in valid_entries:
        if self._closed:
            break
        header_offset = offset

        local_hdr = (
            struct.pack(
                "<4sHHHHHIIIHH",
                b"PK\x03\x04",
                20,
                0x0808,
                0,
                dos_time,
                dos_date,
                0,
                0,
                0,
                len(name_bytes),
                0,
            )
            + name_bytes
        )
        writer.write(local_hdr)
        offset += len(local_hdr)

        crc = 0
        file_size = 0
        fh_zip = await asyncio.to_thread(_open_read_binary, file_path)
        next_read_task: asyncio.Task[tuple[bytes, int]] | None = None
        self._active_transfers += 1
        try:
            if not self._closed and expected_size > 0:
                first_read = min(CHUNK_SIZE, expected_size)
                next_read_task = asyncio.create_task(
                    asyncio.to_thread(_read_zip_chunk, fh_zip, first_read, 0)
                )
            while not self._closed and next_read_task is not None:
                chunk, chunk_crc = await next_read_task
                next_read_task = None
                if not chunk:
                    break
                file_size += len(chunk)
                offset += len(chunk)
                crc = chunk_crc
                if not self._closed and file_size < expected_size:
                    to_read = min(CHUNK_SIZE, expected_size - file_size)
                    next_read_task = asyncio.create_task(
                        asyncio.to_thread(_read_zip_chunk, fh_zip, to_read, crc)
                    )
                writer.write(chunk)
                self._last_activity = time.monotonic()
                if writer.transport.get_write_buffer_size() >= WEB_WRITE_HIGH:
                    await writer.drain()
        finally:
            self._active_transfers = max(0, self._active_transfers - 1)
            if next_read_task is not None:
                with contextlib.suppress(BaseException):
                    await next_read_task
            with contextlib.suppress(Exception):
                await asyncio.to_thread(fh_zip.close)
                self._last_activity = time.monotonic()

        crc &= _ZIP_MAX_UINT32
        data_desc = struct.pack("<4sIII", b"PK\x07\x08", crc, file_size, file_size)
        writer.write(data_desc)
        if writer.transport.get_write_buffer_size() >= CHUNK_SIZE:
            await writer.drain()
        offset += len(data_desc)

        cd_record = (
            struct.pack(
                "<4sHHHHHHIIIHHHHHII",
                b"PK\x01\x02",
                20,
                20,
                0x0808,
                0,
                dos_time,
                dos_date,
                crc,
                file_size,
                file_size,
                len(name_bytes),
                0,
                0,
                0,
                0,
                0,
                header_offset,
            )
            + name_bytes
        )
        central_dir_records.append(cd_record)

    cd_offset = offset
    cd_size = 0
    for rec in central_dir_records:
        writer.write(rec)
        cd_size += len(rec)
    await writer.drain()

    entry_count = len(central_dir_records)
    eocd = struct.pack(
        "<4sHHHHIIH",
        b"PK\x05\x06",
        0,
        0,
        entry_count,
        entry_count,
        cd_size,
        cd_offset,
        0,
    )
    writer.write(eocd)
    await writer.drain()


def _resolve_upload_target(
    self: WebGuestHttpServer,
    raw_filename: str,
    raw_rel_path: str,
    *,
    base_dir: Path | None = None,
) -> tuple[str, Path]:
    """Làm sạch tên tệp / đường dẫn tương đối và chọn đường dẫn đích an toàn không ghi đè."""
    target_dir = base_dir or self.upload_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    upload_root = target_dir.resolve()
    if raw_rel_path.strip():
        unquoted = urllib.parse.unquote(raw_rel_path).replace("\\", "/")
        clean_rel = sanitize_rel_path(unquoted)
        parts = clean_rel.split("/")
        if len(parts) >= 2:
            target_parent = target_dir.joinpath(*parts[:-1])
            if not target_parent.resolve().is_relative_to(upload_root):
                raise ValueError("Đường dẫn lưu trữ vượt ngoài thư mục nhận")
            target_parent.mkdir(parents=True, exist_ok=True)
            final_path = self._resolve_unique_path(target_parent / parts[-1])
            display_name = f"{'/'.join(parts[:-1])}/{final_path.name}"
            return display_name, final_path
        filename = parts[0]
    else:
        filename = sanitize_filename(urllib.parse.unquote(raw_filename))

    final_path = self._resolve_unique_path(target_dir / filename)
    return final_path.name, final_path


def _check_text_rate(self: WebGuestHttpServer, client_ip: str) -> bool:
    now = time.monotonic()
    cutoff = now - TEXT_RATE_LIMIT_WINDOW
    recent = [ts for ts in self._text_rate.get(client_ip, ()) if ts >= cutoff]
    if len(recent) >= TEXT_RATE_LIMIT_MAX:
        self._text_rate[client_ip] = recent
        return False
    recent.append(now)
    if len(self._text_rate) >= _MAX_TRACKED_AUTH_IPS and client_ip not in self._text_rate:
        oldest = next(iter(self._text_rate))
        del self._text_rate[oldest]
    self._text_rate[client_ip] = recent
    return True


async def _handle_post_text(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    if not self._check_text_rate(client_ip):
        await self._send_response(
            writer,
            429,
            "application/json; charset=utf-8",
            json.dumps({"ok": False, "error": "Gửi văn bản quá nhanh"}, ensure_ascii=False).encode("utf-8"),
        )
        return

    try:
        content_length = int(headers.get("content-length", "0"))
    except ValueError:
        await self._send_response(writer, 400, "text/plain", b"Invalid Content-Length\n")
        return
    if content_length <= 0:
        await self._send_response(writer, 400, "text/plain", b"Empty body\n")
        return
    if content_length > MAX_TEXT_BYTES + 1024:
        await self._send_response(
            writer,
            413,
            "application/json; charset=utf-8",
            json.dumps({"ok": False, "error": "Văn bản vượt quá giới hạn 64 KiB"}, ensure_ascii=False).encode(
                "utf-8"
            ),
        )
        return

    try:
        raw_body = await reader.readexactly(content_length)
    except asyncio.IncompleteReadError:
        await self._send_response(writer, 400, "text/plain", b"Incomplete body\n")
        return

    content_type = headers.get("content-type", "").lower()
    text: str
    if "application/json" in content_type:
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            await self._send_response(writer, 400, "text/plain", b"Invalid JSON\n")
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
            await self._send_response(writer, 400, "text/plain", b"Missing text field\n")
            return
        text = payload["text"]
    else:
        try:
            text = raw_body.decode("utf-8")
        except UnicodeDecodeError:
            await self._send_response(writer, 400, "text/plain", b"Invalid UTF-8\n")
            return

    if not text.strip():
        await self._send_response(writer, 400, "text/plain", b"Blank text\n")
        return
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        await self._send_response(
            writer,
            413,
            "application/json; charset=utf-8",
            json.dumps({"ok": False, "error": "Văn bản vượt quá giới hạn 64 KiB"}, ensure_ascii=False).encode(
                "utf-8"
            ),
        )
        return

    cookie_pid = self._cookie_peer_id(headers)
    item = self._append_text("guest", text, peer_id=cookie_pid)
    if self.on_text_received:
        try:
            self.on_text_received(text)
        except Exception as e:
            log.error("Lỗi callback nhận văn bản từ khách: %s", e)
    if self.on_peer_text_received:
        peer_obj = self._hub.get_peer(cookie_pid or peer_id)
        peer_name = peer_obj.name if peer_obj is not None else client_ip
        try:
            self.on_peer_text_received(cookie_pid or peer_id, peer_name, text)
        except Exception as e:
            log.error("Lỗi callback nhận văn bản theo thiết bị: %s", e)

    body = json.dumps({"ok": True, "item": item}, ensure_ascii=False).encode("utf-8")
    await self._send_response(writer, 200, "application/json; charset=utf-8", body)


async def _handle_post(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    path: str,
    query: dict[str, list[str]],
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    if (
        path
        in (
            "/api/upload",
            "/api/upload/init",
            "/api/upload/chunk",
            "/api/upload/finish",
            "/api/upload/cancel",
            "/api/text",
        )
        and self.scope is GuestScope.SEND_ONLY
    ):
        await self._send_response(writer, 403, "text/plain; charset=utf-8", b"Forbidden\n")
        return
    if path == "/api/session/extend":
        rem = self.remaining_seconds()
        if rem is None:
            await self._send_json(
                writer,
                400,
                {"ok": False, "error": "Phiên này không đặt giới hạn tự tắt."},
            )
            return
        if rem > EXTEND_MIN_REMAINING_SECONDS:
            await self._send_json(
                writer,
                400,
                {"ok": False, "error": "Chỉ có thể gia hạn khi phiên còn dưới 5 phút."},
            )
            return
        now = time.monotonic()
        last_ext = self._extend_rate.get(client_ip, 0.0)
        if last_ext > 0.0 and (now - last_ext) < EXTEND_RATE_LIMIT_SECONDS:
            retry_after = max(1, int(EXTEND_RATE_LIMIT_SECONDS - (now - last_ext)))
            await self._send_response(
                writer,
                429,
                "application/json; charset=utf-8",
                json.dumps(
                    {
                        "ok": False,
                        "error": "Vui lòng đợi một lát trước khi gia hạn tiếp.",
                        "retry_after": retry_after,
                    },
                    ensure_ascii=False,
                ).encode("utf-8"),
                extra_headers={"Retry-After": str(retry_after)},
            )
            return
        if len(self._extend_rate) >= _MAX_TRACKED_AUTH_IPS:
            self._extend_rate.clear()
        self._extend_rate[client_ip] = now
        payload = self.extend_session(600.0)
        await self._send_json(writer, 200, payload)
        return
    if path == "/api/upload/init":
        await self._handle_resumable_init(client_ip, peer_id, headers, reader, writer)
        return
    if path == "/api/upload/chunk":
        await self._handle_resumable_chunk(client_ip, peer_id, query, headers, reader, writer)
        return
    if path == "/api/upload/finish":
        await self._handle_resumable_finish(client_ip, peer_id, query, headers, reader, writer)
        return
    if path == "/api/upload/cancel":
        await self._handle_resumable_cancel(peer_id, query, headers, reader, writer)
        return
    if path == "/api/text":
        await self._handle_post_text(client_ip, peer_id, headers, reader, writer)
        return
    if path.startswith("/api/peers/"):
        await self._handle_hub_post(client_ip, peer_id, path, headers, reader, writer)
        return
    if path.startswith("/api/relay/") and self.scope is GuestScope.DROP_ONLY:
        await self._send_json(
            writer,
            403,
            {"ok": False, "error": "Chế độ phòng thu tệp không hỗ trợ chuyển tiếp giữa các khách"},
        )
        return
    if path == "/api/relay/offer":
        await self._handle_relay_offer(client_ip, peer_id, headers, reader, writer)
        return
    if path == "/api/relay/offer-group":
        await self._handle_relay_offer_group(client_ip, peer_id, headers, reader, writer)
        return
    if path == "/api/relay/reoffer":
        await self._handle_relay_reoffer(peer_id, headers, reader, writer)
        return
    if path.startswith("/api/relay/upload/"):
        relay_id = path.split("/api/relay/upload/", 1)[1].strip("/")
        await self._handle_relay_upload(relay_id, peer_id, headers, reader, writer)
        return
    if path.startswith("/api/relay/cancel/"):
        relay_id = path.split("/api/relay/cancel/", 1)[1].strip("/")
        await self._handle_relay_cancel(relay_id, peer_id, writer)
        return
    if path != "/api/upload":
        await self._send_response(writer, 404, "text/plain", b"Not Found\n")
        return

    raw_filename = query.get("name", [""])[0] or headers.get("x-filename", "")
    if not raw_filename:
        raw_filename = f"guest_upload_{int(time.time())}.bin"
    raw_rel_path = query.get("rel_path", [""])[0] or headers.get("x-rel-path", "")

    try:
        content_length = int(headers.get("content-length", "0"))
    except ValueError:
        await self._send_response(writer, 400, "text/plain", b"Invalid Content-Length\n")
        return
    if content_length < 0:
        await self._send_response(writer, 400, "text/plain", b"Invalid Content-Length\n")
        return

    cookie_pid = self._cookie_peer_id(headers) or peer_id
    target_dir = self.upload_dir_for(cookie_pid)
    target_dir.mkdir(parents=True, exist_ok=True)

    if content_length > 0:
        try:
            free_bytes = shutil.disk_usage(target_dir).free
        except OSError:
            free_bytes = content_length
        if free_bytes < content_length:
            await self._send_response(
                writer,
                507,
                "application/json; charset=utf-8",
                json.dumps({"ok": False, "error": "Không đủ chỗ trống trên ổ đĩa"}).encode("utf-8"),
            )
            return

    try:
        display_name, final_path = self._resolve_upload_target(
            raw_filename, raw_rel_path, base_dir=target_dir
        )
    except ValueError as e:
        await self._send_response(
            writer,
            400,
            "application/json; charset=utf-8",
            json.dumps({"ok": False, "error": str(e)}).encode("utf-8"),
        )
        return

    if not self.auto_accept:
        peer_obj = self._hub.get_peer(cookie_pid)
        peer_name = peer_obj.name if peer_obj is not None else client_ip
        if self.on_upload_request is None:
            await self._send_response(
                writer,
                403,
                "application/json; charset=utf-8",
                json.dumps(
                    {"ok": False, "error": "Người nhận đã tắt tự động nhận file"},
                    ensure_ascii=False,
                ).encode("utf-8"),
                extra_headers={"Connection": "close"},
            )
            await self._close_writer(writer, reader=reader)
            return

        upload_id = secrets.token_hex(8)
        fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pending_uploads[upload_id] = fut
        try:
            self.on_upload_request(upload_id, cookie_pid, peer_name, display_name, content_length)
        except Exception as e:
            log.error("Lỗi callback yêu cầu nhận tệp: %s", e)

        try:
            accepted = await asyncio.wait_for(fut, timeout=UPLOAD_APPROVAL_TIMEOUT)
        except TimeoutError:
            await self._send_response(
                writer,
                408,
                "application/json; charset=utf-8",
                json.dumps(
                    {"ok": False, "error": "Quá thời gian chờ xác nhận"},
                    ensure_ascii=False,
                ).encode("utf-8"),
                extra_headers={"Connection": "close"},
            )
            await self._close_writer(writer, reader=reader)
            return
        finally:
            self._pending_uploads.pop(upload_id, None)

        if not accepted:
            await self._send_response(
                writer,
                403,
                "application/json; charset=utf-8",
                json.dumps(
                    {"ok": False, "error": "Người nhận đã từ chối file"},
                    ensure_ascii=False,
                ).encode("utf-8"),
                extra_headers={"Connection": "close"},
            )
            await self._close_writer(writer, reader=reader)
            return

    if self.on_upload_start:
        try:
            self.on_upload_start(display_name, content_length)
        except Exception as e:
            log.error("Lỗi callback bắt đầu tải lên: %s", e)

    # Ghi trực tiếp ra tệp tạm trong cùng thư mục đích (thêm hậu tố ngẫu nhiên tránh đụng khi gửi song song)
    part_suffix = f"{int(time.time() * 1000)}_{secrets.token_hex(4)}"
    temp_path = final_path.parent / f".part_{final_path.name}_{part_suffix}"
    hasher = hashlib.sha256()
    received = 0

    self._active_transfers += 1
    try:
        fh_up = await asyncio.to_thread(_open_write_binary, temp_path)
        write_task: asyncio.Task[None] | None = None
        last_prog_t = time.monotonic()
        last_prog_bytes = 0
        try:
            remaining = content_length if content_length > 0 else float("inf")
            if content_length <= 0:
                self._keep_alive_writers.discard(writer)
            pending_chunks: list[bytes] = []
            pending_len = 0
            last_disk_check = 0
            while remaining > 0:
                want = CHUNK_SIZE - pending_len
                read_size = min(want, int(remaining)) if remaining != float("inf") else want
                try:
                    chunk = await asyncio.wait_for(
                        reader.read(read_size),
                        timeout=_HTTP_BODY_READ_TIMEOUT,
                    )
                except TimeoutError as exc:
                    raise OSError("Hết thời gian chờ dữ liệu tải lên") from exc
                if not chunk:
                    break
                pending_chunks.append(chunk)
                pending_len += len(chunk)
                received += len(chunk)
                if remaining == float("inf") and received - last_disk_check >= 4 * 1024 * 1024:
                    last_disk_check = received
                    try:
                        if shutil.disk_usage(target_dir).free < 16 * 1024 * 1024:
                            raise OSError("Không đủ chỗ trống trên ổ đĩa")
                    except OSError as exc:
                        if "Không đủ chỗ trống" in str(exc):
                            raise
                now_t = time.monotonic()
                self._last_activity = now_t
                if remaining != float("inf"):
                    remaining -= len(chunk)

                if pending_len >= CHUNK_SIZE or remaining == 0:
                    batch = pending_chunks[0] if len(pending_chunks) == 1 else b"".join(pending_chunks)
                    pending_chunks.clear()
                    pending_len = 0
                    if write_task is not None:
                        await write_task
                        write_task = None
                    write_task = asyncio.create_task(asyncio.to_thread(_write_and_hash, fh_up, batch, hasher))

                if (
                    self.on_upload_progress
                    and content_length > 0
                    and (
                        received >= content_length
                        or (now_t - last_prog_t) >= UPLOAD_PROGRESS_MIN_INTERVAL
                        or (received - last_prog_bytes) >= UPLOAD_PROGRESS_MIN_BYTES
                    )
                ):
                    last_prog_t = now_t
                    last_prog_bytes = received
                    with contextlib.suppress(Exception):
                        self.on_upload_progress(display_name, received, content_length)
            if pending_chunks:
                batch = pending_chunks[0] if len(pending_chunks) == 1 else b"".join(pending_chunks)
                pending_chunks.clear()
                if write_task is not None:
                    await write_task
                    write_task = None
                write_task = asyncio.create_task(asyncio.to_thread(_write_and_hash, fh_up, batch, hasher))
            if write_task is not None:
                await write_task
                write_task = None
        finally:
            if write_task is not None:
                with contextlib.suppress(Exception):
                    await write_task
            with contextlib.suppress(Exception):
                await asyncio.to_thread(fh_up.close)

        if content_length > 0 and received < content_length:
            if temp_path.exists():
                with contextlib.suppress(Exception):
                    temp_path.unlink()
            if self.on_peer_upload_aborted:
                cookie_pid = self._cookie_peer_id(headers) or peer_id
                with contextlib.suppress(Exception):
                    self.on_peer_upload_aborted(cookie_pid, display_name, "disconnected")
            await self._send_response(
                writer,
                400,
                "application/json; charset=utf-8",
                json.dumps(
                    {"ok": False, "error": "Kết nối bị ngắt trước khi nhận đủ dữ liệu"},
                    ensure_ascii=False,
                ).encode("utf-8"),
            )
            return

        final_path = self._resolve_unique_path(final_path)
        temp_path.replace(final_path)

        log.info(
            "Nhận thành công tệp %s (%d bytes, sha256=%s)",
            display_name,
            received,
            hasher.hexdigest(),
        )

        if self.on_upload_complete:
            try:
                self.on_upload_complete(display_name, received, final_path)
            except Exception as e:
                log.error("Lỗi callback hoàn tất tải lên: %s", e)
        if self.on_peer_upload_complete:
            cookie_pid = self._cookie_peer_id(headers) or peer_id
            peer_obj = self._hub.get_peer(cookie_pid)
            peer_name = peer_obj.name if peer_obj is not None else client_ip
            try:
                self.on_peer_upload_complete(cookie_pid, peer_name, display_name, received, final_path)
            except Exception as e:
                log.error("Lỗi callback hoàn tất tải lên theo thiết bị: %s", e)

        # Phản hồi JSON 200
        res = {
            "ok": True,
            "filename": final_path.name,
            "rel_path": display_name,
            "size": received,
            "sha256": hasher.hexdigest(),
        }
        body = json.dumps(res, ensure_ascii=False).encode("utf-8")
        await self._send_response(writer, 200, "application/json; charset=utf-8", body)
        self._consume_one_shot()

    except Exception as e:
        if temp_path.exists():
            with contextlib.suppress(Exception):
                temp_path.unlink()
        if self.on_peer_upload_aborted:
            cookie_pid = self._cookie_peer_id(headers) or peer_id
            with contextlib.suppress(Exception):
                self.on_peer_upload_aborted(cookie_pid, display_name, type(e).__name__)
        log.error("Lỗi nhận tệp %s: %s", display_name, e)
        await self._send_response(
            writer,
            500,
            "application/json; charset=utf-8",
            json.dumps({"ok": False, "error": str(e)}).encode("utf-8"),
        )
    finally:
        self._active_transfers = max(0, self._active_transfers - 1)


async def _handle_delete(
    self: WebGuestHttpServer,
    peer_id: str,
    path: str,
    headers: dict[str, str],
    writer: asyncio.StreamWriter,
) -> None:
    if path.startswith("/api/upload/"):
        upload_id = path[len("/api/upload/") :].strip("/")
        if not upload_id:
            await self._send_json(writer, 400, {"ok": False, "error": "Thiếu upload_id"})
            return
        cookie_pid = self._cookie_peer_id(headers) or peer_id
        sess = self._resumable_uploads.get(upload_id)
        if sess is None:
            await self._send_json(writer, 404, {"ok": False, "error": "Không tìm thấy phiên tải lên"})
            return
        if sess.peer_id != cookie_pid:
            await self._send_json(writer, 403, {"ok": False, "error": "Không có quyền hủy phiên này"})
            return
        async with sess.lock:
            self._resumable_uploads.pop(upload_id, None)
            with contextlib.suppress(OSError):
                if sess.temp_path.exists():
                    sess.temp_path.unlink()
        if self.on_peer_upload_aborted:
            with contextlib.suppress(Exception):
                self.on_peer_upload_aborted(cookie_pid, sess.display_name, "cancelled")
        await self._send_json(writer, 200, {"ok": True, "upload_id": upload_id})
        return
    await self._send_response(writer, 404, "text/plain", b"Not Found\n")


async def _handle_resumable_init(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    """Khởi tạo phiên tải lên phân mảnh có thể nối tiếp (chunked resumable upload)."""
    self._cleanup_resumable_uploads(expired_only=True)
    if len(self._resumable_uploads) >= MAX_RESUMABLE_UPLOADS:
        await self._send_json(
            writer,
            429,
            {"ok": False, "error": "Quá nhiều lượt tải lên đang mở đồng thời"},
        )
        return

    body_data = await self._read_json_body(headers, reader, writer)
    if body_data is None:
        return

    raw_filename = str(body_data.get("name") or "").strip()
    if not raw_filename:
        raw_filename = f"guest_upload_{int(time.time())}.bin"
    raw_rel_path = str(body_data.get("rel_path") or "").strip()
    try:
        total_size = int(body_data.get("size", -1))
    except (TypeError, ValueError):
        total_size = -1
    if total_size < 0:
        await self._send_json(writer, 400, {"ok": False, "error": "Kích thước tệp không hợp lệ"})
        return

    cookie_pid = self._cookie_peer_id(headers) or peer_id
    target_dir = self.upload_dir_for(cookie_pid)
    target_dir.mkdir(parents=True, exist_ok=True)

    if total_size > 0:
        try:
            free_bytes = shutil.disk_usage(target_dir).free
        except OSError:
            free_bytes = total_size
        if free_bytes < total_size:
            await self._send_json(writer, 507, {"ok": False, "error": "Không đủ chỗ trống trên ổ đĩa"})
            return

    try:
        display_name, final_path = self._resolve_upload_target(
            raw_filename, raw_rel_path, base_dir=target_dir
        )
    except ValueError as e:
        await self._send_json(writer, 400, {"ok": False, "error": str(e)})
        return

    if not self.auto_accept:
        peer_obj = self._hub.get_peer(cookie_pid)
        peer_name = peer_obj.name if peer_obj is not None else client_ip
        if self.on_upload_request is None:
            await self._send_json(
                writer,
                403,
                {"ok": False, "error": "Người nhận đã tắt tự động nhận file"},
            )
            return

        req_id = secrets.token_hex(8)
        fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pending_uploads[req_id] = fut
        try:
            self.on_upload_request(req_id, cookie_pid, peer_name, display_name, total_size)
        except Exception as e:
            log.error("Lỗi callback yêu cầu nhận tệp: %s", e)

        try:
            accepted = await asyncio.wait_for(fut, timeout=UPLOAD_APPROVAL_TIMEOUT)
        except TimeoutError:
            await self._send_json(writer, 408, {"ok": False, "error": "Quá thời gian chờ xác nhận"})
            return
        finally:
            self._pending_uploads.pop(req_id, None)

        if not accepted:
            await self._send_json(writer, 403, {"ok": False, "error": "Người nhận đã từ chối file"})
            return

    upload_id = secrets.token_hex(12)
    part_suffix = f"{int(time.time() * 1000)}_{secrets.token_hex(4)}"
    temp_path = final_path.parent / f".part_{final_path.name}_{part_suffix}"
    await asyncio.to_thread(_create_empty_file, temp_path)

    now = time.monotonic()
    self._resumable_uploads[upload_id] = ResumableUploadSession(
        upload_id=upload_id,
        peer_id=cookie_pid,
        client_ip=client_ip,
        display_name=display_name,
        final_path=final_path,
        temp_path=temp_path,
        total_size=total_size,
        hasher=hashlib.sha256(),
        created_at=now,
        updated_at=now,
        last_prog_t=now,
    )

    if self.on_upload_start:
        with contextlib.suppress(Exception):
            self.on_upload_start(display_name, total_size)

    await self._send_json(
        writer,
        200,
        {
            "ok": True,
            "upload_id": upload_id,
            "offset": 0,
            "chunk_size": RESUMABLE_CHUNK_SIZE,
            "total_size": total_size,
        },
    )


async def _handle_resumable_status(
    self: WebGuestHttpServer,
    peer_id: str,
    query: dict[str, list[str]],
    headers: dict[str, str],
    writer: asyncio.StreamWriter,
) -> None:
    """Trả offset hiện tại đã lưu an toàn trên đĩa cho phiên upload phân mảnh."""
    upload_id = query.get("id", [""])[0].strip()
    if not upload_id:
        await self._send_json(writer, 400, {"ok": False, "error": "Thiếu upload_id"})
        return
    cookie_pid = self._cookie_peer_id(headers) or peer_id
    sess = self._resumable_uploads.get(upload_id)
    if sess is None:
        await self._send_json(
            writer, 404, {"ok": False, "error": "Phiên tải lên không tồn tại hoặc đã hết hạn"}
        )
        return
    if sess.peer_id != cookie_pid:
        await self._send_json(writer, 403, {"ok": False, "error": "Không có quyền truy cập phiên này"})
        return
    sess.updated_at = time.monotonic()
    await self._send_json(
        writer,
        200,
        {
            "ok": True,
            "upload_id": upload_id,
            "offset": sess.received_bytes,
            "total_size": sess.total_size,
        },
    )


async def _handle_resumable_chunk(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    query: dict[str, list[str]],
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    """Nhận một mảnh dữ liệu nhị phân nối tiếp vào tệp tạm `.part` của phiên upload."""
    upload_id = query.get("id", [""])[0].strip() or headers.get("x-upload-id", "").strip()
    raw_offset = query.get("offset", [""])[0].strip() or headers.get("x-upload-offset", "").strip()
    try:
        offset = int(raw_offset)
        content_length = int(headers.get("content-length", "-1"))
    except ValueError:
        await self._send_json(
            writer, 400, {"ok": False, "error": "Tham số offset hoặc Content-Length không hợp lệ"}
        )
        return

    if not upload_id or offset < 0 or content_length < 0 or content_length > MAX_RESUMABLE_CHUNK_BYTES:
        await self._send_json(writer, 400, {"ok": False, "error": "Yêu cầu mảnh dữ liệu không hợp lệ"})
        return

    cookie_pid = self._cookie_peer_id(headers) or peer_id
    sess = self._resumable_uploads.get(upload_id)
    if sess is None:
        await self._send_json(
            writer, 404, {"ok": False, "error": "Phiên tải lên không tồn tại hoặc đã hết hạn"}
        )
        return
    if sess.peer_id != cookie_pid:
        await self._send_json(writer, 403, {"ok": False, "error": "Không có quyền ghi vào phiên này"})
        return

    self._active_transfers += 1
    try:
        async with sess.lock:
            if upload_id not in self._resumable_uploads:
                await self._send_json(writer, 404, {"ok": False, "error": "Phiên tải lên đã bị hủy"})
                return
            if offset != sess.received_bytes:
                self._keep_alive_writers.discard(writer)
                await self._send_json(
                    writer,
                    409,
                    {
                        "ok": False,
                        "error": "Lệch vị trí ghi, cần đồng bộ lại offset",
                        "offset": sess.received_bytes,
                    },
                )
                return
            if sess.received_bytes + content_length > sess.total_size:
                self._keep_alive_writers.discard(writer)
                await self._send_json(
                    writer,
                    400,
                    {"ok": False, "error": "Mảnh dữ liệu vượt quá kích thước tệp đã khai báo"},
                )
                return

            fh_up = await asyncio.to_thread(_open_append_binary, sess.temp_path)
            write_task: asyncio.Task[None] | None = None
            chunk_received = 0
            try:
                remaining = content_length
                pending_chunks: list[bytes] = []
                pending_len = 0
                while remaining > 0:
                    want = CHUNK_SIZE - pending_len
                    read_size = min(want, remaining)
                    try:
                        piece = await asyncio.wait_for(
                            reader.read(read_size),
                            timeout=_HTTP_BODY_READ_TIMEOUT,
                        )
                    except TimeoutError:
                        self._keep_alive_writers.discard(writer)
                        await self._send_json(
                            writer, 408, {"ok": False, "error": "Hết thời gian chờ mảnh dữ liệu"}
                        )
                        return
                    if not piece:
                        break
                    pending_chunks.append(piece)
                    pending_len += len(piece)
                    chunk_received += len(piece)
                    remaining -= len(piece)
                    now_t = time.monotonic()
                    self._last_activity = now_t
                    sess.updated_at = now_t
                    if pending_len >= CHUNK_SIZE or remaining == 0:
                        batch = pending_chunks[0] if len(pending_chunks) == 1 else b"".join(pending_chunks)
                        pending_chunks.clear()
                        pending_len = 0
                        if write_task is not None:
                            await write_task
                            write_task = None
                        write_task = asyncio.create_task(
                            asyncio.to_thread(_write_and_hash, fh_up, batch, sess.hasher)
                        )
                if pending_chunks:
                    batch = pending_chunks[0] if len(pending_chunks) == 1 else b"".join(pending_chunks)
                    pending_chunks.clear()
                    if write_task is not None:
                        await write_task
                        write_task = None
                    write_task = asyncio.create_task(
                        asyncio.to_thread(_write_and_hash, fh_up, batch, sess.hasher)
                    )
                if write_task is not None:
                    await write_task
                    write_task = None
            finally:
                if write_task is not None:
                    with contextlib.suppress(Exception):
                        await write_task
                with contextlib.suppress(Exception):
                    await asyncio.to_thread(fh_up.close)

            sess.received_bytes += chunk_received
            now_t = time.monotonic()
            sess.updated_at = now_t
            self._last_activity = now_t

            if chunk_received < content_length:
                self._keep_alive_writers.discard(writer)
                await self._send_json(
                    writer,
                    400,
                    {
                        "ok": False,
                        "error": "Mảnh dữ liệu bị ngắt giữa chừng",
                        "offset": sess.received_bytes,
                    },
                )
                return

            if (
                self.on_upload_progress
                and sess.total_size > 0
                and (
                    sess.received_bytes >= sess.total_size
                    or (now_t - sess.last_prog_t) >= UPLOAD_PROGRESS_MIN_INTERVAL
                    or (sess.received_bytes - sess.last_prog_bytes) >= UPLOAD_PROGRESS_MIN_BYTES
                )
            ):
                sess.last_prog_t = now_t
                sess.last_prog_bytes = sess.received_bytes
                with contextlib.suppress(Exception):
                    self.on_upload_progress(sess.display_name, sess.received_bytes, sess.total_size)

            await self._send_json(
                writer,
                200,
                {"ok": True, "upload_id": upload_id, "offset": sess.received_bytes},
            )
    finally:
        self._active_transfers = max(0, self._active_transfers - 1)


async def _handle_resumable_finish(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    query: dict[str, list[str]],
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    """Chốt phiên upload phân mảnh, đổi tên tệp tạm thành tệp đích và phát callback hoàn tất."""
    upload_id = query.get("id", [""])[0].strip()
    if not upload_id:
        body_data = await self._read_json_body(headers, reader, writer)
        if body_data is None:
            return
        upload_id = str(body_data.get("upload_id") or "").strip()
    else:
        try:
            extra_len = int(headers.get("content-length", "0") or "0")
        except ValueError:
            await self._send_json(writer, 400, {"ok": False, "error": "Content-Length không hợp lệ"})
            return
        if extra_len > 0:
            with contextlib.suppress(Exception):
                await reader.readexactly(min(4096, extra_len))

    if not upload_id:
        await self._send_json(writer, 400, {"ok": False, "error": "Thiếu upload_id"})
        return

    cookie_pid = self._cookie_peer_id(headers) or peer_id
    sess = self._resumable_uploads.get(upload_id)
    if sess is None:
        await self._send_json(writer, 404, {"ok": False, "error": "Phiên tải lên không tồn tại"})
        return
    if sess.peer_id != cookie_pid:
        await self._send_json(writer, 403, {"ok": False, "error": "Không có quyền chốt phiên này"})
        return

    async with sess.lock:
        if sess.received_bytes != sess.total_size:
            await self._send_json(
                writer,
                409,
                {
                    "ok": False,
                    "error": "Tệp chưa nhận đủ dữ liệu",
                    "offset": sess.received_bytes,
                    "total_size": sess.total_size,
                },
            )
            return

        final_path = self._resolve_unique_path(sess.final_path)
        sess.temp_path.replace(final_path)
        self._resumable_uploads.pop(upload_id, None)
        digest = sess.hasher.hexdigest()

    log.info(
        "Nhận thành công tệp phân mảnh %s (%d bytes, sha256=%s)",
        sess.display_name,
        sess.received_bytes,
        digest,
    )

    if self.on_upload_complete:
        with contextlib.suppress(Exception):
            self.on_upload_complete(sess.display_name, sess.received_bytes, final_path)
    if self.on_peer_upload_complete:
        peer_obj = self._hub.get_peer(cookie_pid)
        peer_name = peer_obj.name if peer_obj is not None else client_ip
        with contextlib.suppress(Exception):
            self.on_peer_upload_complete(
                cookie_pid, peer_name, sess.display_name, sess.received_bytes, final_path
            )

    await self._send_json(
        writer,
        200,
        {
            "ok": True,
            "filename": final_path.name,
            "rel_path": sess.display_name,
            "size": sess.received_bytes,
            "sha256": digest,
        },
    )
    self._consume_one_shot()


async def _handle_resumable_cancel(
    self: WebGuestHttpServer,
    peer_id: str,
    query: dict[str, list[str]],
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    """Hủy chủ động phiên upload phân mảnh qua POST và xóa tệp tạm `.part`."""
    upload_id = query.get("id", [""])[0].strip()
    if not upload_id:
        body_data = await self._read_json_body(headers, reader, writer)
        if body_data is None:
            return
        upload_id = str(body_data.get("upload_id") or "").strip()
    else:
        try:
            extra_len = int(headers.get("content-length", "0") or "0")
        except ValueError:
            await self._send_json(writer, 400, {"ok": False, "error": "Content-Length không hợp lệ"})
            return
        if extra_len > 0:
            with contextlib.suppress(Exception):
                await reader.readexactly(min(4096, extra_len))

    if not upload_id:
        await self._send_json(writer, 400, {"ok": False, "error": "Thiếu upload_id"})
        return
    cookie_pid = self._cookie_peer_id(headers) or peer_id
    sess = self._resumable_uploads.get(upload_id)
    if sess is None:
        await self._send_json(writer, 404, {"ok": False, "error": "Phiên tải lên không tồn tại"})
        return
    if sess.peer_id != cookie_pid:
        await self._send_json(writer, 403, {"ok": False, "error": "Không có quyền hủy phiên này"})
        return
    async with sess.lock:
        self._resumable_uploads.pop(upload_id, None)
        with contextlib.suppress(OSError):
            if sess.temp_path.exists():
                sess.temp_path.unlink()
    if self.on_peer_upload_aborted:
        with contextlib.suppress(Exception):
            self.on_peer_upload_aborted(cookie_pid, sess.display_name, "cancelled")
    await self._send_json(writer, 200, {"ok": True, "upload_id": upload_id})


def _resolve_unique_path(self: WebGuestHttpServer, target: Path) -> Path:
    """Đảm bảo tên tệp không ghi đè nếu đã tồn tại."""
    if not target.exists():
        return target
    stem = target.stem
    suffix = target.suffix
    parent = target.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1
