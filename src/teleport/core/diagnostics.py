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


def _subnet_prefix(ip: str) -> tuple[int, bytes] | None:
    """Trích tiền tố subnet (`/24` cho IPv4, `/64` cho IPv6) dùng so sánh cùng mạng LAN."""
    raw = ip.split("%", 1)[0] if "%" in ip else ip
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv4Address):
        if addr.is_loopback or addr.is_link_local or addr.is_multicast:
            return None
        return (4, addr.packed[:3])
    if addr.ipv4_mapped is not None:
        v4 = addr.ipv4_mapped
        if v4.is_loopback or v4.is_link_local or v4.is_multicast:
            return None
        return (4, v4.packed[:3])
    if addr.is_loopback or addr.is_multicast or addr.is_unspecified:
        return None
    return (6, addr.packed[:8])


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
    4. Đã thấy thiết bị qua mDNS trên cùng subnet (`/24` IPv4 hoặc `/64` IPv6) Wi-Fi
       (không phải USB hay dây Ethernet) nhưng TCP không chạm được -> `AP_ISOLATION_SUSPECTED`.
    5. Có danh sách địa chỉ đích nhưng không địa chỉ nào cùng subnet với máy này ->
       `NO_COMMON_NETWORK`.
    """
    if result is not ConnectResult.UNREACHABLE:
        return NetworkDiagnosis.NONE

    local_prefixes = {p for ip in local_addresses if (p := _subnet_prefix(ip)) is not None}
    if not local_prefixes:
        return NetworkDiagnosis.NO_COMMON_NETWORK

    if firewall_blocked:
        return NetworkDiagnosis.FIREWALL_SUSPECTED

    peer_prefixes = {p for ip in peer_addresses if (p := _subnet_prefix(ip)) is not None}
    if not peer_prefixes:
        return NetworkDiagnosis.NONE

    shared_prefixes = local_prefixes & peer_prefixes
    if not shared_prefixes:
        return NetworkDiagnosis.NO_COMMON_NETWORK

    if seen_via_mdns:
        wired_or_usb = {
            p for ip in (*local_usb_ips, *local_wired_ips) if (p := _subnet_prefix(ip)) is not None
        }
        # Nếu hai máy thấy nhau qua mDNS trên subnet Wi-Fi (không nằm trên cáp USB/dây LAN)
        # mà mọi kết nối TCP đều UNREACHABLE, dấu hiệu rất mạnh của AP Isolation.
        if any(prefix not in wired_or_usb for prefix in shared_prefixes):
            return NetworkDiagnosis.AP_ISOLATION_SUSPECTED

    return NetworkDiagnosis.NONE
