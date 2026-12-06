"""Kiểm tra hợp đồng giữa `teleport.net._zeroconf_compat` và nội bộ thư viện `zeroconf`."""

from __future__ import annotations

import types
from dataclasses import dataclass
from unittest.mock import MagicMock

import zeroconf
from zeroconf._cache import DNSCache
from zeroconf.asyncio import AsyncServiceInfo

from teleport.core.discovery import RECORD_TTL, SERVICE_TYPE, service_name
from teleport.net._zeroconf_compat import (
    drop_queued_answers,
    forget_own_records,
    forget_peer_records,
    is_own_record,
)


def _sample_info(device_id: str = "0123456789abcdef0123456789abcdef") -> AsyncServiceInfo:
    return AsyncServiceInfo(
        SERVICE_TYPE,
        service_name(device_id),
        port=45678,
        properties={"id": device_id},
        server=f"teleport-{device_id}.local.",
        host_ttl=RECORD_TTL,
        other_ttl=RECORD_TTL,
    )


def test_zeroconf_internal_attributes_contract() -> None:
    """Phát hiện sớm nếu nâng phiên bản `zeroconf` làm đổi tên queue hoặc API cache nội bộ."""
    zc = zeroconf.Zeroconf(interfaces=["127.0.0.1"])
    try:
        for queue_attr in ("out_queue", "out_delay_queue"):
            queue_holder = getattr(zc, queue_attr, None)
            assert queue_holder is not None, f"zeroconf thiếu thuộc tính {queue_attr}"
            assert hasattr(queue_holder, "queue"), f"zeroconf.{queue_attr} thiếu .queue"
        assert isinstance(zc.cache, DNSCache)
        assert callable(getattr(zc.cache, "async_entries_with_name", None))
        assert callable(getattr(zc.cache, "async_remove_records", None))
    finally:
        zc.close()


def test_is_own_record_matches_ptr_srv_host_and_enum_ptr() -> None:
    info = _sample_info()
    assert is_own_record(types.SimpleNamespace(name=info.name), info) is True
    assert is_own_record(types.SimpleNamespace(name=info.server), info) is True
    assert is_own_record(types.SimpleNamespace(name=SERVICE_TYPE, alias=info.name), info) is True
    assert (
        is_own_record(
            types.SimpleNamespace(name="_services._dns-sd._udp.local.", alias=info.type),
            info,
        )
        is True
    )
    assert is_own_record(types.SimpleNamespace(name="other.local.", alias="other"), info) is False


@dataclass(frozen=True)
class _FakeRecord:
    name: str
    alias: str | None = None


def test_drop_queued_answers_removes_own_records_and_additionals() -> None:
    info = _sample_info()
    own_rec = _FakeRecord(name=info.name)
    other_rec = _FakeRecord(name="other-device.local.")
    own_additional = _FakeRecord(name=info.server or "")
    other_additional = _FakeRecord(name="other-host.local.")

    group = types.SimpleNamespace(
        answers={
            own_rec: {other_additional},
            other_rec: {own_additional, other_additional},
        }
    )
    zc = types.SimpleNamespace(
        out_queue=types.SimpleNamespace(queue=[group]),
        out_delay_queue=types.SimpleNamespace(queue=[]),
    )

    drop_queued_answers(zc, info)  # type: ignore[arg-type]

    assert own_rec not in group.answers
    assert group.answers[other_rec] == {other_additional}


def test_compat_helpers_degrade_gracefully_when_internals_missing_or_broken() -> None:
    info = _sample_info()

    # Thiếu out_queue / out_delay_queue -> không ném ngoại lệ
    drop_queued_answers(types.SimpleNamespace(), info)  # type: ignore[arg-type]

    # Hàng đợi có cấu trúc lỗi -> bắt Exception và lùi êm
    broken_zc = types.SimpleNamespace(
        out_queue=types.SimpleNamespace(queue=[object()]),
        out_delay_queue=None,
    )
    drop_queued_answers(broken_zc, info)  # type: ignore[arg-type]

    # Cache ném lỗi -> cả forget_own_records và forget_peer_records đều lùi êm
    broken_cache = MagicMock()
    broken_cache.async_entries_with_name.side_effect = RuntimeError("cache changed")
    broken_cache_zc = types.SimpleNamespace(cache=broken_cache)
    forget_own_records(broken_cache_zc, info)  # type: ignore[arg-type]
    forget_peer_records(broken_cache_zc, "0123456789abcdef0123456789abcdef")  # type: ignore[arg-type]
