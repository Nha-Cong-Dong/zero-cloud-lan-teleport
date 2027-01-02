"""Hạ tầng RAM & đọc nguồn cho Chuyền tay nội bộ (LAN Swarm) ở tầng `app`.

Chứa bộ đệm khối dùng chung toàn node có trần bộ nhớ (`SwarmBlockCache`, giữ tổng
dữ liệu ở RAM <= trần của mvp N3), trạng thái nguồn gốc (`OriginGroupState`), kết
nối dữ liệu nhóm (`SwarmPipeState`), và các hàm đọc khối tuần tự trên `DiskExecutor`.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from collections.abc import Sequence
from dataclasses import dataclass, field

from teleport.app import sources
from teleport.app.sources import SourceFile, SourceReader
from teleport.core.merkle import MerkleStream
from teleport.core.swarm import ServeSwarmBlock
from teleport.net.connection import Connection

SWARM_CACHE_MAX_BLOCKS = 16  # Tối đa 16 khối (<= 16 MiB) giữ ở LRU dùng chung toàn node

BlockCacheKey = tuple[str, str, int, int]  # (origin_id, group_id, file_index, block_index)
PipeKey = tuple[str, str, str, str]  # (peer_id, origin_id, group_id, puller_id)


class SwarmBlockCache:
    """Bộ đệm RAM dùng chung toàn node cho cả nguồn gốc lẫn máy trung gian.

    - `_staged`: khối đã xác thực đang nằm trong cửa sổ trượt của máy nhận chờ đến
      lượt `FlushSwarmBlock` tuần tự để ghi xuống `.part`.
    - `_lru`: cache LRU tối đa `max_blocks` khối (`bytes` chia sẻ tham chiếu với `_staged`
      và hàng ghi đĩa nên không nhân đôi RAM), giúp bơm lại cho peer khác không tốn đĩa.
    """

    def __init__(self, max_blocks: int = SWARM_CACHE_MAX_BLOCKS) -> None:
        self._max_blocks = max(0, max_blocks)
        self._staged: dict[BlockCacheKey, bytes] = {}
        self._lru: OrderedDict[BlockCacheKey, bytes] = OrderedDict()

    @property
    def max_blocks(self) -> int:
        return self._max_blocks

    def set_max_blocks(self, max_blocks: int) -> None:
        self._max_blocks = max(0, max_blocks)
        while len(self._lru) > self._max_blocks:
            self._lru.popitem(last=False)

    def put_lru(self, key: BlockCacheKey, data: bytes) -> None:
        """Đưa một khối vào cache LRU dùng chung và đẩy khối cũ nhất nếu vượt trần."""
        if self._max_blocks <= 0:
            return
        if key in self._lru:
            self._lru.move_to_end(key)
            self._lru[key] = data
        else:
            self._lru[key] = data
        while len(self._lru) > self._max_blocks:
            self._lru.popitem(last=False)

    def stage_and_cache(self, key: BlockCacheKey, data: bytes) -> None:
        """Ghim khối vào staging chờ ghi tuần tự và đặt vào cache LRU dùng chung."""
        self._staged[key] = data
        self.put_lru(key, data)

    def pop_staged(self, key: BlockCacheKey) -> bytes | None:
        """Lấy khối khỏi staging để đẩy xuống hàng ghi đĩa (vẫn giữ ở LRU nếu còn chỗ)."""
        return self._staged.pop(key, None)

    def unstage(self, key: BlockCacheKey) -> None:
        self._staged.pop(key, None)

    def get(self, key: BlockCacheKey) -> bytes | None:
        """Lấy khối từ staging hoặc LRU (cập nhật thứ tự LRU nếu có)."""
        data = self._staged.get(key)
        if data is not None:
            if key in self._lru:
                self._lru.move_to_end(key)
            return data
        data = self._lru.get(key)
        if data is not None:
            self._lru.move_to_end(key)
        return data

    def clear_staged_group(self, origin_id: str, group_id: str) -> None:
        for key in [k for k in self._staged if k[:2] == (origin_id, group_id)]:
            del self._staged[key]

    def clear_group(self, origin_id: str, group_id: str) -> None:
        self.clear_staged_group(origin_id, group_id)
        for key in [k for k in self._lru if k[:2] == (origin_id, group_id)]:
            del self._lru[key]

    def clear(self) -> None:
        self._staged.clear()
        self._lru.clear()

    @property
    def cached_bytes(self) -> int:
        """Tổng dung lượng byte duy nhất đang giữ trong bộ đệm RAM (staging + LRU)."""
        seen: dict[int, int] = {}
        for data in self._staged.values():
            seen[id(data)] = len(data)
        for data in self._lru.values():
            seen[id(data)] = len(data)
        return sum(seen.values())


@dataclass(eq=False)
class OriginGroupState:
    """Trạng thái đọc file nguồn & Merkle stream của một nhóm phát tại nguồn gốc A."""

    group_id: str
    files: list[SourceFile]
    peer_transfers: dict[str, str]  # device_id -> transfer_id
    streams: dict[int, MerkleStream] = field(default_factory=dict)
    readers: dict[int, SourceReader] = field(default_factory=dict)
    io_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    closed: bool = False


@dataclass(eq=False)
class SwarmPipeState:
    """Kênh dữ liệu `SwarmDataOpen` hai điểm theo đúng một hướng `(peer, origin, group, puller)`."""

    key: PipeKey
    is_writer: bool
    conn: Connection | None = None
    task: asyncio.Task[None] | None = None
    connecting: bool = False
    closed: bool = False
    send_queue: deque[ServeSwarmBlock] = field(default_factory=deque)
    send_wake: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass(eq=False)
class SwarmReadReq:
    """Yêu cầu đọc lại khối từ `.part` với độ ưu tiên thấp hơn `WriteBlock`."""

    file_index: int
    block_index: int
    fut: asyncio.Future[bytes | None]


MAX_OPEN_ORIGIN_READERS = 16


def _get_origin_reader(
    readers: dict[int, SourceReader],
    sf: SourceFile,
    file_index: int,
) -> SourceReader:
    """Lấy hoặc mở `SourceReader` cho `file_index`, giữ LRU tối đa `MAX_OPEN_ORIGIN_READERS` fd."""
    reader = readers.get(file_index)
    if reader is not None and not reader.closed:
        # Đưa lên cuối dict (mới dùng nhất) để giữ thứ tự LRU.
        del readers[file_index]
        readers[file_index] = reader
        return reader
    if reader is not None:
        readers.pop(file_index, None)
    while len(readers) >= MAX_OPEN_ORIGIN_READERS:
        oldest_idx, oldest_reader = next(iter(readers.items()))
        del readers[oldest_idx]
        try:
            if not oldest_reader.closed:
                oldest_reader.close()
        except Exception:
            pass
    reader = sources.SourceReader.open(sf.path, sf.entry)
    readers[file_index] = reader
    return reader


def prefetch_origin_blocks(
    readers: dict[int, SourceReader],
    sf: SourceFile,
    file_index: int,
    start_block: int,
    count: int,
) -> list[tuple[int, bytes, bytes]]:
    """(thread) Đọc tuần tự + băm `count` khối từ `start_block` cho nguồn gốc A."""
    reader = _get_origin_reader(readers, sf, file_index)
    result: list[tuple[int, bytes, bytes]] = []
    for idx in range(start_block, start_block + count):
        payload, digest = reader.read_block(idx)
        result.append((idx, bytes(payload), digest))
    return result


def read_origin_block(
    readers: dict[int, SourceReader],
    sf: SourceFile,
    file_index: int,
    block_index: int,
) -> tuple[bytes, bytes]:
    """(thread) Đọc và băm một khối đơn từ file nguồn (khi khối đó đã bị đẩy khỏi RAM cache)."""
    reader = _get_origin_reader(readers, sf, file_index)
    payload, digest = reader.read_block(block_index)
    return bytes(payload), digest


def close_origin_readers(readers: Sequence[SourceReader]) -> None:
    """(thread) Đóng lần lượt các `SourceReader` của một nhóm phát đã kết thúc."""
    first_err: BaseException | None = None
    for reader in readers:
        try:
            if not reader.closed:
                reader.close()
        except BaseException as exc:
            if first_err is None:
                first_err = exc
    if first_err is not None:
        raise first_err
