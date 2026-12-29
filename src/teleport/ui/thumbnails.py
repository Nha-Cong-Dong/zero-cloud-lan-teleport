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
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import (
    QByteArray,
    QCoreApplication,
    QEvent,
    QObject,
    QPoint,
    QRectF,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QContextMenuEvent,
    QEnterEvent,
    QFontMetrics,
    QIcon,
    QImage,
    QImageReader,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QShowEvent,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.core.doc_preview import VIDEO_EXTENSIONS as VIDEO_THUMB_EXTENSIONS
from teleport.core.doc_preview import FileKind, classify_file_kind
from teleport.ui import backdrop, icons, texts, theme
from teleport.ui.buttons import AnimatedButton
from teleport.ui.widgets import IconButton, safe_tooltip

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


def _draw_line_icon(kind: str, color: QColor, size: int = 18) -> QIcon:
    """Vẽ icon nét đơn monochrome (1.8px) cho nút thu phóng và toàn màn hình."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    if kind == "minus":
        p.drawLine(4, 9, 14, 9)
    elif kind == "plus":
        p.drawLine(4, 9, 14, 9)
        p.drawLine(9, 4, 9, 14)
    elif kind == "fullscreen":
        p.drawLine(3, 7, 3, 3)
        p.drawLine(3, 3, 7, 3)
        p.drawLine(11, 3, 15, 3)
        p.drawLine(15, 3, 15, 7)
        p.drawLine(3, 11, 3, 15)
        p.drawLine(3, 15, 7, 15)
        p.drawLine(11, 15, 15, 15)
        p.drawLine(15, 15, 15, 11)
    elif kind == "exit_fullscreen":
        p.drawLine(3, 7, 7, 7)
        p.drawLine(7, 7, 7, 3)
        p.drawLine(15, 7, 11, 7)
        p.drawLine(11, 7, 11, 3)
        p.drawLine(3, 11, 7, 11)
        p.drawLine(7, 11, 7, 15)
        p.drawLine(15, 11, 11, 11)
        p.drawLine(11, 11, 11, 15)
    p.end()
    return QIcon(pm)


def _normalize_gallery(path: Path, paths: Sequence[Path] | None) -> tuple[list[Path], int]:
    """Chuẩn hóa danh sách ảnh không trùng lặp và trả về `(danh_sách, vị_trí_của_path)`."""
    result: list[Path] = []
    seen: set[str] = set()
    for p in paths or ():
        key = os.path.normcase(os.fspath(p))
        if key not in seen:
            seen.add(key)
            result.append(p)
    target_key = os.path.normcase(os.fspath(path))
    if target_key not in seen:
        result.append(path)
    idx = next((i for i, item in enumerate(result) if os.path.normcase(os.fspath(item)) == target_key), 0)
    return result, idx


def _file_card_ext_badge(file_name: str, kind: FileKind) -> str:
    ext = Path(file_name).suffix.lstrip(".").upper()
    if ext:
        return ext[:5]
    return {
        "folder": "DIR",
        "archive": "ZIP",
        "audio": "AUDIO",
        "video": "VIDEO",
        "image": "IMG",
        "pdf": "PDF",
        "word": "DOC",
        "excel": "XLS",
        "ppt": "PPT",
        "code": "CODE",
        "text": "TXT",
    }.get(kind, "FILE")


def paint_file_card_tile(
    painter: QPainter,
    rect: QRectF,
    file_name: str,
    tokens: theme.Tokens,
    *,
    radius: float = 12.0,
    extra_count: int = 0,
    dpr: float = 1.0,
    subtitle: str = "",
) -> None:
    """Vẽ ô thẻ tệp đồng bộ kích thước/bo góc với ô ảnh trong lưới hỗn hợp không viền."""
    from teleport.ui.file_preview import file_type_pixmap

    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    kind = classify_file_kind(file_name)
    is_dark = tokens.surface.lightness() < 128
    accent_hex = theme.FILE_CARD_ACCENTS.get(kind)
    accent = QColor(accent_hex) if accent_hex is not None else QColor(tokens.accent_strong)

    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    painter.fillPath(clip, tokens.surface_raised)

    tint = QColor(accent)
    tint.setAlpha(34 if is_dark else 20)
    painter.fillPath(clip, tint)

    painter.save()
    painter.setClipPath(clip)

    badge_text = _file_card_ext_badge(file_name, kind)
    badge_font = theme.font_for(theme.TextStyle.CAPTION, painter.font())
    badge_font.setBold(True)
    badge_font.setPointSizeF(max(7.5, min(8.5, badge_font.pointSizeF() - 0.5)))
    painter.setFont(badge_font)
    bfm = QFontMetrics(badge_font)
    bw = bfm.horizontalAdvance(badge_text) + 10.0
    bh = max(16.0, float(bfm.height()) + 3.0)
    if rect.width() >= 76.0 and rect.height() >= 76.0:
        badge_rect = QRectF(rect.right() - bw - 7.0, rect.top() + 7.0, bw, bh)
        badge_path = QPainterPath()
        badge_path.addRoundedRect(badge_rect, 5.0, 5.0)
        pill_bg = QColor(accent)
        pill_bg.setAlpha(68 if is_dark else 36)
        painter.fillPath(badge_path, pill_bg)
        pill_fg = accent.lighter(145) if is_dark else accent.darker(125)
        painter.setPen(pill_fg)
        painter.drawText(badge_rect, int(Qt.AlignmentFlag.AlignCenter), badge_text)

    show_sub = bool(subtitle) and rect.height() >= 116.0
    ico_sz = 28 if rect.height() >= 96.0 else 22
    ico_pix = file_type_pixmap(file_name, size=ico_sz, tokens=tokens, dpr=dpr)
    ico_cx = rect.x() + (rect.width() - ico_sz) / 2.0
    ico_ratio = 0.27 if show_sub else 0.34
    ico_top = rect.y() + max(14.0, (rect.height() - ico_sz) * ico_ratio)
    painter.drawPixmap(round(ico_cx), round(ico_top), ico_pix)

    name_font = theme.font_for(theme.TextStyle.CAPTION, painter.font())
    if rect.width() < 115.0:
        name_font.setPointSizeF(max(8.0, name_font.pointSizeF() - 0.5))
    painter.setFont(name_font)
    nfm = QFontMetrics(name_font)
    label_y = ico_top + ico_sz + 5.0
    avail_w = max(16.0, rect.width() - 14.0)
    name_h = float(nfm.height()) + 2.0
    avail_h = name_h if show_sub else max(14.0, rect.bottom() - label_y - 6.0)
    label_rect = QRectF(rect.x() + 7.0, label_y, avail_w, avail_h)
    elided = nfm.elidedText(file_name, Qt.TextElideMode.ElideMiddle, int(avail_w))
    painter.setPen(tokens.text)
    painter.drawText(label_rect, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), elided)

    if show_sub:
        sub_font = theme.font_for(theme.TextStyle.CAPTION, painter.font())
        sub_font.setPointSizeF(max(8.0, sub_font.pointSizeF() - 0.5))
        painter.setFont(sub_font)
        sfm = QFontMetrics(sub_font)
        sub_y = label_y + name_h + 1.0
        sub_h = max(12.0, rect.bottom() - sub_y - 5.0)
        sub_rect = QRectF(rect.x() + 7.0, sub_y, avail_w, sub_h)
        sub_elided = sfm.elidedText(subtitle, Qt.TextElideMode.ElideRight, int(avail_w))
        painter.setPen(tokens.text_muted)
        painter.drawText(sub_rect, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), sub_elided)
    painter.restore()

    if extra_count > 0:
        painter.save()
        painter.setClipPath(clip)
        overlay = theme.tokens(dark=True)
        scrim = QColor(overlay.surface)
        scrim.setAlpha(172)
        painter.fillRect(rect, scrim)
        painter.setPen(overlay.text)
        font = painter.font()
        font.setBold(True)
        font.setPointSizeF(max(11.0, font.pointSizeF() + 2.0))
        painter.setFont(font)
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), f"+{extra_count}")
        painter.restore()

    hairline = QColor(accent)
    hairline.setAlpha(66 if is_dark else 52)
    painter.setPen(QPen(hairline, 1.0))
    painter.drawPath(clip)


class _AlbumGridTile(QWidget):
    """Ô ảnh hoặc thẻ tệp bo góc cho tab lưới trong `QuickPreviewDialog`."""

    clicked = Signal()
    delete_requested = Signal()

    def __init__(
        self,
        path: Path,
        pixmap: QPixmap,
        parent: QWidget | None = None,
        *,
        deletable: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("quickPreviewGridTile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip(safe_tooltip(path.name))
        self.setAccessibleName(path.name)
        self._path = path
        self._pixmap = pixmap if not pixmap.isNull() else None
        self._is_video = is_video_thumbnailable(path)
        self._is_file_card = not is_visual_media(path)
        self._hovered = False
        self._deletable = deletable

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        pix = pixmap if (pixmap is not None and not pixmap.isNull()) else None
        if pix is not self._pixmap:
            self._pixmap = pix
            self.update()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if not self._deletable:
            super().contextMenuEvent(event)
            return
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        menu = QMenu(self)
        menu.setObjectName("quickPreviewGridContextMenu")
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        theme.style_menu(menu)
        open_label = t("Chat", "Mở file") if self._is_file_card else t("Chat", "Xem ảnh")
        menu.addAction(open_label, self.clicked.emit)
        menu.addSeparator()
        del_label = t("Chat", "Xóa file") if self._is_file_card else t("Chat", "Xóa ảnh")
        del_act = QAction(
            icons.icon("delete", 20, tok.danger, tok.text_muted),
            del_label,
            menu,
        )
        del_act.triggered.connect(self.delete_requested)
        menu.addAction(del_act)
        menu.popup(event.globalPos())
        event.accept()

    def enterEvent(self, event: QEnterEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            t = theme.tokens_for(self)
            rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
            clip = QPainterPath()
            clip.addRoundedRect(rect, 12.0, 12.0)
            if self._is_file_card:
                dpr = max(1.0, float(self.devicePixelRatioF()))
                paint_file_card_tile(painter, rect, self._path.name, t, radius=12.0, dpr=dpr)
                if self._hovered:
                    painter.setPen(QPen(t.accent_strong, 2.0))
                    painter.drawPath(clip)
                return
            painter.fillPath(clip, t.surface)
            if self._pixmap is not None:
                painter.save()
                painter.setClipPath(clip)
                pw = float(self._pixmap.width())
                ph = float(self._pixmap.height())
                if pw > 0.0 and ph > 0.0:
                    scale = max(rect.width() / pw, rect.height() / ph)
                    dw, dh = pw * scale, ph * scale
                    dx = rect.x() + (rect.width() - dw) / 2.0
                    dy = rect.y() + (rect.height() - dh) / 2.0
                    painter.drawPixmap(QRectF(dx, dy, dw, dh), self._pixmap, QRectF(self._pixmap.rect()))
                painter.restore()
            else:
                ico = icons.pixmap("video" if self._is_video else "image", 20, t.text_muted)
                ix = rect.x() + (rect.width() - 20) / 2.0
                iy = rect.y() + (rect.height() - 20) / 2.0
                painter.drawPixmap(int(ix), int(iy), ico)
            if self._is_video:
                paint_video_play_badge(painter, rect, compact=True)
            if self._hovered:
                painter.setPen(QPen(t.accent_strong, 2.0))
            else:
                border = QColor(t.border)
                border.setAlpha(110)
                painter.setPen(QPen(border, 1.0))
            painter.drawPath(clip)
        finally:
            painter.end()


class _PreviewLoadBridge(QObject):
    """Cầu nối nhận ảnh xem nhanh đã giải mã trên `QThreadPool` về luồng Qt chính."""

    loaded = Signal(int, QImage)


class _PreviewLoadTask(QRunnable):
    """Tác vụ nền giải mã ảnh lớn hoặc khung hình video cho `QuickPreviewDialog`."""

    def __init__(self, bridge: _PreviewLoadBridge, gen: int, path: Path) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._bridge_ref = weakref.ref(bridge)
        self._gen = gen
        self._path = path

    def run(self) -> None:
        img = QuickPreviewDialog._decode_source_image(self._path)
        bridge = self._bridge_ref()
        if bridge is not None:
            with contextlib.suppress(RuntimeError):
                bridge.loaded.emit(self._gen, img)


class QuickPreviewDialog(QDialog):
    """Cửa sổ xem trước ảnh nhanh theo phong cách Photos (xoay, sao chép, trượt zoom, chuyển ảnh)."""

    def __init__(
        self,
        path: Path,
        parent: QWidget | None = None,
        *,
        paths: Sequence[Path] | None = None,
        on_open: Callable[[Path], None] | None = None,
        on_open_file: Callable[[Path], None] | None = None,
        on_reveal: Callable[[Path], None] | None = None,
        on_delete: Callable[[Path], bool] | None = None,
        thumbs: ThumbnailLoader | None = None,
        start_in_grid: bool = False,
    ) -> None:
        super().__init__(parent)
        self._ready = False
        self.setObjectName("quickPreviewDialog")
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowFlags(
            (self.windowFlags() & ~Qt.WindowType.WindowMinimizeButtonHint)
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._paths, self._index = _normalize_gallery(path, paths)
        self._path = self._paths[self._index]
        self._on_open = on_open
        self._on_open_file = on_open_file
        self._on_reveal = on_reveal
        self._on_delete = on_delete
        self._own_thumbs = thumbs is None
        self._thumbs = thumbs if thumbs is not None else ThumbnailLoader(self)
        self._grid_tiles: list[_AlbumGridTile] = []
        self._load_gen: int = 0
        self._preview_pool = QThreadPool.globalInstance()
        self._preview_bridge = _PreviewLoadBridge(self)
        self._preview_bridge.loaded.connect(self._on_async_source_loaded)
        self._source = QPixmap()
        self._request_source(self._path)
        self._rotation: int = 0
        self._zoom: float = 1.0
        self._pan_origin: QPoint | None = None
        self._pan_scroll_origin: tuple[int, int] = (0, 0)
        self._pre_fullscreen_normal_rc: tuple[int, int, int, int] | None = None
        self._suppress_unmaximize_resize = False
        self._dwm_transitions_suppressed = False
        self._dwm_restore_timer = QTimer(self)
        self._dwm_restore_timer.setSingleShot(True)
        self._dwm_restore_timer.timeout.connect(self._restore_dwm_transitions)

        t = QCoreApplication.translate
        self.setMinimumSize(480, 360)
        self.resize(820, 580)

        # ---- Thanh công cụ trên -----------------------------------------------------------------
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._reset_copy_label)

        self.back_button = IconButton("chevron_left", t("Chat", "Quay lại"), self, show_text=True)
        self.back_button.setObjectName("quickPreviewBackBtn")
        self.back_button.clicked.connect(self.close)

        self.rotate_button = IconButton("arrow_clockwise", t("Chat", "Xoay phải"), self, show_text=False)
        self.rotate_button.setObjectName("quickPreviewRotateBtn")
        self.rotate_button.clicked.connect(self.rotate_clockwise)

        self.copy_button = IconButton("copy", t("Chat", "Sao chép ảnh"), self, show_text=True)
        self.copy_button.setObjectName("quickPreviewCopyBtn")
        self.copy_button.clicked.connect(self.copy_image)

        self.reveal_button = IconButton("folder_open", t("Chat", "Hiện trong thư mục"), self, show_text=False)
        self.reveal_button.setObjectName("quickPreviewRevealBtn")
        self.reveal_button.clicked.connect(self._handle_reveal)

        self.info_button = IconButton("info", t("Chat", "Thông số ảnh"), self, show_text=False)
        self.info_button.setObjectName("quickPreviewInfoBtn")
        self.info_button.setCheckable(True)
        self.info_button.toggled.connect(self._set_info_visible)

        self.grid_button = IconButton("image", self._grid_label(), self, show_text=True)
        self.grid_button.setObjectName("quickPreviewGridBtn")
        self.grid_button.setCheckable(True)
        self.grid_button.toggled.connect(self._set_grid_mode)
        self.grid_button.setVisible(len(self._paths) > 1)

        self.delete_button = IconButton("delete", t("Chat", "Xóa ảnh"), self, show_text=False)
        self.delete_button.setObjectName("quickPreviewDeleteBtn")
        self.delete_button.set_icon_color(theme.tokens_for(self).danger)
        self.delete_button.clicked.connect(self._handle_delete_current)
        self.delete_button.setVisible(self._on_delete is not None)

        # Không bày tên file dài lên thanh xem ảnh để giữ trải nghiệm xem ảnh thoáng gọn;
        # tên file và thông số đầy đủ nằm trong bảng Thông số (nút i hoặc nhấp chuột phải).
        self.name_label = QLabel("", self)
        self.name_label.setObjectName("quickPreviewName")
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_label.setMinimumWidth(0)
        self.name_label.setVisible(False)

        self.open_button = AnimatedButton(t("Chat", "Mở file"), self, primary=True)
        self.open_button.setObjectName("quickPreviewOpenBtn")
        self.open_button.clicked.connect(self._handle_open)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(theme.SPACING[1])
        top_bar.addWidget(self.back_button)
        top_bar.addWidget(self.rotate_button)
        top_bar.addWidget(self.copy_button)
        top_bar.addWidget(self.reveal_button)
        top_bar.addWidget(self.info_button)
        top_bar.addWidget(self.grid_button)
        top_bar.addWidget(self.delete_button)
        top_bar.addStretch(1)
        top_bar.addWidget(self.name_label)
        top_bar.addWidget(self.open_button)

        # ---- Bảng thông số ảnh (ẩn mặc định, bật qua chuột phải hoặc nút i) ----------------------
        self.info_panel = QFrame(self)
        self.info_panel.setObjectName("quickPreviewInfoPanel")
        self.info_panel.setProperty(theme.SURFACE_PROPERTY, "raised")
        info_lay = QVBoxLayout(self.info_panel)
        info_lay.setContentsMargins(theme.SPACING[3], theme.SPACING[2], theme.SPACING[3], theme.SPACING[2])
        info_lay.setSpacing(4)
        self.info_title_label = QLabel(t("Chat", "Thông số ảnh"), self.info_panel)
        self.info_title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.info_title_label.setFont(theme.font_for(theme.TextStyle.SECTION, self.info_title_label.font()))
        self.info_details_label = QLabel("", self.info_panel)
        self.info_details_label.setObjectName("quickPreviewInfoDetails")
        self.info_details_label.setTextFormat(Qt.TextFormat.PlainText)
        self.info_details_label.setWordWrap(True)
        self.info_details_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.info_details_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.info_details_label.setFont(
            theme.font_for(theme.TextStyle.CAPTION, self.info_details_label.font())
        )
        info_lay.addWidget(self.info_title_label)
        info_lay.addWidget(self.info_details_label)
        self.info_panel.setVisible(False)

        # ---- Vùng ảnh trung tâm + nút Trước / Sau ----------------------------------------------
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("quickPreviewScroll")
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setProperty(theme.SURFACE_PROPERTY, "raised")
        self.scroll_area.setMinimumSize(200, 180)

        self.image_label = QLabel(self.scroll_area)
        self.image_label.setObjectName("quickPreviewImage")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setProperty(theme.SURFACE_PROPERTY, "raised")
        self.scroll_area.setWidget(self.image_label)
        self.scroll_area.viewport().installEventFilter(self)
        self.scroll_area.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.scroll_area.customContextMenuRequested.connect(self._open_context_menu)

        self.prev_button = QToolButton(self.scroll_area)
        self.prev_button.setObjectName("quickPreviewPrevBtn")
        self.prev_button.setProperty(theme.ICON_BUTTON_PROPERTY, True)
        self.prev_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prev_button.setFixedSize(42, 42)
        prev_tip = t("Chat", "Ảnh trước")
        self.prev_button.setAccessibleName(prev_tip)
        self.prev_button.setToolTip(safe_tooltip(prev_tip))
        self.prev_button.clicked.connect(self.show_prev)

        self.next_button = QToolButton(self.scroll_area)
        self.next_button.setObjectName("quickPreviewNextBtn")
        self.next_button.setProperty(theme.ICON_BUTTON_PROPERTY, True)
        self.next_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_button.setFixedSize(42, 42)
        next_tip = t("Chat", "Ảnh sau")
        self.next_button.setAccessibleName(next_tip)
        self.next_button.setToolTip(safe_tooltip(next_tip))
        self.next_button.clicked.connect(self.show_next)
        self._was_maximized = False

        # ---- Thanh đáy: Thông tin ảnh + Cụm thu phóng & Toàn màn hình ----------------------------
        self.meta_label = QLabel("", self)
        self.meta_label.setObjectName("quickPreviewMeta")
        self.meta_label.setTextFormat(Qt.TextFormat.PlainText)
        self.meta_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.meta_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.meta_label.font()))
        self.meta_label.setMinimumWidth(0)

        self.zoom_reset_button = QToolButton(self)
        self.zoom_reset_button.setObjectName("quickPreviewZoomResetBtn")
        self.zoom_reset_button.setProperty(theme.ICON_BUTTON_PROPERTY, True)
        self.zoom_reset_button.setProperty(theme.ICON_BUTTON_TEXT_PROPERTY, True)
        self.zoom_reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.zoom_reset_button.setText("100%")
        zoom_reset_tip = t("Chat", "Vừa khung")
        self.zoom_reset_button.setAccessibleName(zoom_reset_tip)
        self.zoom_reset_button.setToolTip(safe_tooltip(zoom_reset_tip))
        self.zoom_reset_button.clicked.connect(self.reset_zoom)

        self.zoom_out_button = QToolButton(self)
        self.zoom_out_button.setObjectName("quickPreviewZoomOutBtn")
        self.zoom_out_button.setProperty(theme.ICON_BUTTON_PROPERTY, True)
        self.zoom_out_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.zoom_out_button.setFixedSize(28, 28)
        zoom_out_tip = t("Chat", "Thu nhỏ")
        self.zoom_out_button.setAccessibleName(zoom_out_tip)
        self.zoom_out_button.setToolTip(safe_tooltip(zoom_out_tip))
        self.zoom_out_button.clicked.connect(self.zoom_out)

        self.zoom_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.zoom_slider.setObjectName("quickPreviewZoomSlider")
        self.zoom_slider.setRange(round(_ZOOM_MIN * 100), round(_ZOOM_MAX * 100))
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.setAccessibleName(zoom_reset_tip)
        self.zoom_slider.valueChanged.connect(self._on_slider_changed)

        self.zoom_in_button = QToolButton(self)
        self.zoom_in_button.setObjectName("quickPreviewZoomInBtn")
        self.zoom_in_button.setProperty(theme.ICON_BUTTON_PROPERTY, True)
        self.zoom_in_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.zoom_in_button.setFixedSize(28, 28)
        zoom_in_tip = t("Chat", "Phóng to")
        self.zoom_in_button.setAccessibleName(zoom_in_tip)
        self.zoom_in_button.setToolTip(safe_tooltip(zoom_in_tip))
        self.zoom_in_button.clicked.connect(self.zoom_in)

        self.fullscreen_button = QToolButton(self)
        self.fullscreen_button.setObjectName("quickPreviewFullscreenBtn")
        self.fullscreen_button.setProperty(theme.ICON_BUTTON_PROPERTY, True)
        self.fullscreen_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fullscreen_button.setFixedSize(28, 28)
        self.fullscreen_button.clicked.connect(self.toggle_fullscreen)

        bottom_bar = QHBoxLayout()
        bottom_bar.setContentsMargins(0, 0, 0, 0)
        bottom_bar.setSpacing(theme.SPACING[1])
        bottom_bar.addWidget(self.meta_label, 1)
        bottom_bar.addWidget(self.zoom_reset_button)
        bottom_bar.addWidget(self.zoom_out_button)
        bottom_bar.addWidget(self.zoom_slider)
        bottom_bar.addWidget(self.zoom_in_button)
        bottom_bar.addWidget(self.fullscreen_button)

        # ---- Tab lưới toàn bộ ảnh trong lô / cuộc trò chuyện ------------------------------------
        self.grid_scroll = QScrollArea(self)
        self.grid_scroll.setObjectName("quickPreviewGridScroll")
        self.grid_scroll.setWidgetResizable(True)
        self.grid_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_scroll.setProperty(theme.SURFACE_PROPERTY, "raised")
        self._grid_container = QWidget(self.grid_scroll)
        self._grid_layout = QGridLayout(self._grid_container)
        self._grid_layout.setContentsMargins(
            theme.SPACING[3], theme.SPACING[3], theme.SPACING[3], theme.SPACING[3]
        )
        self._grid_layout.setSpacing(theme.SPACING[2])
        self.grid_scroll.setWidget(self._grid_container)
        self._grid_built = False
        self._grid_cols = 0

        self.play_video_button = AnimatedButton(t("Chat", "Phát video"), self.scroll_area, primary=True)
        self.play_video_button.setObjectName("quickPreviewPlayVideoBtn")
        self.play_video_button.setProperty(theme.PRIMARY_PROPERTY, True)
        self.play_video_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_video_button.clicked.connect(self._handle_open)
        self.play_video_button.setVisible(False)

        self.view_stack = QStackedWidget(self)
        self.view_stack.setObjectName("quickPreviewStack")
        self.view_stack.addWidget(self.scroll_area)
        self.view_stack.addWidget(self.grid_scroll)

        root = QVBoxLayout(self)
        root.setContentsMargins(theme.SPACING[3], theme.SPACING[2], theme.SPACING[3], theme.SPACING[2])
        root.setSpacing(theme.SPACING[2])
        root.addLayout(top_bar)
        root.addWidget(self.view_stack, 1)
        root.addWidget(self.info_panel)
        root.addLayout(bottom_bar)

        self._ready = True
        for btn in (self.open_button, self.play_video_button):
            btn.setAutoDefault(False)
            btn.setDefault(False)
        self._refresh_tool_icons()
        self._sync_current_image()
        self._position_nav_buttons()
        if start_in_grid and len(self._paths) > 1:
            self._set_grid_mode(True)

    @property
    def current_path(self) -> Path:
        return self._path

    @property
    def rotation_degrees(self) -> int:
        return self._rotation

    @property
    def zoom_factor(self) -> float:
        return self._zoom

    @staticmethod
    def _decode_source_image(path: Path) -> QImage:
        if is_video_thumbnailable(path):
            img = _decode_video_thumbnail(path, 960)
            return img if img is not None and not img.isNull() else QImage()
        try:
            if path.stat().st_size > THUMB_MAX_FILE_BYTES:
                return QImage()
        except OSError:
            return QImage()
        reader = QImageReader(os.fspath(path))
        reader.setAutoTransform(True)
        sz = reader.size()
        max_edge = 2560
        if sz.isValid() and max(sz.width(), sz.height()) > max_edge:
            scaled = sz.scaled(max_edge, max_edge, Qt.AspectRatioMode.KeepAspectRatio)
            if scaled.isValid():
                reader.setScaledSize(scaled)
        img = reader.read()
        return img if not img.isNull() else QImage()

    @staticmethod
    def _load_source(path: Path) -> QPixmap:
        img = QuickPreviewDialog._decode_source_image(path)
        return QPixmap.fromImage(img) if not img.isNull() else QPixmap()

    def _request_source(self, path: Path) -> None:
        self._load_gen += 1
        gen = self._load_gen
        if not is_visual_media(path):
            self._source = QPixmap()
            return
        # Video (COM Win32) và ảnh lớn (> 2 MiB) luôn giải mã ngoài luồng Qt chính.
        use_async = is_video_thumbnailable(path)
        if not use_async:
            try:
                use_async = path.stat().st_size > 2 * 1024 * 1024
            except OSError:
                self._source = QPixmap()
                return
        if not use_async:
            self._source = self._load_source(path)
            return
        cached = self._thumbs.cached(path)
        self._source = cached if cached is not None and not cached.isNull() else QPixmap()
        task = _PreviewLoadTask(self._preview_bridge, gen, path)
        self._preview_pool.start(task)

    def _on_async_source_loaded(self, gen: int, img: QImage) -> None:
        if gen != self._load_gen:
            return
        self._source = QPixmap.fromImage(img) if not img.isNull() else QPixmap()
        if self._ready and self.view_stack.currentIndex() == 0:
            self._sync_current_image()

    def _refresh_tool_icons(self) -> None:
        tok = theme.tokens_for(self)
        dark = theme.is_dark_palette(self.palette())
        dpr = float(self.devicePixelRatioF() or 1.0)
        nav_fg = tok.text
        nav_disabled_fg = QColor(nav_fg)
        nav_disabled_fg.setAlpha(95)
        prev_pm = icons.pixmap("chevron_left", 20, nav_fg, dpr=dpr)
        prev_dis_pm = icons.pixmap("chevron_left", 20, nav_disabled_fg, dpr=dpr)
        next_pm = prev_pm.transformed(QTransform().scale(-1, 1))
        next_dis_pm = prev_dis_pm.transformed(QTransform().scale(-1, 1))
        prev_icon = QIcon(prev_pm)
        prev_icon.addPixmap(prev_dis_pm, QIcon.Mode.Disabled)
        next_icon = QIcon(next_pm)
        next_icon.addPixmap(next_dis_pm, QIcon.Mode.Disabled)
        self.prev_button.setIcon(prev_icon)
        self.next_button.setIcon(next_icon)

        def _alpha_css(color: QColor, alpha: int) -> str:
            c = QColor(color)
            c.setAlpha(alpha)
            return c.name(QColor.NameFormat.HexArgb)

        nav_bg = _alpha_css(tok.surface if dark else tok.surface_raised, 194 if dark else 224)
        nav_hover = _alpha_css(tok.surface_raised if dark else tok.selected, 240 if dark else 245)
        nav_dis = _alpha_css(tok.surface if dark else tok.surface_raised, 92 if dark else 115)
        nav_border = _alpha_css(tok.text, 56) if dark else tok.border_strong.name()
        for btn, bid in (
            (self.prev_button, "quickPreviewPrevBtn"),
            (self.next_button, "quickPreviewNextBtn"),
        ):
            btn.setStyleSheet(
                f"QToolButton#{bid} {{ background: {nav_bg}; border: 1px solid {nav_border};"
                " border-radius: 21px; padding: 0px; }}"
                f" QToolButton#{bid}:hover {{ background: {nav_hover}; }}"
                f" QToolButton#{bid}:disabled {{ background: {nav_dis}; border-color: transparent; }}"
            )
        self.zoom_out_button.setIcon(_draw_line_icon("minus", tok.text))
        self.zoom_in_button.setIcon(_draw_line_icon("plus", tok.text))
        self._sync_fullscreen_button()

    def _sync_fullscreen_button(self) -> None:
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        fs = self.isFullScreen()
        tip = t("Chat", "Thoát toàn màn hình") if fs else t("Chat", "Toàn màn hình")
        self.fullscreen_button.setIcon(_draw_line_icon("exit_fullscreen" if fs else "fullscreen", tok.text))
        self.fullscreen_button.setAccessibleName(tip)
        self.fullscreen_button.setToolTip(safe_tooltip(tip))

    def _has_non_visual(self) -> bool:
        return any(not is_visual_media(p) for p in self._paths)

    def _grid_label(self) -> str:
        t = QCoreApplication.translate
        return t("Chat", "Tất cả file") if self._has_non_visual() else t("Chat", "Tất cả ảnh")

    def _visual_indices(self) -> list[int]:
        return [i for i, p in enumerate(self._paths) if is_visual_media(p)]

    def _sync_current_image(self) -> None:
        t = QCoreApplication.translate
        is_vid = is_video_thumbnailable(self._path)
        base_title = t("Chat", "Xem video") if is_vid else t("Chat", "Xem ảnh")
        vis = self._visual_indices()
        if len(vis) > 1 and self._index in vis:
            pos = vis.index(self._index) + 1
            self.setWindowTitle(f"{base_title} ({pos} / {len(vis)})")
        elif len(self._paths) > 1 and not self._has_non_visual():
            self.setWindowTitle(f"{base_title} ({self._index + 1} / {len(self._paths)})")
        else:
            self.setWindowTitle(base_title)
        self.name_label.setText(texts.file_label(self._path.name))
        has_image = not self._source.isNull()
        self.scroll_area.setWidgetResizable(not has_image)
        if has_image:
            self.image_label.setText("")
            self.image_label.setProperty(theme.TONE_PROPERTY, None)
        else:
            self.image_label.setPixmap(QPixmap())
            self.image_label.setText(
                t("Chat", "Không xem trước được video.") if is_vid else t("Chat", "Không xem trước được ảnh.")
            )
            self.image_label.setProperty(theme.TONE_PROPERTY, "muted")

        for btn in (self.rotate_button, self.copy_button):
            btn.setVisible(has_image and not is_vid)
        for ctrl in (
            self.zoom_reset_button,
            self.zoom_out_button,
            self.zoom_slider,
            self.zoom_in_button,
        ):
            ctrl.setVisible(has_image)
        self.fullscreen_button.setVisible(True)
        self.play_video_button.setVisible(is_vid and self._on_open is not None)
        if is_vid:
            tok = theme.tokens_for(self)
            self.play_video_button.setIcon(icons.icon("play", 20, tok.accent_text, tok.text_muted))
            self.play_video_button.adjustSize()
        self.reveal_button.setVisible(self._on_reveal is not None)
        self.open_button.setVisible(self._on_open is not None)

        has_gallery = len(vis) > 1
        self.prev_button.setVisible(has_gallery)
        self.next_button.setVisible(has_gallery)
        vis_pos = vis.index(self._index) if self._index in vis else -1
        self.prev_button.setEnabled(has_gallery and vis_pos > 0)
        self.next_button.setEnabled(has_gallery and 0 <= vis_pos < len(vis) - 1)

        self._update_meta()
        self.set_zoom(self._zoom) if has_image else None
        self._update_pixmap()
        self._position_nav_buttons()

    def _album_grid_columns(self) -> int:
        tile_w = 176
        spacing = self._grid_layout.horizontalSpacing()
        if spacing < 0:
            spacing = theme.SPACING[2]
        m = self._grid_layout.contentsMargins()
        vp_w = self.grid_scroll.viewport().width()
        if vp_w < tile_w + m.left() + m.right():
            vp_w = max(self.width() - 48, tile_w + m.left() + m.right())
        avail = max(tile_w, vp_w - m.left() - m.right() - 16)
        fit = max(2, (avail + spacing) // (tile_w + spacing))
        return max(2, min(6, len(self._paths), fit))

    def _populate_album_grid(self, *, force: bool = False) -> None:
        cols = self._album_grid_columns()
        if self._grid_built and not force and cols == self._grid_cols:
            return
        rebuild_tiles = not self._grid_built or force or len(self._grid_tiles) != len(self._paths)
        self._grid_built = True
        self._grid_cols = cols
        while self._grid_layout.count():
            item = self._grid_layout.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None and rebuild_tiles:
                w.deleteLater()
        tile_w, tile_h = 176, 196
        if rebuild_tiles:
            self._grid_tiles.clear()
            deletable = self._on_delete is not None
            dpr = float(self.devicePixelRatioF() or 1.0)
            for idx, p in enumerate(self._paths):
                is_vis = is_visual_media(p)
                req = p if p.is_absolute() else p.resolve()
                cached = self._thumbs.cached(req, size=220, dpr=dpr) if is_vis else None
                initial = cached if cached is not None else (self._thumbs.cached_any(req) if is_vis else None)
                tile = _AlbumGridTile(
                    p,
                    initial if initial is not None else QPixmap(),
                    self._grid_container,
                    deletable=deletable,
                )
                tile.setFixedSize(tile_w, tile_h)
                tile.clicked.connect(lambda i=idx: self._open_from_grid(i))
                if deletable:
                    tile.delete_requested.connect(lambda path=p: self._delete_path(path))
                self._grid_tiles.append(tile)
                if is_vis and cached is None:

                    def _on_tile_ready(pix: QPixmap | None, target: _AlbumGridTile = tile) -> None:
                        if isValid(target):
                            target.set_pixmap(pix)

                    self._thumbs.request(req, _on_tile_ready, size=220, dpr=dpr)
        for idx, tile in enumerate(self._grid_tiles):
            self._grid_layout.addWidget(tile, idx // cols, idx % cols)
        rows = (len(self._grid_tiles) + cols - 1) // cols
        for r in range(rows):
            self._grid_layout.setRowStretch(r, 0)
        self._grid_layout.setRowStretch(rows, 1)

    def _handle_delete_current(self) -> None:
        self._delete_path(self._path)

    def _delete_path(self, target: Path) -> None:
        if self._on_delete is None:
            return
        if not self._on_delete(target):
            return
        key = os.path.normcase(os.fspath(target))
        idx = next((i for i, item in enumerate(self._paths) if os.path.normcase(os.fspath(item)) == key), -1)
        if idx < 0:
            return
        self._paths.pop(idx)
        if not self._paths:
            self.close()
            return
        if idx < self._index:
            self._index -= 1
        self._index = min(self._index, len(self._paths) - 1)
        self._path = self._paths[self._index]
        if not is_visual_media(self._path):
            vis = self._visual_indices()
            if vis:
                self._index = vis[0]
                self._path = self._paths[self._index]
        self._request_source(self._path)
        self._rotation = 0
        self._zoom = 1.0
        self._grid_built = False
        self.grid_button.set_label(self._grid_label())
        self.grid_button.setVisible(len(self._paths) > 1)
        if self.view_stack.currentIndex() == 1 and len(self._paths) > 1:
            self._populate_album_grid(force=True)
            self.setWindowTitle(f"{self._grid_label()} ({len(self._paths)})")
        else:
            if not is_visual_media(self._path):
                self.close()
                return
            self._set_grid_mode(False)
            self._sync_current_image()

    @staticmethod
    def _load_grid_thumb(path: Path, width: int, height: int) -> QPixmap:
        if is_video_thumbnailable(path):
            img = _decode_video_thumbnail(path, max(width, height))
            return QPixmap.fromImage(img) if img is not None and not img.isNull() else QPixmap()
        reader = QImageReader(os.fspath(path))
        reader.setAutoTransform(True)
        raw = reader.size()
        if raw.isValid() and raw.width() > 0 and raw.height() > 0:
            scaled = raw.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            reader.setScaledSize(scaled)
        img = reader.read()
        if img.isNull():
            return QPixmap()
        if img.width() > width or img.height() > height:
            x = max(0, (img.width() - width) // 2)
            y = max(0, (img.height() - height) // 2)
            img = img.copy(x, y, min(width, img.width()), min(height, img.height()))
        return QPixmap.fromImage(img)

    def _open_from_grid(self, index: int) -> None:
        idx = max(0, min(len(self._paths) - 1, index))
        target = self._paths[idx]
        if not is_visual_media(target):
            if self._on_open_file is not None:
                self._on_open_file(target)
            elif self._on_open is not None:
                self._on_open(target)
            return
        self._index = idx
        self._path = target
        self._request_source(self._path)
        self._rotation = 0
        self._zoom = 1.0
        self._set_grid_mode(False)
        self._sync_current_image()

    def _set_grid_mode(self, enabled: bool) -> None:
        show_grid = bool(enabled) and len(self._paths) > 1
        if show_grid and self.isVisible():
            self._populate_album_grid()
        self.view_stack.setCurrentIndex(1 if show_grid else 0)
        self.grid_button.set_label(self._grid_label())
        if self.grid_button.isChecked() != show_grid:
            self.grid_button.blockSignals(True)
            self.grid_button.setChecked(show_grid)
            self.grid_button.blockSignals(False)
        if show_grid:
            self.setWindowTitle(f"{self._grid_label()} ({len(self._paths)})")
            self._set_info_visible(False)
            for w in (
                self.rotate_button,
                self.copy_button,
                self.reveal_button,
                self.info_button,
                self.delete_button,
                self.open_button,
                self.zoom_reset_button,
                self.zoom_out_button,
                self.zoom_slider,
                self.zoom_in_button,
                self.meta_label,
            ):
                w.setVisible(False)
            self.fullscreen_button.setVisible(True)
        elif self._ready:
            if not is_visual_media(self._path):
                vis = self._visual_indices()
                if vis:
                    self._index = vis[0]
                    self._path = self._paths[self._index]
                    self._request_source(self._path)
            self.reveal_button.setVisible(self._on_reveal is not None)
            self.open_button.setVisible(self._on_open is not None)
            self.delete_button.setVisible(self._on_delete is not None)
            self.info_button.setVisible(True)
            self.meta_label.setVisible(True)
            self._sync_current_image()

    def _set_info_visible(self, visible: bool) -> None:
        self.info_panel.setVisible(visible)
        if self.info_button.isChecked() != visible:
            self.info_button.blockSignals(True)
            self.info_button.setChecked(visible)
            self.info_button.blockSignals(False)

    def toggle_info_panel(self) -> None:
        """Bật/tắt bảng thông số ảnh (tên file, độ phân giải, dung lượng, đường dẫn)."""
        self._set_info_visible(not self.info_panel.isVisible())

    def _open_context_menu(self, pos: QPoint) -> None:
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        theme.style_menu(menu)
        if not self._source.isNull() and not is_video_thumbnailable(self._path):
            menu.addAction(t("Chat", "Sao chép ảnh"), self.copy_image)
            menu.addAction(t("Chat", "Xoay phải"), self.rotate_clockwise)
        if self._on_open is not None:
            menu.addAction(t("Chat", "Mở file"), self._handle_open)
        if self._on_reveal is not None:
            menu.addAction(t("Chat", "Hiện trong thư mục"), self._handle_reveal)
        menu.addSeparator()
        info_label = (
            t("Chat", "Ẩn thông số ảnh") if self.info_panel.isVisible() else t("Chat", "Thông số ảnh…")
        )
        menu.addAction(info_label, self.toggle_info_panel)
        if self._on_delete is not None:
            menu.addSeparator()
            del_act = QAction(
                icons.icon("delete", 20, tok.danger, tok.text_muted),
                t("Chat", "Xóa ảnh"),
                menu,
            )
            del_act.triggered.connect(self._handle_delete_current)
            menu.addAction(del_act)
        menu.popup(self.scroll_area.mapToGlobal(pos))

    def _update_meta(self) -> None:
        t = QCoreApplication.translate
        # Thanh đáy giữ gọn: chỉ hiện số thứ tự khi xem nhiều ảnh.
        vis = self._visual_indices()
        if len(vis) > 1 and self._index in vis:
            self.meta_label.setText(f"{vis.index(self._index) + 1} / {len(vis)}")
        elif len(self._paths) > 1 and not self._has_non_visual():
            self.meta_label.setText(f"{self._index + 1} / {len(self._paths)}")
        else:
            self.meta_label.setText("")

        # Thông số đầy đủ đặt trong bảng thông số (ẩn mặc định).
        lines = [f"{t('Chat', 'Tên file')}: {texts.file_label(self._path.name)}"]
        specs: list[str] = []
        ext = self._path.suffix.lstrip(".").upper()
        if ext:
            specs.append(ext)
        if not self._source.isNull():
            specs.append(f"{self._source.width()} × {self._source.height()} px")
        with contextlib.suppress(OSError):
            specs.append(texts.format_size(self._path.stat().st_size))
        if specs:
            lines.append(f"{t('Chat', 'Thông số')}: {' · '.join(specs)}")
        lines.append(f"{t('Chat', 'Đường dẫn')}: {self._path}")
        self.info_details_label.setText("\n".join(lines))

    def _position_nav_buttons(self) -> None:
        vp = self.scroll_area.viewport().geometry()
        if vp.width() <= 0 or vp.height() <= 0:
            vp = self.scroll_area.rect()
        if not self.play_video_button.isHidden():
            self.play_video_button.adjustSize()
            px = vp.left() + max(8, (vp.width() - self.play_video_button.width()) // 2)
            py = vp.top() + max(8, (vp.height() - self.play_video_button.height()) // 2)
            self.play_video_button.move(px, py)
            self.play_video_button.raise_()
        if len(self._paths) <= 1:
            return
        margin = 14
        y_prev = vp.top() + max(8, (vp.height() - self.prev_button.height()) // 2)
        y_next = vp.top() + max(8, (vp.height() - self.next_button.height()) // 2)
        x_prev = vp.left() + margin
        x_next = max(x_prev, vp.left() + vp.width() - self.next_button.width() - margin)
        self.prev_button.move(x_prev, y_prev)
        self.next_button.move(x_next, y_next)
        self.prev_button.raise_()
        self.next_button.raise_()

    def _handle_open(self) -> None:
        if self._on_open is not None:
            self._on_open(self._path)

    def _handle_reveal(self) -> None:
        if self._on_reveal is not None:
            self._on_reveal(self._path)

    def rotate_clockwise(self) -> None:
        """Xoay ảnh theo chiều kim đồng hồ 90 độ."""
        if self._source.isNull() or is_video_thumbnailable(self._path):
            return
        self._source = self._source.transformed(
            QTransform().rotate(90),
            Qt.TransformationMode.SmoothTransformation,
        )
        self._rotation = (self._rotation + 90) % 360
        self._update_meta()
        self._update_pixmap()

    def show_index(self, index: int) -> bool:
        """Chuyển sang ảnh tại chỉ số `index` trong danh sách."""
        if index < 0 or index >= len(self._paths) or index == self._index:
            return False
        self._index = index
        self._path = self._paths[index]
        self._request_source(self._path)
        self._rotation = 0
        self._zoom = 1.0
        self._pan_origin = None
        self._copy_reset_timer.stop()
        self._reset_copy_label()
        self._sync_current_image()
        return True

    def show_prev(self) -> bool:
        vis = self._visual_indices()
        if self._index in vis:
            pos = vis.index(self._index)
            if pos > 0:
                return self.show_index(vis[pos - 1])
            return False
        return self.show_index(self._index - 1)

    def show_next(self) -> bool:
        vis = self._visual_indices()
        if self._index in vis:
            pos = vis.index(self._index)
            if pos + 1 < len(vis):
                return self.show_index(vis[pos + 1])
            return False
        return self.show_index(self._index + 1)

    def copy_image(self) -> bool:
        """Sao chép ảnh hiện tại vào clipboard hệ thống."""
        if self._source.isNull() or is_video_thumbnailable(self._path):
            return False
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return False
        clipboard.setImage(self._source.toImage())
        self.copy_button.set_label(QCoreApplication.translate("Chat", "Đã sao chép"))
        self._copy_reset_timer.start(1500)
        return True

    def _reset_copy_label(self) -> None:
        self.copy_button.set_label(QCoreApplication.translate("Chat", "Sao chép ảnh"))

    def _on_slider_changed(self, value: int) -> None:
        self.set_zoom(value / 100.0)

    def set_zoom(self, factor: float) -> None:
        """Đặt tỷ lệ thu phóng ảnh trong khoảng `_ZOOM_MIN`..`_ZOOM_MAX`."""
        if self._source.isNull():
            return
        clamped = max(_ZOOM_MIN, min(_ZOOM_MAX, float(factor)))
        self._zoom = clamped
        pct = round(clamped * 100)
        self.zoom_reset_button.setText(f"{pct}%")
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(max(self.zoom_slider.minimum(), min(self.zoom_slider.maximum(), pct)))
        self.zoom_slider.blockSignals(False)
        vp = self.scroll_area.viewport()
        if clamped > 1.0:
            vp.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            vp.unsetCursor()
            self._pan_origin = None
        self._update_pixmap()

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom * _ZOOM_STEP)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom / _ZOOM_STEP)

    def reset_zoom(self) -> None:
        self.set_zoom(1.0)

    def _restore_dwm_transitions(self) -> None:
        if not isValid(self) or not self._dwm_transitions_suppressed or self._suppress_unmaximize_resize:
            return
        self._dwm_transitions_suppressed = False
        if backdrop.is_windows_native_window(self):
            backdrop.win32_set_dwm_transitions_disabled(int(self.winId()), False)

    def nativeEvent(self, event_type: QByteArray | bytes | bytearray | memoryview, message: int, /) -> object:
        if self._suppress_unmaximize_resize:
            raw = event_type.data() if isinstance(event_type, QByteArray) else bytes(event_type)
            if raw == backdrop.NATIVE_EVENT_TYPE:
                backdrop.win32_suppress_unmaximize_pos_change(message)
        return super().nativeEvent(event_type, message)

    def toggle_fullscreen(self) -> None:
        """Chuyển đổi qua lại giữa chế độ thường và toàn màn hình."""
        if self.isFullScreen():
            if self._was_maximized:
                if backdrop.is_windows_native_window(self):
                    hwnd = int(self.winId())
                    self._dwm_restore_timer.stop()
                    backdrop.win32_set_dwm_transitions_disabled(hwnd, True)
                    self._dwm_transitions_suppressed = True
                    self.setUpdatesEnabled(False)
                    try:
                        self._suppress_unmaximize_resize = True
                        try:
                            self.showMaximized()
                        finally:
                            self._suppress_unmaximize_resize = False
                        if self._pre_fullscreen_normal_rc is not None:
                            backdrop.win32_restore_normal_rect_maximized(hwnd, self._pre_fullscreen_normal_rc)
                            self._pre_fullscreen_normal_rc = None
                    finally:
                        self.setUpdatesEnabled(True)
                    self._dwm_restore_timer.start(backdrop.DWM_RESTORE_DELAY_MS)
                else:
                    self._pre_fullscreen_normal_rc = None
                    self.showMaximized()
            else:
                self._pre_fullscreen_normal_rc = None
                self.showNormal()
        else:
            self._was_maximized = self.isMaximized()
            if self._was_maximized and backdrop.is_windows_native_window(self):
                self._pre_fullscreen_normal_rc = backdrop.win32_get_normal_rect(int(self.winId()))
            else:
                self._pre_fullscreen_normal_rc = None
            self.showFullScreen()
        self._sync_fullscreen_button()
        self._update_pixmap()
        self._position_nav_buttons()
        if self.view_stack.currentIndex() == 1 and len(self._paths) > 1:
            self._populate_album_grid()

    def _update_pixmap(self) -> None:
        if self._source.isNull():
            return
        vp = self.scroll_area.viewport().size()
        if vp.width() <= 0 or vp.height() <= 0:
            vp = QSize(580, 360)
        fit = self._source.size().scaled(vp, Qt.AspectRatioMode.KeepAspectRatio)
        target = QSize(
            max(1, round(fit.width() * self._zoom)),
            max(1, round(fit.height() * self._zoom)),
        )
        dpr = max(1.0, float(self.devicePixelRatioF() or 1.0))
        phys_target = QSize(
            max(1, round(target.width() * dpr)),
            max(1, round(target.height() * dpr)),
        )
        scaled = self._source.scaled(
            phys_target,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        scaled.setDevicePixelRatio(dpr)
        self.image_label.setPixmap(scaled)
        self.image_label.resize(target)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.scroll_area.viewport():
            etype = event.type()
            if etype in (QEvent.Type.Resize, QEvent.Type.Show):
                self._position_nav_buttons()
                if not self._source.isNull():
                    self._update_pixmap()
                return False
            if self._source.isNull():
                return super().eventFilter(watched, event)
            if etype == QEvent.Type.Wheel and isinstance(event, QWheelEvent):
                delta = event.angleDelta().y()
                if delta > 0:
                    self.zoom_in()
                    return True
                if delta < 0:
                    self.zoom_out()
                    return True
            elif etype == QEvent.Type.MouseButtonDblClick and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton:
                    self.set_zoom(1.0 if self._zoom > 1.0 else 2.0)
                    return True
            elif (
                etype == QEvent.Type.MouseButtonPress
                and isinstance(event, QMouseEvent)
                and event.button() == Qt.MouseButton.LeftButton
                and self._zoom > 1.0
            ):
                self._pan_origin = event.globalPosition().toPoint()
                hbar = self.scroll_area.horizontalScrollBar()
                vbar = self.scroll_area.verticalScrollBar()
                self._pan_scroll_origin = (hbar.value(), vbar.value())
                self.scroll_area.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
                return True
            elif (
                etype == QEvent.Type.MouseMove
                and isinstance(event, QMouseEvent)
                and self._pan_origin is not None
            ):
                diff = event.globalPosition().toPoint() - self._pan_origin
                self.scroll_area.horizontalScrollBar().setValue(self._pan_scroll_origin[0] - diff.x())
                self.scroll_area.verticalScrollBar().setValue(self._pan_scroll_origin[1] - diff.y())
                return True
            elif (
                etype == QEvent.Type.MouseButtonRelease
                and isinstance(event, QMouseEvent)
                and self._pan_origin is not None
            ):
                self._pan_origin = None
                if self._zoom > 1.0:
                    self.scroll_area.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
                else:
                    self.scroll_area.viewport().unsetCursor()
                return True
        return super().eventFilter(watched, event)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if getattr(self, "_ready", False):
            if not event.spontaneous():
                self.setFocus(Qt.FocusReason.OtherFocusReason)
            if self.view_stack.currentIndex() == 1 and len(self._paths) > 1:
                self._populate_album_grid()
            elif not self._source.isNull():
                self._update_pixmap()
            self._position_nav_buttons()
            QTimer.singleShot(0, self._position_nav_buttons)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._dwm_restore_timer.stop()
        if self._dwm_transitions_suppressed:
            self._restore_dwm_transitions()
        super().closeEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if getattr(self, "_ready", False) and event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.StyleChange,
        ):
            self._refresh_tool_icons()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if getattr(self, "_ready", False) and not getattr(self, "_suppress_unmaximize_resize", False):
            self._update_pixmap()
            self._position_nav_buttons()
            if self.view_stack.currentIndex() == 1 and len(self._paths) > 1:
                self._populate_album_grid()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            if self.isFullScreen():
                self.toggle_fullscreen()
            else:
                self.close()
            event.accept()
            return
        if key == Qt.Key.Key_F11:
            self.toggle_fullscreen()
            event.accept()
            return
        if self.view_stack.currentIndex() == 0:
            if key == Qt.Key.Key_R:
                self.rotate_clockwise()
                event.accept()
                return
            if key == Qt.Key.Key_Left and self.show_prev():
                event.accept()
                return
            if key == Qt.Key.Key_Right and self.show_next():
                event.accept()
                return
            if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                self.zoom_in()
                event.accept()
                return
            if key == Qt.Key.Key_Minus:
                self.zoom_out()
                event.accept()
                return
            if key == Qt.Key.Key_0:
                self.reset_zoom()
                event.accept()
                return
            if event.matches(QKeySequence.StandardKey.Copy) and self.copy_image():
                event.accept()
                return
        super().keyPressEvent(event)
