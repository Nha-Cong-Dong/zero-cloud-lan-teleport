"""Hàng đợi đĩa FIFO theo lượt nhận và chuẩn bị Smart Delta cho `TransferManager`."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import os
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from teleport.app import delta
from teleport.app.diskio import DiskJob
from teleport.app.storage import (
    PartFile,
    ReceiveDir,
    ReceiveDirMissingError,
    RereadStopped,
    ResumeMode,
    TempExistsError,
    TransferTemp,
)
from teleport.app.transfers_types import (
    _DISK_OPS,
    _deliver_routed_and_prune,
    _DiskLane,
    _error_label,
    _find_basis_with_size,
    _job_result,
    _JobDropped,
    _LaneAction,
    _late_result,
    _reread_compare,
    make_transfer_subfolder_name,
)
from teleport.core.bitfield import Bitfield
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, block_count
from teleport.core.delta import (
    DELTA_SAMPLE_THRESHOLD,
    delta_lookup_key,
    remaining_batches,
    sample_block_indices,
)
from teleport.core.resume_state import TransferRecord
from teleport.core.routing import match_routing_rule
from teleport.core.transfer import (
    ClearBlocks,
    CreateTemp,
    Direction,
    DiskOp,
    FailureDetail,
    Finalize,
    OpenPart,
    PrepareDelta,
    Reread,
    SyncPart,
    TransferKey,
    WriteBlock,
)
from teleport.core.transfer_types import SMALL_FINALIZE_BATCH

if TYPE_CHECKING:
    from teleport.app.transfers import TransferManager

log = logging.getLogger("teleport.app.transfers")


def _create_lane(self: TransferManager, a: CreateTemp) -> None:
    pair = (a.device_id, a.transfer_id)
    if pair in self._lanes:
        log.error("lượt %s đã có hàng đĩa", a.transfer_id[:8])
        self._call(self._engine.storage_failed, a.device_id, a.transfer_id, DiskOp.CREATE_TEMP)
        return
    lane = _DiskLane(a.device_id, a.transfer_id, rd=self._receive_dir)
    if a.offer.swarm is not None and self._engine.swarm_enabled:
        self._recv_groups[pair] = (a.device_id, a.offer.swarm.group_id)
        lane.swarm_origin = a.device_id
        lane.swarm_group = a.offer.swarm.group_id
        lane.swarm_join_pending = (a.device_id, a.offer.swarm.group_id, None)
        if not self._swarm.is_receiver(a.device_id, a.offer.swarm.group_id):
            self._register_swarm_offer(a.device_id, a.offer)
    if self._create_subfolder and os.environ.get("TELEPORT_DISABLE_SUBFOLDER") != "1":
        dev = self._store.get(a.device_id)
        dname = dev.name if dev and dev.name else None
        lane.subfolder = make_transfer_subfolder_name(dname)
    self._lanes[pair] = lane
    self._live_lanes.add(lane)
    if lane.rd is None or self._closing:
        # Không tạo được: hàng đĩa ở trạng thái lỗi, các thao tác sau của lượt bị bỏ im lặng
        # tới khi lượt kết thúc (engine nhận `storage_failed` đúng một lần).
        self._fail_lane(lane, DiskOp.CREATE_TEMP)
    else:
        lane.ops.append((a, None))
    self._spawn(self._run_lane(lane), f"transfer-disk {a.transfer_id[:8]}", disk=True, rd=lane.rd)


def _lane_for(self: TransferManager, action: _LaneAction) -> _DiskLane | None:
    lane = self._lanes.get((action.device_id, action.transfer_id))
    if lane is None:
        log.error("không có hàng đĩa cho %s của lượt %s", type(action).__name__, action.transfer_id[:8])
        op = _DISK_OPS[type(action)]
        self._call(self._engine.storage_failed, action.device_id, action.transfer_id, op)
    return lane


def _enqueue_write(self: TransferManager, a: WriteBlock) -> None:
    payload = self._payloads.pop((a.device_id, a.transfer_id, a.file_index, a.index), None)
    lane = self._lane_for(a)
    if lane is None or lane.failed or lane.closing:
        return
    if payload is None:
        log.error("thiếu payload của khối %d, lượt %s", a.index, a.transfer_id[:8])
        self._fail_lane(lane, DiskOp.WRITE)
        return
    lane.ops.append((a, payload))
    lane.pending_writes += 1
    lane.wake.set()


def _insert_priority_op(lane: _DiskLane, action: SyncPart | Reread | Finalize) -> None:
    """Chèn `SyncPart`/`Reread`/`Finalize` ngay sau lệnh cuối cùng của file `<= target`.

    Không bao giờ vượt lên trước bất kỳ thao tác nào của chính file `target` hay file nhỏ hơn
    (kể cả khi `OpenPart` của file lớn hơn đã nằm xen giữa), đồng thời vẫn chạy trước các thao
    tác ghi của các file sau đang xếp ở cuối hàng.
    """
    target = action.file_index
    insert_at = 0
    for idx in range(len(lane.ops) - 1, -1, -1):
        ex_index = getattr(lane.ops[idx][0], "file_index", None)
        if ex_index is None or ex_index <= target:
            insert_at = idx + 1
            break
    if insert_at >= len(lane.ops):
        lane.ops.append((action, None))
    else:
        lane.ops.insert(insert_at, (action, None))


def _enqueue_disk(
    self: TransferManager, action: OpenPart | PrepareDelta | SyncPart | ClearBlocks | Reread | Finalize
) -> None:
    lane = self._lane_for(action)
    if lane is None or lane.failed or lane.closing:
        return
    if isinstance(action, PrepareDelta):
        lane.delta_pending_files.add(action.file_index)
    if isinstance(action, SyncPart | Reread | Finalize):
        _insert_priority_op(lane, action)
    else:
        lane.ops.append((action, None))
    lane.wake.set()


def _cancel_delta_waiters(lane: _DiskLane) -> None:
    for key in list(lane.delta_waiters):
        fut = lane.delta_waiters.pop(key, None)
        if fut is not None and not fut.done():
            fut.set_result(None)


def _notify_lane(lane: _DiskLane) -> None:
    for waiter in list(lane.waiters):
        waiter.set()


def _drop_ops(lane: _DiskLane) -> None:
    """Bỏ mọi thao tác chưa bắt đầu, trả lại chỗ trong hàng ghi."""
    dropped = sum(isinstance(action, WriteBlock) for action, _ in lane.ops)
    lane.ops.clear()
    lane.pending_writes -= dropped
    while lane.read_ops:
        req = lane.read_ops.popleft()
        if not req.fut.done():
            req.fut.set_result(None)


def _drop_suspended_ops(lane: _DiskLane) -> None:
    """Lane tạm dừng: bỏ `Finalize`, `Reread` và `PrepareDelta` chưa bắt đầu, giữ `MARK` bền.

    Phòng thủ: `Finalize` thường đã được `submit` ngay khi tới lượt trong hàng, nên đường thực
    tế là `finalize_job.cancel()` ở `_close_lane`; lọc `lane.ops` chỉ bắt ca còn nằm trong hàng.
    """
    lane.ops = deque(item for item in lane.ops if not isinstance(item[0], Finalize | Reread | PrepareDelta))
    while lane.read_ops:
        req = lane.read_ops.popleft()
        if not req.fut.done():
            req.fut.set_result(None)


def _close_lane(self: TransferManager, lane: _DiskLane, *, abandon: bool = False) -> None:
    """`RemoveTemp`, `SuspendTemp` hay lượt đã kết thúc: dừng `Reread`, gỡ hàng, thôi báo engine.

    Thường thì bỏ mọi thao tác chưa chạy. Lane `suspended` thì chỉ bỏ `Finalize` và `Reread`
    chưa bắt đầu (`Finalize` đã giao executor mà thread chưa nhận bị hủy bằng
    `finalize_job.cancel()`, đường thường gặp vì `Finalize` được `submit` ngay khi tới lượt;
    lọc `lane.ops` chỉ là phòng thủ; `Reread` đã giao
    thì dừng trước khối đầu vì `stop` đã đặt); các thao tác khác đứng trước `SuspendTemp`
    (`WriteBlock`, `SyncPart`, `ClearBlocks`, cả `CreateTemp` / `OpenPart` chưa chạy) vẫn chạy
    để `MARK` của lô cuối bền. Bỏ `Finalize` để lượt báo `SUSPENDED` không xong ngầm trên đĩa:
    lần chạy sau khôi phục `.part` đủ bit, máy gửi nối lại và gửi lại `complete`, rồi mới
    `Reread` → `Finalize`. `Reread` đang chạy dừng ngay (đọc lại không đổi gì trên đĩa). Giới
    hạn đã biết: `Finalize` **đang chạy** (thread đã nhận việc) lúc tạm dừng thì chạy tới cùng
    (hợp đồng mục 5), nên trong cửa sổ đó (vài ms) lượt có thể đã xong trên đĩa dù báo
    `SUSPENDED`. Task của hàng chờ thao tác đang chạy xong rồi mới dọn (`_cleanup_lane`).

    `abandon` (node đóng quá hạn hay bị hủy; áp cả cho hàng đã đóng, đang dọn hay tạm dừng):
    bỏ mọi thao tác chưa bắt đầu, kể cả `Finalize` đã giao mà thread chưa nhận; khi dọn chỉ
    đóng handle (`close_temp`), không bao giờ `remove_temp`.
    """
    if self._lanes.get((lane.device_id, lane.transfer_id)) is lane:
        del self._lanes[(lane.device_id, lane.transfer_id)]
    if abandon:  # trước lần kiểm `closing`: hàng đã đóng cũng phải bỏ thao tác còn lại
        lane.abandoned = True
        lane.stop.set()
        self._drop_ops(lane)
        if lane.finalize_job is not None:
            lane.finalize_job.cancel()  # chỉ bỏ được khi thread chưa nhận việc
        self._cancel_delta_waiters(lane)
        self._notify_lane(lane)
        lane.wake.set()
    if lane.closing:
        return
    lane.closing = True
    lane.stop.set()
    if lane.suspended:
        self._drop_suspended_ops(lane)
        if lane.finalize_job is not None:
            lane.finalize_job.cancel()  # chỉ bỏ được khi thread chưa nhận việc
    else:
        self._drop_ops(lane)
    self._cancel_delta_waiters(lane)
    self._notify_lane(lane)
    lane.wake.set()


def _fail_lane(
    self: TransferManager,
    lane: _DiskLane,
    op: DiskOp,
    detail: FailureDetail | None = None,
    *,
    file_index: int | None = None,
) -> None:
    """Thao tác lỗi: bỏ các thao tác còn lại của lượt (trừ dọn), báo `storage_failed`."""
    lane.failed = True
    self._drop_ops(lane)
    self._cancel_delta_waiters(lane)
    self._notify_lane(lane)
    if not lane.closing:
        self._call(
            self._engine.storage_failed,
            lane.device_id,
            lane.transfer_id,
            op,
            detail=detail,
            file_index=file_index,
        )


async def _run_lane(self: TransferManager, lane: _DiskLane) -> None:
    try:
        # Lane tạm dừng chạy nốt các thao tác đã xếp hàng rồi mới dọn (`_close_lane`).
        # Thao tác ghi (`lane.ops`) luôn ưu tiên tuyệt đối hơn `lane.read_ops`.
        while not (lane.closing and (not lane.suspended or not lane.ops)):
            if not lane.ops and (lane.closing or not lane.read_ops):
                lane.wake.clear()
                await lane.wake.wait()
                continue
            if lane.ops:
                action, payload = lane.ops.popleft()
                try:
                    if not lane.failed:
                        if isinstance(action, Finalize) and not action.is_dir:
                            batch = _take_small_finalize_batch(lane, action)
                            if len(batch) >= 2:
                                await _lane_finalize_batch(self, lane, batch)
                                continue
                        await self._lane_op(lane, action, payload)
                finally:
                    del payload
                    if isinstance(action, WriteBlock):
                        lane.pending_writes -= 1
                        self._notify_lane(lane)
                        s_recv = self._stream_recvs.get((lane.device_id, lane.transfer_id))
                        if s_recv is not None and not s_recv.closed:
                            s_recv.wake.set()
            else:
                req = lane.read_ops.popleft()
                if not lane.failed:
                    await self._run_swarm_read(lane, req)
                elif not req.fut.done():
                    req.fut.set_result(None)
        await self._cleanup_lane(lane)
    finally:
        self._live_lanes.discard(lane)
        lane.done.set()


async def _lane_job[R](self, lane: _DiskLane, job: DiskJob[R], timeout: float) -> R:
    """Chờ một việc của hàng; việc chưa xong (quá hạn) ở lại `lane.jobs` để dọn chờ nó."""
    lane.jobs.add(job)
    try:
        return await _job_result(job, timeout)
    finally:
        if job.done:
            lane.jobs.discard(job)


async def _lane_op(
    self: TransferManager, lane: _DiskLane, action: _LaneAction, payload: bytes | bytearray | None
) -> None:
    import teleport.app.transfers as _transfers

    device_id, transfer_id = lane.device_id, lane.transfer_id
    rd = lane.rd
    assert rd is not None

    def submit[R](fn: Callable[..., R], /, *args: object) -> DiskJob[R]:
        # Executor đã dừng (node đóng) khi hàng đang đóng: như việc bị bỏ trước khi chạy.
        # `RuntimeError` do chính hàm đĩa ném (qua `job.result`) không đi qua đây.
        try:
            return self._executor.submit(fn, *args)
        except RuntimeError:
            if lane.closing:
                raise _JobDropped("executor đã dừng") from None
            raise

    try:
        if isinstance(action, CreateTemp):
            # `transfer.json` bền trước khi `create_temp` trả về: `temp_created` nghĩa là đã bền.
            tkey = TransferKey(device_id, Direction.RECEIVE, transfer_id)
            selected = self._engine.selected_indices_of(tkey)
            record = TransferRecord(
                receiver=self._identity.device_id,
                sender=device_id,
                offer=action.offer,
                verified=0,
                done_at=None,
                subfolder=lane.subfolder or None,
                selected_indices=selected,
            )
            lane.create_job = submit(rd.create_temp, transfer_id, record)
            lane.temp = await self._lane_job(lane, lane.create_job, _transfers.DISK_OP_TIMEOUT)
            # Báo trước kết quả của mọi thao tác sau nó (hợp đồng mục 5): engine mới gửi `accept`.
            # Quá hạn thì `DiskTimeout` đã bay ra ở trên: xong muộn cũng không báo.
            if not lane.closing:
                self._call(self._engine.temp_created, device_id, transfer_id)
                first_idx = self._engine.first_selected_index_of(tkey)
                if lane.swarm_join_pending is not None and first_idx not in lane.delta_pending_files:
                    origin_id, group_id, init_bits = lane.swarm_join_pending
                    lane.swarm_join_pending = None
                    self._swarm_call(
                        self._swarm.join_receiver,
                        origin_id,
                        group_id,
                        file_index=first_idx,
                        have_bits=init_bits,
                    )
        elif isinstance(action, OpenPart):
            if lane.temp is None:
                raise ValueError("chưa có thư mục tạm")
            fast_small = action.size <= BLOCK_SIZE
            job = submit(
                functools.partial(lane.temp.create_part, fast_small=fast_small),
                action.file_index,
                action.size,
            )
            lane.parts[action.file_index] = await self._lane_job(lane, job, _transfers.DISK_OP_TIMEOUT)
        elif isinstance(action, PrepareDelta):
            committed, part_blocks = await self._prepare_delta_op(lane, action, submit)
            lane.delta_pending_files.discard(action.file_index)
            if not lane.closing:
                self._call(
                    self._engine.delta_done,
                    device_id,
                    transfer_id,
                    action.file_index,
                    committed,
                    part_blocks,
                )
                if lane.swarm_origin is not None and lane.swarm_group is not None:
                    delta_bits = Bitfield(block_count(action.entry.size))
                    for idx, _ in committed:
                        delta_bits.set(idx)
                    if lane.swarm_join_pending is not None:
                        origin_id, group_id, _ = lane.swarm_join_pending
                        lane.swarm_join_pending = None
                        self._swarm_call(
                            self._swarm.join_receiver,
                            origin_id,
                            group_id,
                            file_index=action.file_index,
                            have_bits=delta_bits,
                        )
                    else:
                        self._swarm_call(
                            self._swarm.receiver_start_file,
                            lane.swarm_origin,
                            lane.swarm_group,
                            action.file_index,
                            delta_bits,
                        )
        elif isinstance(action, WriteBlock):
            part = self._part(lane, action.file_index)
            await self._lane_job(
                lane, submit(part.write_at, action.index, payload), _transfers.DISK_OP_TIMEOUT
            )
        elif isinstance(action, SyncPart):
            # `fsync` `.part` → nối `MARK` → `fsync` `.state`; `synced` chỉ sau khi `MARK` đã bền.
            # Với tệp nhỏ `fast_small` trong lượt nhiều tệp `stream-v1`, hoãn `fsync` `.part` sang
            # bước `finalize_small_batch` (nơi các `.part` cùng lô được `fsync` song song trước rename).
            part = self._part(lane, action.file_index)
            defer_small = (
                part._fast_small
                and lane.temp is not None
                and len(lane.temp.record.offer.files) > 1
                and (device_id, transfer_id) in self._stream_recvs
            )
            commit_fn = (
                functools.partial(part.commit, action.blocks, defer_small_sync=True)
                if defer_small
                else functools.partial(part.commit, action.blocks)
            )
            await self._lane_job(lane, submit(commit_fn), _transfers.DISK_SYNC_TIMEOUT)
            if not lane.closing:
                self._call(self._engine.synced, device_id, transfer_id, action.file_index, action.token)
        elif isinstance(action, ClearBlocks):
            # Nối `CLEAR` / `CLEAR_ALL`, không `fsync` và không báo engine (architecture mục 4).
            part = self._part(lane, action.file_index)
            await self._lane_job(lane, submit(part.clear, action.indices), _transfers.DISK_OP_TIMEOUT)
        elif isinstance(action, Reread):
            part = self._part(lane, action.file_index)
            n = len(action.leaves) // DIGEST_SIZE
            check = submit(_reread_compare, part, action.leaves, lane.stop)
            bad, root = await self._lane_job(
                lane, check, _transfers.DISK_SYNC_TIMEOUT + n * _transfers.REREAD_BLOCK_TIMEOUT
            )
            if not lane.closing:
                if not bad and root is not None:
                    self._file_roots[(Direction.RECEIVE, device_id, transfer_id, action.file_index)] = (
                        root.hex()
                    )
                self._call(self._engine.reread_done, device_id, transfer_id, action.file_index, bad, root)
        else:
            part = self._part(lane, action.file_index)
            rel_path = action.rel_path
            if lane.subfolder:
                prefix = f"{lane.subfolder}/"
                rel_path = f"{prefix}{rel_path}" if rel_path else f"{prefix}{action.name}"
            finalize = functools.partial(
                rd.finalize,
                part,
                action.name,
                mtime_ms=action.mtime,
                rel_path=rel_path,
                is_dir=action.is_dir,
                allow_skip=True,
            )
            # Còn xếp hàng ở executor (thread chưa nhận) thì `SuspendTemp` còn bỏ được (`_close_lane`).
            lane.finalize_job = submit(finalize)
            try:
                path = await self._lane_job(lane, lane.finalize_job, _transfers.DISK_SYNC_TIMEOUT)
            finally:
                lane.finalize_job = None
            if not lane.closing:
                is_quick = self.is_quick_peer(device_id)
                rule = (
                    None
                    if is_quick
                    else match_routing_rule(
                        self._routing_rules,
                        device_id=device_id,
                        filename=action.name,
                        rel_path=action.rel_path,
                    )
                )
                dest_path: Path | None = None
                if rule is not None:
                    dest_path = Path(rule.destination)
                elif not is_quick and device_id in self._device_receive_dirs:
                    dest_path = Path(self._device_receive_dirs[device_id])
                if dest_path is not None:
                    sub_dir = (rd.root / lane.subfolder) if lane.subfolder else None
                    deliver = functools.partial(
                        _deliver_routed_and_prune,
                        path,
                        dest_path,
                        name=action.name,
                        rel_path=action.rel_path,
                        mtime_ms=action.mtime,
                        is_dir=action.is_dir,
                        subfolder_dir=sub_dir,
                        root_dir=rd.root,
                    )
                    try:
                        path = await self._lane_job(lane, submit(deliver), _transfers.DISK_SYNC_TIMEOUT)
                    except (RereadStopped, _JobDropped):
                        raise
                    except Exception as e:
                        log.warning(
                            "chuyển hướng tệp lượt %s, file %d lỗi: %s",
                            transfer_id[:8],
                            action.file_index,
                            _error_label(e),
                        )
            # `Finalize` đã bắt đầu thì chạy tới cùng (hợp đồng mục 5); lượt đã kết thúc giữa
            # chừng thì file vẫn mang tên thật, chỉ không báo nữa.
            if not lane.closing:
                if not action.is_dir and part._size > 0:
                    dkey = delta_lookup_key(action.name, action.rel_path)
                    root_hex = self._file_roots.get(
                        (Direction.RECEIVE, device_id, transfer_id, action.file_index), ""
                    )
                    self._delta_index.record(
                        dkey,
                        path,
                        part._size,
                        max(0, action.mtime) * 1_000_000,
                        root_hex,
                    )
                    self._delta_index_dirty = True
                    is_last = lane.temp is None or (
                        action.file_index + 1 >= len(lane.temp.record.offer.files)
                    )
                    self._schedule_delta_index_save(immediate=is_last)
                self._final_paths[(device_id, transfer_id, action.file_index)] = path
                self._call(self._engine.finalized, device_id, transfer_id, action.file_index, path.name)
                if lane.swarm_origin is not None and lane.swarm_group is not None:
                    tkey = TransferKey(device_id, Direction.RECEIVE, transfer_id)
                    next_index = self._engine.next_selected_index_of(tkey, action.file_index)
                    offer = self._engine.offer_of(tkey)
                    if (
                        offer is not None
                        and next_index is not None
                        and next_index < len(offer.files)
                        and next_index not in lane.delta_pending_files
                        and self._swarm.is_receiver(lane.swarm_origin, lane.swarm_group)
                    ):
                        self._swarm_call(
                            self._swarm.receiver_start_file,
                            lane.swarm_origin,
                            lane.swarm_group,
                            next_index,
                            None,
                        )
    except RereadStopped:
        return
    except _JobDropped:
        if lane.closing:
            return  # bị bỏ trước khi chạy (tạm dừng, hay node đóng): không phải lỗi của lượt
        log.warning("%s của lượt %s bị bỏ khi đóng", _DISK_OPS[type(action)].value, transfer_id[:8])
        self._fail_lane(lane, _DISK_OPS[type(action)])
    except TempExistsError:
        log.info("thư mục tạm của lượt %s đã có sẵn mà không dùng tiếp được", transfer_id[:8])
        self._fail_lane(lane, DiskOp.CREATE_TEMP, FailureDetail.TEMP_EXISTS)
    except ReceiveDirMissingError:
        log.warning("thư mục nhận đã mất và không tạo lại được (lượt %s)", transfer_id[:8])
        self._fail_lane(lane, DiskOp.CREATE_TEMP, FailureDetail.RECEIVE_DIR_MISSING)
    except Exception as e:
        op = _DISK_OPS[type(action)]
        index = getattr(action, "file_index", None)
        if isinstance(e, ValueError | TypeError):
            log.exception("lỗi khi %s của lượt %s, file %s", op.value, transfer_id[:8], index)
        else:
            label = _error_label(e)
            log.warning("%s của lượt %s, file %s lỗi: %s", op.value, transfer_id[:8], index, label)
        self._fail_lane(lane, op, file_index=index)


def _take_small_finalize_batch(lane: _DiskLane, first: Finalize) -> list[Finalize]:
    """Gom tối đa `SMALL_FINALIZE_BATCH` lệnh `Finalize` liền kề cho tệp `fast_small` ở đầu `lane.ops`."""
    first_part = lane.parts.get(first.file_index)
    if (
        lane.temp is None
        or first_part is None
        or not first_part._fast_small
        or first_part.mode is not ResumeMode.NORMAL
    ):
        return [first]
    batch: list[Finalize] = [first]
    min_next_idx = first.file_index + 1
    while lane.ops and len(batch) < SMALL_FINALIZE_BATCH:
        nxt_act, _nxt_payload = lane.ops[0]
        if not isinstance(nxt_act, Finalize) or nxt_act.is_dir or nxt_act.file_index < min_next_idx:
            break
        nxt_part = lane.parts.get(nxt_act.file_index)
        if nxt_part is None or not nxt_part._fast_small or nxt_part.mode is not ResumeMode.NORMAL:
            break
        lane.ops.popleft()
        batch.append(nxt_act)
        min_next_idx = nxt_act.file_index + 1
    return batch


async def _lane_finalize_batch(self: TransferManager, lane: _DiskLane, actions: Sequence[Finalize]) -> None:
    """Thực thi gộp một lô `Finalize` tệp nhỏ qua `ReceiveDir.finalize_small_batch`."""
    import teleport.app.transfers as _transfers

    device_id, transfer_id = lane.device_id, lane.transfer_id
    rd = lane.rd
    assert rd is not None

    def submit[R](fn: Callable[..., R], /, *args: object) -> DiskJob[R]:
        try:
            return self._executor.submit(fn, *args)
        except RuntimeError:
            if lane.closing:
                raise _JobDropped("executor đã dừng") from None
            raise

    try:
        items: list[tuple[PartFile, str, int | None, str]] = []
        parts: list[PartFile] = []
        for act in actions:
            part = self._part(lane, act.file_index)
            rel_path = act.rel_path
            if lane.subfolder:
                prefix = f"{lane.subfolder}/"
                rel_path = f"{prefix}{rel_path}" if rel_path else f"{prefix}{act.name}"
            items.append((part, act.name, act.mtime, rel_path))
            parts.append(part)
        batch_job = submit(functools.partial(rd.finalize_small_batch, allow_skip=True), items)
        lane.finalize_job = batch_job
        try:
            paths = await self._lane_job(lane, batch_job, _transfers.DISK_SYNC_TIMEOUT)
        finally:
            lane.finalize_job = None
        if lane.closing:
            return
        total_files = len(lane.temp.record.offer.files) if lane.temp is not None else 0
        finalized_entries: list[tuple[Finalize, Path]] = []
        delta_dirty = False
        has_last = False
        is_quick = self.is_quick_peer(device_id)
        for act, part, path in zip(actions, parts, paths, strict=True):
            if lane.closing:
                return
            rule = (
                None
                if is_quick
                else match_routing_rule(
                    self._routing_rules,
                    device_id=device_id,
                    filename=act.name,
                    rel_path=act.rel_path,
                )
            )
            dest_path: Path | None = None
            if rule is not None:
                dest_path = Path(rule.destination)
            elif not is_quick and device_id in self._device_receive_dirs:
                dest_path = Path(self._device_receive_dirs[device_id])
            if dest_path is not None:
                sub_dir = (rd.root / lane.subfolder) if lane.subfolder else None
                deliver = functools.partial(
                    _deliver_routed_and_prune,
                    path,
                    dest_path,
                    name=act.name,
                    rel_path=act.rel_path,
                    mtime_ms=act.mtime,
                    is_dir=act.is_dir,
                    subfolder_dir=sub_dir,
                    root_dir=rd.root,
                )
                try:
                    path = await self._lane_job(lane, submit(deliver), _transfers.DISK_SYNC_TIMEOUT)
                except (RereadStopped, _JobDropped):
                    raise
                except Exception as e:
                    log.warning(
                        "chuyển hướng tệp lượt %s, file %d lỗi: %s",
                        transfer_id[:8],
                        act.file_index,
                        _error_label(e),
                    )
            if lane.closing:
                return
            if part._size > 0:
                dkey = delta_lookup_key(act.name, act.rel_path)
                root_hex = self._file_roots.get(
                    (Direction.RECEIVE, device_id, transfer_id, act.file_index), ""
                )
                self._delta_index.record(
                    dkey,
                    path,
                    part._size,
                    max(0, act.mtime) * 1_000_000,
                    root_hex,
                )
                delta_dirty = True
                if total_files == 0 or act.file_index + 1 >= total_files:
                    has_last = True
            self._final_paths[(device_id, transfer_id, act.file_index)] = path
            finalized_entries.append((act, path))
        if delta_dirty and not lane.closing:
            self._delta_index_dirty = True
            self._schedule_delta_index_save(immediate=has_last)
        for act, path in finalized_entries:
            if lane.closing:
                return
            self._call(self._engine.finalized, device_id, transfer_id, act.file_index, path.name)
    except RereadStopped:
        return
    except _JobDropped:
        if lane.closing:
            return
        log.warning("finalize lô của lượt %s bị bỏ khi đóng", transfer_id[:8])
        first_idx = actions[0].file_index if actions else None
        self._fail_lane(lane, DiskOp.FINALIZE, file_index=first_idx)
    except Exception as e:
        first_idx = actions[0].file_index if actions else None
        if isinstance(e, ValueError | TypeError):
            log.exception("lỗi khi finalize lô của lượt %s, từ file %s", transfer_id[:8], first_idx)
        else:
            log.warning(
                "finalize lô của lượt %s, từ file %s lỗi: %s",
                transfer_id[:8],
                first_idx,
                _error_label(e),
            )
        self._fail_lane(lane, DiskOp.FINALIZE, file_index=first_idx)


def _part(lane: _DiskLane, file_index: int) -> PartFile:
    part = lane.parts.get(file_index)
    if part is None:
        raise ValueError(f"chưa có .part của file {file_index}")
    return part


async def _prepare_delta_op(
    self: TransferManager,
    lane: _DiskLane,
    action: PrepareDelta,
    submit: Any,
) -> tuple[list[tuple[int, bytes]], int]:
    """Tìm bản nền, dò khối khớp với bên gửi và chép trước các khối khớp vào `.part`.

    Mọi lỗi I/O của bản nền hay quá hạn dò mạng đều rơi về `([], 0)` để nhận đủ như thường.
    """
    import teleport.app.transfers as _transfers

    device_id, transfer_id, file_index = lane.device_id, lane.transfer_id, action.file_index
    rd = lane.rd
    if (
        rd is None
        or not self._delta_enabled
        or lane.closing
        or lane.stop.is_set()
        or device_id not in self._controls
    ):
        return ([], 0)

    async def probe_batch(batch_hashes: Sequence[tuple[int, str]]) -> tuple[int, ...] | None:
        import teleport.app.transfers as _transfers

        if lane.closing or lane.stop.is_set() or device_id not in self._controls:
            return None
        seq = self._next_delta_seq
        self._next_delta_seq += 1
        fut: asyncio.Future[tuple[int, ...] | None] = self._loop.create_future()
        lane.delta_waiters[(file_index, seq)] = fut
        try:
            self._last_delta_probe = None
            ok = self._call(
                self._engine.send_delta_probe,
                device_id,
                transfer_id,
                file_index,
                seq,
                batch_hashes,
            )
            if not ok or (
                not self._dispatching and self._last_delta_probe != (device_id, transfer_id, file_index, seq)
            ):
                return None
            async with asyncio.timeout(_transfers.DELTA_PROBE_TIMEOUT):
                return await fut
        except TimeoutError:
            return None
        finally:
            lane.delta_waiters.pop((file_index, seq), None)

    try:
        index_snapshot = delta.DeltaIndexStore(self._delta_index.entries())
        found_basis: tuple[Path, int] | None = await self._lane_job(
            lane,
            submit(_find_basis_with_size, action.entry, rd.root, index_snapshot, lane.subfolder or None),
            _transfers.DISK_OP_TIMEOUT,
        )
        if found_basis is None or lane.closing or lane.stop.is_set():
            return ([], 0)
        basis_path, basis_size = found_basis
        offer_size = action.entry.size
        total_offer_blocks = block_count(offer_size)
        min_blocks = min(total_offer_blocks, block_count(basis_size))
        sample_indices = sample_block_indices(min_blocks)
        if not sample_indices:
            return ([], 0)
        sample_hashes: list[tuple[int, str]] = await self._lane_job(
            lane,
            submit(delta.hash_basis_blocks, basis_path, sample_indices, offer_size, lane.stop),
            _transfers.DISK_OP_TIMEOUT,
        )
        if not sample_hashes or lane.closing or lane.stop.is_set():
            return ([], 0)
        sample_matched = await probe_batch(sample_hashes)
        if sample_matched is None:
            return ([], 0)
        if not sample_matched and total_offer_blocks > DELTA_SAMPLE_THRESHOLD:
            return ([], 0)
        sample_map = dict(sample_hashes)
        matched_hex: dict[int, str] = {idx: sample_map[idx] for idx in sample_matched if idx in sample_map}
        probed = {idx for idx, _ in sample_hashes}
        for batch in remaining_batches(min_blocks, probed):
            if lane.closing or lane.stop.is_set():
                return ([], 0)
            batch_hashes: list[tuple[int, str]] = await self._lane_job(
                lane,
                submit(delta.hash_basis_blocks, basis_path, batch, offer_size, lane.stop),
                _transfers.DISK_OP_TIMEOUT,
            )
            if not batch_hashes:
                continue
            batch_matched = await probe_batch(batch_hashes)
            if batch_matched is None:
                return ([], 0)
            bmap = dict(batch_hashes)
            for idx in batch_matched:
                if idx in bmap:
                    matched_hex[idx] = bmap[idx]
        if not matched_hex or lane.closing or lane.stop.is_set():
            return ([], 0)
        part = self._part(lane, file_index)
        committed, part_blocks = await self._lane_job(
            lane,
            submit(delta.seed_part_from_basis, part, basis_path, offer_size, matched_hex, lane.stop),
            _transfers.DISK_SYNC_TIMEOUT,
        )
        return (committed, part_blocks)
    except RereadStopped:
        raise
    except _JobDropped:
        raise
    except Exception as e:
        log.debug(
            "chuẩn bị delta lượt %s, file %d rơi về truyền đủ (%s)",
            transfer_id[:8],
            file_index,
            _error_label(e),
        )
        return ([], 0)


async def _cleanup_lane(self: TransferManager, lane: _DiskLane) -> None:
    """Chờ mọi việc của hàng thật sự xong, rồi dọn thư mục tạm của chính lượt này (nếu có).

    Lane `suspended` hay `abandoned` (kể cả khi một thao tác đã lỗi): chỉ đóng handle
    (`close_temp`), không xóa gì. Còn lại: `remove_temp` (giữ `transfer.json` khi `keep_record`).
    """
    lane.stop.set()
    self._drop_ops(lane)
    self._notify_lane(lane)
    for job in list(lane.jobs):
        await job.settled()
    lane.jobs.clear()
    temp = lane.temp
    if temp is None and lane.create_job is not None:
        # `create_temp` quá hạn rồi xong muộn: thư mục đó là của lượt này, xóa (hay đóng) nó.
        temp = await _late_result(lane.create_job)
    lane.temp = None
    lane.parts.clear()
    rd = lane.rd
    if temp is None or rd is None:
        return
    if lane.suspended or lane.abandoned:
        await self._close_temp(rd, temp)
        return
    # `remove_temp` đóng mọi `.part` của lượt (kể cả `.part` tạo muộn) rồi mới xóa.
    remove = functools.partial(rd.remove_temp, temp, keep_record=lane.keep_record)
    try:
        job = self._executor.submit(remove)
    except RuntimeError:
        await self._close_temp(rd, temp)
        return  # executor đã shutdown: đóng handle nhưng giữ thư mục tạm
    await job.settled()
    if not job.started:
        await self._close_temp(rd, temp)
        return  # bị shutdown bỏ trước khi chạy: đóng handle nhưng giữ thư mục tạm
    try:
        await job.result(None)
    except Exception as e:
        log.debug("xóa thư mục tạm của lượt %s lỗi: %s", lane.transfer_id[:8], _error_label(e))


async def _close_temp(self: TransferManager, rd: ReceiveDir, temp: TransferTemp) -> None:
    """Chỉ đóng handle của `temp` (`close_temp`, không xóa gì) qua executor.

    `rd`: thư mục nhận chứa `temp`, bên gọi chụp đồng bộ lúc giao việc (thư mục nhận hiện tại
    có thể đã đổi). Điều kiện trước: mọi việc đĩa dùng `temp` đã `settled`. Executor đã
    shutdown (hay bỏ việc trước khi chạy) thì đóng ngay trên loop: chỉ là đóng fd, không thread
    nào còn dùng chúng.
    """
    job: DiskJob[None] | None = None
    with contextlib.suppress(RuntimeError):  # executor đã shutdown
        job = self._executor.submit(rd.close_temp, temp)
    if job is not None:
        await job.settled()
        if job.started:
            await _late_result(job)
            return
    try:
        rd.close_temp(temp)
    except ValueError as e:
        log.debug("đóng thư mục tạm của lượt %s lỗi: %s", temp.transfer_id[:8], _error_label(e))
