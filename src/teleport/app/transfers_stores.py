"""Lưu nền `tombstones.json`, `outbox.json`, `delta_index.json` và biên lai."""

from __future__ import annotations

import asyncio
import datetime
import logging
import math
from pathlib import Path
from typing import TYPE_CHECKING

from teleport.app import delta, outbox, receipts, tombstones
from teleport.app.diskio import DiskTimeout
from teleport.app.transfers_types import (
    _TASK_NAME,
    _create_and_save_receipt,
    _encode_and_save,
    _error_label,
    _job_result,
    _JobDropped,
    _save_delta_index_store,
    _save_outbox_records,
)
from teleport.core.filenames import sanitize_filename, sanitize_rel_path
from teleport.core.merkle import merkle_root
from teleport.core.outbox import OutboxRecord
from teleport.core.receipts import ReceiptFile
from teleport.core.transfer import Direction, RestoredTombstone, TransferInfo

if TYPE_CHECKING:
    from teleport.app.transfers import TransferManager

log = logging.getLogger("teleport.app.transfers")


def _schedule_tombstone_snapshot(self: TransferManager) -> None:
    """Hẹn chụp bảng bia mộ, nếu chưa hẹn và không có lần ghi đang chạy: ngay (`call_soon`), hay
    lúc đủ `TOMBSTONE_MIN_INTERVAL` từ lần ghi trước (`call_later`)."""
    import teleport.app.transfers as _transfers

    if self._tomb_scheduled or self._tomb_task is not None or self._tomb_stopped:
        return
    self._tomb_scheduled = True
    last = self._tomb_last_write
    delay = 0.0 if last is None else last + _transfers.TOMBSTONE_MIN_INTERVAL - self._loop.time()
    if delay > 0:
        self._tomb_handle = self._loop.call_later(delay, self._snapshot_tombstones)
    else:
        self._tomb_handle = self._loop.call_soon(self._snapshot_tombstones)


def _snapshot_tombstones(self: TransferManager, *, flush: bool = False) -> None:
    """Chụp `export_tombstones` (đồng bộ, ngoài lúc thực hiện danh sách hành động) rồi tạo task ghi."""
    import teleport.app.transfers as _transfers

    self._tomb_scheduled = False
    self._tomb_handle = None
    if self._tomb_task is not None or self._closed or (self._tomb_stopped and not flush):
        return
    self._tomb_dirty = False
    try:
        items = self._engine.export_tombstones(self._loop.time())
    except Exception:
        log.exception("TransferEngine.export_tombstones ném lỗi")
        return
    wall = _transfers._wall_time()
    self._tomb_task = asyncio.create_task(
        self._write_tombstones(items, wall), name=f"{_TASK_NAME}.transfer-tombstones"
    )


async def _write_tombstones(self: TransferManager, items: tuple[RestoredTombstone, ...], wall: float) -> None:
    """Một lần ghi `tombstones.json` (mã hóa trong thread). Luôn chờ việc `settled` trước khi cho
    lần ghi sau (`atomic.write_atomic` dùng tên `.tmp` cố định); còn thay đổi thì hẹn lần sau.

    Ghi lỗi: đánh dấu lại là chưa ghi (`_tomb_dirty`) nhưng không tự hẹn thử lại, để không lặp
    lỗi mãi; lần đổi sau hay `_flush_tombstones` lúc đóng thử lại (như `HistoryStore._write`).
    Quá hạn thì không đánh dấu: việc vẫn có thể xong muộn."""
    import teleport.app.transfers as _transfers

    failed = False
    try:
        try:
            job = self._executor.submit(_encode_and_save, self._config_dir, items, wall)
        except RuntimeError:  # executor đã shutdown
            log.warning("không ghi được %s: node đã đóng", tombstones.TOMBSTONES_NAME)
            return
        self._tomb_job = job
        try:
            await _job_result(job, _transfers.DISK_OP_TIMEOUT)
        except DiskTimeout:
            log.warning("ghi %s quá %g s", tombstones.TOMBSTONES_NAME, _transfers.DISK_OP_TIMEOUT)
        except _JobDropped:
            return
        except Exception as e:
            log.warning("không ghi được %s: %s", tombstones.TOMBSTONES_NAME, _error_label(e))
            failed = True
        await job.settled()
        self._tomb_last_write = self._loop.time()
    finally:
        if self._tomb_task is asyncio.current_task():
            self._tomb_task = None
    if failed and not self._tomb_dirty:
        # Ảnh chụp này chưa lên đĩa: chờ lần đổi sau hay lúc đóng, không hẹn ngay.
        self._tomb_dirty = True
        return
    if self._tomb_dirty:
        self._schedule_tombstone_snapshot()


def _stop_tombstones(self: TransferManager) -> None:
    """Không hẹn ghi bia mộ nữa (xả lúc đóng, hay `abort_now`); hủy lần hẹn đang chờ."""
    self._tomb_stopped = True
    self._tomb_scheduled = False
    handle, self._tomb_handle = self._tomb_handle, None
    if handle is not None:
        handle.cancel()


async def _flush_tombstones(self: TransferManager) -> None:
    """`close()`: ghi ảnh chụp cuối của bảng bia mộ, toàn bộ trong `TOMBSTONE_FLUSH_TIMEOUT`.

    Chờ lần ghi đang chạy `settled`; còn thay đổi chưa ghi thì chụp và ghi ngay (bỏ khoảng cách
    `TOMBSTONE_MIN_INTERVAL`). Quá hạn: việc chưa chạy bị bỏ, việc đang chạy để nguyên trong
    thread, **không** ghi lần hai (hai lần ghi chồng lên cùng `tombstones.json.tmp`), WARNING.
    """
    import teleport.app.transfers as _transfers

    self._stop_tombstones()
    try:
        async with asyncio.timeout(_transfers.TOMBSTONE_FLUSH_TIMEOUT):
            task = self._tomb_task
            if task is not None:
                await asyncio.wait({task})  # không hủy task khi hết hạn
            if self._tomb_task is None and self._tomb_dirty:
                self._snapshot_tombstones(flush=True)
                task = self._tomb_task
                if task is not None:
                    await asyncio.wait({task})
    except TimeoutError:
        job = self._tomb_job
        if job is not None:
            job.cancel()  # chỉ có tác dụng khi việc chưa bắt đầu
        task = self._tomb_task
        if task is not None:
            task.cancel()  # chỉ thôi chờ: không có lần ghi nào sau đó
        log.warning(
            "ghi %s chưa xong sau %g s khi đóng",
            tombstones.TOMBSTONES_NAME,
            _transfers.TOMBSTONE_FLUSH_TIMEOUT,
        )


OUTBOX_SAVE_INTERVAL = 3.0  # giây tiết lưu tối thiểu khi cập nhật roots liên tục trên lượt lớn


def _schedule_outbox_save(self: TransferManager, *, immediate: bool = False) -> None:
    if not self._suspend_sends or self._outbox_task is not None or self._outbox_stopped:
        return
    if immediate:
        handle, self._outbox_handle = self._outbox_handle, None
        if handle is not None:
            handle.cancel()
        self._outbox_scheduled = True
        self._outbox_handle = self._loop.call_soon(self._snapshot_outbox)
        return
    if self._outbox_scheduled:
        return
    self._outbox_scheduled = True
    delay = 0.0
    if self._outbox_last_write is not None:
        delay = max(0.0, self._outbox_last_write + OUTBOX_SAVE_INTERVAL - self._loop.time())
    if delay > 0.0:
        self._outbox_handle = self._loop.call_later(delay, self._snapshot_outbox)
    else:
        self._outbox_handle = self._loop.call_soon(self._snapshot_outbox)


def _snapshot_outbox(self: TransferManager, *, flush: bool = False) -> None:
    self._outbox_scheduled = False
    self._outbox_handle = None
    if self._outbox_task is not None or self._closed or (self._outbox_stopped and not flush):
        return
    self._outbox_dirty = False
    # Hợp nhất các root mới tích lũy O(1) vào OutboxRecord một lần duy nhất trước khi lưu đĩa.
    for pair, pending in list(self._outbox_pending_roots.items()):
        rec = self._outbox_records.get(pair)
        if rec is not None and pending:
            self._outbox_records[pair] = rec.with_roots(pending)
        self._outbox_pending_roots.pop(pair, None)
    items = tuple(self._outbox_records.values())
    self._outbox_task = asyncio.create_task(
        self._write_outbox(items), name=f"{_TASK_NAME}.transfer-outbox-save"
    )


async def _write_outbox(self: TransferManager, items: tuple[OutboxRecord, ...]) -> None:
    import teleport.app.transfers as _transfers

    failed = False
    try:
        try:
            job = self._executor.submit(_save_outbox_records, self._config_dir, items)
        except RuntimeError:
            log.warning("không ghi được %s: node đã đóng", outbox.OUTBOX_NAME)
            return
        self._outbox_job = job
        try:
            await _job_result(job, _transfers.DISK_OP_TIMEOUT)
        except DiskTimeout:
            log.warning("ghi %s quá %g s", outbox.OUTBOX_NAME, _transfers.DISK_OP_TIMEOUT)
        except _JobDropped:
            return
        except Exception as e:
            log.warning("không ghi được %s: %s", outbox.OUTBOX_NAME, _error_label(e))
            failed = True
        await job.settled()
    finally:
        self._outbox_last_write = self._loop.time()
        if self._outbox_task is asyncio.current_task():
            self._outbox_task = None
    if failed and not self._outbox_dirty:
        self._outbox_dirty = True
        return
    if self._outbox_dirty and not self._outbox_stopped:
        self._schedule_outbox_save()


def _stop_outbox(self: TransferManager) -> None:
    self._outbox_stopped = True
    self._outbox_scheduled = False
    handle, self._outbox_handle = self._outbox_handle, None
    if handle is not None:
        handle.cancel()


async def _flush_outbox(self: TransferManager) -> None:
    import teleport.app.transfers as _transfers

    self._stop_outbox()
    if not self._suspend_sends:
        return
    try:
        async with asyncio.timeout(_transfers.TOMBSTONE_FLUSH_TIMEOUT):
            task = self._outbox_task
            if task is not None:
                await asyncio.wait({task})
            if self._outbox_task is None and self._outbox_dirty:
                self._snapshot_outbox(flush=True)
                task = self._outbox_task
                if task is not None:
                    await asyncio.wait({task})
    except TimeoutError:
        job = self._outbox_job
        if job is not None:
            job.cancel()
        task = self._outbox_task
        if task is not None:
            task.cancel()
        log.warning(
            "ghi %s chưa xong sau %g s khi đóng", outbox.OUTBOX_NAME, _transfers.TOMBSTONE_FLUSH_TIMEOUT
        )


def _schedule_delta_index_save(self: TransferManager, *, immediate: bool = False) -> None:
    import teleport.app.transfers as _transfers

    if self._delta_index_task is not None or self._delta_index_stopped:
        return
    if immediate:
        handle, self._delta_index_handle = self._delta_index_handle, None
        if handle is not None:
            handle.cancel()
        self._delta_index_scheduled = True
        self._delta_index_handle = self._loop.call_soon(self._snapshot_delta_index)
        return
    if self._delta_index_scheduled:
        return
    self._delta_index_scheduled = True
    delay = 0.0
    if self._delta_index_last_write is not None:
        elapsed = self._loop.time() - self._delta_index_last_write
        delay = max(0.0, _transfers.DELTA_INDEX_MIN_INTERVAL - elapsed)
    if delay > 0.0:
        self._delta_index_handle = self._loop.call_later(delay, self._snapshot_delta_index)
    else:
        self._delta_index_handle = self._loop.call_soon(self._snapshot_delta_index)


def _snapshot_delta_index(self: TransferManager, *, flush: bool = False) -> None:
    self._delta_index_scheduled = False
    self._delta_index_handle = None
    if self._delta_index_task is not None or self._closed or (self._delta_index_stopped and not flush):
        return
    self._delta_index_dirty = False
    snapshot = delta.DeltaIndexStore(self._delta_index.entries())
    self._delta_index_task = asyncio.create_task(
        self._write_delta_index(snapshot), name=f"{_TASK_NAME}.transfer-delta-index-save"
    )


async def _write_delta_index(self: TransferManager, store: delta.DeltaIndexStore) -> None:
    import teleport.app.transfers as _transfers

    failed = False
    try:
        try:
            job = self._executor.submit(_save_delta_index_store, self._config_dir, store)
        except RuntimeError:
            return
        self._delta_index_job = job
        try:
            await _job_result(job, _transfers.DISK_OP_TIMEOUT)
        except DiskTimeout:
            log.warning("ghi %s quá %g s", delta.DELTA_INDEX_FILE, _transfers.DISK_OP_TIMEOUT)
        except _JobDropped:
            return
        except Exception as e:
            log.warning("không ghi được %s: %s", delta.DELTA_INDEX_FILE, _error_label(e))
            failed = True
        await job.settled()
    finally:
        if self._delta_index_task is asyncio.current_task():
            self._delta_index_task = None
    if failed and not self._delta_index_dirty:
        self._delta_index_dirty = True
        return
    if not failed:
        self._delta_index_last_write = self._loop.time()
    if self._delta_index_dirty and not self._delta_index_stopped:
        self._schedule_delta_index_save()


def _stop_delta_index(self: TransferManager) -> None:
    self._delta_index_stopped = True
    self._delta_index_scheduled = False
    handle, self._delta_index_handle = self._delta_index_handle, None
    if handle is not None:
        handle.cancel()


async def _flush_delta_index(self: TransferManager) -> None:
    import teleport.app.transfers as _transfers

    self._stop_delta_index()
    try:
        async with asyncio.timeout(_transfers.TOMBSTONE_FLUSH_TIMEOUT):
            task = self._delta_index_task
            if task is not None:
                await asyncio.wait({task})
            if self._delta_index_task is None and self._delta_index_dirty:
                self._snapshot_delta_index(flush=True)
                task = self._delta_index_task
                if task is not None:
                    await asyncio.wait({task})
    except TimeoutError:
        job = self._delta_index_job
        if job is not None:
            job.cancel()
        task = self._delta_index_task
        if task is not None:
            task.cancel()
        log.warning(
            "ghi %s chưa xong sau %g s khi đóng", delta.DELTA_INDEX_FILE, _transfers.TOMBSTONE_FLUSH_TIMEOUT
        )


def _record_receipt(self: TransferManager, info: TransferInfo) -> None:
    """Tạo và lưu biên lai có chữ ký cho lượt vừa `DONE` (best-effort, không chặn lượt)."""
    import teleport.app.transfers as _transfers

    if self._closing:
        return
    key = info.key
    pair = (key.device_id, key.transfer_id)
    empty_root = merkle_root(b"").hex()
    files: list[ReceiptFile] = []
    for idx, entry in enumerate(info.files):
        if entry.is_dir:
            continue
        root_hex = self._file_roots.get((key.direction, *pair, idx))
        if root_hex is None:
            if entry.size == 0:
                root_hex = empty_root
            else:
                log.debug(
                    "bỏ qua tạo biên lai lượt %s: thiếu root của file %d",
                    key.transfer_id[:8],
                    idx,
                )
                return
        name = sanitize_rel_path(entry.rel_path) if entry.rel_path else sanitize_filename(entry.name)
        files.append(ReceiptFile(name=name, size=entry.size, merkle_root=root_hex))
    device = self._store.get(key.device_id)
    peer_name = device.name if device is not None else key.device_id
    completed_at = datetime.datetime.fromtimestamp(math.floor(_transfers._wall_time()), datetime.UTC)
    path = receipts.receipt_path_for(self._config_dir, key.transfer_id, key.direction)
    task = asyncio.create_task(
        self._write_receipt(
            path=path,
            transfer_id=key.transfer_id,
            direction=key.direction,
            completed_at=completed_at,
            peer_device_id=key.device_id,
            peer_name=peer_name,
            files=tuple(files),
        ),
        name=f"{_TASK_NAME}.transfer-receipt",
    )
    self._receipt_tasks.add(task)
    task.add_done_callback(self._receipt_tasks.discard)


async def _write_receipt(
    self: TransferManager,
    *,
    path: Path,
    transfer_id: str,
    direction: Direction,
    completed_at: datetime.datetime,
    peer_device_id: str,
    peer_name: str,
    files: tuple[ReceiptFile, ...],
) -> None:
    import teleport.app.transfers as _transfers

    try:
        job = self._executor.submit(
            _create_and_save_receipt,
            self._identity,
            path,
            transfer_id,
            direction,
            completed_at,
            peer_device_id,
            peer_name,
            files,
        )
    except RuntimeError:
        log.warning("không ghi được biên lai lượt %s: node đã đóng", transfer_id[:8])
        return
    self._receipt_jobs.add(job)
    try:
        await _job_result(job, _transfers.DISK_OP_TIMEOUT)
    except DiskTimeout:
        log.warning("ghi biên lai lượt %s quá %g s", transfer_id[:8], _transfers.DISK_OP_TIMEOUT)
    except _JobDropped:
        return
    except Exception as e:
        log.warning("không ghi được biên lai lượt %s: %s", transfer_id[:8], _error_label(e))
    finally:
        self._receipt_jobs.discard(job)
        await job.settled()


async def _flush_receipts(self: TransferManager) -> None:
    import teleport.app.transfers as _transfers

    tasks = set(self._receipt_tasks)
    if not tasks:
        return
    try:
        async with asyncio.timeout(_transfers.TOMBSTONE_FLUSH_TIMEOUT):
            await asyncio.wait(tasks)
    except TimeoutError:
        for job in list(self._receipt_jobs):
            job.cancel()
        for task in list(self._receipt_tasks):
            task.cancel()
        log.warning("ghi biên lai chưa xong sau %g s khi đóng", _transfers.TOMBSTONE_FLUSH_TIMEOUT)
