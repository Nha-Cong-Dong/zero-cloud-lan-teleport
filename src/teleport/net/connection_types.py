"""Ngoại lệ, kiểu dữ liệu, kiểm tra tham số và hàm đệm TCP/TLS cấp thấp cho `teleport.net.connection`."""

from __future__ import annotations

import asyncio
import logging
import math
import socket
import ssl
import sys
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TypeVar, overload

from teleport.core.blocks import MAX_FILE_SIZE, BlockHeader, StreamBlockHeader, SwarmBlockHeader
from teleport.core.framing import MAX_PAIRING_MESSAGE_SIZE
from teleport.core.messages import ConnectionKind, Hello
from teleport.trust.identity import PeerCert

log = logging.getLogger("teleport.net.connection")

# Móc giới hạn tốc độ của `write_raw` / `write_block`: nhận số byte n của đoạn payload sắp
# ghi, luôn 1 ≤ n ≤ `_SEND_CHUNK` (đoạn 64 KiB của protocol §4.2, nên bên gọi dùng được
# `TokenBucket` có burst 64 KiB). Được gọi trong lúc giữ khóa gửi, trước khi byte của đoạn
# đó tới writer; header khung không tính.
BeforeChunk = Callable[[int], Awaitable[None]]
OnBytes = Callable[[int], None]

DATA_READER_LIMIT = 512 * 1024
LISTENER_READER_LIMIT = 512 * 1024
DATA_WRITE_HIGH = 1024 * 1024
DATA_WRITE_LOW = 256 * 1024


class ValidatedFileSizes(Sequence[int]):
    """Danh sách kích thước file đã kiểm sẵn một lần để tránh kiểm lại O(N) ở từng khối dữ liệu."""

    __slots__ = ("_sizes",)

    def __init__(self, file_sizes: Sequence[int]) -> None:
        if isinstance(file_sizes, (str, bytes, bytearray)) or not isinstance(file_sizes, Sequence):
            raise ValueError("file_sizes phải là danh sách kích thước file")
        sizes = tuple(file_sizes)
        if not sizes:
            raise ValueError("file_sizes không được rỗng")
        for s in sizes:
            if type(s) is not int or not 0 <= s <= MAX_FILE_SIZE:
                raise ValueError(f"size phải là số nguyên 0…{MAX_FILE_SIZE}")
        self._sizes = sizes

    @property
    def sizes(self) -> tuple[int, ...]:
        return self._sizes

    @overload
    def __getitem__(self, index: int) -> int: ...

    @overload
    def __getitem__(self, index: slice) -> Sequence[int]: ...

    def __getitem__(self, index: int | slice) -> int | Sequence[int]:
        return self._sizes[index]

    def __len__(self) -> int:
        return len(self._sizes)


_TCP_KEEPALIVE_IDLE_S = 10
_TCP_KEEPALIVE_INTVL_S = 3
_TCP_KEEPALIVE_CNT = 3

_DISCARD_HOOK = "_teleport_discard_after_close_notify"  # đánh dấu trên SSLProtocol: đã cài móc
_ORIG_STREAM_WRITER_DRAIN = asyncio.StreamWriter.drain
_H = TypeVar("_H", BlockHeader, SwarmBlockHeader, StreamBlockHeader)


class ConnectError(Exception):
    """Mở kết nối thất bại. `address`: IPv4 dạng chấm của lần thử gây lỗi (None nếu không gắn địa chỉ).

    `str(e)` chỉ để ghi log; `app` ánh xạ **lớp** ngoại lệ sang thông báo của mvp mục 8.
    """

    def __init__(self, message: str, *, address: str | None = None) -> None:
        super().__init__(message)
        self.address = address


class Unreachable(ConnectError):
    """Lỗi TCP/TLS, hết giờ, hoặc máy kia không nói giao thức Teleport (“Thấy nhưng không kết nối được”)."""


class Rejected(ConnectError):
    """Bắt tay TLS xong rồi mới thấy EOF / lỗi SSL / reset, trước khi có `hello` (“X từ chối kết nối”)."""


class IdentityMismatch(ConnectError):
    """Chứng chỉ server khác chứng chỉ đã lưu hay không hợp lệ, hoặc CN ≠ `hello.device_id`.

    Thông báo: “Danh tính thay đổi”.

    Khác chứng chỉ đã lưu: hỏng ngay trong bắt tay (kết nối điều khiển và kết nối dữ
    liệu), hoặc sai fingerprint sau bắt tay. `actual_fingerprint`: fingerprint chứng chỉ
    server đã đưa; None khi bắt tay hỏng (không lấy được chứng chỉ của máy kia).
    """

    def __init__(
        self, message: str, *, address: str | None = None, actual_fingerprint: str | None = None
    ) -> None:
        super().__init__(message, address=address)
        self.actual_fingerprint = actual_fingerprint


class VersionMismatch(ConnectError):
    """`hello` của server có `protocol` khác phiên bản của máy này (“Khác phiên bản giao thức”)."""

    def __init__(self, message: str, *, address: str | None = None, peer_protocol: int) -> None:
        super().__init__(message, address=address)
        self.peer_protocol = peer_protocol


class ConnectionLostError(Exception):
    """Kết nối đã mở bị đứt hoặc đã đóng.

    Lỗi socket/TLS, drain quá DRAIN_TIMEOUT, dùng sau `close()` hay `abort()`, máy kia
    đóng giữa một khung của kết nối dữ liệu, hoặc hết hạn chờ đọc (`IdleTimeout`).
    """


class IdleTimeout(ConnectionLostError):
    """Kết nối dữ liệu: đang chờ đọc mà không nhận được byte nào trong `idle_timeout` (protocol §2.3).

    Khi lỗi này bay ra, kết nối đã bị cắt (`closed` là True). Chỉ kế thừa
    ConnectionLostError, **không** kế thừa TimeoutError / OSError, để `except OSError`
    không nuốt mất nó.
    """


class CloseReason(StrEnum):
    """Vì sao `ControlChannel.run` kết thúc."""

    PEER_CLOSED = "peer_closed"  # EOF gọn ở ranh giới message
    KEEPALIVE = "keepalive"  # không nhận byte nào trong dead_after
    CONNECTION_LOST = "connection_lost"  # lỗi socket/TLS, gửi không tiến triển DRAIN_TIMEOUT
    PROTOCOL_ERROR = "protocol_error"  # FramingError, MessageError (trừ UnknownMessageType), sai loại
    LOCAL = "local"  # máy này gọi conn.close() (hoặc Listener.close())


# Lỗi càng đứng trước càng nên báo người dùng: sai danh tính là dấu hiệu giả mạo, bị
# từ chối nghĩa là máy kia đã thấy máy này, còn không kết nối được là ít thông tin nhất.
_ERROR_RANK: tuple[type[ConnectError], ...] = (IdentityMismatch, Rejected, VersionMismatch, Unreachable)


def most_relevant_error(errors: Iterable[ConnectError]) -> ConnectError:
    """Lỗi nên báo người dùng khi mọi địa chỉ đều thất bại.

    IdentityMismatch > Rejected > VersionMismatch > Unreachable; cùng mức thì lấy lỗi
    đứng trước. Rỗng → ValueError.
    """

    def rank(item: tuple[int, ConnectError]) -> tuple[int, int]:
        index, error = item
        for level, cls in enumerate(_ERROR_RANK):
            if isinstance(error, cls):
                return level, index
        return len(_ERROR_RANK), index

    items = list(enumerate(errors))
    if not items:
        raise ValueError("cần ít nhất một lỗi")
    return min(items, key=rank)[1]


@dataclass(frozen=True, slots=True)
class PeerInfo:
    """Máy ở đầu kia của một kết nối."""

    address: str  # IPv4 dạng chấm của máy kia
    port: int  # cổng TCP phía máy kia
    hello: Hello  # hello máy kia đã gửi, đã kiểm
    # Chứng chỉ TLS máy kia, đã qua peer_cert_from_der; None chỉ ở phía server của kết
    # nối ghép đôi (client ẩn danh).
    cert: PeerCert | None

    @property
    def fingerprint(self) -> str | None:
        return None if self.cert is None else self.cert.fingerprint


def _configure_tcp_socket(sock: object, *, enable_keepalive: bool = True) -> None:
    """Bật TCP_NODELAY và TCP keepalive cấp OS cho socket/TransportSocket TCP thật."""
    if sock is None:
        return
    setsockopt = getattr(sock, "setsockopt", None)
    if not callable(setsockopt):
        return
    try:
        setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        log.debug("không đặt được TCP_NODELAY", exc_info=True)
    if not enable_keepalive:
        return
    try:
        setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        if sys.platform == "win32":
            ioctl_code = getattr(socket, "SIO_KEEPALIVE_VALS", None)
            raw = getattr(sock, "_sock", sock)
            ioctl_fn = getattr(raw, "ioctl", None)
            if ioctl_code is not None and callable(ioctl_fn):
                ioctl_fn(ioctl_code, (1, _TCP_KEEPALIVE_IDLE_S * 1000, _TCP_KEEPALIVE_INTVL_S * 1000))
        else:
            keep_idle = getattr(socket, "TCP_KEEPIDLE", None) or getattr(socket, "TCP_KEEPALIVE", None)
            if keep_idle is not None:
                setsockopt(socket.IPPROTO_TCP, keep_idle, _TCP_KEEPALIVE_IDLE_S)
            keep_intvl = getattr(socket, "TCP_KEEPINTVL", None)
            if keep_intvl is not None:
                setsockopt(socket.IPPROTO_TCP, keep_intvl, _TCP_KEEPALIVE_INTVL_S)
            keep_cnt = getattr(socket, "TCP_KEEPCNT", None)
            if keep_cnt is not None:
                setsockopt(socket.IPPROTO_TCP, keep_cnt, _TCP_KEEPALIVE_CNT)
    except OSError:
        log.debug("không cấu hình được SO_KEEPALIVE", exc_info=True)


def _tune_data_transport(writer: asyncio.StreamWriter) -> None:
    """Nới bộ đệm ghi asyncio cho kết nối DATA đã xác thực mTLS để lấp đầy BDP Wi-Fi."""
    set_limits = getattr(writer.transport, "set_write_buffer_limits", None)
    if callable(set_limits):
        try:
            set_limits(high=DATA_WRITE_HIGH, low=DATA_WRITE_LOW)
        except Exception:
            log.debug("không đặt được write_buffer_limits cho DATA", exc_info=True)


def _abort(writer: asyncio.StreamWriter) -> None:
    """Đóng ngay (abort, không chờ close_notify; không hứa RST); gọi nhiều lần không lỗi."""
    try:
        writer.transport.abort()
    except Exception:  # transport đã đóng hoặc đang đóng dở
        log.debug("abort transport thất bại", exc_info=True)


async def _drain(writer: asyncio.StreamWriter) -> None:
    """`drain()` tối đa `DRAIN_TIMEOUT`: máy kia không bao giờ đọc thì bên gửi không treo mãi."""
    import teleport.net.connection as _conn

    if asyncio.StreamWriter.drain is _ORIG_STREAM_WRITER_DRAIN and "drain" not in getattr(
        writer, "__dict__", ()
    ):
        transport = getattr(writer, "transport", None)
        proto = getattr(writer, "_protocol", None)
        if (
            transport is not None
            and proto is not None
            and not transport.is_closing()
            and not getattr(proto, "_paused", True)
            and transport.get_write_buffer_size() <= DATA_WRITE_LOW
        ):
            reader = getattr(proto, "_stream_reader", None)
            if reader is None or reader.exception() is None:
                return
    async with asyncio.timeout(_conn.DRAIN_TIMEOUT):
        await writer.drain()


async def _write_chunks(writer: asyncio.StreamWriter, data: bytes) -> None:
    """Ghi `data` theo đoạn ≤ 64 KiB; mỗi đoạn `drain()` tối đa `DRAIN_TIMEOUT`.

    Lỗi (`TimeoutError`, `OSError`, `ssl.SSLError`) bay ra nguyên trạng. Dùng trong lúc
    mở đầu kết nối; `Connection` có vòng ghi riêng để biết đã ghi tới đâu.
    """
    import teleport.net.connection as _conn

    send_chunk = _conn._SEND_CHUNK
    for start in range(0, len(data), send_chunk):
        writer.write(data[start : start + send_chunk])
        await _drain(writer)


def _ssl_shutdown_timeout(kind: ConnectionKind | None) -> float:
    """`ssl_shutdown_timeout` của transport: phải ≥ hạn `Connection.close` của loại kết nối đó.

    Nhỏ hơn thì transport tự cắt giữa lúc đóng gọn và bỏ phần đuôi còn trong bộ đệm.
    `None`: phía `Listener`, lúc `start_tls` chưa biết loại kết nối. Đọc hằng lúc dùng,
    nên test phải vá hằng trước khi mở kết nối.
    """
    import teleport.net.connection as _conn

    if kind in (ConnectionKind.PAIRING, ConnectionKind.CONTROL, ConnectionKind.QUICK_CONTROL):
        return _conn.CLOSE_TIMEOUT
    return max(_conn.CLOSE_TIMEOUT, _conn.DRAIN_TIMEOUT)


def _discard_after_close_notify(writer: asyncio.StreamWriter, *, limit: int | None = None) -> None:
    """Cài móc để lúc đóng gọn, dữ liệu máy kia gửi sau close_notify của ta bị đọc bỏ.

    Gọi ngay trước `writer.close()`. Không có móc: máy kia còn gửi (ping, message) trước
    khi đọc tới close_notify của ta thì `unwrap()` của `asyncio.sslproto` ném
    `APPLICATION_DATA_AFTER_CLOSE_NOTIFY`, transport bị cắt khi còn dữ liệu chưa đọc →
    RST, và máy kia (Windows) bỏ luôn phần đuôi ta đã gửi còn nằm trong bộ đệm nhận của
    nó. Móc bọc `_do_shutdown` **trên instance** SSLProtocol: trước khi gọi bản gốc, đọc
    bỏ mọi bản ghi đã giải mã được (OpenSSL cho đọc sau khi đã gửi close_notify) tới khi
    hết dữ liệu (`SSLWantReadError`) hay gặp close_notify của máy kia
    (`SSLZeroReturnError`); lỗi SSL khác để bản gốc xử lý như cũ. Rồi gỡ tạm dừng đọc
    socket (`_resume_socket_reading`), vì ở trạng thái SHUTDOWN không ai gỡ, close_notify
    của máy kia sẽ không tới. Hạn đóng không đổi.

    Tổng số byte đọc bỏ của cả lần đóng tối đa `limit` (bên gọi chọn theo loại kết nối:
    `_DISCARD_LIMIT_PAIRING` / `_DISCARD_LIMIT_CONTROL`): vượt thì thôi đọc bỏ, bản gốc gặp
    dữ liệu sau close_notify và cắt kết nối như hành vi cũ.

    Dựa vào thuộc tính nội bộ của `asyncio.sslproto` (giống nhau ở Python 3.12–3.14): thiếu
    thuộc tính nào thì ghi log DEBUG và giữ hành vi cũ, không raise. Gọi nhiều lần chỉ cài
    một móc.
    """
    import teleport.net.connection as _conn

    actual_limit = _conn._DISCARD_LIMIT_PAIRING if limit is None else limit
    proto = getattr(writer.transport, "_ssl_protocol", None)
    if getattr(proto, _DISCARD_HOOK, False):
        return
    original = getattr(proto, "_do_shutdown", None)
    if (
        not callable(original)
        or getattr(proto, "_sslobj", None) is None
        or not hasattr(proto, "_eof_received")
    ):
        log.debug("không cài được móc đọc bỏ lúc đóng (asyncio.sslproto đã đổi?)")
        return

    discarded = 0  # số byte đã đọc bỏ trong lần đóng này

    def do_shutdown() -> None:
        nonlocal discarded
        import teleport.net.connection as _conn

        read_chunk = _conn._READ_CHUNK
        sslobj = getattr(proto, "_sslobj", None)
        if sslobj is not None and discarded <= actual_limit and not getattr(proto, "_eof_received", True):
            try:
                # Dữ liệu sau close_notify của ta: không giao cho tầng trên.
                while discarded <= actual_limit and (chunk := sslobj.read(read_chunk)):
                    discarded += len(chunk)
            except (ssl.SSLWantReadError, ssl.SSLZeroReturnError):
                pass  # hết dữ liệu đã tới, hoặc máy kia đã trả close_notify
            except ssl.SSLError:
                pass  # bản gốc gặp lỗi SSL trong `unwrap()` (không nhất thiết cùng lỗi) và abort như cũ
            if discarded > actual_limit:
                log.debug("đọc bỏ lúc đóng quá %d byte, để asyncio cắt kết nối", actual_limit)
            else:
                _resume_socket_reading(proto)
        original()

    setattr(proto, "_do_shutdown", do_shutdown)  # noqa: B010 (ghi đè trên instance, không phải lớp)
    setattr(proto, _DISCARD_HOOK, True)


def _resume_socket_reading(proto: object) -> None:
    """Gỡ tạm dừng đọc socket lúc đóng gọn, sau khi đã đọc bỏ (móc của `_discard_after_close_notify`).

    Hai chỗ có thể đã tạm dừng: bộ đệm TLS của SSLProtocol đầy (`_control_ssl_reading` tự
    gỡ khi bộ đệm đã cạn), và phía `Listener`, StreamReader giữ transport TCP gốc nên tạm
    dừng thẳng trên socket khi tầng trên không đọc (comment ở `Listener._handle`); ở trạng
    thái SHUTDOWN không ai gỡ chỗ thứ hai, nên gỡ ở đây khi bộ đệm TLS không còn đầy.
    """
    try:
        control = getattr(proto, "_control_ssl_reading", None)
        if callable(control):
            control()
        raw = getattr(proto, "_transport", None)
        if raw is not None and not getattr(proto, "_ssl_reading_paused", True) and not raw.is_reading():
            raw.resume_reading()
    except Exception:  # transport đã đóng hoặc đang đóng dở
        log.debug("gỡ tạm dừng đọc lúc đóng thất bại", exc_info=True)


def _byte_view(data: object, name: str) -> memoryview:
    """`data` thành memoryview một chiều kiểu byte, nên `nbytes` là số byte thật.

    Chỉ nhận `bytes`, `bytearray`, `memoryview`; vùng nhớ không liền (C-contiguous) hay
    memoryview đã giải phóng → ValueError. Bên gọi phải `release()` view trả về, để
    bytearray của bên gọi đổi cỡ được ngay cả khi có ngoại lệ.
    """
    if not isinstance(data, bytes | bytearray | memoryview):
        raise ValueError(f"{name} phải là bytes, bytearray hoặc memoryview")
    view = memoryview(data)  # memoryview đã giải phóng → ValueError
    if view.c_contiguous and view.format == "B" and view.ndim == 1:
        return view
    try:
        if not view.c_contiguous:
            raise ValueError(f"{name} phải là vùng nhớ liền (C-contiguous)")
        try:
            return view.cast("B")
        except TypeError as e:
            raise ValueError(f"{name} không đọc được thành dãy byte") from e
    finally:
        view.release()  # view `cast` vẫn giữ buffer tới khi chính nó được giải phóng


def _check_before_chunk(before_chunk: object) -> None:
    if before_chunk is not None and not callable(before_chunk):
        raise ValueError("before_chunk phải là None hoặc hàm async nhận số byte")


def _check_on_bytes(on_bytes: object) -> None:
    if on_bytes is not None and not callable(on_bytes):
        raise ValueError("on_bytes phải là None hoặc hàm nhận số byte")


def _idle_timeout(value: object) -> float:
    """`idle_timeout` của `read_*`: None → `IDLE_TIMEOUT` (đọc lúc gọi).

    Phải là số (không phải bool) hữu hạn > 0, nếu không → ValueError.
    """
    import teleport.net.connection as _conn

    if value is None:
        value = _conn.IDLE_TIMEOUT
    if type(value) is bool or not isinstance(value, int | float):
        raise ValueError("idle_timeout phải là số giây dương hữu hạn")
    try:
        seconds = float(value)
    except OverflowError as e:  # số nguyên quá lớn
        raise ValueError("idle_timeout phải là số giây dương hữu hạn") from e
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("idle_timeout phải là số giây dương hữu hạn")
    return seconds


def _max_size(kind: ConnectionKind) -> int:
    import teleport.net.connection as _conn

    if kind in (ConnectionKind.CONTROL, ConnectionKind.QUICK_CONTROL):
        return _conn.MAX_MESSAGE_SIZE
    return MAX_PAIRING_MESSAGE_SIZE
