"""Giao diện dòng lệnh: `teleport <lệnh>`.

Mỗi lệnh là một hàm `cmd_<tên>(args) -> int` (mã thoát).

Mã thoát: 0 thành công; 1 lỗi lúc chạy (khóa bận, danh tính/kho hỏng, không mở được
cổng, không bật được mDNS, ghép đôi không thành, không tìm thấy thiết bị); 2 cú pháp
lệnh sai (argparse, đích trông như địa chỉ mà sai dạng, `--name` không hợp lệ).

Mã thoát của truyền file:

- `send`: 0 khi lượt gửi xong (`DONE`), kể cả khi Ctrl+C tới sau đó; 1 khi lượt kết thúc khác
  `DONE`, file không gửi được (trừ thư mục), `--to` không khớp đúng một thiết bị tin cậy, khóa
  bận, không kết nối được, hay Ctrl+C trước khi xong; 2 khi `--limit-rate` / `--address` sai,
  quá `MAX_OFFER_FILES` file, chọn thư mục, hay chọn một file hai lần.
- `receive`: 0 khi dừng bằng Ctrl+C (kể cả lần hai, kể cả khi có lượt lỗi, kể cả khi có lượt
  tạm dừng); 1 khi lỗi khởi động (khóa bận, thư mục nhận không dùng được…); 2 khi tham số sai.

`send` kiểm `--to` (`find_trusted`) và các file (`preview_sources`) trước khi lấy `node.lock`
hay đụng mạng; node của nó nghe cổng 0 (không lưu), chỉ duyệt mDNS và chỉ tự nối tới đích
(`--address`: `connect_hint`, lần thử thất bại được báo ngay). Một tiến trình gửi đúng một
lượt; mất kết nối thì chờ nối lại tới `RECONNECT_GRACE`. `receive` quảng bá mDNS, giữ kết nối
với mọi thiết bị tin cậy, hỏi `[c/k]` từng `offer` theo docs/mvp.md mục 7.3 (`--yes`: tự nhận,
không đọc stdin); lượt nhận dở được khôi phục khi khởi động thì nhận tiếp, không hỏi lại.

Bẫy tín hiệu của `send` / `receive`: `cancel{user}` của `send` và `reject{user}` cho `offer` đang
chờ của `receive` chỉ ra dây trong `Node.close()` có trật tự (`begin_close` rồi `flush_control`);
lượt đang nhận thì tạm dừng, không gửi gì. Không dùng `task.cancel()` cho Ctrl+C như các lệnh khác: sau
một lần hủy, `Task.cancelling()` ≥ 1 suốt lúc `close()` chạy trong task đó, zeroconf thấy vậy thì
dừng giữa chừng; còn Ctrl+C lần hai qua handler mặc định của `asyncio.Runner` ném
KeyboardInterrupt. Vì vậy `cmd_send` / `cmd_receive` gắn handler trước `runner.run` (Runner thấy
SIGINT đã có handler thì không gắn handler riêng) và khôi phục sau khi đóng Runner: POSIX dùng
`loop.add_signal_handler` cho SIGINT, SIGTERM; Windows dùng `signal.signal` cho SIGINT, SIGBREAK
kèm `call_soon_threadsafe` (Proactor đã có wakeup fd). Handler chỉ gọi `Interrupts.press()`. Lần
đầu: in “Đang dừng…”, hủy task làm việc (task đó không sở hữu node), rồi `node.close()` chạy
trong task riêng, không bị hủy, tối đa `app.node.close_time_limit()` giây; lần hai hay hết hạn:
hủy `close()` (thoát cứng, không chờ đĩa). Ctrl+C lúc đang chờ `node.lock` có thể trễ tới
`LOCK_TIMEOUT` (khóa chờ bằng `time.sleep`).

`list` chỉ duyệt mDNS vài giây: không giữ `node.lock`, không quảng bá máy này.
Chế độ ẩn (`settings.visible`, đổi ở giao diện; CLI không có lệnh đổi): `listen`, `receive` và
`send` tôn trọng nó (không quảng bá) và in một dòng nhắc; `listen` khi ẩn vẫn nhận ghép đôi.
`listen` quảng bá và duyệt mDNS, tự giữ kết nối với các máy đã ghép đôi và in sự kiện
thiết bị. `pair <tên>` duyệt mDNS (không quảng bá, không tự kết nối) rồi chọn đúng một
máy; `pair <ip>` không dùng mDNS. mDNS bật khi nghe trên mọi địa chỉ (mặc định), hoặc
khi có cờ ẩn `--mdns-interface` (test).

`listen`, `pair`, `send` và `receive` chạy một node trong tiến trình này (tới v0.3); `listen`,
`pair` và `receive` (không `--yes`) hỏi người dùng qua stdin. stdin được đọc bằng `os.read`
trong một thread daemon, không dùng `input()`: thread bị chặn trong bộ đệm của `sys.stdin` có
thể làm Python báo “Fatal Python error” lúc thoát. Mỗi dòng mang mốc `time.perf_counter()` lúc
đọc; dòng gõ trước lúc hiện mã bị bỏ, nên gõ sẵn `c` không xác nhận được một mã chưa thấy. Dùng
`perf_counter` chứ không dùng `monotonic`: trên Windows `monotonic` chỉ chính xác tới ~15,6 ms,
nên một dòng đọc trước lúc hiện mã vài ms vẫn có thể mang cùng mốc.

Lời hỏi ghép đôi theo bố cục docs/mvp.md mục 7.2: dòng mã chỉ gồm nhãn cố định và mã, đứng
trước mọi chữ do máy kia đặt; tên máy kia (chưa xác thực) hiện qua `display_name`, trong “…”.

`pair` bị Ctrl+C khi kết quả đã có (ví dụ lúc đang đóng kết nối sau khi đã ghép đôi) thì
vẫn báo đúng kết quả đó và trả mã thoát theo nó; chỉ khi chưa có kết quả mới báo đã hủy.

`--json`: `listen`, `pair`, `send` và `receive` in JSON Lines (mỗi sự kiện một dòng), các lệnh
khác in một object. Khóa tiếng Anh, có `time` UTC. `receive` phát `restored` cho mỗi lượt nhận
dở được khôi phục còn trong hạn nối lại (thay cho `offer`; lượt quá hạn chỉ có `result: expired`),
và `result` với `result: "suspended"` cho lượt tạm dừng khi Ctrl+C; `payload_sent` (byte payload
đã gửi) chỉ có trong `result` của `send`.
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import json
import logging
import re
import signal
import sys
import time
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TextIO

from teleport import __version__ as __version__
from teleport.app.devices import (
    AmbiguousDevice,
    DeviceNotFound,
    DeviceView,
    parse_manual_address,
    resolve_device,
)
from teleport.app.ipc import (
    IpcClientError as IpcClientError,
)
from teleport.app.ipc import (
    IpcProtocolError as IpcProtocolError,
)
from teleport.app.ipc import (
    try_connect_ipc as try_connect_ipc,
)
from teleport.app.node import (
    SCAN_TIMEOUT,
    ConfigDirError,
    DiscoveryUnavailable,
    MdnsOptions,
    Node,
    NodeEvent,
    scan_devices,
    unpair_offline,
)
from teleport.app.node import (
    DeviceOffline as DeviceOffline,
)
from teleport.app.node import (
    DeviceOnline as DeviceOnline,
)
from teleport.app.pairing import PairingFinished, PairingOutcome, PairingPrompt
from teleport.app.settings import Settings
from teleport.app.storage import (
    PathTooLongError as PathTooLongError,
)
from teleport.app.storage import (
    UnsafeReceiveDirError as UnsafeReceiveDirError,
)
from teleport.cli.commands import (
    _TRANSFER_QUERY_RE as _TRANSFER_QUERY_RE,
)
from teleport.cli.commands import (
    _TRANSFER_STATE_LABELS as _TRANSFER_STATE_LABELS,
)
from teleport.cli.commands import (
    _cli_syntax_error as _cli_syntax_error,
)
from teleport.cli.commands import (
    _collect_cli_patterns as _collect_cli_patterns,
)
from teleport.cli.commands import (
    _dirs_match as _dirs_match,
)
from teleport.cli.commands import (
    _pending_to_dict as _pending_to_dict,
)
from teleport.cli.commands import (
    _remove_by_prefix as _remove_by_prefix,
)
from teleport.cli.commands import (
    _render_transfers_cancelled as _render_transfers_cancelled,
)
from teleport.cli.commands import (
    _render_transfers_list as _render_transfers_list,
)
from teleport.cli.commands import (
    _transfers_cancel_ipc as _transfers_cancel_ipc,
)
from teleport.cli.commands import (
    _transfers_list_ipc as _transfers_list_ipc,
)
from teleport.cli.commands import (
    cmd_guest as cmd_guest,
)
from teleport.cli.commands import (
    cmd_receipt_list as cmd_receipt_list,
)
from teleport.cli.commands import (
    cmd_receipt_verify as cmd_receipt_verify,
)
from teleport.cli.commands import (
    cmd_routing_add as cmd_routing_add,
)
from teleport.cli.commands import (
    cmd_routing_list as cmd_routing_list,
)
from teleport.cli.commands import (
    cmd_routing_remove as cmd_routing_remove,
)
from teleport.cli.commands import (
    cmd_transfers_cancel as cmd_transfers_cancel,
)
from teleport.cli.commands import (
    cmd_transfers_list as cmd_transfers_list,
)
from teleport.cli.commands import (
    cmd_watch_add as cmd_watch_add,
)
from teleport.cli.commands import (
    cmd_watch_list as cmd_watch_list,
)
from teleport.cli.commands import (
    cmd_watch_remove as cmd_watch_remove,
)
from teleport.cli.commands import (
    run_guest as run_guest,
)
from teleport.cli.messages import (
    _ANY_HOST as _ANY_HOST,
)
from teleport.cli.messages import (
    _ASK_RECEIVE as _ASK_RECEIVE,
)
from teleport.cli.messages import (
    _CANCELLED as _CANCELLED,
)
from teleport.cli.messages import (
    _GLOB_CHARS as _GLOB_CHARS,
)
from teleport.cli.messages import (
    _HOTSPOT_HINT as _HOTSPOT_HINT,
)
from teleport.cli.messages import (
    _KEPT as _KEPT,
)
from teleport.cli.messages import (
    _MAX_RATE as _MAX_RATE,
)
from teleport.cli.messages import (
    _MAX_RATE_TEXT as _MAX_RATE_TEXT,
)
from teleport.cli.messages import (
    _NODE_LOCKED_HINT as _NODE_LOCKED_HINT,
)
from teleport.cli.messages import (
    _OS_LABELS as _OS_LABELS,
)
from teleport.cli.messages import (
    _PAIR_STDIN_CLOSED as _PAIR_STDIN_CLOSED,
)
from teleport.cli.messages import (
    _PAIRED as _PAIRED,
)
from teleport.cli.messages import (
    _PROMPT_HEADER_LISTEN as _PROMPT_HEADER_LISTEN,
)
from teleport.cli.messages import (
    _PROMPT_HEADER_PAIR as _PROMPT_HEADER_PAIR,
)
from teleport.cli.messages import (
    _RATE_RE as _RATE_RE,
)
from teleport.cli.messages import (
    _RATE_UNITS as _RATE_UNITS,
)
from teleport.cli.messages import (
    _RECEIVE_REJECTED as _RECEIVE_REJECTED,
)
from teleport.cli.messages import (
    _RECEIVE_SILENT as _RECEIVE_SILENT,
)
from teleport.cli.messages import (
    _RECONNECTING as _RECONNECTING,
)
from teleport.cli.messages import (
    _REJECTED as _REJECTED,
)
from teleport.cli.messages import (
    _REPLACEMENT as _REPLACEMENT,
)
from teleport.cli.messages import (
    _STDIN_CLOSED as _STDIN_CLOSED,
)
from teleport.cli.messages import (
    _STOPPING as _STOPPING,
)
from teleport.cli.messages import (
    _UNFINISHED as _UNFINISHED,
)
from teleport.cli.messages import (
    _candidates as _candidates,
)
from teleport.cli.messages import (
    _code_warning as _code_warning,
)
from teleport.cli.messages import (
    _config as _config,
)
from teleport.cli.messages import (
    _config_dir_error as _config_dir_error,
)
from teleport.cli.messages import (
    _cut as _cut,
)
from teleport.cli.messages import (
    _dir_label as _dir_label,
)
from teleport.cli.messages import (
    _drive_label as _drive_label,
)
from teleport.cli.messages import (
    _duplicate_error as _duplicate_error,
)
from teleport.cli.messages import (
    _emit_result as _emit_result,
)
from teleport.cli.messages import (
    _error_text as _error_text,
)
from teleport.cli.messages import (
    _file_at as _file_at,
)
from teleport.cli.messages import (
    _file_label as _file_label,
)
from teleport.cli.messages import (
    _json_line as _json_line,
)
from teleport.cli.messages import (
    _name_label as _name_label,
)
from teleport.cli.messages import (
    _no_discovery_message as _no_discovery_message,
)
from teleport.cli.messages import (
    _os_label as _os_label,
)
from teleport.cli.messages import (
    _Output as _Output,
)
from teleport.cli.messages import (
    _paired_label as _paired_label,
)
from teleport.cli.messages import (
    _peer_label as _peer_label,
)
from teleport.cli.messages import (
    _percent_tenths as _percent_tenths,
)
from teleport.cli.messages import (
    _print_event as _print_event,
)
from teleport.cli.messages import (
    _printable as _printable,
)
from teleport.cli.messages import (
    _prompt_lines as _prompt_lines,
)
from teleport.cli.messages import (
    _protocol_error as _protocol_error,
)
from teleport.cli.messages import (
    _receive_result as _receive_result,
)
from teleport.cli.messages import (
    _reconnect_unreachable_message as _reconnect_unreachable_message,
)
from teleport.cli.messages import (
    _rejected_no_answer as _rejected_no_answer,
)
from teleport.cli.messages import (
    _rejected_stopping as _rejected_stopping,
)
from teleport.cli.messages import (
    _send_result as _send_result,
)
from teleport.cli.messages import (
    _source_error as _source_error,
)
from teleport.cli.messages import (
    _stream_isatty as _stream_isatty,
)
from teleport.cli.messages import (
    _target as _target,
)
from teleport.cli.messages import (
    _trusted_lookup_error as _trusted_lookup_error,
)
from teleport.cli.messages import (
    _unreachable_data_message as _unreachable_data_message,
)
from teleport.cli.messages import (
    _unreachable_seen as _unreachable_seen,
)
from teleport.cli.messages import (
    _utc_now as _utc_now,
)
from teleport.cli.messages import (
    _valid_host as _valid_host,
)
from teleport.cli.messages import (
    _view_dict as _view_dict,
)
from teleport.cli.messages import (
    connect_failed_message as connect_failed_message,
)
from teleport.cli.messages import (
    outcome_message as outcome_message,
)
from teleport.cli.messages import (
    parse_rate as parse_rate,
)
from teleport.cli.messages import (
    receive_dir_error_message as receive_dir_error_message,
)
from teleport.cli.messages import (
    source_error_message as source_error_message,
)
from teleport.cli.messages import (
    transfer_result_message as transfer_result_message,
)
from teleport.cli.messages import (
    transfer_resumed_message as transfer_resumed_message,
)
from teleport.cli.parser import (
    _add_node_options as _add_node_options,
)
from teleport.cli.parser import (
    _ipv4_type as _ipv4_type,
)
from teleport.cli.parser import (
    _port_type as _port_type,
)
from teleport.cli.parser import (
    _timeout_type as _timeout_type,
)
from teleport.cli.parser import (
    build_parser as build_parser,
)
from teleport.cli.sessions import (
    _HIDDEN_WARNING as _HIDDEN_WARNING,
)
from teleport.cli.sessions import (
    _MAX_LINE_BYTES as _MAX_LINE_BYTES,
)
from teleport.cli.sessions import (
    _MAX_QUEUED_LINES as _MAX_QUEUED_LINES,
)
from teleport.cli.sessions import (
    _NO as _NO,
)
from teleport.cli.sessions import (
    _OFFER_LIST_MAX as _OFFER_LIST_MAX,
)
from teleport.cli.sessions import (
    _PLAIN_PROGRESS_INTERVAL as _PLAIN_PROGRESS_INTERVAL,
)
from teleport.cli.sessions import (
    _SEND_CONNECT_TIMEOUT as _SEND_CONNECT_TIMEOUT,
)
from teleport.cli.sessions import (
    _TTY_EOF_DELAY as _TTY_EOF_DELAY,
)
from teleport.cli.sessions import (
    _YES as _YES,
)
from teleport.cli.sessions import (
    Interrupts as Interrupts,
)
from teleport.cli.sessions import (
    Lines as Lines,
)
from teleport.cli.sessions import (
    StdinReader as StdinReader,
)
from teleport.cli.sessions import (
    TransferRunFn as TransferRunFn,
)
from teleport.cli.sessions import (
    _check_node_args as _check_node_args,
)
from teleport.cli.sessions import (
    _close_node as _close_node,
)
from teleport.cli.sessions import (
    _expand_sources as _expand_sources,
)
from teleport.cli.sessions import (
    _has_saved_address as _has_saved_address,
)
from teleport.cli.sessions import (
    _install_interrupts as _install_interrupts,
)
from teleport.cli.sessions import (
    _isatty as _isatty,
)
from teleport.cli.sessions import (
    _key_of as _key_of,
)
from teleport.cli.sessions import (
    _mdns_options as _mdns_options,
)
from teleport.cli.sessions import (
    _no_restore as _no_restore,
)
from teleport.cli.sessions import (
    _receive_main as _receive_main,
)
from teleport.cli.sessions import (
    _ReceiveSession as _ReceiveSession,
)
from teleport.cli.sessions import (
    _run_send_ipc as _run_send_ipc,
)
from teleport.cli.sessions import (
    _run_transfer_command as _run_transfer_command,
)
from teleport.cli.sessions import (
    _send_main as _send_main,
)
from teleport.cli.sessions import (
    _SendSession as _SendSession,
)
from teleport.cli.sessions import (
    _Session as _Session,
)
from teleport.cli.sessions import (
    _start_transfer_node as _start_transfer_node,
)
from teleport.cli.sessions import (
    _supervise as _supervise,
)
from teleport.cli.sessions import (
    _terminal_width as _terminal_width,
)
from teleport.cli.sessions import (
    _transfer_fields as _transfer_fields,
)
from teleport.cli.sessions import (
    _transfer_main as _transfer_main,
)
from teleport.cli.sessions import (
    _TransferPrinter as _TransferPrinter,
)
from teleport.cli.sessions import (
    _wait_connected as _wait_connected,
)
from teleport.cli.sessions import (
    offer_prompt_lines as offer_prompt_lines,
)
from teleport.cli.sessions import (
    progress_line as progress_line,
)
from teleport.cli.sessions import (
    run_receive as run_receive,
)
from teleport.cli.sessions import (
    run_send as run_send,
)
from teleport.core.display import (
    display_filename as display_filename,
)
from teleport.core.messages import MessageError
from teleport.core.pairing_code import format_code as format_code
from teleport.lock import NodeLockedError
from teleport.net.connection import DEFAULT_PORT
from teleport.paths import config_dir
from teleport.trust.identity import IdentityError, format_fingerprint, load_or_create_identity
from teleport.trust.store import TrustStoreError

log = logging.getLogger(__name__)


def cmd_identity(args: argparse.Namespace) -> int:
    directory = args.config_dir or config_dir()
    try:
        identity = load_or_create_identity(directory)
    except OSError as e:  # ví dụ đường dẫn là một file
        _config_dir_error(_Output(sys.stdout, sys.stderr, False), directory, e)
        return 1
    port = Settings.load(directory).port or DEFAULT_PORT
    print(f"Mã thiết bị:   {identity.device_id}")
    print(f"Pin ngắn:      {identity.short_fingerprint}")
    print(f"Fingerprint:   {format_fingerprint(identity.fingerprint)}")
    print(f"Cổng:          {port}")
    print(f"Thư mục:       {directory}")
    return 0


@dataclass
class _PairState:
    """Kết quả của `pair`, ghi ngay khi có để `cmd_pair` vẫn báo đúng khi bị Ctrl+C giữa chừng."""

    result: PairingFinished | None = None  # kết quả cuối, ghi trước mọi `await` sau khi có
    seen_name: str | None = None  # `pair <tên>`: tên thấy qua mDNS (câu “Thấy X nhưng…”)
    emitted: bool = False  # đã in kết quả: cmd_pair không in thêm


class _Prompter:
    """Hiện lời hỏi ghép đôi và chuyển câu trả lời từ stdin tới `PairingService.decide`."""

    def __init__(self, output: _Output, *, listening: bool, state: _PairState | None = None) -> None:
        self._output = output
        self._listening = listening  # listen: in mọi kết quả; pair: run_pair tự in kết quả
        self._state = state  # pair: ghi kết quả ngay trong on_finished
        self.node: Node | None = None
        self._prompt: PairingPrompt | None = None
        self._shown_at = 0.0
        self._stdin_closed = False
        self._told_closed = False  # đã in `_PAIR_STDIN_CLOSED` (chỉ in một lần)
        self.stopping = False  # listen: node đang đóng (Ctrl+C), không mời chờ tiếp

    def on_prompt(self, prompt: PairingPrompt) -> None:
        self._prompt = prompt
        self._shown_at = time.perf_counter()  # cùng đồng hồ với mốc của StdinReader
        out = self._output
        out.text(*_prompt_lines(prompt, listening=self._listening))
        out.ask("Trùng khớp? [c/k]: ")
        # JSON giữ nguyên tên gốc: giao diện đọc JSON tự hiện theo mvp mục 7.2.
        out.event(
            "pair_prompt",
            session_id=prompt.session_id,
            role=prompt.role.value,
            peer_name=prompt.peer_name,
            peer_device_id=prompt.peer_device_id,
            address=prompt.address,
            code=prompt.code,
            expires_in=round(max(0.0, prompt.expires_at - asyncio.get_running_loop().time()), 3),
            recent_codes=prompt.recent_codes,
            warning=_code_warning(prompt),
            known_name=prompt.known_name,
        )
        if self._stdin_closed:
            self._reject_closed()

    def on_finished(self, result: PairingFinished) -> None:
        if self._prompt is not None and self._prompt.session_id == result.session_id:
            self._prompt = None  # lời hỏi tự hủy (hết giờ, máy kia hủy…)
            self._output.close_question()
        if self._state is not None and not self._state.emitted:
            self._state.result = result
        if not self._listening:
            return
        _emit_result(self._output, result)
        if self.node is not None:
            _warn_same_name_peers(self._output, self.node, result)
        if not self.stopping and result.outcome is not PairingOutcome.CANCELLED:
            self._output.text("Tiếp tục chờ ghép đôi… (Ctrl+C để dừng)")

    def feed(self, read_at: float, line: str | None) -> None:
        """Một dòng từ stdin (`None` = EOF)."""
        if line is None:
            self._stdin_closed = True
            if self._prompt is not None:
                self._reject_closed()
            return
        if self._prompt is None or read_at < self._shown_at:
            return  # không có lời hỏi, hoặc dòng gõ trước lúc hiện mã
        self._output.answered()
        answer = line.strip().casefold()
        if answer.isascii() and answer in _YES:
            if self._decide(True):
                self._output.text("Đang chờ máy kia xác nhận…")
        elif answer.isascii() and answer in _NO:
            self._decide(False)
        else:
            self._output.text("Hãy gõ c (trùng) hoặc k (không trùng).")
            self._output.ask("Trùng khớp? [c/k]: ")

    def _reject_closed(self) -> None:
        """stdin đã đóng: từ chối lời hỏi đang mở; lần đầu in lý do (giống `receive`)."""
        self._output.close_question()
        if not self._told_closed:
            self._told_closed = True
            self._output.text(_PAIR_STDIN_CLOSED)
        self._decide(False)

    def _decide(self, accepted: bool) -> bool:
        prompt, self._prompt = self._prompt, None
        self._output.close_question()
        if prompt is None or self.node is None:
            return False
        return self.node.pairing.decide(prompt.session_id, accepted)


async def _feed_lines(lines: Lines, prompter: _Prompter) -> None:
    while True:
        read_at, line = await lines.get()
        prompter.feed(read_at, line)


def _make_node(
    args: argparse.Namespace,
    output: _Output,
    prompter: _Prompter,
    *,
    accept_pairing: bool,
    mdns: MdnsOptions | None = None,
    auto_connect: bool = True,
    on_event: Callable[[NodeEvent], None] | None = None,
) -> Node | int:
    """Tạo `Node` từ tham số dòng lệnh; tham số sai → mã thoát 2 (đã in lỗi)."""
    host = getattr(args, "host", _ANY_HOST)
    if not _valid_host(host):
        output.error("invalid_address", f"Địa chỉ lắng nghe không hợp lệ: {host!r}")
        return 2
    try:
        node = Node(
            _config(args),
            name=getattr(args, "name", None),
            port=getattr(args, "port", None),
            host=host,
            accept_pairing=accept_pairing,
            on_pairing_prompt=prompter.on_prompt,
            on_pairing_finished=prompter.on_finished,
            mdns=mdns,
            auto_connect=auto_connect,
            on_event=on_event,
        )
    except MessageError as e:
        output.error("invalid_name", f"Tên thiết bị không hợp lệ: {e}")
        return 2
    except ValueError as e:
        output.error("invalid_address", f"Cổng không hợp lệ: {e}")
        return 2
    prompter.node = node
    return node


async def _start(node: Node, output: _Output) -> int | None:
    """`node.start()`; lỗi → in lỗi, trả mã thoát. Thành công → None."""
    try:
        await node.start()
    except NodeLockedError:
        output.error("node_locked", "Teleport đang chạy với thư mục cấu hình này.", extra=[_NODE_LOCKED_HINT])
        return 1
    except IdentityError as e:
        output.error("identity_error", str(e))
        return 1
    except TrustStoreError as e:
        output.error("trust_store_error", str(e))
        return 1
    except ConfigDirError as e:
        _config_dir_error(output, e.path, e.error)
        return 1
    except OSError as e:  # Node.start: OSError còn lại chỉ đến từ cổng lắng nghe
        output.error("port_unavailable", f"Không mở được cổng để lắng nghe: {e}")
        return 1
    return None


class _EventPrinter:
    """In `NodeEvent` của `listen`; giữ lại các sự kiện tới trước khi in xong phần đầu."""

    def __init__(self, output: _Output) -> None:
        self._output = output
        self._pending: list[NodeEvent] | None = []

    def __call__(self, event: NodeEvent) -> None:
        if self._pending is not None:
            self._pending.append(event)
        else:
            _print_event(self._output, event)

    def ready(self) -> None:
        pending, self._pending = self._pending, None
        for event in pending or ():
            _print_event(self._output, event)


async def run_listen(args: argparse.Namespace, lines: Lines, out: TextIO, err: TextIO) -> int:
    """`teleport listen`: chờ ghép đôi tới khi bị hủy; chỉ trả về khi lỗi khởi động."""
    output = _Output(out, err, bool(getattr(args, "json", False)))
    prompter = _Prompter(output, listening=True)
    printer = _EventPrinter(output)
    mdns = _mdns_options(args, advertise=True)
    node = _make_node(
        args, output, prompter, accept_pairing=True, mdns=mdns, auto_connect=True, on_event=printer
    )
    if isinstance(node, int):
        return node
    code = await _start(node, output)
    if code is not None:
        return code
    try:
        addresses = await node.local_addresses()
        port = node.port
        assert port is not None
        discovery_error = node.discovery_error
        output.event(
            "listening",
            name=node.name,
            device_id=node.identity.device_id,
            port=port,
            addresses=list(addresses),
            discovery=node.discovery_active,
            discovery_error=None if discovery_error is None else _error_text(discovery_error),
            visible=node.visible,
        )
        suffix = "" if port == DEFAULT_PORT else f":{port}"
        target = f"{addresses[0]}{suffix}" if addresses else f"<địa chỉ IP của máy này>{suffix}"
        discovery_lines: list[str] = []
        if not node.visible:
            discovery_lines.append(_HIDDEN_LISTEN)
        elif mdns is not None and discovery_error is None:
            discovery_lines.append(
                "Máy khác trong mạng thấy máy này qua `teleport list` và tự kết nối nếu đã ghép đôi."
            )
        if mdns is not None and discovery_error is not None:
            discovery_lines.append(
                f"Cảnh báo: chưa quảng bá được qua mDNS ({_error_text(discovery_error)}); "
                "máy khác vẫn ghép đôi được bằng IP."
            )
        output.text(
            "Teleport đang chờ ghép đôi.",
            f"  Tên:      {node.name}",
            f"  Mã máy:   {node.identity.device_id[:8]}",
            f"  Cổng:     {port}",
            f"  Địa chỉ:  {', '.join(addresses) if addresses else '(không tìm thấy địa chỉ IPv4 nào)'}",
            f"Trên máy kia, chạy: teleport pair {target}",
            *discovery_lines,
            "Nhấn Ctrl+C để dừng.",
        )
        printer.ready()
        await _feed_lines(lines, prompter)
        return 0  # không tới đây: _feed_lines chạy tới khi bị hủy
    finally:
        prompter.stopping = True
        await node.close()


# ---- pair ----------------------------------------------------------------------------------

_PAIR_BROWSE_TIMEOUT = 3.0  # giây duyệt mDNS trước khi chọn thiết bị theo tên (đọc lúc dùng)
_BROWSE_POLL = 0.05
# Chuỗi “trông như địa chỉ”: chỉ gồm ký tự của IPv4/IPv6 và có “:”, hoặc chỉ gồm số và “.”.
_ADDRESS_LIKE_RE = re.compile(r"[0-9a-fA-F.:\[\]]*:[0-9a-fA-F.:\[\]]*")
_DOTTED_LIKE_RE = re.compile(r"[0-9.]*\.[0-9.]*")
_FULL_ID_RE = re.compile(r"[0-9a-f]{32}")
_IP_HINT = "teleport pair <ip[:cổng]>"
# Chế độ ẩn (mvp F10): `listen` in nguyên câu của màn hình “Chờ ghép đôi”; `receive`, `send` in dòng cảnh báo.
_HIDDEN_LISTEN = "Máy này đang ẩn nên máy kia không tự thấy. Hãy nhập IP của máy này ở máy kia."
_PAIR_USAGE = "teleport pair <tên | tiền tố mã | ip[:cổng]>"


def _bad_address_message(target: str) -> str:
    return (
        f"“{target}” không phải địa chỉ IPv4 hợp lệ. Hãy nhập địa chỉ IP, ví dụ 192.168.1.5 hoặc "
        "192.168.1.5:47474, hoặc tên / mã thiết bị như `teleport list` hiện."
    )


def _looks_like_address(text: str) -> bool:
    return _ADDRESS_LIKE_RE.fullmatch(text) is not None or _DOTTED_LIKE_RE.fullmatch(text) is not None


def _pair_target(text: str) -> tuple[str, tuple[str, int] | None]:
    """Phân loại đích của `pair`: trả `(đích đã bỏ khoảng trắng hai đầu, (ip, cổng) hoặc None)`.

    None nghĩa là tìm theo tên. Khoảng trắng hai đầu (cả Unicode, như NBSP khi dán từ
    web) bị bỏ. Không còn khoảng trắng bên trong: trông như địa chỉ (chỉ gồm ký tự của
    IPv4/IPv6 và có “:”, hoặc chỉ gồm số và “.”) thì là địa chỉ, không phải IPv4[:cổng]
    hợp lệ → ValueError. Có khoảng trắng bên trong: chỉ là địa chỉ khi bỏ hết khoảng
    trắng ra được IPv4[:cổng] hợp lệ (“1.2.3.4 :47474”), ngược lại là tên (“PC Nha”).
    """
    target = text.strip()
    compact = "".join(target.split())
    if compact == target:
        if not _looks_like_address(target):
            return target, None
        return target, parse_manual_address(target)
    try:
        return target, parse_manual_address(compact)
    except ValueError:
        return target, None


async def run_pair(
    args: argparse.Namespace, lines: Lines, out: TextIO, err: TextIO, *, state: _PairState | None = None
) -> int:
    """`teleport pair <tên | tiền tố mã | ip[:cổng]>`: ghép đôi với một máy; 0 nếu đã ghép đôi, ngược lại 1.

    Đích rỗng (sau khi bỏ khoảng trắng hai đầu) → mã 2. Địa chỉ hay tên: xem
    `_pair_target`; trông như địa chỉ mà không phải IPv4 hợp lệ → mã 2, không đem đi
    tìm theo tên.

    `state` (của `cmd_pair`) nhận kết quả ngay khi có, tên thấy qua mDNS và việc đã in kết
    quả hay chưa, để lệnh bị hủy giữa chừng vẫn báo đúng kết quả đã có.
    """
    if state is None:
        state = _PairState()
    output = _Output(out, err, bool(getattr(args, "json", False)))
    target = args.address.strip()
    if not target:
        output.error("invalid_address", f"Hãy nhập tên, mã thiết bị hoặc địa chỉ IP: {_PAIR_USAGE}")
        return 2
    try:
        target, endpoint = _pair_target(target)
    except ValueError:
        output.error("invalid_address", _bad_address_message(target))
        return 2
    if endpoint is not None:
        return await _pair_by_address(args, lines, output, *endpoint, state=state)
    return await _pair_by_name(args, lines, output, target, state=state)


def _same_name_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).strip().casefold()


def _warn_same_name_peers(output: _Output, node: Node, result: PairingFinished) -> None:
    """Sau khi ghép đôi thành công, gợi ý xóa mục tin cậy cũ trùng tên (protocol §7)."""
    if result.outcome is not _PAIRED or result.device is None:
        return
    new_dev = result.device
    target_key = _same_name_key(new_dev.name)
    if not target_key:
        return
    stale = [
        d
        for d in node.devices()
        if d.paired and d.device_id != new_dev.device_id and _same_name_key(d.name) == target_key
    ]
    if not stale:
        return
    ids = ", ".join(d.device_id[:8] for d in stale)
    output.text(
        f"Gợi ý: đã có mục ghép đôi cũ trùng tên “{_name_label(new_dev.name)}” ({ids}). "
        f"Chạy `teleport unpair {stale[0].device_id[:8]}` để xóa nếu máy đó vừa cài lại."
    )


async def _pair_by_address(
    args: argparse.Namespace, lines: Lines, output: _Output, ip: str, port: int, *, state: _PairState
) -> int:
    prompter = _Prompter(output, listening=False, state=state)
    node = _make_node(args, output, prompter, accept_pairing=False)
    if isinstance(node, int):
        return node
    code = await _start(node, output)
    if code is not None:
        return code
    try:
        output.text(f"Đang kết nối tới {ip}:{port}…")
        result = await _pair_with(node, lines, prompter, [ip], port, state=state)
        _emit_result(output, result)
        _warn_same_name_peers(output, node, result)
        state.emitted = True
        return 0 if result.outcome is _PAIRED else 1
    finally:
        await node.close()


async def _pair_with(
    node: Node,
    lines: Lines,
    prompter: _Prompter,
    addresses: Sequence[str],
    port: int,
    *,
    state: _PairState,
) -> PairingFinished:
    """`PairingService.pair_with` kèm đọc stdin; ghi kết quả vào `state` trước mọi `await` dọn dẹp.

    `pair_with` bị hủy sau khi hai bên đã xác nhận thì vẫn trả kết quả thật (không ném).
    """
    feeder = asyncio.create_task(_feed_lines(lines, prompter), name="teleport.cli.stdin")
    try:
        result = await node.pairing.pair_with(addresses, port)
        state.result = result
        return result
    finally:
        feeder.cancel()
        await asyncio.wait({feeder})


async def _pair_by_name(
    args: argparse.Namespace, lines: Lines, output: _Output, query: str, *, state: _PairState
) -> int:
    """`pair <tên | tiền tố mã>`: duyệt mDNS (không quảng bá, không tự nối), chọn đúng một máy."""
    prompter = _Prompter(output, listening=False, state=state)
    mdns = _mdns_options(args, advertise=False)
    node = _make_node(args, output, prompter, accept_pairing=False, mdns=mdns, auto_connect=False)
    if isinstance(node, int):
        return node
    if mdns is None:
        output.error(
            "discovery_error",
            f"Không tìm được thiết bị theo tên vì khám phá mDNS đang tắt. Hãy nhập địa chỉ IP: {_IP_HINT}",
        )
        return 1
    code = await _start(node, output)
    if code is not None:
        return code
    try:
        output.text(f"Đang tìm “{query}” trong mạng…")
        if not node.discovery_active:
            reason = node.discovery_error
            why = "" if reason is None else f" ({_error_text(reason)})"
            output.error(
                "discovery_error",
                f"Không tìm được thiết bị theo tên vì không bật được khám phá mDNS{why}. "
                f"Hãy nhập địa chỉ IP: {_IP_HINT}",
            )
            return 1
        await _browse(node, query)
        view = _choose_device(output, query, node.devices())
        if view is None:
            return 1
        assert view.port is not None and view.addresses
        state.seen_name = view.name
        output.text(
            f"Đang kết nối tới “{_name_label(view.name)}” ({view.device_id[:8]}) "
            f"tại {view.addresses[0]}:{view.port}…"
        )
        result = await _pair_with(node, lines, prompter, view.addresses, view.port, state=state)
        _emit_result(output, result, seen_name=view.name)
        _warn_same_name_peers(output, node, result)
        state.emitted = True
        return 0 if result.outcome is _PAIRED else 1
    finally:
        await node.close()


async def _browse(node: Node, query: str) -> None:
    """Chờ đủ `_PAIR_BROWSE_TIMEOUT`; chỉ dừng sớm khi `query` là mã đủ 32 ký tự và đã thấy máy đó."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _PAIR_BROWSE_TIMEOUT
    full_id = query.strip().lower()
    exact = _FULL_ID_RE.fullmatch(full_id) is not None
    while (left := deadline - loop.time()) > 0:
        if exact and any(v.device_id == full_id and v.online for v in node.devices()):
            return
        await asyncio.sleep(min(left, _BROWSE_POLL))


def _choose_device(output: _Output, query: str, views: tuple[DeviceView, ...]) -> DeviceView | None:
    """Chọn đúng một thiết bị đang thấy; không được thì in lỗi và trả None."""
    try:
        view = resolve_device(query, views)
    except DeviceNotFound:
        online = [v for v in views if v.online]
        if online:
            extra = ["Thiết bị đang thấy:", *(f"  {v.device_id[:8]}  {_name_label(v.name)}" for v in online)]
        else:
            extra = ["(chưa thấy thiết bị nào)"]
        output.error(
            "not_found",
            f"Không thấy thiết bị nào khớp “{query}” trong mạng.",
            extra=[*extra, f"Nếu mạng chặn mDNS, hãy nhập địa chỉ IP: {_IP_HINT}"],
            candidates=_candidates(tuple(online)),
        )
        return None
    except AmbiguousDevice as e:
        output.error(
            "ambiguous",
            f"“{query}” khớp nhiều thiết bị; hãy nhập mã thiết bị dài hơn:",
            extra=[f"  {d.device_id}  {_name_label(d.name)}" for d in e.candidates],
            candidates=_candidates(e.candidates),
        )
        return None
    if not view.online or not view.addresses or view.port is None:
        output.error(
            "offline",
            f"“{_name_label(view.name)}” ({view.device_id[:8]}) không có trong mạng lúc này. "
            f"Nếu mạng chặn mDNS, hãy nhập địa chỉ IP: {_IP_HINT}",
            device_id=view.device_id,
            name=view.name,
        )
        return None
    return view


# ---- list ----------------------------------------------------------------------------------


async def run_list(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """`teleport list`: duyệt mDNS vài giây rồi in các thiết bị; không giữ `node.lock`, không quảng bá.

    Nếu có tiến trình daemon đang chạy nền, lấy danh sách tức thời qua IPC mà không cần chờ quét.
    """
    output = _Output(out, err, bool(getattr(args, "json", False)))
    directory = _config(args)

    # Thử lấy danh sách tức thời qua IPC daemon nếu đang có tiến trình chạy nền
    ipc_client = await try_connect_ipc(directory)
    if ipc_client is not None:
        try:
            res = await ipc_client.list_devices()
            devices = [
                DeviceView(
                    device_id=d["device_id"],
                    name=d["name"],
                    os=d.get("os"),
                    paired=d.get("paired", False),
                    online=d.get("online", False),
                    connected=False,
                    addresses=tuple(d.get("addresses", ())),
                    port=d.get("port"),
                )
                for d in res.get("devices", [])
            ]
            self_info = res.get("self", {})
            self_id = self_info.get("device_id", "")
            self_name = self_info.get("name", "")
            self_port = self_info.get("port", 0)

            _render_list_output(output, out, self_id, self_name, self_port, devices)
            return 0
        finally:
            await ipc_client.close()

    interfaces = getattr(args, "mdns_interface", None)
    mdns = MdnsOptions(advertise=False, interfaces=tuple(interfaces)) if interfaces else None
    timeout = getattr(args, "timeout", None) or SCAN_TIMEOUT
    try:
        result = await scan_devices(directory, timeout=timeout, mdns=mdns)
    except IdentityError as e:
        output.error("identity_error", str(e))
        return 1
    except TrustStoreError as e:
        output.error("trust_store_error", str(e))
        return 1
    except ConfigDirError as e:
        _config_dir_error(output, e.path, e.error)
        return 1
    except DiscoveryUnavailable as e:
        cause = e.__cause__ if e.__cause__ is not None else e
        output.error("discovery_error", f"Không bật được khám phá mDNS ({_error_text(cause)}).")
        return 1

    _render_list_output(output, out, result.device_id, result.name, result.port, list(result.devices))
    return 0


def _render_list_output(
    output: _Output,
    out: TextIO,
    self_id: str,
    self_name: str,
    self_port: int,
    devices: list[DeviceView],
) -> None:
    if output.json:
        obj = {
            "time": _utc_now(),
            "self": {"device_id": self_id, "name": self_name, "port": self_port},
            "devices": [_view_dict(v) for v in devices],
        }
        print(json.dumps(obj, ensure_ascii=False), file=out, flush=True)
        return

    online = [v for v in devices if v.online]
    offline_paired = [v for v in devices if v.paired and not v.online]
    text = [f"Máy này: {_name_label(self_name)} ({self_id[:8]}), cổng {self_port}"]
    if online:
        text.append("Thiết bị trong mạng:")
        for v in online:
            where = ", ".join(f"{ip}:{v.port}" for ip in v.addresses)
            text.append(
                f"  {_name_label(v.name)}  {v.device_id[:8]}  {_os_label(v.os)}  {_paired_label(v)}  {where}"
            )
    else:
        text.append(_NO_DEVICES)
    if offline_paired:
        text.append("Thiết bị đã ghép đôi nhưng không thấy trong mạng:")
        text.extend(f"  {_name_label(v.name)}  {v.device_id[:8]}" for v in offline_paired)
    # Gợi ý cài lại (mvp F3): máy chưa ghép đôi trùng tên với một máy đã ghép đôi đang offline.
    offline_names = {_fold(v.name) for v in offline_paired}
    hinted: set[str] = set()
    for v in online:
        key = _fold(v.name)
        if not v.paired and key in offline_names and key not in hinted:
            hinted.add(key)
            text.append(
                f"Có một {_name_label(v.name)} mới chưa ghép đôi. "
                "Nếu máy đó vừa cài lại Teleport, hãy ghép đôi lại."
            )
    output.text(*text)


_NO_DEVICES = (
    "Chưa thấy thiết bị nào. Hãy mở Teleport trên máy kia và kiểm tra hai máy dùng chung một mạng Wi-Fi."
)


def _fold(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


# ---- Chạy lệnh async -----------------------------------------------------------------------


RunFn = Callable[[argparse.Namespace, Lines, TextIO, TextIO], Awaitable[int]]


async def _main(args: argparse.Namespace, run: RunFn) -> int:
    loop = asyncio.get_running_loop()
    lines: Lines = asyncio.Queue()
    StdinReader(loop, lines).start()
    restore = _handle_ctrl_break(loop, asyncio.current_task())
    try:
        return await run(args, lines, sys.stdout, sys.stderr)
    finally:
        restore()


def _handle_ctrl_break(loop: asyncio.AbstractEventLoop, task: asyncio.Task | None) -> Callable[[], None]:
    """Windows: Ctrl+Break (SIGBREAK) hủy lệnh như Ctrl+C. Trả hàm khôi phục handler cũ."""
    sig = getattr(signal, "SIGBREAK", None)
    if sig is None or task is None:
        return lambda: None

    def handler(signum: int, frame: object) -> None:
        loop.call_soon_threadsafe(task.cancel)

    try:
        previous = signal.signal(sig, handler)
    except (ValueError, OSError):  # không ở thread chính
        return lambda: None

    def restore() -> None:
        signal.signal(sig, previous)

    return restore


def _run_async(args: argparse.Namespace, run: RunFn) -> int | None:
    """Chạy lệnh trong event loop riêng; bị hủy (Ctrl+C, Ctrl+Break) → None."""
    with asyncio.Runner() as runner:
        try:
            return runner.run(_main(args, run))
        except (KeyboardInterrupt, asyncio.CancelledError):
            return None


def cmd_listen(args: argparse.Namespace) -> int:
    code = _run_async(args, run_listen)
    if code is not None:
        return code
    output = _Output(sys.stdout, sys.stderr, args.json)
    output.text("Đã dừng.")
    output.event("stopped")
    return 0


async def _list_main(args: argparse.Namespace) -> int:
    restore = _handle_ctrl_break(asyncio.get_running_loop(), asyncio.current_task())
    try:
        return await run_list(args, sys.stdout, sys.stderr)
    finally:
        restore()


def cmd_list(args: argparse.Namespace) -> int:
    with asyncio.Runner() as runner:
        try:
            return runner.run(_list_main(args))
        except (KeyboardInterrupt, asyncio.CancelledError):
            pass
    output = _Output(sys.stdout, sys.stderr, args.json)
    output.text("Đã hủy.")
    output.event("error", error="cancelled", message="Đã hủy.")
    return 1


def cmd_pair(args: argparse.Namespace) -> int:
    state = _PairState()
    code = _run_async(args, functools.partial(run_pair, state=state))
    if code is not None:
        return code
    # Bị hủy (Ctrl+C, Ctrl+Break). Kết quả đã có thì nó mới là sự thật, kể cả khi lệnh hủy
    # tới lúc đang đóng kết nối hay đóng node: đã in thì thôi, chưa in thì in bây giờ.
    result = state.result
    if result is not None and (state.emitted or result.outcome is not PairingOutcome.CANCELLED):
        if not state.emitted:
            _emit_result(_Output(sys.stdout, sys.stderr, args.json), result, seen_name=state.seen_name)
        return 0 if result.outcome is _PAIRED else 1
    output = _Output(sys.stdout, sys.stderr, args.json)
    message = "Đã hủy ghép đôi."
    output.text(message)
    try:
        target, endpoint = _pair_target(args.address)
        address = target if endpoint is None else endpoint[0]  # như PairingFinished.address: chỉ IPv4
    except ValueError:
        address = args.address.strip()
    output.event(
        "pair_result",
        session_id=None,
        role="initiator",
        outcome=PairingOutcome.CANCELLED.value,
        peer_name=None,
        peer_device_id=None,
        address=address,
        message=message,
    )
    return 1


def cmd_send(args: argparse.Namespace) -> int:
    return _run_transfer_command(args, run_send, stdin=False)


def cmd_receive(args: argparse.Namespace) -> int:
    # --yes không đọc stdin: chạy nền trên POSIX mà đọc stdin thì bị SIGTTIN dừng tiến trình.
    return _run_transfer_command(args, run_receive, stdin=not args.yes)


def cmd_unpair(args: argparse.Namespace) -> int:
    output = _Output(sys.stdout, sys.stderr, args.json)
    query = args.device
    directory = _config(args)
    try:
        device = unpair_offline(directory, query)
    except OSError as e:
        _config_dir_error(output, directory, e)
        return 1
    except NodeLockedError:
        output.error("node_locked", "Teleport đang chạy với thư mục cấu hình này.", extra=[_NODE_LOCKED_HINT])
        return 1
    except TrustStoreError as e:
        output.error("trust_store_error", str(e))
        return 1
    except (DeviceNotFound, AmbiguousDevice) as e:
        _trusted_lookup_error(output, query, e)
        return 1
    if output.json:
        obj = {"time": _utc_now(), "removed": True, "device_id": device.device_id, "name": device.name}
        print(json.dumps(obj, ensure_ascii=False), flush=True)
    else:
        print(f"Đã hủy ghép đôi với {_name_label(device.name)} ({device.device_id[:8]}).", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    # Ép UTF-8 để tiếng Việt hiển thị đúng cả khi đầu ra bị chuyển hướng (pipe).
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    logging.basicConfig(
        level=logging.WARNING, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s"
    )
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except IdentityError as e:
        # Lỗi người dùng tự xử lý được: in thông báo, không in traceback.
        print(f"Lỗi: {e}", file=sys.stderr)
        return 1
