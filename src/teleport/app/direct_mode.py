"""Điều phối chế độ kết nối trực tiếp không cần router ở tầng `app`.

`DirectModeController` nối máy trạng thái sans-IO `DirectLinkSession` (`core`) với
`DirectWifiBackend` (`net`), tự quản lý vòng đời hẹn giờ tắt SoftAP sau thời gian chờ
(mặc định 120s), sinh mã QR SVG thuần từ `teleport.core.qr` và báo đích `(ipv4, port)`
cho tầng `Node` mở kênh TCP+mTLS ngay khi Client nối thành công vào Wi-Fi tạm.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from teleport.core.direct_link import (
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_DIRECT_PORT,
    DEFAULT_IDLE_TIMEOUT,
    ConnectClientAction,
    DirectEndpoint,
    DirectLinkAction,
    DirectLinkPhase,
    DirectLinkRole,
    DirectLinkSession,
    DisconnectClientAction,
    StartHostAction,
    StopHostAction,
    decode_direct_uri,
    encode_direct_uri,
)
from teleport.core.qr import encode_qr, render_svg
from teleport.net.direct_wifi import DirectWifiBackend, DirectWifiError, create_direct_wifi_backend


@dataclass(frozen=True, slots=True)
class DirectHostStarted:
    """Đã bật điểm phát Wi-Fi tạm thành công kèm thông số và URI bàn giao."""

    endpoint: DirectEndpoint
    uri: str


@dataclass(frozen=True, slots=True)
class DirectClientConnected:
    """Máy khách đã nối xong vào Wi-Fi tạm của máy Host."""

    endpoint: DirectEndpoint


@dataclass(frozen=True, slots=True)
class DirectStopped:
    """Phiên kết nối trực tiếp đã dừng và dọn dẹp xong."""

    reason: str


@dataclass(frozen=True, slots=True)
class DirectModeFailed:
    """Không thể khởi tạo Host hoặc nối Client vào Wi-Fi tạm."""

    detail: str


DirectModeEvent = DirectHostStarted | DirectClientConnected | DirectStopped | DirectModeFailed

PeerTargetCallback = Callable[[DirectEndpoint], Awaitable[None] | None]
EventCallback = Callable[[DirectModeEvent], None]


class DirectModeController:
    """Bộ điều phối chế độ kết nối trực tiếp (Host & Client) cho Desktop `Node`."""

    def __init__(
        self,
        *,
        backend: DirectWifiBackend | None = None,
        clock: Callable[[], float] = time.monotonic,
        on_event: EventCallback | None = None,
        on_peer_target: PeerTargetCallback | None = None,
    ) -> None:
        self._backend = backend if backend is not None else create_direct_wifi_backend()
        self._clock = clock
        self._on_event = on_event
        self._on_peer_target = on_peer_target
        self._session = DirectLinkSession()
        self._timer_task: asyncio.Task[None] | None = None

    @property
    def supports_host(self) -> bool:
        return self._backend.supports_host

    @property
    def supports_client(self) -> bool:
        return self._backend.supports_client

    @property
    def phase(self) -> DirectLinkPhase:
        return self._session.phase

    @property
    def role(self) -> DirectLinkRole:
        return self._session.role

    @property
    def endpoint(self) -> DirectEndpoint | None:
        return self._session.endpoint

    def render_qr_svg(self, endpoint: DirectEndpoint | None = None) -> str:
        """Sinh mã QR SVG đơn sắc cho `DirectEndpoint` (dùng trực tiếp trên UI)."""
        target = endpoint if endpoint is not None else self._session.endpoint
        if target is None:
            raise DirectWifiError("Chưa có điểm nối trực tiếp để tạo mã QR")
        matrix = encode_qr(encode_direct_uri(target), level="M")
        return render_svg(matrix)

    async def start_host(
        self,
        *,
        port: int = DEFAULT_DIRECT_PORT,
        device_id_prefix: str = "",
        cert_fingerprint_prefix: str = "",
        idle_timeout: float = DEFAULT_IDLE_TIMEOUT,
    ) -> DirectEndpoint:
        """Bật chế độ phát Wi-Fi tạm và bắt đầu đếm ngược chờ thiết bị nối vào."""
        actions = self._session.start_host(self._clock(), idle_timeout=idle_timeout)
        self._schedule_timer()
        endpoint: DirectEndpoint | None = None
        for action in actions:
            if isinstance(action, StartHostAction):
                try:
                    endpoint = await self._backend.start_host(
                        port=port,
                        device_id_prefix=device_id_prefix,
                        cert_fingerprint_prefix=cert_fingerprint_prefix,
                    )
                except asyncio.CancelledError:
                    with contextlib.suppress(Exception):
                        await self._backend.stop_host()
                    self._session.host_failed()
                    self._cancel_timer()
                    raise
                except Exception as exc:
                    with contextlib.suppress(Exception):
                        await self._backend.stop_host()
                    self._session.host_failed()
                    self._cancel_timer()
                    self._emit(DirectModeFailed(detail=str(exc)))
                    raise
        # Nếu `stop()` được gọi chen vào trong lúc `start_host` đang `await`, tắt điểm phát ngay.
        if self._session.phase is not DirectLinkPhase.STARTING_HOST:
            with contextlib.suppress(Exception):
                await self._backend.stop_host()
            raise DirectWifiError("Phiên phát Wi-Fi tạm đã bị dừng trong lúc khởi tạo")
        if endpoint is None:
            self._session.host_failed()
            self._cancel_timer()
            raise DirectWifiError("Không khởi tạo được điểm phát Wi-Fi tạm")

        self._session.host_started(endpoint, self._clock())
        self._schedule_timer()
        self._emit(DirectHostStarted(endpoint=endpoint, uri=encode_direct_uri(endpoint)))
        return endpoint

    async def connect_via_uri(
        self,
        uri: str,
        *,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    ) -> DirectEndpoint:
        """Giải mã URI bàn giao (từ mã QR hoặc BLE) và tự động nối vào Wi-Fi tạm."""
        endpoint = decode_direct_uri(uri)
        return await self.connect_endpoint(endpoint, connect_timeout=connect_timeout)

    async def connect_endpoint(
        self,
        endpoint: DirectEndpoint,
        *,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    ) -> DirectEndpoint:
        """Nối máy hiện tại vào Wi-Fi tạm và kích hoạt kết nối TCP+mTLS tới máy Host."""
        actions = self._session.start_client(endpoint, self._clock(), connect_timeout=connect_timeout)
        self._schedule_timer()
        connected = False
        for action in actions:
            if isinstance(action, ConnectClientAction):
                try:
                    connected = await self._backend.connect_client(action.endpoint)
                except Exception as exc:
                    await self._teardown_actions(self._session.stop(reason="connect_error"))
                    self._emit(DirectModeFailed(detail=str(exc)))
                    raise
        if not connected:
            await self._teardown_actions(self._session.stop(reason="connect_failed"))
            self._emit(DirectModeFailed(detail="Không thể nối vào mạng Wi-Fi tạm của máy kia"))
            raise DirectWifiError("Không thể nối vào mạng Wi-Fi tạm của máy kia")

        self._emit(DirectClientConnected(endpoint=endpoint))
        if self._on_peer_target is not None:
            maybe_coro = self._on_peer_target(endpoint)
            if maybe_coro is not None:
                await maybe_coro
        return endpoint

    def on_peer_connected(self) -> None:
        """Gọi khi kênh TCP+mTLS trên đường trực tiếp đã mở thành công."""
        self._session.peer_connected()
        self._schedule_timer()

    def on_peer_disconnected(self) -> None:
        """Gọi khi kênh TCP+mTLS trên đường trực tiếp ngắt."""
        self._session.peer_disconnected(self._clock())
        self._schedule_timer()

    async def stop(self, reason: str = "user") -> None:
        """Dừng chế độ kết nối trực tiếp và khôi phục trạng thái mạng ban đầu."""
        self._cancel_timer()
        actions = self._session.stop(reason=reason)
        if not actions:
            return
        await self._teardown_actions(actions)
        self._emit(DirectStopped(reason=reason))

    async def _teardown_actions(self, actions: list[DirectLinkAction]) -> None:
        try:
            for action in actions:
                if isinstance(action, StopHostAction):
                    await self._backend.stop_host()
                elif isinstance(action, DisconnectClientAction):
                    await self._backend.disconnect_client()
        finally:
            self._session.stopped()
            self._cancel_timer()

    def _schedule_timer(self) -> None:
        self._cancel_timer()
        deadline = self._session.next_deadline()
        if deadline is None:
            return
        delay = max(0.0, deadline - self._clock())
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._timer_task = loop.create_task(self._wait_and_tick(delay))

    def _cancel_timer(self) -> None:
        task = self._timer_task
        self._timer_task = None
        if task is not None and not task.done():
            task.cancel()

    async def _wait_and_tick(self, delay: float) -> None:
        try:
            while True:
                if delay > 0:
                    await asyncio.sleep(delay)
                actions = self._session.tick(self._clock())
                if actions:
                    break
                deadline = self._session.next_deadline()
                if deadline is None:
                    return
                delay = max(0.005, deadline - self._clock())
        except asyncio.CancelledError:
            return
        reason = "timeout"
        for action in actions:
            if isinstance(action, (StopHostAction, DisconnectClientAction)):
                reason = action.reason
        await self._teardown_actions(actions)
        self._emit(DirectStopped(reason=reason))

    def _emit(self, event: DirectModeEvent) -> None:
        if self._on_event is not None:
            with contextlib.suppress(Exception):
                self._on_event(event)
