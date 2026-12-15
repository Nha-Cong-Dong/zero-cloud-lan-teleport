"""Kiểm thử tối ưu hiệu năng Web Guest HTTP: Keep-Alive, đọc/ghi ngoài loop và throttle tiến độ (Pha 3)."""

from __future__ import annotations

import asyncio
import http.client
import urllib.parse
from pathlib import Path

import pytest

from teleport.net.web_guest import WebGuestHttpServer


@pytest.mark.asyncio
async def test_web_guest_http_keep_alive_multiple_uploads_and_downloads(tmp_path: Path) -> None:
    """Một kết nối TCP HTTP/1.1 duy nhất phục vụ liên tiếp nhiều upload và download."""
    upload_dir = tmp_path / "up"
    shared_dir = tmp_path / "sh"
    upload_dir.mkdir()
    shared_dir.mkdir()
    shared_file = shared_dir / "sample.bin"
    shared_payload = b"W" * (512 * 1024 + 17)
    shared_file.write_bytes(shared_payload)

    progress_calls: list[tuple[int, int]] = []

    def on_progress(_name: str, got: int, total: int) -> None:
        progress_calls.append((got, total))

    server = WebGuestHttpServer(
        token="ka_token",
        upload_dir=upload_dir,
        on_upload_progress=on_progress,
    )
    fid = server.add_shared_file(shared_file)
    port = await server.start(host="127.0.0.1", port=0)
    try:

        def run_keep_alive_session() -> tuple[list[str], list[bytes]]:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
            conns: list[str] = []
            bodies: list[bytes] = []
            try:
                # 3 lần tải lên liên tiếp trên đúng 1 kết nối TCP
                for i in range(3):
                    data = bytes([65 + i]) * (300 * 1024)
                    conn.request(
                        "POST",
                        f"/api/upload?token=ka_token&name={urllib.parse.quote(f'up{i}.bin')}",
                        body=data,
                        headers={"Content-Length": str(len(data))},
                    )
                    resp = conn.getresponse()
                    assert resp.status == 200
                    conns.append(resp.getheader("Connection", "").lower())
                    resp.read()

                # 2 lần tải xuống liên tiếp trên cùng kết nối đó
                for _ in range(2):
                    conn.request("GET", f"/api/download/{fid}?token=ka_token")
                    resp = conn.getresponse()
                    assert resp.status == 200
                    conns.append(resp.getheader("Connection", "").lower())
                    bodies.append(resp.read())
            finally:
                conn.close()
            return conns, bodies

        conn_headers, bodies = await asyncio.to_thread(run_keep_alive_session)
        assert all(h == "keep-alive" for h in conn_headers)
        assert bodies == [shared_payload, shared_payload]
        for i in range(3):
            assert (upload_dir / f"up{i}.bin").read_bytes() == bytes([65 + i]) * (300 * 1024)
        # Progress được tiết lưu, không bắn dày đặc nhưng vẫn báo đủ mốc cuối
        assert len(progress_calls) >= 3
        assert progress_calls[-1] == (300 * 1024, 300 * 1024)
    finally:
        await server.stop()


@pytest.mark.asyncio
async def test_web_guest_http_keep_alive_info_and_tree(tmp_path: Path) -> None:
    """`/api/info`, `/api/texts`, `/theme.css` và `/api/shared/<id>/tree` dùng lại cùng kết nối Keep-Alive."""
    upload_dir = tmp_path / "up"
    shared_dir = tmp_path / "folder"
    upload_dir.mkdir()
    shared_dir.mkdir()
    (shared_dir / "note.txt").write_text("hello", encoding="utf-8")

    server = WebGuestHttpServer(token="ka_info_token", upload_dir=upload_dir)
    fid = server.add_shared_file(shared_dir)
    port = await server.start(host="127.0.0.1", port=0)
    try:

        def run_checks() -> list[str]:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
            headers: list[str] = []
            try:
                for path in (
                    "/api/info?token=ka_info_token",
                    "/api/texts?token=ka_info_token",
                    f"/api/shared/{fid}/tree?token=ka_info_token",
                    "/theme.css?token=ka_info_token",
                    "/api/info?token=ka_info_token",
                ):
                    conn.request("GET", path)
                    resp = conn.getresponse()
                    assert resp.status == 200
                    headers.append(resp.getheader("Connection", "").lower())
                    resp.read()
            finally:
                conn.close()
            return headers

        conn_headers = await asyncio.to_thread(run_checks)
        assert conn_headers == ["keep-alive"] * 5
    finally:
        await server.stop()
