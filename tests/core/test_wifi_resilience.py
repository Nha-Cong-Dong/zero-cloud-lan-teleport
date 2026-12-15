"""Kiểm thử khả năng chống treo Wi-Fi tầng core (Pha 6): keepalive chủ động, RTT EWMA, ưu tiên dây LAN."""

from __future__ import annotations

import math

import pytest

from teleport.core.discovery import (
    InterfaceAddress,
    is_wifi_interface,
    rank_peer_addresses,
    select_local_addresses,
)
from teleport.core.keepalive import (
    ACTIVE_DEAD_AFTER,
    ACTIVE_PING_INTERVAL,
    DEAD_AFTER,
    PING_INTERVAL,
    PROBE_DEAD_AFTER,
    Keepalive,
    KeepaliveAction,
)


def test_keepalive_dynamic_active_intervals_and_revert():
    ka = Keepalive(0.0)
    assert ka.poll(5.0) is KeepaliveAction.NONE
    # Chuyển sang chế độ truyền file (4 s / 12 s): mốc 5 s đã vượt 4 s → gửi ping ngay
    ka.set_intervals(5.0, ping_interval=ACTIVE_PING_INTERVAL, dead_after=ACTIVE_DEAD_AFTER)
    assert ka.poll(5.0) is KeepaliveAction.SEND_PING
    assert ka.next_wakeup() == pytest.approx(9.0)
    # Không nhận gì tới 12 s → DEAD (thay vì đợi 30 s)
    assert ka.poll(12.0) is KeepaliveAction.DEAD
    assert ka.dead
    assert ka.next_wakeup() == math.inf

    # Trở lại rảnh trước khi chết: dùng lại 10 s / 30 s
    ka2 = Keepalive(0.0)
    ka2.set_intervals(2.0, ping_interval=ACTIVE_PING_INTERVAL, dead_after=ACTIVE_DEAD_AFTER)
    ka2.received(3.0)
    ka2.set_intervals(3.0, ping_interval=PING_INTERVAL, dead_after=DEAD_AFTER)
    assert ka2.poll(15.0) is KeepaliveAction.SEND_PING
    assert not ka2.dead
    assert ka2.poll(33.0) is KeepaliveAction.DEAD


def test_keepalive_probe_now_triggers_immediate_ping_and_short_deadline():
    ka = Keepalive(0.0)
    ka.probe_now(2.0, deadline_after=PROBE_DEAD_AFTER)
    assert ka.next_wakeup() == pytest.approx(2.0)
    assert ka.poll(2.0) is KeepaliveAction.SEND_PING
    # Im lặng tới 6.0 s (2 + 4) → DEAD ngay
    assert ka.next_wakeup() == pytest.approx(6.0)
    assert ka.poll(5.9) is KeepaliveAction.NONE
    assert ka.poll(6.0) is KeepaliveAction.DEAD

    # Có byte trả về trước hạn thăm dò → gỡ hạn ngắn, sống bình thường
    ka2 = Keepalive(0.0)
    ka2.probe_now(2.0, deadline_after=PROBE_DEAD_AFTER)
    assert ka2.poll(2.0) is KeepaliveAction.SEND_PING
    ka2.received(2.5)
    assert ka2.poll(7.0) is KeepaliveAction.NONE
    assert not ka2.dead


def test_keepalive_rtt_ewma():
    ka = Keepalive(0.0)
    assert ka.rtt_ms is None
    assert ka.record_rtt(10.0) == pytest.approx(10.0)
    # 0.25 * 20 + 0.75 * 10 = 12.5
    assert ka.record_rtt(20.0) == pytest.approx(12.5)
    assert ka.rtt_ms == pytest.approx(12.5)
    with pytest.raises(ValueError):
        ka.record_rtt(-1.0)
    with pytest.raises(TypeError):
        ka.record_rtt(True)  # type: ignore[arg-type]


def test_wifi_detection_and_wired_ethernet_priority():
    assert is_wifi_interface(("Intel(R) Wi-Fi 6 AX201",))
    assert is_wifi_interface(("wlan0",))
    assert is_wifi_interface(("wlp3s0",))
    assert not is_wifi_interface(("Ethernet", "Realtek PCIe GbE"))
    assert not is_wifi_interface(("eth0",))

    # Không có preferred: card dây (IP lớn hơn) vẫn đứng trước Wi-Fi (IP nhỏ hơn)
    wifi = InterfaceAddress("10.0.0.10", ("Wi-Fi", "Intel Wireless"))
    eth = InterfaceAddress("192.168.1.50", ("Ethernet", "Realtek GbE"))
    assert select_local_addresses([wifi, eth]) == ("192.168.1.50", "10.0.0.10")
    # Có preferred rõ ràng: preferred luôn đứng đầu
    assert select_local_addresses([wifi, eth], preferred="10.0.0.10") == ("10.0.0.10", "192.168.1.50")

    # Xếp hạng địa chỉ peer theo /24 dây LAN
    ranked, has_pref = rank_peer_addresses(("10.0.0.22", "192.168.1.88"), ("192.168.1.50",))
    assert ranked == ("192.168.1.88", "10.0.0.22")
    assert has_pref is True
    # Toàn bộ cùng nhóm → không đổi thứ tự, False
    same, pref_same = rank_peer_addresses(("10.0.0.22", "10.0.0.23"), ("192.168.1.50",))
    assert same == ("10.0.0.22", "10.0.0.23")
    assert pref_same is False
