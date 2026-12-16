r"""Bộ đo hiệu năng truyền file qua Wi-Fi mô phỏng cho ZCL Teleport (Pha 6).

Mô phỏng các đặc trưng thực tế của Wi-Fi trên một máy (độ trễ RTT, rung trễ jitter,
cửa sổ đệm TCP hữu hạn, đứt câm khi roaming) để so sánh trực tiếp:
- Chế độ cũ (legacy `protocol = 1`, tắt `stream-v1`/`multi-stream-v1`)
- Chế độ nâng cấp (`stream-v1` + `multi-stream-v1` + keepalive chủ động + Web Guest HTTP/1.1 Keep-Alive)

Ví dụ:
    .\.venv\Scripts\python.exe tools/bench_wifi.py
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import http.client
import os
import random
import socket
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

from teleport.app.node import Node  # noqa: E402
from teleport.app.transfers import FileDone, TransferFinished, TransferResult, TransferUpdate  # noqa: E402
from teleport.core.messages import CAP_MULTI_STREAM_V1, CAP_STREAM_V1, Hello  # noqa: E402
from teleport.net.web_guest import WebGuestHttpServer  # noqa: E402
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem  # noqa: E402
from teleport.trust.store import TrustStore  # noqa: E402

MIB = 1024 * 1024


def _rss_mb() -> float:
    """Đọc Working Set / RSS tiến trình hiện tại theo MB (không cần phụ thuộc ngoài)."""
    if sys.platform == "win32":
        import ctypes
        import ctypes.wintypes as wt

        class _Pmc(ctypes.Structure):
            _fields_ = [
                ("cb", wt.DWORD),
                ("PageFaultCount", wt.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = _Pmc()
        pmc.cb = ctypes.sizeof(pmc)
        proc = ctypes.windll.kernel32.GetCurrentProcess()
        if ctypes.windll.psapi.GetProcessMemoryInfo(proc, ctypes.byref(pmc), pmc.cb):
            return pmc.WorkingSetSize / MIB
        return 0.0
    import resource

    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return usage / MIB if sys.platform == "darwin" else usage / 1024.0


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(MIB):
            h.update(chunk)
    return h.hexdigest()


def _setup_trust(home_a: Path, name_a: str, home_b: Path, name_b: str) -> tuple[str, str]:
    home_a.mkdir(parents=True, exist_ok=True)
    home_b.mkdir(parents=True, exist_ok=True)
    id_a = load_or_create_identity(home_a)
    id_b = load_or_create_identity(home_b)
    TrustStore.load(home_a).add(peer_cert_from_pem(id_b.cert_pem()), name_b)
    TrustStore.load(home_b).add(peer_cert_from_pem(id_a.cert_pem()), name_a)
    return id_a.device_id, id_b.device_id


@dataclass(frozen=True, slots=True)
class WifiProfile:
    name: str
    one_way_ms: float
    jitter_ms: float
    per_conn_mb_s: float  # giới hạn mỗi luồng TCP (mô phỏng BDP/cwnd Wi-Fi thực tế)
    total_mb_s: float  # tổng trần kênh Wi-Fi dùng chung
    sock_buf: int


WIFI5 = WifiProfile(
    "W1-WiFi5", one_way_ms=5.0, jitter_ms=2.0, per_conn_mb_s=28.0, total_mb_s=85.0, sock_buf=65536
)
WIFI6 = WifiProfile(
    "W2-WiFi6", one_way_ms=2.5, jitter_ms=1.0, per_conn_mb_s=55.0, total_mb_s=150.0, sock_buf=131072
)
LAN_1G = WifiProfile(
    "G1-DirectLoopback", one_way_ms=0.0, jitter_ms=0.0, per_conn_mb_s=0.0, total_mb_s=0.0, sock_buf=0
)


class WifiSimProxy:
    """Proxy TCP mô phỏng độ trễ RTT, jitter, giới hạn cửa sổ mỗi luồng và đứt câm Wi-Fi."""

    def __init__(self, target_port: int, profile: WifiProfile, *, seed: int = 2026) -> None:
        self.target_port = target_port
        self.profile = profile
        self._rng = random.Random(seed)
        self.port = 0
        self.connections_opened = 0
        self.c2s_bytes = 0
        self.s2c_bytes = 0
        self.blackhole = False
        self._server: asyncio.Server | None = None
        self._writers: set[asyncio.StreamWriter] = set()
        self._tasks: set[asyncio.Task[None]] = set()
        self._total_next_slot = 0.0

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = int(self._server.sockets[0].getsockname()[1])

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
        for w in list(self._writers):
            w.close()
        for t in list(self._tasks):
            t.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._server is not None:
            await self._server.wait_closed()

    def _tune(self, writer: asyncio.StreamWriter) -> None:
        sock = writer.get_extra_info("socket")
        if sock is None:
            return
        with contextlib.suppress(OSError):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        if self.profile.sock_buf > 0:
            with contextlib.suppress(OSError):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, self.profile.sock_buf)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, self.profile.sock_buf)

    async def _handle(self, c_reader: asyncio.StreamReader, c_writer: asyncio.StreamWriter) -> None:
        self.connections_opened += 1
        if self.blackhole:
            c_writer.close()
            return
        try:
            s_reader, s_writer = await asyncio.open_connection("127.0.0.1", self.target_port)
        except OSError:
            c_writer.close()
            return
        self._tune(c_writer)
        self._tune(s_writer)
        self._writers.add(c_writer)
        self._writers.add(s_writer)
        t1 = asyncio.create_task(self._pipe(c_reader, s_writer, c2s=True))
        t2 = asyncio.create_task(self._pipe(s_reader, c_writer, c2s=False))
        self._tasks.update((t1, t2))
        try:
            await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in (t1, t2):
                t.cancel()
                self._tasks.discard(t)
            await asyncio.gather(t1, t2, return_exceptions=True)
            for w in (c_writer, s_writer):
                self._writers.discard(w)
                w.close()

    async def _pipe(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, *, c2s: bool) -> None:
        loop = asyncio.get_running_loop()
        per_conn_bps = self.profile.per_conn_mb_s * MIB
        total_bps = self.profile.total_mb_s * MIB
        conn_next_slot = loop.time()
        first_chunk = True
        try:
            while True:
                chunk = await reader.read(65536)
                if not chunk:
                    break
                if self.blackhole:
                    # Đứt câm: không đóng socket, chỉ nuốt gói như Wi-Fi roaming mất sóng
                    while self.blackhole:
                        await asyncio.sleep(0.05)
                    break
                n = len(chunk)
                if c2s:
                    self.c2s_bytes += n
                else:
                    self.s2c_bytes += n
                now = loop.time()
                # Mô phỏng độ trễ truyền dẫn + rung trễ khi mở kết nối hoặc khi kênh rảnh
                if self.profile.one_way_ms > 0 and (first_chunk or now > conn_next_slot + 0.02):
                    first_chunk = False
                    jitter = self._rng.uniform(-self.profile.jitter_ms, self.profile.jitter_ms)
                    delay_s = max(0.0005, (self.profile.one_way_ms + jitter) / 1000.0)
                    await asyncio.sleep(delay_s)
                    now = loop.time()
                if per_conn_bps > 0:
                    conn_next_slot = max(conn_next_slot, now) + n / per_conn_bps
                    wait_c = conn_next_slot - now
                    if wait_c > 0.001:
                        await asyncio.sleep(wait_c)
                if total_bps > 0:
                    now2 = loop.time()
                    self._total_next_slot = max(self._total_next_slot, now2) + n / total_bps
                    wait_t = self._total_next_slot - now2
                    if wait_t > 0.001:
                        await asyncio.sleep(wait_t)
                writer.write(chunk)
                await writer.drain()
        except (OSError, asyncio.CancelledError):
            pass


async def _run_node_transfer(
    files: list[Path],
    profile: WifiProfile,
    *,
    legacy: bool,
    tmp_root: Path,
) -> tuple[float, float, int, float]:
    """Chạy lượt truyền thật qua `WifiSimProxy`; trả `(giây, MB/s, số kết nối TCP, tăng RSS MB)`."""
    home_a = tmp_root / "a"
    home_b = tmp_root / "b"
    recv_dir = tmp_root / "recv"
    recv_dir.mkdir(parents=True, exist_ok=True)
    id_a, id_b = _setup_trust(home_a, "Receiver", home_b, "Sender")

    done_a = asyncio.Event()
    done_b = asyncio.Event()
    res_a: list[TransferFinished] = []
    res_b: list[TransferFinished] = []
    done_paths: dict[int, Path] = {}

    def on_a(u: TransferUpdate) -> None:
        if isinstance(u, FileDone) and u.path is not None:
            done_paths[u.file_index] = u.path
        elif isinstance(u, TransferFinished):
            res_a.append(u)
            done_a.set()

    def on_b(u: TransferUpdate) -> None:
        if isinstance(u, TransferFinished):
            res_b.append(u)
            done_b.set()

    node_a = Node(
        home_a,
        name="Receiver",
        host="127.0.0.1",
        port=0,
        mdns=None,
        auto_connect=False,
        receive_dir=recv_dir,
        auto_accept=True,
        on_transfer_event=on_a,
    )
    node_b = Node(
        home_b,
        name="Sender",
        host="127.0.0.1",
        port=0,
        mdns=None,
        auto_connect=False,
        receive_dir=None,
        on_transfer_event=on_b,
    )
    await node_a.start()
    await node_b.start()
    if legacy:
        for n in (node_a, node_b):
            assert n._hello is not None
            caps = tuple(c for c in n._hello.capabilities if c not in (CAP_STREAM_V1, CAP_MULTI_STREAM_V1))
            n._hello = Hello(
                n._hello.protocol, n._hello.device_id, n._hello.name, n._hello.app_version, n._hello.os, caps
            )
            if n._listener is not None:
                n._listener.set_hello(n._hello)
            if n._transfers is not None:
                n._transfers._hello = n._hello

    if profile.one_way_ms <= 0 and profile.per_conn_mb_s <= 0 and profile.total_mb_s <= 0:
        target_port = node_a.port
        proxy: WifiSimProxy | None = None
    else:
        proxy = WifiSimProxy(node_a.port, profile)
        await proxy.start()
        target_port = proxy.port
    try:
        node_b.connect_hint(id_a, ["127.0.0.1"], target_port)
        for _ in range(100):
            if id_a in node_b.connected_devices() and id_b in node_a.connected_devices():
                break
            await asyncio.sleep(0.05)
        assert id_a in node_b.connected_devices(), "không kết nối được qua proxy"

        rss_before = _rss_mb()
        peak_rss = rss_before
        t0 = time.perf_counter()
        await node_b.transfers.send(id_a, files)
        while not (done_a.is_set() and done_b.is_set()):
            peak_rss = max(peak_rss, _rss_mb())
            await asyncio.sleep(0.05)
        elapsed = time.perf_counter() - t0
        assert res_a and res_a[-1].result is TransferResult.DONE, res_a
        assert res_b and res_b[-1].result is TransferResult.DONE, res_b

        total_bytes = sum(f.stat().st_size for f in files)
        # Kiểm tra toàn vẹn SHA-256 mẫu đầu & cuối
        for idx in {0, len(files) - 1}:
            got = done_paths.get(idx)
            assert got is not None and got.is_file() and _sha256_file(got) == _sha256_file(files[idx])
        mb_s = (total_bytes / MIB) / max(elapsed, 1e-6)
        conns_count = proxy.connections_opened if proxy is not None else 0
        return elapsed, mb_s, conns_count, max(0.0, peak_rss - rss_before)
    finally:
        if proxy is not None:
            await proxy.close()
        await node_b.close()
        await node_a.close()


async def _bench_web_guest(tmp_root: Path, size_mb: int) -> tuple[float, float, int]:
    """Đo tải xuống + tải lên Web Guest HTTP và tái sử dụng Keep-Alive cho 50 request nhỏ."""
    src_dir = tmp_root / "wg_src"
    up_dir = tmp_root / "wg_up"
    src_dir.mkdir(parents=True, exist_ok=True)
    up_dir.mkdir(parents=True, exist_ok=True)
    payload = os.urandom(size_mb * MIB)
    src_file = src_dir / "guest_big.bin"
    src_file.write_bytes(payload)
    expected_sha = hashlib.sha256(payload).hexdigest()

    srv = WebGuestHttpServer(
        token="bench_tok",
        upload_dir=up_dir,
    )
    fid = srv.add_shared_file(src_file)
    port = await srv.start(host="127.0.0.1", port=0)
    try:
        # 1. Kiểm tra Keep-Alive cho 50 lượt (tải tài nguyên + tải lên tệp nhỏ) trên 1 kết nối TCP
        def _run_http() -> tuple[float, float, int]:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            headers = {"Connection": "keep-alive"}
            conn.request("GET", "/theme.css", headers=headers)
            r0 = conn.getresponse()
            r0.read()
            assert r0.status == 200
            sock_id_0 = id(conn.sock)
            reused = 0
            tiny = b"Z" * (16 * 1024)
            for i in range(50):
                conn.request(
                    "POST",
                    f"/api/upload?token=bench_tok&name=small_{i:02d}.bin",
                    body=tiny,
                    headers={"Connection": "keep-alive", "Content-Length": str(len(tiny))},
                )
                resp = conn.getresponse()
                resp.read()
                assert resp.status == 200
                if id(conn.sock) == sock_id_0:
                    reused += 1

            # 2. Tải xuống tệp lớn qua /api/download/<fid>
            t0 = time.perf_counter()
            conn.request("GET", f"/api/download/{fid}?token=bench_tok", headers=headers)
            resp = conn.getresponse()
            h = hashlib.sha256()
            while chunk := resp.read(256 * 1024):
                h.update(chunk)
            dl_s = time.perf_counter() - t0
            assert resp.status == 200 and h.hexdigest() == expected_sha, "Web Guest download SHA-256 lệch"

            # 3. Tải lên tệp lớn qua /api/upload
            t1 = time.perf_counter()
            up_headers = {
                "Connection": "keep-alive",
                "Content-Length": str(len(payload)),
            }
            conn.request(
                "POST", "/api/upload?token=bench_tok&name=uploaded.bin", body=payload, headers=up_headers
            )
            resp2 = conn.getresponse()
            resp2.read()
            ul_s = time.perf_counter() - t1
            assert resp2.status == 200
            conn.close()
            return size_mb / dl_s, size_mb / ul_s, reused

        return await asyncio.to_thread(_run_http)
    finally:
        await srv.stop()


async def _bench_delta(tmp_root: Path, size_mb: int, diff_mb: int) -> tuple[float, float, float]:
    """Đo Smart Delta khi sửa `diff_mb` ở ĐẦU tệp `size_mb` (kiểm tra sparse bỏ qua zero-fill)."""
    home_a = tmp_root / "a"
    home_b = tmp_root / "b"
    recv_dir = tmp_root / "recv"
    recv_dir.mkdir(parents=True, exist_ok=True)
    id_a, id_b = _setup_trust(home_a, "Receiver", home_b, "Sender")

    src_v1 = tmp_root / "archive.bin"
    raw = bytearray(os.urandom(size_mb * MIB))
    src_v1.write_bytes(raw)

    done_a = asyncio.Event()
    done_b = asyncio.Event()
    res_a: list[TransferFinished] = []
    res_b: list[TransferFinished] = []
    done_paths: dict[int, Path] = {}

    def on_a(u: TransferUpdate) -> None:
        if isinstance(u, FileDone) and u.path is not None:
            done_paths[u.file_index] = u.path
        elif isinstance(u, TransferFinished):
            res_a.append(u)
            done_a.set()

    def on_b(u: TransferUpdate) -> None:
        if isinstance(u, TransferFinished):
            res_b.append(u)
            done_b.set()

    node_a = Node(
        home_a,
        name="Receiver",
        host="127.0.0.1",
        port=0,
        mdns=None,
        auto_connect=False,
        receive_dir=recv_dir,
        auto_accept=True,
        on_transfer_event=on_a,
    )
    node_b = Node(
        home_b,
        name="Sender",
        host="127.0.0.1",
        port=0,
        mdns=None,
        auto_connect=False,
        receive_dir=None,
        on_transfer_event=on_b,
    )
    await node_a.start()
    await node_b.start()
    proxy = WifiSimProxy(node_a.port, WIFI5)
    await proxy.start()
    try:
        node_b.connect_hint(id_a, ["127.0.0.1"], proxy.port)
        for _ in range(100):
            if id_a in node_b.connected_devices() and id_b in node_a.connected_devices():
                break
            await asyncio.sleep(0.05)
        # Lượt 1: gieo bản nền trên máy nhận (ghi vào delta_index)
        t0 = time.perf_counter()
        await node_b.transfers.send(id_a, [src_v1])
        await asyncio.gather(done_a.wait(), done_b.wait())
        t_full = time.perf_counter() - t0
        assert res_a[-1].result is TransferResult.DONE and res_b[-1].result is TransferResult.DONE

        # Lượt 2: sửa `diff_mb` ở ĐẦU tệp rồi gửi lại để kích hoạt Smart Delta + sparse
        raw[: diff_mb * MIB] = os.urandom(diff_mb * MIB)
        src_v1.write_bytes(raw)
        done_a.clear()
        done_b.clear()
        done_paths.clear()
        t1 = time.perf_counter()
        await node_b.transfers.send(id_a, [src_v1])
        await asyncio.gather(done_a.wait(), done_b.wait())
        t_delta = time.perf_counter() - t1
        assert res_a[-1].result is TransferResult.DONE and res_b[-1].result is TransferResult.DONE
        got = done_paths.get(0)
        assert got is not None and got.is_file() and _sha256_file(got) == _sha256_file(src_v1)
        eff_mbs = size_mb / max(t_delta, 1e-6)
        return t_full, t_delta, eff_mbs
    finally:
        await proxy.close()
        await node_b.close()
        await node_a.close()


async def main_async(quick: bool, extended: bool = False) -> None:
    large_mb = 32 if quick else 64
    small_count = 80 if quick else 200
    wg_mb = 16 if quick else 32
    print(
        f"=== ZCL Teleport Wi-Fi Benchmark "
        f"(large={large_mb} MiB, small={small_count}x20 KiB, wg={wg_mb} MiB) ==="
    )
    with tempfile.TemporaryDirectory(prefix="zcl-wifi-bench-") as td:
        root = Path(td)
        big_file = root / f"big_{large_mb}m.bin"
        big_file.write_bytes(os.urandom(large_mb * MIB))

        small_dir = root / "small_src"
        small_dir.mkdir()
        small_files: list[Path] = []
        for i in range(small_count):
            p = small_dir / f"item_{i:04d}.bin"
            p.write_bytes(os.urandom(20 * 1024))
            small_files.append(p)

        # L1: Tệp lớn qua W1-WiFi5 (Legacy vs Upgraded)
        t_leg, mb_leg, conns_leg, rss_leg = await _run_node_transfer(
            [big_file], WIFI5, legacy=True, tmp_root=root / "l1_leg"
        )
        t_upg, mb_upg, conns_upg, rss_upg = await _run_node_transfer(
            [big_file], WIFI5, legacy=False, tmp_root=root / "l1_upg"
        )
        gain_l1 = mb_upg / max(mb_leg, 1e-6)
        print(
            f"[L1 {WIFI5.name} {large_mb} MiB]\n"
            f"  Legacy  : {mb_leg:6.1f} MB/s ({t_leg:5.2f}s, {conns_leg} TCP conns, +RSS {rss_leg:4.1f} MB)\n"
            f"  Upgraded: {mb_upg:6.1f} MB/s ({t_upg:5.2f}s, {conns_upg} TCP conns, "
            f"+RSS {rss_upg:4.1f} MB) -> {gain_l1:.2f}x"
        )

        # S1: Thư mục nhiều file nhỏ qua W1-WiFi5 (Legacy vs Upgraded)
        ts_leg, _mbs_leg, cs_leg, _ = await _run_node_transfer(
            small_files, WIFI5, legacy=True, tmp_root=root / "s1_leg"
        )
        ts_upg, _mbs_upg, cs_upg, _ = await _run_node_transfer(
            small_files, WIFI5, legacy=False, tmp_root=root / "s1_upg"
        )
        gain_s1 = ts_leg / max(ts_upg, 1e-6)
        print(
            f"[S1 {WIFI5.name} {small_count}x20 KiB]\n"
            f"  Legacy  : {ts_leg:5.2f}s ({small_count / ts_leg:6.1f} file/s, {cs_leg} TCP conns)\n"
            f"  Upgraded: {ts_upg:5.2f}s ({small_count / ts_upg:6.1f} file/s, "
            f"{cs_upg} TCP conns) -> {gain_s1:.2f}x nhanh hơn"
        )

        # WG1: Web Guest HTTP (tải xuống, tải lên, Keep-Alive)
        dl_mbs, ul_mbs, reused = await _bench_web_guest(root / "wg", wg_mb)
        print(
            f"[WG1 Web Guest HTTP ({wg_mb} MiB + 50 req Keep-Alive)]\n"
            f"  Download: {dl_mbs:6.1f} MB/s | Upload: {ul_mbs:6.1f} MB/s | Keep-Alive reused: {reused}/50"
        )

        if extended:
            # M1: Thư mục tệp cỡ vừa (20 × 4 MiB) trên Wi-Fi 5 (kiểm chứng PIPE_MAX_BYTES = 24 MiB)
            med_count = 10 if quick else 20
            med_dir = root / "med_src"
            med_dir.mkdir()
            med_files: list[Path] = []
            for i in range(med_count):
                p = med_dir / f"photo_{i:03d}.bin"
                p.write_bytes(os.urandom(4 * MIB))
                med_files.append(p)
            tm_leg, mbm_leg, cm_leg, _ = await _run_node_transfer(
                med_files, WIFI5, legacy=True, tmp_root=root / "m1_leg"
            )
            tm_upg, mbm_upg, cm_upg, rss_m = await _run_node_transfer(
                med_files, WIFI5, legacy=False, tmp_root=root / "m1_upg"
            )
            print(
                f"[M1 {WIFI5.name} {med_count}x4 MiB]\n"
                f"  Legacy  : {mbm_leg:6.1f} MB/s ({tm_leg:5.2f}s, {cm_leg} TCP conns)\n"
                f"  Upgraded: {mbm_upg:6.1f} MB/s ({tm_upg:5.2f}s, {cm_upg} TCP conns, +RSS {rss_m:4.1f} MB) "
                f"-> {mbm_upg / max(mbm_leg, 1e-6):.2f}x"
            )

            # S2: Lô 1 000 × 4 KiB trên đĩa thật NTFS qua loopback (kiểm chứng Batch fsync + verified)
            s2_count = 200 if quick else 1000
            s2_dir = root / "s2_src"
            s2_dir.mkdir()
            s2_files: list[Path] = []
            for i in range(s2_count):
                p = s2_dir / f"tiny_{i:04d}.txt"
                p.write_bytes(os.urandom(4 * 1024))
                s2_files.append(p)
            ts2, _mbs2, cs2, rss_s2 = await _run_node_transfer(
                s2_files, LAN_1G, legacy=False, tmp_root=root / "s2_upg"
            )
            print(
                f"[S2 Đĩa thật NTFS {s2_count}x4 KiB]\n"
                f"  Upgraded: {ts2:5.2f}s ({s2_count / max(ts2, 1e-6):6.1f} file/s, {cs2} TCP conns, "
                f"+RSS {rss_s2:4.1f} MB)"
            )

            # G1: Tệp lớn 128 MiB trên LAN tốc độ cao (không chặn proxy) gồm cả F7 Reread đa nhân
            g1_mb = 64 if quick else 128
            g1_file = root / f"lan_{g1_mb}m.bin"
            g1_file.write_bytes(os.urandom(g1_mb * MIB))
            tg1, mbg1, cg1, rss_g1 = await _run_node_transfer(
                [g1_file], LAN_1G, legacy=False, tmp_root=root / "g1_upg"
            )
            print(
                f"[G1 {LAN_1G.name} {g1_mb} MiB (end-to-end gồm F7 Reread)]\n"
                f"  Upgraded: {mbg1:6.1f} MB/s ({tg1:5.2f}s, {cg1} TCP conns, +RSS {rss_g1:4.1f} MB)"
            )

            # D1: Smart Delta 32 MiB đổi 2 MiB ở đầu tệp (sparse bỏ zero-fill)
            d1_mb = 16 if quick else 32
            t_full, t_delta, eff_mbs = await _bench_delta(root / "d1", d1_mb, diff_mb=2)
            print(
                f"[D1 Smart Delta {d1_mb} MiB (sửa 2 MiB đầu tệp)]\n"
                f"  Full: {t_full:5.2f}s | Delta: {t_delta:5.2f}s ({eff_mbs:6.1f} MB/s hiệu dụng, "
                f"{t_full / max(t_delta, 1e-6):.2f}x nhanh hơn)"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Đo hiệu năng truyền file Wi-Fi mô phỏng cho ZCL Teleport.")
    parser.add_argument("--quick", action="store_true", help="Chạy nhanh với kích thước nhỏ hơn.")
    parser.add_argument(
        "--extended",
        action="store_true",
        help="Chạy thêm M1 (tệp vừa), S2 (1000 tệp nhỏ), G1 (LAN) và D1 (Delta).",
    )
    args = parser.parse_args()
    asyncio.run(main_async(quick=args.quick, extended=args.extended))


if __name__ == "__main__":
    main()
