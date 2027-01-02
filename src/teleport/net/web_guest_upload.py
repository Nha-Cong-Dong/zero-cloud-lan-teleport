"""Xử lý tải lên tệp, upload nối tiếp (resumable), gửi văn bản và xóa tệp cho Web Guest."""

from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import json
import logging
import os
import secrets
import shutil
import time
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO

from teleport.core.filenames import sanitize_filename, sanitize_rel_path
from teleport.net.web_guest_types import (
    _HTTP_BODY_READ_TIMEOUT,
    _MAX_TRACKED_AUTH_IPS,
    CHUNK_SIZE,
    EXTEND_MIN_REMAINING_SECONDS,
    EXTEND_RATE_LIMIT_SECONDS,
    MAX_RESUMABLE_CHUNK_BYTES,
    MAX_RESUMABLE_UPLOADS,
    MAX_TEXT_BYTES,
    RESUMABLE_CHUNK_SIZE,
    TEXT_RATE_LIMIT_MAX,
    TEXT_RATE_LIMIT_WINDOW,
    UPLOAD_APPROVAL_TIMEOUT,
    UPLOAD_PROGRESS_MIN_BYTES,
    UPLOAD_PROGRESS_MIN_INTERVAL,
    GuestScope,
    ResumableUploadSession,
)

if TYPE_CHECKING:
    from teleport.net.web_guest import WebGuestHttpServer

log = logging.getLogger(__name__)


_DISK_CHECK_INTERVAL_BYTES = 4 * 1024 * 1024  # Kiểm tra lại dung lượng đĩa sau mỗi 4 MiB ghi
_SMALL_CONTROL_BODY_MAX_BYTES = 4096


class _DiskFullError(OSError):
    """Lỗi nội bộ khi hết dung lượng ổ đĩa trong lúc nhận tải lên."""


def _open_write_binary(path: Path) -> BinaryIO:
    return path.open("wb")


def _stat_size(path: Path) -> int:
    return path.stat().st_size


def _open_readwrite_at(path: Path, offset: int) -> tuple[BinaryIO, int]:
    fh = path.open("r+b")
    try:
        actual = os.fstat(fh.fileno()).st_size
        if actual == offset:
            fh.seek(offset)
    except BaseException:
        fh.close()
        raise
    return fh, actual


def _truncate_and_close(fh: Any, target_size: int) -> None:
    try:
        fh.flush()
        fh.truncate(target_size)
    finally:
        fh.close()


def _create_empty_file(path: Path) -> None:
    with path.open("wb"):
        pass


def _write_and_hash(fh: Any, chunk: bytes, hasher: Any) -> int:
    fh.write(chunk)
    hasher.update(chunk)
    return len(chunk)


async def _drain_small_body(
    self: WebGuestHttpServer,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    *,
    max_bytes: int = _SMALL_CONTROL_BODY_MAX_BYTES,
) -> bool:
    """Đọc trọn vẹn thân nhỏ cho các tuyến điều khiển; vượt trần trả 413 và đóng kết nối."""
    try:
        extra_len = int(headers.get("content-length", "0") or "0")
    except ValueError:
        self._keep_alive_writers.discard(writer)
        await self._send_json(writer, 400, {"ok": False, "error": "Content-Length không hợp lệ"})
        return False
    if extra_len < 0:
        self._keep_alive_writers.discard(writer)
        await self._send_json(writer, 400, {"ok": False, "error": "Content-Length không hợp lệ"})
        return False
    if extra_len > max_bytes:
        self._keep_alive_writers.discard(writer)
        await self._send_json(writer, 413, {"ok": False, "error": "Payload Too Large"})
        return False
    if extra_len > 0:
        try:
            await asyncio.wait_for(reader.readexactly(extra_len), timeout=_HTTP_BODY_READ_TIMEOUT)
        except TimeoutError:
            self._keep_alive_writers.discard(writer)
            await self._send_json(writer, 408, {"ok": False, "error": "Hết thời gian chờ thân yêu cầu"})
            return False
        except asyncio.IncompleteReadError:
            self._keep_alive_writers.discard(writer)
            await self._send_json(writer, 400, {"ok": False, "error": "Thân yêu cầu bị cắt giữa chừng"})
            return False
    return True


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
        raw_body = await asyncio.wait_for(
            reader.readexactly(content_length),
            timeout=_HTTP_BODY_READ_TIMEOUT,
        )
    except TimeoutError:
        await self._send_response(writer, 408, "text/plain", b"Request Timeout\n")
        return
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
    owner_pid = self._text_owner_peer_id(headers, peer_id, client_ip)
    item = self._append_text("guest", text, peer_id=owner_pid)
    if self.on_text_received:
        try:
            self.on_text_received(text)
        except Exception as e:
            log.error("Lỗi callback nhận văn bản từ khách: %s", e)
    if self.on_peer_text_received:
        peer_obj = self._hub.get_peer(cookie_pid or peer_id)
        peer_name = peer_obj.name if peer_obj is not None else client_ip
        try:
            self.on_peer_text_received(cookie_pid or owner_pid, peer_name, text)
        except Exception as e:
            log.error("Lỗi callback nhận văn bản theo thiết bị: %s", e)

    set_cookies: list[str] | None = None
    if cookie_pid is None and self.scope is GuestScope.DROP_ONLY:
        set_cookies = [f"teleport_peer={owner_pid}; Path=/; HttpOnly; SameSite=Strict"]
    body = json.dumps({"ok": True, "item": item}, ensure_ascii=False).encode("utf-8")
    await self._send_response(writer, 200, "application/json; charset=utf-8", body, set_cookies=set_cookies)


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

    raw_cl = headers.get("content-length")
    content_length: int | None
    if raw_cl is not None:
        try:
            content_length = int(raw_cl)
        except ValueError:
            await self._send_response(writer, 400, "text/plain", b"Invalid Content-Length\n")
            return
        if content_length < 0:
            await self._send_response(writer, 400, "text/plain", b"Invalid Content-Length\n")
            return
    else:
        content_length = None

    cookie_pid = self._cookie_peer_id(headers) or peer_id
    target_dir = self.upload_dir_for(cookie_pid)
    target_dir.mkdir(parents=True, exist_ok=True)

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

    reserved_space = 0
    one_shot_done = False
    try:
        if content_length is not None and content_length > 0:
            if not self._try_reserve_upload_space(target_dir, content_length):
                await self._send_response(
                    writer,
                    507,
                    "application/json; charset=utf-8",
                    json.dumps({"ok": False, "error": "Không đủ chỗ trống trên ổ đĩa"}).encode("utf-8"),
                )
                return
            reserved_space = content_length

        declared_len = content_length if content_length is not None else 0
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
                self.on_upload_request(upload_id, cookie_pid, peer_name, display_name, declared_len)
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
                self.on_upload_start(display_name, declared_len)
            except Exception as e:
                log.error("Lỗi callback bắt đầu tải lên: %s", e)

        # Ghi ra tệp tạm trong cùng thư mục đích (hậu tố ngẫu nhiên tránh đụng khi gửi song song)
        part_suffix = f"{int(time.time() * 1000)}_{secrets.token_hex(4)}"
        temp_path = final_path.parent / f".part_{final_path.name}_{part_suffix}"
        hasher = hashlib.sha256()
        received = 0

        self._active_transfers += 1
        try:
            fh_up = await asyncio.to_thread(_open_write_binary, temp_path)
            write_task: asyncio.Task[int] | None = None
            last_prog_t = time.monotonic()
            last_prog_bytes = 0
            try:
                remaining: int | float = content_length if content_length is not None else float("inf")
                if content_length is None:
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
                    if remaining != float("inf"):
                        remaining -= len(chunk)

                    if received - last_disk_check >= _DISK_CHECK_INTERVAL_BYTES:
                        last_disk_check = received
                        try:
                            free_now = shutil.disk_usage(target_dir).free
                        except OSError:
                            free_now = None
                        if free_now is not None:
                            min_needed = (
                                16 * 1024 * 1024 if remaining == float("inf") else max(0, int(remaining))
                            )
                            if free_now < min_needed:
                                raise _DiskFullError("Không đủ chỗ trống trên ổ đĩa")

                    now_t = time.monotonic()
                    self._last_activity = now_t

                    if pending_len >= CHUNK_SIZE or remaining == 0:
                        batch = pending_chunks[0] if len(pending_chunks) == 1 else b"".join(pending_chunks)
                        pending_chunks.clear()
                        pending_len = 0
                        if write_task is not None:
                            written = await write_task
                            write_task = None
                            step = min(reserved_space, written)
                            self._release_upload_space(step)
                            reserved_space -= step
                        write_task = asyncio.create_task(
                            asyncio.to_thread(_write_and_hash, fh_up, batch, hasher)
                        )

                    if (
                        self.on_upload_progress
                        and content_length is not None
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
                        written = await write_task
                        write_task = None
                        step = min(reserved_space, written)
                        self._release_upload_space(step)
                        reserved_space -= step
                    write_task = asyncio.create_task(asyncio.to_thread(_write_and_hash, fh_up, batch, hasher))
                if write_task is not None:
                    written = await write_task
                    write_task = None
                    step = min(reserved_space, written)
                    self._release_upload_space(step)
                    reserved_space -= step
            finally:
                if write_task is not None:
                    with contextlib.suppress(Exception):
                        written = await write_task
                        step = min(reserved_space, written)
                        self._release_upload_space(step)
                        reserved_space -= step
                with contextlib.suppress(Exception):
                    await asyncio.to_thread(fh_up.close)

            if content_length is not None and received < content_length:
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
            one_shot_done = True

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

            raw_batch_id = (query.get("batch_id", [""])[0] or headers.get("x-batch-id", "")).strip()[
                :64
            ] or None
            cookie_pid = self._cookie_peer_id(headers) or peer_id
            upload_rec = self._record_upload(
                peer_id=cookie_pid,
                name=final_path.name,
                rel_path=display_name,
                size=received,
                batch_id=raw_batch_id,
            )

            # Phản hồi JSON 200
            res = {
                "ok": True,
                "upload_id": upload_rec["id"],
                "filename": final_path.name,
                "rel_path": display_name,
                "size": received,
                "created_at": upload_rec["created_at"],
                "batch_id": raw_batch_id,
                "sha256": hasher.hexdigest(),
            }
            body = json.dumps(res, ensure_ascii=False).encode("utf-8")
            await self._send_response(writer, 200, "application/json; charset=utf-8", body)

        except Exception as e:
            if temp_path.exists():
                with contextlib.suppress(Exception):
                    temp_path.unlink()
            if self.on_peer_upload_aborted:
                cookie_pid = self._cookie_peer_id(headers) or peer_id
                with contextlib.suppress(Exception):
                    self.on_peer_upload_aborted(cookie_pid, display_name, type(e).__name__)
            is_disk_full = isinstance(e, _DiskFullError) or (
                isinstance(e, OSError) and e.errno == errno.ENOSPC
            )
            status_err = 507 if is_disk_full else 500
            err_msg = "Không đủ chỗ trống trên ổ đĩa" if is_disk_full else str(e)
            log.error("Lỗi nhận tệp %s: %s", display_name, e)
            await self._send_response(
                writer,
                status_err,
                "application/json; charset=utf-8",
                json.dumps({"ok": False, "error": err_msg}, ensure_ascii=False).encode("utf-8"),
            )
        finally:
            self._active_transfers = max(0, self._active_transfers - 1)
    finally:
        if reserved_space > 0:
            self._release_upload_space(reserved_space)
        if one_shot_done:
            self._consume_one_shot()
        else:
            self._release_one_shot_claim()


async def _handle_delete(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    path: str,
    headers: dict[str, str],
    writer: asyncio.StreamWriter,
) -> None:
    if path.startswith("/api/text/"):
        if self.scope is GuestScope.SEND_ONLY:
            await self._send_json(
                writer, 403, {"ok": False, "error": "Chế độ chỉ gửi không cho phép xóa tin nhắn"}
            )
            return
        text_id = path[len("/api/text/") :].strip("/")
        if not text_id:
            await self._send_json(writer, 400, {"ok": False, "error": "Thiếu mã tin nhắn"})
            return
        caller_pid = self._text_owner_peer_id(headers, peer_id, client_ip)
        status_code, err = self._delete_text(text_id, peer_id=caller_pid)
        if status_code != 200:
            await self._send_json(writer, status_code, {"ok": False, "error": err or "Không thể xóa"})
            return
        await self._send_json(writer, 200, {"ok": True, "id": text_id})
        return
    if path.startswith("/api/upload/"):
        if self.scope is GuestScope.SEND_ONLY:
            await self._send_json(
                writer, 403, {"ok": False, "error": "Chế độ chỉ gửi không cho phép hủy tải lên"}
            )
            return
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
        sess.cancelled = True
        self._active_upload_cancels.add(upload_id)
        async with sess.lock:
            self._resumable_uploads.pop(upload_id, None)
            if self._one_shot_resumable_id == upload_id:
                self._one_shot_resumable_id = None
                self._release_one_shot_claim()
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

    if not self._try_claim_one_shot():
        await self._send_json(
            writer,
            410,
            {"ok": False, "error": "Phiên chỉ dùng 1 lượt đã kết thúc hoặc đang thực hiện."},
        )
        return

    registered_uid: str | None = None
    reserved_init_space = 0
    try:
        body_data = await self._read_json_body(headers, reader, writer)
        if body_data is None:
            return

        raw_filename = str(body_data.get("name") or "").strip()
        if not raw_filename:
            raw_filename = f"guest_upload_{int(time.time())}.bin"
        raw_rel_path = str(body_data.get("rel_path") or "").strip()
        raw_batch_id = str(body_data.get("batch_id") or "").strip()[:64] or None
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
            if not self._try_reserve_upload_space(target_dir, total_size):
                await self._send_json(writer, 507, {"ok": False, "error": "Không đủ chỗ trống trên ổ đĩa"})
                return
            reserved_init_space = total_size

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
            batch_id=raw_batch_id,
        )
        # Phiên đã đăng ký vào _resumable_uploads nên _remaining_resumable_bytes() sẽ theo dõi thay
        if reserved_init_space > 0:
            self._release_upload_space(reserved_init_space)
            reserved_init_space = 0
        registered_uid = upload_id
        if self.one_shot:
            self._one_shot_resumable_id = upload_id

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
    finally:
        if reserved_init_space > 0:
            self._release_upload_space(reserved_init_space)
        if registered_uid is None:
            self._release_one_shot_claim()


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
    if sess is None or sess.cancelled or upload_id in self._active_upload_cancels:
        await self._send_json(
            writer,
            404,
            {
                "ok": False,
                "error": "Phiên tải lên không tồn tại hoặc đã hết hạn",
                "cancelled": upload_id in self._active_upload_cancels,
            },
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
    if sess is None or sess.cancelled or upload_id in self._active_upload_cancels:
        await self._send_json(
            writer,
            404,
            {
                "ok": False,
                "error": "Phiên tải lên không tồn tại hoặc đã hết hạn",
                "cancelled": upload_id in self._active_upload_cancels,
            },
        )
        return
    if sess.peer_id != cookie_pid:
        await self._send_json(writer, 403, {"ok": False, "error": "Không có quyền ghi vào phiên này"})
        return

    self._active_transfers += 1
    try:
        async with sess.lock:
            if (
                upload_id not in self._resumable_uploads
                or sess.cancelled
                or upload_id in self._active_upload_cancels
            ):
                with contextlib.suppress(OSError):
                    if sess.temp_path.exists():
                        sess.temp_path.unlink()
                await self._send_json(
                    writer,
                    404,
                    {"ok": False, "error": "Phiên tải lên đã bị hủy", "cancelled": True},
                )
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

            if content_length > 0:
                try:
                    free_before = shutil.disk_usage(sess.temp_path.parent).free
                except OSError:
                    free_before = content_length
                if free_before < content_length:
                    self._keep_alive_writers.discard(writer)
                    await self._send_json(
                        writer,
                        507,
                        {"ok": False, "error": "Không đủ chỗ trống trên ổ đĩa"},
                    )
                    return

            try:
                fh_up, disk_size = await asyncio.to_thread(
                    _open_readwrite_at, sess.temp_path, sess.received_bytes
                )
            except OSError:
                self._keep_alive_writers.discard(writer)
                await self._send_json(writer, 404, {"ok": False, "error": "Tệp tạm không còn tồn tại"})
                return

            if disk_size != sess.received_bytes:
                with contextlib.suppress(Exception):
                    await asyncio.to_thread(fh_up.close)
                self._resumable_uploads.pop(upload_id, None)
                with contextlib.suppress(OSError):
                    if sess.temp_path.exists():
                        sess.temp_path.unlink()
                if self._one_shot_resumable_id == upload_id:
                    self._one_shot_resumable_id = None
                    self._release_one_shot_claim()
                self._keep_alive_writers.discard(writer)
                await self._send_json(
                    writer,
                    409,
                    {"ok": False, "error": "Tệp tạm bị lệch kích thước, cần tải lại từ đầu"},
                )
                return

            write_task: asyncio.Task[int] | None = None
            written_bytes = 0
            chunk_received = 0
            timed_out = False
            cancelled_mid = False
            disk_full_mid = False
            write_failed = False
            write_err: Exception | None = None
            try:
                remaining = content_length
                pending_chunks: list[bytes] = []
                pending_len = 0
                last_disk_check = 0
                while remaining > 0:
                    if (
                        sess.cancelled
                        or upload_id in self._active_upload_cancels
                        or upload_id not in self._resumable_uploads
                    ):
                        cancelled_mid = True
                        break
                    want = CHUNK_SIZE - pending_len
                    read_size = min(want, remaining)
                    try:
                        piece = await asyncio.wait_for(
                            reader.read(read_size),
                            timeout=_HTTP_BODY_READ_TIMEOUT,
                        )
                    except TimeoutError:
                        timed_out = True
                        break
                    if not piece:
                        break
                    if (
                        sess.cancelled
                        or upload_id in self._active_upload_cancels
                        or upload_id not in self._resumable_uploads
                    ):
                        cancelled_mid = True
                        break
                    pending_chunks.append(piece)
                    pending_len += len(piece)
                    chunk_received += len(piece)
                    remaining -= len(piece)
                    if chunk_received - last_disk_check >= _DISK_CHECK_INTERVAL_BYTES:
                        last_disk_check = chunk_received
                        try:
                            if shutil.disk_usage(sess.temp_path.parent).free < remaining:
                                disk_full_mid = True
                                break
                        except OSError:
                            pass
                    now_t = time.monotonic()
                    self._last_activity = now_t
                    sess.updated_at = now_t
                    if pending_len >= CHUNK_SIZE or remaining == 0:
                        batch = pending_chunks[0] if len(pending_chunks) == 1 else b"".join(pending_chunks)
                        pending_chunks.clear()
                        pending_len = 0
                        if write_task is not None:
                            written_bytes += await write_task
                            write_task = None
                        write_task = asyncio.create_task(
                            asyncio.to_thread(_write_and_hash, fh_up, batch, sess.hasher)
                        )
                if pending_chunks and not timed_out and not cancelled_mid and not disk_full_mid:
                    batch = pending_chunks[0] if len(pending_chunks) == 1 else b"".join(pending_chunks)
                    pending_chunks.clear()
                    if write_task is not None:
                        written_bytes += await write_task
                        write_task = None
                    write_task = asyncio.create_task(
                        asyncio.to_thread(_write_and_hash, fh_up, batch, sess.hasher)
                    )
                if write_task is not None:
                    written_bytes += await write_task
                    write_task = None
            except OSError as exc:
                write_failed = True
                write_err = exc
                if exc.errno == errno.ENOSPC:
                    disk_full_mid = True
            finally:
                if write_task is not None:
                    try:
                        written_bytes += await write_task
                    except OSError as exc:
                        write_failed = True
                        if write_err is None:
                            write_err = exc
                        if exc.errno == errno.ENOSPC:
                            disk_full_mid = True
                    except Exception as exc:
                        write_failed = True
                        if write_err is None:
                            write_err = exc
                    write_task = None
                sess.received_bytes += written_bytes
                now_t = time.monotonic()
                sess.updated_at = now_t
                self._last_activity = now_t
                if write_failed:
                    with contextlib.suppress(Exception):
                        await asyncio.to_thread(_truncate_and_close, fh_up, sess.received_bytes)
                else:
                    with contextlib.suppress(Exception):
                        await asyncio.to_thread(fh_up.close)
                if (
                    cancelled_mid
                    or sess.cancelled
                    or upload_id in self._active_upload_cancels
                    or upload_id not in self._resumable_uploads
                ):
                    cancelled_mid = True
                    with contextlib.suppress(OSError):
                        if sess.temp_path.exists():
                            sess.temp_path.unlink()

            if cancelled_mid:
                self._keep_alive_writers.discard(writer)
                await self._send_json(
                    writer,
                    404,
                    {"ok": False, "error": "Phiên tải lên đã bị hủy", "cancelled": True},
                )
                return

            if disk_full_mid:
                self._keep_alive_writers.discard(writer)
                await self._send_json(
                    writer,
                    507,
                    {
                        "ok": False,
                        "error": "Không đủ chỗ trống trên ổ đĩa",
                        "offset": sess.received_bytes,
                    },
                )
                return

            if write_failed:
                self._keep_alive_writers.discard(writer)
                await self._send_json(
                    writer,
                    500,
                    {
                        "ok": False,
                        "error": str(write_err or "Lỗi ghi dữ liệu xuống ổ đĩa"),
                        "offset": sess.received_bytes,
                    },
                )
                return

            if timed_out:
                self._keep_alive_writers.discard(writer)
                await self._send_json(
                    writer,
                    408,
                    {
                        "ok": False,
                        "error": "Hết thời gian chờ mảnh dữ liệu",
                        "offset": sess.received_bytes,
                    },
                )
                return

            if written_bytes < content_length:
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
    elif not await _drain_small_body(self, headers, reader, writer):
        return

    if not upload_id:
        await self._send_json(writer, 400, {"ok": False, "error": "Thiếu upload_id"})
        return

    cookie_pid = self._cookie_peer_id(headers) or peer_id
    sess = self._resumable_uploads.get(upload_id)
    if sess is None or sess.cancelled or upload_id in self._active_upload_cancels:
        await self._send_json(writer, 404, {"ok": False, "error": "Phiên tải lên không tồn tại"})
        return
    if sess.peer_id != cookie_pid:
        await self._send_json(writer, 403, {"ok": False, "error": "Không có quyền chốt phiên này"})
        return

    async with sess.lock:
        if (
            upload_id not in self._resumable_uploads
            or sess.cancelled
            or upload_id in self._active_upload_cancels
        ):
            with contextlib.suppress(OSError):
                if sess.temp_path.exists():
                    sess.temp_path.unlink()
            await self._send_json(writer, 404, {"ok": False, "error": "Phiên tải lên đã bị hủy"})
            return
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
        try:
            disk_size = await asyncio.to_thread(_stat_size, sess.temp_path)
        except OSError:
            disk_size = -1
        if disk_size != sess.total_size or disk_size != sess.received_bytes:
            self._resumable_uploads.pop(upload_id, None)
            if self._one_shot_resumable_id == upload_id:
                self._one_shot_resumable_id = None
                self._release_one_shot_claim()
            with contextlib.suppress(OSError):
                if sess.temp_path.exists():
                    sess.temp_path.unlink()
            await self._send_json(
                writer,
                409,
                {
                    "ok": False,
                    "error": "Kích thước tệp tạm không khớp dữ liệu đã nhận",
                    "offset": max(0, disk_size),
                    "total_size": sess.total_size,
                },
            )
            return

        final_path = self._resolve_unique_path(sess.final_path)
        sess.temp_path.replace(final_path)
        self._resumable_uploads.pop(upload_id, None)
        digest = sess.hasher.hexdigest()

    try:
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

        upload_rec = self._record_upload(
            peer_id=cookie_pid,
            name=final_path.name,
            rel_path=sess.display_name,
            size=sess.received_bytes,
            batch_id=sess.batch_id,
        )

        await self._send_json(
            writer,
            200,
            {
                "ok": True,
                "upload_id": upload_rec["id"],
                "filename": final_path.name,
                "rel_path": sess.display_name,
                "size": sess.received_bytes,
                "created_at": upload_rec["created_at"],
                "batch_id": sess.batch_id,
                "sha256": digest,
            },
        )
    finally:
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
    elif not await _drain_small_body(self, headers, reader, writer):
        return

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
    sess.cancelled = True
    self._active_upload_cancels.add(upload_id)
    async with sess.lock:
        self._resumable_uploads.pop(upload_id, None)
        if self._one_shot_resumable_id == upload_id:
            self._one_shot_resumable_id = None
            self._release_one_shot_claim()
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
