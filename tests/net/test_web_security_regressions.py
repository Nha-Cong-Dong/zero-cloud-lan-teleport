"""Kiểm thử hồi quy cho các lỗi bảo mật, đồng thời, RAM, Keep-Alive và JS trên Web Guest / Hub."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import json
import os
import secrets
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from teleport.net import web_guest_files, web_guest_upload, web_hub
from teleport.net.web_guest import GuestScope, WebGuestHttpServer
from teleport.net.web_guest_assets import WEB_GUEST_HTML
from teleport.net.web_hub_js import WEB_HUB_JS
from tests.test_http_client import SimpleHttpClient


class _FakeDiskUsage(NamedTuple):
    total: int
    used: int
    free: int


class _SsePeer:
    """Client SSE gọn nội bộ để kiểm thử các ca hồi quy Web LAN Hub."""

    def __init__(self, port: int, token: str) -> None:
        self.port = port
        self.token = token
        self.peer_id = secrets.token_hex(16)
        self.http = SimpleHttpClient(
            base_url=f"http://127.0.0.1:{port}",
            cookies={"teleport_token": token, "teleport_peer": self.peer_id},
        )
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._buf = ""

    async def __aenter__(self) -> _SsePeer:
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
        while True:
            chunk = await asyncio.wait_for(reader.read(4096), timeout=2.0)
            if not chunk:
                raise AssertionError("SSE đóng sớm")
            self._buf += chunk.decode("utf-8", errors="replace")
            if "\r\n\r\n" in self._buf:
                header_part, self._buf = self._buf.split("\r\n\r\n", 1)
                assert header_part.startswith("HTTP/1.1 200 OK\r\n")
                break
        await self.next_event("init")
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._writer.wait_closed(), timeout=1.0)
            self._writer = None
            self._reader = None

    async def next_event(self, expected: str | None = None, timeout: float = 3.0) -> dict[str, Any]:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            while "\n\n" not in self._buf:
                rem = deadline - asyncio.get_running_loop().time()
                if rem <= 0:
                    raise TimeoutError(f"Hết giờ chờ SSE {expected!r}")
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


async def _pair_peers(a: _SsePeer, b: _SsePeer) -> None:
    req = await a.http.post(
        "/api/peers/pair-request",
        content=json.dumps({"target_id": b.peer_id}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert req.status_code == 200
    rid = req.json()["request_id"]
    resp = await b.http.post(
        "/api/peers/pair-respond",
        content=json.dumps({"request_id": rid, "accept": True}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 200


async def _raw_http_exchange(port: int, raw_request: bytes, *, read_timeout: float = 2.0) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(raw_request)
        await writer.drain()
        chunks: list[bytes] = []
        while True:
            try:
                part = await asyncio.wait_for(reader.read(65536), timeout=read_timeout)
            except TimeoutError:
                break
            if not part:
                break
            chunks.append(part)
        return b"".join(chunks)
    finally:
        writer.close()
        with contextlib.suppress(TimeoutError, OSError):
            await asyncio.wait_for(writer.wait_closed(), timeout=0.5)


# ---------------------------------------------------------------------------
# BUG-H09: one_shot race condition, /api/preview & ?inline=1
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_one_shot_preview_and_concurrent_download_upload_race_guard(tmp_path: Path) -> None:
    """BUG-H09: `/api/preview/<id>` tiêu thụ 1 lượt và yêu cầu song song chỉ đúng 1 lượt được phục vụ."""
    up_dir = tmp_path / "up"
    sh_dir = tmp_path / "shared"
    up_dir.mkdir()
    sh_dir.mkdir()

    # 1. /api/preview/<id> tiêu thụ one_shot
    doc = sh_dir / "secret.txt"
    doc.write_text("Mật khẩu nội bộ 1234", encoding="utf-8")
    srv_prev = WebGuestHttpServer(token="pv_tok", upload_dir=up_dir, one_shot=True)
    fid_prev = srv_prev.add_shared_file(doc)
    port_p = await srv_prev.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_p}") as client:
            r1 = await client.get(f"/api/preview/{fid_prev}", params={"token": "pv_tok"})
            assert r1.status_code == 200
            assert "Mật khẩu" in r1.json()["text"]
            r2 = await client.get(f"/api/preview/{fid_prev}", params={"token": "pv_tok"})
            assert r2.status_code == 410
            r3 = await client.get(f"/api/download/{fid_prev}", params={"token": "pv_tok"})
            assert r3.status_code == 410
    finally:
        await srv_prev.stop()

    # 2. 6 lượt tải song song trên file lớn -> chỉ đúng 1 lượt 200, 5 lượt còn lại 410
    big_file = sh_dir / "big.bin"
    big_payload = os.urandom(2 * 1024 * 1024)
    big_file.write_bytes(big_payload)
    srv_race = WebGuestHttpServer(token="race_dl", upload_dir=up_dir, one_shot=True)
    fid_big = srv_race.add_shared_file(big_file)
    port_r = await srv_race.start(host="127.0.0.1", port=0)
    try:

        async def _dl_once() -> tuple[int, int]:
            async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_r}") as cl:
                resp = await cl.get(f"/api/download/{fid_big}", params={"token": "race_dl"})
                return resp.status_code, len(resp.content)

        # Kiểm thêm 416 Range Not Satisfiable không làm hỏng phiên trước khi tải hợp lệ
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_r}") as cl:
            bad_range = await cl.get(
                f"/api/download/{fid_big}",
                params={"token": "race_dl"},
                headers={"Range": f"bytes={len(big_payload) + 100}-"},
            )
            assert bad_range.status_code == 416

        results = await asyncio.gather(*(_dl_once() for _ in range(6)))
        statuses = [s for s, _ in results]
        assert statuses.count(200) == 1
        assert statuses.count(410) == 5
        assert any(s == 200 and n == len(big_payload) for s, n in results)
    finally:
        await srv_race.stop()

    # 3. 4 lượt upload song song trên one_shot -> chỉ đúng 1 lượt 200
    srv_up = WebGuestHttpServer(token="race_up", upload_dir=up_dir, one_shot=True)
    port_u = await srv_up.start(host="127.0.0.1", port=0)
    try:
        up_data = b"U" * (512 * 1024)

        async def _up_once(idx: int) -> int:
            async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_u}") as cl:
                resp = await cl.post(
                    "/api/upload",
                    params={"token": "race_up", "name": f"f{idx}.bin"},
                    content=up_data,
                    headers={"Content-Type": "application/octet-stream"},
                )
                return resp.status_code

        up_statuses = await asyncio.gather(*(_up_once(i) for i in range(4)))
        assert up_statuses.count(200) == 1
        assert up_statuses.count(410) == 3
    finally:
        await srv_up.stop()


# ---------------------------------------------------------------------------
# BUG-H10: ResumableUploadSession timeout sync, finish disk size check, cancel_upload Windows cleanup
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resumable_chunk_timeout_syncs_disk_and_hasher(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BUG-H10: Timeout giữa chừng khi ghi chunk vẫn giữ `.part` == `received_bytes` == hasher."""
    monkeypatch.setattr(web_guest_upload, "_HTTP_BODY_READ_TIMEOUT", 0.2)
    server = WebGuestHttpServer(token="res_to", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    peer_hdr = {"Cookie": "teleport_peer=11223344556677889900aabbccddeeff"}
    payload = os.urandom(600 * 1024)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            init_r = await client.post(
                "/api/upload/init?token=res_to",
                content=json.dumps({"name": "clip.bin", "size": len(payload)}).encode("utf-8"),
                headers={"Content-Type": "application/json", **peer_hdr},
            )
            assert init_r.status_code == 200
            uid = init_r.json()["upload_id"]

            # Gửi 300 KiB trong một chunk khai báo 400 KiB rồi treo cho hết giờ đọc
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                req_hdr = (
                    f"POST /api/upload/chunk?id={uid}&offset=0&token=res_to HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{port}\r\n"
                    f"Cookie: {peer_hdr['Cookie']}\r\n"
                    "Content-Type: application/octet-stream\r\n"
                    "Content-Length: 400000\r\n\r\n"
                ).encode("latin1")
                writer.write(req_hdr + payload[:300_000])
                await writer.drain()
                raw_resp = await asyncio.wait_for(reader.read(8192), timeout=3.0)
                assert b"408" in raw_resp
            finally:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)

            # Kiểm offset trên server khớp chính xác kích thước tệp .part trên đĩa
            st_r = await client.get(f"/api/upload/status?id={uid}&token=res_to", headers=peer_hdr)
            assert st_r.status_code == 200
            saved_offset = st_r.json()["offset"]
            sess = server._resumable_uploads[uid]
            assert saved_offset == sess.temp_path.stat().st_size
            assert saved_offset > 0

            # Gửi nốt phần còn lại từ đúng saved_offset và chốt -> SHA-256 phải khớp 100%
            rest = payload[saved_offset:]
            c_rest = await client.post(
                f"/api/upload/chunk?id={uid}&offset={saved_offset}&token=res_to",
                content=rest,
                headers={"Content-Type": "application/octet-stream", **peer_hdr},
            )
            assert c_rest.status_code == 200
            assert c_rest.json()["offset"] == len(payload)

            fin = await client.post(f"/api/upload/finish?id={uid}&token=res_to", headers=peer_hdr)
            assert fin.status_code == 200
            assert fin.json()["sha256"] == hashlib.sha256(payload).hexdigest()
            assert (tmp_path / "clip.bin").read_bytes() == payload
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_resumable_finish_checks_disk_size_and_cancel_mid_chunk_no_leak(tmp_path: Path) -> None:
    """BUG-H10: `finish` từ chối nếu `.part` trên đĩa sai kích thước và `cancel_upload` xóa sạch `.part`."""
    server = WebGuestHttpServer(token="res_chk", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    peer_hdr = {"Cookie": "teleport_peer=aa00bb11cc22dd33ee44ff5566778899"}
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            # 1. Finish phát hiện lệch kích thước .part trên đĩa
            init_r = await client.post(
                "/api/upload/init?token=res_chk",
                content=json.dumps({"name": "corrupt.bin", "size": 100}).encode("utf-8"),
                headers={"Content-Type": "application/json", **peer_hdr},
            )
            uid = init_r.json()["upload_id"]
            c1 = await client.post(
                f"/api/upload/chunk?id={uid}&offset=0&token=res_chk",
                content=b"A" * 100,
                headers={"Content-Type": "application/octet-stream", **peer_hdr},
            )
            assert c1.status_code == 200
            # Giả lập tệp .part bị dư byte trên đĩa trước khi finish
            sess = server._resumable_uploads[uid]
            sess.temp_path.write_bytes(b"A" * 120)
            fin = await client.post(f"/api/upload/finish?id={uid}&token=res_chk", headers=peer_hdr)
            assert fin.status_code == 409
            assert not (tmp_path / "corrupt.bin").exists()
            assert not list(tmp_path.glob(".part_*"))

            # 2. Hủy giữa lúc luồng ghi chunk đang giữ file handle (đảm bảo không rò .part trên Windows)
            init2 = await client.post(
                "/api/upload/init?token=res_chk",
                content=json.dumps({"name": "cancel_me.bin", "size": 1_000_000}).encode("utf-8"),
                headers={"Content-Type": "application/json", **peer_hdr},
            )
            uid2 = init2.json()["upload_id"]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                hdr = (
                    f"POST /api/upload/chunk?id={uid2}&offset=0&token=res_chk HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{port}\r\n"
                    f"Cookie: {peer_hdr['Cookie']}\r\n"
                    "Content-Type: application/octet-stream\r\n"
                    "Content-Length: 500000\r\n\r\n"
                ).encode("latin1")
                writer.write(hdr + b"Z" * 1024)
                await writer.drain()
                await asyncio.sleep(0.08)
                assert server.cancel_upload(uid2) is True
                # Gửi thêm 1 mảnh nhỏ để đánh thức reader.read đang chờ
                writer.write(b"Z" * 1024)
                await writer.drain()
                resp = await asyncio.wait_for(reader.read(8192), timeout=2.0)
                assert b"404" in resp
            finally:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
            await asyncio.sleep(0.05)
            assert not list(tmp_path.glob(".part_*"))
    finally:
        await server.stop()


# ---------------------------------------------------------------------------
# BUG-H11: DROP_ONLY cookieless text isolation & DELETE /api/text guards
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_drop_only_cookieless_text_isolation_and_delete_guards(tmp_path: Path) -> None:
    """BUG-H11: Tin nhắn không cookie ở DROP_ONLY không lưu `peer_id=None`; cấm khách xóa tin của chủ máy."""
    srv_drop = WebGuestHttpServer(token="drp_tok", upload_dir=tmp_path / "drop", scope=GuestScope.DROP_ONLY)
    host_msg = srv_drop.push_text("Thông báo từ chủ máy")
    port_d = await srv_drop.start(host="127.0.0.1", port=0)
    try:
        hdr_b = {"Cookie": "teleport_peer=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}
        async with (
            SimpleHttpClient(base_url=f"http://127.0.0.1:{port_d}") as client_a_nocookie,
            SimpleHttpClient(base_url=f"http://127.0.0.1:{port_d}") as client_b,
        ):
            # Khách A gửi tin nhắn KHÔNG mang cookie
            r_post = await client_a_nocookie.post(
                "/api/text?token=drp_tok",
                content=json.dumps({"text": "Bài nộp bí mật của A"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert r_post.status_code == 200
            posted_item = r_post.json()["item"]
            assert posted_item["peer_id"] is not None

            # Khách B (dù có cookie hay không) đều KHÔNG được thấy tin của A
            texts_b = (await client_b.get("/api/texts", params={"token": "drp_tok"}, headers=hdr_b)).json()
            assert all("bí mật của A" not in m["text"] for m in texts_b["texts"])
            texts_anon = (await client_b.get("/api/texts", params={"token": "drp_tok"})).json()
            assert all("bí mật của A" not in m["text"] for m in texts_anon["texts"])

            # Khách không được phép xóa tin nhắn broadcast của chủ máy
            del_host = await client_b.delete(
                f"/api/text/{host_msg['id']}", params={"token": "drp_tok"}, headers=hdr_b
            )
            assert del_host.status_code == 403
            # Tin của chủ máy vẫn còn nguyên
            after_b = (await client_b.get("/api/texts", params={"token": "drp_tok"}, headers=hdr_b)).json()
            assert any(m["id"] == host_msg["id"] for m in after_b["texts"])
    finally:
        await srv_drop.stop()

    # Ở chế độ SEND_ONLY, DELETE /api/text/<id> bị chặn hoàn toàn 403
    srv_send = WebGuestHttpServer(token="snd_tok", upload_dir=tmp_path / "send", scope=GuestScope.SEND_ONLY)
    msg_send = srv_send.push_text("Chỉ đọc")
    port_s = await srv_send.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_s}") as client:
            res = await client.delete(f"/api/text/{msg_send['id']}", params={"token": "snd_tok"})
            assert res.status_code == 403
    finally:
        await srv_send.stop()


# ---------------------------------------------------------------------------
# BUG-H12: 0-byte upload completes immediately
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_upload_zero_byte_file_completes_immediately(tmp_path: Path) -> None:
    """BUG-H12: Tải lên tệp 0 byte với `Content-Length: 0` trả 200 ngay lập tức, không treo 30s."""
    server = WebGuestHttpServer(token="zero_tok", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        t0 = time.monotonic()
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            resp = await client.post(
                "/api/upload",
                params={"token": "zero_tok", "name": "empty.txt"},
                content=b"",
                headers={"Content-Type": "application/octet-stream"},
            )
        elapsed = time.monotonic() - t0
        assert elapsed < 2.0
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["size"] == 0
        assert body["sha256"] == hashlib.sha256(b"").hexdigest()
        assert (tmp_path / "empty.txt").read_bytes() == b""
    finally:
        await server.stop()


# ---------------------------------------------------------------------------
# BUG-H14: Keep-Alive Stream Desync / Request Smuggling prevention
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_keep_alive_finish_cancel_rejects_oversized_body_no_smuggling(tmp_path: Path) -> None:
    """BUG-H14: `/api/upload/finish` & `/cancel` với body > 4096 trả 413 + Connection: close."""
    server = WebGuestHttpServer(token="smug_tok", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        for ep in ("/api/upload/finish", "/api/upload/cancel"):
            pad = b"X" * 4096
            smuggled = (
                b"GET /api/info?token=smug_tok HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
            )
            body = pad + smuggled
            req = (
                f"POST {ep}?id=missing&token=smug_tok HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                "Connection: keep-alive\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            ).encode("latin1") + body
            raw_resp = await _raw_http_exchange(port, req)
            assert raw_resp.startswith(b"HTTP/1.1 413")
            assert b"Connection: close" in raw_resp
            # Tuyệt đối không có phản hồi thứ 2 (từ request smuggled)
            assert raw_resp.count(b"HTTP/1.1 ") == 1

        # Trùng Content-Length mâu thuẫn -> 400 + Connection: close
        bad_cl = (
            "POST /api/upload/finish?id=x&token=smug_tok HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            "Content-Length: 2\r\n"
            "Content-Length: 10\r\n\r\n"
            "0123456789"
        ).encode("latin1")
        raw_bad = await _raw_http_exchange(port, bad_cl)
        assert raw_bad.startswith(b"HTTP/1.1 400")
        assert b"Connection: close" in raw_bad
    finally:
        await server.stop()


# ---------------------------------------------------------------------------
# BUG-M03: Slowloris on /api/text & parallel disk-space 507 TOCTOU guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_text_slowloris_timeout_and_parallel_disk_space_507(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BUG-M03: `/api/text` quá giờ trả 408; giữ chỗ đĩa ngăn 2 upload song song vượt dung lượng trống."""
    monkeypatch.setattr(web_guest_upload, "_HTTP_BODY_READ_TIMEOUT", 0.2)
    server = WebGuestHttpServer(token="m03_tok", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        # 1. Slowloris POST /api/text -> 408 Request Timeout
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            req = (
                "POST /api/text?token=m03_tok HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                "Content-Type: text/plain\r\n"
                "Content-Length: 100\r\n\r\n"
                "hello"
            ).encode("latin1")
            writer.write(req)
            await writer.drain()
            raw = await asyncio.wait_for(reader.read(4096), timeout=2.0)
            assert raw.startswith(b"HTTP/1.1 408")
        finally:
            writer.close()
            await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
    finally:
        await server.stop()

    # 2. Chống TOCTOU dung lượng đĩa giữa 2 phiên upload song song
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: _FakeDiskUsage(1_000_000, 900_000, 100_000))
    srv_disk = WebGuestHttpServer(token="disk_tok", upload_dir=tmp_path / "disk")
    port_d = await srv_disk.start(host="127.0.0.1", port=0)
    peer_hdr = {"Cookie": "teleport_peer=deadbeefdeadbeefdeadbeefdeadbeef"}
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_d}") as client:
            # Phiên 1 đặt chỗ 60.000 byte (<= 100.000) -> 200
            r1 = await client.post(
                "/api/upload/init?token=disk_tok",
                content=json.dumps({"name": "a.bin", "size": 60_000}).encode("utf-8"),
                headers={"Content-Type": "application/json", **peer_hdr},
            )
            assert r1.status_code == 200
            # Phiên 2 cần thêm 60.000 byte (60.000 + 60.000 > 100.000) -> 507
            r2 = await client.post(
                "/api/upload/init?token=disk_tok",
                content=json.dumps({"name": "b.bin", "size": 60_000}).encode("utf-8"),
                headers={"Content-Type": "application/json", **peer_hdr},
            )
            assert r2.status_code == 507
            # Upload đơn lẻ 50.000 byte trong khi phiên 1 giữ 60.000 byte -> 507
            r3 = await client.post(
                "/api/upload?token=disk_tok&name=c.bin",
                content=b"C" * 50_000,
                headers={"Content-Type": "application/octet-stream", **peer_hdr},
            )
            assert r3.status_code == 507
    finally:
        await srv_disk.stop()


# ---------------------------------------------------------------------------
# BUG-H13: WebHub RAM accounting, group ring cap, stream upload timeout, prune & post-header timeout
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_web_hub_ram_accounting_stream_timeout_prune_and_no_504_after_headers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BUG-H13: Hết đếm trùng RAM, timeout stream upload, dọn stream quá hạn và không ghi đè 504."""
    monkeypatch.setattr(web_hub, "STREAM_WAIT_TIMEOUT", 0.25)
    monkeypatch.setattr(web_hub, "STREAM_SLOW_DROP_TIMEOUT", 0.15)
    server = WebGuestHttpServer(token="h13_tok", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            _SsePeer(port, "h13_tok") as peer_a,
            _SsePeer(port, "h13_tok") as peer_b,
        ):
            await _pair_peers(peer_a, peer_b)

            # (1) Không đếm trùng 2× RAM: file 1800 byte với ram_cap=2000 phải upload 200 OK (không 507 giả)
            server._hub._threshold_override = 2000
            server._hub._ram_cap_override = 2000
            offer = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps(
                    {"target_id": peer_b.peer_id, "filename": "fit.bin", "size": 1800}
                ).encode(),
                headers={"Content-Type": "application/json"},
            )
            assert offer.status_code == 200 and offer.json()["mode"] == "buffer"
            rid = offer.json()["relay_id"]
            assert server._hub.current_buffered_bytes() == 0
            up = await peer_a.http.post(
                f"/api/relay/upload/{rid}",
                content=b"X" * 1800,
                headers={"Content-Type": "application/octet-stream"},
            )
            assert up.status_code == 200
            assert server._hub.current_buffered_bytes() == 1800
            dl = await peer_b.http.get(f"/api/relay/download/{rid}")
            assert dl.status_code == 200 and dl.content == b"X" * 1800
            assert server._hub.current_buffered_bytes() == 0

            # (3) pump_stream_upload 1-1 không có máy nhận phải timeout (504) và nhả semaphore
            server._hub._threshold_override = 100
            server._hub._ram_cap_override = 4 * 1024 * 1024
            o_stm = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps(
                    {"target_id": peer_b.peer_id, "filename": "hung.bin", "size": 1_500_000}
                ).encode(),
                headers={"Content-Type": "application/json"},
            )
            assert o_stm.json()["mode"] == "stream"
            hung_id = o_stm.json()["relay_id"]
            # Gửi > 4*256 KiB = 1 MiB để lấp hàng đợi -> buộc chạm timeout thay vì treo vĩnh viễn
            up_hung = await peer_a.http.post(
                f"/api/relay/upload/{hung_id}",
                content=b"H" * (1_400_000),
                headers={"Content-Type": "application/octet-stream"},
            )
            assert up_hung.status_code == 504
            assert server._hub.get_relay(hung_id) is None

            # (4) _prune_expired_buffers dọn cả offer mode == "stream"
            o_stale = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps(
                    {"target_id": peer_b.peer_id, "filename": "stale.bin", "size": 500}
                ).encode(),
                headers={"Content-Type": "application/json"},
            )
            stale_id = o_stale.json()["relay_id"]
            assert server._hub.get_relay(stale_id) is not None
            server._hub._relays[stale_id].created_at -= 600.0
            server._hub._prune_expired_buffers()
            assert server._hub.get_relay(stale_id) is None

            # (5) serve_group_stream_download quá giờ SAU khi đã gửi header 200 OK tuyệt đối không ghi 504 đè
            o_grp = await peer_a.http.post(
                "/api/relay/offer-group",
                content=json.dumps(
                    {"target_ids": [peer_b.peer_id], "filename": "g.bin", "size": 500_000}
                ).encode(),
                headers={"Content-Type": "application/json"},
            )
            assert o_grp.status_code == 200 and o_grp.json()["mode"] == "stream"
            gid = o_grp.json()["group_id"]

            # Mở tải xuống nhóm bằng socket thô để kiểm từng byte HTTP
            dl_reader, dl_writer = await asyncio.open_connection("127.0.0.1", port)
            _up_reader, up_writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                dl_writer.write(
                    (
                        f"GET /api/relay/download/{gid}?token=h13_tok HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"Cookie: teleport_peer={peer_b.peer_id}\r\n\r\n"
                    ).encode("latin1")
                )
                await dl_writer.drain()
                await peer_a.next_event("relay_ready", timeout=2.0)

                # Máy gửi chỉ đẩy 1024 byte rồi đứng im để kích hoạt TimeoutError sau khi 200 OK đã gửi
                up_writer.write(
                    (
                        f"POST /api/relay/upload/{gid}?token=h13_tok HTTP/1.1\r\n"
                        f"Host: 127.0.0.1:{port}\r\n"
                        f"Cookie: teleport_peer={peer_a.peer_id}\r\n"
                        "Content-Type: application/octet-stream\r\n"
                        "Content-Length: 500000\r\n\r\n"
                    ).encode("latin1")
                    + b"G" * 1024
                )
                await up_writer.drain()

                raw_dl = b""
                while True:
                    chunk = await asyncio.wait_for(dl_reader.read(4096), timeout=2.0)
                    if not chunk:
                        break
                    raw_dl += chunk
                assert raw_dl.startswith(b"HTTP/1.1 200 OK")
                assert b"HTTP/1.1 504" not in raw_dl
                assert b"Gateway Timeout" not in raw_dl
            finally:
                dl_writer.close()
                up_writer.close()
                await asyncio.wait_for(dl_writer.wait_closed(), timeout=1.0)
                await asyncio.wait_for(up_writer.wait_closed(), timeout=1.0)
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_hub_group_stream_ring_respects_global_ram_cap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BUG-H13(2): Vòng đệm `ring_bytes` của luồng nhóm phải nằm gọn trong trần RAM tổng."""
    monkeypatch.setattr(web_hub, "STREAM_SLOW_DROP_TIMEOUT", 0.12)
    server = WebGuestHttpServer(token="cap_tok", upload_dir=tmp_path)
    server._hub._threshold_override = 64 * 1024
    server._hub._ram_cap_override = 512 * 1024
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            _SsePeer(port, "cap_tok") as peer_a,
            _SsePeer(port, "cap_tok") as peer_b,
        ):
            await _pair_peers(peer_a, peer_b)

            # Chiếm trước 480 KiB (còn trống 32 KiB trong trần 512 KiB) bằng buffer relay chưa tải
            server._hub._threshold_override = 480 * 1024
            o_buf = await peer_a.http.post(
                "/api/relay/offer",
                content=json.dumps(
                    {"target_id": peer_b.peer_id, "filename": "hold.bin", "size": 480 * 1024}
                ).encode(),
                headers={"Content-Type": "application/json"},
            )
            assert o_buf.json()["mode"] == "buffer"
            buf_id = o_buf.json()["relay_id"]
            up_buf = await peer_a.http.post(
                f"/api/relay/upload/{buf_id}",
                content=b"B" * (480 * 1024),
                headers={"Content-Type": "application/octet-stream"},
            )
            assert up_buf.status_code == 200
            assert server._hub.current_buffered_bytes() == 480 * 1024

            # Tạo offer nhóm > trần còn lại -> chế độ stream, chunk 256 KiB vượt trần tổng 512 KiB -> 507
            o_grp = await peer_a.http.post(
                "/api/relay/offer-group",
                content=json.dumps(
                    {"target_ids": [peer_b.peer_id], "filename": "over.bin", "size": 600 * 1024}
                ).encode(),
                headers={"Content-Type": "application/json"},
            )
            assert o_grp.json()["mode"] == "stream"
            gid = o_grp.json()["group_id"]
            up_grp = await peer_a.http.post(
                f"/api/relay/upload/{gid}",
                content=b"O" * (600 * 1024),
                headers={"Content-Type": "application/octet-stream"},
            )
            assert up_grp.status_code == 507
            assert server._hub.current_buffered_bytes() <= 512 * 1024
    finally:
        await server.stop()


# ---------------------------------------------------------------------------
# BUG-L06: ZIP64, mid-stream deletion/resize safety & bounded _scan_shared_dir_tree
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_zip_stream_zip64_and_mid_stream_change_and_bounded_tree_scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BUG-L06: Hỗ trợ ZIP64, xử lý tệp đổi kích thước giữa chừng và duyệt thư mục giới hạn RAM."""
    up_dir = tmp_path / "up"
    sh_dir = tmp_path / "shared"
    up_dir.mkdir()
    sh_dir.mkdir()

    # 1. ZIP64 khi vượt ngưỡng số tệp _ZIP_MAX_UINT16 (giả lập ngưỡng = 2 với 3 tệp thực)
    files = []
    for idx in range(3):
        fp = sh_dir / f"f{idx}.txt"
        fp.write_bytes(f"data-{idx}".encode())
        files.append(fp)

    monkeypatch.setattr(web_guest_files, "_ZIP_MAX_UINT16", 2)
    srv_z64 = WebGuestHttpServer(token="z64_tok", upload_dir=up_dir)
    for fp in files:
        srv_z64.add_shared_file(fp)
    port_z = await srv_z64.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_z}") as client:
            resp = await client.get("/api/download-zip", params={"token": "z64_tok"})
            assert resp.status_code == 200
            assert int(resp.headers["Content-Length"]) == len(resp.content)
            # Xác nhận có chữ ký ZIP64 EOCD (PK\x06\x06) và giải nén chuẩn bằng zipfile
            assert b"PK\x06\x06" in resp.content
            with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
                assert set(zf.namelist()) == {"f0.txt", "f1.txt", "f2.txt"}
                assert zf.read("f1.txt") == b"data-1"
    finally:
        await srv_z64.stop()

    # 2. Tệp bị thay đổi kích thước sau lúc quét -> ngắt luồng sạch, không crash server
    mut_file = sh_dir / "mutable.bin"
    mut_file.write_bytes(b"M" * 4096)
    orig_scan = web_guest_files._scan_zip_entries

    def _scan_then_shrink(entries: list[tuple[str, Path]]):  # type: ignore[no-untyped-def]
        res = orig_scan(entries)
        mut_file.write_bytes(b"M" * 100)
        return res

    monkeypatch.setattr(web_guest_files, "_scan_zip_entries", _scan_then_shrink)
    srv_mut = WebGuestHttpServer(token="mut_tok", upload_dir=up_dir)
    srv_mut.add_shared_file(mut_file)
    port_m = await srv_mut.start(host="127.0.0.1", port=0)
    try:
        raw_mut = await _raw_http_exchange(
            port_m,
            f"GET /api/download-zip?token=mut_tok HTTP/1.1\r\nHost: 127.0.0.1:{port_m}\r\n\r\n".encode(
                "latin1"
            ),
        )
        # Không ghi EOCD hỏng cho tệp đã đổi kích thước; server vẫn sống bình thường sau đó
        assert b"PK\x05\x06" not in raw_mut
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_m}") as cl:
            ok_info = await cl.get("/api/info", params={"token": "mut_tok"})
            assert ok_info.status_code == 200
    finally:
        await srv_mut.stop()

    # 3. _scan_shared_dir_tree dừng sớm tại _MAX_TREE_ITEMS (không nạp toàn bộ cây)
    tree_dir = tmp_path / "tree_root"
    tree_dir.mkdir()
    for i in range(25):
        (tree_dir / f"item_{i:02d}.txt").write_text("ok", encoding="utf-8")
    monkeypatch.setattr(web_guest_files, "_MAX_TREE_ITEMS", 10)
    items, truncated = web_guest_files._scan_shared_dir_tree(tree_dir)
    assert len(items) == 10
    assert truncated is True


# ---------------------------------------------------------------------------
# BUG-M13, BUG-H15 & BUG-L07: SSE ping event & JS regression markers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sse_emits_ping_event_and_js_fixes_present(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BUG-M13/H15/L07: SSE `event: ping`, JS `is_doc_preview`, idle timeout, `serverId`, 404 và blob URL."""
    monkeypatch.setattr(web_guest_files, "_SSE_KEEPALIVE_SEC", 0.08)
    server = WebGuestHttpServer(token="ping_tok", upload_dir=tmp_path)
    port = await server.start(host="127.0.0.1", port=0)
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(
            f"GET /api/events?token=ping_tok HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode("latin1")
        )
        await writer.drain()
        buf = b""
        for _ in range(20):
            chunk = await asyncio.wait_for(reader.read(4096), timeout=1.5)
            buf += chunk
            if b"event: ping\ndata: {}\n\n" in buf:
                break
        assert b"event: ping\ndata: {}\n\n" in buf
    finally:
        writer.close()
        await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        await server.stop()

    # Kiểm tra các điểm sửa JS trong WEB_GUEST_HTML và WEB_HUB_JS
    assert "es.addEventListener('ping', touchSse)" in WEB_GUEST_HTML
    assert "f.can_preview" not in WEB_HUB_JS
    assert "canPreview: !!(f.is_doc_preview || f.is_pdf)" in WEB_HUB_JS
    assert "xhr.timeout = 60000" not in WEB_HUB_JS
    assert "xhr.timeout = 0;" in WEB_HUB_JS
    assert "if (fd.upload_id) entry.serverId = fd.upload_id;" in WEB_HUB_JS
    assert "URL.revokeObjectURL(audioUrl)" in WEB_HUB_JS
    assert "if (entry._abortCtrl === ac) entry._abortCtrl = null;" in WEB_HUB_JS
