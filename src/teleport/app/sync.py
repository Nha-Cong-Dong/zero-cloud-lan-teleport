"""Điều phối đồng bộ thư mục 2 chiều 1↔1 trên LAN ở tầng `app`.

Tái sử dụng trực tiếp:
- `teleport.core.sync`: cấu hình `SyncPairRule`, manifest `SyncEntry` và hợp nhất 3 chiều.
- `teleport.atomic`: ghi trạng thái `base` manifest nguyên tử, chịu mất điện.
- `teleport.app.transfers.TransferManager`: đẩy các tệp thay đổi qua `stream-v1` + `Smart Delta` + `zstd-v1`.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from teleport.atomic import write_atomic
from teleport.core.sync import (
    MAX_SYNC_FILES,
    SyncAction,
    SyncActionKind,
    SyncEntry,
    SyncPairRule,
    normalize_sync_rel_path,
    reconcile_manifests,
    should_ignore_sync_path,
)

log = logging.getLogger("teleport.app.sync")

_HASH_CHUNK = 256 * 1024


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junc = getattr(os.path, "isjunction", None)
    if is_junc is not None:
        with contextlib.suppress(OSError):
            if is_junc(path):
                return True
    return False


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(_HASH_CHUNK)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def scan_sync_dir(
    root: Path,
    *,
    exclude_patterns: Sequence[str] = (),
    cached: Mapping[str, SyncEntry] | None = None,
) -> dict[str, SyncEntry]:
    """Quét đệ quy thư mục đồng bộ `root` tạo manifest `rel_path -> SyncEntry`.

    Nếu tệp không đổi `(size, mtime_ns)` so với `cached`, tái sử dụng `sha256` đã biết để
    tránh đọc lại toàn bộ đĩa. Chặn symlink thoát khỏi `root`.
    """
    resolved_root = root.resolve()
    if not resolved_root.is_dir():
        return {}
    entries: dict[str, SyncEntry] = {}
    for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
        dirnames.sort()
        filenames.sort()
        # Lọc bỏ thư mục con bị loại trừ ngay tại chỗ để không đi sâu vào `.git` / `node_modules`
        kept_dirs: list[str] = []
        for dname in dirnames:
            dpath = Path(dirpath) / dname
            if _is_link_or_junction(dpath):
                continue
            try:
                rel_d = dpath.relative_to(resolved_root).as_posix()
            except ValueError:
                continue
            if not should_ignore_sync_path(rel_d, exclude_patterns):
                kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in filenames:
            if len(entries) >= MAX_SYNC_FILES:
                log.warning("Thư mục đồng bộ %s vượt ngưỡng %d tệp, dừng quét", resolved_root, MAX_SYNC_FILES)
                return entries
            fpath = Path(dirpath) / fname
            try:
                if _is_link_or_junction(fpath):
                    continue
                resolved_file = fpath.resolve()
                if not resolved_file.is_relative_to(resolved_root) or not resolved_file.is_file():
                    continue
                rel = normalize_sync_rel_path(fpath.relative_to(resolved_root).as_posix())
                if should_ignore_sync_path(rel, exclude_patterns):
                    continue
                st = resolved_file.stat()
                size = int(st.st_size)
                mtime_ns = max(0, int(st.st_mtime_ns))
                prev = cached.get(rel) if cached is not None else None
                if prev is not None and not prev.deleted and prev.size == size and prev.mtime_ns == mtime_ns:
                    digest = prev.sha256
                else:
                    digest = _sha256_file(resolved_file)
                entries[rel] = SyncEntry(rel_path=rel, size=size, mtime_ns=mtime_ns, sha256=digest)
            except (OSError, ValueError):
                continue
    return entries


class SyncStateStore:
    """Lưu bền vững `base` manifest cho từng cặp đồng bộ tại `<config_dir>/sync_state/<id>.json`."""

    def __init__(self, config_dir: Path) -> None:
        self._dir = config_dir / "sync_state"

    def _path(self, rule_id: str) -> Path:
        return self._dir / f"{rule_id}.json"

    def load_base(self, rule_id: str) -> dict[str, SyncEntry]:
        path = self._path(rule_id)
        if not path.is_file():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(raw, dict):
            return {}
        items = raw.get("entries", {})
        if not isinstance(items, dict):
            return {}
        result: dict[str, SyncEntry] = {}
        for rel, item in items.items():
            if not isinstance(rel, str) or not isinstance(item, dict):
                continue
            try:
                entry = SyncEntry.from_dict(item)
                result[entry.rel_path] = entry
            except ValueError:
                continue
        return result

    def save_base(self, rule_id: str, entries: Mapping[str, SyncEntry]) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "updated_at": int(time.time()),
            "entries": {rel: e.to_dict() for rel, e in sorted(entries.items())},
        }
        write_atomic(
            self._path(rule_id),
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
        )

    def remove(self, rule_id: str) -> None:
        path = self._path(rule_id)
        if path.exists():
            with contextlib.suppress(OSError):
                path.unlink()


@dataclass(frozen=True, slots=True)
class SyncPlanResult:
    """Kết quả lập kế hoạch một vòng đồng bộ 1↔1."""

    rule: SyncPairRule
    local_manifest: dict[str, SyncEntry]
    actions: tuple[SyncAction, ...]

    @property
    def push_paths(self) -> tuple[str, ...]:
        return tuple(a.rel_path for a in self.actions if a.kind is SyncActionKind.PUSH)

    @property
    def pull_paths(self) -> tuple[str, ...]:
        return tuple(a.rel_path for a in self.actions if a.kind is SyncActionKind.PULL)

    @property
    def conflicts(self) -> tuple[SyncAction, ...]:
        return tuple(a for a in self.actions if a.kind is SyncActionKind.CONFLICT)


def plan_sync_round(
    rule: SyncPairRule,
    remote_manifest: Mapping[str, SyncEntry],
    state_store: SyncStateStore,
    *,
    peer_label: str = "peer",
    timestamp_tag: str = "",
) -> SyncPlanResult:
    """Quét thư mục cục bộ, nạp `base` từ đĩa và tính tập `SyncAction` cho vòng đồng bộ."""
    base = state_store.load_base(rule.id)
    local = scan_sync_dir(Path(rule.local_dir), exclude_patterns=rule.exclude_patterns, cached=base)
    actions = reconcile_manifests(
        local,
        remote_manifest,
        base,
        peer_label=peer_label,
        sync_deletes=rule.sync_deletes,
        timestamp_tag=timestamp_tag or time.strftime("%Y%m%d-%H%M%S"),
    )
    return SyncPlanResult(rule=rule, local_manifest=local, actions=tuple(actions))


def _unique_conflict_dest(resolved_root: Path, conflict_rel_path: str) -> Path | None:
    """Chọn đường dẫn bản sao xung đột không trùng tên và không đi qua symlink/junction."""
    norm = normalize_sync_rel_path(conflict_rel_path)
    base_dest = resolved_root / Path(*norm.split("/"))
    cur = resolved_root
    for part in norm.split("/")[:-1]:
        cur = cur / part
        if cur.exists() and _is_link_or_junction(cur):
            return None
    if not base_dest.exists() and not _is_link_or_junction(base_dest):
        resolved = base_dest.resolve()
        return resolved if resolved.is_relative_to(resolved_root) else None
    stem = base_dest.stem
    suffix = base_dest.suffix
    parent = base_dest.parent
    for n in range(1, 10_000):
        cand = parent / f"{stem} ({n}){suffix}"
        if not cand.exists() and not _is_link_or_junction(cand):
            resolved = cand.resolve()
            return resolved if resolved.is_relative_to(resolved_root) else None
    return None


def apply_local_sync_actions(
    local_dir: Path,
    actions: Sequence[SyncAction],
) -> tuple[list[Path], list[Path]]:
    """Áp dụng phần thao tác cục bộ an toàn trước khi kéo tệp mới từ máy kia.

    - Với `CONFLICT`: sao chép (bảo toàn) tệp cục bộ sang `conflict_rel_path` (có chống trùng tên)
      trước khi nhận bản từ peer.
    - Với `DELETE_LOCAL`: xóa tệp cục bộ an toàn (chặn symlink/junction, đảm bảo nằm trong `local_dir`).
    Trả về `(saved_conflicts, deleted_files)`.
    """
    resolved_root = local_dir.resolve()
    saved_conflicts: list[Path] = []
    deleted_files: list[Path] = []

    for act in actions:
        try:
            norm = normalize_sync_rel_path(act.rel_path)
        except ValueError:
            continue
        raw_target = resolved_root / Path(*norm.split("/"))
        if _is_link_or_junction(raw_target):
            continue
        cur = resolved_root
        unsafe_parent = False
        for seg in norm.split("/")[:-1]:
            cur = cur / seg
            if cur.exists() and _is_link_or_junction(cur):
                unsafe_parent = True
                break
        if unsafe_parent:
            continue
        target = raw_target.resolve()
        if not target.is_relative_to(resolved_root):
            continue
        if act.kind is SyncActionKind.CONFLICT and act.conflict_rel_path is not None:
            if target.is_file():
                conflict_dest = _unique_conflict_dest(resolved_root, act.conflict_rel_path)
                if conflict_dest is not None:
                    conflict_dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, conflict_dest)
                    saved_conflicts.append(conflict_dest)
        elif act.kind is SyncActionKind.DELETE_LOCAL and target.is_file():
            target.unlink()
            deleted_files.append(target)

    return saved_conflicts, deleted_files
