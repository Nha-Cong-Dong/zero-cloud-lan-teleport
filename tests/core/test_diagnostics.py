"""Kiểm thử phân loại đường truyền USB/P2P, ưu tiên địa chỉ và chẩn đoán AP Isolation."""

from __future__ import annotations

from teleport.core.diagnostics import NetworkDiagnosis, diagnose_connect_failure
from teleport.core.discovery import (
    InterfaceAddress,
    TransportKind,
    classify_interface,
    is_p2p_interface,
    is_usb_interface,
    rank_peer_addresses,
    select_local_addresses,
    usb_subnet_probe_targets,
)
from teleport.core.links import ConnectResult


def test_classify_usb_and_p2p_interfaces() -> None:
    assert is_usb_interface(("rndis0",))
    assert is_usb_interface(("Remote NDIS based Internet Sharing Device",))
    assert is_usb_interface(("Apple Mobile Device Ethernet",))
    assert classify_interface(("usb0",)) is TransportKind.USB
    assert classify_interface(("ncm0",)) is TransportKind.USB

    assert is_p2p_interface(("p2p-wlan0-0",))
    assert is_p2p_interface(("Microsoft Wi-Fi Direct Virtual Adapter",))
    assert classify_interface(("ap0",)) is TransportKind.P2P_WIFI

    assert classify_interface(("Ethernet",)) is TransportKind.WIRED
    assert classify_interface(("Wi-Fi",)) is TransportKind.WIFI
    assert classify_interface(("docker0",)) is TransportKind.OTHER


def test_select_local_addresses_prioritizes_usb_over_wired_and_wifi() -> None:
    interfaces = [
        InterfaceAddress("192.168.1.50", ("Wi-Fi",)),
        InterfaceAddress("192.168.49.1", ("p2p-wlan0-0",)),
        InterfaceAddress("10.0.0.10", ("Ethernet",)),
        InterfaceAddress("192.168.42.129", ("Remote NDIS based Internet Sharing Device",)),
    ]
    selected = select_local_addresses(interfaces, preferred=None)
    assert selected == ("192.168.42.129", "10.0.0.10", "192.168.49.1", "192.168.1.50")


def test_rank_peer_addresses_prefers_usb_then_wired_then_wifi() -> None:
    peer_addrs = ("192.168.1.20", "10.0.0.20", "192.168.42.1")
    ranked, prioritized = rank_peer_addresses(
        peer_addrs,
        local_wired_ips=("10.0.0.10",),
        local_usb_ips=("192.168.42.129",),
    )
    assert prioritized is True
    assert ranked == ("192.168.42.1", "10.0.0.20", "192.168.1.20")


def test_usb_subnet_probe_targets_excludes_self_and_returns_gateway_first() -> None:
    targets = usb_subnet_probe_targets(("192.168.42.129",))
    assert targets[0] == "192.168.42.1"
    assert "192.168.42.129" not in targets
    assert usb_subnet_probe_targets(("192.168.42.1",))[0] == "192.168.42.129"
    assert usb_subnet_probe_targets(("192.168.42.129",), limit=1) == ("192.168.42.1",)
    assert usb_subnet_probe_targets(("127.0.0.1", "169.254.1.2")) == ()


def test_diagnose_connect_failure_ap_isolation() -> None:
    diag = diagnose_connect_failure(
        seen_via_mdns=True,
        result=ConnectResult.UNREACHABLE,
        local_addresses=("192.168.1.10",),
        peer_addresses=("192.168.1.25",),
        local_usb_ips=(),
        local_wired_ips=(),
    )
    assert diag is NetworkDiagnosis.AP_ISOLATION_SUSPECTED


def test_diagnose_connect_failure_wired_not_marked_as_ap_isolation() -> None:
    diag = diagnose_connect_failure(
        seen_via_mdns=True,
        result=ConnectResult.UNREACHABLE,
        local_addresses=("10.0.0.10",),
        peer_addresses=("10.0.0.25",),
        local_wired_ips=("10.0.0.10",),
    )
    assert diag is NetworkDiagnosis.NONE


def test_diagnose_connect_failure_no_common_network_and_firewall() -> None:
    assert (
        diagnose_connect_failure(
            seen_via_mdns=False,
            result=ConnectResult.UNREACHABLE,
            local_addresses=(),
            peer_addresses=("192.168.1.25",),
        )
        is NetworkDiagnosis.NO_COMMON_NETWORK
    )
    assert (
        diagnose_connect_failure(
            seen_via_mdns=False,
            result=ConnectResult.UNREACHABLE,
            local_addresses=("192.168.1.10",),
            peer_addresses=("10.0.0.25",),
        )
        is NetworkDiagnosis.NO_COMMON_NETWORK
    )
    assert (
        diagnose_connect_failure(
            seen_via_mdns=True,
            result=ConnectResult.UNREACHABLE,
            local_addresses=("192.168.1.10",),
            peer_addresses=("192.168.1.25",),
            firewall_blocked=True,
        )
        is NetworkDiagnosis.FIREWALL_SUSPECTED
    )
    assert (
        diagnose_connect_failure(
            seen_via_mdns=True,
            result=ConnectResult.REJECTED,
            local_addresses=("192.168.1.10",),
            peer_addresses=("192.168.1.25",),
        )
        is NetworkDiagnosis.NONE
    )
