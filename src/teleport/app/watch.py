"""Dịch vụ theo dõi thư mục đẩy tự động một chiều (Watch Portal, tầng app).

Chỉ mở tác vụ quét định kỳ khi có ít nhất một quy tắc `enabled=True` (không có quy tắc →
0% CPU khi rảnh, mvp N3). Không theo dõi symlink/junction. Nếu thiết bị đích chưa kết nối
khi tệp đã ổn định, đường dẫn được giữ lại trong hàng đệm và tự đẩy ngay khi `on_peer_connected`.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import logging
import os
import stat
from collections import deque
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from teleport.app.diskio import DiskExecutor, DiskJob
from teleport.app.sources import SourceError, SourceErrorKind
from teleport.atomic import write_atomic
from teleport.core.watch import STABILITY_SECONDS, WatchPortalRule, WatchTracker, is_ignored_watch_name

log = logging.getLogger(__name__)

SCAN_INTERVAL = 1.5  # giây giữa hai lần quét thư mục (test vá được)
MAX_WATCH_BATCH = 64  # số tệp tối đa mỗi lần gọi `send_files`
MAX_WATCH_RETRIES = 3  # số lần thử lại tối đa khi đẩy lỗi tạm thời
_WATCH_RETRY_BASE = 2.0  # giây backoff cơ sở (2s, 4s, 8s)
_SCAN_TIMEOUT = 10.0


@dataclass(frozen=True, slots=True)
class WatchPortalEvent:
    """Thông báo kết quả một đợt đẩy tự động từ Watch Portal."""

    rule_id: str
    device_id: str
    paths: tuple[Path, ...]
    transfer_id: str | None
    error: str | None = None


def _is_link_or_junction(path: Path | os.DirEntry[str]) -> bool:
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True
    is_junc = getattr(path, "is_junction", None)
    if callable(is_junc):
        with contextlib.suppress(OSError):
            if is_junc():
                return True
    path_junc = getattr(os.path, "isjunction", None)
    if path_junc is not None:
        with contextlib.suppress(OSError):
            if path_junc(path):
                return True
    return False


def scan_watch_dir(source_dir: Path, recursive: bool) -> dict[str, tuple[int, int]]:
    """Quét thư mục `source_dir` trả ánh xạ `rel_path -> (size, mtime_ns)` (không theo symlink/junction)."""
    try:
        if _is_link_or_junction(source_dir) or not source_dir.is_dir():
            return {}
    except OSError:
        return {}
    entries: dict[str, tuple[int, int]] = {}
    if not recursive:
        try:
            with os.scandir(source_dir) as it:
                for item in it:
                    if is_ignored_watch_name(item.name):
                        continue
                    try:
                        if _is_link_or_junction(item):
                            continue
                        st = item.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISREG(st.st_mode):
                        entries[item.name] = (st.st_size, st.st_mtime_ns)
        except OSError:
            return {}
        return entries

    for root, dirs, files in os.walk(source_dir, followlinks=False):
        dirs[:] = sorted(
            d for d in dirs if not is_ignored_watch_name(d) and not _is_link_or_junction(Path(root, d))
        )
        files.sort()
        for fname in files:
            if is_ignored_watch_name(fname):
                continue
            fpath = Path(root, fname)
            try:
                if _is_link_or_junction(fpath):
                    continue
                st = os.lstat(fpath)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            rel = os.path.relpath(fpath, source_dir).replace("\\", "/")
            entries[rel] = (st.st_size, st.st_mtime_ns)
    return entries


class WatchPortalService:
    """Quản lý vòng lặp quét thư mục và hàng chờ đẩy tự động sang thiết bị tin cậy."""

    def __init__(
        self,
        *,
        executor: DiskExecutor,
        is_trusted: Callable[[str], bool],
        is_connected: Callable[[str], bool],
        send_files: Callable[..., Coroutine[Any, Any, Any]],
        on_event: Callable[[WatchPortalEvent], None] | None = None,
        stability: float | None = None,
        state_path: Path | None = None,
    ) -> None:
        self._loop = asyncio.get_running_loop()
        self._executor = executor
        self._is_trusted = is_trusted
        self._is_connected = is_connected
        self._send_files = send_files
        self._send_accepts_base_dir = self._check_base_dir_param(send_files)
        self._on_event = on_event
        self._stability = stability
        self._last_save_job: DiskJob[None] | None = None
        self._state_path = Path(state_path) if state_path is not None else None
        self._state_loaded = False
        self._last_saved_state: bytes = b""
        self._rules: tuple[WatchPortalRule, ...] = ()
        self._tracker = WatchTracker()
        self._pending: dict[tuple[str, str], deque[Path]] = {}
        self._retry_counts: dict[tuple[str, str, Path], int] = {}
        self._retry_after: dict[tuple[str, str], float] = {}
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._closed = False
        self._started = False
        self._paused = False

    @staticmethod
    def _check_base_dir_param(fn: Callable[..., Any]) -> bool:
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            return False
        if "base_dir" in sig.parameters:
            return True
        return any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())

    @property
    def paused(self) -> bool:
        """True nếu người dùng đang tạm dừng toàn bộ cổng đẩy."""
        return self._paused

    def set_paused(self, paused: bool) -> bool:
        """Tạm dừng hoặc tiếp tục mọi cổng đẩy (giữ nguyên hàng đợi chờ)."""
        self._paused = bool(paused)
        self._sync_task()
        if not self._paused and not self._closed:
            self._wake.set()
        return self._paused

    def start(self) -> None:
        """Cho phép vòng quét hoạt động khi có quy tắc bật."""
        if self._closed:
            return
        self._started = True
        self._sync_task()

    def set_rules(self, rules: Sequence[WatchPortalRule]) -> None:
        """Cập nhật danh sách quy tắc; bật/tắt tác vụ quét tương ứng."""
        self._rules = tuple(rules)
        self._tracker.set_rules(self._rules)
        if (
            not self._state_loaded
            and self._state_path is not None
            and any(r.enabled and r.persist_state for r in self._rules)
        ):
            self._state_loaded = True
            self._load_persisted_state()
        valid_keys = {(r.id, r.device_id) for r in self._rules if r.enabled}
        for key in [k for k in self._pending if k not in valid_keys]:
            del self._pending[key]
        self._sync_task()
        self._wake.set()

    def _load_persisted_state(self) -> None:
        if self._state_path is None or not self._state_path.is_file():
            return
        try:
            raw = self._state_path.read_bytes()
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, dict):
                self._tracker.load_state(data)
                self._last_saved_state = raw
        except Exception as e:
            log.debug("không đọc được watch_state.json: %s", type(e).__name__)

    def _save_persisted_state(self) -> None:
        if self._state_path is None:
            return
        if not any(r.enabled and r.persist_state for r in self._rules):
            return
        exported = self._tracker.export_state()
        raw = json.dumps(exported, ensure_ascii=False, sort_keys=True).encode("utf-8")
        if raw == self._last_saved_state:
            return
        self._last_saved_state = raw
        state_path = self._state_path

        def _persist() -> None:
            try:
                write_atomic(state_path, raw)
            except OSError as e:
                log.debug("không lưu được watch_state.json: %s", type(e).__name__)

        try:
            self._last_save_job = self._executor.submit(_persist)
        except RuntimeError:
            _persist()

    def on_peer_connected(self, device_id: str) -> None:
        """Đẩy ngay các tệp đã sẵn sàng đang chờ `device_id` khi kết nối điều khiển lên."""
        if self._closed or not self._started or self._paused:
            return
        if any(dev == device_id and q for (_, dev), q in self._pending.items()):
            self._wake.set()

    async def scan_once(self) -> None:
        """Chạy một vòng quét đồng bộ mọi quy tắc đang bật và đẩy lô sẵn sàng (hữu ích cho test)."""
        if self._closed or self._paused:
            return
        stability = STABILITY_SECONDS if self._stability is None else self._stability
        for rule in list(self._rules):
            if not rule.enabled or self._closed:
                continue
            source_dir = Path(rule.source_dir)
            try:
                job = self._executor.submit(scan_watch_dir, source_dir, rule.recursive)
            except RuntimeError:
                return
            try:
                entries = await job.result(_SCAN_TIMEOUT)
            except asyncio.CancelledError:
                job.cancel()
                raise
            except Exception:
                await job.settled()
                continue
            if self._closed:
                return
            ready = self._tracker.scan(rule.id, entries, self._loop.time(), stability=stability)
            if ready:
                q = self._pending.setdefault((rule.id, rule.device_id), deque())
                for rel in ready:
                    q.append(source_dir / Path(*rel.split("/")))
        self._save_persisted_state()
        await self._flush_ready()

    async def close(self) -> None:
        """Dừng sạch tác vụ quét và giải phóng hàng đệm."""
        self._closed = True
        self._wake.set()
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._save_persisted_state()
        job, self._last_save_job = self._last_save_job, None
        if job is not None:
            await job.settled()
        self._pending.clear()

    def _sync_task(self) -> None:
        need = self._started and not self._closed and not self._paused and any(r.enabled for r in self._rules)
        if need and self._task is None:
            self._task = asyncio.create_task(self._run(), name="teleport.watch-portal")
        elif not need and self._task is not None:
            task, self._task = self._task, None
            task.cancel()

    async def _run(self) -> None:
        try:
            while not self._closed and not self._paused and any(r.enabled for r in self._rules):
                await self.scan_once()
                if self._closed or self._paused or not any(r.enabled for r in self._rules):
                    break
                self._wake.clear()
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(SCAN_INTERVAL):
                        await self._wake.wait()
        except asyncio.CancelledError:
            return

    async def _dispatch_batch(self, rule: WatchPortalRule, batch: list[Path]) -> Any:
        if self._send_accepts_base_dir and rule.recursive:
            return await self._send_files(rule.device_id, batch, base_dir=Path(rule.source_dir))
        return await self._send_files(rule.device_id, batch)

    async def _flush_ready(self) -> None:
        now = self._loop.time()
        for rule in list(self._rules):
            if not rule.enabled or self._closed:
                continue
            key = (rule.id, rule.device_id)
            q = self._pending.get(key)
            if not q or not self._is_trusted(rule.device_id) or not self._is_connected(rule.device_id):
                continue
            retry_at = self._retry_after.get(key, 0.0)
            if retry_at > now:
                continue
            while q and not self._closed:
                batch: list[Path] = []
                while q and len(batch) < MAX_WATCH_BATCH:
                    cand = q.popleft()
                    batch.append(cand)
                if not batch:
                    break
                try:
                    result_key = await self._dispatch_batch(rule, batch)
                except SourceError as e:
                    if len(batch) > 1:
                        # Cô lập từng tệp hỏng để không làm rơi các tệp hợp lệ còn lại trong lô.
                        failed_net = False
                        for idx, single in enumerate(batch):
                            if self._closed:
                                break
                            try:
                                single_res = await self._dispatch_batch(rule, [single])
                            except SourceError as se:
                                if se.kind is SourceErrorKind.NOT_FOUND:
                                    continue
                                self._emit(
                                    WatchPortalEvent(rule.id, rule.device_id, (single,), None, se.kind.value)
                                )
                            except Exception:
                                for rem in reversed(batch[idx:]):
                                    q.appendleft(rem)
                                self._retry_after[key] = now + 2.0
                                failed_net = True
                                break
                            else:
                                self._retry_counts.pop((rule.id, rule.device_id, single), None)
                                single_tid = getattr(single_res, "transfer_id", None)
                                self._emit(WatchPortalEvent(rule.id, rule.device_id, (single,), single_tid))
                        if failed_net:
                            break
                        continue
                    if e.kind is SourceErrorKind.NOT_FOUND:
                        continue
                    self._emit(WatchPortalEvent(rule.id, rule.device_id, tuple(batch), None, e.kind.value))
                    continue
                except Exception as e:
                    log.debug("watch portal đẩy tới %s lỗi: %s", rule.device_id[:8], type(e).__name__)
                    requeued: list[Path] = []
                    dropped: list[Path] = []
                    max_attempts = 0
                    for path in batch:
                        rk = (rule.id, rule.device_id, path)
                        attempts = self._retry_counts.get(rk, 0) + 1
                        if attempts <= MAX_WATCH_RETRIES:
                            self._retry_counts[rk] = attempts
                            requeued.append(path)
                            max_attempts = max(max_attempts, attempts)
                        else:
                            self._retry_counts.pop(rk, None)
                            dropped.append(path)
                    for path in reversed(requeued):
                        q.appendleft(path)
                    if requeued:
                        backoff = _WATCH_RETRY_BASE * (2 ** max(0, max_attempts - 1))
                        self._retry_after[key] = self._loop.time() + backoff
                    if dropped:
                        self._emit(
                            WatchPortalEvent(rule.id, rule.device_id, tuple(dropped), None, type(e).__name__)
                        )
                    break
                for path in batch:
                    self._retry_counts.pop((rule.id, rule.device_id, path), None)
                self._retry_after.pop(key, None)
                tid = getattr(result_key, "transfer_id", None)
                self._emit(WatchPortalEvent(rule.id, rule.device_id, tuple(batch), tid))
            if key in self._pending and not self._pending[key]:
                del self._pending[key]

    def _emit(self, event: WatchPortalEvent) -> None:
        if self._closed or self._on_event is None:
            return
        try:
            self._on_event(event)
        except Exception:
            log.exception("on_watch_event raise")


__all__ = [
    "MAX_WATCH_BATCH",
    "SCAN_INTERVAL",
    "WatchPortalEvent",
    "WatchPortalService",
    "scan_watch_dir",
]
