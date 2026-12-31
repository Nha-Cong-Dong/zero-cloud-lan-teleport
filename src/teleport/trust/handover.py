"""Mã hóa và xác thực gói bàn giao kết nối trực tiếp (`DirectEndpoint`).

Hỗ trợ hai ngữ cảnh bảo mật:
1. Bàn giao đã ghép đôi (BLE GATT / kênh bảo mật): dẫn xuất khóa 32 byte bằng
   HKDF-SHA256 và mã hóa payload URI bằng AES-256-GCM kèm nonce ngẫu nhiên 12 byte
   (không bao giờ phát SSID/passphrase dạng rõ qua sóng).
2. Bàn giao qua mã QR trực tiếp chưa ghép đôi: tạo và đối chiếu phần đầu dấu vân tay
   chứng chỉ SHA-256 theo thời gian hằng (`hmac.compare_digest`).
"""

from __future__ import annotations

import hmac
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from teleport.core.direct_link import DirectEndpoint, DirectLinkError, decode_direct_uri, encode_direct_uri

HANDOVER_VERSION = 0x01
HANDOVER_NONCE_BYTES = 12
HANDOVER_KEY_BYTES = 32
DEFAULT_HANDOVER_INFO = b"teleport-direct-handover-v1"
DEFAULT_FINGERPRINT_PREFIX_LEN = 16


class HandoverError(ValueError):
    """Gói bàn giao bị hỏng, sai khóa hoặc sai phiên bản."""


def generate_handover_key() -> bytes:
    """Sinh khóa đối xứng 32 byte ngẫu nhiên an toàn cho một phiên bàn giao."""
    return secrets.token_bytes(HANDOVER_KEY_BYTES)


def derive_handover_key(
    shared_secret: bytes,
    *,
    salt: bytes,
    info: bytes = DEFAULT_HANDOVER_INFO,
) -> bytes:
    """Dẫn xuất khóa AES-256 32 byte bằng HKDF-SHA256 từ bí mật chung."""
    if not shared_secret:
        raise HandoverError("Bí mật chung không được rỗng")
    if len(salt) < 8:
        raise HandoverError("Salt HKDF phải có ít nhất 8 byte")
    kdf = HKDF(
        algorithm=hashes.SHA256(),
        length=HANDOVER_KEY_BYTES,
        salt=salt,
        info=info,
    )
    return kdf.derive(shared_secret)


def seal_direct_endpoint(
    endpoint: DirectEndpoint,
    key: bytes,
    *,
    aad: bytes = b"",
    nonce: bytes | None = None,
) -> bytes:
    """Mã hóa `DirectEndpoint` thành `version(1B) || nonce(12B) || ciphertext+tag`."""
    if len(key) != HANDOVER_KEY_BYTES:
        raise HandoverError("Khóa bàn giao phải dài đúng 32 byte (AES-256)")
    iv = secrets.token_bytes(HANDOVER_NONCE_BYTES) if nonce is None else nonce
    if len(iv) != HANDOVER_NONCE_BYTES:
        raise HandoverError("Nonce AES-GCM phải dài đúng 12 byte")
    plaintext = encode_direct_uri(endpoint).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(iv, plaintext, aad or None)
    return bytes([HANDOVER_VERSION]) + iv + ciphertext


def open_direct_endpoint(
    blob: bytes,
    key: bytes,
    *,
    aad: bytes = b"",
) -> DirectEndpoint:
    """Giải mã và xác thực gói bàn giao về lại `DirectEndpoint`."""
    if len(key) != HANDOVER_KEY_BYTES:
        raise HandoverError("Khóa bàn giao phải dài đúng 32 byte (AES-256)")
    min_len = 1 + HANDOVER_NONCE_BYTES + 16
    if len(blob) < min_len:
        raise HandoverError("Gói bàn giao quá ngắn")
    if blob[0] != HANDOVER_VERSION:
        raise HandoverError(f"Phiên bản gói bàn giao không được hỗ trợ: {blob[0]}")
    iv = blob[1 : 1 + HANDOVER_NONCE_BYTES]
    ciphertext = blob[1 + HANDOVER_NONCE_BYTES :]
    try:
        plaintext = AESGCM(key).decrypt(iv, ciphertext, aad or None)
    except InvalidTag as exc:
        raise HandoverError("Xác thực gói bàn giao thất bại (sai khóa hoặc dữ liệu bị sửa)") from exc
    try:
        return decode_direct_uri(plaintext.decode("utf-8"))
    except (UnicodeDecodeError, DirectLinkError) as exc:
        raise HandoverError(f"Nội dung gói bàn giao không hợp lệ: {exc}") from exc


def fingerprint_prefix(full_fingerprint: str, *, length: int = DEFAULT_FINGERPRINT_PREFIX_LEN) -> str:
    """Lấy phần đầu dấu vân tay SHA-256 dạng chữ thường để nhúng vào mã QR."""
    cleaned = full_fingerprint.replace(":", "").strip().lower()
    if len(cleaned) < length or not all(ch in "0123456789abcdef" for ch in cleaned):
        raise HandoverError("Dấu vân tay chứng chỉ không hợp lệ")
    return cleaned[:length]


def matches_fingerprint_prefix(full_fingerprint: str, prefix: str) -> bool:
    """So khớp dấu vân tay đầy đủ với phần đầu nhúng trong mã QR theo thời gian hằng."""
    if not prefix:
        return False
    norm_prefix = prefix.replace(":", "").strip().lower()
    norm_full = full_fingerprint.replace(":", "").strip().lower()
    if len(norm_prefix) < DEFAULT_FINGERPRINT_PREFIX_LEN or len(norm_full) < len(norm_prefix):
        return False
    if not all(ch in "0123456789abcdef" for ch in norm_prefix):
        return False
    return hmac.compare_digest(norm_full[: len(norm_prefix)], norm_prefix)
