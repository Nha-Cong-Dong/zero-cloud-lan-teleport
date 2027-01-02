"""Quảng bá, duyệt mDNS và theo dõi thay đổi mạng của `Node`."""

from __future__ import annotations

import asyncio
import functools
import logging
from typing import TYPE_CHECKING, Any

from teleport.app.devices import DeviceView
from teleport.app.node_types import (
    DeviceOffline,
    DeviceOnline,
    _gone_view,
)
from teleport.core.discovery import (
    DeviceAdded,
    DeviceEvent,
    DeviceRemoved,
    DeviceUpdated,
    DiscoveredDevice,
    NetworkChange,
    NetworkWatch,
    usb_subnet_probe_targets,
)
from teleport.net import discovery as net_discovery
from teleport.net.connection import DEFAULT_PORT
from teleport.net.discovery import DiscoveryError

if TYPE_CHECKING:
    from teleport.app.node import Node
    from teleport.net.discovery import MdnsDiscovery

log = logging.getLogger("teleport.app.node")


def rescan_mdns(self: Node) -> None:
    """Thăm dò lại các máy đang thấy trên mDNS ngay lập tức (khi bấm Quét lại)."""
    if self._closing or self._mdns is None:
        return
    try:
        self._mdns.probe_now()
    except Exception:
        log.debug("không thăm dò lại mDNS được", exc_info=True)


def _advertise_args(self: Node) -> dict[str, Any]:
    assert self._identity is not None and self._hello is not None and self._mdns_opts is not None
    kw: dict[str, Any] = {
        "device_id": self._identity.device_id,
        "name": self._hello.name,
        "os": self._hello.os,
        "port": self.port,
        "addresses": self._mdns_opts.advertise_addresses,
    }
    if self._stealth:
        kw["stealth"] = True
    if self._quick_receive is not None and self._quick_receive.is_active():
        kw["quick_receive"] = True
    return kw


async def _start_mdns(self: Node) -> None:
    """Bật mDNS (best-effort): duyệt, rồi quảng bá nếu `advertise`. Lỗi → `discovery_error`."""
    import teleport.app.node as _node

    opts = self._mdns_opts
    assert opts is not None and self._identity is not None
    m: _node.MdnsDiscovery | None = None
    try:
        m = _node.MdnsDiscovery(
            interfaces=opts.interfaces,
            probe_interval=opts.probe_interval,
            resolve_timeout=opts.resolve_timeout,
            probe_tick=opts.probe_tick,
        )
        self._mdns = m
        await m.start()
        m.set_priority(self._trusted_ids())
        await m.start_browsing(
            self_device_id=self._identity.device_id,
            on_event=functools.partial(self._on_discovery_event, m),
        )
    except Exception as e:
        self._log_mdns_error("không bật được khám phá mDNS", e)
        self._discovery_error = e
        if m is not None:
            await m.close()
        if self._mdns is m:
            self._mdns = None
        self._discovery_active = False
        return
    self._discovery_active = True
    self._discovery_error = None
    if opts.advertise and self._visible:
        await self._advertise(m)
    else:
        self._mdns_recovered()


async def _advertise(self: Node, m: MdnsDiscovery) -> None:
    """Quảng bá (hoặc quảng bá lại) máy này; lỗi → `discovery_error`, vẫn duyệt.

    Đang ẩn thì không làm gì: mọi đường quảng bá đi qua đây (`_start_mdns`, `_readvertise`,
    `_apply_visibility`), và trừ lúc `start` đều giữ `_mdns_lock`.
    """
    if not self._visible:
        return
    try:
        await m.advertise(**self._advertise_args())
    except Exception as e:
        self._log_mdns_error("không quảng bá được qua mDNS", e)
        self._discovery_error = e
        return
    self._discovery_error = None
    self._mdns_recovered()


def _log_mdns_error(self: Node, what: str, error: Exception) -> None:
    """Ghi lỗi mDNS: WARNING lần đầu hoặc khi lỗi đổi; lặp lại (netwatch thử mỗi vài giây) thì DEBUG."""
    key = (what, type(error), str(error))
    if key == self._mdns_error_key:
        log.debug("%s (lặp lại): %s", what, error or type(error).__name__)
        return
    self._mdns_error_key = key
    if isinstance(error, DiscoveryError | OSError):
        log.warning("%s: %s", what, error or type(error).__name__)
    else:
        log.exception("%s", what)


def _mdns_recovered(self: Node) -> None:
    """mDNS chạy lại bình thường sau một lỗi đã ghi: báo một lần, quên lỗi cũ."""
    if self._mdns_error_key is not None:
        self._mdns_error_key = None
        log.info("khám phá mDNS đã hoạt động trở lại")


def _auto_target(self: Node, device_id: str) -> bool:
    """Địa chỉ mDNS và địa chỉ đã lưu của thiết bị có được đưa vào tracker không (`auto_connect`,
    `auto_connect_to`). Địa chỉ đã lưu vẫn được học và ghi cho mọi thiết bị."""
    return self._auto_connect and (self._auto_connect_to is None or device_id in self._auto_connect_to)


def _on_discovery_event(self: Node, source: MdnsDiscovery, event: DeviceEvent) -> None:
    """Sự kiện của `MdnsDiscovery` (đồng bộ): registry, tracker, rồi `on_event`.

    Registry nhận mọi thiết bị; tracker chỉ nhận thiết bị `_auto_target`. Các
    `device_gone` của `_restart_mdns` và `network_changed` vẫn chạy cho mọi thiết bị:
    vô hại, vì tracker không có địa chỉ mDNS của thiết bị bị lọc ở đây.
    """
    if self._closing or source is not self._mdns or self._registry is None or self._links is None:
        return  # instance cũ (sau khi khởi động lại) hoặc node đang đóng
    registry, links = self._registry, self._links
    now = self._now()
    if isinstance(event, DeviceAdded | DeviceUpdated):
        device = event.device
        registry.seen(device)
        if self._auto_target(device.device_id):
            self._apply(links.device_seen(device.device_id, device.addresses, device.port, now))
        if isinstance(event, DeviceAdded):
            view = registry.get(device.device_id)
            if view is not None:
                self._emit(DeviceOnline(view))
    elif isinstance(event, DeviceRemoved):
        device = event.device
        before = registry.get(device.device_id)
        registry.gone(device.device_id)
        if self._auto_target(device.device_id):
            self._apply(links.device_gone(device.device_id, now))
        self._emit(DeviceOffline(self._offline_view(device, before)))


def _offline_view(self: Node, device: DiscoveredDevice, before: DeviceView | None) -> DeviceView:
    """View cuối của một thiết bị vừa rời mạng (online=False, không địa chỉ, cổng).

    Máy đã ghép đôi vẫn có view trong registry, giữ `os` từ `hello` đã nhớ. Không còn
    view thì máy đó chưa ghép đôi: `os` của nó chỉ đến từ mDNS nên bỏ.
    """
    assert self._registry is not None
    after = self._registry.get(device.device_id)
    if after is not None:
        return after
    return _gone_view(
        before or DeviceView(device.device_id, device.name, None, False, False, False, (), None)
    )


async def _netwatch(self: Node) -> None:
    """Cứ NETWORK_CHECK_INTERVAL giây: địa chỉ đổi → khởi động lại mDNS; thức dậy → quảng bá lại.

    Đang hiện mà lần quảng bá trước lỗi (`discovery_error`, mDNS vẫn chạy) → thử quảng bá lại.
    """
    import teleport.app.node as _node

    opts = self._mdns_opts
    assert opts is not None
    try:
        addresses = tuple(await asyncio.to_thread(net_discovery.local_ipv4_addresses))
        self._local_ips = addresses
        self._wired_ips = tuple(await asyncio.to_thread(net_discovery.local_wired_ipv4_addresses))
        self._usb_ips = tuple(await asyncio.to_thread(net_discovery.local_usb_ipv4_addresses))
    except Exception as e:
        log.debug("không đọc được địa chỉ IPv4 (%s)", type(e).__name__)
        addresses = ()
        self._local_ips = ()
        self._wired_ips = ()
        self._usb_ips = ()
    if self._usb_ips:
        _trigger_usb_hints(self, self._usb_ips)
    watch = NetworkWatch(addresses, _node._mono_clock(), _node._wall_clock())
    mdns_retry_failures = 0
    mdns_next_retry = 0.0
    while True:
        await asyncio.sleep(_node.NETWORK_CHECK_INTERVAL)
        try:
            addresses = tuple(await asyncio.to_thread(net_discovery.local_ipv4_addresses))
        except Exception as e:
            log.debug("không đọc được địa chỉ IPv4 (%s), bỏ lượt", type(e).__name__)
            continue
        now_mono = _node._mono_clock()
        change = watch.sample(addresses, now_mono, _node._wall_clock(), interval=_node.NETWORK_CHECK_INTERVAL)
        if self._closing:
            return
        self._local_ips = addresses
        if change is not NetworkChange.NONE:
            mdns_retry_failures = 0
            mdns_next_retry = 0.0
            prev_usb_ips = self._usb_ips
            try:
                self._wired_ips = tuple(await asyncio.to_thread(net_discovery.local_wired_ipv4_addresses))
                self._usb_ips = tuple(await asyncio.to_thread(net_discovery.local_usb_ipv4_addresses))
            except Exception:
                self._wired_ips = ()
                self._usb_ips = ()
            new_usb_ips = tuple(ip for ip in self._usb_ips if ip not in prev_usb_ips)
            if new_usb_ips:
                _trigger_usb_hints(self, new_usb_ips)
            for ch in list(self._channels.values()):
                if hasattr(ch, "probe_now"):
                    ch.probe_now()
        attempted_mdns = False
        if self._mdns is None:
            if change is not NetworkChange.NONE or now_mono >= mdns_next_retry:
                log.debug("mDNS đang tắt (%s), thử bật lại", change.value)
                attempted_mdns = True
                await self._restart_mdns()
        elif change is NetworkChange.ADDRESSES:
            if opts.advertise_addresses is None:
                log.debug("địa chỉ của máy này đổi, khởi động lại mDNS")
                attempted_mdns = True
                await self._restart_mdns()
            else:
                attempted_mdns = True
                await self._readvertise()
        elif change is NetworkChange.WOKE:
            log.debug("đồng hồ nhảy (máy vừa thức dậy?), quảng bá lại mDNS")
            attempted_mdns = True
            await self._readvertise()
        elif self._visible and self._discovery_error is not None and now_mono >= mdns_next_retry:
            # Lần quảng bá trước lỗi (mDNS vẫn chạy): giãn nhịp thử lại theo backoff để tránh
            # tạo lại socket multicast liên tục khi mạng/tường lửa chặn.
            attempted_mdns = True
            await self._readvertise()
        if attempted_mdns:
            if self._mdns is not None and self._discovery_error is None:
                mdns_retry_failures = 0
                mdns_next_retry = 0.0
            else:
                mdns_retry_failures += 1
                delay = min(_node.MDNS_RETRY_BASE * (2 ** (mdns_retry_failures - 1)), _node.MDNS_RETRY_MAX)
                mdns_next_retry = _node._mono_clock() + delay
        if change is not NetworkChange.NONE and self._auto_connect and self._links is not None:
            self._apply(self._links.network_changed(self._now()))


def _same_ipv4_subnet24(ip_a: str, ip_b: str) -> bool:
    parts_a = ip_a.split(".")
    parts_b = ip_b.split(".")
    return len(parts_a) == 4 and len(parts_b) == 4 and parts_a[:3] == parts_b[:3]


def _trigger_usb_hints(self: Node, new_usb_ips: tuple[str, ...]) -> None:
    """Chủ động gợi ý kết nối qua subnet cáp USB cho thiết bị tin cậy.

    Bao gồm cả thiết bị chưa kết nối và thiết bị đang đi qua Wi-Fi (USB hot-switch):
    nếu đường cáp USB mở được, `LinkTracker` sẽ phát `LinkSwitched` để nâng cấp sang cáp.
    """
    if self._closing or not self._auto_connect or self._links is None or self._store is None:
        return
    targets = usb_subnet_probe_targets(new_usb_ips)
    if not targets:
        return
    connected = self._links.connected()
    for device in self._store.devices():
        conn_id = connected.get(device.device_id)
        if conn_id is not None:
            conn = self._conns.get(conn_id)
            peer_ip = conn.peer.address if conn is not None else None
            if isinstance(peer_ip, str) and any(_same_ipv4_subnet24(peer_ip, u) for u in new_usb_ips):
                continue  # Đã đi qua chính cáp USB này
        port = device.last_address[1] if device.last_address is not None else DEFAULT_PORT
        log.debug("gợi ý kết nối qua cáp USB tới %s (%s:%d)", device.device_id[:8], targets[0], port)
        self._apply(self._links.hint(device.device_id, targets, port, self._now()))


async def _readvertise(self: Node) -> None:
    async with self._mdns_lock:
        m = self._mdns
        if m is not None and not self._closing and self._visible:
            await self._advertise(m)


async def _apply_visibility(self: Node) -> None:
    """Áp `_visible` cho mDNS: ẩn → goodbye (`stop_advertising`), hiện → quảng bá lại.

    Chạy dưới `_mdns_lock`, nên quảng bá đang bay lúc gọi `set_visible(False)` kết thúc bằng
    goodbye này. Sau mỗi `await` kiểm lại `_visible`: đổi trong lúc chờ thì làm lại theo giá
    trị mới, tới khi khớp. mDNS đang tắt thì thôi (`_start_mdns` của netwatch đọc `_visible`).
    """
    async with self._mdns_lock:
        applied: bool | None = None
        while not self._closing and self._mdns is not None and applied is not self._visible:
            m = self._mdns
            applied = self._visible
            if applied:
                await self._advertise(m)
                continue
            try:
                await m.stop_advertising()
            except Exception as e:
                self._log_mdns_error("không ngừng quảng bá được qua mDNS", e)
                self._discovery_error = e
                continue
            self._discovery_error = None  # lỗi quảng bá cũ không còn ý nghĩa khi đã ẩn
            self._mdns_recovered()


async def _restart_mdns(self: Node) -> None:
    """Đóng instance mDNS cũ, báo mọi thiết bị offline, rồi bật instance mới.

    zeroconf chỉ tham gia nhóm multicast trên các địa chỉ có lúc khởi động, nên khi
    địa chỉ đổi, chỉ quảng bá lại là không đủ.
    """
    async with self._mdns_lock:
        if self._closing:
            return
        assert self._registry is not None and self._links is not None
        old, self._mdns = self._mdns, None
        self._discovery_active = False
        if old is not None:
            self._mdns_closing.add(old)
        now = self._now()
        before = {v.device_id: v for v in self._registry.views()}
        for device_id in self._registry.clear_seen():
            self._apply(self._links.device_gone(device_id, now))
            view = before.get(device_id)
            if view is not None:
                # Máy đã ghép đôi còn view (giữ `os` từ `hello`); không còn thì chưa ghép đôi.
                after = self._registry.get(device_id)
                self._emit(DeviceOffline(after or _gone_view(view)))
        if old is not None:
            await old.close()
            self._mdns_closing.discard(old)
        if not self._closing:
            await self._start_mdns()
