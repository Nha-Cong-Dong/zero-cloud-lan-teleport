"""Xác thực PIN/token, khóa IP và đọc/ghi HTTP cho `WebGuestHttpServer`."""

from __future__ import annotations

import asyncio
import hmac
import json
import secrets
import time
from typing import TYPE_CHECKING, Any

from teleport.net.web_guest_types import (
    _HTTP_BODY_READ_TIMEOUT,
    _MAX_HUB_JSON_BYTES,
    _MAX_TRACKED_AUTH_IPS,
    KEEP_ALIVE_MAX_REQUESTS,
    KEEP_ALIVE_TIMEOUT,
    MAX_AUTH_BODY_BYTES,
)
from teleport.net.web_hub import STREAM_CHUNK_SIZE

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from teleport.net.web_guest import WebGuestHttpServer


def _extract_cookie(headers: dict[str, str], name: str) -> str:
    raw_cookie = headers.get("cookie", "")
    if not raw_cookie:
        return ""
    prefix = f"{name}="
    for cookie in raw_cookie.split(";"):
        part = cookie.strip()
        if part.startswith(prefix):
            return part[len(prefix) :].strip()
    return ""


def _cookie_peer_id(headers: dict[str, str]) -> str | None:
    raw = _extract_cookie(headers, "teleport_peer")
    if 16 <= len(raw) <= 64 and all(ch in "0123456789abcdefABCDEF" for ch in raw):
        return raw.lower()
    return None


def _resolve_peer_id(headers: dict[str, str]) -> str:
    cookie_pid = _cookie_peer_id(headers)
    if cookie_pid is not None:
        return cookie_pid
    return secrets.token_hex(16)


def _token_matches(self: WebGuestHttpServer, req_token: str) -> bool:
    return bool(req_token) and hmac.compare_digest(
        req_token.encode("utf-8", errors="replace"),
        self.token.encode("utf-8"),
    )


def _is_ip_locked(self: WebGuestHttpServer, client_ip: str) -> bool:
    now = time.monotonic()
    entry = self._failed_auth.get(client_ip)
    if entry is None:
        return False
    fails, unlock_at = entry
    if fails >= self.max_failed_attempts:
        if now < unlock_at:
            return True
        del self._failed_auth[client_ip]
    return False


def _record_auth_failure(self: WebGuestHttpServer, client_ip: str) -> int:
    now = time.monotonic()
    prev_fails = self._failed_auth.get(client_ip, (0, 0.0))[0]
    fails = prev_fails + 1
    unlock_at = now + self.auth_lockout_seconds if fails >= self.max_failed_attempts else 0.0
    if len(self._failed_auth) >= _MAX_TRACKED_AUTH_IPS and client_ip not in self._failed_auth:
        expired = [
            ip for ip, (f, u) in self._failed_auth.items() if f >= self.max_failed_attempts and now >= u
        ]
        for ip in expired:
            del self._failed_auth[ip]
        if len(self._failed_auth) >= _MAX_TRACKED_AUTH_IPS:
            oldest = next(iter(self._failed_auth))
            del self._failed_auth[oldest]
    self._failed_auth[client_ip] = (fails, unlock_at)
    return 429 if fails >= self.max_failed_attempts else 403


def _verify_client_auth(self: WebGuestHttpServer, client_ip: str, req_token: str) -> int | None:
    """Kiểm tra khóa IP và so sánh token theo thời gian hằng. Trả mã lỗi HTTP hoặc None nếu đạt."""
    if self._is_ip_locked(client_ip):
        return 429
    if self._token_matches(req_token):
        self._failed_auth.pop(client_ip, None)
        return None
    return self._record_auth_failure(client_ip)


async def _handle_post_auth(
    self: WebGuestHttpServer,
    client_ip: str,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    """Xác thực mã PIN 6 số và cấp cookie `teleport_token` cho trình duyệt khách."""
    if self._consumed:
        await self._send_response(
            writer,
            410,
            "application/json; charset=utf-8",
            json.dumps(
                {"ok": False, "error": "Phiên chỉ dùng một lần đã kết thúc"},
                ensure_ascii=False,
            ).encode("utf-8"),
        )
        return
    if self._is_ip_locked(client_ip):
        entry = self._failed_auth.get(client_ip)
        retry_after = (
            max(1, int(entry[1] - time.monotonic())) if entry is not None else int(self.auth_lockout_seconds)
        )
        await self._send_response(
            writer,
            429,
            "application/json; charset=utf-8",
            json.dumps(
                {
                    "ok": False,
                    "error": "Nhập sai mã quá nhiều lần. Vui lòng thử lại sau.",
                    "retry_after": retry_after,
                },
                ensure_ascii=False,
            ).encode("utf-8"),
            extra_headers={"Retry-After": str(retry_after)},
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
    if content_length > MAX_AUTH_BODY_BYTES:
        await self._send_response(
            writer,
            413,
            "application/json; charset=utf-8",
            json.dumps({"ok": False, "error": "Yêu cầu xác thực quá lớn"}, ensure_ascii=False).encode(
                "utf-8"
            ),
        )
        return

    try:
        raw_body = await asyncio.wait_for(
            reader.readexactly(content_length),
            timeout=_HTTP_BODY_READ_TIMEOUT,
        )
    except (asyncio.IncompleteReadError, TimeoutError):
        await self._send_response(writer, 400, "text/plain", b"Incomplete body\n")
        return

    content_type = headers.get("content-type", "").lower()
    if "application/json" in content_type:
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            await self._send_response(writer, 400, "text/plain", b"Invalid JSON\n")
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("pin"), str):
            await self._send_response(writer, 400, "text/plain", b"Missing pin field\n")
            return
        raw_pin = payload["pin"]
    else:
        try:
            raw_pin = raw_body.decode("utf-8")
        except UnicodeDecodeError:
            await self._send_response(writer, 400, "text/plain", b"Invalid UTF-8\n")
            return

    normalized = "".join(ch for ch in raw_pin.strip() if ch not in " -")
    pin_ok = (
        self.pin is not None
        and bool(normalized)
        and hmac.compare_digest(
            normalized.encode("utf-8", errors="replace"),
            self.pin.encode("utf-8"),
        )
    )
    if pin_ok:
        self._failed_auth.pop(client_ip, None)
        peer_id = self._resolve_peer_id(headers)
        self._hub.ensure_peer(peer_id, client_ip)
        await self._send_response(
            writer,
            200,
            "application/json; charset=utf-8",
            json.dumps({"ok": True}).encode("utf-8"),
            extra_headers={"Cache-Control": "no-store"},
            set_cookies=[
                f"teleport_peer={peer_id}; Path=/; HttpOnly; SameSite=Strict",
                f"teleport_token={self.token}; Path=/; HttpOnly; SameSite=Strict",
            ],
        )
        return

    err_code = self._record_auth_failure(client_ip)
    fails, unlock_at = self._failed_auth.get(client_ip, (0, 0.0))
    if err_code == 429:
        retry_after = (
            max(1, int(unlock_at - time.monotonic())) if unlock_at > 0 else int(self.auth_lockout_seconds)
        )
        payload_err: dict[str, Any] = {
            "ok": False,
            "error": "Nhập sai mã quá nhiều lần. Vui lòng thử lại sau.",
            "retry_after": retry_after,
        }
        extra = {"Retry-After": str(retry_after)}
    else:
        remaining = max(0, self.max_failed_attempts - fails)
        payload_err = {
            "ok": False,
            "error": "Mã PIN không chính xác.",
            "remaining_attempts": remaining,
        }
        extra = None
    await self._send_response(
        writer,
        err_code,
        "application/json; charset=utf-8",
        json.dumps(payload_err, ensure_ascii=False).encode("utf-8"),
        extra_headers=extra,
    )


async def _send_json(
    self: WebGuestHttpServer,
    writer: asyncio.StreamWriter,
    status_code: int,
    payload: dict[str, Any],
) -> None:
    await self._send_response(
        writer,
        status_code,
        "application/json; charset=utf-8",
        json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    )


async def _read_json_body(
    self: WebGuestHttpServer,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> dict[str, Any] | None:
    try:
        content_length = int(headers.get("content-length", "0"))
    except ValueError:
        await self._send_json(writer, 400, {"ok": False, "error": "Invalid Content-Length"})
        return None
    if content_length < 0 or content_length > _MAX_HUB_JSON_BYTES:
        await self._send_json(writer, 413, {"ok": False, "error": "Payload Too Large"})
        return None
    if content_length == 0:
        return {}
    try:
        raw = await asyncio.wait_for(
            reader.readexactly(content_length),
            timeout=_HTTP_BODY_READ_TIMEOUT,
        )
        data = json.loads(raw.decode("utf-8"))
    except (asyncio.IncompleteReadError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError):
        await self._send_json(writer, 400, {"ok": False, "error": "Invalid JSON"})
        return None
    if not isinstance(data, dict):
        await self._send_json(writer, 400, {"ok": False, "error": "JSON object required"})
        return None
    return data


async def _iter_request_body(
    self: WebGuestHttpServer,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
) -> AsyncIterator[bytes]:
    te = headers.get("transfer-encoding", "").lower()
    if "chunked" in te:
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout=_HTTP_BODY_READ_TIMEOUT)
            if not line:
                raise asyncio.IncompleteReadError(b"", None)
            hex_part = line.split(b";", 1)[0].strip()
            chunk_len = int(hex_part, 16)
            if chunk_len < 0:
                raise ValueError("Invalid chunk size")
            if chunk_len == 0:
                await asyncio.wait_for(reader.readexactly(2), timeout=_HTTP_BODY_READ_TIMEOUT)
                break
            remaining = chunk_len
            while remaining > 0:
                part = await asyncio.wait_for(
                    reader.read(min(STREAM_CHUNK_SIZE, remaining)),
                    timeout=_HTTP_BODY_READ_TIMEOUT,
                )
                if not part:
                    raise asyncio.IncompleteReadError(b"", remaining)
                remaining -= len(part)
                self._last_activity = time.monotonic()
                yield part
            await asyncio.wait_for(reader.readexactly(2), timeout=_HTTP_BODY_READ_TIMEOUT)
        return

    content_length = int(headers.get("content-length", "0"))
    if content_length < 0:
        raise ValueError("Invalid Content-Length")
    remaining = content_length
    while remaining > 0:
        part = await asyncio.wait_for(
            reader.read(min(STREAM_CHUNK_SIZE, remaining)),
            timeout=_HTTP_BODY_READ_TIMEOUT,
        )
        if not part:
            raise asyncio.IncompleteReadError(b"", remaining)
        remaining -= len(part)
        self._last_activity = time.monotonic()
        yield part


async def _send_response(
    self: WebGuestHttpServer,
    writer: asyncio.StreamWriter,
    status_code: int,
    content_type: str,
    body: bytes,
    extra_headers: dict[str, str] | None = None,
    set_cookies: list[str] | None = None,
) -> None:
    reasons = {
        200: "OK",
        206: "Partial Content",
        304: "Not Modified",
        400: "Bad Request",
        403: "Forbidden",
        404: "Not Found",
        405: "Method Not Allowed",
        408: "Request Timeout",
        409: "Conflict",
        410: "Gone",
        413: "Payload Too Large",
        429: "Too Many Requests",
        500: "Internal Server Error",
        504: "Gateway Timeout",
        507: "Insufficient Storage",
    }
    reason = reasons.get(status_code, "Unknown")
    lines = [
        f"HTTP/1.1 {status_code} {reason}",
    ]
    if status_code != 304:
        lines.append(f"Content-Type: {content_type}")
        lines.append(f"Content-Length: {len(body)}")
    has_conn = bool(extra_headers and any(k.lower() == "connection" for k in extra_headers))
    if not has_conn:
        if (200 <= status_code < 300 or status_code == 304) and writer in self._keep_alive_writers:
            lines.append("Connection: keep-alive")
            lines.append(f"Keep-Alive: timeout={int(KEEP_ALIVE_TIMEOUT)}, max={KEEP_ALIVE_MAX_REQUESTS}")
        else:
            self._keep_alive_writers.discard(writer)
            lines.append("Connection: close")
    elif extra_headers and any(
        k.lower() == "connection" and "close" in v.lower() for k, v in extra_headers.items()
    ):
        self._keep_alive_writers.discard(writer)
    extra_lower = {k.lower() for k in extra_headers} if extra_headers else set()
    if "x-content-type-options" not in extra_lower:
        lines.append("X-Content-Type-Options: nosniff")
    if "referrer-policy" not in extra_lower:
        lines.append("Referrer-Policy: no-referrer")
    if content_type.lower().startswith("text/html") and "x-frame-options" not in extra_lower:
        lines.append("X-Frame-Options: DENY")
    if extra_headers:
        for k, v in extra_headers.items():
            lines.append(f"{k}: {v}")
    if set_cookies:
        for ck in set_cookies:
            lines.append(f"Set-Cookie: {ck}")
    lines.append("\r\n")
    writer.write("\r\n".join(lines).encode("latin1") + body)
    await writer.drain()
