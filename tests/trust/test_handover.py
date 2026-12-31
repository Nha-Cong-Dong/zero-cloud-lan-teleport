"""Unit test cho `teleport.trust.handover`."""

from __future__ import annotations

import pytest

from teleport.core.direct_link import DirectEndpoint
from teleport.trust.handover import (
    HandoverError,
    derive_handover_key,
    fingerprint_prefix,
    generate_handover_key,
    matches_fingerprint_prefix,
    open_direct_endpoint,
    seal_direct_endpoint,
)


def _endpoint() -> DirectEndpoint:
    return DirectEndpoint(
        ssid="DIRECT-ZCL-01",
        passphrase="secret-passphrase-99",
        ipv4="192.168.43.1",
        port=47474,
        device_id_prefix="deadbeef",
        cert_fingerprint_prefix="0123456789abcdef",
    )


def test_seal_and_open_roundtrip_and_no_plaintext_leak() -> None:
    key = generate_handover_key()
    ep = _endpoint()
    blob = seal_direct_endpoint(ep, key, aad=b"peer-1")

    assert b"DIRECT-ZCL-01" not in blob
    assert b"secret-passphrase-99" not in blob
    assert open_direct_endpoint(blob, key, aad=b"peer-1") == ep


def test_open_rejects_wrong_key_aad_or_tampered_blob() -> None:
    key = derive_handover_key(b"shared-secret-bytes", salt=b"12345678")
    other_key = derive_handover_key(b"other-secret-bytes", salt=b"12345678")
    blob = seal_direct_endpoint(_endpoint(), key, aad=b"ctx")

    with pytest.raises(HandoverError):
        open_direct_endpoint(blob, other_key, aad=b"ctx")
    with pytest.raises(HandoverError):
        open_direct_endpoint(blob, key, aad=b"wrong-ctx")

    tampered = bytearray(blob)
    tampered[-1] ^= 0xFF
    with pytest.raises(HandoverError):
        open_direct_endpoint(bytes(tampered), key, aad=b"ctx")


def test_fingerprint_prefix_matching() -> None:
    full = "01:23:45:67:89:AB:CD:EF:11:22:33:44:55:66:77:88:99:aa:bb:cc:dd:ee:ff:00:11:22:33:44:55:66:77:88"
    prefix = fingerprint_prefix(full)
    assert prefix == "0123456789abcdef"
    assert matches_fingerprint_prefix(full, prefix)
    assert not matches_fingerprint_prefix(full, "0123456789abcdee")
    assert not matches_fingerprint_prefix(full, "012345")
