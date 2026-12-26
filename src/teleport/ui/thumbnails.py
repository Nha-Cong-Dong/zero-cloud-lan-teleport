"""Nạp ảnh thu nhỏ cho bong bóng ảnh trên thread nền, giới hạn bộ nhớ đệm (v1.7.0 Đợt 1).

Chỉ giải mã định dạng ảnh an toàn (`THUMB_EXTENSIONS`), bỏ qua file quá lớn (`THUMB_MAX_FILE_BYTES`),
đọc theo kích thước thu gọn ngay trong `QImageReader` (trên `QThreadPool` tối đa 2 luồng) thành
`QImage`, rồi mới chuyển thành `QPixmap` trên luồng Qt chính và giữ tối đa `THUMB_CACHE_LIMIT`
mục gần nhất theo LRU.
"""

from __future__ import annotations

import contextlib
import os
import weakref
from collections import OrderedDict
from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    QPoint,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QImageReader,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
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
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.ui import icons, motion, texts, theme
from teleport.ui.buttons import AnimatedButton
from teleport.ui.widgets import IconButton, safe_tooltip

THUMB_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico"})
THUMB_MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MiB: tránh tốn RAM với ảnh RAW/PNG khổng lồ
THUMB_CACHE_LIMIT = 32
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


def _decode_scaled(path: Path, pixel_size: int) -> QImage | None:
    """Giải mã ảnh thu gọn ngay ở mức `QImageReader` trên thread nền (trả None nếu lỗi/quá lớn)."""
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


class _ThumbTask(QRunnable):
    def __init__(
        self,
        bridge: _ThumbBridge,
        path: Path,
        size: int,
        dpr: float,
    ) -> None:
        super().__init__()
        self._bridge_ref = weakref.ref(bridge)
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
            bridge.decoded.emit(os.fspath(self._path), self._size, self._dpr, image)


class _ThumbBridge(QObject):
    decoded = Signal(str, int, float, object)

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
        self._cache: OrderedDict[tuple[str, int, float], QPixmap] = OrderedDict()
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
            self._cache.move_to_end(key)
        return pix

    def request(
        self,
        path: Path,
        callback: Callable[[QPixmap | None], None],
        *,
        size: int = THUMB_DEFAULT_SIZE,
        dpr: float = 1.0,
    ) -> None:
        """Yêu cầu ảnh thu nhỏ; gọi `callback(QPixmap)` ngay nếu có sẵn trong đệm, ngược lại nạp nền."""
        if self._bridge.closing or not _enabled or not path.is_absolute() or not is_thumbnailable(path):
            return
        norm_dpr = round(max(1.0, dpr), 2)
        key = (os.fspath(path), size, norm_dpr)
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
            callback(hit)
            return
        waiters = self._pending.get(key)
        if waiters is not None:
            waiters.append(callback)
            return
        self._pending[key] = [callback]
        self._pool.start(_ThumbTask(self._bridge, path, size, norm_dpr))

    def _on_decoded(self, path_str: str, size: int, dpr: float, image: object) -> None:
        key = (path_str, size, dpr)
        waiters = self._pending.pop(key, None)
        if self._bridge.closing or waiters is None:
            return
        pixmap: QPixmap | None = None
        if isinstance(image, QImage) and not image.isNull():
            pixmap = QPixmap.fromImage(image)
            pixmap.setDevicePixelRatio(dpr)
            self._cache[key] = pixmap
            self._cache.move_to_end(key)
            while len(self._cache) > self._limit:
                self._cache.popitem(last=False)
        for cb in waiters:
            cb(pixmap)

    def clear_cache(self) -> None:
        """Xóa toàn bộ ảnh thu nhỏ đang giữ trong bộ nhớ."""
        self._cache.clear()
        self._pending.clear()

    def shutdown(self) -> None:
        """Hủy mọi yêu cầu chờ và đợi thread pool kết thúc gọn khi đóng ứng dụng."""
        self._bridge.closing = True
        self._pool.clear()
        self._pool.waitForDone(500)
        self._pending.clear()
        self._cache.clear()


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


class QuickPreviewDialog(QDialog):
    """Cửa sổ xem trước ảnh nhanh theo phong cách Photos (xoay, sao chép, trượt zoom, chuyển ảnh)."""

    def __init__(
        self,
        path: Path,
        parent: QWidget | None = None,
        *,
        paths: Sequence[Path] | None = None,
        on_open: Callable[[Path], None] | None = None,
        on_reveal: Callable[[Path], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._ready = False
        motion.dim_parent_on_show(self)
        self.setObjectName("quickPreviewDialog")
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMinMaxButtonsHint)
        self._paths, self._index = _normalize_gallery(path, paths)
        self._path = self._paths[self._index]
        self._on_open = on_open
        self._on_reveal = on_reveal
        self._source = self._load_source(self._path)
        self._rotation: int = 0
        self._zoom: float = 1.0
        self._pan_origin: QPoint | None = None
        self._pan_scroll_origin: tuple[int, int] = (0, 0)

        t = QCoreApplication.translate
        self.setMinimumSize(480, 360)
        self.resize(820, 580)

        # ---- Thanh công cụ trên -----------------------------------------------------------------
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._reset_copy_label)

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
        top_bar.addWidget(self.rotate_button)
        top_bar.addWidget(self.copy_button)
        top_bar.addWidget(self.reveal_button)
        top_bar.addWidget(self.info_button)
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
        self.prev_button.setFixedSize(36, 48)
        prev_tip = t("Chat", "Ảnh trước")
        self.prev_button.setAccessibleName(prev_tip)
        self.prev_button.setToolTip(safe_tooltip(prev_tip))
        self.prev_button.clicked.connect(self.show_prev)

        self.next_button = QToolButton(self.scroll_area)
        self.next_button.setObjectName("quickPreviewNextBtn")
        self.next_button.setProperty(theme.ICON_BUTTON_PROPERTY, True)
        self.next_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_button.setFixedSize(36, 48)
        next_tip = t("Chat", "Ảnh sau")
        self.next_button.setAccessibleName(next_tip)
        self.next_button.setToolTip(safe_tooltip(next_tip))
        self.next_button.clicked.connect(self.show_next)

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

        root = QVBoxLayout(self)
        root.setContentsMargins(theme.SPACING[3], theme.SPACING[2], theme.SPACING[3], theme.SPACING[2])
        root.setSpacing(theme.SPACING[2])
        root.addLayout(top_bar)
        root.addWidget(self.scroll_area, 1)
        root.addWidget(self.info_panel)
        root.addLayout(bottom_bar)

        self._ready = True
        self._refresh_tool_icons()
        self._sync_current_image()
        self._position_nav_buttons()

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
    def _load_source(path: Path) -> QPixmap:
        reader = QImageReader(os.fspath(path))
        reader.setAutoTransform(True)
        img = reader.read()
        if img.isNull():
            return QPixmap()
        return QPixmap.fromImage(img)

    def _refresh_tool_icons(self) -> None:
        tok = theme.tokens_for(self)
        dpr = float(self.devicePixelRatioF() or 1.0)
        prev_pm = icons.pixmap("chevron_left", 20, tok.text, dpr=dpr)
        next_pm = prev_pm.transformed(QTransform().scale(-1, 1))
        self.prev_button.setIcon(QIcon(prev_pm))
        self.next_button.setIcon(QIcon(next_pm))
        nav_bg = tok.surface_raised.name()
        nav_hover = tok.selected.name()
        nav_border = tok.border_strong.name()
        for btn, bid in (
            (self.prev_button, "quickPreviewPrevBtn"),
            (self.next_button, "quickPreviewNextBtn"),
        ):
            btn.setStyleSheet(
                f"QToolButton#{bid} {{ background: {nav_bg}; border: 1px solid {nav_border};"
                f" border-radius: {theme.RADIUS_CARD}px; }}"
                f" QToolButton#{bid}:hover {{ background: {nav_hover}; }}"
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

    def _sync_current_image(self) -> None:
        t = QCoreApplication.translate
        if len(self._paths) > 1:
            self.setWindowTitle(f"{t('Chat', 'Xem ảnh')} ({self._index + 1} / {len(self._paths)})")
        else:
            self.setWindowTitle(t("Chat", "Xem ảnh"))
        self.name_label.setText(texts.file_label(self._path.name))
        has_image = not self._source.isNull()
        self.scroll_area.setWidgetResizable(not has_image)
        if has_image:
            self.image_label.setText("")
            self.image_label.setProperty(theme.TONE_PROPERTY, None)
        else:
            self.image_label.setPixmap(QPixmap())
            self.image_label.setText(t("Chat", "Không xem trước được ảnh."))
            self.image_label.setProperty(theme.TONE_PROPERTY, "muted")

        for w in (
            self.rotate_button,
            self.copy_button,
            self.zoom_reset_button,
            self.zoom_out_button,
            self.zoom_slider,
            self.zoom_in_button,
            self.fullscreen_button,
        ):
            w.setVisible(has_image)
        self.reveal_button.setVisible(self._on_reveal is not None)
        self.open_button.setVisible(self._on_open is not None)

        has_gallery = len(self._paths) > 1
        self.prev_button.setVisible(has_gallery)
        self.next_button.setVisible(has_gallery)
        self.prev_button.setEnabled(has_gallery and self._index > 0)
        self.next_button.setEnabled(has_gallery and self._index < len(self._paths) - 1)

        self._update_meta()
        self.set_zoom(self._zoom) if has_image else None
        self._update_pixmap()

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
        menu = QMenu(self)
        if not self._source.isNull():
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
        menu.exec(self.scroll_area.mapToGlobal(pos))

    def _update_meta(self) -> None:
        t = QCoreApplication.translate
        # Thanh đáy giữ gọn: chỉ hiện số thứ tự khi xem nhiều ảnh.
        if len(self._paths) > 1:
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
        if len(self._paths) <= 1:
            return
        sa = self.scroll_area.size()
        y_prev = max(8, (sa.height() - self.prev_button.height()) // 2)
        y_next = max(8, (sa.height() - self.next_button.height()) // 2)
        self.prev_button.move(10, y_prev)
        self.next_button.move(max(10, sa.width() - self.next_button.width() - 10), y_next)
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
        if self._source.isNull():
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
        self._source = self._load_source(self._path)
        self._rotation = 0
        self._zoom = 1.0
        self._pan_origin = None
        self._copy_reset_timer.stop()
        self._reset_copy_label()
        self._sync_current_image()
        return True

    def show_prev(self) -> bool:
        return self.show_index(self._index - 1)

    def show_next(self) -> bool:
        return self.show_index(self._index + 1)

    def copy_image(self) -> bool:
        """Sao chép ảnh hiện tại vào clipboard hệ thống."""
        if self._source.isNull():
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

    def toggle_fullscreen(self) -> None:
        """Chuyển đổi qua lại giữa chế độ thường và toàn màn hình."""
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()
        self._sync_fullscreen_button()
        self._update_pixmap()
        self._position_nav_buttons()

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
        scaled = self._source.scaled(
            target,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.image_label.setPixmap(scaled)
        self.image_label.resize(scaled.size())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.scroll_area.viewport() and not self._source.isNull():
            etype = event.type()
            if etype == QEvent.Type.Resize:
                self._update_pixmap()
            elif etype == QEvent.Type.Wheel and isinstance(event, QWheelEvent):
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
            self._position_nav_buttons()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if getattr(self, "_ready", False) and event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.StyleChange,
        ):
            self._refresh_tool_icons()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if getattr(self, "_ready", False):
            self._update_pixmap()
            self._position_nav_buttons()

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
