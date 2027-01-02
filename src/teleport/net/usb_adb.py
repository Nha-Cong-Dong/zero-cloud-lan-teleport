"""Đường hầm cổng TCP qua cáp USB bằng ADB (`adb forward`) cho người dùng bật USB Debugging.

Module tùy chọn ở tầng `net`: tự động phát hiện binary `adb` trong `PATH` (không tự tải hay
yêu cầu cài đặt). Mọi kết nối đi qua đường hầm `127.0.0.1:<local_port>` vẫn chạy trọn vẹn
TLS 1.3 mTLS với chứng chỉ peer trong `TrustStore` như mọi kết nối LAN bình thường.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import shutil
import sys
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from teleport.core.direct_link import DEFAULT_DIRECT_PORT

log = logging.getLogger("teleport.net.usb_adb")

_SERIAL_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_ADB_TIMEOUT = 8.0


class AdbTunnelError(OSError):
    """Lỗi khi gọi `adb` hoặc dựng đường hầm TCP qua cáp USB."""


@dataclass(frozen=True, slots=True)
class AdbTunnel:
    """Thông tin một đường hầm `adb forward` đang mở cho thiết bị Android."""

    serial: str
    local_host: str
    local_port: int
    remote_port: int


CommandRunner = Callable[[Sequence[str], float], Awaitable[tuple[int, str, str]]]


async def _default_run_command(args: Sequence[str], timeout: float) -> tuple[int, str, str]:
    kwargs: dict[str, object] = {
        "stdout": asyncio.subprocess.PIPE,
        "stderr": asyncio.subprocess.PIPE,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    proc = await asyncio.create_subprocess_exec(*args, **kwargs)  # type: ignore[arg-type]
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError as exc:
        with contextlib.suppress(Exception):
            proc.kill()
        with contextlib.suppress(Exception):
            await proc.wait()
        raise AdbTunnelError(f"Hết thời gian chờ lệnh ADB ({timeout}s)") from exc
    return (
        proc.returncode if proc.returncode is not None else -1,
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


def find_adb_binary() -> str | None:
    """Tìm đường dẫn binary `adb` trong `PATH` hệ thống."""
    return shutil.which("adb")


def validate_adb_serial(serial: str) -> str:
    """Kiểm tra serial ADB hợp lệ, chống truyền tham số độc hại vào subprocess."""
    cleaned = serial.strip()
    if not cleaned or cleaned.startswith("-") or not _SERIAL_RE.fullmatch(cleaned):
        raise AdbTunnelError(f"Serial thiết bị ADB không hợp lệ: {serial!r}")
    return cleaned


def parse_adb_devices_output(output: str) -> list[str]:
    """Phân tích đầu ra `adb devices`, chỉ giữ các thiết bị ở trạng thái `device` hợp lệ."""
    serials: list[str] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2 or parts[1] != "device":
            continue
        serial = parts[0]
        if not serial.startswith("-") and _SERIAL_RE.fullmatch(serial) and serial not in serials:
            serials.append(serial)
    return serials


class AdbTunnelManager:
    """Quản lý tập hợp đường hầm `adb forward` cho các thiết bị Android đang cắm cáp USB."""

    def __init__(
        self,
        *,
        adb_path: str | None = None,
        runner: CommandRunner | None = None,
    ) -> None:
        self._adb_path = adb_path if adb_path is not None else find_adb_binary()
        self._runner = runner if runner is not None else _default_run_command
        self._tunnels: dict[str, AdbTunnel] = {}
        self._lock = asyncio.Lock()

    @property
    def available(self) -> bool:
        return bool(self._adb_path)

    @property
    def active_tunnels(self) -> dict[str, AdbTunnel]:
        return dict(self._tunnels)

    def _require_adb(self) -> str:
        if not self._adb_path:
            raise AdbTunnelError("Không tìm thấy `adb` trong PATH hệ thống")
        return self._adb_path

    async def list_devices(self) -> list[str]:
        """Trả về danh sách serial thiết bị Android sẵn sàng qua USB Debugging."""
        adb = self._require_adb()
        rc, out, err = await self._runner([adb, "devices"], _ADB_TIMEOUT)
        if rc != 0:
            raise AdbTunnelError(f"Lệnh `adb devices` thất bại (mã {rc}): {err.strip()}")
        return parse_adb_devices_output(out)

    async def ensure_forward(
        self,
        serial: str,
        *,
        remote_port: int = DEFAULT_DIRECT_PORT,
    ) -> AdbTunnel:
        """Mở (hoặc tái sử dụng) đường hầm `127.0.0.1:<local_port>` -> `<serial>:<remote_port>`."""
        adb = self._require_adb()
        clean_serial = validate_adb_serial(serial)
        if not (1 <= remote_port <= 65535):
            raise AdbTunnelError(f"Cổng đích không hợp lệ: {remote_port}")
        async with self._lock:
            existing = self._tunnels.get(clean_serial)
            if existing is not None:
                if existing.remote_port == remote_port:
                    return existing
                # Đổi cổng đích -> gỡ đường hầm cũ trước để tránh rò cổng trên ADB server.
                self._tunnels.pop(clean_serial, None)
                with contextlib.suppress(Exception):
                    await self._runner(
                        [adb, "-s", clean_serial, "forward", "--remove", f"tcp:{existing.local_port}"],
                        _ADB_TIMEOUT,
                    )
            rc, out, err = await self._runner(
                [adb, "-s", clean_serial, "forward", "tcp:0", f"tcp:{remote_port}"],
                _ADB_TIMEOUT,
            )
            if rc != 0:
                raise AdbTunnelError(f"Không mở được adb forward cho {clean_serial}: {err.strip()}")
            port_text = out.strip().splitlines()[-1].strip() if out.strip() else ""
            if not port_text.isdigit():
                raise AdbTunnelError(f"ADB trả về số cổng không hợp lệ: {out!r}")
            local_port = int(port_text)
            if not (1 <= local_port <= 65535):
                raise AdbTunnelError(f"Số cổng cục bộ ngoài phạm vi: {local_port}")
            tunnel = AdbTunnel(
                serial=clean_serial,
                local_host="127.0.0.1",
                local_port=local_port,
                remote_port=remote_port,
            )
            self._tunnels[clean_serial] = tunnel
            return tunnel

    async def remove_forward(self, serial: str) -> None:
        """Gỡ bỏ đường hầm `adb forward` của một thiết bị."""
        clean_serial = validate_adb_serial(serial)
        async with self._lock:
            tunnel = self._tunnels.pop(clean_serial, None)
            if tunnel is None or not self._adb_path:
                return
            with contextlib.suppress(Exception):
                await self._runner(
                    [self._adb_path, "-s", clean_serial, "forward", "--remove", f"tcp:{tunnel.local_port}"],
                    _ADB_TIMEOUT,
                )

    async def close_all(self) -> None:
        """Dọn toàn bộ đường hầm ADB đang mở khi dừng ứng dụng."""
        for serial in list(self._tunnels):
            await self.remove_forward(serial)
