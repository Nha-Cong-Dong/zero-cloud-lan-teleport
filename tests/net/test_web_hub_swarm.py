"""Kiểm thử tự động Web LAN Hub 1-lên-N (SwarmRelayGroup) và bộ nhớ đệm Host."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import http.client
import json
import os
import urllib.parse
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from teleport.net import web_hub
from teleport.net.web_guest import HOST_CHUNK_CACHE_MAX_BYTES, WebGuestHttpServer
from teleport.net.web_hub import STREAM_RING_MAX_BYTES


def _parse_cookies(headers: list[tuple[str, str]], cookies: dict[str, str]) -> None:
    for key, val in headers:
        if key.lower() != "set-cookie":
            continue
        pair = val.split(";", 1)[0].strip()
        if "=" in pair:
            ck_name, ck_val = pair.split("=", 1)
            cookies[ck_name.strip()] = ck_val.strip()


def _http_sync(
    host: str,
    port: int,
    method: str,
    path: str,
    cookies: dict[str, str],
    body: bytes | None = None,
    extra_headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=15)
    try:
        req_headers = dict(extra_headers or {})
        if cookies:
            req_headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
        conn.request(method, path, body=body, headers=req_headers)
        resp = conn.getresponse()
        _parse_cookies(resp.getheaders(), cookies)
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        data = resp.read()
        return resp.status, hdrs, data
    finally:
        conn.close()


class _HubPeerClient:
    """Máy khách Web LAN Hub nhẹ dùng cookie và kết nối SSE thực qua loopback."""

    def __init__(self, port: int, token: str) -> None:
        self.port = port
        self.token = token
        self.cookies: dict[str, str] = {}
        self.peer_id = ""
        self.queue: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue()
        self.history: list[tuple[str, dict[str, Any]]] = []
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._sse_task: asyncio.Task[None] | None = None

    async def connect(self, name: str) -> None:
        status, _, _ = await self.request("GET", f"/?token={urllib.parse.quote(self.token)}")
        assert status == 200
        status, _, info_raw = await self.request("GET", "/api/info")
        assert status == 200
        self.peer_id = str(json.loads(info_raw)["peer_id"])

        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        self._reader = reader
        self._writer = writer
        cookie_hdr = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        req = (
            "GET /api/events HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            f"Cookie: {cookie_hdr}\r\n"
            "Accept: text/event-stream\r\n\r\n"
        ).encode("latin1")
        writer.write(req)
        await writer.drain()

        # Đọc hết header HTTP trước khi đọc sự kiện SSE
        raw_hdr = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
        assert b"200 OK" in raw_hdr
        self._sse_task = asyncio.create_task(self._sse_loop(reader))
        init_payload = await self.wait_event("init", timeout=5.0)
        assert init_payload["peer_id"] == self.peer_id

        reg_status, _, reg_raw = await self.post_json("/api/peers/register", {"name": name})
        assert reg_status == 200, reg_raw

    async def _sse_loop(self, reader: asyncio.StreamReader) -> None:
        buf = b""
        while True:
            chunk = await reader.read(4096)
            if not chunk:
                return
            buf += chunk
            while b"\n\n" in buf or b"\r\n\r\n" in buf:
                sep = b"\r\n\r\n" if b"\r\n\r\n" in buf else b"\n\n"
                if b"\n\n" in buf and (b"\r\n\r\n" not in buf or buf.index(b"\n\n") < buf.index(b"\r\n\r\n")):
                    sep = b"\n\n"
                raw_frame, buf = buf.split(sep, 1)
                ev_name = "message"
                data_lines: list[str] = []
                for line in raw_frame.decode("utf-8", errors="replace").splitlines():
                    if line.startswith("event:"):
                        ev_name = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line.split(":", 1)[1].strip())
                if data_lines:
                    payload = json.loads("\n".join(data_lines))
                    item = (ev_name, payload)
                    self.history.append(item)
                    await self.queue.put(item)

    async def wait_event(
        self,
        event_name: str,
        *,
        predicate: Any = None,
        timeout: float = 8.0,
    ) -> dict[str, Any]:
        for idx, (ev, pl) in enumerate(list(self.history)):
            if ev == event_name and (predicate is None or predicate(pl)):
                self.history.pop(idx)
                return pl
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            rem = max(0.05, deadline - loop.time())
            ev, pl = await asyncio.wait_for(self.queue.get(), timeout=rem)
            if ev == event_name and (predicate is None or predicate(pl)):
                if (ev, pl) in self.history:
                    self.history.remove((ev, pl))
                return pl

    async def request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        return await asyncio.to_thread(
            _http_sync, "127.0.0.1", self.port, method, path, self.cookies, body, headers
        )

    async def post_json(self, path: str, data: dict[str, Any]) -> tuple[int, dict[str, str], bytes]:
        raw = json.dumps(data).encode("utf-8")
        return await self.request("POST", path, body=raw, headers={"Content-Type": "application/json"})

    async def stream_upload_bytes(
        self,
        relay_id: str,
        payload: bytes,
        chunk_size: int = 256 * 1024,
    ) -> tuple[int, bytes]:
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        try:
            cookie_hdr = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            hdr = (
                f"POST /api/relay/upload/{relay_id} HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Cookie: {cookie_hdr}\r\n"
                f"Content-Length: {len(payload)}\r\n"
                "Connection: close\r\n\r\n"
            ).encode("latin1")
            writer.write(hdr)
            await writer.drain()
            for off in range(0, len(payload), chunk_size):
                writer.write(payload[off : off + chunk_size])
                await writer.drain()
                await asyncio.sleep(0)
            resp_hdr = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=15.0)
            status_line = resp_hdr.split(b"\r\n", 1)[0].decode("latin1")
            status = int(status_line.split(" ")[1])
            body = await asyncio.wait_for(reader.read(), timeout=15.0)
            return status, body
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def stream_download_bytes(self, relay_id: str) -> tuple[int, bytes]:
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        try:
            cookie_hdr = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            hdr = (
                f"GET /api/relay/download/{relay_id} HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.port}\r\n"
                f"Cookie: {cookie_hdr}\r\n"
                "Connection: close\r\n\r\n"
            ).encode("latin1")
            writer.write(hdr)
            await writer.drain()
            resp_hdr = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=15.0)
            status_line = resp_hdr.split(b"\r\n", 1)[0].decode("latin1")
            status = int(status_line.split(" ")[1])
            content_len = -1
            for line in resp_hdr.decode("latin1").splitlines()[1:]:
                if line.lower().startswith("content-length:"):
                    content_len = int(line.split(":", 1)[1].strip())
            body = await asyncio.wait_for(reader.read(), timeout=20.0)
            if content_len >= 0:
                assert len(body) == content_len, f"Header Content-Length={content_len}, actual={len(body)}"
            return status, body
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def close(self) -> None:
        if self._sse_task is not None:
            self._sse_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._sse_task
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(Exception):
                await self._writer.wait_closed()


async def _pair(a: _HubPeerClient, b: _HubPeerClient) -> None:
    st, _, raw = await a.post_json("/api/peers/pair-request", {"target_id": b.peer_id})
    assert st == 200, raw
    req = await b.wait_event("pair_request", predicate=lambda p: p.get("from_id") == a.peer_id)
    st2, _, raw2 = await b.post_json(
        "/api/peers/pair-respond", {"request_id": req["request_id"], "accept": True}
    )
    assert st2 == 200, raw2
    await a.wait_event(
        "pair_updated", predicate=lambda p: p.get("peer_id") == b.peer_id and p.get("paired") is True
    )
    await b.wait_event(
        "pair_updated", predicate=lambda p: p.get("peer_id") == a.peer_id and p.get("paired") is True
    )


@pytest.fixture
async def hub_server(tmp_path: Path) -> AsyncIterator[WebGuestHttpServer]:
    up = tmp_path / "uploads"
    up.mkdir()
    server = WebGuestHttpServer(token="swarmtok", upload_dir=up)
    await server.start(host="127.0.0.1", port=0)
    try:
        yield server
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_hub_group_buffer_1_upload_3_downloads(hub_server: WebGuestHttpServer) -> None:
    clients = [_HubPeerClient(hub_server.port, "swarmtok") for _ in range(4)]
    for idx, cl in enumerate(clients):
        await cl.connect(f"May-{idx}")
    try:
        a, b, c, d = clients
        await _pair(a, b)
        await _pair(a, c)
        await _pair(a, d)

        payload = os.urandom(128 * 1024 + 321)
        st, _, raw = await a.post_json(
            "/api/relay/offer-group",
            {"target_ids": [b.peer_id, c.peer_id, d.peer_id], "filename": "nhom.bin", "size": len(payload)},
        )
        assert st == 200, raw
        offer_res = json.loads(raw)
        assert offer_res["mode"] == "buffer"
        gid = str(offer_res["group_id"])

        for receiver in (b, c, d):
            ev = await receiver.wait_event("relay_offer", predicate=lambda p: p.get("group_id") == gid)
            assert ev["filename"] == "nhom.bin"

        up_st, up_raw = await a.stream_upload_bytes(gid, payload)
        assert up_st == 200, up_raw
        # Phải giữ đúng 1 bản đệm RAM dùng chung cho cả 3 máy nhận
        assert hub_server._hub.current_buffered_bytes() == len(payload)

        dl_b_st, dl_b_data = await b.stream_download_bytes(gid)
        assert dl_b_st == 200
        assert dl_b_data == payload
        # Tải lần 2 bởi cùng máy phải bị từ chối
        dup_st, _ = await b.stream_download_bytes(gid)
        assert dup_st == 409

        dl_c, dl_d = await asyncio.gather(c.stream_download_bytes(gid), d.stream_download_bytes(gid))
        assert dl_c == (200, payload)
        assert dl_d == (200, payload)

        # Máy cuối cùng tải xong phải tự dọn sạch bộ đệm RAM
        assert hub_server._hub.current_buffered_bytes() == 0
        await a.wait_event("relay_done", predicate=lambda p: p.get("group_id") == gid)
    finally:
        for cl in clients:
            await cl.close()


@pytest.mark.asyncio
async def test_web_hub_group_stream_ring_1_upload_3_downloads(hub_server: WebGuestHttpServer) -> None:
    hub_server._hub._threshold_override = 128 * 1024
    clients = [_HubPeerClient(hub_server.port, "swarmtok") for _ in range(4)]
    for idx, cl in enumerate(clients):
        await cl.connect(f"Stream-{idx}")
    try:
        a, b, c, d = clients
        await _pair(a, b)
        await _pair(a, c)
        await _pair(a, d)

        payload = (b"ZCL-SWARM-RING-" * 200_000)[: 2 * 1024 * 1024 + 777]
        expected_hash = hashlib.sha256(payload).hexdigest()

        st, _, raw = await a.post_json(
            "/api/relay/offer-group",
            {"target_ids": [b.peer_id, c.peer_id, d.peer_id], "filename": "lon.bin", "size": len(payload)},
        )
        assert st == 200, raw
        offer_res = json.loads(raw)
        assert offer_res["mode"] == "stream"
        gid = str(offer_res["group_id"])

        dl_tasks = [asyncio.create_task(peer.stream_download_bytes(gid)) for peer in (b, c, d)]
        await a.wait_event("relay_ready", predicate=lambda p: p.get("group_id") == gid)

        group = hub_server._hub.get_group(gid)
        assert group is not None
        assert group.ring_bytes <= STREAM_RING_MAX_BYTES

        up_st, up_raw = await a.stream_upload_bytes(gid, payload, chunk_size=128 * 1024)
        assert up_st == 200, up_raw
        results = await asyncio.gather(*dl_tasks)
        for st_dl, body_dl in results:
            assert st_dl == 200
            assert hashlib.sha256(body_dl).hexdigest() == expected_hash
            assert len(body_dl) == len(payload)

        await a.wait_event("relay_done", predicate=lambda p: p.get("group_id") == gid)
        assert hub_server._hub.get_group(gid) is None
    finally:
        for cl in clients:
            await cl.close()


@pytest.mark.asyncio
async def test_web_hub_group_stream_drops_slow_downloader(
    hub_server: WebGuestHttpServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(web_hub, "STREAM_SLOW_DROP_TIMEOUT", 0.12)
    hub_server._hub._threshold_override = 64 * 1024
    hub_server._hub._ram_cap_override = 512 * 1024

    clients = [_HubPeerClient(hub_server.port, "swarmtok") for _ in range(3)]
    for idx, cl in enumerate(clients):
        await cl.connect(f"SlowDrop-{idx}")
    try:
        a, b_fast, c_slow = clients
        await _pair(a, b_fast)
        await _pair(a, c_slow)

        payload = b"S" * (1_200 * 1024)
        st, _, raw = await a.post_json(
            "/api/relay/offer-group",
            {"target_ids": [b_fast.peer_id, c_slow.peer_id], "filename": "clip.bin", "size": len(payload)},
        )
        assert st == 200, raw
        gid = str(json.loads(raw)["group_id"])

        # Chỉ B mở luồng tải; C đứng im không mở tải để kích hoạt cơ chế cắt máy chậm
        fast_task = asyncio.create_task(b_fast.stream_download_bytes(gid))
        await a.wait_event("relay_ready", predicate=lambda p: p.get("group_id") == gid)

        up_st, up_raw = await a.stream_upload_bytes(gid, payload, chunk_size=128 * 1024)
        assert up_st == 200, up_raw

        fast_status, fast_body = await fast_task
        assert fast_status == 200
        assert fast_body == payload

        err_ev = await c_slow.wait_event("relay_error", predicate=lambda p: p.get("group_id") == gid)
        assert "chậm" in str(err_ev.get("reason", "")).lower()
    finally:
        for cl in clients:
            await cl.close()


@pytest.mark.asyncio
async def test_web_hub_group_cancel_isolated_and_unpaired_rejected(hub_server: WebGuestHttpServer) -> None:
    clients = [_HubPeerClient(hub_server.port, "swarmtok") for _ in range(4)]
    for idx, cl in enumerate(clients):
        await cl.connect(f"Acl-{idx}")
    try:
        a, b, c, unpaired = clients
        await _pair(a, b)
        await _pair(a, c)

        # Máy chưa ghép đôi trong target_ids phải bị chặn 403
        bad_st, _, _ = await a.post_json(
            "/api/relay/offer-group",
            {"target_ids": [b.peer_id, unpaired.peer_id], "filename": "a.txt", "size": 100},
        )
        assert bad_st == 403

        st, _, raw = await a.post_json(
            "/api/relay/offer-group",
            {"target_ids": [b.peer_id, c.peer_id], "filename": "b.bin", "size": 500},
        )
        assert st == 200, raw
        gid = str(json.loads(raw)["group_id"])

        # Một máy nhận từ chối chỉ rút máy đó, không làm hỏng máy còn lại
        cst, _, craw = await b.post_json(f"/api/relay/cancel/{gid}", {})
        assert cst == 200, craw
        await b.wait_event("relay_error", predicate=lambda p: p.get("group_id") == gid)

        payload = b"ONLY_C_RECEIVES" * 20
        up_st, _ = await a.stream_upload_bytes(gid, payload)
        assert up_st == 200

        dl_b_st, _ = await b.stream_download_bytes(gid)
        assert dl_b_st == 404 or dl_b_st == 409

        dl_c_st, dl_c_body = await c.stream_download_bytes(gid)
        assert dl_c_st == 200
        assert dl_c_body == payload
    finally:
        for cl in clients:
            await cl.close()


@pytest.mark.asyncio
async def test_web_guest_host_chunk_cache_and_invalidation(
    hub_server: WebGuestHttpServer,
    tmp_path: Path,
) -> None:
    shared_file = tmp_path / "video_sample.bin"
    payload_v1 = os.urandom(9 * 1024 * 1024 + 512)  # Lớn hơn 8 MiB để kiểm chứng LRU
    shared_file.write_bytes(payload_v1)
    fid = hub_server.add_shared_file(shared_file)

    cl1 = _HubPeerClient(hub_server.port, "swarmtok")
    cl2 = _HubPeerClient(hub_server.port, "swarmtok")
    await cl1.connect("Guest1")
    await cl2.connect("Guest2")
    try:
        r1, r2 = await asyncio.gather(
            cl1.request("GET", f"/api/download/{fid}"),
            cl2.request("GET", f"/api/download/{fid}"),
        )
        assert r1[0] == 200 and r2[0] == 200
        assert r1[2] == payload_v1 and r2[2] == payload_v1
        assert 0 < hub_server._chunk_cache.total_bytes <= HOST_CHUNK_CACHE_MAX_BYTES

        # Đổi nội dung và đẩy mtime khác đi để đảm bảo cache tự làm mới
        payload_v2 = os.urandom(128 * 1024)
        shared_file.write_bytes(payload_v2)
        st_after = shared_file.stat()
        os.utime(shared_file, ns=(st_after.st_atime_ns, st_after.st_mtime_ns + 2_000_000_000))

        st_v2, _, body_v2 = await cl1.request("GET", f"/api/download/{fid}")
        assert st_v2 == 200
        assert body_v2 == payload_v2
    finally:
        await cl1.close()
        await cl2.close()


@pytest.mark.asyncio
async def test_web_hub_pair_cancel_and_relay_reoffer(hub_server: WebGuestHttpServer) -> None:
    """Người gửi hủy lời mời ghép đôi đang chờ và máy nhận xin gửi lại qua `/api/relay/reoffer`."""
    a = _HubPeerClient(hub_server.port, "swarmtok")
    b = _HubPeerClient(hub_server.port, "swarmtok")
    await a.connect("Alice")
    await b.connect("Bob")
    try:
        st, _, raw = await a.post_json("/api/peers/pair-request", {"target_id": b.peer_id})
        assert st == 200, raw
        rid = str(json.loads(raw)["request_id"])
        await b.wait_event("pair_request", predicate=lambda p: p.get("request_id") == rid)

        cst, _, craw = await a.post_json("/api/peers/pair-cancel", {"request_id": rid})
        assert cst == 200, craw
        ev = await b.wait_event("pair_cancelled", predicate=lambda p: p.get("request_id") == rid)
        assert ev["from_id"] == a.peer_id

        # Ghép đôi lại rồi kiểm tra /api/relay/reoffer
        await _pair(a, b)
        rst, _, rraw = await b.post_json("/api/relay/reoffer", {"from_id": a.peer_id, "filename": "big.iso"})
        assert rst == 200, rraw
        rev = await a.wait_event("relay_reoffer_request", predicate=lambda p: p.get("filename") == "big.iso")
        assert rev["from_id"] == b.peer_id
    finally:
        await a.close()
        await b.close()
