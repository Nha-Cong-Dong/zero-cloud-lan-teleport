"""Giao thức khám phá và bàn giao không chạm qua Bluetooth Low Energy (sans-IO).

Module thuần `core` (không I/O, không phụ thuộc thư viện BLE). Định nghĩa:
- UUID 128-bit riêng của ZCL Teleport cho BLE GATT Service và hai Characteristic bàn giao.
- Khung beacon quảng bá 14 byte (phù hợp chuẩn BLE 4.2 Legacy 31 byte) dùng `rotating_salt`
  4 byte xoay mỗi 15 phút kết hợp `SHA-256(salt || device_id)[:8]` để máy đã ghép đôi nhận
  ra nhau mà không lộ `device_id` thật hay cho phép bên thứ ba theo dõi (tracking).
- Khung `BleHandoverRequest` (22 byte) gửi qua GATT Write và máy trạng thái giới hạn tần suất
  `BleHandoverRateLimiter` chống lạm dụng kích hoạt SoftAP từ xa.
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from collections.abc import Iterable
from dataclasses import dataclass
from enum import IntFlag

# UUID 128-bit RFC 4122 (version 4, variant 1) cố định của ZCL Teleport BLE Handover v1.
BLE_SERVICE_UUID = "7a636c74-656c-4570-8f72-740000000001"
BLE_CHAR_HANDOVER_REQ_UUID = "7a636c74-656c-4570-8f72-740000000002"
BLE_CHAR_HANDOVER_RESP_UUID = "7a636c74-656c-4570-8f72-740000000003"

BLE_PROTOCOL_VERSION = 0x01
BLE_BEACON_SIZE = 14
BLE_SALT_SIZE = 4
BLE_HASH_SIZE = 8
BLE_NONCE_SIZE = 12
BLE_HANDOVER_REQ_SIZE = 1 + BLE_HASH_SIZE + BLE_NONCE_SIZE + 2  # 23 byte

ROTATION_INTERVAL_SECONDS = 900.0  # Xoay salt mỗi 15 phút để chống tracking
DEFAULT_HANDOVER_COOLDOWN_SECONDS = 10.0


class BleFlags(IntFlag):
    """Cờ năng lực phát kèm trong BLE Beacon 14 byte."""

    NONE = 0x00
    WIFI_DIRECT_HOST = 0x01
    WIFI_DIRECT_CLIENT = 0x02
    USB_READY = 0x04
    ACCEPTING_PAIRING = 0x08


class BleProtocolError(ValueError):
    """Khung dữ liệu BLE sai định dạng, sai phiên bản hoặc không hợp lệ."""


@dataclass(frozen=True, slots=True)
class BleBeacon:
    """Nội dung quảng bá BLE 14 byte: `version(1B) || flags(1B) || salt(4B) || hash(8B)`."""

    version: int
    flags: BleFlags
    rotating_salt: bytes
    device_id_hash: bytes

    def __post_init__(self) -> None:
        if self.version != BLE_PROTOCOL_VERSION:
            raise BleProtocolError(f"Phiên bản BLE beacon không hỗ trợ: {self.version}")
        if len(self.rotating_salt) != BLE_SALT_SIZE:
            raise BleProtocolError(f"rotating_salt phải dài đúng {BLE_SALT_SIZE} byte")
        if len(self.device_id_hash) != BLE_HASH_SIZE:
            raise BleProtocolError(f"device_id_hash phải dài đúng {BLE_HASH_SIZE} byte")


@dataclass(frozen=True, slots=True)
class BleHandoverRequest:
    """Yêu cầu bật Wi-Fi tạm gửi qua GATT Write: `version(1B) || hash(8B) || nonce(12B) || flags(2B)`."""

    version: int
    client_device_id_hash: bytes
    nonce: bytes
    client_flags: int

    def __post_init__(self) -> None:
        if self.version != BLE_PROTOCOL_VERSION:
            raise BleProtocolError(f"Phiên bản handover request không hỗ trợ: {self.version}")
        if len(self.client_device_id_hash) != BLE_HASH_SIZE:
            raise BleProtocolError(f"client_device_id_hash phải dài đúng {BLE_HASH_SIZE} byte")
        if len(self.nonce) != BLE_NONCE_SIZE:
            raise BleProtocolError(f"nonce phải dài đúng {BLE_NONCE_SIZE} byte")
        if not (0 <= self.client_flags <= 0xFFFF):
            raise BleProtocolError("client_flags vượt phạm vi 16-bit")


def compute_device_id_hash(device_id: str, salt: bytes) -> bytes:
    """Tính `SHA-256(salt || device_id_utf8)[:8]` để nhận diện peer tin cậy mà không lộ ID."""
    if not device_id or not device_id.strip():
        raise BleProtocolError("device_id không được rỗng")
    if len(salt) < BLE_SALT_SIZE:
        raise BleProtocolError(f"salt phải dài ít nhất {BLE_SALT_SIZE} byte")
    digest = hashlib.sha256(salt + device_id.encode("utf-8")).digest()
    return digest[:BLE_HASH_SIZE]


def build_beacon(device_id: str, rotating_salt: bytes, flags: BleFlags) -> BleBeacon:
    """Tạo `BleBeacon` 14 byte cho máy hiện tại với `rotating_salt` hiện hành."""
    if len(rotating_salt) != BLE_SALT_SIZE:
        raise BleProtocolError(f"rotating_salt phải dài đúng {BLE_SALT_SIZE} byte")
    dev_hash = compute_device_id_hash(device_id, rotating_salt)
    return BleBeacon(
        version=BLE_PROTOCOL_VERSION,
        flags=flags,
        rotating_salt=rotating_salt,
        device_id_hash=dev_hash,
    )


def encode_beacon(beacon: BleBeacon) -> bytes:
    """Đóng gói `BleBeacon` thành đúng 14 byte Service Data."""
    return (
        struct.pack("!BB", beacon.version, int(beacon.flags) & 0xFF)
        + beacon.rotating_salt
        + beacon.device_id_hash
    )


def decode_beacon(data: bytes) -> BleBeacon:
    """Giải mã 14 byte BLE Service Data thành `BleBeacon`."""
    if len(data) != BLE_BEACON_SIZE:
        raise BleProtocolError(f"BLE beacon phải dài đúng {BLE_BEACON_SIZE} byte, nhận {len(data)}")
    version, raw_flags = struct.unpack("!BB", data[:2])
    salt = bytes(data[2 : 2 + BLE_SALT_SIZE])
    dev_hash = bytes(data[2 + BLE_SALT_SIZE :])
    return BleBeacon(
        version=version,
        flags=BleFlags(raw_flags & 0x0F),
        rotating_salt=salt,
        device_id_hash=dev_hash,
    )


def match_trusted_device(beacon: BleBeacon, trusted_device_ids: Iterable[str]) -> str | None:
    """So khớp `BleBeacon` với danh sách `device_id` tin cậy theo thời gian hằng."""
    matched: str | None = None
    for dev_id in trusted_device_ids:
        if not dev_id:
            continue
        expected = compute_device_id_hash(dev_id, beacon.rotating_salt)
        if hmac.compare_digest(expected, beacon.device_id_hash) and matched is None:
            matched = dev_id
    return matched


def encode_handover_request(req: BleHandoverRequest) -> bytes:
    """Đóng gói `BleHandoverRequest` thành 23 byte gửi qua GATT Write."""
    return (
        struct.pack("!B", req.version)
        + req.client_device_id_hash
        + req.nonce
        + struct.pack("!H", req.client_flags)
    )


def decode_handover_request(data: bytes) -> BleHandoverRequest:
    """Giải mã 23 byte GATT Write thành `BleHandoverRequest`."""
    if len(data) != BLE_HANDOVER_REQ_SIZE:
        raise BleProtocolError(
            f"BLE handover request phải dài đúng {BLE_HANDOVER_REQ_SIZE} byte, nhận {len(data)}"
        )
    version = data[0]
    dev_hash = bytes(data[1 : 1 + BLE_HASH_SIZE])
    nonce = bytes(data[1 + BLE_HASH_SIZE : 1 + BLE_HASH_SIZE + BLE_NONCE_SIZE])
    (flags,) = struct.unpack("!H", data[-2:])
    return BleHandoverRequest(
        version=version,
        client_device_id_hash=dev_hash,
        nonce=nonce,
        client_flags=flags,
    )


def match_handover_requester(
    req: BleHandoverRequest,
    trusted_device_ids: Iterable[str],
) -> str | None:
    """Xác định thiết bị tin cậy gửi `BleHandoverRequest` (dùng `nonce` làm salt)."""
    matched: str | None = None
    for dev_id in trusted_device_ids:
        if not dev_id:
            continue
        expected = compute_device_id_hash(dev_id, req.nonce)
        if hmac.compare_digest(expected, req.client_device_id_hash) and matched is None:
            matched = dev_id
    return matched


class BleHandoverRateLimiter:
    """Giới hạn tần suất xử lý yêu cầu BLE handover theo `device_id` (chống spam bật SoftAP)."""

    def __init__(self, cooldown_seconds: float = DEFAULT_HANDOVER_COOLDOWN_SECONDS) -> None:
        self._cooldown = cooldown_seconds
        self._last_seen: dict[str, float] = {}

    def allow(self, device_id: str, now: float) -> bool:
        last = self._last_seen.get(device_id)
        if last is not None and (now - last) < self._cooldown:
            return False
        self._last_seen[device_id] = now
        return True
