"""Khám phá ẩn danh xoay định danh theo chu kỳ (protocol = 2, sans-IO thuần).

Thay vì phát `device_id` cố định và tên máy rõ ràng lên mDNS/LAN, hai thiết bị đã
ghép đôi dẫn xuất khóa beacon cặp từ dấu vân tay chứng chỉ mTLS và phát chuỗi hex
128-bit thay đổi mỗi chu kỳ (`EPOCH_SECONDS = 300`). Máy lạ chỉ thấy chuỗi ngẫu
nhiên không liên kết được giữa các chu kỳ, còn máy tin cậy nhận diện được nhau
trong cửa sổ lệch đồng hồ ±1 chu kỳ.
"""

from __future__ import annotations

import hashlib
import hmac
import math
from collections.abc import Iterable
from dataclasses import dataclass

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

BEACON_PROTOCOL_VERSION = 2
EPOCH_SECONDS = 300
BEACON_TOKEN_BYTES = 16
DEFAULT_CLOCK_SKEW_EPOCHS = 1

_PAIR_KEY_DOMAIN = b"zcl-teleport-v2-beacon-key\x00"
_PAIR_ECDH_DOMAIN = b"zcl-teleport-v2-beacon-ecdh\x00"
_BEACON_DOMAIN = b"zcl-teleport-v2-beacon\x00"


@dataclass(frozen=True, slots=True)
class TrustedBeaconPeer:
    """Thông tin tối thiểu của một máy tin cậy để đối chiếu beacon ẩn danh."""

    device_id: str
    fingerprint_hex: str


@dataclass(frozen=True, slots=True)
class BeaconMatch:
    """Kết quả khớp một mã beacon nhận được trên LAN với máy tin cậy."""

    device_id: str
    epoch: int
    token_hex: str


def normalize_fingerprint_hex(fingerprint_hex: str) -> str:
    """Chuẩn hóa dấu vân tay SHA-256 (64 ký tự hex chữ thường)."""
    cleaned = fingerprint_hex.strip().replace(":", "").lower()
    if len(cleaned) != 64:
        raise ValueError("Dấu vân tay SHA-256 phải có đúng 64 ký tự hex")
    bytes.fromhex(cleaned)
    return cleaned


def epoch_for_timestamp(unix_timestamp_seconds: float, *, epoch_seconds: int = EPOCH_SECONDS) -> int:
    """Tính chỉ số chu kỳ nguyên dương từ dấu thời gian Unix (giây)."""
    if type(epoch_seconds) is not int or epoch_seconds <= 0:
        raise ValueError("epoch_seconds phải là số nguyên dương")
    if isinstance(unix_timestamp_seconds, bool) or not math.isfinite(unix_timestamp_seconds):
        raise ValueError("unix_timestamp_seconds phải là số hữu hạn")
    if unix_timestamp_seconds < 0:
        raise ValueError("unix_timestamp_seconds không được âm")
    return int(unix_timestamp_seconds) // epoch_seconds


def derive_pair_beacon_key(fp_a_hex: str, fp_b_hex: str) -> bytes:
    """Dẫn xuất khóa đối xứng 32 byte cho một cặp thiết bị đã ghép đôi."""
    norm_a = normalize_fingerprint_hex(fp_a_hex)
    norm_b = normalize_fingerprint_hex(fp_b_hex)
    low, high = (norm_a, norm_b) if norm_a <= norm_b else (norm_b, norm_a)
    payload = _PAIR_KEY_DOMAIN + low.encode("ascii") + b":" + high.encode("ascii")
    return hashlib.sha256(payload).digest()


def derive_pair_beacon_key_ecdh(
    own_private_key_pem: bytes,
    peer_cert_pem: str,
    own_fp_hex: str,
    peer_fp_hex: str,
) -> bytes:
    """Dẫn xuất khóa beacon cặp 32 byte bằng ECDH P-256 + HKDF-SHA256 (bên thứ 3 không tính được)."""
    norm_own = normalize_fingerprint_hex(own_fp_hex)
    norm_peer = normalize_fingerprint_hex(peer_fp_hex)
    priv = serialization.load_pem_private_key(own_private_key_pem, password=None)
    pub = x509.load_pem_x509_certificate(peer_cert_pem.encode("ascii")).public_key()
    if not isinstance(priv, ec.EllipticCurvePrivateKey) or not isinstance(pub, ec.EllipticCurvePublicKey):
        raise ValueError("Khóa định danh phải là ECDSA/ECDH P-256")
    shared = priv.exchange(ec.ECDH(), pub)
    low, high = (norm_own, norm_peer) if norm_own <= norm_peer else (norm_peer, norm_own)
    salt = (low + ":" + high).encode("ascii")
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=_PAIR_ECDH_DOMAIN).derive(shared)


def compute_beacon_token(
    *,
    sender_fp_hex: str,
    receiver_fp_hex: str,
    epoch: int,
    pair_key: bytes | None = None,
) -> str:
    """Tính mã beacon 128-bit (32 ký tự hex) mà `sender` phát để `receiver` nhận diện ở `epoch`."""
    if epoch < 0:
        raise ValueError("epoch không được âm")
    sender_norm = normalize_fingerprint_hex(sender_fp_hex)
    receiver_norm = normalize_fingerprint_hex(receiver_fp_hex)
    key = derive_pair_beacon_key(sender_norm, receiver_norm) if pair_key is None else pair_key
    msg = _BEACON_DOMAIN + bytes.fromhex(sender_norm) + epoch.to_bytes(8, "big")
    digest = hmac.new(key, msg, hashlib.sha256).digest()
    return digest[:BEACON_TOKEN_BYTES].hex()


def generate_outbound_beacons(
    *,
    self_fp_hex: str,
    trusted_peers: Iterable[TrustedBeaconPeer],
    now_seconds: float,
    epoch_seconds: int = EPOCH_SECONDS,
) -> dict[str, str]:
    """Sinh ánh xạ `peer_device_id -> beacon_token_hex` cho chu kỳ hiện tại."""
    epoch = epoch_for_timestamp(now_seconds, epoch_seconds=epoch_seconds)
    self_norm = normalize_fingerprint_hex(self_fp_hex)
    return {
        peer.device_id: compute_beacon_token(
            sender_fp_hex=self_norm,
            receiver_fp_hex=peer.fingerprint_hex,
            epoch=epoch,
        )
        for peer in trusted_peers
    }


def resolve_incoming_beacon(
    *,
    token_hex: str,
    self_fp_hex: str,
    trusted_peers: Iterable[TrustedBeaconPeer],
    now_seconds: float,
    epoch_seconds: int = EPOCH_SECONDS,
    skew_epochs: int = DEFAULT_CLOCK_SKEW_EPOCHS,
) -> BeaconMatch | None:
    """Đối chiếu mã beacon nhận được trên LAN với danh sách máy tin cậy trong cửa sổ ±`skew_epochs`."""
    cleaned = token_hex.strip().lower()
    if len(cleaned) != BEACON_TOKEN_BYTES * 2:
        return None
    try:
        bytes.fromhex(cleaned)
    except ValueError:
        return None
    if skew_epochs < 0:
        raise ValueError("skew_epochs không được âm")

    self_norm = normalize_fingerprint_hex(self_fp_hex)
    current_epoch = epoch_for_timestamp(now_seconds, epoch_seconds=epoch_seconds)
    candidate_epochs = [
        ep for ep in range(max(0, current_epoch - skew_epochs), current_epoch + skew_epochs + 1)
    ]
    for peer in trusted_peers:
        for ep in candidate_epochs:
            expected = compute_beacon_token(
                sender_fp_hex=peer.fingerprint_hex,
                receiver_fp_hex=self_norm,
                epoch=ep,
            )
            if hmac.compare_digest(expected, cleaned):
                return BeaconMatch(device_id=peer.device_id, epoch=ep, token_hex=cleaned)
    return None
