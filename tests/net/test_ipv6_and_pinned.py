"""Kiểm thử Pha 1: hỗ trợ IPv6 cục bộ, dual-stack Listener và địa chỉ ghim xuyên subnet."""

from __future__ import annotations

import asyncio
import datetime
import socket

import pytest

from teleport.app.devices import parse_manual_address
from teleport.core.discovery import filter_addresses
from teleport.core.links import check_endpoint, format_host_port, is_saveable
from teleport.core.messages import PROTOCOL_VERSION, Hello
from teleport.net.connection import Listener, open_control
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem
from teleport.trust.store import MAX_PINNED_ADDRESSES, TrustStore


def test_ipv6_check_endpoint_and_saveable():
    assert check_endpoint("fd00::1", 47474) == ("fd00::1", 47474)
    assert check_endpoint("fe80::1%eth0", 47474) == ("fe80::1%eth0", 47474)
    assert check_endpoint("::1", 47474) == ("::1", 47474)
    assert format_host_port("fd00::1", 47474) == "[fd00::1]:47474"
    assert format_host_port("192.168.1.5", 47474) == "192.168.1.5:47474"

    assert is_saveable("fd00::1") is True
    assert is_saveable("fe80::1%eth0") is True
    assert is_saveable("::1") is True
    assert is_saveable("2606:4700:4700::1111") is False

    for bad in ("::", "ff02::1", "::ffff:192.168.1.1", "fd00::1%eth0", "192.168.1.1%eth0"):
        with pytest.raises(ValueError):
            check_endpoint(bad, 47474)


def test_discovery_filter_addresses_supports_ipv6_ula():
    result = filter_addresses(
        ["fd12:3456::2", "10.0.0.5", "::1", "fe80::1", "2001:db8::1", "2606:4700:4700::1111", "fd12:3456::1"],
        lan_only=True,
    )
    assert result == ("10.0.0.5", "fd12:3456::1", "fd12:3456::2")


def test_parse_manual_address_ipv6():
    assert parse_manual_address("[fd00::1]:5555") == ("fd00::1", 5555)
    assert parse_manual_address("fd00::1") == ("fd00::1", 47474)
    assert parse_manual_address("[fe80::1%eth0]:47474") == ("fe80::1%eth0", 47474)
    assert parse_manual_address("fe80::1%12") == ("fe80::1%12", 47474)
    assert parse_manual_address("[::1]:12345") == ("::1", 12345)


def test_trust_store_pinned_addresses_roundtrip(tmp_path):
    store = TrustStore.load(tmp_path)
    peer_id = load_or_create_identity(tmp_path / "peer_id")
    peer = peer_cert_from_pem(peer_id.cert_pem())
    now = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    store.add(peer, "NAS", now=now)

    updated = store.add_pinned_address(peer.device_id, "10.10.20.5", 47474)
    assert updated.pinned_addresses == (("10.10.20.5", 47474),)
    updated = store.add_pinned_address(peer.device_id, "fd00:10::5", 47474)
    assert updated.pinned_addresses == (("10.10.20.5", 47474), ("fd00:10::5", 47474))

    reloaded = TrustStore.load(tmp_path)
    dev = reloaded.get(peer.device_id)
    assert dev is not None
    assert dev.pinned_addresses == (("10.10.20.5", 47474), ("fd00:10::5", 47474))

    reloaded.remove_pinned_address(peer.device_id, "10.10.20.5", 47474)
    assert reloaded.get(peer.device_id).pinned_addresses == (("fd00:10::5", 47474),)

    with pytest.raises(ValueError):
        reloaded.set_pinned_addresses(
            peer.device_id, [(f"10.0.0.{i}", 47474) for i in range(1, MAX_PINNED_ADDRESSES + 2)]
        )


@pytest.mark.skipif(not socket.has_ipv6, reason="Hệ điều hành không bật IPv6")
async def test_listener_and_client_over_ipv6_loopback(tmp_path):
    server_id = load_or_create_identity(tmp_path / "srv")
    client_id = load_or_create_identity(tmp_path / "cli")
    server_hello = Hello(
        protocol=PROTOCOL_VERSION, device_id=server_id.device_id, name="Srv", os="linux", app_version="1.17.0"
    )
    client_hello = Hello(
        protocol=PROTOCOL_VERSION, device_id=client_id.device_id, name="Cli", os="linux", app_version="1.17.0"
    )

    accepted = asyncio.Event()

    async def on_conn(conn):
        accepted.set()
        await asyncio.sleep(0.05)

    listener = Listener(
        server_id,
        server_hello,
        [client_id.cert_pem()],
        lambda fp: fp == client_id.fingerprint,
        on_conn,
    )
    try:
        try:
            port = await listener.start("::1", 0)
        except OSError:
            pytest.skip("Không bind được ::1 trên máy này")
        conn = await open_control(["::1"], port, client_id, client_hello, server_id.cert_pem())
        try:
            await asyncio.wait_for(accepted.wait(), timeout=2.0)
            assert conn.peer.address == "::1"
        finally:
            await conn.close()
    finally:
        await listener.close()
