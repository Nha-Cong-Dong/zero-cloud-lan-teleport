"""Kiểm thử tự động cho máy chủ HTTP nội bộ Chế độ khách (teleport.net.web_guest)."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import socket
import threading
import zipfile
from pathlib import Path

import pytest

from teleport.net.web_guest import (
    MAX_TEXT_BYTES,
    TEXT_RATE_LIMIT_MAX,
    GuestScope,
    WebGuestHttpServer,
)
from teleport.net.web_guest_assets import WEB_GUEST_HTML, WEB_GUEST_PIN_HTML
from tests.test_http_client import SimpleHttpClient


@pytest.fixture
def temp_dirs(tmp_path: Path) -> tuple[Path, Path]:
    upload_dir = tmp_path / "uploads"
    shared_dir = tmp_path / "shared"
    upload_dir.mkdir()
    shared_dir.mkdir()
    return upload_dir, shared_dir


@pytest.mark.asyncio
async def test_web_guest_start_and_stop(temp_dirs: tuple[Path, Path]) -> None:
    upload_dir, _ = temp_dirs
    server = WebGuestHttpServer(token="secret123", upload_dir=upload_dir)
    port = await server.start(host="127.0.0.1", port=0)
    assert port > 0
    assert server.port == port
    await server.stop()


@pytest.mark.asyncio
async def test_web_guest_token_validation(temp_dirs: tuple[Path, Path]) -> None:
    upload_dir, _ = temp_dirs
    server = WebGuestHttpServer(token="secret123", upload_dir=upload_dir)
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            # 1. Yêu cầu thiếu token phải bị từ chối 403
            resp = await client.get("/")
            assert resp.status_code == 403

            # 2. Yêu cầu sai token phải bị từ chối 403
            resp = await client.get("/?token=wrong")
            assert resp.status_code == 403

            # 3. Yêu cầu đúng token phải thành công 200
            resp = await client.get("/?token=secret123")
            assert resp.status_code == 200
            assert "ZCL Teleport" in resp.text
            assert "Set-Cookie" in resp.headers
            assert "teleport_token=secret123" in resp.headers["Set-Cookie"]
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_cookie_auth(temp_dirs: tuple[Path, Path]) -> None:
    upload_dir, _ = temp_dirs
    server = WebGuestHttpServer(token="secret123", upload_dir=upload_dir)
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(
            base_url=f"http://127.0.0.1:{port}",
            cookies={"teleport_token": "secret123"},
        ) as client:
            # Gửi request không có query param nhưng có Cookie
            resp = await client.get("/api/info")
            assert resp.status_code == 200
            data = resp.json()
            assert "device_name" in data
            assert data["device_name"] == "Teleport Host"
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_download_and_range(temp_dirs: tuple[Path, Path]) -> None:
    upload_dir, shared_dir = temp_dirs
    dummy_file = shared_dir / "sample.txt"
    payload = b"HELLO_WORLD_ZCL_TELEPORT"
    dummy_file.write_bytes(payload)

    server = WebGuestHttpServer(token="tok_abc", upload_dir=upload_dir)
    file_id = server.add_shared_file(dummy_file)
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            # Tải toàn bộ tệp
            resp = await client.get(f"/api/download/{file_id}", params={"token": "tok_abc"})
            assert resp.status_code == 200
            assert resp.content == payload
            assert resp.headers.get("Content-Length") == str(len(payload))
            assert "attachment;" in resp.headers.get("Content-Disposition", "")

            # Tải ngắt quãng bằng HTTP Range (bytes=0-4 -> 5 byte đầu "HELLO")
            resp_range = await client.get(
                f"/api/download/{file_id}",
                params={"token": "tok_abc"},
                headers={"Range": "bytes=0-4"},
            )
            assert resp_range.status_code == 206
            assert resp_range.content == b"HELLO"
            assert resp_range.headers.get("Content-Length") == "5"
            assert resp_range.headers.get("Content-Range") == f"bytes 0-4/{len(payload)}"

            # Bỏ tệp khỏi danh sách
            server.remove_shared_file(file_id)
            resp_missing = await client.get(f"/api/download/{file_id}", params={"token": "tok_abc"})
            assert resp_missing.status_code == 404
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_upload_and_collision(temp_dirs: tuple[Path, Path]) -> None:
    upload_dir, _ = temp_dirs

    progress_events: list[tuple[str, int, int]] = []
    completed_events: list[tuple[str, int, Path]] = []

    def on_progress(name: str, current: int, total: int) -> None:
        progress_events.append((name, current, total))

    def on_complete(name: str, size: int, path: Path) -> None:
        completed_events.append((name, size, path))

    server = WebGuestHttpServer(
        token="upload_key",
        upload_dir=upload_dir,
        on_upload_progress=on_progress,
        on_upload_complete=on_complete,
    )
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            payload = b"DULIEU_ANH_CHUP_DIEN_THOAI_1234567890"

            # 1. Tải lên tệp đầu tiên
            resp = await client.post(
                "/api/upload",
                params={"name": "photo.jpg", "token": "upload_key"},
                content=payload,
                headers={"Content-Type": "application/octet-stream"},
            )
            assert resp.status_code == 200
            res_json = resp.json()
            assert res_json["ok"] is True
            assert res_json["filename"] == "photo.jpg"

            target_file = upload_dir / "photo.jpg"
            assert target_file.is_file()
            assert target_file.read_bytes() == payload
            assert len(completed_events) == 1
            assert completed_events[0][0] == "photo.jpg"
            assert completed_events[0][1] == len(payload)

            # 2. Tải lên tệp thứ hai cùng tên -> Tự động thêm số thứ tự, không ghi đè
            resp2 = await client.post(
                "/api/upload",
                params={"name": "photo.jpg", "token": "upload_key"},
                content=payload + b"_V2",
                headers={"Content-Type": "application/octet-stream"},
            )
            assert resp2.status_code == 200
            second_file = upload_dir / "photo (1).jpg"
            assert second_file.is_file()
            assert second_file.read_bytes() == payload + b"_V2"
            # File gốc giữ nguyên
            assert target_file.read_bytes() == payload

            # 3. Thử tải lên tên file có tấn công Path Traversal -> Bị làm sạch
            resp3 = await client.post(
                "/api/upload",
                params={"name": "../../evil.txt", "token": "upload_key"},
                content=b"evil",
                headers={"Content-Type": "application/octet-stream"},
            )
            assert resp3.status_code == 200
            # Phải nằm an toàn trong upload_dir với tên evil.txt
            assert (upload_dir / "evil.txt").is_file()
            assert not (upload_dir.parent / "evil.txt").exists()
    finally:
        await server.stop()


def test_web_guest_html_size_under_50kb() -> None:
    assert len(WEB_GUEST_HTML.encode("utf-8")) < 50 * 1024


@pytest.mark.asyncio
async def test_web_guest_download_zip_stream(temp_dirs: tuple[Path, Path]) -> None:
    upload_dir, shared_dir = temp_dirs
    file_a = shared_dir / "bao_cao.txt"
    file_a.write_bytes(b"NOI_DUNG_BAO_CAO")

    folder = shared_dir / "anh_du_lich"
    sub = folder / "ngay1"
    sub.mkdir(parents=True)
    (folder / "cover.jpg").write_bytes(b"COVER_BYTES")
    (sub / "pic1.jpg").write_bytes(b"PIC1_BYTES")

    server = WebGuestHttpServer(token="zip_tok", upload_dir=upload_dir)
    server.add_shared_file(file_a)
    dir_id = server.add_shared_file(folder)
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            # 1. Tải toàn bộ danh sách dạng luồng ZIP
            resp = await client.get("/api/download-zip", params={"token": "zip_tok"})
            assert resp.status_code == 200
            assert "application/zip" in resp.headers.get("Content-Type", "")
            with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
                names = set(zf.namelist())
                assert names == {
                    "bao_cao.txt",
                    "anh_du_lich/cover.jpg",
                    "anh_du_lich/ngay1/pic1.jpg",
                }
                assert zf.read("bao_cao.txt") == b"NOI_DUNG_BAO_CAO"
                assert zf.read("anh_du_lich/cover.jpg") == b"COVER_BYTES"
                assert zf.read("anh_du_lich/ngay1/pic1.jpg") == b"PIC1_BYTES"

            # 2. Tải riêng thư mục qua /api/download/<dir_id> cũng trả ZIP
            resp_dir = await client.get(f"/api/download/{dir_id}", params={"token": "zip_tok"})
            assert resp_dir.status_code == 200
            assert "application/zip" in resp_dir.headers.get("Content-Type", "")
            with zipfile.ZipFile(io.BytesIO(resp_dir.content)) as zf_dir:
                assert set(zf_dir.namelist()) == {
                    "anh_du_lich/cover.jpg",
                    "anh_du_lich/ngay1/pic1.jpg",
                }
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_upload_with_rel_path_and_traversal_guard(temp_dirs: tuple[Path, Path]) -> None:
    upload_dir, _ = temp_dirs
    server = WebGuestHttpServer(token="rel_tok", upload_dir=upload_dir)
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            resp = await client.post(
                "/api/upload",
                params={"name": "img.jpg", "rel_path": "album/2026/img.jpg", "token": "rel_tok"},
                content=b"ALBUM_IMG",
                headers={"Content-Type": "application/octet-stream"},
            )
            assert resp.status_code == 200
            saved = upload_dir / "album" / "2026" / "img.jpg"
            assert saved.is_file()
            assert saved.read_bytes() == b"ALBUM_IMG"

            # Thử path traversal trong rel_path -> đoạn '..' phải bị loại, lưu an toàn trong upload_dir
            resp_evil = await client.post(
                "/api/upload",
                params={"name": "passwd", "rel_path": "../../../etc/passwd", "token": "rel_tok"},
                content=b"SAFE",
                headers={"Content-Type": "application/octet-stream"},
            )
            assert resp_evil.status_code == 200
            assert (upload_dir / "etc" / "passwd").is_file()
            assert not (upload_dir.parent / "etc" / "passwd").exists()
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_token_brute_force_rate_limit(temp_dirs: tuple[Path, Path]) -> None:
    upload_dir, _ = temp_dirs
    server = WebGuestHttpServer(
        token="real_secret",
        upload_dir=upload_dir,
        max_failed_attempts=5,
        auth_lockout_seconds=60.0,
    )
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            for _ in range(4):
                resp = await client.get("/api/info", params={"token": "bad"})
                assert resp.status_code == 403

            # Lần sai thứ 5 chạm ngưỡng khóa -> trả ngay 429
            fifth = await client.get("/api/info", params={"token": "bad"})
            assert fifth.status_code == 429

            # Lần thứ 6 vẫn bị khóa 429 kể cả khi thử gửi đúng token
            locked_resp = await client.get("/api/info", params={"token": "real_secret"})
            assert locked_resp.status_code == 429
    finally:
        await server.stop()


def test_web_guest_html_budget_and_camera_input() -> None:
    """HTML nhúng nằm dưới trần 50 KiB và có nút chụp ảnh trực tiếp từ camera."""
    assert len(WEB_GUEST_HTML.encode("utf-8")) < 50 * 1024
    assert 'capture="environment"' in WEB_GUEST_HTML
    assert 'accept="image/*"' in WEB_GUEST_HTML


@pytest.mark.asyncio
async def test_web_guest_scope_enforcement(temp_dirs: tuple[Path, Path]) -> None:
    """RECEIVE_ONLY chặn tải về (403); SEND_ONLY chặn tải lên & gửi chữ (403)."""
    upload_dir, shared_dir = temp_dirs
    shared = shared_dir / "file.bin"
    shared.write_bytes(b"DATA_OUT")

    recv_srv = WebGuestHttpServer(token="r_tok", upload_dir=upload_dir, scope=GuestScope.RECEIVE_ONLY)
    fid = recv_srv.add_shared_file(shared)
    port_r = await recv_srv.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_r}") as client:
            info = (await client.get("/api/info", params={"token": "r_tok"})).json()
            assert info["scope"] == "receive_only"
            assert info["files"] == []
            assert (await client.get(f"/api/download/{fid}", params={"token": "r_tok"})).status_code == 403
            assert (await client.get("/api/download-zip", params={"token": "r_tok"})).status_code == 403
            up = await client.post(
                "/api/upload",
                params={"name": "up.txt", "token": "r_tok"},
                content=b"IN",
                headers={"Content-Type": "application/octet-stream"},
            )
            assert up.status_code == 200
    finally:
        await recv_srv.stop()

    send_srv = WebGuestHttpServer(token="s_tok", upload_dir=upload_dir, scope=GuestScope.SEND_ONLY)
    fid2 = send_srv.add_shared_file(shared)
    port_s = await send_srv.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_s}") as client:
            info = (await client.get("/api/info", params={"token": "s_tok"})).json()
            assert info["scope"] == "send_only"
            assert len(info["files"]) == 1
            assert (
                await client.post(
                    "/api/upload",
                    params={"name": "nope.txt", "token": "s_tok"},
                    content=b"NOPE",
                    headers={"Content-Type": "application/octet-stream"},
                )
            ).status_code == 403
            assert (
                await client.post(
                    "/api/text",
                    params={"token": "s_tok"},
                    content=b"hi",
                    headers={"Content-Type": "text/plain"},
                )
            ).status_code == 403
            assert (await client.get(f"/api/download/{fid2}", params={"token": "s_tok"})).status_code == 200
    finally:
        await send_srv.stop()


@pytest.mark.asyncio
async def test_web_guest_one_shot_expires_and_stops(temp_dirs: tuple[Path, Path]) -> None:
    """Chế độ 1 lượt cho phép đúng 1 lượt tải lên hoặc tải về rồi trả 410 Gone và tự tắt."""
    upload_dir, shared_dir = temp_dirs
    timeout_called = False

    def on_timeout() -> None:
        nonlocal timeout_called
        timeout_called = True

    srv_up = WebGuestHttpServer(
        token="once_up",
        upload_dir=upload_dir,
        one_shot=True,
        on_session_timeout=on_timeout,
    )
    port_u = await srv_up.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_u}") as client:
            first = await client.post(
                "/api/upload",
                params={"name": "one.bin", "token": "once_up"},
                content=b"ONE_SHOT_UPLOAD",
                headers={"Content-Type": "application/octet-stream"},
            )
            assert first.status_code == 200
            second = await client.post(
                "/api/upload",
                params={"name": "two.bin", "token": "once_up"},
                content=b"SECOND",
                headers={"Content-Type": "application/octet-stream"},
            )
            assert second.status_code == 410
        assert timeout_called
        await asyncio.sleep(0.35)
        assert srv_up._closed
    finally:
        await srv_up.stop()

    doc = shared_dir / "once.txt"
    doc.write_bytes(b"ONE_SHOT_DOWNLOAD")
    srv_dl = WebGuestHttpServer(token="once_dl", upload_dir=upload_dir, one_shot=True)
    fid = srv_dl.add_shared_file(doc)
    port_d = await srv_dl.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_d}") as client:
            dl1 = await client.get(f"/api/download/{fid}", params={"token": "once_dl"})
            assert dl1.status_code == 200
            assert dl1.content == b"ONE_SHOT_DOWNLOAD"
            dl2 = await client.get(f"/api/download/{fid}", params={"token": "once_dl"})
            assert dl2.status_code == 410
    finally:
        await srv_dl.stop()


@pytest.mark.asyncio
async def test_web_guest_two_way_text_sse_limits_and_rate(temp_dirs: tuple[Path, Path]) -> None:
    """Trao đổi văn bản 2 chiều qua /api/text, /api/texts, push_text (SSE) + trần 64 KiB + 429."""
    upload_dir, _ = temp_dirs
    received_from_guest: list[str] = []

    server = WebGuestHttpServer(
        token="txt_tok",
        upload_dir=upload_dir,
        on_text_received=received_from_guest.append,
    )
    port = await server.start(host="127.0.0.1", port=0)

    writer = None
    try:
        # Mở stream SSE nhận sự kiện push_text trực tiếp
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GET /api/events?token=txt_tok HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        await writer.drain()

        async def _read_until_substr(target: bytes) -> str:
            buf = b""
            for _ in range(40):
                chunk = await asyncio.wait_for(reader.read(4096), timeout=2.0)
                buf += chunk
                if target in buf:
                    return buf.decode("utf-8", errors="replace")
            raise AssertionError(f"Không nhận được {target!r} trong SSE: {buf!r}")

        init_raw = await _read_until_substr(b"event: init")
        assert '"scope": "both"' in init_raw

        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            # 1. Host gửi chữ sang điện thoại -> SSE phát event: text_message
            pushed = server.push_text("https://example.org/doc")
            assert pushed["sender"] == "host"
            sse_msg = await _read_until_substr(b"event: text_message")
            assert "https://example.org/doc" in sse_msg

            # 2. Điện thoại gửi chữ JSON & text/plain -> callback & GET /api/texts
            r1 = await client.post(
                "/api/text",
                params={"token": "txt_tok"},
                content=json.dumps({"text": "Xin chào PC"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert r1.status_code == 200
            r2 = await client.post(
                "/api/text",
                params={"token": "txt_tok"},
                content="Tin nhắn thuần".encode(),
                headers={"Content-Type": "text/plain"},
            )
            assert r2.status_code == 200
            assert received_from_guest == ["Xin chào PC", "Tin nhắn thuần"]

            hist = (await client.get("/api/texts", params={"token": "txt_tok"})).json()
            assert [m["text"] for m in hist["texts"]] == [
                "https://example.org/doc",
                "Xin chào PC",
                "Tin nhắn thuần",
            ]

            # 3. Văn bản > 64 KiB trả 413
            oversize = await client.post(
                "/api/text",
                params={"token": "txt_tok"},
                content=b"a" * (MAX_TEXT_BYTES + 1),
                headers={"Content-Type": "text/plain"},
            )
            assert oversize.status_code == 413

            # 4. Vượt trần TEXT_RATE_LIMIT_MAX trong 10s -> 429 (đã gửi 3 POST: 2 hợp lệ + 1 quá cỡ)
            remaining = TEXT_RATE_LIMIT_MAX - 3
            for idx in range(remaining):
                ok = await client.post(
                    "/api/text",
                    params={"token": "txt_tok"},
                    content=f"msg-{idx}".encode(),
                    headers={"Content-Type": "text/plain"},
                )
                assert ok.status_code == 200
            limited = await client.post(
                "/api/text",
                params={"token": "txt_tok"},
                content=b"overflow",
                headers={"Content-Type": "text/plain"},
            )
            assert limited.status_code == 429

    finally:
        if writer is not None:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
            except TimeoutError:
                writer.transport.abort()
            except OSError:
                pass
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_inline_image_preview_and_one_shot(temp_dirs: tuple[Path, Path]) -> None:
    """`/api/info` báo `is_image`; `?inline=1` lặp được khi thường nhưng tiêu thụ ngay ở `one_shot=True`."""
    upload_dir, shared_dir = temp_dirs
    img = shared_dir / "photo.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\nPNG_DATA")
    txt = shared_dir / "note.txt"
    txt.write_bytes(b"NOTE_DATA")
    sub = shared_dir / "album"
    sub.mkdir()
    (sub / "a.png").write_bytes(b"A")

    # 1. Phiên thường (one_shot=False): ?inline=1 trả inline + Cache-Control và cho tải tiếp
    srv_normal = WebGuestHttpServer(token="img_norm", upload_dir=upload_dir, one_shot=False)
    img_id_n = srv_normal.add_shared_file(img)
    txt_id_n = srv_normal.add_shared_file(txt)
    dir_id_n = srv_normal.add_shared_file(sub)
    port_n = await srv_normal.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port_n}") as client:
            info = (await client.get("/api/info", params={"token": "img_norm"})).json()
            by_id = {f["id"]: f for f in info["files"]}
            assert by_id[img_id_n]["is_image"] is True
            assert by_id[txt_id_n]["is_image"] is False
            assert by_id[dir_id_n]["is_image"] is False

            preview = await client.get(
                f"/api/download/{img_id_n}", params={"token": "img_norm", "inline": "1"}
            )
            assert preview.status_code == 200
            assert preview.headers.get("Content-Disposition", "").startswith("inline")
            assert "Cache-Control" in preview.headers
            assert preview.content == b"\x89PNG\r\n\x1a\nPNG_DATA"

            dl = await client.get(f"/api/download/{img_id_n}", params={"token": "img_norm"})
            assert dl.status_code == 200
            assert dl.headers.get("Content-Disposition", "").startswith("attachment")
    finally:
        await srv_normal.stop()

    # 2. Phiên 1 lượt (one_shot=True): ?inline=1 cũng tiêu thụ lượt, cấm tải lặp qua inline/download
    server = WebGuestHttpServer(token="img_tok", upload_dir=upload_dir, one_shot=True)
    img_id = server.add_shared_file(img)
    txt_id = server.add_shared_file(txt)
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            preview = await client.get(f"/api/download/{img_id}", params={"token": "img_tok", "inline": "1"})
            assert preview.status_code == 200
            assert preview.headers.get("Content-Disposition", "").startswith("inline")
            assert preview.headers.get("Cache-Control") == "no-store"
            assert preview.content == b"\x89PNG\r\n\x1a\nPNG_DATA"

            # Lần 2 dù gọi ?inline=1 hay tải thường đều bị chặn 410 Gone
            again_inline = await client.get(
                f"/api/download/{img_id}", params={"token": "img_tok", "inline": "1"}
            )
            assert again_inline.status_code == 410
            dl_after = await client.get(f"/api/download/{txt_id}", params={"token": "img_tok"})
            assert dl_after.status_code == 410
    finally:
        await server.stop()


def test_web_guest_v2_html_enhancements() -> None:
    """HTML chính: < 50 KiB, bỏ `user-scalable=no`, auto-lang, cancel/retry, thumbnail, lightbox & sound."""
    assert len(WEB_GUEST_HTML.encode("utf-8")) < 50 * 1024
    assert "user-scalable=no" not in WEB_GUEST_HTML
    assert "navigator.language" in WEB_GUEST_HTML
    assert "workBody" not in WEB_GUEST_HTML
    assert "imgLightbox" not in WEB_GUEST_HTML
    assert "cancelUploadEntry" in WEB_GUEST_HTML and "retryUploadEntry" in WEB_GUEST_HTML
    assert "file-thumb" in WEB_GUEST_HTML
    assert "soundBtn" in WEB_GUEST_HTML and "playSfx" in WEB_GUEST_HTML


@pytest.mark.asyncio
async def test_web_guest_active_clients_sse_tracking(temp_dirs: tuple[Path, Path]) -> None:
    """SSE `/api/events` cập nhật `active_clients` và gọi `on_clients_changed` khi nối / ngắt."""
    upload_dir, _ = temp_dirs
    counts: list[int] = []
    server = WebGuestHttpServer(
        token="sse_tok",
        upload_dir=upload_dir,
        on_clients_changed=counts.append,
    )
    port = await server.start(host="127.0.0.1", port=0)
    writer = None
    try:
        assert server.active_clients == 0
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        req = f"GET /api/events?token=sse_tok HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode("ascii")
        writer.write(req)
        await writer.drain()
        raw = await asyncio.wait_for(reader.readuntil(b"event: init"), timeout=2.0)
        assert b"200 OK" in raw
        assert server.active_clients == 1
        assert counts == [1]
    finally:
        if writer is not None:
            writer.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        await server.stop()
    assert server.active_clients == 0
    assert counts[-1] == 0


def test_web_guest_universal_desktop_and_pin_assets() -> None:
    """HTML chính < 50 KiB kèm paste Ctrl+V & đồng bộ theme.css; trang PIN < 10 KiB."""
    assert len(WEB_GUEST_HTML.encode("utf-8")) < 50 * 1024
    assert 'href="/theme.css"' in WEB_GUEST_HTML
    assert "document.addEventListener('paste'" in WEB_GUEST_HTML
    assert len(WEB_GUEST_PIN_HTML.encode("utf-8")) < 10 * 1024
    assert 'href="/theme.css"' in WEB_GUEST_PIN_HTML
    assert "/api/auth" in WEB_GUEST_PIN_HTML


@pytest.mark.asyncio
async def test_web_guest_pin_auth_and_shared_lockout(temp_dirs: tuple[Path, Path]) -> None:
    """Địa chỉ ngắn + PIN 6 số mở trang nhập PIN, cấp cookie qua POST /api/auth và khóa sau 5 lần sai."""
    upload_dir, _ = temp_dirs
    server = WebGuestHttpServer(
        token="secret_tok",
        pin="482910",
        upload_dir=upload_dir,
        max_failed_attempts=5,
        auth_lockout_seconds=60.0,
    )
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            # 1. GET / không ?token trả trang nhập PIN (không tính lỗi)
            pin_page = await client.get("/")
            assert pin_page.status_code == 200
            assert "/api/auth" in pin_page.text

            # 2. GET /?token=wrong vẫn bị 403 ngay
            bad_tok = await client.get("/?token=wrong")
            assert bad_tok.status_code == 403

            # 3. POST /api/auth với PIN đúng (cho phép khoảng trắng phân tách 3 số) -> 200 + Set-Cookie
            json_hdr = {"Content-Type": "application/json"}
            ok_auth = await client.post(
                "/api/auth",
                content=json.dumps({"pin": "482 910"}).encode("utf-8"),
                headers=json_hdr,
            )
            assert ok_auth.status_code == 200
            assert ok_auth.json() == {"ok": True}
            assert "teleport_token=secret_tok" in ok_auth.headers.get("Set-Cookie", "")

            # 4. Dùng cookie truy cập GET / và /api/info -> nhận giao diện chính
            async with SimpleHttpClient(
                base_url=f"http://127.0.0.1:{port}",
                cookies={"teleport_token": "secret_tok"},
            ) as authed:
                home = await authed.get("/")
                assert home.status_code == 200
                assert "peerSection" in home.text
                info = await authed.get("/api/info")
                assert info.status_code == 200

            # 5. Nhập sai PIN 5 lần liên tiếp -> 4 lần trả 403, lần thứ 5 chạm ngưỡng trả ngay 429
            for idx in range(4):
                r_bad = await client.post(
                    "/api/auth",
                    content=json.dumps({"pin": "000000"}).encode("utf-8"),
                    headers=json_hdr,
                )
                assert r_bad.status_code == 403
                assert r_bad.json()["remaining_attempts"] == 4 - idx

            r_fifth = await client.post(
                "/api/auth",
                content=json.dumps({"pin": "000000"}).encode("utf-8"),
                headers=json_hdr,
            )
            assert r_fifth.status_code == 429
            assert r_fifth.json()["retry_after"] >= 1

            r_locked_pin = await client.post(
                "/api/auth",
                content=json.dumps({"pin": "482910"}).encode("utf-8"),
                headers=json_hdr,
            )
            assert r_locked_pin.status_code == 429
            r_locked_tok = await client.get("/api/info", params={"token": "secret_tok"})
            assert r_locked_tok.status_code == 429
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_logo_route_and_theme_sync(temp_dirs: tuple[Path, Path]) -> None:
    """`GET /logo.svg` công khai không cần token và `/api/info` trả `theme` / `accent` an toàn."""
    upload_dir, _ = temp_dirs
    server = WebGuestHttpServer(
        token="theme_tok",
        pin="123456",
        upload_dir=upload_dir,
        theme="dark",
        accent="ocean",
    )
    server_fallback = WebGuestHttpServer(
        token="fb_tok",
        upload_dir=upload_dir,
        theme="invalid-mode",
        accent="neon-pink",
    )
    assert server_fallback.theme == "system"
    assert server_fallback.accent == "graphite"

    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            logo = await client.get("/logo.svg")
            assert logo.status_code == 200
            assert "image/svg+xml" in logo.headers.get("Content-Type", "")
            assert "<svg" in logo.text

            info = await client.get("/api/info", params={"token": "theme_tok"})
            assert info.status_code == 200
            data = info.json()
            assert data["theme"] == "dark"
            assert data["accent"] == "ocean"
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_auto_accept_toggle_and_approval(temp_dirs: tuple[Path, Path]) -> None:
    """Khi tắt `auto_accept`, upload phải chờ xác nhận và có thể chấp nhận, từ chối hoặc bật lại."""
    upload_dir, _ = temp_dirs
    requests: list[tuple[str, str, str, str, int]] = []
    loop = asyncio.get_running_loop()
    req_event = asyncio.Event()

    def on_req(uid: str, pid: str, pname: str, fname: str, size: int) -> None:
        requests.append((uid, pid, pname, fname, size))
        loop.call_soon_threadsafe(req_event.set)

    server = WebGuestHttpServer(
        token="gate_tok",
        upload_dir=upload_dir,
        auto_accept=False,
        on_upload_request=on_req,
    )
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            # 1. Chấp nhận yêu cầu upload -> HTTP 200 và lưu file
            req_event.clear()
            task_ok = asyncio.create_task(
                client.post(
                    "/api/upload",
                    params={"name": "approved.txt", "token": "gate_tok"},
                    content=b"APPROVED_CONTENT",
                    headers={"Content-Type": "application/octet-stream"},
                )
            )
            await asyncio.wait_for(req_event.wait(), timeout=2.0)
            uid1, _, _, fname1, size1 = requests[-1]
            assert fname1 == "approved.txt"
            assert size1 == len(b"APPROVED_CONTENT")
            assert server.resolve_upload_request(uid1, True) is True

            resp1 = await asyncio.wait_for(task_ok, timeout=2.0)
            assert resp1.status_code == 200
            saved1 = upload_dir / "approved.txt"
            assert saved1.is_file()
            assert saved1.read_bytes() == b"APPROVED_CONTENT"

            # 2. Từ chối yêu cầu upload -> HTTP 403 và không tạo file trong upload_dir
            req_event.clear()
            task_rej = asyncio.create_task(
                client.post(
                    "/api/upload",
                    params={"name": "blocked.txt", "token": "gate_tok"},
                    content=b"BLOCKED_CONTENT",
                    headers={"Content-Type": "application/octet-stream"},
                )
            )
            await asyncio.wait_for(req_event.wait(), timeout=2.0)
            uid2 = requests[-1][0]
            assert server.resolve_upload_request(uid2, False) is True

            resp2 = await asyncio.wait_for(task_rej, timeout=2.0)
            assert resp2.status_code == 403
            assert not (upload_dir / "blocked.txt").exists()

            # 3. Bật lại auto_accept giữa phiên -> upload tiếp theo tự động nhận HTTP 200
            count_before = len(requests)
            server.set_auto_accept(True)
            resp3 = await client.post(
                "/api/upload",
                params={"name": "auto.txt", "token": "gate_tok"},
                content=b"AUTO_CONTENT",
                headers={"Content-Type": "application/octet-stream"},
            )
            assert resp3.status_code == 200
            assert len(requests) == count_before
            assert (upload_dir / "auto.txt").read_bytes() == b"AUTO_CONTENT"
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_reject_upload_split_header_body_receives_403_without_rst(
    temp_dirs: tuple[Path, Path],
) -> None:
    """Từ chối upload khi client gửi tách header/body vẫn nhận đủ 403, không bị TCP RST."""
    upload_dir, _ = temp_dirs
    requests: list[str] = []
    loop = asyncio.get_running_loop()
    req_event = asyncio.Event()
    send_body_event = threading.Event()

    def on_req(uid: str, pid: str, pname: str, fname: str, size: int) -> None:
        requests.append(uid)
        loop.call_soon_threadsafe(req_event.set)

    server = WebGuestHttpServer(
        token="gate_tok",
        upload_dir=upload_dir,
        auto_accept=False,
        on_upload_request=on_req,
    )
    port = await server.start(host="127.0.0.1", port=0)

    def _client_split_post() -> bytes:
        body = b"BLOCKED_CONTENT"
        hdr = (
            f"POST /api/upload?name=split.txt&token=gate_tok HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            f"Content-Type: application/octet-stream\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("latin1")
        sock = socket.create_connection(("127.0.0.1", port), timeout=2.0)
        try:
            sock.sendall(hdr)
            assert send_body_event.wait(timeout=2.0)
            sock.sendall(body)
            chunks: list[bytes] = []
            while chunk := sock.recv(4096):
                chunks.append(chunk)
            return b"".join(chunks)
        finally:
            sock.close()

    try:
        client_task = asyncio.create_task(asyncio.to_thread(_client_split_post))
        await asyncio.wait_for(req_event.wait(), timeout=2.0)
        assert server.resolve_upload_request(requests[-1], False) is True
        await asyncio.sleep(0.03)
        send_body_event.set()

        raw_resp = await asyncio.wait_for(client_task, timeout=2.0)
        assert b"HTTP/1.1 403 Forbidden" in raw_resp
        assert "Người nhận đã từ chối file".encode() in raw_resp
        assert not (upload_dir / "split.txt").exists()
    finally:
        send_body_event.set()
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_parallel_uploads_same_and_distinct_names(
    temp_dirs: tuple[Path, Path],
) -> None:
    """Upload song song nhiều tệp (kể cả trùng tên) không xung đột tệp tạm và lưu đủ toàn bộ."""
    upload_dir, _ = temp_dirs
    completed: list[tuple[str, int, Path]] = []

    def on_comp(name: str, size: int, path: Path) -> None:
        completed.append((name, size, path))

    server = WebGuestHttpServer(
        token="par_tok",
        upload_dir=upload_dir,
        on_upload_complete=on_comp,
    )
    port = await server.start(host="127.0.0.1", port=0)

    items = [
        ("photo.jpg", b"IMG_A_001"),
        ("photo.jpg", b"IMG_A_002"),
        ("photo.jpg", b"IMG_A_003"),
        ("p1.png", b"PNG_ONE"),
        ("p2.png", b"PNG_TWO"),
        ("p3.png", b"PNG_THREE"),
    ]

    async def _send_one(name: str, payload: bytes) -> tuple[int, dict[str, object]]:
        async with SimpleHttpClient(f"http://127.0.0.1:{port}") as client:
            resp = await client.post(
                "/api/upload",
                params={"name": name, "token": "par_tok"},
                content=payload,
                headers={"Content-Type": "application/octet-stream"},
            )
            return resp.status_code, resp.json()

    try:
        results = await asyncio.gather(*(_send_one(n, data) for n, data in items))
        for status, body in results:
            assert status == 200
            assert body.get("ok") is True

        assert len(completed) == len(items)
        saved_files = [p for p in upload_dir.iterdir() if p.is_file() and not p.name.startswith(".part_")]
        assert len(saved_files) == len(items)
        assert not [p for p in upload_dir.iterdir() if p.name.startswith(".part_")]
        assert sorted(p.read_bytes() for p in saved_files) == sorted(data for _, data in items)
    finally:
        await server.stop()


def test_web_guest_parallel_and_batch_assets() -> None:
    """Kiểm tra trình duyệt bật tải lên song song và hub gom nhóm theo đợt."""
    from teleport.net.web_hub_assets import WEB_HUB_JS

    assert "UPLOAD_CONCURRENCY" in WEB_GUEST_HTML
    assert "activeUploads < UPLOAD_CONCURRENCY" in WEB_GUEST_HTML
    assert "batchId" in WEB_GUEST_HTML
    assert "upload_batch" in WEB_HUB_JS
    assert "hub-bubble-group" in WEB_HUB_JS


@pytest.mark.asyncio
async def test_web_guest_per_peer_upload_dirs(temp_dirs: tuple[Path, Path], tmp_path: Path) -> None:
    """Mỗi thiết bị Web Guest nhận tệp vào thư mục riêng khi đã cấu hình, máy khác giữ mặc định."""
    upload_dir, _ = temp_dirs
    dir_a = tmp_path / "recv_a"
    dir_b = tmp_path / "recv_b"
    peer_a = "a" * 32
    peer_b = "b" * 32
    peer_c = "c" * 32

    server = WebGuestHttpServer(token="peer_dir_tok", upload_dir=upload_dir)
    server.set_peer_upload_dir(peer_a, dir_a)
    server.set_peer_upload_dir(peer_b, dir_b)
    port = await server.start(host="127.0.0.1", port=0)

    try:
        async with SimpleHttpClient(f"http://127.0.0.1:{port}") as client:
            r_a = await client.post(
                "/api/upload",
                params={"name": "from_a.txt", "token": "peer_dir_tok"},
                content=b"AAA",
                headers={
                    "Content-Type": "application/octet-stream",
                    "Cookie": f"teleport_peer={peer_a}",
                },
            )
            r_b = await client.post(
                "/api/upload",
                params={"name": "from_b.txt", "token": "peer_dir_tok"},
                content=b"BBB",
                headers={
                    "Content-Type": "application/octet-stream",
                    "Cookie": f"teleport_peer={peer_b}",
                },
            )
            r_def = await client.post(
                "/api/upload",
                params={"name": "from_def.txt", "token": "peer_dir_tok"},
                content=b"DEF",
                headers={
                    "Content-Type": "application/octet-stream",
                    "Cookie": f"teleport_peer={peer_c}",
                },
            )
            assert r_a.status_code == 200
            assert r_b.status_code == 200
            assert r_def.status_code == 200
        assert (dir_a / "from_a.txt").read_bytes() == b"AAA"
        assert (dir_b / "from_b.txt").read_bytes() == b"BBB"
        assert (upload_dir / "from_def.txt").read_bytes() == b"DEF"
        assert not (upload_dir / "from_a.txt").exists()
        assert not (dir_a / "from_b.txt").exists()

        # Xóa thư mục riêng của peer_a -> quay lại dùng upload_dir mặc định
        server.set_peer_upload_dir(peer_a, None)
        async with SimpleHttpClient(f"http://127.0.0.1:{port}") as client:
            r_a2 = await client.post(
                "/api/upload",
                params={"name": "back_def.txt", "token": "peer_dir_tok"},
                content=b"BACK",
                headers={
                    "Content-Type": "application/octet-stream",
                    "Cookie": f"teleport_peer={peer_a}",
                },
            )
            assert r_a2.status_code == 200
        assert (upload_dir / "back_def.txt").read_bytes() == b"BACK"
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_theme_font_live_appearance_and_stop_sse(temp_dirs: tuple[Path, Path]) -> None:
    """Phục vụ công khai `/theme.css` và `/bricolage.ttf`; PIN nhận màu và SSE báo đổi màu / dừng phiên."""
    upload_dir, _ = temp_dirs
    fake_font = b"\x00\x01\x00\x00FAKEFONT"
    server = WebGuestHttpServer(
        token="live_tok",
        pin="123456",
        upload_dir=upload_dir,
        theme="light",
        accent="ocean",
        font_bytes=fake_font,
    )
    port = await server.start(host="127.0.0.1", port=0)
    writer = None
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            css = await client.get("/theme.css")
            assert css.status_code == 200
            assert "--accent-strong:#1F6FB2" in css.text

            font = await client.get("/bricolage.ttf")
            assert font.status_code == 200
            assert font.content == fake_font

            pin_page = await client.get("/")
            assert pin_page.status_code == 200
            assert 'data-accent="ocean"' in pin_page.text
            assert 'data-theme="light"' in pin_page.text

        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        req = f"GET /api/events?token=live_tok HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode("ascii")
        writer.write(req)
        await writer.drain()
        await asyncio.wait_for(reader.readuntil(b"event: init"), timeout=2.0)

        server.set_appearance("dark", "violet")
        raw_app = await asyncio.wait_for(reader.readuntil(b'"violet"}'), timeout=2.0)
        assert b"event: appearance" in raw_app
        assert b'"dark"' in raw_app

        await server.stop()
        raw_exp = await asyncio.wait_for(reader.readuntil(b'"closed"}'), timeout=2.0)
        assert b"event: session_expired" in raw_exp
    finally:
        if writer is not None:
            writer.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_folder_tree_subpath_media_zip_gzip_and_extend(
    temp_dirs: tuple[Path, Path],
) -> None:
    """Duyệt thư mục, tải file lẻ, phát media/chặn SVG inline, ZIP Content-Length, gzip, gia hạn."""
    import gzip as _gzip

    upload_dir, share_dir = temp_dirs
    folder = share_dir / "photos_album"
    sub = folder / "nested"
    sub.mkdir(parents=True)
    (folder / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"A" * 64)
    (sub / "note.txt").write_text("xin chao", encoding="utf-8")
    svg_file = share_dir / "vector.svg"
    svg_file.write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>", encoding="utf-8")
    secret = share_dir / "outside_secret.txt"
    secret.write_text("TOP_SECRET", encoding="utf-8")

    server = WebGuestHttpServer(token="w3tok", upload_dir=upload_dir, inactivity_timeout=300.0)
    folder_id = server.add_shared_file(folder)
    svg_id = server.add_shared_file(svg_file)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            # 1. Gzip static /hub.js
            gz_resp = await client.get("/hub.js?token=w3tok", headers={"Accept-Encoding": "gzip"})
            assert gz_resp.status_code == 200
            gz_hdrs = {k.lower(): v for k, v in gz_resp.headers.items()}
            assert gz_hdrs.get("content-encoding") == "gzip"
            assert b"ZclHub" in _gzip.decompress(gz_resp.content)

            # 2. Folder tree API
            tree_resp = await client.get(f"/api/shared/{folder_id}/tree?token=w3tok")
            assert tree_resp.status_code == 200
            tree_data = tree_resp.json()
            assert tree_data["id"] == folder_id
            paths = {e["rel_path"]: e for e in tree_data["files"]}
            assert "clip.mp4" in paths and paths["clip.mp4"]["is_media"] is True
            assert "nested/note.txt" in paths

            # 3. Single file inside folder via ?subpath= + inline video + traversal blocked
            sub_dl = await client.get(f"/api/download/{folder_id}?token=w3tok&subpath=nested/note.txt")
            assert sub_dl.status_code == 200
            assert sub_dl.text == "xin chao"

            vid_inline = await client.get(f"/api/download/{folder_id}?token=w3tok&subpath=clip.mp4&inline=1")
            assert vid_inline.status_code == 200
            vid_hdrs = {k.lower(): v for k, v in vid_inline.headers.items()}
            assert "inline" in vid_hdrs.get("content-disposition", "")
            assert vid_hdrs.get("content-type") == "video/mp4"

            trav = await client.get(f"/api/download/{folder_id}?token=w3tok&subpath=../outside_secret.txt")
            assert trav.status_code in (400, 403, 404)

            # 4. SVG must never be served inline (XSS guard)
            svg_resp = await client.get(f"/api/download/{svg_id}?token=w3tok&inline=1")
            assert svg_resp.status_code == 200
            svg_hdrs = {k.lower(): v for k, v in svg_resp.headers.items()}
            assert "attachment" in svg_hdrs.get("content-disposition", "")

            # 5. ZIP download carries exact Content-Length
            zip_resp = await client.get(f"/api/download/{folder_id}?token=w3tok")
            assert zip_resp.status_code == 200
            zip_hdrs = {k.lower(): v for k, v in zip_resp.headers.items()}
            assert int(zip_hdrs.get("content-length", "0")) == len(zip_resp.content)
            assert zip_resp.content[:2] == b"PK"

            # 6. Extend session API
            ext = await client.post(
                "/api/session/extend?token=w3tok",
                content=b"{}",
                headers={"Content-Type": "application/json"},
            )
            assert ext.status_code == 200
            ext_data = ext.json()
            assert ext_data["ok"] is True
            assert float(ext_data["remaining"]) >= 800.0
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_session_timeout_emits_timeout_reason(temp_dirs: tuple[Path, Path]) -> None:
    """Phiên tự hết hạn gửi `reason: 'timeout'` qua SSE thay vì `closed`."""
    upload_dir, _ = temp_dirs
    timed_out = asyncio.Event()
    server = WebGuestHttpServer(
        token="tout_tok",
        upload_dir=upload_dir,
        inactivity_timeout=0.35,
        on_session_timeout=timed_out.set,
    )
    port = await server.start(host="127.0.0.1", port=0)
    writer = None
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        req = f"GET /api/events?token=tout_tok HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode("ascii")
        writer.write(req)
        await writer.drain()
        await asyncio.wait_for(reader.readuntil(b"event: init"), timeout=2.0)
        raw = await asyncio.wait_for(reader.readuntil(b'"timeout"}'), timeout=3.0)
        assert b"event: session_expired" in raw
        await asyncio.wait_for(timed_out.wait(), timeout=2.0)
    finally:
        if writer is not None:
            writer.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_manager_update_display_ip_without_restart(temp_dirs: tuple[Path, Path]) -> None:
    """Đổi IP hiển thị cập nhật URL/QR ngay mà vẫn giữ nguyên cổng và token."""
    from teleport.app.web_guest import WebGuestManager

    upload_dir, _ = temp_dirs
    mgr = WebGuestManager(receive_dir=upload_dir, device_name="PC-Test")
    try:
        info1 = await mgr.start_session(preferred_ip="127.0.0.1", port=0)
        info2 = mgr.update_display_ip("192.168.50.9")
        assert info2.port == info1.port
        assert info2.token == info1.token
        assert info2.pin == info1.pin
        assert info2.local_ip == "192.168.50.9"
        assert info2.short_url == f"http://192.168.50.9:{info1.port}"
        assert info2.qr_matrix != info1.qr_matrix
        assert isinstance(mgr.available_interfaces(), tuple)
    finally:
        await mgr.stop_session()


@pytest.mark.asyncio
async def test_web_guest_resumable_upload_flow_and_offset_recovery(temp_dirs: tuple[Path, Path]) -> None:
    """Upload phân mảnh nối tiếp: init -> chunk -> status -> 409 lệch offset -> finish khớp SHA-256."""
    import hashlib as _hashlib

    upload_dir, _ = temp_dirs
    completed: list[tuple[str, int, Path]] = []
    server = WebGuestHttpServer(
        token="res_tok",
        upload_dir=upload_dir,
        on_upload_complete=lambda name, sz, p: completed.append((name, sz, p)),
    )
    port = await server.start(host="127.0.0.1", port=0)
    payload = b"ABCD1234" * 1024 + b"TAIL!"
    part1, part2, part3 = payload[:3000], payload[3000:6500], payload[6500:]
    peer_hdr = {"Cookie": "teleport_peer=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            init_r = await client.post(
                "/api/upload/init?token=res_tok",
                content=json.dumps(
                    {"name": "video.mp4", "rel_path": "clips/video.mp4", "size": len(payload)}
                ).encode(),
                headers={"Content-Type": "application/json", **peer_hdr},
            )
            assert init_r.status_code == 200
            init_d = init_r.json()
            assert init_d["ok"] is True
            uid = init_d["upload_id"]
            assert init_d["offset"] == 0

            # Gửi mảnh 1
            c1 = await client.post(
                f"/api/upload/chunk?id={uid}&offset=0&token=res_tok",
                content=part1,
                headers={"Content-Type": "application/octet-stream", **peer_hdr},
            )
            assert c1.status_code == 200
            assert c1.json()["offset"] == len(part1)

            # Kiểm tra status sau khi giả lập quay lại tab
            st = await client.get(f"/api/upload/status?id={uid}&token=res_tok", headers=peer_hdr)
            assert st.status_code == 200
            assert st.json()["offset"] == len(part1)

            # Gửi sai offset -> 409 trả đúng offset trên server
            bad = await client.post(
                f"/api/upload/chunk?id={uid}&offset=0&token=res_tok",
                content=part1,
                headers={"Content-Type": "application/octet-stream", **peer_hdr},
            )
            assert bad.status_code == 409
            assert bad.json()["offset"] == len(part1)

            # Gửi tiếp mảnh 2 và 3
            c2 = await client.post(
                f"/api/upload/chunk?id={uid}&offset={len(part1)}&token=res_tok",
                content=part2,
                headers={"Content-Type": "application/octet-stream", **peer_hdr},
            )
            assert c2.status_code == 200
            assert c2.json()["offset"] == len(part1) + len(part2)

            c3 = await client.post(
                f"/api/upload/chunk?id={uid}&offset={len(part1) + len(part2)}&token=res_tok",
                content=part3,
                headers={"Content-Type": "application/octet-stream", **peer_hdr},
            )
            assert c3.status_code == 200
            assert c3.json()["offset"] == len(payload)

            # Chốt tệp
            fin = await client.post(f"/api/upload/finish?id={uid}&token=res_tok", headers=peer_hdr)
            assert fin.status_code == 200
            fin_d = fin.json()
            assert fin_d["ok"] is True
            assert fin_d["sha256"] == _hashlib.sha256(payload).hexdigest()

            saved = upload_dir / "clips" / "video.mp4"
            assert saved.read_bytes() == payload
            assert len(completed) == 1
            assert not list(saved.parent.glob(".part_*"))
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_resumable_upload_security_and_cancel(temp_dirs: tuple[Path, Path]) -> None:
    """Cô lập peer_id cho upload phân mảnh, chặn send_only và xóa .part khi hủy."""
    upload_dir, _ = temp_dirs
    server = WebGuestHttpServer(token="sec_tok", upload_dir=upload_dir)
    port = await server.start(host="127.0.0.1", port=0)
    owner_hdr = {"Cookie": "teleport_peer=11111111111111111111111111111111"}
    other_hdr = {"Cookie": "teleport_peer=22222222222222222222222222222222"}
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            init_r = await client.post(
                "/api/upload/init?token=sec_tok",
                content=json.dumps({"name": "secret.bin", "size": 100}).encode(),
                headers={"Content-Type": "application/json", **owner_hdr},
            )
            assert init_r.status_code == 200
            uid = init_r.json()["upload_id"]
            assert list(upload_dir.glob(".part_*"))

            # Peer khác bị chặn 403 trên mọi endpoint
            assert (
                await client.get(f"/api/upload/status?id={uid}&token=sec_tok", headers=other_hdr)
            ).status_code == 403
            assert (
                await client.post(
                    f"/api/upload/chunk?id={uid}&offset=0&token=sec_tok",
                    content=b"1234",
                    headers={"Content-Type": "application/octet-stream", **other_hdr},
                )
            ).status_code == 403
            assert (
                await client.post(f"/api/upload/finish?id={uid}&token=sec_tok", headers=other_hdr)
            ).status_code == 403
            assert (
                await client.post(f"/api/upload/cancel?id={uid}&token=sec_tok", headers=other_hdr)
            ).status_code == 403

            # Chủ phiên hủy -> xóa ngay .part và status trả 404
            can = await client.post(f"/api/upload/cancel?id={uid}&token=sec_tok", headers=owner_hdr)
            assert can.status_code == 200
            assert not list(upload_dir.glob(".part_*"))
            assert (
                await client.get(f"/api/upload/status?id={uid}&token=sec_tok", headers=owner_hdr)
            ).status_code == 404
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_etag_304_if_range_and_selective_zip(temp_dirs: tuple[Path, Path]) -> None:
    """Kiểm tra ETag/304 cho static assets, If-Range cho download resume và tải ZIP chọn lọc theo ?ids=."""
    import io as _io
    import zipfile as _zipfile

    upload_dir, share_dir = temp_dirs
    f1 = share_dir / "alpha.txt"
    f2 = share_dir / "beta.txt"
    f1.write_bytes(b"0123456789ABCDEF")
    f2.write_bytes(b"BETA_CONTENT")

    server = WebGuestHttpServer(token="perf_tok", upload_dir=upload_dir)
    id1 = server.add_shared_file(f1)
    server.add_shared_file(f2)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            # 1. ETag / 304 cho /hub.js và /logo.svg
            r_js = await client.get("/hub.js?token=perf_tok")
            assert r_js.status_code == 200
            etag_js = {k.lower(): v for k, v in r_js.headers.items()}.get("etag", "")
            assert etag_js
            r_js_304 = await client.get("/hub.js?token=perf_tok", headers={"If-None-Match": etag_js})
            assert r_js_304.status_code == 304
            assert r_js_304.content == b""

            r_logo = await client.get("/logo.svg")
            etag_logo = {k.lower(): v for k, v in r_logo.headers.items()}.get("etag", "")
            assert etag_logo
            assert (await client.get("/logo.svg", headers={"If-None-Match": etag_logo})).status_code == 304

            # 2. Download ETag + If-Range
            r_dl = await client.get(f"/api/download/{id1}?token=perf_tok")
            assert r_dl.status_code == 200
            etag_dl = {k.lower(): v for k, v in r_dl.headers.items()}.get("etag", "")
            assert etag_dl
            r_part = await client.get(
                f"/api/download/{id1}?token=perf_tok",
                headers={"Range": "bytes=4-9", "If-Range": etag_dl},
            )
            assert r_part.status_code == 206
            assert r_part.content == b"456789"
            r_stale = await client.get(
                f"/api/download/{id1}?token=perf_tok",
                headers={"Range": "bytes=4-9", "If-Range": '"stale-etag"'},
            )
            assert r_stale.status_code == 200
            assert r_stale.content == b"0123456789ABCDEF"

            # 3. Selective ZIP ?ids=
            r_zip = await client.get(f"/api/download-zip?ids={id1}&token=perf_tok")
            assert r_zip.status_code == 200
            with _zipfile.ZipFile(_io.BytesIO(r_zip.content), "r") as zf:
                assert zf.namelist() == ["alpha.txt"]
                assert zf.read("alpha.txt") == b"0123456789ABCDEF"
    finally:
        await server.stop()


def test_web_guest_assets_have_keep_awake_and_background_hooks() -> None:
    """Đảm bảo HTML/JS đóng gói đầy đủ cơ chế giữ sáng màn hình, chạy nền, upload nối tiếp và UX mới."""
    from teleport.net.web_guest_assets import WEB_GUEST_HTML
    from teleport.net.web_hub_assets import WEB_HUB_JS

    combined = WEB_GUEST_HTML + "\n" + WEB_HUB_JS
    for needle in (
        "KeepAwake",
        "navigator.wakeLock",
        "captureStream",
        "mediaSession",
        "visibilitychange",
        "beforeunload",
        "/api/upload/init",
        "/api/upload/chunk",
        "/api/upload/status",
        "/api/upload/finish",
        "keepAwakeBtn",
        "bgModeBtn",
        "hubGlobalTransferBar",
        "hub-search-inp",
        "/api/download-zip?ids=",
        "onUploadProgressTick",
        "getActiveRelayCount",
        "reconnectEvents",
        "scopeDropOnly",
    ):
        assert needle in combined, f"Thiếu {needle} trong tài nguyên Web Guest"


@pytest.mark.asyncio
async def test_web_guest_drop_only_session_isolates_peers_and_splits_dirs(tmp_path: Path) -> None:
    """Chế độ Phòng thu tệp (DROP_ONLY): ẩn danh sách tệp/khách khác, chặn tải & relay, tách thư mục con."""
    upload_dir = tmp_path / "drop_session"
    shared = tmp_path / "secret.txt"
    shared.write_text("host-only", encoding="utf-8")

    server = WebGuestHttpServer(
        token="drop_tok",
        upload_dir=upload_dir,
        scope=GuestScope.DROP_ONLY,
    )
    fid = server.add_shared_file(shared)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with (
            SimpleHttpClient(
                base_url=f"http://127.0.0.1:{port}",
                cookies={"teleport_token": "drop_tok", "teleport_peer": "aaaaaaaaaaaaaaaa"},
            ) as client_a,
            SimpleHttpClient(
                base_url=f"http://127.0.0.1:{port}",
                cookies={"teleport_token": "drop_tok", "teleport_peer": "bbbbbbbbbbbbbbbb"},
            ) as client_b,
        ):
            assert (await client_a.get("/?token=drop_tok")).status_code == 200
            assert (await client_b.get("/?token=drop_tok")).status_code == 200

            # Đổi tên hiển thị qua /api/peers/register vẫn được phép
            json_hdr = {"Content-Type": "application/json"}
            reg_a = await client_a.post(
                "/api/peers/register?token=drop_tok",
                content=json.dumps({"name": "An"}).encode("utf-8"),
                headers=json_hdr,
            )
            reg_b = await client_b.post(
                "/api/peers/register?token=drop_tok",
                content=json.dumps({"name": "Bình"}).encode("utf-8"),
                headers=json_hdr,
            )
            assert reg_a.status_code == 200 and reg_b.status_code == 200

            # /api/info không lộ danh sách tệp chia sẻ hay các khách khác
            info_a = (await client_a.get("/api/info?token=drop_tok")).json()
            assert info_a["scope"] == "drop_only"
            assert info_a["files"] == []
            assert info_a["peers"] == []

            # Chặn tải tệp, tải ZIP và mọi hành động P2P/relay
            assert (await client_a.get(f"/api/download/{fid}?token=drop_tok")).status_code == 403
            assert (await client_a.get("/api/download-zip?token=drop_tok")).status_code == 403
            assert (
                await client_a.post(
                    "/api/peers/pair-request?token=drop_tok",
                    content=json.dumps({"target_id": reg_b.json()["peer_id"]}).encode("utf-8"),
                    headers=json_hdr,
                )
            ).status_code == 403
            assert (
                await client_a.post(
                    "/api/relay/offer?token=drop_tok",
                    content=json.dumps(
                        {"target_id": reg_b.json()["peer_id"], "filename": "x.bin", "size": 1}
                    ).encode("utf-8"),
                    headers=json_hdr,
                )
            ).status_code == 403

            # Mỗi khách nộp tệp được tự động tách vào thư mục con theo tên khách
            up_a = await client_a.post(
                "/api/upload?token=drop_tok&name=bai_nop.txt",
                content=b"nop tu An",
            )
            up_b = await client_b.post(
                "/api/upload?token=drop_tok&name=bai_nop.txt",
                content=b"nop tu Binh",
            )
            assert up_a.status_code == 200 and up_b.status_code == 200
            assert (upload_dir / "An" / "bai_nop.txt").read_bytes() == b"nop tu An"
            assert (upload_dir / "Bình" / "bai_nop.txt").read_bytes() == b"nop tu Binh"
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_security_headers_extend_guard_and_download_callbacks(
    temp_dirs: tuple[Path, Path],
) -> None:
    """Kiểm tra cookie HttpOnly, security headers, extend guard, session_id/hub_enabled và callback tải."""
    upload_dir, share_dir = temp_dirs
    sample = share_dir / "demo.bin"
    sample.write_bytes(b"Z" * 16384)
    dl_events: list[tuple[str, int]] = []
    ext_events: list[float | None] = []

    server = WebGuestHttpServer(
        token="sec_tok",
        pin="654321",
        upload_dir=upload_dir,
        inactivity_timeout=600.0,
        on_download_start=lambda fid, _n, _p, tot: dl_events.append(("start", tot)),
        on_download_complete=lambda fid, _n, _p, sent: dl_events.append(("done", sent)),
        on_session_extended=ext_events.append,
    )
    fid = server.add_shared_file(sample)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        async with SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client:
            page = await client.get("/", params={"token": "sec_tok"})
            assert page.status_code == 200
            hdrs = {k.lower(): v for k, v in page.headers.items()}
            assert "httponly" in hdrs.get("set-cookie", "").lower()
            assert hdrs.get("x-content-type-options") == "nosniff"
            assert hdrs.get("x-frame-options") == "DENY"
            assert hdrs.get("referrer-policy") == "no-referrer"
            assert "no-store" in hdrs.get("cache-control", "")

            info = await client.get("/api/info", params={"token": "sec_tok"})
            data = info.json()
            assert isinstance(data["session_id"], str) and len(data["session_id"]) == 16
            assert data["hub_enabled"] is True

            # Còn > 5 phút không cho khách gia hạn sớm
            early_ext = await client.post("/api/session/extend?token=sec_tok", content=b"{}")
            assert early_ext.status_code == 400

            # Khi còn <= 5 phút thì cho gia hạn 1 lần, lần 2 liên tiếp bị 429
            server.inactivity_timeout = 200.0
            ok_ext = await client.post("/api/session/extend?token=sec_tok", content=b"{}")
            assert ok_ext.status_code == 200
            assert len(ext_events) == 1
            server.inactivity_timeout = 200.0
            rate_ext = await client.post("/api/session/extend?token=sec_tok", content=b"{}")
            assert rate_ext.status_code == 429

            # Tải về kích hoạt callback download
            dl = await client.get(f"/api/download/{fid}", params={"token": "sec_tok"})
            assert dl.status_code == 200 and len(dl.content) == 16384
            assert ("start", 16384) in dl_events and ("done", 16384) in dl_events
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_delete_text_and_upload_history_isolation(
    temp_dirs: tuple[Path, Path],
) -> None:
    """DELETE /api/text/<id> và lịch sử uploads trong /api/info cô lập chặt theo peer_id."""
    upload_dir, _share_dir = temp_dirs
    server = WebGuestHttpServer(token="hist_tok", upload_dir=upload_dir)
    port = await server.start(host="127.0.0.1", port=0)
    try:
        hdr_a = {"Cookie": "teleport_peer=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
        hdr_b = {"Cookie": "teleport_peer=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}
        async with (
            SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client_a,
            SimpleHttpClient(base_url=f"http://127.0.0.1:{port}") as client_b,
        ):
            # Client A gửi tin nhắn và tải tệp kèm batch_id
            post_txt = await client_a.post(
                "/api/text?token=hist_tok",
                content=json.dumps({"text": "Tin nhắn riêng của A"}).encode("utf-8"),
                headers={**hdr_a, "Content-Type": "application/json"},
            )
            assert post_txt.status_code == 200
            txt_item = post_txt.json()["item"]
            assert isinstance(txt_item["created_at"], float)

            up_a = await client_a.post(
                "/api/upload?token=hist_tok&name=bao_cao.pdf&batch_id=b1",
                content=b"%PDF-1.4 demo",
                headers=hdr_a,
            )
            assert up_a.status_code == 200
            up_data = up_a.json()
            assert up_data["ok"] is True and up_data["batch_id"] == "b1" and up_data["upload_id"]

            # /api/info của A thấy upload của A; của B không thấy upload hay tin của A
            info_a = (await client_a.get("/api/info", params={"token": "hist_tok"}, headers=hdr_a)).json()
            info_b = (await client_b.get("/api/info", params={"token": "hist_tok"}, headers=hdr_b)).json()
            assert len(info_a["uploads"]) == 1
            assert info_a["uploads"][0]["name"] == "bao_cao.pdf"
            assert info_a["uploads"][0]["batch_id"] == "b1"
            assert info_b["uploads"] == []

            # Client B không được phép xóa tin nhắn của Client A
            del_forbidden = await client_b.delete(
                f"/api/text/{txt_item['id']}", params={"token": "hist_tok"}, headers=hdr_b
            )
            assert del_forbidden.status_code == 403

            # Client A xóa tin nhắn của chính mình thành công; xóa lại trả 404
            del_ok = await client_a.delete(
                f"/api/text/{txt_item['id']}", params={"token": "hist_tok"}, headers=hdr_a
            )
            assert del_ok.status_code == 200 and del_ok.json()["ok"] is True
            del_again = await client_a.delete(
                f"/api/text/{txt_item['id']}", params={"token": "hist_tok"}, headers=hdr_a
            )
            assert del_again.status_code == 404

            info_a_after = (
                await client_a.get("/api/info", params={"token": "hist_tok"}, headers=hdr_a)
            ).json()
            assert all(m["id"] != txt_item["id"] for m in info_a_after["texts"])
    finally:
        await server.stop()


def test_web_chat_desktop_sync_ui_hooks() -> None:
    """Đảm bảo ngân sách dung lượng HTML và các thành phần giao diện luồng chat chuẩn Desktop."""
    from teleport.net.web_hub_assets import WEB_HUB_CSS, WEB_HUB_JS

    assert len(WEB_GUEST_HTML.encode("utf-8")) < 50 * 1024
    assert len(WEB_GUEST_PIN_HTML.encode("utf-8")) < 10 * 1024
    for marker in ("hdrSearchBtn", "hdrMediaBtn"):
        assert marker in WEB_GUEST_HTML
    for css_cls in (".hub-search-bar", ".hub-scroll-fab", ".hub-shared-modal", ".hub-plus-menu"):
        assert css_cls in WEB_HUB_CSS
    for js_hook in ("buildUnifiedComposer", "openSharedMediaModal", "buildSearchBar", "syncScrollFab"):
        assert js_hook in WEB_HUB_JS
