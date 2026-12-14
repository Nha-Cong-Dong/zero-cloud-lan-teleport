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

import logging
import sys

from teleport import __version__ as __version__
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
    DeviceOffline as DeviceOffline,
)
from teleport.app.node import (
    DeviceOnline as DeviceOnline,
)
from teleport.app.node import (
    Node as Node,
)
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
    cmd_chat_send as cmd_chat_send,
)
from teleport.cli.commands import (
    cmd_clipboard_push as cmd_clipboard_push,
)
from teleport.cli.commands import (
    cmd_guest as cmd_guest,
)
from teleport.cli.commands import (
    cmd_history_clear as cmd_history_clear,
)
from teleport.cli.commands import (
    cmd_history_list as cmd_history_list,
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
    cmd_routing_test as cmd_routing_test,
)
from teleport.cli.commands import (
    cmd_transfers_cancel as cmd_transfers_cancel,
)
from teleport.cli.commands import (
    cmd_transfers_list as cmd_transfers_list,
)
from teleport.cli.commands import (
    cmd_transfers_pause as cmd_transfers_pause,
)
from teleport.cli.commands import (
    cmd_transfers_resume as cmd_transfers_resume,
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
from teleport.cli.list_cmd import (
    _NO_DEVICES as _NO_DEVICES,
)
from teleport.cli.list_cmd import (
    _fold as _fold,
)
from teleport.cli.list_cmd import (
    _list_main as _list_main,
)
from teleport.cli.list_cmd import (
    _render_list_output as _render_list_output,
)
from teleport.cli.list_cmd import (
    cmd_identity as cmd_identity,
)
from teleport.cli.list_cmd import (
    cmd_list as cmd_list,
)
from teleport.cli.list_cmd import (
    cmd_unpair as cmd_unpair,
)
from teleport.cli.list_cmd import (
    run_list as run_list,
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
from teleport.cli.pair import (
    _ADDRESS_LIKE_RE as _ADDRESS_LIKE_RE,
)
from teleport.cli.pair import (
    _BROWSE_POLL as _BROWSE_POLL,
)
from teleport.cli.pair import (
    _DOTTED_LIKE_RE as _DOTTED_LIKE_RE,
)
from teleport.cli.pair import (
    _FULL_ID_RE as _FULL_ID_RE,
)
from teleport.cli.pair import (
    _HIDDEN_LISTEN as _HIDDEN_LISTEN,
)
from teleport.cli.pair import (
    _HIDDEN_WARNING as _HIDDEN_WARNING,
)
from teleport.cli.pair import (
    _IP_HINT as _IP_HINT,
)
from teleport.cli.pair import (
    _PAIR_USAGE as _PAIR_USAGE,
)
from teleport.cli.pair import (
    _bad_address_message as _bad_address_message,
)
from teleport.cli.pair import (
    _browse as _browse,
)
from teleport.cli.pair import (
    _choose_device as _choose_device,
)
from teleport.cli.pair import (
    _feed_lines as _feed_lines,
)
from teleport.cli.pair import (
    _looks_like_address as _looks_like_address,
)
from teleport.cli.pair import (
    _pair_by_address as _pair_by_address,
)
from teleport.cli.pair import (
    _pair_by_name as _pair_by_name,
)
from teleport.cli.pair import (
    _pair_target as _pair_target,
)
from teleport.cli.pair import (
    _pair_with as _pair_with,
)
from teleport.cli.pair import (
    _PairState as _PairState,
)
from teleport.cli.pair import (
    _Prompter as _Prompter,
)
from teleport.cli.pair import (
    _same_name_key as _same_name_key,
)
from teleport.cli.pair import (
    _warn_same_name_peers as _warn_same_name_peers,
)
from teleport.cli.pair import (
    cmd_listen as cmd_listen,
)
from teleport.cli.pair import (
    cmd_pair as cmd_pair,
)
from teleport.cli.pair import (
    run_listen as run_listen,
)
from teleport.cli.pair import (
    run_pair as run_pair,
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
from teleport.cli.receive import (
    _receive_main as _receive_main,
)
from teleport.cli.receive import (
    _ReceiveSession as _ReceiveSession,
)
from teleport.cli.receive import (
    cmd_receive as cmd_receive,
)
from teleport.cli.receive import (
    run_receive as run_receive,
)
from teleport.cli.runtime import (
    _MAX_LINE_BYTES as _MAX_LINE_BYTES,
)
from teleport.cli.runtime import (
    _MAX_QUEUED_LINES as _MAX_QUEUED_LINES,
)
from teleport.cli.runtime import (
    _NO as _NO,
)
from teleport.cli.runtime import (
    _TTY_EOF_DELAY as _TTY_EOF_DELAY,
)
from teleport.cli.runtime import (
    _YES as _YES,
)
from teleport.cli.runtime import (
    Interrupts as Interrupts,
)
from teleport.cli.runtime import (
    Lines as Lines,
)
from teleport.cli.runtime import (
    RunFn as RunFn,
)
from teleport.cli.runtime import (
    StdinReader as StdinReader,
)
from teleport.cli.runtime import (
    TransferRunFn as TransferRunFn,
)
from teleport.cli.runtime import (
    _check_node_args as _check_node_args,
)
from teleport.cli.runtime import (
    _close_node as _close_node,
)
from teleport.cli.runtime import (
    _EventPrinter as _EventPrinter,
)
from teleport.cli.runtime import (
    _handle_ctrl_break as _handle_ctrl_break,
)
from teleport.cli.runtime import (
    _install_interrupts as _install_interrupts,
)
from teleport.cli.runtime import (
    _isatty as _isatty,
)
from teleport.cli.runtime import (
    _main as _main,
)
from teleport.cli.runtime import (
    _make_node as _make_node,
)
from teleport.cli.runtime import (
    _mdns_options as _mdns_options,
)
from teleport.cli.runtime import (
    _no_restore as _no_restore,
)
from teleport.cli.runtime import (
    _run_async as _run_async,
)
from teleport.cli.runtime import (
    _run_transfer_command as _run_transfer_command,
)
from teleport.cli.runtime import (
    _Session as _Session,
)
from teleport.cli.runtime import (
    _start as _start,
)
from teleport.cli.runtime import (
    _start_transfer_node as _start_transfer_node,
)
from teleport.cli.runtime import (
    _supervise as _supervise,
)
from teleport.cli.runtime import (
    _transfer_main as _transfer_main,
)
from teleport.cli.send import (
    _expand_sources as _expand_sources,
)
from teleport.cli.send import (
    _has_saved_address as _has_saved_address,
)
from teleport.cli.send import (
    _run_send_ipc as _run_send_ipc,
)
from teleport.cli.send import (
    _send_main as _send_main,
)
from teleport.cli.send import (
    _SendSession as _SendSession,
)
from teleport.cli.send import (
    _wait_connected as _wait_connected,
)
from teleport.cli.send import (
    cmd_send as cmd_send,
)
from teleport.cli.send import (
    run_send as run_send,
)
from teleport.cli.transfer_ui import (
    _key_of as _key_of,
)
from teleport.cli.transfer_ui import (
    _terminal_width as _terminal_width,
)
from teleport.cli.transfer_ui import (
    _transfer_fields as _transfer_fields,
)
from teleport.cli.transfer_ui import (
    _TransferPrinter as _TransferPrinter,
)
from teleport.cli.transfer_ui import (
    offer_prompt_lines as offer_prompt_lines,
)
from teleport.cli.transfer_ui import (
    progress_line as progress_line,
)
from teleport.core.display import display_filename as display_filename
from teleport.core.pairing_code import format_code as format_code
from teleport.trust.identity import IdentityError

# Hằng thời gian/giới hạn CLI (seam cho test monkeypatch trực tiếp trên `teleport.cli`).
_PAIR_BROWSE_TIMEOUT = 3.0  # giây duyệt mDNS trước khi chọn thiết bị theo tên (đọc lúc dùng)
_SEND_CONNECT_TIMEOUT = 20.0  # send qua mDNS: chờ kết nối tới máy nhận tối đa (giây)
_PLAIN_PROGRESS_INTERVAL = 10.0  # không TTY: in dòng tiến độ tối đa một lần mỗi 10 s mỗi lượt
_OFFER_LIST_MAX = 10  # lời hỏi nhận file: số file liệt kê tối đa, còn lại gộp một dòng

log = logging.getLogger(__name__)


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
