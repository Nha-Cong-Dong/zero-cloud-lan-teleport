"""Mixin điều phối vòng đời phiên, truyền tệp và tin nhắn cho `WebGuestPage`."""

from __future__ import annotations

import contextlib
import functools
import math
import os
import time
import weakref
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, QRunnable, QThreadPool
from PySide6.QtGui import QPixmap
from shiboken6 import isValid

from teleport.app.web_guest import GuestSessionInfo, WebGuestManager
from teleport.core.display import format_size
from teleport.net.web_guest import GuestScope
from teleport.paths import default_receive_dir
from teleport.ui import motion, sounds, texts
from teleport.ui.sounds import SoundCue
from teleport.ui.web_guest_widgets import (
    _DONE_SOUND_INTERVAL,
    _PEER_FLASH_DURATION_S,
    _PEER_FLASH_PULSES,
    _TEXT_SOUND_MIN_INTERVAL_S,
    _format_pin,
    _guest_appearance,
    _load_web_font_bytes,
    _PeerItemButton,
    qr_matrix_to_pixmap,
)
from teleport.ui.widgets import InfoLevel

if TYPE_CHECKING:
    from teleport.app.node import Node
    from teleport.ui.bridge import NodeHost


class _WebGuestSessionMixin:
    """Quản lý vòng đời phiên `WebGuestManager`, sự kiện upload/download và tin nhắn."""

    _host: NodeHost | None
    _session_info: GuestSessionInfo | None
    _session_seq: int
    _shared_seq: int
    _shared_batch_seq: int
    _selected_peer_id: str | None
    _raw_qr_pixmap: QPixmap | None
    _session_expires_mono: float | None
    _last_done_sound_at: float
    _last_text_sound_at: float

    def __getattr__(self, name: str) -> Any:  # pragma: no cover - chỉ phục vụ kiểm tra kiểu tĩnh mypy
        raise AttributeError(name)

    def attach_host(self, host: NodeHost | None) -> None:
        """Gắn `NodeHost` mới khi node khởi động lại."""
        if self._host is host:
            return
        self._session_seq += 1
        self._host = host
        self._session_active = False
        self._session_info = None
        self._connected_clients = 0
        self._shared_entries.clear()
        self._shared_entry_fids.clear()
        self._download_counts.clear()
        self._staged_by_peer.clear()
        self._sync_staging_tray()
        self._peers.clear()
        self._peer_info_map.clear()
        self._selected_peer_id = None
        self._peer_timelines.clear()
        self._peer_unread.clear()
        self._peer_flash_until.clear()
        self._peer_flash_timer.stop()
        self._countdown_timer.stop()
        self._session_expires_mono = None
        self.countdown_widget.setVisible(False)
        self._peer_receive_dirs.clear()
        self._pending_uploads.clear()
        self._active_uploads.clear()
        self._thumbs.clear_cache()
        self._raw_qr_pixmap = None
        self.qr_label.setPixmap(QPixmap())
        self.short_url_label.setText("")
        self.pin_label.setText("")
        self.short_access_box.setVisible(False)
        self._render_progress()
        self._sync_session_controls()
        self._rebuild_peers_list()
        self._sync_chat_header()
        self._rebuild_chat_list()

    def ensure_started(self, initial_paths: Sequence[Path] = ()) -> None:
        """Bảo đảm phiên đang chạy; thêm `initial_paths` vào danh sách chia sẻ."""
        if initial_paths:
            self.add_shared_paths(initial_paths)
        if not self._session_active and self._host is not None:
            self._start_host_session()

    def add_shared_paths(self, paths: Sequence[Path]) -> int:
        """Thêm các tệp hoặc thư mục hợp lệ vào danh sách chia sẻ; trả số mục mới thêm."""
        scope = self._selected_scope()
        if scope in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY):
            self.info_bar.show_message(
                InfoLevel.INFO,
                QCoreApplication.translate(
                    "WebGuest",
                    "Chế độ hiện tại chỉ nhận tệp từ trình duyệt; "
                    "đổi quyền sang Hai chiều hoặc Chỉ gửi để chia sẻ tệp.",
                ),
            )
            return 0
        target_pid = self._selected_peer_id
        bucket = target_pid or ""
        batch_ts = time.monotonic()
        wall_ts = time.time()
        self._shared_batch_seq += 1
        batch_id = f"b:{self._shared_batch_seq}"
        added: list[tuple[str, Path]] = []
        for raw in paths:
            p = Path(raw)
            try:
                ok = p.is_file() or p.is_dir()
            except OSError:
                ok = False
            if not ok:
                continue
            self._shared_seq += 1
            share_key = f"sh:{self._shared_seq}"
            self._shared_entries[share_key] = (p, target_pid)
            self._peer_timelines.setdefault(bucket, []).append(
                ("shared", (p, batch_ts, wall_ts, share_key, batch_id))
            )
            added.append((share_key, p))
            if p.is_dir():
                self._scan_folder_async(p)
        if not added:
            return 0
        self._rebuild_chat_list(scroll_to_bottom=True)
        if self._session_active and self._host is not None:
            host = self._host
            seq = self._session_seq
            for share_key, p in added:

                def _add(
                    node: Node,
                    file_path: Path = p,
                    peer_target: str | None = target_pid,
                    bid: str = batch_id,
                ) -> str | None:
                    if node._guest_manager is None:
                        return None
                    return node._guest_manager.add_file_to_share(file_path, peer_id=peer_target, batch_id=bid)

                host.call(
                    _add,
                    functools.partial(self._on_remote_file_added, host, seq, share_key),
                )
        return len(added)

    def remove_shared_keys(self, keys: Sequence[str]) -> bool:
        """Gỡ đúng các lượt chia sẻ theo mã `share_key` (không ảnh hưởng lượt gửi trùng đường dẫn khác)."""
        targets = [k for k in keys if k in self._shared_entries]
        if not targets:
            return False
        target_set = set(targets)
        fids: list[str] = []
        for key in targets:
            self._shared_entries.pop(key, None)
            self._download_counts.pop(key, None)
            fid = self._shared_entry_fids.pop(key, None)
            if fid:
                fids.append(fid)
        for pid, items in list(self._peer_timelines.items()):
            self._peer_timelines[pid] = [
                entry
                for entry in items
                if not (entry[0] == "shared" and self._shared_key(entry[1]) in target_set)
            ]
        if fids and self._host is not None and self._session_active:

            def _remove(node: Node, file_ids: list[str] = fids) -> None:
                if node._guest_manager is not None:
                    for fid in file_ids:
                        node._guest_manager.remove_shared_file(fid)

            self._host.call(_remove)
        self._rebuild_chat_list()
        return True

    def remove_shared_path(self, path: Path) -> None:
        """Gỡ một tệp/thư mục khỏi danh sách chia sẻ (cả máy chủ lẫn UI)."""
        self.remove_shared_paths([path])

    def remove_shared_paths(self, paths: Sequence[Path]) -> None:
        """Gỡ nhiều tệp/thư mục khỏi danh sách chia sẻ trong một lần cập nhật giao diện."""
        path_set = set(paths)
        keys = [k for k, (p, _) in self._shared_entries.items() if p in path_set]
        if keys:
            self.remove_shared_keys(keys)

    def _open_receive_dir(self) -> None:
        """Mở thư mục nhận của phiên hiện tại mà không cần dừng phiên."""
        target = self._session_info.receive_dir if self._session_info is not None else None
        if target is not None:
            target.mkdir(parents=True, exist_ok=True)
            self._open_received(target)

    def _close_and_open_receive_dir(self) -> None:
        """Đóng phiên hiện tại và mở thư mục thu tệp trong trình quản lý tệp."""
        target = self._session_info.receive_dir if self._session_info is not None else None
        self.stop_session()
        if target is not None:
            target.mkdir(parents=True, exist_ok=True)
            self._open_received(target)

    def stop_session(self) -> None:
        """Dừng phiên Web khách trên host hiện tại và cập nhật giao diện."""
        self._session_seq += 1
        was_active = self._session_active
        self._session_active = False
        self._session_info = None
        self._connected_clients = 0
        self._shared_entry_fids.clear()
        self._active_uploads.clear()
        self._upload_started_at.clear()
        self._active_downloads.clear()
        self._download_counts.clear()
        self._peers.clear()
        self._peer_flash_until.clear()
        self._peer_flash_timer.stop()
        self._countdown_timer.stop()
        self._session_expires_mono = None
        self.countdown_widget.setVisible(False)
        for info in self._peer_info_map.values():
            info["online"] = False
        canceled_any = False
        for rec in self._pending_uploads.values():
            if rec.get("status") == "pending":
                rec["status"] = "canceled"
                canceled_any = True
        self._raw_qr_pixmap = None
        self.qr_label.setPixmap(QPixmap())
        self.short_url_label.setText("")
        self.pin_label.setText("")
        self.short_access_box.setVisible(False)
        self._render_progress()
        self._sync_session_controls()
        self._rebuild_peers_list()
        self._sync_chat_header()
        if canceled_any:
            self._rebuild_chat_list()
        host = self._host
        if was_active and host is not None:

            async def _async_stop(node: Node) -> None:
                await node.stop_guest_session()

            with contextlib.suppress(Exception):
                host.submit(_async_stop)

    def _scan_folder_async(self, path: Path) -> None:
        if path in self._folder_stats or path in self._folder_scanning:
            return
        self._folder_scanning.add(path)
        page_ref = weakref.ref(self)

        class _FolderScanTask(QRunnable):
            def run(self_task) -> None:
                count = 0
                total = 0
                ok = True
                try:
                    for _root, _dirs, files in os.walk(path):
                        for fn in files:
                            count += 1
                            with contextlib.suppress(OSError):
                                total += os.path.getsize(os.path.join(_root, fn))
                            if count >= 5000:
                                break
                        if count >= 5000:
                            break
                except OSError:
                    ok = False
                page = page_ref()
                if page is not None and isValid(page):
                    with contextlib.suppress(RuntimeError):
                        page.folder_stats_ready.emit(str(path), count if ok else -1, total)

        task = _FolderScanTask()
        task.setAutoDelete(True)
        QThreadPool.globalInstance().start(task)

    def _on_folder_stats_ready(self, path_str: str, count: int, total: int) -> None:
        p = Path(path_str)
        self._folder_scanning.discard(p)
        if count < 0:
            return
        self._folder_stats[p] = (count, total)
        if any(ep == p for ep, _ in self._shared_entries.values()):
            self._rebuild_chat_list()

    def _toggle_session(self) -> None:
        if self._session_active:
            self.stop_session()
        else:
            self.info_bar.clear()
            self._start_host_session()

    def _start_host_session(self) -> None:
        host = self._host
        if host is None:
            return
        self._session_seq += 1
        seq = self._session_seq
        scope = self._selected_scope()
        timeout = self._selected_timeout()
        one_shot = self.one_shot_check.isChecked()
        auto_accept = self.auto_accept_check.isChecked()
        preferred_ip = self._preferred_ip
        shared_snapshot = [(p, target) for p, target in self._shared_entries.values()]
        peer_dirs_snapshot = dict(self._peer_receive_dirs)

        page_ref = weakref.ref(self)

        def _emit_if_alive(signal_name: str, *args: Any) -> None:
            page = page_ref()
            if page is None:
                return
            with contextlib.suppress(RuntimeError):
                if isValid(page):
                    getattr(page, signal_name).emit(*args)

        def on_prog(name: str, cur: int, tot: int) -> None:
            _emit_if_alive("upload_progress", name, cur, tot)

        def on_upload_req(uid: str, pid: str, pname: str, name: str, size: int) -> None:
            _emit_if_alive("upload_requested", uid, pid, pname, name, size)

        def on_peer_comp(pid: str, pname: str, name: str, size: int, path: Path) -> None:
            _emit_if_alive("peer_upload_completed", pid, pname, name, size, str(path))

        def on_peer_aborted(pid: str, name: str, reason: str) -> None:
            _emit_if_alive("peer_upload_aborted", pid, name, reason)

        def on_peer_text(pid: str, pname: str, text: str) -> None:
            _emit_if_alive("peer_text_received", pid, pname, text)

        def on_peers(peers_list: list[dict[str, Any]]) -> None:
            _emit_if_alive("peers_changed", peers_list)

        def on_timeout() -> None:
            _emit_if_alive("session_ended")

        def on_clients(count: int) -> None:
            _emit_if_alive("clients_changed", count)

        def on_dl_start(fid: str, name: str, pid: str, tot: int) -> None:
            _emit_if_alive("download_started", fid, name, pid, tot)

        def on_dl_prog(fid: str, pid: str, sent: int, tot: int) -> None:
            _emit_if_alive("download_progressed", fid, pid, sent, tot)

        def on_dl_done(fid: str, name: str, pid: str, sent: int) -> None:
            _emit_if_alive("download_completed", fid, name, pid, sent)

        def on_sess_ext(rem: float | None) -> None:
            _emit_if_alive("session_extended_remotely", rem)

        async def _async_start(node: Node) -> tuple[GuestSessionInfo, list[tuple[str, Path, bool]]]:
            await node.stop_guest_session()
            recv_dir = node.transfers.receive_dir or default_receive_dir()
            if scope is GuestScope.DROP_ONLY or getattr(node, "create_subfolder", True):
                from teleport.app.transfers import make_transfer_subfolder_name

                label = (
                    QCoreApplication.translate("WebGuest", "Phòng thu tệp")
                    if scope is GuestScope.DROP_ONLY
                    else QCoreApplication.translate("WebGuest", "Trình duyệt")
                )
                sub_name = make_transfer_subfolder_name(label)
                recv_dir = recv_dir / sub_name
            ui_theme, ui_accent = _guest_appearance(node)
            node._guest_manager = WebGuestManager(
                receive_dir=recv_dir,
                device_name=node.name,
                inactivity_timeout=timeout,
                on_upload_progress=on_prog,
                on_session_timeout=on_timeout,
                on_clients_changed=on_clients,
                on_peers_changed=on_peers,
                on_peer_text_received=on_peer_text,
                on_peer_upload_complete=on_peer_comp,
                on_peer_upload_aborted=on_peer_aborted,
                theme=ui_theme,
                accent=ui_accent,
                auto_accept=auto_accept,
                on_upload_request=on_upload_req,
                on_download_start=on_dl_start,
                on_download_progress=on_dl_prog,
                on_download_complete=on_dl_done,
                on_session_extended=on_sess_ext,
                font_bytes=_load_web_font_bytes(),
            )
            ifaces = list(node._guest_manager.available_interfaces())
            info = await node._guest_manager.start_session(
                shared_targets=shared_snapshot,
                preferred_ip=preferred_ip,
                scope=scope,
                one_shot=one_shot,
            )
            _emit_if_alive("interfaces_loaded", ifaces)
            for pid, pdir in peer_dirs_snapshot.items():
                node._guest_manager.set_peer_upload_dir(pid, pdir)
            mapped = [
                (fid, path, is_dir)
                for fid, _name, path, _size, is_dir in node._guest_manager.shared_files_snapshot()
            ]
            return info, mapped

        def _on_done(result: tuple[GuestSessionInfo, list[tuple[str, Path, bool]]] | BaseException) -> None:
            if not isValid(self) or seq != self._session_seq or host is not self._host:
                return
            if isinstance(result, BaseException):
                _emit_if_alive("session_failed", str(result))
                return
            info, mapped = result
            _emit_if_alive("session_started", info, mapped)

        self._connected_clients = 0
        self._session_active = True
        self._sync_session_controls()
        host.submit(_async_start, _on_done)

    def _on_clients_changed(self, count: int) -> None:
        previous = self._connected_clients
        self._connected_clients = max(0, int(count))
        if previous == 0 and self._connected_clients >= 1:
            sounds.play(SoundCue.GUEST_CONNECTED)
        self._sync_session_controls()

    def _on_remote_file_added(self, host: NodeHost, seq: int, share_key: str, result: object) -> None:
        if not isValid(self) or seq != self._session_seq or host is not self._host:
            return
        if isinstance(result, str) and result and share_key in self._shared_entries:
            self._shared_entry_fids[share_key] = result

    def _on_session_started(self, info_obj: object, mapped_obj: object) -> None:
        if not isinstance(info_obj, GuestSessionInfo):
            return
        self._session_active = True
        self._session_info = info_obj
        self._shared_entry_fids.clear()
        pending_by_path: dict[Path, list[str]] = {}
        for key, (ep, _) in self._shared_entries.items():
            pending_by_path.setdefault(ep, []).append(key)
        if isinstance(mapped_obj, list):
            for entry in mapped_obj:
                if isinstance(entry, tuple) and len(entry) >= 2:
                    fid, p = entry[0], entry[1]
                    if isinstance(fid, str) and isinstance(p, Path):
                        bucket = pending_by_path.get(p)
                        if bucket:
                            self._shared_entry_fids[bucket.pop(0)] = fid
        raw_qr = qr_matrix_to_pixmap(info_obj.qr_matrix, module_size=5, border=2)
        self._raw_qr_pixmap = raw_qr
        self._apply_qr_pixmap()
        has_short = bool(info_obj.short_url and info_obj.pin)
        if has_short:
            self.short_url_label.setText(info_obj.short_url)
            self.pin_label.setText(_format_pin(info_obj.pin))
            self.short_access_box.setVisible(True)
        else:
            self.short_url_label.setText("")
            self.pin_label.setText("")
            self.short_access_box.setVisible(False)
        self.copy_short_feedback.cancel()
        self.copy_pin_feedback.cancel()
        timeout = self._selected_timeout()
        self._refresh_countdown_deadline(timeout if timeout > 0 else None)
        self.ip_combo.setVisible(self.ip_combo.count() > 1)
        self._sync_session_controls()

    def _on_session_failed(self, err: str) -> None:
        self._session_active = False
        self._session_info = None
        self._connected_clients = 0
        self._sync_session_controls()
        self.info_bar.show_message(
            InfoLevel.ERROR,
            QCoreApplication.translate("WebGuest", "Không thể khởi động phiên khách: ") + err,
        )

    def _on_session_ended(self) -> None:
        self._session_active = False
        self._session_info = None
        self._connected_clients = 0
        self._peers.clear()
        for info in self._peer_info_map.values():
            info["online"] = False
        canceled_any = False
        for rec in self._pending_uploads.values():
            if rec.get("status") == "pending":
                rec["status"] = "canceled"
                canceled_any = True
        self._raw_qr_pixmap = None
        self.qr_label.setPixmap(QPixmap())
        self.short_url_label.setText("")
        self.pin_label.setText("")
        self.short_access_box.setVisible(False)
        self._countdown_timer.stop()
        self._session_expires_mono = None
        self.countdown_widget.setVisible(False)
        self.ip_combo.setVisible(False)
        self._sync_session_controls()
        self._rebuild_peers_list()
        self._sync_chat_header()
        if canceled_any:
            self._rebuild_chat_list()

    def _set_progress_display(self, value: object) -> None:
        try:
            frac = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            frac = self.progress_bar.value() / 100.0
        self._progress_display = max(0.0, min(1.0, frac))
        self.progress_bar.update()

    def _on_upload_progress(self, filename: str, current: int, total: int) -> None:
        self._touch_countdown()
        if filename not in self._upload_started_at:
            self._upload_started_at[filename] = (time.monotonic(), current)
        self._active_uploads[filename] = (current, total)
        self._render_progress()

    def _on_peer_upload_aborted(self, _peer_id: str, filename: str, _reason: str) -> None:
        if filename in self._active_uploads:
            self._active_uploads.pop(filename, None)
            self._upload_started_at.pop(filename, None)
            self._render_progress()

    def _on_download_started(self, file_id: str, filename: str, peer_id: str, total: int) -> None:
        self._touch_countdown()
        self._active_downloads[f"{peer_id}:{file_id}"] = (filename, 0, total)
        self._render_progress()

    def _on_download_progressed(self, file_id: str, peer_id: str, sent: int, total: int) -> None:
        self._touch_countdown()
        key = f"{peer_id}:{file_id}"
        cur = self._active_downloads.get(key)
        fname = cur[0] if cur is not None else file_id
        self._active_downloads[key] = (fname, sent, total)
        self._render_progress()

    def _on_download_completed(self, file_id: str, _filename: str, peer_id: str, _sent: int) -> None:
        self._touch_countdown()
        self._active_downloads.pop(f"{peer_id}:{file_id}", None)
        for share_key, fid in self._shared_entry_fids.items():
            if fid == file_id:
                self._download_counts[share_key] = self._download_counts.get(share_key, 0) + 1
                self._rebuild_chat_list()
                break
        self._render_progress()

    def _on_session_extended_remotely(self, remaining_obj: object) -> None:
        if isinstance(remaining_obj, (int, float)) and remaining_obj > 0:
            self._refresh_countdown_deadline(float(remaining_obj))

    def _play_transfer_done_sound(self) -> None:
        now = time.monotonic()
        if self._last_done_sound_at == 0.0 or (now - self._last_done_sound_at) >= _DONE_SOUND_INTERVAL:
            self._last_done_sound_at = now
            sounds.play(SoundCue.TRANSFER_DONE)

    def _ensure_peer_record(self, peer_id: str, peer_name: str, *, online: bool = True) -> bool:
        if not peer_id:
            return False
        cur = self._peer_info_map.get(peer_id)
        if cur is None:
            self._peer_info_map[peer_id] = {
                "id": peer_id,
                "name": peer_name or peer_id[:8],
                "ip": "",
                "online": online,
            }
            return True
        changed = False
        if peer_name and cur.get("name") != peer_name:
            cur["name"] = peer_name
            changed = True
        if bool(cur.get("online")) != online:
            cur["online"] = online
            changed = True
        return changed

    def _on_peers_changed(self, peers_obj: object) -> None:
        self._touch_countdown()
        incoming = [dict(p) for p in peers_obj] if isinstance(peers_obj, list) else []
        online_ids: set[str] = set()
        for p in incoming:
            pid = str(p.get("id", ""))
            if not pid:
                continue
            online_ids.add(pid)
            self._peer_info_map[pid] = {
                "id": pid,
                "name": str(p.get("name") or pid[:8]),
                "ip": str(p.get("ip") or ""),
                "online": True,
            }
        for pid, info in self._peer_info_map.items():
            if pid not in online_ids:
                info["online"] = False
        self._peers = incoming
        if self._selected_peer_id is None and incoming:
            first_pid = str(incoming[0].get("id", ""))
            if first_pid:
                self._selected_peer_id = first_pid
                self._peer_unread[first_pid] = 0
        self._rebuild_peers_list()
        self._sync_chat_header()
        self._rebuild_chat_list()

    def _play_message_sound(self) -> None:
        now = time.monotonic()
        if now - self._last_text_sound_at >= _TEXT_SOUND_MIN_INTERVAL_S:
            self._last_text_sound_at = now
            sounds.play(SoundCue.MESSAGE_INCOMING)

    def _peer_flash_level(self, peer_id: str, now: float | None = None) -> float:
        deadline = self._peer_flash_until.get(peer_id)
        if deadline is None:
            return 0.0
        cur = time.monotonic() if now is None else now
        remaining = deadline - cur
        if remaining <= 0.0:
            self._peer_flash_until.pop(peer_id, None)
            return 0.0
        progress = max(0.0, min(1.0, 1.0 - (remaining / _PEER_FLASH_DURATION_S)))
        wave = 0.5 * (1.0 + math.cos(2.0 * math.pi * _PEER_FLASH_PULSES * progress))
        return max(0.0, min(1.0, wave * (1.0 - progress)))

    def _trigger_peer_flash(self, peer_id: str) -> None:
        if not peer_id:
            return
        now = time.monotonic()
        self._peer_flash_until[peer_id] = now + _PEER_FLASH_DURATION_S
        level = self._peer_flash_level(peer_id, now)
        for i in range(self.peer_items_layout.count()):
            item = self.peer_items_layout.itemAt(i)
            w = item.widget() if item is not None else None
            if isinstance(w, _PeerItemButton) and w.property("peerId") == peer_id:
                w.set_flash_level(level)
        if not self._peer_flash_timer.isActive():
            self._peer_flash_timer.start()

    def _tick_peer_flash(self) -> None:
        if not isValid(self) or not isValid(self.peer_list_widget):
            return
        now = time.monotonic()
        expired = [pid for pid, deadline in self._peer_flash_until.items() if now >= deadline]
        for pid in expired:
            self._peer_flash_until.pop(pid, None)
        for i in range(self.peer_items_layout.count()):
            item = self.peer_items_layout.itemAt(i)
            w = item.widget() if item is not None else None
            if isinstance(w, _PeerItemButton):
                pid = str(w.property("peerId") or "")
                w.set_flash_level(self._peer_flash_level(pid, now))
        if not self._peer_flash_until:
            self._peer_flash_timer.stop()

    def _select_peer(self, peer_id: str | None) -> None:
        self._selected_peer_id = peer_id
        if peer_id:
            self._peer_unread[peer_id] = 0
            self._peer_flash_until.pop(peer_id, None)
        if not self._peer_flash_until:
            self._peer_flash_timer.stop()
        self._rebuild_peers_list()
        self._sync_chat_header()
        self._sync_staging_tray()
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_upload_completed(self, filename: str, size: int, path_str: str) -> None:
        self._active_uploads.pop(filename, None)
        self._render_progress()
        self._play_transfer_done_sound()
        path_obj = Path(path_str)
        self._received_entries.insert(0, (filename, size, path_obj))
        bucket = self._selected_peer_id or ""
        self._peer_timelines.setdefault(bucket, []).append(
            ("received", (filename, size, path_obj, time.monotonic(), time.time()))
        )
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_peer_upload_completed(
        self, peer_id: str, peer_name: str, filename: str, size: int, path_str: str
    ) -> None:
        self._touch_countdown()
        self._active_uploads.pop(filename, None)
        self._render_progress()
        self._play_transfer_done_sound()
        peer_changed = self._ensure_peer_record(peer_id, peer_name, online=True)
        path_obj = Path(path_str)
        self._received_entries.insert(0, (filename, size, path_obj))
        timeline = self._peer_timelines.setdefault(peer_id, [])
        for idx, (kind, payload) in enumerate(timeline):
            if kind == "pending_upload" and isinstance(payload, str):
                rec = self._pending_uploads.get(payload)
                if rec is not None and rec.get("status") == "accepted" and rec.get("filename") == filename:
                    timeline.pop(idx)
                    self._pending_uploads.pop(payload, None)
                    break
        timeline.append(("received", (filename, size, path_obj, time.monotonic(), time.time())))
        sidebar_dirty = peer_changed
        if self._selected_peer_id is None:
            self._selected_peer_id = peer_id
            self._peer_unread[peer_id] = 0
            sidebar_dirty = True
        elif self._selected_peer_id != peer_id:
            self._peer_unread[peer_id] = self._peer_unread.get(peer_id, 0) + 1
            sidebar_dirty = True
        if sidebar_dirty:
            self._rebuild_peers_list()
            self._sync_chat_header()
        self._trigger_peer_flash(peer_id)
        if self._selected_peer_id == peer_id:
            self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_upload_requested(
        self, upload_id: str, peer_id: str, peer_name: str, filename: str, size: int
    ) -> None:
        self._ensure_peer_record(peer_id, peer_name, online=True)
        self._pending_uploads[upload_id] = {
            "id": upload_id,
            "peer_id": peer_id,
            "filename": filename,
            "size": size,
            "status": "pending",
            "created_at": time.time(),
        }
        self._peer_timelines.setdefault(peer_id, []).append(("pending_upload", upload_id))
        if self._selected_peer_id is None:
            self._selected_peer_id = peer_id
            self._peer_unread[peer_id] = 0
        elif self._selected_peer_id != peer_id:
            self._peer_unread[peer_id] = self._peer_unread.get(peer_id, 0) + 1
        sounds.play(SoundCue.OFFER_INCOMING)
        self._trigger_peer_flash(peer_id)
        self._rebuild_peers_list()
        self._sync_chat_header()
        if self._selected_peer_id == peer_id:
            self._rebuild_chat_list(scroll_to_bottom=True)

    def _respond_upload_request(self, upload_id: str, accept: bool) -> None:
        rec = self._pending_uploads.get(upload_id)
        if rec is None or rec.get("status") != "pending":
            return
        rec["status"] = "accepted" if accept else "rejected"
        if self._host is not None and self._session_active:

            def _resolve(node: Node, uid: str = upload_id, ok: bool = accept) -> None:
                if node._guest_manager is not None:
                    node._guest_manager.resolve_upload_request(uid, ok)

            self._host.call(_resolve)
        self._rebuild_chat_list()

    def _render_progress(self) -> None:
        t = QCoreApplication.translate
        if not self._active_uploads and not self._active_downloads:
            self._last_progress_percent = -1
            self._progress_display = 0.0
            if not self.progress_container.isHidden():
                self.progress_container.setVisible(False)
            return
        if self._active_uploads:
            count = len(self._active_uploads)
            total = sum(max(0, tot) for _, tot in self._active_uploads.values())
            current = sum(
                max(0, min(cur, tot) if tot > 0 else cur) for cur, tot in self._active_uploads.values()
            )
            percent = int((current / total) * 100) if total > 0 else 0
            now = time.monotonic()
            speed_bps = 0.0
            for fname, (cur_b, _tot_b) in self._active_uploads.items():
                started = self._upload_started_at.get(fname)
                if started is not None and (now - started[0]) >= 0.4:
                    delta = max(0, cur_b - started[1])
                    speed_bps += delta / (now - started[0])
            speed_suffix = f" · {format_size(int(speed_bps))}/s" if speed_bps >= 1024 else ""
            size_info = f"({format_size(current)}/{format_size(total)}{speed_suffix})"
            if count == 1:
                filename = next(iter(self._active_uploads))
                label_text = texts.fill(
                    t("WebGuest", "Đang nhận {filename}: {percent}% {size_info}"),
                    filename=filename,
                    percent=str(percent),
                    size_info=size_info,
                )
            else:
                label_text = texts.fill(
                    t("WebGuest", "Đang nhận %n file: {percent}% {size_info}", None, count),
                    percent=str(percent),
                    size_info=size_info,
                )
        else:
            count = len(self._active_downloads)
            total = sum(max(0, tot) for _, _, tot in self._active_downloads.values())
            current = sum(
                max(0, min(cur, tot) if tot > 0 else cur) for _, cur, tot in self._active_downloads.values()
            )
            percent = int((current / total) * 100) if total > 0 else 0
            size_info = f"({format_size(current)}/{format_size(total)})"
            if count == 1:
                filename = next(iter(self._active_downloads.values()))[0]
                label_text = texts.fill(
                    t("WebGuest", "Trình duyệt đang tải {filename}: {percent}% {size_info}"),
                    filename=filename,
                    percent=str(percent),
                    size_info=size_info,
                )
            else:
                label_text = texts.fill(
                    t("WebGuest", "Trình duyệt đang tải %n file: {percent}% {size_info}", None, count),
                    percent=str(percent),
                    size_info=size_info,
                )
        if percent != self._last_progress_percent:
            self._last_progress_percent = percent
            self.progress_bar.setValue(percent)
            motion.animate_value(
                self.progress_bar,
                self._progress_display,
                percent / 100.0,
                motion.FAST,
                self._set_progress_display,
                key="web_guest_bar",
            )
        self.progress_label.setText(label_text)
        if self.progress_container.isHidden():
            self.progress_container.setVisible(True)

    def _send_text(self) -> None:
        staged = list(self.staged_paths())
        text = self.text_input.text().strip()
        if staged:
            if self._selected_scope() in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY):
                self.add_shared_paths(staged)
            else:
                self.clear_staged()
                self.add_shared_paths(staged)
        if not text or self._host is None or not self._session_active:
            return
        if len(text.encode("utf-8")) > 64 * 1024:
            self.info_bar.show_message(
                InfoLevel.ERROR,
                QCoreApplication.translate(
                    "WebGuest",
                    "Tin nhắn vượt quá giới hạn 64 KB. Hãy chia ngắn hoặc gửi dưới dạng tệp.",
                ),
            )
            return
        target_pid = self._selected_peer_id
        host = self._host
        seq = self._session_seq

        def _send(node: Node, msg: str = text, peer_target: str | None = target_pid) -> bool:
            if node._guest_manager is None:
                return False
            node._guest_manager.send_text(msg, peer_id=peer_target)
            return True

        def _on_sent(result: object) -> None:
            if not isValid(self) or seq != self._session_seq or host is not self._host:
                return
            if isinstance(result, BaseException):
                self.info_bar.show_message(
                    InfoLevel.ERROR,
                    QCoreApplication.translate("WebGuest", "Không gửi được tin nhắn: ") + str(result),
                )
                return
            if result:
                self.text_input.clear()
                self._text_entries.insert(0, (True, text))
                bucket = target_pid or ""
                self._peer_timelines.setdefault(bucket, []).append(("text", (True, text, time.time())))
                self._rebuild_chat_list(scroll_to_bottom=True)

        host.call(_send, _on_sent)

    def _on_text_received(self, text: str) -> None:
        self._touch_countdown()
        self._text_entries.insert(0, (False, text))
        bucket = self._selected_peer_id or ""
        self._peer_timelines.setdefault(bucket, []).append(("text", (False, text, time.time())))
        self._play_message_sound()
        if self._selected_peer_id:
            self._trigger_peer_flash(self._selected_peer_id)
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_peer_text_received(self, peer_id: str, peer_name: str, text: str) -> None:
        self._touch_countdown()
        self._ensure_peer_record(peer_id, peer_name, online=True)
        self._text_entries.insert(0, (False, text))
        self._peer_timelines.setdefault(peer_id, []).append(("text", (False, text, time.time())))
        if self._selected_peer_id is None:
            self._selected_peer_id = peer_id
            self._peer_unread[peer_id] = 0
        elif self._selected_peer_id != peer_id:
            self._peer_unread[peer_id] = self._peer_unread.get(peer_id, 0) + 1
        self._play_message_sound()
        self._trigger_peer_flash(peer_id)
        self._rebuild_peers_list()
        self._sync_chat_header()
        if self._selected_peer_id == peer_id:
            self._rebuild_chat_list(scroll_to_bottom=True)
