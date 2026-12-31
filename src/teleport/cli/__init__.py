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

import importlib
import logging
import sys
from typing import Any

from teleport import __version__ as __version__

# Hằng thời gian/giới hạn CLI (seam cho test monkeypatch trực tiếp trên `teleport.cli`).
_PAIR_BROWSE_TIMEOUT = 3.0  # giây duyệt mDNS trước khi chọn thiết bị theo tên (đọc lúc dùng)
_SEND_CONNECT_TIMEOUT = 20.0  # send qua mDNS: chờ kết nối tới máy nhận tối đa (giây)
_PLAIN_PROGRESS_INTERVAL = 10.0  # không TTY: in dòng tiến độ tối đa một lần mỗi 10 s mỗi lượt
_OFFER_LIST_MAX = 10  # lời hỏi nhận file: số file liệt kê tối đa, còn lại gộp một dòng

log = logging.getLogger(__name__)

# Bảng re-export trì hoãn (PEP 562): tránh nạp `teleport.app.node` / `cryptography` / `zeroconf`
# khi chỉ chạy `--version`, `--help` hoặc lệnh nhẹ.
_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "IpcClientError": ("teleport.app.ipc", "IpcClientError"),
    "IpcProtocolError": ("teleport.app.ipc", "IpcProtocolError"),
    "try_connect_ipc": ("teleport.app.ipc", "try_connect_ipc"),
    "DeviceOffline": ("teleport.app.node", "DeviceOffline"),
    "DeviceOnline": ("teleport.app.node", "DeviceOnline"),
    "Node": ("teleport.app.node", "Node"),
    "PathTooLongError": ("teleport.app.storage", "PathTooLongError"),
    "UnsafeReceiveDirError": ("teleport.app.storage", "UnsafeReceiveDirError"),
    "_TRANSFER_QUERY_RE": ("teleport.cli.commands", "_TRANSFER_QUERY_RE"),
    "_TRANSFER_STATE_LABELS": ("teleport.cli.commands", "_TRANSFER_STATE_LABELS"),
    "_cli_syntax_error": ("teleport.cli.commands", "_cli_syntax_error"),
    "_collect_cli_patterns": ("teleport.cli.commands", "_collect_cli_patterns"),
    "_dirs_match": ("teleport.cli.commands", "_dirs_match"),
    "_pending_to_dict": ("teleport.cli.commands", "_pending_to_dict"),
    "_remove_by_prefix": ("teleport.cli.commands", "_remove_by_prefix"),
    "_render_transfers_cancelled": ("teleport.cli.commands", "_render_transfers_cancelled"),
    "_render_transfers_list": ("teleport.cli.commands", "_render_transfers_list"),
    "_transfers_cancel_ipc": ("teleport.cli.commands", "_transfers_cancel_ipc"),
    "_transfers_list_ipc": ("teleport.cli.commands", "_transfers_list_ipc"),
    "cmd_chat_send": ("teleport.cli.commands", "cmd_chat_send"),
    "cmd_clipboard_push": ("teleport.cli.commands", "cmd_clipboard_push"),
    "cmd_daemon_pair_accept": ("teleport.cli.daemon", "cmd_daemon_pair_accept"),
    "cmd_daemon_pair_close": ("teleport.cli.daemon", "cmd_daemon_pair_close"),
    "cmd_daemon_pair_list": ("teleport.cli.daemon", "cmd_daemon_pair_list"),
    "cmd_daemon_pair_open": ("teleport.cli.daemon", "cmd_daemon_pair_open"),
    "cmd_daemon_pair_reject": ("teleport.cli.daemon", "cmd_daemon_pair_reject"),
    "cmd_daemon_run": ("teleport.cli.daemon", "cmd_daemon_run"),
    "cmd_daemon_status": ("teleport.cli.daemon", "cmd_daemon_status"),
    "cmd_sync_add": ("teleport.cli.sync", "cmd_sync_add"),
    "cmd_sync_list": ("teleport.cli.sync", "cmd_sync_list"),
    "cmd_sync_now": ("teleport.cli.sync", "cmd_sync_now"),
    "cmd_sync_remove": ("teleport.cli.sync", "cmd_sync_remove"),
    "cmd_guest": ("teleport.cli.commands", "cmd_guest"),
    "cmd_history_clear": ("teleport.cli.commands", "cmd_history_clear"),
    "cmd_history_list": ("teleport.cli.commands", "cmd_history_list"),
    "cmd_receipt_list": ("teleport.cli.commands", "cmd_receipt_list"),
    "cmd_receipt_verify": ("teleport.cli.commands", "cmd_receipt_verify"),
    "cmd_routing_add": ("teleport.cli.commands", "cmd_routing_add"),
    "cmd_routing_list": ("teleport.cli.commands", "cmd_routing_list"),
    "cmd_routing_remove": ("teleport.cli.commands", "cmd_routing_remove"),
    "cmd_routing_test": ("teleport.cli.commands", "cmd_routing_test"),
    "cmd_transfers_cancel": ("teleport.cli.commands", "cmd_transfers_cancel"),
    "cmd_transfers_list": ("teleport.cli.commands", "cmd_transfers_list"),
    "cmd_transfers_pause": ("teleport.cli.commands", "cmd_transfers_pause"),
    "cmd_transfers_resume": ("teleport.cli.commands", "cmd_transfers_resume"),
    "cmd_watch_add": ("teleport.cli.commands", "cmd_watch_add"),
    "cmd_watch_list": ("teleport.cli.commands", "cmd_watch_list"),
    "cmd_watch_remove": ("teleport.cli.commands", "cmd_watch_remove"),
    "run_guest": ("teleport.cli.commands", "run_guest"),
    "_NO_DEVICES": ("teleport.cli.list_cmd", "_NO_DEVICES"),
    "_fold": ("teleport.cli.list_cmd", "_fold"),
    "_list_main": ("teleport.cli.list_cmd", "_list_main"),
    "_render_list_output": ("teleport.cli.list_cmd", "_render_list_output"),
    "cmd_identity": ("teleport.cli.list_cmd", "cmd_identity"),
    "cmd_list": ("teleport.cli.list_cmd", "cmd_list"),
    "cmd_unpair": ("teleport.cli.list_cmd", "cmd_unpair"),
    "run_list": ("teleport.cli.list_cmd", "run_list"),
    "_ANY_HOST": ("teleport.cli.messages", "_ANY_HOST"),
    "_ASK_RECEIVE": ("teleport.cli.messages", "_ASK_RECEIVE"),
    "_CANCELLED": ("teleport.cli.messages", "_CANCELLED"),
    "_GLOB_CHARS": ("teleport.cli.messages", "_GLOB_CHARS"),
    "_HOTSPOT_HINT": ("teleport.cli.messages", "_HOTSPOT_HINT"),
    "_KEPT": ("teleport.cli.messages", "_KEPT"),
    "_MAX_RATE": ("teleport.cli.messages", "_MAX_RATE"),
    "_MAX_RATE_TEXT": ("teleport.cli.messages", "_MAX_RATE_TEXT"),
    "_NODE_LOCKED_HINT": ("teleport.cli.messages", "_NODE_LOCKED_HINT"),
    "_OS_LABELS": ("teleport.cli.messages", "_OS_LABELS"),
    "_PAIR_STDIN_CLOSED": ("teleport.cli.messages", "_PAIR_STDIN_CLOSED"),
    "_PAIRED": ("teleport.cli.messages", "_PAIRED"),
    "_PROMPT_HEADER_LISTEN": ("teleport.cli.messages", "_PROMPT_HEADER_LISTEN"),
    "_PROMPT_HEADER_PAIR": ("teleport.cli.messages", "_PROMPT_HEADER_PAIR"),
    "_RATE_RE": ("teleport.cli.messages", "_RATE_RE"),
    "_RATE_UNITS": ("teleport.cli.messages", "_RATE_UNITS"),
    "_RECEIVE_REJECTED": ("teleport.cli.messages", "_RECEIVE_REJECTED"),
    "_RECEIVE_SILENT": ("teleport.cli.messages", "_RECEIVE_SILENT"),
    "_RECONNECTING": ("teleport.cli.messages", "_RECONNECTING"),
    "_REJECTED": ("teleport.cli.messages", "_REJECTED"),
    "_REPLACEMENT": ("teleport.cli.messages", "_REPLACEMENT"),
    "_STDIN_CLOSED": ("teleport.cli.messages", "_STDIN_CLOSED"),
    "_STOPPING": ("teleport.cli.messages", "_STOPPING"),
    "_UNFINISHED": ("teleport.cli.messages", "_UNFINISHED"),
    "_candidates": ("teleport.cli.messages", "_candidates"),
    "_code_warning": ("teleport.cli.messages", "_code_warning"),
    "_config": ("teleport.cli.messages", "_config"),
    "_config_dir_error": ("teleport.cli.messages", "_config_dir_error"),
    "_cut": ("teleport.cli.messages", "_cut"),
    "_dir_label": ("teleport.cli.messages", "_dir_label"),
    "_drive_label": ("teleport.cli.messages", "_drive_label"),
    "_duplicate_error": ("teleport.cli.messages", "_duplicate_error"),
    "_emit_result": ("teleport.cli.messages", "_emit_result"),
    "_error_text": ("teleport.cli.messages", "_error_text"),
    "_file_at": ("teleport.cli.messages", "_file_at"),
    "_file_label": ("teleport.cli.messages", "_file_label"),
    "_json_line": ("teleport.cli.messages", "_json_line"),
    "_name_label": ("teleport.cli.messages", "_name_label"),
    "_no_discovery_message": ("teleport.cli.messages", "_no_discovery_message"),
    "_os_label": ("teleport.cli.messages", "_os_label"),
    "_Output": ("teleport.cli.messages", "_Output"),
    "_paired_label": ("teleport.cli.messages", "_paired_label"),
    "_peer_label": ("teleport.cli.messages", "_peer_label"),
    "_percent_tenths": ("teleport.cli.messages", "_percent_tenths"),
    "_print_event": ("teleport.cli.messages", "_print_event"),
    "_printable": ("teleport.cli.messages", "_printable"),
    "_prompt_lines": ("teleport.cli.messages", "_prompt_lines"),
    "_protocol_error": ("teleport.cli.messages", "_protocol_error"),
    "_receive_result": ("teleport.cli.messages", "_receive_result"),
    "_reconnect_unreachable_message": ("teleport.cli.messages", "_reconnect_unreachable_message"),
    "_rejected_no_answer": ("teleport.cli.messages", "_rejected_no_answer"),
    "_rejected_stopping": ("teleport.cli.messages", "_rejected_stopping"),
    "_send_result": ("teleport.cli.messages", "_send_result"),
    "_source_error": ("teleport.cli.messages", "_source_error"),
    "_stream_isatty": ("teleport.cli.messages", "_stream_isatty"),
    "_target": ("teleport.cli.messages", "_target"),
    "_trusted_lookup_error": ("teleport.cli.messages", "_trusted_lookup_error"),
    "_unreachable_data_message": ("teleport.cli.messages", "_unreachable_data_message"),
    "_unreachable_seen": ("teleport.cli.messages", "_unreachable_seen"),
    "_utc_now": ("teleport.cli.messages", "_utc_now"),
    "_valid_host": ("teleport.cli.messages", "_valid_host"),
    "_view_dict": ("teleport.cli.messages", "_view_dict"),
    "connect_failed_message": ("teleport.cli.messages", "connect_failed_message"),
    "outcome_message": ("teleport.cli.messages", "outcome_message"),
    "parse_rate": ("teleport.cli.messages", "parse_rate"),
    "receive_dir_error_message": ("teleport.cli.messages", "receive_dir_error_message"),
    "source_error_message": ("teleport.cli.messages", "source_error_message"),
    "transfer_result_message": ("teleport.cli.messages", "transfer_result_message"),
    "transfer_resumed_message": ("teleport.cli.messages", "transfer_resumed_message"),
    "_ADDRESS_LIKE_RE": ("teleport.cli.pair", "_ADDRESS_LIKE_RE"),
    "_BROWSE_POLL": ("teleport.cli.pair", "_BROWSE_POLL"),
    "_DOTTED_LIKE_RE": ("teleport.cli.pair", "_DOTTED_LIKE_RE"),
    "_FULL_ID_RE": ("teleport.cli.pair", "_FULL_ID_RE"),
    "_HIDDEN_LISTEN": ("teleport.cli.pair", "_HIDDEN_LISTEN"),
    "_HIDDEN_WARNING": ("teleport.cli.pair", "_HIDDEN_WARNING"),
    "_IP_HINT": ("teleport.cli.pair", "_IP_HINT"),
    "_PAIR_USAGE": ("teleport.cli.pair", "_PAIR_USAGE"),
    "_bad_address_message": ("teleport.cli.pair", "_bad_address_message"),
    "_browse": ("teleport.cli.pair", "_browse"),
    "_choose_device": ("teleport.cli.pair", "_choose_device"),
    "_feed_lines": ("teleport.cli.pair", "_feed_lines"),
    "_looks_like_address": ("teleport.cli.pair", "_looks_like_address"),
    "_pair_by_address": ("teleport.cli.pair", "_pair_by_address"),
    "_pair_by_name": ("teleport.cli.pair", "_pair_by_name"),
    "_pair_target": ("teleport.cli.pair", "_pair_target"),
    "_pair_with": ("teleport.cli.pair", "_pair_with"),
    "_PairState": ("teleport.cli.pair", "_PairState"),
    "_Prompter": ("teleport.cli.pair", "_Prompter"),
    "_same_name_key": ("teleport.cli.pair", "_same_name_key"),
    "_warn_same_name_peers": ("teleport.cli.pair", "_warn_same_name_peers"),
    "cmd_listen": ("teleport.cli.pair", "cmd_listen"),
    "cmd_pair": ("teleport.cli.pair", "cmd_pair"),
    "run_listen": ("teleport.cli.pair", "run_listen"),
    "run_pair": ("teleport.cli.pair", "run_pair"),
    "_add_node_options": ("teleport.cli.parser", "_add_node_options"),
    "_ipv4_type": ("teleport.cli.parser", "_ipv4_type"),
    "_port_type": ("teleport.cli.parser", "_port_type"),
    "_timeout_type": ("teleport.cli.parser", "_timeout_type"),
    "build_parser": ("teleport.cli.parser", "build_parser"),
    "_receive_main": ("teleport.cli.receive", "_receive_main"),
    "_ReceiveSession": ("teleport.cli.receive", "_ReceiveSession"),
    "cmd_receive": ("teleport.cli.receive", "cmd_receive"),
    "run_receive": ("teleport.cli.receive", "run_receive"),
    "_MAX_LINE_BYTES": ("teleport.cli.runtime", "_MAX_LINE_BYTES"),
    "_MAX_QUEUED_LINES": ("teleport.cli.runtime", "_MAX_QUEUED_LINES"),
    "_NO": ("teleport.cli.runtime", "_NO"),
    "_TTY_EOF_DELAY": ("teleport.cli.runtime", "_TTY_EOF_DELAY"),
    "_YES": ("teleport.cli.runtime", "_YES"),
    "Interrupts": ("teleport.cli.runtime", "Interrupts"),
    "Lines": ("teleport.cli.runtime", "Lines"),
    "RunFn": ("teleport.cli.runtime", "RunFn"),
    "StdinReader": ("teleport.cli.runtime", "StdinReader"),
    "TransferRunFn": ("teleport.cli.runtime", "TransferRunFn"),
    "_check_node_args": ("teleport.cli.runtime", "_check_node_args"),
    "_close_node": ("teleport.cli.runtime", "_close_node"),
    "_EventPrinter": ("teleport.cli.runtime", "_EventPrinter"),
    "_handle_ctrl_break": ("teleport.cli.runtime", "_handle_ctrl_break"),
    "_install_interrupts": ("teleport.cli.runtime", "_install_interrupts"),
    "_isatty": ("teleport.cli.runtime", "_isatty"),
    "_main": ("teleport.cli.runtime", "_main"),
    "_make_node": ("teleport.cli.runtime", "_make_node"),
    "_mdns_options": ("teleport.cli.runtime", "_mdns_options"),
    "_no_restore": ("teleport.cli.runtime", "_no_restore"),
    "_run_async": ("teleport.cli.runtime", "_run_async"),
    "_run_transfer_command": ("teleport.cli.runtime", "_run_transfer_command"),
    "_Session": ("teleport.cli.runtime", "_Session"),
    "_start": ("teleport.cli.runtime", "_start"),
    "_start_transfer_node": ("teleport.cli.runtime", "_start_transfer_node"),
    "_supervise": ("teleport.cli.runtime", "_supervise"),
    "_transfer_main": ("teleport.cli.runtime", "_transfer_main"),
    "_expand_sources": ("teleport.cli.send", "_expand_sources"),
    "_has_saved_address": ("teleport.cli.send", "_has_saved_address"),
    "_run_send_ipc": ("teleport.cli.send", "_run_send_ipc"),
    "_send_main": ("teleport.cli.send", "_send_main"),
    "_SendSession": ("teleport.cli.send", "_SendSession"),
    "_wait_connected": ("teleport.cli.send", "_wait_connected"),
    "cmd_send": ("teleport.cli.send", "cmd_send"),
    "run_send": ("teleport.cli.send", "run_send"),
    "_key_of": ("teleport.cli.transfer_ui", "_key_of"),
    "_terminal_width": ("teleport.cli.transfer_ui", "_terminal_width"),
    "_transfer_fields": ("teleport.cli.transfer_ui", "_transfer_fields"),
    "_TransferPrinter": ("teleport.cli.transfer_ui", "_TransferPrinter"),
    "offer_prompt_lines": ("teleport.cli.transfer_ui", "offer_prompt_lines"),
    "progress_line": ("teleport.cli.transfer_ui", "progress_line"),
    "display_filename": ("teleport.core.display", "display_filename"),
    "format_code": ("teleport.core.pairing_code", "format_code"),
    "IdentityError": ("teleport.trust.identity", "IdentityError"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    val = getattr(importlib.import_module(module_name), attr_name)
    globals()[name] = val
    return val


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY_EXPORTS))


def main(argv: list[str] | None = None) -> int:
    # Ép UTF-8 để tiếng Việt hiển thị đúng cả khi đầu ra bị chuyển hướng (pipe).
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raw = sys.argv[1:] if argv is None else argv
    if raw in (["--version"], ["-V"]):
        print(f"teleport {__version__}")
        raise SystemExit(0)
    logging.basicConfig(
        level=logging.WARNING, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s"
    )
    args = __getattr__("build_parser")().parse_args(argv)
    try:
        return int(args.handler(args))
    except Exception as e:
        id_mod = sys.modules.get("teleport.trust.identity")
        if id_mod is not None and isinstance(e, id_mod.IdentityError):
            # Lỗi người dùng tự xử lý được: in thông báo, không in traceback.
            print(f"Lỗi: {e}", file=sys.stderr)
            return 1
        raise
