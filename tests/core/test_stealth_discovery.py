"""Kiểm thử khám phá ẩn danh xoay định danh theo chu kỳ (protocol = 2)."""

from __future__ import annotations

import json
from pathlib import Path

from teleport.core.stealth_discovery import (
    EPOCH_SECONDS,
    TrustedBeaconPeer,
    compute_beacon_token,
    derive_pair_beacon_key,
    generate_outbound_beacons,
    resolve_incoming_beacon,
)

VECTOR_PATH = Path(__file__).resolve().parents[1] / "vectors" / "protocol_v2" / "stealth_discovery.json"


def test_stealth_discovery_vectors_match() -> None:
    data = json.loads(VECTOR_PATH.read_text(encoding="utf-8"))
    assert derive_pair_beacon_key(data["fp_a"], data["fp_b"]).hex() == data["pair_key_ab_hex"]
    # Khóa cặp đối xứng theo thứ tự A/B.
    assert derive_pair_beacon_key(data["fp_b"], data["fp_a"]).hex() == data["pair_key_ab_hex"]

    tokens = set()
    for case in data["cases"]:
        actual = compute_beacon_token(
            sender_fp_hex=case["sender_fp"],
            receiver_fp_hex=case["receiver_fp"],
            epoch=case["epoch"],
        )
        assert actual == case["token_hex"], case["name"]
        tokens.add(actual)
    # Các chu kỳ / chiều khác nhau cho token khác nhau (không liên kết được).
    assert len(tokens) == len(data["cases"])


def test_stealth_discovery_resolve_with_clock_skew_and_reject_stranger() -> None:
    fp_a = "11" * 32
    fp_b = "22" * 32
    fp_stranger = "99" * 32
    base_time = 1000 * EPOCH_SECONDS + 42

    beacons = generate_outbound_beacons(
        self_fp_hex=fp_a,
        trusted_peers=[TrustedBeaconPeer(device_id="dev-b", fingerprint_hex=fp_b)],
        now_seconds=base_time,
    )
    token_from_a = beacons["dev-b"]

    # B nhận diện được A dù đồng hồ lệch +1 chu kỳ (300 giây) hoặc -1 chu kỳ.
    trusted_on_b = [TrustedBeaconPeer(device_id="dev-a", fingerprint_hex=fp_a)]
    for delta in (-EPOCH_SECONDS, 0, EPOCH_SECONDS):
        matched = resolve_incoming_beacon(
            token_hex=token_from_a,
            self_fp_hex=fp_b,
            trusted_peers=trusted_on_b,
            now_seconds=base_time + delta,
        )
        assert matched is not None
        assert matched.device_id == "dev-a"
        assert matched.epoch == 1000

    # Lệch quá 2 chu kỳ bị từ chối.
    assert (
        resolve_incoming_beacon(
            token_hex=token_from_a,
            self_fp_hex=fp_b,
            trusted_peers=trusted_on_b,
            now_seconds=base_time + 2 * EPOCH_SECONDS,
        )
        is None
    )

    # Máy lạ (không có trong danh sách tin cậy) không thể khớp được.
    assert (
        resolve_incoming_beacon(
            token_hex=token_from_a,
            self_fp_hex=fp_stranger,
            trusted_peers=[TrustedBeaconPeer(device_id="dev-a", fingerprint_hex=fp_a)],
            now_seconds=base_time,
        )
        is None
    )
