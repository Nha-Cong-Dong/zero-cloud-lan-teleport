"""Xử lý tuyến Web LAN Hub và chuyển tiếp relay 1-1 / nhóm cho `WebGuestHttpServer`."""

from __future__ import annotations

import asyncio
import time
import urllib.parse
from typing import TYPE_CHECKING

from teleport.net.web_guest_types import GuestScope

if TYPE_CHECKING:
    from teleport.net.web_guest import WebGuestHttpServer


async def _handle_hub_post(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    path: str,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    body = await self._read_json_body(headers, reader, writer)
    if body is None:
        return
    self._last_activity = time.monotonic()

    if self.scope is GuestScope.DROP_ONLY and path != "/api/peers/register":
        await self._send_json(
            writer,
            403,
            {"ok": False, "error": "Chế độ phòng thu tệp không hỗ trợ trao đổi giữa các khách"},
        )
        return

    if path == "/api/peers/register":
        raw_name = body.get("name", "")
        if not isinstance(raw_name, str):
            await self._send_json(writer, 400, {"ok": False, "error": "name phải là chuỗi"})
            return
        try:
            peer = self._hub.rename_peer(peer_id, client_ip, raw_name)
        except RuntimeError as e:
            await self._send_json(writer, 429, {"ok": False, "error": str(e)})
            return
        self._notify_peers_changed()
        await self._send_json(writer, 200, {"ok": True, "peer_id": peer.peer_id, "name": peer.name})
        return

    if path == "/api/peers/pair-request":
        target_id = body.get("target_id", "")
        if not isinstance(target_id, str):
            await self._send_json(writer, 400, {"ok": False, "error": "Thiếu target_id"})
            return
        try:
            req = self._hub.create_pair_request(peer_id, target_id)
        except KeyError as e:
            await self._send_json(writer, 404, {"ok": False, "error": str(e)})
            return
        except ValueError as e:
            await self._send_json(writer, 400, {"ok": False, "error": str(e)})
            return
        await self._send_json(writer, 200, {"ok": True, "request_id": req.request_id, "code": req.code})
        return

    if path == "/api/peers/pair-respond":
        request_id = body.get("request_id", "")
        accept = body.get("accept")
        if not isinstance(request_id, str) or type(accept) is not bool:
            await self._send_json(writer, 400, {"ok": False, "error": "Tham số không hợp lệ"})
            return
        try:
            res = self._hub.respond_pair_request(peer_id, request_id, accept)
        except KeyError as e:
            await self._send_json(writer, 404, {"ok": False, "error": str(e)})
            return
        except PermissionError as e:
            await self._send_json(writer, 403, {"ok": False, "error": str(e)})
            return
        await self._send_json(writer, 200, res)
        return

    if path == "/api/peers/pair-cancel":
        request_id = body.get("request_id", "")
        if not isinstance(request_id, str) or not request_id:
            await self._send_json(writer, 400, {"ok": False, "error": "Thiếu request_id"})
            return
        try:
            res = self._hub.cancel_pair_request(peer_id, request_id)
        except KeyError as e:
            await self._send_json(writer, 404, {"ok": False, "error": str(e)})
            return
        except PermissionError as e:
            await self._send_json(writer, 403, {"ok": False, "error": str(e)})
            return
        await self._send_json(writer, 200, res)
        return

    if path == "/api/peers/unpair":
        target_id = body.get("target_id", "")
        if not isinstance(target_id, str) or not target_id:
            await self._send_json(writer, 400, {"ok": False, "error": "Thiếu target_id"})
            return
        self._hub.unpair(peer_id, target_id)
        await self._send_json(writer, 200, {"ok": True})
        return

    if path == "/api/peers/message":
        target_id = body.get("target_id", "")
        text = body.get("text", "")
        if not isinstance(target_id, str) or not isinstance(text, str):
            await self._send_json(writer, 400, {"ok": False, "error": "Tham số không hợp lệ"})
            return
        try:
            item = self._hub.send_peer_text(peer_id, target_id, text)
        except PermissionError as e:
            await self._send_json(writer, 403, {"ok": False, "error": str(e)})
            return
        except RuntimeError:
            await self._send_json(writer, 429, {"ok": False, "error": "Gửi tin nhắn quá nhanh"})
            return
        except OverflowError as e:
            await self._send_json(writer, 413, {"ok": False, "error": str(e)})
            return
        except ValueError as e:
            await self._send_json(writer, 400, {"ok": False, "error": str(e)})
            return
        await self._send_json(writer, 200, {"ok": True, "item": item})
        return

    await self._send_json(writer, 404, {"ok": False, "error": "Not Found"})


async def _handle_relay_offer(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    self._hub.ensure_peer(peer_id, client_ip)
    body = await self._read_json_body(headers, reader, writer)
    if body is None:
        return
    self._last_activity = time.monotonic()
    target_id = body.get("target_id", "")
    filename = body.get("filename", "")
    size = body.get("size", 0)
    if not isinstance(target_id, str) or not isinstance(filename, str) or type(size) is not int:
        await self._send_json(writer, 400, {"ok": False, "error": "Tham số offer không hợp lệ"})
        return
    try:
        entry = self._hub.create_offer(peer_id, target_id, filename, size)
    except PermissionError as e:
        await self._send_json(writer, 403, {"ok": False, "error": str(e)})
        return
    except KeyError as e:
        await self._send_json(writer, 404, {"ok": False, "error": str(e)})
        return
    except ValueError as e:
        await self._send_json(writer, 400, {"ok": False, "error": str(e)})
        return
    await self._send_json(
        writer,
        200,
        {"ok": True, "relay_id": entry.relay_id, "mode": entry.mode, "filename": entry.filename},
    )


async def _handle_relay_offer_group(
    self: WebGuestHttpServer,
    client_ip: str,
    peer_id: str,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    self._hub.ensure_peer(peer_id, client_ip)
    body = await self._read_json_body(headers, reader, writer)
    if body is None:
        return
    self._last_activity = time.monotonic()
    target_ids = body.get("target_ids", [])
    filename = body.get("filename", "")
    size = body.get("size", 0)
    if (
        not isinstance(target_ids, list)
        or not all(isinstance(t, str) for t in target_ids)
        or not isinstance(filename, str)
        or type(size) is not int
    ):
        await self._send_json(writer, 400, {"ok": False, "error": "Tham số offer-group không hợp lệ"})
        return
    try:
        group = self._hub.create_group_offer(peer_id, target_ids, filename, size)
    except PermissionError as e:
        await self._send_json(writer, 403, {"ok": False, "error": str(e)})
        return
    except KeyError as e:
        await self._send_json(writer, 404, {"ok": False, "error": str(e)})
        return
    except ValueError as e:
        await self._send_json(writer, 400, {"ok": False, "error": str(e)})
        return
    await self._send_json(
        writer,
        200,
        {
            "ok": True,
            "group_id": group.group_id,
            "relay_id": group.group_id,
            "mode": group.mode,
            "filename": group.filename,
            "to_ids": list(group.to_peers),
        },
    )


async def _handle_relay_upload(
    self: WebGuestHttpServer,
    relay_id: str,
    peer_id: str,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    group = self._hub.get_group(relay_id)
    if group is not None and not group.cancelled:
        if group.from_peer != peer_id:
            await self._send_json(writer, 403, {"ok": False, "error": "Không đúng thiết bị gửi"})
            return
        self._last_activity = time.monotonic()
        if group.mode == "buffer":
            buf = bytearray()
            cap = self._hub._effective_ram_cap()
            reserved = 0
            try:
                async for chunk in self._iter_request_body(headers, reader):
                    if len(buf) + len(chunk) > cap or not self._hub.reserve_buffer_bytes(len(chunk)):
                        self._hub.cancel_relay(relay_id, actor_peer=peer_id, reason="Vượt ngưỡng bộ đệm RAM")
                        await self._send_json(writer, 507, {"ok": False, "error": "Bộ đệm RAM đã đầy"})
                        return
                    reserved += len(chunk)
                    buf.extend(chunk)
                self._hub.release_buffer_bytes(reserved)
                reserved = 0
                self._hub.store_group_buffered_upload(relay_id, peer_id, bytes(buf))
            except MemoryError as e:
                await self._send_json(writer, 507, {"ok": False, "error": str(e)})
                return
            except (asyncio.IncompleteReadError, ValueError) as e:
                await self._send_json(writer, 400, {"ok": False, "error": str(e)})
                return
            except KeyError as e:
                await self._send_json(writer, 404, {"ok": False, "error": str(e)})
                return
            finally:
                if reserved > 0:
                    self._hub.release_buffer_bytes(reserved)
            await self._send_json(
                writer, 200, {"ok": True, "size": len(buf), "mode": "buffer", "group_id": relay_id}
            )
            return

        try:
            sent = await self._hub.pump_group_stream_upload(
                relay_id,
                peer_id,
                self._iter_request_body(headers, reader),
            )
            await self._send_json(
                writer, 200, {"ok": True, "size": sent, "mode": "stream", "group_id": relay_id}
            )
        except MemoryError as e:
            await self._send_json(writer, 507, {"ok": False, "error": str(e)})
        except ConnectionAbortedError as e:
            await self._send_json(writer, 410, {"ok": False, "error": str(e)})
        except TimeoutError as e:
            self._hub.cancel_relay(relay_id, actor_peer=peer_id, reason="Hết thời gian chờ truyền dữ liệu")
            await self._send_json(writer, 504, {"ok": False, "error": str(e)})
        except (asyncio.IncompleteReadError, ValueError) as e:
            self._hub.cancel_relay(relay_id, actor_peer=peer_id, reason="Dữ liệu tải lên bị gián đoạn")
            await self._send_json(writer, 400, {"ok": False, "error": str(e)})
        except KeyError as e:
            await self._send_json(writer, 404, {"ok": False, "error": str(e)})
        return

    entry = self._hub.get_relay(relay_id)
    if entry is None or entry.cancelled:
        await self._send_json(writer, 404, {"ok": False, "error": "Phiên chuyển tiếp không tồn tại"})
        return
    if entry.from_peer != peer_id:
        await self._send_json(writer, 403, {"ok": False, "error": "Không đúng thiết bị gửi"})
        return

    self._last_activity = time.monotonic()
    if entry.mode == "buffer":
        buf = bytearray()
        cap = self._hub._effective_ram_cap()
        reserved = 0
        try:
            async for chunk in self._iter_request_body(headers, reader):
                if len(buf) + len(chunk) > cap or not self._hub.reserve_buffer_bytes(len(chunk)):
                    self._hub.cancel_relay(relay_id, actor_peer=peer_id, reason="Vượt ngưỡng bộ đệm RAM")
                    await self._send_json(writer, 507, {"ok": False, "error": "Bộ đệm RAM đã đầy"})
                    return
                reserved += len(chunk)
                buf.extend(chunk)
            self._hub.release_buffer_bytes(reserved)
            reserved = 0
            self._hub.store_buffered_upload(relay_id, peer_id, bytes(buf))
        except MemoryError as e:
            await self._send_json(writer, 507, {"ok": False, "error": str(e)})
            return
        except (asyncio.IncompleteReadError, ValueError) as e:
            await self._send_json(writer, 400, {"ok": False, "error": str(e)})
            return
        except KeyError as e:
            await self._send_json(writer, 404, {"ok": False, "error": str(e)})
            return
        finally:
            if reserved > 0:
                self._hub.release_buffer_bytes(reserved)
        await self._send_json(writer, 200, {"ok": True, "size": len(buf), "mode": "buffer"})
        return

    try:
        sent = await self._hub.pump_stream_upload(
            relay_id,
            peer_id,
            self._iter_request_body(headers, reader),
        )
        await self._send_json(writer, 200, {"ok": True, "size": sent, "mode": "stream"})
    except TimeoutError as e:
        await self._send_json(writer, 504, {"ok": False, "error": str(e)})
    except ConnectionAbortedError as e:
        await self._send_json(writer, 410, {"ok": False, "error": str(e)})
    except (asyncio.IncompleteReadError, ValueError) as e:
        self._hub.cancel_relay(relay_id, actor_peer=peer_id, reason="Dữ liệu tải lên bị gián đoạn")
        await self._send_json(writer, 400, {"ok": False, "error": str(e)})
    except KeyError as e:
        await self._send_json(writer, 404, {"ok": False, "error": str(e)})


async def _handle_relay_download(
    self: WebGuestHttpServer,
    relay_id: str,
    peer_id: str,
    writer: asyncio.StreamWriter,
) -> None:
    headers_sent = False

    async def _send_stream_headers(filename: str, size: int) -> None:
        nonlocal headers_sent
        headers_sent = True
        ascii_filename = urllib.parse.quote(filename)
        cd_val = f"attachment; filename=\"{ascii_filename}\"; filename*=UTF-8''{ascii_filename}"
        lines = [
            "HTTP/1.1 200 OK",
            "Content-Type: application/octet-stream",
            f"Content-Disposition: {cd_val}",
            "Cache-Control: no-store",
            "Connection: close",
        ]
        if size >= 0:
            lines.append(f"Content-Length: {size}")
        lines.append("\r\n")
        writer.write("\r\n".join(lines).encode("latin1"))
        await writer.drain()

    group = self._hub.get_group(relay_id)
    if group is not None and not group.cancelled:
        if peer_id not in group.downloaders:
            await self._send_json(writer, 403, {"ok": False, "error": "Không đúng thiết bị nhận"})
            return
        self._last_activity = time.monotonic()
        if group.mode == "buffer":
            try:
                filename, data = self._hub.pop_group_buffered_download(relay_id, peer_id)
            except ValueError as e:
                await self._send_json(writer, 409, {"ok": False, "error": str(e)})
                return
            ascii_filename = urllib.parse.quote(filename)
            cd_val = f"attachment; filename=\"{ascii_filename}\"; filename*=UTF-8''{ascii_filename}"
            await self._send_response(
                writer,
                200,
                "application/octet-stream",
                data,
                extra_headers={"Content-Disposition": cd_val, "Cache-Control": "no-store"},
            )
            return
        try:
            await self._hub.serve_group_stream_download(relay_id, peer_id, _send_stream_headers, writer)
        except TimeoutError as e:
            if not headers_sent:
                await self._send_json(writer, 504, {"ok": False, "error": str(e)})
        except ConnectionAbortedError:
            pass
        except ValueError as e:
            if not headers_sent:
                await self._send_json(writer, 409, {"ok": False, "error": str(e)})
        return

    entry = self._hub.get_relay(relay_id)
    if entry is None or entry.cancelled:
        await self._send_json(writer, 404, {"ok": False, "error": "Phiên chuyển tiếp không tồn tại"})
        return
    if entry.to_peer != peer_id:
        await self._send_json(writer, 403, {"ok": False, "error": "Không đúng thiết bị nhận"})
        return

    self._last_activity = time.monotonic()
    if entry.mode == "buffer":
        try:
            filename, data = self._hub.pop_buffered_download(relay_id, peer_id)
        except ValueError as e:
            await self._send_json(writer, 409, {"ok": False, "error": str(e)})
            return
        ascii_filename = urllib.parse.quote(filename)
        cd_val = f"attachment; filename=\"{ascii_filename}\"; filename*=UTF-8''{ascii_filename}"
        await self._send_response(
            writer,
            200,
            "application/octet-stream",
            data,
            extra_headers={"Content-Disposition": cd_val, "Cache-Control": "no-store"},
        )
        return

    try:
        await self._hub.serve_stream_download(relay_id, peer_id, _send_stream_headers, writer)
    except TimeoutError as e:
        if not headers_sent:
            await self._send_json(writer, 504, {"ok": False, "error": str(e)})
    except ConnectionAbortedError:
        pass
    except ValueError as e:
        if not headers_sent:
            await self._send_json(writer, 409, {"ok": False, "error": str(e)})


async def _handle_relay_cancel(
    self: WebGuestHttpServer,
    relay_id: str,
    peer_id: str,
    writer: asyncio.StreamWriter,
) -> None:
    try:
        cancelled = self._hub.cancel_relay(relay_id, actor_peer=peer_id)
    except PermissionError as e:
        await self._send_json(writer, 403, {"ok": False, "error": str(e)})
        return
    await self._send_json(writer, 200, {"ok": cancelled})


async def _handle_relay_reoffer(
    self: WebGuestHttpServer,
    peer_id: str,
    headers: dict[str, str],
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    body = await self._read_json_body(headers, reader, writer)
    if body is None:
        return
    from_id = body.get("from_id", "")
    filename = body.get("filename", "")
    if not isinstance(from_id, str) or not from_id or not isinstance(filename, str):
        await self._send_json(writer, 400, {"ok": False, "error": "Thiếu tham số from_id/filename"})
        return
    try:
        res = self._hub.request_reoffer(peer_id, from_id, filename)
    except PermissionError as e:
        await self._send_json(writer, 403, {"ok": False, "error": str(e)})
        return
    await self._send_json(writer, 200, res)
