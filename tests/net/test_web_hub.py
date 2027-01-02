"""Kiểm thử tự động cho Web LAN Hub & PWA (teleport.net.web_hub & web_guest)."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import http.client
import json
import secrets
import struct
from pathlib import Path
from typing import Any

import pytest

from teleport.net.web_guest import WebGuestHttpServer
from tests.test_http_client import SimpleHttpClient


class _SsePeerClient:
    """Client SSE đơn giản kèm phiên Cookie để kiểm thử đa máy khách Web LAN Hub."""

    def __init__(self, port: int, token: str, peer_id: str | None = None) -> None:
        self.port = port
        self.token = token
        self.peer_id = peer_id or secrets.token_hex(16)
        self.http = SimpleHttpClient(
            base_url=f"http://127.0.0.1:{port}",
            cookies={"teleport_token": token, "teleport_peer": self.peer_id},
        )
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._buf = ""

    async def __aenter__(self) -> _SsePeerClient:
        await self.connect_sse()
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.close_sse()

    async def connect_sse(self) -> dict[str, Any]:
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        self._reader = reader
        self._writer = writer
        req = (
            f"GET /api/events HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            f"Cookie: teleport_token={self.token}; teleport_peer={self.peer_id}\r\n\r\n"
        )
        writer.write(req.encode("ascii"))
        await writer.drain()
        # Bỏ phần HTTP header
        while True:
            assert self._reader is not None
            chunk = await asyncio.wait_for(self._reader.read(4096), timeout=2.0)
            if not chunk:
                raise AssertionError("SSE đóng sớm trước khi nhận init")
            self._buf += chunk.decode("utf-8", errors="replace")
            if "\r\n\r\n" in self._buf:
                header_part, rest = self._buf.split("\r\n\r\n", 1)
                assert header_part.startswith("HTTP/1.1 200 OK\r\n")
                self._buf = rest
                break
        return await self.next_event("init")

    async def next_event(self, expected: str | None = None, timeout: float = 3.0) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            while "\n\n" not in self._buf:
                rem = deadline - asyncio.get_running_loop().time()
                if rem <= 0:
                    raise TimeoutError(f"Hết thời gian chờ sự kiện SSE {expected!r}")
                assert self._reader is not None
                chunk = await asyncio.wait_for(self._reader.read(4096), timeout=rem)
                if not chunk:
                    raise EOFError("SSE EOF")
                self._buf += chunk.decode("utf-8", errors="replace")
            frame, self._buf = self._buf.split("\n\n", 1)
            ev_name = "message"
            data_str = "{}"
            for line in frame.splitlines():
                if line.startswith("event:"):
                    ev_name = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    data_str = line.split(":", 1)[1].strip()
            payload = json.loads(data_str)
            if expected is None or ev_name == expected:
                return {"event": ev_name, "data": payload}

    async def close_sse(self) -> None:
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._writer.wait_closed(), timeout=1.0)
            self._writer = None
            self._reader = None


def _raw_get_cookies(port: int, path: str) -> tuple[int, list[str]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        resp.read()
        return resp.status, resp.headers.get_all("Set-Cookie") or []
    finally:
        conn.close()


def _raw_post_json_cookies(port: int, path: str, body: dict[str, Any]) -> tuple[int, list[str]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3.0)
    try:
        raw = json.dumps(body).encode("utf-8")
        conn.request("POST", path, body=raw, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        resp.read()
        return resp.status, resp.headers.get_all("Set-Cookie") or []
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_web_hub_peer_cookie_register_and_sse_presence(tmp_path: Path) -> None:
    server = WebGuestHttpServer(token="hub_tok", pin="654321", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        # 1. Cấp cả teleport_peer & teleport_token qua GET /?token=... và POST /api/auth
        st1, ck1 = await asyncio.to_thread(_raw_get_cookies, port, "/?token=hub_tok")
        assert st1 == 200
        assert any(c.startswith("teleport_peer=") and "HttpOnly" in c for c in ck1)
        assert any(c.startswith("teleport_token=hub_tok") for c in ck1)

        st2, ck2 = await asyncio.to_thread(_raw_post_json_cookies, port, "/api/auth", {"pin": "654321"})
        assert st2 == 200
        assert any(c.startswith("teleport_peer=") and "HttpOnly" in c for c in ck2)
        assert any(c.startswith("teleport_token=hub_tok") for c in ck2)

        # 2. Hai máy khách nối SSE -> thấy nhau, đổi tên và thấy rời đi khi đóng SSE
        async with _SsePeerClient(port, "hub_tok") as peer_a:
            async with _SsePeerClient(port, "hub_tok") as peer_b:
                ev_a = await peer_a.next_event("peers")
                assert any(p["id"] == peer_b.peer_id for p in ev_a["data"]["peers"])

                reg = await peer_a.http.post(
                    "/api/peers/register",
                    content=json.dumps({"name": "Laptop-VanPhong"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                assert reg.status_code == 200
                assert reg.json()["name"] == "Laptop-VanPhong"

                ev_b = await peer_b.next_event("peers")
                matched = [p for p in ev_b["data"]["peers"] if p["id"] == peer_a.peer_id]
                assert len(matched) == 1
                assert matched[0]["name"] == "Laptop-VanPhong"
                # Bỏ qua sự kiện peers từ lần rename vừa rồi của chính peer_a
                await peer_a.next_event("peers")

            # peer_b đã đóng SSE -> peer_a nhận danh sách cập nhật không còn peer_b
            ev_left = await peer_a.next_event("peers")
            assert all(p["id"] != peer_b.peer_id for p in ev_left["data"]["peers"])
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_hub_two_way_pairing_reject_accept_unpair(tmp_path: Path) -> None:
    server = WebGuestHttpServer(token="pair_tok", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            _SsePeerClient(port, "pair_tok") as peer_a,
            _SsePeerClient(port, "pair_tok") as peer_b,
        ):
            # Chưa ghép đôi -> nhắn tin / gửi tệp đều bị chặn 403
            msg_blocked = await peer_a.http.post(
                "/api/peers/message",
                content=json.dumps({"target_id": peer_b.peer_id, "text": "hello"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert msg_blocked.status_code == 403
            offer_blocked = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps({"target_id": peer_b.peer_id, "filename": "a.txt", "size": 5}).encode(
                    "utf-8"
                ),
                headers={"Content-Type": "application/json"},
            )
            assert offer_blocked.status_code == 403

            # Gửi yêu cầu ghép đôi -> B nhận mã 6 số -> B từ chối
            req_r = await peer_a.http.post(
                "/api/peers/pair-request",
                content=json.dumps({"target_id": peer_b.peer_id}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert req_r.status_code == 200
            req_data = req_r.json()
            assert len(req_data["code"]) == 6 and req_data["code"].isdigit()

            ev_req = await peer_b.next_event("pair_request")
            assert ev_req["data"]["code"] == req_data["code"]
            assert ev_req["data"]["request_id"] == req_data["request_id"]

            rej = await peer_b.http.post(
                "/api/peers/pair-respond",
                content=json.dumps({"request_id": req_data["request_id"], "accept": False}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert rej.status_code == 200
            assert rej.json()["paired"] is False
            ev_upd = await peer_a.next_event("pair_updated")
            assert ev_upd["data"]["paired"] is False
            ev_upd_b = await peer_b.next_event("pair_updated")
            assert ev_upd_b["data"]["paired"] is False

            # Gửi lại và B chấp nhận
            req_r2 = await peer_a.http.post(
                "/api/peers/pair-request",
                content=json.dumps({"target_id": peer_b.peer_id}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            req_id2 = req_r2.json()["request_id"]
            acc = await peer_b.http.post(
                "/api/peers/pair-respond",
                content=json.dumps({"request_id": req_id2, "accept": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert acc.status_code == 200
            assert acc.json()["paired"] is True
            assert (await peer_a.next_event("pair_updated"))["data"]["paired"] is True
            assert (await peer_b.next_event("pair_updated"))["data"]["paired"] is True

            # Hủy ghép đôi -> chặn 403 lại
            unp = await peer_a.http.post(
                "/api/peers/unpair",
                content=json.dumps({"target_id": peer_b.peer_id}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert unp.status_code == 200
            assert (await peer_b.next_event("pair_updated"))["data"]["paired"] is False

            msg_blocked2 = await peer_a.http.post(
                "/api/peers/message",
                content=json.dumps({"target_id": peer_b.peer_id, "text": "after"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert msg_blocked2.status_code == 403
    finally:
        await server.stop()


async def _pair_clients(peer_a: _SsePeerClient, peer_b: _SsePeerClient) -> None:
    r = await peer_a.http.post(
        "/api/peers/pair-request",
        content=json.dumps({"target_id": peer_b.peer_id}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 200
    req_id = r.json()["request_id"]
    acc = await peer_b.http.post(
        "/api/peers/pair-respond",
        content=json.dumps({"request_id": req_id, "accept": True}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert acc.status_code == 200
    await peer_a.next_event("pair_updated")
    await peer_b.next_event("pair_updated")


@pytest.mark.asyncio
async def test_web_hub_paired_text_isolation(tmp_path: Path) -> None:
    server = WebGuestHttpServer(token="txt_tok", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            _SsePeerClient(port, "txt_tok") as peer_a,
            _SsePeerClient(port, "txt_tok") as peer_b,
            _SsePeerClient(port, "txt_tok") as peer_c,
        ):
            await _pair_clients(peer_a, peer_b)

            resp = await peer_a.http.post(
                "/api/peers/message",
                content=json.dumps({"target_id": peer_b.peer_id, "text": "Mật khẩu Wi-Fi"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert resp.status_code == 200
            ev_a = await peer_a.next_event("peer_text")
            ev_b = await peer_b.next_event("peer_text")
            assert ev_a["data"]["item"]["text"] == "Mật khẩu Wi-Fi"
            assert ev_b["data"]["item"]["text"] == "Mật khẩu Wi-Fi"

            # Peer C tuyệt đối không nhận được tin nhắn riêng giữa A và B
            with pytest.raises(TimeoutError):
                await peer_c.next_event("peer_text", timeout=0.35)
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_hub_small_file_ram_buffer_and_cap_fallback(tmp_path: Path) -> None:
    server = WebGuestHttpServer(token="buf_tok", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            _SsePeerClient(port, "buf_tok") as peer_a,
            _SsePeerClient(port, "buf_tok") as peer_b,
        ):
            await _pair_clients(peer_a, peer_b)

            payload = b"RAM_BUFFER_SMALL_FILE_" * 200
            offer = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps(
                    {"target_id": peer_b.peer_id, "filename": "../../small.bin", "size": len(payload)}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert offer.status_code == 200
            od = offer.json()
            assert od["mode"] == "buffer"
            assert od["filename"] == "small.bin"
            relay_id = od["relay_id"]

            # Người gửi tải xong trước khi người nhận bấm tải
            up = await peer_a.http.post(
                f"/api/relay/upload/{relay_id}",
                content=payload,
                headers={"Content-Type": "application/octet-stream"},
            )
            assert up.status_code == 200
            assert server._hub.current_buffered_bytes() == len(payload)

            ev_ready = await peer_b.next_event("relay_ready")
            assert ev_ready["data"]["relay_id"] == relay_id

            dl = await peer_b.http.get(f"/api/relay/download/{relay_id}")
            assert dl.status_code == 200
            assert dl.content == payload
            assert server._hub.current_buffered_bytes() == 0
            assert list(tmp_path.iterdir()) == []

            # Khi vượt trần bộ đệm RAM -> offer kế tự chuyển sang mode "stream"
            server._hub._threshold_override = 1024
            server._hub._ram_cap_override = 1200
            o1 = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps({"target_id": peer_b.peer_id, "filename": "f1.bin", "size": 900}).encode(
                    "utf-8"
                ),
                headers={"Content-Type": "application/json"},
            )
            assert o1.json()["mode"] == "buffer"
            o2 = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps({"target_id": peer_b.peer_id, "filename": "f2.bin", "size": 500}).encode(
                    "utf-8"
                ),
                headers={"Content-Type": "application/json"},
            )
            assert o2.json()["mode"] == "stream"
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_hub_large_file_zero_disk_stream_relay(tmp_path: Path) -> None:
    server = WebGuestHttpServer(token="stm_tok", upload_dir=tmp_path)
    server._hub._threshold_override = 1024
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            _SsePeerClient(port, "stm_tok") as peer_a,
            _SsePeerClient(port, "stm_tok") as peer_b,
        ):
            await _pair_clients(peer_a, peer_b)

            # Lớn hơn STREAM_CHUNK_SIZE (256 KiB) để đi qua nhiều chu kỳ hàng đợi
            payload = (secrets.token_bytes(1024) * 700)[: 700 * 1024]
            expected_sha = hashlib.sha256(payload).hexdigest()

            offer = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps(
                    {"target_id": peer_b.peer_id, "filename": "video.mp4", "size": len(payload)}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert offer.status_code == 200
            od = offer.json()
            assert od["mode"] == "stream"
            relay_id = od["relay_id"]

            dl_task = asyncio.create_task(peer_b.http.get(f"/api/relay/download/{relay_id}"))
            ev_ready = await peer_a.next_event("relay_ready")
            assert ev_ready["data"]["relay_id"] == relay_id
            assert ev_ready["data"]["mode"] == "stream"

            up_resp = await peer_a.http.post(
                f"/api/relay/upload/{relay_id}",
                content=payload,
                headers={"Content-Type": "application/octet-stream"},
            )
            assert up_resp.status_code == 200
            dl_resp = await asyncio.wait_for(dl_task, timeout=5.0)
            assert dl_resp.status_code == 200
            assert hashlib.sha256(dl_resp.content).hexdigest() == expected_sha
            assert (await peer_a.next_event("relay_done"))["data"]["bytes"] == len(payload)
            assert (await peer_b.next_event("relay_done"))["data"]["bytes"] == len(payload)
            # Không ghi bất kỳ tệp nào ra ổ cứng máy chủ A
            assert list(tmp_path.iterdir()) == []
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_hub_disconnect_mid_stream_cancels_cleanly(tmp_path: Path) -> None:
    server = WebGuestHttpServer(token="disc_tok", upload_dir=tmp_path)
    server._hub._threshold_override = 1024
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            _SsePeerClient(port, "disc_tok") as peer_a,
            _SsePeerClient(port, "disc_tok") as peer_b,
        ):
            await _pair_clients(peer_a, peer_b)

            total_size = 2 * 1024 * 1024
            offer = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps(
                    {"target_id": peer_b.peer_id, "filename": "big.iso", "size": total_size}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            relay_id = offer.json()["relay_id"]

            # Bên nhận mở kết nối thô để chủ động ngắt giữa chừng
            dl_reader, dl_writer = await asyncio.open_connection("127.0.0.1", port)
            dl_writer.write(
                (
                    f"GET /api/relay/download/{relay_id} HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{port}\r\n"
                    f"Cookie: teleport_token=disc_tok; teleport_peer={peer_b.peer_id}\r\n\r\n"
                ).encode("ascii")
            )
            await dl_writer.drain()

            await peer_a.next_event("relay_ready")

            # Bên gửi mở upload thô, đẩy 512 KiB rồi bên nhận ngắt socket
            up_reader, up_writer = await asyncio.open_connection("127.0.0.1", port)
            up_writer.write(
                (
                    f"POST /api/relay/upload/{relay_id} HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{port}\r\n"
                    f"Cookie: teleport_token=disc_tok; teleport_peer={peer_a.peer_id}\r\n"
                    f"Content-Type: application/octet-stream\r\n"
                    f"Content-Length: {total_size}\r\n\r\n"
                ).encode("ascii")
            )
            up_writer.write(b"x" * (512 * 1024))
            await up_writer.drain()

            # Đợi bên nhận nhận được phần đầu HTTP 200
            first_bytes = await asyncio.wait_for(dl_reader.read(4096), timeout=2.0)
            assert b"200 OK" in first_bytes

            # Bên nhận đóng kết nối đột ngột
            dl_writer.close()
            with contextlib.suppress(Exception):
                await dl_writer.wait_closed()

            # Đẩy tiếp phần còn lại -> máy chủ hủy luồng ngay, không treo upload
            up_writer.write(b"y" * (total_size - 512 * 1024))
            with contextlib.suppress(Exception):
                await up_writer.drain()
            try:
                up_resp = await asyncio.wait_for(up_reader.read(4096), timeout=3.0)
            except (BrokenPipeError, ConnectionResetError):
                up_resp = b""
            assert b"410" in up_resp or up_resp == b""
            up_writer.close()

            ev_err = await peer_a.next_event("relay_error")
            assert ev_err["data"]["relay_id"] == relay_id
            assert server._hub.get_relay(relay_id) is None
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_hub_concurrency_cap_and_nonblocking_sse(tmp_path: Path) -> None:
    server = WebGuestHttpServer(token="sem_tok", upload_dir=tmp_path)
    server._hub._threshold_override = 100
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            _SsePeerClient(port, "sem_tok") as peer_a,
            _SsePeerClient(port, "sem_tok") as peer_b,
        ):
            await _pair_clients(peer_a, peer_b)

            relay_ids: list[str] = []
            for idx in range(4):
                r = await peer_a.http.post(
                    "/api/relay/offer",
                    content=json.dumps(
                        {"target_id": peer_b.peer_id, "filename": f"s{idx}.bin", "size": 500}
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                assert r.json()["mode"] == "stream"
                relay_ids.append(r.json()["relay_id"])

            # Mở đồng thời 3 luồng tải -> cả 3 cùng lấy được slot Semaphore(3)
            dl_tasks = [
                asyncio.create_task(peer_b.http.get(f"/api/relay/download/{rid}")) for rid in relay_ids[:3]
            ]
            ready_seen: set[str] = set()
            for _ in range(3):
                ev = await peer_a.next_event("relay_ready")
                ready_seen.add(ev["data"]["relay_id"])
            assert ready_seen == set(relay_ids[:3])

            # Luồng thứ 4 xếp hàng chờ mà không chặn tin nhắn SSE
            dl4_task = asyncio.create_task(peer_b.http.get(f"/api/relay/download/{relay_ids[3]}"))
            with pytest.raises(TimeoutError):
                await peer_a.next_event("relay_ready", timeout=0.25)

            msg = await peer_a.http.post(
                "/api/peers/message",
                content=json.dumps({"target_id": peer_b.peer_id, "text": "không bị nghẽn"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert msg.status_code == 200
            ev_txt = await peer_b.next_event("peer_text", timeout=0.5)
            assert ev_txt["data"]["item"]["text"] == "không bị nghẽn"

            # Hoàn tất 3 luồng đầu -> luồng thứ 4 được cấp slot và chạy xong
            for idx in range(3):
                u = await peer_a.http.post(
                    f"/api/relay/upload/{relay_ids[idx]}",
                    content=b"A" * 500,
                    headers={"Content-Type": "application/octet-stream"},
                )
                assert u.status_code == 200
                dl_r = await asyncio.wait_for(dl_tasks[idx], timeout=3.0)
                assert dl_r.content == b"A" * 500

            ev4 = await peer_a.next_event("relay_ready", timeout=2.0)
            assert ev4["data"]["relay_id"] == relay_ids[3]
            u4 = await peer_a.http.post(
                f"/api/relay/upload/{relay_ids[3]}",
                content=b"B" * 500,
                headers={"Content-Type": "application/octet-stream"},
            )
            assert u4.status_code == 200
            dl4_r = await asyncio.wait_for(dl4_task, timeout=3.0)
            assert dl4_r.content == b"B" * 500
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_hub_pwa_public_and_authenticated_routes(tmp_path: Path) -> None:
    server = WebGuestHttpServer(token="pwa_tok", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as anon:
            manifest = await anon.get("/manifest.webmanifest")
            assert manifest.status_code == 200
            mj = manifest.json()
            assert mj["display"] == "standalone"
            assert mj["start_url"] == "/"

            for path, dim in (("/icon-192.png", 192), ("/icon-512.png", 512)):
                ico = await anon.get(path)
                assert ico.status_code == 200
                assert ico.headers.get("Content-Type") == "image/png"
                assert ico.content[:8] == b"\x89PNG\r\n\x1a\n"
                w, h = struct.unpack(">II", ico.content[16:24])
                assert (w, h) == (dim, dim)

            # /hub.css và /hub.js bắt buộc có token
            assert (await anon.get("/hub.css")).status_code == 403
            assert (await anon.get("/hub.js")).status_code == 403

            css_ok = await anon.get("/hub.css", params={"token": "pwa_tok"})
            assert css_ok.status_code == 200
            assert "text/css" in css_ok.headers.get("Content-Type", "")
            assert ".hub-sidebar" in css_ok.text

            js_ok = await anon.get("/hub.js", params={"token": "pwa_tok"})
            assert js_ok.status_code == 200
            assert "application/javascript" in js_ok.headers.get("Content-Type", "")
            assert "window.ZclHub" in js_ok.text
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_per_peer_text_and_file_isolation(tmp_path: Path) -> None:
    """Tin nhắn và tệp chia sẻ theo `peer_id` phải tách biệt hoàn toàn giữa các trình duyệt."""
    shared_a = tmp_path / "rieng_a.txt"
    shared_a.write_bytes(b"RIENG_A")
    shared_b = tmp_path / "rieng_b.txt"
    shared_b.write_bytes(b"RIENG_B")

    peer_texts: list[tuple[str, str, str]] = []
    server = WebGuestHttpServer(
        token="iso_tok",
        upload_dir=tmp_path / "uploads",
        on_peer_text_received=lambda pid, pname, txt: peer_texts.append((pid, pname, txt)),
    )
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            _SsePeerClient(port, "iso_tok") as peer_a,
            _SsePeerClient(port, "iso_tok") as peer_b,
        ):
            await peer_a.http.post(
                "/api/peers/register",
                content=json.dumps({"name": "Edge Windows"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            await peer_b.http.post(
                "/api/peers/register",
                content=json.dumps({"name": "Chrome Android"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )

            fid_a = server.add_shared_file(shared_a, peer_id=peer_a.peer_id)
            fid_b = server.add_shared_file(shared_b, peer_id=peer_b.peer_id)

            server.push_text("Chào A", peer_id=peer_a.peer_id)
            server.push_text("Chào B", peer_id=peer_b.peer_id)

            await peer_a.http.post(
                "/api/text",
                content=json.dumps({"text": "Từ A"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            await peer_b.http.post(
                "/api/text",
                content=json.dumps({"text": "Từ B"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )

            info_a = (await peer_a.http.get("/api/info")).json()
            info_b = (await peer_b.http.get("/api/info")).json()

            assert [f["id"] for f in info_a["files"]] == [fid_a]
            assert [f["id"] for f in info_b["files"]] == [fid_b]
            assert [m["text"] for m in info_a["texts"]] == ["Chào A", "Từ A"]
            assert [m["text"] for m in info_b["texts"]] == ["Chào B", "Từ B"]

            assert (await peer_a.http.get(f"/api/download/{fid_a}")).status_code == 200
            assert (await peer_a.http.get(f"/api/download/{fid_b}")).status_code == 403
            assert (await peer_b.http.get(f"/api/download/{fid_b}")).status_code == 200
            assert (await peer_b.http.get(f"/api/download/{fid_a}")).status_code == 403

            assert peer_texts == [
                (peer_a.peer_id, "Edge Windows", "Từ A"),
                (peer_b.peer_id, "Chrome Android", "Từ B"),
            ]
    finally:
        await server.stop()


def test_web_hub_assets_multiline_composer() -> None:
    from teleport.net.web_hub_assets import WEB_HUB_CSS, WEB_HUB_JS

    assert ".hub-composer{min-height:56px;" in WEB_HUB_CSS
    assert "min-height:38px;height:38px;" in WEB_HUB_CSS
    assert "align-items:flex-end;" in WEB_HUB_CSS
    assert ".hub-composer textarea{" in WEB_HUB_CSS
    assert "white-space:pre-wrap;" in WEB_HUB_CSS
    assert "setupAutoGrowTextarea" in WEB_HUB_JS
    assert "document.createElement('textarea')" in WEB_HUB_JS
    assert "e.isComposing" in WEB_HUB_JS
    assert "!e.shiftKey" in WEB_HUB_JS


def test_web_mobile_chat_viewport_and_bubbles() -> None:
    from teleport.net.web_guest_assets import WEB_GUEST_HTML
    from teleport.net.web_hub_assets import WEB_HUB_CSS, WEB_HUB_JS

    assert "interactive-widget=resizes-content" in WEB_GUEST_HTML
    assert "var(--app-h,100dvh)" in WEB_HUB_CSS
    assert ".hub-text-bubble{max-width:78%;" in WEB_HUB_CSS
    assert ".hub-bubble-file,.hub-bubble-group{max-width:84%;" in WEB_HUB_CSS
    assert "env(safe-area-inset-bottom,0px)" in WEB_HUB_CSS
    assert "syncMobileViewport" in WEB_HUB_JS
    assert "window.visualViewport" in WEB_HUB_JS


def test_web_hub_new_message_pulse_assets() -> None:
    from teleport.net.web_hub_assets import WEB_HUB_CSS, WEB_HUB_JS

    assert "@keyframes hubNotifyPulse" in WEB_HUB_CSS
    assert ".hub-peer-card.has-new" in WEB_HUB_CSS
    assert ".hub-peer-card:hover,.hub-peer-card.active{background:var(--selected);}" in WEB_HUB_CSS
    assert "flashPeer" in WEB_HUB_JS
    assert "deviceIcon" in WEB_HUB_JS


def test_web_hub_pair_toast_dismisses_on_completion() -> None:
    from teleport.net.web_hub_assets import WEB_HUB_JS

    assert "function dismissPairToast(" in WEB_HUB_JS
    assert "function syncPairToastWithPeers()" in WEB_HUB_JS
    assert "bar.dataset.fromId = p.from_id" in WEB_HUB_JS
    assert "bar.dataset.requestId = p.request_id" in WEB_HUB_JS
    assert "dismissPairToast(p.peer_id || '', p.request_id || '');" in WEB_HUB_JS
    assert "syncPairToastWithPeers();" in WEB_HUB_JS


def test_web_hub_album_grid_and_batch_id_assets() -> None:
    from teleport.net.web_hub_assets import WEB_HUB_CSS, WEB_HUB_JS

    assert ".hub-gal-grid{" in WEB_HUB_CSS
    assert ".hub-gal-tile{" in WEB_HUB_CSS
    assert ".hub-modal-row{" in WEB_HUB_CSS
    assert ".hub-video-play-badge{" in WEB_HUB_CSS
    assert ".hub-doc-modal{" in WEB_HUB_CSS
    assert "startInGrid: true" in WEB_HUB_JS
    assert "allPhotosCount" in WEB_HUB_JS
    assert "cur.item.batch_id" in WEB_HUB_JS
    assert "function openBatchFilesModal(" in WEB_HUB_JS
    assert "function openDocPreviewModal(" in WEB_HUB_JS
    assert "_docBadgeSvg('W')" in WEB_HUB_JS
    assert "_docBadgeSvg('X')" in WEB_HUB_JS
    assert "entry.kind === 'file_group'" in WEB_HUB_JS


@pytest.mark.asyncio
async def test_web_guest_preview_endpoint_and_file_meta(tmp_path) -> None:
    import json
    import urllib.request

    from teleport.net.web_guest import WebGuestHttpServer

    csv_file = tmp_path / "doanh_thu.csv"
    csv_file.write_text("Mặt hàng,Giá\nCà phê,35000\n", encoding="utf-8")
    mp4_file = tmp_path / "clip.mp4"
    mp4_file.write_bytes(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")

    srv = WebGuestHttpServer(token="tok-prev", upload_dir=tmp_path)
    port = await srv.start(host="127.0.0.1", port=0)
    try:
        csv_id = srv.add_shared_file(csv_file, batch_id="b1")
        srv.add_shared_file(mp4_file, batch_id="b1")
        meta = {item["name"]: item for item in srv._get_files_meta()}
        assert meta["doanh_thu.csv"]["is_doc_preview"] is True
        assert meta["doanh_thu.csv"]["file_kind"] == "excel"
        assert meta["clip.mp4"]["is_video"] is True
        assert meta["clip.mp4"]["file_kind"] == "video"

        url = f"http://127.0.0.1:{port}/api/preview/{csv_id}?token=tok-prev"
        body = await asyncio.to_thread(lambda: urllib.request.urlopen(url, timeout=3).read())
        data = json.loads(body.decode("utf-8"))
        assert data["kind"] == "table"
        assert data["sheets"][0]["rows"] == [["Mặt hàng", "Giá"], ["Cà phê", "35000"]]
    finally:
        await srv.stop()


def test_web_hub_static_js_parts_and_syntax(tmp_path) -> None:
    import shutil
    import subprocess
    from importlib import resources

    from teleport.net.web_hub_js import WEB_HUB_JS, WEB_HUB_JS_PARTS

    static_dir = resources.files("teleport.net") / "web_hub_static"
    for name in WEB_HUB_JS_PARTS:
        part = static_dir / name
        assert part.is_file(), f"Thiếu tệp JS tĩnh: {name}"
        assert part.read_text(encoding="utf-8").strip()

    assert "__WEB_SVG_ICONS_JSON__" not in WEB_HUB_JS
    assert WEB_HUB_JS.startswith("(function(){")
    assert WEB_HUB_JS.rstrip().endswith("})();")

    node = shutil.which("node")
    if node:
        js_file = tmp_path / "hub.js"
        js_file.write_text(WEB_HUB_JS, encoding="utf-8")
        proc = subprocess.run([node, "--check", str(js_file)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"Lỗi cú pháp JS:\n{proc.stderr}"
