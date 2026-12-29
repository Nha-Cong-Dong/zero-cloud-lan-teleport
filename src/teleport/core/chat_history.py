"""Lịch sử tin nhắn văn bản trực tiếp (sans-IO): các mục của `chat_history.json`.

Tách riêng khỏi `history.json` (vốn chỉ lưu metadata lượt truyền theo mvp N9) để người dùng
có thể giữ bền lịch sử tin nhắn `chat_text` qua các lần khởi động lại, đồng thời quản lý
hàng chờ tin nhắn gửi lúc ngoại tuyến (`status == "queued"`).

Module hoàn toàn thuần (sans-IO): không đọc/ghi đĩa, không gọi đồng hồ hệ thống.
"""

from __future__ import annotations

import datetime
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from teleport.core.messages import (
    MAX_CHAT_TEXT_BYTES,
    MessageError,
    validate_device_id,
)
from teleport.core.resume_state import StateError, check_time, format_time, parse_time

CHAT_HISTORY_VERSION = 1
MAX_CHAT_PER_DEVICE = 500
MAX_CHAT_TOTAL = 5000
MAX_CHAT_HISTORY_FILE = 4 * 1024 * 1024  # 4 MiB trần `chat_history.json`


class ChatDirection(StrEnum):
    SEND = "send"
    RECEIVE = "receive"


class ChatDeliveryStatus(StrEnum):
    SENT = "sent"
    RECEIVED = "received"
    QUEUED = "queued"
    FAILED = "failed"


_DIRECTIONS = frozenset(d.value for d in ChatDirection)
_STATUSES = frozenset(s.value for s in ChatDeliveryStatus)


class ChatHistoryError(ValueError):
    """Dữ liệu lịch sử tin nhắn không hợp lệ hoặc vượt trần."""


def _validate_msg_id(value: object) -> str:
    try:
        return str.__str__(validate_device_id(value))
    except MessageError:
        raise ChatHistoryError("msg_id phải là đúng 32 ký tự hex thường") from None


def _validate_text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ChatHistoryError("text phải là chuỗi không rỗng")
    encoded = value.encode("utf-8", errors="strict")
    if len(encoded) > MAX_CHAT_TEXT_BYTES:
        raise ChatHistoryError(f"text vượt quá {MAX_CHAT_TEXT_BYTES} byte UTF-8")
    return str.__str__(value)


def _check_time(value: object) -> datetime.datetime:
    try:
        return check_time(value, "created_at")
    except StateError as e:
        raise ChatHistoryError(str(e)) from None


@dataclass(frozen=True, slots=True)
class ChatMessageEntry:
    """Một tin nhắn văn bản đã lưu trong `chat_history.json`."""

    msg_id: str
    device_id: str
    direction: ChatDirection
    text: str
    created_at: datetime.datetime
    status: ChatDeliveryStatus = ChatDeliveryStatus.SENT

    def __post_init__(self) -> None:
        msg_id = _validate_msg_id(self.msg_id)
        try:
            device_id = str.__str__(validate_device_id(self.device_id))
        except MessageError:
            raise ChatHistoryError("device_id phải là đúng 32 ký tự hex thường") from None
        if not isinstance(self.direction, str) or self.direction not in _DIRECTIONS:
            raise ChatHistoryError("direction phải là send hoặc receive")
        direction = ChatDirection(str.__str__(self.direction))
        text = _validate_text(self.text)
        created_at = _check_time(self.created_at)
        if not isinstance(self.status, str) or self.status not in _STATUSES:
            raise ChatHistoryError("status không hợp lệ")
        status = ChatDeliveryStatus(str.__str__(self.status))
        object.__setattr__(self, "msg_id", msg_id)
        object.__setattr__(self, "device_id", device_id)
        object.__setattr__(self, "direction", direction)
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "created_at", created_at)
        object.__setattr__(self, "status", status)

    @property
    def key(self) -> tuple[ChatDirection, str, str]:
        return (self.direction, self.device_id, self.msg_id)

    def to_dict(self) -> dict[str, object]:
        return {
            "msg_id": self.msg_id,
            "device_id": self.device_id,
            "direction": self.direction.value,
            "text": self.text,
            "created_at": format_time(self.created_at),
            "status": self.status.value,
        }

    @classmethod
    def from_dict(cls, obj: object) -> ChatMessageEntry:
        if not isinstance(obj, dict):
            raise ChatHistoryError("mục tin nhắn phải là object")
        try:
            created = parse_time(obj.get("created_at"), "created_at")
        except StateError as e:
            raise ChatHistoryError(str(e)) from None
        raw_status = obj.get("status")
        if raw_status is None:
            raw_dir = obj.get("direction")
            raw_status = (
                ChatDeliveryStatus.RECEIVED.value if raw_dir == "receive" else ChatDeliveryStatus.SENT.value
            )
        return cls(
            msg_id=obj.get("msg_id"),  # type: ignore[arg-type]
            device_id=obj.get("device_id"),  # type: ignore[arg-type]
            direction=obj.get("direction"),  # type: ignore[arg-type]
            text=obj.get("text"),  # type: ignore[arg-type]
            created_at=created,
            status=raw_status,  # type: ignore[arg-type]
        )


def trim_chat_history(entries: Iterable[ChatMessageEntry]) -> list[ChatMessageEntry]:
    """Giữ danh sách tin nhắn theo thứ tự (mới nhất trước), bỏ trùng khóa và cắt theo trần."""
    seen: set[tuple[ChatDirection, str, str]] = set()
    per_device: dict[str, int] = {}
    out: list[ChatMessageEntry] = []
    for entry in entries:
        if not isinstance(entry, ChatMessageEntry):
            raise ChatHistoryError("phần tử phải là ChatMessageEntry")
        if entry.key in seen:
            continue
        count = per_device.get(entry.device_id, 0)
        if count >= MAX_CHAT_PER_DEVICE:
            continue
        seen.add(entry.key)
        per_device[entry.device_id] = count + 1
        out.append(entry)
        if len(out) >= MAX_CHAT_TOTAL:
            break
    return out


def add_chat_entry(
    entries: Sequence[ChatMessageEntry],
    entry: ChatMessageEntry,
) -> list[ChatMessageEntry]:
    """Chèn mục mới lên đầu danh sách (cập nhật mục cùng khóa nếu có) và cắt theo trần."""
    if not isinstance(entry, ChatMessageEntry):
        raise ChatHistoryError("entry phải là ChatMessageEntry")
    return trim_chat_history([entry, *entries])


def remove_chat_device(
    entries: Sequence[ChatMessageEntry],
    device_id: str,
) -> list[ChatMessageEntry]:
    """Bỏ toàn bộ tin nhắn gắn với `device_id`."""
    return [e for e in entries if e.device_id != device_id]


def remove_chat_entry(
    entries: Sequence[ChatMessageEntry],
    device_id: str,
    msg_id: str,
    direction: ChatDirection | None = None,
) -> list[ChatMessageEntry]:
    """Bỏ một tin nhắn theo `device_id` và `msg_id` (lọc thêm `direction` nếu có)."""
    return [
        e
        for e in entries
        if not (
            e.device_id == device_id
            and e.msg_id == msg_id
            and (direction is None or e.direction is direction)
        )
    ]


def encode_chat_history(entries: Sequence[ChatMessageEntry]) -> bytes:
    """Mã hóa danh sách tin nhắn ra UTF-8 JSON trong trần `MAX_CHAT_HISTORY_FILE`."""
    trimmed = trim_chat_history(entries)
    head = f'{{\n  "version": {CHAT_HISTORY_VERSION},\n  "entries": ['
    tail = "\n  ]\n}\n"
    if not trimmed:
        return f'{{\n  "version": {CHAT_HISTORY_VERSION},\n  "entries": []\n}}\n'.encode()
    encoded_items: list[str] = []
    total_len = len(head.encode("utf-8")) + len(tail.encode("utf-8"))
    for idx, entry in enumerate(trimmed):
        chunk = json.dumps(entry.to_dict(), ensure_ascii=False, separators=(",", ":"))
        sep = "\n    " if idx == 0 else ",\n    "
        piece = sep + chunk
        piece_len = len(piece.encode("utf-8"))
        if total_len + piece_len > MAX_CHAT_HISTORY_FILE:
            break
        encoded_items.append(piece)
        total_len += piece_len
    return (head + "".join(encoded_items) + tail).encode("utf-8")


def decode_chat_history(data: bytes) -> list[ChatMessageEntry]:
    """Giải mã `chat_history.json`; bỏ riêng mục hỏng, ném `ChatHistoryError` nếu khung file hỏng."""
    if not isinstance(data, bytes | bytearray):
        raise ChatHistoryError("dữ liệu phải là bytes")
    if len(data) > MAX_CHAT_HISTORY_FILE:
        raise ChatHistoryError("chat_history.json vượt trần kích thước")
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as e:
        raise ChatHistoryError("chat_history.json không phải JSON hợp lệ") from e
    if not isinstance(obj, dict) or obj.get("version") != CHAT_HISTORY_VERSION:
        raise ChatHistoryError("phiên bản chat_history.json không hỗ trợ")
    raw_entries = obj.get("entries")
    if not isinstance(raw_entries, list):
        raise ChatHistoryError("trường entries phải là mảng")
    parsed: list[ChatMessageEntry] = []
    for raw in raw_entries:
        try:
            parsed.append(ChatMessageEntry.from_dict(raw))
        except ChatHistoryError:
            continue
    return trim_chat_history(parsed)
