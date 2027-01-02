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
from teleport.core.filenames import sanitize_filename
from teleport.net.web_guest_assets import WEB_GUEST_HTML
from teleport.net.web_guest_types import (
    _HOST_CACHE_CHUNK,
    _ZIP_MAX_UINT16,
    _ZIP_MAX_UINT32,
    CHUNK_SIZE,
    DOWNLOAD_PROGRESS_MIN_BYTES,
    DOWNLOAD_PROGRESS_MIN_INTERVAL,
    KEEP_ALIVE_MAX_REQUESTS,
    KEEP_ALIVE_TIMEOUT,
    RESUMABLE_CHUNK_SIZE,
    RESUMABLE_UPLOAD_THRESHOLD,
    WEB_WRITE_HIGH,
    GuestScope,
    _collect_zip_files,
    _dos_timestamp,
    _is_reparse_or_symlink,
)
from teleport.net.web_hub_assets import WEB_HUB_CSS, WEB_HUB_JS


def _open_read_binary(path: Path) -> BinaryIO:
    return path.open("rb")


def _fstat_size(fh: BinaryIO) -> int:
    return os.fstat(fh.fileno()).st_size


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


def _zip64_cd_extra(file_size: int, header_offset: int) -> tuple[int, int, int, bytes]:
    """Tạo trường mở rộng ZIP64 cho Central Directory khi kích thước hoặc offset >= 4 GiB."""
    extra_vals: list[int] = []
    if file_size >= _ZIP_MAX_UINT32:
        cd_size = _ZIP_MAX_UINT32
        extra_vals.extend((file_size, file_size))
    else:
        cd_size = file_size
    if header_offset >= _ZIP_MAX_UINT32:
        cd_off = _ZIP_MAX_UINT32
        extra_vals.append(header_offset)
    else:
        cd_off = header_offset
    if not extra_vals:
        return cd_size, cd_size, cd_off, b""
    extra = struct.pack("<HH" + "Q" * len(extra_vals), 0x0001, 8 * len(extra_vals), *extra_vals)
    return cd_size, cd_size, cd_off, extra


def _scan_zip_entries(
    entries: list[tuple[str, Path]],
) -> tuple[list[tuple[str, Path, bytes, int, int, int, bool]], int, int, int, bool]:
    valid_entries: list[tuple[str, Path, bytes, int, int, int, bool]] = []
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
        entry_zip64 = st.st_size >= _ZIP_MAX_UINT32 or planned_offset >= _ZIP_MAX_UINT32
        local_extra_len = 20 if entry_zip64 else 0
        dd_len = 24 if entry_zip64 else 16
        local_len = 30 + len(name_bytes) + local_extra_len + st.st_size + dd_len
        _, _, _, cd_extra = _zip64_cd_extra(st.st_size, planned_offset) if entry_zip64 else (0, 0, 0, b"")
        dos_time, dos_date = _dos_timestamp(st.st_mtime)
        valid_entries.append((arcname, file_path, name_bytes, st.st_size, dos_time, dos_date, entry_zip64))
        planned_offset += local_len
        planned_cd += 46 + len(name_bytes) + len(cd_extra)
    archive_zip64 = (
        len(valid_entries) >= _ZIP_MAX_UINT16
        or planned_cd >= _ZIP_MAX_UINT32
        or planned_offset >= _ZIP_MAX_UINT32
    )
    return valid_entries, skipped_large, planned_offset, planned_cd, archive_zip64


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
_MAX_TREE_DIRS = 4096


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
    """(thread) Liệt kê file trong thư mục chia sẻ dạng duyệt tăng dần, chặn symlink/junction thoát gốc."""
    root = dir_path.resolve()
    items: list[dict[str, object]] = []
    truncated = False
    stack: list[Path] = [dir_path]
    visited_dirs = 0

    while stack and not truncated:
        cur_dir = stack.pop()
        visited_dirs += 1
        if visited_dirs > _MAX_TREE_DIRS:
            truncated = True
            break
        pending_dirs: list[Path] = []
        try:
            with os.scandir(cur_dir) as it:
                for entry in it:
                    sub = Path(entry.path)
                    try:
                        if entry.is_symlink() or _is_reparse_or_symlink(sub):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            resolved_dir = sub.resolve()
                            if resolved_dir.is_relative_to(root):
                                pending_dirs.append(sub)
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        resolved = sub.resolve()
                        if not resolved.is_relative_to(root):
                            continue
                        if len(items) >= _MAX_TREE_ITEMS:
                            truncated = True
                            break
                        rel = sub.relative_to(dir_path).as_posix()
                        size = entry.stat(follow_symlinks=False).st_size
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
        except OSError:
            continue
        if not truncated and pending_dirs:
            pending_dirs.sort(key=lambda p: p.name.casefold(), reverse=True)
            stack.extend(pending_dirs)

    items.sort(key=lambda x: str(x["rel_path"]))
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
        text_pid = self._text_owner_peer_id(headers, peer_id, client_ip)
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
            "texts": self._get_texts_for(text_pid),
            "uploads": self._get_uploads_for(cookie_pid or peer_id),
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
        text_pid = self._text_owner_peer_id(headers, peer_id, client_ip)
        body = json.dumps({"texts": self._get_texts_for(text_pid)}, ensure_ascii=False).encode("utf-8")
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
        if not self._try_claim_one_shot():
            await self._send_error(
                writer,
                410,
                headers,
                path,
                "Phiên chỉ dùng 1 lượt đã kết thúc hoặc đang thực hiện.",
                json_error=True,
            )
            return
        delivered = False
        try:
            entries = await asyncio.to_thread(_collect_zip_files, items)
            if not entries:
                await self._send_response(writer, 404, "text/plain", b"No Files Available\n")
                return
            delivered = await self._serve_zip_stream("teleport-files.zip", entries, writer)
        finally:
            if delivered:
                self._consume_one_shot()
            else:
                self._release_one_shot_claim()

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
        if not self._try_claim_one_shot():
            await self._send_error(
                writer,
                410,
                headers,
                path,
                "Phiên chỉ dùng 1 lượt đã kết thúc hoặc đang thực hiện.",
                json_error=True,
            )
            return
        delivered = False
        try:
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
                    delivered = await self._serve_file_download(
                        candidate,
                        candidate.name,
                        candidate.stat().st_size,
                        headers,
                        writer,
                        inline=is_inline,
                        file_id=file_id,
                        peer_id=cookie_pid or peer_id,
                    )
                    return
                entries = await asyncio.to_thread(_collect_zip_files, [(filename, file_path, True)])
                if not entries:
                    await self._send_response(writer, 404, "text/plain", b"Empty Directory\n")
                    return
                zip_name = f"{sanitize_filename(filename)}.zip"
                delivered = await self._serve_zip_stream(zip_name, entries, writer)
                return

            if not file_path.is_file():
                await self._send_response(writer, 404, "text/plain", b"File Missing\n")
                return

            mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            is_inline_media = inline_req and _is_safe_inline_mime(mime_type)
            delivered = await self._serve_file_download(
                file_path,
                filename,
                file_size,
                headers,
                writer,
                inline=is_inline_media,
                file_id=file_id,
                peer_id=cookie_pid or peer_id,
            )
        finally:
            if delivered:
                self._consume_one_shot()
            else:
                self._release_one_shot_claim()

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
        if not self._try_claim_one_shot():
            await self._send_error(
                writer,
                410,
                headers,
                path,
                "Phiên chỉ dùng 1 lượt đã kết thúc hoặc đang thực hiện.",
                json_error=True,
            )
            return
        delivered = False
        try:
            try:
                preview_data = await asyncio.to_thread(_read_preview_payload, file_path, filename)
            except OSError:
                await self._send_response(writer, 500, "text/plain", b"Preview Error\n")
                return
            await self._send_json(writer, 200, preview_data)
            delivered = preview_data.get("kind") != "unsupported"
        finally:
            if delivered:
                self._consume_one_shot()
            else:
                self._release_one_shot_claim()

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
        text_pid = self._text_owner_peer_id(headers, peer_id, client_ip)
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
                "texts": self._get_texts_for(text_pid),
                "uploads": self._get_uploads_for(cookie_pid or peer_id),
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

        # Giữ kết nối mở, gửi sự kiện `ping` SSE mỗi 25s để trình duyệt cập nhật mốc hoạt động
        try:
            while not self._closed:
                try:
                    chunk = await asyncio.wait_for(reader.read(1), timeout=_SSE_KEEPALIVE_SEC)
                except TimeoutError:
                    writer.write(b"event: ping\ndata: {}\n\n")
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
) -> bool:
    """Phục vụ tải tệp xuống kèm hỗ trợ HTTP Range ngắt quãng (trả True nếu đã gửi nội dung)."""
    try:
        st = await asyncio.to_thread(os.stat, path)
    except OSError:
        await self._send_response(writer, 404, "text/plain", b"File Missing\n")
        return False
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
                        return False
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
        resp_headers.append(
            "Cache-Control: no-store" if self.one_shot else "Cache-Control: private, max-age=300"
        )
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
    return True


async def _serve_zip_stream(
    self: WebGuestHttpServer,
    zip_filename: str,
    entries: list[tuple[str, Path]],
    writer: asyncio.StreamWriter,
) -> bool:
    """Đóng gói và truyền phát nhiều tệp dạng luồng ZIP/ZIP64 STORE với RAM O(1) và Content-Length đúng."""
    self._keep_alive_writers.discard(writer)
    valid_entries, skipped_large, planned_offset, planned_cd, archive_zip64 = await asyncio.to_thread(
        _scan_zip_entries, entries
    )
    if not valid_entries:
        await self._send_response(writer, 404, "text/plain", b"No Files Available\n")
        return False

    total_zip_bytes = planned_offset + planned_cd + (76 if archive_zip64 else 0) + 22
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
    aborted = False

    for arcname, file_path, name_bytes, expected_size, dos_time, dos_date, entry_zip64 in valid_entries:
        if self._closed:
            aborted = True
            break
        try:
            fh_zip = await asyncio.to_thread(_open_read_binary, file_path)
        except OSError:
            log.warning("Tệp bị xóa hoặc không thể mở khi đang nén ZIP: %s", arcname)
            aborted = True
            break

        try:
            current_size = await asyncio.to_thread(_fstat_size, fh_zip)
        except OSError:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(fh_zip.close)
            log.warning("Không thể đọc kích thước tệp khi đang nén ZIP: %s", arcname)
            aborted = True
            break
        if current_size != expected_size:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(fh_zip.close)
            log.warning(
                "Tệp thay đổi kích thước trước khi ghi vào luồng ZIP (%s: %d -> %d)",
                arcname,
                expected_size,
                current_size,
            )
            aborted = True
            break

        header_offset = offset
        local_extra = struct.pack("<HHQQ", 0x0001, 16, 0, 0) if entry_zip64 else b""
        ver_needed = 45 if entry_zip64 else 20
        local_hdr = (
            struct.pack(
                "<4sHHHHHIIIHH",
                b"PK\x03\x04",
                ver_needed,
                0x0808,
                0,
                dos_time,
                dos_date,
                0,
                0,
                0,
                len(name_bytes),
                len(local_extra),
            )
            + name_bytes
            + local_extra
        )
        writer.write(local_hdr)
        offset += len(local_hdr)

        crc = 0
        file_size = 0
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
            if not self._closed:
                end_size = await asyncio.to_thread(_fstat_size, fh_zip)
                if file_size != expected_size or end_size != expected_size:
                    log.warning(
                        "Tệp thay đổi kích thước giữa chừng khi nén ZIP (%s: dự kiến %d, đọc %d, đĩa %d)",
                        arcname,
                        expected_size,
                        file_size,
                        end_size,
                    )
                    aborted = True
        except OSError as exc:
            log.warning("Lỗi đọc hoặc ghi luồng ZIP cho tệp %s: %s", arcname, exc)
            aborted = True
        finally:
            self._active_transfers = max(0, self._active_transfers - 1)
            if next_read_task is not None:
                with contextlib.suppress(BaseException):
                    await next_read_task
            with contextlib.suppress(Exception):
                await asyncio.to_thread(fh_zip.close)
                self._last_activity = time.monotonic()

        if aborted:
            break

        crc &= _ZIP_MAX_UINT32
        if entry_zip64:
            data_desc = struct.pack("<4sIQQ", b"PK\x07\x08", crc, file_size, file_size)
            cd_comp, cd_uncomp, cd_off, cd_extra = _zip64_cd_extra(file_size, header_offset)
            ver_cd = 45
        else:
            data_desc = struct.pack("<4sIII", b"PK\x07\x08", crc, file_size, file_size)
            cd_comp, cd_uncomp, cd_off, cd_extra = file_size, file_size, header_offset, b""
            ver_cd = 20
        writer.write(data_desc)
        if writer.transport.get_write_buffer_size() >= CHUNK_SIZE:
            await writer.drain()
        offset += len(data_desc)

        cd_record = (
            struct.pack(
                "<4sHHHHHHIIIHHHHHII",
                b"PK\x01\x02",
                ver_cd,
                ver_cd,
                0x0808,
                0,
                dos_time,
                dos_date,
                crc,
                cd_comp,
                cd_uncomp,
                len(name_bytes),
                len(cd_extra),
                0,
                0,
                0,
                0,
                cd_off,
            )
            + name_bytes
            + cd_extra
        )
        central_dir_records.append(cd_record)

    if aborted or self._closed:
        return True

    cd_offset = offset
    cd_size = 0
    for rec in central_dir_records:
        writer.write(rec)
        cd_size += len(rec)
    await writer.drain()

    entry_count = len(central_dir_records)
    if archive_zip64:
        zip64_eocd_offset = cd_offset + cd_size
        zip64_eocd = struct.pack(
            "<4sQHHIIQQQQ",
            b"PK\x06\x06",
            44,
            45,
            45,
            0,
            0,
            entry_count,
            entry_count,
            cd_size,
            cd_offset,
        )
        zip64_locator = struct.pack("<4sIQI", b"PK\x06\x07", 0, zip64_eocd_offset, 1)
        writer.write(zip64_eocd + zip64_locator)

    eocd = struct.pack(
        "<4sHHHHIIH",
        b"PK\x05\x06",
        0,
        0,
        min(entry_count, _ZIP_MAX_UINT16),
        min(entry_count, _ZIP_MAX_UINT16),
        min(cd_size, _ZIP_MAX_UINT32),
        min(cd_offset, _ZIP_MAX_UINT32),
        0,
    )
    writer.write(eocd)
    await writer.drain()
    return True


from teleport.net.web_guest_upload import (  # noqa: E402
    _check_text_rate,
    _handle_delete,
    _handle_post,
    _handle_post_text,
    _handle_resumable_cancel,
    _handle_resumable_chunk,
    _handle_resumable_finish,
    _handle_resumable_init,
    _handle_resumable_status,
    _resolve_unique_path,
    _resolve_upload_target,
)

__all__ = [
    "_check_text_rate",
    "_handle_delete",
    "_handle_get",
    "_handle_post",
    "_handle_post_text",
    "_handle_resumable_cancel",
    "_handle_resumable_chunk",
    "_handle_resumable_finish",
    "_handle_resumable_init",
    "_handle_resumable_status",
    "_resolve_unique_path",
    "_resolve_upload_target",
    "_serve_file_download",
    "_serve_zip_stream",
]
