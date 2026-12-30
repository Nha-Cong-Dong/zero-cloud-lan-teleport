"""Bảng thông tin và thao tác nhanh bên phải luồng trò chuyện (`DeviceInfoPanel`).

Hiển thị hồ sơ máy đang chọn (avatar, tên, trạng thái, nhãn kết nối mã hóa an toàn),
hàng 3 nút tròn thao tác nhanh (Gửi file, Tìm kiếm, Cài đặt) và các nhóm tùy chọn
đóng/mở gọn gàng dùng `HeightAnimator`, tôn trọng bảng màu sáng/tối từ `ui.theme`,
âm thanh nhẹ từ `ui.sounds` và quy chuẩn trợ năng (chữ thuần, không HTML, đủ vai).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QContextMenuEvent,
    QFont,
    QFontMetrics,
    QHideEvent,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.ui import icons, motion, texts, theme
from teleport.ui.buttons import ButtonLevels
from teleport.ui.chat_bubbles_base import paint_cover_thumb
from teleport.ui.file_preview import file_type_pixmap
from teleport.ui.shared_media_dialog import (
    SharedMediaDialog,
    collect_month_counts,
    format_count,
    photo_month_key,
)
from teleport.ui.thumbnails import (
    ThumbnailLoader,
    copy_image_to_clipboard,
    is_thumbnailable,
    is_video_thumbnailable,
)
from teleport.ui.widgets import AvatarKind, DeviceAvatar, Presence, ToggleSwitch, safe_tooltip

PANEL_WIDTH = 284
_HEADER_AVATAR = 60
_CIRCLE_SIZE = 38
_ACTION_ICON_SIZE = 18
_PILL_ICON_SIZE = 14
_ASSET_ICON_SIZE = 20
_PHOTOS_PAGE_SIZE = 24
_FILES_PAGE_SIZE = 15
_LINKS_PAGE_SIZE = 15
_SIDEBAR_MAX_PHOTOS = 96
_SIDEBAR_MAX_ROWS = 60
_PALETTE_EVENTS = (
    QEvent.Type.PaletteChange,
    QEvent.Type.ApplicationPaletteChange,
    QEvent.Type.StyleChange,
)
_ENTER_KEYS = (Qt.Key.Key_Enter, Qt.Key.Key_Return)


def _demibold(font: QFont) -> QFont:
    out = QFont(font)
    out.setWeight(QFont.Weight.DemiBold)
    return out


def _plain_label(
    text: str = "",
    parent: QWidget | None = None,
    *,
    tone: str | None = None,
    style: theme.TextStyle | None = None,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft,
    wrap: bool = True,
) -> QLabel:
    label = QLabel(text, parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    label.setAlignment(align)
    label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    if style is not None:
        label.setFont(theme.font_for(style, label.font()))
    if tone is not None:
        label.setProperty(theme.TONE_PROPERTY, tone)
    return label


class _EncryptedPill(QWidget):
    """Nhãn viên thuốc nhỏ gọn hiển thị biểu tượng ổ khóa và “Kết nối mã hóa an toàn”."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("devicePanelEncryptedPill")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 12, 4)
        layout.setSpacing(6)
        self._icon = QLabel(self)
        self._icon.setFixedSize(_PILL_ICON_SIZE, _PILL_ICON_SIZE)
        self._icon.setScaledContents(True)
        self._icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._label = _plain_label("", self, tone="muted", style=theme.TextStyle.CAPTION, wrap=False)
        layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.retranslate()

    def retranslate(self) -> None:
        t = QCoreApplication.translate
        text = t("DevicePanel", "Kết nối mã hóa an toàn")
        self._label.setText(text)
        self.setAccessibleName(text)
        self._refresh_icon()
        self.update()

    def _refresh_icon(self) -> None:
        t = theme.tokens_for(self)
        pix = icons.pixmap("lock_closed", _ASSET_ICON_SIZE, t.text_muted, self.devicePixelRatioF())
        self._icon.setPixmap(pix)

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(t.border, 1))
            painter.setBrush(t.surface_raised)
            painter.drawRoundedRect(rect, radius, radius)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if "_icon" not in self.__dict__:
            return
        if event.type() in _PALETTE_EVENTS:
            self._refresh_icon()
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


def _has_keyboard_focus(widget: QWidget) -> bool:
    return widget.hasFocus() and widget.window().testAttribute(Qt.WidgetAttribute.WA_KeyboardFocusChange)


class _CircleButton(QAbstractButton):
    """Nút tròn thao tác nhanh với icon đơn sắc và chuyển màu mượt theo hover/ấn."""

    def __init__(self, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._levels = ButtonLevels(self)
        self.setFixedSize(_CIRCLE_SIZE, _CIRCLE_SIZE)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self) -> QSize:
        return QSize(_CIRCLE_SIZE, _CIRCLE_SIZE)

    def event(self, event: QEvent) -> bool:
        levels = self.__dict__.get("_levels")
        if levels is not None:
            levels.on_event(event)
        return super().event(event)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._levels.reset()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in _ENTER_KEYS and not event.isAutoRepeat():
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        dark = theme.is_dark_palette(QApplication.palette())
        h, p = self._levels.hover, self._levels.press
        bg = theme.blend(t.surface_raised, t.selected, h)
        if p > 0:
            bg = theme.blend(bg, t.border, p * 0.65)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if _has_keyboard_focus(self):
                painter.setPen(QPen(theme.focus_ring_color(dark), 2))
            else:
                painter.setPen(QPen(t.border, 1))
            painter.setBrush(bg)
            painter.drawEllipse(rect)
            color = t.text if self.isEnabled() else t.text_muted
            pix = icons.pixmap(self._icon_name, _ASSET_ICON_SIZE, color, self.devicePixelRatioF())
            x = (self.width() - _ACTION_ICON_SIZE) / 2
            y = (self.height() - _ACTION_ICON_SIZE) / 2 + p * 0.5
            painter.drawPixmap(
                QRectF(x, y, _ACTION_ICON_SIZE, _ACTION_ICON_SIZE),
                pix,
                QRectF(0, 0, pix.width(), pix.height()),
            )
        finally:
            painter.end()


class _CircleAction(QWidget):
    """Một nút tròn kèm nhãn chú thích ngắn bên dưới."""

    clicked = Signal()

    def __init__(self, icon_name: str, object_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.button = _CircleButton(icon_name, self)
        self.button.setObjectName(object_name)
        self.button.clicked.connect(self.clicked)
        self.label = _plain_label(
            "",
            self,
            tone="muted",
            style=theme.TextStyle.CAPTION,
            align=Qt.AlignmentFlag.AlignCenter,
            wrap=True,
        )
        self.label.setVisible(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(4)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.label)

    def set_text(self, label: str, tooltip: str | None = None) -> None:
        self.label.setText(label)
        self.button.setAccessibleName(tooltip or label)
        self.button.setToolTip(safe_tooltip(tooltip or label))


class _PanelActionRow(QAbstractButton):
    """Hàng thao tác có icon đơn sắc bên trái, chữ thuần và nền hover chuyển dần."""

    def __init__(
        self,
        icon_name: str,
        object_name: str,
        parent: QWidget | None = None,
        *,
        danger: bool = False,
        file_name: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._file_name = file_name
        self._danger = danger
        self._levels = ButtonLevels(self)
        self.setObjectName(object_name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_label(self, text: str) -> None:
        self.setText(text)
        self.setAccessibleName(text)
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        metrics = QFontMetrics(self.font())
        h = max(34, metrics.height() + 14)
        w = max(120, metrics.horizontalAdvance(self.text()) + 48)
        return QSize(w, h)

    def event(self, event: QEvent) -> bool:
        levels = self.__dict__.get("_levels")
        if levels is not None:
            levels.on_event(event)
        return super().event(event)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._levels.reset()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in _ENTER_KEYS and not event.isAutoRepeat():
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        dark = theme.is_dark_palette(QApplication.palette())
        h, p = self._levels.hover, self._levels.press
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
            if h > 0.0 or p > 0.0:
                clear = QColor(t.selected)
                clear.setAlpha(0)
                bg = theme.blend(theme.blend(clear, t.selected, h), t.border, p * 0.5)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bg)
                painter.drawRoundedRect(rect, theme.RADIUS_CONTROL, theme.RADIUS_CONTROL)
            if _has_keyboard_focus(self):
                painter.setPen(QPen(theme.focus_ring_color(dark), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect, theme.RADIUS_CONTROL, theme.RADIUS_CONTROL)
            fg = t.danger if self._danger else (t.text if self.isEnabled() else t.text_muted)
            if self._file_name:
                pix = file_type_pixmap(
                    self._file_name,
                    size=20,
                    tokens=t,
                    dpr=float(self.devicePixelRatioF() or 1.0),
                )
            else:
                pix = icons.pixmap(self._icon_name, _ASSET_ICON_SIZE, fg, self.devicePixelRatioF())
            iy = (self.height() - _ACTION_ICON_SIZE) / 2
            painter.drawPixmap(
                QRectF(10.0, iy, _ACTION_ICON_SIZE, _ACTION_ICON_SIZE),
                pix,
                QRectF(0, 0, pix.width(), pix.height()),
            )
            text_x = 10.0 + _ACTION_ICON_SIZE + 10.0
            text_rect = QRectF(text_x, 0.0, max(0.0, self.width() - text_x - 8.0), float(self.height()))
            metrics = QFontMetrics(self.font())
            elided = metrics.elidedText(self.text(), Qt.TextElideMode.ElideRight, int(text_rect.width()))
            painter.setPen(fg)
            painter.drawText(
                text_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                elided,
            )
        finally:
            painter.end()


class _AccordionHeader(QAbstractButton):
    """Tiêu đề mục đóng/mở kèm mũi tên vẽ vector tối giản bên phải."""

    def __init__(self, object_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._expanded = True
        self._levels = ButtonLevels(self)
        self.setObjectName(object_name)
        self.setCheckable(True)
        self.setChecked(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFont(_demibold(theme.font_for(theme.TextStyle.CAPTION, self.font())))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        with QSignalBlocker(self):
            self.setChecked(self._expanded)
        self.update()

    def sizeHint(self) -> QSize:
        metrics = QFontMetrics(self.font())
        return QSize(140, max(32, metrics.height() + 12))

    def event(self, event: QEvent) -> bool:
        levels = self.__dict__.get("_levels")
        if levels is not None:
            levels.on_event(event)
        return super().event(event)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._levels.reset()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in _ENTER_KEYS and not event.isAutoRepeat():
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        dark = theme.is_dark_palette(QApplication.palette())
        h = self._levels.hover
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
            if h > 0.0:
                clear = QColor(t.selected)
                clear.setAlpha(0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(theme.blend(clear, t.selected, h))
                painter.drawRoundedRect(rect, theme.RADIUS_CONTROL, theme.RADIUS_CONTROL)
            if _has_keyboard_focus(self):
                painter.setPen(QPen(theme.focus_ring_color(dark), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect, theme.RADIUS_CONTROL, theme.RADIUS_CONTROL)
            painter.setFont(self.font())
            painter.setPen(t.text)
            text_rect = QRectF(10.0, 0.0, max(0.0, self.width() - 34.0), float(self.height()))
            metrics = QFontMetrics(self.font())
            elided = metrics.elidedText(self.text(), Qt.TextElideMode.ElideRight, int(text_rect.width()))
            painter.drawText(
                text_rect,
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                elided,
            )
            # Mũi tên chữ V tối giản (stroke 1.8 px) quay lên khi mở, quay xuống khi đóng.
            cx = float(self.width()) - 16.0
            cy = float(self.height()) / 2.0
            arrow = QPainterPath()
            if self._expanded:
                arrow.moveTo(cx - 4.0, cy + 2.0)
                arrow.lineTo(cx, cy - 2.0)
                arrow.lineTo(cx + 4.0, cy + 2.0)
            else:
                arrow.moveTo(cx - 4.0, cy - 2.0)
                arrow.lineTo(cx, cy + 2.0)
                arrow.lineTo(cx + 4.0, cy - 2.0)
            pen = QPen(
                t.text_muted,
                1.8,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(arrow)
        finally:
            painter.end()


class _AccordionSection(QWidget):
    """Một nhóm thao tác có tiêu đề bấm để thu gọn/mở rộng mượt bằng `HeightAnimator`."""

    toggled = Signal(bool)

    def __init__(self, object_name: str, parent: QWidget | None = None, *, expanded: bool = True) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._expanded = bool(expanded)
        self.header = _AccordionHeader(f"{object_name}Header", self)
        self.header.set_expanded(self._expanded)
        self.header.clicked.connect(self._toggle)

        self.body = QWidget(self)
        self.body.setObjectName(f"{object_name}Body")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 2, 0, 4)
        self.body_layout.setSpacing(2)
        self.body.setVisible(self._expanded)
        self._anim = motion.HeightAnimator(self.body)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.header)
        layout.addWidget(self.body)

    @property
    def expanded(self) -> bool:
        return self._expanded

    def set_title(self, title: str) -> None:
        self.header.setText(title)
        self.header.setAccessibleName(title)
        self.header.update()

    def set_expanded(self, expanded: bool, *, animate: bool = True) -> None:
        target = bool(expanded)
        if target == self._expanded:
            return
        self._expanded = target
        self.header.set_expanded(target)
        if not animate:
            self.body.setVisible(target)
            self.toggled.emit(target)
            return
        if target:
            self._anim.expand()
        else:
            self._anim.collapse()
        self.toggled.emit(target)

    def _toggle(self, _checked: bool = False) -> None:
        self.set_expanded(not self._expanded, animate=True)


class _SharedPhotoTile(QAbstractButton):
    """Ô ảnh thu nhỏ vuông bo góc (`48×48`) không hiện tên file cho thư viện ảnh đã chia sẻ."""

    TILE_SIZE = 48
    delete_requested = Signal()

    def __init__(self, path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sharedPhotoTile")
        self.path = path
        self._is_video = is_video_thumbnailable(path)
        self._pixmap: QPixmap | None = None
        self._hovered = False
        self.setFixedSize(self.TILE_SIZE, self.TILE_SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName(texts.file_label(path.name))

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap if pixmap is not None and not pixmap.isNull() else None
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(self.TILE_SIZE, self.TILE_SIZE)

    def enterEvent(self, event: object) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)  # type: ignore[arg-type]

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        menu = QMenu(self)
        menu.setObjectName("sharedPhotoContextMenu")
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        theme.style_menu(menu)
        menu.addAction(t("Chat", "Xem ảnh"), self.click)
        if is_thumbnailable(self.path):
            menu.addAction(
                icons.icon("copy", 18, tok.text, tok.text_muted),
                t("Chat", "Sao chép ảnh"),
                lambda _c=False, p=self.path: copy_image_to_clipboard(p),
            )
        menu.addSeparator()
        del_act = QAction(
            icons.icon("delete", 20, tok.danger, tok.text_muted),
            t("Chat", "Xóa ảnh"),
            menu,
        )
        del_act.triggered.connect(self.delete_requested)
        menu.addAction(del_act)
        menu.popup(event.globalPos())
        event.accept()

    def paintEvent(self, _event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        painter = QPainter(self)
        try:
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            paint_cover_thumb(
                painter,
                rect,
                self._pixmap,
                t,
                radius=10.0,
                fallback_icon="image",
                is_video=self._is_video,
            )
            if self._hovered or theme.shows_focus_ring(self):
                dark = theme.is_dark_palette(QApplication.palette())
                pen_col = theme.focus_ring_color(dark) if theme.shows_focus_ring(self) else t.accent_strong
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(pen_col, 1.5))
                painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 10.0, 10.0)
        finally:
            painter.end()


class DeviceInfoPanel(QFrame):
    """Cột thông tin & thao tác nhanh bên phải luồng trò chuyện (không trùng lặp nút bên trái)."""

    search_requested = Signal()
    retry_connect_requested = Signal()
    device_settings_requested = Signal()
    connect_ip_requested = Signal()
    clear_history_requested = Signal()
    unpair_requested = Signal()
    clipboard_toggled = Signal(bool)
    auto_accept_toggled = Signal(bool)
    floating_bubble_toggled = Signal(bool)
    device_receive_dir_requested = Signal()
    device_receive_dir_reset_requested = Signal()
    shared_photo_clicked = Signal(Path)
    shared_file_clicked = Signal(Path)
    shared_link_clicked = Signal(str)
    delete_shared_photo_requested = Signal(Path)
    delete_shared_file_requested = Signal(str, object)  # name, Path | None

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("deviceInfoPanel")
        self.setMaximumWidth(PANEL_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._key: str | None = None
        self._os_name: str | None = None
        self._custom_receive_dir: str | None = None
        self._shared_photos: list[tuple[Path, float]] = []
        self._shared_files: list[tuple[str, Path | None]] = []
        self._shared_links: list[str] = []
        self._shared_tab = "photos"
        self._shared_limit = _PHOTOS_PAGE_SIZE
        self._shared_month: tuple[int, int] | None = None
        self._pending_thumb_tiles: list[tuple[_SharedPhotoTile, Path]] = []
        self._shared_dialog: SharedMediaDialog | None = None
        self._thumbs: ThumbnailLoader | None = None

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("deviceInfoScroll")
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        inner = QWidget()
        inner.setObjectName("deviceInfoContent")
        col = QVBoxLayout(inner)
        col.setContentsMargins(theme.SPACING[2], theme.SPACING[3], theme.SPACING[2], theme.SPACING[3])
        col.setSpacing(theme.SPACING[2])

        # ---- Hồ sơ máy -------------------------------------------------------------------------
        self.avatar = DeviceAvatar(inner, diameter=_HEADER_AVATAR, presence=Presence.OFFLINE, ring="surface")
        self.name_label = _plain_label(
            "",
            inner,
            style=theme.TextStyle.SECTION,
            align=Qt.AlignmentFlag.AlignHCenter,
        )
        self.name_label.setObjectName("devicePanelName")
        self.status_label = _plain_label(
            "",
            inner,
            tone="muted",
            style=theme.TextStyle.CAPTION,
            align=Qt.AlignmentFlag.AlignHCenter,
        )
        self.status_label.setObjectName("devicePanelStatus")
        self.encrypted_pill = _EncryptedPill(inner)

        col.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignHCenter)
        col.addWidget(self.name_label)
        col.addWidget(self.status_label)
        col.addWidget(self.encrypted_pill, 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(theme.SPACING[1])

        # ---- Hàng 3 nút tròn thao tác nhanh ---------------------------------------------------
        quick_row = QHBoxLayout()
        quick_row.setContentsMargins(0, 0, 0, 0)
        quick_row.setSpacing(theme.SPACING[1])
        self.quick_search_action = _CircleAction("search", "devicePanelQuickSearch", inner)
        self.quick_retry_action = _CircleAction("arrow_clockwise", "devicePanelQuickRetry", inner)
        self.quick_settings_action = _CircleAction("settings", "devicePanelQuickSettings", inner)
        self.quick_search_action.clicked.connect(self.search_requested)
        self.quick_retry_action.clicked.connect(self.retry_connect_requested)
        self.quick_settings_action.clicked.connect(self.device_settings_requested)
        quick_row.addStretch(1)
        quick_row.addWidget(self.quick_search_action)
        quick_row.addWidget(self.quick_retry_action)
        quick_row.addWidget(self.quick_settings_action)
        quick_row.addStretch(1)
        col.addLayout(quick_row)
        col.addSpacing(theme.SPACING[1])

        # ---- Nhóm 1: Tùy chỉnh cho máy này ----------------------------------------------------
        self.prefs_section = _AccordionSection("devicePanelPrefs", inner, expanded=True)
        clip_row_w = QWidget(self.prefs_section.body)
        clip_row = QHBoxLayout(clip_row_w)
        clip_row.setContentsMargins(10, 4, 12, 4)
        clip_row.setSpacing(theme.SPACING[1])
        self.clip_switch_label = _plain_label("", clip_row_w)
        self.clipboard_switch = ToggleSwitch(clip_row_w)
        self.clipboard_switch.setObjectName("panelClipboardSwitch")
        self.clipboard_switch.toggled.connect(self.clipboard_toggled)
        clip_row.addWidget(self.clip_switch_label, 1)
        clip_row.addWidget(self.clipboard_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.prefs_section.body_layout.addWidget(clip_row_w)

        auto_row_w = QWidget(self.prefs_section.body)
        auto_row = QHBoxLayout(auto_row_w)
        auto_row.setContentsMargins(10, 4, 12, 4)
        auto_row.setSpacing(theme.SPACING[1])
        self.auto_switch_label = _plain_label("", auto_row_w)
        self.auto_accept_switch = ToggleSwitch(auto_row_w)
        self.auto_accept_switch.setObjectName("panelAutoAcceptSwitch")
        self.auto_accept_switch.toggled.connect(self.auto_accept_toggled)
        auto_row.addWidget(self.auto_switch_label, 1)
        auto_row.addWidget(self.auto_accept_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.prefs_section.body_layout.addWidget(auto_row_w)

        bubble_row_w = QWidget(self.prefs_section.body)
        bubble_row = QHBoxLayout(bubble_row_w)
        bubble_row.setContentsMargins(10, 4, 12, 4)
        bubble_row.setSpacing(theme.SPACING[1])
        self.bubble_switch_label = _plain_label("", bubble_row_w)
        self.floating_bubble_switch = ToggleSwitch(bubble_row_w)
        self.floating_bubble_switch.setObjectName("panelFloatingBubbleSwitch")
        self.floating_bubble_switch.toggled.connect(self.floating_bubble_toggled)
        bubble_row.addWidget(self.bubble_switch_label, 1)
        bubble_row.addWidget(self.floating_bubble_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.prefs_section.body_layout.addWidget(bubble_row_w)

        recv_dir_w = QWidget(self.prefs_section.body)
        recv_dir_col = QVBoxLayout(recv_dir_w)
        recv_dir_col.setContentsMargins(10, 6, 8, 4)
        recv_dir_col.setSpacing(theme.SPACING[1])
        self.receive_dir_title_label = _plain_label("", recv_dir_w)
        self.receive_dir_value_label = _plain_label(
            "",
            recv_dir_w,
            tone="muted",
            style=theme.TextStyle.CAPTION,
        )
        self.receive_dir_value_label.setObjectName("panelReceiveDirValue")
        self.receive_dir_value_label.setWordWrap(True)
        self.receive_dir_value_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        recv_dir_btns = QHBoxLayout()
        recv_dir_btns.setContentsMargins(0, 0, 0, 0)
        recv_dir_btns.setSpacing(theme.SPACING[1])
        self.receive_dir_change_btn = QPushButton("", recv_dir_w)
        self.receive_dir_change_btn.setObjectName("panelReceiveDirChangeBtn")
        self.receive_dir_change_btn.clicked.connect(self.device_receive_dir_requested)
        self.receive_dir_reset_btn = QPushButton("", recv_dir_w)
        self.receive_dir_reset_btn.setObjectName("panelReceiveDirResetBtn")
        self.receive_dir_reset_btn.clicked.connect(self.device_receive_dir_reset_requested)
        recv_dir_btns.addWidget(self.receive_dir_change_btn)
        recv_dir_btns.addWidget(self.receive_dir_reset_btn)
        recv_dir_btns.addStretch(1)
        recv_dir_col.addWidget(self.receive_dir_title_label)
        recv_dir_col.addWidget(self.receive_dir_value_label)
        recv_dir_col.addLayout(recv_dir_btns)
        self.prefs_section.body_layout.addWidget(recv_dir_w)
        col.addWidget(self.prefs_section)

        # ---- Nhóm 1b: Ảnh & file đã chia sẻ (thu gọn mặc định) ---------------------------------
        self.media_section = _AccordionSection("devicePanelMedia", inner, expanded=False)
        media_tabs_w = QWidget(self.media_section.body)
        media_tabs = QHBoxLayout(media_tabs_w)
        media_tabs.setContentsMargins(8, 2, 8, 4)
        media_tabs.setSpacing(4)
        self.media_photos_btn = QPushButton("", media_tabs_w)
        self.media_files_btn = QPushButton("", media_tabs_w)
        self.media_links_btn = QPushButton("", media_tabs_w)
        for btn, tab_key in (
            (self.media_photos_btn, "photos"),
            (self.media_files_btn, "files"),
            (self.media_links_btn, "links"),
        ):
            btn.setCheckable(True)
            btn.setProperty("bubbleAction", "true")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=tab_key: self._select_shared_tab(k))
            media_tabs.addWidget(btn, 1)
        self.media_photos_btn.setChecked(True)
        self.media_section.body_layout.addWidget(media_tabs_w)

        self.media_toolbar_w = QWidget(self.media_section.body)
        media_tb = QHBoxLayout(self.media_toolbar_w)
        media_tb.setContentsMargins(10, 0, 8, 2)
        media_tb.setSpacing(6)
        self.media_count_label = _plain_label(
            "",
            self.media_toolbar_w,
            tone="muted",
            style=theme.TextStyle.CAPTION,
        )
        self.media_count_label.setObjectName("sharedMediaCountLabel")
        media_tb.addWidget(self.media_count_label, 1)
        self.media_view_all_btn = QPushButton("", self.media_toolbar_w)
        self.media_view_all_btn.setObjectName("sharedMediaViewAllBtn")
        self.media_view_all_btn.setProperty("bubbleAction", "true")
        self.media_view_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.media_view_all_btn.setVisible(False)
        self.media_view_all_btn.clicked.connect(self.open_shared_media_dialog)
        media_tb.addWidget(self.media_view_all_btn, 0, Qt.AlignmentFlag.AlignRight)
        self.media_toolbar_w.setVisible(False)
        self.media_section.body_layout.addWidget(self.media_toolbar_w)

        self.media_month_combo = QComboBox(self.media_section.body)
        self.media_month_combo.setObjectName("sharedMediaMonthCombo")
        self.media_month_combo.setVisible(False)
        self.media_month_combo.currentIndexChanged.connect(self._on_shared_month_changed)
        month_wrap = QWidget(self.media_section.body)
        month_lay = QVBoxLayout(month_wrap)
        month_lay.setContentsMargins(8, 0, 8, 2)
        month_lay.setSpacing(0)
        month_lay.addWidget(self.media_month_combo)
        self._media_month_wrap = month_wrap
        self._media_month_wrap.setVisible(False)
        self.media_section.body_layout.addWidget(self._media_month_wrap)

        self.media_filter_edit = QLineEdit(self.media_section.body)
        self.media_filter_edit.setObjectName("sharedMediaFilterEdit")
        self.media_filter_edit.setClearButtonEnabled(True)
        self.media_filter_edit.textChanged.connect(self._on_shared_filter_changed)
        filter_wrap = QWidget(self.media_section.body)
        filter_lay = QVBoxLayout(filter_wrap)
        filter_lay.setContentsMargins(8, 0, 8, 2)
        filter_lay.setSpacing(0)
        filter_lay.addWidget(self.media_filter_edit)
        self._media_filter_wrap = filter_wrap
        self._media_filter_wrap.setVisible(False)
        self.media_section.body_layout.addWidget(self._media_filter_wrap)

        self.media_list_host = QWidget(self.media_section.body)
        self.media_list_layout = QVBoxLayout(self.media_list_host)
        self.media_list_layout.setContentsMargins(8, 2, 8, 6)
        self.media_list_layout.setSpacing(4)
        self.media_section.body_layout.addWidget(self.media_list_host)
        self.media_section.toggled.connect(self._on_media_section_toggled)
        col.addWidget(self.media_section)

        # ---- Nhóm 2: Kết nối và bảo mật --------------------------------------------------------
        self.security_section = _AccordionSection("devicePanelSecurity", inner, expanded=True)
        self.meta_label = _plain_label(
            "",
            self.security_section.body,
            tone="muted",
            style=theme.TextStyle.CAPTION,
        )
        self.meta_label.setObjectName("devicePanelMeta")
        self.meta_label.setContentsMargins(10, 4, 8, 4)
        self.meta_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.meta_label.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.security_section.body_layout.addWidget(self.meta_label)

        self.connect_ip_row = _PanelActionRow("globe", "devicePanelConnectIp", self.security_section.body)
        self.connect_ip_row.clicked.connect(self.connect_ip_requested)
        self.security_section.body_layout.addWidget(self.connect_ip_row)

        self.clear_history_row = _PanelActionRow(
            "delete", "devicePanelClearHistory", self.security_section.body
        )
        self.clear_history_row.clicked.connect(self.clear_history_requested)
        self.security_section.body_layout.addWidget(self.clear_history_row)

        self.unpair_row = _PanelActionRow(
            "link_dismiss", "devicePanelUnpair", self.security_section.body, danger=True
        )
        self.unpair_row.clicked.connect(self.unpair_requested)
        self.security_section.body_layout.addWidget(self.unpair_row)
        col.addWidget(self.security_section)

        col.addStretch(1)
        self.scroll_area.setWidget(inner)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.scroll_area)
        self._outer_layout = outer
        self._chrome_top_inset = 0

        self.retranslate()

    def set_chrome_top_inset(self, inset: int) -> None:
        """Chừa khoảng trống phía trên để cụm nút cửa sổ nổi không che đỉnh bảng thông tin."""
        value = max(0, int(inset))
        if self._chrome_top_inset != value:
            self._chrome_top_inset = value
            self._outer_layout.setContentsMargins(1, value, 0, 0)

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        return QSize(PANEL_WIDTH, base.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 0)

    def set_device(
        self,
        name: str,
        status: str,
        presence: Presence,
        *,
        key: str | None = None,
        os_name: str | None = None,
    ) -> None:
        """Cập nhật máy đang hiển thị ở bảng thông tin bên phải."""
        same = key is not None and key == self._key
        self._key = key
        self._os_name = os_name
        self.name_label.setText(name)
        self.status_label.setText(status)
        self.status_label.setVisible(bool(status))
        self.avatar.set_kind(
            AvatarKind.PHONE if (os_name or "").lower() in ("android", "ios") else AvatarKind.DESKTOP
        )
        self.avatar.set_presence(presence, animate=same)
        self._update_meta()
        self.setAccessibleName(f"{name}. {status}" if status else name)

    def set_quick_state(self, *, clipboard: bool, auto_accept: bool) -> None:
        """Đồng bộ trạng thái hai công tắc mà không phát signal ngược về controller."""
        with QSignalBlocker(self.clipboard_switch):
            self.clipboard_switch.setChecked(bool(clipboard))
        with QSignalBlocker(self.auto_accept_switch):
            self.auto_accept_switch.setChecked(bool(auto_accept))

    def set_floating_bubble(self, active: bool) -> None:
        """Đồng bộ công tắc bong bóng nổi cho thiết bị đang xem mà không phát signal."""
        with QSignalBlocker(self.floating_bubble_switch):
            self.floating_bubble_switch.setChecked(bool(active))

    def set_receive_dir(self, custom_dir: str | None) -> None:
        """Cập nhật hiển thị thư mục nhận riêng cho thiết bị đang xem (`None` = mặc định chung)."""
        cleaned = custom_dir.strip() if isinstance(custom_dir, str) else ""
        self._custom_receive_dir = cleaned or None
        self._sync_receive_dir_label()

    def _sync_receive_dir_label(self) -> None:
        t = QCoreApplication.translate
        if self._custom_receive_dir:
            self.receive_dir_value_label.setText(self._custom_receive_dir)
            self.receive_dir_value_label.setToolTip(safe_tooltip(self._custom_receive_dir))
            self.receive_dir_reset_btn.setVisible(True)
        else:
            default_txt = t("DevicePanel", "Theo mặc định chung")
            self.receive_dir_value_label.setText(default_txt)
            self.receive_dir_value_label.setToolTip("")
            self.receive_dir_reset_btn.setVisible(False)

    def set_thumbnail_loader(self, loader: ThumbnailLoader | None) -> None:
        """Gắn bộ nạp ảnh thu nhỏ nền dùng chung để hiển thị lưới ảnh gọn không hiện tên file."""
        self._thumbs = loader
        if self._shared_dialog is not None and isValid(self._shared_dialog):
            self._shared_dialog.set_thumbnail_loader(loader)
        if self._shared_photos and self._shared_tab == "photos":
            self._rebuild_shared_media()

    def _default_page_size(self) -> int:
        if self._shared_tab == "photos":
            return _PHOTOS_PAGE_SIZE
        if self._shared_tab == "files":
            return _FILES_PAGE_SIZE
        return _LINKS_PAGE_SIZE

    def _sidebar_cap(self) -> int:
        return _SIDEBAR_MAX_PHOTOS if self._shared_tab == "photos" else _SIDEBAR_MAX_ROWS

    def set_shared_items(
        self,
        *,
        photos: Sequence[Path | tuple[Path, float]],
        files: Sequence[tuple[str, Path | None]],
        links: Sequence[str],
    ) -> None:
        """Cập nhật danh sách ảnh, file và liên kết đã chia sẻ trong cuộc trò chuyện hiện tại."""
        normalized: list[tuple[Path, float]] = []
        for item in photos:
            if isinstance(item, tuple):
                normalized.append((item[0], float(item[1])))
            else:
                normalized.append((item, 0.0))
        files_list = list(files)
        links_list = list(links)
        if (
            normalized == self._shared_photos
            and files_list == self._shared_files
            and links_list == self._shared_links
        ):
            return
        self._shared_photos = normalized
        self._shared_files = files_list
        self._shared_links = links_list
        self._shared_limit = self._default_page_size()
        self._rebuild_month_combo()
        if self._shared_dialog is not None and isValid(self._shared_dialog):
            self._shared_dialog.set_items(
                photos=self._shared_photos,
                files=self._shared_files,
                links=self._shared_links,
            )
        self._rebuild_shared_media()

    def _select_shared_tab(self, tab_key: str) -> None:
        self._shared_tab = tab_key
        self._shared_limit = self._default_page_size()
        for btn, key in (
            (self.media_photos_btn, "photos"),
            (self.media_files_btn, "files"),
            (self.media_links_btn, "links"),
        ):
            btn.blockSignals(True)
            btn.setChecked(key == tab_key)
            btn.blockSignals(False)
        with QSignalBlocker(self.media_filter_edit):
            self.media_filter_edit.clear()
        self._rebuild_shared_media()

    def _rebuild_month_combo(self) -> None:
        t = QCoreApplication.translate
        months = collect_month_counts(self._shared_photos)
        prev = self._shared_month
        with QSignalBlocker(self.media_month_combo):
            self.media_month_combo.clear()
            self.media_month_combo.addItem(
                t("DevicePanel", "Tất cả tháng (%n)", None, len(self._shared_photos)),
                None,
            )
            restored_idx = 0
            for idx, ((yr, mo), cnt) in enumerate(months, start=1):
                self.media_month_combo.addItem(
                    texts.fill(
                        t("DevicePanel", "Tháng {month}/{year} (%n)", None, cnt),
                        month=str(mo),
                        year=str(yr),
                    ),
                    (yr, mo),
                )
                if prev == (yr, mo):
                    restored_idx = idx
            self.media_month_combo.setCurrentIndex(restored_idx)
            data = self.media_month_combo.currentData()
            self._shared_month = data if isinstance(data, tuple) else None

    def _on_shared_month_changed(self, _index: int) -> None:
        data = self.media_month_combo.currentData()
        self._shared_month = data if isinstance(data, tuple) else None
        self._shared_limit = _PHOTOS_PAGE_SIZE
        if self._shared_tab == "photos":
            self._rebuild_shared_media()

    def _on_shared_filter_changed(self, _text: str) -> None:
        self._shared_limit = self._default_page_size()
        if self._shared_tab in ("files", "links"):
            self._rebuild_shared_media()

    def _on_media_section_toggled(self, expanded: bool) -> None:
        if expanded:
            self._flush_pending_thumbs()

    def _flush_pending_thumbs(self) -> None:
        if not self._pending_thumb_tiles or self._thumbs is None:
            return
        pending = self._pending_thumb_tiles
        self._pending_thumb_tiles = []
        dpr = float(self.devicePixelRatioF() or 1.0)
        for tile, p in pending:
            if not isValid(tile):
                continue

            def _on_ready(pix: QPixmap | None, btn: _SharedPhotoTile = tile) -> None:
                if isValid(btn):
                    btn.set_pixmap(pix)

            self._thumbs.request(p, _on_ready, size=96, dpr=dpr)

    def _load_more_shared_items(self) -> None:
        step = self._default_page_size()
        self._shared_limit = min(self._sidebar_cap(), self._shared_limit + step)
        self._rebuild_shared_media()

    def open_shared_media_dialog(self) -> None:
        """Mở hộp thoại ảo hóa duyệt toàn bộ ảnh, file và liên kết (tối ưu cho hàng nghìn mục)."""
        if self._shared_dialog is None or not isValid(self._shared_dialog):
            dlg = SharedMediaDialog(
                self.window(),
                thumbs=self._thumbs,
                initial_tab=self._shared_tab,
            )
            dlg.photo_clicked.connect(self.shared_photo_clicked)
            dlg.file_clicked.connect(self.shared_file_clicked)
            dlg.link_clicked.connect(self.shared_link_clicked)
            dlg.delete_photo_requested.connect(self.delete_shared_photo_requested)
            dlg.delete_file_requested.connect(self.delete_shared_file_requested)
            dlg.destroyed.connect(self._on_shared_dialog_destroyed)
            self._shared_dialog = dlg
        self._shared_dialog.set_items(
            photos=self._shared_photos,
            files=self._shared_files,
            links=self._shared_links,
        )
        self._shared_dialog.select_tab(self._shared_tab)
        self._shared_dialog.show()
        self._shared_dialog.raise_()
        self._shared_dialog.activateWindow()

    def _on_shared_dialog_destroyed(self, _obj: object = None) -> None:
        self._shared_dialog = None

    def _add_shared_footer_button(self, *, shown: int, filtered_total: int, total: int) -> None:
        t = QCoreApplication.translate
        if shown >= filtered_total:
            return
        cap = self._sidebar_cap()
        btn = QPushButton(self.media_list_host)
        btn.setProperty("bubbleAction", "true")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if shown < cap:
            rest = filtered_total - shown
            btn.setObjectName("sharedMediaLoadMoreBtn")
            btn.setText(t("DevicePanel", "Xem thêm (còn %n)", None, rest))
            btn.clicked.connect(self._load_more_shared_items)
        else:
            btn.setObjectName("sharedMediaOpenGalleryBtn")
            btn.setText(t("DevicePanel", "Xem tất cả (%n)", None, total))
            btn.clicked.connect(self.open_shared_media_dialog)
        self.media_list_layout.addWidget(btn)

    def _rebuild_shared_media(self) -> None:
        t = QCoreApplication.translate
        self._pending_thumb_tiles.clear()
        while self.media_list_layout.count():
            item = self.media_list_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        if self._shared_tab == "photos":
            total = len(self._shared_photos)
            self._media_month_wrap.setVisible(self.media_month_combo.count() > 2)
            self._media_filter_wrap.setVisible(False)
            if self._shared_month is None:
                filtered_photos = self._shared_photos
            else:
                target = self._shared_month
                filtered_photos = [(p, ts) for p, ts in self._shared_photos if photo_month_key(ts) == target]
            shown_photos = filtered_photos[: self._shared_limit]
            self.media_toolbar_w.setVisible(total > 0)
            if total > 0:
                if len(shown_photos) < len(filtered_photos):
                    self.media_count_label.setText(
                        texts.fill(
                            t("DevicePanel", "{shown} / {total} ảnh"),
                            shown=format_count(len(shown_photos)),
                            total=format_count(len(filtered_photos)),
                        )
                    )
                else:
                    self.media_count_label.setText(t("DevicePanel", "%n ảnh", None, len(filtered_photos)))
                self.media_view_all_btn.setVisible(total > _PHOTOS_PAGE_SIZE)
            if not shown_photos:
                lbl = _plain_label(
                    t("DevicePanel", "Chưa có ảnh nào."),
                    self.media_list_host,
                    tone="muted",
                    style=theme.TextStyle.CAPTION,
                )
                self.media_list_layout.addWidget(lbl)
            else:
                self._populate_shared_photo_grid(shown_photos)
                self._add_shared_footer_button(
                    shown=len(shown_photos),
                    filtered_total=len(filtered_photos),
                    total=total,
                )
        elif self._shared_tab == "files":
            total = len(self._shared_files)
            self._media_month_wrap.setVisible(False)
            self._media_filter_wrap.setVisible(total > _FILES_PAGE_SIZE)
            self.media_filter_edit.setPlaceholderText(t("DevicePanel", "Tìm theo tên file…"))
            needle = self.media_filter_edit.text().strip().casefold()
            filtered_files = (
                [it for it in self._shared_files if needle in it[0].casefold()]
                if needle
                else self._shared_files
            )
            shown_files = filtered_files[: self._shared_limit]
            self.media_toolbar_w.setVisible(total > 0)
            if total > 0:
                if len(shown_files) < len(filtered_files):
                    self.media_count_label.setText(
                        texts.fill(
                            t("DevicePanel", "{shown} / {total} file"),
                            shown=format_count(len(shown_files)),
                            total=format_count(len(filtered_files)),
                        )
                    )
                else:
                    self.media_count_label.setText(t("DevicePanel", "%n file", None, len(filtered_files)))
                self.media_view_all_btn.setVisible(total > _FILES_PAGE_SIZE)
            if not shown_files:
                lbl = _plain_label(
                    t("DevicePanel", "Không tìm thấy file phù hợp.")
                    if needle
                    else t("DevicePanel", "Chưa có file nào."),
                    self.media_list_host,
                    tone="muted",
                    style=theme.TextStyle.CAPTION,
                )
                self.media_list_layout.addWidget(lbl)
            else:
                for name, path in shown_files:
                    row = _PanelActionRow(
                        "document",
                        "sharedFileRow",
                        self.media_list_host,
                        file_name=name,
                    )
                    row.set_label(texts.file_label(name))
                    if path is not None:
                        row.clicked.connect(lambda _c=False, fp=path: self.shared_file_clicked.emit(fp))
                    row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

                    def _show_file_menu(
                        pos: object,
                        btn: _PanelActionRow = row,
                        fname: str = name,
                        fpath: Path | None = path,
                    ) -> None:
                        from PySide6.QtCore import QPoint

                        if not isinstance(pos, QPoint):
                            return
                        tok = theme.tokens_for(btn)
                        menu = QMenu(btn)
                        menu.setObjectName("sharedFileContextMenu")
                        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
                        theme.style_menu(menu)
                        if fpath is not None:

                            def _open_file(_c: bool = False, p: Path = fpath) -> None:
                                self.shared_file_clicked.emit(p)

                            menu.addAction(t("Chat", "Hiện trong thư mục"), _open_file)
                            menu.addSeparator()
                        del_act = QAction(
                            icons.icon("delete", 20, tok.danger, tok.text_muted),
                            t("Chat", "Xóa file"),
                            menu,
                        )

                        def _emit_del(_c: bool = False, n: str = fname, p: Path | None = fpath) -> None:
                            self.delete_shared_file_requested.emit(n, p)

                        del_act.triggered.connect(_emit_del)
                        menu.addAction(del_act)
                        menu.popup(btn.mapToGlobal(pos))

                    row.customContextMenuRequested.connect(_show_file_menu)
                    self.media_list_layout.addWidget(row)
                self._add_shared_footer_button(
                    shown=len(shown_files),
                    filtered_total=len(filtered_files),
                    total=total,
                )
        else:
            total = len(self._shared_links)
            self._media_month_wrap.setVisible(False)
            self._media_filter_wrap.setVisible(total > _LINKS_PAGE_SIZE)
            self.media_filter_edit.setPlaceholderText(t("DevicePanel", "Tìm liên kết…"))
            needle = self.media_filter_edit.text().strip().casefold()
            filtered_links = (
                [u for u in self._shared_links if needle in u.casefold()] if needle else self._shared_links
            )
            shown_links = filtered_links[: self._shared_limit]
            self.media_toolbar_w.setVisible(total > 0)
            if total > 0:
                if len(shown_links) < len(filtered_links):
                    self.media_count_label.setText(
                        texts.fill(
                            t("DevicePanel", "{shown} / {total} liên kết"),
                            shown=format_count(len(shown_links)),
                            total=format_count(len(filtered_links)),
                        )
                    )
                else:
                    self.media_count_label.setText(t("DevicePanel", "%n liên kết", None, len(filtered_links)))
                self.media_view_all_btn.setVisible(total > _LINKS_PAGE_SIZE)
            if not shown_links:
                lbl = _plain_label(
                    t("DevicePanel", "Không tìm thấy liên kết phù hợp.")
                    if needle
                    else t("DevicePanel", "Chưa có liên kết nào."),
                    self.media_list_host,
                    tone="muted",
                    style=theme.TextStyle.CAPTION,
                )
                self.media_list_layout.addWidget(lbl)
            else:
                for url in shown_links:
                    row = _PanelActionRow("globe", "sharedLinkRow", self.media_list_host)
                    row.set_label(url)
                    row.clicked.connect(lambda _c=False, u=url: self.shared_link_clicked.emit(u))
                    self.media_list_layout.addWidget(row)
                self._add_shared_footer_button(
                    shown=len(shown_links),
                    filtered_total=len(filtered_links),
                    total=total,
                )

    @staticmethod
    def _shared_photo_month(path: Path, shared_at: float) -> tuple[int, int] | None:
        """Nhóm ảnh theo tháng gửi/nhận hợp lệ (không gọi `os.stat` đồng bộ trên luồng Qt chính)."""
        del path
        return photo_month_key(shared_at)

    def _populate_shared_photo_grid(self, items: Sequence[tuple[Path, float]]) -> None:
        """Hiển thị lưới ảnh thu nhỏ 4 cột gom theo tháng, chỉ nạp ảnh nền khi nhóm đang mở."""
        t = QCoreApplication.translate
        groups: dict[tuple[int, int] | None, list[Path]] = {}
        for p, shared_at in items:
            key = self._shared_photo_month(p, shared_at)
            groups.setdefault(key, []).append(p)

        dpr = float(self.devicePixelRatioF() or 1.0)
        expanded = self.media_section.expanded
        for ym, paths in groups.items():
            card = QFrame(self.media_list_host)
            card.setObjectName("sharedPhotoMonthCard")
            card.setProperty(theme.SURFACE_PROPERTY, "raised")
            card_lay = QVBoxLayout(card)
            card_lay.setContentsMargins(8, 8, 8, 8)
            card_lay.setSpacing(6)
            if ym is not None:
                yr, mo = ym
                heading = _plain_label(
                    texts.fill(t("DevicePanel", "Tháng {month} năm {year}"), month=str(mo), year=str(yr)),
                    card,
                    style=theme.TextStyle.CAPTION,
                )
                heading.setFont(_demibold(heading.font()))
                card_lay.addWidget(heading)
            grid_w = QWidget(card)
            grid = QGridLayout(grid_w)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(6)
            for idx, p in enumerate(paths):
                tile = _SharedPhotoTile(p, grid_w)
                tile.clicked.connect(lambda _c=False, path=p: self.shared_photo_clicked.emit(path))
                tile.delete_requested.connect(lambda path=p: self.delete_shared_photo_requested.emit(path))
                grid.addWidget(tile, idx // 4, idx % 4)
                if self._thumbs is not None:
                    if expanded:

                        def _on_ready(pix: QPixmap | None, btn: _SharedPhotoTile = tile) -> None:
                            if isValid(btn):
                                btn.set_pixmap(pix)

                        self._thumbs.request(p, _on_ready, size=96, dpr=dpr)
                    else:
                        self._pending_thumb_tiles.append((tile, p))
            card_lay.addWidget(grid_w, 0, Qt.AlignmentFlag.AlignLeft)
            self.media_list_layout.addWidget(card)

    def _update_meta(self) -> None:
        # Ẩn mã máy 8 ký tự kỹ thuật khỏi mặt tiền; chỉ hiện dòng OS phụ nếu dòng trạng thái chưa nêu OS.
        os_label = texts.os_label(self._os_name or "") or ""
        self.meta_label.setText(os_label)
        self.meta_label.setAccessibleName(os_label)
        already_in_status = bool(os_label and os_label.casefold() in self.status_label.text().casefold())
        self.meta_label.setVisible(bool(os_label) and not already_in_status)

    def retranslate(self) -> None:
        t = QCoreApplication.translate
        self.encrypted_pill.retranslate()
        self.quick_search_action.set_text(
            t("DevicePanel", "Tìm"),
            t("DevicePanel", "Tìm trong cuộc trò chuyện"),
        )
        self.quick_retry_action.set_text(
            t("DevicePanel", "Kết nối lại"),
            t("DevicePanel", "Thử kết nối lại với máy này"),
        )
        self.quick_settings_action.set_text(
            t("DevicePanel", "Cài đặt"),
            t("DevicePanel", "Cài đặt cho máy này"),
        )

        self.prefs_section.set_title(t("DevicePanel", "Tùy chỉnh cho máy này"))
        self.media_section.set_title(t("DevicePanel", "Ảnh & file đã chia sẻ"))
        self.media_photos_btn.setText(t("DevicePanel", "Ảnh"))
        self.media_files_btn.setText(t("DevicePanel", "File"))
        self.media_links_btn.setText(t("DevicePanel", "Liên kết"))
        self.media_view_all_btn.setText(t("DevicePanel", "Xem tất cả"))
        self._rebuild_month_combo()
        self._rebuild_shared_media()
        clip_text = t("DevicePanel", "Đồng bộ clipboard")
        self.clip_switch_label.setText(clip_text)
        self.clipboard_switch.setAccessibleName(clip_text)
        self.clipboard_switch.retranslate()
        auto_text = t("DevicePanel", "Tự động nhận file")
        self.auto_switch_label.setText(auto_text)
        self.auto_accept_switch.setAccessibleName(auto_text)
        self.auto_accept_switch.retranslate()
        bubble_text = t("DevicePanel", "Bong bóng nổi")
        bubble_tip = t(
            "DevicePanel",
            "Hiện bong bóng tròn nổi khi thu nhỏ hoặc ẩn cửa sổ để kéo thả file gửi nhanh cho máy này.",
        )
        self.bubble_switch_label.setText(bubble_text)
        self.bubble_switch_label.setToolTip(safe_tooltip(bubble_tip))
        self.floating_bubble_switch.setAccessibleName(bubble_text)
        self.floating_bubble_switch.setAccessibleDescription(bubble_tip)
        self.floating_bubble_switch.setToolTip(safe_tooltip(bubble_tip))
        self.floating_bubble_switch.retranslate()
        self.receive_dir_title_label.setText(t("DevicePanel", "Thư mục nhận"))
        self.receive_dir_change_btn.setText(t("DevicePanel", "Đổi…"))
        self.receive_dir_change_btn.setAccessibleName(t("DevicePanel", "Đổi thư mục nhận riêng"))
        self.receive_dir_reset_btn.setText(t("DevicePanel", "Mặc định"))
        self.receive_dir_reset_btn.setAccessibleName(t("DevicePanel", "Dùng thư mục nhận mặc định"))
        self._sync_receive_dir_label()

        self.security_section.set_title(t("DevicePanel", "Kết nối và bảo mật"))
        self._update_meta()
        self.connect_ip_row.set_label(t("DevicePanel", "Kết nối bằng IP…"))
        self.clear_history_row.set_label(t("DevicePanel", "Xóa lịch sử với máy này…"))
        self.unpair_row.set_label(t("DevicePanel", "Hủy ghép đôi…"))

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        t = theme.tokens_for(self)
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), t.surface)
            inset = 14
            if self.height() > inset * 2:
                edge = QColor(t.border)
                edge.setAlpha(155)
                pen = QPen(edge, 1.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawLine(0, inset, 0, self.height() - inset)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if "_key" not in self.__dict__:
            return
        if event.type() in _PALETTE_EVENTS:
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()
