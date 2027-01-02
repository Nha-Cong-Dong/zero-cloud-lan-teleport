"""Khôi phục lượt dở lúc khởi động và dọn thư mục tạm cho `TransferManager`."""

from __future__ import annotations

import asyncio
import datetime
import functools
import logging
import math
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from teleport.app import delta, diskio, outbox, storage, tombstones
from teleport.app.diskio import DiskJob, DiskTimeout
from teleport.app.sources import SourceFile
from teleport.app.storage import NotResumableError, ReceiveDir, ResumeHandle, StorageError, TempKind, TempScan
from teleport.app.swarm import OriginGroupState
from teleport.app.transfers_types import (
    TransferResumed,
    _DiskLane,
    _error_label,
    _job_result,
    _JobDropped,
    _late_result,
    _load_delta_index_store,
    _recency,
    _verify_outbox_entry,
    make_transfer_subfolder_name,
)
from teleport.core import transfer as core_transfer
from teleport.core.messages import CancelReason, FileEntry
from teleport.core.outbox import OutboxRecord
from teleport.core.resume_state import TombstoneRecord
from teleport.core.swarm import SwarmAction
from teleport.core.transfer import (
    Direction,
    RestoredDone,
    RestoredReceive,
    RestoredSend,
    RestoredTombstone,
    TransferAction,
    TransferKey,
)

if TYPE_CHECKING:
    from teleport.app.transfers import TransferManager

log = logging.getLogger("teleport.app.transfers")


async def restore(self: TransferManager) -> None:
    """Khôi phục lúc khởi động (mục “Khôi phục” ở docstring module); gọi đúng một lần, sau
    `start()`, trước khi mở cổng. Gọi lần hai → RuntimeError; ngoài ra chỉ ném CancelledError.

    Đọc `tombstones.json` (song song với `history.json`) và quét thư mục nhận (nếu có) qua
    `DiskExecutor`, mở lại song song
    lượt nhận dở gần nhất của mỗi máy gửi (hạn riêng mỗi lượt và hạn tổng; quá hạn hay lỗi
    thì bỏ lượt đó, để nguyên trên đĩa), rồi trong một khối đồng bộ: dựng hàng đĩa cho lượt
    mở được, gọi `engine.restore` (lời gọi engine đầu tiên, kể cả khi không có gì), phát
    `TransferResumed`, thực thi hành động. Lượt dở thừa của cùng máy gửi bị xóa
    (`discard_temp`) kèm bia mộ `expired` chưa gửi.
    """
    import teleport.app.transfers as _transfers

    if self._restore_called:
        raise RuntimeError("restore() chỉ gọi được một lần")
    self._restore_called = True
    own = self._identity.device_id
    # Lịch sử nạp song song với bia mộ (cả hai chỉ ném CancelledError), xong trước
    # `_restore_apply` vì `engine.restore` có thể sinh `TransferEnded`.
    records, outbox_records, _, delta_store = await asyncio.gather(
        self._restore_load_tombstones(),
        self._restore_load_outbox(),
        self._history.load(_transfers.DISK_OP_TIMEOUT),
        self._restore_load_delta_index(),
    )
    if not self._closing:
        self._delta_index = delta_store
    rd = self._receive_dir
    scans: list[TempScan] = []
    if rd is not None and not self._closing:
        scans = await self._restore_scan(rd)
    # Xếp loại: mỗi máy gửi giữ lượt RUNNING gần nhất; lượt thừa thành bia mộ `expired`.
    # OTHER_NODE / ORPHAN / BROKEN không đụng (để “Dọn tạm”).
    wall = _transfers._wall_time()
    trusted = self._trusted_ids()
    running: dict[str, TempScan] = {}
    extra: list[TempScan] = []
    done: list[RestoredDone] = []
    for scan in scans:
        record = scan.record
        if record is None or record.sender == own or record.sender not in trusted:
            continue
        if scan.kind is TempKind.RUNNING:
            best = running.get(record.sender)
            if best is None or _recency(scan) > _recency(best):
                if best is not None:
                    extra.append(best)
                running[record.sender] = scan
            else:
                extra.append(scan)
        elif scan.kind is TempKind.DONE and record.done_at is not None:
            age = max(0.0, wall - record.done_at.timestamp())
            done.append(RestoredDone(record.sender, record.offer, age))
    expired = str(CancelReason.EXPIRED)
    stones = [
        RestoredTombstone(s.record.sender, Direction.RECEIVE, s.transfer_id, expired, True, 0.0)
        for s in extra
        if s.record is not None
    ]
    handles: list[ResumeHandle] = []
    if rd is not None and running and not self._closing:
        handles = await self._restore_open(rd, list(running.values()))
    valid_outbox: list[tuple[OutboxRecord, list[SourceFile]]] = []
    outbox_dropped = False
    if outbox_records and not self._closing:
        eligible = [r for r in outbox_records if r.device_id != own and r.device_id in trusted]
        if len(eligible) != len(outbox_records):
            outbox_dropped = True
        verified_outbox = await self._restore_verify_outbox(eligible)
        for rec, src_files in verified_outbox:
            if src_files is None:
                outbox_dropped = True
            else:
                valid_outbox.append((rec, src_files))
    restored = self._restore_apply(rd, own, records, handles, stones, done, valid_outbox, outbox_dropped)
    # Sau các lần mở lại (không làm chậm khởi động): xóa lượt thừa, chạy nền; chỉ khi engine đã
    # nhớ bia mộ `expired` của chúng (không thì máy gửi không bao giờ biết lý do).
    if rd is not None and restored and not self._closing:
        for scan in extra:
            self._discarding.add(scan.transfer_id)  # trước khi `Node` hẹn dọn tạm
            self._spawn(self._discard_temp(rd, scan.transfer_id), "transfer-discard", disk=True, rd=rd)


async def cleanup_temps(self: TransferManager) -> int | None:
    """Dọn tạm một lần (`ReceiveDir.cleanup`, `Node` hẹn giờ); trả số thư mục lượt đã xóa.

    Bỏ qua (chụp đồng bộ ngay trước khi giao việc) `transfer_id` của mọi lượt nhận engine còn
    giữ, mọi hàng đĩa còn sống và mọi lượt thừa `restore` đang xóa (`_discarding`). Ngưỡng
    `retention`: `set_temp_retention`, chưa đặt thì `storage.TEMP_RETENTION` đọc lúc gọi. None khi:
    không có thư mục nhận, node đang đóng, lần dọn trước chưa xong, hay lần này lỗi / quá hạn
    `DISK_SYNC_TIMEOUT` (log, không ném).
    """
    import teleport.app.transfers as _transfers

    rd = self._receive_dir
    if rd is None or self._closing:
        return None
    previous = self._cleanup_job
    if previous is not None and not previous.done:
        return None
    skip = {
        info.key.transfer_id for info in self._engine.transfers() if info.key.direction is Direction.RECEIVE
    }
    skip.update(lane.transfer_id for lane in self._live_lanes)
    skip.update(self._discarding)
    retention = storage.TEMP_RETENTION if self._retention is None else self._retention
    cleanup = functools.partial(
        rd.cleanup,
        _transfers._wall_time(),
        own_device_id=self._identity.device_id,
        skip=frozenset(skip),
        retention=retention,
    )
    try:
        job = self._executor.submit(cleanup)
    except RuntimeError:  # executor đã shutdown
        return None
    self._track_job(rd, job)
    self._cleanup_job = job
    try:
        return await _job_result(job, _transfers.DISK_SYNC_TIMEOUT)
    except asyncio.CancelledError:
        if not job.cancel():
            # Đang chạy: để `close()` chờ nó (có hạn) trước khi đóng thư mục nhận.
            self._spawn(job.settled(), "transfer-cleanup-wait", disk=True)
        raise
    except Exception as e:  # DiskTimeout, `_JobDropped`, UnsafeReceiveDirError, OSError…
        log.warning("dọn tạm lỗi: %s", _error_label(e))
        return None


def _trusted_ids(self: TransferManager) -> set[str]:
    return {device.device_id for device in self._store.devices()}


async def _load_config_store[T](
    self, loader: Callable[[Path], list[T]], filename: str, empty_reason: str
) -> list[T]:
    import teleport.app.transfers as _transfers

    try:
        job = self._executor.submit(loader, self._config_dir)
    except RuntimeError:  # executor đã shutdown
        return []
    try:
        async with asyncio.timeout(_transfers.DISK_OP_TIMEOUT):
            return await _job_result(job, None)
    except asyncio.CancelledError:
        job.cancel()
        raise
    except Exception as e:  # gồm TimeoutError của `asyncio.timeout`, `_JobDropped`
        job.cancel()
        log.warning("không đọc được %s (%s), %s", filename, _error_label(e), empty_reason)
        return []


async def _restore_load_tombstones(self: TransferManager) -> list[TombstoneRecord]:
    """Bước 1 của `restore`: `tombstones.load` qua executor; hạn `DISK_OP_TIMEOUT`."""
    return await self._load_config_store(
        lambda p: tombstones.load(p), tombstones.TOMBSTONES_NAME, "coi như không có bia mộ"
    )


async def _restore_load_outbox(self: TransferManager) -> list[OutboxRecord]:
    """Đọc `outbox.json` qua executor (chỉ khi `suspend_sends=True`); hạn `DISK_OP_TIMEOUT`."""
    if not self._suspend_sends:
        return []
    return await self._load_config_store(lambda p: outbox.load(p), outbox.OUTBOX_NAME, "bỏ qua hàng đợi gửi")


async def _restore_load_delta_index(self: TransferManager) -> delta.DeltaIndexStore:
    """Đọc `delta_index.json` qua executor; lỗi trả kho rỗng."""
    import teleport.app.transfers as _transfers

    try:
        job = self._executor.submit(_load_delta_index_store, self._config_dir)
    except RuntimeError:
        return delta.DeltaIndexStore()
    try:
        async with asyncio.timeout(_transfers.DISK_OP_TIMEOUT):
            return await _job_result(job, None)
    except asyncio.CancelledError:
        job.cancel()
        raise
    except Exception as e:
        job.cancel()
        log.debug(
            "không đọc được %s (%s), khởi tạo chỉ mục rỗng",
            delta.DELTA_INDEX_FILE,
            _error_label(e),
        )
        return delta.DeltaIndexStore()


async def _restore_verify_outbox(
    self: TransferManager, records: list[OutboxRecord]
) -> list[tuple[OutboxRecord, list[SourceFile] | None]]:
    """Kiểm lại nguồn trên đĩa song song cho từng mục trong `records`; lỗi/hết hạn → None."""

    import teleport.app.transfers as _transfers

    async def verify_one(rec: OutboxRecord) -> tuple[OutboxRecord, list[SourceFile] | None]:
        try:
            job = self._executor.submit(_verify_outbox_entry, rec)
        except RuntimeError:
            return rec, None
        try:
            async with asyncio.timeout(_transfers.DISK_OP_TIMEOUT):
                files = await _job_result(job, None)
        except asyncio.CancelledError:
            job.cancel()
            raise
        except Exception as e:
            job.cancel()
            log.info("bỏ qua lượt gửi khôi phục %s: %s", rec.offer.transfer_id[:8], _error_label(e))
            return rec, None
        return rec, files

    return list(await asyncio.gather(*(verify_one(rec) for rec in records)))


async def _restore_scan(self: TransferManager, rd: ReceiveDir) -> list[TempScan]:
    """Bước 2 của `restore`: `scan_temps` qua executor (`trusted_ids` chụp ngay trước khi giao
    việc); hạn `DISK_SYNC_TIMEOUT` bao cả lúc chờ bắt đầu. Quá hạn hay lỗi → rỗng, WARNING."""
    import teleport.app.transfers as _transfers

    trusted = sorted(self._trusted_ids())
    try:
        job = self._executor.submit(rd.scan_temps, self._identity.device_id, trusted)
    except RuntimeError:  # executor đã shutdown
        return []
    self._track_job(rd, job)  # quá hạn mà vẫn chạy: thư mục này chưa được đóng
    try:
        async with asyncio.timeout(_transfers.DISK_SYNC_TIMEOUT):
            return await _job_result(job, None)
    except asyncio.CancelledError:
        job.cancel()
        raise
    except Exception as e:  # gồm TimeoutError của `asyncio.timeout`, UnsafeReceiveDirError, OSError
        job.cancel()
        log.warning("không quét được thư mục nhận (%s): không khôi phục lượt nhận nào", _error_label(e))
        return []


async def _restore_open(self: TransferManager, rd: ReceiveDir, scans: list[TempScan]) -> list[ResumeHandle]:
    """Bước 4 của `restore`: `open_for_resume` song song cho mỗi lượt trong `scans`.

    Mỗi lượt có `threading.Event` `stop` riêng (`abort_now` đặt) và hạn `DISK_SYNC_TIMEOUT`
    tính từ lúc thread bắt đầu; cả bước có hạn tổng `DISK_SYNC_TIMEOUT × ⌈k / DISK_THREADS⌉`
    bao cả lúc chờ bắt đầu. Lượt quá hạn hay lỗi bị bỏ, để nguyên trên đĩa: việc chưa bắt đầu
    bị hủy; việc đang chạy được `stop`, kết quả tới muộn bị đóng (`close_temp`) sau `settled()`.
    Lỗi chỉ log INFO (`transfer_id[:8]` + loại lỗi).
    """
    import teleport.app.transfers as _transfers

    jobs: list[tuple[TempScan, DiskJob[ResumeHandle], threading.Event]] = []
    for scan in scans:
        stop = threading.Event()
        try:
            job = self._executor.submit(functools.partial(rd.open_for_resume, scan, stop=stop))
        except RuntimeError:  # executor đã shutdown
            break
        self._track_job(rd, job)
        self._restore_stops.add(stop)
        jobs.append((scan, job, stop))
    handles: dict[str, ResumeHandle] = {}

    async def open_one(scan: TempScan, job: DiskJob[ResumeHandle], stop: threading.Event) -> None:
        import teleport.app.transfers as _transfers

        label = scan.transfer_id[:8]
        try:
            handles[scan.transfer_id] = await _job_result(job, _transfers.DISK_SYNC_TIMEOUT)
        except DiskTimeout:
            stop.set()
            log.info(
                "mở lại lượt %s quá %g s: bỏ qua, để nguyên trên đĩa", label, _transfers.DISK_SYNC_TIMEOUT
            )
        except (NotResumableError, StorageError, ValueError, OSError, _JobDropped) as e:
            log.info("không mở lại được lượt %s: %s", label, _error_label(e))
        except Exception:
            log.exception("lỗi khi mở lại lượt %s", label)

    completed = False
    try:
        rounds = math.ceil(len(jobs) / max(1, diskio.DISK_THREADS))
        try:
            async with asyncio.timeout(_transfers.DISK_SYNC_TIMEOUT * rounds):
                await asyncio.gather(*(open_one(*item) for item in jobs))
        except TimeoutError:
            log.info("mở lại lượt nhận dở quá hạn tổng: bỏ qua các lượt chưa xong")
        completed = True
    finally:
        for scan, job, stop in jobs:
            self._restore_stops.discard(stop)
            handle = handles.get(scan.transfer_id)
            if handle is not None:
                if not completed:  # bị hủy trước khi trao cho engine: chỉ đóng handle
                    close = self._close_temp(rd, handle.temp)
                    self._spawn(close, "transfer-restore-close", disk=True, rd=rd)
                continue
            if job.cancel():  # chưa bắt đầu: bỏ
                continue
            stop.set()
            self._spawn(self._close_late_handle(rd, job), "transfer-restore-late", disk=True, rd=rd)
    return [handles[scan.transfer_id] for scan, _, _ in jobs if scan.transfer_id in handles]


async def _close_late_handle(self: TransferManager, rd: ReceiveDir, job: DiskJob[ResumeHandle]) -> None:
    """`open_for_resume` đã bị bỏ (quá hạn): chờ việc thật sự xong, đóng handle nếu nó mở được.

    `rd`: thư mục nhận của lần khôi phục (thư mục nhận hiện tại có thể đã đổi).
    """
    await job.settled()
    handle = await _late_result(job)
    if handle is not None:
        await self._close_temp(rd, handle.temp)


def _restore_apply(
    self: TransferManager,
    rd: ReceiveDir | None,
    own: str,
    records: list[TombstoneRecord],
    handles: list[ResumeHandle],
    extra: list[RestoredTombstone],
    done: list[RestoredDone],
    valid_outbox: list[tuple[OutboxRecord, list[SourceFile]]],
    outbox_dropped: bool,
) -> bool:
    """Bước 5 của `restore`: một khối đồng bộ, không `await` (mục “Khôi phục” ở docstring module).

    Trả True khi engine đã nạp bia mộ (kể cả bia mộ `expired` của lượt thừa); False khi node
    đang đóng hay cả hai lần `engine.restore` đều lỗi: khi đó không được xóa lượt thừa.
    """
    # `rd`: thư mục `restore` đã mở lại `handles` (None khi không có thư mục nhận).
    import teleport.app.transfers as _transfers

    if self._closing:
        for handle in handles:
            assert rd is not None
            self._spawn(self._close_temp(rd, handle.temp), "transfer-restore-close", disk=True, rd=rd)
        return False
    wall = _transfers._wall_time()
    trusted = self._trusted_ids()
    receives: list[RestoredReceive] = []
    lanes: list[_DiskLane] = []
    senders: set[str] = set()
    for handle in handles:
        record = handle.record
        sender, transfer_id = record.sender, handle.temp.transfer_id
        pair = (sender, transfer_id)
        assert rd is not None
        if sender == own or sender not in trusted or sender in senders or pair in self._lanes:
            self._spawn(self._close_temp(rd, handle.temp), "transfer-restore-close", disk=True, rd=rd)
            continue
        senders.add(sender)
        receives.append(
            RestoredReceive(
                device_id=sender,
                offer=record.offer,
                file_index=handle.file_index,
                bits=handle.bits,
                leaves=handle.leaves,  # trao quyền sở hữu cho engine
                part_blocks=handle.part_blocks,
                age=max(0.0, wall - handle.last_activity),
                selected_indices=record.selected_indices,
            )
        )
        # Hàng đĩa có trước khi thực thi hành động: `RemoveTemp` / `SuspendTemp` của lượt áp
        # vào đúng thư mục đã mở.
        lane = _DiskLane(sender, transfer_id, rd=rd, temp=handle.temp, parts={handle.file_index: handle.part})
        if self._engine.swarm_enabled and record.offer.swarm is not None:
            self._recv_groups[pair] = (sender, record.offer.swarm.group_id)
            lane.swarm_origin = sender
            lane.swarm_group = record.offer.swarm.group_id
        if record.subfolder:
            lane.subfolder = record.subfolder
        elif self._create_subfolder and os.environ.get("TELEPORT_DISABLE_SUBFOLDER") != "1":
            dev = self._store.get(sender)
            dname = dev.name if dev and dev.name else None
            ts = datetime.datetime.fromtimestamp(handle.last_activity)
            lane.subfolder = make_transfer_subfolder_name(dname, timestamp=ts)
        self._lanes[pair] = lane
        self._live_lanes.add(lane)
        lanes.append(lane)
        self._spawn(self._run_lane(lane), f"transfer-disk {transfer_id[:8]}", disk=True, rd=rd)
    try:
        stones = tombstones.to_restored(records, trusted, wall)
    except Exception:  # phòng thủ: mục đã qua `TombstoneRecord`, không được lỗi
        log.exception("không đổi được bia mộ đã đọc")
        stones = []
    kept_extra = [s for s in extra if s.device_id != own and s.device_id in trusted]
    stones.extend(kept_extra)
    dones = [d for d in done if d.device_id != own and d.device_id in trusted]
    deduped_sends: dict[tuple[str, str], tuple[OutboxRecord, list[SourceFile]]] = {}
    for rec, src_files in valid_outbox:
        pair = (rec.device_id, rec.offer.transfer_id)
        if pair in deduped_sends:
            outbox_dropped = True
        deduped_sends[pair] = (rec, src_files)
    send_entries: list[tuple[RestoredSend, OutboxRecord]] = []
    restored_sends: list[RestoredSend] = []
    for pair, (rec, src_files) in deduped_sends.items():
        item = outbox.to_restored_send(rec, wall)
        send_entries.append((item, rec))
        restored_sends.append(item)
        self._sources[pair] = src_files
        self._outbox_records[pair] = rec
    actions, restored, sends_ok = self._restore_engine(receives, stones, dones, lanes, restored_sends)
    if not sends_ok:
        for pair in deduped_sends:
            self._sources.pop(pair, None)
            self._outbox_records.pop(pair, None)
    grace = core_transfer.RECONNECT_GRACE
    self._dispatching = True  # callback gọi engine lúc này → hoãn
    try:
        for r in receives:
            key = TransferKey(r.device_id, Direction.RECEIVE, r.offer.transfer_id)
            info = self._engine.info(key)
            if info is not None and r.age < grace:
                self._emit(TransferResumed(info))
        restored_origin_groups: dict[str, tuple[tuple[FileEntry, ...], list[SourceFile], dict[str, str]]] = {}
        if sends_ok:
            for item, rec in send_entries:
                pair = (rec.device_id, rec.offer.transfer_id)
                key = TransferKey(rec.device_id, Direction.SEND, rec.offer.transfer_id)
                info = self._engine.info(key)
                if info is None:
                    self._sources.pop(pair, None)
                    self._outbox_records.pop(pair, None)
                    outbox_dropped = True
                elif item.age < grace:
                    self._emit(TransferResumed(info))
                if info is not None:
                    for fidx, root_hex in rec.roots:
                        self._file_roots[(Direction.SEND, rec.device_id, rec.offer.transfer_id, fidx)] = (
                            root_hex
                        )
                    if rec.offer.swarm is not None and self._engine.swarm_enabled:
                        gid = rec.offer.swarm.group_id
                        self._origin_transfer_to_group[pair] = gid
                        grp = restored_origin_groups.setdefault(
                            gid, (rec.offer.files, list(self._sources[pair]), {})
                        )
                        grp[2][rec.device_id] = rec.offer.transfer_id
    finally:
        self._dispatching = False
    self._dispatch_now(actions)
    now = self._loop.time()
    swarm_restore_actions: list[SwarmAction] = []
    for r in receives:
        rkey = TransferKey(r.device_id, Direction.RECEIVE, r.offer.transfer_id)
        if self._engine.info(rkey) is not None and r.offer.swarm is not None and self._engine.swarm_enabled:
            sw = r.offer.swarm
            self._swarm.register_receiver(
                r.device_id,
                sw.group_id,
                r.offer.transfer_id,
                r.offer.files,
                sw.peers,
                tuple(trusted),
                now,
            )
            swarm_restore_actions.extend(
                self._swarm.join_receiver(
                    r.device_id,
                    sw.group_id,
                    now,
                    file_index=r.file_index,
                    have_bits=r.bits,
                )
            )
    for gid, (files_tuple, src_files, peer_map) in restored_origin_groups.items():
        self._origin_groups[gid] = OriginGroupState(
            group_id=gid,
            files=src_files,
            peer_transfers=peer_map,
        )
        swarm_restore_actions.extend(self._swarm.start_origin(gid, files_tuple, list(peer_map.items()), now))
    if swarm_restore_actions:
        self._swarm_dispatch_now(swarm_restore_actions)
    self._drain_deferred()
    if restored and kept_extra:
        self._tomb_dirty = True
        self._schedule_tombstone_snapshot()
    if self._suspend_sends and restored and sends_ok and outbox_dropped:
        self._outbox_dirty = True
        self._schedule_outbox_save()
    return restored


def _restore_engine(
    self: TransferManager,
    receives: list[RestoredReceive],
    stones: list[RestoredTombstone],
    dones: list[RestoredDone],
    lanes: list[_DiskLane],
    sends: list[RestoredSend],
) -> tuple[list[TransferAction], bool, bool]:
    """`engine.restore` trực tiếp → (hành động, engine đã nạp bia mộ chưa, khôi phục gửi ok).

    Ném lỗi → gọi lại đúng một lần không kèm lượt dở, rồi đóng các hàng vừa dựng kiểu tạm
    dừng (`close_temp`, không xóa gì). Cả hai lần đều lỗi → `([], False, False)`: bên gọi không
    xóa lượt thừa và không ghi `tombstones.json` / `outbox.json`.
    """
    try:
        actions = self._engine.restore(
            receives=receives,
            tombstones=stones,
            done=dones,
            now=self._loop.time(),
            sends=sends,
        )
        return actions, True, True
    except RuntimeError:
        # Engine đã có lời gọi khác trước `restore` (không được xảy ra: `restore` chạy trước khi mở cổng).
        log.error("TransferEngine đã chạy trước restore(): không khôi phục được gì")
        actions, ok = [], False
    except Exception:
        log.exception("TransferEngine.restore ném lỗi; khôi phục lại không kèm lượt dở")
        try:
            actions = self._engine.restore(
                receives=(),
                tombstones=stones,
                done=dones,
                now=self._loop.time(),
                sends=(),
            )
            ok = True
        except Exception:
            log.exception("TransferEngine.restore ném lỗi lần hai")
            actions, ok = [], False
    for lane in lanes:
        lane.suspended = True
        self._close_lane(lane)
    return actions, ok, False


async def _discard_temp(self: TransferManager, rd: ReceiveDir, transfer_id: str) -> None:
    """Lượt nhận dở thừa của một máy gửi (`restore`): `discard_temp`, chờ `settled()`; lỗi → INFO."""
    try:
        await self._discard_temp_job(rd, transfer_id)
    finally:
        self._discarding.discard(transfer_id)


async def _discard_temp_job(self: TransferManager, rd: ReceiveDir, transfer_id: str) -> None:
    discard = functools.partial(rd.discard_temp, transfer_id, own_device_id=self._identity.device_id)
    try:
        job = self._executor.submit(discard)
    except RuntimeError:  # executor đã shutdown
        return
    await job.settled()
    if not job.started:
        return
    try:
        await job.result(None)
    except Exception as e:
        log.info("không xóa được lượt nhận dở thừa %s: %s", transfer_id[:8], _error_label(e))
