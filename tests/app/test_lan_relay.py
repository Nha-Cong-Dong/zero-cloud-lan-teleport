"""Kiểm thử chuyển tiếp nhiều chặng mã hóa đầu-cuối (Multi-hop LAN Relay, protocol = 2)."""

from __future__ import annotations

import hashlib
import os

import pytest

from teleport.app.relay import LanRelayBroker, RelayPeerEndpoint
from teleport.core.relay import (
    RelayBufferFullError,
    RelayCryptoError,
    RelayEnvelope,
    RelayError,
    derive_e2e_relay_key,
    open_relay_envelope,
)


@pytest.mark.asyncio
async def test_three_node_lan_relay_e2e_file_and_message_blind_relay() -> None:
    """Mô phỏng 3 nút A ↔ Relay ↔ B: Relay không đọc được payload nhưng A truyền tới B trọn vẹn."""
    fp_a = "aa" * 32
    fp_b = "bb" * 32
    fp_relay = "cc" * 32

    node_a = RelayPeerEndpoint(device_id="dev-a", fingerprint_hex=fp_a)
    node_b = RelayPeerEndpoint(device_id="dev-b", fingerprint_hex=fp_b)
    relay = LanRelayBroker(
        self_device_id="dev-relay",
        trusted_device_ids={"dev-a", "dev-b"},
    )

    observed_by_relay: list[RelayEnvelope] = []
    received_on_b = bytearray()

    async def deliver_to_b(env: RelayEnvelope) -> None:
        observed_by_relay.append(env)
        chunk = node_b.unpack_envelope(env, src_fingerprint_hex=fp_a)
        received_on_b.extend(chunk)

    relay.register_peer_sink("dev-b", deliver_to_b)

    # 1. Gửi tin nhắn văn bản + tệp nhị phân 600 KiB chia thành nhiều mảnh 128 KiB.
    secret_marker = b"BI-MAT-TUYET-DOI-ZCL-TELEPORT-2026"
    payload = secret_marker + os.urandom(600 * 1024)
    envelopes = node_a.pack_chunks(
        route_id="route-ab-01",
        dst_device_id="dev-b",
        dst_fingerprint_hex=fp_b,
        data=payload,
        chunk_size=128 * 1024,
        hop_limit=3,
    )
    assert len(envelopes) == 5

    for env in envelopes:
        delivered = await relay.handle_incoming(env)
        assert delivered is True

    # 2. B nhận trọn vẹn khớp SHA-256 100%, bộ đệm RAM của Relay xả về 0.
    assert hashlib.sha256(bytes(received_on_b)).digest() == hashlib.sha256(payload).digest()
    assert relay.buffered_bytes == 0

    # 3. Chứng minh Relay bị mù: không có plaintext trong ciphertext và dùng khóa của Relay giải mã thất bại.
    relay_guess_key = derive_e2e_relay_key(fp_relay, fp_a, "route-ab-01")
    for env in observed_by_relay:
        assert env.hop_limit == 2
        assert secret_marker not in env.ciphertext
        with pytest.raises(RelayCryptoError):
            open_relay_envelope(env, e2e_key=relay_guess_key)


@pytest.mark.asyncio
async def test_relay_tamper_detection_hop_limit_trust_and_ram_cap() -> None:
    """Chặn sửa payload, chặn vòng lặp hop_limit, từ chối máy lạ và giữ trần RAM."""
    fp_a = "11" * 32
    fp_b = "22" * 32
    node_a = RelayPeerEndpoint(device_id="dev-a", fingerprint_hex=fp_a)
    node_b = RelayPeerEndpoint(device_id="dev-b", fingerprint_hex=fp_b)

    # 1. Nếu nút trung gian sửa 1 byte ciphertext -> bên nhận B phát hiện ngay.
    env = node_a.pack_chunks(
        route_id="r-tamper",
        dst_device_id="dev-b",
        dst_fingerprint_hex=fp_b,
        data=b"tin nhan goc",
    )[0]
    tampered_ct = bytearray(env.ciphertext)
    tampered_ct[0] ^= 0xFF
    tampered = RelayEnvelope(
        route_id=env.route_id,
        src_device_id=env.src_device_id,
        dst_device_id=env.dst_device_id,
        hop_limit=env.hop_limit - 1,
        seq=env.seq,
        nonce=env.nonce,
        ciphertext=bytes(tampered_ct),
    )
    with pytest.raises(RelayCryptoError):
        node_b.unpack_envelope(tampered, src_fingerprint_hex=fp_a)

    # 2. Chặn máy lạ và chặn hết hop_limit.
    relay = LanRelayBroker(
        self_device_id="dev-relay",
        trusted_device_ids={"dev-a", "dev-b"},
        max_total_bytes=4096,
        max_route_bytes=4096,
    )
    stranger_env = RelayEnvelope(
        route_id="r-x",
        src_device_id="dev-stranger",
        dst_device_id="dev-b",
        hop_limit=2,
        seq=0,
        nonce=env.nonce,
        ciphertext=env.ciphertext,
    )
    with pytest.raises(RelayError):
        await relay.handle_incoming(stranger_env)

    low_hop = node_a.pack_chunks(
        route_id="r-hop",
        dst_device_id="dev-b",
        dst_fingerprint_hex=fp_b,
        data=b"abc",
        hop_limit=1,
    )[0]
    with pytest.raises(RelayError):
        await relay.handle_incoming(low_hop)

    # 3. Trần RAM: B chưa nối -> khung nằm trong RAM, vượt max_total_bytes thì ném lỗi.
    big_envs = node_a.pack_chunks(
        route_id="r-ram",
        dst_device_id="dev-b",
        dst_fingerprint_hex=fp_b,
        data=b"x" * 6000,
        chunk_size=2500,
    )
    assert await relay.handle_incoming(big_envs[0]) is False
    with pytest.raises(RelayBufferFullError):
        await relay.handle_incoming(big_envs[1])
