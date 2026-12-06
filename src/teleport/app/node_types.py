"""Các kiểu sự kiện, ngoại lệ, tùy chọn và bản chụp công khai cho `teleport.app.node`."""

from __future__ import annotations

import dataclasses
import errno
import ipaddress
import math
import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Final

from teleport import paths
from teleport.app.devices import DeviceView
from teleport.app.settings import Settings
from teleport.app.storage import ReceiveDir, TempKind
from teleport.core.discovery import PROBE_INTERVAL, RESOLVE_TIMEOUT
from teleport.core.links import ConnectResult
from teleport.net.discovery import PROBE_TICK
from teleport.trust.store import TrustedDevice

_MAX_INTERFACES = 16
_TRANSFER_QUERY_RE = re.compile(r"^[0-9a-f]{4,32}$")


class ReceiveDirChoice(Enum):
    """Giá trị đặc biệt của `Node(receive_dir=...)`."""

    SAVED = "saved"


class _Unset(Enum):
    UNSET = "unset"


_UNSET: Final = _Unset.UNSET  # `set_ui_preferences`: trường không đổi


class ConfigDirError(Exception):
    """Không dùng được thư mục cấu hình; `__cause__` là OSError gốc."""

    def __init__(self, path: Path, error: OSError) -> None:
        super().__init__(f"{path}: {error}")
        self.path = path
        self.error = error


class DiscoveryUnavailable(Exception):
    """Không bật được khám phá mDNS; `__cause__` là lỗi gốc."""


class ReceiveDirUnavailable(Exception):
    """Không mở được thư mục nhận (`path`); `__cause__` là lỗi gốc."""

    def __init__(self, path: Path) -> None:
        super().__init__("không mở được thư mục nhận")
        self.path = path


def _check_ipv4_list(name: str, value: object) -> tuple[str, ...] | None:
    """None, hoặc dãy (không phải chuỗi) 1–16 IPv4 dạng chấm viết chuẩn."""
    if value is None:
        return None
    if isinstance(value, str | bytes) or not isinstance(value, Iterable):
        raise ValueError(f"{name} phải là một dãy địa chỉ IPv4, không phải một chuỗi")
    items = tuple(value)
    if not 1 <= len(items) <= _MAX_INTERFACES:
        raise ValueError(f"{name} phải có 1–{_MAX_INTERFACES} địa chỉ")
    for item in items:
        if not isinstance(item, str):
            raise ValueError(f"{name}: địa chỉ phải là chuỗi IPv4 dạng chấm")
        try:
            canonical = str(ipaddress.IPv4Address(item))
        except ValueError as e:
            raise ValueError(f"{name}: địa chỉ phải là IPv4 dạng chấm: {item!r}") from e
        if canonical != item:
            raise ValueError(f"{name}: địa chỉ phải là IPv4 dạng chấm: {item!r}")
    return items


def _check_seconds(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{name} phải là số giây")
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} phải là số hữu hạn > 0")
    return float(value)


@dataclass(frozen=True, slots=True)
class MdnsOptions:
    """Cách node dùng mDNS (protocol §8). Tham số sai → ValueError / TypeError."""

    advertise: bool = True
    interfaces: tuple[str, ...] | None = None
    advertise_addresses: tuple[str, ...] | None = None
    probe_interval: float = PROBE_INTERVAL
    resolve_timeout: float = RESOLVE_TIMEOUT
    probe_tick: float = PROBE_TICK

    def __post_init__(self) -> None:
        if type(self.advertise) is not bool:
            raise TypeError("advertise phải là bool")
        object.__setattr__(self, "interfaces", _check_ipv4_list("interfaces", self.interfaces))
        object.__setattr__(
            self, "advertise_addresses", _check_ipv4_list("advertise_addresses", self.advertise_addresses)
        )
        for name in ("probe_interval", "resolve_timeout", "probe_tick"):
            object.__setattr__(self, name, _check_seconds(name, getattr(self, name)))


# ---- Sự kiện cho giao diện -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DeviceOnline:
    """mDNS vừa thấy một thiết bị."""

    device: DeviceView


@dataclass(frozen=True, slots=True)
class DeviceOffline:
    """Thiết bị rời mạng (mDNS); `device.online` là False, không có địa chỉ, cổng."""

    device: DeviceView


@dataclass(frozen=True, slots=True)
class DeviceConnected:
    """Đã có kết nối điều khiển tới thiết bị (đổi kết nối thì không báo lại)."""

    device: DeviceView
    outgoing: bool


@dataclass(frozen=True, slots=True)
class DeviceDisconnected:
    """Mất kết nối điều khiển tới thiết bị."""

    device: DeviceView


@dataclass(frozen=True, slots=True)
class ConnectFailed:
    """Không kết nối được tới thiết bị đã ghép đôi (mỗi loại lỗi báo một lần, xem `core.links`)."""

    device: DeviceView
    result: ConnectResult
    from_hint: bool = False
    address: str | None = None
    port: int | None = None
    actual_device_id: str | None = None
    actual_name: str | None = None


@dataclass(frozen=True, slots=True)
class DeviceRenamed:
    """Máy đã ghép đôi đổi tên: tên mới đã ghi vào `trusted.json`."""

    device: DeviceView
    old_name: str


@dataclass(frozen=True, slots=True)
class ChatTextReceived:
    """Tin nhắn văn bản trực tiếp vừa nhận trên kết nối điều khiển của máy đã ghép đôi."""

    device_id: str
    msg_id: str
    text: str = field(repr=False)


NodeEvent = (
    DeviceOnline
    | DeviceOffline
    | DeviceConnected
    | DeviceDisconnected
    | ConnectFailed
    | DeviceRenamed
    | ChatTextReceived
)


@dataclass(frozen=True, slots=True)
class ScanResult:
    """Kết quả `scan_devices` (`teleport list`)."""

    device_id: str
    name: str
    port: int
    devices: tuple[DeviceView, ...]


@dataclass(frozen=True, slots=True)
class PendingTransfer:
    """Một lượt nhận dở đang nằm trên đĩa (đọc offline từ `.teleport`)."""

    transfer_id: str
    device_id: str
    device_name: str
    files_total: int
    files_done: int
    bytes_done: int
    total_bytes: int
    last_activity: float | None = None


class TransferNotFound(Exception):
    """Không tìm thấy lượt truyền nào khớp với mã lượt."""

    def __init__(self, query: str) -> None:
        self.query = query
        super().__init__(f"không tìm thấy lượt truyền khớp {query!r}")


class AmbiguousTransfer(Exception):
    """Có nhiều hơn một lượt truyền khớp với tiền tố mã lượt."""

    def __init__(self, query: str, matches: Sequence[str] = ()) -> None:
        self.query = query
        self.matches = tuple(matches)
        super().__init__(f"nhiều lượt truyền khớp {query!r}")


def _mentions_device(settings: Settings, device_id: str) -> bool:
    """`settings` có gì của `device_id` phải bỏ khi hủy ghép đôi."""
    return (
        device_id in settings.devices
        or settings.last_conversation == device_id
        or any(w.device_id == device_id for w in settings.watch_portals)
    )


def _normalize_transfer_query(query: str) -> str:
    if not isinstance(query, str):
        raise ValueError("mã lượt phải là chuỗi")
    normalized = query.strip().lower()
    if not _TRANSFER_QUERY_RE.fullmatch(normalized):
        raise ValueError("mã lượt phải gồm ít nhất 4 ký tự hex (0-9, a-f)")
    return normalized


def _resolve_offline_receive_dir(settings: Settings, receive_dir: Path | None) -> Path:
    if receive_dir is not None:
        return Path(receive_dir)
    if settings.receive_dir is not None:
        return Path(settings.receive_dir)
    return paths.default_receive_dir()


def _scan_pending_in_dir(
    rd: ReceiveDir, own_device_id: str, trusted_devices: Sequence[TrustedDevice]
) -> list[PendingTransfer]:
    trusted_by_id = {d.device_id: d for d in trusted_devices}
    scans = rd.scan_temps(own_device_id, trusted_by_id.keys())
    items: list[PendingTransfer] = []
    for scan in scans:
        if scan.kind is not TempKind.RUNNING or scan.record is None:
            continue
        record = scan.record
        files = record.offer.files
        files_total = len(files)
        files_done = record.verified
        bytes_done = sum(f.size for f in files[:files_done])
        total_bytes = sum(f.size for f in files)
        trusted = trusted_by_id.get(record.sender)
        device_name = trusted.name if trusted is not None else record.sender[:8]
        items.append(
            PendingTransfer(
                transfer_id=scan.transfer_id,
                device_id=record.sender,
                device_name=device_name,
                files_total=files_total,
                files_done=files_done,
                bytes_done=bytes_done,
                total_bytes=total_bytes,
                last_activity=scan.last_activity,
            )
        )
    return items


def _check_existing_config_dir(config_dir: Path) -> bool:
    """Trả False nếu `config_dir` chưa tồn tại; ném `ConfigDirError` nếu tồn tại mà không phải thư mục."""
    try:
        if not config_dir.exists():
            return False
        if not config_dir.is_dir():
            code = errno.ENOTDIR
            raise ConfigDirError(config_dir, NotADirectoryError(code, os.strerror(code), str(config_dir)))
    except OSError as e:
        raise ConfigDirError(config_dir, e) from e
    return True


def _ignore(_: object) -> None:
    return None


def _gone_view(view: DeviceView) -> DeviceView:
    """View cuối của một thiết bị chưa ghép đôi vừa rời khỏi registry: bỏ mọi thứ mDNS báo."""
    return dataclasses.replace(view, os=None, online=False, connected=False, addresses=(), port=None)
