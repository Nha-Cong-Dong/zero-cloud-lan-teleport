"""Message điều khiển: kiểu dữ liệu và kiểm tra hợp lệ từng trường.

Đặc tả ở docs/protocol.md mục 3. Module này nhận dict đã giải mã từ khung
(`teleport.core.framing`) và trả về dataclass đã kiểm tra; chiều ngược lại
`to_dict` cho ra dict để mã hóa thành khung.

Mọi message đến từ máy khác nên không bao giờ được tin: kiểu, độ dài và giá trị
của từng trường đều được kiểm trong `__post_init__`, nên kể cả dataclass tạo
bằng tay với giá trị sai cũng raise `MessageError`.

Bảng loại kết nối (`ConnectionKind`, `allowed_types`, `opening_kind`,
`check_message_kind`) quy định message nào hợp lệ trên loại kết nối nào (mục 2.1, 3.3).

Message truyền file (`data_open`, `offer`, `accept`, `reject`, `resume`, `complete`,
`verified`, `cancel`) chỉ được kiểm những gì kiểm được từ riêng message đó; các luật
cần trạng thái (`file_index` < số file của `offer`, độ dài bitfield theo số khối, `seq`
khớp `resume` gần nhất…) là việc của máy trạng thái truyền file.

Message `clipboard` cũng vậy: ở đây chỉ kiểm dạng từng trường của **một mảnh**. Trần
dung lượng theo `kind`, `count` ≤ `total`, cỡ mảnh và mọi luật so với clip đang ráp là
việc của `teleport.core.clipboard` (bỏ clip, không đóng kết nối; protocol mục 3.3), để bản
sau nâng trần thì bản này chỉ bỏ clip. `Clipboard.data` không bao giờ hiện trong `repr`
hay thông điệp lỗi (mvp N9).
"""

from __future__ import annotations

import base64
import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import MISSING, dataclass, field, fields
from enum import StrEnum
from typing import Any, ClassVar

from teleport.core.bitfield import MAX_BITFIELD_BASE64_LEN, MAX_BITFIELD_BYTES, decode_base64
from teleport.core.blocks import BLOCK_SIZE, DIGEST_SIZE, MAX_BLOCKS, MAX_FILE_SIZE
from teleport.core.pairing_code import PROOF_SIGNATURE_SIZE

PROTOCOL_VERSION = 1
PROTOCOL_VERSION_V2 = 2
SUPPORTED_PROTOCOLS = (PROTOCOL_VERSION, PROTOCOL_VERSION_V2)

CAPABILITY_STEALTH_V2 = "stealth-v2"
CAPABILITY_RELAY_V2 = "relay-v2"
CAPABILITY_FOLDER_SYNC_V1 = "folder-sync-v1"

MAX_RELAY_PEERS = 64
MAX_RELAY_ROUTE_ID_LEN = 64
MAX_RELAY_HOPS = 8
MAX_RELAY_CIPHERTEXT_B64_LEN = 360_000  # ~256 KiB payload + tag mã hóa base64
RELAY_STATUS_CODES = frozenset(
    {"ok", "route_unreachable", "hop_limit_exceeded", "buffer_full", "relay_disabled"}
)


def negotiate_protocol(
    local_supported: Sequence[int],
    peer_protocol: int,
    peer_capabilities: Sequence[str] = (),
) -> int:
    """Đàm phán phiên bản giao thức hiệu dụng với peer (0 = không tương thích).

    - Hai máy cùng hỗ trợ `2` và peer gửi `protocol=2` → `2`.
    - Peer gửi `protocol=1` (tương thích ngược Android/Desktop v1) nhưng mang capability
      `relay-v2` hoặc `stealth-v2` khi máy này hỗ trợ `2` → trả `2` (nâng cấp tính năng
      mềm trên đường dây v1).
    - Peer gửi `protocol=1` thuần → `1`.
    - Peer gửi phiên bản không có trong `local_supported` → `0`.
    """
    if type(peer_protocol) is not int or peer_protocol < 1:
        return 0
    if peer_protocol not in local_supported:
        return 0
    if peer_protocol == PROTOCOL_VERSION_V2:
        return PROTOCOL_VERSION_V2
    if PROTOCOL_VERSION_V2 in local_supported and (
        CAPABILITY_RELAY_V2 in peer_capabilities or CAPABILITY_STEALTH_V2 in peer_capabilities
    ):
        return PROTOCOL_VERSION_V2
    return peer_protocol


CAP_SWARM_V1 = "swarm-v1"
CAP_PAUSE_V1 = "pause-v1"
CAP_STREAM_V1 = "stream-v1"
CAP_MULTI_STREAM_V1 = "multi-stream-v1"
CAP_SELECTIVE_V1 = "selective-v1"
CAP_ZSTD_V1 = "zstd-v1"
CAP_QUICK_RECV_V1 = "quick-recv-v1"
MAX_DATA_STREAMS = 4
MAX_CAPABILITIES = 16
MAX_CAPABILITY_LEN = 32
MAX_SWARM_PEERS = 32
MAX_SWARM_HASH_BATCH = 128
MAX_SWARM_BLOCK_LIST = 64
_MAX_SWARM_HASHES_BASE64_LEN = ((MAX_SWARM_HASH_BATCH * DIGEST_SIZE + 2) // 3) * 4
MAX_NAME_LEN = 64
MAX_APP_VERSION_LEN = 32
MAX_CERT_PEM_LEN = 8192
# Số nguyên lớn nhất mà JSON trao đổi an toàn giữa mọi bộ giải mã (số thực 64 bit
# biểu diễn chính xác). Cận trên của `t` (ping/pong), `seq`/`resume_seq`, `mtime`.
MAX_SAFE_INTEGER = 2**53 - 1
MAX_OFFER_FILES = 1_000_000
OFFER_CHUNK_TARGET_BYTES = 512 * 1024  # mục tiêu mỗi khung `offer` / `offer_chunk` (≤ MAX_MESSAGE_SIZE)
MAX_OFFER_CHUNKS = 200_000
MAX_PENDING_CHUNKED_OFFERS = 8
MAX_FILE_NAME_BYTES = 255  # độ dài tên file trong `offer`, tính bằng byte UTF-8
MAX_REL_PATH_BYTES = 4096  # độ dài đường dẫn tương đối trong `offer`, tính bằng byte UTF-8
MAX_DELTA_PROBE = 256  # số khối tối đa trong một message `delta_probe` / `delta_match`
MAX_CLIP_KIND_LEN = 64
MAX_CHAT_TEXT_BYTES = 16 * 1024  # giới hạn kích thước một tin nhắn văn bản trực tiếp (UTF-8)

CERT_PEM_HEADER = "-----BEGIN CERTIFICATE-----"

# Dùng re.fullmatch với lớp ký tự ASCII: `$` khớp cả trước "\n" cuối chuỗi, còn
# `\d`/`isdigit` nhận cả chữ số Unicode (ví dụ chữ số toàn chiều rộng).
_DEVICE_ID_RE = re.compile(r"[0-9a-f]{32}")
_HEX32_BYTES_RE = re.compile(r"[0-9a-f]{64}")
_SIGNATURE_HEX_LEN = 2 * PROOF_SIGNATURE_SIZE  # 128 ký tự hex = 64 byte r ‖ s
_SIGNATURE_RE = re.compile(rf"[0-9a-f]{{{_SIGNATURE_HEX_LEN}}}")
_REASON_RE = re.compile(r"[a-z_]{1,32}")
_OS_RE = re.compile(r"[a-z0-9_]{1,16}")
_CAPABILITY_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")

# Ký tự cấm trong tên hiển thị, ngoài nhóm Cc (điều khiển) và Cs (surrogate lẻ):
# xuống dòng Unicode, ký tự vô hình và ký tự điều khiển hướng chữ (dùng để giả
# mạo tên, ví dụ "a<U+202E>b" hiện thành chữ đảo ngược). ZWJ U+200D vẫn hợp lệ vì
# emoji ghép (gia đình, cờ…) cần nó. Viết bằng escape, không dùng ký tự thật, để
# mã nguồn không chứa ký tự ẩn (kiểu tấn công "trojan source").
_FORBIDDEN_CHARS = frozenset(
    "\u2028\u2029"  # phân cách dòng / đoạn
    "\u200b\ufeff\u2060"  # khoảng trắng độ rộng 0, BOM, word joiner
    "\u200e\u200f"  # LRM, RLM
    "\u202a\u202b\u202c\u202d\u202e"  # LRE, RLE, PDF, LRO, RLO
    "\u2066\u2067\u2068\u2069"  # LRI, RLI, FSI, PDI
)
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cs"})
# Tên file chỉ bị từ chối vì Cc/Cs (Cs không mã hóa được UTF-8); ký tự hướng chữ, ký tự
# vô hình… là việc của bộ làm sạch tên file bên nhận, vốn biến đổi chứ không từ chối.
# Regex biên dịch sẵn thay cho `unicodedata.category` từng ký tự, vì `offer` 1000 tên được
# kiểm ngay trên event loop. Cc là U+0000–U+001F và U+007F–U+009F, Cs là U+D800–U+DFFF;
# Unicode cam kết không đổi hai tập này (test so với `unicodedata` trên mọi code point).
_FILE_NAME_FORBIDDEN_RE = re.compile("[\\x00-\\x1f\\x7f-\\x9f\\ud800-\\udfff]")
# `kind` của `clipboard`: kiểu MIME viết thường, phần sau `/` tùy chọn (protocol mục 3.3).
_CLIP_KIND_RE = re.compile(r"[a-z0-9][a-z0-9.+-]*(?:/[a-z0-9][a-z0-9.+-]*)?")
# `json.loads` tạo được surrogate lẻ từ `"\ud800"`; chuỗi như vậy không mã hóa được UTF-8.
_SURROGATE_RE = re.compile("[\\ud800-\\udfff]")


class MessageError(ValueError):
    """Message không hợp lệ: không phải object, thiếu trường, sai kiểu hoặc sai giá trị."""


class UnknownMessageType(MessageError):
    """Trường `type` là chuỗi hợp lệ nhưng chưa biết (có thể do bên kia dùng bản mới hơn)."""


class OsName(StrEnum):
    """Hệ điều hành chuẩn trong `hello.os`. Chỉ dùng để so sánh: `Hello.os` luôn là `str`."""

    WINDOWS = "windows"
    MACOS = "macos"
    LINUX = "linux"


class AbortReason(StrEnum):
    """Các lý do hủy ghép đôi chuẩn. Chỉ dùng để so sánh: `PairAbort.reason` luôn là `str`."""

    USER = "user"
    BUSY = "busy"
    TIMEOUT = "timeout"
    INVALID = "invalid"


class RejectReason(StrEnum):
    """Các lý do từ chối `offer` chuẩn. Chỉ dùng để so sánh: `Reject.reason` luôn là `str`."""

    USER = "user"
    NO_SPACE = "no_space"  # kèm `needed`, `available`
    BUSY = "busy"
    FILE_TOO_LARGE = "file_too_large"  # kèm `file_index`, `max_size`
    NOT_RECEIVING = "not_receiving"


class CancelReason(StrEnum):
    """Các lý do hủy lượt truyền chuẩn. Chỉ dùng để so sánh: `Cancel.reason` luôn là `str`."""

    USER = "user"
    SOURCE_CHANGED = "source_changed"
    UNKNOWN_TRANSFER = "unknown_transfer"
    ERROR = "error"
    EXPIRED = "expired"  # lượt đã thất bại vì mất kết nối quá lâu (protocol mục 6.3)


class ClipKind(StrEnum):
    """Các kind chuẩn của `clipboard`. Chỉ dùng để so sánh: `Clipboard.kind` luôn là `str`."""

    TEXT = "text"
    PNG = "image/png"


def _validate_text(value: object, field: str, max_len: int) -> str:
    """Chuỗi hiển thị: 1–`max_len` code point, không khoảng trắng đầu/cuối, không ký tự cấm."""
    if not isinstance(value, str):
        raise MessageError(f"{field} phải là chuỗi")
    if not 1 <= len(value) <= max_len:
        raise MessageError(f"{field} phải dài 1–{max_len} ký tự")
    if value != value.strip():
        raise MessageError(f"{field} không được có khoảng trắng ở đầu hoặc cuối")
    for ch in value:
        if ch in _FORBIDDEN_CHARS or unicodedata.category(ch) in _FORBIDDEN_CATEGORIES:
            raise MessageError(f"{field} chứa ký tự không được phép: U+{ord(ch):04X}")
    return value


def _validate_int(value: object, field: str, lo: int, hi: int) -> int:
    """Số nguyên JSON trong đoạn `lo`…`hi`.

    Dùng `type(...) is int`: bool là lớp con của int, còn float 1.0 bằng 1; cả hai
    (và mọi lớp con khác của int) đều bị từ chối.
    """
    if type(value) is not int:
        raise MessageError(f"{field} phải là số nguyên")
    if not lo <= value <= hi:
        raise MessageError(f"{field} phải là số nguyên {lo}…{hi}")
    return value


def _validate_hex32(value: object, field: str) -> str:
    """32 byte viết thành đúng 64 ký tự hex thường (nonce, commitment)."""
    if not isinstance(value, str) or not _HEX32_BYTES_RE.fullmatch(value):
        raise MessageError(f"{field} phải là đúng 64 ký tự hex thường")
    return value


def _validate_reason(value: object) -> str:
    """Lý do (`pair_abort`, `reject`, `cancel`): 1–32 ký tự a-z hoặc _; giá trị lạ đúng dạng vẫn hợp lệ.

    Trả về `str` thuần (ví dụ `AbortReason.USER` → "user") để so sánh và mã hóa nhất quán.
    """
    if not isinstance(value, str) or not _REASON_RE.fullmatch(value):
        raise MessageError("reason phải gồm 1–32 ký tự a-z hoặc _")
    return value if type(value) is str else str.__str__(value)


def validate_transfer_id(value: object) -> str:
    """Mã lượt truyền: đúng 32 ký tự hex thường (không kiểm các bit phiên bản của UUID4).

    Trả về nguyên giá trị; sai thì raise MessageError.
    """
    if not isinstance(value, str) or not _DEVICE_ID_RE.fullmatch(value):
        raise MessageError("transfer_id phải là đúng 32 ký tự hex thường")
    return value


_validate_transfer_id = validate_transfer_id  # tên cũ, giữ cho code hiện có


def _validate_file_index(value: object) -> int:
    """Chỉ số file trong `offer`: 0…MAX_OFFER_FILES − 1. So với số file thật là việc của máy trạng thái."""
    return _validate_int(value, "file_index", 0, MAX_OFFER_FILES - 1)


def validate_file_name(value: object) -> str:
    """Tên file trong `offer` như máy kia gửi: ≤ 255 byte UTF-8, không có ký tự loại Cc hay Cs.

    Chuỗi rỗng vẫn hợp lệ. Ở đây **không** làm sạch tên: bên nhận luôn làm sạch trước khi
    dùng (protocol mục 3.3, 4.4). Trả về `str` thuần; sai thì raise MessageError.
    """
    if not isinstance(value, str):
        raise MessageError("name phải là chuỗi")
    # Mỗi code point tốn ít nhất 1 byte: chặn chuỗi quá dài trước khi tìm ký tự cấm.
    if len(value) > MAX_FILE_NAME_BYTES:
        raise MessageError(f"name dài quá {MAX_FILE_NAME_BYTES} byte UTF-8")
    bad = _FILE_NAME_FORBIDDEN_RE.search(value)
    if bad is not None:
        raise MessageError(f"name chứa ký tự không được phép: U+{ord(bad.group()):04X}")
    # Không còn surrogate lẻ nên encode không ném UnicodeEncodeError.
    if len(value.encode("utf-8")) > MAX_FILE_NAME_BYTES:
        raise MessageError(f"name dài quá {MAX_FILE_NAME_BYTES} byte UTF-8")
    return value if type(value) is str else str.__str__(value)


def validate_rel_path(value: object) -> str:
    """Đường dẫn tương đối trong `offer`: ≤ 4096 byte UTF-8, không có ký tự loại Cc hay Cs.

    Phân tách bằng dấu gạch chéo `/`. Không bắt đầu bằng `/` hoặc `\\`, không chứa ổ đĩa,
    không chứa đoạn `..`. Chuỗi rỗng vẫn hợp lệ (mặc định cho tệp đơn lẻ).
    """
    if not isinstance(value, str):
        raise MessageError("rel_path phải là chuỗi")
    if not value:
        return ""
    if len(value) > MAX_REL_PATH_BYTES:
        raise MessageError(f"rel_path dài quá {MAX_REL_PATH_BYTES} byte UTF-8")
    bad = _FILE_NAME_FORBIDDEN_RE.search(value)
    if bad is not None:
        raise MessageError(f"rel_path chứa ký tự không được phép: U+{ord(bad.group()):04X}")
    if len(value.encode("utf-8")) > MAX_REL_PATH_BYTES:
        raise MessageError(f"rel_path dài quá {MAX_REL_PATH_BYTES} byte UTF-8")
    if value.startswith(("/", "\\")):
        raise MessageError("rel_path không được là đường dẫn tuyệt đối")
    if re.match(r"^[A-Za-z]:", value):
        raise MessageError("rel_path không được chứa ký tự ổ đĩa")
    segments = re.split(r"[/\\]", value)
    if any(s == ".." for s in segments):
        raise MessageError("rel_path không được chứa đoạn '..'")
    return value if type(value) is str else str.__str__(value)


def validate_device_id(value: object) -> str:
    """Mã thiết bị: đúng 32 ký tự hex thường. Trả về nguyên giá trị; sai thì raise MessageError."""
    if not isinstance(value, str) or not _DEVICE_ID_RE.fullmatch(value):
        raise MessageError("device_id phải là đúng 32 ký tự hex thường")
    return value


def validate_device_name(value: object) -> str:
    """Tên thiết bị: 1–64 code point, không khoảng trắng đầu/cuối, không ký tự điều khiển.

    Trả về nguyên giá trị (không chuẩn hóa NFC); sai thì raise MessageError.
    """
    return _validate_text(value, "name", MAX_NAME_LEN)


def validate_os(value: object) -> str:
    """Tên hệ điều hành: 1–16 ký tự a-z, 0-9 hoặc _; giá trị lạ đúng dạng vẫn hợp lệ.

    Trả về `str` thuần (ví dụ `OsName.WINDOWS` → "windows"); sai thì raise MessageError.
    """
    if not isinstance(value, str) or not _OS_RE.fullmatch(value):
        raise MessageError("os phải gồm 1–16 ký tự a-z, 0-9 hoặc _")
    # Lớp con của str (ví dụ OsName) đổi về str thuần để so sánh và mã hóa nhất quán.
    return value if type(value) is str else str.__str__(value)


def _validate_capabilities(value: object) -> tuple[str, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, list | tuple):
        raise MessageError("capabilities phải là một mảng chuỗi")
    if len(value) > MAX_CAPABILITIES:
        raise MessageError(f"capabilities không quá {MAX_CAPABILITIES} phần tử")
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str) or not _CAPABILITY_RE.fullmatch(item):
            raise MessageError("mỗi capability phải gồm 1–32 ký tự ASCII a-z, 0-9, ., _, -")
        norm = item if type(item) is str else str.__str__(item)
        if norm in seen:
            raise MessageError(f"trùng capability {norm!r}")
        seen.add(norm)
        cleaned.append(norm)
    return tuple(cleaned)


def _validate_block_indices(
    value: object,
    field: str,
    *,
    min_len: int,
    max_len: int,
    min_val: int = 0,
) -> tuple[int, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, list | tuple):
        raise MessageError(f"{field} phải là mảng chỉ số khối")
    if not min_len <= len(value) <= max_len:
        raise MessageError(f"{field} phải có {min_len}–{max_len} phần tử")
    normalized: list[int] = []
    previous = min_val - 1
    for idx in value:
        _validate_int(idx, field, min_val, MAX_BLOCKS - 1)
        if idx <= previous:
            raise MessageError(f"chỉ số khối trong {field} phải tăng ngặt và >= {min_val}")
        previous = idx
        normalized.append(idx)
    return tuple(normalized)


@dataclass(frozen=True, slots=True)
class Hello:
    """Gửi ngay sau khi bắt tay TLS, cả hai chiều."""

    TYPE: ClassVar[str] = "hello"

    protocol: int
    device_id: str
    name: str
    app_version: str
    os: str  # "windows" · "macos" · "linux"; giá trị lạ đúng dạng vẫn được nhận
    capabilities: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        # bool là lớp con của int, float 1.0 bằng 1: cả hai đều bị từ chối.
        if type(self.protocol) is not int or self.protocol < 1:
            raise MessageError("protocol phải là số nguyên ≥ 1")
        validate_device_id(self.device_id)
        validate_device_name(self.name)
        _validate_text(self.app_version, "app_version", MAX_APP_VERSION_LEN)
        os_name = validate_os(self.os)
        if os_name is not self.os:
            # Ví dụ OsName.WINDOWS: đổi về str thuần để so sánh và mã hóa nhất quán.
            object.__setattr__(self, "os", os_name)
        object.__setattr__(self, "capabilities", _validate_capabilities(self.capabilities))


@dataclass(frozen=True, slots=True)
class PairRequest:
    """Bên khởi xướng gửi chứng chỉ của mình (protocol.md mục 5)."""

    TYPE: ClassVar[str] = "pair_request"

    cert: str

    def __post_init__(self) -> None:
        # Ở đây chỉ kiểm dạng; phân tích chứng chỉ là việc của teleport.trust.identity.
        if not isinstance(self.cert, str):
            raise MessageError("cert phải là chuỗi")
        if len(self.cert) > MAX_CERT_PEM_LEN:
            raise MessageError(f"cert dài quá {MAX_CERT_PEM_LEN} ký tự")
        if not self.cert.startswith(CERT_PEM_HEADER):
            raise MessageError(f"cert phải bắt đầu bằng {CERT_PEM_HEADER}")


@dataclass(frozen=True, slots=True)
class PairCommit:
    """Bên trả lời cam kết cho nonce n_B của mình, trước khi biết n_A."""

    TYPE: ClassVar[str] = "pair_commit"

    commitment: str

    def __post_init__(self) -> None:
        _validate_hex32(self.commitment, "commitment")


@dataclass(frozen=True, slots=True)
class PairNonce:
    """Bên khởi xướng gửi nonce n_A của mình, sau khi đã nhận `pair_commit`.

    `signature`: chữ ký của bên khởi xướng trên `proof_payload` (protocol mục 5.2), chứng
    minh nó giữ khóa riêng của chứng chỉ trong `pair_request`. Ở đây chỉ kiểm dạng.
    """

    TYPE: ClassVar[str] = "pair_nonce"

    nonce: str
    signature: str  # 128 ký tự hex thường = 64 byte r ‖ s

    def __post_init__(self) -> None:
        _validate_hex32(self.nonce, "nonce")
        if not isinstance(self.signature, str) or not _SIGNATURE_RE.fullmatch(self.signature):
            raise MessageError(f"signature phải là đúng {_SIGNATURE_HEX_LEN} ký tự hex thường")


@dataclass(frozen=True, slots=True)
class PairReveal:
    """Bên trả lời tiết lộ nonce n_B đã cam kết trong `pair_commit` (sau khi đã hiện mã)."""

    TYPE: ClassVar[str] = "pair_reveal"

    nonce: str

    def __post_init__(self) -> None:
        _validate_hex32(self.nonce, "nonce")


@dataclass(frozen=True, slots=True)
class PairConfirm:
    """Người dùng đã xác nhận mã 6 số trùng nhau."""

    TYPE: ClassVar[str] = "pair_confirm"


@dataclass(frozen=True, slots=True)
class PairAbort:
    """Hủy ghép đôi. `reason` lạ (từ bản mới hơn) vẫn được nhận nếu đúng dạng."""

    TYPE: ClassVar[str] = "pair_abort"

    reason: str

    def __post_init__(self) -> None:
        # Ví dụ AbortReason.USER: đổi về str thuần để so sánh và mã hóa nhất quán.
        object.__setattr__(self, "reason", _validate_reason(self.reason))


@dataclass(frozen=True, slots=True)
class ControlOpen:
    """Client mở đầu kết nối điều khiển (protocol.md mục 2.1). Không có trường."""

    TYPE: ClassVar[str] = "control_open"


@dataclass(frozen=True, slots=True)
class QuickOpen:
    """Client chưa ghép đôi mở đầu phiên gửi tạm thời (`quick-recv-v1`). Không có trường."""

    TYPE: ClassVar[str] = "quick_open"


@dataclass(frozen=True, slots=True)
class QuickReady:
    """Server xác nhận mở phiên nhận tạm thời và cấp mã phiên cho kênh dữ liệu (`quick-recv-v1`).

    `session_token` là 64 ký tự hex thường (32 byte bí mật), không hiện trong `repr` (N9).
    """

    TYPE: ClassVar[str] = "quick_ready"

    session_token: str = field(repr=False)
    expires_in: int

    def __post_init__(self) -> None:
        _validate_hex32(self.session_token, "session_token")
        _validate_int(self.expires_in, "expires_in", 1, 3600)


@dataclass(frozen=True, slots=True)
class QuickDataOpen:
    """Client mở đầu kết nối dữ liệu trong phiên gửi tạm thời (`quick-recv-v1`).

    `session_token` phải khớp mã server cấp trong `quick_ready`, không hiện trong `repr` (N9).
    """

    TYPE: ClassVar[str] = "quick_data_open"

    transfer_id: str
    file_index: int
    resume_seq: int
    session_token: str = field(repr=False)

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        _validate_file_index(self.file_index)
        _validate_int(self.resume_seq, "resume_seq", 1, MAX_SAFE_INTEGER)
        _validate_hex32(self.session_token, "session_token")


@dataclass(frozen=True, slots=True)
class Ping:
    """Giữ kết nối điều khiển sống. `t`: mili giây theo đồng hồ bên gửi, bên nhận không diễn giải."""

    TYPE: ClassVar[str] = "ping"

    t: int

    def __post_init__(self) -> None:
        _validate_int(self.t, "t", 0, MAX_SAFE_INTEGER)


@dataclass(frozen=True, slots=True)
class Pong:
    """Trả lời `ping` với `t` của `ping` mới nhất chưa trả (protocol mục 2.3); `pong` không cần trả lời."""

    TYPE: ClassVar[str] = "pong"

    t: int

    def __post_init__(self) -> None:
        _validate_int(self.t, "t", 0, MAX_SAFE_INTEGER)


# ---- Truyền file (protocol mục 3.2, 3.3, 4) ------------------------------------------------


@dataclass(frozen=True, slots=True)
class DataOpen:
    """Client mở đầu kết nối dữ liệu phục vụ `resume` có `seq` = `resume_seq` (protocol mục 4.1)."""

    TYPE: ClassVar[str] = "data_open"

    transfer_id: str
    file_index: int
    resume_seq: int

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        _validate_file_index(self.file_index)
        _validate_int(self.resume_seq, "resume_seq", 1, MAX_SAFE_INTEGER)


@dataclass(frozen=True, slots=True)
class DataStreamOpen:
    """Client mở đầu kết nối dữ liệu bền vững cho cả lượt (`stream-v1` / `multi-stream-v1`).

    `stream_id` ∈ 0…`MAX_DATA_STREAMS - 1` (luồng 0 dùng cho truyền đa file bền vững; luồng 1..3
    mở song song khi kích hoạt `multi-stream-v1`). `seq` đơn điệu trên kênh điều khiển.
    """

    TYPE: ClassVar[str] = "data_stream_open"

    transfer_id: str
    stream_id: int
    seq: int

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        _validate_int(self.stream_id, "stream_id", 0, MAX_DATA_STREAMS - 1)
        _validate_int(self.seq, "seq", 1, MAX_SAFE_INTEGER)


@dataclass(frozen=True, slots=True)
class FileEntry:
    """Một file trong `offer`. Không phải message: chỉ nằm trong `Offer.files`.

    `name` là tên máy kia gửi, **chưa** làm sạch (xem `validate_file_name`). `mtime`:
    mili giây Unix, số nguyên (bên gửi ép giá trị âm thành 0).
    `rel_path`: đường dẫn tương đối (chuỗi rỗng nếu ở thư mục gốc).
    `is_dir`: True nếu là thư mục rỗng.
    """

    name: str
    size: int
    mtime: int
    rel_path: str = ""
    is_dir: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", validate_file_name(self.name))
        _validate_int(self.size, "size", 0, MAX_FILE_SIZE)
        _validate_int(self.mtime, "mtime", 0, MAX_SAFE_INTEGER)
        object.__setattr__(self, "rel_path", validate_rel_path(self.rel_path))
        if type(self.is_dir) is not bool:
            raise MessageError("is_dir phải là bool")

    @classmethod
    def from_dict(cls, obj: object) -> FileEntry:
        """Một phần tử của `offer.files`: object có `name`, `size`, `mtime`; trường lạ bị bỏ qua."""
        if not isinstance(obj, dict):
            raise MessageError("mỗi phần tử của files phải là một JSON object")
        for name in ("name", "size", "mtime"):
            if name not in obj:
                raise MessageError(f"phần tử của files thiếu trường {name}")
        rel_path = obj.get("rel_path", "")
        if not isinstance(rel_path, str):
            raise MessageError("rel_path phải là chuỗi")
        is_dir = obj.get("is_dir", False)
        if type(is_dir) is not bool:
            raise MessageError("is_dir phải là bool")
        return cls(
            name=obj["name"],
            size=obj["size"],
            mtime=obj["mtime"],
            rel_path=rel_path,
            is_dir=is_dir,
        )

    def to_dict(self) -> dict[str, object]:
        res: dict[str, object] = {"name": self.name, "size": self.size, "mtime": self.mtime}
        if self.rel_path:
            res["rel_path"] = self.rel_path
        if self.is_dir:
            res["is_dir"] = self.is_dir
        return res


@dataclass(frozen=True, slots=True)
class SwarmDataOpen:
    """Client mở đầu kết nối dữ liệu chuyền tay cho nhóm `(origin_id, group_id)` (vòng tin cậy)."""

    TYPE: ClassVar[str] = "swarm_data_open"

    origin_id: str
    group_id: str
    puller_id: str
    seq: int

    def __post_init__(self) -> None:
        validate_device_id(self.origin_id)
        _validate_transfer_id(self.group_id)
        validate_device_id(self.puller_id)
        _validate_int(self.seq, "seq", 1, MAX_SAFE_INTEGER)


@dataclass(frozen=True, slots=True)
class SwarmOffer:
    """Thông tin nhóm chuyền tay gắn trong `Offer` (tùy chọn).

    `group_id`: mã nhóm 32 hex; `peers`: danh sách 2–32 `device_id` các máy nhận tham gia nhóm.
    """

    group_id: str
    peers: tuple[str, ...]

    def __post_init__(self) -> None:
        _validate_transfer_id(self.group_id)
        peers_raw: object = self.peers
        if isinstance(peers_raw, str | bytes) or not isinstance(peers_raw, list | tuple):
            raise MessageError("swarm.peers phải là mảng device_id")
        if not 2 <= len(peers_raw) <= MAX_SWARM_PEERS:
            raise MessageError(f"swarm.peers phải có 2–{MAX_SWARM_PEERS} thiết bị")
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in peers_raw:
            did = validate_device_id(item)
            norm = did if type(did) is str else str.__str__(did)
            if norm in seen:
                raise MessageError("swarm.peers không được chứa device_id trùng nhau")
            seen.add(norm)
            cleaned.append(norm)
        object.__setattr__(self, "peers", tuple(cleaned))

    @classmethod
    def from_dict(cls, obj: object) -> SwarmOffer:
        if not isinstance(obj, dict):
            raise MessageError("swarm phải là một JSON object")
        for name in ("group_id", "peers"):
            if name not in obj:
                raise MessageError(f"swarm thiếu trường {name}")
        return cls(group_id=obj["group_id"], peers=obj["peers"])

    def to_dict(self) -> dict[str, object]:
        return {"group_id": self.group_id, "peers": list(self.peers)}


@dataclass(frozen=True, slots=True)
class Offer:
    """Bên gửi đề nghị gửi 1–`MAX_OFFER_FILES` file. `files` luôn là tuple `FileEntry` (dict cũng nhận).

    Khi danh sách file vượt cỡ khung điều khiển, bên gửi phát `Offer` đầu mục với `files=()`,
    `total_files` và `manifest_chunks >= 1`, theo sau là các message `OfferChunk`.
    """

    TYPE: ClassVar[str] = "offer"

    transfer_id: str
    block_size: int  # luôn = BLOCK_SIZE (1 MiB)
    files: tuple[FileEntry, ...]
    delta: bool = False
    swarm: SwarmOffer | None = None
    total_files: int | None = None
    manifest_chunks: int | None = None

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        if type(self.block_size) is not int or self.block_size != BLOCK_SIZE:
            raise MessageError(f"block_size phải là {BLOCK_SIZE}")
        files: object = self.files
        if not isinstance(files, list | tuple):
            raise MessageError("files phải là một mảng")
        if type(self.delta) is not bool:
            raise MessageError("delta phải là bool")
        if self.manifest_chunks is None and self.total_files is None:
            if not 1 <= len(files) <= MAX_OFFER_FILES:
                raise MessageError(f"files phải có 1–{MAX_OFFER_FILES} phần tử")
        else:
            if self.manifest_chunks is None or self.total_files is None:
                raise MessageError("total_files và manifest_chunks phải đi cùng nhau")
            _validate_int(self.total_files, "total_files", 1, MAX_OFFER_FILES)
            _validate_int(self.manifest_chunks, "manifest_chunks", 1, MAX_OFFER_CHUNKS)
            if self.manifest_chunks > self.total_files:
                raise MessageError("manifest_chunks không được lớn hơn total_files")
            if len(files) != 0:
                raise MessageError("offer chia mảnh phải có files rỗng")
        entries = tuple(f if isinstance(f, FileEntry) else FileEntry.from_dict(f) for f in files)
        object.__setattr__(self, "files", entries)
        if self.swarm is not None and not isinstance(self.swarm, SwarmOffer):
            object.__setattr__(self, "swarm", SwarmOffer.from_dict(self.swarm))


@dataclass(frozen=True, slots=True)
class OfferChunk:
    """Một mảnh danh sách file tiếp nối sau `Offer` chia mảnh (`manifest_chunks >= 1`)."""

    TYPE: ClassVar[str] = "offer_chunk"

    transfer_id: str
    chunk_index: int
    files: tuple[FileEntry, ...]

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        _validate_int(self.chunk_index, "chunk_index", 0, MAX_OFFER_CHUNKS - 1)
        files: object = self.files
        if not isinstance(files, list | tuple):
            raise MessageError("files phải là một mảng")
        if not 1 <= len(files) <= MAX_OFFER_FILES:
            raise MessageError(f"files phải có 1–{MAX_OFFER_FILES} phần tử")
        entries = tuple(f if isinstance(f, FileEntry) else FileEntry.from_dict(f) for f in files)
        object.__setattr__(self, "files", entries)


def _validate_index_list(value: object, field_name: str) -> tuple[int, ...]:
    if not isinstance(value, list | tuple):
        raise MessageError(f"{field_name} phải là mảng số nguyên")
    if not value:
        raise MessageError(f"{field_name} không được rỗng")
    if len(value) > MAX_OFFER_FILES:
        raise MessageError(f"{field_name} vượt quá {MAX_OFFER_FILES} phần tử")
    cleaned: list[int] = []
    prev = -1
    for item in value:
        if type(item) is not int or item < 0 or item >= MAX_OFFER_FILES:
            raise MessageError(f"phần tử {field_name} phải là số nguyên không âm hợp lệ")
        if item <= prev:
            raise MessageError(f"{field_name} phải tăng nghiêm ngặt và không trùng")
        cleaned.append(item)
        prev = item
    return tuple(cleaned)


_MAX_ACCEPT_BITFIELD_BYTES = -(-MAX_OFFER_FILES // 8)
_MAX_ACCEPT_BITFIELD_B64 = ((_MAX_ACCEPT_BITFIELD_BYTES + 2) // 3) * 4


def _validate_accept_bitfield(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > _MAX_ACCEPT_BITFIELD_B64:
        raise MessageError("file_bitfield không hợp lệ hoặc vượt quá giới hạn")
    if not value.isascii():
        raise MessageError("file_bitfield phải là chuỗi base64 ASCII")
    try:
        raw = base64.b64decode(value.encode("ascii"), validate=True)
    except Exception:
        raise MessageError("file_bitfield không phải base64 hợp lệ") from None
    if not raw or len(raw) > _MAX_ACCEPT_BITFIELD_BYTES:
        raise MessageError("file_bitfield có kích thước không hợp lệ")
    if base64.b64encode(raw).decode("ascii") != value:
        raise MessageError("file_bitfield phải là base64 chuẩn không khoảng trắng")
    return str.__str__(value)


@dataclass(frozen=True, slots=True)
class Accept:
    """Bên nhận nhận toàn bộ file (hoặc tập con qua `file_indices`/`excluded_indices`/`file_bitfield`)."""

    TYPE: ClassVar[str] = "accept"

    transfer_id: str
    file_indices: tuple[int, ...] | None = None
    excluded_indices: tuple[int, ...] | None = None
    file_bitfield: str | None = None

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        present = sum(x is not None for x in (self.file_indices, self.excluded_indices, self.file_bitfield))
        if present > 1:
            raise MessageError("chỉ được gửi tối đa một trong file_indices, excluded_indices, file_bitfield")
        if self.file_indices is not None:
            object.__setattr__(self, "file_indices", _validate_index_list(self.file_indices, "file_indices"))
        if self.excluded_indices is not None:
            object.__setattr__(
                self, "excluded_indices", _validate_index_list(self.excluded_indices, "excluded_indices")
            )
        if self.file_bitfield is not None:
            object.__setattr__(self, "file_bitfield", _validate_accept_bitfield(self.file_bitfield))


@dataclass(frozen=True, slots=True)
class Reject:
    """Bên nhận từ chối cả `offer`. `reason` lạ đúng dạng vẫn được nhận.

    Trường kèm theo lý do: `no_space` bắt buộc có `needed`, `available` (byte);
    `file_too_large` bắt buộc có `file_index` (file vi phạm đầu tiên), `max_size` (byte,
    file lớn nhất mà hệ file nhận chứa được). Các trường này là tùy chọn với lý do khác,
    nhưng có mặt thì vẫn phải đúng kiểu; vắng mặt là None.
    """

    TYPE: ClassVar[str] = "reject"

    transfer_id: str
    reason: str
    needed: int | None = None
    available: int | None = None
    file_index: int | None = None
    max_size: int | None = None

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        object.__setattr__(self, "reason", _validate_reason(self.reason))
        for name in ("needed", "available", "max_size"):
            value = getattr(self, name)
            if value is not None:
                _validate_int(value, name, 0, MAX_SAFE_INTEGER)
        if self.file_index is not None:
            _validate_file_index(self.file_index)
        required = _REJECT_REQUIRED.get(self.reason, ())
        for name in required:
            if getattr(self, name) is None:
                raise MessageError(f"reject{{{self.reason}}} thiếu trường {name}")


_REJECT_REQUIRED: dict[str, tuple[str, ...]] = {
    RejectReason.NO_SPACE: ("needed", "available"),
    RejectReason.FILE_TOO_LARGE: ("file_index", "max_size"),
}


@dataclass(frozen=True, slots=True)
class Resume:
    """Bên nhận báo các khối đã có của một file (protocol mục 4.1); gửi lúc nào cũng được.

    `bitfield` giữ nguyên dạng base64 trên dây. Ở đây chỉ kiểm là base64 chuẩn và không dài
    quá bitfield của file lớn nhất; độ dài đúng theo số khối và bit thừa = 0 được kiểm khi
    đọc bằng `Bitfield.from_base64(bitfield, n)`, vì cần biết `size` từ `offer`.
    """

    TYPE: ClassVar[str] = "resume"

    transfer_id: str
    file_index: int
    seq: int
    bitfield: str
    streams: int = 1

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        _validate_file_index(self.file_index)
        _validate_int(self.seq, "seq", 1, MAX_SAFE_INTEGER)
        _validate_int(self.streams, "streams", 1, MAX_DATA_STREAMS)
        if not isinstance(self.bitfield, str):
            raise MessageError("bitfield phải là chuỗi base64")
        # Chặn độ dài chuỗi trước khi giải mã (rẻ), rồi chặn số byte sau khi giải mã:
        # 524 289 byte cũng ra đúng MAX_BITFIELD_BASE64_LEN ký tự (524 290 byte thì dài
        # hơn, đã bị kiểm độ dài chuỗi chặn).
        if len(self.bitfield) > MAX_BITFIELD_BASE64_LEN:
            raise MessageError("bitfield dài quá bitfield của file lớn nhất")
        try:
            raw = decode_base64(self.bitfield)
        except ValueError as e:
            raise MessageError(f"bitfield: {e}") from None
        if len(raw) > MAX_BITFIELD_BYTES:
            raise MessageError("bitfield dài quá bitfield của file lớn nhất")
        if type(self.bitfield) is not str:
            object.__setattr__(self, "bitfield", str.__str__(self.bitfield))


@dataclass(frozen=True, slots=True)
class Complete:
    """Bên gửi đã gửi mọi khối của file ít nhất một lần; `merkle_root` 64 hex thường (mục 4.4)."""

    TYPE: ClassVar[str] = "complete"

    transfer_id: str
    file_index: int
    merkle_root: str

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        _validate_file_index(self.file_index)
        _validate_hex32(self.merkle_root, "merkle_root")


@dataclass(frozen=True, slots=True)
class Verified:
    """Bên nhận đã kiểm xong và đổi tên file sang tên thật (protocol mục 4.4)."""

    TYPE: ClassVar[str] = "verified"

    transfer_id: str
    file_index: int

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        _validate_file_index(self.file_index)


@dataclass(frozen=True, slots=True)
class Cancel:
    """Một bên hủy lượt truyền. `reason` lạ đúng dạng vẫn được nhận."""

    TYPE: ClassVar[str] = "cancel"

    transfer_id: str
    reason: str

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        object.__setattr__(self, "reason", _validate_reason(self.reason))


@dataclass(frozen=True, slots=True)
class DeltaProbe:
    """Bên nhận gửi danh sách `(block_index, sha256_hex)` của bản nền cục bộ để dò khối khớp."""

    TYPE: ClassVar[str] = "delta_probe"

    transfer_id: str
    file_index: int
    seq: int
    hashes: tuple[tuple[int, str], ...]

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        _validate_file_index(self.file_index)
        _validate_int(self.seq, "seq", 1, MAX_SAFE_INTEGER)
        raw_hashes: object = self.hashes
        if not isinstance(raw_hashes, list | tuple):
            raise MessageError("hashes phải là mảng các cặp [index, sha256]")
        if not 1 <= len(raw_hashes) <= MAX_DELTA_PROBE:
            raise MessageError(f"hashes phải có 1–{MAX_DELTA_PROBE} phần tử")
        normalized: list[tuple[int, str]] = []
        previous = -1
        for item in raw_hashes:
            if not isinstance(item, list | tuple) or len(item) != 2:
                raise MessageError("mỗi phần tử của hashes phải là cặp [index, sha256]")
            idx, digest = item
            _validate_int(idx, "index", 0, MAX_BLOCKS - 1)
            if idx <= previous:
                raise MessageError("chỉ số khối trong hashes phải tăng ngặt")
            previous = idx
            digest_str = _validate_hex32(digest, "sha256")
            normalized.append((idx, digest_str if type(digest_str) is str else str.__str__(digest_str)))
        object.__setattr__(self, "hashes", tuple(normalized))


@dataclass(frozen=True, slots=True)
class DeltaMatch:
    """Bên gửi xác nhận danh sách chỉ số khối trong `delta_probe` có hash khớp với tệp nguồn."""

    TYPE: ClassVar[str] = "delta_match"

    transfer_id: str
    file_index: int
    seq: int
    matched: tuple[int, ...]

    def __post_init__(self) -> None:
        _validate_transfer_id(self.transfer_id)
        _validate_file_index(self.file_index)
        _validate_int(self.seq, "seq", 1, MAX_SAFE_INTEGER)
        raw_matched: object = self.matched
        if not isinstance(raw_matched, list | tuple):
            raise MessageError("matched phải là mảng chỉ số khối")
        if len(raw_matched) > MAX_DELTA_PROBE:
            raise MessageError(f"matched không quá {MAX_DELTA_PROBE} phần tử")
        normalized: list[int] = []
        previous = -1
        for idx in raw_matched:
            _validate_int(idx, "matched_index", 0, MAX_BLOCKS - 1)
            if idx <= previous:
                raise MessageError("chỉ số khối trong matched phải tăng ngặt")
            previous = idx
            normalized.append(idx)
        object.__setattr__(self, "matched", tuple(normalized))


# ---- Clipboard (protocol mục 3.2, 3.3) -----------------------------------------------------


@dataclass(frozen=True, slots=True)
class Clipboard:
    """Một mảnh của clip `clip_id`: mảnh `index` trong `count` mảnh, cả clip dài `total` byte.

    `data`: đoạn văn bản (kind `text`) hoặc base64 chuẩn của một đoạn byte (kind
    `image/png`); kind lạ đúng dạng chỉ cần chuỗi không rỗng. Mọi kind: không surrogate lẻ.
    Mọi luật cần biết các mảnh khác (trần theo kind, `count` ≤ `total`, thứ tự, `sha256`)
    ở `teleport.core.clipboard`.
    `data` không hiện trong `repr` và không bao giờ nằm trong thông điệp lỗi (mvp N9).
    """

    TYPE: ClassVar[str] = "clipboard"

    clip_id: str
    kind: str
    sha256: str
    total: int
    index: int
    count: int
    data: str = field(repr=False)  # N9: repr/log không lộ nội dung

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not _DEVICE_ID_RE.fullmatch(self.clip_id):
            raise MessageError("clip_id phải là đúng 32 ký tự hex thường")
        # `kind` kiểm trước `data`, vì luật của `data` tùy theo `kind`.
        kind: object = self.kind
        if (
            not isinstance(kind, str)
            or not 1 <= len(kind) <= MAX_CLIP_KIND_LEN
            or not _CLIP_KIND_RE.fullmatch(kind)
        ):
            raise MessageError(f"kind phải dài 1–{MAX_CLIP_KIND_LEN} ký tự, dạng kiểu MIME viết thường")
        if type(kind) is not str:
            # Ví dụ ClipKind.PNG: đổi về str thuần để so sánh và mã hóa nhất quán.
            kind = str.__str__(kind)
            object.__setattr__(self, "kind", kind)
        _validate_hex32(self.sha256, "sha256")
        _validate_int(self.total, "total", 1, MAX_SAFE_INTEGER)
        _validate_int(self.index, "index", 0, MAX_SAFE_INTEGER)
        _validate_int(self.count, "count", 1, MAX_SAFE_INTEGER)
        if self.index >= self.count:
            raise MessageError("index phải nhỏ hơn count")
        # Thông điệp lỗi dưới đây không bao giờ chép `data` (mvp N9).
        data: object = self.data
        if not isinstance(data, str) or not data:
            raise MessageError("data phải là chuỗi không rỗng")
        # Mọi kind: `data` phải mã hóa lại được UTF-8 (JSON viết được "\ud800").
        if _SURROGATE_RE.search(data):
            raise MessageError("data chứa surrogate lẻ (không mã hóa được UTF-8)")
        if kind == ClipKind.PNG:
            try:
                raw = decode_base64(data)
            except ValueError:
                raise MessageError("data không phải base64 chuẩn") from None
            if not raw:
                raise MessageError("data phải giải ra ít nhất 1 byte")
        if type(data) is not str:
            object.__setattr__(self, "data", str.__str__(data))


@dataclass(frozen=True, slots=True)
class SwarmJoin:
    """Máy nhận thông báo tham gia nhóm chuyền tay (tới nguồn gốc và các peer tin cậy)."""

    TYPE: ClassVar[str] = "swarm_join"

    origin_id: str
    group_id: str
    transfer_id: str

    def __post_init__(self) -> None:
        validate_device_id(self.origin_id)
        _validate_transfer_id(self.group_id)
        _validate_transfer_id(self.transfer_id)


@dataclass(frozen=True, slots=True)
class SwarmLeave:
    """Thông báo rời nhóm chuyền tay (từ chối, hủy, lỗi hoặc đóng kết nối)."""

    TYPE: ClassVar[str] = "swarm_leave"

    origin_id: str
    group_id: str
    reason: str

    def __post_init__(self) -> None:
        validate_device_id(self.origin_id)
        _validate_transfer_id(self.group_id)
        object.__setattr__(self, "reason", _validate_reason(self.reason))


@dataclass(frozen=True, slots=True)
class SwarmHashes:
    """Nguồn gốc gửi thẳng một lô SHA-256 gốc của từng khối để máy nhận xác thực mảnh trung gian."""

    TYPE: ClassVar[str] = "swarm_hashes"

    group_id: str
    transfer_id: str
    file_index: int
    start_block: int
    hashes: str  # base64 chuẩn của 1..MAX_SWARM_HASH_BATCH digest 32-byte nối liền

    def __post_init__(self) -> None:
        _validate_transfer_id(self.group_id)
        _validate_transfer_id(self.transfer_id)
        _validate_file_index(self.file_index)
        _validate_int(self.start_block, "start_block", 0, MAX_BLOCKS - 1)
        if not isinstance(self.hashes, str) or not self.hashes:
            raise MessageError("hashes phải là chuỗi base64 không rỗng")
        if len(self.hashes) > _MAX_SWARM_HASHES_BASE64_LEN:
            raise MessageError("hashes vượt quá số hash tối đa trong một message")
        try:
            raw = decode_base64(self.hashes)
        except ValueError as e:
            raise MessageError(f"hashes: {e}") from None
        if not raw or len(raw) % DIGEST_SIZE != 0:
            raise MessageError("hashes phải có độ dài là bội số dương của 32 byte")
        count = len(raw) // DIGEST_SIZE
        if count > MAX_SWARM_HASH_BATCH:
            raise MessageError(f"hashes chứa quá {MAX_SWARM_HASH_BATCH} digest")
        if self.start_block + count > MAX_BLOCKS:
            raise MessageError("start_block + số hash vượt quá MAX_BLOCKS")
        if type(self.hashes) is not str:
            object.__setattr__(self, "hashes", str.__str__(self.hashes))


@dataclass(frozen=True, slots=True)
class SwarmState:
    """Báo cáo trạng thái khối hiện có của một máy nhận (khi vào muộn, nối lại hoặc xong delta)."""

    TYPE: ClassVar[str] = "swarm_state"

    origin_id: str
    group_id: str
    file_index: int
    contiguous_end: int
    extra_blocks: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        validate_device_id(self.origin_id)
        _validate_transfer_id(self.group_id)
        _validate_file_index(self.file_index)
        _validate_int(self.contiguous_end, "contiguous_end", 0, MAX_BLOCKS)
        object.__setattr__(
            self,
            "extra_blocks",
            _validate_block_indices(
                self.extra_blocks,
                "extra_blocks",
                min_len=0,
                max_len=MAX_SWARM_BLOCK_LIST,
                min_val=self.contiguous_end,
            ),
        )


@dataclass(frozen=True, slots=True)
class SwarmHave:
    """Thông báo các khối mới đã xác thực xong và sẵn sàng chuyển tiếp cho nhóm."""

    TYPE: ClassVar[str] = "swarm_have"

    origin_id: str
    group_id: str
    file_index: int
    blocks: tuple[int, ...]

    def __post_init__(self) -> None:
        validate_device_id(self.origin_id)
        _validate_transfer_id(self.group_id)
        _validate_file_index(self.file_index)
        object.__setattr__(
            self,
            "blocks",
            _validate_block_indices(self.blocks, "blocks", min_len=1, max_len=MAX_SWARM_BLOCK_LIST),
        )


@dataclass(frozen=True, slots=True)
class SwarmPull:
    """Yêu cầu kéo một nhóm nhỏ các khối từ nguồn gốc hoặc một peer đang giữ mảnh."""

    TYPE: ClassVar[str] = "swarm_pull"

    origin_id: str
    group_id: str
    file_index: int
    seq: int
    blocks: tuple[int, ...]
    urgent: bool = False

    def __post_init__(self) -> None:
        validate_device_id(self.origin_id)
        _validate_transfer_id(self.group_id)
        _validate_file_index(self.file_index)
        _validate_int(self.seq, "seq", 1, MAX_SAFE_INTEGER)
        object.__setattr__(
            self,
            "blocks",
            _validate_block_indices(self.blocks, "blocks", min_len=1, max_len=MAX_SWARM_BLOCK_LIST),
        )
        if type(self.urgent) is not bool:
            raise MessageError("urgent phải là bool")


@dataclass(frozen=True, slots=True)
class SwarmPullReject:
    """Bên cung cấp báo không phục vụ được một phần/toàn bộ `SwarmPull` để bên kéo đổi tuyến ngay."""

    TYPE: ClassVar[str] = "swarm_pull_reject"

    origin_id: str
    group_id: str
    file_index: int
    seq: int
    blocks: tuple[int, ...]
    reason: str

    def __post_init__(self) -> None:
        validate_device_id(self.origin_id)
        _validate_transfer_id(self.group_id)
        _validate_file_index(self.file_index)
        _validate_int(self.seq, "seq", 1, MAX_SAFE_INTEGER)
        object.__setattr__(
            self,
            "blocks",
            _validate_block_indices(self.blocks, "blocks", min_len=1, max_len=MAX_SWARM_BLOCK_LIST),
        )
        object.__setattr__(self, "reason", _validate_reason(self.reason))


# ---- Tin nhắn văn bản trực tiếp (protocol mục 3.2, 3.3) ------------------------------------


@dataclass(frozen=True, slots=True)
class ChatText:
    """Một tin nhắn văn bản trực tiếp gửi trên kênh điều khiển giữa hai máy đã ghép đôi."""

    TYPE: ClassVar[str] = "chat_text"

    msg_id: str
    text: str = field(repr=False)  # N9: repr/log không lộ nội dung

    def __post_init__(self) -> None:
        if not isinstance(self.msg_id, str) or not _DEVICE_ID_RE.fullmatch(self.msg_id):
            raise MessageError("msg_id phải là đúng 32 ký tự hex thường")
        text: object = self.text
        if not isinstance(text, str) or not text:
            raise MessageError("text phải là chuỗi không rỗng")
        if _SURROGATE_RE.search(text):
            raise MessageError("text chứa surrogate lẻ (không mã hóa được UTF-8)")
        if len(text.encode("utf-8")) > MAX_CHAT_TEXT_BYTES:
            raise MessageError(f"text vượt quá giới hạn {MAX_CHAT_TEXT_BYTES} byte UTF-8")
        if type(text) is not str:
            object.__setattr__(self, "text", str.__str__(text))


@dataclass(frozen=True, slots=True)
class TransferPause:
    """Báo máy kia tạm dừng một lượt truyền đang chạy (`CAP_PAUSE_V1`)."""

    TYPE: ClassVar[str] = "transfer_pause"

    transfer_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "transfer_id", validate_transfer_id(self.transfer_id))


@dataclass(frozen=True, slots=True)
class TransferResume:
    """Báo máy kia tiếp tục một lượt truyền đã tạm dừng (`CAP_PAUSE_V1`)."""

    TYPE: ClassVar[str] = "transfer_resume"

    transfer_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "transfer_id", validate_transfer_id(self.transfer_id))


@dataclass(frozen=True, slots=True)
class RelayPeers:
    """Nút trung gian báo danh sách `device_id` tin cậy đang nối trực tiếp (protocol = 2)."""

    TYPE: ClassVar[str] = "relay_peers"

    peers: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if isinstance(self.peers, str | bytes) or not isinstance(self.peers, Sequence):
            raise MessageError("peers phải là danh sách device_id")
        if len(self.peers) > MAX_RELAY_PEERS:
            raise MessageError(f"peers tối đa {MAX_RELAY_PEERS} thiết bị")
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in self.peers:
            did = validate_device_id(item)
            if did not in seen:
                seen.add(did)
                cleaned.append(did)
        object.__setattr__(self, "peers", tuple(cleaned))


@dataclass(frozen=True, slots=True)
class RelayFrame:
    """Khung truyền tiếp nhiều chặng mang `RelayEnvelope` mã hóa AEAD đầu-cuối (protocol = 2)."""

    TYPE: ClassVar[str] = "relay_frame"

    route_id: str
    src_device_id: str
    dst_device_id: str
    hop_limit: int
    seq: int
    nonce_b64: str
    ciphertext_b64: str

    def __post_init__(self) -> None:
        _validate_text(self.route_id, "route_id", MAX_RELAY_ROUTE_ID_LEN)
        validate_device_id(self.src_device_id)
        validate_device_id(self.dst_device_id)
        if self.src_device_id == self.dst_device_id:
            raise MessageError("src_device_id không được trùng dst_device_id")
        if type(self.hop_limit) is not int or not 1 <= self.hop_limit <= MAX_RELAY_HOPS:
            raise MessageError(f"hop_limit phải là số nguyên 1–{MAX_RELAY_HOPS}")
        if type(self.seq) is not int or self.seq < 0 or self.seq > MAX_SAFE_INTEGER:
            raise MessageError("seq phải là số nguyên không âm")
        if not isinstance(self.nonce_b64, str) or not 1 <= len(self.nonce_b64) <= 32:
            raise MessageError("nonce_b64 không hợp lệ")
        if (
            not isinstance(self.ciphertext_b64, str)
            or not 1 <= len(self.ciphertext_b64) <= MAX_RELAY_CIPHERTEXT_B64_LEN
        ):
            raise MessageError("ciphertext_b64 không hợp lệ")


@dataclass(frozen=True, slots=True)
class RelayStatus:
    """Phản hồi trạng thái định tuyến truyền tiếp từ nút trung gian hoặc đích."""

    TYPE: ClassVar[str] = "relay_status"

    route_id: str
    seq: int
    code: str
    detail: str | None = None

    def __post_init__(self) -> None:
        _validate_text(self.route_id, "route_id", MAX_RELAY_ROUTE_ID_LEN)
        if type(self.seq) is not int or self.seq < 0 or self.seq > MAX_SAFE_INTEGER:
            raise MessageError("seq phải là số nguyên không âm")
        if not isinstance(self.code, str) or self.code not in RELAY_STATUS_CODES:
            raise MessageError(f"code không hợp lệ: {self.code!r}")
        if self.detail is not None:
            _validate_text(self.detail, "detail", 256)


MAX_SYNC_RULE_ID_LEN = 32
MAX_SYNC_MANIFEST_CHUNK_ENTRIES = 500
MAX_SYNC_PULL_PATHS = 500
MAX_SYNC_CHUNK_B64_LEN = 200_000  # ~128 KiB mảnh tệp mã hóa base64


@dataclass(frozen=True, slots=True)
class SyncManifestReq:
    """Yêu cầu peer gửi manifest hiện tại của cặp đồng bộ `rule_id` (`folder-sync-v1`)."""

    TYPE: ClassVar[str] = "sync_manifest_req"

    rule_id: str

    def __post_init__(self) -> None:
        _validate_text(self.rule_id, "rule_id", MAX_SYNC_RULE_ID_LEN)


@dataclass(frozen=True, slots=True)
class SyncManifestRes:
    """Phản hồi một mảnh manifest của cặp đồng bộ `rule_id`."""

    TYPE: ClassVar[str] = "sync_manifest_res"

    rule_id: str
    seq: int
    total: int
    entries: tuple[dict[str, Any], ...] = ()

    def __post_init__(self) -> None:
        _validate_text(self.rule_id, "rule_id", MAX_SYNC_RULE_ID_LEN)
        if type(self.seq) is not int or self.seq < 0:
            raise MessageError("seq phải là số nguyên không âm")
        if type(self.total) is not int or self.total < 1 or self.seq >= self.total:
            raise MessageError("total phải ≥ 1 và seq < total")
        if isinstance(self.entries, str | bytes) or not isinstance(self.entries, Sequence):
            raise MessageError("entries phải là danh sách dict")
        if len(self.entries) > MAX_SYNC_MANIFEST_CHUNK_ENTRIES:
            raise MessageError(f"mỗi mảnh tối đa {MAX_SYNC_MANIFEST_CHUNK_ENTRIES} mục")
        cleaned: list[dict[str, Any]] = []
        for item in self.entries:
            if not isinstance(item, dict):
                raise MessageError("mỗi mục trong entries phải là dict")
            cleaned.append(dict(item))
        object.__setattr__(self, "entries", tuple(cleaned))


@dataclass(frozen=True, slots=True)
class SyncPullReq:
    """Yêu cầu peer đẩy danh sách tệp tương đối thuộc cặp đồng bộ `rule_id`."""

    TYPE: ClassVar[str] = "sync_pull_req"

    rule_id: str
    rel_paths: tuple[str, ...]

    def __post_init__(self) -> None:
        _validate_text(self.rule_id, "rule_id", MAX_SYNC_RULE_ID_LEN)
        if isinstance(self.rel_paths, str | bytes) or not isinstance(self.rel_paths, Sequence):
            raise MessageError("rel_paths phải là danh sách đường dẫn")
        if not 1 <= len(self.rel_paths) <= MAX_SYNC_PULL_PATHS:
            raise MessageError(f"rel_paths phải có 1–{MAX_SYNC_PULL_PATHS} đường dẫn")
        cleaned: list[str] = []
        for p in self.rel_paths:
            _validate_text(p, "rel_path", 1024)
            cleaned.append(p)
        object.__setattr__(self, "rel_paths", tuple(cleaned))


@dataclass(frozen=True, slots=True)
class SyncDeleteReq:
    """Yêu cầu peer xóa tệp `rel_path` (chỉ áp dụng khi peer bật `sync_deletes` và khớp SHA-256)."""

    TYPE: ClassVar[str] = "sync_delete_req"

    rule_id: str
    rel_path: str
    expected_sha256: str

    def __post_init__(self) -> None:
        _validate_text(self.rule_id, "rule_id", MAX_SYNC_RULE_ID_LEN)
        _validate_text(self.rel_path, "rel_path", 1024)
        if not isinstance(self.expected_sha256, str) or len(self.expected_sha256) != 64:
            raise MessageError("expected_sha256 phải là 64 ký tự hex")


@dataclass(frozen=True, slots=True)
class SyncFileChunk:
    """Một mảnh dữ liệu tệp thuộc cặp đồng bộ `rule_id` (ghi nguyên tử ở phía nhận)."""

    TYPE: ClassVar[str] = "sync_file_chunk"

    rule_id: str
    rel_path: str
    seq: int
    total: int
    sha256: str
    mtime_ns: int
    data_b64: str

    def __post_init__(self) -> None:
        _validate_text(self.rule_id, "rule_id", MAX_SYNC_RULE_ID_LEN)
        _validate_text(self.rel_path, "rel_path", 1024)
        if type(self.seq) is not int or self.seq < 0:
            raise MessageError("seq phải là số nguyên không âm")
        if type(self.total) is not int or self.total < 1 or self.seq >= self.total:
            raise MessageError("total phải ≥ 1 và seq < total")
        if not isinstance(self.sha256, str) or len(self.sha256) != 64:
            raise MessageError("sha256 phải là 64 ký tự hex")
        if type(self.mtime_ns) is not int or self.mtime_ns < 0:
            raise MessageError("mtime_ns phải là số nguyên không âm")
        if not isinstance(self.data_b64, str) or len(self.data_b64) > MAX_SYNC_CHUNK_B64_LEN:
            raise MessageError("data_b64 vượt quá giới hạn mảnh đồng bộ")


Message = (
    Hello
    | PairRequest
    | PairCommit
    | PairNonce
    | PairReveal
    | PairConfirm
    | PairAbort
    | ControlOpen
    | QuickOpen
    | QuickReady
    | QuickDataOpen
    | Ping
    | Pong
    | DataOpen
    | DataStreamOpen
    | SwarmDataOpen
    | Offer
    | OfferChunk
    | Accept
    | Reject
    | Resume
    | Complete
    | Verified
    | Cancel
    | DeltaProbe
    | DeltaMatch
    | SwarmJoin
    | SwarmLeave
    | SwarmHashes
    | SwarmState
    | SwarmHave
    | SwarmPull
    | SwarmPullReject
    | Clipboard
    | ChatText
    | TransferPause
    | TransferResume
    | RelayPeers
    | RelayFrame
    | RelayStatus
    | SyncManifestReq
    | SyncManifestRes
    | SyncPullReq
    | SyncDeleteReq
    | SyncFileChunk
)

_MESSAGE_TYPES: dict[str, type[Message]] = {
    cls.TYPE: cls
    for cls in (
        Hello,
        PairRequest,
        PairCommit,
        PairNonce,
        PairReveal,
        PairConfirm,
        PairAbort,
        ControlOpen,
        QuickOpen,
        QuickReady,
        QuickDataOpen,
        Ping,
        Pong,
        DataOpen,
        DataStreamOpen,
        SwarmDataOpen,
        Offer,
        OfferChunk,
        Accept,
        Reject,
        Resume,
        Complete,
        Verified,
        Cancel,
        DeltaProbe,
        DeltaMatch,
        SwarmJoin,
        SwarmLeave,
        SwarmHashes,
        SwarmState,
        SwarmHave,
        SwarmPull,
        SwarmPullReject,
        Clipboard,
        ChatText,
        TransferPause,
        TransferResume,
        RelayPeers,
        RelayFrame,
        RelayStatus,
        SyncManifestReq,
        SyncManifestRes,
        SyncPullReq,
        SyncDeleteReq,
        SyncFileChunk,
    )
}


def parse_message(obj: object) -> Message:
    """Đổi dict nhận từ khung thành message đã kiểm tra.

    Không phải dict, thiếu `type`, `type` không phải chuỗi, thiếu trường bắt buộc hay
    trường sai → MessageError. Trường tùy chọn (có giá trị mặc định, ví dụ `Reject.needed`)
    được vắng mặt, nhưng có mặt mà là `null` cũng là sai. `type` chưa biết →
    UnknownMessageType. Trường lạ bị bỏ qua.
    """
    if not isinstance(obj, dict):
        raise MessageError("message phải là một JSON object")
    if "type" not in obj:
        raise MessageError("message thiếu trường type")
    msg_type = obj["type"]
    if not isinstance(msg_type, str):
        raise MessageError("trường type phải là chuỗi")
    cls = _MESSAGE_TYPES.get(msg_type)
    if cls is None:
        raise UnknownMessageType(f"loại message chưa biết: {msg_type!r}")

    kwargs: dict[str, Any] = {}
    for f in fields(cls):
        optional = f.default is not MISSING
        if f.name not in obj:
            if optional:
                continue
            raise MessageError(f"message {msg_type} thiếu trường {f.name}")
        if optional and obj[f.name] is None:
            raise MessageError(f"trường {f.name} của message {msg_type} không được là null")
        kwargs[f.name] = obj[f.name]
    return cls(**kwargs)


def _wire_value(value: object) -> object:
    if isinstance(value, FileEntry | SwarmOffer):
        return value.to_dict()
    if isinstance(value, tuple):
        return [_wire_value(v) for v in value]
    return value


def to_dict(msg: Message) -> dict:
    """Dict để mã hóa thành khung; luôn có `type`. Bảo đảm `parse_message(to_dict(m)) == m`.

    Trường tùy chọn đang là None thì không ghi ra.
    """
    if type(msg) not in _MESSAGE_TYPES.values():
        raise TypeError(f"không phải message: {type(msg).__name__}")
    result: dict[str, object] = {"type": msg.TYPE}
    for f in fields(msg):
        value = getattr(msg, f.name)
        if value is None and f.default is not MISSING:
            continue
        if isinstance(msg, Hello) and f.name == "capabilities" and not value:
            continue
        if isinstance(msg, Offer) and f.name == "delta" and value is False:
            continue
        if isinstance(msg, SwarmState) and f.name == "extra_blocks" and not value:
            continue
        if isinstance(msg, SwarmPull) and f.name == "urgent" and value is False:
            continue
        if isinstance(msg, Resume) and f.name == "streams" and value == 1:
            continue
        result[f.name] = _wire_value(value)
    return result


# ---- Loại kết nối --------------------------------------------------------------------------


class ConnectionKind(StrEnum):
    """Loại kết nối trên cổng chung (protocol.md mục 2.1)."""

    PAIRING = "pairing"
    CONTROL = "control"
    DATA = "data"
    QUICK_CONTROL = "quick_control"
    QUICK_DATA = "quick_data"


class WrongConnectionKind(MessageError):
    """Message hợp lệ nhưng không được phép trên loại kết nối này (protocol.md mục 3.3)."""


# `hello` và message mở đầu (`control_open`, `data_open`) không thuộc tập nào: chúng chỉ
# xuất hiện đúng một lần, trước khi loại kết nối được xác định.
_ALLOWED_TYPES: dict[ConnectionKind, frozenset[str]] = {
    ConnectionKind.PAIRING: frozenset(
        cls.TYPE for cls in (PairRequest, PairCommit, PairNonce, PairReveal, PairConfirm, PairAbort)
    ),
    ConnectionKind.CONTROL: frozenset(
        cls.TYPE
        for cls in (
            Ping,
            Pong,
            Offer,
            OfferChunk,
            Accept,
            Reject,
            Resume,
            Complete,
            Verified,
            Cancel,
            DeltaProbe,
            DeltaMatch,
            SwarmJoin,
            SwarmLeave,
            SwarmHashes,
            SwarmState,
            SwarmHave,
            SwarmPull,
            SwarmPullReject,
            Clipboard,
            ChatText,
            TransferPause,
            TransferResume,
            RelayPeers,
            RelayFrame,
            RelayStatus,
            SyncManifestReq,
            SyncManifestRes,
            SyncPullReq,
            SyncDeleteReq,
            SyncFileChunk,
        )
    ),
    # Sau `data_open` / `swarm_data_open` / `quick_data_open` chỉ có khung khối nhị phân (mục 4.2).
    ConnectionKind.DATA: frozenset(),
    # Kênh điều khiển tạm thời (`quick-recv-v1`): chỉ cho phép truyền file cốt lõi,
    # tuyệt đối không cho phép clipboard, chat, swarm hay delta.
    ConnectionKind.QUICK_CONTROL: frozenset(
        cls.TYPE
        for cls in (
            QuickReady,
            Ping,
            Pong,
            Offer,
            OfferChunk,
            Accept,
            Reject,
            Resume,
            Complete,
            Verified,
            Cancel,
            TransferPause,
            TransferResume,
        )
    ),
    ConnectionKind.QUICK_DATA: frozenset(),
}


def allowed_types(kind: ConnectionKind | str) -> frozenset[str]:
    """Các `type` được nhận/gửi trên kết nối `kind` SAU message mở đầu.

    `kind` là chuỗi bằng giá trị của `ConnectionKind` cũng được; giá trị khác → ValueError.
    """
    return _ALLOWED_TYPES[ConnectionKind(kind)]


def opening_kind(msg: Message, *, has_client_cert: bool) -> ConnectionKind:
    """Loại kết nối do message mở đầu của client khai báo (protocol.md mục 2.1).

    `pair_request` chỉ hợp lệ khi client không gửi chứng chỉ (kết nối ẩn danh),
    `control_open`, `data_open` và `swarm_data_open` chỉ khi có. Mọi trường hợp khác → WrongConnectionKind.
    Không kiểm danh sách tin cậy: đó là việc của tầng `net`.
    """
    if isinstance(msg, PairRequest) and not has_client_cert:
        return ConnectionKind.PAIRING
    if isinstance(msg, QuickOpen) and not has_client_cert:
        return ConnectionKind.QUICK_CONTROL
    if isinstance(msg, QuickDataOpen) and not has_client_cert:
        return ConnectionKind.QUICK_DATA
    if isinstance(msg, ControlOpen) and has_client_cert:
        return ConnectionKind.CONTROL
    if isinstance(msg, DataOpen | DataStreamOpen | SwarmDataOpen) and has_client_cert:
        return ConnectionKind.DATA
    msg_type = getattr(msg, "TYPE", type(msg).__name__)
    cert_note = "có" if has_client_cert else "không có"
    raise WrongConnectionKind(f"{msg_type} không mở được kết nối khi client {cert_note} chứng chỉ")


def check_message_kind(kind: ConnectionKind | str, msg: Message) -> None:
    """`msg.TYPE` không thuộc `allowed_types(kind)` → WrongConnectionKind."""
    if type(msg) not in _MESSAGE_TYPES.values():
        raise TypeError(f"không phải message: {type(msg).__name__}")
    kind = ConnectionKind(kind)
    if msg.TYPE not in _ALLOWED_TYPES[kind]:
        raise WrongConnectionKind(f"{msg.TYPE} không hợp lệ trên kết nối {kind.value}")


# ---- Chia mảnh & lắp ráp Offer lớn (sans-IO) -----------------------------------------------

_OFFER_CHUNK_OVERHEAD = 160  # dự phòng byte vỏ JSON cho `offer_chunk`


def _estimate_entry_json_bytes(entry: FileEntry) -> int:
    """Ước lượng cận trên kích thước JSON UTF-8 của một `FileEntry` mà không gọi `json.dumps`."""
    # Khung `{"name":"","size":,"mtime":}` (28 byte) + tối đa 16 chữ số size + 16 chữ số mtime <= 64 byte.
    name = entry.name
    n_bytes = len(name) if name.isascii() else len(name.encode("utf-8"))
    if '"' in name or "\\" in name:
        n_bytes += name.count('"') + name.count("\\")
    total = 64 + n_bytes
    if entry.rel_path:
        rel = entry.rel_path
        r_bytes = len(rel) if rel.isascii() else len(rel.encode("utf-8"))
        if '"' in rel or "\\" in rel:
            r_bytes += rel.count('"') + rel.count("\\")
        total += 16 + r_bytes
    if entry.is_dir:
        total += 14
    return total


def split_offer_for_wire(
    offer: Offer,
    *,
    max_frame_bytes: int = OFFER_CHUNK_TARGET_BYTES,
) -> tuple[Offer | OfferChunk, ...]:
    """Đóng gói `Offer` vừa khung điều khiển: trả `(offer,)` nếu gọn, ngược lại tách thành `OfferChunk`."""
    if offer.manifest_chunks is not None:
        return (offer,)
    if max_frame_bytes < 1024:
        raise ValueError("max_frame_bytes quá nhỏ")
    # Ước lượng cận trên cực nhanh O(N) bằng độ dài UTF-8, không chạy json.dumps cho từng mục.
    entry_sizes = [_estimate_entry_json_bytes(e) for e in offer.files]
    estimated_total = _OFFER_CHUNK_OVERHEAD + sum(entry_sizes) + max(0, len(entry_sizes) - 1)
    if estimated_total <= max_frame_bytes:
        if offer.swarm is None:
            return (offer,)
        full_bytes = len(
            json.dumps(to_dict(offer), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        if full_bytes <= max_frame_bytes:
            return (offer,)

    chunks: list[OfferChunk] = []
    batch: list[FileEntry] = []
    batch_bytes = _OFFER_CHUNK_OVERHEAD
    for entry, size in zip(offer.files, entry_sizes, strict=True):
        added = size + (1 if batch else 0)
        if batch and batch_bytes + added > max_frame_bytes:
            chunks.append(OfferChunk(offer.transfer_id, len(chunks), tuple(batch)))
            batch = [entry]
            batch_bytes = _OFFER_CHUNK_OVERHEAD + size
        else:
            batch.append(entry)
            batch_bytes += added
    if batch:
        chunks.append(OfferChunk(offer.transfer_id, len(chunks), tuple(batch)))

    header = Offer(
        offer.transfer_id,
        offer.block_size,
        (),
        delta=offer.delta,
        swarm=offer.swarm,
        total_files=len(offer.files),
        manifest_chunks=len(chunks),
    )
    return (header, *chunks)


OFFER_ASSEMBLER_TTL = 60.0  # giây tối đa cho một offer chia mảnh chưa đủ mảnh


@dataclass(slots=True)
class _PendingChunkedOffer:
    header: Offer
    expected_files: int
    expected_chunks: int
    started_at: float = 0.0
    last_chunk_at: float = 0.0
    next_chunk: int = 0
    files: list[FileEntry] = field(default_factory=list)


class OfferAssembler:
    """Lắp ráp `Offer` chia mảnh trên một kết nối điều khiển (sans-IO)."""

    def __init__(
        self,
        *,
        max_pending: int = MAX_PENDING_CHUNKED_OFFERS,
        max_total_files: int = MAX_OFFER_FILES,
        ttl: float = OFFER_ASSEMBLER_TTL,
    ) -> None:
        self._max_pending = max(1, int(max_pending))
        self._max_total_files = max(1, int(max_total_files))
        self._ttl = max(1.0, float(ttl))
        self._pending: dict[str, _PendingChunkedOffer] = {}
        self._buffered_files: int = 0

    def clear(self) -> None:
        self._pending.clear()
        self._buffered_files = 0

    def discard(self, transfer_id: str) -> None:
        """Gỡ bỏ phiên lắp ráp dở cho `transfer_id` (ví dụ khi nhận `Cancel`)."""
        removed = self._pending.pop(transfer_id, None)
        if removed is not None:
            self._buffered_files = max(0, self._buffered_files - len(removed.files))

    def prune(self, now: float) -> int:
        """Xóa mọi offer chia mảnh treo quá `ttl` giây; trả số phiên đã dọn."""
        expired = [tid for tid, st in self._pending.items() if now - st.last_chunk_at >= self._ttl]
        for tid in expired:
            self.discard(tid)
        return len(expired)

    def feed(self, msg: Offer | OfferChunk, *, now: float | None = None) -> Offer | None:
        """Nhận `Offer` hoặc `OfferChunk`; trả `Offer` hoàn chỉnh khi đủ mảnh, ngược lại `None`."""
        if now is not None:
            self.prune(now)
        ts = 0.0 if now is None else float(now)
        if isinstance(msg, Offer):
            if msg.manifest_chunks is None:
                return msg
            assert msg.total_files is not None
            tid = msg.transfer_id
            if tid in self._pending:
                self.discard(tid)
                raise MessageError(f"trùng offer chia mảnh cho {tid}")
            if len(self._pending) >= self._max_pending:
                raise MessageError("quá nhiều offer chia mảnh đang chờ lắp ráp")
            # Kiểm tra ngân sách số file chờ tối đa toàn kết nối (chặn OOM từ nhiều phiên dở).
            reserved = sum(st.expected_files for st in self._pending.values())
            if reserved + msg.total_files > self._max_total_files:
                raise MessageError("tổng số file chờ lắp ráp offer vượt quá giới hạn bộ nhớ")
            self._pending[tid] = _PendingChunkedOffer(
                header=msg,
                expected_files=msg.total_files,
                expected_chunks=msg.manifest_chunks,
                started_at=ts,
                last_chunk_at=ts,
            )
            return None

        tid = msg.transfer_id
        state = self._pending.get(tid)
        if state is None:
            raise MessageError(f"nhận offer_chunk cho lượt không tồn tại: {tid}")
        if msg.chunk_index != state.next_chunk:
            self.discard(tid)
            raise MessageError(f"thứ tự offer_chunk sai: mong đợi {state.next_chunk}, nhận {msg.chunk_index}")
        if len(state.files) + len(msg.files) > state.expected_files:
            self.discard(tid)
            raise MessageError("tổng số file trong offer_chunk vượt quá total_files")
        if self._buffered_files + len(msg.files) > self._max_total_files:
            self.discard(tid)
            raise MessageError("bộ đệm lắp ráp offer vượt quá giới hạn")
        state.files.extend(msg.files)
        self._buffered_files += len(msg.files)
        state.last_chunk_at = ts
        state.next_chunk += 1
        if state.next_chunk < state.expected_chunks:
            return None
        self.discard(tid)
        if len(state.files) != state.expected_files:
            raise MessageError(
                f"số file lắp ráp ({len(state.files)}) không khớp total_files ({state.expected_files})"
            )
        hdr = state.header
        return Offer(
            hdr.transfer_id,
            hdr.block_size,
            tuple(state.files),
            delta=hdr.delta,
            swarm=hdr.swarm,
        )
