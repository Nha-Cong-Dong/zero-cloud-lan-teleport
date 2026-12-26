"""Điều phối chuyển tiếp nhiều chặng trên LAN (Multi-hop LAN Relay, tầng `app`).

Kết nối các thiết bị tin cậy không nhìn thấy trực tiếp nhau (ví dụ `A ↔ Relay ↔ B`)
thông qua [RelayForwarder] trong RAM ở nút trung gian, bảo đảm nút trung gian không
đọc được payload và không ghi dữ liệu xuống đĩa.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from teleport.core.relay import (
    DEFAULT_MAX_HOPS,
    MAX_PENDING_BYTES_TOTAL,
    MAX_PENDING_PER_ROUTE,
    MAX_RELAY_PAYLOAD_BYTES,
    RelayEnvelope,
    RelayError,
    RelayForwarder,
    derive_e2e_relay_key,
    open_relay_envelope,
    seal_relay_envelope,
)

DeliveryCallback = Callable[[RelayEnvelope], Awaitable[None]]


@dataclass(slots=True)
class RelayPeerEndpoint:
    """Đầu cuối gửi/nhận dữ liệu mã hóa đầu-cuối qua nút trung gian tin cậy."""

    device_id: str
    fingerprint_hex: str
    _next_seq: dict[str, int] | None = None
    _expected_seq: dict[str, int] | None = None

    def __post_init__(self) -> None:
        if self._next_seq is None:
            self._next_seq = {}
        if self._expected_seq is None:
            self._expected_seq = {}

    def key_for(self, peer_fingerprint_hex: str, route_id: str) -> bytes:
        return derive_e2e_relay_key(self.fingerprint_hex, peer_fingerprint_hex, route_id)

    def pack_chunks(
        self,
        *,
        route_id: str,
        dst_device_id: str,
        dst_fingerprint_hex: str,
        data: bytes,
        chunk_size: int = MAX_RELAY_PAYLOAD_BYTES,
        hop_limit: int = DEFAULT_MAX_HOPS,
    ) -> list[RelayEnvelope]:
        """Cắt dữ liệu thành các mảnh ≤ `chunk_size` và mã hóa E2E thành danh sách phong bì."""
        if chunk_size <= 0 or chunk_size > MAX_RELAY_PAYLOAD_BYTES:
            raise RelayError("chunk_size không hợp lệ")
        assert self._next_seq is not None
        key = self.key_for(dst_fingerprint_hex, route_id)
        seq = self._next_seq.get(route_id, 0)
        envelopes: list[RelayEnvelope] = []
        if not data:
            envelopes.append(
                seal_relay_envelope(
                    e2e_key=key,
                    route_id=route_id,
                    src_device_id=self.device_id,
                    dst_device_id=dst_device_id,
                    seq=seq,
                    plaintext=b"",
                    hop_limit=hop_limit,
                )
            )
            seq += 1
        else:
            for offset in range(0, len(data), chunk_size):
                chunk = data[offset : offset + chunk_size]
                envelopes.append(
                    seal_relay_envelope(
                        e2e_key=key,
                        route_id=route_id,
                        src_device_id=self.device_id,
                        dst_device_id=dst_device_id,
                        seq=seq,
                        plaintext=chunk,
                        hop_limit=hop_limit,
                    )
                )
                seq += 1
        self._next_seq[route_id] = seq
        return envelopes

    def unpack_envelope(
        self,
        envelope: RelayEnvelope,
        *,
        src_fingerprint_hex: str,
    ) -> bytes:
        """Giải mã và kiểm thứ tự `seq` chống phát lại cho phong bì nhận được."""
        if envelope.dst_device_id != self.device_id:
            raise RelayError("Phong bì không dành cho thiết bị này")
        assert self._expected_seq is not None
        expected = self._expected_seq.get(envelope.route_id, 0)
        if envelope.seq != expected:
            raise RelayError(f"Sai thứ tự seq: kỳ vọng {expected}, nhận {envelope.seq}")
        key = self.key_for(src_fingerprint_hex, envelope.route_id)
        plaintext = open_relay_envelope(envelope, e2e_key=key)
        self._expected_seq[envelope.route_id] = expected + 1
        return plaintext


class LanRelayBroker:
    """Bộ điều phối chuyển tiếp bất đồng bộ trên nút trung gian tin cậy."""

    def __init__(
        self,
        *,
        self_device_id: str,
        trusted_device_ids: set[str],
        max_total_bytes: int = MAX_PENDING_BYTES_TOTAL,
        max_route_bytes: int = MAX_PENDING_PER_ROUTE,
    ) -> None:
        self._trusted = set(trusted_device_ids)
        self._forwarder = RelayForwarder(
            self_device_id=self_device_id,
            max_total_bytes=max_total_bytes,
            max_route_bytes=max_route_bytes,
        )
        self._sinks: dict[str, DeliveryCallback] = {}
        self._lock = asyncio.Lock()

    @property
    def buffered_bytes(self) -> int:
        return self._forwarder.buffered_bytes

    def register_peer_sink(self, device_id: str, callback: DeliveryCallback) -> None:
        """Đăng ký kênh giao khung tới một thiết bị tin cậy đang kết nối."""
        if device_id not in self._trusted:
            raise RelayError("Không thể đăng ký kênh cho thiết bị chưa tin cậy")
        self._sinks[device_id] = callback

    def unregister_peer_sink(self, device_id: str) -> None:
        self._sinks.pop(device_id, None)

    async def handle_incoming(self, envelope: RelayEnvelope) -> bool:
        """Nhận khung từ máy nguồn, kiểm tra quyền và đẩy ngay sang đích nếu đang trực tuyến."""
        async with self._lock:
            self._forwarder.accept_for_forward(envelope, trusted_device_ids=self._trusted)
            dst = envelope.dst_device_id
            sink = self._sinks.get(dst)
            if sink is None:
                return False
            pending = self._forwarder.pop_next_for(dst)
        if pending is not None:
            await sink(pending)
            return True
        return False

    async def flush_for(self, dst_device_id: str) -> int:
        """Xả các khung đang giữ trong RAM cho `dst_device_id` khi thiết bị vừa nối lại."""
        sink = self._sinks.get(dst_device_id)
        if sink is None:
            return 0
        delivered = 0
        while True:
            async with self._lock:
                pending = self._forwarder.pop_next_for(dst_device_id)
            if pending is None:
                break
            await sink(pending)
            delivered += 1
        return delivered
