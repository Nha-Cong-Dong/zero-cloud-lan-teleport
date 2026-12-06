"""Kịch bản tự động đo đạc so sánh tốc độ giữa ZCL Teleport và chia sẻ thư mục SMB (mvp N2, phép đo D2).

Theo đặc tả tại docs/technical/benchmark.md mục 5.1:
- Chiều truyền: Máy gửi -> Máy nhận trong cùng mạng nội bộ.
- Dữ liệu: Cùng một file mẫu cho cả hai cách (mặc định: 100M, 1G, 5G; mỗi cỡ 5 lượt).
- Xen kẽ thứ tự theo vòng và cỡ; nghỉ giữa các lần (`--cooldown`, mặc định 15 giây).
- Kiểm tra `robocopy` chặt chẽ: mã thoát `< 8` VÀ kích thước file đích khớp chính xác file nguồn.
- Đầu ra: JSON Lines (`--out`) gồm thông số môi trường, từng vòng đo (tổng thời gian + `offer -> result`),
  trung vị, p95, tỉ số Teleport/SMB và bảng Markdown sẵn sàng cập nhật vào `benchmark.md`.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import json
import math
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MiB = 1024 * 1024
GiB = 1024 * MiB
MB = 1_000_000
GB = 1_000_000_000


@dataclass(frozen=True, slots=True)
class TransferSample:
    round_index: int
    method: str
    duration_s: float
    speed_mb_s: float
    ok: bool
    offer_to_result_s: float | None = None


def parse_size(size_str: str) -> int:
    """Đổi chuỗi kích thước (`100M`, `1GiB`, `5G`, `1048576`...) ra số byte nguyên dương."""
    s = size_str.strip().upper()
    if not s:
        raise ValueError("chuỗi kích thước rỗng")
    suffixes = (
        ("GIB", GiB),
        ("MIB", MiB),
        ("KIB", 1024),
        ("GB", GB),
        ("MB", MB),
        ("KB", 1000),
        ("G", GiB),
        ("M", MiB),
        ("K", 1024),
        ("B", 1),
    )
    for suffix, mult in suffixes:
        if s.endswith(suffix):
            num = float(s[: -len(suffix)].strip())
            if num <= 0:
                raise ValueError(f"kích thước phải dương: {size_str!r}")
            return int(num * mult)
    num_bytes = int(s)
    if num_bytes <= 0:
        raise ValueError(f"kích thước phải dương: {size_str!r}")
    return num_bytes


def parse_sizes(sizes_str: str) -> list[tuple[str, int]]:
    """Phân tích danh sách `--sizes` (vd. `100M,1G,5G`) thành `[(nhãn, số_byte), ...]`."""
    items = [part.strip() for part in sizes_str.split(",") if part.strip()]
    if not items:
        raise ValueError("cần ít nhất một kích thước hợp lệ")
    return [(label, parse_size(label)) for label in items]


def verify_robocopy_result(returncode: int, expected_size: int, dest_path: Path) -> bool:
    """`robocopy` chỉ hợp lệ khi mã thoát thuộc `[0, 7]` và tệp đích tồn tại đúng kích thước."""
    if not 0 <= returncode < 8:
        return False
    try:
        return dest_path.is_file() and dest_path.stat().st_size == expected_size
    except OSError:
        return False


def summarize_rounds(values: Sequence[float]) -> dict[str, float]:
    """Tính `count`, `min`, `median`, `p95`, `max` cho một dãy số thực dương."""
    if not values:
        return {"count": 0.0, "min": 0.0, "median": 0.0, "p95": 0.0, "max": 0.0}
    ordered = sorted(float(v) for v in values)
    n = len(ordered)
    mid = n // 2
    median = ordered[mid] if n % 2 == 1 else (ordered[mid - 1] + ordered[mid]) / 2.0
    p95_idx = max(0, min(n - 1, math.ceil(0.95 * n) - 1))
    return {
        "count": float(n),
        "min": ordered[0],
        "median": median,
        "p95": ordered[p95_idx],
        "max": ordered[-1],
    }


def collect_environment_info() -> dict[str, str]:
    """Thu thập thông tin cơ bản về máy chạy đo đạc và liên kết mạng (nếu đọc được)."""
    link_info = "unknown"
    if sys.platform == "win32":
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | "
                    "Select-Object -First 3 -ExpandProperty LinkSpeed | ForEach-Object {$_}",
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            speeds = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
            if speeds:
                link_info = ", ".join(speeds)
    return {
        "hostname": socket.gethostname(),
        "os": platform.platform(),
        "python": platform.python_version(),
        "link_speed": link_info,
    }


def generate_test_file(path: Path, size_bytes: int) -> str:
    """Tạo file kiểm thử ngẫu nhiên và trả về hash SHA-256."""
    print(f"[*] Đang tạo file mẫu {size_bytes / MiB:.1f} MiB tại {path}...")
    chunk_size = 4 * MiB
    hasher = hashlib.sha256()
    written = 0
    with open(path, "wb") as f:
        while written < size_bytes:
            batch = min(chunk_size, size_bytes - written)
            data = os.urandom(batch)
            hasher.update(data)
            f.write(data)
            written += batch
    digest = hasher.hexdigest()
    print(f"[+] File đã tạo xong. SHA-256: {digest[:16]}...")
    return digest


def run_teleport_send(
    file_path: Path,
    peer_name: str,
    peer_address: str | None,
) -> TransferSample:
    """Chạy `teleport send --json` và đo cả thời gian toàn trình lẫn `offer -> result`."""
    cmd = [
        sys.executable,
        "-m",
        "teleport.cli",
        "send",
        str(file_path),
        "--to",
        peer_name,
        "--json",
    ]
    if peer_address:
        cmd.extend(["--address", peer_address])

    t_start = time.perf_counter()
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    ok = False
    t_offer: float | None = None
    t_result: float | None = None
    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.strip()
        if not line:
            continue
        now = time.perf_counter()
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        ev_type = ev.get("type")
        if t_offer is None and ev_type in ("offer", "offer_sent", "started"):
            t_offer = now
        elif ev_type == "result":
            t_result = now
            if ev.get("status") in ("done", "verified"):
                ok = True

    proc.wait()
    t_end = time.perf_counter()
    duration = max(0.001, t_end - t_start)
    offer_dur = max(0.001, t_result - t_offer) if (t_offer is not None and t_result is not None) else None
    speed_mb_s = (file_path.stat().st_size / MB) / duration
    return TransferSample(
        round_index=0,
        method="teleport",
        duration_s=duration,
        speed_mb_s=speed_mb_s,
        ok=bool(ok and proc.returncode == 0),
        offer_to_result_s=offer_dur,
    )


def run_smb_copy(src_path: Path, smb_dest_path: str) -> TransferSample:
    """Chép file qua chia sẻ SMB bằng `robocopy` (hoặc `shutil.copyfile` ngoài Windows)."""
    dest_path = Path(smb_dest_path)
    expected_size = src_path.stat().st_size
    with contextlib.suppress(OSError):
        if dest_path.exists():
            dest_path.unlink()

    t_start = time.perf_counter()
    ok = False
    if sys.platform == "win32":
        cmd = [
            "robocopy",
            str(src_path.parent),
            str(dest_path.parent),
            src_path.name,
            "/R:0",
            "/W:0",
            "/NP",
            "/NJH",
            "/NJS",
            "/NFL",
            "/NDL",
        ]
        res = subprocess.run(cmd, capture_output=True, check=False)
        robocopy_dest = dest_path.parent / src_path.name
        ok = verify_robocopy_result(res.returncode, expected_size, robocopy_dest)
        dest_to_clean = robocopy_dest
    else:
        try:
            shutil.copyfile(src_path, dest_path)
            ok = dest_path.is_file() and dest_path.stat().st_size == expected_size
        except OSError as e:
            print(f"[!] Lỗi chép SMB: {e}")
            ok = False
        dest_to_clean = dest_path

    t_end = time.perf_counter()
    duration = max(0.001, t_end - t_start)
    speed_mb_s = (expected_size / MB) / duration

    with contextlib.suppress(OSError):
        if dest_to_clean.exists():
            dest_to_clean.unlink()

    return TransferSample(
        round_index=0,
        method="smb",
        duration_s=duration,
        speed_mb_s=speed_mb_s,
        ok=ok,
    )


def _write_jsonl(out_path: Path, record: dict[str, Any]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Đo đạc so sánh hiệu năng Teleport vs SMB (D2)")
    parser.add_argument("--teleport-to", required=True, help="Tên hoặc mã máy nhận của Teleport")
    parser.add_argument(
        "--teleport-addr",
        help="Địa chỉ IP:cổng của máy nhận Teleport (ví dụ: 192.168.1.50:47474)",
    )
    parser.add_argument(
        "--smb-dest",
        required=True,
        help="Đường dẫn file đích trên chia sẻ SMB (ví dụ: \\\\192.168.1.50\\share\\bench.bin)",
    )
    parser.add_argument("--sizes", default="100M,1G,5G", help="Danh sách cỡ tệp (mặc định: 100M,1G,5G)")
    parser.add_argument("--rounds", type=int, default=5, help="Số vòng đo mỗi cỡ (mặc định: 5)")
    parser.add_argument("--cooldown", type=float, default=15.0, help="Giây nghỉ giữa hai lượt (mặc định: 15)")
    parser.add_argument("--work-dir", default="temp_bench_d2", help="Thư mục chứa file mẫu tạm thời")
    parser.add_argument("--out", help="Đường dẫn tệp JSONL lưu chi tiết và thống kê")
    args = parser.parse_args()

    size_specs = parse_sizes(args.sizes)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    env_info = collect_environment_info()
    out_path = Path(args.out) if args.out else None

    print(f"[*] Môi trường: {env_info['hostname']} | {env_info['os']} | link: {env_info['link_speed']}")

    for size_idx, (size_label, size_bytes) in enumerate(size_specs):
        test_file = work_dir / f"bench_{size_label}.bin"
        if not test_file.exists() or test_file.stat().st_size != size_bytes:
            generate_test_file(test_file, size_bytes)

        tp_samples: list[TransferSample] = []
        smb_samples: list[TransferSample] = []
        print(f"\n=== Cỡ {size_label} ({size_bytes} byte), {args.rounds} vòng ===")

        for rnd in range(1, args.rounds + 1):
            teleport_first = (rnd + size_idx) % 2 == 0
            order = ("teleport", "smb") if teleport_first else ("smb", "teleport")
            print(f"\n--- Vòng {rnd}/{args.rounds} (thứ tự: {order[0]} -> {order[1]}) ---")
            for pos, method in enumerate(order):
                if method == "teleport":
                    raw = run_teleport_send(test_file, args.teleport_to, args.teleport_addr)
                    sample = TransferSample(
                        rnd,
                        "teleport",
                        raw.duration_s,
                        raw.speed_mb_s,
                        raw.ok,
                        raw.offer_to_result_s,
                    )
                    print(
                        f"  Teleport: {sample.duration_s:.2f} s ({sample.speed_mb_s:.2f} MB/s) ok={sample.ok}"
                    )
                    if sample.ok:
                        tp_samples.append(sample)
                else:
                    raw = run_smb_copy(test_file, args.smb_dest)
                    sample = TransferSample(rnd, "smb", raw.duration_s, raw.speed_mb_s, raw.ok)
                    print(
                        f"  SMB:      {sample.duration_s:.2f} s ({sample.speed_mb_s:.2f} MB/s) ok={sample.ok}"
                    )
                    if sample.ok:
                        smb_samples.append(sample)
                if pos == 0 and args.cooldown > 0:
                    time.sleep(args.cooldown)
            if rnd < args.rounds and args.cooldown > 0:
                time.sleep(args.cooldown)

        tp_stats = summarize_rounds([s.speed_mb_s for s in tp_samples])
        smb_stats = summarize_rounds([s.speed_mb_s for s in smb_samples])
        ratio = tp_stats["median"] / smb_stats["median"] if smb_stats["median"] > 0 else 0.0

        print(f"\n### Kết quả {size_label}")
        print("| Phương thức | Lượt hợp lệ | Trung vị (MB/s) | p95 (MB/s) | Min..Max (MB/s) |")
        print("|---|:---:|:---:|:---:|:---:|")
        print(
            f"| Teleport | {int(tp_stats['count'])}/{args.rounds} | "
            f"{tp_stats['median']:.2f} | {tp_stats['p95']:.2f} | "
            f"{tp_stats['min']:.2f}..{tp_stats['max']:.2f} |"
        )
        print(
            f"| SMB | {int(smb_stats['count'])}/{args.rounds} | "
            f"{smb_stats['median']:.2f} | {smb_stats['p95']:.2f} | "
            f"{smb_stats['min']:.2f}..{smb_stats['max']:.2f} |"
        )
        print(f"**Tỉ số tốc độ Teleport / SMB ({size_label}): {ratio:.2f}**")

        if out_path is not None:
            _write_jsonl(
                out_path,
                {
                    "timestamp_utc": datetime.datetime.now(datetime.UTC).isoformat(),
                    "environment": env_info,
                    "size_label": size_label,
                    "size_bytes": size_bytes,
                    "rounds_requested": args.rounds,
                    "teleport": tp_stats,
                    "smb": smb_stats,
                    "ratio_median": ratio,
                    "samples": [
                        {
                            "round": s.round_index,
                            "method": s.method,
                            "duration_s": round(s.duration_s, 4),
                            "speed_mb_s": round(s.speed_mb_s, 3),
                            "offer_to_result_s": (
                                None if s.offer_to_result_s is None else round(s.offer_to_result_s, 4)
                            ),
                            "ok": s.ok,
                        }
                        for s in (*tp_samples, *smb_samples)
                    ],
                },
            )


if __name__ == "__main__":
    main()
