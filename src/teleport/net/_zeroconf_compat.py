"""Lớp tương thích cô lập mọi truy cập vào cấu trúc nội bộ của thư viện `zeroconf`.

Vì `pyproject.toml` khóa ``zeroconf>=0.148,<0.152`` để chủ động xóa câu trả lời đang xếp hàng
khi ẩn máy và dọn bản ghi cache cũ khi thiết bị quay lại mạng, mọi phụ thuộc không thuộc API
công khai của `zeroconf` được gom vào đây kèm xử lý lùi êm khi nâng cấp thư viện.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from teleport.core.discovery import service_name

if TYPE_CHECKING:
    from zeroconf import Zeroconf
    from zeroconf.asyncio import AsyncServiceInfo

_SERVICE_TYPE_ENUMERATION_NAME = "_services._dns-sd._udp.local."  # PTR liệt kê loại dịch vụ (RFC 6763 §9)

log = logging.getLogger(__name__)


def is_own_record(record: object, info: AsyncServiceInfo) -> bool:
    """Bản ghi thuộc dịch vụ `info`: PTR trỏ tới tên dịch vụ, SRV/TXT/NSEC của tên đó, A của `server`.

    Kể cả PTR liệt kê loại dịch vụ (`_services._dns-sd._udp.local.` → loại của `info`): mỗi
    instance chỉ quảng bá một dịch vụ, nên ẩn đi thì loại đó cũng không còn ai ở máy này.
    """
    name = info.name.lower()
    server = (info.server or "").lower()
    record_name = getattr(record, "name", None)
    if isinstance(record_name, str) and record_name.lower() in (name, server):
        return True
    alias = getattr(record, "alias", None)
    if not isinstance(alias, str):
        return False
    if alias.lower() == name:
        return True
    return (
        isinstance(record_name, str)
        and record_name.lower() == _SERVICE_TYPE_ENUMERATION_NAME
        and alias.lower() == info.type.lower()
    )


def drop_queued_answers(zc: Zeroconf, info: AsyncServiceInfo) -> None:
    """Bỏ mọi bản ghi của `info` khỏi câu trả lời multicast đang xếp hàng (API nội bộ zeroconf)."""
    try:
        for queue_name in ("out_queue", "out_delay_queue"):
            queue = getattr(getattr(zc, queue_name, None), "queue", None)
            if queue is None:
                log.debug("zeroconf không có %s.queue, bỏ qua bước xóa câu trả lời đang chờ", queue_name)
                continue
            for group in list(queue):
                answers = group.answers
                for record, additionals in list(answers.items()):
                    if is_own_record(record, info):
                        del answers[record]
                    elif additionals:
                        answers[record] = {r for r in additionals if not is_own_record(r, info)}
    except Exception as e:  # API nội bộ đổi: vẫn gửi goodbye như zeroconf gốc
        log.debug("không xóa được câu trả lời mDNS đang chờ (%s)", type(e).__name__)


def forget_own_records(zc: Zeroconf, info: AsyncServiceInfo) -> None:
    """Bỏ PTR/SRV/TXT của chính `info` khỏi cache zeroconf (gói của mình dội về), trước khi đăng ký lại."""
    try:
        cache = zc.cache
        stale = [r for r in cache.async_entries_with_name(info.type) if is_own_record(r, info)]
        stale += cache.async_entries_with_name(info.name)
        if stale:
            cache.async_remove_records(stale)
    except Exception as e:
        log.debug("không xóa được bản ghi cũ của máy này khỏi cache mDNS (%s)", type(e).__name__)


def forget_peer_records(zc: Zeroconf, device_id: str) -> None:
    """Bỏ SRV/TXT/A/NSEC của thiết bị `device_id` khỏi cache zeroconf khi đã báo `DeviceRemoved`.

    Không xóa PTR của `SERVICE_TYPE` để giữ nguyên vòng đời `AsyncServiceBrowser` và
    `DiscoveryTracker`.
    """
    try:
        cache = zc.cache
        svc = service_name(device_id)
        svc_entries = list(cache.async_entries_with_name(svc))
        hosts = {f"teleport-{device_id}.local."}
        for entry in svc_entries:
            server = getattr(entry, "server", None)
            if isinstance(server, str) and server:
                hosts.add(server)
        stale = svc_entries
        for host in hosts:
            stale.extend(cache.async_entries_with_name(host))
        if stale:
            cache.async_remove_records(stale)
    except Exception as e:
        log.debug(
            "không xóa được bản ghi cũ của máy %s khỏi cache mDNS (%s)", device_id[:8], type(e).__name__
        )
