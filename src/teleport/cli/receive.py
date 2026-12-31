"""Lệnh nhận file của CLI (`receive`)."""

from __future__ import annotations

import argparse
import asyncio
import functools
import os
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from teleport.app.node import (
    ConnectFailed,
    DeviceConnected,
    DeviceDisconnected,
    NodeEvent,
    ReceiveDirChoice,
    ReceiveDirUnavailable,
)
from teleport.app.transfers import (
    DataUnreachable,
    Direction,
    OfferReceived,
    TransferFinished,
    TransferKey,
    TransferResult,
    TransferResumed,
    TransferStatus,
    TransferStatusChanged,
    TransferUpdate,
)
from teleport.cli.messages import (
    _ANY_HOST,
    _ASK_RECEIVE,
    _STDIN_CLOSED,
    _config,
    _error_text,
    _Output,
    _peer_label,
    _print_event,
    _printable,
    _rejected_no_answer,
    _rejected_stopping,
    receive_dir_error_message,
)
from teleport.cli.pair import _HIDDEN_WARNING
from teleport.cli.runtime import (
    _NO,
    _YES,
    Interrupts,
    Lines,
    _check_node_args,
    _mdns_options,
    _run_transfer_command,
    _Session,
    _start_transfer_node,
    _supervise,
)
from teleport.cli.transfer_ui import _key_of, _transfer_fields, _TransferPrinter, offer_prompt_lines
from teleport.paths import default_receive_dir


class _ReceiveSession(_Session):
    """Lời hỏi nhận file và in sự kiện của `receive`.

    Mỗi lần một lời hỏi; `offer` tới sau xếp hàng FIFO. Luật stdin như `_Prompter`: dòng gõ
    trước lúc hiện lời hỏi bị bỏ (`--json`: trước lúc in sự kiện `offer` của nó); EOF → từ chối
    lời hỏi đang mở và mọi lời hỏi sau. Sự kiện tới trước khi in xong phần đầu được giữ lại.

    Câu khi lượt bị từ chối không do người dùng gõ `k` (mvp mục 8; JSON `result` không đổi):
    - EOF: B13 in một lần, lúc lần đầu có lượt bị từ chối vì EOF; lượt đã hiện lời hỏi thì không
      in thêm “Đã từ chối.”; lượt chưa từng hiện (đang xếp hàng lúc EOF, hay tới sau EOF) thì in
      “Đã từ chối N file từ X vì không đọc được câu trả lời …” cho từng lượt.
    - Ctrl+C (`node.close()` từ chối mọi lượt còn chờ): lượt đang hỏi không in gì (đã có “Đang
      dừng…”); lượt chưa hiện lời hỏi (đang xếp hàng, hay chưa có `offer` vì `core` còn giữ trong
      hàng của thiết bị) in “Đã từ chối N file từ X vì đang dừng nhận.”

    Ctrl+C khi đang nhận: `node.close()` tạm dừng lượt (`TransferFinished(SUSPENDED)`), mỗi lượt
    một câu tạm dừng, sau “Đang dừng…”. Ctrl+C sau khi `Node.start` trả về mà trước khi in xong
    phần đầu thì các sự kiện đang giữ được in ngay sau “Đang dừng…” (`after_stopping`).

    Giới hạn đã biết: Ctrl+C trong lúc `Node.start` (sau bước khôi phục, lúc mở cổng hay mDNS) thì
    `node.close()` không tạm dừng lượt khôi phục, nên không có câu tạm dừng: mọi sự kiện đang giữ và
    tới sau bị bỏ (không có “Tiếp tục nhận…”, `restored` hay `result` của lượt đó). Lượt dở vẫn
    nằm trên đĩa và được khôi phục ở lần chạy sau.

    Lượt khôi phục khi khởi động (`TransferResumed`, phát trong `Node.start()`, nên in sau phần
    đầu): một câu “Tiếp tục nhận…” và sự kiện JSON `restored` thay cho `offer`, không hỏi `[c/k]`
    kể cả khi không có `--yes`. Sau đó lượt được in như lượt đã nhận, trừ dòng “Đang nối lại…”
    của trạng thái `reconnecting` ban đầu (JSON `status` vẫn có); lượt rời `reconnecting` một
    lần thì các lần mất kết nối sau in như thường. `status` chỉ được in cho lượt đã có `offer`
    hay `TransferResumed`: lượt khôi phục đã quá hạn nối lại (không có `TransferResumed`) chỉ
    có `result: expired`.

    Giới hạn: lượt bị tạm dừng trước khi thư mục tạm của nó được tạo (vài ms sau khi nhận) không
    có `transfer.json`, nên lần chạy sau không khôi phục nó mà hỏi lại `[c/k]` khi máy gửi gửi
    lại `offer`.
    """

    def __init__(self, output: _Output) -> None:
        super().__init__()
        self.output = output
        self.printer = _TransferPrinter(
            output, name_of=self._name_of, receive_dir=self._receive_dir, prefix=True
        )
        self._pending: list[Callable[[], None]] | None = []
        self._muted = False  # Ctrl+C trong lúc `Node.start`: bỏ mọi sự kiện (`after_stopping`)
        self.started = False  # `Node.start` đã trả về thành công
        self._queue: deque[tuple[OfferReceived, float]] = deque()  # (offer, lúc in sự kiện offer)
        self._current: OfferReceived | None = None
        self._shown_at = 0.0
        self._stdin_closed = False
        self._told_closed = False
        self._offered: set[TransferKey] = set()  # lượt đã phát `offer`
        self._resumed: set[TransferKey] = set()  # lượt khôi phục đã phát `restored`
        self._quiet_reconnect: set[TransferKey] = set()  # lượt khôi phục chưa rời `reconnecting` ban đầu
        self._shown: set[TransferKey] = set()  # lượt đã hiện lời hỏi (`--json`: đã tới lượt hỏi)
        self._eof_rejected: set[TransferKey] = set()  # đã từ chối vì đầu vào đóng (B13 / M14 thay C6)

    def _name_of(self, device_id: str) -> str | None:
        if self.node is None:
            return None
        try:
            device = self.node.store.get(device_id)
        except RuntimeError:
            return None
        return None if device is None else device.name

    def _receive_dir(self) -> Path | None:
        if self.node is None:
            return None
        try:
            return self.node.transfers.receive_dir
        except RuntimeError:
            return None

    def _later(self, fn: Callable[[], None]) -> None:
        if self._muted:
            return
        if self._pending is not None:
            self._pending.append(fn)
        else:
            fn()

    def ready(self) -> None:
        """Đã in phần đầu: in các sự kiện đã giữ lại."""
        pending, self._pending = self._pending, None
        for fn in pending or ():
            fn()

    def after_stopping(self) -> None:
        if self.started:
            # Ctrl+C sau `Node.start` mà trước khi in xong phần đầu: in các sự kiện đã giữ lại ngay
            # sau “Đang dừng…”, để câu tạm dừng (và JSON `result`) của các lượt đóng trong
            # `node.close()` không bị mất.
            self.ready()
            return
        # Ctrl+C trong lúc `Node.start` (sau khi khôi phục, lúc mở cổng hay mDNS): `close()` không
        # tạm dừng lượt khôi phục (không có `SUSPENDED`), nên bỏ mọi sự kiện đang giữ và tới sau,
        # để không in câu “Tiếp tục nhận…” / `restored` mà không có kết quả. Đĩa giữ nguyên.
        self._pending = None
        self._muted = True

    def on_event(self, event: NodeEvent) -> None:
        if isinstance(event, DeviceConnected | DeviceDisconnected | ConnectFailed):
            self._later(functools.partial(_print_event, self.output, event))

    def on_transfer_event(self, update: TransferUpdate) -> None:
        self._later(functools.partial(self._handle, update))

    def _handle(self, update: TransferUpdate) -> None:
        if isinstance(update, DataUnreachable):
            self.printer.handle(update)
            return
        key = _key_of(update)
        if key is None or key.direction is not Direction.RECEIVE:
            return
        if isinstance(update, OfferReceived):
            self._offered.add(key)
            self._offer(update)
        elif isinstance(update, TransferResumed):
            if key in self._resumed or key in self._offered:
                return  # phòng thủ: mỗi lượt chỉ một sự kiện đầu
            self._resumed.add(key)
            self._quiet_reconnect.add(key)
            self.printer.handle(update)
        elif isinstance(update, TransferFinished):
            self._offered.discard(key)
            self._resumed.discard(key)
            self._quiet_reconnect.discard(key)
            self._finished(update)
        elif isinstance(update, TransferStatusChanged):
            if key not in self._offered and key not in self._resumed:
                # Kiểm chỗ trống / xếp hàng trước khi hỏi (`offer` là sự kiện đầu của lượt), hay lượt
                # khôi phục đã quá hạn nối lại (chỉ báo kết quả).
                return
            reconnecting = update.info.status is TransferStatus.RECONNECTING
            quiet = reconnecting and key in self._quiet_reconnect
            if not reconnecting:
                self._quiet_reconnect.discard(key)  # đã rời `reconnecting` ban đầu
            self.printer.status(update.info, quiet_reconnecting=quiet)
        else:
            self.printer.handle(update)

    def _offer(self, offer: OfferReceived) -> None:
        self.printer.note_files(offer.key, len(offer.files))
        receive_dir = self._receive_dir()
        self.output.event(
            "offer",
            **_transfer_fields(offer.key),
            device_name=offer.device_name,
            files=[{"name": n, "size": e.size} for n, e in zip(offer.names, offer.files, strict=False)],
            total_bytes=offer.total_bytes,
            auto_accepted=offer.auto_accepted,
            receive_dir=None if receive_dir is None else str(receive_dir),
        )
        if offer.auto_accepted:
            self.output.text(*offer_prompt_lines(offer, peer_name=offer.device_name, receive_dir=receive_dir))
            return
        self._queue.append((offer, time.perf_counter()))  # cùng đồng hồ với mốc của StdinReader
        if self._stdin_closed:
            self._reject_all()
        else:
            self._next()

    def on_stop(self) -> None:
        super().on_stop()
        self.output.close_question()  # lời hỏi đang mở sẽ được `close()` từ chối

    def _next(self) -> None:
        """Mở lời hỏi kế tiếp nếu đang không hỏi gì và chưa dừng."""
        if self.stopping or self._current is not None or not self._queue:
            return
        offer, emitted_at = self._queue.popleft()
        self._current = offer
        self._shown.add(offer.key)
        if self.output.json:
            self._shown_at = emitted_at
            return
        self._shown_at = time.perf_counter()
        lines = offer_prompt_lines(offer, peer_name=offer.device_name, receive_dir=self._receive_dir())
        self.output.text(*lines)
        self.output.ask(_ASK_RECEIVE)

    def _decide(self, offer: OfferReceived, accept: bool) -> None:
        if self.node is not None:
            self.node.transfers.decide(offer.key, accept)

    def feed(self, read_at: float, line: str | None) -> None:
        """Một dòng từ stdin (`None` = EOF)."""
        if line is None:
            self._stdin_closed = True
            self._reject_all()
            return
        offer = self._current
        if offer is None or read_at < self._shown_at:
            return  # không có lời hỏi, hoặc dòng gõ trước lúc hiện lời hỏi
        self.output.answered()
        answer = line.strip().casefold()
        if answer.isascii() and (answer in _YES or answer in _NO):
            self._current = None
            self._decide(offer, answer in _YES)
            self._next()
        elif not self.output.json:
            self.output.text("Hãy gõ c (nhận) hoặc k (từ chối).")
            self.output.ask(_ASK_RECEIVE)

    def _reject_all(self) -> None:
        """stdin đã đóng: từ chối lời hỏi đang mở và mọi lời hỏi đang chờ."""
        offers = [] if self._current is None else [self._current]
        offers += [offer for offer, _ in self._queue]
        self._current = None
        self._queue.clear()
        self.output.close_question()
        if not offers:
            return
        if not self._told_closed:
            self._told_closed = True
            self.output.text(_STDIN_CLOSED)
        for offer in offers:
            self._eof_rejected.add(offer.key)
            self._decide(offer, False)

    def _finished(self, finished: TransferFinished) -> None:
        key = finished.info.key
        reopen = False
        if self._current is not None and self._current.key == key:
            self._current = None  # lời hỏi tự đóng (máy gửi hủy…)
            self.output.close_question()
            reopen = True
        elif any(offer.key == key for offer, _ in self._queue):
            self._queue = deque((offer, at) for offer, at in self._queue if offer.key != key)
        shown = key in self._shown
        self._shown.discard(key)
        eof = key in self._eof_rejected
        self._eof_rejected.discard(key)
        lines: list[str] | None = None  # None: câu thường (“Đã từ chối.”…)
        if (
            finished.result is TransferResult.REJECTED_USER
            and not finished.by_peer
            and (eof or self.stopping)
        ):
            # Từ chối vì đầu vào đóng hay Ctrl+C (docstring lớp); JSON vẫn có `result` như cũ.
            if shown:
                lines = []
            else:
                n = len(finished.info.files)
                s = _peer_label(self._name_of(key.device_id), key.device_id)
                lines = [_rejected_no_answer(n, s) if eof else _rejected_stopping(n, s)]
        self.printer.finished(finished, lines=lines)
        if reopen:
            self._next()


async def run_receive(
    args: argparse.Namespace, lines: Lines, out: TextIO, err: TextIO, *, interrupts: Interrupts | None = None
) -> int:
    """`teleport receive`: nhận file tới khi Ctrl+C (mã 0); lỗi khởi động → 1, tham số sai → 2.

    Câu trả lời `[c/k]` đọc từ `lines` (không dùng khi `--yes`). `interrupts`: Ctrl+C (test gọi
    `press()`). Kết quả các lượt kết thúc trong lúc đóng node vẫn được in.
    """
    interrupts = interrupts if interrupts is not None else Interrupts()
    output = _Output(out, err, bool(getattr(args, "json", False)))
    session = _ReceiveSession(output)
    code = await _supervise(_receive_main(args, lines, output, session), session, output, interrupts)
    if code is not None:
        return code
    output.text("Đã dừng.")
    output.event("stopped")
    return 0


async def _receive_main(
    args: argparse.Namespace, lines: Lines, output: _Output, session: _ReceiveSession
) -> int:
    """Phần việc của `receive` (task con, bị hủy khi Ctrl+C); chỉ trả về khi lỗi khởi động."""
    import teleport.cli as _cli

    if not _check_node_args(args, output):
        return 2
    auto_accept = bool(getattr(args, "yes", False))
    raw_dir = getattr(args, "dir", None)
    # Không có `--dir`: thư mục nhận đã lưu (giao diện), chưa có thì mặc định (QN1).
    receive_dir: Path | ReceiveDirChoice = (
        Path(os.path.abspath(os.path.expanduser(raw_dir))) if raw_dir else ReceiveDirChoice.SAVED
    )
    mdns = _mdns_options(args, advertise=True)
    stealth = True if getattr(args, "stealth", False) else None
    delta_sync = False if getattr(args, "no_delta", False) else None
    swarm_enabled = not bool(getattr(args, "no_swarm", False))
    node = _cli.Node(
        _config(args),
        name=getattr(args, "name", None),
        port=getattr(args, "port", None),
        host=getattr(args, "host", _ANY_HOST),
        accept_pairing=False,
        mdns=mdns,
        auto_connect=True,
        stealth=stealth,
        delta_sync=delta_sync,
        swarm_enabled=swarm_enabled,
        on_event=session.on_event,
        receive_dir=receive_dir,
        auto_accept=auto_accept,
        on_transfer_event=session.on_transfer_event,
    )
    session.node = node
    code = await _start_transfer_node(node, output)
    if code is not None:
        return code
    if bool(getattr(args, "quick", False)):
        ttl = float(getattr(args, "quick_ttl", 300))
        one_shot = not bool(getattr(args, "quick_keep_open", False))
        st = node.quick_receive.enable(ttl=ttl, one_shot=one_shot)
        mode_note = "tự tắt sau 1 lượt" if st.one_shot else "giữ mở nhiều lượt"
        output.text(
            f"Đã bật chế độ nhận tạm thời ({int(st.remaining_s)} giây, {mode_note}). "
            "Mọi lượt gửi tới đều yêu cầu xác nhận và không lưu vào danh sách tin cậy."
        )
        output.event(
            "quick_receive_enabled",
            remaining_s=int(st.remaining_s),
            one_shot=st.one_shot,
        )
    error = node.receive_dir_error
    root = node.transfers.receive_dir
    if error is not None or root is None:
        # Thư mục đã lưu không mở được: node vẫn chạy được, nhưng `receive` chỉ có việc nhận.
        if error is None:  # không xảy ra: có thư mục nhận hoặc có lỗi
            error = ReceiveDirUnavailable(default_receive_dir())
        message = receive_dir_error_message(error)
        output.error("receive_dir_error", message[0], extra=message[1:], path=str(error.path))
        return 1
    session.started = True  # cùng bước với lúc `start` trả về (không `await` xen giữa)
    addresses = await node.local_addresses()
    port = node.port
    discovery_error = node.discovery_error
    output.event(
        "receiving",
        name=node.name,
        device_id=node.identity.device_id,
        port=port,
        addresses=list(addresses),
        receive_dir=str(root),
        auto_accept=auto_accept,
        discovery=node.discovery_active,
        discovery_error=None if discovery_error is None else _error_text(discovery_error),
        visible=node.visible,
    )
    text = [
        "Teleport đang chờ nhận file.",
        f"  Tên:      {node.name}",
        f"  Mã máy:   {node.identity.device_id[:8]}",
        f"  Lưu vào:  {_printable(str(root))}",
    ]
    if auto_accept:
        text.append("Cảnh báo: đang tự nhận mọi file từ mọi thiết bị đã ghép đôi, không hỏi trước (`--yes`).")
    if not node.visible:
        text.append(_HIDDEN_WARNING)
    if mdns is not None and discovery_error is not None:
        text.append(
            f"Cảnh báo: chưa quảng bá được qua mDNS ({_error_text(discovery_error)}); máy khác vẫn gửi được "
            "bằng `teleport send … --address <IP của máy này>`."
        )
    if not node.store.devices():
        text.append(
            "Máy này chưa ghép đôi với thiết bị nào nên chưa nhận được file. Hãy ghép đôi trước: "
            "`teleport listen` trên một máy, `teleport pair` trên máy kia."
        )
    text.append("Nhấn Ctrl+C để dừng.")
    output.text(*text)
    session.ready()
    if auto_accept:
        await asyncio.Event().wait()  # chạy tới khi bị dừng; không đọc stdin
    while True:
        read_at, line = await lines.get()
        session.feed(read_at, line)


def cmd_receive(args: argparse.Namespace) -> int:
    # --yes không đọc stdin: chạy nền trên POSIX mà đọc stdin thì bị SIGTTIN dừng tiến trình.
    return _run_transfer_command(args, run_receive, stdin=not args.yes)
