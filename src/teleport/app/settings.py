"""Cài đặt của node: `<config_dir>/settings.json`.

Định dạng file và luật từng trường ở docs/architecture.md mục 4. Chỉ ghi các trường khác
mặc định; mọi khóa lạ (cấp ngoài cùng và trong từng mục thiết bị) được giữ nguyên khi ghi lại,
để bản cũ không xóa dữ liệu của bản mới. File hỏng không chặn app: dùng giá trị mặc định, và
bản gốc được chép sang `settings.json.bak` trước khi bị ghi đè. Trường sai kiểu hay sai giá trị
chỉ làm mất đúng trường đó (WARNING nêu tên trường).

Cài đặt theo thiết bị (`devices`, khóa là `device_id`) chỉ có hiệu lực với thiết bị đang tin cậy:
`Node` trả mặc định cho thiết bị khác và bỏ mục của chúng mỗi lần ghi (`pruned`); `last_conversation`
cũng vậy.

Nhớ trạng thái cửa sổ (`window`, `last_conversation`, `tray_hint_shown`) do giao diện ghi. `window`
(`WindowGeometry`) là một object được ghi đè nguyên khối: khóa lạ bên trong không được giữ, và một
khóa sai làm mất cả `window`.

Không bao giờ ghi nội dung file vào log (mvp N9): chỉ ghi đường dẫn, tên trường và loại lỗi.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

from teleport.atomic import write_atomic
from teleport.core import ratelimit
from teleport.core.messages import validate_device_id, validate_device_name
from teleport.core.routing import (
    MAX_ROUTING_RULES,
    RoutingRule,
    routing_rule_from_dict,
    routing_rule_to_dict,
)
from teleport.core.sync import MAX_SYNC_PAIRS, SyncPairRule
from teleport.core.watch import (
    MAX_WATCH_PORTALS,
    WatchPortalRule,
    watch_portal_from_dict,
    watch_portal_to_dict,
)

SETTINGS_FILE = "settings.json"
BACKUP_FILE = "settings.json.bak"
SETTINGS_VERSION = 1
MAX_SETTINGS_SIZE = 1024 * 1024  # lớn hơn → coi là hỏng, không đọc vào RAM
MIN_RATE_LIMIT = ratelimit.CHUNK_SIZE  # = `app.transfers.MIN_RATE_LIMIT`
MAX_RATE_LIMIT = 2**53 - 1  # số nguyên lớn nhất JSON giữ chính xác
MIN_RETENTION_DAYS = 1
MAX_RETENTION_DAYS = 365
MAX_RECEIVE_DIR_LEN = 32767  # ký tự; trần đường dẫn dài của Windows
MAX_WINDOW_COORD = 100_000  # |x|, |y| tối đa của `WindowGeometry` (pixel logic)
MAX_WINDOW_SIZE = 100_000  # rộng/cao tối đa của `WindowGeometry`
MAX_SCREEN_NAME_LEN = 256  # ký tự; `QScreen.name()`
MIN_DPR = 0.25  # tỉ lệ điểm ảnh (`devicePixelRatio`) hợp lệ của `WindowGeometry`
MAX_DPR = 16.0
RADAR_VIEWS = ("radar", "list")
THEMES = ("light", "dark")  # chế độ màu ép; None = theo hệ điều hành
SOUND_MODES = ("off", "notify", "full")  # chế độ âm thanh; None = mặc định (full)
MIN_SOUND_VOLUME = 0
MAX_SOUND_VOLUME = 100
# Mã màu nhấn: chỉ kiểm dạng (`app` không biết bảng màu của `ui`); mã lạ đúng dạng được giữ nguyên.
ACCENT_RE = re.compile(r"[a-z][a-z0-9_]{0,31}", re.ASCII)

_LANGUAGE_RE = re.compile(r"[a-z]{2,3}(_[A-Z]{2})?", re.ASCII)  # như `ui/i18n.py`: `vi`, `vi_VN`

# Khóa cấp ngoài cùng do `Settings` quản lý (không được nằm trong `extra`).
_FIELDS = (
    "port",
    "name",
    "receive_dir",
    "create_subfolder",
    "delta_sync",
    "routing_rules",
    "watch_portals",
    "sync_pairs",
    "visible",
    "stealth",
    "rate_limit",
    "temp_retention_days",
    "language",
    "autostart",
    "first_run_done",
    "radar_view",
    "theme",
    "accent",
    "sound_mode",
    "sound_volume",
    "auto_dismiss_notices",
    "tray_notifications",
    "floating_bubble",
    "floating_bubble_pos",
    "floating_bubble_device",
    "onboarding_dismissed",
    "window",
    "last_conversation",
    "tray_hint_shown",
    "devices",
)
_DEVICE_FIELDS = ("ask_before_receive", "clipboard", "receive_dir", "pinned", "nickname")
_WINDOW_REQUIRED = ("x", "y", "width", "height")
_WINDOW_OPTIONAL = ("maximized", "screen", "dpr")

log = logging.getLogger(__name__)


class SettingsSaveError(Exception):
    """Không ghi được `settings.json`; `__cause__` là OSError, ValueError, TypeError hoặc RecursionError."""


def _valid_port(value: object) -> bool:
    # bool là lớp con của int: bị từ chối.
    return type(value) is int and 1 <= value <= 65535


def _check_extra(extra: object, reserved: Iterable[str]) -> dict[str, Any]:
    if not isinstance(extra, Mapping):
        raise ValueError("extra phải là mapping")
    copy = dict(extra)
    if any(not isinstance(key, str) for key in copy):
        raise ValueError("khóa của extra phải là chuỗi")
    for key in reserved:
        if key in copy:
            raise ValueError(f'extra không được chứa khóa "{key}"')
    return copy


# ---- Kiểm từng trường (dùng chung cho constructor và `load`) ---------------------------------
# Mỗi hàm: giá trị hợp lệ → trả lại nó; sai → ValueError/TypeError. None luôn hợp lệ (= mặc định).


def _check_name(value: object) -> str | None:
    return None if value is None else validate_device_name(value)


def _check_receive_dir(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("receive_dir phải là chuỗi")
    if "\x00" in value or len(value) > MAX_RECEIVE_DIR_LEN or not os.path.isabs(value):
        raise ValueError(
            f"receive_dir phải là đường dẫn tuyệt đối, không có NUL, ≤ {MAX_RECEIVE_DIR_LEN} ký tự"
        )
    return value


def _check_bool(name: str, value: object) -> bool:
    if type(value) is not bool:
        raise TypeError(f"{name} phải là bool")
    return value


def _check_rate_limit(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int:
        raise TypeError("rate_limit phải là None hoặc số nguyên")
    if not MIN_RATE_LIMIT <= value <= MAX_RATE_LIMIT:
        raise ValueError(f"rate_limit phải trong {MIN_RATE_LIMIT}–{MAX_RATE_LIMIT} byte/giây")
    return value


def _check_retention(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int:
        raise TypeError("temp_retention_days phải là None hoặc số nguyên")
    if not MIN_RETENTION_DAYS <= value <= MAX_RETENTION_DAYS:
        raise ValueError(f"temp_retention_days phải trong {MIN_RETENTION_DAYS}–{MAX_RETENTION_DAYS}")
    return value


def _check_language(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("language phải là None hoặc chuỗi")
    if not _LANGUAGE_RE.fullmatch(value):
        raise ValueError("language phải có dạng `vi` hoặc `vi_VN`")
    return value


def _check_radar_view(value: object) -> str | None:
    if value is None:
        return None
    if value not in RADAR_VIEWS or not isinstance(value, str):
        raise ValueError(f"radar_view phải là None hoặc một trong {RADAR_VIEWS}")
    return value


def _check_theme(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("theme phải là None hoặc chuỗi")
    if value not in THEMES:
        raise ValueError(f"theme phải là None hoặc một trong {THEMES}")
    return value


def _check_accent(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("accent phải là None hoặc chuỗi")
    if not ACCENT_RE.fullmatch(value):
        raise ValueError("accent phải có dạng chữ thường, số, `_`, bắt đầu bằng chữ, ≤ 32 ký tự")
    return value


def _check_sound_mode(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("sound_mode phải là None hoặc chuỗi")
    if value not in SOUND_MODES:
        raise ValueError(f"sound_mode phải là None hoặc một trong {SOUND_MODES}")
    return value


def _check_sound_volume(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is not int:
        raise TypeError("sound_volume phải là None hoặc số nguyên")
    if not MIN_SOUND_VOLUME <= value <= MAX_SOUND_VOLUME:
        raise ValueError(f"sound_volume phải trong {MIN_SOUND_VOLUME}–{MAX_SOUND_VOLUME}")
    return value


def _check_last_conversation(value: object) -> str | None:
    # MessageError là ValueError.
    return None if value is None else validate_device_id(value)


def _check_floating_bubble_pos(value: object) -> tuple[int, int] | None:
    if value is None:
        return None
    if not isinstance(value, list | tuple):
        raise TypeError("floating_bubble_pos phải là None hoặc cặp tọa độ [x, y]")
    if len(value) != 2:
        raise ValueError("floating_bubble_pos phải có đúng 2 phần tử [x, y]")
    x, y = value
    if type(x) is not int or type(y) is not int:
        raise TypeError("tọa độ floating_bubble_pos phải là số nguyên")
    if abs(x) > MAX_WINDOW_COORD or abs(y) > MAX_WINDOW_COORD:
        raise ValueError(f"tọa độ floating_bubble_pos vượt quá ±{MAX_WINDOW_COORD}")
    return (x, y)


_CHECKS: dict[str, Any] = {
    "name": _check_name,
    "receive_dir": _check_receive_dir,
    "create_subfolder": lambda v: _check_bool("create_subfolder", v),
    "delta_sync": lambda v: _check_bool("delta_sync", v),
    "visible": lambda v: _check_bool("visible", v),
    "stealth": lambda v: _check_bool("stealth", v),
    "rate_limit": _check_rate_limit,
    "temp_retention_days": _check_retention,
    "language": _check_language,
    "autostart": lambda v: _check_bool("autostart", v),
    "first_run_done": lambda v: _check_bool("first_run_done", v),
    "radar_view": _check_radar_view,
    "theme": _check_theme,
    "accent": _check_accent,
    "sound_mode": _check_sound_mode,
    "sound_volume": _check_sound_volume,
    "auto_dismiss_notices": lambda v: _check_bool("auto_dismiss_notices", v),
    "tray_notifications": lambda v: _check_bool("tray_notifications", v),
    "floating_bubble": lambda v: _check_bool("floating_bubble", v),
    "floating_bubble_pos": _check_floating_bubble_pos,
    "floating_bubble_device": _check_last_conversation,
    "onboarding_dismissed": lambda v: _check_bool("onboarding_dismissed", v),
    "last_conversation": _check_last_conversation,
    "tray_hint_shown": lambda v: _check_bool("tray_hint_shown", v),
}
# Trường bool: `null` trong file không hợp lệ (khác các trường có thể là None).
_BOOL_FIELDS = frozenset(
    {
        "visible",
        "stealth",
        "autostart",
        "first_run_done",
        "auto_dismiss_notices",
        "tray_notifications",
        "floating_bubble",
        "onboarding_dismissed",
        "tray_hint_shown",
        "create_subfolder",
        "delta_sync",
    }
)


def _check_routing_rules(value: object) -> tuple[RoutingRule, ...]:
    if isinstance(value, str | bytes | bytearray) or not isinstance(value, Sequence):
        raise TypeError("routing_rules phải là dãy RoutingRule")
    if len(value) > MAX_ROUTING_RULES:
        raise ValueError(f"routing_rules tối đa {MAX_ROUTING_RULES} mục")
    items = tuple(value)
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, RoutingRule):
            raise TypeError("mỗi phần tử của routing_rules phải là RoutingRule")
        if item.id in seen:
            raise ValueError("routing_rules có id trùng lặp")
        seen.add(item.id)
    return items


def _check_watch_portals(value: object) -> tuple[WatchPortalRule, ...]:
    if isinstance(value, str | bytes | bytearray) or not isinstance(value, Sequence):
        raise TypeError("watch_portals phải là dãy WatchPortalRule")
    if len(value) > MAX_WATCH_PORTALS:
        raise ValueError(f"watch_portals tối đa {MAX_WATCH_PORTALS} mục")
    items = tuple(value)
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, WatchPortalRule):
            raise TypeError("mỗi phần tử của watch_portals phải là WatchPortalRule")
        if item.id in seen:
            raise ValueError("watch_portals có id trùng lặp")
        seen.add(item.id)
    return items


def _check_sync_pairs(value: object) -> tuple[SyncPairRule, ...]:
    if isinstance(value, str | bytes | bytearray) or not isinstance(value, Sequence):
        raise TypeError("sync_pairs phải là dãy SyncPairRule")
    if len(value) > MAX_SYNC_PAIRS:
        raise ValueError(f"sync_pairs tối đa {MAX_SYNC_PAIRS} mục")
    items = tuple(value)
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, SyncPairRule):
            raise TypeError("mỗi phần tử của sync_pairs phải là SyncPairRule")
        if item.id in seen:
            raise ValueError("sync_pairs có id trùng lặp")
        seen.add(item.id)
    return items


@dataclass(frozen=True, slots=True)
class WindowGeometry:
    """Hình học cửa sổ chính đã lưu (pixel logic). Sai kiểu → TypeError, sai giá trị → ValueError.

    `x`, `y`, `width`, `height` là hình học thường (không phóng to); `maximized` là cờ phóng to
    (trạng thái thu nhỏ không được lưu); `screen` là `QScreen.name()` của màn hình chứa cửa sổ,
    `dpr` là tỉ lệ điểm ảnh của nó (None: không biết; số nguyên được đổi sang float).
    """

    x: int
    y: int
    width: int
    height: int
    maximized: bool = False
    screen: str | None = None
    dpr: float | None = None

    def __post_init__(self) -> None:
        for name in ("x", "y"):
            value = getattr(self, name)
            if type(value) is not int:  # bool bị từ chối
                raise TypeError(f"{name} phải là số nguyên")
            if not -MAX_WINDOW_COORD <= value <= MAX_WINDOW_COORD:
                raise ValueError(f"{name} phải trong ±{MAX_WINDOW_COORD}")
        for name in ("width", "height"):
            value = getattr(self, name)
            if type(value) is not int:
                raise TypeError(f"{name} phải là số nguyên")
            if not 1 <= value <= MAX_WINDOW_SIZE:
                raise ValueError(f"{name} phải trong 1–{MAX_WINDOW_SIZE}")
        _check_bool("maximized", self.maximized)
        if self.screen is not None:
            if not isinstance(self.screen, str):
                raise TypeError("screen phải là None hoặc chuỗi")
            if not 1 <= len(self.screen) <= MAX_SCREEN_NAME_LEN or "\x00" in self.screen:
                raise ValueError(f"screen phải dài 1–{MAX_SCREEN_NAME_LEN} ký tự, không có NUL")
        if self.dpr is not None:
            if type(self.dpr) not in (int, float):  # bool bị từ chối
                raise TypeError("dpr phải là None hoặc số")
            # Chỉ so sánh, không đổi sang float trước (kể cả `math.isfinite`): số nguyên khổng lồ đổi
            # sang float là OverflowError. NaN và ±inf đều không qua phép so sánh khoảng.
            if not MIN_DPR <= self.dpr <= MAX_DPR:
                raise ValueError(f"dpr phải là số hữu hạn trong {MIN_DPR}–{MAX_DPR}")
            object.__setattr__(self, "dpr", float(self.dpr))

    def to_dict(self) -> dict[str, Any]:
        """Dạng ghi ra file: luôn có `x, y, width, height, maximized`; `screen`, `dpr` khi khác None."""
        data: dict[str, Any] = {
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "maximized": self.maximized,
        }
        if self.screen is not None:
            data["screen"] = self.screen
        if self.dpr is not None:
            data["dpr"] = self.dpr
        return data

    @classmethod
    def from_dict(cls, value: object) -> WindowGeometry:
        """Đọc `window` từ file; khóa lạ bị bỏ qua (không giữ).

        Không phải object, thiếu một trong `x/y/width/height` hay một trường sai → TypeError /
        ValueError (thông điệp không chứa giá trị).
        """
        if not isinstance(value, dict):
            raise TypeError("window phải là object")
        if any(key not in value for key in _WINDOW_REQUIRED):
            raise ValueError("window thiếu trường bắt buộc")
        fields = {key: value[key] for key in (*_WINDOW_REQUIRED, *_WINDOW_OPTIONAL) if key in value}
        return cls(**fields)


@dataclass(frozen=True, slots=True)
class DeviceSettings:
    """Cài đặt của một thiết bị tin cậy. `extra` giữ khóa lạ của mục (ghi lại nguyên trạng)."""

    ask_before_receive: bool = True  # False = "Luôn nhận" từ thiết bị này
    clipboard: bool = False  # “Đồng bộ clipboard” với thiết bị này (`app.clipboard`)
    receive_dir: str | None = None  # None = dùng thư mục nhận chung
    pinned: bool = False  # True = ghim lên đầu danh sách thiết bị
    nickname: str | None = None  # Tên gọi riêng cục bộ (None = dùng tên gốc của máy kia)
    extra: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self) -> None:
        _check_bool("ask_before_receive", self.ask_before_receive)
        _check_bool("clipboard", self.clipboard)
        object.__setattr__(self, "receive_dir", _check_receive_dir(self.receive_dir))
        _check_bool("pinned", self.pinned)
        object.__setattr__(self, "nickname", _check_name(self.nickname))
        object.__setattr__(self, "extra", _check_extra(self.extra, _DEVICE_FIELDS))

    def is_default(self) -> bool:
        """Không có gì để ghi: mọi trường mặc định, không có khóa lạ."""
        return (
            self.ask_before_receive
            and not self.clipboard
            and self.receive_dir is None
            and not self.pinned
            and self.nickname is None
            and not self.extra
        )


_DEFAULT_DEVICE = DeviceSettings()


@dataclass(frozen=True, slots=True)
class Settings:
    """Cài đặt đã đọc (bất biến). Sai kiểu → TypeError, sai giá trị → ValueError (luật: architecture §4).

    `extra` giữ mọi khóa cấp ngoài cùng không phải trường ở đây (kể cả `version`).
    """

    port: int | None = None  # None = chưa lưu cổng nào
    extra: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)
    name: str | None = None  # None = hostname (`default_device_name`)
    receive_dir: str | None = None  # None = `paths.default_receive_dir()`
    create_subfolder: bool = True  # True = tự tạo thư mục con [tên máy] (ngày-tháng) cho mỗi lần nhận
    delta_sync: bool = True  # True = bật Smart Delta Teleport tái sử dụng phần không đổi
    routing_rules: tuple[RoutingRule, ...] = ()
    watch_portals: tuple[WatchPortalRule, ...] = ()
    sync_pairs: tuple[SyncPairRule, ...] = ()
    visible: bool = True
    stealth: bool = False
    rate_limit: int | None = None  # byte/giây; None = không giới hạn
    temp_retention_days: int | None = None  # None = `storage.TEMP_RETENTION` (đọc lúc dùng)
    language: str | None = None  # None = theo hệ điều hành
    autostart: bool = False
    first_run_done: bool = False
    radar_view: str | None = None  # None = giao diện tự chọn
    theme: str | None = None  # None = theo hệ điều hành; ngoài ra một trong THEMES
    accent: str | None = None  # None = màu nhấn mặc định; mã lạ đúng dạng: `ui` hiện mặc định
    sound_mode: str | None = None  # None = mặc định (full); ngoài ra một trong SOUND_MODES
    sound_volume: int | None = None  # None = mặc định (70); ngoài ra 0..100
    auto_dismiss_notices: bool = True  # True = tự ẩn thanh thông báo thành công / thông tin sau vài giây
    tray_notifications: bool = True  # True = hiện bóng thoại ở khay hệ thống khi nền
    floating_bubble: bool = False  # True = hiện bong bóng thả file nổi luôn trên màn hình
    floating_bubble_pos: tuple[int, int] | None = None  # None = góc dưới phải màn hình chính
    floating_bubble_device: str | None = None  # `device_id` gắn cho bong bóng (None = chung)
    onboarding_dismissed: bool = False  # True = đã đóng thẻ hướng dẫn khởi đầu
    window: WindowGeometry | None = None  # None = giao diện dùng cỡ mặc định
    last_conversation: str | None = None  # `device_id` của cuộc trò chuyện mở gần nhất
    tray_hint_shown: bool = False  # True = đã báo “vẫn chạy ở khay” (chỉ báo một lần)
    devices: Mapping[str, DeviceSettings] = field(default_factory=dict)
    # `load` không đọc được file (OSError khác "chưa có file"): bản này là mặc định chứ không phải nội
    # dung file, nên `save` chép nguyên file đang có sang `.bak` trước khi ghi đè. Không ghi ra file.
    load_failed: bool = field(default=False, compare=False, repr=False)

    def __post_init__(self) -> None:
        if self.port is not None and not _valid_port(self.port):
            raise ValueError("port phải là None hoặc số nguyên 1–65535")
        for name, check in _CHECKS.items():
            check(getattr(self, name))
        object.__setattr__(
            self,
            "floating_bubble_pos",
            _check_floating_bubble_pos(self.floating_bubble_pos),
        )
        object.__setattr__(self, "routing_rules", _check_routing_rules(self.routing_rules))
        object.__setattr__(self, "watch_portals", _check_watch_portals(self.watch_portals))
        object.__setattr__(self, "sync_pairs", _check_sync_pairs(self.sync_pairs))
        object.__setattr__(self, "extra", _check_extra(self.extra, _FIELDS))
        if self.window is not None and not isinstance(self.window, WindowGeometry):
            raise TypeError("window phải là None hoặc WindowGeometry")
        if not isinstance(self.devices, Mapping):
            raise TypeError("devices phải là mapping device_id → DeviceSettings")
        devices: dict[str, DeviceSettings] = {}
        for device_id, value in self.devices.items():
            validate_device_id(device_id)
            if not isinstance(value, DeviceSettings):
                raise TypeError("giá trị của devices phải là DeviceSettings")
            devices[device_id] = value
        object.__setattr__(self, "devices", MappingProxyType(devices))

    # ---- Hàm thuần --------------------------------------------------------------------------

    def device(self, device_id: str) -> DeviceSettings:
        """Cài đặt của thiết bị `device_id`; chưa có mục thì mặc định. Không kiểm tin cậy."""
        return self.devices.get(device_id, _DEFAULT_DEVICE)

    def with_device(self, device_id: str, value: DeviceSettings | None) -> Settings:
        """Bản sao với mục của `device_id` thay bằng `value` (`None`: xóa mục). Mã sai → MessageError."""
        validate_device_id(device_id)
        devices = dict(self.devices)
        if value is None:
            devices.pop(device_id, None)
        else:
            devices[device_id] = value
        return replace(self, devices=devices)

    def pruned(self, trusted_ids: Iterable[str]) -> Settings:
        """Bản sao bỏ mục `devices`, `last_conversation`, `floating_bubble_device` và `watch_portals`
        của thiết bị không còn trong `trusted_ids`.

        Không có gì để bỏ: trả `self`.
        """
        keep = set(trusted_ids)
        stale_conversation = self.last_conversation is not None and self.last_conversation not in keep
        stale_bubble = self.floating_bubble_device is not None and self.floating_bubble_device not in keep
        stale_watch = any(w.device_id not in keep for w in self.watch_portals)
        stale_sync = any(s.peer_device_id not in keep for s in self.sync_pairs)
        all_devices_kept = all(device_id in keep for device_id in self.devices)
        if (
            not stale_conversation
            and not stale_bubble
            and not stale_watch
            and not stale_sync
            and all_devices_kept
        ):
            return self
        return replace(
            self,
            devices={k: v for k, v in self.devices.items() if k in keep},
            last_conversation=None if stale_conversation else self.last_conversation,
            floating_bubble_device=None if stale_bubble else self.floating_bubble_device,
            watch_portals=tuple(w for w in self.watch_portals if w.device_id in keep),
            sync_pairs=tuple(s for s in self.sync_pairs if s.peer_device_id in keep),
        )

    # ---- Đọc / ghi --------------------------------------------------------------------------

    @classmethod
    def load(cls, config_dir: Path) -> Settings:
        """Đọc `settings.json`; không bao giờ raise vì nội dung file.

        Chưa có file → mặc định (không tạo file). Lỗi đọc hay file hỏng → log WARNING,
        dùng mặc định. Trường sai → log WARNING (chỉ tên trường), bỏ trường đó; lần `save` sau
        chép file sang `.bak`.
        """
        path = config_dir / SETTINGS_FILE
        try:
            raw = _read_limited(path)
        except FileNotFoundError:
            return cls()
        except OSError as e:
            log.warning("không đọc được %s (%s), dùng cài đặt mặc định", path, type(e).__name__)
            return cls(load_failed=True)
        settings, problems = _parse(raw)
        for problem in problems:
            log.warning("%s: %s", path, problem)
        return settings

    def save(self, config_dir: Path) -> None:
        """Ghi `settings.json` (nguyên tử); chỉ ghi trường khác mặc định, giữ khóa lạ.

        File đang có mà hỏng (theo đúng luật của `load`), hoặc bản này do `load` trả khi không
        đọc được file (`load_failed`), thì chép nguyên byte sang `settings.json.bak` trước (ghi
        đè `.bak` cũ); vẫn không đọc được file thì OSError, không ghi gì. Lỗi đọc/ghi (`OSError`) bay ra; ghi
        `.bak` thất bại thì không ghi file chính. `extra` không ghi ra JSON được → TypeError
        (hay ValueError, RecursionError).
        """
        path = config_dir / SETTINGS_FILE
        data: dict[str, Any] = {"version": self.extra.get("version", SETTINGS_VERSION)}
        data.update((k, v) for k, v in self.extra.items() if k != "version")
        if self.port is not None:
            data["port"] = self.port
        for name in (
            "name",
            "receive_dir",
            "rate_limit",
            "temp_retention_days",
            "language",
            "radar_view",
            "theme",
            "accent",
            "sound_mode",
            "sound_volume",
            "last_conversation",
            "floating_bubble_device",
        ):
            value = getattr(self, name)
            if value is not None:
                data[name] = value
        if not self.visible:
            data["visible"] = False
        if not self.auto_dismiss_notices:
            data["auto_dismiss_notices"] = False
        if not self.tray_notifications:
            data["tray_notifications"] = False
        if not self.create_subfolder:
            data["create_subfolder"] = False
        if not self.delta_sync:
            data["delta_sync"] = False
        if self.routing_rules:
            data["routing_rules"] = [routing_rule_to_dict(r) for r in self.routing_rules]
        if self.watch_portals:
            data["watch_portals"] = [watch_portal_to_dict(w) for w in self.watch_portals]
        if self.sync_pairs:
            data["sync_pairs"] = [s.to_dict() for s in self.sync_pairs]
        if self.stealth:
            data["stealth"] = True
        if self.autostart:
            data["autostart"] = True
        if self.first_run_done:
            data["first_run_done"] = True
        if self.floating_bubble:
            data["floating_bubble"] = True
        if self.floating_bubble_pos is not None:
            data["floating_bubble_pos"] = [
                self.floating_bubble_pos[0],
                self.floating_bubble_pos[1],
            ]
        if self.onboarding_dismissed:
            data["onboarding_dismissed"] = True
        if self.window is not None:
            data["window"] = self.window.to_dict()
        if self.tray_hint_shown:
            data["tray_hint_shown"] = True
        devices = {k: _device_dict(v) for k, v in self.devices.items() if not v.is_default()}
        if devices:
            data["devices"] = devices
        try:
            text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            content = text.encode("utf-8")
        except UnicodeEncodeError:
            # Chuỗi chứa surrogate lẻ (JSON cho phép "\ud800"): viết dạng escape ASCII.
            content = (json.dumps(data, ensure_ascii=True, indent=2) + "\n").encode("ascii")

        try:
            old = path.read_bytes()
        except FileNotFoundError:
            old = None
        if old is not None and (self.load_failed or _parse(old)[1]):
            # Hỏng, hoặc bản này nạp lỗi đọc (là mặc định, không phải nội dung file): giữ bản gốc.
            write_atomic(config_dir / BACKUP_FILE, old)
        write_atomic(path, content)


def _device_dict(value: DeviceSettings) -> dict[str, Any]:
    data = dict(value.extra)
    if not value.ask_before_receive:
        data["ask_before_receive"] = False
    if value.clipboard:
        data["clipboard"] = True
    if value.receive_dir is not None:
        data["receive_dir"] = value.receive_dir
    if value.pinned:
        data["pinned"] = True
    if value.nickname is not None:
        data["nickname"] = value.nickname
    return data


def _read_limited(path: Path) -> bytes:
    """Đọc tối đa MAX_SETTINGS_SIZE + 1 byte (đủ để biết file quá lớn mà không đọc hết)."""
    with path.open("rb") as f:
        return f.read(MAX_SETTINGS_SIZE + 1)


def _parse(raw: bytes) -> tuple[Settings, list[str]]:
    """Phân tích nội dung file; trả cài đặt và danh sách vấn đề (rỗng = file không hỏng).

    Thông điệp vấn đề chỉ nói loại lỗi và tên trường, không chứa nội dung file.
    """
    if len(raw) > MAX_SETTINGS_SIZE:
        return Settings(), [f"file lớn hơn {MAX_SETTINGS_SIZE} byte, dùng cài đặt mặc định"]
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as e:  # gồm UnicodeDecodeError, JSONDecodeError
        return Settings(), [f"không phải JSON UTF-8 hợp lệ ({type(e).__name__}), dùng cài đặt mặc định"]
    if not isinstance(data, dict):
        return Settings(), ["nội dung không phải JSON object, dùng cài đặt mặc định"]

    problems: list[str] = []
    values: dict[str, Any] = {}
    extra: dict[str, Any] = {}
    for key, value in data.items():
        if key == "port":
            if value is None or _valid_port(value):
                values["port"] = value
            else:
                problems.append("trường port không hợp lệ, bỏ qua")
        elif key == "version":
            if type(value) is int and value >= 1:
                extra[key] = value  # version lớn hơn bản này hỗ trợ không phải lỗi: giữ nguyên
            else:
                problems.append("trường version không hợp lệ, bỏ qua")
        elif key == "window":
            if value is None:
                continue  # `null` = mặc định
            try:
                values["window"] = WindowGeometry.from_dict(value)
            except (ValueError, TypeError):
                problems.append("trường window không hợp lệ, bỏ qua")
        elif key == "devices":
            if value is not None:  # `null` = không có mục nào
                values["devices"] = _parse_devices(value, problems)
        elif key == "routing_rules":
            if value is not None:
                values["routing_rules"] = _parse_routing_rules(value, problems)
        elif key == "watch_portals":
            if value is not None:
                values["watch_portals"] = _parse_watch_portals(value, problems)
        elif key == "sync_pairs":
            if value is not None:
                values["sync_pairs"] = _parse_sync_pairs(value, problems)
        elif key in _CHECKS:
            if value is None and key not in _BOOL_FIELDS:
                continue  # `null` = mặc định
            try:
                values[key] = _CHECKS[key](value)
            except (ValueError, TypeError):
                problems.append(f"trường {key} không hợp lệ, bỏ qua")
        else:
            extra[key] = value
    return Settings(extra=extra, **values), problems


def _parse_devices(value: object, problems: list[str]) -> dict[str, DeviceSettings]:
    """`devices` trong file → mục hợp lệ; mục sai bị bỏ, trường sai về mặc định (mỗi lỗi một vấn đề)."""
    if not isinstance(value, dict):
        problems.append("trường devices không phải object, bỏ qua")
        return {}
    devices: dict[str, DeviceSettings] = {}
    for device_id, entry in value.items():
        try:
            validate_device_id(device_id)
        except ValueError:
            problems.append("trường devices có khóa không phải device_id, bỏ mục đó")
            continue
        if not isinstance(entry, dict):
            problems.append("trường devices có mục không phải object, bỏ mục đó")
            continue
        fields: dict[str, Any] = {}
        extra: dict[str, Any] = {}
        for key, item in entry.items():
            if key in _DEVICE_FIELDS:
                if key == "receive_dir":
                    try:
                        checked = _check_receive_dir(item)
                    except (TypeError, ValueError):
                        problems.append(f"trường devices.{key} không hợp lệ, dùng mặc định")
                    else:
                        if checked is not None:
                            fields[key] = checked
                elif key == "nickname":
                    try:
                        checked_nick = _check_name(item)
                    except (TypeError, ValueError):
                        problems.append(f"trường devices.{key} không hợp lệ, dùng mặc định")
                    else:
                        if checked_nick is not None:
                            fields[key] = checked_nick
                elif type(item) is bool:
                    fields[key] = item
                else:
                    problems.append(f"trường devices.{key} không hợp lệ, dùng mặc định")
            else:
                extra[key] = item
        devices[device_id] = DeviceSettings(extra=extra, **fields)
    return devices


def _parse_routing_rules(value: object, problems: list[str]) -> tuple[RoutingRule, ...]:
    if not isinstance(value, list):
        problems.append("trường routing_rules không phải mảng, bỏ qua")
        return ()
    rules: list[RoutingRule] = []
    seen: set[str] = set()
    for item in value:
        try:
            rule = routing_rule_from_dict(item)
        except (ValueError, TypeError):
            problems.append("trường routing_rules có mục không hợp lệ, bỏ qua")
            continue
        if rule.id in seen or len(rules) >= MAX_ROUTING_RULES:
            problems.append("trường routing_rules vượt trần hoặc trùng id, bỏ qua mục thừa")
            continue
        seen.add(rule.id)
        rules.append(rule)
    return tuple(rules)


def _parse_watch_portals(value: object, problems: list[str]) -> tuple[WatchPortalRule, ...]:
    if not isinstance(value, list):
        problems.append("trường watch_portals không phải mảng, bỏ qua")
        return ()
    rules: list[WatchPortalRule] = []
    seen: set[str] = set()
    for item in value:
        try:
            rule = watch_portal_from_dict(item)
        except (ValueError, TypeError):
            problems.append("trường watch_portals có mục không hợp lệ, bỏ qua")
            continue
        if rule.id in seen or len(rules) >= MAX_WATCH_PORTALS:
            problems.append("trường watch_portals vượt trần hoặc trùng id, bỏ qua mục thừa")
            continue
        seen.add(rule.id)
        rules.append(rule)
    return tuple(rules)


def _parse_sync_pairs(value: object, problems: list[str]) -> tuple[SyncPairRule, ...]:
    if not isinstance(value, list):
        problems.append("trường sync_pairs không phải mảng, bỏ qua")
        return ()
    rules: list[SyncPairRule] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            problems.append("trường sync_pairs có mục không hợp lệ, bỏ qua")
            continue
        try:
            rule = SyncPairRule.from_dict(item)
        except (ValueError, TypeError):
            problems.append("trường sync_pairs có mục không hợp lệ, bỏ qua")
            continue
        if rule.id in seen or len(rules) >= MAX_SYNC_PAIRS:
            problems.append("trường sync_pairs vượt trần hoặc trùng id, bỏ qua mục thừa")
            continue
        seen.add(rule.id)
        rules.append(rule)
    return tuple(rules)
