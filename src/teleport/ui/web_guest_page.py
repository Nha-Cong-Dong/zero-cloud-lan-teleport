"""Trang Chế độ khách qua trình duyệt (Page.WEB_GUEST) cho PySide6/Qt.

Bố cục 3 cột không chặn: danh sách từng trình duyệt bên trái, khung trò chuyện
tách riêng từng thiết bị ở giữa và bảng mã QR / địa chỉ ngắn kèm PIN 6 số bên phải.
"""

from __future__ import annotations

import contextlib
import functools
import importlib.resources
import logging
import math
import os
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFont,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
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

from teleport.app.web_guest import GuestSessionInfo, WebGuestManager
from teleport.core.display import format_size
from teleport.core.doc_preview import is_readable_document
from teleport.core.qr import encode_wifi_qr
from teleport.net.web_guest import GuestScope
from teleport.paths import default_receive_dir
from teleport.ui import icons, motion, shell, sounds, texts, theme
from teleport.ui.buttons import AnimatedButton, CopiedFeedback
from teleport.ui.chat import save_clipboard_image
from teleport.ui.chat_bubbles import BubbleBar
from teleport.ui.chat_bubbles_base import (
    THUMB_GRID_MAX_TILES,
    THUMB_SINGLE_HEIGHT,
    THUMB_SINGLE_WIDTH,
    TimeSeparator,
    WrapAnywhereLabel,
    _BubbleIconAction,
    _ThumbGrid,
    _ThumbLabel,
    _ThumbTile,
    full_timestamp_text,
    needs_separator,
    separator_text,
)
from teleport.ui.chat_bubbles_items import _linkify_text
from teleport.ui.chat_chrome import AttachmentStagingTray
from teleport.ui.drop_overlay import DropOverlay
from teleport.ui.file_preview import (
    DocumentPreviewDialog,
    GroupFileItem,
    GroupFilesDialog,
    file_type_pixmap,
)
from teleport.ui.illustrations import Illustration, Scene
from teleport.ui.sounds import SoundCue
from teleport.ui.thumbnails import (
    QuickPreviewDialog,
    ThumbnailLoader,
    is_video_thumbnailable,
    is_visual_media,
)
from teleport.ui.widgets import (
    AvatarKind,
    BadgeTone,
    BubbleEmphasis,
    BubbleRow,
    ChatBubble,
    ChatInputEdit,
    DeviceAvatar,
    Direction,
    IconButton,
    InfoBar,
    InfoLevel,
    PageHeader,
    Presence,
    StatusBadge,
    ToggleSwitch,
    paint_avatar,
    safe_tooltip,
)

if TYPE_CHECKING:
    from teleport.app.node import Node
    from teleport.ui.bridge import NodeHost


@functools.lru_cache(maxsize=1)
def _load_web_font_bytes() -> bytes | None:
    """Đọc tệp font tiêu đề Bricolage Grotesque đóng gói trong `teleport.ui.assets.fonts` để phục vụ Web."""
    try:
        ref = importlib.resources.files("teleport.ui").joinpath("assets/fonts/BricolageGrotesque.ttf")
        return ref.read_bytes()
    except OSError:
        return None


def qr_matrix_to_pixmap(matrix: list[list[bool]], module_size: int = 6, border: int = 4) -> QPixmap:
    """Chuyển đổi ma trận QR boolean sang QPixmap để hiển thị trong giao diện Qt."""
    size = len(matrix)
    full_size = (size + 2 * border) * module_size
    img = QImage(full_size, full_size, QImage.Format.Format_RGB32)
    tok = theme.tokens(dark=False)
    img.fill(tok.surface_raised)
    painter = QPainter(img)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(tok.text))
    for r in range(size):
        for c in range(size):
            if matrix[r][c]:
                painter.drawRect(
                    (c + border) * module_size,
                    (r + border) * module_size,
                    module_size,
                    module_size,
                )
    painter.end()
    return QPixmap.fromImage(img)


def _guest_appearance(node: Node) -> tuple[str, str]:
    settings_obj = getattr(node, "_settings", None)
    ui_theme = getattr(settings_obj, "theme", None) or theme.current_mode().setting_value or "system"
    ui_accent = getattr(settings_obj, "accent", None) or theme.current_accent()
    return ui_theme, ui_accent


def _format_pin(pin: str) -> str:
    clean = pin.strip()
    if len(clean) == 6 and clean.isdigit():
        return f"{clean[:3]} {clean[3:]}"
    return clean


log = logging.getLogger(__name__)
file_dialog_factory: Callable[[QWidget | None], QFileDialog] = QFileDialog

_RECEIVED_GROUP_WINDOW = 30.0
_SHARED_GROUP_WINDOW = 5.0
_GROUP_MIN_ITEMS = 2
_DONE_SOUND_INTERVAL = 1.5


class _HoverActionRow(QWidget):
    """Hàng bong bóng tin nhắn: ẩn nút sao chép khi nghỉ, hiện khi di chuột hoặc đang báo “Đã chép”."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._action_btn: QWidget | None = None
        self._hovered = False
        self._pinned = False

    def bind_action(self, btn: QWidget) -> None:
        self._action_btn = btn
        pol = btn.sizePolicy()
        pol.setRetainSizeWhenHidden(True)
        btn.setSizePolicy(pol)
        btn.setVisible(False)

    def set_pinned(self, pinned: bool) -> None:
        self._pinned = bool(pinned)
        self._sync_action_visibility()

    def _sync_action_visibility(self) -> None:
        if self._action_btn is not None:
            self._action_btn.setVisible(self._hovered or self._pinned)

    def enterEvent(self, event: object) -> None:
        self._hovered = True
        self._sync_action_visibility()
        super().enterEvent(event)  # type: ignore[arg-type]

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._sync_action_visibility()
        super().leaveEvent(event)


class _InnerScrollArea(QScrollArea):
    """Vùng cuộn con cho danh sách mở rộng; giữ lăn chuột bên trong, không cuộn lây ra khung chat."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; }")

    def wheelEvent(self, event: QWheelEvent) -> None:
        super().wheelEvent(event)
        event.accept()


class _ElidedLabel(QLabel):
    """Nhãn một dòng tự cắt gọn giữa (`ElideMiddle`), không xuống dòng khi tên có dấu cách."""

    def __init__(
        self,
        text: str = "",
        parent: QWidget | None = None,
        *,
        max_hint_width: int = 280,
        muted: bool = False,
        inverted: bool = False,
    ) -> None:
        super().__init__(text, parent)
        self._max_hint_width = max(80, int(max_hint_width))
        self._muted = bool(muted)
        self._inverted = bool(inverted)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        adv = self.fontMetrics().horizontalAdvance(self.text()) + 4
        return QSize(min(max(48, adv), self._max_hint_width), base.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(48, super().sizeHint().height())

    def paintEvent(self, _event: QPaintEvent) -> None:
        tok = theme.tokens_for(self)
        painter = QPainter(self)
        try:
            painter.setFont(self.font())
            if self._inverted:
                pen_col = QColor(tok.surface)
                if self._muted:
                    pen_col.setAlpha(186)
            else:
                pen_col = tok.text_muted if self._muted else tok.text
            painter.setPen(pen_col)
            text = self.fontMetrics().elidedText(
                self.text(), Qt.TextElideMode.ElideMiddle, max(0, self.width())
            )
            painter.drawText(
                self.rect(),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                text,
            )
        finally:
            painter.end()


class _WebGuestCardBubble(ChatBubble):
    """Bong bóng chat Web Guest dùng chung hình dáng, ảnh không viền và nút tròn bên ngoài của Peer Chat."""

    clicked = Signal()

    def __init__(
        self,
        direction: Direction,
        parent: QWidget | None = None,
        *,
        borderless: bool = False,
        emphasis: BubbleEmphasis = BubbleEmphasis.NONE,
    ) -> None:
        super().__init__(direction, parent, emphasis=emphasis)
        self._borderless = bool(borderless)
        self._clickable = False
        self._photo_label: _ThumbLabel | None = None
        self._photo_grid: _ThumbGrid | None = None
        if self._borderless:
            self.body().setContentsMargins(0, 0, 0, 0)
            self.body().setSpacing(0)

    def set_clickable(self, enabled: bool) -> None:
        self._clickable = bool(enabled)
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._clickable else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            self._clickable
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _draws_card_frame(self) -> bool:
        return not self._borderless

    def is_warm_mono_out(self) -> bool:
        return (
            self.direction is Direction.OUT
            and self.emphasis is not BubbleEmphasis.DANGER
            and theme.is_dark_palette(QGuiApplication.palette())
            and theme.current_accent() == "graphite"
        )

    def _bubble_fill(self, t: theme.Tokens) -> QColor:
        if self.is_warm_mono_out():
            return t.text
        return super()._bubble_fill(t)

    def bind_media(
        self,
        *,
        photo_label: _ThumbLabel | None = None,
        photo_grid: _ThumbGrid | None = None,
    ) -> None:
        self._photo_label = photo_label
        self._photo_grid = photo_grid

    def set_available_card_width(self, card_width: int) -> None:
        margins = self.body().contentsMargins()
        inner_w = max(180, int(card_width) - margins.left() - margins.right())
        if self._photo_grid is not None:
            self._photo_grid.set_max_width(inner_w)
        if self._photo_label is not None:
            w = min(THUMB_SINGLE_WIDTH, inner_w)
            h = max(100, round(w * THUMB_SINGLE_HEIGHT / THUMB_SINGLE_WIDTH))
            if self._photo_label.width() != w or self._photo_label.height() != h:
                self._photo_label.setFixedSize(w, h)

    def set_side_buttons(self, buttons: Sequence[QWidget]) -> None:
        if not buttons:
            return
        bar = QWidget(self)
        bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for btn in buttons:
            btn.setParent(bar)
            btn.setVisible(True)
            lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.set_side_actions(bar)


def _plain_label(text: str = "", parent: QWidget | None = None, *, object_name: str = "") -> QLabel:
    label = QLabel(text, parent)
    if object_name:
        label.setObjectName(object_name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _safe_path_size(path: Path) -> int:
    try:
        if path.is_file():
            return path.stat().st_size
    except OSError:
        return 0
    return 0


class _SidebarFrame(QFrame):
    """Khung cột trái ưu tiên độ rộng cấu hình nhưng vẫn cho phép cửa sổ thu hẹp."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preferred_width = 340
        self.setMinimumWidth(160)
        self.setMaximumWidth(340)

    def set_preferred_width(self, width: int) -> None:
        if self._preferred_width == width:
            return
        self._preferred_width = width
        self.setMinimumWidth(min(160, width))
        self.setMaximumWidth(width)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        return QSize(self._preferred_width, base.height())

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        return QSize(160, base.height())


_PEER_FLASH_DURATION_S = 1.8
_PEER_FLASH_PULSES = 2
_PEER_FLASH_TICK_MS = 33
_TEXT_SOUND_MIN_INTERVAL_S = 0.5


class _PeerItemButton(QPushButton):
    """Nút thiết bị cột trái có avatar tròn, chấm trạng thái và hai dòng chữ đồng bộ MainWindow."""

    def __init__(
        self,
        *,
        title: str,
        subtitle: str,
        online: bool,
        selected: bool,
        unread: int = 0,
        flash_level: float = 0.0,
        parent: QWidget | None = None,
    ) -> None:
        text = f"{title} ({unread})\n{subtitle}" if unread > 0 else f"{title}\n{subtitle}"
        super().__init__(text, parent)
        self._title = title
        self._subtitle = subtitle
        self._online = online
        self._selected = selected
        self._unread = max(0, int(unread))
        self._flash_level = max(0.0, min(1.0, float(flash_level)))
        self.setObjectName("webGuestPeerItemBtn")
        self.setMinimumHeight(56)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    @property
    def unread_count(self) -> int:
        """Số tin nhắn chưa đọc hiện trên thẻ thiết bị."""
        return self._unread

    @property
    def flash_level(self) -> float:
        """Cường độ hiệu ứng nhấp nháy báo tin mới hiện tại (`0.0..1.0`)."""
        return self._flash_level

    def set_flash_level(self, level: float) -> None:
        """Cập nhật cường độ nhấp nháy báo tin mới (`0.0..1.0`)."""
        clamped = max(0.0, min(1.0, float(level)))
        if abs(clamped - self._flash_level) < 0.005:
            return
        self._flash_level = clamped
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        tok = theme.tokens_for(self)
        hovered = self.underMouse() and not self._selected
        if self._selected:
            bg = QColor(tok.selected)
            border = QColor(Qt.GlobalColor.transparent)
        elif hovered:
            bg = theme.blend(tok.sidebar, tok.selected, 0.55)
            border = QColor(Qt.GlobalColor.transparent)
        else:
            bg = QColor(Qt.GlobalColor.transparent)
            border = QColor(Qt.GlobalColor.transparent)

        ring = bg if bg.alpha() > 0 else QColor(tok.sidebar)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            path = QPainterPath()
            path.addRoundedRect(rect, 10.0, 10.0)
            if bg.alpha() > 0:
                painter.fillPath(path, bg)
            if self._flash_level > 0.0:
                flash_fill = QColor(tok.accent_strong)
                flash_fill.setAlpha(int(46 * self._flash_level))
                painter.fillPath(path, flash_fill)
                painter.setPen(QPen(QColor(tok.accent_strong), 1.0 + 1.2 * self._flash_level))
                painter.drawPath(path)
            elif border.alpha() > 0:
                painter.setPen(QPen(border, 1.0))
                painter.drawPath(path)

            av_size = 36.0
            av_x = 12.0
            av_y = (self.height() - av_size) / 2.0
            paint_avatar(
                painter,
                QRectF(av_x, av_y, av_size, av_size),
                kind=AvatarKind.DESKTOP,
                presence=Presence.ONLINE if self._online else Presence.OFFLINE,
                emphasis=False,
                ring=ring,
                tokens=tok,
                dpr=self.devicePixelRatioF(),
            )

            badge_font = theme.font_for(theme.TextStyle.CAPTION, self.font())
            badge_font.setBold(True)
            pill_w = 0.0
            pill_h = 20.0
            badge_txt = ""
            if self._unread > 0:
                badge_txt = "99+" if self._unread > 99 else str(self._unread)
                painter.setFont(badge_font)
                pill_w = max(20.0, float(painter.fontMetrics().horizontalAdvance(badge_txt) + 12))
                badge_reserve = pill_w + 8.0
            elif self._flash_level > 0.0:
                badge_reserve = 20.0
            else:
                badge_reserve = 0.0

            text_x = av_x + av_size + 12.0
            text_w = max(24.0, self.width() - text_x - 12.0 - badge_reserve)
            title_font = theme.font_for(theme.TextStyle.BODY, self.font())
            title_font.setBold(True)
            sub_font = theme.font_for(theme.TextStyle.CAPTION, self.font())

            title_col = QColor(tok.text)
            sub_col = QColor(tok.text_muted)

            painter.setFont(title_font)
            fm_t = painter.fontMetrics()
            elided_t = fm_t.elidedText(self._title, Qt.TextElideMode.ElideRight, int(text_w))

            painter.setFont(sub_font)
            fm_s = painter.fontMetrics()
            elided_s = fm_s.elidedText(self._subtitle, Qt.TextElideMode.ElideRight, int(text_w))

            total_h = fm_t.height() + 2 + fm_s.height()
            top_y = max(6.0, (self.height() - total_h) / 2.0)

            painter.setFont(title_font)
            painter.setPen(title_col)
            painter.drawText(
                QRectF(text_x, top_y, text_w, float(fm_t.height())),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided_t,
            )

            painter.setFont(sub_font)
            painter.setPen(sub_col)
            painter.drawText(
                QRectF(text_x, top_y + fm_t.height() + 2.0, text_w, float(fm_s.height())),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided_s,
            )

            if self._unread > 0:
                pill_x = self.width() - 12.0 - pill_w
                pill_y = (self.height() - pill_h) / 2.0
                pill_rect = QRectF(pill_x, pill_y, pill_w, pill_h)
                if self._flash_level > 0.0:
                    grow = 4.0 * (1.0 - self._flash_level)
                    halo_rect = pill_rect.adjusted(-grow, -grow, grow, grow)
                    halo_col = QColor(tok.danger)
                    halo_col.setAlpha(int(95 * self._flash_level))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(halo_col)
                    painter.drawRoundedRect(
                        halo_rect,
                        (pill_h + 2.0 * grow) / 2.0,
                        (pill_h + 2.0 * grow) / 2.0,
                    )
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(tok.danger))
                painter.drawRoundedRect(pill_rect, pill_h / 2.0, pill_h / 2.0)
                painter.setFont(badge_font)
                painter.setPen(QColor(tok.danger_bg))
                painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, badge_txt)
            elif self._flash_level > 0.0:
                dot_cx = self.width() - 18.0
                dot_cy = self.height() / 2.0
                halo_r = 4.0 + 5.0 * (1.0 - self._flash_level)
                halo_col = QColor(tok.danger)
                halo_col.setAlpha(int(120 * self._flash_level))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo_col)
                painter.drawEllipse(QRectF(dot_cx - halo_r, dot_cy - halo_r, halo_r * 2.0, halo_r * 2.0))
                painter.setBrush(QColor(tok.danger))
                painter.drawEllipse(QRectF(dot_cx - 4.0, dot_cy - 4.0, 8.0, 8.0))
        finally:
            painter.end()


class WebGuestPage(QWidget):
    """Trang Chế độ khách không chặn (`Page.WEB_GUEST`): giữ phiên khi quay về HOME, hỗ trợ
    kéo thả tệp/thư mục chia sẻ, mở nhanh tệp nhận và trao đổi văn bản 2 chiều."""

    upload_progress = Signal(str, int, int)  # name, current, total
    upload_completed = Signal(str, int, str)  # name, size, path
    session_started = Signal(object, object)  # GuestSessionInfo, list[tuple[str, Path, bool]]
    session_failed = Signal(str)  # error text
    session_ended = Signal()
    text_received = Signal(str)
    clients_changed = Signal(int)
    peers_changed = Signal(object)  # list[dict[str, Any]]
    peer_text_received = Signal(str, str, str)  # peer_id, peer_name, text
    peer_upload_completed = Signal(str, str, str, int, str)  # peer_id, peer_name, name, size, path
    peer_upload_aborted = Signal(str, str, str)  # peer_id, filename, reason
    upload_requested = Signal(str, str, str, str, int)  # upload_id, peer_id, peer_name, filename, size
    interfaces_loaded = Signal(object)  # list[tuple[str, str]]
    session_info_updated = Signal(object)  # GuestSessionInfo
    folder_stats_ready = Signal(str, int, int)  # path_str, file_count, total_bytes
    download_started = Signal(str, str, str, int)  # file_id, filename, peer_id, total
    download_progressed = Signal(str, str, int, int)  # file_id, peer_id, sent, total
    download_completed = Signal(str, str, str, int)  # file_id, filename, peer_id, sent
    session_extended_remotely = Signal(object)  # float | None (remaining seconds)
    clipboard_picker_requested = Signal()  # mở hộp chọn nội dung từ clipboard vào luồng Web khách

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("webGuestPage")
        self.setAcceptDrops(True)

        self._host: NodeHost | None = None
        self._session_info: GuestSessionInfo | None = None
        self._session_seq = 0
        self._session_active = False
        self._connected_clients = 0
        self._shared_seq = 0
        self._shared_batch_seq = 0
        self._shared_entries: dict[str, tuple[Path, str | None]] = {}
        self._shared_entry_fids: dict[str, str] = {}
        self._staged_by_peer: dict[str, list[Path]] = {}
        self._received_entries: list[tuple[str, int, Path]] = []
        self._text_entries: list[tuple[bool, str]] = []
        self._peers: list[dict[str, Any]] = []
        self._peer_info_map: dict[str, dict[str, Any]] = {}
        self._selected_peer_id: str | None = None
        self._peer_timelines: dict[str, list[tuple[str, Any]]] = {}
        self._peer_unread: dict[str, int] = {}
        self._peer_receive_dirs: dict[str, Path] = {}
        self._pending_uploads: dict[str, dict[str, Any]] = {}
        self._dialogs: list[QFileDialog] = []
        self._qr_zoom_dialog: QDialog | None = None
        self._group_list_dialog: QDialog | None = None
        self._active_uploads: dict[str, tuple[int, int]] = {}
        self._upload_started_at: dict[str, tuple[float, int]] = {}
        self._active_downloads: dict[str, tuple[str, int, int]] = {}
        self._download_counts: dict[str, int] = {}
        self._last_done_sound_at: float = 0.0
        self._last_text_sound_at: float = 0.0
        self._peer_flash_until: dict[str, float] = {}
        self._peer_flash_timer = QTimer(self)
        self._peer_flash_timer.setInterval(_PEER_FLASH_TICK_MS)
        self._peer_flash_timer.timeout.connect(self._tick_peer_flash)
        self._thumbs = ThumbnailLoader(self)
        self._preview_dialog: QuickPreviewDialog | None = None
        self._doc_preview_dialog: DocumentPreviewDialog | None = None
        self._progress_display = 0.0
        self._last_progress_percent = -1
        self._raw_qr_pixmap: QPixmap | None = None
        self._last_bubble_max_w: int = 0
        self._compact_layout: bool | None = None
        self._right_panel_user_hidden: bool = False
        self._preferred_ip: str | None = None
        self._interfaces: list[tuple[str, str]] = []
        self._session_expires_mono: float | None = None
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._tick_countdown)
        self._folder_stats: dict[Path, tuple[int, int]] = {}
        self._folder_scanning: set[Path] = set()

        self.header = PageHeader("", self)

        body = QWidget(self)
        body.setObjectName("webGuestTwoColBody")
        two_col = QHBoxLayout(body)
        two_col.setContentsMargins(0, 0, 0, 0)
        two_col.setSpacing(0)

        # ---- Cột trái: Danh sách thiết bị trình duyệt tách riêng ------------------------------
        self.left_panel = _SidebarFrame(body)
        self.left_panel.setObjectName("webGuestLeftPanel")
        self.left_panel.setProperty(theme.SURFACE_PROPERTY, "sidebar")
        left_col = QVBoxLayout(self.left_panel)
        left_col.setContentsMargins(theme.SPACING[3], theme.SPACING[3], theme.SPACING[3], theme.SPACING[3])
        left_col.setSpacing(theme.SPACING[2])

        self.peers_title_label = _plain_label("", self.left_panel, object_name="webGuestPeersTitle")
        peers_title_font = theme.font_for(theme.TextStyle.CAPTION, self.peers_title_label.font())
        peers_title_font.setWeight(QFont.Weight.DemiBold)
        self.peers_title_label.setFont(peers_title_font)
        self.peers_title_label.setProperty(theme.TONE_PROPERTY, "muted")
        left_col.addWidget(self.peers_title_label)

        self.peers_scroll = QScrollArea(self.left_panel)
        self.peers_scroll.setObjectName("webGuestPeersScroll")
        self.peers_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.peers_scroll.setWidgetResizable(True)
        self.peers_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.peers_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.peers_scroll.setAutoFillBackground(False)
        self.peers_scroll.viewport().setAutoFillBackground(False)

        peers_body = QWidget()
        peers_body.setObjectName("webGuestPeersBody")
        peers_body.setAutoFillBackground(False)
        peers_body_col = QVBoxLayout(peers_body)
        peers_body_col.setContentsMargins(0, 0, 0, 0)
        peers_body_col.setSpacing(theme.SPACING[1])

        self.peers_empty_label = _plain_label("", peers_body, object_name="webGuestPeersEmpty")
        self.peers_empty_label.setProperty(theme.TONE_PROPERTY, "muted")
        peers_body_col.addWidget(self.peers_empty_label)

        self.peer_list_widget = QWidget(peers_body)
        self.peer_list_widget.setObjectName("webGuestPeerList")
        self.peer_items_layout = QVBoxLayout(self.peer_list_widget)
        self.peer_items_layout.setContentsMargins(0, 0, 0, 0)
        self.peer_items_layout.setSpacing(6)
        peers_body_col.addWidget(self.peer_list_widget)
        peers_body_col.addStretch(1)
        self.peers_scroll.setWidget(peers_body)
        left_col.addWidget(self.peers_scroll, 1)
        two_col.addWidget(self.left_panel)

        # ---- Cột giữa: Khung chat riêng cho thiết bị đang chọn --------------------------------
        chat_pane = QFrame(body)
        self._chat_pane = chat_pane
        chat_pane.setObjectName("webGuestChatPane")
        chat_pane.setProperty(theme.SURFACE_PROPERTY, "surface")
        chat_pane.setMinimumWidth(0)
        self.info_bar = InfoBar(chat_pane, floating=True)
        self.info_bar.setObjectName("webGuestInfo")
        self.info_bar.set_reposition_callback(self._position_info_bar)
        chat_col = QVBoxLayout(chat_pane)
        chat_col.setContentsMargins(0, 0, 0, 0)
        chat_col.setSpacing(0)

        self.chat_header = QFrame(chat_pane)
        self.chat_header.setObjectName("webGuestChatHeader")
        self.chat_header.setMinimumHeight(64)
        chat_hdr_row = QHBoxLayout(self.chat_header)
        chat_hdr_row.setContentsMargins(20, 14, 20, 14)
        chat_hdr_row.setSpacing(12)
        self._chat_header_layout = chat_hdr_row
        self.chat_peer_avatar = DeviceAvatar(
            self.chat_header,
            diameter=36,
            kind=AvatarKind.DESKTOP,
            presence=Presence.ONLINE,
            emphasis=False,
            ring="surface",
        )
        self.chat_peer_avatar.setObjectName("webGuestChatPeerAvatar")
        self.chat_peer_avatar.setVisible(False)
        chat_hdr_row.addWidget(self.chat_peer_avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        chat_hdr_meta = QVBoxLayout()
        chat_hdr_meta.setSpacing(2)
        self.chat_peer_title = _plain_label("", self.chat_header, object_name="webGuestChatPeerTitle")
        chat_peer_font = theme.font_for(theme.TextStyle.SECTION, self.chat_peer_title.font())
        self.chat_peer_title.setFont(chat_peer_font)
        self.chat_peer_sub = _plain_label("", self.chat_header, object_name="webGuestChatPeerSub")
        self.chat_peer_sub.setProperty(theme.TONE_PROPERTY, "muted")
        chat_hdr_meta.addWidget(self.chat_peer_title)
        chat_hdr_meta.addWidget(self.chat_peer_sub)
        chat_hdr_row.addLayout(chat_hdr_meta, 1)
        self.right_panel_toggle_btn = IconButton(
            "info",
            QCoreApplication.translate("WebGuest", "Hiện/ẩn bảng mã QR"),
            self.chat_header,
            show_text=False,
        )
        self.right_panel_toggle_btn.setObjectName("webGuestRightPanelToggleBtn")
        self.right_panel_toggle_btn.setCheckable(True)
        self.right_panel_toggle_btn.setChecked(True)
        self.right_panel_toggle_btn.clicked.connect(self._toggle_right_panel)
        self.right_panel_toggle_btn.setVisible(False)
        chat_hdr_row.addWidget(self.right_panel_toggle_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        chat_col.addWidget(self.chat_header)

        self.chat_scroll = QScrollArea(chat_pane)
        self.chat_scroll.setObjectName("webGuestChatScroll")
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chat_scroll.setAutoFillBackground(False)
        self.chat_scroll.viewport().setAutoFillBackground(False)

        chat_body = QWidget()
        chat_body.setObjectName("webGuestChatBody")
        chat_body.setAutoFillBackground(False)
        chat_body.setMinimumWidth(0)
        chat_body_layout = QVBoxLayout(chat_body)
        chat_body_layout.setContentsMargins(
            theme.SPACING[3], theme.SPACING[2], theme.SPACING[3], theme.SPACING[2]
        )
        chat_body_layout.setSpacing(theme.SPACING[1])

        self.chat_empty_container = QWidget(chat_body)
        self.chat_empty_container.setObjectName("webGuestChatEmptyContainer")
        self.chat_empty_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        empty_box = QVBoxLayout(self.chat_empty_container)
        empty_box.setContentsMargins(theme.SPACING[3], theme.SPACING[4], theme.SPACING[3], theme.SPACING[4])
        empty_box.setSpacing(theme.SPACING[2])
        empty_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chat_empty_illustration = Illustration(Scene.WEB_GUEST, self.chat_empty_container)
        self.chat_empty_illustration.setObjectName("webGuestChatEmptyIllustration")
        empty_box.addWidget(self.chat_empty_illustration, 0, Qt.AlignmentFlag.AlignHCenter)
        self.chat_empty_label = _plain_label("", self.chat_empty_container, object_name="webGuestChatEmpty")
        self.chat_empty_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.chat_empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_box.addWidget(self.chat_empty_label, 0, Qt.AlignmentFlag.AlignHCenter)
        chat_body_layout.addWidget(self.chat_empty_container, 1)

        self.chat_list_widget = QWidget(chat_body)
        self.chat_list_widget.setObjectName("webGuestChatList")
        self.chat_list_widget.setMinimumWidth(0)
        self.chat_items_layout = QVBoxLayout(self.chat_list_widget)
        self.chat_items_layout.setContentsMargins(0, 0, 0, 0)
        self.chat_items_layout.setSpacing(theme.SPACING[1])
        chat_body_layout.addWidget(self.chat_list_widget)

        self._chat_bottom_spacer = QWidget(chat_body)
        self._chat_bottom_spacer.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        self._chat_bottom_spacer.setVisible(False)
        chat_body_layout.addWidget(self._chat_bottom_spacer, 1)
        self.chat_scroll.setWidget(chat_body)
        chat_col.addWidget(self.chat_scroll, 1)

        # Bí danh giữ tương thích cho các phép tìm kiếm nút con trong test
        self.shared_list_widget = self.chat_list_widget
        self.received_list_widget = self.chat_list_widget
        self.text_list_widget = self.chat_list_widget

        self.progress_container = QWidget(chat_pane)
        prog_box = QVBoxLayout(self.progress_container)
        prog_box.setContentsMargins(theme.SPACING[3], theme.SPACING[1], theme.SPACING[3], theme.SPACING[1])
        prog_box.setSpacing(4)
        self.progress_label = _plain_label("", self.progress_container)
        self.progress_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.progress_bar = BubbleBar(self.progress_container)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.display_fraction = lambda: self._progress_display
        prog_box.addWidget(self.progress_label)
        prog_box.addWidget(self.progress_bar)
        self.progress_container.setVisible(False)
        chat_col.addWidget(self.progress_container)

        self.composer = QFrame(chat_pane)
        self.composer.setObjectName("webGuestComposer")
        comp_outer = QVBoxLayout(self.composer)
        comp_outer.setContentsMargins(20, 10, 20, 12)
        comp_outer.setSpacing(6)
        self._composer_outer = comp_outer

        self.staging_tray = AttachmentStagingTray(self.composer)
        self.staging_tray.set_thumbnail_loader(self._thumbs)
        self.staging_tray.add_clicked.connect(self._choose_files)
        self.staging_tray.remove_clicked.connect(self.remove_staged_path)
        comp_outer.addWidget(self.staging_tray)

        comp_row = QHBoxLayout()
        comp_row.setContentsMargins(0, 0, 0, 0)
        comp_row.setSpacing(10)
        self._composer_layout = comp_row

        self.add_file_btn = IconButton(
            "attach",
            QCoreApplication.translate("WebGuest", "Chọn file chia sẻ qua trình duyệt"),
            self.composer,
            show_text=False,
        )
        self.add_file_btn.setObjectName("webGuestAddFileBtn")
        self.add_file_btn.clicked.connect(self._choose_files)
        self.add_folder_btn = IconButton(
            "folder",
            QCoreApplication.translate("WebGuest", "Chọn thư mục chia sẻ qua trình duyệt"),
            self.composer,
            show_text=False,
        )
        self.add_folder_btn.setObjectName("webGuestAddFolderBtn")
        self.add_folder_btn.clicked.connect(self._choose_folder)
        self.paste_clip_btn = IconButton(
            "clipboard_paste",
            QCoreApplication.translate("WebGuest", "Dán hoặc chọn từ clipboard"),
            self.composer,
            show_text=False,
        )
        self.paste_clip_btn.setObjectName("webGuestPasteClipBtn")
        self.paste_clip_btn.clicked.connect(self._open_clipboard_menu)
        self._clip_menu: QMenu | None = None
        self.text_input = ChatInputEdit(self.composer)
        self.text_input.setObjectName("webGuestTextInput")
        self.text_input.setMinimumWidth(60)
        self.text_input.set_paste_handler(self._handle_mime_paste)
        self.text_input.installEventFilter(self)
        self.text_input.returnPressed.connect(self._send_text)
        self.text_input.height_changed.connect(self._on_composer_height_changed)
        self.send_text_btn = AnimatedButton("", self.composer, primary=True)
        self.send_text_btn.setObjectName("webGuestSendTextBtn")
        self.send_text_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.send_text_btn.clicked.connect(self._send_text)
        comp_row.addWidget(self.add_file_btn, 0, Qt.AlignmentFlag.AlignBottom)
        comp_row.addWidget(self.add_folder_btn, 0, Qt.AlignmentFlag.AlignBottom)
        comp_row.addWidget(self.paste_clip_btn, 0, Qt.AlignmentFlag.AlignBottom)
        comp_row.addWidget(self.text_input, 1, Qt.AlignmentFlag.AlignBottom)
        comp_row.addWidget(self.send_text_btn, 0, Qt.AlignmentFlag.AlignBottom)
        comp_outer.addLayout(comp_row)
        chat_col.addWidget(self.composer)
        two_col.addWidget(chat_pane, 1)

        # ---- Cột phải: Bảng kết nối QR / mã PIN & tùy chọn phiên -----------------------------
        self.right_panel = QFrame(body)
        self.right_panel.setObjectName("webGuestRightPanel")
        self.right_panel.setFixedWidth(324)
        right_vbox = QVBoxLayout(self.right_panel)
        right_vbox.setContentsMargins(0, 0, 0, 0)
        right_vbox.setSpacing(0)

        self.scroll_area = QScrollArea(self.right_panel)
        self.scroll_area.setObjectName("webGuestScroll")
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll_area.setAutoFillBackground(False)
        self.scroll_area.viewport().setAutoFillBackground(False)

        content = QWidget()
        content.setObjectName("webGuestBody")
        content.setAutoFillBackground(False)
        content.setMaximumWidth(306)
        self._right_content = content
        col = QVBoxLayout(content)
        col.setContentsMargins(theme.SPACING[2], theme.SPACING[2], theme.SPACING[2], theme.SPACING[2])
        col.setSpacing(theme.SPACING[2])

        self.session_card = QFrame(content)
        self.session_card.setObjectName("webGuestSessionCard")
        self.session_card.setFrameShape(QFrame.Shape.NoFrame)
        self.session_card.setAutoFillBackground(False)
        sess_layout = QVBoxLayout(self.session_card)
        sess_layout.setContentsMargins(theme.SPACING[2], theme.SPACING[2], theme.SPACING[2], theme.SPACING[2])
        sess_layout.setSpacing(theme.SPACING[2])

        self.status_badge = StatusBadge(self.session_card)
        self.status_badge.setObjectName("webGuestStatusBadge")
        self.subtitle = _plain_label("", self.session_card, object_name="webGuestSubtitle")
        self.subtitle.setProperty(theme.TONE_PROPERTY, "muted")
        sess_layout.addWidget(self.status_badge)
        sess_layout.addWidget(self.subtitle)

        self.qr_frame = QFrame(self.session_card)
        self.qr_frame.setProperty(theme.SURFACE_PROPERTY, "raised")
        qr_frame_box = QVBoxLayout(self.qr_frame)
        qr_frame_box.setContentsMargins(
            theme.SPACING[2], theme.SPACING[2], theme.SPACING[2], theme.SPACING[2]
        )
        self.qr_label = QLabel(self.qr_frame)
        self.qr_label.setObjectName("webGuestQrLabel")
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setFixedSize(160, 160)
        self.qr_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.qr_label.installEventFilter(self)
        self.idle_illustration = Illustration(Scene.WEB_GUEST, self.qr_frame)
        self.idle_illustration.setObjectName("webGuestIdleIllustration")
        qr_frame_box.addWidget(self.qr_label, 0, Qt.AlignmentFlag.AlignCenter)
        qr_frame_box.addWidget(self.idle_illustration, 0, Qt.AlignmentFlag.AlignCenter)
        sess_layout.addWidget(self.qr_frame, 0, Qt.AlignmentFlag.AlignCenter)

        qr_tools_row = QHBoxLayout()
        qr_tools_row.setSpacing(theme.SPACING[1])
        self.qr_zoom_btn = QPushButton("", self.session_card)
        self.qr_zoom_btn.setObjectName("webGuestQrZoomBtn")
        self.qr_zoom_btn.setProperty("bubbleAction", "true")
        self.qr_zoom_btn.clicked.connect(self._open_qr_zoom_dialog)
        self.copy_direct_url_btn = QPushButton("", self.session_card)
        self.copy_direct_url_btn.setObjectName("webGuestCopyDirectUrlBtn")
        self.copy_direct_url_btn.setProperty("bubbleAction", "true")
        self.copy_direct_url_btn.clicked.connect(self._copy_direct_url)
        self.copy_direct_feedback = CopiedFeedback(self.copy_direct_url_btn)
        self.copy_direct_feedback.active_changed.connect(self._render_copy_direct_button)
        qr_tools_row.addStretch(1)
        qr_tools_row.addWidget(self.qr_zoom_btn)
        qr_tools_row.addWidget(self.copy_direct_url_btn)
        qr_tools_row.addStretch(1)
        sess_layout.addLayout(qr_tools_row)

        url_font = self.font()
        url_font.setFamilies(["monospace", "Consolas", "Courier New"])
        if url_font.pointSizeF() > 0:
            url_font.setPointSizeF(max(8.0, url_font.pointSizeF() - 1.5))

        self.short_access_box = QFrame(self.session_card)
        self.short_access_box.setObjectName("webGuestShortAccessBox")
        self.short_access_box.setProperty(theme.SURFACE_PROPERTY, "raised")
        short_box_layout = QVBoxLayout(self.short_access_box)
        short_box_layout.setContentsMargins(
            theme.SPACING[2], theme.SPACING[2], theme.SPACING[2], theme.SPACING[2]
        )
        short_box_layout.setSpacing(theme.SPACING[1])

        short_row = QHBoxLayout()
        short_row.setSpacing(theme.SPACING[1])
        self.short_url_label = _plain_label("", self.short_access_box, object_name="webGuestShortUrlLabel")
        self.short_url_label.setWordWrap(False)
        self.short_url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.short_url_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.short_url_label.setFont(url_font)
        short_row.addWidget(self.short_url_label, 1)

        self.copy_short_btn = IconButton(
            "copy",
            QCoreApplication.translate("WebGuest", "Sao chép địa chỉ"),
            self.short_access_box,
            show_text=False,
        )
        self.copy_short_btn.setObjectName("webGuestCopyShortBtn")
        self.copy_short_btn.clicked.connect(self._copy_short_url)
        self.copy_short_feedback = CopiedFeedback(self.copy_short_btn)
        self.copy_short_feedback.active_changed.connect(self._render_copy_short_button)
        short_row.addWidget(self.copy_short_btn)
        short_box_layout.addLayout(short_row)

        pin_row = QHBoxLayout()
        pin_row.setSpacing(theme.SPACING[1])
        self.pin_heading = _plain_label("", self.short_access_box)
        self.pin_heading.setProperty(theme.TONE_PROPERTY, "muted")
        pin_row.addWidget(self.pin_heading)
        self.pin_label = _plain_label("", self.short_access_box, object_name="webGuestPinLabel")
        self.pin_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        pin_font = theme.font_for(theme.TextStyle.SECTION, self.pin_label.font())
        pin_font.setFamilies(["monospace", "Consolas", "Courier New"])
        pin_font.setBold(True)
        self.pin_label.setFont(pin_font)
        pin_row.addWidget(self.pin_label)
        pin_row.addStretch(1)
        self.copy_pin_btn = IconButton(
            "copy",
            QCoreApplication.translate("WebGuest", "Sao chép mã PIN"),
            self.short_access_box,
            show_text=False,
        )
        self.copy_pin_btn.setObjectName("webGuestCopyPinBtn")
        self.copy_pin_btn.clicked.connect(self._copy_pin)
        self.copy_pin_feedback = CopiedFeedback(self.copy_pin_btn)
        self.copy_pin_feedback.active_changed.connect(self._render_copy_pin_button)
        pin_row.addWidget(self.copy_pin_btn)
        short_box_layout.addLayout(pin_row)

        self.ip_combo = QComboBox(self.short_access_box)
        self.ip_combo.setObjectName("webGuestIpCombo")
        self.ip_combo.setVisible(False)
        self.ip_combo.currentIndexChanged.connect(self._on_ip_selected)
        short_box_layout.addWidget(self.ip_combo)

        self.short_access_box.setVisible(False)
        sess_layout.addWidget(self.short_access_box)

        self.countdown_widget = QWidget(self.session_card)
        self.countdown_widget.setObjectName("webGuestCountdownBar")
        cd_row = QHBoxLayout(self.countdown_widget)
        cd_row.setContentsMargins(0, 0, 0, 0)
        cd_row.setSpacing(theme.SPACING[1])
        self.countdown_label = _plain_label("", self.countdown_widget, object_name="webGuestCountdownLabel")
        self.countdown_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.countdown_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.countdown_label.font()))
        self.extend_session_btn = QPushButton("", self.countdown_widget)
        self.extend_session_btn.setObjectName("webGuestExtendSessionBtn")
        self.extend_session_btn.setProperty("bubbleAction", "true")
        self.extend_session_btn.clicked.connect(self._extend_session)
        cd_row.addWidget(self.countdown_label, 1)
        cd_row.addWidget(self.extend_session_btn, 0)
        self.countdown_widget.setVisible(False)
        sess_layout.addWidget(self.countdown_widget)

        action_btns_col = QVBoxLayout()
        action_btns_col.setContentsMargins(0, 0, 0, 0)
        action_btns_col.setSpacing(theme.SPACING[1])
        self._action_btns_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._action_btns_layout.setContentsMargins(0, 0, 0, 0)
        self._action_btns_layout.setSpacing(theme.SPACING[1])
        self.session_toggle_btn = AnimatedButton("", self.session_card)
        self.session_toggle_btn.setObjectName("webGuestSessionToggleBtn")
        self.session_toggle_btn.clicked.connect(self._toggle_session)
        self._action_btns_layout.addWidget(self.session_toggle_btn, 1)
        self.options_toggle_btn = AnimatedButton("", self.session_card)
        self.options_toggle_btn.setObjectName("webGuestOptionsToggleBtn")
        self.options_toggle_btn.setCheckable(True)
        self.options_toggle_btn.toggled.connect(self._toggle_options_panel)
        self._action_btns_layout.addWidget(self.options_toggle_btn, 1)
        action_btns_col.addLayout(self._action_btns_layout)

        self._dir_btns_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._dir_btns_layout.setContentsMargins(0, 0, 0, 0)
        self._dir_btns_layout.setSpacing(theme.SPACING[1])
        self.open_recv_dir_btn = AnimatedButton("", self.session_card)
        self.open_recv_dir_btn.setObjectName("webGuestOpenReceiveDirBtn")
        self.open_recv_dir_btn.clicked.connect(self._open_receive_dir)
        self.open_recv_dir_btn.setVisible(False)
        self._dir_btns_layout.addWidget(self.open_recv_dir_btn, 1)
        self.close_open_btn = AnimatedButton("", self.session_card)
        self.close_open_btn.setObjectName("webGuestCloseOpenBtn")
        self.close_open_btn.clicked.connect(self._close_and_open_receive_dir)
        self.close_open_btn.setVisible(False)
        self._dir_btns_layout.addWidget(self.close_open_btn, 1)
        action_btns_col.addLayout(self._dir_btns_layout)
        sess_layout.addLayout(action_btns_col)

        # Khối “Tùy chọn phiên” đóng mặc định để mặt tiền chỉ còn QR + địa chỉ + mã PIN.
        self.options_panel = QFrame(self.session_card)
        self.options_panel.setObjectName("webGuestOptionsPanel")
        self.options_panel.setFrameShape(QFrame.Shape.NoFrame)
        self.options_panel.setAutoFillBackground(False)
        opts_layout = QVBoxLayout(self.options_panel)
        opts_layout.setContentsMargins(0, theme.SPACING[1], 0, 0)
        opts_layout.setSpacing(theme.SPACING[2])

        scope_col = QVBoxLayout()
        scope_col.setSpacing(theme.SPACING[1])
        self.scope_label = _plain_label("", self.options_panel)
        self.scope_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.scope_combo = QComboBox(self.options_panel)
        self.scope_combo.setObjectName("webGuestScopeCombo")
        self.scope_combo.addItem("", GuestScope.BOTH)
        self.scope_combo.addItem("", GuestScope.RECEIVE_ONLY)
        self.scope_combo.addItem("", GuestScope.SEND_ONLY)
        self.scope_combo.addItem("", GuestScope.DROP_ONLY)
        self.scope_combo.currentIndexChanged.connect(self._on_options_changed)
        scope_col.addWidget(self.scope_label)
        scope_col.addWidget(self.scope_combo)
        opts_layout.addLayout(scope_col)

        timeout_col = QVBoxLayout()
        timeout_col.setSpacing(theme.SPACING[1])
        self.timeout_label = _plain_label("", self.options_panel)
        self.timeout_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.timeout_combo = QComboBox(self.options_panel)
        self.timeout_combo.setObjectName("webGuestTimeoutCombo")
        self.timeout_combo.addItem("", 600.0)
        self.timeout_combo.addItem("", 1800.0)
        self.timeout_combo.addItem("", 3600.0)
        self.timeout_combo.addItem("", 0.0)
        self.timeout_combo.currentIndexChanged.connect(self._on_timeout_changed)
        timeout_col.addWidget(self.timeout_label)
        timeout_col.addWidget(self.timeout_combo)
        opts_layout.addLayout(timeout_col)

        one_shot_row = QHBoxLayout()
        one_shot_row.setSpacing(theme.SPACING[2])
        self.one_shot_label = _plain_label("", self.options_panel)
        self.one_shot_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.one_shot_check = ToggleSwitch(self.options_panel)
        self.one_shot_check.setObjectName("webGuestOneShotCheck")
        self.one_shot_check.toggled.connect(self._on_options_changed)
        one_shot_row.addWidget(self.one_shot_label, 1)
        one_shot_row.addWidget(self.one_shot_check)
        opts_layout.addLayout(one_shot_row)

        auto_accept_row = QHBoxLayout()
        auto_accept_row.setSpacing(theme.SPACING[2])
        self.auto_accept_label = _plain_label("", self.options_panel)
        self.auto_accept_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.auto_accept_check = ToggleSwitch(self.options_panel)
        self.auto_accept_check.setObjectName("webGuestAutoAcceptCheck")
        self.auto_accept_check.setChecked(True)
        self.auto_accept_check.toggled.connect(self._on_auto_accept_changed)
        auto_accept_row.addWidget(self.auto_accept_label, 1)
        auto_accept_row.addWidget(self.auto_accept_check)
        opts_layout.addLayout(auto_accept_row)

        peer_dir_col = QVBoxLayout()
        peer_dir_col.setSpacing(theme.SPACING[1])
        self.peer_recv_dir_label = _plain_label("", self.options_panel)
        self.peer_recv_dir_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.peer_recv_dir_value = _plain_label(
            "",
            self.options_panel,
            object_name="webGuestPeerReceiveDirLabel",
        )
        self.peer_recv_dir_value.setProperty(theme.TONE_PROPERTY, "muted")
        self.peer_recv_dir_value.setFont(
            theme.font_for(theme.TextStyle.CAPTION, self.peer_recv_dir_value.font())
        )
        self.peer_recv_dir_value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        peer_dir_btns = QHBoxLayout()
        peer_dir_btns.setSpacing(theme.SPACING[1])
        self.peer_recv_dir_change_btn = QPushButton("", self.options_panel)
        self.peer_recv_dir_change_btn.setObjectName("webGuestChangePeerDirBtn")
        self.peer_recv_dir_change_btn.clicked.connect(self._choose_peer_receive_dir)
        self.peer_recv_dir_reset_btn = QPushButton("", self.options_panel)
        self.peer_recv_dir_reset_btn.setObjectName("webGuestResetPeerDirBtn")
        self.peer_recv_dir_reset_btn.clicked.connect(self._reset_peer_receive_dir)
        peer_dir_btns.addWidget(self.peer_recv_dir_change_btn)
        peer_dir_btns.addWidget(self.peer_recv_dir_reset_btn)
        peer_dir_btns.addStretch(1)
        peer_dir_col.addWidget(self.peer_recv_dir_label)
        peer_dir_col.addWidget(self.peer_recv_dir_value)
        peer_dir_col.addLayout(peer_dir_btns)
        opts_layout.addLayout(peer_dir_col)

        self.wifi_qr_btn = AnimatedButton("", self.options_panel)
        self.wifi_qr_btn.setObjectName("webGuestWifiBtn")
        self.wifi_qr_btn.setCheckable(True)
        self.wifi_qr_btn.toggled.connect(self._toggle_wifi_panel)
        opts_layout.addWidget(self.wifi_qr_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self.wifi_panel = QFrame(self.options_panel)
        self.wifi_panel.setObjectName("webGuestWifiPanel")
        self.wifi_panel.setProperty(theme.SURFACE_PROPERTY, "raised")
        wifi_layout = QVBoxLayout(self.wifi_panel)
        wifi_layout.setContentsMargins(theme.SPACING[2], theme.SPACING[2], theme.SPACING[2], theme.SPACING[2])
        wifi_layout.setSpacing(theme.SPACING[1])
        # Xếp dọc các ô nhập Wi-Fi để không bị ép chữ trong cột phải 268 px.
        self.wifi_ssid_input = QLineEdit(self.wifi_panel)
        self.wifi_ssid_input.setObjectName("webGuestWifiSsid")
        wifi_pwd_row = QHBoxLayout()
        wifi_pwd_row.setContentsMargins(0, 0, 0, 0)
        wifi_pwd_row.setSpacing(theme.SPACING[1])
        self.wifi_password_input = QLineEdit(self.wifi_panel)
        self.wifi_password_input.setObjectName("webGuestWifiPassword")
        self.wifi_password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.wifi_password_toggle_btn = IconButton(
            "eye_off",
            QCoreApplication.translate("WebGuest", "Hiện mật khẩu"),
            self.wifi_panel,
            show_text=False,
        )
        self.wifi_password_toggle_btn.setObjectName("webGuestWifiPwdToggle")
        self.wifi_password_toggle_btn.setCheckable(True)
        self.wifi_password_toggle_btn.toggled.connect(self._toggle_wifi_password_visibility)
        wifi_pwd_row.addWidget(self.wifi_password_input, 1)
        wifi_pwd_row.addWidget(self.wifi_password_toggle_btn, 0)
        self.wifi_security_combo = QComboBox(self.wifi_panel)
        self.wifi_security_combo.setObjectName("webGuestWifiSecurity")
        self.wifi_security_combo.addItem("WPA / WPA2", "WPA")
        self.wifi_security_combo.addItem("WEP", "WEP")
        self.wifi_security_combo.addItem("", "nopass")
        self.wifi_hidden_check = QCheckBox("", self.wifi_panel)
        self.wifi_hidden_check.setObjectName("webGuestWifiHidden")
        self.wifi_generate_btn = AnimatedButton("", self.wifi_panel)
        self.wifi_generate_btn.setObjectName("webGuestWifiGenerate")
        self.wifi_generate_btn.clicked.connect(self._generate_wifi_qr)
        wifi_layout.addWidget(self.wifi_ssid_input)
        wifi_layout.addLayout(wifi_pwd_row)
        wifi_layout.addWidget(self.wifi_security_combo)
        wifi_layout.addWidget(self.wifi_hidden_check)
        wifi_layout.addWidget(self.wifi_generate_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.wifi_qr_label = _plain_label("", self.wifi_panel, object_name="webGuestWifiQr")
        self.wifi_qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        wifi_layout.addWidget(self.wifi_qr_label)
        self.wifi_panel.setVisible(False)
        self._wifi_anim = motion.HeightAnimator(self.wifi_panel)
        opts_layout.addWidget(self.wifi_panel)

        self.options_panel.setVisible(False)
        self._options_anim = motion.HeightAnimator(self.options_panel)
        sess_layout.addWidget(self.options_panel)

        col.addWidget(self.session_card)
        col.addStretch(1)
        self.scroll_area.setWidget(content)
        right_vbox.addWidget(self.scroll_area, 1)
        two_col.addWidget(self.right_panel)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.header)
        root.addWidget(body, 1)
        self._chat_pane.installEventFilter(self)
        self.composer.installEventFilter(self)

        self._drop_overlay = DropOverlay(self)

        self.setFocusProxy(self.header.back_button)
        self.upload_progress.connect(self._on_upload_progress)
        self.upload_completed.connect(self._on_upload_completed)
        self.session_started.connect(self._on_session_started)
        self.session_failed.connect(self._on_session_failed)
        self.session_ended.connect(self._on_session_ended)
        self.text_received.connect(self._on_text_received)
        self.clients_changed.connect(self._on_clients_changed)
        self.peers_changed.connect(self._on_peers_changed)
        self.peer_text_received.connect(self._on_peer_text_received)
        self.peer_upload_completed.connect(self._on_peer_upload_completed)
        self.peer_upload_aborted.connect(self._on_peer_upload_aborted)
        self.upload_requested.connect(self._on_upload_requested)
        self.interfaces_loaded.connect(self._on_interfaces_loaded)
        self.session_info_updated.connect(self._on_session_info_updated)
        self.folder_stats_ready.connect(self._on_folder_stats_ready)
        self.download_started.connect(self._on_download_started)
        self.download_progressed.connect(self._on_download_progressed)
        self.download_completed.connect(self._on_download_completed)
        self.session_extended_remotely.connect(self._on_session_extended_remotely)

        self.retranslate()
        self._apply_responsive_layout()

    # ---- Điều phối vòng đời phiên ---------------------------------------------------------------

    @property
    def session_active(self) -> bool:
        return self._session_active

    @property
    def session_info(self) -> GuestSessionInfo | None:
        return self._session_info

    @property
    def shared_paths(self) -> tuple[Path, ...]:
        return tuple(p for p, _ in self._shared_entries.values())

    @property
    def received_entries(self) -> tuple[tuple[str, int, Path], ...]:
        return tuple(self._received_entries)

    @property
    def text_entries(self) -> tuple[tuple[bool, str], ...]:
        return tuple(self._text_entries)

    def attach_host(self, host: NodeHost | None) -> None:
        """Gắn `NodeHost` mới khi node khởi động lại."""
        if self._host is host:
            return
        self._session_seq += 1
        self._host = host
        self._session_active = False
        self._session_info = None
        self._connected_clients = 0
        self._shared_entries.clear()
        self._shared_entry_fids.clear()
        self._download_counts.clear()
        self._staged_by_peer.clear()
        self._sync_staging_tray()
        self._peers.clear()
        self._peer_info_map.clear()
        self._selected_peer_id = None
        self._peer_timelines.clear()
        self._peer_unread.clear()
        self._peer_flash_until.clear()
        self._peer_flash_timer.stop()
        self._countdown_timer.stop()
        self._session_expires_mono = None
        self.countdown_widget.setVisible(False)
        self._peer_receive_dirs.clear()
        self._pending_uploads.clear()
        self._active_uploads.clear()
        self._thumbs.clear_cache()
        self._raw_qr_pixmap = None
        self.qr_label.setPixmap(QPixmap())
        self.short_url_label.setText("")
        self.pin_label.setText("")
        self.short_access_box.setVisible(False)
        self._render_progress()
        self._sync_session_controls()
        self._rebuild_peers_list()
        self._sync_chat_header()
        self._rebuild_chat_list()

    def ensure_started(self, initial_paths: Sequence[Path] = ()) -> None:
        """Bảo đảm phiên đang chạy; thêm `initial_paths` vào danh sách chia sẻ."""
        if initial_paths:
            self.add_shared_paths(initial_paths)
        if not self._session_active and self._host is not None:
            self._start_host_session()

    def add_shared_paths(self, paths: Sequence[Path]) -> int:
        """Thêm các tệp hoặc thư mục hợp lệ vào danh sách chia sẻ; trả số mục mới thêm."""
        scope = self._selected_scope()
        if scope in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY):
            self.info_bar.show_message(
                InfoLevel.INFO,
                QCoreApplication.translate(
                    "WebGuest",
                    "Chế độ hiện tại chỉ nhận tệp từ trình duyệt; "
                    "đổi quyền sang Hai chiều hoặc Chỉ gửi để chia sẻ tệp.",
                ),
            )
            return 0
        target_pid = self._selected_peer_id
        bucket = target_pid or ""
        batch_ts = time.monotonic()
        wall_ts = time.time()
        self._shared_batch_seq += 1
        batch_id = f"b:{self._shared_batch_seq}"
        added: list[tuple[str, Path]] = []
        for raw in paths:
            p = Path(raw)
            try:
                ok = p.is_file() or p.is_dir()
            except OSError:
                ok = False
            if not ok:
                continue
            self._shared_seq += 1
            share_key = f"sh:{self._shared_seq}"
            self._shared_entries[share_key] = (p, target_pid)
            self._peer_timelines.setdefault(bucket, []).append(
                ("shared", (p, batch_ts, wall_ts, share_key, batch_id))
            )
            added.append((share_key, p))
            if p.is_dir():
                self._scan_folder_async(p)
        if not added:
            return 0
        self._rebuild_chat_list(scroll_to_bottom=True)
        if self._session_active and self._host is not None:
            host = self._host
            seq = self._session_seq
            for share_key, p in added:

                def _add(
                    node: Node,
                    file_path: Path = p,
                    peer_target: str | None = target_pid,
                    bid: str = batch_id,
                ) -> str | None:
                    if node._guest_manager is None:
                        return None
                    return node._guest_manager.add_file_to_share(file_path, peer_id=peer_target, batch_id=bid)

                host.call(
                    _add,
                    functools.partial(self._on_remote_file_added, host, seq, share_key),
                )
        return len(added)

    def remove_shared_keys(self, keys: Sequence[str]) -> bool:
        """Gỡ đúng các lượt chia sẻ theo mã `share_key` (không ảnh hưởng lượt gửi trùng đường dẫn khác)."""
        targets = [k for k in keys if k in self._shared_entries]
        if not targets:
            return False
        target_set = set(targets)
        fids: list[str] = []
        for key in targets:
            self._shared_entries.pop(key, None)
            self._download_counts.pop(key, None)
            fid = self._shared_entry_fids.pop(key, None)
            if fid:
                fids.append(fid)
        for pid, items in list(self._peer_timelines.items()):
            self._peer_timelines[pid] = [
                entry
                for entry in items
                if not (entry[0] == "shared" and self._shared_key(entry[1]) in target_set)
            ]
        if fids and self._host is not None and self._session_active:

            def _remove(node: Node, file_ids: list[str] = fids) -> None:
                if node._guest_manager is not None:
                    for fid in file_ids:
                        node._guest_manager.remove_shared_file(fid)

            self._host.call(_remove)
        self._rebuild_chat_list()
        return True

    def remove_shared_path(self, path: Path) -> None:
        """Gỡ một tệp/thư mục khỏi danh sách chia sẻ (cả máy chủ lẫn UI)."""
        self.remove_shared_paths([path])

    def remove_shared_paths(self, paths: Sequence[Path]) -> None:
        """Gỡ nhiều tệp/thư mục khỏi danh sách chia sẻ trong một lần cập nhật giao diện."""
        path_set = set(paths)
        keys = [k for k, (p, _) in self._shared_entries.items() if p in path_set]
        if keys:
            self.remove_shared_keys(keys)

    def _open_receive_dir(self) -> None:
        """Mở thư mục nhận của phiên hiện tại mà không cần dừng phiên."""
        target = self._session_info.receive_dir if self._session_info is not None else None
        if target is not None:
            target.mkdir(parents=True, exist_ok=True)
            self._open_received(target)

    def _close_and_open_receive_dir(self) -> None:
        """Đóng phiên hiện tại và mở thư mục thu tệp trong trình quản lý tệp."""
        target = self._session_info.receive_dir if self._session_info is not None else None
        self.stop_session()
        if target is not None:
            target.mkdir(parents=True, exist_ok=True)
            self._open_received(target)

    def stop_session(self) -> None:
        """Dừng phiên Web khách trên host hiện tại và cập nhật giao diện."""
        self._session_seq += 1
        was_active = self._session_active
        self._session_active = False
        self._session_info = None
        self._connected_clients = 0
        self._shared_entry_fids.clear()
        self._active_uploads.clear()
        self._upload_started_at.clear()
        self._active_downloads.clear()
        self._download_counts.clear()
        self._peers.clear()
        self._peer_flash_until.clear()
        self._peer_flash_timer.stop()
        self._countdown_timer.stop()
        self._session_expires_mono = None
        self.countdown_widget.setVisible(False)
        for info in self._peer_info_map.values():
            info["online"] = False
        canceled_any = False
        for rec in self._pending_uploads.values():
            if rec.get("status") == "pending":
                rec["status"] = "canceled"
                canceled_any = True
        self._raw_qr_pixmap = None
        self.qr_label.setPixmap(QPixmap())
        self.short_url_label.setText("")
        self.pin_label.setText("")
        self.short_access_box.setVisible(False)
        self._render_progress()
        self._sync_session_controls()
        self._rebuild_peers_list()
        self._sync_chat_header()
        if canceled_any:
            self._rebuild_chat_list()
        host = self._host
        if was_active and host is not None:

            async def _async_stop(node: Node) -> None:
                await node.stop_guest_session()

            with contextlib.suppress(Exception):
                host.submit(_async_stop)

    def close_dialogs(self) -> None:
        """Đóng mọi hộp chọn tệp/thư mục và cửa sổ xem trước đang mở."""
        dialogs, self._dialogs = self._dialogs, []
        for dialog in dialogs:
            if isValid(dialog):
                dialog.close()
                dialog.deleteLater()
        for attr in ("_preview_dialog", "_doc_preview_dialog", "_group_list_dialog", "_qr_zoom_dialog"):
            dlg = getattr(self, attr, None)
            setattr(self, attr, None)
            if dlg is not None and isValid(dlg):
                dlg.close()
        self._thumbs.clear_cache()

    def shutdown_thumbnails(self) -> None:
        """Dọn dẹp bộ nạp ảnh thu nhỏ khi đóng cửa sổ."""
        self._thumbs.shutdown()

    # ---- Drag & Drop ---------------------------------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime is not None and mime.hasUrls() and any(u.isLocalFile() for u in mime.urls()):
            self._drop_overlay.setGeometry(self.rect())
            self._drop_overlay.raise_()
            self._drop_overlay.show_text(
                QCoreApplication.translate("WebGuest", "Thả file hoặc thư mục để chia sẻ ngay")
            )
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drop_overlay.dismiss()
        super().dragLeaveEvent(event)

    def stage_paths(self, paths: Sequence[Path]) -> int:
        """Xếp chờ file/ảnh vào khay đính kèm của thiết bị đang chọn để chia sẻ gộp 1 lượt khi bấm Gửi."""
        if not paths:
            return 0
        bucket = self._selected_peer_id or ""
        staged = self._staged_by_peer.setdefault(bucket, [])
        existing = {str(p) for p in staged}
        added = 0
        for raw in paths:
            p = Path(raw)
            if not p.exists():
                continue
            key = str(p)
            if key not in existing:
                staged.append(p)
                existing.add(key)
                added += 1
        if added > 0:
            self._sync_staging_tray()
        return added

    def staged_paths(self) -> tuple[Path, ...]:
        bucket = self._selected_peer_id or ""
        return tuple(self._staged_by_peer.get(bucket, ()))

    def remove_staged_path(self, path: Path) -> None:
        bucket = self._selected_peer_id or ""
        staged = self._staged_by_peer.get(bucket)
        if not staged:
            return
        self._staged_by_peer[bucket] = [p for p in staged if p != path]
        if not self._staged_by_peer[bucket]:
            self._staged_by_peer.pop(bucket, None)
        self._sync_staging_tray()

    def clear_staged(self) -> None:
        bucket = self._selected_peer_id or ""
        if bucket in self._staged_by_peer:
            self._staged_by_peer.pop(bucket, None)
            self._sync_staging_tray()

    def _sync_staging_tray(self) -> None:
        bucket = self._selected_peer_id or ""
        self.staging_tray.set_paths(self._staged_by_peer.get(bucket, []))

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_overlay.dismiss()
        mime = event.mimeData()
        if mime is not None and mime.hasUrls():
            local_paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and u.toLocalFile()]
            if local_paths:
                if self.stage_paths(local_paths) > 0:
                    sounds.play(SoundCue.DROP_LOCK)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _handle_mime_paste(self, mime: QMimeData | None) -> bool:
        if mime is None:
            return False
        if mime.hasUrls():
            local_paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and u.toLocalFile()]
            if local_paths:
                if self.stage_paths(local_paths) > 0:
                    sounds.play(SoundCue.DROP_LOCK)
                return True
        if mime.hasImage():
            img_path = save_clipboard_image(mime)
            if img_path is not None:
                if self.stage_paths([img_path]) > 0:
                    sounds.play(SoundCue.DROP_LOCK)
                return True
        return False

    def _handle_clipboard_paste(self) -> bool:
        cb = QGuiApplication.clipboard()
        mime = cb.mimeData() if cb is not None else None
        return self._handle_mime_paste(mime)

    def insert_text_into_composer(self, text: str) -> None:
        if not text:
            return
        self.text_input.insertPlainText(text)
        self.text_input.setFocus(Qt.FocusReason.OtherFocusReason)

    def paste_clipboard_into_composer(self) -> bool:
        if self._handle_clipboard_paste():
            return True
        cb = QGuiApplication.clipboard()
        mime = cb.mimeData() if cb is not None else None
        if mime is not None and mime.hasText():
            txt = mime.text()
            if txt.strip():
                self.insert_text_into_composer(txt)
                return True
        return False

    def _open_clipboard_menu(self) -> None:
        old, self._clip_menu = self._clip_menu, None
        if old is not None:
            with contextlib.suppress(RuntimeError):
                old.close()
                old.deleteLater()
        t = QCoreApplication.translate
        menu = QMenu(self)
        menu.setObjectName("webGuestClipboardMenu")
        theme.style_menu(menu)
        paste_act = menu.addAction(t("WebGuest", "Dán từ clipboard"))
        paste_act.triggered.connect(self.paste_clipboard_into_composer)
        pick_act = menu.addAction(t("WebGuest", "Chọn từ clipboard…"))
        pick_act.triggered.connect(self.clipboard_picker_requested.emit)
        self._clip_menu = menu
        pos = self.paste_clip_btn.mapToGlobal(self.paste_clip_btn.rect().topLeft())
        menu.popup(pos)

    def _position_info_bar(self) -> None:
        if not self.info_bar.is_open:
            return
        anchor = self.composer if not self.composer.isHidden() else None
        self.info_bar.position_floating(bottom_anchor=anchor, margin_bottom=12, margin_x=theme.SPACING[3])

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched in (self._chat_pane, self.composer) and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.LayoutRequest,
        ):
            self._position_info_bar()
        if watched is self.qr_label and event.type() == QEvent.Type.MouseButtonRelease:
            self._open_qr_zoom_dialog()
            return True
        if (
            watched is self.text_input
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.matches(QKeySequence.StandardKey.Paste)
            and self._handle_clipboard_paste()
        ):
            return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Paste) and self._handle_clipboard_paste():
            event.accept()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()
        elif event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._refresh_chrome_styles()
            self._rebuild_peers_list()
            self._rebuild_chat_list()
            self._push_live_appearance()

    def _push_live_appearance(self) -> None:
        if self._host is None or not self._session_active:
            return
        ui_theme = theme.current_mode().setting_value or "system"
        ui_accent = theme.current_accent()

        def _sync(node: Node, t_val: str = ui_theme, a_val: str = ui_accent) -> None:
            if node._guest_manager is not None:
                node._guest_manager.set_appearance(t_val, a_val)

        self._host.call(_sync)

    def _chat_bubble_max_width(self) -> int:
        vp_w = self.chat_scroll.viewport().width()
        if vp_w <= 120:
            vp_w = max(360, self.width() - self.left_panel.maximumWidth() - self.right_panel.maximumWidth())
        return min(580, max(260, round((vp_w - 2 * theme.SPACING[3]) * 0.62)))

    def _apply_qr_pixmap(self) -> None:
        if self._raw_qr_pixmap is None or self._raw_qr_pixmap.isNull():
            return
        self.qr_label.setPixmap(
            self._raw_qr_pixmap.scaled(
                self.qr_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
        )

    def _apply_responsive_layout(self) -> None:
        w = self.width()
        compact = w < 900
        left_w = 168 if compact else (340 if w >= 1120 else 200)
        right_w = 248 if compact else 320
        qr_size = 132 if compact else 160

        left_changed = self.left_panel.maximumWidth() != left_w
        self.left_panel.set_preferred_width(left_w)

        right_changed = self.right_panel.maximumWidth() != right_w
        if right_changed:
            self.right_panel.setFixedWidth(right_w)
            self._right_content.setMaximumWidth(right_w - 2)
            self.qr_label.setFixedSize(qr_size, qr_size)
            self._apply_qr_pixmap()

        if self._compact_layout != compact:
            self._compact_layout = compact
            btn_dir = QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight
            self._action_btns_layout.setDirection(btn_dir)
            self._dir_btns_layout.setDirection(btn_dir)
            self.right_panel_toggle_btn.setVisible(compact)
            if not compact:
                self.right_panel.setVisible(True)
                self.right_panel_toggle_btn.setChecked(True)
            else:
                show_right = not self._right_panel_user_hidden
                self.right_panel.setVisible(show_right)
                self.right_panel_toggle_btn.setChecked(show_right)
            if compact:
                self._composer_outer.setContentsMargins(10, 8, 10, 8)
                self._composer_layout.setSpacing(6)
                self._chat_header_layout.setContentsMargins(12, 10, 12, 10)
            else:
                self._composer_outer.setContentsMargins(20, 10, 20, 12)
                self._composer_layout.setSpacing(10)
                self._chat_header_layout.setContentsMargins(20, 14, 20, 14)

        new_max_w = self._chat_bubble_max_width()
        if left_changed:
            self._rebuild_peers_list()
        if right_changed or abs(new_max_w - self._last_bubble_max_w) >= 8:
            self._last_bubble_max_w = new_max_w
            self._update_chat_bubble_widths(new_max_w)

    def _update_chat_bubble_widths(self, max_w: int) -> None:
        """Cập nhật bề ngang tại chỗ cho các bong bóng đang hiển thị khi đổi cỡ cửa sổ (không dựng lại)."""
        for i in range(self.chat_items_layout.count()):
            item = self.chat_items_layout.itemAt(i)
            row = item.widget() if item is not None else None
            if row is None:
                continue
            for bubble in row.findChildren(_WebGuestCardBubble):
                bubble.set_card_max_width(max_w)
                bubble.set_available_card_width(max_w)
                extra = bubble.side_actions_extra_width()
                bubble.setMaximumWidth(max_w + extra if extra > 0 else max_w)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._apply_responsive_layout()
        self._position_info_bar()
        if not self._drop_overlay.isHidden():
            self._drop_overlay.setGeometry(self.rect())

    # ---- Bên trong -----------------------------------------------------------------------------

    def _toggle_right_panel(self, checked: bool) -> None:
        self._right_panel_user_hidden = not checked
        self.right_panel.setVisible(checked)

    def _selected_scope(self) -> GuestScope:
        data = self.scope_combo.currentData()
        return data if isinstance(data, GuestScope) else GuestScope.BOTH

    def _selected_timeout(self) -> float:
        data = self.timeout_combo.currentData()
        if isinstance(data, (int, float)):
            return float(data)
        return 600.0

    def _on_timeout_changed(self) -> None:
        timeout = self._selected_timeout()
        if not self._session_active or self._host is None:
            return
        self._refresh_countdown_deadline(timeout if timeout > 0 else None)

        def _set(node: Node, sec: float = timeout) -> None:
            if node._guest_manager is not None:
                node._guest_manager.set_inactivity_timeout(sec)

        self._host.call(_set)

    def _refresh_countdown_deadline(self, seconds: float | None) -> None:
        if not self._session_active or seconds is None or seconds <= 0:
            self._session_expires_mono = None
            self._countdown_timer.stop()
            self.countdown_widget.setVisible(False)
            return
        self._session_expires_mono = time.monotonic() + float(seconds)
        self.countdown_widget.setVisible(True)
        self._update_countdown_label()
        if not self._countdown_timer.isActive():
            self._countdown_timer.start()

    def _touch_countdown(self) -> None:
        timeout = self._selected_timeout()
        if self._session_active and timeout > 0:
            target = time.monotonic() + timeout
            if self._session_expires_mono is None or target > self._session_expires_mono:
                self._session_expires_mono = target
                self._update_countdown_label()

    def _update_countdown_label(self) -> None:
        t = QCoreApplication.translate
        if self._session_expires_mono is None:
            self.countdown_label.setText("")
            return
        rem = max(0, int(self._session_expires_mono - time.monotonic()))
        mins, secs = divmod(rem, 60)
        self.countdown_label.setText(
            texts.fill(t("WebGuest", "Còn {mm}:{ss}"), mm=f"{mins:02d}", ss=f"{secs:02d}")
        )
        self.countdown_label.setProperty(theme.TONE_PROPERTY, "danger" if rem <= 120 else "muted")
        self.countdown_label.style().unpolish(self.countdown_label)
        self.countdown_label.style().polish(self.countdown_label)

    def _tick_countdown(self) -> None:
        if not self._session_active or self._session_expires_mono is None:
            self._countdown_timer.stop()
            return
        self._update_countdown_label()

    def _extend_session(self) -> None:
        if not self._session_active or self._host is None:
            return
        host = self._host
        seq = self._session_seq

        def _ext(node: Node) -> dict[str, Any]:
            if node._guest_manager is None:
                return {"ok": False}
            return node._guest_manager.extend_session(600.0)

        def _done(result: object) -> None:
            if not isValid(self) or seq != self._session_seq or host is not self._host:
                return
            if isinstance(result, dict) and result.get("ok"):
                rem = result.get("remaining")
                if isinstance(rem, (int, float)) and rem > 0:
                    self._refresh_countdown_deadline(float(rem))

        host.call(_ext, _done)

    def _on_interfaces_loaded(self, ifaces_obj: object) -> None:
        if not isinstance(ifaces_obj, list):
            return
        self._interfaces = [(str(name), str(ip)) for name, ip in ifaces_obj]
        cur_ip = self._session_info.local_ip if self._session_info else self._preferred_ip
        self.ip_combo.blockSignals(True)
        try:
            self.ip_combo.clear()
            selected_idx = 0
            for idx, (name, ip) in enumerate(self._interfaces):
                label = f"{ip} ({name})" if name and name != ip else ip
                self.ip_combo.addItem(label, ip)
                if cur_ip and ip == cur_ip:
                    selected_idx = idx
            if self.ip_combo.count() > 0:
                self.ip_combo.setCurrentIndex(selected_idx)
        finally:
            self.ip_combo.blockSignals(False)
        self.ip_combo.setVisible(self._session_active and self.ip_combo.count() > 1)

    def _on_ip_selected(self, _index: int) -> None:
        ip = self.ip_combo.currentData()
        if not isinstance(ip, str) or not ip:
            return
        self._preferred_ip = ip
        if not self._session_active or self._host is None:
            return
        if self._session_info is not None and self._session_info.local_ip == ip:
            return
        host = self._host
        seq = self._session_seq

        def _update(node: Node, chosen_ip: str = ip) -> GuestSessionInfo | None:
            if node._guest_manager is None or not node._guest_manager.is_running:
                return None
            return node._guest_manager.update_display_ip(chosen_ip)

        def _done(result: object) -> None:
            if not isValid(self) or seq != self._session_seq or host is not self._host:
                return
            if isinstance(result, GuestSessionInfo):
                self.session_info_updated.emit(result)

        host.call(_update, _done)

    def _on_session_info_updated(self, info_obj: object) -> None:
        if not isinstance(info_obj, GuestSessionInfo):
            return
        self._session_info = info_obj
        self._raw_qr_pixmap = qr_matrix_to_pixmap(info_obj.qr_matrix, module_size=5, border=2)
        self._apply_qr_pixmap()
        if info_obj.short_url:
            self.short_url_label.setText(info_obj.short_url)
        if info_obj.pin:
            self.pin_label.setText(_format_pin(info_obj.pin))
        self.copy_short_feedback.cancel()
        self.copy_pin_feedback.cancel()

    def _scan_folder_async(self, path: Path) -> None:
        if path in self._folder_stats or path in self._folder_scanning:
            return
        self._folder_scanning.add(path)

        def _worker() -> None:
            count = 0
            total = 0
            try:
                for _root, _dirs, files in os.walk(path):
                    for fn in files:
                        count += 1
                        with contextlib.suppress(OSError):
                            total += os.path.getsize(os.path.join(_root, fn))
                        if count >= 5000:
                            break
                    if count >= 5000:
                        break
            except OSError:
                return
            if isValid(self):
                self.folder_stats_ready.emit(str(path), count, total)

        threading.Thread(target=_worker, name="web-guest-folder-scan", daemon=True).start()

    def _on_folder_stats_ready(self, path_str: str, count: int, total: int) -> None:
        p = Path(path_str)
        self._folder_scanning.discard(p)
        self._folder_stats[p] = (count, total)
        if any(ep == p for ep, _ in self._shared_entries.values()):
            self._rebuild_chat_list()

    def _on_options_changed(self) -> None:
        if self._host is None or not self._session_active:
            return
        t = QCoreApplication.translate
        self.info_bar.show_message(
            InfoLevel.WARNING,
            t("WebGuest", "Đã đổi quyền phiên — mã QR mới đã được tạo, mã cũ không còn hiệu lực."),
        )
        self._start_host_session()

    def _on_auto_accept_changed(self, checked: bool) -> None:
        if self._host is None or not self._session_active:
            return

        def _set(node: Node, enabled: bool = bool(checked)) -> None:
            if node._guest_manager is not None:
                node._guest_manager.set_auto_accept(enabled)

        self._host.call(_set)

    def _toggle_session(self) -> None:
        if self._session_active:
            self.stop_session()
        else:
            self.info_bar.clear()
            self._start_host_session()

    def _start_host_session(self) -> None:
        host = self._host
        if host is None:
            return
        self._session_seq += 1
        seq = self._session_seq
        scope = self._selected_scope()
        timeout = self._selected_timeout()
        one_shot = self.one_shot_check.isChecked()
        auto_accept = self.auto_accept_check.isChecked()
        preferred_ip = self._preferred_ip
        shared_snapshot = [(p, target) for p, target in self._shared_entries.values()]
        peer_dirs_snapshot = dict(self._peer_receive_dirs)

        def on_prog(name: str, cur: int, tot: int) -> None:
            if isValid(self):
                self.upload_progress.emit(name, cur, tot)

        def on_upload_req(uid: str, pid: str, pname: str, name: str, size: int) -> None:
            if isValid(self):
                self.upload_requested.emit(uid, pid, pname, name, size)

        def on_peer_comp(pid: str, pname: str, name: str, size: int, path: Path) -> None:
            if isValid(self):
                self.peer_upload_completed.emit(pid, pname, name, size, str(path))

        def on_peer_aborted(pid: str, name: str, reason: str) -> None:
            if isValid(self):
                self.peer_upload_aborted.emit(pid, name, reason)

        def on_peer_text(pid: str, pname: str, text: str) -> None:
            if isValid(self):
                self.peer_text_received.emit(pid, pname, text)

        def on_peers(peers_list: list[dict[str, Any]]) -> None:
            if isValid(self):
                self.peers_changed.emit(peers_list)

        def on_timeout() -> None:
            if isValid(self):
                self.session_ended.emit()

        def on_clients(count: int) -> None:
            if isValid(self):
                self.clients_changed.emit(count)

        def on_dl_start(fid: str, name: str, pid: str, tot: int) -> None:
            if isValid(self):
                self.download_started.emit(fid, name, pid, tot)

        def on_dl_prog(fid: str, pid: str, sent: int, tot: int) -> None:
            if isValid(self):
                self.download_progressed.emit(fid, pid, sent, tot)

        def on_dl_done(fid: str, name: str, pid: str, sent: int) -> None:
            if isValid(self):
                self.download_completed.emit(fid, name, pid, sent)

        def on_sess_ext(rem: float | None) -> None:
            if isValid(self):
                self.session_extended_remotely.emit(rem)

        async def _async_start(node: Node) -> tuple[GuestSessionInfo, list[tuple[str, Path, bool]]]:
            await node.stop_guest_session()
            recv_dir = node.transfers.receive_dir or default_receive_dir()
            if scope is GuestScope.DROP_ONLY or getattr(node, "create_subfolder", True):
                from teleport.app.transfers import make_transfer_subfolder_name

                label = (
                    QCoreApplication.translate("WebGuest", "Phòng thu tệp")
                    if scope is GuestScope.DROP_ONLY
                    else QCoreApplication.translate("WebGuest", "Trình duyệt")
                )
                sub_name = make_transfer_subfolder_name(label)
                recv_dir = recv_dir / sub_name
            ui_theme, ui_accent = _guest_appearance(node)
            node._guest_manager = WebGuestManager(
                receive_dir=recv_dir,
                device_name=node.name,
                inactivity_timeout=timeout,
                on_upload_progress=on_prog,
                on_session_timeout=on_timeout,
                on_clients_changed=on_clients,
                on_peers_changed=on_peers,
                on_peer_text_received=on_peer_text,
                on_peer_upload_complete=on_peer_comp,
                on_peer_upload_aborted=on_peer_aborted,
                theme=ui_theme,
                accent=ui_accent,
                auto_accept=auto_accept,
                on_upload_request=on_upload_req,
                on_download_start=on_dl_start,
                on_download_progress=on_dl_prog,
                on_download_complete=on_dl_done,
                on_session_extended=on_sess_ext,
                font_bytes=_load_web_font_bytes(),
            )
            ifaces = list(node._guest_manager.available_interfaces())
            info = await node._guest_manager.start_session(
                shared_targets=shared_snapshot,
                preferred_ip=preferred_ip,
                scope=scope,
                one_shot=one_shot,
            )
            if isValid(self):
                self.interfaces_loaded.emit(ifaces)
            for pid, pdir in peer_dirs_snapshot.items():
                node._guest_manager.set_peer_upload_dir(pid, pdir)
            mapped = [
                (fid, path, is_dir)
                for fid, _name, path, _size, is_dir in node._guest_manager.shared_files_snapshot()
            ]
            return info, mapped

        def _on_done(result: tuple[GuestSessionInfo, list[tuple[str, Path, bool]]] | BaseException) -> None:
            if not isValid(self) or seq != self._session_seq or host is not self._host:
                return
            if isinstance(result, BaseException):
                self.session_failed.emit(str(result))
                return
            info, mapped = result
            self.session_started.emit(info, mapped)

        self._connected_clients = 0
        self._session_active = True
        self._sync_session_controls()
        host.submit(_async_start, _on_done)

    def _on_clients_changed(self, count: int) -> None:
        previous = self._connected_clients
        self._connected_clients = max(0, int(count))
        if previous == 0 and self._connected_clients >= 1:
            sounds.play(SoundCue.GUEST_CONNECTED)
        self._sync_session_controls()

    def _on_remote_file_added(self, host: NodeHost, seq: int, share_key: str, result: object) -> None:
        if not isValid(self) or seq != self._session_seq or host is not self._host:
            return
        if isinstance(result, str) and result and share_key in self._shared_entries:
            self._shared_entry_fids[share_key] = result

    def _on_session_started(self, info_obj: object, mapped_obj: object) -> None:
        if not isinstance(info_obj, GuestSessionInfo):
            return
        self._session_active = True
        self._session_info = info_obj
        self._shared_entry_fids.clear()
        pending_by_path: dict[Path, list[str]] = {}
        for key, (ep, _) in self._shared_entries.items():
            pending_by_path.setdefault(ep, []).append(key)
        if isinstance(mapped_obj, list):
            for entry in mapped_obj:
                if isinstance(entry, tuple) and len(entry) >= 2:
                    fid, p = entry[0], entry[1]
                    if isinstance(fid, str) and isinstance(p, Path):
                        bucket = pending_by_path.get(p)
                        if bucket:
                            self._shared_entry_fids[bucket.pop(0)] = fid
        raw_qr = qr_matrix_to_pixmap(info_obj.qr_matrix, module_size=5, border=2)
        self._raw_qr_pixmap = raw_qr
        self._apply_qr_pixmap()
        has_short = bool(info_obj.short_url and info_obj.pin)
        if has_short:
            self.short_url_label.setText(info_obj.short_url)
            self.pin_label.setText(_format_pin(info_obj.pin))
            self.short_access_box.setVisible(True)
        else:
            self.short_url_label.setText("")
            self.pin_label.setText("")
            self.short_access_box.setVisible(False)
        self.copy_short_feedback.cancel()
        self.copy_pin_feedback.cancel()
        timeout = self._selected_timeout()
        self._refresh_countdown_deadline(timeout if timeout > 0 else None)
        self.ip_combo.setVisible(self.ip_combo.count() > 1)
        self._sync_session_controls()

    def _on_session_failed(self, err: str) -> None:
        self._session_active = False
        self._session_info = None
        self._connected_clients = 0
        self._sync_session_controls()
        self.info_bar.show_message(
            InfoLevel.ERROR,
            QCoreApplication.translate("WebGuest", "Không thể khởi động phiên khách: ") + err,
        )

    def _on_session_ended(self) -> None:
        self._session_active = False
        self._session_info = None
        self._connected_clients = 0
        self._peers.clear()
        for info in self._peer_info_map.values():
            info["online"] = False
        canceled_any = False
        for rec in self._pending_uploads.values():
            if rec.get("status") == "pending":
                rec["status"] = "canceled"
                canceled_any = True
        self._raw_qr_pixmap = None
        self.qr_label.setPixmap(QPixmap())
        self.short_url_label.setText("")
        self.pin_label.setText("")
        self.short_access_box.setVisible(False)
        self._countdown_timer.stop()
        self._session_expires_mono = None
        self.countdown_widget.setVisible(False)
        self.ip_combo.setVisible(False)
        self._sync_session_controls()
        self._rebuild_peers_list()
        self._sync_chat_header()
        if canceled_any:
            self._rebuild_chat_list()

    def _copy_short_url(self) -> None:
        if not self._session_info or not self._session_info.short_url:
            return
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self._session_info.short_url)
        self.copy_short_feedback.trigger()

    def _copy_direct_url(self) -> None:
        if not self._session_info or not self._session_info.url:
            return
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self._session_info.url)
        self.copy_direct_feedback.trigger()

    def _render_copy_direct_button(self, *_args: object) -> None:
        t = QCoreApplication.translate
        active = self.copy_direct_feedback.active
        self.copy_direct_url_btn.setText(
            t("WebGuest", "Đã chép link") if active else t("WebGuest", "Chép link trực tiếp")
        )

    def _open_qr_zoom_dialog(self) -> None:
        info = self._session_info
        if info is None or self._raw_qr_pixmap is None:
            return
        if self._qr_zoom_dialog is not None and isValid(self._qr_zoom_dialog):
            self._qr_zoom_dialog.close()
        t = QCoreApplication.translate
        dlg = QDialog(self)
        dlg.setObjectName("webGuestQrZoomDialog")
        dlg.setWindowTitle(t("WebGuest", "Mã QR chia sẻ qua trình duyệt"))
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(theme.SPACING[4], theme.SPACING[4], theme.SPACING[4], theme.SPACING[4])
        lay.setSpacing(theme.SPACING[3])
        qr_big = QLabel(dlg)
        qr_big.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_big.setPixmap(qr_matrix_to_pixmap(info.qr_matrix, module_size=9, border=3))
        lay.addWidget(qr_big, 0, Qt.AlignmentFlag.AlignCenter)
        if info.short_url:
            url_lbl = _plain_label(info.short_url, dlg)
            url_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            url_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lay.addWidget(url_lbl)
        if info.pin:
            pin_lbl = _plain_label(
                f"{t('WebGuest', 'PIN:')} {_format_pin(info.pin)}",
                dlg,
            )
            pin_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pin_lbl.setFont(theme.font_for(theme.TextStyle.TITLE, pin_lbl.font()))
            pin_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lay.addWidget(pin_lbl)
        close_btn = AnimatedButton(t("WebGuest", "Đóng"), dlg)
        close_btn.clicked.connect(dlg.close)
        lay.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignCenter)
        self._qr_zoom_dialog = dlg
        dlg.show()

    def _render_copy_short_button(self, *_args: object) -> None:
        t = QCoreApplication.translate
        active = self.copy_short_feedback.active
        self.copy_short_btn.set_icon_name("checkmark" if active else "copy")
        self.copy_short_btn.set_label(
            t("WebGuest", "Đã chép") if active else t("WebGuest", "Sao chép địa chỉ")
        )

    def _copy_pin(self) -> None:
        if not self._session_info or not self._session_info.pin:
            return
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self._session_info.pin)
        self.copy_pin_feedback.trigger()

    def _render_copy_pin_button(self, *_args: object) -> None:
        t = QCoreApplication.translate
        active = self.copy_pin_feedback.active
        self.copy_pin_btn.set_icon_name("checkmark" if active else "copy")
        self.copy_pin_btn.set_label(t("WebGuest", "Đã chép") if active else t("WebGuest", "Sao chép mã PIN"))

    def _toggle_wifi_password_visibility(self, checked: bool) -> None:
        t = QCoreApplication.translate
        self.wifi_password_input.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self.wifi_password_toggle_btn.set_label(
            t("WebGuest", "Ẩn mật khẩu") if checked else t("WebGuest", "Hiện mật khẩu")
        )

    def _toggle_options_panel(self, checked: bool) -> None:
        if checked:
            self._options_anim.expand()
        else:
            self._options_anim.collapse()

    def _toggle_wifi_panel(self, checked: bool) -> None:
        if checked:
            self._wifi_anim.expand()
        else:
            self._wifi_anim.collapse()

    def _generate_wifi_qr(self) -> None:
        ssid = self.wifi_ssid_input.text().strip()
        password = self.wifi_password_input.text()
        security = str(self.wifi_security_combo.currentData() or ("WPA" if password else "nopass"))
        if security == "nopass":
            password = ""
        try:
            matrix = encode_wifi_qr(
                ssid,
                password,
                security=security,
                hidden=self.wifi_hidden_check.isChecked(),
            )
        except ValueError:
            self.wifi_qr_label.setPixmap(QPixmap())
            self.wifi_qr_label.setProperty(theme.TONE_PROPERTY, "danger")
            self.wifi_qr_label.style().unpolish(self.wifi_qr_label)
            self.wifi_qr_label.style().polish(self.wifi_qr_label)
            self.wifi_qr_label.setText(
                QCoreApplication.translate("WebGuest", "Tên mạng hoặc mật khẩu Wi-Fi không hợp lệ.")
            )
            return
        self.wifi_qr_label.setProperty(theme.TONE_PROPERTY, None)
        self.wifi_qr_label.style().unpolish(self.wifi_qr_label)
        self.wifi_qr_label.style().polish(self.wifi_qr_label)
        self.wifi_qr_label.setText("")
        self.wifi_qr_label.setPixmap(qr_matrix_to_pixmap(matrix, module_size=5, border=2))

    def _choose_files(self) -> None:
        t = QCoreApplication.translate
        dialog = file_dialog_factory(self)
        dialog.setObjectName("webGuestPickFilesDialog")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptOpen)
        dialog.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dialog.setWindowTitle(t("WebGuest", "Chọn file chia sẻ qua trình duyệt"))
        dialog.filesSelected.connect(lambda paths: self.stage_paths([Path(p) for p in paths]))
        dialog.finished.connect(functools.partial(self._on_dialog_finished, dialog))
        self._dialogs.append(dialog)
        dialog.open()

    def _choose_folder(self) -> None:
        t = QCoreApplication.translate
        dialog = file_dialog_factory(self)
        dialog.setObjectName("webGuestPickFolderDialog")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptOpen)
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        dialog.setWindowTitle(t("WebGuest", "Chọn thư mục chia sẻ qua trình duyệt"))
        dialog.fileSelected.connect(lambda p: self.stage_paths([Path(p)]) if p else None)
        dialog.finished.connect(functools.partial(self._on_dialog_finished, dialog))
        self._dialogs.append(dialog)
        dialog.open()

    def _on_dialog_finished(self, dialog: QFileDialog, _result: int) -> None:
        if dialog in self._dialogs:
            self._dialogs.remove(dialog)
        if isValid(dialog):
            dialog.deleteLater()

    def _set_progress_display(self, value: object) -> None:
        try:
            frac = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            frac = self.progress_bar.value() / 100.0
        self._progress_display = max(0.0, min(1.0, frac))
        self.progress_bar.update()

    def _on_upload_progress(self, filename: str, current: int, total: int) -> None:
        self._touch_countdown()
        if filename not in self._upload_started_at:
            self._upload_started_at[filename] = (time.monotonic(), current)
        self._active_uploads[filename] = (current, total)
        self._render_progress()

    def _on_peer_upload_aborted(self, _peer_id: str, filename: str, _reason: str) -> None:
        if filename in self._active_uploads:
            self._active_uploads.pop(filename, None)
            self._upload_started_at.pop(filename, None)
            self._render_progress()

    def _on_download_started(self, file_id: str, filename: str, peer_id: str, total: int) -> None:
        self._touch_countdown()
        self._active_downloads[f"{peer_id}:{file_id}"] = (filename, 0, total)
        self._render_progress()

    def _on_download_progressed(self, file_id: str, peer_id: str, sent: int, total: int) -> None:
        self._touch_countdown()
        key = f"{peer_id}:{file_id}"
        cur = self._active_downloads.get(key)
        fname = cur[0] if cur is not None else file_id
        self._active_downloads[key] = (fname, sent, total)
        self._render_progress()

    def _on_download_completed(self, file_id: str, _filename: str, peer_id: str, _sent: int) -> None:
        self._touch_countdown()
        self._active_downloads.pop(f"{peer_id}:{file_id}", None)
        for share_key, fid in self._shared_entry_fids.items():
            if fid == file_id:
                self._download_counts[share_key] = self._download_counts.get(share_key, 0) + 1
                self._rebuild_chat_list()
                break
        self._render_progress()

    def _on_session_extended_remotely(self, remaining_obj: object) -> None:
        if isinstance(remaining_obj, (int, float)) and remaining_obj > 0:
            self._refresh_countdown_deadline(float(remaining_obj))

    def _play_transfer_done_sound(self) -> None:
        now = time.monotonic()
        if self._last_done_sound_at == 0.0 or (now - self._last_done_sound_at) >= _DONE_SOUND_INTERVAL:
            self._last_done_sound_at = now
            sounds.play(SoundCue.TRANSFER_DONE)

    def _ensure_peer_record(self, peer_id: str, peer_name: str, *, online: bool = True) -> bool:
        if not peer_id:
            return False
        cur = self._peer_info_map.get(peer_id)
        if cur is None:
            self._peer_info_map[peer_id] = {
                "id": peer_id,
                "name": peer_name or peer_id[:8],
                "ip": "",
                "online": online,
            }
            return True
        changed = False
        if peer_name and cur.get("name") != peer_name:
            cur["name"] = peer_name
            changed = True
        if bool(cur.get("online")) != online:
            cur["online"] = online
            changed = True
        return changed

    def _on_peers_changed(self, peers_obj: object) -> None:
        self._touch_countdown()
        incoming = [dict(p) for p in peers_obj] if isinstance(peers_obj, list) else []
        online_ids: set[str] = set()
        for p in incoming:
            pid = str(p.get("id", ""))
            if not pid:
                continue
            online_ids.add(pid)
            self._peer_info_map[pid] = {
                "id": pid,
                "name": str(p.get("name") or pid[:8]),
                "ip": str(p.get("ip") or ""),
                "online": True,
            }
        for pid, info in self._peer_info_map.items():
            if pid not in online_ids:
                info["online"] = False
        self._peers = incoming
        if self._selected_peer_id is None and incoming:
            first_pid = str(incoming[0].get("id", ""))
            if first_pid:
                self._selected_peer_id = first_pid
                self._peer_unread[first_pid] = 0
        self._rebuild_peers_list()
        self._sync_chat_header()
        self._rebuild_chat_list()

    def _play_message_sound(self) -> None:
        now = time.monotonic()
        if now - self._last_text_sound_at >= _TEXT_SOUND_MIN_INTERVAL_S:
            self._last_text_sound_at = now
            sounds.play(SoundCue.OFFER_INCOMING)

    def _peer_flash_level(self, peer_id: str, now: float | None = None) -> float:
        deadline = self._peer_flash_until.get(peer_id)
        if deadline is None:
            return 0.0
        cur = time.monotonic() if now is None else now
        remaining = deadline - cur
        if remaining <= 0.0:
            self._peer_flash_until.pop(peer_id, None)
            return 0.0
        progress = max(0.0, min(1.0, 1.0 - (remaining / _PEER_FLASH_DURATION_S)))
        wave = 0.5 * (1.0 + math.cos(2.0 * math.pi * _PEER_FLASH_PULSES * progress))
        return max(0.0, min(1.0, wave * (1.0 - progress)))

    def _trigger_peer_flash(self, peer_id: str) -> None:
        if not peer_id:
            return
        now = time.monotonic()
        self._peer_flash_until[peer_id] = now + _PEER_FLASH_DURATION_S
        level = self._peer_flash_level(peer_id, now)
        for i in range(self.peer_items_layout.count()):
            item = self.peer_items_layout.itemAt(i)
            w = item.widget() if item is not None else None
            if isinstance(w, _PeerItemButton) and w.property("peerId") == peer_id:
                w.set_flash_level(level)
        if not self._peer_flash_timer.isActive():
            self._peer_flash_timer.start()

    def _tick_peer_flash(self) -> None:
        if not isValid(self) or not isValid(self.peer_list_widget):
            return
        now = time.monotonic()
        expired = [pid for pid, deadline in self._peer_flash_until.items() if now >= deadline]
        for pid in expired:
            self._peer_flash_until.pop(pid, None)
        for i in range(self.peer_items_layout.count()):
            item = self.peer_items_layout.itemAt(i)
            w = item.widget() if item is not None else None
            if isinstance(w, _PeerItemButton):
                pid = str(w.property("peerId") or "")
                w.set_flash_level(self._peer_flash_level(pid, now))
        if not self._peer_flash_until:
            self._peer_flash_timer.stop()

    def _select_peer(self, peer_id: str | None) -> None:
        self._selected_peer_id = peer_id
        if peer_id:
            self._peer_unread[peer_id] = 0
            self._peer_flash_until.pop(peer_id, None)
        if not self._peer_flash_until:
            self._peer_flash_timer.stop()
        self._rebuild_peers_list()
        self._sync_chat_header()
        self._sync_staging_tray()
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_upload_completed(self, filename: str, size: int, path_str: str) -> None:
        self._active_uploads.pop(filename, None)
        self._render_progress()
        self._play_transfer_done_sound()
        path_obj = Path(path_str)
        self._received_entries.insert(0, (filename, size, path_obj))
        bucket = self._selected_peer_id or ""
        self._peer_timelines.setdefault(bucket, []).append(
            ("received", (filename, size, path_obj, time.monotonic(), time.time()))
        )
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_peer_upload_completed(
        self, peer_id: str, peer_name: str, filename: str, size: int, path_str: str
    ) -> None:
        self._touch_countdown()
        self._active_uploads.pop(filename, None)
        self._render_progress()
        self._play_transfer_done_sound()
        peer_changed = self._ensure_peer_record(peer_id, peer_name, online=True)
        path_obj = Path(path_str)
        self._received_entries.insert(0, (filename, size, path_obj))
        timeline = self._peer_timelines.setdefault(peer_id, [])
        for idx, (kind, payload) in enumerate(timeline):
            if kind == "pending_upload" and isinstance(payload, str):
                rec = self._pending_uploads.get(payload)
                if rec is not None and rec.get("status") == "accepted" and rec.get("filename") == filename:
                    timeline.pop(idx)
                    self._pending_uploads.pop(payload, None)
                    break
        timeline.append(("received", (filename, size, path_obj, time.monotonic(), time.time())))
        sidebar_dirty = peer_changed
        if self._selected_peer_id is None:
            self._selected_peer_id = peer_id
            self._peer_unread[peer_id] = 0
            sidebar_dirty = True
        elif self._selected_peer_id != peer_id:
            self._peer_unread[peer_id] = self._peer_unread.get(peer_id, 0) + 1
            sidebar_dirty = True
        if sidebar_dirty:
            self._rebuild_peers_list()
            self._sync_chat_header()
        self._trigger_peer_flash(peer_id)
        if self._selected_peer_id == peer_id:
            self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_upload_requested(
        self, upload_id: str, peer_id: str, peer_name: str, filename: str, size: int
    ) -> None:
        self._ensure_peer_record(peer_id, peer_name, online=True)
        self._pending_uploads[upload_id] = {
            "id": upload_id,
            "peer_id": peer_id,
            "filename": filename,
            "size": size,
            "status": "pending",
            "created_at": time.time(),
        }
        self._peer_timelines.setdefault(peer_id, []).append(("pending_upload", upload_id))
        if self._selected_peer_id is None:
            self._selected_peer_id = peer_id
            self._peer_unread[peer_id] = 0
        elif self._selected_peer_id != peer_id:
            self._peer_unread[peer_id] = self._peer_unread.get(peer_id, 0) + 1
        sounds.play(SoundCue.OFFER_INCOMING)
        self._trigger_peer_flash(peer_id)
        self._rebuild_peers_list()
        self._sync_chat_header()
        if self._selected_peer_id == peer_id:
            self._rebuild_chat_list(scroll_to_bottom=True)

    def _respond_upload_request(self, upload_id: str, accept: bool) -> None:
        rec = self._pending_uploads.get(upload_id)
        if rec is None or rec.get("status") != "pending":
            return
        rec["status"] = "accepted" if accept else "rejected"
        if self._host is not None and self._session_active:

            def _resolve(node: Node, uid: str = upload_id, ok: bool = accept) -> None:
                if node._guest_manager is not None:
                    node._guest_manager.resolve_upload_request(uid, ok)

            self._host.call(_resolve)
        self._rebuild_chat_list()

    def _render_progress(self) -> None:
        t = QCoreApplication.translate
        if not self._active_uploads and not self._active_downloads:
            self._last_progress_percent = -1
            self._progress_display = 0.0
            if not self.progress_container.isHidden():
                self.progress_container.setVisible(False)
            return
        if self._active_uploads:
            count = len(self._active_uploads)
            total = sum(max(0, tot) for _, tot in self._active_uploads.values())
            current = sum(
                max(0, min(cur, tot) if tot > 0 else cur) for cur, tot in self._active_uploads.values()
            )
            percent = int((current / total) * 100) if total > 0 else 0
            now = time.monotonic()
            speed_bps = 0.0
            for fname, (cur_b, _tot_b) in self._active_uploads.items():
                started = self._upload_started_at.get(fname)
                if started is not None and (now - started[0]) >= 0.4:
                    delta = max(0, cur_b - started[1])
                    speed_bps += delta / (now - started[0])
            speed_suffix = f" · {format_size(int(speed_bps))}/s" if speed_bps >= 1024 else ""
            size_info = f"({format_size(current)}/{format_size(total)}{speed_suffix})"
            if count == 1:
                filename = next(iter(self._active_uploads))
                label_text = texts.fill(
                    t("WebGuest", "Đang nhận {filename}: {percent}% {size_info}"),
                    filename=filename,
                    percent=str(percent),
                    size_info=size_info,
                )
            else:
                label_text = texts.fill(
                    t("WebGuest", "Đang nhận %n file: {percent}% {size_info}", None, count),
                    percent=str(percent),
                    size_info=size_info,
                )
        else:
            count = len(self._active_downloads)
            total = sum(max(0, tot) for _, _, tot in self._active_downloads.values())
            current = sum(
                max(0, min(cur, tot) if tot > 0 else cur) for _, cur, tot in self._active_downloads.values()
            )
            percent = int((current / total) * 100) if total > 0 else 0
            size_info = f"({format_size(current)}/{format_size(total)})"
            if count == 1:
                filename = next(iter(self._active_downloads.values()))[0]
                label_text = texts.fill(
                    t("WebGuest", "Trình duyệt đang tải {filename}: {percent}% {size_info}"),
                    filename=filename,
                    percent=str(percent),
                    size_info=size_info,
                )
            else:
                label_text = texts.fill(
                    t("WebGuest", "Trình duyệt đang tải %n file: {percent}% {size_info}", None, count),
                    percent=str(percent),
                    size_info=size_info,
                )
        if percent != self._last_progress_percent:
            self._last_progress_percent = percent
            self.progress_bar.setValue(percent)
            motion.animate_value(
                self.progress_bar,
                self._progress_display,
                percent / 100.0,
                motion.FAST,
                self._set_progress_display,
                key="web_guest_bar",
            )
        self.progress_label.setText(label_text)
        if self.progress_container.isHidden():
            self.progress_container.setVisible(True)

    def _send_text(self) -> None:
        staged = list(self.staged_paths())
        text = self.text_input.text().strip()
        if staged:
            if self._selected_scope() in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY):
                self.add_shared_paths(staged)
            else:
                self.clear_staged()
                self.add_shared_paths(staged)
        if not text or self._host is None or not self._session_active:
            return
        if len(text.encode("utf-8")) > 64 * 1024:
            self.info_bar.show_message(
                InfoLevel.ERROR,
                QCoreApplication.translate(
                    "WebGuest",
                    "Tin nhắn vượt quá giới hạn 64 KB. Hãy chia ngắn hoặc gửi dưới dạng tệp.",
                ),
            )
            return
        target_pid = self._selected_peer_id
        host = self._host
        seq = self._session_seq

        def _send(node: Node, msg: str = text, peer_target: str | None = target_pid) -> bool:
            if node._guest_manager is None:
                return False
            node._guest_manager.send_text(msg, peer_id=peer_target)
            return True

        def _on_sent(result: object) -> None:
            if not isValid(self) or seq != self._session_seq or host is not self._host:
                return
            if isinstance(result, BaseException):
                self.info_bar.show_message(
                    InfoLevel.ERROR,
                    QCoreApplication.translate("WebGuest", "Không gửi được tin nhắn: ") + str(result),
                )
                return
            if result:
                self.text_input.clear()
                self._text_entries.insert(0, (True, text))
                bucket = target_pid or ""
                self._peer_timelines.setdefault(bucket, []).append(("text", (True, text, time.time())))
                self._rebuild_chat_list(scroll_to_bottom=True)

        host.call(_send, _on_sent)

    def _on_text_received(self, text: str) -> None:
        self._touch_countdown()
        self._text_entries.insert(0, (False, text))
        bucket = self._selected_peer_id or ""
        self._peer_timelines.setdefault(bucket, []).append(("text", (False, text, time.time())))
        self._play_message_sound()
        if self._selected_peer_id:
            self._trigger_peer_flash(self._selected_peer_id)
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_peer_text_received(self, peer_id: str, peer_name: str, text: str) -> None:
        self._touch_countdown()
        self._ensure_peer_record(peer_id, peer_name, online=True)
        self._text_entries.insert(0, (False, text))
        self._peer_timelines.setdefault(peer_id, []).append(("text", (False, text, time.time())))
        if self._selected_peer_id is None:
            self._selected_peer_id = peer_id
            self._peer_unread[peer_id] = 0
        elif self._selected_peer_id != peer_id:
            self._peer_unread[peer_id] = self._peer_unread.get(peer_id, 0) + 1
        self._play_message_sound()
        self._trigger_peer_flash(peer_id)
        self._rebuild_peers_list()
        self._sync_chat_header()
        if self._selected_peer_id == peer_id:
            self._rebuild_chat_list(scroll_to_bottom=True)

    # ---- Dựng lại danh sách thiết bị & luồng chat từng thiết bị -------------------------------

    @staticmethod
    def _clear_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _refresh_chrome_styles(self) -> None:
        tok = theme.tokens_for(self)
        bcol = tok.border.name()
        surface_bg = tok.surface.name()
        self.left_panel.setStyleSheet(
            f"QFrame#webGuestLeftPanel {{ border: none;"
            f" border-right: 1px solid {bcol}; border-radius: 0px; }}"
        )
        self.right_panel.setStyleSheet(
            f"QFrame#webGuestRightPanel {{ background-color: {surface_bg};"
            f" border: none; border-left: 1px solid {bcol}; border-radius: 0px; }}"
        )
        self.chat_header.setStyleSheet(
            f"QFrame#webGuestChatHeader {{ background-color: transparent;"
            f" border: none; border-bottom: 1px solid {bcol}; border-radius: 0px; }}"
        )
        self.composer.setStyleSheet(
            f"QFrame#webGuestComposer {{ background-color: transparent;"
            f" border: none; border-top: 1px solid {bcol}; border-radius: 0px; }}"
        )
        self.peers_scroll.setStyleSheet(
            "QScrollArea#webGuestPeersScroll, QWidget#webGuestPeersBody { background: transparent; }"
        )
        self.chat_scroll.setStyleSheet(
            "QScrollArea#webGuestChatScroll, QWidget#webGuestChatBody { background: transparent; }"
        )
        self.scroll_area.setStyleSheet(
            "QScrollArea#webGuestScroll, QWidget#webGuestBody, QFrame#webGuestSessionCard"
            " { background: transparent; border: none; }"
        )

    def _scroll_chat_to_bottom(self) -> None:
        if not isValid(self) or not isValid(self.chat_scroll):
            return
        bar = self.chat_scroll.verticalScrollBar()
        if bar is not None:
            bar.setValue(bar.maximum())

    def _on_composer_height_changed(self, _height: int) -> None:
        if not isValid(self) or not isValid(self.chat_scroll):
            return
        bar = self.chat_scroll.verticalScrollBar()
        if bar is not None and bar.maximum() - bar.value() <= 24:
            QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _make_bubble_row(
        self,
        *,
        outgoing: bool,
        obj_name: str,
        borderless: bool = False,
        emphasis: BubbleEmphasis = BubbleEmphasis.NONE,
    ) -> tuple[BubbleRow, _WebGuestCardBubble, QVBoxLayout]:
        bubble = _WebGuestCardBubble(
            Direction.OUT if outgoing else Direction.IN,
            self.chat_list_widget,
            borderless=borderless,
            emphasis=emphasis,
        )
        bubble.setObjectName(obj_name)
        row = BubbleRow(bubble, self.chat_list_widget)
        return row, bubble, bubble.body()

    @staticmethod
    def _make_side_btn(
        icon_name: str,
        label: str,
        parent: QWidget,
        *,
        obj_name: str = "",
        accessible_name: str = "",
        danger: bool = False,
    ) -> _BubbleIconAction:
        btn = _BubbleIconAction(icon_name, parent, danger=danger)
        if obj_name:
            btn.setObjectName(obj_name)
        btn.setText(label)
        btn.setAccessibleName(accessible_name or label)
        return btn

    @staticmethod
    def _apply_thumb_pixmap(
        widget: _ThumbLabel | _ThumbTile, pix: QPixmap | None, *, fallback_name: str = ""
    ) -> None:
        if not isValid(widget):
            return
        if pix is not None and not pix.isNull():
            widget.setPixmap(pix)
        elif fallback_name:
            widget.set_fallback_label(fallback_name)

    def _populate_thumb_grid(
        self,
        grid: _ThumbGrid,
        image_paths: Sequence[Path],
        total_count: int,
    ) -> None:
        grid.set_max_width(self._chat_bubble_max_width())
        show_paths = image_paths[:THUMB_GRID_MAX_TILES]
        created = grid.reserve_placeholders(show_paths, total_count)
        dpr = self.devicePixelRatioF()
        for _idx, tile, img_path in created:
            tile.setToolTip(safe_tooltip(img_path.name))
            req_path = img_path if img_path.is_absolute() else img_path.resolve()
            self._thumbs.request(
                req_path,
                functools.partial(self._apply_thumb_pixmap, tile, fallback_name=img_path.name),
                size=180,
                dpr=dpr,
            )

    def _make_shared_delete_callback(self, entries: Sequence[tuple[Path, str]]) -> Callable[[Path], bool]:
        key_queues: dict[str, list[str]] = {}
        for p, k in entries:
            if k:
                key_queues.setdefault(os.path.normcase(os.fspath(p)), []).append(k)

        def _delete(target: Path) -> bool:
            q = key_queues.get(os.path.normcase(os.fspath(target)))
            if not q:
                return False
            return self.remove_shared_keys([q.pop(0)])

        return _delete

    def _build_shared_bubble(self, entry: tuple[Path, str], tok: theme.Tokens) -> QWidget:
        p, share_key = entry
        t = QCoreApplication.translate
        is_dir = p.is_dir()
        is_media = not is_dir and is_visual_media(p)
        is_video = not is_dir and is_video_thumbnailable(p)

        if is_dir:
            stats = self._folder_stats.get(p)
            if stats is not None:
                fcount, fbytes = stats
                suffix = "+" if fcount >= 5000 else ""
                meta = f"{t('WebGuest', 'Thư mục')} · {fcount}{suffix} file · {format_size(fbytes)}"
            else:
                self._scan_folder_async(p)
                meta = t("WebGuest", "Thư mục")
        else:
            meta = format_size(_safe_path_size(p))
        dl_cnt = self._download_counts.get(share_key, 0) if share_key else 0
        if dl_cnt > 0:
            meta = f"{meta} · {t('WebGuest', 'Đã tải %n lượt', None, dl_cnt)}"

        row, bubble, inner = self._make_bubble_row(
            outgoing=True, obj_name="webGuestSharedRow", borderless=is_media
        )
        rm_btn = self._make_side_btn(
            "dismiss",
            t("WebGuest", "Bỏ"),
            bubble,
            obj_name="webGuestRemoveSharedBtn",
            accessible_name=texts.fill(t("WebGuest", "Bỏ {name} khỏi danh sách chia sẻ"), name=p.name),
            danger=True,
        )
        if share_key:
            rm_btn.clicked.connect(functools.partial(self.remove_shared_keys, [share_key]))
        else:
            rm_btn.clicked.connect(functools.partial(self.remove_shared_path, p))
        side_btns: list[QWidget] = [rm_btn]
        if not is_dir and not is_media and is_readable_document(p.name) and p.is_file():
            read_btn = self._make_side_btn(
                "document",
                t("WebGuest", "Đọc tệp"),
                bubble,
                obj_name="webGuestReadSharedBtn",
            )
            read_btn.clicked.connect(functools.partial(self._open_document_preview, p))
            side_btns.append(read_btn)
        more_btn = self._make_side_btn(
            "more_horizontal",
            t("WebGuest", "Xem chi tiết tệp"),
            bubble,
            obj_name="webGuestSingleMoreBtn",
        )
        more_btn.clicked.connect(functools.partial(self._open_shared_group_dialog, [(p, share_key)]))
        side_btns.append(more_btn)
        bubble.set_side_buttons(side_btns)

        if is_media:
            thumb = _ThumbLabel(bubble)
            thumb.setObjectName("webGuestSinglePhoto")
            thumb.set_video(is_video)
            thumb.setCursor(Qt.CursorShape.PointingHandCursor)
            thumb.setToolTip(safe_tooltip(f"{p.name} · {meta}"))
            thumb.setAccessibleName(p.name)
            del_cb = self._make_shared_delete_callback([(p, share_key)]) if share_key else None
            if is_video and shell.is_safe_to_open(p):
                thumb.clicked.connect(functools.partial(self._open_received, p))
            else:
                thumb.clicked.connect(functools.partial(self._open_thumb_preview, p, on_delete=del_cb))
            inner.addWidget(thumb, 0, Qt.AlignmentFlag.AlignLeft)
            bubble.bind_media(photo_label=thumb)
            bubble.set_available_card_width(self._chat_bubble_max_width())
            req_path = p if p.is_absolute() else p.resolve()
            self._thumbs.request(
                req_path,
                functools.partial(self._apply_thumb_pixmap, thumb, fallback_name=p.name),
                size=THUMB_SINGLE_WIDTH,
                dpr=self.devicePixelRatioF(),
            )
            return row

        warm_mono = bubble.is_warm_mono_out()
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(theme.SPACING[1])
        ico = QLabel(bubble)
        ico.setPixmap(
            file_type_pixmap(
                p.name,
                is_dir=is_dir,
                size=24,
                tokens=tok,
                dpr=float(self.devicePixelRatioF() or 1.0),
                inverted=warm_mono,
            )
        )
        ico.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(ico, 0, Qt.AlignmentFlag.AlignVCenter)

        max_name_w = max(140, self._chat_bubble_max_width() - 60)
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)
        name_lbl = _ElidedLabel(p.name, bubble, max_hint_width=max_name_w, inverted=warm_mono)
        name_font = theme.font_for(theme.TextStyle.BODY, name_lbl.font())
        name_font.setWeight(QFont.Weight.DemiBold)
        name_lbl.setFont(name_font)
        name_lbl.setToolTip(safe_tooltip(str(p)))
        meta_lbl = _ElidedLabel(meta, bubble, max_hint_width=max_name_w, muted=True, inverted=warm_mono)
        meta_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, meta_lbl.font()))
        info_col.addWidget(name_lbl)
        info_col.addWidget(meta_lbl)
        top.addLayout(info_col, 1)
        inner.addLayout(top)
        bubble.set_clickable(True)
        if not is_dir and is_readable_document(p.name) and p.is_file():
            bubble.clicked.connect(functools.partial(self._open_document_preview, p))
        else:
            bubble.clicked.connect(functools.partial(self._open_shared_group_dialog, [(p, share_key)]))
        return row

    def _build_received_bubble(self, name: str, size: int, path: Path, tok: theme.Tokens) -> QWidget:
        t = QCoreApplication.translate
        is_media = is_visual_media(path)
        is_video = is_video_thumbnailable(path)
        meta = format_size(size)
        row, bubble, inner = self._make_bubble_row(
            outgoing=False, obj_name="webGuestReceivedRow", borderless=is_media
        )

        side_btns: list[QWidget] = []
        if is_readable_document(name) and path.is_file():
            read_btn = self._make_side_btn(
                "document",
                t("WebGuest", "Đọc tệp"),
                bubble,
                obj_name="webGuestOpenReceivedBtn",
            )
            read_btn.clicked.connect(functools.partial(self._open_document_preview, path))
            side_btns.append(read_btn)
        elif shell.is_safe_to_open(path):
            open_btn = self._make_side_btn(
                "play" if is_video else "document",
                t("WebGuest", "Phát video") if is_video else t("WebGuest", "Mở file"),
                bubble,
                obj_name="webGuestOpenReceivedBtn",
            )
            open_btn.clicked.connect(functools.partial(self._open_received, path))
            side_btns.append(open_btn)
        reveal_btn = self._make_side_btn(
            "folder_open",
            t("WebGuest", "Hiện trong thư mục"),
            bubble,
            obj_name="webGuestRevealReceivedBtn",
        )
        reveal_btn.clicked.connect(functools.partial(self._reveal_received, path))
        side_btns.append(reveal_btn)
        more_btn = self._make_side_btn(
            "more_horizontal",
            t("WebGuest", "Xem chi tiết tệp"),
            bubble,
            obj_name="webGuestSingleMoreBtn",
        )
        more_btn.clicked.connect(functools.partial(self._open_received_group_dialog, [(name, size, path)]))
        side_btns.append(more_btn)
        bubble.set_side_buttons(side_btns)

        if is_media:
            thumb = _ThumbLabel(bubble)
            thumb.setObjectName("webGuestSinglePhoto")
            thumb.set_video(is_video)
            thumb.setCursor(Qt.CursorShape.PointingHandCursor)
            thumb.setToolTip(safe_tooltip(f"{name} · {meta}"))
            thumb.setAccessibleName(name)
            if is_video and shell.is_safe_to_open(path):
                thumb.clicked.connect(functools.partial(self._open_received, path))
            else:
                thumb.clicked.connect(functools.partial(self._open_thumb_preview, path))
            inner.addWidget(thumb, 0, Qt.AlignmentFlag.AlignLeft)
            bubble.bind_media(photo_label=thumb)
            bubble.set_available_card_width(self._chat_bubble_max_width())
            req_path = path if path.is_absolute() else path.resolve()
            self._thumbs.request(
                req_path,
                functools.partial(self._apply_thumb_pixmap, thumb, fallback_name=name),
                size=THUMB_SINGLE_WIDTH,
                dpr=self.devicePixelRatioF(),
            )
            return row

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(theme.SPACING[1])
        ico = QLabel(bubble)
        ico.setPixmap(
            file_type_pixmap(
                name,
                size=24,
                tokens=tok,
                dpr=float(self.devicePixelRatioF() or 1.0),
            )
        )
        ico.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(ico, 0, Qt.AlignmentFlag.AlignVCenter)

        max_name_w = max(140, self._chat_bubble_max_width() - 60)
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)
        name_lbl = _ElidedLabel(name, bubble, max_hint_width=max_name_w)
        name_font = theme.font_for(theme.TextStyle.BODY, name_lbl.font())
        name_font.setWeight(QFont.Weight.DemiBold)
        name_lbl.setFont(name_font)
        name_lbl.setToolTip(safe_tooltip(str(path)))
        meta_lbl = _ElidedLabel(meta, bubble, max_hint_width=max_name_w, muted=True)
        meta_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, meta_lbl.font()))
        info_col.addWidget(name_lbl)
        info_col.addWidget(meta_lbl)
        top.addLayout(info_col, 1)
        inner.addLayout(top)
        bubble.set_clickable(True)
        if is_readable_document(name) and path.is_file():
            bubble.clicked.connect(functools.partial(self._open_document_preview, path))
        else:
            bubble.clicked.connect(functools.partial(self._open_received_group_dialog, [(name, size, path)]))
        return row

    def _build_received_group_bubble(
        self,
        group_key: str,
        entries: Sequence[tuple[str, int, Path]],
        tok: theme.Tokens,
    ) -> QWidget:
        del group_key
        t = QCoreApplication.translate
        count = len(entries)
        total_size = sum(max(0, sz) for _, sz, _ in entries)
        all_images = all(is_visual_media(p) for _, _, p in entries)
        clean_photo_grid = all_images

        row, bubble, inner = self._make_bubble_row(
            outgoing=False,
            obj_name="webGuestReceivedGroupRow",
            borderless=clean_photo_grid,
        )

        reveal_btn = self._make_side_btn(
            "folder_open",
            t("WebGuest", "Hiện trong thư mục"),
            bubble,
            obj_name="webGuestRevealGroupBtn",
        )
        reveal_btn.clicked.connect(functools.partial(self._reveal_received_group, [p for _, _, p in entries]))
        list_lbl = t("WebGuest", "Xem danh sách (%n)", None, count)
        list_btn = self._make_side_btn(
            "more_horizontal",
            list_lbl,
            bubble,
            obj_name="webGuestToggleGroupBtn",
        )
        list_btn.clicked.connect(functools.partial(self._open_received_group_dialog, list(entries)))
        bubble.set_side_buttons((reveal_btn, list_btn))

        image_paths = [p for _, _, p in entries if is_visual_media(p)]
        if clean_photo_grid:
            grid = _ThumbGrid(bubble)
            grid.tile_clicked.connect(functools.partial(self._open_thumb_preview, batch=image_paths))
            self._populate_thumb_grid(grid, image_paths, len(image_paths))
            inner.addWidget(grid, 0, Qt.AlignmentFlag.AlignLeft)
            bubble.bind_media(photo_grid=grid)
            bubble.set_available_card_width(self._chat_bubble_max_width())
            bubble.setToolTip(
                safe_tooltip(f"{t('WebGuest', 'Đã nhận %n ảnh', None, count)} · {format_size(total_size)}")
            )
            return row

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(theme.SPACING[1])
        ico = QLabel(bubble)
        ico.setPixmap(icons.pixmap("image" if all_images else "document", 20, tok.text_muted))
        ico.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(ico, 0, Qt.AlignmentFlag.AlignVCenter)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)
        title_text = (
            t("WebGuest", "Đã nhận %n ảnh", None, count)
            if all_images
            else t("WebGuest", "Đã nhận %n file", None, count)
        )
        title_lbl = _plain_label(title_text, bubble)
        title_font = theme.font_for(theme.TextStyle.BODY, title_lbl.font())
        title_font.setWeight(QFont.Weight.DemiBold)
        title_lbl.setFont(title_font)
        meta_lbl = _plain_label(format_size(total_size), bubble)
        meta_lbl.setProperty(theme.TONE_PROPERTY, "muted")
        meta_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, meta_lbl.font()))
        info_col.addWidget(title_lbl)
        info_col.addWidget(meta_lbl)
        top.addLayout(info_col, 1)
        inner.addLayout(top)

        if len(image_paths) >= 2:
            grid = _ThumbGrid(bubble)
            grid.tile_clicked.connect(functools.partial(self._open_thumb_preview, batch=image_paths))
            self._populate_thumb_grid(grid, image_paths, len(image_paths))
            inner.addWidget(grid, 0, Qt.AlignmentFlag.AlignLeft)
            bubble.bind_media(photo_grid=grid)
            bubble.set_available_card_width(self._chat_bubble_max_width())
        else:
            preview_names = ", ".join(n for n, _, _ in entries[:3])
            if count > 3:
                preview_names += ", " + t("WebGuest", "và %n file khác", None, count - 3)
            summary_lbl = _ElidedLabel(
                preview_names,
                bubble,
                max_hint_width=max(160, self._chat_bubble_max_width() - 36),
                muted=True,
            )
            summary_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, summary_lbl.font()))
            inner.addWidget(summary_lbl)
        return row

    def _build_shared_group_bubble(
        self,
        group_key: str,
        entries: Sequence[tuple[Path, str]],
        tok: theme.Tokens,
    ) -> QWidget:
        del group_key
        t = QCoreApplication.translate
        paths = [p for p, _ in entries]
        keys = [k for _, k in entries if k]
        count = len(paths)
        total_size = sum(_safe_path_size(p) for p in paths if not p.is_dir())
        all_images = all(not p.is_dir() and is_visual_media(p) for p in paths)
        clean_photo_grid = all_images

        row, bubble, inner = self._make_bubble_row(
            outgoing=True,
            obj_name="webGuestSharedGroupRow",
            borderless=clean_photo_grid,
        )

        rm_all_btn = self._make_side_btn(
            "dismiss",
            t("WebGuest", "Bỏ tất cả"),
            bubble,
            obj_name="webGuestRemoveSharedGroupBtn",
            danger=True,
        )
        if keys:
            rm_all_btn.clicked.connect(functools.partial(self.remove_shared_keys, keys))
        else:
            rm_all_btn.clicked.connect(functools.partial(self.remove_shared_paths, list(paths)))
        list_lbl = t("WebGuest", "Xem danh sách (%n)", None, count)
        list_btn = self._make_side_btn(
            "more_horizontal",
            list_lbl,
            bubble,
            obj_name="webGuestToggleSharedGroupBtn",
        )
        list_btn.clicked.connect(functools.partial(self._open_shared_group_dialog, list(entries)))
        bubble.set_side_buttons((rm_all_btn, list_btn))

        image_entries = [(p, k) for p, k in entries if not p.is_dir() and is_visual_media(p)]
        image_paths = [p for p, _ in image_entries]
        del_cb = self._make_shared_delete_callback(image_entries) if image_entries else None
        if clean_photo_grid:
            grid = _ThumbGrid(bubble)
            grid.tile_clicked.connect(
                functools.partial(self._open_thumb_preview, batch=image_paths, on_delete=del_cb)
            )
            self._populate_thumb_grid(grid, image_paths, len(image_paths))
            inner.addWidget(grid, 0, Qt.AlignmentFlag.AlignLeft)
            bubble.bind_media(photo_grid=grid)
            bubble.set_available_card_width(self._chat_bubble_max_width())
            meta_tip = format_size(total_size) if total_size > 0 else t("WebGuest", "%n mục", None, count)
            bubble.setToolTip(safe_tooltip(f"{t('WebGuest', 'Đã chia sẻ %n ảnh', None, count)} · {meta_tip}"))
            return row

        warm_mono = bubble.is_warm_mono_out()
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(theme.SPACING[1])
        ico = QLabel(bubble)
        ico_col = tok.surface if warm_mono else tok.text_muted
        ico.setPixmap(icons.pixmap("image" if all_images else "document", 20, ico_col))
        ico.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(ico, 0, Qt.AlignmentFlag.AlignVCenter)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)
        title_text = (
            t("WebGuest", "Đã chia sẻ %n ảnh", None, count)
            if all_images
            else t("WebGuest", "Đã chia sẻ %n file", None, count)
        )
        title_lbl = _ElidedLabel(
            title_text,
            bubble,
            max_hint_width=self._chat_bubble_max_width() - 60,
            inverted=warm_mono,
        )
        title_font = theme.font_for(theme.TextStyle.BODY, title_lbl.font())
        title_font.setWeight(QFont.Weight.DemiBold)
        title_lbl.setFont(title_font)
        meta_text = format_size(total_size) if total_size > 0 else t("WebGuest", "%n mục", None, count)
        meta_lbl = _ElidedLabel(
            meta_text,
            bubble,
            max_hint_width=self._chat_bubble_max_width() - 60,
            muted=True,
            inverted=warm_mono,
        )
        meta_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, meta_lbl.font()))
        info_col.addWidget(title_lbl)
        info_col.addWidget(meta_lbl)
        top.addLayout(info_col, 1)
        inner.addLayout(top)

        if len(image_paths) >= 2:
            grid = _ThumbGrid(bubble)
            grid.tile_clicked.connect(
                functools.partial(self._open_thumb_preview, batch=image_paths, on_delete=del_cb)
            )
            self._populate_thumb_grid(grid, image_paths, len(image_paths))
            inner.addWidget(grid, 0, Qt.AlignmentFlag.AlignLeft)
            bubble.bind_media(photo_grid=grid)
            bubble.set_available_card_width(self._chat_bubble_max_width())
        else:
            preview_names = ", ".join(p.name for p in paths[:3])
            if count > 3:
                preview_names += ", " + t("WebGuest", "và %n mục khác", None, count - 3)
            summary_lbl = _ElidedLabel(
                preview_names,
                bubble,
                max_hint_width=max(160, self._chat_bubble_max_width() - 36),
                muted=True,
                inverted=warm_mono,
            )
            summary_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, summary_lbl.font()))
            inner.addWidget(summary_lbl)
        return row

    def _build_pending_upload_bubble(self, upload_id: str, tok: theme.Tokens) -> QWidget:
        t = QCoreApplication.translate
        rec = self._pending_uploads.get(upload_id, {})
        name = str(rec.get("filename") or "")
        size = int(rec.get("size") or 0)
        status = str(rec.get("status") or "pending")

        row, bubble, inner = self._make_bubble_row(
            outgoing=False,
            obj_name="webGuestPendingUploadRow",
            emphasis=BubbleEmphasis.ATTENTION if status == "pending" else BubbleEmphasis.NONE,
        )
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(theme.SPACING[1])
        ico = QLabel(bubble)
        ico.setPixmap(file_type_pixmap(name, size=24, tokens=tok, dpr=float(self.devicePixelRatioF() or 1.0)))
        ico.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(ico, 0, Qt.AlignmentFlag.AlignVCenter)

        max_name_w = max(140, self._chat_bubble_max_width() - 60)
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)
        name_lbl = _ElidedLabel(name, bubble, max_hint_width=max_name_w)
        name_font = theme.font_for(theme.TextStyle.BODY, name_lbl.font())
        name_font.setWeight(QFont.Weight.DemiBold)
        name_lbl.setFont(name_font)
        name_lbl.setToolTip(safe_tooltip(name))

        if status == "pending":
            status_lbl = t("WebGuest", "Chờ xác nhận")
        elif status == "accepted":
            status_lbl = t("WebGuest", "Đang nhận…")
        elif status == "rejected":
            status_lbl = t("WebGuest", "Đã từ chối")
        else:
            status_lbl = t("WebGuest", "Đã hủy")
        meta_text = f"{format_size(size)} · {status_lbl}" if size > 0 else status_lbl
        meta_lbl = _plain_label(meta_text, bubble)
        meta_lbl.setProperty(theme.TONE_PROPERTY, "muted")
        meta_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, meta_lbl.font()))
        info_col.addWidget(name_lbl)
        info_col.addWidget(meta_lbl)
        top.addLayout(info_col, 1)
        inner.addLayout(top)

        if status == "pending":
            actions = QHBoxLayout()
            actions.setSpacing(theme.SPACING[1])
            actions.addStretch(1)
            reject_btn = AnimatedButton(t("WebGuest", "Từ chối"), bubble)
            reject_btn.setObjectName("webGuestRejectUploadBtn")
            reject_btn.clicked.connect(functools.partial(self._respond_upload_request, upload_id, False))
            actions.addWidget(reject_btn)
            accept_btn = AnimatedButton(t("WebGuest", "Chấp nhận"), bubble, primary=True)
            accept_btn.setObjectName("webGuestAcceptUploadBtn")
            accept_btn.clicked.connect(functools.partial(self._respond_upload_request, upload_id, True))
            actions.addWidget(accept_btn)
            inner.addLayout(actions)
        return row

    def _build_text_bubble(
        self, is_host: bool, text: str, tok: theme.Tokens, *, sent_at: float = 0.0
    ) -> QWidget:
        t = QCoreApplication.translate
        row = _HoverActionRow(self.chat_list_widget)
        outer = QHBoxLayout(row)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        bubble = QFrame(row)
        bubble.setObjectName("webGuestTextRow")
        bubble.setMinimumWidth(0)
        bubble.setMaximumWidth(self._chat_bubble_max_width())
        bubble.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        inner = QVBoxLayout(bubble)
        inner.setContentsMargins(15, 9, 15, 9)
        inner.setSpacing(2)

        dark = theme.is_dark_palette(self.palette())
        warm_mono_out = is_host and dark and theme.current_accent() == "graphite"
        base_bg = tok.bubble_out.name() if is_host else tok.bubble_in.name()
        bg = tok.text.name() if warm_mono_out else base_bg
        fg = tok.surface.name() if warm_mono_out else tok.text.name()
        border_rule = f"1px solid {tok.border.name()}" if (not is_host and not dark) else "none"
        bubble.setStyleSheet(
            f"QFrame#webGuestTextRow {{ background-color: {bg}; border: {border_rule}; border-radius: 18px;}}"
        )
        if sent_at > 0.0:
            bubble.setToolTip(full_timestamp_text(sent_at))

        body_lbl = WrapAnywhereLabel(text, bubble)
        body_lbl.setTextFormat(Qt.TextFormat.PlainText)
        body_lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        if warm_mono_out:
            body_lbl.setStyleSheet(f"color: {fg};")
        rich = _linkify_text(text)
        if rich is not None:
            body_lbl.setTextFormat(Qt.TextFormat.RichText)
            body_lbl.setOpenExternalLinks(True)
            body_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            body_lbl.setText(rich)
        else:
            body_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        max_text_w = max(140, self._chat_bubble_max_width() - 30)
        fm = body_lbl.fontMetrics()
        natural_w = max((fm.horizontalAdvance(line) for line in text.splitlines()), default=0)
        if natural_w <= max_text_w:
            body_lbl.setWordWrap(False)
        else:
            body_lbl.setWordWrap(True)
            vp_w = self.chat_scroll.viewport().width()
            min_w = min(max_text_w, max(140, vp_w - 84)) if vp_w > 120 else max_text_w
            body_lbl.setMinimumWidth(min_w)
        inner.addWidget(body_lbl)

        copy_tip = t("WebGuest", "Sao chép")
        copy_btn = IconButton("copy", copy_tip, row, show_text=False)
        copy_btn.setObjectName("webGuestCopyTextItemBtn")
        copy_btn.setProperty("sideCircleAction", "true")
        copy_btn.setFixedSize(28, 28)
        copy_btn.setIconSize(QSize(15, 15))
        copy_btn.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        row.bind_action(copy_btn)
        fb = CopiedFeedback(copy_btn)

        def _sync_copy_btn(active: bool, btn: IconButton = copy_btn, holder: _HoverActionRow = row) -> None:
            lbl = t("WebGuest", "Đã chép") if active else t("WebGuest", "Sao chép")
            btn.set_icon_name("checkmark" if active else "copy")
            btn.set_label(lbl)
            holder.set_pinned(active)

        fb.active_changed.connect(_sync_copy_btn)
        copy_btn.clicked.connect(functools.partial(self._copy_text_entry, text, fb))

        if is_host:
            outer.addStretch(1)
            outer.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignVCenter)
            outer.addWidget(bubble)
        else:
            outer.addWidget(bubble)
            outer.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignVCenter)
            outer.addStretch(1)
        return row

    def _known_peers_for_sidebar(self) -> list[dict[str, Any]]:
        seen: set[str] = set()
        items: list[dict[str, Any]] = []
        for p in self._peers:
            pid = str(p.get("id", ""))
            if pid and pid not in seen:
                seen.add(pid)
                items.append(self._peer_info_map.get(pid, p))
        for pid, entries in self._peer_timelines.items():
            if pid and pid not in seen and entries:
                seen.add(pid)
                items.append(
                    self._peer_info_map.get(pid, {"id": pid, "name": pid[:8], "ip": "", "online": False})
                )
        return items

    def _rebuild_peers_list(self) -> None:
        t = QCoreApplication.translate
        self.peers_scroll.setUpdatesEnabled(False)
        try:
            self._clear_layout(self.peer_items_layout)
            peers = self._known_peers_for_sidebar()
            self.peers_title_label.setText(t("WebGuest", "Thiết bị (%n)", None, len(peers)))
            if not peers:
                self.peers_empty_label.setVisible(True)
                self.peer_list_widget.setVisible(False)
                self.left_panel.setVisible(False)
                return
            self.left_panel.setVisible(True)
            self.peers_empty_label.setVisible(False)
            self.peer_list_widget.setVisible(True)
            all_btn = _PeerItemButton(
                title=t("WebGuest", "Tất cả trình duyệt"),
                subtitle=t("WebGuest", "Chia sẻ chung"),
                online=any(bool(p.get("online")) for p in peers),
                selected=self._selected_peer_id is None,
                unread=0,
                flash_level=0.0,
                parent=self.peer_list_widget,
            )
            all_btn.setProperty("peerId", "")
            all_btn.clicked.connect(functools.partial(self._select_peer, None))
            self.peer_items_layout.addWidget(all_btn)
            for p in peers:
                pid = str(p.get("id", ""))
                name = str(p.get("name") or pid[:8])
                ip = str(p.get("ip") or "")
                online = bool(p.get("online"))
                unread = self._peer_unread.get(pid, 0)
                status_lbl = t("WebGuest", "Trực tuyến") if online else t("WebGuest", "Ngoại tuyến")
                sub = f"{ip} · {status_lbl}" if ip else status_lbl
                is_sel = pid == self._selected_peer_id
                btn = _PeerItemButton(
                    title=name,
                    subtitle=sub,
                    online=online,
                    selected=is_sel,
                    unread=unread,
                    flash_level=self._peer_flash_level(pid),
                    parent=self.peer_list_widget,
                )
                btn.setAccessibleName(f"{name} - {sub}")
                btn.setProperty("peerId", pid)
                btn.clicked.connect(functools.partial(self._select_peer, pid))
                self.peer_items_layout.addWidget(btn)
        finally:
            self.peers_scroll.setUpdatesEnabled(True)

    def _sync_chat_header(self) -> None:
        t = QCoreApplication.translate
        pid = self._selected_peer_id
        if pid and pid in self._peer_info_map:
            info = self._peer_info_map[pid]
            name = str(info.get("name") or pid[:8])
            ip = str(info.get("ip") or "")
            online = bool(info.get("online"))
            status_lbl = t("WebGuest", "Trực tuyến") if online else t("WebGuest", "Ngoại tuyến")
            self.chat_peer_avatar.set_presence(Presence.ONLINE if online else Presence.OFFLINE, animate=False)
            self.chat_peer_avatar.setVisible(True)
            self.chat_peer_title.setText(name)
            self.chat_peer_sub.setText(f"{ip} · {status_lbl}" if ip else status_lbl)
            self.chat_peer_sub.setVisible(True)
        else:
            self.chat_peer_avatar.setVisible(False)
            self.chat_peer_title.setText(t("WebGuest", "Tất cả trình duyệt"))
            self.chat_peer_sub.setText(t("WebGuest", "Chia sẻ file và tin nhắn chung cho mọi máy khách"))
            self.chat_peer_sub.setVisible(True)
        self._sync_peer_receive_dir()

    def set_peer_receive_dir(self, peer_id: str, path: Path | None) -> None:
        """Đặt hoặc xóa (`None`) thư mục nhận riêng cho thiết bị Web Guest `peer_id`."""
        if not peer_id:
            return
        if path is None:
            self._peer_receive_dirs.pop(peer_id, None)
        else:
            self._peer_receive_dirs[peer_id] = Path(path)
        if self._host is not None and self._session_active:
            target = self._peer_receive_dirs.get(peer_id)

            def _apply(node: Node, pid: str = peer_id, folder: Path | None = target) -> None:
                if node._guest_manager is not None:
                    node._guest_manager.set_peer_upload_dir(pid, folder)

            self._host.call(_apply)
        self._sync_peer_receive_dir()

    def _choose_peer_receive_dir(self) -> None:
        peer_id = self._selected_peer_id
        if not peer_id:
            return
        dialog = file_dialog_factory(self)
        dialog.setObjectName("webGuestPickPeerDirDialog")
        dialog.setWindowTitle(QCoreApplication.translate("WebGuest", "Chọn thư mục nhận cho máy này"))
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        cur = self._peer_receive_dirs.get(peer_id)
        if cur is not None:
            dialog.setDirectory(str(cur))
        dialog.fileSelected.connect(
            lambda p, pid=peer_id: self.set_peer_receive_dir(pid, Path(p)) if p else None
        )
        dialog.finished.connect(functools.partial(self._on_dialog_finished, dialog))
        self._dialogs.append(dialog)
        dialog.open()

    def _reset_peer_receive_dir(self) -> None:
        if self._selected_peer_id:
            self.set_peer_receive_dir(self._selected_peer_id, None)

    def _sync_peer_receive_dir(self) -> None:
        t = QCoreApplication.translate
        pid = self._selected_peer_id
        if not pid:
            self.peer_recv_dir_value.setText(t("WebGuest", "Chọn thiết bị để đặt riêng"))
            self.peer_recv_dir_value.setToolTip("")
            self.peer_recv_dir_change_btn.setEnabled(False)
            self.peer_recv_dir_reset_btn.setVisible(False)
            return
        self.peer_recv_dir_change_btn.setEnabled(True)
        custom = self._peer_receive_dirs.get(pid)
        if custom is not None:
            path_str = str(custom)
            self.peer_recv_dir_value.setText(path_str)
            self.peer_recv_dir_value.setToolTip(safe_tooltip(path_str))
            self.peer_recv_dir_reset_btn.setVisible(True)
        else:
            self.peer_recv_dir_value.setText(t("WebGuest", "Theo mặc định chung"))
            self.peer_recv_dir_value.setToolTip("")
            self.peer_recv_dir_reset_btn.setVisible(False)

    @staticmethod
    def _unwrap_received(payload: Any) -> tuple[str, int, Path, float]:
        if len(payload) >= 4:
            return str(payload[0]), int(payload[1]), Path(payload[2]), float(payload[3])
        return str(payload[0]), int(payload[1]), Path(payload[2]), 0.0

    @staticmethod
    def _unwrap_shared(payload: Any) -> tuple[Path, float]:
        if isinstance(payload, tuple) and len(payload) >= 2:
            return Path(payload[0]), float(payload[1])
        return Path(payload), 0.0

    @staticmethod
    def _within_group_window(ts_a: float, ts_b: float, window: float) -> bool:
        if ts_a <= 0.0 and ts_b <= 0.0:
            return True
        if ts_a <= 0.0 or ts_b <= 0.0:
            return False
        return abs(ts_b - ts_a) <= window

    @staticmethod
    def _received_wall_ts(payload: Any) -> float:
        return float(payload[4]) if len(payload) >= 5 else 0.0

    @staticmethod
    def _shared_wall_ts(payload: Any) -> float:
        return float(payload[2]) if isinstance(payload, tuple) and len(payload) >= 3 else 0.0

    @staticmethod
    def _shared_key(payload: Any) -> str:
        return str(payload[3]) if isinstance(payload, tuple) and len(payload) >= 4 else ""

    @staticmethod
    def _shared_batch(payload: Any) -> str:
        return str(payload[4]) if isinstance(payload, tuple) and len(payload) >= 5 else ""

    def _group_timeline_items(
        self, bucket: str, items: Sequence[tuple[str, Any]]
    ) -> list[tuple[str, Any, float]]:
        grouped: list[tuple[str, Any, float]] = []
        idx = 0
        n = len(items)
        while idx < n:
            kind, payload = items[idx]
            if kind == "received":
                name0, size0, path0, ts0 = self._unwrap_received(payload)
                wall0 = self._received_wall_ts(payload)
                run: list[tuple[str, int, Path]] = [(name0, size0, path0)]
                prev_ts = ts0
                j = idx + 1
                while j < n and items[j][0] == "received":
                    nj, sj, pj, tsj = self._unwrap_received(items[j][1])
                    if not self._within_group_window(prev_ts, tsj, _RECEIVED_GROUP_WINDOW):
                        break
                    run.append((nj, sj, pj))
                    prev_ts = tsj
                    j += 1
                if len(run) >= _GROUP_MIN_ITEMS:
                    grouped.append(("received_group", (f"rg:{bucket}:{idx}:{path0}", run), wall0))
                else:
                    for item in run:
                        grouped.append(("received", item, wall0))
                idx = j
            elif kind == "shared":
                p0, ts0 = self._unwrap_shared(payload)
                wall0 = self._shared_wall_ts(payload)
                k0 = self._shared_key(payload)
                b0 = self._shared_batch(payload)
                srun: list[tuple[Path, str]] = [(p0, k0)]
                prev_ts = ts0
                j = idx + 1
                while j < n and items[j][0] == "shared":
                    pj, tsj = self._unwrap_shared(items[j][1])
                    bj = self._shared_batch(items[j][1])
                    if b0 or bj:
                        if b0 != bj:
                            break
                    elif not self._within_group_window(prev_ts, tsj, _SHARED_GROUP_WINDOW):
                        break
                    srun.append((pj, self._shared_key(items[j][1])))
                    prev_ts = tsj
                    j += 1
                if len(srun) >= _GROUP_MIN_ITEMS:
                    gkey = f"sg:{bucket}:{k0}" if k0 else f"sg:{bucket}:{idx}:{p0}"
                    grouped.append(("shared_group", (gkey, srun), wall0))
                else:
                    for item_s in srun:
                        grouped.append(("shared", item_s, wall0))
                idx = j
            elif kind == "pending_upload":
                rec = self._pending_uploads.get(str(payload))
                wall_ts = float(rec.get("created_at", 0.0)) if rec else 0.0
                grouped.append((kind, payload, wall_ts))
                idx += 1
            else:
                wall_ts = float(payload[2]) if isinstance(payload, tuple) and len(payload) >= 3 else 0.0
                grouped.append((kind, payload, wall_ts))
                idx += 1
        return grouped

    def _close_group_list_dialog(self) -> None:
        old = self._group_list_dialog
        if old is not None and isValid(old):
            old.close()
        self._group_list_dialog = None

    def _clear_group_list_dialog(self, dlg: QDialog) -> None:
        if self._group_list_dialog is dlg:
            self._group_list_dialog = None

    def _apply_list_thumb(self, label: QLabel, pix: QPixmap | None) -> None:
        if not isValid(label) or pix is None or pix.isNull():
            return
        size = 36
        scaled = pix.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        out = QPixmap(size, size)
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, size, size), 8.0, 8.0)
        painter.setClipPath(clip)
        sx = max(0, (scaled.width() - size) // 2)
        sy = max(0, (scaled.height() - size) // 2)
        painter.drawPixmap(0, 0, scaled, sx, sy, size, size)
        painter.end()
        label.setPixmap(out)

    def _open_shared_group_dialog(self, entries: list[tuple[Path, str]]) -> None:
        t = QCoreApplication.translate
        self._open_group_files_dialog(
            entries=[
                (
                    p.name,
                    t("WebGuest", "Thư mục") if p.is_dir() else format_size(_safe_path_size(p)),
                    p,
                    k,
                    0 if p.is_dir() else _safe_path_size(p),
                )
                for p, k in entries
            ],
            shared_mode=True,
        )

    def _open_received_group_dialog(self, entries: list[tuple[str, int, Path]]) -> None:
        self._open_group_files_dialog(
            entries=[(name, format_size(size), path, "", max(0, size)) for name, size, path in entries],
            shared_mode=False,
        )

    def _open_group_files_dialog(
        self,
        *,
        entries: list[tuple[str, str, Path, str, int]],
        shared_mode: bool,
    ) -> None:
        """Hộp thoại danh sách tệp thống nhất (dùng chung `GroupFilesDialog` với Peer Chat)."""
        self._close_group_list_dialog()
        t = QCoreApplication.translate
        items = [
            GroupFileItem(
                name=item_name,
                meta=item_meta,
                path=item_path,
                size_bytes=max(0, item_bytes),
                is_dir=item_path.is_dir(),
                key=share_key,
                can_open=not item_path.is_dir() and shell.is_safe_to_open(item_path),
                can_reveal=item_path.exists(),
                can_delete=shared_mode,
            )
            for item_name, item_meta, item_path, share_key, item_bytes in entries
        ]

        def _title(n: int) -> str:
            if n == 1:
                return (
                    t("WebGuest", "Chi tiết tệp chia sẻ")
                    if shared_mode
                    else t("WebGuest", "Chi tiết tệp đã nhận")
                )
            return (
                t("WebGuest", "Danh sách tệp chia sẻ (%n)", None, n)
                if shared_mode
                else t("WebGuest", "Danh sách tệp đã nhận (%n)", None, n)
            )

        def _on_del(it: GroupFileItem) -> bool:
            if it.key:
                return self.remove_shared_keys([it.key])
            if it.path is not None:
                self.remove_shared_path(it.path)
                return True
            return False

        def _on_footer(cur_items: list[GroupFileItem]) -> None:
            if shared_mode:
                rem_keys = [it.key for it in cur_items if it.key]
                if rem_keys:
                    self.remove_shared_keys(rem_keys)
                else:
                    self.remove_shared_paths([it.path for it in cur_items if it.path is not None])
                self._close_group_list_dialog()
            else:
                self._reveal_received_group([it.path for it in cur_items if it.path is not None])

        dlg = GroupFilesDialog(
            items=items,
            title_builder=_title,
            thumbs=self._thumbs,
            parent=self.window(),
            on_preview_media=lambda p, batch: self._open_thumb_preview(
                p,
                batch=batch if len(batch) >= 2 else None,
                start_in_grid=False,
            ),
            on_preview_doc=self._open_document_preview,
            on_open_file=self._open_received,
            on_reveal_file=self._reveal_received,
            on_delete_item=_on_del if shared_mode else None,
            footer_action_label=(
                (t("WebGuest", "Bỏ tệp") if len(items) == 1 else t("WebGuest", "Bỏ tất cả"))
                if shared_mode
                else t("WebGuest", "Hiện trong thư mục")
            ),
            footer_action_danger=shared_mode,
            on_footer_action=_on_footer,
            object_name="webGuestGroupFilesDialog",
        )
        self._group_list_dialog = dlg
        dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_group_list_dialog(target))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _collect_preview_gallery(self) -> list[Path]:
        bucket = self._selected_peer_id or ""
        gallery: list[Path] = []
        for kind, payload in self._peer_timelines.get(bucket, []):
            if kind == "received":
                p = payload[2]
            elif kind == "shared":
                p = self._unwrap_shared(payload)[0]
            else:
                continue
            if isinstance(p, Path) and is_visual_media(p) and p.is_file():
                gallery.append(p)
        return gallery

    def _open_thumb_preview(
        self,
        path: Path,
        *,
        batch: Sequence[Path] | None = None,
        on_delete: Callable[[Path], bool] | None = None,
        start_in_grid: bool | None = None,
    ) -> None:
        batch_list = [p for p in (batch or ()) if is_visual_media(p) and p.is_file()]
        if is_video_thumbnailable(path) and len(batch_list) < 2 and shell.is_safe_to_open(path):
            self._open_received(path)
            return
        old = self._preview_dialog
        if old is not None and isValid(old):
            old.close()
        open_grid = (len(batch_list) >= 2) if start_in_grid is None else bool(start_in_grid)
        gallery = batch_list if len(batch_list) >= 2 else self._collect_preview_gallery()
        dlg = QuickPreviewDialog(
            path,
            self,
            paths=gallery,
            on_open=self._open_received,
            on_reveal=self._reveal_received,
            on_delete=on_delete,
            thumbs=self._thumbs,
            start_in_grid=open_grid,
        )
        self._preview_dialog = dlg
        dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_preview(target))
        dlg.showMaximized()
        dlg.raise_()
        dlg.activateWindow()

    def _clear_preview(self, dlg: QuickPreviewDialog) -> None:
        if self._preview_dialog is dlg:
            self._preview_dialog = None

    def _open_document_preview(self, path: Path) -> None:
        old = self._doc_preview_dialog
        if old is not None and isValid(old):
            old.close()
        dlg = DocumentPreviewDialog(
            path,
            self.window(),
            on_open=self._open_received,
            on_reveal=self._reveal_received,
        )
        self._doc_preview_dialog = dlg
        dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_doc_preview(target))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _clear_doc_preview(self, dlg: DocumentPreviewDialog) -> None:
        if self._doc_preview_dialog is dlg:
            self._doc_preview_dialog = None

    def _rebuild_chat_list(self, *, scroll_to_bottom: bool = False) -> None:
        self.chat_scroll.setUpdatesEnabled(False)
        self.chat_list_widget.setUpdatesEnabled(False)
        try:
            self._clear_layout(self.chat_items_layout)
            bucket = self._selected_peer_id or ""
            items = self._peer_timelines.get(bucket, [])
            if not items:
                self.chat_empty_container.setVisible(True)
                self.chat_empty_label.setVisible(True)
                self.chat_list_widget.setVisible(False)
                self._chat_bottom_spacer.setVisible(False)
                return
            self.chat_empty_container.setVisible(False)
            self.chat_empty_label.setVisible(False)
            self.chat_list_widget.setVisible(True)
            self._chat_bottom_spacer.setVisible(True)
            tok = theme.tokens_for(self)
            now = time.time()
            prev_ts: float | None = None
            for kind, payload, wall_ts in self._group_timeline_items(bucket, items):
                if wall_ts > 0.0 and needs_separator(prev_ts, wall_ts):
                    sep_lbl = separator_text(wall_ts, now)
                    if sep_lbl:
                        sep = TimeSeparator(self.chat_list_widget)
                        sep.setObjectName("webGuestTimeSeparator")
                        sep.setText(sep_lbl)
                        sep.setContentsMargins(0, 6, 0, 2)
                        self.chat_items_layout.addWidget(sep)
                if wall_ts > 0.0:
                    prev_ts = wall_ts
                if kind == "shared":
                    widget = self._build_shared_bubble(payload, tok)
                elif kind == "shared_group":
                    group_key, paths = payload
                    widget = self._build_shared_group_bubble(group_key, paths, tok)
                elif kind == "received":
                    name, size, path = payload
                    widget = self._build_received_bubble(name, size, path, tok)
                elif kind == "received_group":
                    group_key, entries = payload
                    widget = self._build_received_group_bubble(group_key, entries, tok)
                elif kind == "pending_upload":
                    widget = self._build_pending_upload_bubble(payload, tok)
                else:
                    is_host, text, *rest = payload
                    sent_at = float(rest[0]) if rest else 0.0
                    widget = self._build_text_bubble(is_host, text, tok, sent_at=sent_at)
                self.chat_items_layout.addWidget(widget)
            if scroll_to_bottom:
                self.chat_items_layout.activate()
                QCoreApplication.sendPostedEvents(self.chat_list_widget, QEvent.Type.LayoutRequest)
                bar = self.chat_scroll.verticalScrollBar()
                if bar is not None:
                    bar.setValue(bar.maximum())
        finally:
            self.chat_list_widget.setUpdatesEnabled(True)
            self.chat_scroll.setUpdatesEnabled(True)
        if scroll_to_bottom:
            self._scroll_chat_to_bottom()
            QTimer.singleShot(0, self._scroll_chat_to_bottom)

    @staticmethod
    def _open_received(path: Path) -> None:
        resolved = path if path.is_absolute() else path.resolve()
        shell.open_file_in_os(resolved, resolved.parent, open_url=QDesktopServices.openUrl)

    @staticmethod
    def _reveal_received(path: Path) -> None:
        resolved = path if path.is_absolute() else path.resolve()
        shell.show_in_folder(
            [resolved],
            resolved.parent,
            open_url=QDesktopServices.openUrl,
            folder=resolved.parent,
        )

    @staticmethod
    def _reveal_received_group(paths: Sequence[Path]) -> None:
        resolved = [p if p.is_absolute() else p.resolve() for p in paths]
        if not resolved:
            return
        shell.show_in_folder(
            resolved,
            resolved[0].parent,
            open_url=QDesktopServices.openUrl,
            folder=resolved[0].parent,
        )

    @staticmethod
    def _copy_text_entry(text: str, fb: CopiedFeedback) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        fb.trigger()

    def _sync_session_controls(self) -> None:
        t = QCoreApplication.translate
        has_qr = self._session_info is not None
        self.qr_label.setVisible(has_qr)
        self.idle_illustration.setVisible(not has_qr)
        if self._session_active:
            self.session_toggle_btn.setText(t("WebGuest", "Dừng phiên"))
            self.subtitle.setText("")
            self.subtitle.setVisible(False)
            if self._connected_clients > 0:
                self.status_badge.set_status(
                    BadgeTone.SUCCESS,
                    t("WebGuest", "Đã kết nối %n thiết bị", None, self._connected_clients),
                )
            else:
                self.status_badge.set_status(
                    BadgeTone.MUTED,
                    t("WebGuest", "Đang chờ thiết bị kết nối"),
                )
        else:
            self.session_toggle_btn.setText(t("WebGuest", "Bắt đầu phiên mới"))
            self.subtitle.setText(t("WebGuest", "Phiên đã dừng. Bấm Bắt đầu phiên mới để tạo mã mới."))
            self.subtitle.setVisible(True)
            self.status_badge.set_status(BadgeTone.MUTED, "")
        self.copy_short_btn.setEnabled(bool(self._session_info and self._session_info.short_url))
        self.copy_pin_btn.setEnabled(bool(self._session_info and self._session_info.pin))
        self.qr_zoom_btn.setVisible(has_qr)
        self.copy_direct_url_btn.setVisible(has_qr)
        self.copy_direct_url_btn.setEnabled(bool(self._session_info and self._session_info.url))
        self.send_text_btn.setEnabled(self._session_active)
        can_share_files = self._selected_scope() not in (GuestScope.RECEIVE_ONLY, GuestScope.DROP_ONLY)
        self.add_file_btn.setEnabled(can_share_files)
        self.add_folder_btn.setEnabled(can_share_files)
        can_open_dir = bool(
            self._session_active
            and self._session_info is not None
            and self._session_info.receive_dir is not None
            and self._session_info.scope is not GuestScope.SEND_ONLY
        )
        self.open_recv_dir_btn.setVisible(can_open_dir)
        self.open_recv_dir_btn.setText(t("WebGuest", "Mở thư mục nhận"))
        can_close_open = bool(
            self._session_active
            and self._session_info is not None
            and self._session_info.receive_dir is not None
            and self._session_info.scope is GuestScope.DROP_ONLY
        )
        self.close_open_btn.setVisible(can_close_open)
        self.close_open_btn.setText(t("WebGuest", "Đóng & mở thư mục"))

    def retranslate(self) -> None:
        t = QCoreApplication.translate
        self.header.retranslate()
        self.header.set_title(t("WebGuest", "Chia sẻ qua trình duyệt"))
        self.scope_label.setText(t("WebGuest", "Quyền phiên:"))
        self.scope_combo.setAccessibleName(t("WebGuest", "Quyền phiên khách"))
        with contextlib.ExitStack():
            self.scope_combo.blockSignals(True)
            try:
                self.scope_combo.setItemText(0, t("WebGuest", "Hai chiều"))
                self.scope_combo.setItemText(1, t("WebGuest", "Chỉ nhận từ trình duyệt"))
                self.scope_combo.setItemText(2, t("WebGuest", "Chỉ gửi sang trình duyệt"))
                self.scope_combo.setItemText(3, t("WebGuest", "Phòng thu tệp (Ẩn khách với nhau)"))
            finally:
                self.scope_combo.blockSignals(False)
        self.timeout_label.setText(t("WebGuest", "Tự tắt khi không dùng:"))
        self.timeout_combo.setAccessibleName(t("WebGuest", "Thời hạn tự tắt phiên"))
        self.timeout_combo.blockSignals(True)
        try:
            self.timeout_combo.setItemText(0, t("WebGuest", "10 phút"))
            self.timeout_combo.setItemText(1, t("WebGuest", "30 phút"))
            self.timeout_combo.setItemText(2, t("WebGuest", "60 phút"))
            self.timeout_combo.setItemText(3, t("WebGuest", "Không tự tắt"))
        finally:
            self.timeout_combo.blockSignals(False)
        self.extend_session_btn.setText(t("WebGuest", "Gia hạn +10 phút"))
        self.ip_combo.setAccessibleName(t("WebGuest", "Chọn địa chỉ mạng LAN"))
        self.right_panel_toggle_btn.set_label(t("WebGuest", "Hiện/ẩn bảng mã QR"))
        self._update_countdown_label()
        one_shot_text = t("WebGuest", "Chỉ dùng 1 lượt")
        self.one_shot_label.setText(one_shot_text)
        self.one_shot_check.setAccessibleName(one_shot_text)
        self.one_shot_check.retranslate()
        auto_accept_text = t("WebGuest", "Tự động nhận file")
        self.auto_accept_label.setText(auto_accept_text)
        self.auto_accept_check.setAccessibleName(auto_accept_text)
        self.auto_accept_check.retranslate()
        self.peer_recv_dir_label.setText(t("WebGuest", "Thư mục nhận:"))
        self.peer_recv_dir_change_btn.setText(t("WebGuest", "Đổi…"))
        self.peer_recv_dir_change_btn.setAccessibleName(t("WebGuest", "Đổi thư mục nhận cho máy này"))
        self.peer_recv_dir_reset_btn.setText(t("WebGuest", "Mặc định"))
        self.peer_recv_dir_reset_btn.setAccessibleName(t("WebGuest", "Dùng thư mục nhận mặc định"))
        self._sync_peer_receive_dir()
        self.pin_heading.setText(t("WebGuest", "PIN:"))
        self.qr_zoom_btn.setText(t("WebGuest", "Phóng to QR"))
        self._render_copy_direct_button()
        self._render_copy_short_button()
        self._render_copy_pin_button()
        self.options_toggle_btn.setText(t("WebGuest", "Tùy chọn phiên"))
        self.wifi_qr_btn.setText(t("WebGuest", "QR Wi-Fi…"))
        self.wifi_ssid_input.setAccessibleName(t("WebGuest", "Tên mạng Wi-Fi"))
        self.wifi_ssid_input.setPlaceholderText(t("WebGuest", "Tên mạng Wi-Fi (SSID)"))
        self.wifi_password_input.setAccessibleName(t("WebGuest", "Mật khẩu Wi-Fi"))
        self.wifi_password_input.setPlaceholderText(t("WebGuest", "Mật khẩu Wi-Fi"))
        self.wifi_security_combo.setAccessibleName(t("WebGuest", "Chuẩn bảo mật Wi-Fi"))
        self.wifi_security_combo.setItemText(2, t("WebGuest", "Không mật khẩu"))
        self._toggle_wifi_password_visibility(self.wifi_password_toggle_btn.isChecked())
        self.wifi_hidden_check.setText(t("WebGuest", "Mạng ẩn (Hidden SSID)"))
        self.wifi_generate_btn.setText(t("WebGuest", "Tạo QR"))
        self.add_file_btn.set_label(t("WebGuest", "Chọn file chia sẻ qua trình duyệt"))
        self.add_folder_btn.set_label(t("WebGuest", "Chọn thư mục chia sẻ qua trình duyệt"))
        self.paste_clip_btn.set_label(t("WebGuest", "Dán hoặc chọn từ clipboard"))
        self.peers_empty_label.setText(t("WebGuest", "Chưa có thiết bị"))
        self.chat_empty_label.setText(
            t("WebGuest", "Quét mã QR hoặc mở địa chỉ bên phải,\nsau đó thả file hoặc nhập tin nhắn bên dưới")
        )
        self.text_input.setAccessibleName(t("WebGuest", "Văn bản gửi sang trình duyệt"))
        self.text_input.setPlaceholderText(t("WebGuest", "Nhập tin nhắn…"))
        self.send_text_btn.setText(t("WebGuest", "Gửi"))
        self._refresh_chrome_styles()
        self._sync_session_controls()
        self._rebuild_peers_list()
        self._sync_chat_header()
        self._render_progress()
        self._rebuild_chat_list()
