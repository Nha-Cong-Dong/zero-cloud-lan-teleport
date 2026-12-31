"""Kiểm thử Pha 2: đàm phán `protocol = 2`, khám phá ẩn danh TXT và truyền tiếp 3 nút E2E."""

from __future__ import annotations

import asyncio

from teleport.app.node import Node
from teleport.core.discovery import build_stealth_txt, parse_stealth_txt
from teleport.core.messages import (
    CAPABILITY_RELAY_V2,
    CAPABILITY_STEALTH_V2,
    PROTOCOL_VERSION,
    PROTOCOL_VERSION_V2,
    SUPPORTED_PROTOCOLS,
    RelayFrame,
    RelayPeers,
    RelayStatus,
    negotiate_protocol,
    parse_message,
    to_dict,
)
from teleport.core.stealth_discovery import (
    TrustedBeaconPeer,
    epoch_for_timestamp,
    generate_outbound_beacons,
    resolve_incoming_beacon,
)
from teleport.trust.identity import load_or_create_identity, peer_cert_from_pem
from teleport.trust.store import TrustStore


def test_negotiate_protocol_backward_compatible():
    assert negotiate_protocol(SUPPORTED_PROTOCOLS, PROTOCOL_VERSION) == 1
    assert negotiate_protocol(SUPPORTED_PROTOCOLS, PROTOCOL_VERSION, (CAPABILITY_RELAY_V2,)) == 2
    assert negotiate_protocol(SUPPORTED_PROTOCOLS, PROTOCOL_VERSION, (CAPABILITY_STEALTH_V2,)) == 2
    assert negotiate_protocol(SUPPORTED_PROTOCOLS, PROTOCOL_VERSION_V2) == 2
    assert negotiate_protocol((1,), PROTOCOL_VERSION_V2) == 0
    assert negotiate_protocol(SUPPORTED_PROTOCOLS, 99) == 0


def test_relay_messages_roundtrip():
    id_a = "a" * 32
    id_b = "b" * 32
    for msg in (
        RelayPeers(peers=(id_a, id_b)),
        RelayFrame(
            route_id="route-1",
            src_device_id=id_a,
            dst_device_id=id_b,
            hop_limit=3,
            seq=0,
            nonce_b64="AAAAAAAAAAAAAAAA",
            ciphertext_b64="AQIDBAUGBwgJCgsMDQ4PEBESExQ=",
        ),
        RelayStatus(route_id="route-1", seq=0, code="route_unreachable"),
    ):
        wire = to_dict(msg)
        assert parse_message(wire) == msg


def test_stealth_discovery_txt_roundtrip():
    fp_a = "11" * 32
    fp_b = "22" * 32
    id_a = "a" * 32
    id_b = "b" * 32
    now = 1_700_000_000.0
    epoch = epoch_for_timestamp(now)
    outbound = generate_outbound_beacons(
        self_fp_hex=fp_a,
        trusted_peers=[TrustedBeaconPeer(device_id=id_b, fingerprint_hex=fp_b)],
        now_seconds=now,
    )
    txt = build_stealth_txt(epoch, list(outbound.values()))
    parsed = parse_stealth_txt(txt)
    assert parsed is not None
    parsed_epoch, tokens = parsed
    assert parsed_epoch == epoch
    assert len(tokens) == 1
    matched = resolve_incoming_beacon(
        token_hex=tokens[0],
        self_fp_hex=fp_b,
        trusted_peers=[TrustedBeaconPeer(device_id=id_a, fingerprint_hex=fp_a)],
        now_seconds=now + 60.0,
    )
    assert matched is not None
    assert matched.device_id == id_a


async def test_three_node_e2e_relay_through_trusted_bridge(tmp_path):
    """Mô phỏng A (VLAN 10) ↔ R (nút cầu nối, allow_relay=True) ↔ B (VLAN 20): A và B không nối trực tiếp."""
    dir_a, dir_r, dir_b = tmp_path / "a", tmp_path / "r", tmp_path / "b"
    id_a = load_or_create_identity(dir_a)
    id_r = load_or_create_identity(dir_r)
    id_b = load_or_create_identity(dir_b)

    # A tin R và B; B tin R và A; R tin A và B.
    store_a = TrustStore.load(dir_a)
    store_a.add(peer_cert_from_pem(id_r.cert_pem()), "Bridge")
    store_a.add(peer_cert_from_pem(id_b.cert_pem()), "NodeB")

    store_b = TrustStore.load(dir_b)
    store_b.add(peer_cert_from_pem(id_r.cert_pem()), "Bridge")
    store_b.add(peer_cert_from_pem(id_a.cert_pem()), "NodeA")

    store_r = TrustStore.load(dir_r)
    store_r.add(peer_cert_from_pem(id_a.cert_pem()), "NodeA")
    store_r.add(peer_cert_from_pem(id_b.cert_pem()), "NodeB")

    received_by_b: list[tuple[str, str, bytes]] = []
    got_payload = asyncio.Event()

    def on_b_payload(src: str, route_id: str, data: bytes) -> None:
        received_by_b.append((src, route_id, data))
        got_payload.set()

    node_r = Node(dir_r, host="127.0.0.1", port=0, allow_relay=True, auto_connect=False)
    node_a = Node(dir_a, host="127.0.0.1", port=0, auto_connect=False)
    node_b = Node(dir_b, host="127.0.0.1", port=0, auto_connect=False, on_relay_payload=on_b_payload)

    await node_r.start()
    await node_a.start()
    await node_b.start()
    try:
        assert node_r.port is not None
        # A và B đều chỉ kết nối tới cầu nối R (không nối trực tiếp nhau).
        res_a = await node_a.connect_address(id_r.device_id, "127.0.0.1", node_r.port)
        res_b = await node_b.connect_address(id_r.device_id, "127.0.0.1", node_r.port)
        assert res_a.name == "OK"
        assert res_b.name == "OK"

        # Đợi R quảng bá RelayPeers sang A.
        for _ in range(40):
            if id_b.device_id in node_a.relay_reachable_peers():
                break
            await asyncio.sleep(0.05)
        assert id_b.device_id in node_a.relay_reachable_peers()

        secret_msg = b"du-lieu-ma-hoa-dau-cuoi-xuyen-vlan-2026"
        chunks = await node_a.send_via_relay(id_b.device_id, "vlan-route-1", secret_msg)
        assert chunks == 1

        await asyncio.wait_for(got_payload.wait(), timeout=3.0)
        assert received_by_b == [(id_a.device_id, "vlan-route-1", secret_msg)]
    finally:
        await node_a.close()
        await node_b.close()
        await node_r.close()
