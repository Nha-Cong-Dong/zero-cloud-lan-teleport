"""Backend Wi-Fi Direct / SoftAP cho Linux qua `nmcli` (NetworkManager).

Mọi lệnh đều chạy bằng `asyncio.create_subprocess_exec` với danh sách đối số (không dùng shell)
và chỉ thao tác trên `DirectEndpoint` đã qua kiểm định của `teleport.core.direct_link`.
"""

from __future__ import annotations

import asyncio
import contextlib
import secrets
import shutil

from teleport.core.direct_link import DEFAULT_DIRECT_PORT, DirectEndpoint
from teleport.core.discovery import TransportKind
from teleport.net.direct_wifi import (
    DirectWifiError,
    DirectWifiUnavailableError,
    generate_direct_credentials,
)
from teleport.net.discovery import local_ipv4_transports


async def _run_nmcli(*args: str, timeout: float = 20.0) -> tuple[int, str, str]:
    nmcli = shutil.which("nmcli")
    if nmcli is None:
        raise DirectWifiUnavailableError("Không tìm thấy nmcli (NetworkManager) trên máy Linux")
    proc = await asyncio.create_subprocess_exec(
        nmcli,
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
        raise DirectWifiError("Lệnh nmcli quá thời gian chờ") from None
    return (
        proc.returncode or 0,
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


def _detect_local_wifi_ipv4(
    *,
    previous_ips: set[str] | None = None,
    allow_wifi_fallback: bool = False,
) -> str | None:
    transports = local_ipv4_transports()
    for ip, ip_kind in transports:
        if ip_kind is TransportKind.P2P_WIFI:
            return ip
    if previous_ips is not None:
        for ip, ip_kind in transports:
            if ip_kind is TransportKind.WIFI and ip not in previous_ips:
                return ip
    if allow_wifi_fallback:
        for ip, ip_kind in transports:
            if ip_kind is TransportKind.WIFI:
                return ip
    return None


class LinuxDirectWifiBackend:
    """Backend Wi-Fi Direct / Hotspot cho Linux thông qua NetworkManager (`nmcli`)."""

    def __init__(self) -> None:
        self._host_con_name: str | None = None
        self._client_con_name: str | None = None
        self._previous_uuid: str | None = None

    @property
    def supports_host(self) -> bool:
        return shutil.which("nmcli") is not None

    @property
    def supports_client(self) -> bool:
        return shutil.which("nmcli") is not None

    async def _active_wifi_uuid(self) -> str | None:
        rc, out, _ = await _run_nmcli("-t", "-f", "UUID,TYPE", "connection", "show", "--active")
        if rc != 0:
            return None
        for line in out.splitlines():
            parts = line.split(":")
            if len(parts) >= 2 and parts[1] == "802-11-wireless" and parts[0]:
                return parts[0]
        return None

    async def start_host(
        self,
        *,
        port: int = DEFAULT_DIRECT_PORT,
        device_id_prefix: str = "",
        cert_fingerprint_prefix: str = "",
    ) -> DirectEndpoint:
        await self.stop_host()
        before_ips = {ip for ip, _ in local_ipv4_transports()}
        ssid, passphrase = generate_direct_credentials()
        con_name = f"zcl-direct-{secrets.token_hex(6)}"
        rc, _, _ = await _run_nmcli(
            "device",
            "wifi",
            "hotspot",
            "con-name",
            con_name,
            "ssid",
            ssid,
            "password",
            passphrase,
        )
        if rc != 0:
            raise DirectWifiError("Không thể tạo điểm phát Wi-Fi tạm bằng NetworkManager")
        self._host_con_name = con_name

        try:
            ipv4: str | None = None
            for attempt in range(15):
                ipv4 = _detect_local_wifi_ipv4(
                    previous_ips=before_ips,
                    allow_wifi_fallback=(attempt >= 12),
                )
                if ipv4 is not None:
                    break
                await asyncio.sleep(0.2)
            if ipv4 is None:
                raise DirectWifiError("Không lấy được địa chỉ IPv4 cho điểm phát Wi-Fi tạm")

            return DirectEndpoint(
                ssid=ssid,
                passphrase=passphrase,
                ipv4=ipv4,
                port=port,
                device_id_prefix=device_id_prefix,
                cert_fingerprint_prefix=cert_fingerprint_prefix,
            )
        except BaseException:
            await self.stop_host()
            raise

    async def stop_host(self) -> None:
        con_name = self._host_con_name
        self._host_con_name = None
        if con_name:
            with contextlib.suppress(Exception):
                await _run_nmcli("connection", "down", con_name)
            with contextlib.suppress(Exception):
                await _run_nmcli("connection", "delete", con_name)

    async def connect_client(self, endpoint: DirectEndpoint) -> bool:
        if endpoint.ssid.startswith("-"):
            raise DirectWifiError("SSID bắt đầu bằng dấu '-' không được phép với nmcli")
        self._previous_uuid = await self._active_wifi_uuid()
        con_name = f"zcl-client-{secrets.token_hex(6)}"
        # Tạo kết nối rõ ràng bằng key-value + `con-name` ngẫu nhiên để chặn argument injection
        # và tự dọn sạch nếu kết nối thất bại giữa chừng.
        rc, _, _ = await _run_nmcli(
            "connection",
            "add",
            "type",
            "wifi",
            "con-name",
            con_name,
            "ssid",
            endpoint.ssid,
            "wifi-sec.key-mgmt",
            "wpa-psk",
            "wifi-sec.psk",
            endpoint.passphrase,
        )
        if rc != 0:
            return False
        try:
            rc_up, _, _ = await _run_nmcli("connection", "up", con_name)
            if rc_up != 0:
                with contextlib.suppress(Exception):
                    await _run_nmcli("connection", "delete", con_name)
                return False
            self._client_con_name = con_name
            return True
        except BaseException:
            with contextlib.suppress(Exception):
                await _run_nmcli("connection", "delete", con_name)
            raise

    async def disconnect_client(self) -> None:
        con_name = self._client_con_name
        prev_uuid = self._previous_uuid
        self._client_con_name = None
        self._previous_uuid = None
        if con_name:
            with contextlib.suppress(Exception):
                await _run_nmcli("connection", "down", con_name)
            with contextlib.suppress(Exception):
                await _run_nmcli("connection", "delete", con_name)
        if prev_uuid:
            with contextlib.suppress(Exception):
                await _run_nmcli("connection", "up", "uuid", prev_uuid)
