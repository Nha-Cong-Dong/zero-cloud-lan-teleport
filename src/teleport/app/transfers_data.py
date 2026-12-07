"""Kết nối dữ liệu, giới hạn tốc độ và truyền khối trên `TransferManager`."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
from typing import TYPE_CHECKING, Any

from teleport.app import delta, sources
from teleport.app.diskio import DiskJob, DiskTimeout
from teleport.app.sources import SourceChanged, SourceReader
from teleport.app.storage import ReceiveDir
from teleport.app.transfers_types import (
    _DataSlot,
    _error_label,
    _job_result,
    _JobDropped,
    _late_result,
    _ReadJobs,
    _sha256,
)
from teleport.core.blocks import BlockError
from teleport.core.transfer import CheckDelta, CheckSource, CheckSpace, OpenData, ReceiveBlocks, SendBlocks
from teleport.net.connection import ConnectionLostError, IdentityMismatch, VersionMismatch

if TYPE_CHECKING:
    from teleport.app.transfers import TransferManager

log = logging.getLogger("teleport.app.transfers")


def _finish_slot(self: TransferManager, slot: _DataSlot, *, abort: bool) -> None:
    """Gỡ kết nối dữ liệu khỏi bảng, cắt nó (trừ khi đã đóng gọn), đánh thức bên chờ."""
    slot.closed = True
    if self._data.get(slot.data_id) is slot:
        del self._data[slot.data_id]
    if abort:
        slot.conn.abort()
    slot.wake.set()
    slot.done.set()


def _open_data(self: TransferManager, a: OpenData) -> None:
    ctl = self._controls.get(a.device_id)
    device = self._store.get(a.device_id)
    if self._closing or ctl is None or ctl.control_id != a.control_id or device is None:
        # Engine không có hạn chờ cho `OpenData`: luôn báo kết quả (giao sau).
        self._call(self._engine.outgoing_data_failed, a.device_id, a.control_id, a.message)
        return
    peer = ctl.conn.peer
    self._spawn(
        self._open_data_task(a, peer.address, peer.port, device.cert_pem),
        f"transfer-open {a.message.transfer_id[:8]}",
    )


async def _open_data_task(self: TransferManager, a: OpenData, address: str, port: int, cert_pem: str) -> None:
    import teleport.app.transfers as _transfers

    device_id = a.device_id
    try:
        conn = await _transfers.open_data(address, port, self._identity, self._hello, cert_pem, a.message)
    except (IdentityMismatch, VersionMismatch) as e:
        # Đúng địa chỉ:cổng của một kết nối điều khiển đã kiểm chứng chỉ mà danh tính hay phiên
        # bản khác: không phải tường lửa. Đóng kết nối điều khiển để lần nối lại báo đúng lỗi.
        log.warning("kết nối dữ liệu tới %s: %s, đóng kết nối điều khiển", device_id[:8], type(e).__name__)
        ctl = self._controls.get(device_id)
        if ctl is not None and ctl.control_id == a.control_id:
            ctl.conn.abort()
        self._call(self._engine.outgoing_data_failed, device_id, a.control_id, a.message)
        return
    except (ValueError, TypeError):
        log.exception("lỗi khi mở kết nối dữ liệu tới %s", device_id[:8])
        self._call(self._engine.outgoing_data_failed, device_id, a.control_id, a.message)
        return
    except Exception as e:
        log.debug("không mở được kết nối dữ liệu tới %s: %s", device_id[:8], type(e).__name__)
        self._call(self._engine.outgoing_data_failed, device_id, a.control_id, a.message)
        return
    if self._closing:
        conn.abort()
        self._call(self._engine.outgoing_data_failed, device_id, a.control_id, a.message)
        return
    slot = _DataSlot(self._new_id(), device_id, conn)
    self._data[slot.data_id] = slot
    self._call(self._engine.outgoing_data, device_id, a.control_id, slot.data_id, a.message)
    if slot.task is None and not slot.closed:
        # Engine ném lỗi (đã ghi log) hoặc không giữ kết nối: không để nó treo.
        self._finish_slot(slot, abort=True)


def _start_data_task(self: TransferManager, a: SendBlocks | ReceiveBlocks) -> None:
    slot = self._data.get(a.data_id)
    if slot is not None and slot.task is not None:
        log.error("kết nối dữ liệu %d đã có task", a.data_id)
        return
    if slot is None or slot.closed or self._closing:
        if slot is not None:
            self._finish_slot(slot, abort=True)
        self._call(self._engine.data_closed, a.device_id, a.data_id, False)
        return
    if isinstance(a, SendBlocks):
        slot.task = self._spawn(self._send_blocks(slot, a), f"transfer-send {a.transfer_id[:8]}")
    else:
        slot.task = self._spawn(self._receive_blocks(slot, a), f"transfer-recv {a.transfer_id[:8]}")


async def _before_chunk(self: TransferManager, n: int) -> None:
    """Móc giới hạn tốc độ của `write_block` (công thức ở docstring `core/ratelimit.py`)."""
    bucket = self._bucket
    if bucket is None:
        return
    delay = bucket.delay(n, self._loop.time())
    if delay > 0:
        await asyncio.sleep(delay)
    bucket.take(n, self._loop.time())


async def _count_chunk(self: TransferManager, pair: tuple[str, str], n: int) -> None:
    """Móc `before_chunk` của một lượt gửi: giới hạn tốc độ, rồi cộng `n` vào `payload_sent`.

    Đếm trước khi đoạn được ghi (cận trên, `TransferFinished`); lượt đã kết thúc thì không đếm.
    """
    await self._before_chunk(n)
    if pair in self._sources:
        self._payload_sent[pair] = self._payload_sent.get(pair, 0) + n


async def _acquire_send_slot(self: TransferManager, slot: _DataSlot) -> bool:
    """Có giới hạn tốc độ: chờ một chỗ trong `MAX_LIMITED_SENDS` (dừng chờ khi kết nối bị đóng)."""
    if self._bucket is None:
        return False
    while not slot.closed:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(0.5):
                await self._send_slots.acquire()
                return True
    return False


async def _send_blocks(self: TransferManager, slot: _DataSlot, a: SendBlocks) -> None:
    """`SendBlocks` (hợp đồng mục 3). Kết thúc: cắt kết nối (trừ khi đã đóng gọn), báo engine."""
    device_id, data_id = a.device_id, a.data_id
    jobs = _ReadJobs()
    limited = False
    graceful = False
    result: tuple[str, bool] | None = None  # ("closed" | "source", cờ)
    try:
        limited = await self._acquire_send_slot(slot)
        if not slot.closed:
            graceful = await self._send_file(slot, a, jobs)
            if graceful:
                result = ("closed", True)
    except ConnectionLostError:
        result = ("closed", False)
    except SourceChanged:
        result = ("source", True)
    except (OSError, DiskTimeout, _JobDropped) as e:
        label = _error_label(e)
        log.info("đọc file nguồn của lượt %s, file %d lỗi: %s", a.transfer_id[:8], a.file_index, label)
        result = ("source", False)
    except Exception:
        log.exception("lỗi khi gửi khối của lượt %s, file %d", a.transfer_id[:8], a.file_index)
        result = ("source", False)
    finally:
        if limited:
            self._send_slots.release()
        if jobs.open is not None:
            # File nguồn chỉ đóng sau khi mọi việc mở/đọc đã thật sự xong (`SourceReader` không
            # thread-safe; việc quá hạn vẫn chạy trong thread).
            pending = [j for j in (jobs.open, jobs.current, jobs.ahead) if j is not None]
            self._spawn(self._close_reader(jobs.open, pending), "transfer-source-close", disk=True)
        self._finish_slot(slot, abort=not graceful)
    if result is None or slot.engine_closed:
        return
    kind, flag = result
    if kind == "closed":
        self._call(self._engine.data_closed, device_id, data_id, flag)
    else:
        self._call(self._engine.source_failed, device_id, a.transfer_id, a.file_index, flag)


async def _send_file(self: TransferManager, slot: _DataSlot, a: SendBlocks, jobs: _ReadJobs) -> bool:
    """Ghi khung cho mọi khối thiếu, đọc trước một khối trong lúc ghi khối hiện tại.

    True: đã ghi hết rồi đóng gọn; False: dừng vì engine đóng kết nối. Lỗi bay ra.
    """
    import teleport.app.transfers as _transfers

    device_id, data_id = a.device_id, a.data_id
    files = self._sources.get((device_id, a.transfer_id))
    if files is None or not 0 <= a.file_index < len(files):
        raise RuntimeError("không có file nguồn của lượt")
    source = files[a.file_index]
    before_chunk = functools.partial(self._count_chunk, (device_id, a.transfer_id))
    jobs.open = self._executor.submit(sources.SourceReader.open, source.path, source.entry)
    reader = await _job_result(jobs.open, _transfers.DISK_OP_TIMEOUT)
    missing = a.have.missing()
    index = next(missing, None)
    if index is not None:
        jobs.ahead = self._executor.submit(reader.read_block, index)
    while index is not None and jobs.ahead is not None:
        jobs.current, jobs.ahead = jobs.ahead, None
        payload, digest = await _job_result(jobs.current, _transfers.DISK_OP_TIMEOUT)
        following = next(missing, None)
        if following is not None:
            jobs.ahead = self._executor.submit(reader.read_block, following)
        if slot.closed:
            return False
        if not self._call(self._engine.block_read, device_id, data_id, index, digest):
            raise RuntimeError("engine từ chối block_read")
        if slot.closed:  # kết quả có `CloseData` của kết nối này: không ghi khung
            return False
        await slot.conn.write_block(index, digest, payload, before_chunk=before_chunk)
        del payload
        index = following
    await slot.conn.close()  # hết khối: đóng gọn, bên nhận đọc hết phần đuôi
    return True


async def _close_reader(
    self: TransferManager, open_job: DiskJob[SourceReader], jobs: list[DiskJob[Any]]
) -> None:
    """Đóng file nguồn sau khi mọi việc đọc đã thật sự xong (kể cả việc mở/đọc đã quá hạn)."""
    for job in jobs:
        await job.settled()
    reader = await _late_result(open_job)
    if reader is None:
        return
    try:
        job = self._executor.submit(reader.close)
    except RuntimeError:  # executor đã shutdown; mọi việc đọc đã xong ở trên
        reader.close()
        return
    await job.settled()
    if not job.started:  # bị shutdown bỏ trước khi chạy
        reader.close()


async def _wait_write_room(self: TransferManager, slot: _DataSlot, pair: tuple[str, str]) -> None:
    """Chờ hàng ghi của lượt có chỗ (< `WRITE_QUEUE_BLOCKS`); thức cả khi kết nối / hàng đĩa đóng."""
    import teleport.app.transfers as _transfers

    while not slot.closed:
        lane = self._lanes.get(pair)
        if lane is None or lane.failed or lane.closing or lane.pending_writes < _transfers.WRITE_QUEUE_BLOCKS:
            return
        slot.wake.clear()
        lane.waiters.add(slot.wake)
        try:
            await slot.wake.wait()
        finally:
            lane.waiters.discard(slot.wake)


async def _receive_blocks(self: TransferManager, slot: _DataSlot, a: ReceiveBlocks) -> None:
    """`ReceiveBlocks` (hợp đồng mục 4): đọc khung, so hash ngoài loop, báo engine."""
    device_id, data_id = a.device_id, a.data_id
    pair = (device_id, a.transfer_id)
    conn = slot.conn
    result: str | None = None  # "closed" | "bad"
    try:
        while not slot.closed:
            await self._wait_write_room(slot, pair)
            if slot.closed:
                break
            try:
                frame = await conn.read_block(size=a.size)
            except BlockError:
                result = "bad"
                break
            if frame is None:
                result = "closed"
                break
            header, payload = frame
            digest = await asyncio.to_thread(_sha256, payload)
            if slot.closed:
                break
            if digest != header.sha256:
                result = "bad"
                break
            key = (device_id, a.transfer_id, a.file_index, header.index)
            self._payloads[key] = payload
            try:
                self._call(self._engine.block_received, device_id, data_id, header.index, digest)
            finally:
                # Engine không phát `WriteBlock` cho khối trùng, sai thứ tự hay kết nối đã quên:
                # payload chỉ còn sống trong thao tác `WriteBlock` của hàng đĩa.
                self._payloads.pop(key, None)
            del frame, payload
    except ConnectionLostError:
        result = "closed"
    except Exception:
        log.exception("lỗi khi nhận khối của lượt %s, file %d", a.transfer_id[:8], a.file_index)
        result = "closed"
    finally:
        self._finish_slot(slot, abort=True)
    if result is None or slot.engine_closed:
        return
    if result == "bad":
        self._call(self._engine.block_bad, device_id, data_id)
    else:
        self._call(self._engine.data_closed, device_id, data_id, False)


async def _check_space(self: TransferManager, a: CheckSpace, rd: ReceiveDir | None) -> None:
    import teleport.app.transfers as _transfers

    free: int | None = None
    max_size: int | None = None
    if rd is not None and not self._closing:
        job = None
        try:
            job = self._executor.submit(rd.volume_info)
            self._track_job(rd, job)
            info = await _job_result(job, _transfers.DISK_OP_TIMEOUT)
        except asyncio.CancelledError:
            if job is not None:
                job.cancel()
            raise
        except Exception as e:  # gồm DiskTimeout, `_JobDropped`, RuntimeError sau shutdown
            log.info("không đọc được dung lượng thư mục nhận: %s", _error_label(e))
        else:
            free, max_size = info.free_bytes, info.max_file_size
    self._call(self._engine.space_checked, a.device_id, a.transfer_id, free, max_size, check_id=a.check_id)


async def _check_source(self: TransferManager, a: CheckSource) -> None:
    import teleport.app.transfers as _transfers

    files = self._sources.get((a.device_id, a.transfer_id))
    if files is None or not 0 <= a.file_index < len(files) or self._closing:
        self._call(self._engine.source_failed, a.device_id, a.transfer_id, a.file_index, False)
        return
    source_entry = files[a.file_index].entry
    job = None
    try:
        if source_entry.is_dir:
            job = self._executor.submit(
                sources.check_source,
                files[a.file_index].path,
                a.leaves,
                True,
            )
        elif a.unhashed is not None:
            job = self._executor.submit(
                functools.partial(
                    sources.check_source,
                    files[a.file_index].path,
                    a.leaves,
                    unhashed=a.unhashed,
                )
            )
        else:
            job = self._executor.submit(
                sources.check_source,
                files[a.file_index].path,
                a.leaves,
            )
        size, mtime, root = await _job_result(job, _transfers.DISK_OP_TIMEOUT)
    except asyncio.CancelledError:
        if job is not None:
            job.cancel()
        raise
    except SourceChanged:
        self._call(self._engine.source_failed, a.device_id, a.transfer_id, a.file_index, True)
        return
    except Exception as e:
        label = _error_label(e)
        log.info("kiểm file nguồn của lượt %s, file %d lỗi: %s", a.transfer_id[:8], a.file_index, label)
        self._call(self._engine.source_failed, a.device_id, a.transfer_id, a.file_index, False)
        return
    self._call(self._engine.source_checked, a.device_id, a.transfer_id, a.file_index, size, mtime, root)


async def _check_delta(self: TransferManager, a: CheckDelta) -> None:
    import teleport.app.transfers as _transfers

    files = self._sources.get((a.device_id, a.transfer_id))
    if files is None or a.file_index >= len(files):
        self._call(self._engine.delta_checked, a.device_id, a.transfer_id, a.file_index, a.seq, ())
        return
    src_file = files[a.file_index]
    job: DiskJob[list[tuple[int, bytes]]] | None = None
    try:
        job = self._executor.submit(
            functools.partial(
                delta.check_source_blocks,
                src_file.path,
                src_file.entry.size,
                a.hashes,
                expected_mtime=src_file.entry.mtime,
            )
        )
        matched = await _job_result(job, _transfers.DISK_OP_TIMEOUT)
    except asyncio.CancelledError:
        if job is not None:
            job.cancel()
        raise
    except SourceChanged:
        self._call(self._engine.source_failed, a.device_id, a.transfer_id, a.file_index, True)
        return
    except Exception as e:
        log.debug(
            "kiểm khối delta của lượt %s, file %d lỗi: %s",
            a.transfer_id[:8],
            a.file_index,
            _error_label(e),
        )
        self._call(self._engine.delta_checked, a.device_id, a.transfer_id, a.file_index, a.seq, ())
        return
    self._call(self._engine.delta_checked, a.device_id, a.transfer_id, a.file_index, a.seq, matched)
