"""Lệnh gửi file của CLI (`send`)."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import glob
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from teleport.app import transfers as app_transfers
from teleport.app.devices import AmbiguousDevice, DeviceNotFound, parse_manual_address
from teleport.app.node import (
    ChatTextReceived,
    ChatTextStatusChanged,
    ConfigDirError,
    ConnectFailed,
    DeviceConnected,
    Node,
    NodeEvent,
    find_trusted,
)
from teleport.app.transfers import (
    DataUnreachable,
    Direction,
    SourceError,
    TransferFinished,
    TransferProgress,
    TransferResult,
    TransferStatusChanged,
    TransferUpdate,
)
from teleport.cli.messages import (
    _ANY_HOST,
    _CANCELLED,
    _GLOB_CHARS,
    _config,
    _config_dir_error,
    _duplicate_error,
    _error_text,
    _name_label,
    _no_discovery_message,
    _Output,
    _peer_label,
    _printable,
    _reconnect_unreachable_message,
    _source_error,
    _trusted_lookup_error,
    connect_failed_message,
    parse_rate,
)
from teleport.cli.pair import _HIDDEN_WARNING
from teleport.cli.runtime import (
    Interrupts,
    Lines,
    _check_node_args,
    _mdns_options,
    _run_transfer_command,
    _Session,
    _start_transfer_node,
    _supervise,
)
from teleport.cli.transfer_ui import _key_of, _transfer_fields, _TransferPrinter
from teleport.core.display import format_size
from teleport.core.links import ConnectResult, is_saveable
from teleport.core.messages import MAX_OFFER_FILES
from teleport.trust.store import TrustedDevice, TrustStoreError


class _SendSession(_Session):
    """Trạng thái của `send`: ghi kết quả ngay trong callback, để Ctrl+C tới sau vẫn trả đúng mã."""

    def __init__(self, output: _Output, *, prefix: bool = False) -> None:
        super().__init__()
        self.output = output
        self.device_ids: set[str] = set()
        self.peer_names: dict[str, str] = {}
        self.connected_ids: set[str] = set()
        self.failures: dict[str, ConnectFailed] = {}
        self.sending_ids: set[str] = set()
        self.offered_ids: set[str] = set()
        self.results: dict[str, TransferFinished] = {}
        self.wake_events: dict[str, asyncio.Event] = {}
        self.done_events: dict[str, asyncio.Event] = {}
        self.done = asyncio.Event()
        self.printer = _TransferPrinter(
            output,
            name_of=lambda dev_id: self.peer_names.get(dev_id),
            receive_dir=lambda: None,
            prefix=prefix,
        )

    @property
    def result(self) -> TransferFinished | None:
        """Kết quả tổng thể: nếu có bất kỳ thất bại nào thì trả về nó; nếu đều DONE thì trả về 1 cái."""
        if not self.results:
            return None
        for res in self.results.values():
            if res.result is not TransferResult.DONE:
                return res
        return next(iter(self.results.values()))

    @property
    def device_id(self) -> str:
        return next(iter(self.device_ids)) if self.device_ids else ""

    @device_id.setter
    def device_id(self, val: str) -> None:
        if val:
            self.device_ids.add(val)
            self.wake_events.setdefault(val, asyncio.Event())
            self.done_events.setdefault(val, asyncio.Event())

    @property
    def peer_name(self) -> str | None:
        return self.peer_names.get(self.device_id)

    @peer_name.setter
    def peer_name(self, val: str | None) -> None:
        if val and self.device_id:
            self.peer_names[self.device_id] = val

    @property
    def connected(self) -> bool:
        return self.device_id in self.connected_ids

    @property
    def failure(self) -> ConnectFailed | None:
        return self.failures.get(self.device_id)

    @property
    def sending(self) -> bool:
        return self.device_id in self.sending_ids

    @property
    def wake(self) -> asyncio.Event:
        return self.wake_events.setdefault(self.device_id, asyncio.Event())

    def register_device(self, device_id: str, name: str) -> None:
        self.device_ids.add(device_id)
        self.peer_names[device_id] = name
        self.wake_events.setdefault(device_id, asyncio.Event())
        self.done_events.setdefault(device_id, asyncio.Event())

    def on_event(self, event: NodeEvent) -> None:
        if isinstance(event, ChatTextReceived | ChatTextStatusChanged):
            return
        view = event.device
        dev_id = view.device_id
        if dev_id not in self.device_ids:
            return
        wake = self.wake_events.get(dev_id)
        if isinstance(event, DeviceConnected):
            self.connected_ids.add(dev_id)
            if wake:
                wake.set()
        elif isinstance(event, ConnectFailed):
            peer_name = self.peer_names.get(dev_id, dev_id[:8])
            if dev_id in self.sending_ids and event.result is ConnectResult.UNREACHABLE:
                self.output.text(_reconnect_unreachable_message(_peer_label(peer_name, dev_id)))
            elif dev_id in self.sending_ids:
                self.output.text(
                    *connect_failed_message(
                        view,
                        event.result,
                        address=event.address,
                        port=event.port,
                        actual_device_id=event.actual_device_id,
                        actual_name=event.actual_name,
                    )
                )
            elif dev_id not in self.failures:
                self.failures[dev_id] = event
                if wake:
                    wake.set()

    def on_transfer_event(self, update: TransferUpdate) -> None:
        if isinstance(update, DataUnreachable):
            if update.device_id in self.device_ids:
                self.printer.handle(update)
            return
        key = _key_of(update)
        if key is None or key.direction is not Direction.SEND or key.device_id not in self.device_ids:
            return
        dev_id = key.device_id
        peer_name = self.peer_names.get(dev_id, dev_id[:8])
        if dev_id not in self.offered_ids and isinstance(
            update, TransferStatusChanged | TransferProgress | TransferFinished
        ):
            self.offered_ids.add(dev_id)
            info = update.info
            self.output.event(
                "offer",
                **_transfer_fields(key),
                device_name=peer_name,
                files=[{"name": n, "size": e.size} for n, e in zip(info.names, info.files, strict=False)],
                total_bytes=info.total_bytes,
            )
        self.printer.handle(update)
        if isinstance(update, TransferFinished) and dev_id not in self.results:
            self.results[dev_id] = update
            done = self.done_events.get(dev_id)
            if done:
                done.set()
            if len(self.results) >= len(self.device_ids):
                self.done.set()


def _expand_sources(paths: Sequence[str]) -> tuple[list[str], str | None]:
    """Windows: đường dẫn không tồn tại mà có `*?[` thì mở rộng bằng `glob` (sắp xếp), vì cmd.exe và
    PowerShell không tự mở rộng. Trả `(đường dẫn, mẫu không khớp file nào hoặc None)`."""
    if sys.platform != "win32":
        return list(paths), None
    result: list[str] = []
    for path in paths:
        if _GLOB_CHARS.isdisjoint(path) or os.path.lexists(path):
            result.append(path)
            continue
        matches = sorted(glob.glob(path))
        if not matches:
            return result, path
        result.extend(matches)
    return result, None


async def run_send(
    args: argparse.Namespace, lines: Lines, out: TextIO, err: TextIO, *, interrupts: Interrupts | None = None
) -> int:
    """`teleport send <file...> --to <thiết bị>`: 0 khi gửi xong, 1 lỗi lúc chạy hay bị hủy, 2 cú pháp sai.

    `lines` không dùng (lệnh này không đọc stdin). `interrupts`: Ctrl+C (test gọi `press()`).
    Kết quả của lượt được ghi ngay trong callback, nên Ctrl+C tới sau khi xong vẫn trả 0.
    """
    interrupts = interrupts if interrupts is not None else Interrupts()
    output = _Output(out, err, bool(getattr(args, "json", False)))
    session = _SendSession(output)
    code = await _supervise(_send_main(args, output, session), session, output, interrupts)
    if session.result is not None:
        return 0 if session.result.result is TransferResult.DONE else 1
    if code is None:  # dừng trước khi có kết quả (kể cả thoát cứng trước khi kịp hủy lượt)
        output.text(_CANCELLED)
        output.event("error", error="cancelled", message=_CANCELLED)
        return 1
    return code


def _ipc_send_failure_message(peer_label: str, result: TransferResult) -> str:
    """Thông điệp tiếng Việt thân thiện khi lượt gửi qua IPC kết thúc không thành công."""
    if result is TransferResult.CANCELLED_USER:
        return f"Đã hủy lượt gửi tới {peer_label}. Các file đã gửi xong vẫn nằm trên máy đó."
    if result is TransferResult.REJECTED_NO_SPACE:
        return f"{peer_label} không đủ chỗ trống để nhận file."
    if result is TransferResult.REJECTED_FILE_TOO_LARGE:
        return f"{peer_label} không chứa được file quá lớn trên ổ lưu hiện tại."
    if result is TransferResult.REJECTED_NOT_RECEIVING:
        return f"{peer_label} chưa bật nhận file."
    if result in (
        TransferResult.REJECTED_USER,
        TransferResult.REJECTED_BUSY,
        TransferResult.REJECTED_OTHER,
    ):
        return f"{peer_label} đã từ chối nhận file."
    if result is TransferResult.SOURCE_CHANGED:
        return f"File nguồn đã thay đổi trong lúc gửi tới {peer_label}. Hãy gửi lại."
    if result is TransferResult.EXPIRED:
        return f"Mất kết nối với {peer_label} quá lâu nên lượt gửi đã dừng. Hãy gửi lại."
    if result is TransferResult.SOURCE_READ_FAILED:
        return f"Không đọc được file nguồn khi gửi tới {peer_label}."
    if result is TransferResult.PEER_ERROR:
        return f"{peer_label} gặp lỗi khi nhận nên đã dừng lượt gửi."
    return f"Lượt gửi tới {peer_label} không hoàn tất."


async def _run_send_ipc(
    ipc_client: Any,
    output: _Output,
    session: _SendSession,
    args: argparse.Namespace,
    paths: Sequence[str | Path],
    devices: list[TrustedDevice],
    files: list[Any],
    total: int,
    rate: int | None,
    endpoint: tuple[str, int] | None = None,
) -> int:
    """Truyền file thông qua daemon IPC đang chạy nền."""
    try:
        for dev in devices:
            session.register_device(dev.device_id, dev.name)
        session.printer._prefix = len(devices) > 1

        if rate is not None:
            output.text(f"Giới hạn tốc độ gửi: {format_size(rate, trim=True)}/s.")

        for dev in devices:
            d_name = _name_label(dev.name)
            output.text(
                f"Đang gửi {len(files)} file ({format_size(total)}) tới “{d_name}” qua tiến trình nền…"
            )
            output.event("connecting", device_id=dev.device_id, name=dev.name)

        def on_ipc_event(ev: dict[str, Any]) -> None:
            ev_name = ev.get("event")
            dev_id = ev.get("device_id", "")
            d_name = session.peer_names.get(dev_id, dev_id[:8])

            if ev_name == "started":
                output.event("started", device_id=dev_id)
            elif ev_name == "progress":
                bytes_sent = ev.get("bytes_sent", 0)
                tot = ev.get("total_bytes", total)
                spd = ev.get("speed", 0.0)
                if output.json:
                    output.event(
                        "progress",
                        device_id=dev_id,
                        bytes_sent=bytes_sent,
                        total_bytes=tot,
                        speed=spd,
                    )
                else:
                    pct = int(bytes_sent * 100 / tot) if tot > 0 else 0
                    prefix = f"[{_name_label(d_name)}] " if len(devices) > 1 else ""
                    msg = (
                        f"\r{prefix}Đang gửi: {pct}% "
                        f"({format_size(bytes_sent)} / {format_size(tot)}) - {format_size(int(spd))}/s"
                    )
                    print(msg, end="", flush=True)
            elif ev_name == "finished":
                is_done = ev.get("success", False)
                if not output.json:
                    print()  # Xuống dòng sau progress bar
                if is_done:
                    output.text(
                        f"Đã gửi xong {len(files)} file ({format_size(total)}) tới “{_name_label(d_name)}”."
                    )
                    output.event("finished", device_id=dev_id, result="done", total_bytes=total)
                    session.results[dev_id] = TransferFinished(
                        info=None,  # type: ignore
                        result=TransferResult.DONE,
                        by_peer=False,
                        reason=None,
                        file_index=None,
                        reject=None,
                    )
                else:
                    raw_result = str(ev.get("result") or "")
                    raw_reason = str(ev.get("reason") or "")
                    try:
                        tr_res = TransferResult(raw_result)
                    except ValueError:
                        tr_res = (
                            TransferResult.CANCELLED_USER
                            if raw_reason == "user"
                            else TransferResult.PEER_ERROR
                        )
                    peer_lbl = f"“{_name_label(d_name)}”"
                    friendly = _ipc_send_failure_message(peer_lbl, tr_res)
                    output.error("transfer_failed", friendly)
                    session.results[dev_id] = TransferFinished(
                        info=None,  # type: ignore
                        result=tr_res,
                        by_peer=False,
                        reason=raw_reason or tr_res.value,
                        file_index=None,
                        reject=None,
                    )
            elif ev_name in ("failed_to_start", "error"):
                err_text = ev.get("error", ev.get("message", "unknown_error"))
                output.error("send_error", f"Lỗi gửi file qua tiến trình nền: {err_text}")

        use_swarm = not bool(getattr(args, "no_swarm", False))
        use_delta = False if getattr(args, "no_delta", False) else None
        success = await ipc_client.send(
            paths=paths,
            targets=[dev.device_id for dev in devices],
            rate_limit=rate,
            on_event=on_ipc_event,
            use_swarm=use_swarm,
            use_delta=use_delta,
            address=endpoint,
        )
        all_ok = (
            success
            and len(session.results) == len(devices)
            and all(r.result is TransferResult.DONE for r in session.results.values())
        )
        return 0 if all_ok else 1
    finally:
        await ipc_client.close()


async def _send_main(args: argparse.Namespace, output: _Output, session: _SendSession) -> int:
    """Phần việc của `send` (task con, bị hủy khi Ctrl+C); node được `_supervise` đóng."""
    import teleport.cli as _cli

    rate: int | None = None
    if args.limit_rate is not None:
        try:
            rate = parse_rate(args.limit_rate)
        except ValueError:
            output.error(
                "invalid_rate",
                f"Tốc độ không hợp lệ: “{_printable(args.limit_rate)}”. "
                "Hãy nhập ví dụ 20M (20 MB/s) hoặc 512K; tối thiểu 64K.",
            )
            return 2
    endpoint: tuple[str, int] | None = None
    if args.address is not None:
        try:
            endpoint = parse_manual_address(args.address)
        except ValueError:
            output.error(
                "invalid_address",
                f"{_printable(args.address.strip())} không phải địa chỉ IPv4 hợp lệ. "
                "Hãy nhập ví dụ 192.168.1.5 hoặc 192.168.1.5:47474.",
            )
            return 2
    if not _check_node_args(args, output):
        return 2
    paths, unmatched = _expand_sources(args.files)
    if unmatched is not None:
        output.error("source_not_found", f"Không tìm thấy file {_printable(os.path.abspath(unmatched))}.")
        return 1
    if len(paths) > MAX_OFFER_FILES:
        output.error("too_many_files", f"Mỗi lần gửi được tối đa {MAX_OFFER_FILES} file.")
        return 2
    # Phân tích danh sách thiết bị nhận từ `--to`
    queries: list[str] = []
    for item in args.to:
        for q in item.split(","):
            q = q.strip()
            if q:
                queries.append(q)
    if not queries:
        output.error("missing_target", "Cần chỉ định ít nhất một thiết bị nhận qua `--to`.")
        return 2
    if endpoint is not None and len(queries) > 1:
        output.error(
            "invalid_address_multiple",
            "Chỉ được dùng `--address` khi gửi tới duy nhất 1 thiết bị.",
        )
        return 2

    # Kiểm tra các thiết bị trước khi lấy node.lock hay đụng mạng.
    devices: list[TrustedDevice] = []
    seen_ids: set[str] = set()
    for q in queries:
        try:
            dev = find_trusted(_config(args), q)
        except ConfigDirError as e:
            _config_dir_error(output, e.path, e.error)
            return 1
        except TrustStoreError as e:
            output.error("trust_store_error", str(e))
            return 1
        except (DeviceNotFound, AmbiguousDevice) as e:
            _trusted_lookup_error(output, q, e)
            return 1
        if dev.device_id not in seen_ids:
            devices.append(dev)
            seen_ids.add(dev.device_id)

    try:
        files = await app_transfers.preview_sources(paths, allow_dirs=True)
    except SourceError as e:
        return _source_error(output, e)
    except ValueError:
        return _duplicate_error(output)
    total = sum(f.entry.size for f in files)

    # Thử kết nối IPC daemon nếu đang có tiến trình chạy nền
    ipc_client = await _cli.try_connect_ipc(_config(args))
    if ipc_client is not None:
        return await _run_send_ipc(
            ipc_client, output, session, args, paths, devices, files, total, rate, endpoint=endpoint
        )

    for dev in devices:
        session.register_device(dev.device_id, dev.name)
    session.printer._prefix = len(devices) > 1

    mdns = _mdns_options(args, advertise=False)
    # Địa chỉ đã kết nối lần trước (`last_address`): node tự thử nó, kể cả khi không có mDNS.
    for dev in devices:
        d_name = _name_label(dev.name)
        if mdns is None and endpoint is None and not _has_saved_address(dev):
            output.error("discovery_error", _no_discovery_message(d_name, "đang tắt"))
            return 1

    port = getattr(args, "port", None)
    stealth = True if getattr(args, "stealth", False) else None
    delta_sync = False if getattr(args, "no_delta", False) else None
    swarm_enabled = not bool(getattr(args, "no_swarm", False))
    node = _cli.Node(
        _config(args),
        name=getattr(args, "name", None),
        port=0 if port is None else port,  # cổng tạm, không lưu settings.json
        host=getattr(args, "host", _ANY_HOST),
        accept_pairing=False,
        mdns=mdns,
        auto_connect=True,
        auto_connect_to={dev.device_id for dev in devices},
        stealth=stealth,
        delta_sync=delta_sync,
        swarm_enabled=swarm_enabled,
        on_event=session.on_event,
        rate_limit=rate,
        on_transfer_event=session.on_transfer_event,
    )
    session.node = node
    code = await _start_transfer_node(node, output)
    if code is not None:
        return code

    # trusted.json có thể đã đổi giữa lúc tìm và lúc lấy khóa.
    for dev in devices:
        curr = node.store.get(dev.device_id)
        if curr is None:
            _trusted_lookup_error(output, dev.device_id, DeviceNotFound(dev.device_id, node.store.devices()))
            return 1
        session.register_device(curr.device_id, curr.name)

    if not node.visible:
        output.text(_HIDDEN_WARNING)

    for dev in devices:
        curr = node.store.get(dev.device_id)
        assert curr is not None
        d_name = _name_label(curr.name)
        if endpoint is not None:
            node.connect_hint(curr.device_id, [endpoint[0]], endpoint[1])
            output.text(f"Đang kết nối tới “{d_name}” tại {endpoint[0]}:{endpoint[1]}…")
        elif not node.discovery_active and _has_saved_address(curr):
            output.text(f"Đang kết nối tới “{d_name}” ở địa chỉ đã kết nối lần trước…")
        elif not node.discovery_active:
            reason = node.discovery_error
            err_msg = _no_discovery_message(d_name, "?" if reason is None else _error_text(reason))
            output.error("discovery_error", err_msg)
            return 1
        else:
            output.text(f"Đang tìm “{d_name}” trong mạng…")

    rate = node.transfers.rate_limit  # không có `--limit-rate`: giới hạn đã lưu trong cài đặt
    if rate is not None:
        output.text(f"Giới hạn tốc độ gửi: {format_size(rate, trim=True)}/s.")

    for dev in devices:
        curr = node.store.get(dev.device_id)
        assert curr is not None
        output.event(
            "connecting",
            device_id=curr.device_id,
            name=curr.name,
            address=None if endpoint is None else f"{endpoint[0]}:{endpoint[1]}",
            file_count=len(files),
            total_bytes=total,
            rate_limit=rate,
        )

    # Chờ tất cả máy kết nối
    wait_coros = [
        _wait_connected(node, output, session, _name_label(d.name), d.device_id, endpoint) for d in devices
    ]
    wait_results = await asyncio.gather(*wait_coros)
    for res in wait_results:
        if res is not None:
            return res

    if len(devices) >= 2:
        for dev in devices:
            d_name = _name_label(dev.name)
            output.text(f"Đã kết nối với “{d_name}”. Gửi {len(files)} file ({format_size(total)}).")
            session.sending_ids.add(dev.device_id)
        try:
            await node.transfers.send_group(
                [dev.device_id for dev in devices],
                paths,
                allow_dirs=True,
                use_swarm=swarm_enabled,
            )
        except SourceError as e:
            return _source_error(output, e)
        except ValueError:
            return _duplicate_error(output)
        except (RuntimeError, KeyError):
            return 1
        for dev in devices:
            dev_done = session.done_events.get(dev.device_id)
            if dev_done:
                await dev_done.wait()
        for dev in devices:
            fin_res = session.results.get(dev.device_id)
            if not (fin_res and fin_res.result is TransferResult.DONE):
                return 1
        return 0

    async def _send_to(dev: TrustedDevice) -> int:
        d_name = _name_label(dev.name)
        output.text(f"Đã kết nối với “{d_name}”. Gửi {len(files)} file ({format_size(total)}).")
        session.sending_ids.add(dev.device_id)
        try:
            await node.transfers.send(dev.device_id, paths, allow_dirs=True)
        except SourceError as e:
            return _source_error(output, e)
        except ValueError:
            return _duplicate_error(output)
        except (RuntimeError, KeyError):
            return 1
        dev_done = session.done_events.get(dev.device_id)
        if dev_done:
            await dev_done.wait()
        res = session.results.get(dev.device_id)
        return 0 if (res and res.result is TransferResult.DONE) else 1

    send_tasks = [_send_to(d) for d in devices]
    send_codes = await asyncio.gather(*send_tasks)
    for c in send_codes:
        if c != 0:
            return c
    return 0


def _has_saved_address(device: TrustedDevice) -> bool:
    """Thiết bị có địa chỉ đã lưu mà node tự thử được (không phải địa chỉ Internet công khai)."""
    return device.last_address is not None and is_saveable(device.last_address[0])


async def _wait_connected(
    node: Node,
    output: _Output,
    session: _SendSession,
    name: str,
    device_id: str,
    endpoint: tuple[str, int] | None,
) -> int | None:
    """Chờ kết nối điều khiển tới máy nhận. `ConnectFailed` đầu tiên → mã 1; qua mDNS: quá
    `_SEND_CONNECT_TIMEOUT` → mã 1. `--address` không có hạn: lần thử do `connect_hint` thất bại
    được `core.links` báo ngay. Kết nối được → None."""
    import teleport.cli as _cli

    loop = asyncio.get_running_loop()
    deadline = None if endpoint is not None else loop.time() + _cli._SEND_CONNECT_TIMEOUT
    wake = session.wake_events.setdefault(device_id, asyncio.Event())
    while True:
        if device_id in session.connected_ids or device_id in node.connected_devices():
            return None
        failure = session.failures.get(device_id)
        if failure is not None:
            if failure.result is ConnectResult.UNREACHABLE and endpoint is not None:
                lines = [
                    f"Không kết nối được tới {endpoint[0]}:{endpoint[1]}. Hãy kiểm tra Teleport đang chạy "
                    "trên máy đó, hai máy dùng chung một mạng, và tường lửa cho phép Teleport."
                ]
            else:
                lines = connect_failed_message(
                    failure.device,
                    failure.result,
                    address=failure.address,
                    port=failure.port,
                    actual_device_id=failure.actual_device_id,
                    actual_name=failure.actual_name,
                )
            fields: dict[str, Any] = {
                "result": failure.result.value,
                "device_id": device_id,
            }
            if failure.address is not None:
                fields["address"] = failure.address
            if failure.actual_device_id is not None:
                fields["actual_device_id"] = failure.actual_device_id
            if failure.actual_name is not None:
                fields["actual_name"] = failure.actual_name
            output.error("connect_failed", lines[0], extra=lines[1:], **fields)
            return 1
        timeout = None if deadline is None else deadline - loop.time()
        if timeout is not None and timeout <= 0:
            view = next((v for v in node.devices() if v.device_id == device_id), None)
            if view is not None and view.online:
                lines = connect_failed_message(view, ConnectResult.UNREACHABLE)
                output.error(
                    "connect_failed",
                    lines[0],
                    extra=lines[1:],
                    result=ConnectResult.UNREACHABLE.value,
                    device_id=device_id,
                )
            else:
                output.error(
                    "not_seen",
                    f"Không thấy {name} trong mạng. Hãy kiểm tra máy đó đang chạy `teleport receive` và hai "
                    "máy dùng chung một mạng; nếu mạng chặn mDNS, hãy thêm `--address <ip[:cổng]>`.",
                    device_id=device_id,
                )
            return 1
        wake.clear()
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(timeout):
                await wake.wait()


def cmd_send(args: argparse.Namespace) -> int:
    return _run_transfer_command(args, run_send, stdin=False)
