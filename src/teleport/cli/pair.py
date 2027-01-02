"""Các lệnh ghép đôi và lắng nghe chờ ghép đôi của CLI (`listen`, `pair`)."""

from __future__ import annotations

import argparse
import asyncio
import functools
import re
import sys
import time
import unicodedata
from collections.abc import Sequence
from typing import TextIO

from teleport.app.devices import (
    AmbiguousDevice,
    DeviceNotFound,
    DeviceView,
    parse_manual_address,
    resolve_device,
)
from teleport.app.node import Node
from teleport.app.pairing import PairingFinished, PairingOutcome, PairingPrompt
from teleport.cli.messages import (
    _PAIR_STDIN_CLOSED,
    _PAIRED,
    _candidates,
    _code_warning,
    _emit_result,
    _error_text,
    _name_label,
    _Output,
    _prompt_lines,
)
from teleport.cli.runtime import (
    _NO,
    _YES,
    Lines,
    _EventPrinter,
    _make_node,
    _mdns_options,
    _run_async,
    _start,
)
from teleport.net.connection import DEFAULT_PORT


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


_BROWSE_POLL = 0.05


# Chuỗi “trông như địa chỉ”: chỉ gồm ký tự của IPv4/IPv6 và có “:”, hoặc chỉ gồm số và “.”.
_ADDRESS_LIKE_RE = re.compile(r"[0-9a-fA-F.:\[\]]*:[0-9a-fA-F.:\[\]]*")


_DOTTED_LIKE_RE = re.compile(r"[0-9.]*\.[0-9.]*")


_FULL_ID_RE = re.compile(r"[0-9a-f]{32}")


_IP_HINT = "teleport pair <ip[:cổng]>"


# Chế độ ẩn (mvp F10): `listen` in nguyên câu của màn hình “Chờ ghép đôi”; `receive`, `send` in dòng cảnh báo.
_HIDDEN_LISTEN = "Máy này đang ẩn nên máy kia không tự thấy. Hãy nhập IP của máy này ở máy kia."


_HIDDEN_WARNING = (
    "Cảnh báo: máy này đang ẩn (đã tắt “Cho máy chưa ghép đôi thấy máy này” trong cài đặt) nên không "
    "quảng bá trong mạng; máy đã ghép đôi tự kết nối được với máy này khi máy kia đang hiện, hoặc khi hai "
    "máy đã từng kết nối và địa chỉ không đổi."
)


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
        endpoint_str = f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"
        output.text(f"Đang kết nối tới {endpoint_str}…")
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
    import teleport.cli as _cli

    loop = asyncio.get_running_loop()
    deadline = loop.time() + _cli._PAIR_BROWSE_TIMEOUT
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


def cmd_listen(args: argparse.Namespace) -> int:
    code = _run_async(args, run_listen)
    if code is not None:
        return code
    output = _Output(sys.stdout, sys.stderr, args.json)
    output.text("Đã dừng.")
    output.event("stopped")
    return 0


def cmd_pair(args: argparse.Namespace) -> int:
    import teleport.cli as _cli

    state = _PairState()
    code = _run_async(args, functools.partial(_cli.run_pair, state=state))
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
