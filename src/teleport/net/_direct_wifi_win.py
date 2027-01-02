"""Backend Wi-Fi Direct / Client cho Windows.

- **Client:** Dùng `netsh wlan` (không shell, ẩn cửa sổ `CREATE_NO_WINDOW`) với profile XML
  tạm đã escape chặt, nhớ lại SSID trước khi nối để khôi phục khi ngắt.
- **Host:** Khởi tạo Wi-Fi Direct Legacy AP qua WinRT `WiFiDirectAdvertisementPublisher`
  (khi gói `winrt-windows-devices-wifidirect` sẵn có trên máy, chạy không cần quyền Admin).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from teleport.core.direct_link import DEFAULT_DIRECT_PORT, DirectEndpoint
from teleport.core.discovery import TransportKind
from teleport.net.direct_wifi import (
    DirectWifiError,
    DirectWifiUnavailableError,
    generate_direct_credentials,
)
from teleport.net.discovery import local_ipv4_transports

log = logging.getLogger(__name__)

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_SSID_LINE_RE = re.compile(r"^\s*SSID\s*:\s*(.+?)\s*$", re.MULTILINE)
_PROFILE_LINE_RE = re.compile(r"^\s*Profile\s*:\s*(.+?)\s*$", re.MULTILINE)


def build_wpa2_profile_xml(ssid: str, passphrase: str, *, profile_name: str | None = None) -> str:
    """Sinh XML profile WPA2-Personal chuẩn Windows WLAN cho `netsh wlan add profile`.

    Tách riêng `<name>` (tên profile cục bộ ngẫu nhiên an toàn) khỏi `<SSID><name>` để tránh
    wildcard `*` hoặc ghi đè/xóa nhầm hồ sơ Wi-Fi sẵn có của người dùng.
    """
    safe_profile = escape(profile_name or f"zcl-direct-{secrets.token_hex(6)}")
    safe_ssid = escape(ssid)
    safe_pass = escape(passphrase)
    hex_ssid = ssid.encode("utf-8").hex().upper()
    return (
        '<?xml version="1.0"?>\n'
        '<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">\n'
        f"  <name>{safe_profile}</name>\n"
        "  <SSIDConfig>\n"
        "    <SSID>\n"
        f"      <hex>{hex_ssid}</hex>\n"
        f"      <name>{safe_ssid}</name>\n"
        "    </SSID>\n"
        "  </SSIDConfig>\n"
        "  <connectionType>ESS</connectionType>\n"
        "  <connectionMode>manual</connectionMode>\n"
        "  <MSM>\n"
        "    <security>\n"
        "      <authEncryption>\n"
        "        <authentication>WPA2PSK</authentication>\n"
        "        <encryption>AES</encryption>\n"
        "        <useOneX>false</useOneX>\n"
        "      </authEncryption>\n"
        "      <sharedKey>\n"
        "        <keyType>passPhrase</keyType>\n"
        "        <protected>false</protected>\n"
        f"        <keyMaterial>{safe_pass}</keyMaterial>\n"
        "      </sharedKey>\n"
        "    </security>\n"
        "  </MSM>\n"
        "</WLANProfile>\n"
    )


async def _run_netsh(*args: str, timeout: float = 15.0) -> tuple[int, str, str]:
    """Chạy `netsh` không qua shell và không bật cửa sổ console."""
    proc = await asyncio.create_subprocess_exec(
        "netsh",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        creationflags=_CREATE_NO_WINDOW,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        with contextlib.suppress(Exception):
            await proc.wait()
        raise DirectWifiError("Lệnh cấu hình Wi-Fi Windows quá thời gian chờ") from None
    return (
        proc.returncode or 0,
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


def _detect_p2p_ipv4(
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


class WindowsDirectWifiBackend:
    """Backend Wi-Fi Direct cho Windows (Client qua `netsh`, Host qua WinRT)."""

    def __init__(self) -> None:
        self._publisher: Any = None
        self._temp_profile_name: str | None = None
        self._previous_profile: str | None = None

    @property
    def supports_host(self) -> bool:
        try:
            import winrt.windows.devices.wifidirect  # type: ignore[import-not-found]  # noqa: F401
        except Exception:
            return False
        return True

    @property
    def supports_client(self) -> bool:
        return True

    async def start_host(
        self,
        *,
        port: int = DEFAULT_DIRECT_PORT,
        device_id_prefix: str = "",
        cert_fingerprint_prefix: str = "",
    ) -> DirectEndpoint:
        try:
            from winrt.windows.devices.wifidirect import (
                WiFiDirectAdvertisementListenStateDiscoverability,
                WiFiDirectAdvertisementPublisher,
            )
        except Exception as exc:
            raise DirectWifiUnavailableError(
                "Máy Windows chưa có thành phần WinRT Wi-Fi Direct; hãy để điện thoại làm máy phát"
            ) from exc

        await self.stop_host()
        before_ips = {ip for ip, _ in local_ipv4_transports()}
        ssid, passphrase = generate_direct_credentials()
        publisher = WiFiDirectAdvertisementPublisher()
        adv = publisher.advertisement
        adv.is_autonomous_group_owner_enabled = True
        adv.listen_state_discoverability = WiFiDirectAdvertisementListenStateDiscoverability.NORMAL
        legacy = adv.legacy_settings
        legacy.is_enabled = True
        legacy.ssid = ssid
        legacy.passphrase.password = passphrase
        publisher.start()
        self._publisher = publisher

        try:
            ipv4: str | None = None
            for attempt in range(15):
                ipv4 = _detect_p2p_ipv4(
                    previous_ips=before_ips,
                    allow_wifi_fallback=(attempt >= 12),
                )
                if ipv4 is not None:
                    break
                await asyncio.sleep(0.2)

            if ipv4 is None:
                raise DirectWifiError("Không lấy được địa chỉ IPv4 cho điểm phát Wi-Fi Direct Windows")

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
        publisher = self._publisher
        self._publisher = None
        if publisher is not None:
            with contextlib.suppress(Exception):
                publisher.stop()

    async def _current_profile_name(self) -> str | None:
        rc, out, _ = await _run_netsh("wlan", "show", "interfaces")
        if rc != 0:
            return None
        match = _PROFILE_LINE_RE.search(out)
        if match:
            return match.group(1).strip()
        ssid_match = _SSID_LINE_RE.search(out)
        return ssid_match.group(1).strip() if ssid_match else None

    async def connect_client(self, endpoint: DirectEndpoint) -> bool:
        self._previous_profile = await self._current_profile_name()
        profile_name = f"zcl-direct-{secrets.token_hex(6)}"
        xml_content = build_wpa2_profile_xml(
            endpoint.ssid,
            endpoint.passphrase,
            profile_name=profile_name,
        )

        fd, raw_path = tempfile.mkstemp(prefix="teleport-wlan-", suffix=".xml")
        xml_path = Path(raw_path)
        profile_added = False
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(xml_content)
            rc, _, _ = await _run_netsh("wlan", "add", "profile", f"filename={xml_path}", "user=current")
            if rc != 0:
                raise DirectWifiError("Không thể đăng ký hồ sơ Wi-Fi tạm trên Windows")
            profile_added = True
        finally:
            with contextlib.suppress(OSError):
                xml_path.unlink()

        try:
            rc, _, _ = await _run_netsh("wlan", "connect", f"name={profile_name}")
            if rc != 0:
                log.warning("Windows netsh wlan connect trả mã lỗi %s", rc)
                with contextlib.suppress(Exception):
                    await _run_netsh("wlan", "delete", "profile", f"name={profile_name}")
                return False
            self._temp_profile_name = profile_name
            return True
        except BaseException:
            if profile_added:
                with contextlib.suppress(Exception):
                    await _run_netsh("wlan", "delete", "profile", f"name={profile_name}")
            raise

    async def disconnect_client(self) -> None:
        temp_name = self._temp_profile_name
        prev_profile = self._previous_profile
        self._temp_profile_name = None
        self._previous_profile = None

        with contextlib.suppress(Exception):
            await _run_netsh("wlan", "disconnect")
        if temp_name:
            with contextlib.suppress(Exception):
                await _run_netsh("wlan", "delete", "profile", f"name={temp_name}")
        if prev_profile and prev_profile != temp_name:
            with contextlib.suppress(Exception):
                await _run_netsh("wlan", "connect", f"name={prev_profile}")
