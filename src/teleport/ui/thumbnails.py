"""Nạp ảnh thu nhỏ cho bong bóng ảnh trên thread nền, giới hạn bộ nhớ đệm (v1.7.0 Đợt 1).

Chỉ giải mã định dạng ảnh an toàn (`THUMB_EXTENSIONS`), bỏ qua file quá lớn (`THUMB_MAX_FILE_BYTES`),
đọc theo kích thước thu gọn ngay trong `QImageReader` (trên `QThreadPool` tối đa 2 luồng) thành
`QImage`, rồi mới chuyển thành `QPixmap` trên luồng Qt chính và giữ tối đa `THUMB_CACHE_LIMIT`
mục gần nhất theo LRU.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import sys
import time
import weakref
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import (
    QObject,
    QRectF,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtGui import (
    QGuiApplication,
    QImage,
    QImageReader,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from shiboken6 import isValid

from teleport.core.doc_preview import VIDEO_EXTENSIONS as VIDEO_THUMB_EXTENSIONS
from teleport.ui import theme

THUMB_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico"})
THUMB_MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MiB: tránh tốn RAM với ảnh RAW/PNG khổng lồ
THUMB_CACHE_LIMIT = 160
_FAILED_CACHE_LIMIT = 128
_FAILED_CACHE_TTL_S = 5.0
THUMB_DEFAULT_SIZE = 72
_ZOOM_MIN = 0.25
_ZOOM_MAX = 5.0
_ZOOM_STEP = 1.25

_enabled: bool = True  # seam cho test hoặc tắt nạp ảnh thu nhỏ


def is_thumbnailable(path: Path | str | None) -> bool:
    """True nếu đường dẫn mang đuôi ảnh có thể tạo ảnh thu nhỏ."""
    if not path:
        return False
    suffix = Path(os.fspath(path)).suffix.lower()
    return suffix in THUMB_EXTENSIONS


def is_video_thumbnailable(path: Path | str | None) -> bool:
    """True nếu đường dẫn mang đuôi video có thể trích khung hình đại diện."""
    if not path:
        return False
    suffix = Path(os.fspath(path)).suffix.lower()
    return suffix in VIDEO_THUMB_EXTENSIONS


def is_visual_media(path: Path | str | None) -> bool:
    """True nếu là ảnh hoặc video hiển thị được dạng khung hình thu nhỏ."""
    return is_thumbnailable(path) or is_video_thumbnailable(path)


def copy_image_to_clipboard(path: Path | None) -> bool:
    """Đọc tệp ảnh (tôn trọng hướng xoay EXIF) và sao chép vào clipboard hệ thống."""
    if path is None or not is_thumbnailable(path):
        return False
    try:
        if not path.is_file():
            return False
    except OSError:
        return False
    reader = QImageReader(os.fspath(path))
    reader.setAutoTransform(True)
    img = reader.read()
    if img.isNull():
        return False
    clipboard = QGuiApplication.clipboard()
    if clipboard is None:
        return False
    clipboard.setImage(img)
    return True


def paint_video_play_badge(painter: QPainter, rect: QRectF, *, compact: bool = False) -> None:
    """Vẽ nút phát hình tròn bán trong suốt và tam giác nét gọn ở giữa khung hình video."""
    side = min(rect.width(), rect.height())
    diameter = max(24.0, min(44.0 if not compact else 32.0, side * (0.34 if not compact else 0.36)))
    cx = rect.center().x()
    cy = rect.center().y()
    badge_rect = QRectF(cx - diameter / 2.0, cy - diameter / 2.0, diameter, diameter)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(theme.VIDEO_BADGE_BORDER, 1.4))
    painter.setBrush(theme.VIDEO_BADGE_BG)
    painter.drawEllipse(badge_rect)
    tri_r = diameter * 0.22
    from PySide6.QtCore import QPointF

    tri = QPainterPath()
    tri.moveTo(QPointF(cx - tri_r * 0.62, cy - tri_r * 0.92))
    tri.lineTo(QPointF(cx + tri_r * 1.05, cy))
    tri.lineTo(QPointF(cx - tri_r * 0.62, cy + tri_r * 0.92))
    tri.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(theme.VIDEO_BADGE_FG)
    painter.drawPath(tri)
    painter.restore()


def _make_video_fallback_poster(pixel_size: int) -> QImage:
    """Ảnh nền đại diện tối giản khi hệ điều hành không trích được khung hình video."""
    w = max(96, min(640, int(pixel_size)))
    h = max(64, round(w * 0.62))
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(theme.VIDEO_SURFACE_BG)
    painter = QPainter(img)
    try:
        from PySide6.QtGui import QLinearGradient

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        grad = QLinearGradient(0.0, 0.0, float(w), float(h))
        grad.setColorAt(0.0, theme.VIDEO_POSTER_TOP)
        grad.setColorAt(1.0, theme.VIDEO_POSTER_BOTTOM)
        painter.fillRect(0, 0, w, h, grad)
    finally:
        painter.end()
    return img


def _decode_video_thumbnail_win32(path: Path, pixel_size: int) -> QImage | None:
    """Trích khung hình video bằng `IShellItemImageFactory` gốc của Windows (không cần ffmpeg)."""
    if sys.platform != "win32":
        return None

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", ctypes.c_uint32),
            ("Data2", ctypes.c_uint16),
            ("Data3", ctypes.c_uint16),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _SIZE(ctypes.Structure):
        _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

    class _BITMAP(ctypes.Structure):
        _fields_ = [
            ("bmType", ctypes.c_long),
            ("bmWidth", ctypes.c_long),
            ("bmHeight", ctypes.c_long),
            ("bmWidthBytes", ctypes.c_long),
            ("bmPlanes", ctypes.c_uint16),
            ("bmBitsPixel", ctypes.c_uint16),
            ("bmBits", ctypes.c_void_p),
        ]

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", ctypes.c_uint32),
            ("biWidth", ctypes.c_long),
            ("biHeight", ctypes.c_long),
            ("biPlanes", ctypes.c_uint16),
            ("biBitCount", ctypes.c_uint16),
            ("biCompression", ctypes.c_uint32),
            ("biSizeImage", ctypes.c_uint32),
            ("biXPelsPerMeter", ctypes.c_long),
            ("biYPelsPerMeter", ctypes.c_long),
            ("biClrUsed", ctypes.c_uint32),
            ("biClrImportant", ctypes.c_uint32),
        ]

    iid_factory = _GUID(
        0xBCC18B79,
        0xBA16,
        0x442F,
        (ctypes.c_ubyte * 8)(0x80, 0xC4, 0x8A, 0x59, 0xC3, 0x0C, 0x46, 0x3B),
    )
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)

    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None

    shell32.SHCreateItemFromParsingName.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_void_p,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    shell32.SHCreateItemFromParsingName.restype = ctypes.c_long

    gdi32.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    gdi32.GetObjectW.restype = ctypes.c_int
    gdi32.GetDIBits.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.POINTER(_BITMAPINFOHEADER),
        ctypes.c_uint,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteObject.restype = ctypes.c_int
    user32.GetDC.argtypes = [ctypes.c_void_p]
    user32.GetDC.restype = ctypes.c_void_p
    user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.ReleaseDC.restype = ctypes.c_int

    hr_co = ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
    co_inited = hr_co in (0, 1)
    if hr_co not in (0, 1, -2147417850):  # S_OK, S_FALSE, RPC_E_CHANGED_MODE
        return None

    item_ptr = ctypes.c_void_p()
    hbitmap = ctypes.c_void_p()
    try:
        hr = shell32.SHCreateItemFromParsingName(
            os.fspath(path),
            None,
            ctypes.byref(iid_factory),
            ctypes.byref(item_ptr),
        )
        if hr < 0 or not item_ptr.value:
            return None
        vtbl = ctypes.cast(item_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        # IUnknown: 0=QueryInterface, 1=AddRef, 2=Release; IShellItemImageFactory: 3=GetImage
        get_image_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            _SIZE,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
        )(vtbl[3])
        side = max(64, min(1024, int(pixel_size)))
        # SIIGBF_THUMBNAILONLY (0x08) | SIIGBF_BIGGERSIZEOK (0x01)
        hr_img = get_image_fn(item_ptr, _SIZE(side, side), 0x09, ctypes.byref(hbitmap))
        if hr_img < 0 or not hbitmap.value:
            return None
        bmp = _BITMAP()
        if not gdi32.GetObjectW(hbitmap, ctypes.sizeof(bmp), ctypes.byref(bmp)):
            return None
        bw, bh = int(bmp.bmWidth), abs(int(bmp.bmHeight))
        if bw <= 0 or bh <= 0 or bw > 4096 or bh > 4096:
            return None
        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = bw
        bmi.biHeight = -bh  # top-down DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0  # BI_RGB
        buf = (ctypes.c_ubyte * (bw * bh * 4))()
        hdc = user32.GetDC(None)
        try:
            lines = gdi32.GetDIBits(hdc, hbitmap, 0, bh, buf, ctypes.byref(bmi), 0)
        finally:
            if hdc:
                user32.ReleaseDC(None, hdc)
        if lines <= 0:
            return None
        raw_bytes = bytes(buf)
        # Video không có kênh alpha; bộ trích Windows thường trả alpha=0x00 nên phải dùng RGB32.
        qimg = QImage(raw_bytes, bw, bh, bw * 4, QImage.Format.Format_RGB32).copy()
        if qimg.isNull():
            return None
        if qimg.width() > side or qimg.height() > side:
            qimg = qimg.scaled(
                side,
                side,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return qimg
    except Exception:
        return None
    finally:
        if hbitmap.value:
            with contextlib.suppress(Exception):
                gdi32.DeleteObject(hbitmap)
        if item_ptr.value:
            with contextlib.suppress(Exception):
                vtbl_r = ctypes.cast(item_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                release_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl_r[2])
                release_fn(item_ptr)
        if co_inited:
            with contextlib.suppress(Exception):
                ole32.CoUninitialize()


def _decode_video_thumbnail(path: Path, pixel_size: int) -> QImage | None:
    """Trích ảnh đại diện video; nếu OS không có codec thì trả poster tối giản sạch sẽ."""
    try:
        stat = path.stat()
    except OSError:
        return None
    if stat.st_size <= 0:
        return None
    img = _decode_video_thumbnail_win32(path, pixel_size)
    if img is not None and not img.isNull():
        return img
    return _make_video_fallback_poster(pixel_size)


def _decode_scaled(path: Path, pixel_size: int) -> QImage | None:
    """Giải mã ảnh thu gọn ngay ở mức `QImageReader` hoặc trích khung hình video trên thread nền."""
    if is_video_thumbnailable(path):
        return _decode_video_thumbnail(path, pixel_size)
    try:
        stat = path.stat()
    except OSError:
        return None
    if stat.st_size <= 0 or stat.st_size > THUMB_MAX_FILE_BYTES:
        return None
    reader = QImageReader(os.fspath(path))
    reader.setAutoTransform(True)
    raw = reader.size()
    target = QSize(pixel_size, pixel_size)
    if raw.isValid() and (raw.width() > pixel_size or raw.height() > pixel_size):
        scaled = raw.scaled(target, Qt.AspectRatioMode.KeepAspectRatio)
        reader.setScaledSize(scaled)
    image = reader.read()
    if image.isNull():
        return None
    if image.width() > pixel_size or image.height() > pixel_size:
        image = image.scaled(
            pixel_size,
            pixel_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    return image


def _file_stat_sig(path: Path) -> tuple[int, int] | None:
    """Chữ ký (mtime_ns, st_size) để phát hiện tệp bị ghi đè; bỏ qua đường dẫn mạng UNC."""
    raw = os.fspath(path)
    if raw.startswith(("\\\\", "//")):
        return None
    try:
        st = os.stat(raw)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


class _ThumbTask(QRunnable):
    def __init__(
        self,
        bridge: _ThumbBridge,
        generation: int,
        path: Path,
        size: int,
        dpr: float,
    ) -> None:
        super().__init__()
        self._bridge_ref = weakref.ref(bridge)
        self._generation = generation
        self._path = path
        self._size = size
        self._dpr = dpr

    def run(self) -> None:
        bridge = self._bridge_ref()
        if bridge is None or not isValid(bridge) or bridge.closing:
            return
        pixel_size = max(16, round(self._size * max(1.0, self._dpr)))
        try:
            image = _decode_scaled(self._path, pixel_size)
        except Exception:
            image = None
        bridge = self._bridge_ref()
        if bridge is None or not isValid(bridge) or bridge.closing:
            return
        with contextlib.suppress(RuntimeError):
            bridge.decoded.emit(self._generation, os.fspath(self._path), self._size, self._dpr, image)


class _ThumbBridge(QObject):
    decoded = Signal(int, str, int, float, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.closing = False


def _mark_bridge_closing(bridge_ref: weakref.ref[_ThumbBridge]) -> None:
    bridge = bridge_ref()
    if bridge is not None and isValid(bridge):
        bridge.closing = True


class ThumbnailLoader(QObject):
    """Bộ nạp ảnh thu nhỏ bất đồng bộ dùng chung cho luồng chat."""

    def __init__(self, parent: QObject | None = None, *, limit: int = THUMB_CACHE_LIMIT) -> None:
        super().__init__(parent)
        self._limit = max(1, int(limit))
        self._generation = 0
        self._cache: OrderedDict[tuple[str, int, float], QPixmap] = OrderedDict()
        self._cache_sigs: dict[tuple[str, int, float], tuple[int, int]] = {}
        self._failed: OrderedDict[tuple[str, int, float], float] = OrderedDict()
        self._pending: dict[tuple[str, int, float], list[Callable[[QPixmap | None], None]]] = {}
        self._bridge = _ThumbBridge(self)
        self._bridge.decoded.connect(self._on_decoded)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        bridge_ref = weakref.ref(self._bridge)
        self.destroyed.connect(lambda _obj=None, r=bridge_ref: _mark_bridge_closing(r))

    def cached(self, path: Path, size: int = THUMB_DEFAULT_SIZE, *, dpr: float = 1.0) -> QPixmap | None:
        """Lấy từ đệm nếu đã có (và đưa lên đầu LRU); không kích hoạt nạp nền."""
        key = (os.fspath(path), size, round(max(1.0, dpr), 2))
        pix = self._cache.get(key)
        if pix is not None:
            sig = _file_stat_sig(path)
            cached_sig = self._cache_sigs.get(key)
            if sig is not None and cached_sig is not None and sig != cached_sig:
                self._cache.pop(key, None)
                self._cache_sigs.pop(key, None)
                return None
            self._cache.move_to_end(key)
        return pix

    def cached_any(self, path: Path) -> QPixmap | None:
        """Lấy ảnh thu nhỏ lớn nhất đã có sẵn trong đệm cho `path` (mọi kích thước), không nạp đĩa."""
        target = os.path.normcase(os.fspath(path))
        best_size = -1
        best_pix: QPixmap | None = None
        for key, pix in self._cache.items():
            if os.path.normcase(key[0]) == target and key[1] > best_size and not pix.isNull():
                best_size = key[1]
                best_pix = pix
        return best_pix

    def invalidate(self, path: Path) -> None:
        """Xóa mọi mục đệm (cả thành công lẫn thất bại) ứng với `path`."""
        target = os.path.normcase(os.fspath(path))
        for store in (self._cache, self._failed):
            stale = [k for k in store if os.path.normcase(k[0]) == target]
            for k in stale:
                store.pop(k, None)
                self._cache_sigs.pop(k, None)

    def request(
        self,
        path: Path,
        callback: Callable[[QPixmap | None], None],
        *,
        size: int = THUMB_DEFAULT_SIZE,
        dpr: float = 1.0,
    ) -> None:
        """Yêu cầu ảnh thu nhỏ (ảnh hoặc video); trả ngay nếu có sẵn trong đệm, ngược lại nạp nền."""
        if self._bridge.closing or not _enabled or not path.is_absolute() or not is_visual_media(path):
            return
        norm_dpr = round(max(1.0, dpr), 2)
        key = (os.fspath(path), size, norm_dpr)
        hit = self._cache.get(key)
        if hit is not None:
            sig = _file_stat_sig(path)
            cached_sig = self._cache_sigs.get(key)
            if sig is None or cached_sig is None or sig == cached_sig:
                self._cache.move_to_end(key)
                callback(hit)
                return
            self._cache.pop(key, None)
            self._cache_sigs.pop(key, None)
        failed_at = self._failed.get(key)
        if failed_at is not None:
            if (time.monotonic() - failed_at) < _FAILED_CACHE_TTL_S:
                callback(None)
                return
            self._failed.pop(key, None)
        waiters = self._pending.get(key)
        if waiters is not None:
            waiters.append(callback)
            return
        self._pending[key] = [callback]
        self._pool.start(_ThumbTask(self._bridge, self._generation, path, size, norm_dpr))

    def _on_decoded(self, generation: int, path_str: str, size: int, dpr: float, image: object) -> None:
        if generation != self._generation:
            return
        key = (path_str, size, dpr)
        waiters = self._pending.pop(key, None)
        if self._bridge.closing or waiters is None:
            return
        pixmap: QPixmap | None = None
        if isinstance(image, QImage) and not image.isNull():
            self._failed.pop(key, None)
            pixmap = QPixmap.fromImage(image)
            pixmap.setDevicePixelRatio(dpr)
            self._cache[key] = pixmap
            sig = _file_stat_sig(Path(path_str))
            if sig is not None:
                self._cache_sigs[key] = sig
            self._cache.move_to_end(key)
            while len(self._cache) > self._limit:
                evicted_key, _ = self._cache.popitem(last=False)
                self._cache_sigs.pop(evicted_key, None)
        else:
            self._failed[key] = time.monotonic()
            self._failed.move_to_end(key)
            while len(self._failed) > _FAILED_CACHE_LIMIT:
                self._failed.popitem(last=False)
        for cb in waiters:
            cb(pixmap)

    def clear_cache(self) -> None:
        """Xóa toàn bộ ảnh thu nhỏ đang giữ trong bộ nhớ."""
        self._generation += 1
        self._cache.clear()
        self._cache_sigs.clear()
        self._failed.clear()
        self._pending.clear()

    def shutdown(self) -> None:
        """Hủy mọi yêu cầu chờ và đợi thread pool kết thúc gọn khi đóng ứng dụng."""
        self._bridge.closing = True
        self._generation += 1
        self._pool.clear()
        self._pool.waitForDone(500)
        self._pending.clear()
        self._cache.clear()
        self._cache_sigs.clear()
        self._failed.clear()


from teleport.ui.quick_preview import (  # noqa: E402, F401
    QuickPreviewDialog,
    _AlbumGridTile,
    _draw_line_icon,
    _file_card_ext_badge,
    _normalize_gallery,
    _PreviewLoadBridge,
    _PreviewLoadTask,
    paint_file_card_tile,
)
