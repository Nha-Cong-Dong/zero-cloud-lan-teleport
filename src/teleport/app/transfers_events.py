"""Quản lý sử dụng thư mục nhận, sự kiện, lịch sử và tiến độ cho `TransferManager`."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import shutil
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any

from teleport.app.diskio import DiskJob
from teleport.app.storage import ReceiveDir
from teleport.app.transfers_types import (
    FileDone,
    OfferReceived,
    TransferFinished,
    TransferProgress,
    TransferResult,
    TransferStatusChanged,
    TransferUpdate,
    _DirUse,
    _ProgressState,
    _result_of,
    _swarm_origin_end_reason,
    _swarm_recv_end_reason,
)
from teleport.core.history import MAX_HISTORY_PATHS, HistoryError, entry_from_info
from teleport.core.transfer import (
    AskUser,
    DataUnreachable,
    Direction,
    FileVerified,
    StatusChanged,
    TransferEnded,
    TransferEvent,
    TransferInfo,
    TransferKey,
    TransferStatus,
)

if TYPE_CHECKING:
    from teleport.app.transfers import TransferManager

log = logging.getLogger("teleport.app.transfers")


def _dir_use(self: TransferManager, rd: ReceiveDir) -> _DirUse:
    use = self._dir_uses.get(rd)
    if use is None:
        use = self._dir_uses[rd] = _DirUse()
    return use


def _release_dir(self: TransferManager, rd: ReceiveDir, _task: object = None) -> None:
    """Một task dùng `rd` vừa xong (callback của task)."""
    use = self._dir_uses.get(rd)
    if use is None:
        return
    use.users = max(0, use.users - 1)
    if use.users == 0:
        use.idle.set()


def _track_job(self: TransferManager, rd: ReceiveDir, job: DiskJob[Any]) -> None:
    """Việc đĩa `job` vừa giao với `rd` (đồng bộ, cùng khối với `submit`)."""
    use = self._dir_use(rd)
    use.jobs = {j for j in use.jobs if not j.done}
    use.jobs.add(job)


def _retire_receive_dir(self: TransferManager, rd: ReceiveDir) -> None:
    """Thư mục nhận `rd` thôi dùng: task đĩa đóng nó khi không còn ai dùng (`_close_retired`)."""
    self._spawn(self._close_retired(rd), "transfer-retire-dir", disk=True)


async def _close_retired(self: TransferManager, rd: ReceiveDir) -> None:
    """Chờ mọi việc đĩa đã giao với `rd` `settled()` và mọi task đã chụp `rd` xong, rồi đóng `rd`.

    Không có hạn: đóng fd khi một thread đĩa còn dùng nó là không an toàn. Lần kiểm cuối và
    `rd.close()` nằm trong một khối đồng bộ. Là task đĩa: `close()` chờ có hạn, rồi nó chạy nền
    (`_shutdown_disk` giữ nó), như đuôi đĩa.
    """
    try:
        while True:
            use = self._dir_uses.get(rd)
            if use is None:
                break
            pending = [job for job in use.jobs if not job.done]
            if pending:
                for job in pending:
                    await job.settled()
                continue
            if use.users:
                await use.idle.wait()
                continue
            break
        self._dir_uses.pop(rd, None)
        if not rd.closed:
            rd.close()
    except Exception:
        log.exception("đóng thư mục nhận cũ lỗi")


def _update_holds(self: TransferManager) -> None:
    """Thiết bị còn lượt chưa kết thúc ↔ `hold` ở `core.links` (chỉ tính lại khi tập lượt đổi)."""
    if not self._hold_dirty:
        return
    self._hold_dirty = False
    active = {info.key.device_id for info in self._engine.transfers()}
    changes = [(d, True) for d in sorted(active - self._held)]
    changes += [(d, False) for d in sorted(self._held - active)]
    for device_id, held in changes:
        if held:
            self._held.add(device_id)
        else:
            self._held.discard(device_id)
        try:
            self._set_hold(device_id, held)
        except Exception:
            log.exception("không đổi được hold của %s", device_id[:8])


def _wake_timer(self: TransferManager) -> None:
    wake = self._next_wakeup_time()
    if wake is not None and (self._timer_deadline is None or wake < self._timer_deadline):
        self._timer_wake.set()


def _next_wakeup_time(self: TransferManager) -> float | None:
    w1 = self._engine.next_wakeup()
    w2 = self._swarm.next_wakeup()
    if w1 is None:
        return w2
    if w2 is None:
        return w1
    return min(w1, w2)


async def _timer(self: TransferManager) -> None:
    """Gọi `engine.tick` và `swarm.tick` lúc `next_wakeup()`."""
    while True:
        wake = self._next_wakeup_time()
        self._timer_deadline = wake
        if wake is None:
            await self._timer_wake.wait()
        else:
            delay = wake - self._loop.time()
            if delay > 0:
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(delay):
                        await self._timer_wake.wait()
        self._timer_wake.clear()
        now = self._loop.time()
        eng_due = self._engine.next_wakeup()
        if eng_due is not None and eng_due <= now:
            self._call(self._engine.tick)
        sw_due = self._swarm.next_wakeup()
        if sw_due is not None and sw_due <= now:
            self._swarm_call(self._swarm.tick)
        # Phòng vệ: nếu tick không đẩy hạn vượt quá hiện tại, nhường nhịp ngắn thay vì quay nóng.
        still_due = self._next_wakeup_time()
        if still_due is not None and still_due <= self._loop.time():
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(0.01):
                    await self._timer_wake.wait()


def _emit(self: TransferManager, update: TransferUpdate) -> None:
    if self._closed:
        return
    if self._on_event is not None:
        try:
            self._on_event(update)
        except Exception:
            log.exception("on_transfer_event raise")
    extra = getattr(self, "_extra_listeners", ())
    for listener in tuple(extra):
        try:
            listener(update)
        except Exception:
            log.exception("transfer extra listener raise")


def _report(self: TransferManager, event: TransferEvent) -> None:
    if isinstance(event, StatusChanged):
        self._hold_dirty = True
        self._progress_wake.set()
        info = self._engine.info(event.key)
        if info is not None:
            src_paths = (
                tuple(src.path for src in self._sources.get((event.key.device_id, event.key.transfer_id), ()))
                if event.key.direction is Direction.SEND
                else ()
            )
            self._emit(TransferStatusChanged(info, source_paths=src_paths))
    elif isinstance(event, FileVerified):
        key = event.key
        path = None
        if key.direction is Direction.RECEIVE:
            path = self._final_paths.get((key.device_id, key.transfer_id, event.file_index))
        self._emit(FileDone(key, event.file_index, event.name, path))
    elif isinstance(event, TransferEnded):
        self._hold_dirty = True
        result = _result_of(event, event.key in self._unpaired)
        sent = 0
        if event.key.direction is Direction.SEND:
            pair = (event.key.device_id, event.key.transfer_id)
            sent = self._payload_sent.pop(pair, 0)
            if result is not TransferResult.SUSPENDED and pair in self._outbox_records:
                del self._outbox_records[pair]
                self._outbox_pending_roots.pop(pair, None)
                self._outbox_dirty = True
                self._schedule_outbox_save(immediate=True)
            group_id = self._origin_transfer_to_group.pop(pair, None)
            if group_id is not None:
                reason = _swarm_origin_end_reason(result)
                self._swarm_call(self._swarm.end_origin_peer, group_id, event.key.device_id, reason)
                if not self._swarm.is_origin(group_id):
                    self._close_origin_group(group_id)
        else:
            pair = (event.key.device_id, event.key.transfer_id)
            recv_grp = self._recv_groups.pop(pair, None)
            if recv_grp is not None:
                origin_id, group_id = recv_grp
                reason = _swarm_recv_end_reason(result)
                notify = not (event.by_peer and result is not TransferResult.DONE)
                self._swarm_cache.clear_group(origin_id, group_id)
                self._swarm_call(
                    self._swarm.close_receiver,
                    origin_id,
                    group_id,
                    reason,
                    notify=notify,
                )
        src_paths = (
            tuple(src.path for src in self._sources.get((event.key.device_id, event.key.transfer_id), ()))
            if event.key.direction is Direction.SEND
            else ()
        )
        if result is not TransferResult.SUSPENDED:
            if result is TransferResult.DONE:
                self._record_receipt(event.info)
            # Trước `_forget_transfer` (xóa `_final_paths`) và trước `_emit`.
            self._record_history(event.info, result)
        self._forget_transfer(event.key)
        ended = TransferFinished(
            event.info,
            result,
            event.by_peer,
            event.reason,
            event.file_index,
            event.reject,
            sent,
            event.delta_reused_bytes,
            source_paths=src_paths,
        )
        self._emit(ended)
    elif isinstance(event, DataUnreachable):
        self._emit(event)


def _record_history(self: TransferManager, info: TransferInfo, result: TransferResult) -> None:
    """Thêm mục lịch sử cho lượt vừa kết thúc (đồng bộ, không ném; mục “Lịch sử” ở docstring).

    `device_name`: tên trong `trusted.json` lúc này (None nếu đã hủy ghép đôi). `saved_path`:
    chỉ chiều nhận, đường dẫn file cuối có `file_index` nhỏ nhất còn trong `_final_paths`
    (lượt nối lại: file xong trước khi tạm dừng không có ở đó); đường dẫn không lưu được
    (không mã hóa được UTF-8, quá dài, có ký tự điều khiển) → None.
    """
    import teleport.app.transfers as _transfers

    key = info.key
    try:
        device = self._store.get(key.device_id)
        device_name = None if device is None else device.name
        saved_path: str | None = None
        saved_paths_list: list[str] = []
        source_paths_list: list[str] = []
        pair = (key.device_id, key.transfer_id)
        if key.direction is Direction.RECEIVE:
            indexes = sorted(k[2] for k in self._final_paths if k[:2] == pair)
            for idx in indexes[:MAX_HISTORY_PATHS]:
                text = str(self._final_paths[(*pair, idx)])
                try:
                    text.encode("utf-8")
                except UnicodeEncodeError:
                    continue
                saved_paths_list.append(text)
            if saved_paths_list:
                saved_path = saved_paths_list[0]
        else:
            sources = self._sources.get(pair)
            if sources:
                for src in sources[:MAX_HISTORY_PATHS]:
                    text = str(src.path)
                    try:
                        text.encode("utf-8")
                    except UnicodeEncodeError:
                        continue
                    source_paths_list.append(text)
        wall = _transfers._wall_time()
        try:
            entry = entry_from_info(
                info,
                result=result,
                device_name=device_name,
                wall_now=wall,
                saved_path=saved_path,
                saved_paths=tuple(saved_paths_list),
                source_paths=tuple(source_paths_list),
            )
        except HistoryError:
            if saved_path is None and not saved_paths_list and not source_paths_list:
                raise
            # Đường dẫn không lưu được (quá dài, ký tự lạ): vẫn giữ mục, không có đường dẫn.
            entry = entry_from_info(
                info, result=result, device_name=device_name, wall_now=wall, saved_path=None
            )
    except Exception as e:
        log.warning("không ghi được lịch sử lượt %s: %s", key.transfer_id[:8], type(e).__name__)
        return
    self._history.record(entry)


async def _cleanup_temp_bundle(self: TransferManager, device_id: str, bundle_dir: Path) -> None:
    """Đợi kênh dữ liệu liên quan `device_id` hoàn tất (`settled`) rồi xóa `zip_bundle` trên executor."""
    waiters = [slot.done.wait() for slot in list(self._data.values()) if slot.device_id == device_id]
    if waiters:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(5.0):
                await asyncio.gather(*waiters, return_exceptions=True)
    try:
        job = self._executor.submit(functools.partial(shutil.rmtree, bundle_dir, ignore_errors=True))
    except RuntimeError:
        shutil.rmtree(bundle_dir, ignore_errors=True)
        return
    await job.settled()


def _forget_transfer(self: TransferManager, key: TransferKey) -> None:
    """Lượt đã kết thúc: gỡ hàng đĩa, file nguồn, đường dẫn file cuối, dấu hủy ghép đôi."""
    pair = (key.device_id, key.transfer_id)
    self._unpaired.discard(key)
    self._samples.pop(key, None)
    self._progress_states.pop(key, None)
    for root_key in [k for k in self._file_roots if k[:3] == (key.direction, *pair)]:
        del self._file_roots[root_key]
    if key.direction is Direction.SEND:
        self._sources.pop(pair, None)
        bundle_dir = self._temp_bundles.pop(pair, None)
        if bundle_dir is not None and bundle_dir not in self._temp_bundles.values():
            self._spawn(
                _cleanup_temp_bundle(self, key.device_id, bundle_dir),
                "transfer-bundle-cleanup",
                disk=True,
            )
        return
    lane = self._lanes.get(pair)
    if lane is not None:
        self._close_lane(lane)
    for path_key in [k for k in self._final_paths if k[:2] == pair]:
        del self._final_paths[path_key]


def _ask_user(self: TransferManager, a: AskUser) -> None:
    key = TransferKey(a.device_id, Direction.RECEIVE, a.transfer_id)
    is_quick = self.is_quick_peer(a.device_id)
    device = None if is_quick else self._store.get(a.device_id)
    # Nhận tạm thời: luôn hỏi người dùng xác nhận, tuyệt đối không tự động nhận.
    auto = False if is_quick else ((self._auto_accept or not self._asks(a.device_id)) and not self._closing)
    total = sum(entry.size for entry in a.offer.files)
    name = self._quick_peer_names.get(a.device_id) if is_quick else (None if device is None else device.name)
    self._emit(OfferReceived(key, name, a.offer.files, a.names, total, auto))
    if auto:
        self._loop.call_soon(self._auto_decide, a.device_id, a.transfer_id)


def _asks(self: TransferManager, device_id: str) -> bool:
    """Có hỏi người dùng trước khi nhận từ `device_id` không (`ask_before_receive`)."""
    if self._auto_accept or self._ask_before_receive is None:
        return True
    try:
        return self._ask_before_receive(device_id) is not False
    except Exception:
        log.exception("đọc chính sách hỏi trước khi nhận của %s lỗi: vẫn hỏi", device_id[:8])
        return True


def _auto_decide(self: TransferManager, device_id: str, transfer_id: str) -> None:
    if not self._closing:
        self._call(self._engine.decide, device_id, transfer_id, True)


async def _progress(self: TransferManager) -> None:
    """Mỗi `PROGRESS_INTERVAL`: `TransferProgress` theo luật ở docstring của lớp đó."""
    import teleport.app.transfers as _transfers

    while True:
        if not self._engine.transfers():
            self._progress_wake.clear()
            await self._progress_wake.wait()
        await asyncio.sleep(_transfers.PROGRESS_INTERVAL)
        self._progress_tick(self._loop.time())


def _progress_tick(self: TransferManager, now: float) -> None:
    """Một nhịp của `_progress` (tách riêng, đồng bộ, để test được luật phát)."""
    import teleport.app.transfers as _transfers

    live: set[TransferKey] = set()
    for info in self._engine.transfers():
        key = info.key
        live.add(key)
        total = info.total_bytes
        # Byte hiển thị gồm cả khối đã giao ghi mà chưa `fsync` (bên nhận), để thanh không
        # nhảy bậc theo lô `SyncPart`; giữ không giảm (nối lại có thể bỏ khối chưa sync).
        raw = info.done_bytes + info.unsynced_bytes
        current = min(total, max(0, raw))
        state = self._progress_states.get(key)
        if state is None:
            state = self._progress_states[key] = _ProgressState(current, raw, now)
        else:
            if raw != state.raw:
                # Có hoạt động kể cả khi `shown` không tăng (gửi lại khối sau nối lại, bỏ khối
                # chưa sync): mốc của `idle_seconds`.
                state.raw, state.active_at = raw, now
            if current > state.shown:
                state.shown = current
        shown = state.shown
        samples = self._samples.setdefault(key, deque())
        samples.append((now, shown))
        while samples[0][0] < now - _transfers.SPEED_WINDOW:
            samples.popleft()
        moving = info.status in (TransferStatus.TRANSFERRING, TransferStatus.RECONNECTING)
        # Lô cuối `synced` rồi sang VERIFYING: `shown` đứng nguyên nhưng `done_bytes` tăng tới
        # cuối file; vẫn phát để CLI thấy 100 %.
        if state.reported == (shown, info.done_bytes) and not moving:
            continue
        state.reported = (shown, info.done_bytes)
        first_t, first_shown = samples[0]
        span = now - first_t
        speed = max(0.0, (shown - first_shown) / span) if span > 0 else 0.0
        eta = (total - shown) / speed if speed > 0 else None
        idle = now - state.active_at
        self._emit(TransferProgress(info, speed, eta, shown, idle))
    for key in [k for k in self._samples if k not in live]:
        del self._samples[key]
    for key in [k for k in self._progress_states if k not in live]:
        del self._progress_states[key]
