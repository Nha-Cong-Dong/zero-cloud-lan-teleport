"""Kết nối trên một cổng: nhận/mở kết nối, trao `hello`, phân loại, giới hạn, keepalive.

Đặc tả ở docs/protocol.md mục 2, 3 và 4.1–4.2. Module này chỉ làm I/O và thực thi các
luật đã có: bảng loại kết nối nằm ở `teleport.core.messages` (`opening_kind`,
`allowed_types`), keepalive ở `teleport.core.keepalive`, khung khối ở
`teleport.core.blocks`. Không có quyết định nghiệp vụ nào ở đây (ghép đôi, chống trùng,
nối lại, lượt truyền là việc của tầng trên). Trên kết nối dữ liệu, module chỉ là đường
ống: không băm payload, không biết lượt truyền.

- `Listener` nhận **TCP trần** rồi gọi `start_tls` cho từng kết nối với `SSLContext`
  hiện tại, nên đổi danh sách tin cậy (`update_trusted`) có hiệu lực ngay mà không
  mở lại cổng. Kết nối đã bắt đầu bắt tay bằng context cũ được kiểm lại lúc nhận
  `control_open` hay `data_open` (protocol mục 7). Nhận hay từ chối một kết nối (số kết
  nối đang mở đầu, tốc độ bắt tay, pool ưu tiên cho IP đã xác thực mTLS) do
  `teleport.core.admission.AdmissionGate` quyết định; `Listener` chỉ thực thi. Kết nối
  ghép đôi, điều khiển và dữ liệu đều được giao qua `on_connection`; handler của kết
  nối dữ liệu kết thúc mà chưa đóng kết nối thì kết nối bị cắt (abort).
- `open_pairing` / `open_control` thử song song mọi địa chỉ của một máy và giữ kết
  nối thành công đầu tiên. `open_data` mở kết nối dữ liệu tới **đúng một** địa chỉ,
  một lần thử (protocol mục 4.1). `open_control` và `open_data` kiểm chứng chỉ server
  ngay trong bắt tay.
- `Connection` gửi/nhận message đã kiểm theo loại kết nối; trên kết nối dữ liệu thì
  đọc/ghi byte thô và khung khối (`write_block` / `read_block`), có backpressure, hạn
  “không nhận byte” (`IdleTimeout`) và hạn `drain()`. `ControlChannel` giữ kết nối
  điều khiển sống bằng `ping`/`pong`.

Các hằng số thời gian và cỡ đoạn được đọc **lúc dùng** (biến toàn cục của module), để
test rút ngắn được bằng `monkeypatch.setattr`; riêng `ssl_shutdown_timeout` của
transport được đặt lúc mở kết nối, nên test vá `CLOSE_TIMEOUT` / `DRAIN_TIMEOUT` trước
khi tạo `Listener` hay gọi `open_*`. Các giới hạn số kết nối và tốc độ nằm ở
`teleport.core.admission`, cũng đọc lúc dùng.

Không bao giờ ghi nội dung message, payload khối hay chứng chỉ vào log (mvp N9): chỉ
ghi `type`, địa chỉ, fingerprint và lý do. Các lần từ chối theo từng kết nối ghi ở mức
DEBUG, để lũ kết nối không làm ngập log.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
from collections.abc import Callable, Sequence
from typing import Self

from teleport.core.blocks import (
    BLOCK_HEADER,
    BLOCK_SIZE,
    MAX_FILE_SIZE,
    STREAM_BLOCK_HEADER,
    SWARM_BLOCK_HEADER,
    BlockError,
    BlockHeader,
    StreamBlockHeader,
    SwarmBlockHeader,
    block_length,
    check_block,
    check_stream_block,
    check_swarm_block,
    pack_header,
    pack_stream_header,
    pack_swarm_header,
    parse_header,
    parse_stream_header,
    parse_swarm_header,
)
from teleport.core.compression import decompress_block
from teleport.core.framing import (
    HEADER,
    FramingError,
    decode_header,
    encode_message,
)
from teleport.core.framing import (
    MAX_MESSAGE_SIZE as MAX_MESSAGE_SIZE,
)
from teleport.core.framing import (
    decode_body as decode_body,
)
from teleport.core.messages import (
    ConnectionKind,
    ControlOpen,
    DataOpen,
    DataStreamOpen,
    Message,
    PairRequest,
    QuickDataOpen,
    QuickOpen,
    SwarmDataOpen,
    allowed_types,
    check_message_kind,
    parse_message,
    to_dict,
)
from teleport.net.connection_client import (
    _attempt as _attempt,
)
from teleport.net.connection_client import (
    _check_addresses as _check_addresses,
)
from teleport.net.connection_client import (
    _open_any as _open_any,
)
from teleport.net.connection_client import (
    _send_opening as _send_opening,
)
from teleport.net.connection_client import (
    open_control as open_control,
)
from teleport.net.connection_client import (
    open_data as open_data,
)
from teleport.net.connection_client import (
    open_pairing as open_pairing,
)
from teleport.net.connection_client import (
    open_quick_control as open_quick_control,
)
from teleport.net.connection_client import (
    open_quick_data as open_quick_data,
)
from teleport.net.connection_client import (
    probe_server_cert as probe_server_cert,
)
from teleport.net.connection_control import (
    ControlChannel as ControlChannel,
)
from teleport.net.connection_control import (
    _after_send_lost as _after_send_lost,
)
from teleport.net.connection_control import (
    _lost_reason as _lost_reason,
)
from teleport.net.connection_control import (
    _PendingPong as _PendingPong,
)
from teleport.net.connection_listener import (
    Listener as Listener,
)
from teleport.net.connection_listener import (
    _check_hello as _check_hello,
)
from teleport.net.connection_listener import (
    _check_ipv4 as _check_ipv4,
)
from teleport.net.connection_listener import (
    _check_port as _check_port,
)
from teleport.net.connection_listener import (
    _now as _now,
)
from teleport.net.connection_listener import (
    _other_protocol as _other_protocol,
)
from teleport.net.connection_listener import (
    _pem_fingerprints as _pem_fingerprints,
)
from teleport.net.connection_listener import (
    _Refused as _Refused,
)
from teleport.net.connection_listener import (
    _server_context as _server_context,
)
from teleport.net.connection_types import (
    _DISCARD_HOOK as _DISCARD_HOOK,
)
from teleport.net.connection_types import (
    _ERROR_RANK as _ERROR_RANK,
)
from teleport.net.connection_types import (
    _H,
    DATA_WRITE_LOW,
    _abort,
    _byte_view,
    _check_before_chunk,
    _check_on_bytes,
    _idle_timeout,
    _max_size,
)
from teleport.net.connection_types import (
    BeforeChunk as BeforeChunk,
)
from teleport.net.connection_types import (
    CloseReason as CloseReason,
)
from teleport.net.connection_types import (
    ConnectError as ConnectError,
)
from teleport.net.connection_types import (
    ConnectionLostError as ConnectionLostError,
)
from teleport.net.connection_types import (
    IdentityMismatch as IdentityMismatch,
)
from teleport.net.connection_types import (
    IdleTimeout as IdleTimeout,
)
from teleport.net.connection_types import (
    OnBytes as OnBytes,
)
from teleport.net.connection_types import (
    PeerInfo as PeerInfo,
)
from teleport.net.connection_types import (
    Rejected as Rejected,
)
from teleport.net.connection_types import (
    Unreachable as Unreachable,
)
from teleport.net.connection_types import (
    ValidatedFileSizes as ValidatedFileSizes,
)
from teleport.net.connection_types import (
    VersionMismatch as VersionMismatch,
)
from teleport.net.connection_types import (
    _discard_after_close_notify as _discard_after_close_notify,
)
from teleport.net.connection_types import (
    _drain as _drain,
)
from teleport.net.connection_types import (
    _resume_socket_reading as _resume_socket_reading,
)
from teleport.net.connection_types import (
    _ssl_shutdown_timeout as _ssl_shutdown_timeout,
)
from teleport.net.connection_types import (
    _write_chunks as _write_chunks,
)
from teleport.net.connection_types import (
    most_relevant_error as most_relevant_error,
)
from teleport.trust.identity import peer_cert_from_der as peer_cert_from_der

DEFAULT_PORT = 47474  # protocol §2.1
OPENING_TIMEOUT = 10.0  # protocol §2.3: TCP/TLS + hello + message mở đầu, cả chuỗi
DRAIN_TIMEOUT = 30.0  # một đoạn gửi không xong trong 30 s → đóng
CLOSE_TIMEOUT = 5.0  # đóng gọn (TLS close_notify) tối đa 5 s, quá thì abort
IDLE_TIMEOUT = 30.0  # protocol §2.3: kết nối dữ liệu đang chờ đọc mà không nhận byte nào → cắt
_SEND_CHUNK = 64 * 1024  # đoạn ghi; trên kết nối dữ liệu bằng đoạn 64 KiB của protocol §4.2
_READ_CHUNK = 64 * 1024
_DATA_SEND_CHUNK = 256 * 1024  # đoạn ghi lớn cho nhánh không giới hạn tốc độ
_DATA_READ_CHUNK = 256 * 1024  # đoạn đọc lớn khi StreamReader đã nới limit cho DATA
_MAX_ADDRESSES = 16  # số địa chỉ tối đa cho mỗi lần mở kết nối (bằng số địa chỉ mDNS quảng bá)

# Trần tổng số byte đọc bỏ sau close_notify của ta, cho mỗi lần đóng gọn
# (`_discard_after_close_notify`). Vượt trần thì thôi đọc bỏ và để asyncio cắt kết nối như
# trước (abort), để máy kia gửi lũ không giữ CPU của node suốt lần đóng. Ghép đôi: chỉ có
# message nhỏ. Điều khiển: đủ cho một khung lớn nhất máy kia đang gửi dở (mảnh clip) cộng
# một khung nữa (ping, pong…).
_DISCARD_LIMIT_PAIRING = 64 * 1024
_DISCARD_LIMIT_CONTROL = 2 * (MAX_MESSAGE_SIZE + HEADER.size)

_TASK_NAME = "teleport.connection"
_BROADCAST = ipaddress.IPv4Address("255.255.255.255")
_CONTROL_OPEN_FRAME = encode_message(to_dict(ControlOpen()))
_QUICK_OPEN_FRAME = encode_message(to_dict(QuickOpen()))

log = logging.getLogger(__name__)


class Connection:
    """Một kết nối đã trao `hello` và đã biết loại (ghép đôi, điều khiển hoặc dữ liệu).

    Kết nối ghép đôi và điều khiển chở message (`send` / `receive`). Kết nối dữ liệu
    không có message nào sau `data_open` (protocol mục 4.2): nó chở khung khối
    (`write_block` / `read_block`) và byte thô (`write_raw` / `read_raw`). `send` /
    `receive` trên kết nối dữ liệu, hay `read_*` / `write_*` trên loại khác → ValueError.

    Quy ước đóng kết nối dữ liệu cho tầng trên: bên gửi file đã gửi xong khối cuối →
    `close()` (đóng gọn, chờ bên nhận đọc hết, tối đa `DRAIN_TIMEOUT`); bỏ dở giữa chừng
    → `abort()`; bên nhận file nhận None → `abort()` ở phía client, hoặc trả về từ
    handler ở phía server (`Listener` cắt kết nối).
    """

    def __init__(
        self,
        *,
        kind: ConnectionKind,
        peer: PeerInfo,
        is_server: bool,
        opening: PairRequest
        | ControlOpen
        | DataOpen
        | DataStreamOpen
        | SwarmDataOpen
        | QuickOpen
        | QuickDataOpen
        | None,
        opened_at: float,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Chỉ `Listener` và `open_pairing` / `open_control` / `open_data` gọi, trừ seam test dưới đây.

        Seam không socket cho kết nối dữ liệu: test dựng thẳng `Connection(kind=DATA, ...)`
        với `reader` là `asyncio.StreamReader` thật (tạo bên trong loop đang chạy; test
        dùng `feed_data` / `feed_eof`) và `writer` giả. Các đường đọc, ghi, `abort` và
        `close` của kết nối dữ liệu chỉ dùng `reader.read`, `reader.at_eof`, `writer.write`,
        `writer.drain` (async), `writer.close`, `writer.wait_closed` (async),
        `writer.transport.abort` và `writer.transport.is_closing`; writer giả có thêm
        `get_extra_info(name)` trả None là đủ.
        """
        self._kind = kind
        self._peer = peer
        self._is_server = is_server
        self._opening = opening
        self._opened_at = opened_at
        self._reader = reader
        self._writer = writer
        self._send_lock = asyncio.Lock()
        self._receiving = False  # đang có một receive() / read_*() chờ
        self._frame_started = False  # lần đọc hiện tại đã đọc ít nhất một byte của khung
        self._closed = False
        # Chỉ chiều gửi đã khóa: gửi lỗi sau khi máy kia đã đóng gọn (xem `send`); vẫn đọc được.
        self._send_closed = False
        self._close_called = False  # máy này đã gọi close() (khác với tự abort khi lỗi)
        self._close_done = asyncio.Event()
        # Móc của ControlChannel (keepalive): gọi sau mỗi đoạn gửi xong / mỗi lần đọc được dữ liệu.
        self._on_sent: Callable[[], None] | None = None
        self._on_received: Callable[[], None] | None = None

    def __repr__(self) -> str:
        side = "server" if self._is_server else "client"
        return f"<Connection {self._kind.value} {side} {self._peer.address}:{self._peer.port}>"

    @property
    def kind(self) -> ConnectionKind:
        return self._kind

    @property
    def peer(self) -> PeerInfo:
        return self._peer

    @property
    def is_server(self) -> bool:
        """True: `Listener` nhận; False: `open_*` mở."""
        return self._is_server

    @property
    def opening(
        self,
    ) -> (
        PairRequest
        | ControlOpen
        | DataOpen
        | DataStreamOpen
        | SwarmDataOpen
        | QuickOpen
        | QuickDataOpen
        | None
    ):
        """Phía server: message mở đầu client gửi (`PairRequest`/`ControlOpen`/`DataOpen`/`SwarmDataOpen`).

        Phía client: None (kể cả kết nối do `open_data` mở).
        """
        return self._opening

    @property
    def opened_at(self) -> float:
        """`loop.time()` lúc xác định loại.

        Server: lúc nhận message mở đầu; client: lúc mở xong (đã gửi xong `control_open`
        / `data_open` nếu có).
        """
        return self._opened_at

    @property
    def closed(self) -> bool:
        """True sau `close()`, `abort()` hay một lỗi làm hỏng kết nối.

        Gửi lỗi vì máy kia đã đóng gọn (xem `send`) chỉ khóa chiều gửi, không làm `closed` True.
        """
        return self._closed

    async def send(self, msg: Message) -> None:
        """Gửi một message.

        Kiểu không được phép trên loại kết nối này (trên kết nối dữ liệu: mọi kiểu), hoặc
        khung lớn hơn giới hạn → ValueError (lỗi lập trình, không gửi gì). Kết nối đã đóng,
        lỗi socket/TLS, hoặc một đoạn không gửi xong trong `DRAIN_TIMEOUT` →
        ConnectionLostError (kết nối bị đóng ngay). Các lần gửi đồng thời không xen byte
        vào nhau.

        Ngoại lệ: lỗi socket/TLS (không phải hết `DRAIN_TIMEOUT`) khi máy kia **đã đóng gọn**
        trước đó (đã nhận EOF: close_notify hay FIN trần, không lỗi đọc) → ConnectionLostError
        nhưng chỉ khóa chiều gửi: không abort, `closed` vẫn False, các lần gửi sau →
        ConnectionLostError ngay mà không ghi gì, còn `receive` vẫn trả nốt các message máy
        kia đã gửi trước khi đóng rồi None. Nhờ vậy một message trả lời gửi hỏng không làm
        mất `cancel` còn trong bộ đệm đọc. Tầng trên vẫn phải `close()` như thường.

        Bị hủy (ví dụ do `asyncio.timeout` của bên gọi) khi đã ghi ít nhất một đoạn của
        khung → kết nối bị đóng ngay (abort), vì máy kia có thể đã nhận nửa khung; lần gửi
        sau → ConnectionLostError. Bị hủy khi đang chờ lượt gửi hoặc trước đoạn đầu → chưa
        ghi gì, kết nối vẫn dùng được.
        """
        msg_type = getattr(msg, "TYPE", None)
        if msg_type not in allowed_types(self._kind):
            raise ValueError(f"không gửi được {msg_type} trên kết nối {self._kind.value}")
        try:
            data = encode_message(to_dict(msg))
        except FramingError as e:
            raise ValueError(str(e)) from e
        if len(data) - HEADER.size > _max_size(self._kind):
            raise ValueError(f"message quá lớn cho kết nối {self._kind.value}: {len(data)} byte")
        await self._send_frame(data)

    async def _send_frame(self, frame: bytes | Callable[[], bytes | None]) -> None:
        """Ghi một khung đã mã hóa (không kiểm loại; dùng cả cho `control_open`).

        `frame` là hàm thì được gọi **sau khi đã giữ khóa gửi**, ngay trước đoạn ghi đầu
        (không có await ở giữa), để nội dung khung lấy theo trạng thái lúc thật sự gửi
        (`pong` mang `t` mới nhất); hàm trả None → không gửi gì.

        Ghi theo đoạn ≤ 64 KiB, mỗi đoạn `drain()` tối đa `DRAIN_TIMEOUT`, báo keepalive
        sau mỗi đoạn. Bị hủy sau khi đã ghi một đoạn → abort (xem `send`).
        """
        if self._closed or self._send_closed:
            raise ConnectionLostError("kết nối đã đóng")
        async with self._send_lock:
            if self._closed or self._send_closed:
                raise ConnectionLostError("kết nối đã đóng")
            data = frame() if callable(frame) else frame
            if data is None:
                return
            written = False  # đã đưa ít nhất một đoạn của khung xuống transport
            try:
                for start in range(0, len(data), _SEND_CHUNK):
                    self._writer.write(data[start : start + _SEND_CHUNK])
                    written = True
                    await _drain(self._writer)
                    if self._on_sent is not None:
                        self._on_sent()
            except OSError as e:  # gồm ssl.SSLError và TimeoutError (drain quá DRAIN_TIMEOUT)
                if not isinstance(e, TimeoutError) and self._peer_closed_cleanly():
                    # Máy kia đã đóng gọn: phần nó gửi trước đó vẫn nằm trong bộ đệm đọc.
                    log.debug("%r: gửi thất bại sau khi máy kia đã đóng gọn, khóa chiều gửi", self)
                    self._send_closed = True
                else:
                    self._abort()
                raise ConnectionLostError(f"gửi thất bại: {type(e).__name__}") from e
            except asyncio.CancelledError:
                if written:  # máy kia có thể đã nhận nửa khung: không dùng tiếp được
                    log.debug("%r: gửi bị hủy giữa khung, abort", self)
                    self._abort()
                raise
            if self._closed:
                raise ConnectionLostError("kết nối đã đóng trong lúc gửi")

    def _peer_closed_cleanly(self) -> bool:
        """Kết nối ghép đôi / điều khiển: máy kia đã đóng gọn (reader đã nhận EOF, không lỗi đọc).

        EOF ở đây là close_notify hay FIN trần (asyncio không phân biệt với reader).

        `StreamReader` không có API công khai cho “đã nhận EOF” khi bộ đệm còn dữ liệu
        (`at_eof()` cần bộ đệm rỗng), nên đọc `_eof` qua getattr; thiếu thì coi như chưa
        đóng gọn (giữ hành vi cũ: abort). Reset hay lỗi TLS đặt `exception()` của reader.
        """
        if self._kind in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA) or self._closed:
            return False
        reader = self._reader
        return getattr(reader, "_eof", False) is True and reader.exception() is None

    async def receive(self) -> Message | None:
        """Đọc một message đã kiểm (`parse_message`, rồi đúng loại kết nối).

        Trả về None khi máy kia đóng gọn ở ranh giới message. Lỗi khung → FramingError;
        message sai (kể cả UnknownMessageType, WrongConnectionKind) → MessageError;
        lỗi socket/TLS hoặc kết nối đã đóng → ConnectionLostError. Gọi khi một `receive`
        khác đang chờ → RuntimeError. Trên kết nối dữ liệu → ValueError ngay, trước mọi
        I/O (dùng `read_block` / `read_raw`).

        Không tự đặt thời gian chờ; bên gọi bọc trong `asyncio.timeout`. Bị hủy khi đã đọc
        một phần khung → kết nối bị đóng ngay (abort), vì phần đã đọc không trả lại được và
        đọc tiếp sẽ lệch khung; lần dùng sau → ConnectionLostError. Bị hủy khi chưa đọc
        byte nào của khung → kết nối vẫn dùng được, message kế tiếp không bị mất. Chiều gửi
        đã khóa vì máy kia đóng gọn (xem `send`) không ảnh hưởng `receive`.

        Header vượt trần → abort rồi FramingError (protocol mục 2.3): phần thân chưa đọc
        thì đọc tiếp sẽ lệch khung; lần dùng sau → ConnectionLostError. Thân sai (JSON hỏng,
        MessageError) thì không abort: khung đã đọc trọn, bên gọi còn đóng gọn được (ví dụ
        `ControlChannel` gửi nốt `pong` đang chờ).
        """
        if self._kind in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA):
            raise ValueError("kết nối dữ liệu không chở message: dùng read_block / read_raw")
        if self._closed:
            raise ConnectionLostError("kết nối đã đóng")
        if self._receiving:
            raise RuntimeError("đang có một receive() khác chờ trên kết nối này")
        self._receiving = True
        self._frame_started = False
        try:
            header = await self._read_exactly(HEADER.size, at_boundary=True)
            if header is None:
                return None
            try:
                length = decode_header(header, _max_size(self._kind))
            except FramingError:
                log.debug("%r: header vượt trần, abort", self)
                self._abort()
                raise
            body = await self._read_exactly(length, at_boundary=False)
            assert body is not None
            msg = parse_message(decode_body(body))
            check_message_kind(self._kind, msg)
            return msg
        except asyncio.CancelledError:
            if self._frame_started:
                log.debug("%r: nhận bị hủy giữa khung, abort", self)
                self._abort()
            raise
        finally:
            self._receiving = False

    async def _read_exactly(self, n: int, *, at_boundary: bool) -> bytearray | None:
        """Đọc đúng `n` byte; báo keepalive sau **mỗi** lần đọc được dữ liệu.

        Trả về chính bộ đệm đã đọc (không chép sang `bytes`: `decode_body` nhận `bytearray`).
        EOF trước byte đầu tiên khi `at_boundary` → None; EOF giữa chừng → FramingError.
        """
        buf = bytearray()
        while len(buf) < n:
            try:
                chunk = await self._reader.read(min(n - len(buf), _READ_CHUNK))
            except OSError as e:  # gồm ssl.SSLError
                raise ConnectionLostError(f"đọc thất bại: {type(e).__name__}") from e
            if self._closed:
                raise ConnectionLostError("kết nối đã đóng")
            if not chunk:
                if at_boundary and not buf:
                    return None
                raise FramingError(f"kết nối bị cắt: mới nhận {len(buf)}/{n} byte")
            buf += chunk
            self._frame_started = True
            if self._on_received is not None:
                self._on_received()
        return buf

    # ---- Kết nối dữ liệu -------------------------------------------------------------------
    # Thứ tự kiểm trong mọi `read_*` / `write_*`: sai loại kết nối → ValueError; tham số sai
    # → ValueError; kết nối đã đóng → ConnectionLostError; đang có `read_*` khác chờ →
    # RuntimeError (chỉ với `read_*`). Mọi lỗi đọc hay ghi khác đều để lại `closed` là True.

    def _require_data(self, name: str) -> None:
        if self._kind not in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA):
            raise ValueError(
                f"{name} chỉ dùng trên kết nối dữ liệu, không dùng trên kết nối {self._kind.value}"
            )

    async def write_raw(
        self,
        data: bytes | bytearray | memoryview,
        *,
        before_chunk: BeforeChunk | None = None,
        on_bytes: OnBytes | None = None,
    ) -> None:
        """Ghi byte thô lên kết nối dữ liệu, theo đoạn ≤ `_SEND_CHUNK`.

        Độ dài là số byte của buffer (`nbytes`), không phải `len(data)`. Móc
        `before_chunk(n)` được gọi trước mỗi đoạn. `data` rỗng trên kết nối còn mở thì
        không làm gì (không gọi móc). Tham số, chia đoạn, kiểm đóng, lỗi, hủy và ý nghĩa của
        “trả về thành công”: như `write_block`, với cả lần gọi là một khung.
        """
        self._require_data("write_raw")
        _check_before_chunk(before_chunk)
        _check_on_bytes(on_bytes)
        view = _byte_view(data, "data")
        immutable = data if type(data) is bytes else None
        try:
            if self._closed:
                raise ConnectionLostError("kết nối đã đóng")
            if view.nbytes:
                await self._write_frame(None, view, before_chunk, on_bytes, immutable_src=immutable)
        finally:
            view.release()

    async def write_block(
        self,
        index: int,
        sha256: bytes,
        payload: bytes | bytearray | memoryview,
        *,
        before_chunk: BeforeChunk | None = None,
        on_bytes: OnBytes | None = None,
    ) -> None:
        """Ghi một khung khối: header 41 byte rồi payload (protocol mục 4.2).

        Không băm lại payload: `sha256` là hash bên gọi đã tính. Tham số sai (`index`
        ngoài 0…2³²−1, `sha256` không phải đúng 32 byte kiểu `bytes`, payload không phải
        `bytes` / `bytearray` / `memoryview` liền, rỗng hay dài hơn `BLOCK_SIZE` byte,
        `before_chunk` không gọi được) → ValueError, trước mọi I/O. Kết nối đã đóng →
        ConnectionLostError, kiểm cả trước và ngay sau khi lấy được khóa gửi (trước móc
        đầu tiên).

        Giữ khóa gửi cả lần gọi, nên các lần ghi đồng thời không xen byte vào nhau. Header
        được ghi bằng **một** lần `write` (không chia đoạn, không gọi móc, không `drain`
        riêng). Payload được ghi theo đoạn ≤ `_SEND_CHUNK` (đọc lúc dùng); với mỗi đoạn:
        `await before_chunk(n)` (móc giới hạn tốc độ, chỉ tính payload), kiểm đóng, ghi một
        bản chép của đoạn, rồi `drain()` tối đa `DRAIN_TIMEOUT`.

        Kiểm đóng (ngay trước header và trước mỗi đoạn): kết nối đã đóng, hoặc máy kia đã
        đóng (`transport.is_closing()`: đã nhận close_notify; `reader.at_eof()`: đã nhận
        FIN, mà bên nhận file không bao giờ gửi gì) → abort nếu chưa, rồi
        ConnectionLostError. Lý do: sau close_notify hay FIN, asyncio bỏ byte ghi mà không
        báo lỗi, và `drain()` vẫn trả về ngay. Lỗi socket/TLS, hoặc một đoạn `drain()`
        quá `DRAIN_TIMEOUT` → abort rồi ConnectionLostError (protocol mục 2.3).

        Móc raise (mọi ngoại lệ, kể cả ConnectionLostError của một kết nối khác mà móc
        dùng), hoặc bị hủy (kể cả trong lúc móc đang ngủ): đã ghi ít nhất một byte của
        khung → abort, vì máy kia có thể đã nhận nửa khung; chưa ghi byte nào (kể cả đang
        chờ khóa gửi) → kết nối vẫn dùng được. Ngoại lệ của móc bay ra nguyên trạng.

        Trả về thành công chỉ nghĩa là byte đã giao xuống TLS và hệ điều hành, không phải
        máy kia đã nhận: sự thật là bitfield của bên nhận. Giới hạn còn lại: máy kia gửi
        byte rác rồi FIN thì `reader.at_eof()` còn False (`net` không đọc chỗ rác đó), nên
        vẫn có thể có một khoảng ngắn byte bị bỏ âm thầm, tới khi transport đóng hẳn. Sau
        khi hàm trả về, kết nối không giữ tham chiếu tới `payload` (mỗi đoạn đã được chép):
        bên gọi sửa hay dùng lại buffer được.
        """
        self._require_data("write_block")
        _check_before_chunk(before_chunk)
        _check_on_bytes(on_bytes)
        view = _byte_view(payload, "payload")
        immutable = payload if type(payload) is bytes else None
        try:
            header = pack_header(index, view.nbytes, sha256)  # tham số sai → ValueError
            if self._closed:
                raise ConnectionLostError("kết nối đã đóng")
            await self._write_frame(header, view, before_chunk, on_bytes, immutable_src=immutable)
        finally:
            view.release()

    async def write_stream_block(
        self,
        file_index: int,
        index: int,
        sha256: bytes,
        payload: bytes | bytearray | memoryview,
        *,
        compressed: bool = False,
        before_chunk: BeforeChunk | None = None,
        on_bytes: OnBytes | None = None,
    ) -> None:
        """Ghi một khung khối trên luồng bền vững `DataStreamOpen` (`0x04` hoặc `0x05` zstd)."""
        self._require_data("write_stream_block")
        _check_before_chunk(before_chunk)
        _check_on_bytes(on_bytes)
        view = _byte_view(payload, "payload")
        immutable = payload if type(payload) is bytes else None
        try:
            header = pack_stream_header(file_index, index, view.nbytes, sha256, compressed=compressed)
            if self._closed:
                raise ConnectionLostError("kết nối đã đóng")
            await self._write_frame(header, view, before_chunk, on_bytes, immutable_src=immutable)
        finally:
            view.release()

    async def write_swarm_block(
        self,
        file_index: int,
        index: int,
        sha256: bytes,
        payload: bytes | bytearray | memoryview,
        *,
        before_chunk: BeforeChunk | None = None,
        on_bytes: OnBytes | None = None,
    ) -> None:
        """Ghi một khung khối swarm (`file_index`, `index`, `length`, `sha256`)."""
        self._require_data("write_swarm_block")
        _check_before_chunk(before_chunk)
        _check_on_bytes(on_bytes)
        view = _byte_view(payload, "payload")
        immutable = payload if type(payload) is bytes else None
        try:
            header = pack_swarm_header(file_index, index, view.nbytes, sha256)
            if self._closed:
                raise ConnectionLostError("kết nối đã đóng")
            await self._write_frame(header, view, before_chunk, on_bytes, immutable_src=immutable)
        finally:
            view.release()

    async def _write_frame(
        self,
        header: bytes | None,
        view: memoryview,
        before_chunk: BeforeChunk | None,
        on_bytes: OnBytes | None = None,
        *,
        immutable_src: bytes | None = None,
    ) -> None:
        """Vòng ghi một khung của kết nối dữ liệu (xem `write_block`); tham số đã kiểm."""
        async with self._send_lock:
            # Kiểm lại sau khi chờ khóa, trước móc: không gọi móc (trừ token) cho kết nối chết.
            if self._closed:
                raise ConnectionLostError("kết nối đã đóng")
            written = False  # đã đưa ít nhất một byte của khung xuống writer
            # Khi không có móc giới hạn tốc độ và không bị test vá `_SEND_CHUNK`, dùng đoạn 256 KiB
            # để giảm số lần copy và số lần gọi `drain()` trên đường truyền Wi-Fi.
            fast_path = before_chunk is None and _SEND_CHUNK == 64 * 1024
            chunk_size = _DATA_SEND_CHUNK if fast_path else _SEND_CHUNK
            try:
                total = view.nbytes
                if header is not None and fast_path and total > 0:
                    # Gộp header với mảnh payload đầu tiên (đủ 1 đoạn `chunk_size`) để giảm từ 5 xuống 4 lần
                    # `_put` mỗi khối 1 MiB và tránh phát 1 TLS record/TCP packet 41–45 B rời.
                    first_end = min(total, chunk_size)
                    if on_bytes is not None:
                        on_bytes(first_end)
                    written = True
                    if immutable_src is not None:
                        first_body = immutable_src if first_end == total else immutable_src[:first_end]
                    else:
                        first_body = bytes(view[:first_end])
                    self._put(header + first_body)
                    if first_end == total or self._writer.transport.get_write_buffer_size() > DATA_WRITE_LOW:
                        await self._drain_data()
                    start = first_end
                else:
                    if header is not None:
                        written = True
                        self._put(header)
                    start = 0
                while start < total:
                    end = min(total, start + chunk_size)
                    n = end - start
                    if before_chunk is not None:
                        await before_chunk(n)
                    elif on_bytes is not None:
                        on_bytes(n)
                    written = True
                    if immutable_src is not None:
                        chunk: bytes | memoryview = (
                            immutable_src if (start == 0 and end == total) else view[start:end]
                        )
                    else:
                        chunk = bytes(view[start:end])  # chép: không giữ buffer của bên gọi
                    self._put(chunk)
                    if (
                        not fast_path
                        or end == total
                        or self._writer.transport.get_write_buffer_size() > DATA_WRITE_LOW
                    ):
                        await self._drain_data()
                    start = end
            except BaseException:
                # Lỗi gửi (`_put`, `_drain_data`) đã cắt kết nối. Còn lại là móc raise (kể cả
                # ConnectionLostError của một kết nối khác mà móc dùng) hoặc bị hủy: kết nối
                # chưa đóng, mà máy kia có thể đã nhận nửa khung → không dùng tiếp được.
                if written and not self._closed:
                    log.debug("%r: ghi bị ngắt giữa khung, abort", self)
                    self._abort()
                raise
            if self._closed:
                raise ConnectionLostError("kết nối đã đóng trong lúc gửi")

    def _put(self, chunk: bytes | memoryview) -> None:
        """Kiểm đóng (xem `write_block`) rồi đưa `chunk` xuống writer, không chờ."""
        if self._closed:
            raise ConnectionLostError("kết nối đã đóng")
        if self._writer.transport.is_closing() or self._reader.at_eof():
            log.debug("%r: máy kia đã đóng kết nối trong lúc gửi, abort", self)
            self._abort()
            raise ConnectionLostError("máy kia đã đóng kết nối")
        try:
            self._writer.write(chunk)
        except OSError as e:  # gồm ssl.SSLError
            self._abort()
            raise ConnectionLostError(f"gửi thất bại: {type(e).__name__}") from e

    async def _drain_data(self) -> None:
        try:
            await _drain(self._writer)
        except OSError as e:  # gồm ssl.SSLError và TimeoutError (drain quá DRAIN_TIMEOUT)
            self._abort()
            raise ConnectionLostError(f"gửi thất bại: {type(e).__name__}") from e

    async def read_raw(
        self, n: int, *, at_boundary: bool, idle_timeout: float | None = None
    ) -> bytearray | None:
        """Đọc đúng `n` byte (1…`BLOCK_SIZE`) từ kết nối dữ liệu; trả một `bytearray` mới.

        `at_boundary=True` nghĩa là đây là đầu một khung: EOF trước byte đầu → None (kết
        nối không tự đóng; gọi lại vẫn None). None chỉ nghĩa là “không còn khung nào”, không
        chứng minh máy kia đã gửi xong hay đã đóng gọn (asyncio coi FIN không kèm
        close_notify là EOF sạch). EOF sau khi đã đọc ít nhất một byte, hoặc EOF khi
        `at_boundary=False` → abort rồi ConnectionLostError: đứt giữa khung là đứt kết nối
        bình thường, không phải khung sai (protocol mục 4.2).

        Đọc theo đoạn ≤ `_READ_CHUNK` (không dùng `readexactly`), nên bộ đệm của
        `StreamReader` vẫn có trần và backpressure vẫn chạy; bộ đệm trả về lớn dần theo byte
        thực nhận. Đang chờ socket mà không có byte nào trong `idle_timeout` giây (None:
        đọc `IDLE_TIMEOUT` lúc gọi) → abort rồi IdleTimeout. Đồng hồ đặt lại mỗi khi có
        byte; thời gian không gọi đọc không tính. Hạn bắn khi kết nối đã đóng (`close()` /
        `abort()` đang chạy) → ConnectionLostError, không phải IdleTimeout. Lỗi
        socket/TLS → abort rồi ConnectionLostError.

        Tham số sai (`n` không phải số nguyên 1…`BLOCK_SIZE`, `at_boundary` không phải
        bool, `idle_timeout` không phải số dương hữu hạn) → ValueError. Đọc và ghi đồng
        thời trên cùng kết nối thì được. Bị hủy khi `at_boundary=True` và chưa đọc byte nào
        → kết nối vẫn dùng được; mọi trường hợp khác → abort.
        """
        self._require_data("read_raw")
        if type(n) is not int or not 1 <= n <= BLOCK_SIZE:
            raise ValueError(f"n phải là số nguyên 1…{BLOCK_SIZE}")
        if type(at_boundary) is not bool:
            raise ValueError("at_boundary phải là bool")
        timeout = _idle_timeout(idle_timeout)
        self._start_reading()
        idle = asyncio.timeout(timeout)
        try:
            async with idle:
                return await self._read_data(n, at_boundary=at_boundary, idle=idle, timeout=timeout)
        except TimeoutError as e:
            raise self._idle_error(idle, timeout) from e
        except asyncio.CancelledError:
            if self._frame_started or not at_boundary:
                log.debug("%r: đọc bị hủy giữa khung, abort", self)
                self._abort()
            raise
        finally:
            self._receiving = False

    async def read_block(
        self, *, size: int, idle_timeout: float | None = None
    ) -> tuple[BlockHeader, bytearray] | None:
        """Đọc một khung khối của file `size` byte; trả `(header, payload)` hoặc None.

        Đọc header 41 byte ở ranh giới khung, giải mã (`parse_header`) và đối chiếu với
        `size` (`check_block`) **trước khi** đọc payload (protocol mục 4.2): sai → abort
        rồi BlockError, payload không bị đọc. Đúng → đọc đúng `header.length` byte payload
        vào một `bytearray` mới. Không băm payload và không kiểm thứ tự `block_index`: tầng
        trên so `sha256` (ngoài event loop) và đếm khối sai (`teleport.core.transfer`), không
        phải kiểm lại header.

        EOF trước byte đầu của header → None (như `read_raw` với `at_boundary=True`); EOF
        giữa header hay giữa payload → abort rồi ConnectionLostError, không phải BlockError.
        Hạn chờ đọc, lỗi socket và thứ tự kiểm như `read_raw`; `size` không phải số nguyên
        0…`MAX_FILE_SIZE` → ValueError. BlockError là lớp con của ValueError: bên gọi bắt
        BlockError trước. Bị hủy khi chưa có byte nào của header → kết nối vẫn dùng được;
        còn lại → abort.
        """
        self._require_data("read_block")
        if type(size) is not int or not 0 <= size <= MAX_FILE_SIZE:
            raise ValueError(f"size phải là số nguyên 0…{MAX_FILE_SIZE}")

        def _parse_and_check(raw: bytearray) -> tuple[BlockHeader, int]:
            header = parse_header(raw)
            check_block(header, size)
            return header, header.length

        return await self._read_checked_block(BLOCK_HEADER.size, _parse_and_check, idle_timeout)

    async def read_swarm_block(
        self, *, file_sizes: Sequence[int], idle_timeout: float | None = None
    ) -> tuple[SwarmBlockHeader, bytearray] | None:
        """Đọc một khung khối swarm (header 45 byte + payload) đối chiếu bảng `file_sizes`."""
        self._require_data("read_swarm_block")
        sizes: Sequence[int]
        if isinstance(file_sizes, ValidatedFileSizes):
            sizes = file_sizes.sizes
        else:
            if isinstance(file_sizes, (str, bytes, bytearray)) or not isinstance(file_sizes, Sequence):
                raise ValueError("file_sizes phải là danh sách kích thước file")
            checked = list(file_sizes)
            if not checked:
                raise ValueError("file_sizes không được rỗng")
            for s in checked:
                if type(s) is not int or not 0 <= s <= MAX_FILE_SIZE:
                    raise ValueError(f"size phải là số nguyên 0…{MAX_FILE_SIZE}")
            sizes = checked

        def _parse_and_check(raw: bytearray) -> tuple[SwarmBlockHeader, int]:
            header = parse_swarm_header(raw)
            check_swarm_block(header, sizes)
            return header, header.length

        return await self._read_checked_block(SWARM_BLOCK_HEADER.size, _parse_and_check, idle_timeout)

    async def read_stream_block(
        self,
        *,
        file_sizes: Sequence[int],
        idle_timeout: float | None = None,
    ) -> tuple[StreamBlockHeader, bytes | bytearray] | None:
        """Đọc một khung khối `0x04` trên luồng bền vững `DataStreamOpen`."""
        self._require_data("read_stream_block")
        sizes: Sequence[int]
        if isinstance(file_sizes, ValidatedFileSizes):
            sizes = file_sizes.sizes
        else:
            if isinstance(file_sizes, (str, bytes, bytearray)) or not isinstance(file_sizes, Sequence):
                raise ValueError("file_sizes phải là danh sách kích thước file")
            checked = list(file_sizes)
            if not checked:
                raise ValueError("file_sizes không được rỗng")
            for s in checked:
                if type(s) is not int or not 0 <= s <= MAX_FILE_SIZE:
                    raise ValueError(f"size phải là số nguyên 0…{MAX_FILE_SIZE}")
            sizes = checked

        def _parse_and_check(raw: bytearray) -> tuple[StreamBlockHeader, int]:
            header = parse_stream_header(raw)
            check_stream_block(header, sizes)
            return header, header.length

        res = await self._read_checked_block(STREAM_BLOCK_HEADER.size, _parse_and_check, idle_timeout)
        if res is None:
            return None
        header, payload = res
        if header.compressed:
            expected_len = block_length(sizes[header.file_index], header.index)
            try:
                plain = await asyncio.to_thread(decompress_block, payload, expected_len)
            except BlockError:
                log.debug("%r: giải nén khối zstd sai, cắt", self)
                self._abort()
                raise
            return header, plain
        return header, payload

    async def _read_checked_block(
        self,
        header_size: int,
        parse_and_check: Callable[[bytearray], tuple[_H, int]],
        idle_timeout: float | None,
    ) -> tuple[_H, bytearray] | None:
        timeout = _idle_timeout(idle_timeout)
        self._start_reading()
        idle = asyncio.timeout(timeout)
        try:
            async with idle:
                raw = await self._read_data(header_size, at_boundary=True, idle=idle, timeout=timeout)
                if raw is None:
                    return None
                try:
                    header, length = parse_and_check(raw)
                except BlockError:
                    log.debug("%r: header khối sai, cắt", self)  # không ghi nội dung header
                    self._abort()
                    raise
                payload = await self._read_data(length, at_boundary=False, idle=idle, timeout=timeout)
                assert payload is not None
                return header, payload
        except TimeoutError as e:
            raise self._idle_error(idle, timeout) from e
        except asyncio.CancelledError:
            if self._frame_started:
                log.debug("%r: đọc bị hủy giữa khung, abort", self)
                self._abort()
            raise
        finally:
            self._receiving = False

    def _start_reading(self) -> None:
        if self._closed:
            raise ConnectionLostError("kết nối đã đóng")
        if self._receiving:
            raise RuntimeError("đang có một read_* khác chờ trên kết nối này")
        self._receiving = True
        self._frame_started = False

    async def _read_data(
        self, n: int, *, at_boundary: bool, idle: asyncio.Timeout, timeout: float
    ) -> bytearray | None:
        """Đọc đúng `n` byte theo đoạn ≤ `_READ_CHUNK`; mỗi lần có byte thì dời hạn `idle`.

        Một hạn cho cả lần gọi `read_*`, dời bằng `reschedule` thay vì tạo một timer cho
        mỗi đoạn. EOF: xem `read_raw`.
        """
        loop = asyncio.get_running_loop()
        reader_limit = getattr(self._reader, "_limit", 0)
        read_chunk = (
            _DATA_READ_CHUNK
            if (not at_boundary and _READ_CHUNK == 64 * 1024 and reader_limit >= _DATA_READ_CHUNK)
            else _READ_CHUNK
        )
        chunks: list[bytes] = []  # chỉ tích lũy byte thực nhận, không cấp sẵn `n` byte (chống DoS OOM)
        got = 0
        last_reschedule = loop.time()
        reschedule_step = min(0.5, timeout * 0.25)
        while got < n:
            try:
                chunk = await self._reader.read(min(n - got, read_chunk))
            except OSError as e:  # gồm ssl.SSLError, ConnectionResetError
                self._abort()
                raise ConnectionLostError(f"đọc thất bại: {type(e).__name__}") from e
            if self._closed:
                raise ConnectionLostError("kết nối đã đóng")
            if not chunk:
                if at_boundary and not got:
                    return None
                self._abort()
                raise ConnectionLostError(f"kết nối bị cắt giữa khung: mới nhận {got}/{n} byte")
            chunks.append(chunk)
            got += len(chunk)
            self._frame_started = True
            now = loop.time()
            if now - last_reschedule >= reschedule_step:
                idle.reschedule(now + timeout)
                last_reschedule = now
        if not chunks:
            return bytearray()
        if len(chunks) == 1:
            return bytearray(chunks[0])
        buf = bytearray(got)
        mv = memoryview(buf)
        pos = 0
        for part in chunks:
            end = pos + len(part)
            mv[pos:end] = part
            pos = end
        mv.release()
        return buf

    def _idle_error(self, idle: asyncio.Timeout, timeout: float) -> ConnectionLostError:
        """Lỗi cho TimeoutError vừa thoát khỏi hạn chờ đọc; cắt kết nối nếu chưa đóng."""
        if self._closed:  # close() / abort() đang chạy: lỗi phản ánh nguyên nhân thật
            return ConnectionLostError("kết nối đã đóng")
        self._abort()
        if not idle.expired():  # phòng thủ: TimeoutError không phải của hạn chờ đọc
            return ConnectionLostError("đọc thất bại: TimeoutError")
        log.debug("%r: không nhận được byte nào trong %.1f s, cắt", self, timeout)
        return IdleTimeout(f"không nhận được byte nào trong {timeout:g} s")

    # ---- Đóng ------------------------------------------------------------------------------

    def _abort(self) -> None:
        self._closed = True
        _abort(self._writer)
        self._close_done.set()

    def abort(self) -> None:
        """Cắt kết nối ngay: đóng transport, không gửi close_notify, không chờ.

        Gọi nhiều lần không lỗi. Lần dùng sau → ConnectionLostError; một `read_*` /
        `receive` đang chờ cũng ném ConnectionLostError. Không hứa gửi TCP RST: hệ điều
        hành chỉ gửi RST khi còn dữ liệu chưa đọc. Dùng khi bỏ dở kết nối dữ liệu, hay khi
        tầng trên từ chối nó sau khi kiểm `data_open` (protocol mục 4.1).
        """
        self._close_called = True
        self._abort()

    async def close(self) -> None:
        """Đóng gọn (TLS close_notify) và chờ máy kia trả close_notify; quá hạn thì abort.

        Hạn là tổng cả lần đóng: `CLOSE_TIMEOUT` với kết nối ghép đôi và điều khiển,
        `DRAIN_TIMEOUT` với kết nối dữ liệu, để bên đọc chậm vẫn đọc hết phần đuôi còn
        trong bộ đệm; quá hạn thì phần đuôi chưa tới được gửi lại theo `resume`, như một
        lần đứt kết nối dữ liệu (protocol mục 2.3). `ssl_shutdown_timeout` của transport
        được đặt lúc mở, không nhỏ hơn hạn này.

        Kết nối ghép đôi và điều khiển: trong lúc chờ close_notify, dữ liệu máy kia gửi sau
        close_notify của ta (ping, message) bị đọc bỏ, không giao cho tầng trên, để transport
        không bị cắt (RST) làm máy kia mất phần đuôi ta đã gửi (`_discard_after_close_notify`).
        Đọc bỏ có trần theo loại kết nối (`_DISCARD_LIMIT_PAIRING`, `_DISCARD_LIMIT_CONTROL`):
        máy kia gửi quá trần thì kết nối bị cắt như trước.
        Kết nối dữ liệu giữ hành vi cũ: dữ liệu chỉ đi một chiều, bên nhận đóng giữa chừng
        thì RST là đúng ý, để bên gửi dừng ngay.

        Gọi nhiều lần hay đồng thời đều được, không raise; các lời gọi sau chờ lời gọi đầu.
        Bị hủy giữa chừng thì abort rồi mới để CancelledError bay ra.
        """
        self._close_called = True
        if self._closed:
            await self._close_done.wait()
            return
        self._closed = True
        timeout = (
            DRAIN_TIMEOUT if self._kind in (ConnectionKind.DATA, ConnectionKind.QUICK_DATA) else CLOSE_TIMEOUT
        )
        try:
            if self._kind is ConnectionKind.PAIRING:
                _discard_after_close_notify(self._writer, limit=_DISCARD_LIMIT_PAIRING)
            elif self._kind in (ConnectionKind.CONTROL, ConnectionKind.QUICK_CONTROL):
                _discard_after_close_notify(self._writer, limit=_DISCARD_LIMIT_CONTROL)
            self._writer.close()
            async with asyncio.timeout(timeout):
                await self._writer.wait_closed()
        except Exception as e:  # hết giờ, lỗi SSL/socket khi đóng
            log.debug("%r: đóng gọn thất bại (%s), abort", self, type(e).__name__)
            _abort(self._writer)
        except BaseException:  # bị hủy
            _abort(self._writer)
            raise
        finally:
            self._close_done.set()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.close()
