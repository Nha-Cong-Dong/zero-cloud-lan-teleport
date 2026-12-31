"""Giao diện trừu tượng điều khiển Wi-Fi Direct / SoftAP tạm thời theo từng hệ điều hành.

Mỗi hệ điều hành có backend riêng trong `_direct_wifi_{win,linux,macos}.py`. Tầng `app`
chỉ gọi qua `DirectWifiBackend` và `create_direct_wifi_backend()` mà không phụ thuộc chi tiết OS.
"""

from __future__ import annotations

import secrets
import string
import sys
from typing import Protocol

from teleport.core.direct_link import DEFAULT_DIRECT_PORT, DirectEndpoint

_PASSPHRASE_ALPHABET = string.ascii_letters + string.digits
_SSID_SUFFIX_ALPHABET = string.ascii_uppercase + string.digits


class DirectWifiError(RuntimeError):
    """Lỗi chung khi dựng hoặc nối mạng Wi-Fi tạm thời."""


class UnsupportedHostPlatformError(DirectWifiError):
    """Hệ điều hành hiện tại không cho ứng dụng tạo điểm phát Wi-Fi Direct/SoftAP."""


class DirectWifiUnavailableError(DirectWifiError):
    """Thiếu phần cứng Wi-Fi hoặc dịch vụ hệ thống cần thiết."""


def generate_direct_credentials(prefix: str = "DIRECT-ZCL") -> tuple[str, str]:
    """Sinh cặp `(ssid, passphrase)` ngẫu nhiên cho một phiên kết nối trực tiếp."""
    suffix = "".join(secrets.choice(_SSID_SUFFIX_ALPHABET) for _ in range(6))
    ssid = f"{prefix}-{suffix}"[:32]
    passphrase = "".join(secrets.choice(_PASSPHRASE_ALPHABET) for _ in range(16))
    return ssid, passphrase


class DirectWifiBackend(Protocol):
    """Hợp đồng bất đồng bộ cho backend Wi-Fi Direct / SoftAP theo từng OS."""

    @property
    def supports_host(self) -> bool:
        """Hệ điều hành có thể đóng vai trò Host (phát Wi-Fi tạm) hay không."""

    @property
    def supports_client(self) -> bool:
        """Hệ điều hành có thể tự động nối vào Wi-Fi tạm của máy khác hay không."""

    async def start_host(
        self,
        *,
        port: int = DEFAULT_DIRECT_PORT,
        device_id_prefix: str = "",
        cert_fingerprint_prefix: str = "",
    ) -> DirectEndpoint:
        """Bật điểm phát Wi-Fi tạm và trả về `DirectEndpoint` cho máy khách nối vào."""

    async def stop_host(self) -> None:
        """Tắt điểm phát Wi-Fi tạm đã tạo (idempotent)."""

    async def connect_client(self, endpoint: DirectEndpoint) -> bool:
        """Nối máy hiện tại vào Wi-Fi tạm của máy Host; trả về `True` nếu thành công."""

    async def disconnect_client(self) -> None:
        """Ngắt Wi-Fi tạm và cố gắng khôi phục mạng Wi-Fi trước đó (idempotent)."""


class NullDirectWifiBackend:
    """Backend dự phòng khi chạy trên nền tảng chưa được hỗ trợ."""

    @property
    def supports_host(self) -> bool:
        return False

    @property
    def supports_client(self) -> bool:
        return False

    async def start_host(
        self,
        *,
        port: int = DEFAULT_DIRECT_PORT,
        device_id_prefix: str = "",
        cert_fingerprint_prefix: str = "",
    ) -> DirectEndpoint:
        raise UnsupportedHostPlatformError("Nền tảng hiện tại chưa hỗ trợ phát Wi-Fi trực tiếp")

    async def stop_host(self) -> None:
        return None

    async def connect_client(self, endpoint: DirectEndpoint) -> bool:
        raise DirectWifiUnavailableError("Nền tảng hiện tại chưa hỗ trợ nối Wi-Fi trực tiếp")

    async def disconnect_client(self) -> None:
        return None


def create_direct_wifi_backend() -> DirectWifiBackend:
    """Khởi tạo backend Wi-Fi Direct phù hợp với hệ điều hành hiện tại."""
    if sys.platform == "win32":
        from teleport.net._direct_wifi_win import WindowsDirectWifiBackend

        return WindowsDirectWifiBackend()
    if sys.platform.startswith("linux"):
        from teleport.net._direct_wifi_linux import LinuxDirectWifiBackend

        return LinuxDirectWifiBackend()
    if sys.platform == "darwin":
        from teleport.net._direct_wifi_macos import MacOSDirectWifiBackend

        return MacOSDirectWifiBackend()
    return NullDirectWifiBackend()
