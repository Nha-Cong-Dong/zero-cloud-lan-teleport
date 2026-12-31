"""Unit test sans-IO cho `teleport.core.direct_link`."""

from __future__ import annotations

import pytest

from teleport.core.direct_link import (
    ConnectClientAction,
    DirectEndpoint,
    DirectLinkError,
    DirectLinkPhase,
    DirectLinkRole,
    DirectLinkSession,
    DisconnectClientAction,
    StartHostAction,
    StopHostAction,
    decode_direct_uri,
    encode_direct_uri,
)


def _sample_endpoint(**overrides: object) -> DirectEndpoint:
    data: dict[str, object] = {
        "ssid": "DIRECT-ZP-Teleport 5G",
        "passphrase": "pass-word-1234",
        "ipv4": "192.168.49.1",
        "port": 47474,
        "device_id_prefix": "a1b2c3d4",
        "cert_fingerprint_prefix": "0123456789abcdef",
        "bssid": "AA:BB:CC:DD:EE:FF",
        "expires_at": 1700000120.0,
    }
    data.update(overrides)
    return DirectEndpoint(**data)  # type: ignore[arg-type]


def test_direct_uri_roundtrip_and_normalization() -> None:
    ep = _sample_endpoint()
    assert ep.bssid == "aa:bb:cc:dd:ee:ff"

    uri = encode_direct_uri(ep)
    assert uri.startswith("teleport-direct://v1?")
    assert "DIRECT-ZP-Teleport%205G" in uri

    decoded = decode_direct_uri(uri)
    assert decoded == ep


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"ssid": ""},
        {"ssid": "a" * 33},
        {"ssid": "bad\nssid"},
        {"passphrase": "short"},
        {"passphrase": "p" * 64},
        {"passphrase": "tiếng việt"},
        {"ipv4": "8.8.8.8"},
        {"ipv4": "127.0.0.1"},
        {"ipv4": "not-an-ip"},
        {"port": 0},
        {"port": 70000},
        {"device_id_prefix": "1234"},
        {"cert_fingerprint_prefix": "abcd"},
        {"bssid": "zz:bb:cc:dd:ee:ff"},
        {"expires_at": -1.0},
    ],
)
def test_direct_endpoint_validation_rejects_invalid_values(bad_kwargs: dict[str, object]) -> None:
    with pytest.raises(DirectLinkError):
        _sample_endpoint(**bad_kwargs)


def test_decode_direct_uri_rejects_malformed() -> None:
    with pytest.raises(DirectLinkError):
        decode_direct_uri("https://example.com/?s=a&p=12345678&h=192.168.1.1&n=47474")
    with pytest.raises(DirectLinkError):
        decode_direct_uri("teleport-direct://v2?s=a&p=12345678&h=192.168.1.1&n=47474")
    with pytest.raises(DirectLinkError):
        decode_direct_uri("teleport-direct://v1?s=a&s=b&p=12345678&h=192.168.1.1&n=47474")
    with pytest.raises(DirectLinkError):
        decode_direct_uri("teleport-direct://v1?s=a&p=12345678&h=192.168.1.1")


def test_host_session_lifecycle_and_idle_timeout() -> None:
    session = DirectLinkSession()
    assert session.phase is DirectLinkPhase.IDLE
    assert session.role is DirectLinkRole.NONE

    actions = session.start_host(now=100.0, idle_timeout=120.0)
    assert actions == [StartHostAction()]
    assert session.phase is DirectLinkPhase.STARTING_HOST

    ep = _sample_endpoint()
    assert session.host_started(ep, now=102.0) == []
    assert session.phase is DirectLinkPhase.HOSTING
    assert session.endpoint == ep
    assert session.next_deadline() == 222.0

    # Chưa hết hạn
    assert session.tick(now=221.9) == []
    # Peer kết nối -> tắt đếm ngược
    assert session.peer_connected() == []
    assert session.phase is DirectLinkPhase.ACTIVE
    assert session.next_deadline() is None
    assert session.tick(now=500.0) == []

    # Peer ngắt -> đếm lại idle timeout
    assert session.peer_disconnected(now=510.0) == []
    assert session.phase is DirectLinkPhase.HOSTING
    assert session.next_deadline() == 630.0

    # Hết hạn idle -> tự tắt Host
    assert session.tick(now=630.0) == [StopHostAction(reason="timeout")]
    assert session.phase is DirectLinkPhase.TEARING_DOWN
    session.stopped()
    assert session.phase is DirectLinkPhase.IDLE
    assert session.endpoint is None


def test_client_session_lifecycle_and_timeout() -> None:
    session = DirectLinkSession()
    ep = _sample_endpoint()
    actions = session.start_client(ep, now=10.0, connect_timeout=20.0)
    assert actions == [ConnectClientAction(endpoint=ep)]
    assert session.phase is DirectLinkPhase.CONNECTING_CLIENT
    assert session.next_deadline() == 30.0

    # Hết hạn kết nối
    assert session.tick(now=30.0) == [DisconnectClientAction(reason="timeout")]
    assert session.phase is DirectLinkPhase.TEARING_DOWN
    session.stopped()
    assert session.phase is DirectLinkPhase.IDLE
