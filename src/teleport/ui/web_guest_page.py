"""Trang Chế độ khách qua trình duyệt (Page.WEB_GUEST) cho PySide6/Qt.

Bố cục 3 cột không chặn: danh sách từng trình duyệt bên trái, khung trò chuyện
tách riêng từng thiết bị ở giữa và bảng mã QR / địa chỉ ngắn kèm PIN 6 số bên phải.
"""

from __future__ import annotations

import contextlib
import functools
import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFont,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.app.web_guest import GuestSessionInfo, WebGuestManager
from teleport.core.display import format_size
from teleport.core.qr import encode_wifi_qr
from teleport.net.web_guest import GuestScope
from teleport.paths import default_receive_dir
from teleport.ui import icons, motion, shell, sounds, texts, theme
from teleport.ui.buttons import AnimatedButton, CopiedFeedback
from teleport.ui.chat import save_clipboard_image
from teleport.ui.chat_bubbles import BubbleBar
from teleport.ui.drop_overlay import DropOverlay
from teleport.ui.illustrations import Illustration, Scene
from teleport.ui.sounds import SoundCue
from teleport.ui.web_guest_dialog import _format_pin, _guest_appearance, qr_matrix_to_pixmap
from teleport.ui.widgets import (
    AvatarKind,
    BadgeTone,
    ChatInputEdit,
    DeviceAvatar,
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

log = logging.getLogger(__name__)
file_dialog_factory: Callable[[QWidget | None], QFileDialog] = QFileDialog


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
        self.setMinimumWidth(200)
        self.setMaximumWidth(340)

    def set_preferred_width(self, width: int) -> None:
        if self._preferred_width == width:
            return
        self._preferred_width = width
        self.setMaximumWidth(width)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        return QSize(self._preferred_width, base.height())

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        return QSize(200, base.height())


class _PeerItemButton(QPushButton):
    """Nút thiết bị cột trái có avatar tròn, chấm trạng thái và hai dòng chữ đồng bộ MainWindow."""

    def __init__(
        self,
        *,
        title: str,
        subtitle: str,
        online: bool,
        selected: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(f"{title}\n{subtitle}", parent)
        self._title = title
        self._subtitle = subtitle
        self._online = online
        self._selected = selected
        self.setObjectName("webGuestPeerItemBtn")
        self.setMinimumHeight(56)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _event: QPaintEvent) -> None:
        tok = theme.tokens_for(self)
        hovered = self.underMouse() and not self._selected
        if self._selected:
            bg = QColor(tok.accent)
            border = QColor(tok.accent_strong)
        elif hovered:
            bg = QColor(tok.selected)
            border = QColor(Qt.GlobalColor.transparent)
        else:
            bg = QColor(Qt.GlobalColor.transparent)
            border = QColor(Qt.GlobalColor.transparent)

        ring = QColor(tok.accent if self._selected else (tok.selected if hovered else tok.sidebar))
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            path = QPainterPath()
            path.addRoundedRect(rect, 10.0, 10.0)
            if bg.alpha() > 0:
                painter.fillPath(path, bg)
            if border.alpha() > 0:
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
                emphasis=self._selected,
                ring=ring,
                tokens=tok,
                dpr=self.devicePixelRatioF(),
            )

            text_x = av_x + av_size + 12.0
            text_w = max(24.0, self.width() - text_x - 12.0)
            title_font = theme.font_for(theme.TextStyle.BODY, self.font())
            title_font.setBold(True)
            sub_font = theme.font_for(theme.TextStyle.CAPTION, self.font())

            if self._selected:
                title_col = QColor(tok.accent_text)
                sub_col = QColor(tok.accent_text)
                sub_col.setAlphaF(0.85)
            else:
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
    upload_requested = Signal(str, str, str, str, int)  # upload_id, peer_id, peer_name, filename, size

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("webGuestPage")
        self.setAcceptDrops(True)

        self._host: NodeHost | None = None
        self._session_info: GuestSessionInfo | None = None
        self._session_seq = 0
        self._session_active = False
        self._connected_clients = 0
        self._shared_paths: list[Path] = []
        self._shared_ids: dict[Path, str] = {}
        self._shared_path_targets: dict[Path, str | None] = {}
        self._received_entries: list[tuple[str, int, Path]] = []
        self._text_entries: list[tuple[bool, str]] = []
        self._peers: list[dict[str, Any]] = []
        self._peer_info_map: dict[str, dict[str, Any]] = {}
        self._selected_peer_id: str | None = None
        self._peer_timelines: dict[str, list[tuple[str, Any]]] = {}
        self._peer_unread: dict[str, int] = {}
        self._pending_uploads: dict[str, dict[str, Any]] = {}
        self._dialogs: list[QFileDialog] = []
        self._progress_state: tuple[str, int, int] | None = None
        self._progress_display = 0.0

        self.header = PageHeader("", self)
        self.info_bar = InfoBar(self)
        self.info_bar.setObjectName("webGuestInfo")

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
        chat_pane.setObjectName("webGuestChatPane")
        chat_pane.setProperty(theme.SURFACE_PROPERTY, "surface")
        chat_col = QVBoxLayout(chat_pane)
        chat_col.setContentsMargins(0, 0, 0, 0)
        chat_col.setSpacing(0)

        self.chat_header = QFrame(chat_pane)
        self.chat_header.setObjectName("webGuestChatHeader")
        self.chat_header.setMinimumHeight(64)
        chat_hdr_row = QHBoxLayout(self.chat_header)
        chat_hdr_row.setContentsMargins(20, 12, 20, 12)
        chat_hdr_row.setSpacing(12)
        self.chat_peer_avatar = DeviceAvatar(
            self.chat_header,
            diameter=36,
            kind=AvatarKind.DESKTOP,
            presence=Presence.ONLINE,
            emphasis=True,
            ring="surface",
        )
        self.chat_peer_avatar.setObjectName("webGuestChatPeerAvatar")
        self.chat_peer_avatar.setVisible(False)
        chat_hdr_row.addWidget(self.chat_peer_avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        chat_hdr_meta = QVBoxLayout()
        chat_hdr_meta.setSpacing(2)
        self.chat_peer_title = _plain_label("", self.chat_header, object_name="webGuestChatPeerTitle")
        chat_peer_font = theme.font_for(theme.TextStyle.SECTION, self.chat_peer_title.font())
        chat_peer_font.setBold(True)
        self.chat_peer_title.setFont(chat_peer_font)
        self.chat_peer_sub = _plain_label("", self.chat_header, object_name="webGuestChatPeerSub")
        self.chat_peer_sub.setProperty(theme.TONE_PROPERTY, "muted")
        chat_hdr_meta.addWidget(self.chat_peer_title)
        chat_hdr_meta.addWidget(self.chat_peer_sub)
        chat_hdr_row.addLayout(chat_hdr_meta, 1)
        chat_col.addWidget(self.chat_header)

        self.chat_scroll = QScrollArea(chat_pane)
        self.chat_scroll.setObjectName("webGuestChatScroll")
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chat_scroll.setAutoFillBackground(False)
        self.chat_scroll.viewport().setAutoFillBackground(False)

        chat_body = QWidget()
        chat_body.setObjectName("webGuestChatBody")
        chat_body.setAutoFillBackground(False)
        chat_body_layout = QVBoxLayout(chat_body)
        chat_body_layout.setContentsMargins(
            theme.SPACING[3], theme.SPACING[3], theme.SPACING[3], theme.SPACING[3]
        )
        chat_body_layout.setSpacing(theme.SPACING[2])
        chat_body_layout.addStretch(1)

        self.chat_empty_label = _plain_label("", chat_body, object_name="webGuestChatEmpty")
        self.chat_empty_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.chat_empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chat_body_layout.addWidget(self.chat_empty_label)

        self.chat_list_widget = QWidget(chat_body)
        self.chat_list_widget.setObjectName("webGuestChatList")
        self.chat_items_layout = QVBoxLayout(self.chat_list_widget)
        self.chat_items_layout.setContentsMargins(0, 0, 0, 0)
        self.chat_items_layout.setSpacing(theme.SPACING[2])
        chat_body_layout.addWidget(self.chat_list_widget)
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
        comp_row = QHBoxLayout(self.composer)
        comp_row.setContentsMargins(20, 12, 20, 12)
        comp_row.setSpacing(10)

        self.add_file_btn = IconButton(
            "attach",
            QCoreApplication.translate("WebGuest", "Chọn tệp chia sẻ qua trình duyệt"),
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
        self.text_input = ChatInputEdit(self.composer)
        self.text_input.setObjectName("webGuestTextInput")
        self.text_input.setMinimumWidth(80)
        self.text_input.installEventFilter(self)
        self.text_input.returnPressed.connect(self._send_text)
        self.text_input.height_changed.connect(self._on_composer_height_changed)
        self.send_text_btn = AnimatedButton("", self.composer, primary=True)
        self.send_text_btn.setObjectName("webGuestSendTextBtn")
        self.send_text_btn.clicked.connect(self._send_text)
        comp_row.addWidget(self.add_file_btn, 0, Qt.AlignmentFlag.AlignBottom)
        comp_row.addWidget(self.add_folder_btn, 0, Qt.AlignmentFlag.AlignBottom)
        comp_row.addWidget(self.text_input, 1, Qt.AlignmentFlag.AlignBottom)
        comp_row.addWidget(self.send_text_btn, 0, Qt.AlignmentFlag.AlignBottom)
        chat_col.addWidget(self.composer)
        two_col.addWidget(chat_pane, 1)

        # ---- Cột phải: Bảng kết nối QR / mã PIN & tùy chọn phiên -----------------------------
        self.right_panel = QFrame(body)
        self.right_panel.setObjectName("webGuestRightPanel")
        self.right_panel.setFixedWidth(268)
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
        content.setMaximumWidth(266)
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
        self.idle_illustration = Illustration(Scene.WEB_GUEST, self.qr_frame)
        self.idle_illustration.setObjectName("webGuestIdleIllustration")
        qr_frame_box.addWidget(self.qr_label, 0, Qt.AlignmentFlag.AlignCenter)
        qr_frame_box.addWidget(self.idle_illustration, 0, Qt.AlignmentFlag.AlignCenter)
        sess_layout.addWidget(self.qr_frame, 0, Qt.AlignmentFlag.AlignCenter)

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
        self.short_url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.short_url_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.short_url_label.setMaximumWidth(185)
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
        short_box_layout.addLayout(pin_row)
        self.short_access_box.setVisible(False)
        sess_layout.addWidget(self.short_access_box)

        action_btns = QHBoxLayout()
        action_btns.setSpacing(theme.SPACING[1])
        self.wifi_qr_btn = AnimatedButton("", self.session_card)
        self.wifi_qr_btn.setObjectName("webGuestWifiBtn")
        self.wifi_qr_btn.setCheckable(True)
        self.wifi_qr_btn.toggled.connect(self._toggle_wifi_panel)
        action_btns.addWidget(self.wifi_qr_btn)
        self.session_toggle_btn = AnimatedButton("", self.session_card)
        self.session_toggle_btn.setObjectName("webGuestSessionToggleBtn")
        self.session_toggle_btn.clicked.connect(self._toggle_session)
        action_btns.addWidget(self.session_toggle_btn)
        action_btns.addStretch(1)
        sess_layout.addLayout(action_btns)

        self.wifi_panel = QFrame(self.session_card)
        self.wifi_panel.setObjectName("webGuestWifiPanel")
        self.wifi_panel.setProperty(theme.SURFACE_PROPERTY, "raised")
        wifi_layout = QVBoxLayout(self.wifi_panel)
        wifi_layout.setContentsMargins(theme.SPACING[2], theme.SPACING[2], theme.SPACING[2], theme.SPACING[2])
        wifi_layout.setSpacing(theme.SPACING[1])
        wifi_row = QHBoxLayout()
        self.wifi_ssid_input = QLineEdit(self.wifi_panel)
        self.wifi_ssid_input.setObjectName("webGuestWifiSsid")
        self.wifi_password_input = QLineEdit(self.wifi_panel)
        self.wifi_password_input.setObjectName("webGuestWifiPassword")
        self.wifi_password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.wifi_generate_btn = AnimatedButton("", self.wifi_panel)
        self.wifi_generate_btn.setObjectName("webGuestWifiGenerate")
        self.wifi_generate_btn.clicked.connect(self._generate_wifi_qr)
        wifi_row.addWidget(self.wifi_ssid_input, 1)
        wifi_row.addWidget(self.wifi_password_input, 1)
        wifi_row.addWidget(self.wifi_generate_btn)
        wifi_layout.addLayout(wifi_row)
        self.wifi_qr_label = _plain_label("", self.wifi_panel, object_name="webGuestWifiQr")
        self.wifi_qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        wifi_layout.addWidget(self.wifi_qr_label)
        self.wifi_panel.setVisible(False)
        self._wifi_anim = motion.HeightAnimator(self.wifi_panel)
        sess_layout.addWidget(self.wifi_panel)

        scope_col = QVBoxLayout()
        scope_col.setSpacing(theme.SPACING[1])
        self.scope_label = _plain_label("", self.session_card)
        self.scope_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.scope_combo = QComboBox(self.session_card)
        self.scope_combo.setObjectName("webGuestScopeCombo")
        self.scope_combo.addItem("", GuestScope.BOTH)
        self.scope_combo.addItem("", GuestScope.RECEIVE_ONLY)
        self.scope_combo.addItem("", GuestScope.SEND_ONLY)
        self.scope_combo.currentIndexChanged.connect(self._on_options_changed)
        scope_col.addWidget(self.scope_label)
        scope_col.addWidget(self.scope_combo)
        sess_layout.addLayout(scope_col)

        one_shot_row = QHBoxLayout()
        one_shot_row.setSpacing(theme.SPACING[2])
        self.one_shot_label = _plain_label("", self.session_card)
        self.one_shot_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.one_shot_check = ToggleSwitch(self.session_card)
        self.one_shot_check.setObjectName("webGuestOneShotCheck")
        self.one_shot_check.toggled.connect(self._on_options_changed)
        one_shot_row.addWidget(self.one_shot_label, 1)
        one_shot_row.addWidget(self.one_shot_check)
        sess_layout.addLayout(one_shot_row)

        auto_accept_row = QHBoxLayout()
        auto_accept_row.setSpacing(theme.SPACING[2])
        self.auto_accept_label = _plain_label("", self.session_card)
        self.auto_accept_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.auto_accept_check = ToggleSwitch(self.session_card)
        self.auto_accept_check.setObjectName("webGuestAutoAcceptCheck")
        self.auto_accept_check.setChecked(True)
        self.auto_accept_check.toggled.connect(self._on_auto_accept_changed)
        auto_accept_row.addWidget(self.auto_accept_label, 1)
        auto_accept_row.addWidget(self.auto_accept_check)
        sess_layout.addLayout(auto_accept_row)

        col.addWidget(self.session_card)
        col.addStretch(1)
        self.scroll_area.setWidget(content)
        right_vbox.addWidget(self.scroll_area, 1)
        two_col.addWidget(self.right_panel)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.header)
        root.addWidget(self.info_bar)
        root.addWidget(body, 1)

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
        self.upload_requested.connect(self._on_upload_requested)

        self.retranslate()

    # ---- Điều phối vòng đời phiên ---------------------------------------------------------------

    @property
    def session_active(self) -> bool:
        return self._session_active

    @property
    def session_info(self) -> GuestSessionInfo | None:
        return self._session_info

    @property
    def shared_paths(self) -> tuple[Path, ...]:
        return tuple(self._shared_paths)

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
        self._shared_ids.clear()
        self._shared_path_targets.clear()
        self._peers.clear()
        self._peer_info_map.clear()
        self._selected_peer_id = None
        self._peer_timelines.clear()
        self._peer_unread.clear()
        self._pending_uploads.clear()
        self.qr_label.setPixmap(QPixmap())
        self.short_url_label.setText("")
        self.pin_label.setText("")
        self.short_access_box.setVisible(False)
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
        target_pid = self._selected_peer_id
        bucket = target_pid or ""
        added: list[Path] = []
        for raw in paths:
            p = Path(raw)
            if p in self._shared_paths:
                continue
            try:
                ok = p.is_file() or p.is_dir()
            except OSError:
                ok = False
            if not ok:
                continue
            self._shared_paths.append(p)
            self._shared_path_targets[p] = target_pid
            self._peer_timelines.setdefault(bucket, []).append(("shared", p))
            added.append(p)
        if not added:
            return 0
        self._rebuild_chat_list(scroll_to_bottom=True)
        if self._session_active and self._host is not None:
            host = self._host
            seq = self._session_seq
            for p in added:

                def _add(
                    node: Node,
                    file_path: Path = p,
                    peer_target: str | None = target_pid,
                ) -> str | None:
                    if node._guest_manager is None:
                        return None
                    return node._guest_manager.add_file_to_share(file_path, peer_id=peer_target)

                host.call(
                    _add,
                    functools.partial(self._on_remote_file_added, host, seq, p),
                )
        return len(added)

    def remove_shared_path(self, path: Path) -> None:
        """Gỡ một tệp/thư mục khỏi danh sách chia sẻ (cả máy chủ lẫn UI)."""
        if path not in self._shared_paths:
            return
        self._shared_paths.remove(path)
        self._shared_path_targets.pop(path, None)
        for pid, items in list(self._peer_timelines.items()):
            self._peer_timelines[pid] = [
                entry for entry in items if not (entry[0] == "shared" and entry[1] == path)
            ]
        fid = self._shared_ids.pop(path, None)
        if fid and self._host is not None and self._session_active:

            def _remove(node: Node, file_id: str = fid) -> None:
                if node._guest_manager is not None:
                    node._guest_manager.remove_shared_file(file_id)

            self._host.call(_remove)
        self._rebuild_chat_list()

    def stop_session(self) -> None:
        """Dừng phiên Web khách trên host hiện tại và cập nhật giao diện."""
        self._session_seq += 1
        was_active = self._session_active
        self._session_active = False
        self._session_info = None
        self._connected_clients = 0
        self._shared_ids.clear()
        self._peers.clear()
        for info in self._peer_info_map.values():
            info["online"] = False
        canceled_any = False
        for rec in self._pending_uploads.values():
            if rec.get("status") == "pending":
                rec["status"] = "canceled"
                canceled_any = True
        self.qr_label.setPixmap(QPixmap())
        self.short_url_label.setText("")
        self.pin_label.setText("")
        self.short_access_box.setVisible(False)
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
        """Đóng mọi hộp chọn tệp/thư mục không chặn đang mở."""
        dialogs, self._dialogs = self._dialogs, []
        for dialog in dialogs:
            if isValid(dialog):
                dialog.close()
                dialog.deleteLater()

    # ---- Drag & Drop ---------------------------------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime is not None and mime.hasUrls() and any(u.isLocalFile() for u in mime.urls()):
            self._drop_overlay.show_text(
                QCoreApplication.translate("WebGuest", "Thả tệp hoặc thư mục để chia sẻ ngay")
            )
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drop_overlay.dismiss()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_overlay.dismiss()
        mime = event.mimeData()
        if mime is not None and mime.hasUrls():
            local_paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and u.toLocalFile()]
            if local_paths:
                if self.add_shared_paths(local_paths) > 0:
                    sounds.play(SoundCue.DROP_LOCK)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _handle_clipboard_paste(self) -> bool:
        cb = QGuiApplication.clipboard()
        mime = cb.mimeData() if cb is not None else None
        if mime is None:
            return False
        if mime.hasUrls():
            local_paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and u.toLocalFile()]
            if local_paths:
                if self.add_shared_paths(local_paths) > 0:
                    sounds.play(SoundCue.DROP_LOCK)
                return True
        if mime.hasImage():
            img_path = save_clipboard_image(mime)
            if img_path is not None:
                if self.add_shared_paths([img_path]) > 0:
                    sounds.play(SoundCue.DROP_LOCK)
                return True
        return False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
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

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        target_w = 340 if self.width() >= 960 else 200
        changed = self.left_panel.maximumWidth() != target_w
        self.left_panel.set_preferred_width(target_w)
        if changed:
            self._rebuild_peers_list()
        if not self._drop_overlay.isHidden():
            self._drop_overlay.setGeometry(self.rect())

    # ---- Bên trong -----------------------------------------------------------------------------

    def _selected_scope(self) -> GuestScope:
        data = self.scope_combo.currentData()
        return data if isinstance(data, GuestScope) else GuestScope.BOTH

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
        one_shot = self.one_shot_check.isChecked()
        auto_accept = self.auto_accept_check.isChecked()
        shared_snapshot = list(self._shared_paths)

        def on_prog(name: str, cur: int, tot: int) -> None:
            if isValid(self):
                self.upload_progress.emit(name, cur, tot)

        def on_upload_req(uid: str, pid: str, pname: str, name: str, size: int) -> None:
            if isValid(self):
                self.upload_requested.emit(uid, pid, pname, name, size)

        def on_peer_comp(pid: str, pname: str, name: str, size: int, path: Path) -> None:
            if isValid(self):
                self.peer_upload_completed.emit(pid, pname, name, size, str(path))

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

        async def _async_start(node: Node) -> tuple[GuestSessionInfo, list[tuple[str, Path, bool]]]:
            await node.stop_guest_session()
            recv_dir = node.transfers.receive_dir or default_receive_dir()
            if getattr(node, "create_subfolder", True):
                from teleport.app.transfers import make_transfer_subfolder_name

                sub_name = make_transfer_subfolder_name(QCoreApplication.translate("WebGuest", "Trình duyệt"))
                recv_dir = recv_dir / sub_name
                recv_dir.mkdir(parents=True, exist_ok=True)
            ui_theme, ui_accent = _guest_appearance(node)
            node._guest_manager = WebGuestManager(
                receive_dir=recv_dir,
                device_name=node.name,
                inactivity_timeout=600.0,
                on_upload_progress=on_prog,
                on_session_timeout=on_timeout,
                on_clients_changed=on_clients,
                on_peers_changed=on_peers,
                on_peer_text_received=on_peer_text,
                on_peer_upload_complete=on_peer_comp,
                theme=ui_theme,
                accent=ui_accent,
                auto_accept=auto_accept,
                on_upload_request=on_upload_req,
            )
            info = await node._guest_manager.start_session(
                shared_files=shared_snapshot,
                scope=scope,
                one_shot=one_shot,
            )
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

    def _on_remote_file_added(self, host: NodeHost, seq: int, path: Path, result: object) -> None:
        if not isValid(self) or seq != self._session_seq or host is not self._host:
            return
        if isinstance(result, str) and result:
            self._shared_ids[path] = result

    def _on_session_started(self, info_obj: object, mapped_obj: object) -> None:
        if not isinstance(info_obj, GuestSessionInfo):
            return
        self._session_active = True
        self._session_info = info_obj
        self._shared_ids.clear()
        if isinstance(mapped_obj, list):
            for entry in mapped_obj:
                if isinstance(entry, tuple) and len(entry) >= 2:
                    fid, p = entry[0], entry[1]
                    if isinstance(fid, str) and isinstance(p, Path):
                        self._shared_ids[p] = fid
        raw_qr = qr_matrix_to_pixmap(info_obj.qr_matrix, module_size=5, border=2)
        self.qr_label.setPixmap(
            raw_qr.scaled(
                self.qr_label.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
        )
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
        self.qr_label.setPixmap(QPixmap())
        self.short_url_label.setText("")
        self.pin_label.setText("")
        self.short_access_box.setVisible(False)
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

    def _render_copy_short_button(self, *_args: object) -> None:
        t = QCoreApplication.translate
        active = self.copy_short_feedback.active
        self.copy_short_btn.set_icon_name("checkmark" if active else "copy")
        self.copy_short_btn.set_label(
            t("WebGuest", "Đã chép") if active else t("WebGuest", "Sao chép địa chỉ")
        )

    def _toggle_wifi_panel(self, checked: bool) -> None:
        if checked:
            self._wifi_anim.expand()
        else:
            self._wifi_anim.collapse()

    def _generate_wifi_qr(self) -> None:
        ssid = self.wifi_ssid_input.text().strip()
        password = self.wifi_password_input.text()
        security = "WPA" if password else "nopass"
        try:
            matrix = encode_wifi_qr(ssid, password, security=security)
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
        self.wifi_qr_label.setPixmap(qr_matrix_to_pixmap(matrix, module_size=4, border=2))

    def _choose_files(self) -> None:
        t = QCoreApplication.translate
        dialog = file_dialog_factory(self)
        dialog.setObjectName("webGuestPickFilesDialog")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptOpen)
        dialog.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dialog.setWindowTitle(t("WebGuest", "Chọn tệp chia sẻ qua trình duyệt"))
        dialog.filesSelected.connect(lambda paths: self.add_shared_paths([Path(p) for p in paths]))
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
        dialog.fileSelected.connect(lambda p: self.add_shared_paths([Path(p)]) if p else None)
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
        self._progress_state = (filename, current, total)
        self._render_progress()

    def _ensure_peer_record(self, peer_id: str, peer_name: str, *, online: bool = True) -> None:
        if not peer_id:
            return
        cur = self._peer_info_map.get(peer_id)
        if cur is None:
            self._peer_info_map[peer_id] = {
                "id": peer_id,
                "name": peer_name or peer_id[:8],
                "ip": "",
                "online": online,
            }
        else:
            if peer_name:
                cur["name"] = peer_name
            cur["online"] = online

    def _on_peers_changed(self, peers_obj: object) -> None:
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

    def _select_peer(self, peer_id: str) -> None:
        self._selected_peer_id = peer_id
        self._peer_unread[peer_id] = 0
        self._rebuild_peers_list()
        self._sync_chat_header()
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_upload_completed(self, filename: str, size: int, path_str: str) -> None:
        self._progress_state = None
        self._render_progress()
        sounds.play(SoundCue.TRANSFER_DONE)
        entry = (filename, size, Path(path_str))
        self._received_entries.insert(0, entry)
        bucket = self._selected_peer_id or ""
        self._peer_timelines.setdefault(bucket, []).append(("received", entry))
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_peer_upload_completed(
        self, peer_id: str, peer_name: str, filename: str, size: int, path_str: str
    ) -> None:
        self._progress_state = None
        self._render_progress()
        sounds.play(SoundCue.TRANSFER_DONE)
        self._ensure_peer_record(peer_id, peer_name, online=True)
        entry = (filename, size, Path(path_str))
        self._received_entries.insert(0, entry)
        timeline = self._peer_timelines.setdefault(peer_id, [])
        for idx, (kind, payload) in enumerate(timeline):
            if kind == "pending_upload" and isinstance(payload, str):
                rec = self._pending_uploads.get(payload)
                if rec is not None and rec.get("status") == "accepted" and rec.get("filename") == filename:
                    timeline.pop(idx)
                    self._pending_uploads.pop(payload, None)
                    break
        timeline.append(("received", entry))
        if self._selected_peer_id is None:
            self._selected_peer_id = peer_id
            self._peer_unread[peer_id] = 0
        elif self._selected_peer_id != peer_id:
            self._peer_unread[peer_id] = self._peer_unread.get(peer_id, 0) + 1
        self._rebuild_peers_list()
        self._sync_chat_header()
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
        }
        self._peer_timelines.setdefault(peer_id, []).append(("pending_upload", upload_id))
        if self._selected_peer_id is None:
            self._selected_peer_id = peer_id
            self._peer_unread[peer_id] = 0
        elif self._selected_peer_id != peer_id:
            self._peer_unread[peer_id] = self._peer_unread.get(peer_id, 0) + 1
        sounds.play(SoundCue.OFFER_INCOMING)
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
        if self._progress_state is not None:
            filename, current, total = self._progress_state
            percent = int((current / total) * 100) if total > 0 else 0
            self.progress_bar.setValue(percent)
            motion.animate_value(
                self.progress_bar,
                self._progress_display,
                percent / 100.0,
                motion.FAST,
                self._set_progress_display,
                key="web_guest_bar",
            )
            size_info = f"({format_size(current)}/{format_size(total)})"
            self.progress_label.setText(
                texts.fill(
                    t("WebGuest", "Đang nhận {filename}: {percent}% {size_info}"),
                    filename=filename,
                    percent=str(percent),
                    size_info=size_info,
                )
            )
            self.progress_container.setVisible(True)
        else:
            self._progress_display = 0.0
            self.progress_container.setVisible(False)

    def _send_text(self) -> None:
        text = self.text_input.text().strip()
        if not text or self._host is None or not self._session_active:
            return
        target_pid = self._selected_peer_id

        def _send(node: Node, msg: str = text, peer_target: str | None = target_pid) -> None:
            if node._guest_manager is not None:
                node._guest_manager.send_text(msg, peer_id=peer_target)

        self._host.call(_send)
        self.text_input.clear()
        self._text_entries.insert(0, (True, text))
        bucket = target_pid or ""
        self._peer_timelines.setdefault(bucket, []).append(("text", (True, text)))
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_text_received(self, text: str) -> None:
        self._text_entries.insert(0, (False, text))
        bucket = self._selected_peer_id or ""
        self._peer_timelines.setdefault(bucket, []).append(("text", (False, text)))
        self._rebuild_chat_list(scroll_to_bottom=True)

    def _on_peer_text_received(self, peer_id: str, peer_name: str, text: str) -> None:
        self._ensure_peer_record(peer_id, peer_name, online=True)
        self._text_entries.insert(0, (False, text))
        self._peer_timelines.setdefault(peer_id, []).append(("text", (False, text)))
        if self._selected_peer_id is None:
            self._selected_peer_id = peer_id
            self._peer_unread[peer_id] = 0
        elif self._selected_peer_id != peer_id:
            self._peer_unread[peer_id] = self._peer_unread.get(peer_id, 0) + 1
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
        tok: theme.Tokens,
    ) -> tuple[QWidget, QFrame, QVBoxLayout]:
        row = QWidget(self.chat_list_widget)
        outer = QHBoxLayout(row)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bubble = QFrame(row)
        bubble.setObjectName(obj_name)
        bg = tok.bubble_out.name() if outgoing else tok.bubble_in.name()
        bubble.setStyleSheet(
            f"QFrame#{obj_name} {{"
            f" background-color: {bg};"
            f" border: 1px solid {tok.border.name()};"
            f" border-radius: 12px;"
            f"}}"
        )
        bubble.setMaximumWidth(480)
        bubble.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        inner = QVBoxLayout(bubble)
        inner.setContentsMargins(theme.SPACING[2], theme.SPACING[2], theme.SPACING[2], theme.SPACING[2])
        inner.setSpacing(theme.SPACING[1])
        if outgoing:
            outer.addStretch(1)
            outer.addWidget(bubble)
        else:
            outer.addWidget(bubble)
            outer.addStretch(1)
        return row, bubble, inner

    def _build_shared_bubble(self, p: Path, tok: theme.Tokens) -> QWidget:
        t = QCoreApplication.translate
        row, bubble, inner = self._make_bubble_row(outgoing=True, obj_name="webGuestSharedRow", tok=tok)
        top = QHBoxLayout()
        top.setSpacing(theme.SPACING[2])
        ico = QLabel(bubble)
        ico.setPixmap(icons.pixmap("folder" if p.is_dir() else "document", 20, tok.text_muted))
        ico.setAlignment(Qt.AlignmentFlag.AlignTop)
        top.addWidget(ico)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        name_lbl = _plain_label(p.name, bubble)
        name_font = theme.font_for(theme.TextStyle.BODY, name_lbl.font())
        name_font.setBold(True)
        name_lbl.setFont(name_font)
        name_lbl.setToolTip(safe_tooltip(str(p)))
        meta = t("WebGuest", "Thư mục") if p.is_dir() else format_size(_safe_path_size(p))
        meta_lbl = _plain_label(meta, bubble)
        meta_lbl.setProperty(theme.TONE_PROPERTY, "muted")
        info_col.addWidget(name_lbl)
        info_col.addWidget(meta_lbl)
        top.addLayout(info_col, 1)
        inner.addLayout(top)

        actions = QHBoxLayout()
        actions.setSpacing(theme.SPACING[1])
        actions.addStretch(1)
        rm_btn = QPushButton(t("WebGuest", "Bỏ"), bubble)
        rm_btn.setObjectName("webGuestRemoveSharedBtn")
        rm_btn.setProperty("bubbleAction", "true")
        rm_btn.setAccessibleName(texts.fill(t("WebGuest", "Bỏ {name} khỏi danh sách chia sẻ"), name=p.name))
        rm_btn.clicked.connect(functools.partial(self.remove_shared_path, p))
        actions.addWidget(rm_btn)
        inner.addLayout(actions)
        return row

    def _build_received_bubble(self, name: str, size: int, path: Path, tok: theme.Tokens) -> QWidget:
        t = QCoreApplication.translate
        row, bubble, inner = self._make_bubble_row(outgoing=False, obj_name="webGuestReceivedRow", tok=tok)
        top = QHBoxLayout()
        top.setSpacing(theme.SPACING[2])
        ico = QLabel(bubble)
        ico.setPixmap(icons.pixmap("document", 20, tok.text_muted))
        ico.setAlignment(Qt.AlignmentFlag.AlignTop)
        top.addWidget(ico)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        name_lbl = _plain_label(name, bubble)
        name_font = theme.font_for(theme.TextStyle.BODY, name_lbl.font())
        name_font.setBold(True)
        name_lbl.setFont(name_font)
        name_lbl.setToolTip(safe_tooltip(str(path)))
        meta_lbl = _plain_label(format_size(size), bubble)
        meta_lbl.setProperty(theme.TONE_PROPERTY, "muted")
        info_col.addWidget(name_lbl)
        info_col.addWidget(meta_lbl)
        top.addLayout(info_col, 1)
        inner.addLayout(top)

        actions = QHBoxLayout()
        actions.setSpacing(theme.SPACING[1])
        if shell.is_safe_to_open(path):
            open_btn = QPushButton(t("WebGuest", "Mở file"), bubble)
            open_btn.setObjectName("webGuestOpenReceivedBtn")
            open_btn.setProperty("bubbleAction", "true")
            open_btn.clicked.connect(functools.partial(self._open_received, path))
            actions.addWidget(open_btn)
        reveal_btn = QPushButton(t("WebGuest", "Hiện trong thư mục"), bubble)
        reveal_btn.setObjectName("webGuestRevealReceivedBtn")
        reveal_btn.setProperty("bubbleAction", "true")
        reveal_btn.clicked.connect(functools.partial(self._reveal_received, path))
        actions.addWidget(reveal_btn)
        actions.addStretch(1)
        inner.addLayout(actions)
        return row

    def _build_pending_upload_bubble(self, upload_id: str, tok: theme.Tokens) -> QWidget:
        t = QCoreApplication.translate
        rec = self._pending_uploads.get(upload_id, {})
        name = str(rec.get("filename") or "")
        size = int(rec.get("size") or 0)
        status = str(rec.get("status") or "pending")

        row, bubble, inner = self._make_bubble_row(
            outgoing=False, obj_name="webGuestPendingUploadRow", tok=tok
        )
        top = QHBoxLayout()
        top.setSpacing(theme.SPACING[2])
        ico = QLabel(bubble)
        ico.setPixmap(icons.pixmap("document", 20, tok.text_muted))
        ico.setAlignment(Qt.AlignmentFlag.AlignTop)
        top.addWidget(ico)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        name_lbl = _plain_label(name, bubble)
        name_font = theme.font_for(theme.TextStyle.BODY, name_lbl.font())
        name_font.setBold(True)
        name_lbl.setFont(name_font)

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
        info_col.addWidget(name_lbl)
        info_col.addWidget(meta_lbl)
        top.addLayout(info_col, 1)
        inner.addLayout(top)

        if status == "pending":
            actions = QHBoxLayout()
            actions.setSpacing(theme.SPACING[1])
            accept_btn = AnimatedButton(t("WebGuest", "Chấp nhận"), bubble, primary=True)
            accept_btn.setObjectName("webGuestAcceptUploadBtn")
            accept_btn.clicked.connect(functools.partial(self._respond_upload_request, upload_id, True))
            actions.addWidget(accept_btn)
            reject_btn = QPushButton(t("WebGuest", "Từ chối"), bubble)
            reject_btn.setObjectName("webGuestRejectUploadBtn")
            reject_btn.setProperty("bubbleAction", "true")
            reject_btn.clicked.connect(functools.partial(self._respond_upload_request, upload_id, False))
            actions.addWidget(reject_btn)
            actions.addStretch(1)
            inner.addLayout(actions)
        return row

    def _build_text_bubble(self, is_host: bool, text: str, tok: theme.Tokens) -> QWidget:
        t = QCoreApplication.translate
        row, bubble, inner = self._make_bubble_row(outgoing=is_host, obj_name="webGuestTextRow", tok=tok)
        inner.setContentsMargins(12, 8, 10, 8)
        content_row = QHBoxLayout()
        content_row.setContentsMargins(0, 0, 0, 0)
        content_row.setSpacing(8)

        body_lbl = _plain_label(text, bubble)
        body_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        max_text_w = 420
        fm = body_lbl.fontMetrics()
        natural_w = max((fm.horizontalAdvance(line) for line in text.splitlines()), default=0)
        if natural_w <= max_text_w:
            body_lbl.setWordWrap(False)
        else:
            body_lbl.setWordWrap(True)
            vp_w = self.chat_scroll.viewport().width()
            min_w = min(max_text_w, max(220, vp_w - 110)) if vp_w > 120 else 320
            body_lbl.setMinimumWidth(min_w)
        content_row.addWidget(body_lbl, 1, Qt.AlignmentFlag.AlignVCenter)

        copy_btn = QPushButton("", bubble)
        copy_btn.setObjectName("webGuestCopyTextItemBtn")
        copy_btn.setProperty("bubbleAction", "true")
        copy_btn.setFlat(True)
        copy_btn.setFixedSize(24, 24)
        copy_btn.setIconSize(QSize(16, 16))
        copy_btn.setIcon(icons.icon("copy", 20, tok.text_muted))
        copy_tip = t("WebGuest", "Sao chép")
        copy_btn.setAccessibleName(copy_tip)
        copy_btn.setToolTip(safe_tooltip(copy_tip))
        fb = CopiedFeedback(copy_btn)

        def _sync_copy_btn(active: bool, btn: QPushButton = copy_btn, colors: theme.Tokens = tok) -> None:
            lbl = t("WebGuest", "Đã chép") if active else t("WebGuest", "Sao chép")
            btn.setIcon(
                icons.icon("checkmark", 20, colors.accent_strong)
                if active
                else icons.icon("copy", 20, colors.text_muted)
            )
            btn.setAccessibleName(lbl)
            btn.setToolTip(safe_tooltip(lbl))

        fb.active_changed.connect(_sync_copy_btn)
        copy_btn.clicked.connect(functools.partial(self._copy_text_entry, text, fb))
        content_row.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignTop)
        inner.addLayout(content_row)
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
        self._clear_layout(self.peer_items_layout)
        peers = self._known_peers_for_sidebar()
        self.peers_title_label.setText(t("WebGuest", "Thiết bị (%n)", None, len(peers)))
        if not peers:
            self.peers_empty_label.setVisible(True)
            self.peer_list_widget.setVisible(False)
            return
        self.peers_empty_label.setVisible(False)
        self.peer_list_widget.setVisible(True)
        for p in peers:
            pid = str(p.get("id", ""))
            name = str(p.get("name") or pid[:8])
            ip = str(p.get("ip") or "")
            online = bool(p.get("online"))
            unread = self._peer_unread.get(pid, 0)
            status_lbl = t("WebGuest", "Trực tuyến") if online else t("WebGuest", "Ngoại tuyến")
            sub = f"{ip} · {status_lbl}" if ip else status_lbl
            title = f"{name} ({unread})" if unread > 0 else name
            is_sel = pid == self._selected_peer_id
            btn = _PeerItemButton(
                title=title,
                subtitle=sub,
                online=online,
                selected=is_sel,
                parent=self.peer_list_widget,
            )
            btn.setAccessibleName(f"{name} - {sub}")
            btn.setProperty("peerId", pid)
            btn.clicked.connect(functools.partial(self._select_peer, pid))
            self.peer_items_layout.addWidget(btn)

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
            self.chat_peer_title.setText(t("WebGuest", "Chưa chọn thiết bị"))
            self.chat_peer_sub.setText("")
            self.chat_peer_sub.setVisible(False)

    def _rebuild_chat_list(self, *, scroll_to_bottom: bool = False) -> None:
        self._clear_layout(self.chat_items_layout)
        bucket = self._selected_peer_id or ""
        items = self._peer_timelines.get(bucket, [])
        if not items:
            self.chat_empty_label.setVisible(True)
            self.chat_list_widget.setVisible(False)
            return
        self.chat_empty_label.setVisible(False)
        self.chat_list_widget.setVisible(True)
        tok = theme.tokens_for(self)
        for kind, payload in items:
            if kind == "shared":
                widget = self._build_shared_bubble(payload, tok)
            elif kind == "received":
                name, size, path = payload
                widget = self._build_received_bubble(name, size, path, tok)
            elif kind == "pending_upload":
                widget = self._build_pending_upload_bubble(payload, tok)
            else:
                is_host, text = payload
                widget = self._build_text_bubble(is_host, text, tok)
            self.chat_items_layout.addWidget(widget)
        if scroll_to_bottom:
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
        self.send_text_btn.setEnabled(self._session_active)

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
            finally:
                self.scope_combo.blockSignals(False)
        one_shot_text = t("WebGuest", "Chỉ dùng 1 lượt")
        self.one_shot_label.setText(one_shot_text)
        self.one_shot_check.setAccessibleName(one_shot_text)
        self.one_shot_check.retranslate()
        auto_accept_text = t("WebGuest", "Tự động nhận file")
        self.auto_accept_label.setText(auto_accept_text)
        self.auto_accept_check.setAccessibleName(auto_accept_text)
        self.auto_accept_check.retranslate()
        self.pin_heading.setText(t("WebGuest", "PIN:"))
        self._render_copy_short_button()
        self.wifi_qr_btn.setText(t("WebGuest", "QR Wi-Fi…"))
        self.wifi_ssid_input.setAccessibleName(t("WebGuest", "Tên mạng Wi-Fi"))
        self.wifi_ssid_input.setPlaceholderText(t("WebGuest", "Tên mạng Wi-Fi (SSID)"))
        self.wifi_password_input.setAccessibleName(t("WebGuest", "Mật khẩu Wi-Fi"))
        self.wifi_password_input.setPlaceholderText(t("WebGuest", "Mật khẩu Wi-Fi"))
        self.wifi_generate_btn.setText(t("WebGuest", "Tạo QR"))
        self.add_file_btn.set_label(t("WebGuest", "Chọn tệp chia sẻ qua trình duyệt"))
        self.add_folder_btn.set_label(t("WebGuest", "Chọn thư mục chia sẻ qua trình duyệt"))
        self.peers_empty_label.setText(t("WebGuest", "Chưa có thiết bị"))
        self.chat_empty_label.setText(t("WebGuest", "Thả tệp hoặc nhập tin nhắn bên dưới"))
        self.text_input.setAccessibleName(t("WebGuest", "Văn bản gửi sang trình duyệt"))
        self.text_input.setPlaceholderText(t("WebGuest", "Nhập tin nhắn…"))
        self.send_text_btn.setText(t("WebGuest", "Gửi"))
        self._refresh_chrome_styles()
        self._sync_session_controls()
        self._rebuild_peers_list()
        self._sync_chat_header()
        self._render_progress()
        self._rebuild_chat_list()
