"""Kiểm thử module thuần `teleport.core.chat_history`."""

from __future__ import annotations

import datetime
from uuid import uuid4

import pytest

from teleport.core.chat_history import (
    MAX_CHAT_PER_DEVICE,
    ChatDeliveryStatus,
    ChatDirection,
    ChatHistoryError,
    ChatMessageEntry,
    add_chat_entry,
    decode_chat_history,
    encode_chat_history,
    remove_chat_device,
    trim_chat_history,
)

DEV_A = "a" * 32
DEV_B = "b" * 32


def _entry(
    device_id: str = DEV_A,
    *,
    msg_id: str | None = None,
    direction: ChatDirection = ChatDirection.SEND,
    text: str = "Xin chào LAN",
    offset_sec: int = 0,
    status: ChatDeliveryStatus = ChatDeliveryStatus.SENT,
) -> ChatMessageEntry:
    base = datetime.datetime(2026, 12, 13, 10, 0, 0, tzinfo=datetime.UTC)
    return ChatMessageEntry(
        msg_id=msg_id or uuid4().hex,
        device_id=device_id,
        direction=direction,
        text=text,
        created_at=base + datetime.timedelta(seconds=offset_sec),
        status=status,
    )


def test_encode_decode_roundtrip() -> None:
    items = [
        _entry(DEV_A, text="Tin mới hơn", offset_sec=10, status=ChatDeliveryStatus.QUEUED),
        _entry(
            DEV_B,
            direction=ChatDirection.RECEIVE,
            text="Trả lời",
            offset_sec=5,
            status=ChatDeliveryStatus.RECEIVED,
        ),
    ]
    raw = encode_chat_history(items)
    decoded = decode_chat_history(raw)
    assert decoded == items


def test_add_chat_entry_deduplicates_and_updates_status() -> None:
    mid = uuid4().hex
    e1 = _entry(DEV_A, msg_id=mid, status=ChatDeliveryStatus.QUEUED)
    e2 = _entry(DEV_A, msg_id=mid, status=ChatDeliveryStatus.SENT)
    items = add_chat_entry([], e1)
    items = add_chat_entry(items, e2)
    assert len(items) == 1
    assert items[0].status is ChatDeliveryStatus.SENT


def test_trim_respects_per_device_cap() -> None:
    entries = [_entry(DEV_A, offset_sec=i, text=f"m{i}") for i in range(MAX_CHAT_PER_DEVICE + 25)]
    trimmed = trim_chat_history(entries)
    assert len(trimmed) == MAX_CHAT_PER_DEVICE


def test_remove_chat_device_only_drops_target() -> None:
    e_a = _entry(DEV_A)
    e_b = _entry(DEV_B)
    rest = remove_chat_device([e_a, e_b], DEV_A)
    assert rest == [e_b]


def test_invalid_entries_rejected() -> None:
    with pytest.raises(ChatHistoryError):
        _entry(DEV_A, text="")
    with pytest.raises(ChatHistoryError):
        decode_chat_history(b"not-json")
    with pytest.raises(ChatHistoryError):
        decode_chat_history(b'{"version": 99, "entries": []}')
