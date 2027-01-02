"""Định tuyến chuyển tiếp nhiều chặng mã hóa đầu-cuối (Multi-hop LAN Relay, protocol = 2, sans-IO).

Thiết kế:
- Hai đầu cuối tin cậy `A` và `B` mã hóa payload bằng AES-256-GCM với khóa phiên dẫn xuất
  từ cặp dấu vân tay/bí mật chung của riêng `A ↔ B` cùng `route_id` và AAD (`src`, `dst`,
  `route_id`, `seq`).
- Nút trung gian `Relay` chỉ đọc phần đầu định tuyến (`route_id`, `src_device_id`,
  `dst_device_id`, `hop_limit`, `seq`) để chuyển tiếp, hoàn toàn không có khóa giải mã,
  không ghi đĩa và áp đặt trần RAM nghiêm ngặt.
"""

from __future__ import annotations

import hashlib
import os
import struct
import time
from collections import deque
from dataclasses import dataclass

from cryptography import x509
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

RELAY_PROTOCOL_VERSION = 2
DEFAULT_MAX_HOPS = 3
MAX_RELAY_PAYLOAD_BYTES = 256 * 1024
MAX_PENDING_BYTES_TOTAL = 4 * 1024 * 1024
MAX_PENDING_PER_ROUTE = 1024 * 1024
DEFAULT_PENDING_TTL = 30.0
RELAY_NONCE_BYTES = 12
RELAY_TAG_BYTES = 16

_KEY_DOMAIN = b"zcl-teleport-v2-relay-e2e-key\x00"
_ECDH_KEY_DOMAIN = b"zcl-teleport-v2-relay-e2e-ecdh\x00"
_AAD_DOMAIN = b"zcl-teleport-v2-relay-aad\x00"


class RelayError(ValueError):
    """Lỗi chung của giao thức chuyển tiếp nhiều chặng."""


class RelayCryptoError(RelayError):
    """Lỗi giải mã hoặc xác thực AEAD đầu-cuối (sai khóa hoặc khung bị sửa)."""


class RelayBufferFullError(RelayError):
    """Hàng đợi RAM của nút trung gian đã chạm giới hạn an toàn."""


@dataclass(frozen=True, slots=True)
class RelayEnvelope:
    """Khung định tuyến đi qua các chặng trung gian (payload đã mã hóa AEAD đầu-cuối)."""

    route_id: str
    src_device_id: str
    dst_device_id: str
    hop_limit: int
    seq: int
    nonce: bytes
    ciphertext: bytes

    @property
    def wire_size(self) -> int:
        return (
            len(self.route_id.encode("utf-8"))
            + len(self.src_device_id.encode("utf-8"))
            + len(self.dst_device_id.encode("utf-8"))
            + 16
            + len(self.nonce)
            + len(self.ciphertext)
        )


def derive_e2e_relay_key(
    shared_secret_a: str,
    shared_secret_b: str,
    route_id: str,
) -> bytes:
    """Dẫn xuất khóa AES-256 (32 byte) cho cặp đầu cuối và tuyến `route_id`."""
    if not route_id or len(route_id) > 64:
        raise RelayError("route_id không hợp lệ")
    low, high = (
        (shared_secret_a, shared_secret_b)
        if shared_secret_a <= shared_secret_b
        else (shared_secret_b, shared_secret_a)
    )
    material = (
        _KEY_DOMAIN + low.encode("utf-8") + b":" + high.encode("utf-8") + b":" + route_id.encode("utf-8")
    )
    return hashlib.sha256(material).digest()


def derive_e2e_relay_key_ecdh(
    own_private_key_pem: bytes,
    peer_cert_pem: str,
    own_fingerprint_hex: str,
    peer_fingerprint_hex: str,
    route_id: str,
) -> bytes:
    """Dẫn xuất khóa AES-256 đầu-cuối bằng ECDH P-256 + HKDF-SHA256.

    Nút trung gian chỉ biết chứng chỉ công khai và `route_id`, không có khóa riêng của
    hai đầu cuối nên không thể dẫn xuất khóa phiên E2E.
    """
    if not route_id or len(route_id) > 64:
        raise RelayError("route_id không hợp lệ")
    try:
        priv = serialization.load_pem_private_key(own_private_key_pem, password=None)
        cert = x509.load_pem_x509_certificate(peer_cert_pem.encode("ascii"))
        pub = cert.public_key()
        if not isinstance(priv, ec.EllipticCurvePrivateKey) or not isinstance(pub, ec.EllipticCurvePublicKey):
            raise RelayCryptoError("Khóa định danh phải là ECDSA/ECDH P-256")
        shared = priv.exchange(ec.ECDH(), pub)
    except RelayError:
        raise
    except Exception as exc:
        raise RelayCryptoError("Không thể thực hiện trao đổi khóa ECDH P-256") from exc
    low, high = (
        (own_fingerprint_hex, peer_fingerprint_hex)
        if own_fingerprint_hex <= peer_fingerprint_hex
        else (peer_fingerprint_hex, own_fingerprint_hex)
    )
    salt = (low + ":" + high).encode("utf-8")
    info = _ECDH_KEY_DOMAIN + route_id.encode("utf-8")
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(shared)


def _build_aad(route_id: str, src_device_id: str, dst_device_id: str, seq: int) -> bytes:
    return (
        _AAD_DOMAIN
        + struct.pack(">Q", seq)
        + route_id.encode("utf-8")
        + b"\x00"
        + src_device_id.encode("utf-8")
        + b"\x00"
        + dst_device_id.encode("utf-8")
    )


def seal_relay_envelope(
    *,
    e2e_key: bytes,
    route_id: str,
    src_device_id: str,
    dst_device_id: str,
    seq: int,
    plaintext: bytes,
    hop_limit: int = DEFAULT_MAX_HOPS,
    nonce: bytes | None = None,
) -> RelayEnvelope:
    """Mã hóa đầu-cuối payload thành [RelayEnvelope] để gửi qua nút trung gian."""
    if len(e2e_key) != 32:
        raise RelayError("Khóa E2E phải dài đúng 32 byte")
    if hop_limit < 1 or hop_limit > DEFAULT_MAX_HOPS:
        raise RelayError(f"hop_limit phải nằm trong [1, {DEFAULT_MAX_HOPS}]")
    if seq < 0:
        raise RelayError("seq không được âm")
    if len(plaintext) > MAX_RELAY_PAYLOAD_BYTES:
        raise RelayError(f"Payload vượt quá giới hạn {MAX_RELAY_PAYLOAD_BYTES} byte")
    iv = os.urandom(RELAY_NONCE_BYTES) if nonce is None else nonce
    if len(iv) != RELAY_NONCE_BYTES:
        raise RelayError("Nonce phải dài đúng 12 byte")
    aad = _build_aad(route_id, src_device_id, dst_device_id, seq)
    ciphertext = AESGCM(e2e_key).encrypt(iv, plaintext, aad)
    return RelayEnvelope(
        route_id=route_id,
        src_device_id=src_device_id,
        dst_device_id=dst_device_id,
        hop_limit=hop_limit,
        seq=seq,
        nonce=iv,
        ciphertext=ciphertext,
    )


def open_relay_envelope(envelope: RelayEnvelope, *, e2e_key: bytes) -> bytes:
    """Giải mã và xác thực [RelayEnvelope] tại đầu cuối nhận."""
    if len(e2e_key) != 32:
        raise RelayCryptoError("Khóa E2E không hợp lệ")
    if len(envelope.nonce) != RELAY_NONCE_BYTES:
        raise RelayCryptoError("Nonce không hợp lệ")
    if len(envelope.ciphertext) < RELAY_TAG_BYTES:
        raise RelayCryptoError("Ciphertext quá ngắn")
    aad = _build_aad(
        envelope.route_id,
        envelope.src_device_id,
        envelope.dst_device_id,
        envelope.seq,
    )
    try:
        return AESGCM(e2e_key).decrypt(envelope.nonce, envelope.ciphertext, aad)
    except InvalidTag as exc:
        raise RelayCryptoError("Xác thực AEAD thất bại: sai khóa hoặc khung bị sửa đổi") from exc


class RelayForwarder:
    """Bộ đệm định tuyến trong RAM cho nút trung gian (sans-IO, không ghi đĩa).

    Áp đặt trần bộ nhớ tổng và theo từng tuyến, chỉ chấp nhận thiết bị nằm trong
    danh sách tin cậy, và giảm `hop_limit` trước khi chuyển tiếp để tránh vòng lặp.
    """

    def __init__(
        self,
        *,
        self_device_id: str,
        max_total_bytes: int = MAX_PENDING_BYTES_TOTAL,
        max_route_bytes: int = MAX_PENDING_PER_ROUTE,
        pending_ttl: float = DEFAULT_PENDING_TTL,
    ) -> None:
        self._self_device_id = self_device_id
        self._max_total_bytes = max_total_bytes
        self._max_route_bytes = max_route_bytes
        self._pending_ttl = max(0.0, float(pending_ttl))
        self._total_bytes = 0
        self._route_bytes: dict[str, int] = {}
        self._queues: dict[str, deque[tuple[float, RelayEnvelope]]] = {}

    @property
    def buffered_bytes(self) -> int:
        return self._total_bytes

    def prune_expired(self, now: float | None = None) -> int:
        """Xóa mọi khung quá hạn TTL trong bộ đệm RAM và hoàn trả hạn mức; trả số khung đã bỏ."""
        if self._pending_ttl <= 0.0:
            return 0
        ts = time.monotonic() if now is None else now
        dropped = 0
        for dst in list(self._queues):
            queue = self._queues[dst]
            while queue and ts - queue[0][0] >= self._pending_ttl:
                _, env = queue.popleft()
                self._release_accounting(env)
                dropped += 1
            if not queue:
                self._queues.pop(dst, None)
        return dropped

    def drop_for(self, device_id: str) -> int:
        """Xóa sạch mọi khung đang giữ cho `device_id` (hoặc đến từ `device_id`, ví dụ khi `unpair`)."""
        dropped = 0
        direct = self._queues.pop(device_id, None)
        if direct:
            for _, env in direct:
                self._release_accounting(env)
                dropped += 1
        for dst in list(self._queues):
            queue = self._queues[dst]
            kept: deque[tuple[float, RelayEnvelope]] = deque()
            for item in queue:
                if item[1].src_device_id == device_id:
                    self._release_accounting(item[1])
                    dropped += 1
                else:
                    kept.append(item)
            if kept:
                self._queues[dst] = kept
            else:
                self._queues.pop(dst, None)
        return dropped

    def _release_accounting(self, env: RelayEnvelope) -> None:
        size = env.wire_size
        self._total_bytes = max(0, self._total_bytes - size)
        rem = self._route_bytes.get(env.route_id, 0) - size
        if rem <= 0:
            self._route_bytes.pop(env.route_id, None)
        else:
            self._route_bytes[env.route_id] = rem

    def accept_for_forward(
        self,
        envelope: RelayEnvelope,
        *,
        trusted_device_ids: set[str],
        now: float | None = None,
    ) -> RelayEnvelope:
        """Kiểm tra quyền, giảm `hop_limit` và xếp khung vào hàng đợi tới `dst_device_id`."""
        ts = time.monotonic() if now is None else now
        self.prune_expired(ts)
        if envelope.src_device_id == self._self_device_id:
            raise RelayError("Không chuyển tiếp khung mang nguồn là chính nút này")
        if envelope.src_device_id == envelope.dst_device_id:
            raise RelayError("Thiết bị nguồn và đích trùng nhau")
        if envelope.src_device_id not in trusted_device_ids:
            raise RelayError("Thiết bị nguồn không nằm trong danh sách tin cậy")
        if envelope.dst_device_id not in trusted_device_ids:
            raise RelayError("Thiết bị đích không nằm trong danh sách tin cậy")
        if envelope.dst_device_id == self._self_device_id:
            raise RelayError("Khung đã tới đích, không cần chuyển tiếp")
        if envelope.hop_limit <= 1:
            raise RelayError("Hết hop_limit, hủy khung để chặn vòng lặp")
        if len(envelope.ciphertext) > MAX_RELAY_PAYLOAD_BYTES + RELAY_TAG_BYTES:
            raise RelayError("Kích thước khung vượt quá giới hạn chuyển tiếp")

        size = envelope.wire_size
        current_route_bytes = self._route_bytes.get(envelope.route_id, 0)
        if self._total_bytes + size > self._max_total_bytes:
            raise RelayBufferFullError("Bộ đệm chuyển tiếp toàn nút đã đầy")
        if current_route_bytes + size > self._max_route_bytes:
            raise RelayBufferFullError("Bộ đệm cho tuyến này đã đầy")

        forwarded = RelayEnvelope(
            route_id=envelope.route_id,
            src_device_id=envelope.src_device_id,
            dst_device_id=envelope.dst_device_id,
            hop_limit=envelope.hop_limit - 1,
            seq=envelope.seq,
            nonce=envelope.nonce,
            ciphertext=envelope.ciphertext,
        )
        queue = self._queues.setdefault(forwarded.dst_device_id, deque())
        queue.append((ts, forwarded))
        self._total_bytes += size
        self._route_bytes[forwarded.route_id] = current_route_bytes + size
        return forwarded

    def pop_next_for(self, dst_device_id: str) -> RelayEnvelope | None:
        """Lấy khung tiếp theo cần giao cho `dst_device_id` và giải phóng hạn mức RAM."""
        queue = self._queues.get(dst_device_id)
        if not queue:
            return None
        _, env = queue.popleft()
        if not queue:
            self._queues.pop(dst_device_id, None)
        self._release_accounting(env)
        return env


class RelayRouter:
    """Bảng định tuyến sans-IO chọn nút trung gian tin cậy để tới thiết bị ở subnet khác."""

    def __init__(self, self_device_id: str) -> None:
        self._self_id = self_device_id
        self._neighbors: dict[str, frozenset[str]] = {}

    def update_relay_peers(
        self,
        relay_device_id: str,
        reachable_peers: set[str] | frozenset[str] | tuple[str, ...],
    ) -> None:
        """Cập nhật danh sách thiết bị mà `relay_device_id` đang kết nối trực tiếp."""
        if relay_device_id == self._self_id:
            return
        cleaned = frozenset(p for p in reachable_peers if p != self._self_id and p != relay_device_id)
        if cleaned:
            self._neighbors[relay_device_id] = cleaned
        else:
            self._neighbors.pop(relay_device_id, None)

    def remove_relay(self, relay_device_id: str) -> None:
        """Gỡ một nút trung gian khi mất kết nối điều khiển tới nó."""
        self._neighbors.pop(relay_device_id, None)

    def next_hop(
        self,
        dst_device_id: str,
        *,
        exclude: set[str] | frozenset[str] = frozenset(),
    ) -> str | None:
        """Chọn tất định `device_id` của một nút trung gian đang nhìn thấy `dst_device_id`."""
        if dst_device_id == self._self_id:
            return None
        candidates = sorted(
            relay_id
            for relay_id, peers in self._neighbors.items()
            if relay_id not in exclude and dst_device_id in peers
        )
        return candidates[0] if candidates else None

    def reachable_indirect_peers(self) -> frozenset[str]:
        """Tập mọi thiết bị đích có thể với tới qua ít nhất một nút trung gian."""
        result: set[str] = set()
        for peers in self._neighbors.values():
            result.update(peers)
        return frozenset(result)
