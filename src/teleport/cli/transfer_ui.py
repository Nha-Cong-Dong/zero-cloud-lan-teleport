"""Định dạng lời hỏi, dòng tiến độ và sự kiện truyền file trên CLI."""

from __future__ import annotations

import math
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from teleport.app.transfers import (
    DataUnreachable,
    Direction,
    FileDone,
    OfferReceived,
    TransferFinished,
    TransferInfo,
    TransferKey,
    TransferProgress,
    TransferResumed,
    TransferStatus,
    TransferStatusChanged,
    TransferUpdate,
)
from teleport.cli.messages import (
    _RECONNECTING,
    _cut,
    _dir_label,
    _file_at,
    _file_label,
    _Output,
    _peer_label,
    _percent_tenths,
    _printable,
    _unreachable_data_message,
    transfer_result_message,
    transfer_resumed_message,
)
from teleport.core.display import format_duration, format_size, text_width


def _terminal_width() -> int:
    """Số cột của terminal (seam cho test)."""
    return shutil.get_terminal_size().columns


def offer_prompt_lines(offer: OfferReceived, *, peer_name: str | None, receive_dir: Path | None) -> list[str]:
    """Các dòng của lời hỏi nhận file trước câu “Nhận? [c/k]: ” (docs/mvp.md mục 7.3, bản CLI).

    Tiêu đề có tên máy gửi trong “…” (`display_name`), rồi tối đa `_OFFER_LIST_MAX` dòng
    “tên file  dung lượng” (tên qua `display_filename`, cột dung lượng thẳng hàng), dòng
    “… và N file khác” nếu còn, rồi “Lưu vào: …”.
    """
    import teleport.cli as _cli

    p = _peer_label(peer_name, offer.key.device_id)
    n = len(offer.files)
    lines = [f"“{p}” muốn gửi {n} file ({format_size(offer.total_bytes)}):"]
    limit = _cli._OFFER_LIST_MAX
    shown = [
        (_file_label(name), format_size(entry.size))
        for name, entry in zip(offer.names[:limit], offer.files[:limit], strict=False)
    ]
    column = max((text_width(name) for name, _ in shown), default=0) + 4
    for name, size in shown:
        lines.append(f"  {name}{' ' * (column - text_width(name))}{size}")
    if n > len(shown):
        lines.append(f"  … và {n - len(shown)} file khác")
    lines.append(f"Lưu vào: {_dir_label(receive_dir)}")
    return lines


def progress_line(update: TransferProgress, *, peer_name: str | None, width: int | None) -> str:
    """Dòng tiến độ: `  42,0% · 3,4 GB / 8,4 GB · 85,2 MB/s · còn 1 phút 2 giây · video.mp4 (1/3)`.

    `peer_name` khác None (lệnh `receive`): thêm tiền tố tên máy gửi. Chưa đo được tốc độ (`eta`
    None): “đang tính thời gian còn lại”. `width`: số cột của terminal; dòng trả về ≤ `width` − 1
    cột (cột cuối để trống, terminal không tự xuống dòng), cắt ở cuối kèm `…`; None: không cắt.
    """
    info = update.info
    tenths = _percent_tenths(info.done_bytes, info.total_bytes)
    speed = update.bytes_per_second
    speed_bytes = int(speed) if math.isfinite(speed) and speed > 0 else 0
    eta = update.eta
    remaining = (
        "đang tính thời gian còn lại"
        if eta is None or not math.isfinite(eta)
        else f"còn {format_duration(eta)}"
    )
    parts = [
        f"{tenths // 10},{tenths % 10}%",
        f"{format_size(max(0, info.done_bytes))} / {format_size(max(0, info.total_bytes))}",
        f"{format_size(speed_bytes)}/s",
        remaining,
    ]
    n = len(info.names)
    if n:
        i = min(max(info.file_index, 0), n - 1)
        parts.append(f"{_file_label(info.names[i])} ({i + 1}/{n})")
    prefix = "" if peer_name is None else f"{_peer_label(peer_name, info.key.device_id)}: "
    line = "  " + prefix + " · ".join(parts)
    return line if width is None else _cut(line, width - 1)


def _key_of(update: TransferUpdate) -> TransferKey | None:
    if isinstance(update, OfferReceived | FileDone):
        return update.key
    if isinstance(update, TransferStatusChanged | TransferProgress | TransferFinished | TransferResumed):
        return update.info.key
    return None  # DataUnreachable: chỉ có device_id


def _transfer_fields(key: TransferKey) -> dict[str, Any]:
    return {"transfer_id": key.transfer_id, "direction": key.direction.value, "device_id": key.device_id}


class _TransferPrinter:
    """In sự kiện của lượt truyền (trạng thái, tiến độ, file xong, kết quả) ở chế độ text và JSON.

    `name_of(device_id)`: tên máy kia (chưa qua `display_name`); `receive_dir()`: thư mục nhận.
    `prefix`: dòng tiến độ có tiền tố tên máy kia (`receive`, nhiều lượt cùng lúc).
    """

    def __init__(
        self,
        output: _Output,
        *,
        name_of: Callable[[str], str | None],
        receive_dir: Callable[[], Path | None],
        prefix: bool,
    ) -> None:
        self._output = output
        self._name_of = name_of
        self._receive_dir = receive_dir
        self._prefix = prefix
        self._file_counts: dict[TransferKey, int] = {}
        self._plain_at: dict[TransferKey, float] = {}  # không TTY: lúc in dòng tiến độ gần nhất
        # `done_bytes` của lần in tiến độ gần nhất: app vẫn phát `TransferProgress` khi lượt đứng
        # yên, CLI chỉ in (text và JSON) khi `done_bytes` đổi.
        self._printed_done: dict[TransferKey, int] = {}

    def _peer(self, device_id: str) -> str:
        return _peer_label(self._name_of(device_id), device_id)

    def note_files(self, key: TransferKey, count: int) -> None:
        self._file_counts[key] = count

    def handle(self, update: TransferUpdate) -> None:
        if isinstance(update, TransferStatusChanged):
            self.status(update.info)
        elif isinstance(update, TransferResumed):
            self._resumed(update.info)
        elif isinstance(update, TransferProgress):
            self._progress(update)
        elif isinstance(update, FileDone):
            self._file_done(update)
        elif isinstance(update, TransferFinished):
            self.finished(update)
        elif isinstance(update, DataUnreachable):
            self._unreachable(update.device_id)

    def status(self, info: TransferInfo, *, quiet_reconnecting: bool = False) -> None:
        """Trạng thái mới của lượt. `quiet_reconnecting`: không in dòng “Đang nối lại…” (JSON vẫn có)."""
        key = info.key
        self.note_files(key, len(info.files))
        out = self._output
        out.event("status", **_transfer_fields(key), status=info.status.value)
        sending = key.direction is Direction.SEND
        status = info.status
        if status is TransferStatus.QUEUED and sending:
            out.text(f"Đang chờ {self._peer(key.device_id)} nhận xong lượt trước…")
        elif status is TransferStatus.WAITING and sending:
            out.text(f"Đang chờ {self._peer(key.device_id)} trả lời…")
        elif status is TransferStatus.RECONNECTING:
            if not quiet_reconnecting:
                out.text(_RECONNECTING)
        elif status is TransferStatus.VERIFYING:
            out.text(f"Đang kiểm tra {_file_at(info, None)}…")

    def _resumed(self, info: TransferInfo) -> None:
        """Lượt nhận dở được khôi phục khi khởi động: câu (mvp mục 8) và sự kiện JSON `restored`."""
        key = info.key
        self.note_files(key, len(info.files))
        name = self._name_of(key.device_id)
        receive_dir = self._receive_dir()
        out = self._output
        out.text(transfer_resumed_message(info, peer_name=name))
        out.event(
            "restored",
            **_transfer_fields(key),
            device_name=name,
            files=[{"name": n, "size": e.size} for n, e in zip(info.names, info.files, strict=False)],
            total_bytes=info.total_bytes,
            done_bytes=info.done_bytes,
            file_index=info.file_index,
            file_count=len(info.files),
            receive_dir=None if receive_dir is None else str(receive_dir),
        )

    def _progress(self, update: TransferProgress) -> None:
        import teleport.cli as _cli

        info = update.info
        key = info.key
        self.note_files(key, len(info.files))
        if self._printed_done.get(key) == info.done_bytes:
            return
        self._printed_done[key] = info.done_bytes
        out = self._output
        speed = update.bytes_per_second
        eta = update.eta
        out.event(
            "progress",
            **_transfer_fields(key),
            done_bytes=info.done_bytes,
            total_bytes=info.total_bytes,
            percent=_percent_tenths(info.done_bytes, info.total_bytes) / 10,
            bytes_per_second=int(speed) if math.isfinite(speed) and speed > 0 else 0,
            eta_seconds=eta if eta is not None and math.isfinite(eta) else None,
            file_index=info.file_index,
            file_count=len(info.files),
        )
        if out.json:
            return
        peer = (self._name_of(key.device_id) or key.device_id[:8]) if self._prefix else None
        if out.tty:
            out.progress(progress_line(update, peer_name=peer, width=_cli._terminal_width()))
            return
        now = time.monotonic()
        last = self._plain_at.get(key)
        if last is None or now - last >= _cli._PLAIN_PROGRESS_INTERVAL:
            self._plain_at[key] = now
            out.text(progress_line(update, peer_name=peer, width=None))

    def _file_done(self, update: FileDone) -> None:
        key = update.key
        out = self._output
        path = None if update.path is None else str(update.path)
        out.event(
            "file_done", **_transfer_fields(key), file_index=update.file_index, name=update.name, path=path
        )
        if key.direction is Direction.SEND:
            count = self._file_counts.get(key)
            total = "?" if count is None else str(count)
            out.text(f"Đã gửi {_file_label(update.name)} ({update.file_index + 1}/{total}).")
        else:
            out.text(f"Đã lưu: {_printable(path if path is not None else update.name)}")

    def finished(self, finished: TransferFinished, *, lines: list[str] | None = None) -> None:
        """Kết quả của lượt: câu và sự kiện JSON `result`.

        `lines`: câu in thay cho câu của `transfer_result_message` (`[]`: không in); `message`
        trong JSON vẫn là câu của `transfer_result_message`.
        """
        info = finished.info
        key = info.key
        self._file_counts.pop(key, None)
        self._plain_at.pop(key, None)
        self._printed_done.pop(key, None)
        name = self._name_of(key.device_id)
        message = transfer_result_message(finished, peer_name=name, receive_dir=self._receive_dir())
        out = self._output
        out.text(*(message if lines is None else lines))
        # `payload_sent` chỉ có ở chiều gửi (bên nhận luôn 0, không in).
        sent = {"payload_sent": finished.payload_sent} if key.direction is Direction.SEND else {}
        out.event(
            "result",
            **_transfer_fields(key),
            device_name=name,
            result=finished.result.value,
            by_peer=finished.by_peer,
            reason=finished.reason,
            file_index=finished.file_index,
            files_done=info.file_index,
            file_count=len(info.files),
            done_bytes=info.done_bytes,
            total_bytes=info.total_bytes,
            **sent,
            message=" ".join(message),
        )

    def _unreachable(self, device_id: str) -> None:
        message = _unreachable_data_message(self._peer(device_id))
        self._output.text(message)
        self._output.event("data_unreachable", device_id=device_id, message=message)
