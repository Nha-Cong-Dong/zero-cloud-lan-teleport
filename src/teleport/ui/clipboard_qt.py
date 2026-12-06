"""Clipboard thật của hệ điều hành cho `app.clipboard.ClipboardSync`: `QtClipboardBackend` (mvp F8).

Đây là chỗ duy nhất của Teleport chạm `QClipboard`, và chỉ trên thread Qt. Hợp đồng `ClipboardBackend`
(gọi trên loop của node, `on_change` từ mọi thread, mọi lỗi coi như `FAILED`) ở docstring
`app.clipboard`.

**Thread** (docs/architecture.md mục 5):
- `QtClipboardBackend` dựng trên thread Qt (`ui.app` dựng một cái cho mỗi `NodeHost`, qua
  `NodeOptions.clipboard`, và gọi `dispose()` khi host đó phát `stopped`), nối `QClipboard.dataChanged`
  ngay trong `__init__`. Slot chỉ gọi `on_change` khi đã `start` và chưa `stop` (cờ có khóa); `stop()`
  chỉ đổi cờ, không chờ gì. Không dùng `QThreadPool.clear()` (PySide6 không nhả callable Python đã
  xếp): việc pool chưa chạy tự thoát khi tới lượt.
- `read()` / `write()` chạy trên loop của node: tạo Future, chuyển việc sang thread Qt qua signal nội
  bộ `_request` nối kiểu `QueuedConnection` (mẫu `NodeHost._relay`); kết quả về bằng
  `loop.call_soon_threadsafe`, chỉ đặt khi Future chưa xong (bị hủy vì quá hạn thì bỏ); loop đã đóng
  (`RuntimeError`) thì bỏ. QObject đã bị xóa (`RuntimeError` khi phát signal) → `FAILED`. Sau `stop()`
  mọi việc mới trả `FAILED`.
- Future xong (có kết quả, hay bị hủy vì quá hạn) đặt một `threading.Event` (`add_done_callback`):
  mỗi bước trên thread Qt và trong pool kiểm cờ này trước khi làm (và giữa các bước giải mã / mã hóa),
  đã đặt thì thoát, nhả dữ liệu; ghi ảnh đã quá hạn thì không `setImage`. Pool còn việc quá hạn chưa
  thoát thì việc ảnh mới trả `FAILED` ngay, không xếp thêm (ảnh 8192² chiếm 256 MiB mỗi bản).
- Giải mã / mã hóa PNG và tính fingerprint ảnh chạy trong `QThreadPool` riêng, `maxThreadCount = 1`;
  ngoài thread Qt chỉ có `QImage` (không bao giờ `QPixmap`). Đổi định dạng bằng `QImage.convertTo`
  tại chỗ (không giữ hai bản). `QMimeData` không giữ qua khỏi slot: tên định dạng và giá trị DWORD được
  chép ra ngay trong slot.

**Đọc** (thread Qt): `is_sensitive(formats, giá trị)` → `SENSITIVE` (trình quản lý mật khẩu; Windows
thấy tên định dạng dạng `application/x-qt-windows-mime;value="…"`); văn bản không rỗng (ưu tiên hơn
ảnh) dài hơn 2 × `MAX_TEXT_BYTES` code point → `TOO_LARGE`, còn lại `OK` (fingerprint để rỗng:
`ClipboardSync` tự tính); không có chữ mà có ảnh → `clipboard.image()`, cạnh > `MAX_IMAGE_SIDE` →
`TOO_LARGE` (cạnh ảnh cục bộ chỉ biết sau `clipboard.image()`, việc chuyển DIB 8K trên Windows có thể làm
đứng thread Qt cỡ giây; chưa đo trên Windows thật, số đo nền offscreen ở docs/benchmark.md mục 9.4). Ảnh vẫn
là đúng dữ liệu của lần ghi ảnh gần nhất (cùng `QImage.cacheKey()`: app đang giữ clipboard, đây là vọng của
lần ghi) → `OK` với `ClipContent(PNG, b"", fingerprint đã ghi)`, không mã hóa: `ClipboardSync` chỉ cập nhật
`LoopGuard` và không gửi (hợp đồng ở docstring `teleport.app.clipboard`). Không thì sang pool: đổi về
`RGBA8888`, bỏ đệm hàng nếu có, `image_fingerprint(w, h, "RGBA8888", pixels)` (từ `memoryview` của
`constBits()` khi không có đệm); **kiểm sơ bộ**: nén dòng các hàng pixel bằng
`zlib.compressobj(PRESCREEN_ZLIB_LEVEL)` theo khối `PRESCREEN_CHUNK_BYTES` (kiểm cờ hủy giữa các khối), đầu
ra vượt `PRESCREEN_LIMIT_BYTES` (= 2 × `MAX_PNG_BYTES`, nới để ảnh mà PNG có bộ lọc vừa trần không bị từ
chối nhầm) thì dừng sớm và trả `TOO_LARGE` (ảnh nhiễu khó nén không bao giờ được mã hóa PNG đầy đủ); qua
được thì mã hóa PNG qua `QBuffer` với mức nén mặc định của Qt (hạ mức nén chỉ nhanh hơn ~10 % mà PNG lớn hơn
1,4–3 lần, dễ thành `TOO_LARGE`; phần chậm là libpng xử lý từng hàng, benchmark.md mục 9.4);
PNG > `MAX_PNG_BYTES` → `TOO_LARGE` (kiểm cỡ bộ đệm trước khi chép ra `bytes`).
Không có gì → `EMPTY` (không định dạng nào) / `UNSUPPORTED`.

**Ghi**: văn bản trên thread Qt: `setText`, đọc lại `text()` → `text_fingerprint`; đọc lại rỗng (ứng
dụng khác đang giữ clipboard) thì thử lại tối đa `WRITE_RETRIES` lần, cách `WRITE_RETRY_MS` (`QTimer`,
không chặn), rồi `FAILED`. Ảnh: trong pool `QImageReader` trên `QBuffer`, định dạng ép “png”,
`setAllocationLimit(IMAGE_ALLOCATION_LIMIT_MB)`; đọc `size()` từ header **trước** khi giải mã, không hợp
lệ hay cạnh > `MAX_IMAGE_SIDE` → `REJECTED` (bom giải nén không được giải mã); `read()` rỗng (hỏng,
cụt, vượt trần cấp phát — PNG 16 bit 8192² bị từ chối, chấp nhận) → `REJECTED`; đổi `RGBA8888`, tính
fingerprint; về thread Qt `setImage`, lấy `clipboard.image()`; đọc lại rỗng → `FAILED`; đọc lại cùng
dữ liệu (cùng `cacheKey()`) → fingerprint đọc lại = fingerprint đã ghi, không qua pool lần hai; khác thì
về pool tính fingerprint đọc lại; trả `(fingerprint, fingerprint đọc lại)` + `image_size`. Không polling:
Wayland không báo `dataChanged` khi app không có tiêu điểm, macOS có thể chỉ báo khi app được kích hoạt
(ghi ở docs/ke_hoach.md mục 3.6).

Không ghi gì ra đĩa; log chỉ có tên loại lỗi (mvp N9).
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import functools
import hashlib
import logging
import shutil
import struct
import subprocess
import sys
import threading
import zlib
from collections.abc import Callable
from enum import StrEnum
from typing import Any, cast

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QObject,
    Qt,
    QThread,
    QThreadPool,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import QClipboard, QGuiApplication, QImage, QImageReader, QImageWriter

from teleport.app.clipboard import (
    ClipContent,
    ClipRead,
    ClipWrite,
    ReadStatus,
    WriteStatus,
)
from teleport.core.clipboard import (
    MAX_IMAGE_SIDE,
    MAX_PNG_BYTES,
    MAX_TEXT_BYTES,
    image_fingerprint,
    is_sensitive,
    text_fingerprint,
)
from teleport.core.messages import ClipKind

log = logging.getLogger(__name__)

PIXEL_FORMAT = "RGBA8888"  # định dạng pixel cố định của fingerprint ảnh (hợp đồng `core.clipboard`)
IMAGE_ALLOCATION_LIMIT_MB = 300  # trần cấp phát của `QImageReader` (8192² RGBA8888 = 256 MiB)
WRITE_RETRIES = 3  # lần thử lại khi đọc lại văn bản vừa ghi ra rỗng
WRITE_RETRY_MS = 50
PRESCREEN_ZLIB_LEVEL = 1  # mức zlib của bước kiểm sơ bộ ảnh trước khi mã hóa PNG
PRESCREEN_CHUNK_BYTES = 4 * 1024 * 1024  # mỗi lần nén bao nhiêu byte pixel (kiểm cờ hủy giữa các khối)
PRESCREEN_LIMIT_BYTES = 2 * MAX_PNG_BYTES  # đầu ra kiểm sơ bộ vượt mức này → `TOO_LARGE`, không mã hóa PNG
FAST_PNG_PIXELS = 4096 * 4096  # ngưỡng số điểm ảnh dùng bộ mã hóa PNG nhanh (filter 0 + zlib level 1)
FAST_PNG_CHUNK_ROWS = 64
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
DISPOSE_RETRY_MS = 100  # `dispose()`: pool còn việc đang chạy thì hẹn lại sau chừng này
MACOS_POLL_INTERVAL_MS = 500  # chu kỳ kiểm tra `NSPasteboard.changeCount` khi có thiết bị bật đồng bộ
WL_PROBE_TIMEOUT = 1.0  # giây thăm dò `wl-paste --list-types` trên Wayland
WL_CMD_TIMEOUT = 3.0  # giây tối đa cho mỗi lệnh `wl-paste` / `wl-copy`

_Result = ClipRead | ClipWrite
_Cancelled = Callable[[], bool]


class ClipboardPlatformMode(StrEnum):
    """Cơ chế theo dõi clipboard chạy nền theo hệ điều hành / display server."""

    QT_NATIVE = "qt_native"
    MACOS_POLL = "macos_poll"
    WAYLAND_DATA_CONTROL = "wayland_data_control"
    WAYLAND_FOREGROUND_ONLY = "wayland_foreground_only"


def _platform() -> str:
    """Seam kiểm thử: trả về `sys.platform`."""
    return sys.platform


def _qt_platform_name(app: QGuiApplication | None) -> str:
    """Seam kiểm thử: tên backend Qt đang chạy (ví dụ `windows`, `wayland`, `cocoa`)."""
    return app.platformName() if app is not None else ""


def _which(cmd: str) -> str | None:
    """Seam kiểm thử: `shutil.which`."""
    return shutil.which(cmd)


def _run_cmd(
    args: list[str],
    *,
    input_bytes: bytes | None = None,
    timeout: float = WL_CMD_TIMEOUT,
) -> subprocess.CompletedProcess[bytes]:
    """Seam kiểm thử: chạy công cụ clipboard Wayland đồng bộ trong worker."""
    return subprocess.run(args, input=input_bytes, capture_output=True, timeout=timeout, check=False)


def _spawn_watcher(args: list[str]) -> subprocess.Popen[bytes]:
    """Seam kiểm thử: khởi chạy tiến trình con `wl-paste --watch`."""
    return subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
    )


def _macos_change_count_fn() -> Callable[[], int] | None:
    """Seam kiểm thử: đọc `[NSPasteboard generalPasteboard].changeCount` qua `libobjc.dylib`.

    Chỉ tải `libobjc.dylib` khi thực sự chạy ở chế độ `MACOS_POLL` để không ảnh hưởng Windows/Linux.
    """
    try:
        libobjc = ctypes.CDLL("/usr/lib/libobjc.dylib")
    except OSError:
        return None
    libobjc.objc_getClass.argtypes = [ctypes.c_char_p]
    libobjc.objc_getClass.restype = ctypes.c_void_p
    libobjc.sel_registerName.argtypes = [ctypes.c_char_p]
    libobjc.sel_registerName.restype = ctypes.c_void_p
    send_id = ctypes.cast(
        libobjc.objc_msgSend,
        ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p),
    )
    send_int = ctypes.cast(
        libobjc.objc_msgSend,
        ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p),
    )
    cls = libobjc.objc_getClass(b"NSPasteboard")
    sel_general = libobjc.sel_registerName(b"generalPasteboard")
    sel_count = libobjc.sel_registerName(b"changeCount")
    if not cls or not sel_general or not sel_count:
        return None

    def read_count() -> int:
        pb = send_id(cls, sel_general)
        if not pb:
            return -1
        return int(send_int(pb, sel_count))

    return read_count


def _wayland_data_control_supported() -> bool:
    if not _which("wl-paste") or not _which("wl-copy"):
        return False
    try:
        proc = _run_cmd(["wl-paste", "--list-types"], timeout=WL_PROBE_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return False
    if proc.returncode == 0:
        return True
    stderr = proc.stderr.decode("utf-8", "ignore").casefold()
    return "nothing is copied" in stderr or "no selection" in stderr


def _detect_platform_mode(app: QGuiApplication | None) -> ClipboardPlatformMode:
    if _platform() == "darwin":
        return ClipboardPlatformMode.MACOS_POLL
    if _qt_platform_name(app).casefold().startswith("wayland"):
        if _wayland_data_control_supported():
            return ClipboardPlatformMode.WAYLAND_DATA_CONTROL
        return ClipboardPlatformMode.WAYLAND_FOREGROUND_ONLY
    return ClipboardPlatformMode.QT_NATIVE


class _Reply:
    """Trả kết quả về Future trên loop của node (gọi được từ mọi thread, chỉ lần đầu có tác dụng).

    `dead`: Future đã xong (có kết quả, bị hủy vì quá hạn hay node đóng); cờ `threading.Event` đặt bằng
    `add_done_callback` trên loop, đọc được từ mọi thread. `sent`: chính backend đã trả kết quả."""

    __slots__ = ("_dead", "_future", "_loop", "sent")

    def __init__(self, loop: asyncio.AbstractEventLoop, future: asyncio.Future[_Result]) -> None:
        self._loop = loop
        self._future = future
        self._dead = threading.Event()
        self.sent = False
        future.add_done_callback(self._on_done)  # dựng trên loop nên gọi được ở đây

    def _on_done(self, _future: asyncio.Future[_Result]) -> None:
        self._dead.set()

    @property
    def dead(self) -> bool:
        return self._dead.is_set()

    def __call__(self, result: _Result) -> None:
        self.sent = True
        with contextlib.suppress(RuntimeError):  # loop đã đóng: không còn ai chờ
            self._loop.call_soon_threadsafe(self._set, result)

    def _set(self, result: _Result) -> None:
        if not self._future.done():  # đã hủy (quá hạn, node đóng) thì bỏ kết quả
            self._future.set_result(result)


def _rgba(image: QImage) -> QImage:
    """`image` đổi **tại chỗ** sang RGBA8888 (`convertTo`: không giữ thêm một bản; ảnh đang dùng chung
    ngầm thì tự tách). Bên gọi phải là chủ của `image`."""
    if image.format() != QImage.Format.Format_RGBA8888:
        image.convertTo(QImage.Format.Format_RGBA8888)
    return image


def _fingerprint(image: QImage) -> str:
    """Fingerprint theo pixel của `image` đã ở `RGBA8888` (các hàng nối liền, không đệm)."""
    width, height = image.width(), image.height()
    row = 4 * width
    stride = image.bytesPerLine()
    bits = image.constBits()
    view = bits if isinstance(bits, memoryview) else memoryview(bits)
    if stride == row:
        pixels = view[: row * height]
    else:
        pixels = memoryview(b"".join(view[y * stride : y * stride + row] for y in range(height)))
    # `image_fingerprint` chỉ đưa `pixels` vào `hashlib`, nhận được memoryview (không chép 256 MiB).
    return image_fingerprint(width, height, PIXEL_FORMAT, cast(bytes, pixels))


def _never() -> bool:
    return False


def prescreen(image: QImage, cancelled: _Cancelled = _never) -> int | None:
    """Kiểm sơ bộ (pool): số byte nén dòng các hàng pixel của `image` bằng zlib mức
    `PRESCREEN_ZLIB_LEVEL`, theo khối `PRESCREEN_CHUNK_BYTES`; dừng ngay khi vượt
    `PRESCREEN_LIMIT_BYTES` (trả số đã đếm, > trần). `cancelled()` True giữa các khối → None."""
    limit = PRESCREEN_LIMIT_BYTES
    stride = image.bytesPerLine()
    total = stride * image.height()
    bits = image.constBits()
    view = bits if isinstance(bits, memoryview) else memoryview(bits)
    step = max(stride, PRESCREEN_CHUNK_BYTES // max(1, stride) * stride)
    compressor = zlib.compressobj(PRESCREEN_ZLIB_LEVEL)
    out = 0
    for start in range(0, total, step):
        if cancelled():
            return None
        out += len(compressor.compress(view[start : min(total, start + step)]))
        if out > limit:
            return out
    return out + len(compressor.flush())


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag)
    crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
    return struct.pack("!I", len(payload)) + tag + payload + struct.pack("!I", crc)


def _fast_encode_rgba_png(rgba: QImage, cancelled: _Cancelled = _never) -> bytes | None:
    """Mã hóa nhanh ảnh RGBA8888 thành PNG chuẩn RFC 2083 (filter 0, zlib level 1).

    Trả `None` khi bị hủy hoặc dung lượng vượt `MAX_PNG_BYTES` để rơi về đường dự phòng.
    """
    width, height = rgba.width(), rgba.height()
    if width <= 0 or height <= 0 or cancelled():
        return None
    row_bytes = 4 * width
    stride = rgba.bytesPerLine()
    if stride < row_bytes:
        return None
    bits = rgba.constBits()
    view = bits if isinstance(bits, memoryview) else memoryview(bits)
    compressor = zlib.compressobj(PRESCREEN_ZLIB_LEVEL)
    idat_parts: list[bytes] = []
    compressed_len = 0
    ihdr = _png_chunk(b"IHDR", struct.pack("!IIBBBBB", width, height, 8, 6, 0, 0, 0))
    iend = _png_chunk(b"IEND", b"")
    overhead = len(_PNG_SIGNATURE) + len(ihdr) + 12 + len(iend)
    max_idat = MAX_PNG_BYTES - overhead
    if max_idat <= 0:
        return None

    for y_start in range(0, height, FAST_PNG_CHUNK_ROWS):
        if cancelled():
            return None
        y_end = min(height, y_start + FAST_PNG_CHUNK_ROWS)
        block = bytearray()
        for y in range(y_start, y_end):
            off = y * stride
            block.append(0)
            block.extend(view[off : off + row_bytes])
        piece = compressor.compress(block)
        if piece:
            compressed_len += len(piece)
            if compressed_len > max_idat:
                return None
            idat_parts.append(piece)

    tail = compressor.flush()
    if tail:
        compressed_len += len(tail)
        if compressed_len > max_idat:
            return None
        idat_parts.append(tail)

    idat_payload = b"".join(idat_parts)
    if not idat_payload:
        return None
    return _PNG_SIGNATURE + ihdr + _png_chunk(b"IDAT", idat_payload) + iend


def encode_raw_png(raw: bytes, cancelled: _Cancelled = _never) -> ClipRead:
    """Kiểm tra PNG gốc từ clipboard (`image/png`) và tính fingerprint pixel mà không mã hóa lại."""
    if not raw.startswith(_PNG_SIGNATURE) or cancelled():
        return ClipRead(ReadStatus.FAILED)
    if len(raw) > MAX_PNG_BYTES:
        return ClipRead(ReadStatus.TOO_LARGE, size=len(raw))
    buffer = QBuffer()
    buffer.setData(QByteArray(raw))
    if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
        return ClipRead(ReadStatus.FAILED)
    try:
        reader = QImageReader(buffer, QByteArray(b"png"))
        reader.setDecideFormatFromContent(False)
        reader.setAllocationLimit(IMAGE_ALLOCATION_LIMIT_MB)
        size = reader.size()
        width, height = size.width(), size.height()
        if not size.isValid() or width <= 0 or height <= 0:
            return ClipRead(ReadStatus.FAILED)
        if width > MAX_IMAGE_SIDE or height > MAX_IMAGE_SIDE:
            return ClipRead(ReadStatus.TOO_LARGE, size=max(len(raw), 4 * width * height))
        if cancelled():
            return ClipRead(ReadStatus.FAILED)
        image = reader.read()
    finally:
        buffer.close()
    if image.isNull() or cancelled():
        return ClipRead(ReadStatus.FAILED)
    rgba = _rgba(image)
    if rgba.isNull() or cancelled():
        return ClipRead(ReadStatus.FAILED)
    fingerprint = _fingerprint(rgba)
    if cancelled():
        return ClipRead(ReadStatus.FAILED)
    return ClipRead(ReadStatus.OK, ClipContent(ClipKind.PNG, raw, fingerprint), len(raw))


def encode_image(image: QImage, cancelled: _Cancelled = _never) -> ClipRead:
    """Ảnh clipboard máy này → `ClipRead` (chạy trong pool): RGBA8888 (tại chỗ: bên gọi nhường
    `image`), fingerprint, kiểm sơ bộ (`prescreen`), mã hóa PNG. `cancelled()` True giữa các bước →
    `FAILED` ngay."""
    rgba = _rgba(image)
    if rgba.isNull() or cancelled():
        return ClipRead(ReadStatus.FAILED)
    fingerprint = _fingerprint(rgba)
    if cancelled():
        return ClipRead(ReadStatus.FAILED)
    estimate = prescreen(rgba, cancelled)
    if estimate is None:
        return ClipRead(ReadStatus.FAILED)
    if estimate > PRESCREEN_LIMIT_BYTES:
        return ClipRead(ReadStatus.TOO_LARGE, size=estimate)
    if rgba.width() * rgba.height() >= FAST_PNG_PIXELS:
        fast_png = _fast_encode_rgba_png(rgba, cancelled)
        if cancelled():
            return ClipRead(ReadStatus.FAILED)
        if fast_png is not None:
            return ClipRead(ReadStatus.OK, ClipContent(ClipKind.PNG, fast_png, fingerprint), len(fast_png))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QImageWriter(buffer, QByteArray(b"png"))
    if not writer.write(rgba) or cancelled():
        return ClipRead(ReadStatus.FAILED)
    size = buffer.size()
    if size > MAX_PNG_BYTES:  # trước khi chép ra `bytes`: không chép bản quá trần
        return ClipRead(ReadStatus.TOO_LARGE, size=size)
    png = bytes(buffer.data().data())
    buffer.close()
    if not png:
        return ClipRead(ReadStatus.FAILED)
    return ClipRead(ReadStatus.OK, ClipContent(ClipKind.PNG, png, fingerprint), len(png))


def decode_png(png: bytes, cancelled: _Cancelled = _never) -> tuple[QImage, str] | None:
    """PNG nhận được → (ảnh RGBA8888, fingerprint) hay None (`REJECTED`; hay `cancelled()` True giữa các
    bước), chạy trong pool.

    Đọc kích thước ở header **trước** khi giải mã: không hợp lệ hay cạnh > `MAX_IMAGE_SIDE` thì không
    giải mã. Trần cấp phát `IMAGE_ALLOCATION_LIMIT_MB`."""
    buffer = QBuffer()
    buffer.setData(QByteArray(png))
    if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
        return None
    try:
        reader = QImageReader(buffer, QByteArray(b"png"))
        reader.setDecideFormatFromContent(False)
        reader.setAllocationLimit(IMAGE_ALLOCATION_LIMIT_MB)
        size = reader.size()
        width, height = size.width(), size.height()
        if not size.isValid() or not (1 <= width <= MAX_IMAGE_SIDE and 1 <= height <= MAX_IMAGE_SIDE):
            return None
        if cancelled():
            return None
        image = reader.read()
    finally:
        buffer.close()
    if image.isNull() or cancelled():
        return None
    rgba = _rgba(image)
    if rgba.isNull() or rgba.width() != width or rgba.height() != height or cancelled():
        return None
    return rgba, _fingerprint(rgba)


class QtClipboardBackend(QObject):
    """`ClipboardBackend` trên `QClipboard` (xem docstring module). Dựng trên thread Qt.

    `clipboard`: mặc định `QGuiApplication.clipboard()` (test có thể truyền cái khác)."""

    _request = Signal(object)  # hàm không tham số, chạy trên thread Qt

    def __init__(self, parent: QObject | None = None, *, clipboard: QClipboard | None = None) -> None:
        super().__init__(parent)
        self._clipboard = clipboard if clipboard is not None else QGuiApplication.clipboard()
        self._guard = threading.Lock()
        self._on_change: Callable[[], None] | None = None  # đọc/ghi khi giữ `_guard`
        self._stopped = False  # đọc/ghi khi giữ `_guard`
        self._monitoring_active = False  # trạng thái theo dõi nền hiện tại; giữ `_guard`
        self._in_pool: dict[object, _Reply] = {}  # việc đã đưa vào pool, chưa xong; giữ `_guard`
        # Ảnh vừa ghi còn trên clipboard: (`QImage.cacheKey()` đọc lại, fingerprint); giữ `_guard`.
        self._echo: tuple[int, str] | None = None
        self._wl_echo: tuple[str, str] | None = None  # (sha256_png, pixel_fingerprint) trên Wayland
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._request.connect(self._on_request, Qt.ConnectionType.QueuedConnection)
        self._clipboard.dataChanged.connect(self._on_data_changed)
        app = QGuiApplication.instance()
        self._app = app if isinstance(app, QGuiApplication) else None
        if self._app is not None:
            self._app.applicationStateChanged.connect(self._on_app_state_changed)
        self.platform_mode = _detect_platform_mode(self._app)
        self._macos_timer: QTimer | None = None
        self._macos_count_reader: Callable[[], int] | None = None
        self._macos_last_count: int | None = None
        if self.platform_mode is ClipboardPlatformMode.MACOS_POLL:
            self._macos_count_reader = _macos_change_count_fn()
            timer = QTimer(self)
            timer.setTimerType(Qt.TimerType.CoarseTimer)
            timer.setInterval(MACOS_POLL_INTERVAL_MS)
            timer.timeout.connect(self._on_macos_poll)
            self._macos_timer = timer
        self._wl_proc: Any = None
        self._wl_thread: threading.Thread | None = None

    @property
    def background_limited(self) -> bool:
        """True trên Wayland không có `data-control` (chỉ đọc đổi mới khi cửa sổ hoạt động)."""
        return self.platform_mode is ClipboardPlatformMode.WAYLAND_FOREGROUND_ONLY

    # ---- Hợp đồng `ClipboardBackend` (loop của node) ---------------------------------------------

    def start(self, on_change: Callable[[], None]) -> None:
        with self._guard:
            if not self._stopped:
                self._on_change = on_change

    def set_monitoring(self, active: bool) -> None:
        """Bật/tắt theo dõi chạy nền (macOS poll / Wayland watch) theo thiết bị đang bật đồng bộ."""
        want = bool(active)
        if self.stopped:
            want = False
        with contextlib.suppress(RuntimeError):
            self._request.emit(lambda: self._set_monitoring_on_qt(want))

    def stop(self) -> None:
        """Chỉ đổi cờ (có khóa); việc pool chưa chạy tự thoát khi tới lượt (không `QThreadPool.clear()`)."""
        with self._guard:
            self._stopped = True
            self._monitoring_active = False
            self._on_change = None
            self._echo = None
            self._wl_echo = None
        self._stop_wayland_watcher()
        if self._macos_timer is not None:
            try:
                if QThread.currentThread() == self.thread():
                    self._macos_timer.stop()
                else:
                    self._request.emit(self._stop_monitoring_on_qt)
            except RuntimeError:
                pass

    async def read(self) -> ClipRead:
        result = await self._run(lambda reply: self._read_on_qt(reply, ignore_echo=False))
        return result if isinstance(result, ClipRead) else ClipRead(ReadStatus.FAILED)

    async def read_now(self) -> ClipRead:
        """Đọc chủ động bỏ qua bộ lọc ảnh vọng vừa ghi (dùng cho nút gửi clipboard thủ công)."""
        result = await self._run(lambda reply: self._read_on_qt(reply, ignore_echo=True))
        return result if isinstance(result, ClipRead) else ClipRead(ReadStatus.FAILED)

    async def write(self, kind: ClipKind, data: str | bytes) -> ClipWrite:
        if kind == ClipKind.TEXT and isinstance(data, str):
            result = await self._run(lambda reply: self._write_text_on_qt(data, reply, 0))
        elif kind == ClipKind.PNG and isinstance(data, bytes):
            result = await self._run(lambda reply: self._write_image_on_qt(data, reply))
        else:
            return ClipWrite(WriteStatus.REJECTED)
        return result if isinstance(result, ClipWrite) else ClipWrite(WriteStatus.FAILED)

    # ---- Thread Qt: dọn ---------------------------------------------------------------------------

    def dispose(self) -> None:
        """Thread Qt, sau khi node dùng backend này đã dừng: `stop()` rồi `deleteLater()` khi pool không
        còn việc đang chạy (còn thì hẹn lại sau `DISPOSE_RETRY_MS`; không chờ chặn)."""
        self.stop()
        if self._app is not None:
            with contextlib.suppress(RuntimeError):
                self._app.applicationStateChanged.disconnect(self._on_app_state_changed)
            self._app = None
        try:
            busy = self._pool.activeThreadCount() > 0
        except RuntimeError:  # đã bị xóa
            return
        if busy:
            QTimer.singleShot(DISPOSE_RETRY_MS, self, self.dispose)
        else:
            self.deleteLater()

    # ---- Nội bộ: chuyển việc giữa các thread ------------------------------------------------------

    @property
    def stopped(self) -> bool:
        with self._guard:
            return self._stopped

    async def _run(self, job: Callable[[_Reply], None]) -> _Result:
        """Loop: chạy `job(reply)` trên thread Qt, chờ kết quả (bên gọi đặt hạn và có thể hủy)."""
        if self.stopped:
            return ClipRead(ReadStatus.FAILED)
        loop = asyncio.get_running_loop()
        future: asyncio.Future[_Result] = loop.create_future()
        reply = _Reply(loop, future)
        try:
            self._request.emit(lambda: self._guarded(job, reply))
        except RuntimeError:  # QObject đã bị xóa
            return ClipRead(ReadStatus.FAILED)
        return await future

    def _guarded(self, job: Callable[[_Reply], None], reply: _Reply) -> None:
        """Thread Qt: chạy `job`; bên chờ đã thôi chờ → bỏ; đã `stop` hay lỗi → `FAILED`."""
        if reply.dead:
            return
        if self.stopped:
            reply(ClipRead(ReadStatus.FAILED))
            return
        try:
            job(reply)
        except Exception as e:
            log.warning("clipboard Qt lỗi: %s", type(e).__name__)
            reply(ClipRead(ReadStatus.FAILED))

    def _post(self, fn: Callable[[], None], reply: _Reply) -> None:
        """Từ thread pool: đưa `fn` về thread Qt; QObject đã bị xóa → `FAILED`."""
        try:
            self._request.emit(lambda: self._guarded(lambda _r: fn(), reply))
        except RuntimeError:
            reply(ClipRead(ReadStatus.FAILED))

    def _stale_in_pool(self) -> bool:
        """Còn việc trong pool mà bên chờ đã bỏ (quá hạn) trước khi có kết quả, và chưa thoát."""
        with self._guard:
            return any(r.dead and not r.sent for r in self._in_pool.values())

    def _pool_start(self, fn: Callable[[], None], reply: _Reply) -> None:
        """Thread Qt: chạy `fn` trong pool một luồng; lỗi trong `fn` → `FAILED`.

        Còn việc quá hạn chưa thoát trong pool → `FAILED` ngay, không xếp thêm. Tới lượt mà đã `stop`
        → `FAILED`; bên chờ đã bỏ → thoát ngay (closure, cùng dữ liệu nó giữ, được nhả)."""
        if self._stale_in_pool():
            log.debug("pool clipboard còn việc quá hạn, bỏ việc mới")
            reply(ClipRead(ReadStatus.FAILED))
            return
        token = object()

        def run() -> None:
            try:
                if self.stopped:
                    reply(ClipRead(ReadStatus.FAILED))
                    return
                if reply.dead:
                    return
                fn()
            except Exception as e:
                log.warning("xử lý ảnh clipboard lỗi: %s", type(e).__name__)
                reply(ClipRead(ReadStatus.FAILED))
            finally:
                with self._guard:
                    self._in_pool.pop(token, None)

        with self._guard:
            self._in_pool[token] = reply
        self._pool.start(run)

    @Slot(object)
    def _on_request(self, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as e:
            log.warning("clipboard Qt lỗi: %s", type(e).__name__)

    def _stop_monitoring_on_qt(self) -> None:
        with self._guard:
            self._monitoring_active = False
        if self._macos_timer is not None:
            self._macos_timer.stop()
        self._stop_wayland_watcher()

    def _set_monitoring_on_qt(self, active: bool) -> None:
        if self.stopped or not active:
            self._stop_monitoring_on_qt()
            return
        with self._guard:
            self._monitoring_active = True
        if self.platform_mode is ClipboardPlatformMode.MACOS_POLL:
            if self._macos_count_reader is not None:
                with contextlib.suppress(Exception):
                    self._macos_last_count = self._macos_count_reader()
            if self._macos_timer is not None and not self._macos_timer.isActive():
                self._macos_timer.start()
        elif self.platform_mode is ClipboardPlatformMode.WAYLAND_DATA_CONTROL:
            self._start_wayland_watcher()

    def _on_macos_poll(self) -> None:
        if self.stopped or self._macos_count_reader is None:
            return
        with self._guard:
            if not self._monitoring_active:
                return
        try:
            count = self._macos_count_reader()
        except Exception as e:
            log.debug("đọc changeCount macOS lỗi: %s", type(e).__name__)
            return
        if self._macos_last_count is None:
            self._macos_last_count = count
            return
        if count != self._macos_last_count:
            self._macos_last_count = count
            self._on_data_changed()

    def _start_wayland_watcher(self) -> None:
        with self._guard:
            if self._stopped or not self._monitoring_active:
                return
            if self._wl_proc is not None and self._wl_proc.poll() is None:
                return
        try:
            proc = _spawn_watcher(["wl-paste", "--watch", "echo", "1"])
        except OSError as e:
            log.debug("không chạy được wl-paste --watch: %s", type(e).__name__)
            return

        def watch_stdout() -> None:
            stdout = getattr(proc, "stdout", None)
            if stdout is None:
                return
            try:
                for line in iter(stdout.readline, b""):
                    if not line:
                        break
                    with self._guard:
                        active = not self._stopped and self._monitoring_active
                    if not active:
                        break
                    self._on_data_changed()
            except OSError:
                pass

        thread = threading.Thread(target=watch_stdout, name="teleport-wl-watch", daemon=True)
        with self._guard:
            if self._stopped or not self._monitoring_active:
                with contextlib.suppress(OSError):
                    proc.terminate()
                return
            self._wl_proc = proc
            self._wl_thread = thread
        thread.start()

    def _stop_wayland_watcher(self) -> None:
        with self._guard:
            proc, self._wl_proc = self._wl_proc, None
            self._wl_thread = None
        if proc is not None:
            with contextlib.suppress(OSError):
                proc.terminate()
            stdout = getattr(proc, "stdout", None)
            if stdout is not None:
                with contextlib.suppress(OSError):
                    stdout.close()

    def _on_app_state_changed(self, state: Qt.ApplicationState) -> None:
        if state == Qt.ApplicationState.ApplicationActive:
            self._on_data_changed()

    def _on_data_changed(self) -> None:
        with self._guard:
            callback = None if self._stopped else self._on_change
        if callback is None:
            return
        try:
            callback()
        except Exception as e:
            log.warning("báo clipboard đổi lỗi: %s", type(e).__name__)

    # ---- Nội bộ: đọc ------------------------------------------------------------------------------

    def _read_on_qt(self, reply: _Reply, *, ignore_echo: bool = False) -> None:
        if self.platform_mode is ClipboardPlatformMode.WAYLAND_DATA_CONTROL:
            self._pool_start(lambda: self._wayland_read_job(reply, ignore_echo=ignore_echo), reply)
            return
        mime = self._clipboard.mimeData()
        if mime is None:
            reply(ClipRead(ReadStatus.EMPTY))
            return
        formats = [str(name) for name in mime.formats()]
        if is_sensitive(formats, lambda name: bytes(mime.data(name).data()) or None):
            reply(ClipRead(ReadStatus.SENSITIVE))
            return
        if mime.hasText():
            text = mime.text()
            if text:
                if len(text) > 2 * MAX_TEXT_BYTES:
                    reply(ClipRead(ReadStatus.TOO_LARGE, size=len(text)))
                else:
                    reply(ClipRead(ReadStatus.OK, ClipContent(ClipKind.TEXT, text, ""), len(text)))
                return
        if mime.hasImage() or mime.hasFormat("image/png"):
            image = self._clipboard.image()
            raw_png = bytes(mime.data("image/png").data()) if mime.hasFormat("image/png") else b""
            if not image.isNull():
                width, height = image.width(), image.height()
                if width > MAX_IMAGE_SIDE or height > MAX_IMAGE_SIDE:
                    reply(ClipRead(ReadStatus.TOO_LARGE, size=4 * width * height))
                    return
                with self._guard:
                    echo = self._echo
                if not ignore_echo and echo is not None and image.cacheKey() == echo[0]:
                    # Vọng của lần ghi ảnh gần nhất: không mã hóa PNG (docstring module, “Đọc”).
                    reply(ClipRead(ReadStatus.OK, ClipContent(ClipKind.PNG, b"", echo[1])))
                    return
            if raw_png.startswith(_PNG_SIGNATURE) and len(raw_png) <= MAX_PNG_BYTES:

                def run_raw_or_image() -> None:
                    res = encode_raw_png(raw_png, lambda: reply.dead)
                    if res.status is ReadStatus.FAILED and not reply.dead and not image.isNull():
                        res = encode_image(image, lambda: reply.dead)
                    reply(res)

                self._pool_start(run_raw_or_image, reply)
                return
            if image.isNull():
                status = ReadStatus.TOO_LARGE if len(raw_png) > MAX_PNG_BYTES else ReadStatus.UNSUPPORTED
                reply(ClipRead(status, size=len(raw_png) if status is ReadStatus.TOO_LARGE else 0))
                return
            self._pool_start(lambda: reply(encode_image(image, lambda: reply.dead)), reply)
            return
        reply(ClipRead(ReadStatus.EMPTY if not formats else ReadStatus.UNSUPPORTED))

    # ---- Nội bộ: ghi ------------------------------------------------------------------------------

    def _set_echo(self, echo: tuple[int, str] | None) -> None:
        with self._guard:
            self._echo = None if self._stopped else echo

    def _set_wl_echo(self, echo: tuple[str, str] | None) -> None:
        with self._guard:
            self._wl_echo = None if self._stopped else echo

    def _wayland_read_job(self, reply: _Reply, *, ignore_echo: bool) -> None:
        try:
            listed = _run_cmd(["wl-paste", "--list-types"], timeout=WL_CMD_TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            reply(ClipRead(ReadStatus.FAILED))
            return
        if listed.returncode != 0:
            stderr = listed.stderr.decode("utf-8", "ignore").casefold()
            if "nothing is copied" in stderr or "no selection" in stderr:
                reply(ClipRead(ReadStatus.EMPTY))
            else:
                reply(ClipRead(ReadStatus.FAILED))
            return
        mime_types = [
            line.strip() for line in listed.stdout.decode("utf-8", "ignore").splitlines() if line.strip()
        ]
        if not mime_types:
            reply(ClipRead(ReadStatus.EMPTY))
            return

        def wl_value(fmt: str) -> bytes | None:
            try:
                res = _run_cmd(["wl-paste", "--type", fmt], timeout=WL_CMD_TIMEOUT)
            except (OSError, subprocess.SubprocessError):
                return None
            return res.stdout if res.returncode == 0 else None

        if is_sensitive(mime_types, wl_value):
            reply(ClipRead(ReadStatus.SENSITIVE))
            return

        mime_map = {m.casefold(): m for m in mime_types}
        text_mime = (
            mime_map.get("text/plain;charset=utf-8")
            or mime_map.get("text/plain")
            or mime_map.get("utf8_string")
        )
        if text_mime is not None:
            try:
                txt_proc = _run_cmd(["wl-paste", "--no-newline", "--type", text_mime], timeout=WL_CMD_TIMEOUT)
            except (OSError, subprocess.SubprocessError):
                reply(ClipRead(ReadStatus.FAILED))
                return
            if txt_proc.returncode == 0:
                text = txt_proc.stdout.decode("utf-8", "replace")
                if text:
                    if len(text) > 2 * MAX_TEXT_BYTES:
                        reply(ClipRead(ReadStatus.TOO_LARGE, size=len(text)))
                    else:
                        reply(ClipRead(ReadStatus.OK, ClipContent(ClipKind.TEXT, text, ""), len(text)))
                    return

        png_mime = mime_map.get("image/png")
        if png_mime is not None:
            try:
                png_proc = _run_cmd(["wl-paste", "--type", png_mime], timeout=WL_CMD_TIMEOUT)
            except (OSError, subprocess.SubprocessError):
                reply(ClipRead(ReadStatus.FAILED))
                return
            if png_proc.returncode != 0:
                reply(ClipRead(ReadStatus.FAILED))
                return
            raw_png = png_proc.stdout
            if not raw_png:
                reply(ClipRead(ReadStatus.EMPTY))
                return
            if len(raw_png) > MAX_PNG_BYTES:
                reply(ClipRead(ReadStatus.TOO_LARGE, size=len(raw_png)))
                return
            sha = hashlib.sha256(raw_png).hexdigest()
            with self._guard:
                echo = self._wl_echo
            if not ignore_echo and echo is not None and echo[0] == sha:
                reply(ClipRead(ReadStatus.OK, ClipContent(ClipKind.PNG, b"", echo[1])))
                return
            reply(encode_raw_png(raw_png, lambda: reply.dead))
            return

        reply(ClipRead(ReadStatus.UNSUPPORTED))

    def _write_text_on_qt(self, text: str, reply: _Reply, attempt: int = 0) -> None:
        if self.platform_mode is ClipboardPlatformMode.WAYLAND_DATA_CONTROL:
            self._set_wl_echo(None)

            def job() -> None:
                try:
                    proc = _run_cmd(
                        ["wl-copy", "--type", "text/plain;charset=utf-8"],
                        input_bytes=text.encode("utf-8"),
                        timeout=WL_CMD_TIMEOUT,
                    )
                except (OSError, subprocess.SubprocessError):
                    reply(ClipWrite(WriteStatus.FAILED))
                    return
                if proc.returncode == 0:
                    reply(ClipWrite(WriteStatus.OK, (text_fingerprint(text),)))
                else:
                    reply(ClipWrite(WriteStatus.FAILED))

            self._pool_start(job, reply)
            return
        self._set_echo(None)
        self._clipboard.setText(text)
        back = self._clipboard.text()
        if back:
            reply(ClipWrite(WriteStatus.OK, (text_fingerprint(back),)))
            return
        if attempt >= WRITE_RETRIES:
            reply(ClipWrite(WriteStatus.FAILED))
            return
        retry = functools.partial(self._write_text_on_qt, text, attempt=attempt + 1)
        QTimer.singleShot(WRITE_RETRY_MS, self, lambda: self._guarded(retry, reply))

    def _write_image_on_qt(self, png: bytes, reply: _Reply) -> None:
        self._pool_start(lambda: self._decode_job(png, reply), reply)

    def _decode_job(self, png: bytes, reply: _Reply) -> None:
        """Pool: giải mã PNG nhận được rồi về thread Qt để ghi (hoặc ghi thẳng qua wl-copy)."""
        decoded = decode_png(png, lambda: reply.dead)
        if reply.dead:
            return
        if decoded is None:
            reply(ClipWrite(WriteStatus.REJECTED))
            return
        image, fingerprint = decoded
        if self.platform_mode is ClipboardPlatformMode.WAYLAND_DATA_CONTROL:
            self._set_wl_echo((hashlib.sha256(png).hexdigest(), fingerprint))
            try:
                proc = _run_cmd(["wl-copy", "--type", "image/png"], input_bytes=png, timeout=WL_CMD_TIMEOUT)
            except (OSError, subprocess.SubprocessError):
                reply(ClipWrite(WriteStatus.FAILED))
                return
            if proc.returncode == 0:
                reply(ClipWrite(WriteStatus.OK, (fingerprint,), (image.width(), image.height())))
            else:
                reply(ClipWrite(WriteStatus.FAILED))
            return
        self._post(lambda: self._set_image_on_qt(image, fingerprint, reply), reply)

    def _set_image_on_qt(self, image: QImage, fingerprint: str, reply: _Reply) -> None:
        """Thread Qt (qua `_guarded`: bên chờ đã bỏ thì không ghi): `setImage`, đọc lại."""
        self._set_echo(None)
        self._clipboard.setImage(image)
        back = self._clipboard.image()
        if back.isNull():
            reply(ClipWrite(WriteStatus.FAILED))
            return
        size = (image.width(), image.height())
        key = back.cacheKey()
        if key == image.cacheKey():  # clipboard giữ đúng ảnh vừa đặt: fingerprint đọc lại = fingerprint
            self._set_echo((key, fingerprint))
            reply(ClipWrite(WriteStatus.OK, (fingerprint,), size))
            return
        # Đặt vọng ngay: việc trong pool có thể không chạy (quá hạn) mà ảnh đã nằm trên clipboard.
        self._set_echo((key, fingerprint))

        def job() -> None:
            result = _written(fingerprint, back, size, lambda: reply.dead)
            if result.status is WriteStatus.OK:
                self._set_echo((key, result.fingerprints[-1]))
            reply(result)

        self._pool_start(job, reply)


def _written(
    fingerprint: str, back: QImage, size: tuple[int, int], cancelled: _Cancelled = _never
) -> ClipWrite:
    """Pool: kết quả ghi ảnh với fingerprint của ảnh đọc lại (cạnh lạ thì chỉ fingerprint đã ghi).

    `back` đổi tại chỗ sang RGBA8888 (bên gọi nhường ảnh); `cancelled()` True → `FAILED`."""
    if cancelled():
        return ClipWrite(WriteStatus.FAILED)
    fingerprints = [fingerprint]
    rgba = _rgba(back)
    if cancelled():
        return ClipWrite(WriteStatus.FAILED)
    if not rgba.isNull() and 1 <= rgba.width() <= MAX_IMAGE_SIDE and 1 <= rgba.height() <= MAX_IMAGE_SIDE:
        again = _fingerprint(rgba)
        if again != fingerprint:
            fingerprints.append(again)
    return ClipWrite(WriteStatus.OK, tuple(fingerprints), size)
