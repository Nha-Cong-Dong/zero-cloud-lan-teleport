"""Phía lắng nghe (`Listener`) và hàm kiểm tra đầu vào cho cổng TCP/TLS một cổng."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import ssl
import sys
from collections.abc import Awaitable, Callable, Iterable
from typing import TYPE_CHECKING, Self, cast

from teleport.core.admission import AdmissionGate, Refusal, Ticket
from teleport.core.framing import MAX_PAIRING_MESSAGE_SIZE, FramingError, encode_message
from teleport.core.links import format_host_port
from teleport.core.messages import (
    PROTOCOL_VERSION,
    ConnectionKind,
    ControlOpen,
    DataOpen,
    DataStreamOpen,
    Hello,
    MessageError,
    PairRequest,
    QuickDataOpen,
    QuickOpen,
    SwarmDataOpen,
    opening_kind,
    parse_message,
    to_dict,
)
from teleport.net import tls
from teleport.net.connection_types import (
    LISTENER_READER_LIMIT,
    PeerInfo,
    _abort,
    _configure_tcp_socket,
    _ssl_shutdown_timeout,
    _tune_data_transport,
    _write_chunks,
)
from teleport.net.stream import read_message
from teleport.trust.identity import Identity, InvalidCertificate, PeerCert, peer_cert_from_pem

if TYPE_CHECKING:
    from teleport.net.connection import Connection

log = logging.getLogger("teleport.net.connection")

_DEFAULT_PORT = 47474


class _Refused(Exception):
    """Từ chối một kết nối trong lúc mở đầu (chỉ dùng nội bộ, để ghi log lý do)."""


def _other_protocol(obj: dict) -> int | None:
    """`protocol` của một dict `hello` khác phiên bản của máy này; None nếu không phải trường hợp đó.

    Kiểm trên dict, trước `parse_message`, để `hello` của bản mới có trường lạ vẫn ra đúng lỗi phiên bản.
    """
    protocol = obj.get("protocol")
    if obj.get("type") == "hello" and type(protocol) is int and protocol != PROTOCOL_VERSION:
        return protocol
    return None


def _server_context(identity: Identity, trusted_certs: Iterable[str]) -> ssl.SSLContext:
    """Context phía server của cổng chung; PEM sai → ValueError hoặc `ssl.SSLError`."""
    pems = list(trusted_certs)
    for pem in pems:
        # `ssl` báo TypeError cho chuỗi không phải ASCII: đổi về ValueError cho đồng nhất.
        if not isinstance(pem, str) or not pem.isascii():
            raise ValueError("chứng chỉ tin cậy phải là chuỗi PEM ASCII")
    return tls.server_context(identity, pems, allow_anonymous=True)


def _pem_fingerprints(trusted_certs: Iterable[str]) -> list[str]:
    """Fingerprint của các PEM tin cậy đọc được; PEM sai bị bỏ qua (mất ưu tiên là chiều an toàn)."""
    result: list[str] = []
    for pem in trusted_certs:
        try:
            result.append(peer_cert_from_pem(pem).fingerprint)
        except InvalidCertificate:
            log.debug("bỏ qua một chứng chỉ tin cậy không đọc được khi cập nhật ưu tiên")
    return result


def _now() -> float:
    """Đồng hồ monotonic đưa vào `AdmissionGate` (giờ của loop đang chạy)."""
    return asyncio.get_running_loop().time()


def _check_hello(hello: object) -> Hello:
    if not isinstance(hello, Hello):
        raise ValueError("hello phải là Hello")
    if hello.protocol != PROTOCOL_VERSION:
        raise ValueError(f"hello.protocol phải là {PROTOCOL_VERSION}")
    return hello


def _check_port(port: object, lo: int) -> int:
    if type(port) is not int or not lo <= port <= 65535:
        raise ValueError(f"port phải là số nguyên {lo}–65535")
    return port


def _check_ipv4(value: object, field: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """IPv4 hoặc IPv6 viết chuẩn (hỗ trợ `%scope_id` cho IPv6 link-local)."""
    if not isinstance(value, str):
        raise ValueError(f"{field} phải là chuỗi IPv4 hoặc IPv6")
    ip_part = value.split("%", 1)[0]
    scope = value.split("%", 1)[1] if "%" in value else None
    try:
        ip = ipaddress.ip_address(ip_part)
    except ValueError as e:
        raise ValueError(f"{field} phải là IPv4 hoặc IPv6 viết chuẩn: {value!r}") from e
    if str(ip) != ip_part:
        raise ValueError(f"{field} phải là IPv4 hoặc IPv6 viết chuẩn: {value!r}")
    if isinstance(ip, ipaddress.IPv4Address):
        if scope is not None:
            raise ValueError(f"{field}: địa chỉ IPv4 không có scope_id: {value!r}")
        return ip
    if ip.ipv4_mapped is not None:
        raise ValueError(f"{field}: không dùng IPv4-mapped IPv6: {value!r}")
    if scope is not None and (not scope or not ip.is_link_local):
        raise ValueError(f"{field}: scope_id chỉ hợp lệ với IPv6 link-local: {value!r}")
    return ip


class Listener:
    """Lắng nghe trên một cổng, nhận kết nối ghép đôi, điều khiển và dữ liệu (protocol mục 2).

    Mỗi kết nối hợp lệ được giao cho `on_connection(conn)`; tầng trên phân nhánh theo
    `conn.kind`. Khi coroutine đó kết thúc (trả về, raise hay bị hủy), Listener đóng kết
    nối: kết nối ghép đôi và điều khiển được đóng gọn (`close`); kết nối dữ liệu chưa
    đóng thì bị cắt (`abort`), vì handler kết thúc mà chưa đóng là bỏ dở. Handler phải
    sống suốt thời gian dùng kết nối; muốn đóng gọn kết nối dữ liệu thì tự gọi
    `conn.close()` trong handler. Dùng một lần: `start()`, rồi `close()`.

    Mỗi kết nối TCP mới qua `AdmissionGate.admit` trước mọi `await`; bị từ chối thì
    `transport.abort()` trước TLS (protocol mục 2.3). IP được ưu tiên khi có kết nối điều
    khiển vào đã qua kiểm `is_trusted`, hoặc khi node báo kết nối điều khiển ra thành
    công (`note_outgoing_control`); mất ưu tiên khi các kết nối từ IP đó dùng pool ưu
    tiên mà không bắt tay xong bằng chứng chỉ còn tin cậy vượt ngân sách lỗi (hạ ưu tiên).
    Kết nối dữ liệu được hoàn token như kết nối điều khiển, nhưng không cấp và không giữ
    ưu tiên. `net` chỉ kiểm phần của nó với `data_open` (chứng chỉ client còn tin cậy lúc
    nhận, CN khớp `hello`, message đúng luật, đúng loại); các kiểm tra theo lượt truyền
    (protocol mục 4.1) là việc của tầng trên, làm trước `await` đầu tiên của handler.
    """

    def __init__(
        self,
        identity: Identity,
        hello: Hello,
        trusted_certs: Iterable[str],
        is_trusted: Callable[[str], bool],
        on_connection: Callable[[Connection], Awaitable[None]],
        *,
        allow_anonymous: Callable[[str], bool] | None = None,
    ) -> None:
        """`hello` lệch danh tính hoặc khác phiên bản giao thức → ValueError; PEM sai → lỗi của `ssl`.

        `trusted_certs`: PEM của thiết bị tin cậy (`TrustStore.cert_pems()`);
        `is_trusted(fingerprint)`: thiết bị còn tin cậy không (`TrustStore.is_trusted`),
        kiểm lại lúc nhận `control_open` hay `data_open`, không có `await` nào từ lần kiểm
        đó tới phần đồng bộ đầu tiên của `on_connection`. Chỉ khi trả đúng `True` mới tính
        là còn tin cậy; giá trị khác (kể cả giá trị “truthy” như `1`) hoặc raise → coi như
        không tin cậy.

        `allow_anonymous(ip)` (chế độ ẩn, protocol mục 2.3): gọi đồng bộ ngay sau bắt tay TLS với
        mọi kết nối không có chứng chỉ client còn tin cậy, trước khi gửi `hello`. Không trả đúng
        `True` (hoặc raise) → cắt kết nối, không gửi byte ứng dụng nào. None → luôn cho.
        """
        _check_hello(hello)
        if allow_anonymous is not None and not callable(allow_anonymous):
            raise TypeError("allow_anonymous phải là None hoặc hàm")
        if hello.device_id != identity.device_id:
            raise ValueError("hello.device_id phải là device_id của danh tính này")
        self._identity = identity
        self._ctx = _server_context(identity, trusted_certs)
        self._hello_frame = encode_message(to_dict(hello))
        self._is_trusted = is_trusted
        self._allow_anonymous = allow_anonymous
        self._on_connection = on_connection
        self._server: asyncio.Server | None = None
        self._extra_servers: list[asyncio.Server] = []
        self._port: int | None = None
        self._starting = False
        self._closed = False
        self._close_done: asyncio.Event | None = None
        # Task của mọi kết nối (đang mở đầu hoặc đã giao), kèm writer để abort khi đóng.
        self._tasks: dict[asyncio.Task, asyncio.StreamWriter] = {}
        self._connections: set[Connection] = set()
        self._gate = AdmissionGate()

    async def start(self, host: str = "0.0.0.0", port: int = _DEFAULT_PORT) -> int:
        """Bắt đầu lắng nghe; trả về cổng thật (`port=0` để hệ điều hành chọn).

        `host` phải là IPv4 hoặc IPv6 viết chuẩn; khi `host == "0.0.0.0"`, ngoài socket IPv4 sẽ
        tự động mở thêm socket IPv6 (`::`, `IPV6_V6ONLY=1`) trên cùng cổng nếu hệ điều hành hỗ
        trợ IPv6. `port` 0–65535 → ValueError. Cổng bận → OSError.
        Gọi lần hai, hoặc sau `close()` → RuntimeError.
        """
        _check_ipv4(host, "host")
        _check_port(port, 0)
        if self._starting or self._closed:
            raise RuntimeError("Listener chỉ start được một lần")
        self._starting = True
        try:
            # start_serving=False: bind xong là trả về ngay, không có `await` nào giữa lúc bind
            # và lúc có tham chiếu tới server (bị hủy ở đó thì server rò, cổng mở tới hết tiến trình).
            server = await asyncio.start_server(
                self._handle, host, port, start_serving=False, limit=LISTENER_READER_LIMIT
            )
        except BaseException:
            self._starting = False  # cho phép thử lại (ví dụ với cổng khác)
            raise
        self._server = server  # close() chạy song song từ đây cũng đóng được cổng
        actual_port = server.sockets[0].getsockname()[1]
        v6_server: asyncio.Server | None = None
        if host == "0.0.0.0" and socket.has_ipv6:
            v6_sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            try:
                if sys.platform != "win32":
                    v6_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                v6_sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                v6_sock.bind(("::", actual_port))
                v6_server = await asyncio.start_server(
                    self._handle, sock=v6_sock, start_serving=False, limit=LISTENER_READER_LIMIT
                )
                self._extra_servers.append(v6_server)
            except OSError as e:
                v6_sock.close()
                log.debug("không mở thêm socket IPv6 [::]:%d (%s); tiếp tục IPv4", actual_port, e)
        try:
            if self._closed:  # close() chạy trong lúc đang mở cổng
                raise RuntimeError("Listener đã đóng")
            await server.start_serving()
            if v6_server is not None:
                await v6_server.start_serving()
            if self._closed:
                raise RuntimeError("Listener đã đóng")
        except BaseException:
            server.close()
            for extra in self._extra_servers:
                extra.close()
            if not self._closed:
                self._server = None
                self._extra_servers.clear()
                self._starting = False  # cho phép thử lại
            raise
        self._port = actual_port
        log.debug("lắng nghe trên %s", format_host_port(host, self._port))
        return self._port

    @property
    def port(self) -> int | None:
        """Cổng đang lắng nghe; None trước `start()`."""
        return self._port

    @property
    def opening_count(self) -> int:
        """Số kết nối đang mở đầu (chưa biết loại), cả hai pool."""
        return self._gate.opening_count

    @property
    def refusals(self) -> dict[Refusal, int]:
        """Số kết nối bị từ chối trước TLS, theo lý do (bản sao; chẩn đoán, test, đo)."""
        return self._gate.refusals

    def is_priority(self, ip: str) -> bool:
        """Kết nối mới từ `ip` có vào pool ưu tiên không (chẩn đoán, test). `ip` sai → ValueError."""
        return self._gate.is_priority(ip, _now())

    def note_outgoing_control(self, ip: str, fingerprint: str) -> int:
        """Node vừa mở xong kết nối điều khiển **ra** tới `ip` (thiết bị `fingerprint`).

        Chứng chỉ server đã được kiểm trong bắt tay (`open_control`), nên `ip` được ưu tiên
        như khi có kết nối điều khiển vào: tới khi `release_outgoing_control(handle)`, rồi
        thêm `PRIORITY_TTL`. Gọi đồng bộ ngay khi `open_control` trả về (không `await` ở
        giữa), trong loop đang chạy. Trả handle; 0 nghĩa là không cấp (IP đang bị hạ ưu
        tiên, hoặc bảng ưu tiên đầy). `ip` / `fingerprint` sai → ValueError.
        """
        handle = self._gate.control_opened(ip, fingerprint, _now())
        if handle == 0:
            log.debug(
                "%s: không cấp ưu tiên (bị hạ ưu tiên, hết ngân sách/trần IP thiết bị hoặc bảng đầy)", ip
            )
        return handle

    def release_outgoing_control(self, handle: int) -> None:
        """Kết nối ra của `handle` đã kết thúc; gọi lại, hay handle 0: không làm gì."""
        self._gate.control_closed(handle, _now())

    @property
    def connection_count(self) -> int:
        """Số kết nối đã giao cho `on_connection` mà chưa đóng."""
        return len(self._connections)

    def set_hello(self, hello: Hello) -> None:
        """Thay `hello` gửi cho các kết nối từ giờ (máy này đổi tên); đồng bộ.

        Kiểm như `__init__`: lệch danh tính hoặc khác phiên bản giao thức → ValueError (giữ bản
        cũ). Kết nối đang bắt tay có thể nhận bản cũ hay bản mới; kết nối đã mở giữ bản đã gửi.
        """
        _check_hello(hello)
        if hello.device_id != self._identity.device_id:
            raise ValueError("hello.device_id phải là device_id của danh tính này")
        self._hello_frame = encode_message(to_dict(hello))

    def update_trusted(self, trusted_certs: Iterable[str]) -> None:
        """Thay danh sách tin cậy: mọi kết nối mới từ giờ dùng context mới; cổng không đổi.

        Dựng context mới trước rồi mới thay: lỗi (`ssl.SSLError`, ValueError) thì giữ
        context cũ và raise. Không đụng tới kết nối đang mở. Trước khi dựng context, IP của
        thiết bị không còn trong danh sách mất ưu tiên ngay (kể cả khi kết nối của nó còn
        sống, và kể cả khi dựng context lỗi). Sau `close()` thì không làm gì.
        """
        if self._closed:
            return
        pems = list(trusted_certs)
        self._gate.retain_trusted(_pem_fingerprints(pems))
        ctx = _server_context(self._identity, pems)
        self._ctx = ctx

    async def close(self) -> None:
        """Ngừng nhận, hủy mọi kết nối (handler của `app` nhận CancelledError), chờ có giới hạn.

        Kết nối dữ liệu đã giao bị cắt ngay (abort) trước khi hủy task, nên không có lần
        đóng gọn nào kéo tới `DRAIN_TIMEOUT`; handler đang đọc hay ghi trên đó nhận
        CancelledError hoặc ConnectionLostError. Kết nối ghép đôi và điều khiển được đóng
        gọn như thường (`CLOSE_TIMEOUT`). Gọi nhiều lần không lỗi; lời gọi đồng thời chờ
        lời gọi đầu.
        """
        import teleport.net.connection as _conn

        if self._close_done is not None:
            await self._close_done.wait()
            return
        self._closed = True
        self._close_done = asyncio.Event()
        close_timeout = _conn.CLOSE_TIMEOUT
        try:
            if self._server is not None:
                self._server.close()
            for extra in self._extra_servers:
                extra.close()
            for delivered in list(self._connections):
                if delivered.kind in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA):
                    delivered.abort()  # không đóng gọn: không chờ tới DRAIN_TIMEOUT
            tasks = dict(self._tasks)
            for task in tasks:
                task.cancel()
            if tasks:
                _, pending = await asyncio.wait(set(tasks), timeout=close_timeout + 1)
                by_writer = {conn._writer: conn for conn in self._connections}
                for task in pending:
                    log.warning("kết nối %s không dừng sau khi hủy, abort", task.get_name())
                    conn = by_writer.get(tasks[task])
                    if conn is None:
                        _abort(tasks[task])  # còn đang mở đầu
                    else:
                        # Qua Connection để `ControlChannel.run` (nếu có) báo LOCAL, không PEER_CLOSED.
                        conn._close_called = True
                        conn._abort()
            all_servers = [s for s in (self._server, *self._extra_servers) if s is not None]
            if all_servers:
                # Từ Python 3.12.1, wait_closed chờ mọi kết nối đóng: phải có giới hạn.
                try:
                    async with asyncio.timeout(close_timeout):
                        for srv in all_servers:
                            await srv.wait_closed()
                except TimeoutError:
                    log.warning("server chưa đóng hết kết nối sau %.1f s", close_timeout)
        finally:
            self._close_done.set()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()

    # ---- Một kết nối -----------------------------------------------------------------------

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # Không được có điểm dừng (await thật) nào trước `start_tls` (trong `_handshake`):
        # ClientHello tới trước khi start_tls tạm dừng đọc có thể rơi vào bộ đệm StreamReader
        # cũ và làm bắt tay treo (Python < 3.14). Các `await` trước đó không dừng thật.
        # Sau `start_tls`, `reader` vẫn giữ transport TCP gốc (asyncio chỉ thay transport của
        # writer): khi bộ đệm đầy, nó tạm dừng đọc ngay trên socket, nên backpressure của kết
        # nối dữ liệu phía server vẫn chạy (đo ở test backpressure phía Listener).
        import teleport.net.connection as _conn

        peername = writer.get_extra_info("peername")
        ip, port = (peername[0], peername[1]) if isinstance(peername, tuple) else ("", 0)
        scope_id = peername[3] if isinstance(peername, tuple) and len(peername) >= 4 else 0
        peer_addr = ip
        if isinstance(ip, str) and ":" in ip:
            base_ip = ip.split("%", 1)[0]
            try:
                parsed_peer = ipaddress.IPv6Address(base_ip)
                if parsed_peer.ipv4_mapped is not None:
                    ip = str(parsed_peer.ipv4_mapped)
                    peer_addr = ip
                elif parsed_peer.is_link_local and scope_id and "%" not in ip:
                    # Giữ `%scope_id` cho link-local trên Linux/macOS để mở kết nối dữ liệu ngược lại.
                    peer_addr = f"{base_ip}%{scope_id}"
            except ValueError:
                pass
        task = asyncio.current_task()
        assert task is not None
        task.set_name(f"{_conn._TASK_NAME} {format_host_port(peer_addr, port)}")
        if self._closed:
            _abort(writer)
            return
        try:
            decision = self._gate.admit(ip, _now())
        except ValueError:  # peername không phải địa chỉ IP
            log.debug("địa chỉ máy kia không hợp lệ (%.60r), đóng ngay", peername)
            _abort(writer)
            return
        if not isinstance(decision, Ticket):
            # DEBUG: lũ kết nối không được làm ngập log; số đếm ở `refusals`.
            log.debug("%s: từ chối trước TLS (%s)", ip, decision.value)
            _abort(writer)
            return
        # Vé cấp ngay trước try/finally: mọi đường ra đều trả chỗ (finish gọi lại không sao).
        ticket = decision
        try:
            self._tasks[task] = writer
            await self._serve(reader, writer, ticket, port, peer_address=peer_addr)
        finally:
            self._tasks.pop(task, None)
            self._gate.finish(ticket, _now())

    async def _serve(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        ticket: Ticket,
        port: int,
        *,
        peer_address: str | None = None,
    ) -> None:
        """Mở đầu kết nối rồi giao cho `on_connection`; luôn đóng kết nối khi xong.

        Vé được trả lúc giao kết nối (đã biết loại), và lần nữa trong `_handle`. Chỉ kết
        nối điều khiển vào mới cấp ưu tiên cho IP; kết nối dữ liệu thì không. Khi handler
        kết thúc: kết nối ghép đôi và điều khiển được đóng gọn; kết nối dữ liệu chưa đóng
        thì bị cắt (handler đã tự gọi `close()` thì chỉ chờ lần đóng đó xong).
        """
        import teleport.net.connection as _conn

        ip = ticket.ip
        conn: Connection | None = None
        handle = 0  # kết nối điều khiển vào: handle ưu tiên của gate
        try:
            try:
                async with asyncio.timeout(_conn.OPENING_TIMEOUT):
                    kind, cert, hello, opening = await self._handshake(reader, writer, ticket)
            except _Refused as e:
                log.debug("%s: từ chối kết nối: %s", ip, e)
                return
            except TimeoutError:
                log.debug("%s: hết giờ mở đầu kết nối", ip)
                return
            except (OSError, FramingError, MessageError, InvalidCertificate) as e:
                log.debug("%s: từ chối kết nối: %s", ip, type(e).__name__)
                return
            except Exception:
                log.exception("lỗi không mong đợi khi mở đầu kết nối từ %s", ip)
                return

            # Giao kết nối. Không có await nào giữa lần gọi is_trusted (trong _handshake) và
            # on_connection: app ghi nhận được kết nối trước khi lệnh hủy ghép đôi nào chạy xen.
            loop = asyncio.get_running_loop()
            self._gate.finish(ticket, loop.time())
            if kind in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA):
                _tune_data_transport(writer)
            conn = _conn.Connection(
                kind=kind,
                peer=PeerInfo(address=peer_address or ip, port=port, hello=hello, cert=cert),
                is_server=True,
                opening=opening,
                opened_at=loop.time(),
                reader=reader,
                writer=writer,
            )
            self._connections.add(conn)
            if kind is ConnectionKind.CONTROL:
                assert cert is not None
                # Cùng khối đồng bộ với lần kiểm is_trusted: IP vừa chứng minh bằng mTLS.
                handle = self._gate.control_opened(ip, cert.fingerprint, loop.time())
                if handle == 0:
                    log.debug(
                        "%s: không cấp ưu tiên (bị hạ ưu tiên, hết ngân sách/trần IP thiết bị hoặc bảng đầy)",
                        ip,
                    )
            try:
                await self._on_connection(conn)
            except Exception:
                log.exception("on_connection raise với %r", conn)
            else:
                if conn.kind in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA) and not conn.closed:
                    log.debug("%r: handler trả về mà kết nối dữ liệu chưa đóng, cắt", conn)
        finally:
            if handle:
                self._gate.control_closed(handle, _now())
            if conn is None:
                _abort(writer)  # từ chối: không đóng gọn, kẻ tấn công không giữ được socket
            else:
                try:
                    if conn.kind in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA) and not conn.closed:
                        # Handler kết thúc (trả về, raise hay bị hủy) mà chưa đóng: bỏ dở → cắt,
                        # không đóng gọn (protocol mục 2.3, 4.1), không để socket sống tới DRAIN_TIMEOUT.
                        conn.abort()
                    await conn.close()  # kết nối dữ liệu đã đóng: chỉ chờ lần đóng đang chạy xong
                finally:
                    self._connections.discard(conn)

    async def _handshake(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, ticket: Ticket
    ) -> tuple[
        ConnectionKind,
        PeerCert | None,
        Hello,
        PairRequest | ControlOpen | DataOpen | DataStreamOpen | SwarmDataOpen | QuickOpen | QuickDataOpen,
    ]:
        """Bắt tay TLS, trao `hello`, đọc message mở đầu.

        Kết nối không có chứng chỉ client còn tin cậy (ẩn danh, hay chứng chỉ vừa thôi tin cậy):
        hỏi `allow_anonymous` trước khi gửi `hello`, không có `await` ở giữa. Với `control_open`
        và `data_open`, kiểm lại `is_trusted` sau khi đọc message mở đầu (context bắt tay có thể
        đã cũ); đây là lần kiểm cuối trước khi `_serve` giao kết nối, không có `await` nào ở
        giữa. Từ chối → `_Refused`, hoặc lỗi I/O / khung / message bay ra nguyên trạng.
        """
        import teleport.net.connection as _conn

        # Await đầu tiên của kết nối (xem _handle). Context hiện tại lúc gọi. Chưa biết loại
        # kết nối, nên hạn tắt TLS phải đủ cho lần đóng gọn dài nhất (kết nối dữ liệu).
        await writer.start_tls(self._ctx, ssl_shutdown_timeout=_ssl_shutdown_timeout(None))
        _configure_tcp_socket(writer.get_extra_info("socket"))

        ssl_object = writer.get_extra_info("ssl_object")
        der = ssl_object.getpeercert(binary_form=True) if ssl_object is not None else None
        cert: PeerCert | None = None
        if der is not None:
            cert = _conn.peer_cert_from_der(der)
            # Máy kia đã ký CertificateVerify bằng khóa riêng của một chứng chỉ mà context chấp
            # nhận; context có thể cũ (vừa hủy ghép đôi) nên kiểm lại danh sách hiện tại. Còn tin
            # cậy thì lần bắt tay này không tiêu ngân sách tốc độ, và vé ưu tiên không tính là
            # một lần lỗi của IP (protocol mục 2.3).
            if self._still_trusted(cert.fingerprint):
                self._gate.trusted(ticket, _now())
            elif not self._anonymous_allowed(ticket.ip):
                raise _Refused("máy đang ẩn")
        else:
            # Chế độ ẩn: hỏi trước `gate.anonymous` (token đã trừ ở `admit`, nên từ chối ở đây
            # không lách được giới hạn tốc độ) và trước khi ghi `hello`.
            if not self._anonymous_allowed(ticket.ip):
                raise _Refused("máy đang ẩn")
            if not self._gate.anonymous(ticket, _now()):
                raise _Refused("quá giới hạn kết nối ẩn danh")

        # Trước message mở đầu, server không gửi gì ngoài hello (protocol mục 2.1).
        await _write_chunks(writer, self._hello_frame)

        obj = await read_message(reader, MAX_PAIRING_MESSAGE_SIZE)
        if obj is None:
            raise _Refused("EOF trước hello")
        peer_protocol = _other_protocol(obj)
        if peer_protocol is not None:
            shown = peer_protocol if 0 <= peer_protocol < 1_000_000 else "?"
            log.info("%s: khác phiên bản giao thức (protocol %s), đóng", ticket.ip, shown)
            raise _Refused("khác phiên bản giao thức")
        hello = parse_message(obj)
        if not isinstance(hello, Hello):
            raise _Refused(f"message đầu là {hello.TYPE}, không phải hello")
        if cert is not None and cert.device_id != hello.device_id:
            raise _Refused("CN của chứng chỉ khác hello.device_id")

        obj = await read_message(reader, MAX_PAIRING_MESSAGE_SIZE)
        if obj is None:
            raise _Refused("EOF trước message mở đầu")
        opening = parse_message(obj)
        kind = opening_kind(opening, has_client_cert=cert is not None)
        if kind in (ConnectionKind.CONTROL, ConnectionKind.DATA):
            assert cert is not None
            # Bắt tay có thể đã dùng context cũ, trước khi máy này bị hủy ghép đôi (protocol mục 7).
            if not self._still_trusted(cert.fingerprint):
                raise _Refused(f"{cert.fingerprint} không còn trong danh sách tin cậy")
        return (
            kind,
            cert,
            hello,
            cast(
                PairRequest
                | ControlOpen
                | DataOpen
                | DataStreamOpen
                | SwarmDataOpen
                | QuickOpen
                | QuickDataOpen,
                opening,
            ),
        )

    def _anonymous_allowed(self, ip: str) -> bool:
        """`allow_anonymous(ip)` là đúng `True`; None → True; raise → False (log DEBUG, tránh ngập log)."""
        allow = self._allow_anonymous
        if allow is None:
            return True
        try:
            return allow(ip) is True
        except Exception as e:
            log.debug("%s: allow_anonymous raise (%s), từ chối", ip, type(e).__name__)
            return False

    def _still_trusted(self, fingerprint: str) -> bool:
        try:
            return self._is_trusted(fingerprint) is True
        except Exception:
            log.exception("is_trusted raise, coi như không tin cậy")
            return False
