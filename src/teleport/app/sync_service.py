"""Dịch vụ đồng bộ thư mục hai chiều liên tục ngang hàng (`FolderSyncService`, tầng `app`).

Tái sử dụng lõi hòa giải 3 chiều `core.sync` và helper đĩa `app.sync`:
- Chạy nền trong `Node`, giữ 0% CPU khi không có cặp đồng bộ nào bật.
- Mọi thao tác đọc/ghi/xóa đĩa đi qua `DiskExecutor`, không chặn event loop.
- Ghi tệp nguyên tử (tạm + `os.replace` + giữ nguyên `mtime_ns`) để chống lỗi nửa chừng
  và tránh vòng lặp phản hồi (echo loop).
- Xung đột cả hai phía cùng sửa: tuyệt đối không ghi đè, luôn tạo bản `.conflict-<peer>-<ts>`.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import datetime
import hashlib
import logging
import os
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from teleport.app.diskio import DiskExecutor
from teleport.app.sync import (
    SyncStateStore,
    apply_local_sync_actions,
    plan_sync_round,
    scan_sync_dir,
)
from teleport.core.messages import (
    SyncDeleteReq,
    SyncFileChunk,
    SyncManifestReq,
    SyncManifestRes,
    SyncPullReq,
)
from teleport.core.sync import (
    SyncActionKind,
    SyncEntry,
    SyncPairRule,
    make_conflict_rel_path,
    normalize_sync_rel_path,
    should_ignore_sync_path,
)

log = logging.getLogger("teleport.app.sync_service")

SYNC_SCAN_INTERVAL = 5.0
SYNC_MANIFEST_TIMEOUT = 15.0
SYNC_FILE_CHUNK_BYTES = 128 * 1024
SYNC_MANIFEST_PAGE_SIZE = 200
MAX_INCOMING_SYNC_BYTES = 16 * 1024 * 1024  # Trần RAM tổng cho các mảnh đang nhận
MAX_INCOMING_SYNC_FILES = 16
INCOMING_CHUNK_TTL = 60.0


@dataclass(frozen=True, slots=True)
class SyncRoundSummary:
    """Kết quả tóm tắt một vòng hòa giải đồng bộ cho một cặp thư mục."""

    rule_id: str
    pushed: int = 0
    pulled: int = 0
    conflicts: int = 0
    deleted_local: int = 0
    deleted_remote: int = 0
    error: str | None = None


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junc = getattr(os.path, "isjunction", None)
    if is_junc is not None:
        with contextlib.suppress(OSError):
            if is_junc(path):
                return True
    return False


def _resolve_safe_path(root: Path, rel_path: str) -> Path:
    """Giải đường dẫn tương đối đã chuẩn hóa, chặn path traversal và mọi symlink/junction từng cấp."""
    norm = normalize_sync_rel_path(rel_path)
    root_resolved = root.resolve()
    parts = norm.split("/")
    cur = root_resolved
    for seg in parts:
        cur = cur / seg
        if (cur.exists() or cur.is_symlink()) and _is_link_or_junction(cur):
            raise ValueError(f"Đường dẫn đồng bộ đi qua symlink/junction không được phép: {rel_path!r}")
    target = cur.resolve()
    if not target.is_relative_to(root_resolved):
        raise ValueError(f"Đường dẫn thoát khỏi thư mục đồng bộ: {rel_path!r}")
    return target


def _scan_dir(
    root: Path,
    exclude_patterns: Sequence[str],
    cached_base: dict[str, SyncEntry],
) -> dict[str, SyncEntry]:
    return scan_sync_dir(root, exclude_patterns=exclude_patterns, cached=cached_base)


def _read_file_bytes(root: Path, rel_path: str) -> tuple[bytes, str, int]:
    target = _resolve_safe_path(root, rel_path)
    if not target.is_file():
        raise FileNotFoundError(rel_path)
    data = target.read_bytes()
    st = target.stat()
    sha = hashlib.sha256(data).hexdigest()
    return data, sha, st.st_mtime_ns


def _backup_conflict_if_modified(
    root: Path,
    target: Path,
    rel_path: str,
    base_entry: SyncEntry | None,
    incoming_sha256: str,
    peer_label: str,
) -> None:
    """Nếu tệp cục bộ vừa bị sửa mới so với `base` và khác bản đến, sao lưu sang `.conflict-*`."""
    if not target.is_file():
        return
    local_bytes = target.read_bytes()
    local_sha = hashlib.sha256(local_bytes).hexdigest()
    if local_sha == incoming_sha256:
        return
    if base_entry is not None and local_sha == base_entry.sha256:
        return
    ts_tag = datetime.datetime.now(datetime.UTC).strftime("%Y%m%d-%H%M%S")
    conflict_rel = make_conflict_rel_path(rel_path, peer_label, ts_tag)
    conflict_path = _resolve_safe_path(root, conflict_rel)
    if conflict_path.exists():
        stem, suffix, parent = conflict_path.stem, conflict_path.suffix, conflict_path.parent
        for n in range(1, 10_000):
            cand = parent / f"{stem} ({n}){suffix}"
            if not cand.exists() and not _is_link_or_junction(cand):
                conflict_path = cand
                break
    conflict_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_bak = conflict_path.parent / f".zcl-conflict-{os.getpid()}-{os.urandom(6).hex()}.tmp"
    try:
        tmp_bak.write_bytes(local_bytes)
        os.replace(tmp_bak, conflict_path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_bak.unlink()
        raise


def _write_file_atomic(
    root: Path,
    rel_path: str,
    data: bytes,
    expected_sha256: str,
    mtime_ns: int,
    *,
    base_entry: SyncEntry | None = None,
    peer_label: str = "peer",
) -> None:
    actual_sha = hashlib.sha256(data).hexdigest()
    if actual_sha != expected_sha256:
        raise ValueError("SHA-256 của tệp đồng bộ nhận được không khớp")
    target = _resolve_safe_path(root, rel_path)
    _backup_conflict_if_modified(root, target, rel_path, base_entry, expected_sha256, peer_label)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".zcl-sync-{os.getpid()}-{os.urandom(6).hex()}.tmp"
    try:
        tmp.write_bytes(data)
        if mtime_ns > 0:
            with contextlib.suppress(OSError):
                os.utime(tmp, ns=(mtime_ns, mtime_ns))
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def _delete_if_matching(root: Path, rel_path: str, expected_sha256: str) -> bool:
    target = _resolve_safe_path(root, rel_path)
    if not target.is_file():
        return False
    actual = hashlib.sha256(target.read_bytes()).hexdigest()
    if actual != expected_sha256:
        return False
    target.unlink()
    return True


class FolderSyncService:
    """Dịch vụ đồng bộ thư mục 2 chiều chạy nền trong `Node`."""

    def __init__(
        self,
        *,
        executor: DiskExecutor,
        state_dir: Path,
        is_connected: Callable[[str], bool],
        send_control: Callable[[str, Any], Awaitable[None]],
        get_peer_name: Callable[[str], str],
        scan_interval: float = SYNC_SCAN_INTERVAL,
    ) -> None:
        self._executor = executor
        self._state_store = SyncStateStore(state_dir)
        self._is_connected = is_connected
        self._send_control = send_control
        self._get_peer_name = get_peer_name
        self._scan_interval = scan_interval
        self._rules: dict[str, SyncPairRule] = {}
        self._rule_locks: dict[str, asyncio.Lock] = {}
        self._manifest_waiters: dict[
            tuple[str, str], tuple[asyncio.Future[dict[str, SyncEntry]], dict[int, list[SyncEntry]], int]
        ] = {}
        # key -> (chunks_map, total_bytes, updated_at_mono, expected_total)
        self._incoming_chunks: dict[tuple[str, str, str], tuple[dict[int, bytes], int, float, int]] = {}
        self._incoming_total_bytes: int = 0
        self._last_summaries: dict[str, SyncRoundSummary] = {}
        self._loop_task: asyncio.Task[None] | None = None
        self._bg_tasks: set[asyncio.Task[None]] = set()
        self._stopped = False

    def set_rules(self, rules: Sequence[SyncPairRule]) -> None:
        self._rules = {r.id: r for r in rules}
        for rid in list(self._rule_locks):
            if rid not in self._rules:
                self._rule_locks.pop(rid, None)
        if any(r.enabled for r in self._rules.values()):
            self._ensure_loop()
        else:
            self._stop_loop()

    def rules(self) -> tuple[SyncPairRule, ...]:
        return tuple(self._rules.values())

    def last_summaries(self) -> dict[str, SyncRoundSummary]:
        return dict(self._last_summaries)

    def start(self) -> None:
        self._stopped = False
        if any(r.enabled for r in self._rules.values()):
            self._ensure_loop()

    async def stop(self) -> None:
        self._stopped = True
        self._stop_loop()
        for task in list(self._bg_tasks):
            task.cancel()
        if self._bg_tasks:
            await asyncio.gather(*self._bg_tasks, return_exceptions=True)
        self._bg_tasks.clear()
        for fut, _, _ in list(self._manifest_waiters.values()):
            if not fut.done():
                fut.cancel()
        self._manifest_waiters.clear()
        self._incoming_chunks.clear()
        self._incoming_total_bytes = 0

    def _drop_incoming_key(self, key: tuple[str, str, str]) -> None:
        removed = self._incoming_chunks.pop(key, None)
        if removed is not None:
            self._incoming_total_bytes = max(0, self._incoming_total_bytes - removed[1])

    def _prune_incoming_chunks(self, now: float) -> None:
        for key in [k for k, v in self._incoming_chunks.items() if now - v[2] >= INCOMING_CHUNK_TTL]:
            self._drop_incoming_key(key)

    def on_peer_disconnected(self, device_id: str) -> None:
        """Dọn toàn bộ mảnh đang nhận dở và waiter của `device_id` khi mất kết nối."""
        for key in [k for k in self._incoming_chunks if k[0] == device_id]:
            self._drop_incoming_key(key)
        for mkey in [k for k in self._manifest_waiters if k[0] == device_id]:
            waiter = self._manifest_waiters.pop(mkey, None)
            if waiter is not None and not waiter[0].done():
                waiter[0].cancel()

    def _ensure_loop(self) -> None:
        if self._stopped or self._loop_task is not None:
            return
        self._loop_task = asyncio.create_task(self._poll_loop(), name="teleport.folder-sync")

    def _stop_loop(self) -> None:
        task, self._loop_task = self._loop_task, None
        if task is not None:
            task.cancel()

    def _spawn(self, coro: Awaitable[Any]) -> None:
        if self._stopped:
            return
        task: asyncio.Task[None] = asyncio.create_task(coro)  # type: ignore[arg-type]
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    def on_peer_connected(self, device_id: str) -> None:
        for rule in self._rules.values():
            if rule.enabled and rule.peer_device_id == device_id:
                self._spawn(self.sync_rule(rule.id))

    async def _poll_loop(self) -> None:
        try:
            while not self._stopped:
                await asyncio.sleep(self._scan_interval)
                for rule in list(self._rules.values()):
                    if rule.enabled and self._is_connected(rule.peer_device_id):
                        await self.sync_rule(rule.id)
        except asyncio.CancelledError:
            return

    def on_message(self, from_device_id: str, msg: object) -> None:
        """Nhận bản tin đồng bộ từ kênh điều khiển của `from_device_id`."""
        if isinstance(msg, SyncManifestReq):
            self._spawn(self._handle_manifest_req(from_device_id, msg))
        elif isinstance(msg, SyncManifestRes):
            self._handle_manifest_res(from_device_id, msg)
        elif isinstance(msg, SyncPullReq):
            self._spawn(self._handle_pull_req(from_device_id, msg))
        elif isinstance(msg, SyncDeleteReq):
            self._spawn(self._handle_delete_req(from_device_id, msg))
        elif isinstance(msg, SyncFileChunk):
            self._spawn(self._handle_file_chunk(from_device_id, msg))

    def _rule_for_peer(self, rule_id: str, peer_device_id: str) -> SyncPairRule | None:
        rule = self._rules.get(rule_id)
        if rule is None or not rule.enabled or rule.peer_device_id != peer_device_id:
            return None
        return rule

    async def _run_disk(self, fn: Callable[..., Any], *args: Any) -> Any:
        return await self._executor.run(fn, *args, timeout=30.0)

    async def _handle_manifest_req(self, peer_id: str, req: SyncManifestReq) -> None:
        rule = self._rule_for_peer(req.rule_id, peer_id)
        if rule is None:
            return
        base = await self._run_disk(self._state_store.load_base, rule.id)
        manifest: dict[str, SyncEntry] = await self._run_disk(
            _scan_dir, Path(rule.local_dir), rule.exclude_patterns, base
        )
        items = [e.to_dict() for e in manifest.values()]
        pages = [
            items[i : i + SYNC_MANIFEST_PAGE_SIZE] for i in range(0, len(items), SYNC_MANIFEST_PAGE_SIZE)
        ] or [[]]
        total = len(pages)
        for seq, page in enumerate(pages):
            await self._send_control(
                peer_id,
                SyncManifestRes(rule_id=rule.id, seq=seq, total=total, entries=tuple(page)),
            )

    def _handle_manifest_res(self, peer_id: str, res: SyncManifestRes) -> None:
        key = (peer_id, res.rule_id)
        waiter = self._manifest_waiters.get(key)
        if waiter is None:
            return
        fut, pages, _ = waiter
        if fut.done():
            return
        parsed: list[SyncEntry] = []
        for raw in res.entries:
            try:
                parsed.append(SyncEntry.from_dict(raw))
            except (ValueError, TypeError):
                continue
        pages[res.seq] = parsed
        self._manifest_waiters[key] = (fut, pages, res.total)
        if len(pages) >= res.total:
            merged: dict[str, SyncEntry] = {}
            for seq in range(res.total):
                for entry in pages.get(seq, ()):
                    merged[entry.rel_path] = entry
            fut.set_result(merged)

    async def _handle_pull_req(self, peer_id: str, req: SyncPullReq) -> None:
        rule = self._rule_for_peer(req.rule_id, peer_id)
        if rule is None:
            return
        root = Path(rule.local_dir)
        for rel_path in req.rel_paths:
            try:
                norm = normalize_sync_rel_path(rel_path)
                if should_ignore_sync_path(norm, rule.exclude_patterns):
                    continue
                await self._push_single_file(peer_id, rule.id, root, norm)
            except Exception as e:
                log.debug("không đẩy được %s cho %s: %s", rel_path, peer_id[:8], e)

    async def _handle_delete_req(self, peer_id: str, req: SyncDeleteReq) -> None:
        rule = self._rule_for_peer(req.rule_id, peer_id)
        if rule is None or not rule.sync_deletes:
            return
        try:
            norm = normalize_sync_rel_path(req.rel_path)
        except ValueError:
            return
        if should_ignore_sync_path(norm, rule.exclude_patterns):
            return
        lock = self._rule_locks.setdefault(rule.id, asyncio.Lock())
        async with lock:
            try:
                deleted = await self._run_disk(
                    _delete_if_matching, Path(rule.local_dir), norm, req.expected_sha256
                )
                if deleted:
                    base: dict[str, SyncEntry] = await self._run_disk(self._state_store.load_base, rule.id)
                    base.pop(norm, None)
                    await self._run_disk(self._state_store.save_base, rule.id, base)
            except Exception as e:
                log.debug("bỏ qua xóa %s từ %s: %s", norm, peer_id[:8], e)

    async def _handle_file_chunk(self, peer_id: str, chunk: SyncFileChunk) -> None:
        rule = self._rule_for_peer(chunk.rule_id, peer_id)
        if rule is None:
            return
        try:
            norm = normalize_sync_rel_path(chunk.rel_path)
        except ValueError:
            return
        if should_ignore_sync_path(norm, rule.exclude_patterns):
            return
        try:
            raw = base64.b64decode(chunk.data_b64.encode("ascii"), validate=True)
        except Exception:
            return
        now = asyncio.get_running_loop().time()
        self._prune_incoming_chunks(now)
        key = (peer_id, chunk.rule_id, norm)
        entry = self._incoming_chunks.get(key)
        if entry is None:
            if len(self._incoming_chunks) >= MAX_INCOMING_SYNC_FILES:
                log.warning("bỏ qua mảnh đồng bộ %s: vượt giới hạn số tệp đang lắp ráp", norm)
                return
            buf: dict[int, bytes] = {}
            entry_bytes = 0
            expected_total = chunk.total
        else:
            buf, entry_bytes, _, expected_total = entry
            if expected_total != chunk.total:
                self._drop_incoming_key(key)
                return
        old_piece = buf.get(chunk.seq)
        delta_bytes = len(raw) - (len(old_piece) if old_piece is not None else 0)
        if self._incoming_total_bytes + delta_bytes > MAX_INCOMING_SYNC_BYTES:
            self._drop_incoming_key(key)
            log.warning("bỏ qua mảnh đồng bộ %s: vượt trần RAM %d byte", norm, MAX_INCOMING_SYNC_BYTES)
            return
        buf[chunk.seq] = raw
        entry_bytes += delta_bytes
        self._incoming_total_bytes += delta_bytes
        self._incoming_chunks[key] = (buf, entry_bytes, now, expected_total)
        if len(buf) < expected_total:
            return
        self._drop_incoming_key(key)
        if any(i not in buf for i in range(expected_total)):
            return
        data = b"".join(buf[i] for i in range(expected_total))
        peer_label = self._get_peer_name(peer_id) or peer_id[:8]
        lock = self._rule_locks.setdefault(rule.id, asyncio.Lock())
        async with lock:
            try:
                base: dict[str, SyncEntry] = await self._run_disk(self._state_store.load_base, rule.id)
                base_entry = base.get(norm)
                await self._run_disk(
                    lambda: _write_file_atomic(
                        Path(rule.local_dir),
                        norm,
                        data,
                        chunk.sha256,
                        chunk.mtime_ns,
                        base_entry=base_entry,
                        peer_label=peer_label,
                    )
                )
                base[norm] = SyncEntry(
                    rel_path=norm,
                    size=len(data),
                    mtime_ns=chunk.mtime_ns,
                    sha256=chunk.sha256,
                )
                await self._run_disk(self._state_store.save_base, rule.id, base)
            except Exception as e:
                log.warning("không lưu được tệp đồng bộ %s: %s", norm, e)

    async def _push_single_file(self, peer_id: str, rule_id: str, root: Path, rel_path: str) -> None:
        data, sha, mtime_ns = await self._run_disk(_read_file_bytes, root, rel_path)
        if not data:
            chunks = [b""]
        else:
            chunks = [data[i : i + SYNC_FILE_CHUNK_BYTES] for i in range(0, len(data), SYNC_FILE_CHUNK_BYTES)]
        total = len(chunks)
        for seq, part in enumerate(chunks):
            await self._send_control(
                peer_id,
                SyncFileChunk(
                    rule_id=rule_id,
                    rel_path=rel_path,
                    seq=seq,
                    total=total,
                    sha256=sha,
                    mtime_ns=mtime_ns,
                    data_b64=base64.b64encode(part).decode("ascii"),
                ),
            )

    async def sync_rule(self, rule_id: str) -> SyncRoundSummary:
        """Chạy trọn một vòng hòa giải 3 chiều cho cặp đồng bộ `rule_id`."""
        rule = self._rules.get(rule_id)
        if rule is None:
            return SyncRoundSummary(rule_id=rule_id, error="not_found")
        if not rule.enabled:
            return SyncRoundSummary(rule_id=rule_id, error="disabled")
        peer_id = rule.peer_device_id
        if not self._is_connected(peer_id):
            return SyncRoundSummary(rule_id=rule_id, error="peer_offline")

        lock = self._rule_locks.setdefault(rule_id, asyncio.Lock())
        async with lock:
            root = Path(rule.local_dir)
            base: dict[str, SyncEntry] = await self._run_disk(self._state_store.load_base, rule.id)

            # Yêu cầu manifest từ peer
            loop = asyncio.get_running_loop()
            key = (peer_id, rule.id)
            fut: asyncio.Future[dict[str, SyncEntry]] = loop.create_future()
            self._manifest_waiters[key] = (fut, {}, 0)
            try:
                await self._send_control(peer_id, SyncManifestReq(rule_id=rule.id))
                remote = await asyncio.wait_for(fut, timeout=SYNC_MANIFEST_TIMEOUT)
            except Exception as e:
                summary = SyncRoundSummary(rule_id=rule.id, error=f"manifest_error:{type(e).__name__}")
                self._last_summaries[rule.id] = summary
                return summary
            finally:
                self._manifest_waiters.pop(key, None)

            ts_tag = datetime.datetime.now(datetime.UTC).strftime("%Y%m%d-%H%M%S")
            peer_label = self._get_peer_name(peer_id) or peer_id[:8]
            sync_plan = await self._run_disk(
                lambda: plan_sync_round(
                    rule,
                    remote,
                    self._state_store,
                    peer_label=peer_label,
                    timestamp_tag=ts_tag,
                )
            )

            # 1. Xử lý CONFLICT (tạo .conflict-*) và DELETE_LOCAL cục bộ trên DiskExecutor
            await self._run_disk(apply_local_sync_actions, root, sync_plan.actions)

            pushed = 0
            pull_paths: list[str] = []
            deleted_remote = 0
            conflicts = 0
            deleted_local = 0

            for act in sync_plan.actions:
                if act.kind is SyncActionKind.CONFLICT:
                    conflicts += 1
                    # Đẩy bản của mình (tệp gốc) không ghi đè; đồng thời kéo bản từ peer nếu cần
                    pull_paths.append(act.rel_path)
                elif act.kind is SyncActionKind.DELETE_LOCAL:
                    deleted_local += 1
                elif act.kind is SyncActionKind.DELETE_REMOTE:
                    remote_entry = remote.get(act.rel_path)
                    if rule.sync_deletes and remote_entry is not None:
                        await self._send_control(
                            peer_id,
                            SyncDeleteReq(
                                rule_id=rule.id,
                                rel_path=act.rel_path,
                                expected_sha256=remote_entry.sha256,
                            ),
                        )
                        deleted_remote += 1
                elif act.kind is SyncActionKind.PUSH:
                    await self._push_single_file(peer_id, rule.id, root, act.rel_path)
                    pushed += 1
                elif act.kind is SyncActionKind.PULL:
                    pull_paths.append(act.rel_path)

            if pull_paths:
                for i in range(0, len(pull_paths), 200):
                    batch = tuple(pull_paths[i : i + 200])
                    await self._send_control(peer_id, SyncPullReq(rule_id=rule.id, rel_paths=batch))

            # Chỉ cập nhật `base` cho các mục đã hoàn tất thật sự trong vòng này để không
            # hồi sinh tệp đã xóa khi `sync_deletes=False` và không che mất tác vụ `PULL` đang bay.
            new_base = dict(base)
            for rel, local_entry in sync_plan.local_manifest.items():
                remote_entry = remote.get(rel)
                if remote_entry is not None and remote_entry.sha256 == local_entry.sha256:
                    new_base[rel] = local_entry
            for act in sync_plan.actions:
                if act.kind is SyncActionKind.PUSH:
                    pushed_entry = sync_plan.local_manifest.get(act.rel_path)
                    if pushed_entry is not None:
                        new_base[act.rel_path] = pushed_entry
                elif act.kind is SyncActionKind.DELETE_LOCAL or (
                    act.kind is SyncActionKind.DELETE_REMOTE and rule.sync_deletes
                ):
                    new_base.pop(act.rel_path, None)
                elif act.kind is SyncActionKind.CONFLICT:
                    # Đã sao lưu bản cục bộ sang `.conflict-*`; chốt `base` về bản vừa sao lưu để
                    # bản remote từ `SyncPullReq` ghi đè sạch mà không tạo bản `.conflict` thứ hai,
                    # nhưng nếu người dùng sửa tiếp trong lúc đang kéo thì vẫn sao lưu bảo vệ.
                    conflict_local = sync_plan.local_manifest.get(act.rel_path)
                    if conflict_local is not None:
                        new_base[act.rel_path] = conflict_local
            if new_base != base:
                await self._run_disk(self._state_store.save_base, rule.id, new_base)

            summary = SyncRoundSummary(
                rule_id=rule.id,
                pushed=pushed,
                pulled=len(pull_paths),
                conflicts=conflicts,
                deleted_local=deleted_local,
                deleted_remote=deleted_remote,
            )
            self._last_summaries[rule.id] = summary
            return summary
