"""Quản lý cài đặt, quyền ẩn danh và dịch vụ phụ trên `Node`."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import os
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from teleport import paths
from teleport.app import transfers as app_transfers
from teleport.app.node_types import (
    _TASK_NAME,
    _UNSET,
    _Unset,
)
from teleport.app.settings import DeviceSettings, Settings, SettingsSaveError, WindowGeometry
from teleport.app.transfers import ReceiveDirBusy
from teleport.app.web_guest import GuestSessionInfo, WebGuestManager
from teleport.core.messages import validate_device_id, validate_device_name
from teleport.core.routing import RoutingRule
from teleport.core.watch import WatchPortalRule
from teleport.net.web_design_tokens import WEB_DEFAULT_ACCENT
from teleport.net.web_guest import GuestScope

if TYPE_CHECKING:
    from teleport.app.node import Node

log = logging.getLogger("teleport.app.node")


def device_settings(self: Node, device_id: str) -> DeviceSettings:
    """Cài đặt của thiết bị; thiết bị không tin cậy (hay chưa có mục) → mặc định.

    `device_id` sai → MessageError; chưa `start()` → RuntimeError.
    """
    settings: Settings = self._need(self._settings)
    validate_device_id(device_id)
    if self._store is None or self._store.get(device_id) is None:
        return DeviceSettings()
    return settings.device(device_id)


def _check_running(self: Node) -> None:
    if not self._running or self._closing or self._settings is None:
        raise RuntimeError("node chưa chạy")


def _save_settings(self: Node, new: Settings) -> None:
    """Ghi `new` (bỏ mục của thiết bị không tin cậy) rồi mới gán `self._settings` (đồng bộ).

    Lỗi ghi (OSError, ValueError, TypeError, RecursionError) → SettingsSaveError, không đổi gì.
    Chỉ tiến trình giữ `node.lock` gọi (`start`, setter, `unpair`, ghép đôi).
    """
    assert self._store is not None
    pruned = new.pruned(self._trusted_ids())
    try:
        pruned.save(self._config_dir)
    except (OSError, ValueError, TypeError, RecursionError) as e:
        raise SettingsSaveError("không ghi được settings.json") from e
    # Đã ghi: file giờ là bản này (lần ghi sau không chép `.bak` nữa dù lần nạp đầu lỗi đọc).
    self._settings = dataclasses.replace(pruned, load_failed=False) if pruned.load_failed else pruned


def set_name(self: Node, name: str) -> str:
    """Đổi và lưu tên máy này; trả tên đang dùng. Sai → MessageError.

    Trùng tên đang dùng thì chỉ lưu (nếu chưa lưu). Tên mới: lưu, rồi trong cùng khối đồng bộ
    dùng `hello` mới cho ghép đôi, kết nối điều khiển và dữ liệu mở từ giờ và cổng; đang quảng
    bá thì quảng bá lại (nền). Kết nối đang mở giữ `hello` cũ (không nối lại).
    """
    self._check_running()
    assert self._settings is not None and self._hello is not None
    name = validate_device_name(name)
    if name == self._hello.name:
        if self._settings.name != name:
            self._save_settings(dataclasses.replace(self._settings, name=name))
        return name
    self._save_settings(dataclasses.replace(self._settings, name=name))
    hello = dataclasses.replace(self._hello, name=name)
    self._hello = hello
    self.pairing.set_hello(hello)
    self.transfers.set_hello(hello)
    if self._listener is not None:
        self._listener.set_hello(hello)
    if self._mdns_opts is not None and self._mdns_opts.advertise:
        self._spawn(self._readvertise(), f"{_TASK_NAME}.readvertise")
    log.info("đã đổi tên máy này")
    return name


async def set_receive_dir(self: Node, path: str | os.PathLike[str]) -> Path:
    """Đổi thư mục nhận (chung cho mọi thiết bị) và lưu; trả gốc thật (`ReceiveDir.root`).

    Các lời gọi chạy lần lượt. Lỗi: không phải đường dẫn dạng chuỗi → TypeError; node không
    tự nhận và không có `on_transfer_event` → ValueError; còn lượt nhận đã chấp nhận, hàng đĩa
    hay việc dọn của khôi phục (`TransferManager.receive_dir_busy`; `offer` chưa nhận không
    tính, chúng được kiểm lại chỗ trống trên thư mục mới) → `ReceiveDirBusy`; không mở được →
    `ReceiveDirUnavailable`; ghi lỗi → `SettingsSaveError`; node chưa chạy hay đóng trong lúc
    mở → RuntimeError. Lỗi thì thư mục nhận và cài đặt không đổi.

    `await` duy nhất là lúc mở thư mục (qua `DiskExecutor`); sau đó, trong một khối đồng bộ:
    kiểm lại đóng/bận, lưu (dựng từ cài đặt lúc này), thay thư mục (`replace_receive_dir`,
    thư mục cũ đóng khi không còn ai dùng), dọn tạm ngay một lần ở thư mục mới. Node chưa có
    thư mục nhận thì từ giờ nhận file (theo tạm dừng nhận). Lượt dở có sẵn trong thư mục mới
    không được khôi phục lúc chạy (chỉ ở lần `start` sau).
    """
    raw = os.fspath(path)  # không phải đường dẫn → TypeError
    if not isinstance(raw, str):
        raise TypeError("path phải là đường dẫn dạng chuỗi")
    async with self._receive_dir_lock:
        self._check_running()
        if not self._auto_accept and self._on_transfer_event is None:
            raise ValueError("nhận file cần auto_accept=True hoặc on_transfer_event để hỏi người dùng")
        transfers = self.transfers
        disk = self._disk
        assert disk is not None
        if transfers.receive_dir_busy():
            raise ReceiveDirBusy()
        try:
            rd = await self._open_receive_dir(disk, Path(raw))
        except asyncio.CancelledError:
            task = asyncio.current_task()
            if (task is None or task.cancelling() == 0) and (self._closing or not self._running):
                # Không ai hủy task này: việc mở còn xếp hàng bị `DiskExecutor.shutdown()` bỏ (node đóng).
                raise RuntimeError("node đang đóng") from None
            raise
        # Từ đây tới hết: một khối đồng bộ.
        if not self._running or self._closing:
            rd.close()
            raise RuntimeError("node đang đóng")
        if transfers.receive_dir_busy():
            rd.close()
            raise ReceiveDirBusy()
        assert self._settings is not None
        root = str(rd.root)
        if transfers.receive_dir == rd.root:
            rd.close()
            if self._settings.receive_dir != root:
                self._save_settings(dataclasses.replace(self._settings, receive_dir=root))
            return rd.root
        try:
            # ValueError nếu gốc thật không lưu được (ví dụ quá dài), SettingsSaveError nếu ghi lỗi.
            self._save_settings(dataclasses.replace(self._settings, receive_dir=root))
        except BaseException:
            rd.close()
            raise
        transfers.replace_receive_dir(rd)
        self._receive_dir_error = None
        self._restart_cleanup()
        log.info("đã đổi thư mục nhận")
        return rd.root


async def start_guest_session(
    self: Node,
    shared_files: Sequence[Path] | None = None,
    preferred_ip: str | None = None,
    port: int | None = None,
    inactivity_timeout: float = 600.0,
    *,
    scope: GuestScope = GuestScope.BOTH,
    one_shot: bool = False,
    auto_accept: bool = True,
    font_bytes: bytes | None = None,
) -> GuestSessionInfo:
    """Bắt đầu một phiên chia sẻ Web khách qua mã QR cho điện thoại."""
    self._check_running()
    if self._guest_manager is None:
        recv_dir = self.transfers.receive_dir
        if recv_dir is None:
            recv_dir = paths.default_receive_dir()
        settings_obj = self._settings
        self._guest_manager = WebGuestManager(
            receive_dir=recv_dir,
            device_name=self.name,
            inactivity_timeout=inactivity_timeout,
            theme=(settings_obj.theme if settings_obj and settings_obj.theme else "system"),
            accent=(settings_obj.accent if settings_obj and settings_obj.accent else WEB_DEFAULT_ACCENT),
            auto_accept=auto_accept,
            font_bytes=font_bytes,
        )
    else:
        recv_dir = self.transfers.receive_dir
        if recv_dir is None:
            recv_dir = paths.default_receive_dir()
        self._guest_manager.receive_dir = recv_dir
        self._guest_manager.device_name = self.name
        self._guest_manager.auto_accept = bool(auto_accept)
        if font_bytes is not None:
            self._guest_manager._font_bytes = font_bytes
        if self._settings is not None:
            self._guest_manager.theme = self._settings.theme or "system"
            self._guest_manager.accent = self._settings.accent or WEB_DEFAULT_ACCENT
    return await self._guest_manager.start_session(
        shared_files=shared_files,
        preferred_ip=preferred_ip,
        port=port,
        scope=scope,
        one_shot=one_shot,
    )


async def stop_guest_session(self: Node) -> None:
    """Dừng phiên chia sẻ Web khách."""
    if self._guest_manager:
        await self._guest_manager.stop_session()


def set_ask_before_receive(self: Node, device_id: str, ask: bool) -> None:
    """Hỏi (True) hay tự nhận (False, "Luôn nhận") `offer` từ thiết bị tin cậy `device_id`; lưu.

    Áp cho lần hỏi kế tiếp; `offer` đang chờ không tự được nhận (giao diện gọi `decide`).
    `device_id` sai → MessageError; không tin cậy → KeyError; `ask` không phải bool → TypeError.
    """
    self._check_running()
    assert self._settings is not None and self._store is not None
    validate_device_id(device_id)
    if type(ask) is not bool:
        raise TypeError("ask phải là bool")
    if self._store.get(device_id) is None:
        raise KeyError(device_id)
    current = self._settings.device(device_id)
    value = dataclasses.replace(current, ask_before_receive=ask)
    self._save_settings(self._settings.with_device(device_id, value))


def set_clipboard(self: Node, device_id: str, enabled: bool) -> None:
    """Bật/tắt “Đồng bộ clipboard” với thiết bị tin cậy `device_id`; lưu.

    Clip chỉ đi khi cả hai máy cùng bật cho nhau (mỗi bên chỉ gửi tới và nhận từ máy mình đã
    bật). Lưu xong mới báo `ClipboardSync.set_enabled` (tắt: bỏ clip đang gửi, đang ráp và chờ
    ghi của máy đó; bật: không gửi bù). Đọc: `device_settings(device_id).clipboard`.
    `device_id` sai → MessageError; không tin cậy → KeyError; `enabled` không phải bool →
    TypeError.
    """
    self._check_running()
    assert self._settings is not None and self._store is not None
    validate_device_id(device_id)
    if type(enabled) is not bool:
        raise TypeError("enabled phải là bool")
    if self._store.get(device_id) is None:
        raise KeyError(device_id)
    current = self._settings.device(device_id)
    value = dataclasses.replace(current, clipboard=enabled)
    self._save_settings(self._settings.with_device(device_id, value))
    if self._clipboard is not None:
        self._clipboard.set_enabled(device_id, enabled)


def set_device_receive_dir(self: Node, device_id: str, path: str | os.PathLike[str] | None) -> str | None:
    """Đổi hoặc xóa (`None`) thư mục nhận riêng cho thiết bị tin cậy `device_id`; lưu và áp ngay."""
    self._check_running()
    assert self._settings is not None and self._store is not None
    validate_device_id(device_id)
    if self._store.get(device_id) is None:
        raise KeyError(device_id)
    norm: str | None
    if path is None:
        norm = None
    else:
        raw = os.fspath(path)
        if not isinstance(raw, str) or "\x00" in raw or not os.path.isabs(raw):
            raise ValueError("thư mục nhận phải là đường dẫn tuyệt đối hợp lệ")
        target = Path(raw)
        target.mkdir(parents=True, exist_ok=True)
        norm = str(target.resolve())
    current = self._settings.device(device_id)
    value = dataclasses.replace(current, receive_dir=norm)
    self._save_settings(self._settings.with_device(device_id, value))
    if self._transfers is not None:
        self._transfers.device_receive_dirs = {
            did: ds.receive_dir for did, ds in self._settings.devices.items() if ds.receive_dir
        }
    return norm


def set_device_pinned(self: Node, device_id: str, pinned: bool) -> bool:
    """Ghim hoặc bỏ ghim một thiết bị tin cậy lên đầu danh sách trò chuyện."""
    self._check_running()
    assert self._settings is not None and self._store is not None
    validate_device_id(device_id)
    if type(pinned) is not bool:
        raise TypeError("pinned phải là bool")
    if self._store.get(device_id) is None:
        raise KeyError(device_id)
    current = self._settings.device(device_id)
    value = dataclasses.replace(current, pinned=pinned)
    self._save_settings(self._settings.with_device(device_id, value))
    return pinned


def set_device_nickname(self: Node, device_id: str, nickname: str | None) -> str | None:
    """Đặt hoặc xóa (`None`/chuỗi rỗng) biệt danh cục bộ cho thiết bị tin cậy."""
    self._check_running()
    assert self._settings is not None and self._store is not None
    validate_device_id(device_id)
    if self._store.get(device_id) is None:
        raise KeyError(device_id)
    clean: str | None
    if nickname is None:
        clean = None
    else:
        if not isinstance(nickname, str):
            raise TypeError("nickname phải là chuỗi hoặc None")
        stripped = nickname.strip()
        clean = None if not stripped else validate_device_name(stripped)
    current = self._settings.device(device_id)
    value = dataclasses.replace(current, nickname=clean)
    self._save_settings(self._settings.with_device(device_id, value))
    return clean


def set_visible(self: Node, visible: bool) -> None:
    """Bật/tắt chế độ ẩn (F10) và lưu; không phải bool → TypeError.

    Lưu trước (`SettingsSaveError` thì không đổi gì), rồi đổi luật nhận kết nối ẩn danh ngay
    (`_allows_anonymous`), rồi gửi goodbye hoặc quảng bá lại ở nền (`_apply_visibility`).
    Khi ẩn vẫn duyệt mDNS và tự nối ra máy tin cậy. Không đổi `accept_pairing`.
    """
    self._check_running()
    assert self._settings is not None
    if type(visible) is not bool:
        raise TypeError("visible phải là bool")
    if self._settings.visible != visible:
        self._save_settings(dataclasses.replace(self._settings, visible=visible))
    if visible == self._visible:
        return
    self._visible = visible
    log.info("máy này %s", "hiện với máy chưa ghép đôi" if visible else "đang ẩn")
    if self._mdns_opts is not None and self._mdns_opts.advertise:
        self._spawn(self._apply_visibility(), f"{_TASK_NAME}.visibility")


def set_stealth(self: Node, stealth: bool) -> None:
    """Bật/tắt chế độ ẩn danh mDNS và lưu; không phải bool → TypeError."""
    self._check_running()
    assert self._settings is not None
    if type(stealth) is not bool:
        raise TypeError("stealth phải là bool")
    if self._settings.stealth != stealth:
        self._save_settings(dataclasses.replace(self._settings, stealth=stealth))
    if stealth == self._stealth:
        return
    self._stealth = stealth
    log.info("máy này %s", "bật ẩn danh mDNS" if stealth else "tắt ẩn danh mDNS")
    if self._mdns_opts is not None and self._mdns_opts.advertise and self._visible:
        self._spawn(self._readvertise(), f"{_TASK_NAME}.stealth")


def set_create_subfolder(self: Node, create: bool) -> None:
    """Bật/tắt tự động tạo thư mục con khi nhận file và lưu."""
    self._check_running()
    if type(create) is not bool:
        raise TypeError("create_subfolder phải là bool")
    assert self._settings is not None
    if self._settings.create_subfolder == create:
        return
    new_settings = dataclasses.replace(self._settings, create_subfolder=create)
    self._save_settings(new_settings)
    if self._transfers is not None:
        self._transfers.create_subfolder = create


def set_delta_sync(self: Node, enabled: bool) -> None:
    """Bật/tắt chế độ Smart Delta Teleport và lưu; không phải bool → TypeError."""
    self._check_running()
    if type(enabled) is not bool:
        raise TypeError("delta_sync phải là bool")
    assert self._settings is not None
    if self._settings.delta_sync != enabled:
        self._save_settings(dataclasses.replace(self._settings, delta_sync=enabled))
    if self._delta_sync_arg is None and self._transfers is not None:
        self._transfers.delta_enabled = enabled


def set_routing_rules(self: Node, rules: Sequence[RoutingRule]) -> None:
    """Lưu và áp danh sách quy tắc phân loại thư mục nhận (`RoutingRule`)."""
    self._check_running()
    assert self._settings is not None
    items = tuple(rules)
    new_settings = dataclasses.replace(self._settings, routing_rules=items)
    self._save_settings(new_settings)
    if self._transfers is not None:
        self._transfers.routing_rules = self._settings.routing_rules


def set_watch_portals(self: Node, rules: Sequence[WatchPortalRule]) -> None:
    """Lưu và áp danh sách cổng đẩy tự động (`WatchPortalRule`)."""
    self._check_running()
    assert self._settings is not None
    items = tuple(rules)
    new_settings = dataclasses.replace(self._settings, watch_portals=items)
    self._save_settings(new_settings)
    if self._watch_portals is not None:
        self._watch_portals.set_rules(self._settings.watch_portals)


def set_watch_portals_paused(self: Node, paused: bool) -> bool:
    """Tạm dừng hoặc tiếp tục toàn bộ cổng đẩy tự động trong phiên."""
    self._check_running()
    if self._watch_portals is None:
        return False
    return self._watch_portals.set_paused(bool(paused))


def _allows_anonymous(self: Node, ip: str) -> bool:
    """`Listener`: gửi `hello` cho kết nối ẩn danh từ `ip` không (đồng bộ, protocol mục 2.3).

    Hiện, hoặc đang chờ ghép đôi (`accept_pairing`), hoặc máy này đang khởi xướng ghép đôi
    tới `ip` (yêu cầu của máy kia khi hai bên cùng chủ động).
    """
    if self._visible:
        return True
    if self._quick_receive is not None and self._quick_receive.allows_anonymous():
        return True
    pairing = self._pairing
    return pairing is not None and (pairing.accepting or pairing.expects_anonymous_from(ip))


def set_rate_limit(self: Node, value: int | None) -> None:
    """Lưu và áp giới hạn tốc độ gửi (byte/giây; None: không giới hạn). Sai → ValueError."""
    self._check_running()
    assert self._settings is not None
    minimum = app_transfers.MIN_RATE_LIMIT
    if value is not None and (type(value) is not int or value < minimum):
        raise ValueError(f"rate_limit phải là None hoặc số nguyên ≥ {minimum} (byte/giây)")
    self._save_settings(dataclasses.replace(self._settings, rate_limit=value))
    self.transfers.rate_limit = value


def set_temp_retention_days(self: Node, days: int | None) -> None:
    """Lưu ngưỡng dọn tạm (1–365 ngày; None: mặc định) rồi dọn ngay một lần với ngưỡng mới.

    Ngoài 1–365 → ValueError; không phải số nguyên → TypeError.
    """
    self._check_running()
    assert self._settings is not None
    self._save_settings(dataclasses.replace(self._settings, temp_retention_days=days))
    self.transfers.set_temp_retention(None if days is None else days * 86400.0)
    self._restart_cleanup()


def set_ui_preferences(
    self: Node,
    *,
    language: str | _Unset | None = _UNSET,
    autostart: bool | _Unset = _UNSET,
    first_run_done: bool | _Unset = _UNSET,
    radar_view: str | _Unset | None = _UNSET,
    theme: str | _Unset | None = _UNSET,
    accent: str | _Unset | None = _UNSET,
    sound_mode: str | _Unset | None = _UNSET,
    sound_volume: int | _Unset | None = _UNSET,
    auto_dismiss_notices: bool | _Unset = _UNSET,
    tray_notifications: bool | _Unset = _UNSET,
    floating_bubble: bool | _Unset = _UNSET,
    floating_bubble_pos: tuple[int, int] | _Unset | None = _UNSET,
    floating_bubble_device: str | _Unset | None = _UNSET,
    onboarding_dismissed: bool | _Unset = _UNSET,
    window: WindowGeometry | _Unset | None = _UNSET,
    last_conversation: str | _Unset | None = _UNSET,
    tray_hint_shown: bool | _Unset = _UNSET,
    create_subfolder: bool | _Unset = _UNSET,
) -> bool:
    """Lưu cài đặt của giao diện (chỉ lưu; app không làm gì thêm). Trường không truyền giữ nguyên.

    Trả True khi đã ghi file. Bản mới (đã bỏ mục của thiết bị không tin cậy, `Settings.pruned`)
    bằng bản đang có thì không ghi, trả False: giao diện gọi lặp lúc ẩn xuống khay hay thoát mà
    không gây ghi dồn dập. `last_conversation` của thiết bị không tin cậy bị bỏ như vậy, không
    báo lỗi. Sai theo luật của `Settings` → ValueError / TypeError; ghi lỗi → SettingsSaveError.
    """
    self._check_running()
    assert self._settings is not None
    changes: dict[str, Any] = {
        key: value
        for key, value in (
            ("language", language),
            ("autostart", autostart),
            ("first_run_done", first_run_done),
            ("radar_view", radar_view),
            ("theme", theme),
            ("accent", accent),
            ("sound_mode", sound_mode),
            ("sound_volume", sound_volume),
            ("auto_dismiss_notices", auto_dismiss_notices),
            ("tray_notifications", tray_notifications),
            ("floating_bubble", floating_bubble),
            ("floating_bubble_pos", floating_bubble_pos),
            ("floating_bubble_device", floating_bubble_device),
            ("onboarding_dismissed", onboarding_dismissed),
            ("window", window),
            ("last_conversation", last_conversation),
            ("tray_hint_shown", tray_hint_shown),
            ("create_subfolder", create_subfolder),
        )
        if value is not _UNSET
    }
    new = dataclasses.replace(self._settings, **changes).pruned(self._trusted_ids())
    if new == self._settings:  # so sánh bỏ qua `extra`, `load_failed`
        return False
    self._save_settings(new)
    if create_subfolder is not _UNSET and self._transfers is not None:
        self._transfers.create_subfolder = bool(create_subfolder)
    return True


def _asks_before_receive(self: Node, device_id: str) -> bool:
    """`TransferManager`: hỏi trước khi nhận từ `device_id` không (đọc lúc có `offer`).

    Thiết bị không tin cậy luôn hỏi (cài đặt theo thiết bị không có hiệu lực, A5).
    """
    if self._settings is None or self._store is None or self._store.get(device_id) is None:
        return True
    return self._settings.device(device_id).ask_before_receive


def _clipboard_enabled(self: Node, device_id: str) -> bool:
    """`ClipboardSync`: đồng bộ clipboard với `device_id` không (đọc cài đặt và kho lúc gọi)."""
    settings, store = self._settings, self._store
    if settings is None or store is None or store.get(device_id) is None:
        return False
    return settings.device(device_id).clipboard


def _clipboard_paused(self: Node) -> bool:
    """`ClipboardSync`: đang tạm dừng nhận (clipboard tới bị bỏ như `offer` mới)."""
    return self._transfers is not None and self._transfers.receiving_paused


def _before_pair_save(self: Node, device_id: str) -> None:
    """`PairingService` ngay trước `store.add`: ghép đôi (kể cả lại) đặt lại cài đặt theo thiết bị.

    Chỉ ghi khi file có mục của thiết bị; ghi lỗi → SettingsSaveError (ghép đôi `SAVE_FAILED`).
    Tên đang chờ hết trần đổi tên bị bỏ (không đè tên vừa ghép đôi), và lần ghép đôi tính là
    một lần ghi tên: cùng khối đồng bộ với `store.add`, nên hẹn giờ không chen vào giữa. Đồng
    bộ clipboard với máy đó về tắt (ghép đôi lại khi chưa hủy: bỏ clip đang gửi, đang ráp).
    """
    self._drop_pending_name(device_id)
    self._renamed_at[device_id] = self._now()
    if self._settings is not None and device_id in self._settings.devices:
        self._save_settings(self._settings.with_device(device_id, None))
    if self._clipboard is not None:
        self._clipboard.set_enabled(device_id, False)


def _restart_cleanup(self: Node) -> None:
    """Hẹn giờ dọn tạm lại từ đầu (đồng bộ): dọn ngay một lần (sau khi lần trước xong), rồi theo nhịp.

    Node không có thư mục nhận thì không làm gì.
    """
    transfers = self._transfers
    if transfers is None or transfers.receive_dir is None:
        return
    old = self._cleanup_task
    if old is not None:
        old.cancel()
    self._cleanup_task = asyncio.create_task(
        self._cleanup_temps(transfers, after_previous=True), name=f"{_TASK_NAME}.cleanup-temps"
    )
