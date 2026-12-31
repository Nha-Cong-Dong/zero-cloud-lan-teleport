"""Chẩn đoán nguyên nhân không kết nối được trong mạng nội bộ (sans-IO).

Giúp tầng `app`/`ui` phân biệt rõ giữa mạng bật cô lập thiết bị (AP Isolation: mDNS thấy
nhau trên cùng mạng Wi-Fi nhưng TCP không nối được), tường lửa cục bộ chặn, hoặc hai máy
không ở cùng mạng LAN. Module thuần logic: không mở socket, không gọi I/O.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Sequence
from enum import StrEnum

from teleport.core.links import ConnectResult


class NetworkDiagnosis(StrEnum):
    """Kết quả chẩn đoán lỗi kết nối mạng nội bộ."""

    NONE = "none"
    AP_ISOLATION_SUSPECTED = "ap_isolation_suspected"
    NO_COMMON_NETWORK = "no_common_network"
    FIREWALL_SUSPECTED = "firewall_suspected"


def _ipv4_prefix24(raw: str) -> tuple[int, int, int] | None:
    try:
        addr = ipaddress.IPv4Address(raw)
    except ValueError:
        return None
    if addr.is_loopback or addr.is_link_local or addr.is_multicast:
        return None
    octets = addr.packed
    return (octets[0], octets[1], octets[2])


def diagnose_connect_failure(
    *,
    seen_via_mdns: bool,
    result: ConnectResult,
    local_addresses: Sequence[str],
    peer_addresses: Sequence[str],
    local_usb_ips: Sequence[str] = (),
    local_wired_ips: Sequence[str] = (),
    firewall_blocked: bool = False,
) -> NetworkDiagnosis:
    """Phân loại nguyên nhân thất bại khi mở kết nối điều khiển tới một thiết bị.

    Quy tắc:
    1. Chỉ chẩn đoán mạng cho lỗi `ConnectResult.UNREACHABLE`.
    2. Không có IP nội bộ nào trên máy này -> `NO_COMMON_NETWORK`.
    3. Tường lửa cục bộ đang chặn cổng nghe -> `FIREWALL_SUSPECTED`.
    4. Đã thấy thiết bị qua mDNS trên cùng `/24` Wi-Fi (không phải USB hay dây Ethernet)
       nhưng TCP không chạm được -> `AP_ISOLATION_SUSPECTED`.
    5. Có danh sách địa chỉ đích nhưng không địa chỉ nào cùng `/24` với máy này ->
       `NO_COMMON_NETWORK`.
    """
    if result is not ConnectResult.UNREACHABLE:
        return NetworkDiagnosis.NONE

    local_prefixes = {p for ip in local_addresses if (p := _ipv4_prefix24(ip)) is not None}
    if not local_prefixes:
        return NetworkDiagnosis.NO_COMMON_NETWORK

    if firewall_blocked:
        return NetworkDiagnosis.FIREWALL_SUSPECTED

    peer_prefixes = {p for ip in peer_addresses if (p := _ipv4_prefix24(ip)) is not None}
    if not peer_prefixes:
        return NetworkDiagnosis.NONE

    shared_prefixes = local_prefixes & peer_prefixes
    if not shared_prefixes:
        return NetworkDiagnosis.NO_COMMON_NETWORK

    if seen_via_mdns:
        wired_or_usb = {
            p for ip in (*local_usb_ips, *local_wired_ips) if (p := _ipv4_prefix24(ip)) is not None
        }
        # Nếu hai máy thấy nhau qua mDNS trên subnet Wi-Fi (không nằm trên cáp USB/dây LAN)
        # mà mọi kết nối TCP đều UNREACHABLE, dấu hiệu rất mạnh của AP Isolation.
        if any(prefix not in wired_or_usb for prefix in shared_prefixes):
            return NetworkDiagnosis.AP_ISOLATION_SUSPECTED

    return NetworkDiagnosis.NONE
