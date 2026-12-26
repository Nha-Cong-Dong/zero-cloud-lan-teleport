"""Kho lưu bền lịch sử tin nhắn văn bản trực tiếp (`<config_dir>/chat_history.json`).

Đọc/ghi nguyên tử qua `DiskExecutor` và `atomic.write_atomic`, sao lưu `.bak` khi file hỏng,
hỗ trợ khử trùng theo `msg_id` và quản lý hàng chờ tin nhắn ngoại tuyến (`status == QUEUED`).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import stat
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from teleport import atomic
from teleport.app.diskio import DiskExecutor, DiskJob, DiskTimeout
from teleport.core.chat_history import (
    MAX_CHAT_HISTORY_FILE,
    ChatDeliveryStatus,
    ChatDirection,
    ChatHistoryError,
    ChatMessageEntry,
    add_chat_entry,
    decode_chat_history,
    encode_chat_history,
    remove_chat_device,
    remove_chat_entry,
)

CHAT_HISTORY_NAME = "chat_history.json"
CHAT_HISTORY_BACKUP_NAME = "chat_history.json.bak"
CHAT_HISTORY_MIN_INTERVAL = 1.0
CHAT_HISTORY_SAVE_TIMEOUT = 30.0

_READ_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_BINARY", 0)
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_NONBLOCK", 0)
    | getattr(os, "O_CLOEXEC", 0)
)

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LoadedChatHistory:
    entries: list[ChatMessageEntry]
    writable: bool


def _read_limited(path: Path) -> bytes:
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise ChatHistoryError("chat_history.json không phải file thường")
    fd = os.open(path, _READ_FLAGS)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ChatHistoryError("chat_history.json không phải file thường")
        chunks: list[bytes] = []
        remaining = MAX_CHAT_HISTORY_FILE + 1
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 1 << 20))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _backup_corrupt(path: Path) -> None:
    backup = path.with_name(CHAT_HISTORY_BACKUP_NAME)
    try:
        data = _read_limited(path)
        atomic.write_atomic(backup, data[:MAX_CHAT_HISTORY_FILE])
    except Exception as e:
        log.debug("không sao lưu được %s: %s", CHAT_HISTORY_BACKUP_NAME, type(e).__name__)


def load(config_dir: Path) -> LoadedChatHistory:
    """(thread) Đọc `chat_history.json`; không bao giờ ném lỗi làm chặn khởi động."""
    path = Path(config_dir) / CHAT_HISTORY_NAME
    try:
        data = _read_limited(path)
    except FileNotFoundError:
        return LoadedChatHistory([], True)
    except Exception as e:
        log.warning("không đọc được %s (%s), bỏ qua không ghi đè", CHAT_HISTORY_NAME, type(e).__name__)
        return LoadedChatHistory([], False)
    if len(data) > MAX_CHAT_HISTORY_FILE:
        _backup_corrupt(path)
        log.warning(
            "%s vượt trần %d byte, đã sao lưu %s",
            CHAT_HISTORY_NAME,
            MAX_CHAT_HISTORY_FILE,
            CHAT_HISTORY_BACKUP_NAME,
        )
        return LoadedChatHistory([], True)
    try:
        return LoadedChatHistory(decode_chat_history(data), True)
    except Exception as e:
        _backup_corrupt(path)
        log.warning(
            "%s hỏng (%s), đã sao lưu %s",
            CHAT_HISTORY_NAME,
            type(e).__name__,
            CHAT_HISTORY_BACKUP_NAME,
        )
        return LoadedChatHistory([], True)


def save(config_dir: Path, entries: Sequence[ChatMessageEntry]) -> None:
    """(thread) Ghi nguyên tử `chat_history.json`."""
    atomic.write_atomic(Path(config_dir) / CHAT_HISTORY_NAME, encode_chat_history(entries))


class ChatHistoryStore:
    """Kho lưu tin nhắn văn bản trong bộ nhớ của `Node`, tự gộp ghi xuống đĩa qua `DiskExecutor`."""

    def __init__(self, *, executor: DiskExecutor, config_dir: Path) -> None:
        self._executor = executor
        self._config_dir = Path(config_dir)
        self._loop = asyncio.get_running_loop()
        self._entries: list[ChatMessageEntry] = []
        self._writable = True
        self._dirty = False
        self._closing = False
        self._last_save = 0.0
        self._save_handle: asyncio.TimerHandle | None = None
        self._save_task: asyncio.Task[None] | None = None
        self._save_job: DiskJob[None] | None = None

    async def load(self, timeout: float = 5.0) -> None:
        job = self._executor.submit(load, self._config_dir)
        try:
            loaded = await job.result(timeout)
        except (DiskTimeout, Exception):
            await job.settled()
            return
        self._entries = loaded.entries
        self._writable = loaded.writable

    def entries(self, device_id: str | None = None) -> tuple[ChatMessageEntry, ...]:
        """Danh sách tin nhắn (mới nhất trước), lọc tùy chọn theo `device_id`."""
        if device_id is None:
            return tuple(self._entries)
        return tuple(e for e in self._entries if e.device_id == device_id)

    def has_received(self, device_id: str, msg_id: str) -> bool:
        """True nếu `msg_id` chiều nhận từ `device_id` đã có trong lịch sử (khử trùng khi nối lại)."""
        target = (ChatDirection.RECEIVE, device_id, msg_id)
        return any(e.key == target for e in self._entries)

    def queued_for(self, device_id: str) -> tuple[ChatMessageEntry, ...]:
        """Các tin nhắn chiều gửi đang chờ (`QUEUED`) cho `device_id`, theo thứ tự cũ → mới."""
        items = [
            e
            for e in self._entries
            if e.device_id == device_id
            and e.direction is ChatDirection.SEND
            and e.status is ChatDeliveryStatus.QUEUED
        ]
        items.reverse()
        return tuple(items)

    def record(self, entry: ChatMessageEntry) -> bool:
        """Ghi nhận một tin nhắn mới (hoặc cập nhật trạng thái); trả False nếu trùng chiều nhận."""
        if entry.direction is ChatDirection.RECEIVE and self.has_received(entry.device_id, entry.msg_id):
            return False
        self._entries = add_chat_entry(self._entries, entry)
        self._schedule_save()
        return True

    def mark_status(
        self,
        device_id: str,
        msg_id: str,
        direction: ChatDirection,
        status: ChatDeliveryStatus,
    ) -> ChatMessageEntry | None:
        """Cập nhật trạng thái giao của tin nhắn theo khóa."""
        target = (direction, device_id, msg_id)
        for idx, cur in enumerate(self._entries):
            if cur.key == target:
                if cur.status is status:
                    return cur
                updated = replace(cur, status=status)
                self._entries[idx] = updated
                self._schedule_save()
                return updated
        return None

    def remove(
        self,
        device_id: str,
        msg_id: str,
        direction: ChatDirection | None = None,
    ) -> bool:
        """Xóa một tin nhắn khỏi lịch sử; trả True nếu có mục bị xóa."""
        before = len(self._entries)
        self._entries = remove_chat_entry(self._entries, device_id, msg_id, direction)
        if len(self._entries) == before:
            return False
        self._writable = True
        self._schedule_save()
        return True

    def clear(self, device_id: str | None = None) -> None:
        """Xóa lịch sử tin nhắn với một máy hoặc toàn bộ."""
        if device_id is None:
            if not self._entries and self._writable:
                return
            self._entries = []
        else:
            before = len(self._entries)
            self._entries = remove_chat_device(self._entries, device_id)
            if len(self._entries) == before:
                return
        self._writable = True
        self._schedule_save()

    def _schedule_save(self) -> None:
        if not self._writable or self._closing:
            return
        self._dirty = True
        if self._save_task is not None or self._save_handle is not None:
            return
        delay = max(0.0, CHAT_HISTORY_MIN_INTERVAL - (self._loop.time() - self._last_save))
        self._save_handle = self._loop.call_later(delay, self._kick_save)

    def _kick_save(self) -> None:
        self._save_handle = None
        if not self._dirty or self._closing or not self._writable or self._save_task is not None:
            return
        self._save_task = asyncio.create_task(self._save_loop(), name="teleport.chat-history.save")

    async def _save_loop(self) -> None:
        try:
            while self._dirty and self._writable:
                snapshot = list(self._entries)
                self._dirty = False
                self._last_save = self._loop.time()
                try:
                    job = self._executor.submit(save, self._config_dir, snapshot)
                except RuntimeError:
                    return
                self._save_job = job
                try:
                    await job.result(CHAT_HISTORY_SAVE_TIMEOUT)
                except Exception as e:
                    log.warning("không ghi được %s (%s)", CHAT_HISTORY_NAME, type(e).__name__)
                finally:
                    self._save_job = None
                    await job.settled()
        finally:
            self._save_task = None
            if self._dirty and not self._closing and self._writable:
                self._schedule_save()

    async def flush(self, timeout: float = 5.0) -> None:
        """Xả bản chụp cuối trước khi đóng node."""
        self._closing = True
        if self._save_handle is not None:
            self._save_handle.cancel()
            self._save_handle = None
        try:
            async with asyncio.timeout(timeout):
                if self._save_task is not None:
                    await self._save_task
                if self._dirty and self._writable:
                    snapshot = list(self._entries)
                    self._dirty = False
                    job = self._executor.submit(save, self._config_dir, snapshot)
                    self._save_job = job
                    try:
                        await job.result(timeout)
                    finally:
                        self._save_job = None
                        await job.settled()
        except (TimeoutError, RuntimeError):
            with contextlib.suppress(Exception):
                if self._save_job is not None:
                    self._save_job.cancel()
            if self._save_task is not None:
                self._save_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._save_task
