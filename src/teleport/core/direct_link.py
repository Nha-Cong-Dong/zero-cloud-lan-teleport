"""Mô hình và máy trạng thái kết nối trực tiếp không cần router (sans-IO).

Module này giữ toàn bộ dữ liệu, mã hóa/giải mã URI bàn giao (`teleport-direct://v1?...`)
cho mã QR / BLE handover và máy trạng thái vòng đời (`DirectLinkSession`) cho cả hai vai
Host (Local-Only Hotspot / Wi-Fi Direct GO) và Client. Tuyệt đối không thực hiện I/O.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import parse_qsl, quote, urlsplit

from teleport.core.numbers import is_finite

DIRECT_URI_SCHEME = "teleport-direct"
DIRECT_URI_VERSION = "v1"
DEFAULT_DIRECT_PORT = 47474
DEFAULT_IDLE_TIMEOUT = 120.0
DEFAULT_CONNECT_TIMEOUT = 30.0

MAX_SSID_BYTES = 32
MIN_PASSPHRASE_LENGTH = 8
MAX_PASSPHRASE_LENGTH = 63

_HEX_RE = re.compile(r"^[0-9a-f]+$")
_BSSID_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")


class DirectLinkError(ValueError):
    """Dữ liệu điểm nối trực tiếp hoặc URI bàn giao không hợp lệ."""


class DirectLinkRole(StrEnum):
    """Vai trò hiện tại trong phiên kết nối trực tiếp."""

    NONE = "none"
    HOST = "host"
    CLIENT = "client"


class DirectLinkPhase(StrEnum):
    """Trạng thái vòng đời của một phiên kết nối trực tiếp."""

    IDLE = "idle"
    STARTING_HOST = "starting_host"
    HOSTING = "hosting"
    CONNECTING_CLIENT = "connecting_client"
    ACTIVE = "active"
    TEARING_DOWN = "tearing_down"


def _validate_ssid(ssid: str) -> str:
    if not isinstance(ssid, str) or not ssid:
        raise DirectLinkError("SSID không được để trống")
    if len(ssid.encode("utf-8")) > MAX_SSID_BYTES:
        raise DirectLinkError("SSID vượt quá 32 byte")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in ssid):
        raise DirectLinkError("SSID chứa ký tự điều khiển không hợp lệ")
    return ssid


def _validate_passphrase(passphrase: str) -> str:
    if not isinstance(passphrase, str):
        raise DirectLinkError("Mật khẩu Wi-Fi tạm phải là chuỗi")
    if not (MIN_PASSPHRASE_LENGTH <= len(passphrase) <= MAX_PASSPHRASE_LENGTH):
        raise DirectLinkError("Mật khẩu Wi-Fi tạm phải dài từ 8 đến 63 ký tự")
    if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in passphrase):
        raise DirectLinkError("Mật khẩu Wi-Fi tạm chỉ chấp nhận ký tự ASCII in được")
    return passphrase


def _validate_ipv4(ipv4: str) -> str:
    if not isinstance(ipv4, str) or not ipv4:
        raise DirectLinkError("Địa chỉ IPv4 không được để trống")
    try:
        addr = ipaddress.IPv4Address(ipv4)
    except ValueError as exc:
        raise DirectLinkError("Địa chỉ IPv4 không hợp lệ") from exc
    if addr.is_loopback or addr.is_multicast or addr.is_unspecified or addr.is_reserved:
        raise DirectLinkError("Địa chỉ IPv4 không dùng được cho kết nối trực tiếp")
    if not (addr.is_private or addr.is_link_local):
        raise DirectLinkError("Địa chỉ IPv4 phải thuộc dải mạng nội bộ")
    return str(addr)


def _validate_port(port: int) -> int:
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        raise DirectLinkError("Cổng TCP phải nằm trong khoảng 1..65535")
    return port


def _validate_hex_prefix(value: str, *, field_name: str, min_len: int, max_len: int = 64) -> str:
    if not value:
        return ""
    norm = value.lower()
    if not (min_len <= len(norm) <= max_len) or not _HEX_RE.match(norm):
        raise DirectLinkError(f"{field_name} phải là chuỗi hex dài {min_len}..{max_len} ký tự")
    return norm


def _validate_bssid(bssid: str) -> str:
    if not bssid:
        return ""
    norm = bssid.lower()
    if not _BSSID_RE.match(norm):
        raise DirectLinkError("BSSID phải có dạng aa:bb:cc:dd:ee:ff")
    return norm


@dataclass(frozen=True, slots=True)
class DirectEndpoint:
    """Thông số điểm nối Wi-Fi tạm thời (SoftAP / Wi-Fi Direct Group Owner)."""

    ssid: str
    passphrase: str
    ipv4: str
    port: int = DEFAULT_DIRECT_PORT
    device_id_prefix: str = ""
    cert_fingerprint_prefix: str = ""
    bssid: str = ""
    expires_at: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "ssid", _validate_ssid(self.ssid))
        object.__setattr__(self, "passphrase", _validate_passphrase(self.passphrase))
        object.__setattr__(self, "ipv4", _validate_ipv4(self.ipv4))
        object.__setattr__(self, "port", _validate_port(self.port))
        object.__setattr__(
            self,
            "device_id_prefix",
            _validate_hex_prefix(self.device_id_prefix, field_name="device_id_prefix", min_len=8),
        )
        object.__setattr__(
            self,
            "cert_fingerprint_prefix",
            _validate_hex_prefix(
                self.cert_fingerprint_prefix, field_name="cert_fingerprint_prefix", min_len=16
            ),
        )
        object.__setattr__(self, "bssid", _validate_bssid(self.bssid))
        if self.expires_at is not None:
            if not is_finite(self.expires_at) or self.expires_at < 0:
                raise DirectLinkError("Thời hạn expires_at phải là số không âm hữu hạn")
            object.__setattr__(self, "expires_at", float(self.expires_at))

    def is_expired(self, now_epoch: float) -> bool:
        """Kiểm tra điểm nối đã hết hạn theo đồng hồ epoch hay chưa."""
        if self.expires_at is None:
            return False
        if not is_finite(now_epoch):
            return True
        return now_epoch >= self.expires_at


def encode_direct_uri(endpoint: DirectEndpoint) -> str:
    """Đóng gói `DirectEndpoint` thành URI nhỏ gọn cho mã QR v4–v6 hoặc payload BLE."""
    parts: list[tuple[str, str]] = [
        ("s", endpoint.ssid),
        ("p", endpoint.passphrase),
        ("h", endpoint.ipv4),
        ("n", str(endpoint.port)),
    ]
    if endpoint.device_id_prefix:
        parts.append(("d", endpoint.device_id_prefix))
    if endpoint.cert_fingerprint_prefix:
        parts.append(("f", endpoint.cert_fingerprint_prefix))
    if endpoint.bssid:
        parts.append(("b", endpoint.bssid))
    if endpoint.expires_at is not None:
        parts.append(("e", str(int(endpoint.expires_at))))
    query = "&".join(f"{k}={quote(v, safe='')}" for k, v in parts)
    return f"{DIRECT_URI_SCHEME}://{DIRECT_URI_VERSION}?{query}"


def decode_direct_uri(uri: str) -> DirectEndpoint:
    """Giải mã và kiểm tra nghiêm ngặt URI `teleport-direct://v1?...`."""
    if not isinstance(uri, str) or not uri.strip():
        raise DirectLinkError("URI kết nối trực tiếp rỗng")
    parsed = urlsplit(uri.strip())
    if parsed.scheme.lower() != DIRECT_URI_SCHEME:
        raise DirectLinkError("Scheme URI không phải teleport-direct")
    if parsed.netloc.lower() != DIRECT_URI_VERSION:
        raise DirectLinkError("Phiên bản URI kết nối trực tiếp không được hỗ trợ")
    if parsed.path not in ("", "/") or parsed.fragment:
        raise DirectLinkError("Cấu trúc URI kết nối trực tiếp không hợp lệ")

    params: dict[str, str] = {}
    for key, value in parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=False):
        if key in params:
            raise DirectLinkError(f"Tham số lặp trong URI: {key}")
        params[key] = value

    missing = [k for k in ("s", "p", "h", "n") if k not in params]
    if missing:
        raise DirectLinkError(f"Thiếu tham số bắt buộc trong URI: {', '.join(missing)}")

    try:
        port = int(params["n"])
    except ValueError as exc:
        raise DirectLinkError("Cổng TCP trong URI không phải số nguyên") from exc

    expires_at: float | None = None
    if params.get("e"):
        try:
            expires_at = float(int(params["e"]))
        except ValueError as exc:
            raise DirectLinkError("Thời hạn trong URI không hợp lệ") from exc

    return DirectEndpoint(
        ssid=params["s"],
        passphrase=params["p"],
        ipv4=params["h"],
        port=port,
        device_id_prefix=params.get("d", ""),
        cert_fingerprint_prefix=params.get("f", ""),
        bssid=params.get("b", ""),
        expires_at=expires_at,
    )


@dataclass(frozen=True, slots=True)
class StartHostAction:
    """Yêu cầu tầng `net` bật SoftAP / Wi-Fi Direct Group Owner."""


@dataclass(frozen=True, slots=True)
class StopHostAction:
    """Yêu cầu tầng `net` tắt SoftAP / Wi-Fi Direct Group Owner."""

    reason: str


@dataclass(frozen=True, slots=True)
class ConnectClientAction:
    """Yêu cầu tầng `net` nối vào Wi-Fi tạm của máy Host."""

    endpoint: DirectEndpoint


@dataclass(frozen=True, slots=True)
class DisconnectClientAction:
    """Yêu cầu tầng `net` ngắt Wi-Fi tạm và khôi phục mạng cũ."""

    reason: str


DirectLinkAction = StartHostAction | StopHostAction | ConnectClientAction | DisconnectClientAction


class DirectLinkSession:
    """Máy trạng thái sans-IO điều phối vòng đời kết nối trực tiếp.

    Bảo đảm:
    - Mỗi thời điểm chỉ chạy một vai trò (`HOST` hoặc `CLIENT`).
    - Tự phát lệnh tắt SoftAP khi không có peer nối trong `idle_timeout` (mặc định 120s).
    - Tự phát lệnh ngắt Client nếu quá `connect_timeout` mà chưa vào được mạng/TCP.
    """

    def __init__(self) -> None:
        self._role: DirectLinkRole = DirectLinkRole.NONE
        self._phase: DirectLinkPhase = DirectLinkPhase.IDLE
        self._endpoint: DirectEndpoint | None = None
        self._deadline: float | None = None
        self._idle_timeout: float = DEFAULT_IDLE_TIMEOUT

    @property
    def role(self) -> DirectLinkRole:
        return self._role

    @property
    def phase(self) -> DirectLinkPhase:
        return self._phase

    @property
    def endpoint(self) -> DirectEndpoint | None:
        return self._endpoint

    def next_deadline(self) -> float | None:
        """Mốc monotonic tiếp theo cần gọi `tick(now)`, hoặc `None` nếu không hẹn."""
        return self._deadline

    def start_host(
        self,
        now: float,
        *,
        idle_timeout: float = DEFAULT_IDLE_TIMEOUT,
    ) -> list[DirectLinkAction]:
        """Chuyển sang trạng thái khởi tạo Host. Chỉ gọi khi đang `IDLE`."""
        if not is_finite(now) or not is_finite(idle_timeout) or idle_timeout <= 0:
            raise DirectLinkError("Tham số thời gian không hợp lệ")
        if self._phase is not DirectLinkPhase.IDLE:
            raise DirectLinkError(f"Không thể bật Host khi đang ở trạng thái {self._phase.value}")
        self._role = DirectLinkRole.HOST
        self._phase = DirectLinkPhase.STARTING_HOST
        self._endpoint = None
        self._idle_timeout = float(idle_timeout)
        self._deadline = now + self._idle_timeout
        return [StartHostAction()]

    def host_started(self, endpoint: DirectEndpoint, now: float) -> list[DirectLinkAction]:
        """Ghi nhận SoftAP đã lên thành công và bắt đầu đếm ngược chờ máy khách."""
        if not is_finite(now):
            raise DirectLinkError("Mốc thời gian now không hợp lệ")
        if self._phase is not DirectLinkPhase.STARTING_HOST:
            return []
        self._phase = DirectLinkPhase.HOSTING
        self._endpoint = endpoint
        self._deadline = now + self._idle_timeout
        return []

    def host_failed(self) -> list[DirectLinkAction]:
        """SoftAP khởi tạo thất bại: đưa phiên về `IDLE`."""
        if self._role is not DirectLinkRole.HOST:
            return []
        self._reset()
        return []

    def start_client(
        self,
        endpoint: DirectEndpoint,
        now: float,
        *,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    ) -> list[DirectLinkAction]:
        """Bắt đầu nối Client vào Wi-Fi tạm của máy Host."""
        if not is_finite(now) or not is_finite(connect_timeout) or connect_timeout <= 0:
            raise DirectLinkError("Tham số thời gian không hợp lệ")
        if self._phase is not DirectLinkPhase.IDLE:
            raise DirectLinkError(f"Không thể nối Client khi đang ở trạng thái {self._phase.value}")
        self._role = DirectLinkRole.CLIENT
        self._phase = DirectLinkPhase.CONNECTING_CLIENT
        self._endpoint = endpoint
        self._deadline = now + float(connect_timeout)
        return [ConnectClientAction(endpoint=endpoint)]

    def peer_connected(self) -> list[DirectLinkAction]:
        """Đánh dấu đã có phiên TCP+mTLS hoạt động trên đường trực tiếp (tạm dừng đếm ngược)."""
        if self._phase in (DirectLinkPhase.HOSTING, DirectLinkPhase.CONNECTING_CLIENT):
            self._phase = DirectLinkPhase.ACTIVE
            self._deadline = None
        return []

    def peer_disconnected(self, now: float) -> list[DirectLinkAction]:
        """Peer ngắt kết nối: Host quay lại chờ với hạn idle mới; Client giữ nguyên tới khi dừng."""
        if not is_finite(now):
            raise DirectLinkError("Mốc thời gian now không hợp lệ")
        if self._phase is not DirectLinkPhase.ACTIVE:
            return []
        if self._role is DirectLinkRole.HOST:
            self._phase = DirectLinkPhase.HOSTING
            self._deadline = now + self._idle_timeout
        return []

    def stop(self, reason: str = "user") -> list[DirectLinkAction]:
        """Yêu cầu dừng phiên kết nối trực tiếp hiện tại."""
        if self._phase in (DirectLinkPhase.IDLE, DirectLinkPhase.TEARING_DOWN):
            return []
        role = self._role
        self._phase = DirectLinkPhase.TEARING_DOWN
        self._deadline = None
        if role is DirectLinkRole.HOST:
            return [StopHostAction(reason=reason)]
        if role is DirectLinkRole.CLIENT:
            return [DisconnectClientAction(reason=reason)]
        self._reset()
        return []

    def stopped(self) -> None:
        """Hoàn tất dọn dẹp tầng `net`, đưa phiên về `IDLE`."""
        self._reset()

    def tick(self, now: float) -> list[DirectLinkAction]:
        """Kiểm tra hạn chờ; nếu hết hạn thì tự phát lệnh dừng an toàn."""
        if not is_finite(now):
            raise DirectLinkError("Mốc thời gian now không hợp lệ")
        if self._deadline is None or now < self._deadline:
            return []
        return self.stop(reason="timeout")

    def _reset(self) -> None:
        self._role = DirectLinkRole.NONE
        self._phase = DirectLinkPhase.IDLE
        self._endpoint = None
        self._deadline = None
