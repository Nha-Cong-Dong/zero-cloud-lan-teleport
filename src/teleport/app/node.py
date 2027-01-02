"""Node Teleport: một thư mục cấu hình, một cổng, ghép đôi, mDNS và các kết nối điều khiển.

Vòng đời và mô hình tiến trình ở docs/architecture.md mục 2. `Node` giữ `node.lock`
từ `start()` tới `close()`, nạp danh tính và kho tin cậy, mở `Listener` trên một cổng
(47474, hoặc cổng dự phòng lưu trong `settings.json`), rồi giao kết nối tới:

- ghép đôi → `PairingService.handle_incoming`;
- điều khiển → `ControlChannel` (ping/pong); message truyền file → `TransferManager`; mảnh
  `clipboard` → `ClipboardSync` (`app.clipboard`, chỉ khi có `clipboard` backend);
- dữ liệu → `TransferManager.serve_data` (`app.transfers`).

Kết nối điều khiển (cả vào lẫn ra) do `core.links.LinkTracker` quyết định: tối đa
**một** kết nối cho mỗi thiết bị (chống trùng protocol §6.1), tự mở tới thiết bị tin
cậy thấy qua mDNS (hoặc chỉ một thiết bị: `auto_connect_to`), tới địa chỉ người dùng
đưa (`connect_hint`), và nối lại theo lịch §6.2. Node chỉ thực hiện hành động tracker
trả về; đổi kết nối (`LinkSwitched`) không báo `NodeEvent` mà chuyển kênh điều khiển của
`TransferManager` sang kết nối mới. Thiết bị còn lượt truyền dở được `hold` (nối lại theo
lịch kể cả khi mDNS báo máy đi). `DeviceRegistry` gộp mDNS + `trusted.json` + trạng thái
kết nối thành `DeviceView` cho giao diện, và `on_event` báo `NodeEvent` (thiết bị
lên/xuống, kết nối được/mất/lỗi, máy đã ghép đôi đổi tên). Mỗi `LinkUp` / `LinkSwitched`,
`hello` của kết nối điều khiển đã xác thực cập nhật `os` của view (chỉ RAM) và tên trong
`trusted.json` (`_refresh_peer`, protocol §5.5; tối đa một lần ghi mỗi
`PEER_RENAME_MIN_INTERVAL` cho mỗi thiết bị, tên bị trần chặn được hẹn áp khi hết trần).

Địa chỉ đã lưu (protocol §6.2, gạch “Địa chỉ đã lưu”): mỗi kết nối điều khiển RA mở xong tới
đúng thiết bị (fingerprint khớp) cho node địa chỉ IP:cổng đã chứng minh tới được máy đó;
`_learn_address` ghi nó vào `trusted.json` (`last_address`, chỉ khi đổi, tối đa một lần mỗi
`ADDRESS_SAVE_MIN_INTERVAL` cho mỗi thiết bị, không lưu địa chỉ Internet công khai) và đưa vào
tracker (`LinkTracker.remember`). Lúc khởi động, địa chỉ đã lưu của thiết bị `_auto_target` được
đưa vào tracker, nên máy đã ghép đôi tự nối lại khi mạng chặn mDNS, kể cả khi máy này đang ẩn.
`connect_address` (“Kết nối bằng IP…”) thử một địa chỉ cho máy đã ghép đôi và trả `ConnectResult`;
`retry_connect` ([Thử lại]) gọi `LinkTracker.retry_now` rồi trả kết quả của đúng lần thử đó.

mDNS là tùy chọn (`mdns=None`: tắt) và chỉ là gợi ý địa chỉ: kết nối luôn kiểm chứng
chỉ server với chứng chỉ đã lưu ngay trong bắt tay. Kết nối ra mở xong thì node báo
`Listener.note_outgoing_control`, để kết nối vào từ IP đó được ưu tiên khi cổng bị lũ
(protocol §2.3). Lỗi mDNS không làm `start()` thất bại. Khi quảng bá, node cứ
NETWORK_CHECK_INTERVAL giây đọc địa chỉ và đồng hồ (`core.discovery.NetworkWatch`):
địa chỉ đổi → khởi động lại mDNS; máy vừa thức dậy → quảng bá lại.

Truyền file (`receive_dir`, `auto_accept`, `rate_limit`, `on_transfer_event`) chạy ở
`TransferManager` (`node.transfers`); thứ tự đóng ở `close()` ở docs/architecture.md mục 5,
trần thời gian của nó là `close_time_limit()` (tính từ các hằng lúc gọi; CLI đặt hạn thoát cứng
theo hàm này). Mỗi instance mDNS chỉ được chờ đóng tối đa `MDNS_CLOSE_ALLOWANCE` giây trong
`close()`; phần còn lại chạy nền và được chờ cùng các task nền.

`find_trusted` tìm thiết bị tin cậy mà không lấy khóa, không tạo gì (`teleport send` kiểm
`--to` trước khi chạy node).

`unpair` chạy đồng bộ từ lúc xóa khỏi kho tới lúc lấy kết nối của máy đó ra khỏi bảng
và hủy mọi lượt truyền với nó (không có `await` xen giữa), rồi đóng kết nối đó. Kết nối
(vào hay ra) được đăng ký trước mọi `await`. Ghi `trusted.json` / `settings.json` chạy
đồng bộ trên event loop: file nhỏ, và nhờ vậy trạng thái trong RAM đổi cùng lúc với file.

Cài đặt (`app.settings`, đọc một lần lúc `start`): tên, thư mục nhận (`ReceiveDirChoice.SAVED`),
giới hạn tốc độ, ngưỡng dọn tạm, cài đặt theo thiết bị ("Hỏi trước khi nhận") và cài đặt của
giao diện (gồm nhớ trạng thái cửa sổ: `window`, `last_conversation`, `tray_hint_shown`); đổi lúc
chạy bằng các setter (`set_name`, `set_receive_dir`…), ghi file trước rồi mới đổi RAM;
`set_ui_preferences` không ghi khi không có gì đổi. Cài đặt theo thiết bị và `last_conversation`
chỉ có hiệu lực với thiết bị đang tin cậy; `unpair`, `unpair_offline` xóa cả hai của thiết bị đó,
ghép đôi (kể cả ghép đôi lại) xóa mục cài đặt theo thiết bị của nó.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
import os
from collections.abc import Callable, Collection, Coroutine, Iterable
from pathlib import Path
from typing import Any, Self

import teleport
from teleport import paths
from teleport.app import clipboard as app_clipboard
from teleport.app import (
    node_links as _links,
)
from teleport.app import (
    node_mdns as _mdns,
)
from teleport.app import (
    node_settings as _settings,
)
from teleport.app import receipts as app_receipts
from teleport.app import storage
from teleport.app import tombstones as tombstones
from teleport.app import transfers as app_transfers
from teleport.app.chat_history import ChatHistoryStore
from teleport.app.clipboard import ClipboardBackend, ClipboardEvent, ClipboardSync
from teleport.app.devices import DeviceNotFound as DeviceNotFound
from teleport.app.devices import DeviceRegistry
from teleport.app.devices import DeviceView as DeviceView
from teleport.app.devices import resolve_trusted as resolve_trusted
from teleport.app.direct_mode import DirectModeController, DirectModeEvent
from teleport.app.diskio import DiskExecutor as DiskExecutor
from teleport.app.diskio import DiskJob, DiskTimeout
from teleport.app.node_offline import (
    _check_existing_config_dir as _check_existing_config_dir,
)
from teleport.app.node_offline import (
    _mentions_device as _mentions_device,
)
from teleport.app.node_offline import (
    _normalize_transfer_query as _normalize_transfer_query,
)
from teleport.app.node_offline import (
    _resolve_offline_receive_dir as _resolve_offline_receive_dir,
)
from teleport.app.node_offline import (
    _scan_pending_in_dir as _scan_pending_in_dir,
)
from teleport.app.node_offline import (
    cancel_pending_offline as cancel_pending_offline,
)
from teleport.app.node_offline import (
    find_trusted as find_trusted,
)
from teleport.app.node_offline import (
    list_pending_offline as list_pending_offline,
)
from teleport.app.node_offline import (
    scan_devices as scan_devices,
)
from teleport.app.node_offline import (
    unpair_offline as unpair_offline,
)
from teleport.app.node_types import (
    _ANY_HOST as _ANY_HOST,
)
from teleport.app.node_types import (
    _CONNECT_RESULTS as _CONNECT_RESULTS,
)
from teleport.app.node_types import (
    _LOCAL_SUFFIX as _LOCAL_SUFFIX,
)
from teleport.app.node_types import (
    _MAX_INTERFACES as _MAX_INTERFACES,
)
from teleport.app.node_types import (
    _MAX_MDNS_INSTANCES as _MAX_MDNS_INSTANCES,
)
from teleport.app.node_types import (
    _OS_NAMES as _OS_NAMES,
)
from teleport.app.node_types import (
    _OS_STRIP_RE as _OS_STRIP_RE,
)
from teleport.app.node_types import (
    _TASK_NAME as _TASK_NAME,
)
from teleport.app.node_types import (
    _TRANSFER_QUERY_RE as _TRANSFER_QUERY_RE,
)
from teleport.app.node_types import (
    _UNSET as _UNSET,
)
from teleport.app.node_types import (
    ADDRESS_SAVE_MIN_INTERVAL as ADDRESS_SAVE_MIN_INTERVAL,
)
from teleport.app.node_types import (
    LOCK_TIMEOUT as LOCK_TIMEOUT,
)
from teleport.app.node_types import (
    MAX_SCAN_TIMEOUT as MAX_SCAN_TIMEOUT,
)
from teleport.app.node_types import (
    MDNS_CLOSE_ALLOWANCE as MDNS_CLOSE_ALLOWANCE,
)
from teleport.app.node_types import (
    MDNS_RETRY_BASE as MDNS_RETRY_BASE,
)
from teleport.app.node_types import (
    MDNS_RETRY_MAX as MDNS_RETRY_MAX,
)
from teleport.app.node_types import (
    NETWORK_CHECK_INTERVAL as NETWORK_CHECK_INTERVAL,
)
from teleport.app.node_types import (
    PEER_RENAME_MIN_INTERVAL as PEER_RENAME_MIN_INTERVAL,
)
from teleport.app.node_types import (
    SCAN_TIMEOUT as SCAN_TIMEOUT,
)
from teleport.app.node_types import (
    UNPAIR_CLOSE_TIMEOUT as UNPAIR_CLOSE_TIMEOUT,
)
from teleport.app.node_types import (
    AmbiguousTransfer as AmbiguousTransfer,
)
from teleport.app.node_types import (
    ChatTextReceived as ChatTextReceived,
)
from teleport.app.node_types import (
    ChatTextStatusChanged as ChatTextStatusChanged,
)
from teleport.app.node_types import (
    ConfigDirError as ConfigDirError,
)
from teleport.app.node_types import (
    ConnectFailed as ConnectFailed,
)
from teleport.app.node_types import (
    DeviceConnected as DeviceConnected,
)
from teleport.app.node_types import (
    DeviceDisconnected as DeviceDisconnected,
)
from teleport.app.node_types import (
    DeviceOffline as DeviceOffline,
)
from teleport.app.node_types import (
    DeviceOnline as DeviceOnline,
)
from teleport.app.node_types import (
    DeviceRenamed as DeviceRenamed,
)
from teleport.app.node_types import (
    DiscoveryUnavailable as DiscoveryUnavailable,
)
from teleport.app.node_types import (
    MdnsOptions as MdnsOptions,
)
from teleport.app.node_types import (
    NodeEvent as NodeEvent,
)
from teleport.app.node_types import (
    PendingTransfer as PendingTransfer,
)
from teleport.app.node_types import (
    ReceiveDirChoice as ReceiveDirChoice,
)
from teleport.app.node_types import (
    ReceiveDirUnavailable as ReceiveDirUnavailable,
)
from teleport.app.node_types import (
    ScanResult as ScanResult,
)
from teleport.app.node_types import (
    TransferNotFound as TransferNotFound,
)
from teleport.app.node_types import (
    _check_ipv4_list as _check_ipv4_list,
)
from teleport.app.node_types import (
    _check_seconds as _check_seconds,
)
from teleport.app.node_types import (
    _gone_view as _gone_view,
)
from teleport.app.node_types import (
    _hostname as _hostname,
)
from teleport.app.node_types import (
    _ignore as _ignore,
)
from teleport.app.node_types import (
    _mono_clock as _mono_clock,
)
from teleport.app.node_types import (
    _Unset as _Unset,
)
from teleport.app.node_types import (
    _wall_clock as _wall_clock,
)
from teleport.app.node_types import (
    close_time_limit as close_time_limit,
)
from teleport.app.node_types import (
    default_device_name as default_device_name,
)
from teleport.app.node_types import (
    device_os as device_os,
)
from teleport.app.pairing import PairingFinished, PairingPrompt
from teleport.app.pairing import PairingOutcome as PairingOutcome
from teleport.app.pairing import PairingService as PairingService
from teleport.app.quick_receive import QuickReceiveService as QuickReceiveService
from teleport.app.relay import RelayPayloadCallback, RelayService
from teleport.app.settings import DeviceSettings as DeviceSettings
from teleport.app.settings import Settings, SettingsSaveError
from teleport.app.settings import WindowGeometry as WindowGeometry
from teleport.app.storage import ReceiveDir as ReceiveDir
from teleport.app.storage import TempKind as TempKind
from teleport.app.sync_service import FolderSyncService, SyncRoundSummary
from teleport.app.transfers import ReceiveDirBusy as ReceiveDirBusy
from teleport.app.transfers import TransferManager, TransferUpdate
from teleport.app.watch import WatchPortalEvent, WatchPortalService
from teleport.app.web_guest import GuestSessionInfo, WebGuestManager
from teleport.core.chat_history import ChatDirection, ChatMessageEntry
from teleport.core.compression import ZSTD_AVAILABLE
from teleport.core.discovery import PROBE_INTERVAL as PROBE_INTERVAL
from teleport.core.discovery import RESOLVE_TIMEOUT as RESOLVE_TIMEOUT
from teleport.core.discovery import DeviceAdded as DeviceAdded
from teleport.core.discovery import DeviceEvent as DeviceEvent
from teleport.core.discovery import DeviceRemoved as DeviceRemoved
from teleport.core.discovery import DeviceUpdated as DeviceUpdated
from teleport.core.discovery import DiscoveredDevice as DiscoveredDevice
from teleport.core.discovery import NetworkChange as NetworkChange
from teleport.core.discovery import NetworkWatch as NetworkWatch
from teleport.core.links import CancelConnect as CancelConnect
from teleport.core.links import CloseConnection as CloseConnection
from teleport.core.links import Connect as Connect
from teleport.core.links import ConnectResult, LinkTracker
from teleport.core.links import LinkAction as LinkAction
from teleport.core.links import LinkDown as LinkDown
from teleport.core.links import LinkEvent as LinkEvent
from teleport.core.links import LinkFailed as LinkFailed
from teleport.core.links import LinkSwitched as LinkSwitched
from teleport.core.links import LinkUp as LinkUp
from teleport.core.links import Notify as Notify
from teleport.core.links import check_endpoint as check_endpoint
from teleport.core.links import is_saveable as is_saveable
from teleport.core.messages import (
    CAP_MULTI_STREAM_V1,
    CAP_PAUSE_V1,
    CAP_QUICK_RECV_V1,
    CAP_SELECTIVE_V1,
    CAP_STREAM_V1,
    CAP_SWARM_V1,
    CAP_ZSTD_V1,
    CAPABILITY_FOLDER_SYNC_V1,
    CAPABILITY_RELAY_V2,
    CAPABILITY_STEALTH_V2,
    PROTOCOL_VERSION,
    Hello,
    validate_device_id,
    validate_device_name,
)
from teleport.core.messages import MAX_CHAT_TEXT_BYTES as MAX_CHAT_TEXT_BYTES
from teleport.core.messages import ChatText as ChatText
from teleport.core.messages import Clipboard as Clipboard
from teleport.core.messages import ConnectionKind as ConnectionKind
from teleport.core.messages import MessageError as MessageError
from teleport.core.messages import Ping as Ping
from teleport.core.messages import Pong as Pong
from teleport.core.messages import validate_os as validate_os
from teleport.core.quick_receive import QuickReceiveStatus
from teleport.core.resume_state import TombstoneRecord as TombstoneRecord
from teleport.core.routing import RoutingRule as RoutingRule
from teleport.core.transfer import Direction
from teleport.core.watch import WatchPortalRule as WatchPortalRule
from teleport.lock import NodeLock
from teleport.net import connection as net_connection
from teleport.net.connection import DEFAULT_PORT as DEFAULT_PORT
from teleport.net.connection import ConnectError as ConnectError
from teleport.net.connection import Connection, Listener
from teleport.net.connection import ConnectionLostError as ConnectionLostError
from teleport.net.connection import ControlChannel as ControlChannel
from teleport.net.connection import IdentityMismatch as IdentityMismatch
from teleport.net.connection import Rejected as Rejected
from teleport.net.connection import Unreachable as Unreachable
from teleport.net.connection import VersionMismatch as VersionMismatch
from teleport.net.connection import open_control as open_control
from teleport.net.connection import probe_server_cert as probe_server_cert
from teleport.net.discovery import PROBE_TICK as PROBE_TICK
from teleport.net.discovery import DiscoveryError as DiscoveryError
from teleport.net.discovery import MdnsDiscovery as MdnsDiscovery
from teleport.trust.identity import CERT_FILE as CERT_FILE
from teleport.trust.identity import KEY_FILE as KEY_FILE
from teleport.trust.identity import Identity, load_or_create_identity
from teleport.trust.store import TrustedDevice as TrustedDevice
from teleport.trust.store import TrustStore
from teleport.trust.store import TrustStoreError as TrustStoreError

log = logging.getLogger("teleport.app.node")


class Node:
    """Một node Teleport trên một thư mục cấu hình. Dùng một lần: `start()`, rồi `close()`."""

    def __init__(
        self,
        config_dir: Path,
        *,
        name: str | None = None,
        port: int | None = None,
        host: str = _ANY_HOST,
        accept_pairing: bool = False,
        on_pairing_prompt: Callable[[PairingPrompt], None] | None = None,
        on_pairing_finished: Callable[[PairingFinished], None] | None = None,
        mdns: MdnsOptions | None = None,
        auto_connect: bool = True,
        auto_connect_to: str | Collection[str] | None = None,
        on_event: Callable[[NodeEvent], None] | None = None,
        receive_dir: str | os.PathLike[str] | ReceiveDirChoice | None = None,
        auto_accept: bool = False,
        rate_limit: int | None = None,
        on_transfer_event: Callable[[TransferUpdate], None] | None = None,
        on_quick_receive_changed: Callable[[QuickReceiveStatus], None] | None = None,
        save_args: bool = False,
        clipboard: ClipboardBackend | None = None,
        on_clipboard_event: Callable[[ClipboardEvent], None] | None = None,
        stealth: bool | None = None,
        enable_ipc: bool = False,
        suspend_sends: bool = False,
        delta_sync: bool | None = None,
        swarm_enabled: bool = True,
        on_watch_event: Callable[[WatchPortalEvent], None] | None = None,
        allow_relay: bool = False,
        on_relay_payload: RelayPayloadCallback | None = None,
    ) -> None:
        """`name` sai → MessageError (lớp con ValueError); `port` không phải None hay 0–65535 → ValueError.

        Cài đặt (`settings.json`) đọc một lần lúc `start()`. `name=None`: tên đã lưu, chưa có thì
        hostname; `name` khác None chỉ dùng cho lần chạy này (không lưu, trừ `save_args`).
        `port=None`: cổng đã lưu (hoặc 47474), bận thì để hệ điều
        hành chọn và lưu lại; `port` là số: đúng cổng đó, không dự phòng, không lưu.
        `host` được kiểm lúc `start()`. `mdns=None`: không dùng mDNS; khác None mà không
        phải `MdnsOptions` → TypeError. `auto_connect`: tự mở và giữ kết nối điều khiển
        tới thiết bị tin cậy thấy qua mDNS (không phải bool → ValueError).
        `auto_connect_to`: chỉ tự mở kết nối tới thiết bị có `device_id` này (registry vẫn
        nhận mọi thiết bị mDNS); sai → MessageError; khác None mà `auto_connect=False` →
        ValueError. `on_event` nhận `NodeEvent`, gọi đồng bộ trên loop; raise thì chỉ ghi log.
        `on_pairing_prompt=None`: node không hiện mã được nên không ghép đôi được;
        khi đó `accept_pairing=True` → ValueError.

        Truyền file (`app.transfers`): `receive_dir=None` → không nhận file (`offer` nhận
        `reject{not_receiving}`); đường dẫn → mở lúc `start()` (tạo nếu chưa có), không mở
        được thì `start` thất bại; `ReceiveDirChoice.SAVED` → thư mục đã lưu (chưa lưu thì
        `paths.default_receive_dir()`), không mở được thì node vẫn chạy mà không nhận file
        (`receive_dir_error`, đổi bằng `set_receive_dir`). Có
        `receive_dir` mà không tự nhận (`auto_accept=False`) và không có `on_transfer_event`
        để hỏi người dùng → ValueError. `auto_accept` không phải bool → ValueError.
        `rate_limit`: None (giới hạn đã lưu, chưa có thì không giới hạn) hoặc số nguyên ≥
        `transfers.MIN_RATE_LIMIT` byte/giây chỉ cho lần chạy này (không lưu), sai →
        ValueError. `on_transfer_event` nhận `TransferUpdate`, gọi đồng bộ trên loop; raise
        thì chỉ ghi log. `receive_dir` không phải đường dẫn dạng chuỗi, `on_transfer_event`
        không gọi được → TypeError.

        `save_args` (lần chạy đầu của giao diện): `start()` lưu `name` (nếu có) trước khi dựng
        `hello`, và lưu `receive_dir` (nếu là đường dẫn) ngay sau khi mở được, trước khi mở cổng
        và quảng bá; ghi lỗi thì `start` thất bại với `SettingsSaveError` (không quảng bá một tên
        người dùng chưa chọn). Không phải bool → ValueError.

        Đồng bộ clipboard (`app.clipboard`): `clipboard` là backend đọc/ghi clipboard thật (giao
        diện; test dùng `FakeClipboard`); None (CLI) → node không đồng bộ clipboard, mảnh
        `clipboard` tới bị bỏ qua. `on_clipboard_event` nhận `ClipboardEvent`, gọi đồng bộ trên
        loop; raise thì chỉ ghi log; không gọi được → TypeError.
        """
        import teleport.app.node as _node

        if name is not None:
            validate_device_name(name)
        if port is not None and (type(port) is not int or not 0 <= port <= 65535):
            raise ValueError("port phải là None hoặc số nguyên 0–65535")
        if type(accept_pairing) is not bool:
            raise ValueError("accept_pairing phải là bool")
        if accept_pairing and on_pairing_prompt is None:
            raise ValueError("accept_pairing=True cần on_pairing_prompt để hiện mã ghép đôi")
        if mdns is not None and not isinstance(mdns, MdnsOptions):
            raise TypeError("mdns phải là None hoặc MdnsOptions")
        if type(auto_connect) is not bool:
            raise ValueError("auto_connect phải là bool")
        auto_targets: set[str] | None = None
        if auto_connect_to is not None:
            if isinstance(auto_connect_to, str):
                validate_device_id(auto_connect_to)
                auto_targets = {auto_connect_to}
            elif isinstance(auto_connect_to, Collection) and not isinstance(
                auto_connect_to, (bytes, bytearray)
            ):
                for dev in auto_connect_to:
                    if not isinstance(dev, str):
                        raise ValueError("mỗi device_id trong auto_connect_to phải là chuỗi")
                    validate_device_id(dev)
                auto_targets = set(auto_connect_to)
            else:
                raise ValueError("auto_connect_to phải là chuỗi hoặc tập hợp chuỗi device_id")
            if not auto_connect:
                raise ValueError("auto_connect_to cần auto_connect=True")
        receive_path: Path | None = None
        receive_saved = isinstance(receive_dir, ReceiveDirChoice)  # chỉ có SAVED
        if receive_dir is not None and not isinstance(receive_dir, ReceiveDirChoice):
            raw = os.fspath(receive_dir)  # không phải đường dẫn → TypeError
            if not isinstance(raw, str):
                raise TypeError("receive_dir phải là đường dẫn dạng chuỗi")
            receive_path = Path(raw)
        if type(auto_accept) is not bool:
            raise ValueError("auto_accept phải là bool")
        minimum = app_transfers.MIN_RATE_LIMIT
        if rate_limit is not None and (type(rate_limit) is not int or rate_limit < minimum):
            raise ValueError(f"rate_limit phải là None hoặc số nguyên ≥ {minimum} (byte/giây)")
        if on_transfer_event is not None and not callable(on_transfer_event):
            raise TypeError("on_transfer_event phải là hàm")
        has_dir = receive_path is not None or receive_saved
        if has_dir and not auto_accept and on_transfer_event is None:
            raise ValueError("receive_dir cần auto_accept=True hoặc on_transfer_event để hỏi người dùng")
        if type(save_args) is not bool:
            raise ValueError("save_args phải là bool")
        if type(suspend_sends) is not bool:
            raise ValueError("suspend_sends phải là bool")
        if delta_sync is not None and type(delta_sync) is not bool:
            raise ValueError("delta_sync phải là bool")
        if type(swarm_enabled) is not bool:
            raise ValueError("swarm_enabled phải là bool")
        if on_watch_event is not None and not callable(on_watch_event):
            raise TypeError("on_watch_event phải là hàm")
        if on_clipboard_event is not None and not callable(on_clipboard_event):
            raise TypeError("on_clipboard_event phải là hàm")
        self._config_dir = Path(config_dir)
        self._name_arg = name
        self._port_arg = port
        self._host = host
        self._accept_pairing = accept_pairing
        self._on_pairing_prompt = on_pairing_prompt  # None: không ghép đôi được (PairingService)
        self._on_pairing_finished = on_pairing_finished or _ignore
        self._mdns_opts = mdns
        self._auto_connect = auto_connect
        self._auto_connect_to = auto_targets  # None: mọi thiết bị tin cậy
        self._on_event = on_event or _ignore
        self._receive_path = receive_path
        self._receive_saved = receive_saved  # `ReceiveDirChoice.SAVED`
        self._auto_accept = auto_accept
        self._rate_limit = rate_limit  # None: giới hạn đã lưu
        self._on_transfer_event = on_transfer_event
        self._on_quick_receive_changed = on_quick_receive_changed
        self._save_args = save_args
        self._clipboard_backend = clipboard
        self._on_clipboard_event = on_clipboard_event or _ignore
        self._settings: Settings | None = None  # đọc lúc `start`; đổi cùng lúc với file (`_save_settings`)
        self._receive_dir_error: ReceiveDirUnavailable | None = None  # thư mục `SAVED` không mở được
        self._receive_dir_lock = asyncio.Lock()  # `set_receive_dir` chạy lần lượt
        self._visible = True  # chế độ ẩn (F10): `settings.visible`, đọc lúc `start`, đổi bằng `set_visible`
        self._stealth_arg = stealth
        self._stealth = False  # đọc lúc `start`, đổi bằng `set_stealth`
        self._enable_ipc = enable_ipc
        self._suspend_sends = suspend_sends
        self._delta_sync_arg = delta_sync
        self._swarm_enabled = swarm_enabled
        self._on_watch_event = on_watch_event
        self._allow_relay = bool(allow_relay)
        self._on_relay_payload = on_relay_payload
        self._relay: RelayService | None = None
        self._ipc: Any = None
        self._watch_portals: WatchPortalService | None = None
        self._folder_sync: FolderSyncService | None = None
        self._chat_history: ChatHistoryStore | None = None

        self._started = False  # start() đã được gọi (thành công hay không)
        self._running = False  # start() thành công, close() chưa xong
        self._closing = False
        self._close_done: asyncio.Event | None = None
        self._lock: NodeLock | None = None
        self._identity: Identity | None = None
        self._store: TrustStore | None = None
        self._hello: Hello | None = None
        self._pairing: _node.PairingService | None = None
        self._listener: Listener | None = None
        self._links: LinkTracker | None = None
        self._registry: DeviceRegistry | None = None
        self._disk: _node.DiskExecutor | None = None  # I/O đĩa của truyền file; TransferManager đóng nó
        self._transfers: TransferManager | None = None
        self._quick_receive: QuickReceiveService | None = None
        self._clipboard: ClipboardSync | None = None  # chỉ khi có `clipboard` backend
        self._conns: dict[int, Connection] = {}  # conn_id → kết nối điều khiển đang chạy (vào lẫn ra)
        self._channels: dict[int, ControlChannel] = {}  # conn_id → kênh keepalive + đo RTT
        self._local_ips: tuple[str, ...] = ()  # IPv4 nội bộ hiện tại để chẩn đoán kết nối
        self._wired_ips: tuple[str, ...] = ()  # IPv4 card dây LAN nội bộ để ưu tiên khi gọi peer
        self._usb_ips: tuple[str, ...] = ()  # IPv4 card cáp USB (RNDIS/NCM) để ưu tiên cao nhất
        self._next_conn_id = 1
        self._attempts: dict[int, asyncio.Task] = {}  # attempt_id → task của lần thử đang chạy
        self._link_tasks: set[asyncio.Task] = set()  # task `link-out` (thử rồi chạy kết nối ra)
        self._background: set[asyncio.Task] = set()  # task đóng kết nối
        self._links_wake = asyncio.Event()  # bộ hẹn giờ của tracker tính lại `next_wakeup`
        self._timer_deadline: float | None = None  # thời điểm bộ hẹn giờ đang chờ tới
        self._timer_task: asyncio.Task | None = None
        self._netwatch_task: asyncio.Task | None = None
        self._cleanup_task: asyncio.Task | None = None  # hẹn giờ dọn tạm (chỉ khi có thư mục nhận)
        self._guest_manager: WebGuestManager | None = None
        self._direct_mode: DirectModeController | None = None
        self._on_direct_event: Callable[[DirectModeEvent], None] | None = None
        self._mdns: _node.MdnsDiscovery | None = None
        self._mdns_closing: set[_node.MdnsDiscovery] = set()  # instance cũ đang đóng (khởi động lại)
        self._mdns_lock = asyncio.Lock()
        self._discovery_active = False
        self._discovery_error: Exception | None = None
        self._mdns_error_key: tuple[str, type, str] | None = None  # lỗi mDNS đã ghi WARNING gần nhất
        # Máy đã ghép đôi đổi tên (`_refresh_peer`): lần thử ghi gần nhất (giờ loop), tên chờ hết
        # trần PEER_RENAME_MIN_INTERVAL và hẹn giờ áp nó, theo device_id.
        self._renamed_at: dict[str, float] = {}
        self._pending_names: dict[str, str] = {}
        self._rename_timers: dict[str, asyncio.TimerHandle] = {}
        # Địa chỉ đã quan sát của máy đã ghép đôi (`_learn_address`): lần thử ghi gần nhất (giờ loop),
        # địa chỉ chờ hết trần ADDRESS_SAVE_MIN_INTERVAL (kèm fingerprint lúc học) và hẹn giờ áp nó.
        self._address_saved_at: dict[str, float] = {}
        self._pending_addresses: dict[str, tuple[str, int, str]] = {}
        self._address_timers: dict[str, asyncio.TimerHandle] = {}
        # `connect_address` đang chờ: device_id → [(ip, cổng, future)], mỗi lời gọi một future.
        self._address_waiters: dict[str, list[tuple[str, int, asyncio.Future[ConnectResult]]]] = {}
        # `retry_connect` đang chờ: device_id → [(attempt_id, future)], mỗi lời gọi một future.
        self._retry_waiters: dict[str, list[tuple[int, asyncio.Future[ConnectResult]]]] = {}
        # Thông tin probe khi IdentityMismatch (attempt_id → (address, port, actual_fingerprint)).
        self._mismatch_probes: dict[int, tuple[str, int, str | None]] = {}
        self._finishing_attempt_id: int | None = None

    async def start(self) -> None:
        """Lấy `node.lock`, nạp danh tính, kho tin cậy và cài đặt, mở cổng, bật mDNS (nếu có).

        Cài đặt đọc một lần (`Settings.load`) trước khi dựng `hello`. Có `receive_dir` thì mở thư mục
        nhận (qua `DiskExecutor`, hạn `DISK_OP_TIMEOUT`). Tạo
        `TransferManager` và chạy `TransferManager.restore()` trước khi mở cổng: khôi phục bia mộ
        (`tombstones.json`, nạp song song với `history.json`), lượt đã xong và lượt nhận dở; `start`
        có thể chậm thêm tối đa hạn đọc bia mộ (`DISK_OP_TIMEOUT`) + hạn quét (`DISK_SYNC_TIMEOUT`)
        + hạn tổng của bước mở lại (docs/architecture.md mục 5). Sau khi mở cổng và mDNS, có
        `receive_dir` thì bật hẹn giờ dọn tạm (`cleanup_temps`, lần đầu chạy ngay, rồi mỗi
        `CLEANUP_INTERVAL`).

        Lỗi bay ra sau khi đã dọn (đóng cổng, đóng mDNS, nhả khóa): NodeLockedError,
        IdentityError (cả khi `PairingService` không đọc được khóa để ký lúc ghép đôi),
        TrustStoreError, ConfigDirError (OSError khi lấy khóa, nạp danh
        tính hay kho tin cậy), ReceiveDirUnavailable (không mở được thư mục nhận là đường dẫn
        tường minh; `SAVED` thì không lỗi: `receive_dir_error`), SettingsSaveError (`save_args`
        mà không ghi được `settings.json`), OSError
        (không mở được cổng), ValueError (`host` sai). Bị
        hủy lần nữa trong lúc dọn thì cổng vẫn đóng đồng bộ trước khi nhả khóa, còn mDNS
        đóng nền sau khi đã nhả khóa. Thất bại hay bị hủy trong lúc khôi phục: lần mở lại xong muộn
        được đóng nền, thư mục nhận đóng sau khi mọi việc đĩa dùng nó đã xong (đuôi đĩa,
        `TransferManager.abort_now`), có thể sau khi đã nhả khóa. Lỗi mDNS không làm `start` thất bại (xem
        `discovery_error`). Gọi lần hai, sau khi `start` thất bại hoặc sau `close()` →
        RuntimeError.
        """
        import teleport.app.node as _node

        if self._started or self._close_done is not None:
            raise RuntimeError("Node chỉ start được một lần")
        self._started = True
        lock = NodeLock(self._config_dir)
        try:
            lock.acquire(timeout=_node.LOCK_TIMEOUT)
        except OSError as e:
            raise ConfigDirError(self._config_dir, e) from e
        listener: Listener | None = None
        try:
            try:
                identity = load_or_create_identity(self._config_dir)
                store = TrustStore.load(self._config_dir)
            except OSError as e:
                raise ConfigDirError(self._config_dir, e) from e
            self._identity, self._store = identity, store
            # Đọc cài đặt đúng một lần; từ đây `self._settings` đổi cùng lúc với file.
            self._settings = Settings.load(self._config_dir)
            self._visible = self._settings.visible
            self._stealth = self._stealth_arg if self._stealth_arg is not None else self._settings.stealth
            if self._save_args and self._name_arg is not None and self._settings.name != self._name_arg:
                # Lần chạy đầu: lưu tên người dùng chọn trước khi quảng bá nó.
                self._save_settings(dataclasses.replace(self._settings, name=self._name_arg))
            name = self._name_arg or self._settings.name or default_device_name(identity)
            base_caps = (
                (
                    CAP_SWARM_V1,
                    CAP_PAUSE_V1,
                    CAP_STREAM_V1,
                    CAP_MULTI_STREAM_V1,
                    CAP_SELECTIVE_V1,
                    CAP_QUICK_RECV_V1,
                )
                if self._swarm_enabled
                else (
                    CAP_PAUSE_V1,
                    CAP_STREAM_V1,
                    CAP_MULTI_STREAM_V1,
                    CAP_SELECTIVE_V1,
                    CAP_QUICK_RECV_V1,
                )
            )
            caps = (
                *base_caps,
                CAPABILITY_STEALTH_V2,
                CAPABILITY_RELAY_V2,
                CAPABILITY_FOLDER_SYNC_V1,
                *((CAP_ZSTD_V1,) if ZSTD_AVAILABLE else ()),
            )
            hello = Hello(
                PROTOCOL_VERSION,
                identity.device_id,
                name,
                teleport.__version__,
                _node.device_os(),
                capabilities=caps,
            )
            pairing = _node.PairingService(
                identity=identity,
                hello=hello,
                store=store,
                on_prompt=self._on_pairing_prompt,
                on_finished=self._pairing_finished,
                on_trust_changed=self._trust_changed,
                accepting=self._accept_pairing,
                before_save=self._before_pair_save,
            )
            listener = Listener(
                identity,
                hello,
                store.cert_pems(),
                store.is_trusted,
                self._on_connection,
                allow_anonymous=self._allows_anonymous,
            )
            self._hello = hello
            self._pairing, self._listener = pairing, listener
            # Tracker có trước khi mở cổng: kết nối vào có thể tới ngay.
            self._registry = DeviceRegistry(identity.device_id)
            self._links = LinkTracker(identity.device_id)
            self._registry.set_trusted(store.devices())
            self._apply(self._links.trusted_changed(self._trusted_ids(), self._now()))
            disk = self._disk = _node.DiskExecutor()
            receive_dir = await self._start_receive_dir(disk)
            # TransferManager có trước khi mở cổng: kết nối dữ liệu vào có thể tới ngay.
            settings = self._settings
            assert settings is not None
            transfers = TransferManager(
                identity=identity,
                hello=hello,
                store=store,
                executor=disk,
                receive_dir=receive_dir,
                config_dir=self._config_dir,
                auto_accept=self._auto_accept,
                rate_limit=settings.rate_limit if self._rate_limit is None else self._rate_limit,
                on_event=self._dispatch_transfer_event,
                new_id=self._new_conn_id,
                set_hold=self._transfer_hold,
                ask_before_receive=self._asks_before_receive,
                create_subfolder=settings.create_subfolder,
                suspend_sends=self._suspend_sends,
                delta_enabled=settings.delta_sync if self._delta_sync_arg is None else self._delta_sync_arg,
                routing_rules=settings.routing_rules,
                device_receive_dirs={
                    did: ds.receive_dir for did, ds in settings.devices.items() if ds.receive_dir
                },
                swarm_enabled=self._swarm_enabled,
            )
            if settings.temp_retention_days is not None:
                transfers.set_temp_retention(settings.temp_retention_days * 86400.0)
            self._transfers = transfers
            transfers.start()
            self._relay = RelayService(
                self_device_id=identity.device_id,
                self_fingerprint_hex=identity.fingerprint,
                self_private_key_pem=identity.key_path.read_bytes(),
                get_peer_fingerprint=lambda d: (
                    dev.fingerprint
                    if self._store is not None and (dev := self._store.get(d)) is not None
                    else None
                ),
                get_peer_cert_pem=lambda d: (
                    dev.cert_pem
                    if self._store is not None and (dev := self._store.get(d)) is not None
                    else None
                ),
                get_trusted_ids=lambda: (
                    {d.device_id for d in self._store.devices()} if self._store is not None else set()
                ),
                send_control=self._send_control_msg,
                allow_relay=self._allow_relay,
                on_payload=self._on_relay_payload,
            )
            self._quick_receive = QuickReceiveService(
                self,
                on_status_changed=self._on_quick_receive_changed,
            )
            if self._clipboard_backend is not None:
                # Sau TransferManager (`paused` đọc nó), trước khi mở cổng (kết nối có thể tới ngay).
                self._clipboard = ClipboardSync(
                    backend=self._clipboard_backend,
                    enabled=self._clipboard_enabled,
                    paused=self._clipboard_paused,
                    on_event=self._on_clipboard_event,
                    control_idle=transfers.control_idle,
                )
                self._clipboard.start()
            chat_history = ChatHistoryStore(executor=disk, config_dir=self._config_dir)
            await chat_history.load()
            self._chat_history = chat_history
            # Khôi phục lượt nhận dở, bia mộ, lượt đã xong trước khi mở cổng (lời gọi engine đầu tiên).
            await transfers.restore()
            if self._close_done is not None:
                raise RuntimeError("Node đã bị đóng trong lúc khởi động")
            await self._listen(listener)
            if self._close_done is not None:
                raise RuntimeError("Node đã bị đóng trong lúc khởi động")
            if self._mdns_opts is not None:
                await self._start_mdns()
                if self._close_done is not None:
                    raise RuntimeError("Node đã bị đóng trong lúc khởi động")
            self._timer_task = asyncio.create_task(self._links_timer(), name=f"{_TASK_NAME}.links-timer")
            # Sau `transfers.restore()` (lời gọi engine đầu tiên) và khi cổng, mDNS đã sẵn sàng.
            self._remember_saved_addresses()
            if self._mdns_opts is not None and self._mdns_opts.advertise:
                self._netwatch_task = asyncio.create_task(self._netwatch(), name=f"{_TASK_NAME}.netwatch")
            if receive_dir is not None:
                self._cleanup_task = asyncio.create_task(
                    self._cleanup_temps(transfers), name=f"{_TASK_NAME}.cleanup-temps"
                )
            watch = WatchPortalService(
                executor=disk,
                is_trusted=lambda d: self._store is not None and self._store.get(d) is not None,
                is_connected=lambda d: self._links is not None and d in self._links.connected(),
                send_files=lambda d, p, base_dir=None: transfers.send(
                    d, p, allow_dirs=False, base_dir=base_dir
                ),
                on_event=self._on_watch_event,
                state_path=self._config_dir / "watch_state.json",
            )
            watch.set_rules(settings.watch_portals)
            watch.start()
            self._watch_portals = watch
            folder_sync = FolderSyncService(
                executor=disk,
                state_dir=self._config_dir,
                is_connected=lambda d: self._links is not None and d in self._links.connected(),
                send_control=self._send_control_msg,
                get_peer_name=lambda d: (
                    dev.name if self._store is not None and (dev := self._store.get(d)) is not None else d[:8]
                ),
            )
            folder_sync.set_rules(settings.sync_pairs)
            folder_sync.start()
            self._folder_sync = folder_sync
            if self._enable_ipc:
                from teleport.app.ipc import IpcServer

                self._ipc = IpcServer(self._config_dir, self)
                with contextlib.suppress(Exception):
                    await self._ipc.start()
        except BaseException:
            self._closing = True  # _apply không tạo task mới nữa
            self._cancel_rename_timers()
            self._cancel_address_timers()
            if self._clipboard is not None:
                self._clipboard.abort()
            try:
                await self._abort_start(listener)
            finally:
                self._identity = self._store = self._hello = None
                self._settings = None
                self._pairing = self._listener = None
                self._links = self._registry = None
                self._transfers = self._disk = None
                self._clipboard = None
                self._chat_history = None
                lock.release()
            raise
        self._lock = lock
        self._running = True
        log.info("node chạy trên cổng %d, mã máy %s", listener.port, identity.device_id[:8])

    async def _abort_start(self, listener: Listener | None) -> None:
        """Dọn khi `start` thất bại hoặc bị hủy: task nền, cổng, kết nối, mDNS.

        Đóng cổng trước mDNS. Bị hủy lần nữa trong lúc dọn thì làm như nhánh hủy của
        `close()`: đóng cổng ngay (đồng bộ), đóng mDNS chạy nền, rồi để lỗi bay ra — bên
        gọi chỉ nhả khóa sau khi cổng đã đóng.
        """
        if self._ipc is not None:
            with contextlib.suppress(Exception):
                await self._ipc.close()
            self._ipc = None
        if self._watch_portals is not None:
            with contextlib.suppress(Exception):
                await self._watch_portals.close()
            self._watch_portals = None
        tasks = [t for t in (self._timer_task, self._netwatch_task, self._cleanup_task) if t is not None]
        tasks += [*self._attempts.values(), *self._link_tasks]
        for task in tasks:
            task.cancel()
        # Truyền file: chưa có lượt nào (cổng chưa nhận kết nối) — hủy task mạng, shutdown executor;
        # task đĩa (như đóng handle mở lại tới muộn của `restore`) không bị hủy, thư mục nhận đóng
        # ngay hay ở đuôi đĩa khi mọi việc dùng nó đã xong (`TransferManager.abort_now`).
        if self._transfers is not None:
            self._transfers.abort_now()
        elif self._disk is not None:
            self._disk.shutdown()
        listener_closing = False
        try:
            if listener is not None:
                listener_closing = True
                await listener.close()
            for m in self._mdns_instances():
                await m.close()
                self._mdns_closing.discard(m)
                if self._mdns is m:
                    self._mdns = None
            await self._drain_background()
        except BaseException:
            for task in self._all_node_tasks():
                task.cancel()
            if listener is not None and not listener_closing:
                self._stop_listener_now(listener)
            for m in self._mdns_instances():
                # Phần đóng socket của MdnsDiscovery.close chạy tới cùng kể cả khi bị hủy.
                self._spawn(m.close(), f"{_TASK_NAME}.close-mdns")
            raise
        finally:
            self._mdns = None
            self._mdns_closing.clear()
            self._discovery_active = False

    async def _start_receive_dir(self, disk: DiskExecutor) -> storage.ReceiveDir | None:
        """Thư mục nhận lúc `start` (đường dẫn, `SAVED` hay không có); xem docstring constructor."""
        assert self._settings is not None
        if self._receive_path is None and not self._receive_saved:
            return None
        if self._receive_path is not None:
            receive_dir = await self._open_receive_dir(disk, self._receive_path)
        else:
            saved = self._settings.receive_dir
            path = paths.default_receive_dir() if saved is None else Path(saved)
            try:
                receive_dir = await self._open_receive_dir(disk, path)
            except ReceiveDirUnavailable as e:
                # Vẫn chạy (gửi được), không nhận; không tự chuyển sang thư mục khác.
                log.warning("thư mục nhận đã lưu không mở được: node chạy mà không nhận file")
                self._receive_dir_error = e
                return None
        if self._close_done is not None:
            receive_dir.close()
            raise RuntimeError("Node đã bị đóng trong lúc khởi động")
        root = str(receive_dir.root)
        if self._save_args and self._receive_path is not None and self._settings.receive_dir != root:
            try:
                self._save_settings(dataclasses.replace(self._settings, receive_dir=root))
            except BaseException:
                receive_dir.close()  # chưa giao cho TransferManager: không ai khác đóng nó
                raise
        return receive_dir

    async def _open_receive_dir(self, disk: DiskExecutor, path: Path) -> storage.ReceiveDir:
        """`ReceiveDir.open` qua executor, hạn `DISK_OP_TIMEOUT`; lỗi → ReceiveDirUnavailable."""
        job = disk.submit(storage.ReceiveDir.open, path)
        try:
            return await job.result(app_transfers.DISK_OP_TIMEOUT)
        except (storage.StorageError, OSError, DiskTimeout) as e:
            if isinstance(e, DiskTimeout):
                # Mở xong muộn thì đóng ngay (task nền, `_abort_start` chờ có giới hạn).
                self._spawn(self._close_late_receive_dir(job), f"{_TASK_NAME}.close-receive-dir")
            log.warning("không mở được thư mục nhận (%s)", type(e).__name__)
            raise ReceiveDirUnavailable(path) from e
        except asyncio.CancelledError:
            if not job.cancel():
                self._spawn(self._close_late_receive_dir(job), f"{_TASK_NAME}.close-receive-dir")
            raise

    @staticmethod
    async def _close_late_receive_dir(job: DiskJob[storage.ReceiveDir]) -> None:
        await job.settled()
        try:
            receive_dir = await job.result(None)
        except (Exception, asyncio.CancelledError):
            return
        receive_dir.close()

    async def _listen(self, listener: Listener) -> None:
        """Mở cổng: cổng chỉ định, hoặc cổng ưu tiên rồi dự phòng (protocol §2.1)."""
        import teleport.app.node as _node

        if self._port_arg is not None:
            await listener.start(self._host, self._port_arg)
            return
        assert self._settings is not None
        preferred = self._settings.port or _node.DEFAULT_PORT
        try:
            await listener.start(self._host, preferred)
            return
        except OSError as e:
            # Mọi OSError: Windows báo WSAEACCES khi cổng nằm trong dải Hyper-V/WSL giữ chỗ.
            log.warning(
                "không mở được cổng %d (errno %s), để hệ điều hành chọn cổng khác", preferred, e.errno
            )
        await listener.start(self._host, 0)
        try:
            # Dựng từ `self._settings` lúc này (không phải bản chụp trước `await`).
            self._save_settings(dataclasses.replace(self._settings, port=listener.port))
        except SettingsSaveError as e:
            # ValueError/TypeError/RecursionError: trường lạ giữ lại từ file (ví dụ JSON lồng
            # quá sâu, đọc được nhưng không ghi lại được) — node vẫn chạy, chỉ không lưu cổng.
            cause = e.__cause__
            log.warning("không lưu được cổng dự phòng vào settings.json (%s)", type(cause).__name__)

    async def close(self) -> None:
        """Tạm dừng lượt đang nhận, hủy các lượt truyền khác và phiên ghép đôi, gửi goodbye mDNS,
        đóng cổng và mọi kết nối, dọn thư mục tạm, lưu bia mộ, nhả `node.lock`.

        Thứ tự (docs/architecture.md mục 5): `TransferManager.begin_close()` (trước `await` đầu
        tiên): tạm dừng lượt đang nhận (không `cancel`, thư mục tạm giữ cho lần chạy sau), hủy lượt
        gửi và `offer` đang chờ; dừng đồng bộ clipboard (`ClipboardSync.close()`, đồng bộ) và hẹn
        giờ (`core.links`, theo dõi mạng, dọn tạm); chờ mảnh clipboard đang gửi dở xong tối đa
        `CLIP_CLOSE_WAIT` (`ClipboardSync.drain`, để nó không giữ khóa gửi khi `cancel` cần); chờ
        đẩy các `cancel` ra kết nối điều khiển tối đa `CANCEL_FLUSH_TIMEOUT`, trước khi cổng cắt
        kết nối dữ liệu, rồi hủy các task gửi clipboard còn lại (`ClipboardSync.abort()`); đóng
        ghép đôi, mDNS (mỗi instance chờ tối đa `MDNS_CLOSE_ALLOWANCE`), cổng, kết nối; rồi
        `TransferManager.close()`: chờ các hàng đĩa tối đa `CLOSE_DISK_WAIT`, xả `tombstones.json`
        và `history.json` (song song) tối đa `TOMBSTONE_FLUSH_TIMEOUT`, đóng thư mục nhận (ngay,
        hay ở đuôi đĩa chạy nền khi còn thread đĩa bận: `TransferManager.close`).
        Gọi nhiều lần hay đồng thời đều được; trước `start` hay sau khi `start` thất bại thì không
        làm gì. Bị hủy giữa chừng thì vẫn hủy cứng mọi phiên ghép đôi (không ghi `trusted.json`
        nữa), mọi task
        mạng của truyền file (không chờ đĩa: task đĩa không bị hủy mà chạy nốt bước dọn nền,
        `TransferManager.abort_now`), ngừng nhận kết nối và hủy mọi kết nối trước khi nhả khóa
        (phần chờ đóng xong, kể cả mDNS, chạy nền, có giới hạn), rồi để CancelledError bay ra.
        Đuôi đĩa có thể còn chạy sau khi khóa đã nhả.
        """
        if self._close_done is not None:
            await self._close_done.wait()
            return
        self._close_done = asyncio.Event()
        if not self._running:
            self._close_done.set()
            return
        self._closing = True
        self._cancel_rename_timers()
        self._cancel_address_timers()
        self._fail_address_waiters()  # cùng khối đồng bộ với `_closing`, trước `await` đầu tiên
        self._fail_retry_waiters()
        assert self._pairing is not None and self._listener is not None
        listener_closing = False
        transfers = self._transfers
        try:
            if self._ipc is not None:
                with contextlib.suppress(Exception):
                    await self._ipc.close()
                self._ipc = None
            if self._quick_receive is not None:
                self._quick_receive.close()
            if transfers is not None:
                # Đồng bộ, trước await đầu tiên: tạm dừng lượt đang nhận, ngừng nhận offer, hủy lượt khác.
                transfers.begin_close()
            if self._clipboard is not None:
                self._clipboard.close()  # đồng bộ: không đọc/ghi/gửi clip mới nữa
            if self._watch_portals is not None:
                with contextlib.suppress(Exception):
                    await self._watch_portals.close()
                self._watch_portals = None
            if self._folder_sync is not None:
                with contextlib.suppress(Exception):
                    await self._folder_sync.stop()
                self._folder_sync = None
            if self._relay is not None:
                with contextlib.suppress(Exception):
                    await self._relay.close()
                self._relay = None
            await self._stop_tasks([self._timer_task, self._netwatch_task, self._cleanup_task])
            if self._clipboard is not None:
                # Mảnh clip đang gửi dở giữ khóa gửi của kết nối điều khiển: chờ nó xong trước khi
                # tính hạn đẩy `cancel` (đường chậm: một mảnh có thể lâu hơn CANCEL_FLUSH_TIMEOUT).
                await self._clipboard.drain(app_clipboard.CLIP_CLOSE_WAIT)
            if transfers is not None:
                await transfers.flush_control(app_transfers.CANCEL_FLUSH_TIMEOUT)
            if self._clipboard is not None:
                # Kết nối sắp đóng: hủy cả mảnh clip đang gửi dở (sau khi các `cancel` đã đi).
                self._clipboard.abort()
            await self._pairing.close()  # phiên đang chạy gửi pair_abort{user}
            for m in self._mdns_instances():
                await self._close_mdns(m)  # goodbye: máy khác xóa máy này ngay (mvp N1)
                self._mdns_closing.discard(m)
            self._mdns = None
            self._discovery_active = False
            for task in list(self._attempts.values()):
                task.cancel()
            listener_closing = True
            await self._listener.close()  # hủy handler còn lại, đóng kết nối vào
            for task in list(self._link_tasks):
                task.cancel()  # kết nối ra: ControlChannel đóng gọn
            await self._drain_background()
            if self._direct_mode is not None:
                with contextlib.suppress(Exception):
                    await self._direct_mode.stop(reason="node_closing")
            if self._guest_manager is not None:
                with contextlib.suppress(Exception):
                    await self._guest_manager.stop_session()
            if self._chat_history is not None:
                with contextlib.suppress(Exception):
                    await self._chat_history.flush(app_transfers.TOMBSTONE_FLUSH_TIMEOUT)
            if transfers is not None:
                # Task dữ liệu, hàng đĩa (≤ CLOSE_DISK_WAIT), bia mộ và lịch sử (song song,
                # ≤ TOMBSTONE_FLUSH_TIMEOUT), thư mục nhận.
                await transfers.close()
        except BaseException:
            if self._ipc is not None:
                self._spawn(self._ipc.close(), f"{_TASK_NAME}.close-ipc")
                self._ipc = None
            self._pairing.abort_all()
            if transfers is not None:
                transfers.abort_now()
            if self._clipboard is not None:
                self._clipboard.abort()
            for task in self._all_node_tasks():
                task.cancel()  # Connection.close() bị hủy thì abort
            if not listener_closing:
                self._stop_listener_now(self._listener)
            for m in self._mdns_instances():
                # Phần đóng socket của MdnsDiscovery.close chạy tới cùng kể cả khi bị hủy.
                self._spawn(m.close(), f"{_TASK_NAME}.close-mdns")
            self._mdns = None
            self._mdns_closing.clear()
            self._discovery_active = False
            raise
        finally:
            self._running = False
            self._mismatch_probes.clear()
            self._finishing_attempt_id = None
            if self._lock is not None:
                self._lock.release()
            self._close_done.set()

    async def _close_mdns(self, m: MdnsDiscovery) -> None:
        """`m.close()` chạy như task nền, chờ tối đa `MDNS_CLOSE_ALLOWANCE`; quá hạn thì để nó chạy tiếp.

        Không hủy: zeroconf thấy task bị hủy thì dừng giữa chừng và có thể để lại socket. Phần
        còn lại được `_drain_background` chờ (có giới hạn) như mọi task nền.
        """
        import teleport.app.node as _node

        task = self._spawn(m.close(), f"{_TASK_NAME}.close-mdns")
        _, pending = await asyncio.wait({task}, timeout=_node.MDNS_CLOSE_ALLOWANCE)
        if pending:
            log.warning("đóng mDNS quá %.1f s, để chạy nền", _node.MDNS_CLOSE_ALLOWANCE)

    def _mdns_instances(self) -> list[MdnsDiscovery]:
        """Mọi instance mDNS chưa đóng xong (đang dùng và đang đóng dở)."""
        instances = list(self._mdns_closing)
        if self._mdns is not None and self._mdns not in self._mdns_closing:
            instances.append(self._mdns)
        return instances

    def _all_node_tasks(self) -> list[asyncio.Task]:
        tasks = [t for t in (self._timer_task, self._netwatch_task, self._cleanup_task) if t is not None]
        return [*tasks, *self._attempts.values(), *self._link_tasks, *self._background]

    @staticmethod
    async def _stop_tasks(tasks: Iterable[asyncio.Task | None]) -> None:
        """Hủy các task và chờ chúng kết thúc."""
        running = [t for t in tasks if t is not None and not t.done()]
        for task in running:
            task.cancel()
        if running:
            await asyncio.wait(running)

    def _stop_listener_now(self, listener: Listener) -> None:
        """`close()` hay `start()` bị hủy trước khi kịp đóng cổng: đóng ngay, không chờ.

        Bước đầu của `Listener.close()` (đóng socket nghe, hủy task của mọi kết nối) không
        có `await` nào, nên chạy nó bằng task khởi động ngay (eager) là xong đồng bộ, trước
        khi nhả khóa. Phần còn lại (chờ các kết nối đóng, có giới hạn) chạy nền.
        """
        loop = asyncio.get_running_loop()
        task = asyncio.eager_task_factory(loop, listener.close(), name=f"{_TASK_NAME}.close")
        if not task.done():
            self._background.add(task)  # giữ tham chiếu tới khi xong
            task.add_done_callback(self._background.discard)

    async def _drain_background(self) -> None:
        """Chờ các task nền (đóng kết nối, kết nối ra) tối đa CLOSE_TIMEOUT + 1; còn lại thì hủy."""
        tasks = self._background | self._link_tasks
        if not tasks:
            return
        _, pending = await asyncio.wait(tasks, timeout=net_connection.CLOSE_TIMEOUT + 1)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.wait(pending)

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()

    def _need(self, value: Any) -> Any:
        if value is None:
            raise RuntimeError("node chưa chạy")
        return value

    @property
    def identity(self) -> Identity:
        return self._need(self._identity)

    @property
    def store(self) -> TrustStore:
        return self._need(self._store)

    @property
    def hello(self) -> Hello:
        return self._need(self._hello)

    @property
    def pairing(self) -> PairingService:
        return self._need(self._pairing)

    @property
    def name(self) -> str:
        return self.hello.name

    @property
    def transfers(self) -> TransferManager:
        """Quản lý lượt truyền file (`app.transfers`). Chưa `start()` → RuntimeError.

        Sau `close()` vẫn trả về đối tượng cũ: mọi lời gọi không làm gì, `send` → RuntimeError.
        """
        return self._need(self._transfers)

    @property
    def quick_receive(self) -> QuickReceiveService:
        """Dịch vụ nhận/gửi tạm thời một lần (`app.quick_receive`). Chưa `start()` → RuntimeError."""
        return self._need(self._quick_receive)

    def _dispatch_transfer_event(self, event: TransferUpdate) -> None:
        if self._quick_receive is not None:
            self._quick_receive.on_transfer_event(event)
        if self._on_transfer_event is not None:
            self._on_transfer_event(event)

    def receipt_path(self, transfer_id: str, direction: Direction | str) -> Path | None:
        """Đường dẫn tệp biên lai đã lưu cho một lượt truyền hoàn tất; None nếu chưa có."""
        candidate = app_receipts.receipt_path_for(self._config_dir, transfer_id, Direction(direction))
        return candidate if candidate.is_file() else None

    def export_receipt(self, transfer_id: str, direction: Direction | str, dest: Path) -> Path:
        """Xuất bản sao biên lai của một lượt truyền hoàn tất sang `dest`."""
        src = self.receipt_path(transfer_id, direction)
        if src is None:
            raise FileNotFoundError(f"Không tìm thấy biên lai cho lượt {transfer_id}")
        receipt = app_receipts.load_receipt(src)
        return app_receipts.save_receipt(dest, receipt)

    @property
    def clipboard(self) -> ClipboardSync | None:
        """Đồng bộ clipboard (`app.clipboard`); None khi node không có `clipboard` backend (CLI)
        hay chưa `start()`. Sau `close()` vẫn trả về đối tượng cũ: mọi lời gọi không làm gì."""
        return self._clipboard

    @property
    def port(self) -> int | None:
        """Cổng đang lắng nghe; None trước `start()`."""
        return None if self._listener is None else self._listener.port

    @property
    def accept_pairing(self) -> bool:
        """Có nhận yêu cầu ghép đôi tới không; đổi lúc chạy có hiệu lực với yêu cầu kế tiếp.

        Đây là "chế độ chờ ghép đôi" (mvp F3); node không tự đổi nó khi đổi `visible`. Đang ẩn
        mà `accept_pairing` True thì node vẫn gửi `hello` cho máy lạ (luật `_allows_anonymous`),
        nên giao diện phải giữ `accept_pairing = visible or đang mở "Chờ ghép đôi"`; CLI chỉ đặt
        True trong `teleport listen`. Đặt True khi node không có `on_pairing_prompt` → ValueError.
        """
        return self.pairing.accepting

    @accept_pairing.setter
    def accept_pairing(self, value: bool) -> None:
        self.pairing.accepting = value

    @property
    def discovery_active(self) -> bool:
        """Đang duyệt mDNS."""
        self._need(self._registry)
        return self._mdns is not None and self._discovery_active

    @property
    def discovery_error(self) -> Exception | None:
        """Lỗi mDNS gần nhất (không bật được, hoặc không quảng bá được); None khi tắt hoặc đang ổn."""
        self._need(self._registry)
        return self._discovery_error

    @property
    def settings(self) -> Settings:
        """Ảnh chụp cài đặt hiện tại (bất biến). Chưa `start()` → RuntimeError."""
        settings: Settings = self._need(self._settings)
        return settings

    @property
    def visible(self) -> bool:
        """Máy chưa ghép đôi có thấy máy này không (F10, `settings.visible`). Chưa `start` → RuntimeError."""
        self._need(self._settings)
        return self._visible

    @property
    def stealth(self) -> bool:
        """Có phát tên ẩn danh mDNS không (F10, `settings.stealth`). Chưa `start` → RuntimeError."""
        self._need(self._settings)
        return self._stealth

    @property
    def receive_dir_error(self) -> ReceiveDirUnavailable | None:
        """Thư mục nhận đã lưu (`ReceiveDirChoice.SAVED`) không mở được lúc `start`: node chạy mà
        không nhận file. None khi không có lỗi, hay sau khi `set_receive_dir` thành công."""
        return self._receive_dir_error

    @property
    def guest_session_info(self) -> GuestSessionInfo | None:
        """Thông tin phiên chế độ khách đang hoạt động (nếu có)."""
        return self._guest_manager.session_info if self._guest_manager else None

    @property
    def local_usb_ips(self) -> tuple[str, ...]:
        """Danh sách IPv4 cục bộ đang đi qua cáp USB (RNDIS/NCM/ECM)."""
        return self._usb_ips

    def _ensure_direct_mode(self) -> DirectModeController:
        if self._direct_mode is None:
            self._direct_mode = DirectModeController(
                on_event=self._emit_direct_event,
                on_peer_target=self._on_direct_peer_target,
            )
        return self._direct_mode

    def _emit_direct_event(self, event: DirectModeEvent) -> None:
        cb = self._on_direct_event
        if cb is not None:
            cb(event)

    def _on_direct_peer_target(self, endpoint: Any) -> None:
        """Khi Client nối xong vào Wi-Fi tạm, tự động đẩy địa chỉ đích vào `LinkTracker`."""
        store = self._store
        if store is None:
            return
        dev_prefix = (endpoint.device_id_prefix or "").lower()
        fp_prefix = (endpoint.cert_fingerprint_prefix or "").lower()
        for dev in store.devices():
            if (dev_prefix and dev.device_id.lower().startswith(dev_prefix)) or (
                fp_prefix and dev.fingerprint.lower().startswith(fp_prefix)
            ):
                self.connect_hint(dev.device_id, (endpoint.ipv4,), endpoint.port)
                return

    @property
    def direct_mode(self) -> DirectModeController:
        """Bộ điều phối kết nối trực tiếp không cần router (Wi-Fi Direct / SoftAP)."""
        return self._ensure_direct_mode()

    async def start_direct_host(self) -> Any:
        """Bật điểm phát Wi-Fi tạm và trả về `DirectEndpoint` để hiển thị mã QR bàn giao."""
        identity = self._need(self._identity)
        listener = self._need(self._listener)
        ctrl = self._ensure_direct_mode()
        return await ctrl.start_host(
            port=listener.port,
            device_id_prefix=identity.device_id[:8],
            cert_fingerprint_prefix=identity.fingerprint[:16],
        )

    async def connect_direct_uri(self, uri: str) -> Any:
        """Giải mã URI bàn giao (`teleport-direct://v1?...`) và nối vào Wi-Fi tạm của Host."""
        self._need(self._listener)
        ctrl = self._ensure_direct_mode()
        return await ctrl.connect_via_uri(uri)

    async def stop_direct_mode(self, reason: str = "user_stopped") -> None:
        """Dừng chế độ kết nối trực tiếp hiện tại (tắt SoftAP hoặc ngắt Wi-Fi tạm)."""
        if self._direct_mode is not None:
            await self._direct_mode.stop(reason=reason)

    def direct_mode_qr_svg(self) -> str:
        """Sinh mã QR SVG đơn sắc cho phiên Host trực tiếp đang chạy."""
        return self._ensure_direct_mode().render_qr_svg()

    @property
    def create_subfolder(self) -> bool:
        """Có tự động tạo thư mục con [tên máy] (ngày-tháng) cho mỗi lần nhận file không."""
        if self._transfers is not None:
            return self._transfers.create_subfolder
        assert self._settings is not None
        return self._settings.create_subfolder

    @property
    def watch_portals(self) -> WatchPortalService:
        """Dịch vụ Watch Portal đẩy tự động của node."""
        return self._need(self._watch_portals)

    @property
    def watch_portals_paused(self) -> bool:
        """True nếu dịch vụ cổng đẩy đang tạm dừng trong phiên."""
        return self._watch_portals is not None and self._watch_portals.paused

    @staticmethod
    async def _cleanup_temps(transfers: TransferManager, *, after_previous: bool = False) -> None:
        """Hẹn giờ dọn tạm: lần đầu ngay sau khi mở cổng, rồi mỗi `CLEANUP_INTERVAL` (đọc lúc dùng).

        `after_previous` (`_restart_cleanup`): chờ lần dọn trước thật sự xong rồi mới dọn lần đầu.
        """
        if after_previous:
            await transfers.cleanup_settled()
        while True:
            try:
                await transfers.cleanup_temps()
            except Exception:  # cleanup_temps không ném (trừ CancelledError): phòng thủ
                log.exception("dọn tạm lỗi")
            await asyncio.sleep(app_transfers.CLEANUP_INTERVAL)

    def _spawn(self, coro: Coroutine[Any, Any, None], name: str) -> asyncio.Task:
        task = asyncio.create_task(coro, name=name)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task

    # ---- Gắn từ _settings ----
    device_settings = _settings.device_settings
    _check_running = _settings._check_running
    _save_settings = _settings._save_settings

    def chat_history(self, device_id: str | None = None) -> tuple[ChatMessageEntry, ...]:
        """Lịch sử tin nhắn văn bản trực tiếp (mới nhất trước), lọc tùy chọn theo `device_id`."""
        if device_id is not None:
            device_id = validate_device_id(device_id)
        if self._chat_history is None:
            return ()
        return self._chat_history.entries(device_id)

    def clear_chat_history(self, device_id: str | None = None) -> None:
        """Xóa lịch sử tin nhắn văn bản (một máy hoặc toàn bộ)."""
        if device_id is not None:
            device_id = validate_device_id(device_id)
        if self._chat_history is not None:
            self._chat_history.clear(device_id)

    def delete_chat_message(
        self,
        device_id: str,
        msg_id: str,
        direction: ChatDirection | None = None,
    ) -> bool:
        """Xóa một tin nhắn văn bản khỏi lịch sử cục bộ."""
        device_id = validate_device_id(device_id)
        msg_id = validate_device_id(msg_id)
        if self._chat_history is None:
            return False
        return self._chat_history.remove(device_id, msg_id, direction)

    def delete_transfer_history(
        self,
        device_id: str,
        direction: Direction | str,
        transfer_id: str,
    ) -> bool:
        """Xóa một lượt gửi/nhận ảnh hoặc file đã kết thúc khỏi lịch sử cục bộ."""
        if self._transfers is None:
            return False
        return self._transfers.delete_history_entry(device_id, direction, transfer_id)

    def delete_transfer_history_item(
        self,
        device_id: str,
        direction: Direction | str,
        transfer_id: str,
        *,
        path: str | None = None,
        index: int | None = None,
    ) -> bool:
        """Xóa một ảnh hoặc file cụ thể trong lượt truyền nhiều mục khỏi lịch sử cục bộ."""
        if self._transfers is None:
            return False
        return self._transfers.delete_history_item(device_id, direction, transfer_id, path=path, index=index)

    set_name = _settings.set_name
    set_receive_dir = _settings.set_receive_dir
    start_guest_session = _settings.start_guest_session
    stop_guest_session = _settings.stop_guest_session
    set_ask_before_receive = _settings.set_ask_before_receive
    set_clipboard = _settings.set_clipboard
    set_device_receive_dir = _settings.set_device_receive_dir
    set_device_pinned = _settings.set_device_pinned
    set_device_nickname = _settings.set_device_nickname
    set_visible = _settings.set_visible
    set_stealth = _settings.set_stealth
    set_create_subfolder = _settings.set_create_subfolder
    set_delta_sync = _settings.set_delta_sync
    set_routing_rules = _settings.set_routing_rules
    set_watch_portals = _settings.set_watch_portals
    set_watch_portals_paused = _settings.set_watch_portals_paused
    _allows_anonymous = _settings._allows_anonymous
    set_rate_limit = _settings.set_rate_limit
    set_temp_retention_days = _settings.set_temp_retention_days
    set_ui_preferences = _settings.set_ui_preferences
    _asks_before_receive = _settings._asks_before_receive
    _clipboard_enabled = _settings._clipboard_enabled
    _clipboard_paused = _settings._clipboard_paused
    _before_pair_save = _settings._before_pair_save
    _restart_cleanup = _settings._restart_cleanup
    # ---- Gắn từ _links ----
    connected_devices = _links.connected_devices
    devices = _links.devices
    control_connection = _links.control_connection
    peer_rtt_ms = _links.peer_rtt_ms
    send_chat_text = _links.send_chat_text
    retry_chat_text = _links.retry_chat_text
    _flush_queued_chat = _links._flush_queued_chat
    local_addresses = _links.local_addresses
    connect_hint = _links.connect_hint
    connect_address = _links.connect_address
    _remove_address_waiter = _links._remove_address_waiter
    _settle_address_waiters = _links._settle_address_waiters
    _fail_address_waiters = _links._fail_address_waiters
    retry_connect = _links.retry_connect
    _settle_retry_attempt = _links._settle_retry_attempt
    _settle_retry_waiters = _links._settle_retry_waiters
    _fail_retry_waiters = _links._fail_retry_waiters
    unpair = _links.unpair
    _trusted_ids = _links._trusted_ids
    _now = _links._now
    _trust_changed = _links._trust_changed
    _pairing_finished = _links._pairing_finished
    _new_conn_id = _links._new_conn_id
    _on_connection = _links._on_connection
    _serve_control = _links._serve_control
    _run_control = _links._run_control
    _on_control_message = _links._on_control_message
    _transfer_hold = _links._transfer_hold
    _link_out = _links._link_out
    _note_outgoing = _links._note_outgoing
    _release_outgoing = _links._release_outgoing
    _apply = _links._apply
    _notify = _links._notify
    _refresh_peer = _links._refresh_peer
    _rename_peer = _links._rename_peer
    _drop_pending_name = _links._drop_pending_name
    _apply_pending_name = _links._apply_pending_name
    _forget_peer_names = _links._forget_peer_names
    _cancel_rename_timers = _links._cancel_rename_timers

    async def _send_control_msg(self, device_id: str, msg: Any) -> None:
        """Gửi một bản tin điều khiển tới `device_id` qua kết nối điều khiển đang mở."""
        if self._links is None:
            raise RuntimeError("node chưa chạy")
        conn_id = self._links.connected().get(device_id)
        if conn_id is None:
            raise RuntimeError("thiết bị chưa có kết nối điều khiển")
        conn = self._conns.get(conn_id)
        if conn is None:
            raise RuntimeError("kết nối điều khiển không còn mở")
        await conn.send(msg)

    async def send_via_relay(
        self,
        dst_device_id: str,
        route_id: str,
        data: bytes,
        *,
        via_relay: str | None = None,
    ) -> int:
        """Gửi dữ liệu mã hóa đầu-cuối tới `dst_device_id` qua nút trung gian tin cậy."""
        if not self._running or self._closing or self._relay is None:
            raise RuntimeError("node chưa chạy")
        return await self._relay.send_payload(dst_device_id, route_id, data, via_relay=via_relay)

    def set_allow_relay(self, enabled: bool) -> None:
        """Bật/tắt chế độ chuyển tiếp khung E2E cho các máy tin cậy khác."""
        self._allow_relay = bool(enabled)
        if self._relay is not None:
            self._relay.set_allow_relay(self._allow_relay)

    def relay_reachable_peers(self) -> frozenset[str]:
        """Tập thiết bị có thể với tới gián tiếp qua nút trung gian tin cậy."""
        if self._relay is None:
            return frozenset()
        return self._relay.reachable_indirect_peers()

    def set_sync_pairs(self, pairs: tuple[Any, ...]) -> None:
        """Cập nhật danh sách cặp đồng bộ thư mục 2 chiều (lưu nguyên tử vào `settings.json`)."""
        if not self._running or self._closing or self._settings is None:
            raise RuntimeError("node chưa chạy")
        updated = dataclasses.replace(self._settings, sync_pairs=tuple(pairs))
        self._save_settings(updated)
        if self._folder_sync is not None:
            self._folder_sync.set_rules(updated.sync_pairs)

    async def trigger_sync(self, rule_id: str) -> SyncRoundSummary:
        """Kích hoạt ngay một vòng đồng bộ 2 chiều cho cặp `rule_id`."""
        if not self._running or self._closing or self._folder_sync is None:
            raise RuntimeError("node chưa chạy")
        return await self._folder_sync.sync_rule(rule_id)

    _remember_saved_addresses = _links._remember_saved_addresses
    pin_address = _links.pin_address
    unpin_address = _links.unpin_address
    _learn_address = _links._learn_address
    _save_address = _links._save_address
    _drop_pending_address = _links._drop_pending_address
    _apply_pending_address = _links._apply_pending_address
    _forget_addresses = _links._forget_addresses
    _cancel_address_timers = _links._cancel_address_timers
    _transfer_control_up = _links._transfer_control_up
    _clipboard_link_up = _links._clipboard_link_up
    _emit = _links._emit
    _wake_timer = _links._wake_timer
    _links_timer = _links._links_timer
    # ---- Gắn từ _mdns ----
    rescan_mdns = _mdns.rescan_mdns
    _advertise_args = _mdns._advertise_args
    _start_mdns = _mdns._start_mdns
    _advertise = _mdns._advertise
    _log_mdns_error = _mdns._log_mdns_error
    _mdns_recovered = _mdns._mdns_recovered
    _auto_target = _mdns._auto_target
    _on_discovery_event = _mdns._on_discovery_event
    _offline_view = _mdns._offline_view
    _netwatch = _mdns._netwatch
    _readvertise = _mdns._readvertise
    _apply_visibility = _mdns._apply_visibility
    _restart_mdns = _mdns._restart_mdns
