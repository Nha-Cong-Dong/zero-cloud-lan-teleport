"""Backend Wi-Fi Client cho macOS (chỉ hỗ trợ vai Client theo giới hạn của macOS).

macOS không mở API tạo điểm phát Wi-Fi Direct/SoftAP cho ứng dụng bên thứ ba, nên
`start_host` chủ động ném `UnsupportedHostPlatformError` để tầng `app` tự đảo vai
cho Android / Windows / Linux làm máy phát.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import shutil

from teleport.core.direct_link import DEFAULT_DIRECT_PORT, DirectEndpoint
from teleport.net.direct_wifi import (
    DirectWifiError,
    DirectWifiUnavailableError,
    UnsupportedHostPlatformError,
)

_WIFI_DEVICE_RE = re.compile(
    r"Hardware Port:\s*(?:Wi-Fi|AirPort)\s*\nDevice:\s*(\S+)",
    re.IGNORECASE,
)


async def _run_networksetup(*args: str, timeout: float = 20.0) -> tuple[int, str, str]:
    cmd = shutil.which("networksetup")
    if cmd is None:
        raise DirectWifiUnavailableError("Không tìm thấy tiện ích networksetup trên macOS")
    proc = await asyncio.create_subprocess_exec(
        cmd,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        with contextlib.suppress(Exception):
            await proc.wait()
        raise DirectWifiError("Lệnh networksetup quá thời gian chờ") from None
    return (
        proc.returncode or 0,
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


class MacOSDirectWifiBackend:
    """Backend Wi-Fi Client cho macOS thông qua `networksetup`."""

    def __init__(self) -> None:
        self._wifi_device: str | None = None
        self._previous_ssid: str | None = None

    @property
    def supports_host(self) -> bool:
        return False

    @property
    def supports_client(self) -> bool:
        return shutil.which("networksetup") is not None

    async def start_host(
        self,
        *,
        port: int = DEFAULT_DIRECT_PORT,
        device_id_prefix: str = "",
        cert_fingerprint_prefix: str = "",
    ) -> DirectEndpoint:
        raise UnsupportedHostPlatformError(
            "macOS không hỗ trợ tạo điểm phát Wi-Fi trực tiếp; hãy để điện thoại hoặc máy Windows/Linux phát"
        )

    async def stop_host(self) -> None:
        return None

    async def _find_wifi_device(self) -> str:
        rc, out, _ = await _run_networksetup("-listallhardwareports")
        if rc != 0:
            raise DirectWifiUnavailableError("Không đọc được danh sách card mạng macOS")
        match = _WIFI_DEVICE_RE.search(out)
        if not match:
            raise DirectWifiUnavailableError("Không tìm thấy card Wi-Fi trên macOS")
        return match.group(1)

    async def _current_ssid(self, device: str) -> str | None:
        rc, out, _ = await _run_networksetup("-getairportnetwork", device)
        if rc != 0 or ":" not in out:
            return None
        ssid = out.split(":", 1)[1].strip()
        return ssid or None

    async def connect_client(self, endpoint: DirectEndpoint) -> bool:
        if endpoint.ssid.startswith("-"):
            raise DirectWifiError("SSID bắt đầu bằng dấu '-' không được phép trên macOS")
        device = await self._find_wifi_device()
        self._wifi_device = device
        self._previous_ssid = await self._current_ssid(device)
        rc, _, _ = await _run_networksetup("-setairportnetwork", device, endpoint.ssid, endpoint.passphrase)
        return rc == 0

    async def disconnect_client(self) -> None:
        device = self._wifi_device
        prev_ssid = self._previous_ssid
        self._wifi_device = None
        self._previous_ssid = None
        if device and prev_ssid:
            with contextlib.suppress(Exception):
                await _run_networksetup("-setairportnetwork", device, prev_ssid)
