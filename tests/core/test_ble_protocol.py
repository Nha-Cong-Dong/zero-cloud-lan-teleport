"""Unit test cho giao thức BLE Discovery & Handover sans-IO (`core/ble_protocol.py`)."""

from __future__ import annotations

import pytest

from teleport.core.ble_protocol import (
    BLE_BEACON_SIZE,
    BLE_HANDOVER_REQ_SIZE,
    BLE_PROTOCOL_VERSION,
    BleBeacon,
    BleFlags,
    BleHandoverRateLimiter,
    BleHandoverRequest,
    BleProtocolError,
    build_beacon,
    compute_device_id_hash,
    decode_beacon,
    decode_handover_request,
    encode_beacon,
    encode_handover_request,
    match_handover_requester,
    match_trusted_device,
)


def test_beacon_roundtrip_and_size() -> None:
    salt = b"\x11\x22\x33\x44"
    beacon = build_beacon("dev-alice-1234", salt, BleFlags.WIFI_DIRECT_HOST | BleFlags.USB_READY)
    raw = encode_beacon(beacon)
    assert len(raw) == BLE_BEACON_SIZE
    decoded = decode_beacon(raw)
    assert decoded == beacon
    assert decoded.flags == (BleFlags.WIFI_DIRECT_HOST | BleFlags.USB_READY)


def test_rotating_salt_prevents_static_tracking() -> None:
    b1 = encode_beacon(build_beacon("dev-alice-1234", b"\x00\x00\x00\x01", BleFlags.WIFI_DIRECT_HOST))
    b2 = encode_beacon(build_beacon("dev-alice-1234", b"\x00\x00\x00\x02", BleFlags.WIFI_DIRECT_HOST))
    assert b1 != b2
    assert b1[6:] != b2[6:]


def test_match_trusted_device_succeeds_and_rejects_unknown() -> None:
    salt = b"\xaa\xbb\xcc\xdd"
    beacon = build_beacon("dev-bob-9999", salt, BleFlags.WIFI_DIRECT_CLIENT)
    assert match_trusted_device(beacon, ["dev-alice-1234", "dev-bob-9999"]) == "dev-bob-9999"
    assert match_trusted_device(beacon, ["dev-alice-1234", "dev-charlie"]) is None


def test_decode_beacon_rejects_invalid_length_and_version() -> None:
    with pytest.raises(BleProtocolError):
        decode_beacon(b"\x01\x00" + b"\x00" * 5)
    with pytest.raises(BleProtocolError):
        decode_beacon(b"\x02\x00" + b"\x00" * 12)


def test_handover_request_roundtrip_and_match() -> None:
    nonce = b"\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c"
    dev_hash = compute_device_id_hash("dev-alice-1234", nonce)
    req = BleHandoverRequest(
        version=BLE_PROTOCOL_VERSION,
        client_device_id_hash=dev_hash,
        nonce=nonce,
        client_flags=int(BleFlags.WIFI_DIRECT_CLIENT),
    )
    raw = encode_handover_request(req)
    assert len(raw) == BLE_HANDOVER_REQ_SIZE
    decoded = decode_handover_request(raw)
    assert decoded == req
    assert match_handover_requester(decoded, ["dev-bob", "dev-alice-1234"]) == "dev-alice-1234"
    assert match_handover_requester(decoded, ["dev-bob"]) is None


def test_handover_rate_limiter_enforces_cooldown() -> None:
    limiter = BleHandoverRateLimiter(cooldown_seconds=10.0)
    assert limiter.allow("dev-a", 100.0) is True
    assert limiter.allow("dev-a", 105.0) is False
    assert limiter.allow("dev-b", 105.0) is True
    assert limiter.allow("dev-a", 110.0) is True


def test_beacon_validation_rejects_bad_fields() -> None:
    with pytest.raises(BleProtocolError):
        BleBeacon(version=1, flags=BleFlags.NONE, rotating_salt=b"123", device_id_hash=b"12345678")
    with pytest.raises(BleProtocolError):
        compute_device_id_hash("", b"1234")
