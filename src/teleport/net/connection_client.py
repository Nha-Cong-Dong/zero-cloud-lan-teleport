"""Phía client (`open_pairing`, `probe_server_cert`, `open_control`, `open_data`) của tầng net."""

from __future__ import annotations

import asyncio
import logging
import ssl
from collections.abc import Sequence
from typing import TYPE_CHECKING, cast

from teleport.core.framing import MAX_PAIRING_MESSAGE_SIZE, FramingError, encode_message
from teleport.core.messages import (
    ConnectionKind,
    DataOpen,
    DataStreamOpen,
    Hello,
    MessageError,
    QuickDataOpen,
    SwarmDataOpen,
    parse_message,
    to_dict,
)
from teleport.net import tls
from teleport.net.connection_listener import _check_hello, _check_ipv4, _check_port, _other_protocol
from teleport.net.connection_types import (
    DATA_READER_LIMIT,
    ConnectError,
    ConnectionLostError,
    IdentityMismatch,
    PeerInfo,
    Rejected,
    Unreachable,
    VersionMismatch,
    _abort,
    _configure_tcp_socket,
    _ssl_shutdown_timeout,
    _tune_data_transport,
    _write_chunks,
    most_relevant_error,
)
from teleport.net.stream import read_message
from teleport.trust.identity import (
    Identity,
    InvalidCertificate,
    PeerCert,
    fingerprint_of_der,
    peer_cert_from_pem,
)

if TYPE_CHECKING:
    from teleport.net.connection import Connection

log = logging.getLogger("teleport.net.connection")


def _check_addresses(addresses: object) -> list[str]:
    """1–16 IPv4 dạng chấm; bỏ 0.0.0.0, multicast, 255.255.255.255; bỏ trùng, giữ thứ tự.

    Loopback được phép (test dùng 127.0.0.1). Bỏ xong không còn địa chỉ nào → ValueError.
    """
    import teleport.net.connection as _conn

    if isinstance(addresses, str | bytes):
        raise ValueError("addresses phải là một danh sách địa chỉ, không phải một chuỗi")
    try:
        items = list(addresses)  # type: ignore[call-overload]
    except TypeError as e:
        raise ValueError("addresses phải là một danh sách địa chỉ") from e
    max_addresses = _conn._MAX_ADDRESSES
    if not 1 <= len(items) <= max_addresses:
        raise ValueError(f"addresses phải có 1–{max_addresses} địa chỉ")
    broadcast = _conn._BROADCAST
    result: list[str] = []
    for value in items:
        ip = _check_ipv4(value, "địa chỉ")
        if ip.is_unspecified or ip.is_multicast or ip == broadcast:
            continue  # không phải địa chỉ của một máy
        if value not in result:
            result.append(value)
    if not result:
        raise ValueError("không có địa chỉ nào kết nối tới được")
    return result


async def open_pairing(addresses: Sequence[str], port: int, hello: Hello) -> Connection:
    """Mở kết nối ghép đôi (ẩn danh) tới một máy; thử song song mọi địa chỉ.

    Không gửi gì sau `hello`: `app` gửi `pair_request` bằng `conn.send`. Tham số sai →
    ValueError (trước mọi I/O). Mọi địa chỉ thất bại → lỗi đáng báo nhất (`most_relevant_error`).
    """
    addrs = _check_addresses(addresses)
    _check_port(port, 1)
    _check_hello(hello)
    return await _open_any(addrs, port, tls.client_context(), hello, ConnectionKind.PAIRING, None)


async def open_quick_control(
    addresses: Sequence[str],
    port: int,
    hello: Hello,
    *,
    head_start: float = 0.0,
) -> Connection:
    """Mở kết nối điều khiển tạm thời (`quick-recv-v1`, ẩn danh TLS 1.3) tới máy đang bật nhận tạm."""
    addrs = _check_addresses(addresses)
    _check_port(port, 1)
    _check_hello(hello)
    return await _open_any(
        addrs, port, tls.client_context(), hello, ConnectionKind.QUICK_CONTROL, None, head_start=head_start
    )


async def open_quick_data(
    address: str,
    port: int,
    hello: Hello,
    expected_server_fingerprint: str,
    opening: QuickDataOpen,
) -> Connection:
    """Mở kết nối dữ liệu tạm thời (`quick-recv-v1`) ghim chặt `expected_server_fingerprint`.

    Kiểm fingerprint server trước khi gửi `hello` và `quick_data_open` nên `session_token`
    không bao giờ bị gửi tới máy giả mạo.
    """
    import teleport.net.connection as _conn

    ip = _check_ipv4(address, "address")
    if ip.is_unspecified or ip.is_multicast or ip == _conn._BROADCAST:
        raise ValueError(f"address không phải địa chỉ của một máy: {address!r}")
    _check_port(port, 1)
    _check_hello(hello)
    if not isinstance(opening, QuickDataOpen):
        raise ValueError("opening phải là QuickDataOpen")
    opening_frame = encode_message(to_dict(opening))
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _conn.OPENING_TIMEOUT
    hello_frame = encode_message(to_dict(hello))
    conn = await _attempt(
        address,
        port,
        tls.client_context(),
        hello_frame,
        ConnectionKind.QUICK_DATA,
        expected_server_fingerprint,
    )
    await _send_opening(conn, opening_frame, deadline)
    conn._opened_at = loop.time()
    return conn


async def probe_server_cert(address: str, port: int) -> PeerCert | None:
    """Mở kết nối TLS ẩn danh tới `address:port` để đọc chứng chỉ server, rồi cắt ngay.

    Không gửi bất kỳ byte ứng dụng nào. Địa chỉ hoặc cổng không hợp lệ, hết giờ, lỗi
    kết nối hay chứng chỉ không hợp lệ đều trả `None`.
    """
    import teleport.net.connection as _conn

    try:
        ip = _check_ipv4(address, "địa chỉ")
        _check_port(port, 1)
    except ValueError:
        return None
    if ip.is_unspecified or ip.is_multicast or ip == _conn._BROADCAST:
        return None

    writer: asyncio.StreamWriter | None = None
    try:
        async with asyncio.timeout(_conn.OPENING_TIMEOUT):
            _, writer = await asyncio.open_connection(
                address,
                port,
                ssl=tls.client_context(),
                ssl_shutdown_timeout=_ssl_shutdown_timeout(ConnectionKind.PAIRING),
            )
        ssl_object = writer.get_extra_info("ssl_object")
        der = ssl_object.getpeercert(binary_form=True) if ssl_object is not None else None
        if der is None:
            return None
        return _conn.peer_cert_from_der(der)
    except Exception:
        return None
    finally:
        if writer is not None:
            _abort(writer)


async def open_control(
    addresses: Sequence[str],
    port: int,
    identity: Identity,
    hello: Hello,
    expected_cert_pem: str,
    *,
    head_start: float = 0.0,
) -> Connection:
    """Mở kết nối điều khiển (mTLS) tới một thiết bị tin cậy; thử song song mọi địa chỉ.

    `expected_cert_pem`: chứng chỉ đã lưu khi ghép đôi (`TrustedDevice.cert_pem`). Server
    phải đưa đúng chứng chỉ đó ngay trong bắt tay (`tls.trusted_client_context`); nếu
    không, bắt tay hỏng trước khi máy này gửi chứng chỉ của mình → IdentityMismatch. Sau
    bắt tay fingerprint vẫn được so toàn bộ trước khi gửi bất kỳ byte nào. Tham số sai,
    kể cả PEM không phải chứng chỉ thiết bị hợp lệ → ValueError (trước mọi I/O). Mọi địa
    chỉ thất bại → lỗi đáng báo nhất (`most_relevant_error`).
    """
    addrs = _check_addresses(addresses)
    _check_port(port, 1)
    _check_hello(hello)
    if hello.device_id != identity.device_id:
        raise ValueError("hello.device_id phải là device_id của danh tính này")
    try:
        expected = peer_cert_from_pem(expected_cert_pem)
    except InvalidCertificate as e:
        raise ValueError(f"expected_cert_pem không phải chứng chỉ thiết bị hợp lệ: {e}") from e
    # PEM đã chuẩn hóa: đúng một chứng chỉ làm anchor, fingerprint không lệch PEM.
    ctx = tls.trusted_client_context(identity, expected.pem)
    return await _open_any(
        addrs, port, ctx, hello, ConnectionKind.CONTROL, expected.fingerprint, head_start=head_start
    )


async def _open_any(
    addresses: list[str],
    port: int,
    ctx: ssl.SSLContext,
    hello: Hello,
    kind: ConnectionKind,
    expected_fingerprint: str | None,
    *,
    head_start: float = 0.0,
) -> Connection:
    """Thử mọi địa chỉ cùng lúc; giữ kết nối thành công đầu tiên, đóng mọi kết nối thừa.

    Nếu `head_start > 0` và có nhiều địa chỉ, các địa chỉ sau `addresses[0]` trễ `head_start`
    giây để ưu tiên địa chỉ đứng đầu (vd: dây Ethernet cùng mạng con trước Wi-Fi).
    """
    import teleport.net.connection as _conn

    loop = asyncio.get_running_loop()
    deadline = loop.time() + _conn.OPENING_TIMEOUT  # gửi control_open vẫn nằm trong thời hạn mở kết nối
    hello_frame = encode_message(to_dict(hello))
    task_name = _conn._TASK_NAME

    async def _delayed_attempt(delay: float, address: str) -> Connection:
        if delay > 0.0:
            await asyncio.sleep(delay)
        return await _attempt(address, port, ctx, hello_frame, kind, expected_fingerprint)

    tasks = [
        asyncio.create_task(
            _delayed_attempt(head_start if i > 0 else 0.0, address),
            name=f"{task_name}.open {address}:{port}",
        )
        for i, address in enumerate(addresses)
    ]
    winner: Connection | None = None
    try:
        pending = set(tasks)
        while pending and winner is None:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in tasks:  # theo thứ tự địa chỉ
                if task in done and task.exception() is None:
                    winner = task.result()
                    break
    finally:
        for task in tasks:
            task.cancel()
        try:
            await asyncio.wait(tasks)
        except BaseException:  # bị hủy trong lúc dọn: kết nối thắng cũng không được trả về
            if winner is not None:
                winner._abort()
            raise
        finally:
            for task in tasks:
                if task.done() and not task.cancelled() and task.exception() is None:
                    conn = task.result()
                    if conn is not winner:
                        conn._abort()
    if winner is not None:
        if kind is ConnectionKind.CONTROL:
            await _send_opening(winner, _conn._CONTROL_OPEN_FRAME, deadline)
        elif kind is ConnectionKind.QUICK_CONTROL:
            await _send_opening(winner, _conn._QUICK_OPEN_FRAME, deadline)
        winner._opened_at = loop.time()
        return winner

    errors: list[ConnectError] = []
    for address, task in zip(addresses, tasks, strict=True):
        exc = task.exception()
        if not isinstance(exc, ConnectError):
            raise cast(BaseException, exc)  # lỗi lập trình: không che đi
        log.debug("kết nối tới %s:%d thất bại: %s: %s", address, port, type(exc).__name__, exc)
        errors.append(exc)
    raise most_relevant_error(errors)


async def _send_opening(conn: Connection, frame: bytes, deadline: float) -> None:
    """Gửi message mở đầu (`control_open` / `data_open`, đã mã hóa) trước `deadline` (giờ của loop).

    Lỗi socket/TLS hoặc hết giờ → abort rồi Unreachable. Bị hủy → abort rồi để
    CancelledError bay ra: kết nối không được trả về thì không được để lại socket.
    """
    address = conn.peer.address
    try:
        async with asyncio.timeout_at(deadline):
            await conn._send_frame(frame)
    except (ConnectionLostError, TimeoutError) as e:
        conn._abort()
        cause = e.__cause__ if e.__cause__ is not None else e
        raise Unreachable(f"gửi message mở đầu thất bại: {type(cause).__name__}", address=address) from e
    except BaseException:
        conn._abort()
        raise


async def open_data(
    address: str,
    port: int,
    identity: Identity,
    hello: Hello,
    expected_cert_pem: str,
    opening: DataOpen | DataStreamOpen | SwarmDataOpen,
) -> Connection:
    """Mở kết nối dữ liệu (mTLS) tới một thiết bị tin cậy: đúng một địa chỉ, một lần thử.

    Kết nối dữ liệu chỉ mở tới đúng địa chỉ (IP và cổng) của kết nối điều khiển hiện tại,
    không thử song song, không tự thử lại (protocol mục 4.1): lần thử thua bị hủy giữa
    bắt tay tính là một lần lỗi của IP đó ở máy kia. Lịch thử lại là việc của tầng trên
    (thực thi hành động của `teleport.core.transfer`).

    `address`: một chuỗi IPv4 dạng chấm viết chuẩn (không phải danh sách; không nhận
    0.0.0.0, multicast, 255.255.255.255; loopback được); `port` 1–65535; `hello` đúng
    phiên bản giao thức và của chính `identity`; `expected_cert_pem`: chứng chỉ đã lưu
    của máy kia (`TrustedDevice.cert_pem`); `opening`: `data_open` sẽ gửi. Tham số sai →
    ValueError, trước mọi I/O.

    Bắt tay với `tls.trusted_client_context` như `open_control`; cả chuỗi TCP + TLS + đọc
    `hello` của server + gửi `data_open` nằm trong một hạn `OPENING_TIMEOUT`. Lỗi của lần
    thử duy nhất được ném thẳng: chứng chỉ server không qua kiểm trong bắt tay →
    IdentityMismatch (`actual_fingerprint` None; máy kia không nhận được chứng chỉ client,
    `hello` hay `data_open`); fingerprint lệch, chứng chỉ không hợp lệ hay CN khác
    `hello.device_id` → IdentityMismatch; EOF / lỗi SSL / reset trước `hello`, sau bắt tay
    → Rejected; `protocol` khác → VersionMismatch; lỗi TCP/TLS khác, hết hạn, `hello` sai
    hay gửi `data_open` lỗi → Unreachable. Bị hủy → không để lại socket hay task.

    Server không xác nhận `data_open` (protocol mục 2.1, 4.1): server từ chối sau khi đọc
    nó thì máy này chỉ thấy ở lần đọc hoặc ghi đầu tiên (None hoặc ConnectionLostError).
    Kết nối trả về có `opening` là None; `peer.port` là `port`.
    """
    import teleport.net.connection as _conn

    ip = _check_ipv4(address, "address")
    if ip.is_unspecified or ip.is_multicast or ip == _conn._BROADCAST:
        raise ValueError(f"address không phải địa chỉ của một máy: {address!r}")
    _check_port(port, 1)
    _check_hello(hello)
    if hello.device_id != identity.device_id:
        raise ValueError("hello.device_id phải là device_id của danh tính này")
    try:
        expected = peer_cert_from_pem(expected_cert_pem)
    except InvalidCertificate as e:
        raise ValueError(f"expected_cert_pem không phải chứng chỉ thiết bị hợp lệ: {e}") from e
    if not isinstance(opening, (DataOpen, DataStreamOpen, SwarmDataOpen)):
        raise ValueError("opening phải là DataOpen, DataStreamOpen hoặc SwarmDataOpen")
    opening_frame = encode_message(to_dict(opening))
    # PEM đã chuẩn hóa: đúng một chứng chỉ làm anchor, fingerprint không lệch PEM.
    ctx = tls.trusted_client_context(identity, expected.pem)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _conn.OPENING_TIMEOUT  # gửi data_open vẫn nằm trong thời hạn mở kết nối
    hello_frame = encode_message(to_dict(hello))
    conn = await _attempt(address, port, ctx, hello_frame, ConnectionKind.DATA, expected.fingerprint)
    await _send_opening(conn, opening_frame, deadline)
    conn._opened_at = loop.time()
    return conn


async def _attempt(
    address: str,
    port: int,
    ctx: ssl.SSLContext,
    hello_frame: bytes,
    kind: ConnectionKind,
    expected_fingerprint: str | None,
) -> Connection:
    """Một lần thử tới một địa chỉ (protocol mục 2.2). Lỗi → ConnectError; không để lại socket.

    Chỉ đi tới khi đã đọc và kiểm xong `hello` của server; không gửi message mở đầu
    (`_open_any` gửi `control_open` trên kết nối thắng, `open_data` gửi `data_open`).
    Ranh giới Unreachable / Rejected là lúc bắt tay TLS xong: server đóng ngay các kết nối
    vượt giới hạn trước TLS, nên lỗi trước đó không được coi là “bị từ chối” (protocol
    §6.2). Ngoại lệ duy nhất trước ranh giới đó: chứng chỉ server không qua kiểm trong bắt
    tay (`ssl.SSLCertVerificationError`, chỉ có ở kết nối điều khiển và dữ liệu) →
    IdentityMismatch. Máy kia đưa đúng chứng chỉ đã lưu mà không có khóa riêng thì bắt
    tay hỏng với lỗi SSL khác → Unreachable.
    """
    import teleport.net.connection as _conn

    opening_timeout = _conn.OPENING_TIMEOUT
    writer: asyncio.StreamWriter | None = None
    try:
        async with asyncio.timeout(opening_timeout):
            try:
                open_kwargs: dict[str, object] = {
                    "ssl": ctx,
                    "ssl_shutdown_timeout": _ssl_shutdown_timeout(kind),
                }
                if kind in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA):
                    open_kwargs["limit"] = DATA_READER_LIMIT
                reader, writer = await asyncio.open_connection(address, port, **open_kwargs)  # type: ignore[arg-type]
                _configure_tcp_socket(writer.get_extra_info("socket"))
            except ssl.SSLCertVerificationError as e:  # lớp con của OSError: phải đứng trước
                # Chứng chỉ server khác chứng chỉ đã lưu: hỏng ở máy này, trước khi gửi chứng chỉ client.
                raise IdentityMismatch(
                    "chứng chỉ của máy kia khác chứng chỉ đã lưu", address=address, actual_fingerprint=None
                ) from e
            except OSError as e:  # gồm ssl.SSLError
                raise Unreachable(f"không mở được TCP/TLS: {type(e).__name__}", address=address) from e

            # Kiểm danh tính server trước khi gửi bất kỳ byte nào.
            ssl_object = writer.get_extra_info("ssl_object")
            der = ssl_object.getpeercert(binary_form=True) if ssl_object is not None else None
            if der is None:
                raise IdentityMismatch("máy kia không gửi chứng chỉ", address=address)
            actual = fingerprint_of_der(der)
            if expected_fingerprint is not None:
                try:
                    tls.verify_fingerprint(actual, expected_fingerprint)
                except tls.FingerprintMismatch as e:
                    raise IdentityMismatch(
                        "fingerprint khác fingerprint đã lưu", address=address, actual_fingerprint=actual
                    ) from e
            try:
                cert = _conn.peer_cert_from_der(der)
            except Exception as e:  # InvalidCertificate; phòng thủ: lỗi lạ cũng là danh tính sai
                raise IdentityMismatch(
                    "chứng chỉ của máy kia không hợp lệ", address=address, actual_fingerprint=actual
                ) from e

            # Dưới TLS 1.3, client bị từ chối chỉ thấy lỗi ở lần đọc đầu: phải đọc được hello.
            try:
                await _write_chunks(writer, hello_frame)
                obj = await read_message(reader, MAX_PAIRING_MESSAGE_SIZE)
            except FramingError as e:
                raise Unreachable("máy kia không nói giao thức Teleport", address=address) from e
            except OSError as e:  # gồm ssl.SSLError, ConnectionResetError
                detail = f"máy kia đóng kết nối trước hello: {type(e).__name__}"
                raise Rejected(detail, address=address) from e
            if obj is None:
                raise Rejected("máy kia đóng kết nối trước hello", address=address)
            peer_protocol = _other_protocol(obj)
            if peer_protocol is not None:
                raise VersionMismatch(
                    "máy kia dùng phiên bản giao thức khác", address=address, peer_protocol=peer_protocol
                )
            try:
                server_hello = parse_message(obj)
            except MessageError as e:
                raise Unreachable("hello của máy kia không hợp lệ", address=address) from e
            if not isinstance(server_hello, Hello):
                raise Unreachable("máy kia không gửi hello", address=address)
            if server_hello.device_id != cert.device_id:
                raise IdentityMismatch(
                    "CN của chứng chỉ khác hello.device_id", address=address, actual_fingerprint=actual
                )
    except TimeoutError as e:
        if writer is not None:
            _abort(writer)
        raise Unreachable(f"hết giờ sau {opening_timeout} s", address=address) from e
    except BaseException:
        if writer is not None:
            _abort(writer)
        raise

    if kind in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA):
        _tune_data_transport(writer)
    return _conn.Connection(
        kind=kind,
        peer=PeerInfo(address=address, port=port, hello=server_hello, cert=cert),
        is_server=False,
        opening=None,
        opened_at=asyncio.get_running_loop().time(),
        reader=reader,
        writer=writer,
    )
