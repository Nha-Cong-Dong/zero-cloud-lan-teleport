"""Kết nối điều khiển, ghép đôi/hủy ghép đôi, đổi tên peer và địa chỉ đã lưu của `Node`."""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import functools
import inspect
import logging
import ssl
from collections.abc import Callable, Iterable, Sequence
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from teleport.app.devices import DeviceRegistry, DeviceView
from teleport.app.node_offline import (
    _mentions_device,
)
from teleport.app.node_types import (
    _ANY_HOST,
    _CONNECT_RESULTS,
    _TASK_NAME,
    ChatTextReceived,
    ChatTextStatusChanged,
    ConnectFailed,
    DeviceConnected,
    DeviceDisconnected,
    DeviceRenamed,
    NodeEvent,
)
from teleport.app.pairing import PairingFinished, PairingOutcome
from teleport.app.settings import SettingsSaveError
from teleport.core.chat_history import ChatDeliveryStatus, ChatDirection, ChatMessageEntry
from teleport.core.diagnostics import diagnose_connect_failure
from teleport.core.discovery import rank_peer_addresses
from teleport.core.links import (
    CancelConnect,
    CloseConnection,
    Connect,
    ConnectResult,
    LinkAction,
    LinkDown,
    LinkEvent,
    LinkFailed,
    LinkSwitched,
    LinkTracker,
    LinkUp,
    Notify,
    check_endpoint,
    is_saveable,
)
from teleport.core.messages import (
    MAX_CHAT_TEXT_BYTES,
    ChatText,
    Clipboard,
    ConnectionKind,
    MessageError,
    Ping,
    Pong,
    RelayFrame,
    RelayPeers,
    RelayStatus,
    SyncDeleteReq,
    SyncFileChunk,
    SyncManifestReq,
    SyncManifestRes,
    SyncPullReq,
    validate_device_id,
)
from teleport.net import connection as net_connection
from teleport.net import discovery as net_discovery
from teleport.net.connection import ConnectError, Connection, ConnectionLostError, IdentityMismatch
from teleport.trust.store import TrustedDevice, TrustStoreError

if TYPE_CHECKING:
    from teleport.app.node import Node

log = logging.getLogger("teleport.app.node")


def connected_devices(self: Node) -> frozenset[str]:
    """`device_id` của các thiết bị đang có kết nối điều khiển."""
    return frozenset() if self._links is None else frozenset(self._links.connected())


def devices(self: Node) -> tuple[DeviceView, ...]:
    """Thiết bị đã ghép đôi hoặc đang thấy qua mDNS, sắp theo tên."""
    registry: DeviceRegistry = self._need(self._registry)
    return registry.views()


def control_connection(self: Node, device_id: str) -> Connection | None:
    """Kết nối điều khiển hiện tại tới thiết bị (chẩn đoán, test)."""
    links: LinkTracker = self._need(self._links)
    conn_id = links.connected().get(device_id)
    return None if conn_id is None else self._conns.get(conn_id)


def peer_rtt_ms(self: Node, device_id: str) -> float | None:
    """Độ trễ khứ hồi EWMA (ms) của kết nối điều khiển hiện tại tới thiết bị; None nếu chưa đo được."""
    links: LinkTracker = self._need(self._links)
    conn_id = links.connected().get(device_id)
    ch = None if conn_id is None else self._channels.get(conn_id)
    return None if ch is None else ch.rtt_ms


async def send_chat_text(
    self: Node,
    device_id: str,
    text: str,
    *,
    queue_if_offline: bool = False,
    msg_id: str | None = None,
) -> str | None:
    """Gửi một tin nhắn văn bản trực tiếp tới thiết bị đã ghép đôi.

    - Khi đang kết nối: gửi qua kênh điều khiển, lưu trạng thái `SENT` vào `chat_history.json`
      và trả `msg_id`.
    - Khi chưa kết nối (hoặc rớt mạng giữa chừng):
      - `queue_if_offline=False` (mặc định): trả `None` như trước.
      - `queue_if_offline=True`: lưu trạng thái `QUEUED` vào `chat_history.json`, tự gửi lại
        khi kết nối (`LinkUp`) và trả `msg_id`.
    Chuỗi rỗng hoặc vượt `MAX_CHAT_TEXT_BYTES` → `ValueError`.
    """
    if not isinstance(text, str) or not text:
        raise ValueError("tin nhắn phải là chuỗi không rỗng")
    if len(text.encode("utf-8")) > MAX_CHAT_TEXT_BYTES:
        raise ValueError(f"tin nhắn vượt quá giới hạn {MAX_CHAT_TEXT_BYTES} byte UTF-8")
    validate_device_id(device_id)
    mid = msg_id or uuid4().hex
    now = datetime.datetime.now(datetime.UTC)
    conn = self.control_connection(device_id)
    if conn is None:
        if not queue_if_offline:
            return None
        if self._chat_history is not None:
            self._chat_history.record(
                ChatMessageEntry(
                    msg_id=mid,
                    device_id=device_id,
                    direction=ChatDirection.SEND,
                    text=text,
                    created_at=now,
                    status=ChatDeliveryStatus.QUEUED,
                )
            )
        return mid
    msg = ChatText(msg_id=mid, text=text)
    try:
        await conn.send(msg)
    except ConnectionLostError:
        if not queue_if_offline:
            return None
        if self._chat_history is not None:
            self._chat_history.record(
                ChatMessageEntry(
                    msg_id=mid,
                    device_id=device_id,
                    direction=ChatDirection.SEND,
                    text=text,
                    created_at=now,
                    status=ChatDeliveryStatus.QUEUED,
                )
            )
        return mid
    if self._chat_history is not None:
        self._chat_history.record(
            ChatMessageEntry(
                msg_id=mid,
                device_id=device_id,
                direction=ChatDirection.SEND,
                text=text,
                created_at=now,
                status=ChatDeliveryStatus.SENT,
            )
        )
    return msg.msg_id


async def retry_chat_text(self: Node, device_id: str, msg_id: str) -> bool:
    """Thử gửi lại một tin nhắn `QUEUED`/`FAILED` trong lịch sử chat."""
    if self._chat_history is None:
        return False
    target = next(
        (
            e
            for e in self._chat_history.entries(device_id)
            if e.direction is ChatDirection.SEND and e.msg_id == msg_id
        ),
        None,
    )
    if target is None:
        return False
    conn = self.control_connection(device_id)
    if conn is None:
        self._chat_history.mark_status(device_id, msg_id, ChatDirection.SEND, ChatDeliveryStatus.QUEUED)
        self._emit(
            ChatTextStatusChanged(
                device_id=device_id,
                msg_id=msg_id,
                status=ChatDeliveryStatus.QUEUED.value,
            )
        )
        return False
    try:
        await conn.send(ChatText(msg_id=target.msg_id, text=target.text))
    except ConnectionLostError:
        self._chat_history.mark_status(device_id, msg_id, ChatDirection.SEND, ChatDeliveryStatus.FAILED)
        self._emit(
            ChatTextStatusChanged(
                device_id=device_id,
                msg_id=msg_id,
                status=ChatDeliveryStatus.FAILED.value,
            )
        )
        return False
    self._chat_history.mark_status(device_id, msg_id, ChatDirection.SEND, ChatDeliveryStatus.SENT)
    self._emit(
        ChatTextStatusChanged(
            device_id=device_id,
            msg_id=msg_id,
            status=ChatDeliveryStatus.SENT.value,
        )
    )
    return True


async def _flush_queued_chat(self: Node, device_id: str) -> None:
    """Gửi lần lượt các tin nhắn ngoại tuyến đang chờ cho `device_id` khi kết nối trở lại."""
    if self._chat_history is None or self._closing:
        return
    queued = self._chat_history.queued_for(device_id)
    if not queued:
        return
    for entry in queued:
        if self._closing:
            return
        conn = self.control_connection(device_id)
        if conn is None:
            return
        try:
            await conn.send(ChatText(msg_id=entry.msg_id, text=entry.text))
        except ConnectionLostError:
            return
        self._chat_history.mark_status(device_id, entry.msg_id, ChatDirection.SEND, ChatDeliveryStatus.SENT)
        self._emit(
            ChatTextStatusChanged(
                device_id=device_id,
                msg_id=entry.msg_id,
                status=ChatDeliveryStatus.SENT.value,
            )
        )


async def local_addresses(self: Node) -> tuple[str, ...]:
    """Địa chỉ IPv4 của máy này để người dùng nhập ở máy kia; lỗi → `()`."""
    if self._host != _ANY_HOST:
        return (self._host,)
    try:
        return tuple(await asyncio.to_thread(net_discovery.local_ipv4_addresses))
    except Exception as e:
        log.warning("không đọc được địa chỉ IPv4 của máy này (%s)", type(e).__name__)
        return ()


def connect_hint(self: Node, device_id: str, addresses: Sequence[str], port: int) -> None:
    """Nối tới thiết bị tin cậy tại `addresses:port` (người dùng đưa, không cần mDNS).

    Tracker nhớ địa chỉ này (`LinkTracker.hint`): gỡ chặn, thử ngay nếu chưa có kết nối
    (đang thử thì thử lại tới địa chỉ này khi lần đó thất bại). Lần thử đó không kết nối
    được thì phát `ConnectFailed(UNREACHABLE, from_hint=True)` ngay, một lần cho mỗi lần
    gọi, kể cả khi đang có lịch nối lại (không chờ đủ số lần thất bại). Còn lượt truyền dở
    với thiết bị thì nối lại theo lịch (`hold`). Không có mDNS tươi và không còn lượt dở thì
    không nối lại theo lịch tới địa chỉ này: chỉ thử khi người dùng thao tác (`connect_hint`
    lần nữa), khi có lượt truyền mới, hoặc khi mạng đổi; riêng “mạng đổi” chỉ được theo dõi
    khi `auto_connect=True` và node quảng bá mDNS (`core.links`). Lần thử đó thất bại (không
    tới được, hay là máy khác) mà thiết bị có địa chỉ đã lưu khác thì tracker quên địa chỉ
    này và nối lại tới địa chỉ đã lưu; kết nối được thì địa chỉ này thành địa chỉ đã lưu
    (`_learn_address`). Chạy được cả khi `auto_connect=False`. Node chưa chạy hoặc đang đóng
    → RuntimeError; thiết bị không tin cậy → KeyError; máy này, `device_id`, địa chỉ hay cổng
    sai → ValueError (`device_id` sai → MessageError, lớp con của ValueError).
    """
    if not self._running or self._closing or self._links is None or self._store is None:
        raise RuntimeError("node chưa chạy")
    assert self._identity is not None
    validate_device_id(device_id)
    if device_id == self._identity.device_id:
        raise ValueError("không thể kết nối tới chính máy này")
    if self._store.get(device_id) is None:
        raise KeyError(device_id)
    self._apply(self._links.hint(device_id, addresses, port, self._now()))


async def connect_address(self: Node, device_id: str, ip: str, port: int | None = None) -> ConnectResult:
    """“Kết nối bằng IP…” cho một máy đã ghép đôi: thử `ip:port` và trả kết quả.

    `port=None`: cổng trong địa chỉ đã lưu của thiết bị, không có thì cổng mDNS đang thấy,
    cuối cùng `DEFAULT_PORT` (đọc lúc gọi). Lỗi tham số như `connect_hint`: node chưa chạy
    hay đang đóng → RuntimeError; không tin cậy → KeyError; máy này, địa chỉ, cổng sai
    (`core.links.check_endpoint`) → ValueError; `device_id` sai → MessageError.

    Đã có kết nối điều khiển → `OK` ngay, không mở kết nối, không đổi `hint`. Chưa có thì gọi
    `connect_hint(device_id, [ip], port)` rồi chờ tối đa `2 * OPENING_TIMEOUT + 1` giây (đọc
    lúc gọi): kết nối được (có thể qua đường khác, ví dụ máy kia gọi tới) → `OK`; lần thử tới
    đúng địa chỉ này thất bại → kết quả của nó (`IDENTITY_MISMATCH` khi địa chỉ là của máy
    khác: không lưu gì); hết giờ → `UNREACHABLE`. Trong lúc chờ: thiết bị thôi tin cậy →
    KeyError; `close()` → RuntimeError. Bị hủy thì chỉ thôi chờ, lần thử vẫn chạy. Kết nối
    được thì địa chỉ được lưu như mọi kết nối ra (`_learn_address`; không lưu địa chỉ
    Internet công khai).
    """
    import teleport.app.node as _node

    if not self._running or self._closing or self._links is None or self._store is None:
        raise RuntimeError("node chưa chạy")
    assert self._identity is not None and self._registry is not None
    validate_device_id(device_id)
    if device_id == self._identity.device_id:
        raise ValueError("không thể kết nối tới chính máy này")
    device = self._store.get(device_id)
    if device is None:
        raise KeyError(device_id)
    if port is None:
        view = self._registry.get(device_id)
        if device.last_address is not None:
            port = device.last_address[1]
        elif view is not None and view.port is not None:
            port = view.port
        else:
            port = _node.DEFAULT_PORT
    ip, port = check_endpoint(ip, port)
    if device_id in self._links.connected():
        return ConnectResult.OK
    future: asyncio.Future[ConnectResult] = asyncio.get_running_loop().create_future()
    waiter = (ip, port, future)
    # Đăng ký trước khi gọi `connect_hint`: kết quả chỉ tới qua `_notify`, sau lời gọi này.
    self._address_waiters.setdefault(device_id, []).append(waiter)
    try:
        self.connect_hint(device_id, [ip], port)
        try:
            async with asyncio.timeout(2 * net_connection.OPENING_TIMEOUT + 1):
                return await future
        except TimeoutError:
            return ConnectResult.UNREACHABLE
    finally:
        self._remove_address_waiter(device_id, waiter)


def _remove_address_waiter(
    self: Node, device_id: str, waiter: tuple[str, int, asyncio.Future[ConnectResult]]
) -> None:
    waiters = self._address_waiters.get(device_id)
    if waiters is None:
        return
    with contextlib.suppress(ValueError):
        waiters.remove(waiter)
    if not waiters:
        del self._address_waiters[device_id]


def _settle_address_waiters(self: Node, event: LinkEvent) -> None:
    """Hoàn tất các `connect_address` đang chờ theo một sự kiện của tracker (đồng bộ).

    `LinkUp` / `LinkSwitched` → `OK` cho mọi lời gọi của thiết bị; `LinkFailed` của lần thử do
    `hint` → kết quả của nó cho lời gọi có `ip` nằm trong đích của lần thử đó và cùng cổng.
    """
    waiters = self._address_waiters.get(event.device_id)
    if not waiters:
        return
    for ip, port, future in list(waiters):
        if future.done():
            continue
        if isinstance(event, LinkUp | LinkSwitched):
            future.set_result(ConnectResult.OK)
        elif (
            isinstance(event, LinkFailed) and event.from_hint and ip in event.addresses and port == event.port
        ):
            future.set_result(event.result)


def _fail_address_waiters(self: Node, device_ids: Iterable[str] | None = None) -> None:
    """`connect_address` đang chờ: thiết bị thôi tin cậy → KeyError; node đóng (`None`) → RuntimeError."""
    ids = list(self._address_waiters) if device_ids is None else list(device_ids)
    for device_id in ids:
        for _, _, future in self._address_waiters.pop(device_id, []):
            if not future.done():
                error = RuntimeError("node đang đóng") if device_ids is None else KeyError(device_id)
                future.set_exception(error)


async def retry_connect(self: Node, device_id: str) -> ConnectResult | None:
    """[Thử lại] của giao diện: như người dùng thao tác (`LinkTracker.retry_now`: gỡ chặn, xóa
    bộ đếm, thử ngay tới đích hiện có: mDNS, địa chỉ người dùng đưa, địa chỉ đã lưu), rồi chờ
    kết quả của chính lần thử đó.

    Đã có kết nối điều khiển → `OK` ngay, không gọi tracker. Sau `retry_now` mà không có lần
    thử nào đang chạy (không có đích) → None ngay. Đang có lần thử sẵn thì chờ lần đó. Có lần
    thử → chờ `connect_finished` của đúng `attempt_id` đó (kể cả `UNREACHABLE` /
    `IDENTITY_MISMATCH` tới địa chỉ đã lưu, vốn không phát `ConnectFailed`); lần thử lỗi mà
    thiết bị đã kết nối qua đường khác, hay có `LinkUp` / `LinkSwitched` → `OK`; quá
    `2 * OPENING_TIMEOUT + 1` giây (đọc lúc gọi) → `UNREACHABLE` (cả khi lần thử bị tracker
    hủy mà không kết nối được). Trong lúc chờ: thiết bị thôi tin cậy → KeyError; `close()` →
    RuntimeError; bị hủy → chỉ thôi chờ, lần thử vẫn chạy. Lỗi tham số như `connect_hint`
    (node chưa chạy/đang đóng → RuntimeError; không tin cậy → KeyError; máy này → ValueError;
    `device_id` sai → MessageError). Không đổi `hint`, không lưu gì thêm ngoài đường
    `_learn_address` sẵn có.
    """
    # Từ đây tới lúc đăng ký waiter là một khối đồng bộ: kết quả chỉ tới qua `_link_out`.
    if not self._running or self._closing or self._links is None or self._store is None:
        raise RuntimeError("node chưa chạy")
    assert self._identity is not None
    validate_device_id(device_id)
    if device_id == self._identity.device_id:
        raise ValueError("không thể kết nối tới chính máy này")
    if self._store.get(device_id) is None:
        raise KeyError(device_id)
    if device_id in self._links.connected():
        return ConnectResult.OK
    self._apply(self._links.retry_now(device_id, self._now()))
    attempt_id = self._links.attempting().get(device_id)
    if attempt_id is None:
        return None
    future: asyncio.Future[ConnectResult] = asyncio.get_running_loop().create_future()
    waiter = (attempt_id, future)
    self._retry_waiters.setdefault(device_id, []).append(waiter)
    try:
        try:
            async with asyncio.timeout(2 * net_connection.OPENING_TIMEOUT + 1):
                return await future
        except TimeoutError:
            return ConnectResult.UNREACHABLE
    finally:
        waiters = self._retry_waiters.get(device_id)
        if waiters is not None:
            with contextlib.suppress(ValueError):
                waiters.remove(waiter)
            if not waiters:
                del self._retry_waiters[device_id]


def _settle_retry_attempt(self: Node, device_id: str, attempt_id: int, result: ConnectResult) -> None:
    """Lần thử `attempt_id` vừa báo tracker (đồng bộ, ngay sau `connect_finished`).

    Thiết bị đang kết nối (lần này, hay đường khác) → `OK`; lỗi → kết quả của lần thử. `OK`
    mà thiết bị không kết nối (lần thử cũ, kết nối bị đóng) thì không hoàn tất: lời gọi chờ
    tiếp tới sự kiện khác hay hết giờ.
    """
    if self._links is not None and device_id in self._links.connected():
        result = ConnectResult.OK
    elif result is ConnectResult.OK:
        return
    self._settle_retry_waiters(device_id, attempt_id, result)


def _settle_retry_waiters(self: Node, device_id: str, attempt_id: int | None, result: ConnectResult) -> None:
    """Hoàn tất `retry_connect` đang chờ của thiết bị: mọi lời gọi (`attempt_id=None`) hay chỉ
    các lời gọi chờ đúng lần thử đó."""
    for waited, future in self._retry_waiters.get(device_id, []):
        if not future.done() and (attempt_id is None or waited == attempt_id):
            future.set_result(result)


def _fail_retry_waiters(self: Node, device_ids: Iterable[str] | None = None) -> None:
    """`retry_connect` đang chờ: thiết bị thôi tin cậy → KeyError; node đóng (`None`) → RuntimeError."""
    ids = list(self._retry_waiters) if device_ids is None else list(device_ids)
    for device_id in ids:
        for _, future in self._retry_waiters.pop(device_id, []):
            if not future.done():
                error = RuntimeError("node đang đóng") if device_ids is None else KeyError(device_id)
                future.set_exception(error)


async def unpair(self: Node, device_id: str, *, clear_history: bool = False) -> TrustedDevice:
    """Hủy ghép đôi: xóa khỏi kho, đổi danh sách tin cậy của cổng, đóng kết nối của máy đó.

    Không có `device_id` → KeyError; không ghi được → TrustStoreError (không đổi gì).
    Khi trả về, máy đó không còn trong `connected_devices()`, lần thử kết nối tới nó
    đã bị hủy, mọi lượt truyền với nó đã bị hủy (kết quả `UNPAIRED`; máy kia không nhận
    `cancel` vì kết nối đã mất, nó kết thúc lượt bằng `EXPIRED`), mục cài đặt theo thiết bị
    của nó và `last_conversation` nếu là nó đã bị xóa khỏi `settings.json` (ghi lỗi thì chỉ
    WARNING: chúng không có hiệu lực và bị bỏ ở lần ghi sau), và kết nối của nó đã bắt đầu
    đóng (chờ tối đa UNPAIR_CLOSE_TIMEOUT). Node chưa chạy → RuntimeError.

    `clear_history`: xóa luôn lịch sử với máy đó (mvp F5), gồm cả các mục `UNPAIRED` vừa
    sinh; mặc định giữ (mục của máy đã hủy ghép đôi còn tới khi xóa toàn bộ lịch sử).
    """
    import teleport.app.node as _node

    if not self._running:
        raise RuntimeError("node chưa chạy")
    # Đồng bộ từ đây tới lúc lấy kết nối ra khỏi bảng và hủy các lượt: không có await xen giữa.
    device = self.store.remove(device_id)
    if self._settings is not None and _mentions_device(self._settings, device.device_id):
        try:
            # `_save_settings` bỏ cả `last_conversation` (máy đó đã ra khỏi kho: `pruned`).
            self._save_settings(self._settings.with_device(device.device_id, None))
        except SettingsSaveError as e:
            log.warning(
                "không xóa được cài đặt theo thiết bị trong settings.json (%s)",
                type(e.__cause__).__name__,
            )
    closes = self._trust_changed()
    if self._watch_portals is not None and self._settings is not None:
        self._watch_portals.set_rules(self._settings.watch_portals)
    if self._folder_sync is not None and self._settings is not None:
        self._folder_sync.set_rules(self._settings.sync_pairs)
    if self._relay is not None:
        self._relay.sync_trusted()
    if self._transfers is not None:
        self._transfers.forget_device(device.device_id)
        if clear_history:  # sau `forget_device`: các mục `UNPAIRED` của nó cũng bị xóa
            self._transfers.clear_history(device.device_id)
    if clear_history and self._chat_history is not None:
        self._chat_history.clear(device.device_id)
    if self._clipboard is not None:
        self._clipboard.forget_device(device.device_id)
    if closes:
        await asyncio.wait(closes, timeout=_node.UNPAIR_CLOSE_TIMEOUT)
    log.info("đã hủy ghép đôi với %s", device.device_id[:8])
    return device


def _trusted_ids(self: Node) -> list[str]:
    assert self._store is not None
    return [d.device_id for d in self._store.devices()]


def _now(self: Node) -> float:
    return asyncio.get_running_loop().time()


def _trust_changed(self: Node) -> list[asyncio.Task]:
    """Kho tin cậy vừa đổi (đồng bộ): cổng, registry, tracker, mDNS dùng danh sách mới.

    Trả các task đóng kết nối của thiết bị thôi tin cậy. Lỗi cập nhật cổng chỉ ghi log:
    máy đã bị xóa vẫn không vào được vì `Listener` gọi lại `is_trusted` (đọc kho
    trong RAM) mỗi khi nhận `control_open`.
    """
    if self._listener is None or self._store is None or self._links is None or self._registry is None:
        return []
    try:
        self._listener.update_trusted(self._store.cert_pems())
    except (ssl.SSLError, ValueError):
        log.exception("không cập nhật được danh sách tin cậy của cổng")
    ids = self._trusted_ids()
    self._registry.set_trusted(self._store.devices())
    self._forget_peer_names()
    self._forget_addresses()
    self._fail_address_waiters([d for d in self._address_waiters if self._store.get(d) is None])
    self._fail_retry_waiters([d for d in self._retry_waiters if self._store.get(d) is None])
    closes = self._apply(self._links.trusted_changed(ids, self._now()))
    if self._mdns is not None:
        try:
            self._mdns.set_priority(ids)
        except Exception:
            log.exception("không cập nhật được danh sách ưu tiên mDNS")
    return closes


def _pairing_finished(self: Node, result: PairingFinished) -> None:
    """Ghép đôi xong: gỡ chặn và thử kết nối ngay (ghép đôi lại), rồi báo người dùng."""
    if (
        result.outcome is PairingOutcome.PAIRED
        and result.peer_device_id is not None
        and self._auto_connect
        and self._links is not None
        and not self._closing
    ):
        try:
            self._apply(self._links.retry_now(result.peer_device_id, self._now()))
        except Exception:
            log.exception("không thử kết nối sau khi ghép đôi")
    self._on_pairing_finished(result)


def _new_conn_id(self: Node) -> int:
    conn_id = self._next_conn_id
    self._next_conn_id += 1
    return conn_id


async def _on_connection(self: Node, conn: Connection) -> None:
    if conn.kind is ConnectionKind.PAIRING:
        await self.pairing.handle_incoming(conn)
    elif conn.kind is ConnectionKind.CONTROL:
        await self._serve_control(conn)
    elif conn.kind is ConnectionKind.DATA:
        # `serve_data` báo engine trước `await` đầu tiên (cùng khối đồng bộ với lần kiểm
        # `is_trusted` của Listener), rồi giữ handler tới khi kết nối dữ liệu xong.
        if self._transfers is None:
            conn.abort()
        else:
            await self._transfers.serve_data(conn)
    elif conn.kind is ConnectionKind.QUICK_CONTROL:
        if self._quick_receive is None:
            conn.abort()
        else:
            await self._quick_receive.handle_incoming_control(conn)
    elif conn.kind is ConnectionKind.QUICK_DATA:
        if self._quick_receive is None:
            conn.abort()
        else:
            await self._quick_receive.handle_incoming_data(conn)


async def _serve_control(self: Node, conn: Connection) -> None:
    """Kết nối điều khiển vào: đăng ký với tracker (chống trùng), rồi chạy tới khi kết thúc."""
    # Đăng ký trước mọi await (unpair dựa vào điều này).
    if self._closing or self._links is None:
        return  # Listener sẽ đóng kết nối
    assert conn.peer.cert is not None
    device_id = conn.peer.cert.device_id
    conn_id = self._new_conn_id()
    self._conns[conn_id] = conn
    self._apply(self._links.incoming_control(device_id, conn_id, self._now()))
    if conn_id not in self._conns:
        return  # vừa bị luật chống trùng đóng; Listener đóng kết nối (idempotent)
    await self._run_control(device_id, conn_id, conn)


async def _run_control(self: Node, device_id: str, conn_id: int, conn: Connection) -> None:
    """Chạy `ControlChannel` tới khi kết nối kết thúc rồi báo tracker."""
    import teleport.app.node as _node

    channel = _node.ControlChannel(conn)
    if hasattr(channel, "set_active_mode"):
        channel.set_active_mode(
            lambda: self._transfers is not None and self._transfers.has_active_for(device_id)
        )
    self._channels[conn_id] = channel
    try:
        on_message = functools.partial(self._on_control_message, device_id, conn_id)
        reason = await channel.run(on_message)
        log.debug("kết nối điều khiển %d với %s kết thúc: %s", conn_id, device_id[:8], reason.value)
    finally:
        self._channels.pop(conn_id, None)
        self._conns.pop(conn_id, None)
        # Báo cả khi đang đóng, để `connected_devices()` rỗng sau `close()`; lúc đó
        # `_emit` không phát sự kiện và `_apply` không mở kết nối mới.
        if self._links is not None:
            self._apply(self._links.connection_lost(device_id, conn_id, self._now()))


def _on_control_message(self: Node, device_id: str, conn_id: int, msg: object) -> None:
    """Message trên kết nối điều khiển (đồng bộ): `ping`/`pong` bỏ qua, `clipboard` →
    `ClipboardSync` (không có thì bỏ qua), còn lại → `TransferManager`."""
    if isinstance(msg, Ping | Pong):
        return
    if isinstance(msg, Clipboard):
        if self._clipboard is not None:
            try:
                self._clipboard.on_message(device_id, conn_id, msg)
            except Exception:
                log.exception("lỗi khi xử lý clipboard từ %s", device_id[:8])
        return
    if isinstance(msg, ChatText):
        if self._links is not None and self._links.connected().get(device_id) == conn_id:
            should_emit = True
            if self._chat_history is not None:
                should_emit = self._chat_history.record(
                    ChatMessageEntry(
                        msg_id=msg.msg_id,
                        device_id=device_id,
                        direction=ChatDirection.RECEIVE,
                        text=msg.text,
                        created_at=datetime.datetime.now(datetime.UTC),
                        status=ChatDeliveryStatus.RECEIVED,
                    )
                )
            if should_emit:
                self._emit(ChatTextReceived(device_id=device_id, msg_id=msg.msg_id, text=msg.text))
        return
    if isinstance(msg, RelayPeers | RelayFrame | RelayStatus):
        if self._relay is not None:
            try:
                self._relay.on_message(device_id, msg)
            except Exception:
                log.exception("lỗi khi xử lý relay từ %s", device_id[:8])
        return
    if isinstance(msg, SyncManifestReq | SyncManifestRes | SyncPullReq | SyncDeleteReq | SyncFileChunk):
        if self._folder_sync is not None:
            try:
                self._folder_sync.on_message(device_id, msg)
            except Exception:
                log.exception("lỗi khi xử lý đồng bộ thư mục từ %s", device_id[:8])
        return
    if self._transfers is None:
        return
    try:
        self._transfers.on_message(device_id, conn_id, msg)
    except Exception:
        log.exception("lỗi khi xử lý message điều khiển từ %s", device_id[:8])


def _transfer_hold(self: Node, device_id: str, held: bool) -> None:
    """`TransferManager`: thiết bị có/hết lượt truyền dở → giữ/thả địa chỉ ở tracker và đổi nhịp keepalive."""
    if self._links is not None:
        conn_id = self._links.connected().get(device_id)
        ch = None if conn_id is None else self._channels.get(conn_id)
        if ch is not None and hasattr(ch, "notify_activity_changed"):
            ch.notify_activity_changed()
        # `hold` chỉ trả `Connect` (không `Notify`), nên không sinh lời gọi lồng vào
        # TransferManager.
        self._apply(self._links.hold(device_id, held, self._now()))


_WIRED_HEAD_START = 0.25  # giây ưu tiên cáp USB / dây LAN xuất phát trước Wi-Fi


def _open_control_supports_head_start(fn: Callable[..., Any]) -> bool:
    """Kiểm tra hàm `open_control` có nhận tham số keyword `head_start` không (tương thích mock)."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    return "head_start" in sig.parameters or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )


async def _link_out(self: Node, action: Connect) -> None:
    """Một lần thử của tracker: mở kết nối điều khiển, báo kết quả, rồi chạy kết nối đó."""
    import teleport.app.node as _node

    assert self._store is not None and self._identity is not None and self._hello is not None
    device_id, attempt_id = action.device_id, action.attempt_id
    conn: Connection | None = None
    result = ConnectResult.UNREACHABLE
    probe_info: tuple[str, int, str | None] | None = None
    device = self._store.get(device_id)
    if device is None:
        log.error("thử kết nối tới %s nhưng thiết bị không có trong kho tin cậy", device_id[:8])
    else:
        try:
            # Gọi trực tiếp (không bọc task): không có khe hở giữa lúc trả về và lúc đăng ký.
            ranked_addrs, prioritized = rank_peer_addresses(action.addresses, self._wired_ips, self._usb_ips)
            if (
                prioritized
                and len(ranked_addrs) > 1
                and _open_control_supports_head_start(_node.open_control)
            ):
                conn = await _node.open_control(
                    list(ranked_addrs),
                    action.port,
                    self._identity,
                    self._hello,
                    device.cert_pem,
                    head_start=_WIRED_HEAD_START,
                )
            else:
                conn = await _node.open_control(
                    list(ranked_addrs), action.port, self._identity, self._hello, device.cert_pem
                )
        except ConnectError as e:
            for cls, value in _CONNECT_RESULTS:
                if isinstance(e, cls):
                    result = value
                    break
            log.debug("kết nối điều khiển tới %s thất bại: %s", device_id[:8], result.value)
            if isinstance(e, IdentityMismatch) and e.address is not None:
                actual_fp = e.actual_fingerprint
                if action.from_hint and actual_fp is None:
                    probed = await _node.probe_server_cert(e.address, action.port)
                    if probed is not None:
                        actual_fp = probed.fingerprint
                probe_info = (e.address, action.port, actual_fp)
        except Exception:
            log.exception("lỗi khi mở kết nối điều khiển tới %s", device_id[:8])
    if conn is None:
        self._attempts.pop(attempt_id, None)
        if not self._closing and self._links is not None:
            if probe_info is not None:
                self._mismatch_probes[attempt_id] = probe_info
            self._finishing_attempt_id = attempt_id
            try:
                self._apply(self._links.connect_finished(device_id, attempt_id, result, None, self._now()))
            finally:
                self._finishing_attempt_id = None
                self._mismatch_probes.pop(attempt_id, None)
            self._settle_retry_attempt(device_id, attempt_id, result)
        return
    # Thành công: không await cho tới khi đăng ký xong. Chứng chỉ server đã được kiểm
    # trong bắt tay, nên IP đó được ưu tiên ở cổng của máy này (protocol §2.3).
    priority = self._note_outgoing(conn)
    try:
        self._attempts.pop(attempt_id, None)
        if self._closing or self._links is None:
            return
        # Trước `connect_finished`: `DeviceConnected` (phát trong đó) đã thấy địa chỉ mới.
        self._learn_address(device_id, conn)
        conn_id = self._new_conn_id()
        self._conns[conn_id] = conn
        self._apply(
            self._links.connect_finished(device_id, attempt_id, ConnectResult.OK, conn_id, self._now())
        )
        self._settle_retry_attempt(device_id, attempt_id, ConnectResult.OK)
        if conn_id not in self._conns:
            return  # lần thử cũ, hoặc luật chống trùng giữ kết nối khác
        log.debug("đã mở kết nối điều khiển %d tới %s", conn_id, device_id[:8])
        await self._run_control(device_id, conn_id, conn)
    finally:
        self._release_outgoing(priority)
        if not conn.closed:
            await conn.close()


def _note_outgoing(self: Node, conn: Connection) -> int:
    """Báo cổng có kết nối điều khiển ra tới `conn.peer.address`; trả handle (0: không cấp)."""
    if self._listener is None:
        return 0
    try:
        fingerprint = conn.peer.fingerprint
        if fingerprint is None:  # không xảy ra: phía client luôn có chứng chỉ server
            return 0
        return self._listener.note_outgoing_control(conn.peer.address, fingerprint)
    except Exception:
        log.exception("không ghi nhận được kết nối ra cho giới hạn kết nối vào")
        return 0


def _release_outgoing(self: Node, handle: int) -> None:
    if self._listener is None or not handle:
        return
    try:
        self._listener.release_outgoing_control(handle)
    except Exception:
        log.exception("không trả được ưu tiên của kết nối ra")


def _apply(self: Node, actions: list[LinkAction]) -> list[asyncio.Task]:
    """Thực hiện hành động của tracker (đồng bộ); trả các task đóng kết nối vừa tạo."""
    closes: list[asyncio.Task] = []
    for action in actions:
        if isinstance(action, Connect):
            if self._closing:
                continue
            task = asyncio.create_task(
                self._link_out(action), name=f"{_TASK_NAME}.link-out {action.device_id[:8]}"
            )
            self._attempts[action.attempt_id] = task
            self._link_tasks.add(task)
            task.add_done_callback(self._link_tasks.discard)
        elif isinstance(action, CancelConnect):
            attempt = self._attempts.pop(action.attempt_id, None)
            if attempt is not None:
                attempt.cancel()
        elif isinstance(action, CloseConnection):
            conn = self._conns.pop(action.conn_id, None)
            if conn is not None:
                closes.append(self._spawn(conn.close(), f"{_TASK_NAME}.close {action.device_id[:8]}"))
        elif isinstance(action, Notify):
            self._notify(action.event)
    self._wake_timer()
    return closes


def _notify(self: Node, event: LinkEvent) -> None:
    # `connect_address` đang chờ: trước và độc lập với registry / `_emit`.
    try:
        self._settle_address_waiters(event)
    except Exception:
        log.exception("không hoàn tất được lời gọi connect_address của %s", event.device_id[:8])
    if isinstance(event, LinkUp | LinkSwitched):
        self._settle_retry_waiters(event.device_id, None, ConnectResult.OK)
    assert self._registry is not None
    registry = self._registry
    if isinstance(event, LinkSwitched):
        # Thiết bị vẫn kết nối: không phát NodeEvent, chỉ ghi DEBUG; kênh điều khiển của
        # truyền file chuyển sang kết nối mới (engine đồng bộ lại, protocol §6.3).
        log.debug(
            "đổi kết nối điều khiển với %s: %d → %d",
            event.device_id[:8],
            event.old_conn_id,
            event.conn_id,
        )
        self._refresh_peer(event.device_id, self._conns.get(event.conn_id))
        self._transfer_control_up(event.device_id, event.conn_id, event.outgoing)
        self._clipboard_link_up(event.device_id, event.conn_id)
    elif isinstance(event, LinkUp):
        # Trước `_transfer_control_up` và `DeviceConnected`: offer và view mang tên, `os` mới.
        self._refresh_peer(event.device_id, self._conns.get(event.conn_id))
        self._transfer_control_up(event.device_id, event.conn_id, event.outgoing)
        self._clipboard_link_up(event.device_id, event.conn_id)
        if self._watch_portals is not None:
            self._watch_portals.on_peer_connected(event.device_id)
        if self._relay is not None:
            self._relay.on_peer_connected(event.device_id)
        if self._folder_sync is not None:
            self._folder_sync.on_peer_connected(event.device_id)
        if self._chat_history is not None and self._chat_history.queued_for(event.device_id):
            self._spawn(self._flush_queued_chat(event.device_id), f"{_TASK_NAME}.chat-flush")
        registry.set_connected(event.device_id, True)
        log.info("đã kết nối với %s", event.device_id[:8])
        view = registry.get(event.device_id)
        if view is not None:
            self._emit(DeviceConnected(view, event.outgoing))
    elif isinstance(event, LinkDown):
        if self._transfers is not None:
            self._transfers.control_lost(event.device_id, event.conn_id)
        if self._clipboard is not None:
            try:
                self._clipboard.link_down(event.device_id, event.conn_id)
            except Exception:
                log.exception("lỗi khi báo mất kết nối cho đồng bộ clipboard")
        if self._relay is not None:
            self._relay.on_peer_disconnected(event.device_id)
        if self._folder_sync is not None:
            self._folder_sync.on_peer_disconnected(event.device_id)
        registry.set_connected(event.device_id, False)
        log.info("mất kết nối với %s", event.device_id[:8])
        view = registry.get(event.device_id)
        if view is not None:
            self._emit(DeviceDisconnected(view))
    else:
        # INFO: giao diện / CLI báo người dùng qua ConnectFailed, không lặp lại trên stderr.
        log.info("không kết nối được tới %s: %s", event.device_id[:8], event.result.value)
        probe = (
            self._mismatch_probes.pop(self._finishing_attempt_id, None)
            if self._finishing_attempt_id is not None
            else None
        )
        address: str | None = None
        port: int | None = event.port
        actual_device_id: str | None = None
        actual_name: str | None = None
        if probe is not None:
            probe_addr, probe_port, actual_fp = probe
            address = probe_addr
            port = probe_port
            if actual_fp is not None and self._store is not None:
                actual = self._store.by_fingerprint(actual_fp)
                if actual is not None and actual.device_id != event.device_id:
                    actual_device_id = actual.device_id
                    actual_name = actual.name
        elif event.addresses:
            address = event.addresses[0]
        view = registry.get(event.device_id)
        if view is not None:
            diagnosis = diagnose_connect_failure(
                seen_via_mdns=view.online,
                result=event.result,
                local_addresses=self._local_ips,
                peer_addresses=event.addresses,
                local_usb_ips=self._usb_ips,
                local_wired_ips=self._wired_ips,
            )
            self._emit(
                ConnectFailed(
                    view,
                    event.result,
                    event.from_hint,
                    address=address,
                    port=port,
                    actual_device_id=actual_device_id,
                    actual_name=actual_name,
                    diagnosis=diagnosis,
                )
            )


def _refresh_peer(self: Node, device_id: str, conn: Connection | None) -> None:
    """Kết nối điều khiển hiện tại của máy đã ghép đôi vừa có hay vừa đổi (đồng bộ): nhớ
    `hello.os`, và ghi `hello.name` vào `trusted.json` nếu máy đó đã đổi tên.

    Chỉ áp khi node không đang đóng, thiết bị còn trong kho và fingerprint của `conn` khớp
    chứng chỉ đã lưu: kết nối điều khiển đã xác thực hai chiều, nên chỉ chính máy đó đổi được
    tên của nó. Không có `await` từ lúc kiểm tới lúc ghi. Đổi tên không đổi tin cậy: không gọi
    `_trust_changed` (cổng, tracker, mDNS giữ nguyên).

    Giá trị trả về của `set_peer_hello` bị bỏ qua: ở `LinkSwitched`, `os` đổi mà tên không đổi
    thì không có sự kiện nào (view mới thấy ở lần đọc sau). Chấp nhận được: `os` chỉ để hiển
    thị, và một máy đổi hệ điều hành mà vẫn giữ danh tính là chuyện hiếm.
    """
    if conn is None or self._closing or self._store is None or self._registry is None:
        return
    device = self._store.get(device_id)
    if device is None or conn.peer.fingerprint != device.fingerprint:
        return
    hello = conn.peer.hello
    try:
        self._registry.set_peer_hello(device_id, os=hello.os)
        self._rename_peer(device, hello.name)
    except Exception:  # không để lỗi ở đây cắt ngang `_apply` của tracker
        log.exception("không cập nhật được thông tin của %s", device_id[:8])


def _rename_peer(self: Node, device: TrustedDevice, name: str) -> None:
    """Ghi tên mới (đã xác thực) của `device`, tối đa một lần mỗi PEER_RENAME_MIN_INTERVAL.

    Bị trần chặn thì nhớ tên đó và hẹn áp khi hết trần (`_apply_pending_name`). Lỗi ghi chỉ
    WARNING: kết nối vẫn chạy, lần thử vẫn tính vào trần (máy nối lại liên tục không biến loop
    thành vòng ghi đĩa).
    """
    import teleport.app.node as _node

    assert self._store is not None and self._registry is not None
    device_id = device.device_id
    if name == device.name:
        self._drop_pending_name(device_id)
        return
    now = self._now()
    interval = _node.PEER_RENAME_MIN_INTERVAL
    last = self._renamed_at.get(device_id)
    if last is not None and now - last < interval:
        self._pending_names[device_id] = name
        if device_id not in self._rename_timers:
            self._rename_timers[device_id] = asyncio.get_running_loop().call_later(
                last + interval - now, self._apply_pending_name, device_id
            )
        return
    self._drop_pending_name(device_id)
    self._renamed_at[device_id] = now
    try:
        self._store.rename(device_id, name)
    except (MessageError, KeyError, TrustStoreError) as e:
        log.warning("không lưu được tên mới của %s (%s)", device_id[:8], type(e).__name__)
        return
    self._registry.set_trusted(self._store.devices())
    log.info("%s đổi tên, đã cập nhật trusted.json", device_id[:8])
    view = self._registry.get(device_id)
    if view is not None:
        self._emit(DeviceRenamed(view, device.name))


def _drop_pending_name(self: Node, device_id: str) -> None:
    self._pending_names.pop(device_id, None)
    timer = self._rename_timers.pop(device_id, None)
    if timer is not None:
        timer.cancel()


def _apply_pending_name(self: Node, device_id: str) -> None:
    """Hẹn giờ của tên bị trần chặn: áp nếu kết nối điều khiển HIỆN TẠI vẫn đúng chứng chỉ đã lưu."""
    self._rename_timers.pop(device_id, None)
    name = self._pending_names.pop(device_id, None)
    if name is None or self._closing or self._store is None or self._links is None:
        return
    device = self._store.get(device_id)
    conn_id = self._links.connected().get(device_id)
    conn = None if conn_id is None else self._conns.get(conn_id)
    if device is None or conn is None or conn.peer.fingerprint != device.fingerprint:
        return
    try:
        self._rename_peer(device, name)
    except Exception:
        log.exception("không áp được tên mới của %s", device_id[:8])


def _forget_peer_names(self: Node) -> None:
    """Bỏ trạng thái đổi tên của thiết bị không còn tin cậy (gọi sau khi kho đổi)."""
    if self._store is None:
        return
    for device_id in list(self._renamed_at.keys() | self._pending_names.keys()):
        if self._store.get(device_id) is None:
            self._renamed_at.pop(device_id, None)
            self._drop_pending_name(device_id)


def _cancel_rename_timers(self: Node) -> None:
    for timer in self._rename_timers.values():
        timer.cancel()
    self._rename_timers.clear()
    self._pending_names.clear()


def _remember_saved_addresses(self: Node) -> None:
    """Lúc khởi động: đưa địa chỉ ghim (`pinned_addresses`) và địa chỉ đã lưu (`last_address`) vào tracker.

    Bỏ qua địa chỉ Internet công khai (`is_saveable`). Lỗi của một thiết bị chỉ ghi log.
    """
    if self._store is None or self._links is None:
        return
    for device in self._store.devices():
        if not self._auto_target(device.device_id):
            continue
        pinned = [ep for ep in device.pinned_addresses if is_saveable(ep[0])]
        if pinned:
            try:
                self._apply(self._links.set_pinned(device.device_id, pinned, self._now()))
            except Exception:
                log.exception("không nạp được địa chỉ ghim của %s", device.device_id[:8])
        address = device.last_address
        if address is None or not is_saveable(address[0]):
            continue
        try:
            self._apply(self._links.remember(device.device_id, address[0], address[1], self._now()))
        except Exception:
            log.exception("không nạp được địa chỉ đã lưu của %s", device.device_id[:8])


def pin_address(self: Node, device_id: str, ip: str, port: int) -> TrustedDevice:
    """Ghim một địa chỉ cố định `(ip, port)` cho thiết bị tin cậy và thử kết nối ngay."""
    if not self._running or self._closing or self._links is None or self._store is None:
        raise RuntimeError("node chưa chạy")
    assert self._identity is not None
    validate_device_id(device_id)
    if device_id == self._identity.device_id:
        raise ValueError("không thể ghim địa chỉ cho chính máy này")
    updated = self._store.add_pinned_address(device_id, ip, port)
    if self._registry is not None:
        self._registry.set_trusted(self._store.devices())
    pinned = [ep for ep in updated.pinned_addresses if is_saveable(ep[0])]
    if pinned:
        self._apply(self._links.set_pinned(device_id, pinned, self._now()))
    return updated


def unpin_address(self: Node, device_id: str, ip: str, port: int) -> TrustedDevice:
    """Gỡ một địa chỉ ghim `(ip, port)` khỏi thiết bị tin cậy."""
    if not self._running or self._closing or self._store is None:
        raise RuntimeError("node chưa chạy")
    validate_device_id(device_id)
    updated = self._store.remove_pinned_address(device_id, ip, port)
    if self._registry is not None:
        self._registry.set_trusted(self._store.devices())
    if self._links is not None:
        pinned = [ep for ep in updated.pinned_addresses if is_saveable(ep[0])]
        self._apply(self._links.set_pinned(device_id, pinned, self._now()))
    return updated


def _learn_address(self: Node, device_id: str, conn: Connection) -> None:
    """Kết nối điều khiển RA vừa mở xong tới thiết bị tin cậy (đồng bộ, không bao giờ raise).

    Chỉ học khi node không đang đóng, thiết bị còn trong kho và fingerprint của `conn` khớp
    chứng chỉ đã lưu (kiểm ngay trước khi ghi, không có `await` xen giữa), và địa chỉ không
    phải Internet công khai. Địa chỉ là IP thắng cuộc đua mở kết nối và cổng ta đã gọi tới,
    tức cổng nghe thật (kết nối vào chỉ có cổng nguồn tạm nên không học). Thiết bị
    `_auto_target` thì đưa vào tracker (`remember`); mọi node đều ghi `trusted.json`
    (`_save_address`). IP chỉ ở log DEBUG.
    """
    try:
        if self._closing or self._store is None or self._links is None:
            return
        device = self._store.get(device_id)
        if device is None or conn.peer.fingerprint != device.fingerprint:
            return
        ip, port = conn.peer.address, conn.peer.port
        if not is_saveable(ip):
            return
        if self._auto_target(device_id):
            self._apply(self._links.remember(device_id, ip, port, self._now()))
        self._save_address(device, ip, port)
    except Exception:
        log.exception("không ghi nhận được địa chỉ của %s", device_id[:8])


def _save_address(self: Node, device: TrustedDevice, ip: str, port: int) -> None:
    """Ghi địa chỉ mới của `device`, tối đa một lần mỗi ADDRESS_SAVE_MIN_INTERVAL.

    Không đổi thì không ghi. Bị trần chặn thì nhớ địa chỉ (kèm fingerprint) và hẹn áp khi hết
    trần (`_apply_pending_address`). Lỗi ghi chỉ WARNING (không có IP); lần thử vẫn tính vào
    trần. Đổi địa chỉ không phát `NodeEvent`.
    """
    import teleport.app.node as _node

    assert self._store is not None and self._registry is not None
    device_id = device.device_id
    if device.last_address == (ip, port):
        self._drop_pending_address(device_id)
        return
    now = self._now()
    interval = _node.ADDRESS_SAVE_MIN_INTERVAL
    last = self._address_saved_at.get(device_id)
    if last is not None and now - last < interval:
        self._pending_addresses[device_id] = (ip, port, device.fingerprint)
        if device_id not in self._address_timers:
            self._address_timers[device_id] = asyncio.get_running_loop().call_later(
                last + interval - now, self._apply_pending_address, device_id
            )
        return
    self._drop_pending_address(device_id)
    self._address_saved_at[device_id] = now
    try:
        self._store.set_last_address(device_id, ip, port)
    except (ValueError, KeyError, TrustStoreError) as e:
        log.warning("không lưu được địa chỉ của %s (%s)", device_id[:8], type(e).__name__)
        return
    self._registry.set_trusted(self._store.devices())
    log.debug("đã lưu địa chỉ %s:%d của %s", ip, port, device_id[:8])


def _drop_pending_address(self: Node, device_id: str) -> None:
    self._pending_addresses.pop(device_id, None)
    timer = self._address_timers.pop(device_id, None)
    if timer is not None:
        timer.cancel()


def _apply_pending_address(self: Node, device_id: str) -> None:
    """Hẹn giờ của địa chỉ bị trần chặn: áp nếu node chưa đóng và thiết bị còn fingerprint lúc học."""
    self._address_timers.pop(device_id, None)
    pending = self._pending_addresses.pop(device_id, None)
    if pending is None or self._closing or self._store is None or self._registry is None:
        return
    ip, port, fingerprint = pending
    device = self._store.get(device_id)
    if device is None or device.fingerprint != fingerprint:
        return
    try:
        self._save_address(device, ip, port)
    except Exception:
        log.exception("không áp được địa chỉ mới của %s", device_id[:8])


def _forget_addresses(self: Node) -> None:
    """Bỏ trạng thái ghi địa chỉ của thiết bị không còn tin cậy (gọi sau khi kho đổi)."""
    if self._store is None:
        return
    for device_id in list(self._address_saved_at.keys() | self._pending_addresses.keys()):
        if self._store.get(device_id) is None:
            self._address_saved_at.pop(device_id, None)
            self._drop_pending_address(device_id)


def _cancel_address_timers(self: Node) -> None:
    for timer in self._address_timers.values():
        timer.cancel()
    self._address_timers.clear()
    self._pending_addresses.clear()


def _transfer_control_up(self: Node, device_id: str, conn_id: int, outgoing: bool) -> None:
    """Kết nối điều khiển hiện tại của thiết bị vừa có hay vừa đổi → `TransferManager`."""
    if self._transfers is None:
        return
    conn = self._conns.get(conn_id)
    if conn is None:
        log.error("kết nối điều khiển %d với %s không có trong bảng", conn_id, device_id[:8])
        return
    self._transfers.control_up(device_id, conn_id, conn, client=outgoing)


def _clipboard_link_up(self: Node, device_id: str, conn_id: int) -> None:
    """Kết nối điều khiển hiện tại của thiết bị vừa có hay vừa đổi → `ClipboardSync`."""
    conn = self._conns.get(conn_id)
    if self._clipboard is None or conn is None:
        return
    try:
        self._clipboard.link_up(device_id, conn_id, conn)
    except Exception:
        log.exception("lỗi khi báo kết nối cho đồng bộ clipboard")


def _emit(self: Node, event: NodeEvent) -> None:
    if self._closing:
        return  # node đang đóng: không báo từng kết nối mất
    try:
        self._on_event(event)
    except Exception:
        log.exception("on_event raise")


def _wake_timer(self: Node) -> None:
    """Báo bộ hẹn giờ khi tracker có lần thử hẹn sớm hơn lúc nó đang chờ tới."""
    if self._links is None:
        return
    wake = self._links.next_wakeup()
    if wake is not None and (self._timer_deadline is None or wake < self._timer_deadline):
        self._links_wake.set()


async def _links_timer(self: Node) -> None:
    """Gọi `tracker.tick` đúng các lần thử đã hẹn (`next_wakeup`)."""
    assert self._links is not None
    links = self._links
    while True:
        wake = links.next_wakeup()
        self._timer_deadline = wake
        if wake is None:
            await self._links_wake.wait()
        else:
            delay = wake - self._now()
            if delay > 0:
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(delay):
                        await self._links_wake.wait()
        self._links_wake.clear()
        self._apply(links.tick(self._now()))
