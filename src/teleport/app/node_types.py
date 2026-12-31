"""Hằng số, ngoại lệ, sự kiện và kiểu dữ liệu cho `teleport.app.node`."""

from __future__ import annotations

import dataclasses
import ipaddress
import math
import platform
import re
import socket
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Final

from teleport.app import clipboard as app_clipboard
from teleport.app import pairing as app_pairing
from teleport.app import transfers as app_transfers
from teleport.app.devices import DeviceView
from teleport.core.diagnostics import NetworkDiagnosis
from teleport.core.discovery import PROBE_INTERVAL, RESOLVE_TIMEOUT
from teleport.core.links import ConnectResult
from teleport.core.messages import validate_device_name, validate_os
from teleport.net import connection as net_connection
from teleport.net.connection import ConnectError, IdentityMismatch, Rejected, Unreachable, VersionMismatch
from teleport.net.discovery import PROBE_TICK
from teleport.trust.identity import Identity

LOCK_TIMEOUT = 2.0  # chờ node.lock (khóa của tiến trình vừa chết có thể chưa được nhả, nhất là Windows)
UNPAIR_CLOSE_TIMEOUT = 1.0  # unpair chờ đóng kết nối của máy bị hủy
NETWORK_CHECK_INTERVAL = 5.0  # giây giữa hai lần đọc địa chỉ + đồng hồ
MDNS_RETRY_BASE = 5.0  # giây: lịch giãn nhịp khi mDNS lỗi liên tiếp lúc mạng không đổi
MDNS_RETRY_MAX = 300.0  # giây: trần giữa hai lần thử lại mDNS khi bị mạng/tường lửa chặn
SCAN_TIMEOUT = 3.0  # mặc định của scan_devices / teleport list
MAX_SCAN_TIMEOUT = 60.0
MDNS_CLOSE_ALLOWANCE = 2.0  # close(): chờ đóng mỗi instance mDNS (goodbye, socket) tối đa; còn lại chạy nền
PEER_RENAME_MIN_INTERVAL = 30.0  # giây tối thiểu giữa hai lần ghi tên mới của cùng một máy đã ghép đôi
ADDRESS_SAVE_MIN_INTERVAL = 30.0  # giây tối thiểu giữa hai lần ghi địa chỉ mới của cùng một máy đã ghép đôi
_wall_clock = time.time  # test patch để giả máy thức dậy
_mono_clock = time.monotonic
# DEFAULT_PORT import từ teleport.net.connection; Node đọc qua biến toàn cục của module này
# (test patch `teleport.app.node.DEFAULT_PORT`). Tương tự, `MdnsDiscovery`, `open_control`
# và `net_discovery.local_ipv4_addresses` được gọi qua tên toàn cục (test thay được).

_ANY_HOST = "0.0.0.0"
_TASK_NAME = "teleport.node"
_OS_NAMES = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}
_OS_STRIP_RE = re.compile(r"[^a-z0-9_]")
_LOCAL_SUFFIX = ".local"
_MAX_INTERFACES = 16
# Số instance mDNS tối đa lúc `close()`: instance đang dùng + một instance cũ đang đóng dở
# (`_restart_mdns` bị hủy giữa chừng; lỗi khi đóng làm task theo dõi mạng dừng, nên không có thêm).
_MAX_MDNS_INSTANCES = 2

_CONNECT_RESULTS: tuple[tuple[type[ConnectError], ConnectResult], ...] = (
    (Unreachable, ConnectResult.UNREACHABLE),
    (Rejected, ConnectResult.REJECTED),
    (IdentityMismatch, ConnectResult.IDENTITY_MISMATCH),
    (VersionMismatch, ConnectResult.VERSION_MISMATCH),
)


class ReceiveDirChoice(Enum):
    """Giá trị đặc biệt của `Node(receive_dir=...)`."""

    # Thư mục nhận đã lưu (`settings.receive_dir`); chưa lưu thì `paths.default_receive_dir()`.
    # Không mở được thì node vẫn chạy mà không nhận file (`Node.receive_dir_error`).
    SAVED = "saved"


class _Unset(Enum):
    UNSET = "unset"


_UNSET: Final = _Unset.UNSET  # `set_ui_preferences`: trường không đổi


def device_os() -> str:
    """Tên hệ điều hành cho `hello.os`: `windows`, `macos`, `linux`, hoặc tên khác đã làm sạch."""
    system = platform.system()
    value = _OS_NAMES.get(system)
    if value is None:
        value = _OS_STRIP_RE.sub("", system.lower())[:16] or "unknown"
    return validate_os(value)


def _hostname() -> str:
    """Hostname như `platform.node()` (cùng `socket.gethostname()`, lỗi → chuỗi rỗng) nhưng không qua
    `platform.uname()`: trên Windows (Python 3.12+) lần gọi `uname()` đầu tiên truy vấn WMI qua COM,
    mất hàng chục tới hàng trăm ms, mà màn “Bắt đầu” gọi trên thread Qt. Seam cấp module cho test."""
    try:
        return socket.gethostname()
    except OSError:
        return ""


def default_device_name(identity: Identity) -> str:
    """Tên thiết bị mặc định: hostname (bỏ đuôi `.local`), không dùng được thì `Teleport-<4 ký tự mã>`."""
    import teleport.app.node as _node

    raw = _node._hostname().strip()
    if raw[-len(_LOCAL_SUFFIX) :].lower() == _LOCAL_SUFFIX:
        raw = raw[: -len(_LOCAL_SUFFIX)]
    try:
        return validate_device_name(raw)
    except ValueError:
        return f"Teleport-{identity.device_id[:4]}"


class ConfigDirError(Exception):
    """Không dùng được thư mục cấu hình (tạo thư mục, lấy khóa, đọc/ghi file); `__cause__` là OSError gốc."""

    def __init__(self, path: Path, error: OSError) -> None:
        super().__init__(f"{path}: {error}")
        self.path = path
        self.error = error


class DiscoveryUnavailable(Exception):
    """Không bật được khám phá mDNS; `__cause__` là lỗi gốc (OSError, DiscoveryError…)."""


class ReceiveDirUnavailable(Exception):
    """Không mở được thư mục nhận (`path`); `__cause__` là lỗi gốc.

    Lỗi gốc: `UnsafeReceiveDirError` (liên kết hay sai chủ trong cây `.teleport`),
    `PathTooLongError`, OSError (không tạo được, không phải thư mục…), `DiskTimeout`.
    """

    def __init__(self, path: Path) -> None:
        super().__init__("không mở được thư mục nhận")
        self.path = path


# ---- Tùy chọn mDNS -------------------------------------------------------------------------


def _check_ipv4_list(name: str, value: object) -> tuple[str, ...] | None:
    """None, hoặc dãy (không phải chuỗi) 1–16 địa chỉ IPv4/IPv6 viết chuẩn."""
    if value is None:
        return None
    if isinstance(value, str | bytes) or not isinstance(value, Iterable):
        raise ValueError(f"{name} phải là một dãy địa chỉ IP, không phải một chuỗi")
    items = tuple(value)
    if not 1 <= len(items) <= _MAX_INTERFACES:
        raise ValueError(f"{name} phải có 1–{_MAX_INTERFACES} địa chỉ")
    for item in items:
        if not isinstance(item, str):
            raise ValueError(f"{name}: địa chỉ phải là chuỗi IPv4 hoặc IPv6")
        ip_part = item.split("%", 1)[0]
        try:
            addr = ipaddress.ip_address(ip_part)
        except ValueError as e:
            raise ValueError(f"{name}: địa chỉ phải là IPv4 hoặc IPv6 viết chuẩn: {item!r}") from e
        if str(addr) != ip_part:
            raise ValueError(f"{name}: địa chỉ phải là IPv4 hoặc IPv6 viết chuẩn: {item!r}")
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
            raise ValueError(f"{name}: không dùng IPv4-mapped IPv6: {item!r}")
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

    advertise: bool = True  # quảng bá máy này (False: chỉ duyệt)
    interfaces: tuple[str, ...] | None = None  # None = mọi card; test: ("127.0.0.1",)
    advertise_addresses: tuple[str, ...] | None = None  # None = tự chọn + theo dõi đổi địa chỉ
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
    outgoing: bool  # True: máy này mở


@dataclass(frozen=True, slots=True)
class DeviceDisconnected:
    """Mất kết nối điều khiển tới thiết bị."""

    device: DeviceView


@dataclass(frozen=True, slots=True)
class ConnectFailed:
    """Không kết nối được tới thiết bị đã ghép đôi (mỗi loại lỗi báo một lần, xem `core.links`)."""

    device: DeviceView
    result: ConnectResult  # không bao giờ OK
    # Lỗi của lần thử tới địa chỉ người dùng vừa đưa (`connect_hint` / `connect_address`). Có thể tới
    # sau khi `connect_address` đã trả UNREACHABLE vì hết giờ: bên gọi bỏ qua nếu không còn chờ.
    from_hint: bool = False
    address: str | None = None
    port: int | None = None
    actual_device_id: str | None = None
    actual_name: str | None = None
    diagnosis: NetworkDiagnosis = NetworkDiagnosis.NONE


@dataclass(frozen=True, slots=True)
class DeviceRenamed:
    """Máy đã ghép đôi đổi tên: tên mới (theo `hello` đã xác thực) đã ghi vào `trusted.json`."""

    device: DeviceView  # view với tên mới
    old_name: str


@dataclass(frozen=True, slots=True)
class ChatTextReceived:
    """Tin nhắn văn bản trực tiếp vừa nhận trên kết nối điều khiển của máy đã ghép đôi."""

    device_id: str
    msg_id: str
    text: str = field(repr=False)  # N9: repr/log không lộ nội dung


@dataclass(frozen=True, slots=True)
class ChatTextStatusChanged:
    """Trạng thái giao của một tin nhắn chiều gửi đã đổi (ví dụ `queued` → `sent` / `failed`)."""

    device_id: str
    msg_id: str
    status: str


NodeEvent = (
    DeviceOnline
    | DeviceOffline
    | DeviceConnected
    | DeviceDisconnected
    | ConnectFailed
    | DeviceRenamed
    | ChatTextReceived
    | ChatTextStatusChanged
)


@dataclass(frozen=True, slots=True)
class ScanResult:
    """Kết quả `scan_devices` (`teleport list`)."""

    device_id: str  # máy này
    name: str  # Settings.load().name or default_device_name(identity)
    port: int  # Settings.load().port or DEFAULT_PORT
    devices: tuple[DeviceView, ...]  # thấy qua mDNS + thiết bị tin cậy không thấy; connected luôn False


def close_time_limit() -> float:
    """Trần thời gian (giây) của `Node.close()`, tính từ các hằng đọc lúc gọi (docs/architecture.md mục 5).

    Cộng các bước có hạn của `close()`: chờ mảnh clipboard đang gửi dở (`CLIP_CLOSE_WAIT`); chờ
    đẩy `cancel` (`CANCEL_FLUSH_TIMEOUT`); đóng ghép đôi
    (`CLOSE_SESSIONS_TIMEOUT` + `ABORT_ON_CANCEL_TIMEOUT` + 1); đóng mDNS (`MDNS_CLOSE_ALLOWANCE`
    mỗi instance, tối đa hai instance); `Listener.close` (2 × `CLOSE_TIMEOUT` + 1); chờ task nền
    (`CLOSE_TIMEOUT` + 1); chờ đĩa (`CLOSE_DISK_WAIT`); xả bia mộ và lịch sử, song song
    (`TOMBSTONE_FLUSH_TIMEOUT`).
    Thread đĩa treo không kéo dài thêm (daemon).
    """
    import teleport.app.node as _node

    return (
        app_clipboard.CLIP_CLOSE_WAIT
        + app_transfers.CANCEL_FLUSH_TIMEOUT
        + app_pairing.CLOSE_SESSIONS_TIMEOUT
        + app_pairing.ABORT_ON_CANCEL_TIMEOUT
        + 1
        + _MAX_MDNS_INSTANCES * _node.MDNS_CLOSE_ALLOWANCE
        + 2 * net_connection.CLOSE_TIMEOUT
        + 1
        + net_connection.CLOSE_TIMEOUT
        + 1
        + app_transfers.CLOSE_DISK_WAIT
        + app_transfers.TOMBSTONE_FLUSH_TIMEOUT
    )


_TRANSFER_QUERY_RE = re.compile(r"^[0-9a-f]{4,32}$")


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


def _ignore(_: object) -> None:
    return None


def _gone_view(view: DeviceView) -> DeviceView:
    """View cuối của một thiết bị chưa ghép đôi vừa rời khỏi registry: bỏ mọi thứ mDNS báo."""
    return dataclasses.replace(view, os=None, online=False, connected=False, addresses=(), port=None)
