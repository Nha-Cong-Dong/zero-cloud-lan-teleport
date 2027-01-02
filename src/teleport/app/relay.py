"""Điều phối chuyển tiếp nhiều chặng trên LAN (Multi-hop LAN Relay, tầng `app`).

Kết nối các thiết bị tin cậy không nhìn thấy trực tiếp nhau (ví dụ `A ↔ Relay ↔ B`)
thông qua [RelayForwarder] trong RAM ở nút trung gian, bảo đảm nút trung gian không
đọc được payload và không ghi dữ liệu xuống đĩa.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from teleport.core.messages import RelayFrame
from teleport.core.relay import (
    DEFAULT_MAX_HOPS,
    MAX_PENDING_BYTES_TOTAL,
    MAX_PENDING_PER_ROUTE,
    MAX_RELAY_PAYLOAD_BYTES,
    RelayEnvelope,
    RelayError,
    RelayForwarder,
    RelayRouter,
    derive_e2e_relay_key,
    derive_e2e_relay_key_ecdh,
    open_relay_envelope,
    seal_relay_envelope,
)


def envelope_to_frame(envelope: RelayEnvelope) -> RelayFrame:
    """Đổi `RelayEnvelope` sang bản tin điều khiển `RelayFrame` trên dây."""
    return RelayFrame(
        route_id=envelope.route_id,
        src_device_id=envelope.src_device_id,
        dst_device_id=envelope.dst_device_id,
        hop_limit=envelope.hop_limit,
        seq=envelope.seq,
        nonce_b64=base64.b64encode(envelope.nonce).decode("ascii"),
        ciphertext_b64=base64.b64encode(envelope.ciphertext).decode("ascii"),
    )


def frame_to_envelope(frame: RelayFrame) -> RelayEnvelope:
    """Đổi `RelayFrame` nhận từ dây sang `RelayEnvelope`."""
    try:
        nonce = base64.b64decode(frame.nonce_b64.encode("ascii"), validate=True)
        ciphertext = base64.b64decode(frame.ciphertext_b64.encode("ascii"), validate=True)
    except Exception as e:
        raise RelayError("Khung relay chứa base64 không hợp lệ") from e
    return RelayEnvelope(
        route_id=frame.route_id,
        src_device_id=frame.src_device_id,
        dst_device_id=frame.dst_device_id,
        hop_limit=frame.hop_limit,
        seq=frame.seq,
        nonce=nonce,
        ciphertext=ciphertext,
    )


DeliveryCallback = Callable[[RelayEnvelope], Awaitable[None]]


@dataclass(slots=True)
class RelayPeerEndpoint:
    """Đầu cuối gửi/nhận dữ liệu mã hóa đầu-cuối qua nút trung gian tin cậy."""

    device_id: str
    fingerprint_hex: str
    private_key_pem: bytes | None = None
    _next_seq: dict[tuple[str, str], int] | None = None
    _expected_seq: dict[tuple[str, str], int] | None = None

    def __post_init__(self) -> None:
        if self._next_seq is None:
            self._next_seq = {}
        if self._expected_seq is None:
            self._expected_seq = {}

    def key_for(
        self,
        peer_fingerprint_hex: str,
        route_id: str,
        *,
        peer_cert_pem: str | None = None,
    ) -> bytes:
        if self.private_key_pem is not None and peer_cert_pem is not None:
            return derive_e2e_relay_key_ecdh(
                self.private_key_pem,
                peer_cert_pem,
                self.fingerprint_hex,
                peer_fingerprint_hex,
                route_id,
            )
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
        dst_cert_pem: str | None = None,
    ) -> list[RelayEnvelope]:
        """Cắt dữ liệu thành các mảnh ≤ `chunk_size` và mã hóa E2E thành danh sách phong bì."""
        if chunk_size <= 0 or chunk_size > MAX_RELAY_PAYLOAD_BYTES:
            raise RelayError("chunk_size không hợp lệ")
        assert self._next_seq is not None
        key = self.key_for(dst_fingerprint_hex, route_id, peer_cert_pem=dst_cert_pem)
        seq_key = (dst_device_id, route_id)
        seq = self._next_seq.get(seq_key, 0)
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
        self._next_seq[seq_key] = seq
        return envelopes

    def unpack_envelope(
        self,
        envelope: RelayEnvelope,
        *,
        src_fingerprint_hex: str,
        src_cert_pem: str | None = None,
    ) -> bytes:
        """Giải mã và kiểm thứ tự `seq` chống phát lại cho phong bì nhận được."""
        if envelope.dst_device_id != self.device_id:
            raise RelayError("Phong bì không dành cho thiết bị này")
        assert self._expected_seq is not None
        seq_key = (envelope.src_device_id, envelope.route_id)
        expected = self._expected_seq.get(seq_key, 0)
        if envelope.seq != expected:
            raise RelayError(f"Sai thứ tự seq: kỳ vọng {expected}, nhận {envelope.seq}")
        key = self.key_for(src_fingerprint_hex, envelope.route_id, peer_cert_pem=src_cert_pem)
        plaintext = open_relay_envelope(envelope, e2e_key=key)
        self._expected_seq[seq_key] = expected + 1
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

    def set_trusted_device_ids(self, trusted_device_ids: set[str]) -> None:
        """Cập nhật tập thiết bị tin cậy đồng bộ; gỡ sink và dọn RAM hàng đợi của thiết bị thôi tin cậy."""
        new_trusted = set(trusted_device_ids)
        removed = self._trusted - new_trusted
        self._trusted = new_trusted
        for did in list(self._sinks):
            if did not in self._trusted:
                self._sinks.pop(did, None)
        for did in removed:
            self._forwarder.drop_for(did)

    def reachable_peers(self) -> tuple[str, ...]:
        """Danh sách thiết bị tin cậy đang có kênh kết nối trực tiếp tới nút trung gian này."""
        return tuple(sorted(did for did in self._sinks if did in self._trusted))

    def register_peer_sink(self, device_id: str, callback: DeliveryCallback) -> None:
        """Đăng ký kênh giao khung tới một thiết bị tin cậy đang kết nối."""
        if device_id not in self._trusted:
            raise RelayError("Không thể đăng ký kênh cho thiết bị chưa tin cậy")
        self._sinks[device_id] = callback

    def unregister_peer_sink(self, device_id: str) -> None:
        self._sinks.pop(device_id, None)

    async def handle_incoming(
        self,
        envelope: RelayEnvelope,
        *,
        queue_if_offline: bool = True,
    ) -> bool:
        """Nhận khung từ máy nguồn, kiểm tra quyền và đẩy ngay sang đích nếu đang trực tuyến."""
        async with self._lock:
            dst = envelope.dst_device_id
            sink = self._sinks.get(dst)
            if not queue_if_offline and sink is None:
                # Kiểm tra quyền & hop_limit mà không nạp khung vào RAM khi đích đang ngoại tuyến.
                self._forwarder.prune_expired()
                if envelope.src_device_id == self._forwarder._self_device_id:
                    raise RelayError("Không chuyển tiếp khung mang nguồn là chính nút này")
                if envelope.src_device_id == dst:
                    raise RelayError("Thiết bị nguồn và đích trùng nhau")
                if envelope.src_device_id not in self._trusted or dst not in self._trusted:
                    raise RelayError("Thiết bị nguồn hoặc đích không nằm trong danh sách tin cậy")
                if envelope.hop_limit <= 1:
                    raise RelayError("Hết hop_limit, hủy khung để chặn vòng lặp")
                return False
            self._forwarder.accept_for_forward(envelope, trusted_device_ids=self._trusted)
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


SendControlFn = Callable[[str, object], Awaitable[None]]
RelayPayloadCallback = Callable[[str, str, bytes], None]


class RelayService:
    """Điều phối truyền tiếp nhiều chặng E2E (`protocol = 2`) gắn vào `Node`.

    Kết hợp `RelayPeerEndpoint` (mã hóa/giải mã đầu cuối), `LanRelayBroker` (chuyển tiếp
    chạy RAM không chạm đĩa khi `allow_relay=True`) và `RelayRouter` (chọn chặng trung gian).
    """

    def __init__(
        self,
        *,
        self_device_id: str,
        self_fingerprint_hex: str,
        get_peer_fingerprint: Callable[[str], str | None],
        get_trusted_ids: Callable[[], set[str]],
        send_control: SendControlFn,
        allow_relay: bool = False,
        on_payload: RelayPayloadCallback | None = None,
        self_private_key_pem: bytes | None = None,
        get_peer_cert_pem: Callable[[str], str | None] | None = None,
    ) -> None:
        self._self_id = self_device_id
        self._get_peer_fp = get_peer_fingerprint
        self._get_peer_cert_pem = get_peer_cert_pem
        self._get_trusted_ids = get_trusted_ids
        self._send_control = send_control
        self._allow_relay = bool(allow_relay)
        self._on_payload = on_payload
        self._endpoint = RelayPeerEndpoint(
            device_id=self_device_id,
            fingerprint_hex=self_fingerprint_hex,
            private_key_pem=self_private_key_pem,
        )
        self._router = RelayRouter(self_device_id)
        self._broker = LanRelayBroker(
            self_device_id=self_device_id,
            trusted_device_ids=get_trusted_ids(),
        )
        self._forward_locks: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def allow_relay(self) -> bool:
        return self._allow_relay

    def set_allow_relay(self, enabled: bool) -> None:
        self._allow_relay = bool(enabled)
        self._spawn(self._broadcast_relay_peers())

    def sync_trusted(self) -> None:
        self._broker.set_trusted_device_ids(self._get_trusted_ids())

    def reachable_indirect_peers(self) -> frozenset[str]:
        return self._router.reachable_indirect_peers()

    def next_hop(self, dst_device_id: str) -> str | None:
        return self._router.next_hop(dst_device_id)

    def _spawn(self, coro: Awaitable[None]) -> None:
        task: asyncio.Task[None] = asyncio.create_task(coro)  # type: ignore[arg-type]
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def on_peer_connected(self, device_id: str) -> None:
        self.sync_trusted()
        if device_id in self._get_trusted_ids():

            async def _sink(env: RelayEnvelope, target: str = device_id) -> None:
                await self._send_control(target, envelope_to_frame(env))

            self._broker.register_peer_sink(device_id, _sink)
            self._spawn(self._flush_peer_queue(device_id))
            if self._allow_relay:
                self._spawn(self._broadcast_relay_peers())

    async def _flush_peer_queue(self, device_id: str) -> None:
        lock = self._forward_locks.setdefault(device_id, asyncio.Lock())
        async with lock:
            with contextlib.suppress(Exception):
                await self._broker.flush_for(device_id)

    def on_peer_disconnected(self, device_id: str) -> None:
        self._broker.unregister_peer_sink(device_id)
        self._router.remove_relay(device_id)
        self._forward_locks.pop(device_id, None)
        if self._allow_relay:
            self._spawn(self._broadcast_relay_peers())

    async def _broadcast_relay_peers(self) -> None:
        from teleport.core.messages import RelayPeers

        peers = self._broker.reachable_peers() if self._allow_relay else ()
        for target in self._broker.reachable_peers():
            others = tuple(p for p in peers if p != target)
            with contextlib.suppress(Exception):
                await self._send_control(target, RelayPeers(peers=others))

    def on_message(self, from_device_id: str, msg: object) -> None:
        from teleport.core.messages import RelayFrame, RelayPeers, RelayStatus

        if isinstance(msg, RelayPeers):
            self._router.update_relay_peers(from_device_id, msg.peers)
            return
        if isinstance(msg, RelayStatus):
            return
        if not isinstance(msg, RelayFrame):
            return
        try:
            env = frame_to_envelope(msg)
        except RelayError:
            return
        if env.dst_device_id == self._self_id:
            src_fp = self._get_peer_fp(env.src_device_id)
            if src_fp is None:
                return
            src_cert = (
                self._get_peer_cert_pem(env.src_device_id) if self._get_peer_cert_pem is not None else None
            )
            try:
                plaintext = self._endpoint.unpack_envelope(
                    env,
                    src_fingerprint_hex=src_fp,
                    src_cert_pem=src_cert,
                )
            except RelayError:
                return
            if self._on_payload is not None:
                self._on_payload(env.src_device_id, env.route_id, plaintext)
            return
        if not self._allow_relay:
            self._spawn(
                self._send_control(
                    from_device_id,
                    RelayStatus(route_id=env.route_id, seq=env.seq, code="relay_disabled"),
                )
            )
            return
        self._spawn(self._forward_frame(from_device_id, env))

    async def _forward_frame(self, from_device_id: str, env: RelayEnvelope) -> None:
        from teleport.core.messages import RelayStatus
        from teleport.core.relay import RelayBufferFullError

        self.sync_trusted()
        lock = self._forward_locks.setdefault(env.dst_device_id, asyncio.Lock())
        async with lock:
            try:
                delivered = await self._broker.handle_incoming(env, queue_if_offline=False)
                if not delivered:
                    await self._send_control(
                        from_device_id,
                        RelayStatus(route_id=env.route_id, seq=env.seq, code="route_unreachable"),
                    )
            except RelayBufferFullError:
                await self._send_control(
                    from_device_id,
                    RelayStatus(route_id=env.route_id, seq=env.seq, code="buffer_full"),
                )
            except RelayError:
                await self._send_control(
                    from_device_id,
                    RelayStatus(route_id=env.route_id, seq=env.seq, code="hop_limit_exceeded"),
                )

    async def send_payload(
        self,
        dst_device_id: str,
        route_id: str,
        data: bytes,
        *,
        via_relay: str | None = None,
    ) -> int:
        """Mã hóa đầu-cuối `data` và gửi tới `dst_device_id` qua nút trung gian tin cậy."""
        dst_fp = self._get_peer_fp(dst_device_id)
        if dst_fp is None:
            raise RelayError("Thiết bị đích chưa nằm trong danh sách tin cậy")
        dst_cert = self._get_peer_cert_pem(dst_device_id) if self._get_peer_cert_pem is not None else None
        hop = via_relay or self._router.next_hop(dst_device_id)
        if hop is None:
            raise RelayError("Không tìm thấy nút trung gian kết nối tới thiết bị đích")
        envelopes = self._endpoint.pack_chunks(
            route_id=route_id,
            dst_device_id=dst_device_id,
            dst_fingerprint_hex=dst_fp,
            data=data,
            dst_cert_pem=dst_cert,
        )
        for env in envelopes:
            await self._send_control(hop, envelope_to_frame(env))
        return len(envelopes)

    async def close(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
