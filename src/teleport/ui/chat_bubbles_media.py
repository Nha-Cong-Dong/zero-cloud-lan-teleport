"""Widget ảnh thu nhỏ, lưới ảnh/tệp, biểu đồ tốc độ và dòng mốc thời gian cho khung chat."""

from __future__ import annotations

import os
from collections import deque
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from teleport.ui import icons, theme
from teleport.ui.thumbnails import (
    is_video_thumbnailable,
    is_visual_media,
    paint_file_card_tile,
    paint_video_play_badge,
)
from teleport.ui.widgets import safe_tooltip

_PALETTE_EVENTS = (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange)
THUMB_SINGLE_SIZE = 56
THUMB_SINGLE_WIDTH = 264
THUMB_SINGLE_HEIGHT = 176
THUMB_GRID_SIZE = 120
THUMB_GRID_GAP = 4
THUMB_GRID_MAX_TILES = 8
THUMB_GRID_DEFAULT_MAX_WIDTH = 640


def paint_cover_thumb(
    painter: QPainter,
    rect: QRectF,
    pixmap: QPixmap | None,
    tokens: theme.Tokens,
    *,
    radius: float = 8.0,
    extra_count: int = 0,
    fallback_icon: str = "image",
    fallback_label: str = "",
    is_video: bool = False,
) -> None:
    """Vẽ ảnh thu nhỏ bo góc cắt giữa lấp đầy khung vuông, kèm nút phát video hoặc lớp phủ `+N`."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    painter.fillPath(clip, theme.VIDEO_SURFACE_BG if is_video else tokens.surface)
    if pixmap is not None and not pixmap.isNull():
        painter.save()
        painter.setClipPath(clip)
        dpr = max(1.0, float(pixmap.devicePixelRatioF()))
        pw = float(pixmap.width()) / dpr
        ph = float(pixmap.height()) / dpr
        if pw > 0.0 and ph > 0.0:
            scale = max(rect.width() / pw, rect.height() / ph)
            dw, dh = pw * scale, ph * scale
            dx = rect.x() + (rect.width() - dw) / 2.0
            dy = rect.y() + (rect.height() - dh) / 2.0
            painter.drawPixmap(QRectF(dx, dy, dw, dh), pixmap, QRectF(pixmap.rect()))
        painter.restore()
    elif not is_video:
        ico_sz = 20
        ico_pix = icons.pixmap(fallback_icon, ico_sz, tokens.text_muted)
        ix = rect.x() + (rect.width() - ico_sz) / 2.0
        if fallback_label and rect.height() >= 56.0:
            iy = rect.y() + (rect.height() - ico_sz) / 2.0 - 9.0
            painter.drawPixmap(int(ix), int(iy), ico_pix)
            painter.save()
            painter.setClipPath(clip)
            font = theme.font_for(theme.TextStyle.CAPTION, painter.font())
            painter.setFont(font)
            painter.setPen(tokens.text_muted)
            label_rect = QRectF(rect.x() + 6.0, iy + ico_sz + 4.0, max(8.0, rect.width() - 12.0), 18.0)
            elided = painter.fontMetrics().elidedText(
                fallback_label, Qt.TextElideMode.ElideMiddle, int(label_rect.width())
            )
            painter.drawText(label_rect, int(Qt.AlignmentFlag.AlignCenter), elided)
            painter.restore()
        else:
            iy = rect.y() + (rect.height() - ico_sz) / 2.0
            painter.drawPixmap(int(ix), int(iy), ico_pix)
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
    elif is_video:
        painter.save()
        painter.setClipPath(clip)
        paint_video_play_badge(painter, rect, compact=rect.width() < 150.0)
        painter.restore()
    hairline = QColor(tokens.border)
    hairline.setAlpha(105)
    painter.setPen(QPen(hairline, 1.0))
    painter.drawPath(clip)


def _render_file_card_cache(
    widget: QWidget,
    file_name: str,
    *,
    radius: float,
    extra_count: int = 0,
    subtitle: str = "",
    right_inset: float = 0.0,
    bottom_inset: float = 0.0,
) -> QPixmap:
    w = max(1, widget.width())
    h = max(1, widget.height())
    dpr = max(1.0, float(widget.devicePixelRatioF()))
    out = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    try:
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        paint_file_card_tile(
            painter,
            rect,
            file_name,
            theme.tokens_for(widget),
            radius=radius,
            extra_count=extra_count,
            dpr=dpr,
            subtitle=subtitle,
            right_inset=right_inset,
            bottom_inset=bottom_inset,
        )
    finally:
        painter.end()
    return out


def _render_cover_cache(
    widget: QWidget,
    pixmap: QPixmap | None,
    *,
    radius: float,
    extra_count: int = 0,
    is_video: bool = False,
    fallback_label: str = "",
) -> QPixmap:
    """Dựng sẵn pixmap bo góc cắt giữa một lần theo DPR hiện tại để cuộn chat mượt 60 FPS."""
    w = max(1, widget.width())
    h = max(1, widget.height())
    dpr = max(1.0, float(widget.devicePixelRatioF()))
    out = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    try:
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        paint_cover_thumb(
            painter,
            rect,
            pixmap,
            theme.tokens_for(widget),
            radius=radius,
            extra_count=extra_count,
            fallback_label=fallback_label,
            is_video=is_video,
        )
    finally:
        painter.end()
    return out


THUMB_FILE_CARD_WIDTH = 300
THUMB_FILE_CARD_HEIGHT = 72


class _ThumbLabel(QLabel):
    """Nhãn ảnh/video thu nhỏ hoặc thẻ tệp bo góc trong bong bóng; bấm chuột trái để xem/mở nhanh."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cover_pixmap: QPixmap | None = None
        self._is_video = False
        self._fallback_label = ""
        self._file_card_name = ""
        self._file_card_subtitle = ""
        self._file_card_right_inset = 0
        self._file_card_bottom_inset = 0
        self._rendered_key: tuple[int, int, int, float, int, bool, str, str, str, int, int] | None = None
        self._rendered_cache: QPixmap | None = None
        self._overlay_layout: QVBoxLayout | None = None
        self._controls_row: QHBoxLayout | None = None
        self._progress_slot: QHBoxLayout | None = None
        self.setFixedSize(THUMB_SINGLE_WIDTH, THUMB_SINGLE_HEIGHT)

    def _ensure_overlay_layout(self) -> tuple[QHBoxLayout, QHBoxLayout]:
        if self._overlay_layout is None:
            root = QVBoxLayout(self)
            root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(0)
            top = QHBoxLayout()
            top.setContentsMargins(0, 0, 8, 0)
            top.setSpacing(2)
            top.addStretch(1)
            bottom = QHBoxLayout()
            bottom.setContentsMargins(12, 0, 12, 5)
            bottom.setSpacing(0)
            root.addLayout(top, 1)
            root.addLayout(bottom, 0)
            self._overlay_layout = root
            self._controls_row = top
            self._progress_slot = bottom
        assert self._controls_row is not None and self._progress_slot is not None
        return self._controls_row, self._progress_slot

    def set_file_card_insets(self, *, right: int = 0, bottom: int = 0) -> None:
        r = max(0, int(right))
        b = max(0, int(bottom))
        if r != self._file_card_right_inset or b != self._file_card_bottom_inset:
            self._file_card_right_inset = r
            self._file_card_bottom_inset = b
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def attach_file_card_controls(
        self,
        buttons: Sequence[QWidget],
        progress_bar: QWidget | None,
    ) -> None:
        """Gắn nút điều khiển và thanh tiến trình vào ngay bên trong thẻ tệp ngang."""
        controls_row, progress_slot = self._ensure_overlay_layout()
        for btn in buttons:
            if controls_row.indexOf(btn) < 0:
                controls_row.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
        if progress_bar is not None and progress_slot.indexOf(progress_bar) < 0:
            progress_slot.addWidget(progress_bar, 1)

    def detach_file_card_controls(
        self,
        buttons: Sequence[QWidget],
        progress_bar: QWidget | None,
    ) -> None:
        """Gỡ nút điều khiển và thanh tiến trình khỏi thẻ tệp ngang."""
        if self._controls_row is not None:
            for btn in buttons:
                if self._controls_row.indexOf(btn) >= 0:
                    self._controls_row.removeWidget(btn)
        if (
            self._progress_slot is not None
            and progress_bar is not None
            and self._progress_slot.indexOf(progress_bar) >= 0
        ):
            self._progress_slot.removeWidget(progress_bar)
        self.set_file_card_insets(right=0, bottom=0)

    def is_file_card(self) -> bool:
        return bool(self._file_card_name)

    def set_file_card(self, file_name: str, subtitle: str = "") -> None:
        if file_name != self._file_card_name or subtitle != self._file_card_subtitle:
            self._file_card_name = file_name
            self._file_card_subtitle = subtitle
            if file_name:
                self._cover_pixmap = None
                self._is_video = False
                self._fallback_label = ""
                self.setAccessibleName(f"{file_name} ({subtitle})" if subtitle else file_name)
            else:
                self.setAccessibleName("")
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def set_video(self, is_video: bool) -> None:
        flag = bool(is_video)
        if flag != self._is_video:
            self._is_video = flag
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def set_fallback_label(self, label: str) -> None:
        if label != self._fallback_label:
            self._fallback_label = label
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def setPixmap(self, pixmap: QPixmap | QImage) -> None:
        pix = QPixmap.fromImage(pixmap) if isinstance(pixmap, QImage) else pixmap
        self._cover_pixmap = pix if not pix.isNull() else None
        if self._cover_pixmap is not None:
            self._fallback_label = ""
        self._rendered_key = None
        self._rendered_cache = None
        super().setPixmap(pix)
        self.update()

    def clear(self) -> None:
        self._cover_pixmap = None
        self._is_video = False
        self._fallback_label = ""
        self._file_card_name = ""
        self._file_card_subtitle = ""
        self._rendered_key = None
        self._rendered_cache = None
        super().clear()
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        pix_key = int(self._cover_pixmap.cacheKey()) if self._cover_pixmap is not None else 0
        key = (
            pix_key,
            self.width(),
            self.height(),
            round(float(self.devicePixelRatioF()), 2),
            t.surface.rgb(),
            self._is_video,
            self._fallback_label,
            self._file_card_name,
            self._file_card_subtitle,
            self._file_card_right_inset,
            self._file_card_bottom_inset,
        )
        if self._rendered_key != key or self._rendered_cache is None:
            if self._file_card_name and self._cover_pixmap is None:
                self._rendered_cache = _render_file_card_cache(
                    self,
                    self._file_card_name,
                    radius=14.0,
                    subtitle=self._file_card_subtitle,
                    right_inset=float(self._file_card_right_inset),
                    bottom_inset=float(self._file_card_bottom_inset),
                )
            else:
                self._rendered_cache = _render_cover_cache(
                    self,
                    self._cover_pixmap,
                    radius=14.0,
                    is_video=self._is_video,
                    fallback_label=self._fallback_label,
                )
            self._rendered_key = key
        painter = QPainter(self)
        try:
            painter.drawPixmap(0, 0, self._rendered_cache)
        finally:
            painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.cursor().shape() == Qt.CursorShape.PointingHandCursor
        ):
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.cursor().shape() == Qt.CursorShape.PointingHandCursor
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _SpeedSparkline(QWidget):
    """Đồ thị tốc độ nhỏ gọn (24 mẫu gần nhất) trong bong bóng đang truyền."""

    HEIGHT = 24

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("transferSpeedSparkline")
        self.setFixedHeight(self.HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._samples: deque[float] = deque(maxlen=24)
        self.setVisible(False)

    def samples(self) -> tuple[float, ...]:
        return tuple(self._samples)

    def push(self, bytes_per_second: float) -> None:
        self._samples.append(max(0.0, float(bytes_per_second)))
        if len(self._samples) >= 2 and self.isHidden():
            self.setVisible(True)
        if self.isVisible():
            self.update()

    def clear(self) -> None:
        self._samples.clear()
        self.setVisible(False)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if len(self._samples) < 2 or self.width() <= 4 or self.height() <= 4:
            return
        t = theme.tokens_for(self)
        peak = max(self._samples)
        top = 3.0
        bottom = float(self.height() - 2)
        span_y = max(1.0, bottom - top)
        w = float(self.width() - 2)
        n = len(self._samples)
        pts = [
            QPointF(
                1.0 + w * idx / max(1, n - 1),
                bottom - (s / peak) * span_y if peak > 0 else bottom,
            )
            for idx, s in enumerate(self._samples)
        ]
        line = QPainterPath(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(QPointF(pts[-1].x(), bottom))
        area.lineTo(QPointF(pts[0].x(), bottom))
        area.closeSubpath()

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            fill = QColor(t.accent_strong)
            fill.setAlphaF(0.14)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawPath(area)
            painter.setPen(QPen(t.accent_strong, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(line)
        finally:
            painter.end()


class TimeSeparator(QLabel):
    """Dòng mốc thời gian giữa hai bong bóng: căn giữa, CAPTION, `tone=muted`, không nhận tiêu điểm."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        self.setFont(theme.font_for(theme.TextStyle.CAPTION, self.font()))
        self.setProperty(theme.TONE_PROPERTY, "muted")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWordWrap(True)


# ---- Nền chung của bong bóng ------------------------------------------------------------------


class _ThumbTile(QLabel):
    """Một ô ảnh nhỏ vuông bo góc cắt giữa trong dải ảnh; hỗ trợ lớp phủ `+N` ở ô thứ tư."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedSize(THUMB_GRID_SIZE, THUMB_GRID_SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cover_pixmap: QPixmap | None = None
        self._extra_count = 0
        self._is_video = False
        self._fallback_label = ""
        self._file_card_name = ""
        self._rendered_key: tuple[int, int, int, float, int, int, bool, str, str] | None = None
        self._rendered_cache: QPixmap | None = None

    def has_pixmap(self) -> bool:
        return self._cover_pixmap is not None and not self._cover_pixmap.isNull()

    def is_file_card(self) -> bool:
        return bool(self._file_card_name)

    def has_extra(self) -> bool:
        return self._extra_count > 0

    def set_file_card(self, file_name: str) -> None:
        if file_name != self._file_card_name:
            self._file_card_name = file_name
            self._rendered_key = None
            self._rendered_cache = None
            if file_name:
                self.setToolTip(safe_tooltip(file_name))
            self.update()

    def set_video(self, is_video: bool) -> None:
        flag = bool(is_video)
        if flag != self._is_video:
            self._is_video = flag
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def set_fallback_label(self, label: str) -> None:
        if label != self._fallback_label:
            self._fallback_label = label
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def setPixmap(self, pixmap: QPixmap | QImage) -> None:
        pix = QPixmap.fromImage(pixmap) if isinstance(pixmap, QImage) else pixmap
        new_pix = pix if not pix.isNull() else None
        if (
            new_pix is not None
            and self._cover_pixmap is not None
            and int(new_pix.cacheKey()) == int(self._cover_pixmap.cacheKey())
        ):
            return
        self._cover_pixmap = new_pix
        if self._cover_pixmap is not None:
            self._fallback_label = ""
        self._rendered_key = None
        self._rendered_cache = None
        super().setPixmap(pix)
        self.update()

    def set_extra_count(self, count: int) -> None:
        new_count = max(0, count)
        if new_count != self._extra_count:
            self._extra_count = new_count
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        pix_key = int(self._cover_pixmap.cacheKey()) if self._cover_pixmap is not None else 0
        key = (
            pix_key,
            self.width(),
            self.height(),
            round(float(self.devicePixelRatioF()), 2),
            self._extra_count,
            t.surface.rgb(),
            self._is_video,
            self._fallback_label,
            self._file_card_name,
        )
        if self._rendered_key != key or self._rendered_cache is None:
            if self._file_card_name and self._cover_pixmap is None:
                self._rendered_cache = _render_file_card_cache(
                    self,
                    self._file_card_name,
                    radius=12.0,
                    extra_count=self._extra_count,
                )
            else:
                self._rendered_cache = _render_cover_cache(
                    self,
                    self._cover_pixmap,
                    radius=12.0,
                    extra_count=self._extra_count,
                    is_video=self._is_video,
                    fallback_label=self._fallback_label,
                )
            self._rendered_key = key
        painter = QPainter(self)
        try:
            painter.drawPixmap(0, 0, self._rendered_cache)
        finally:
            painter.end()


class _ThumbGrid(QWidget):
    """Dải ghép ảnh theo chiều ngang (tối đa 8 ô, 1–2 hàng cân đối không để trống góc, ô cuối `+N`)."""

    tile_clicked = Signal(Path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("bubbleThumbGrid")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._vbox = QVBoxLayout(self)
        self._vbox.setContentsMargins(0, 0, 0, 0)
        self._vbox.setSpacing(THUMB_GRID_GAP)
        self._row_layouts: list[QHBoxLayout] = []
        self._row_counts_cache: tuple[int, ...] = ()
        self._tiles: list[_ThumbTile] = []
        self._paths: list[Path] = []
        self._path_keys: set[str] = set()
        self._slots: set[int] = set()
        self._total = 0
        self._max_width = THUMB_GRID_DEFAULT_MAX_WIDTH

    def _clear_row_layouts(self) -> None:
        for row in self._row_layouts:
            while row.count():
                row.takeAt(0)
            self._vbox.removeItem(row)
            row.deleteLater()
        self._row_layouts.clear()

    def clear_grid(self) -> None:
        self._clear_row_layouts()
        for tile in self._tiles:
            tile.deleteLater()
        self._tiles.clear()
        self._paths.clear()
        self._path_keys.clear()
        self._slots.clear()
        self._row_counts_cache = ()
        self._total = 0
        self.setVisible(False)

    def has_path(self, path: Path) -> bool:
        return os.path.normcase(os.fspath(path)) in self._path_keys

    def has_slot(self, slot: int) -> bool:
        return slot in self._slots

    def paths(self) -> tuple[Path, ...]:
        return tuple(self._paths)

    def row_counts(self) -> tuple[int, ...]:
        return self._row_counts_cache

    def tile_at_global(self, global_pos: QPoint) -> tuple[Path, int] | None:
        """Trả về `(đường_dẫn, chỉ_số)` của ô ảnh dưới vị trí chuột toàn cục, hoặc None."""
        for idx, tile in enumerate(self._tiles):
            if (
                tile.isVisible()
                and tile.rect().contains(tile.mapFromGlobal(global_pos))
                and idx < len(self._paths)
            ):
                return (self._paths[idx], idx)
        return None

    def set_max_width(self, max_width: int) -> None:
        clamped = max(180, int(max_width))
        if abs(clamped - self._max_width) < 4:
            return
        self._max_width = clamped
        if self._tiles:
            self._relayout_tiles()

    def set_total(self, total: int) -> None:
        self._total = max(0, total)
        self._sync_extra()

    @staticmethod
    def _layout_spec(count: int, cap: int) -> tuple[tuple[int, ...], int, int]:
        """Trả về `(số_ảnh_mỗi_hàng, bề_rộng_lý_tưởng, chiều_cao_mỗi_hàng)` ưu tiên trải ngang."""
        if count <= 1:
            return ((1,), 164, 136)
        if count == 2:
            return ((2,), 332, 136)
        if count == 3:
            return ((3,), 470, 126)
        if count == 4:
            return ((4,), 580, 118)
        if count == 5:
            return ((5,), 626, 108) if cap >= 480 else ((3, 2), 450, 112)
        if count == 6:
            return ((6,), 668, 102) if cap >= 620 else ((3, 3), 470, 116)
        if count == 7:
            return ((4, 3), 580, 114)
        return ((4, 4), 580, 114)

    def _relayout_tiles(self) -> None:
        self._clear_row_layouts()
        count = len(self._tiles)
        if count == 0:
            self._row_counts_cache = ()
            return
        counts, ideal_w, ideal_h = self._layout_spec(count, self._max_width)
        self._row_counts_cache = counts
        total_w = min(ideal_w, max(180, self._max_width))
        scale = (total_w / ideal_w) if ideal_w > 0 else 1.0
        row_h = max(72, round(ideal_h * scale))
        cursor = 0
        for row_len in counts:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(THUMB_GRID_GAP)
            avail = max(row_len * 48, total_w - (row_len - 1) * THUMB_GRID_GAP)
            base_w, rem = divmod(avail, row_len)
            for j in range(row_len):
                tile = self._tiles[cursor]
                cursor += 1
                tile.setFixedSize(base_w + (1 if j < rem else 0), row_h)
                row.addWidget(tile)
            self._row_layouts.append(row)
            self._vbox.addLayout(row)
        self.updateGeometry()
        parent = self.parentWidget()
        if parent is not None:
            parent.updateGeometry()

    def add_placeholder_tile(
        self, path: Path, *, slot: int | None = None, relayout: bool = True
    ) -> _ThumbTile | None:
        """Tạo sẵn ô ảnh chờ theo đúng thứ tự (dùng khi ảnh được nạp bất đồng bộ từ `ThumbnailLoader`)."""
        if len(self._tiles) >= THUMB_GRID_MAX_TILES:
            return None
        key = os.path.normcase(os.fspath(path))
        if slot is not None:
            if slot in self._slots:
                return None
            self._slots.add(slot)
        elif key in self._path_keys:
            return None
        tile = _ThumbTile(self)
        if is_visual_media(path):
            tile.set_video(is_video_thumbnailable(path))
        else:
            tile.set_file_card(path.name)
        tile.clicked.connect(lambda p=path: self.tile_clicked.emit(p))
        self._tiles.append(tile)
        self._paths.append(path)
        self._path_keys.add(key)
        if relayout:
            self._relayout_tiles()
            self._sync_extra()
            self.setVisible(len(self._tiles) >= 2)
        return tile

    def reserve_placeholders(self, paths: Sequence[Path], total: int) -> list[tuple[int, _ThumbTile, Path]]:
        """Dựng hàng loạt toàn bộ ô chờ trong một lần relayout duy nhất để tránh giật khung."""
        self._total = max(0, total)
        created: list[tuple[int, _ThumbTile, Path]] = []
        for idx, img_path in enumerate(paths[:THUMB_GRID_MAX_TILES]):
            if idx in self._slots:
                continue
            tile = self.add_placeholder_tile(img_path, slot=idx, relayout=False)
            if tile is not None:
                created.append((idx, tile, img_path))
        if created:
            self._relayout_tiles()
            self._sync_extra()
            self.setVisible(len(self._tiles) >= 2)
        else:
            self._sync_extra()
        return created

    def slot_has_pixmap(self, slot: int) -> bool:
        return 0 <= slot < len(self._tiles) and (
            self._tiles[slot].has_pixmap() or self._tiles[slot].is_file_card()
        )

    def has_file_cards(self) -> bool:
        return any(tile.is_file_card() for tile in self._tiles)

    def tile_has_extra(self, path: Path) -> bool:
        key = os.path.normcase(os.fspath(path))
        for idx, p in enumerate(self._paths):
            if os.path.normcase(os.fspath(p)) == key and idx < len(self._tiles):
                return self._tiles[idx].has_extra()
        return False

    def mark_slot_failed(self, path: Path, *, slot: int | None = None) -> None:
        if slot is not None and 0 <= slot < len(self._tiles):
            if not self._tiles[slot].has_pixmap():
                self._tiles[slot].set_fallback_label(path.name)
            return
        key = os.path.normcase(os.fspath(path))
        for idx, p in enumerate(self._paths):
            if os.path.normcase(os.fspath(p)) == key and idx < len(self._tiles):
                if not self._tiles[idx].has_pixmap():
                    self._tiles[idx].set_fallback_label(path.name)
                return

    def set_tile_pixmap(self, pixmap: QPixmap, path: Path, *, slot: int | None = None) -> bool:
        """Gán ảnh vào ô đã dựng sẵn (không relayout, không làm nhảy chiều cao bong bóng)."""
        if pixmap.isNull():
            return False
        if slot is not None and 0 <= slot < len(self._tiles):
            self._tiles[slot].setPixmap(pixmap)
            return True
        key = os.path.normcase(os.fspath(path))
        for idx, p in enumerate(self._paths):
            if os.path.normcase(os.fspath(p)) == key and idx < len(self._tiles):
                self._tiles[idx].setPixmap(pixmap)
                return True
        return False

    def add_tile(self, pixmap: QPixmap, path: Path, *, slot: int | None = None) -> None:
        if pixmap.isNull():
            return
        if slot is not None and slot in self._slots:
            self.set_tile_pixmap(pixmap, path, slot=slot)
            return
        if len(self._tiles) >= THUMB_GRID_MAX_TILES:
            return
        tile = self.add_placeholder_tile(path, slot=slot)
        if tile is not None:
            tile.setPixmap(pixmap)

    def _sync_extra(self) -> None:
        shown = len(self._tiles)
        if shown <= 0:
            return
        last_idx = shown - 1
        extra = max(0, self._total - shown)
        for i, tile in enumerate(self._tiles):
            tile.set_extra_count(extra if i == last_idx else 0)
