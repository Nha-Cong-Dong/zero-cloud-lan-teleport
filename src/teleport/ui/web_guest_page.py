"""Trang Chế độ khách qua trình duyệt (Page.WEB_GUEST) cho PySide6/Qt.

Bố cục 3 cột không chặn: danh sách từng trình duyệt bên trái, khung trò chuyện
tách riêng từng thiết bị ở giữa và bảng mã QR / địa chỉ ngắn kèm PIN 6 số bên phải.
"""

from __future__ import annotations

import contextlib
import functools
import math
import os
import time
import weakref
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QMimeData,
    QObject,
    QRunnable,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFont,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QPixmap,
    QResizeEvent,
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
from teleport.core.qr import encode_wifi_qr
from teleport.net.web_guest import GuestScope
from teleport.paths import default_receive_dir
from teleport.ui import motion, sounds, texts, theme
from teleport.ui.buttons import AnimatedButton, CopiedFeedback
from teleport.ui.chat import save_clipboard_image
from teleport.ui.chat_bubbles import BubbleBar
from teleport.ui.chat_chrome import AttachmentStagingTray
from teleport.ui.drop_overlay import DropOverlay
from teleport.ui.file_preview import (
    DocumentPreviewDialog,
)
from teleport.ui.illustrations import Illustration, Scene
from teleport.ui.sounds import SoundCue
from teleport.ui.thumbnails import (
    QuickPreviewDialog,
    ThumbnailLoader,
)
from teleport.ui.web_guest_timeline import _WebGuestTimelineMixin
from teleport.ui.web_guest_widgets import (
    _DONE_SOUND_INTERVAL,
    _PEER_FLASH_DURATION_S,
    _PEER_FLASH_PULSES,
    _PEER_FLASH_TICK_MS,
    _TEXT_SOUND_MIN_INTERVAL_S,
    _format_pin,
    _guest_appearance,
    _load_web_font_bytes,
    _PeerItemButton,
    _plain_label,
    _SidebarFrame,
    _WebGuestCardBubble,
    qr_matrix_to_pixmap,
)
from teleport.ui.widgets import (
    AvatarKind,
    BadgeTone,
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
)

if TYPE_CHECKING:
    from teleport.app.node import Node
    from teleport.ui.bridge import NodeHost

file_dialog_factory: Callable[[QWidget | None], QFileDialog] = QFileDialog


class WebGuestPage(_WebGuestTimelineMixin, QWidget):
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
        self._rendered_chat_bucket: str | None = None
        self._rendered_chat_items: list[tuple[str, Any, float]] = []
        self._rendered_chat_theme: Any = None
        self._rendered_prev_ts: float | None = None
        self._rendered_prev_side: Direction | None = None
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
        self.chat_items_layout.setSpacing(0)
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
            if not self.isVisible():
                self._theme_dirty = True
                self._push_live_appearance()
            elif self._refresh_chrome_styles():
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
            self.idle_illustration.setFixedSize(*((160, 96) if compact else (200, 120)))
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
            for frame in row.findChildren(QFrame, "webGuestTextRow"):
                frame.setMaximumWidth(max_w)

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        if getattr(self, "_theme_dirty", False):
            self._theme_dirty = False
            if self._refresh_chrome_styles():
                self._rebuild_peers_list()
                self._rebuild_chat_list()
        if self._session_active and self._session_expires_mono is not None:
            self._update_countdown_label()
            if not self._countdown_timer.isActive():
                self._countdown_timer.start()

    def hideEvent(self, event: Any) -> None:
        super().hideEvent(event)
        if self._countdown_timer.isActive():
            self._countdown_timer.stop()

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
        new_tone = "danger" if rem <= 120 else "muted"
        if self.countdown_label.property(theme.TONE_PROPERTY) != new_tone:
            self.countdown_label.setProperty(theme.TONE_PROPERTY, new_tone)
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
                with contextlib.suppress(RuntimeError):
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
        page_ref = weakref.ref(self)

        class _FolderScanTask(QRunnable):
            def run(self_task) -> None:
                count = 0
                total = 0
                ok = True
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
                    ok = False
                page = page_ref()
                if page is not None and isValid(page):
                    with contextlib.suppress(RuntimeError):
                        page.folder_stats_ready.emit(str(path), count if ok else -1, total)

        task = _FolderScanTask()
        task.setAutoDelete(True)
        QThreadPool.globalInstance().start(task)

    def _on_folder_stats_ready(self, path_str: str, count: int, total: int) -> None:
        p = Path(path_str)
        self._folder_scanning.discard(p)
        if count < 0:
            return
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

        page_ref = weakref.ref(self)

        def _emit_if_alive(signal_name: str, *args: Any) -> None:
            page = page_ref()
            if page is None:
                return
            with contextlib.suppress(RuntimeError):
                if isValid(page):
                    getattr(page, signal_name).emit(*args)

        def on_prog(name: str, cur: int, tot: int) -> None:
            _emit_if_alive("upload_progress", name, cur, tot)

        def on_upload_req(uid: str, pid: str, pname: str, name: str, size: int) -> None:
            _emit_if_alive("upload_requested", uid, pid, pname, name, size)

        def on_peer_comp(pid: str, pname: str, name: str, size: int, path: Path) -> None:
            _emit_if_alive("peer_upload_completed", pid, pname, name, size, str(path))

        def on_peer_aborted(pid: str, name: str, reason: str) -> None:
            _emit_if_alive("peer_upload_aborted", pid, name, reason)

        def on_peer_text(pid: str, pname: str, text: str) -> None:
            _emit_if_alive("peer_text_received", pid, pname, text)

        def on_peers(peers_list: list[dict[str, Any]]) -> None:
            _emit_if_alive("peers_changed", peers_list)

        def on_timeout() -> None:
            _emit_if_alive("session_ended")

        def on_clients(count: int) -> None:
            _emit_if_alive("clients_changed", count)

        def on_dl_start(fid: str, name: str, pid: str, tot: int) -> None:
            _emit_if_alive("download_started", fid, name, pid, tot)

        def on_dl_prog(fid: str, pid: str, sent: int, tot: int) -> None:
            _emit_if_alive("download_progressed", fid, pid, sent, tot)

        def on_dl_done(fid: str, name: str, pid: str, sent: int) -> None:
            _emit_if_alive("download_completed", fid, name, pid, sent)

        def on_sess_ext(rem: float | None) -> None:
            _emit_if_alive("session_extended_remotely", rem)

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
            _emit_if_alive("interfaces_loaded", ifaces)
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
                _emit_if_alive("session_failed", str(result))
                return
            info, mapped = result
            _emit_if_alive("session_started", info, mapped)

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
            sounds.play(SoundCue.MESSAGE_INCOMING)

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

    def _refresh_chrome_styles(self) -> bool:
        tok = theme.tokens_for(self)
        bcol = tok.border.name()
        surface_bg = tok.surface.name()
        key = (bcol, surface_bg, tok.accent_strong.name())
        if getattr(self, "_chrome_style_key", None) == key:
            return False
        first = getattr(self, "_chrome_style_key", None) is None
        self._chrome_style_key = key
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
        if first:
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
        return True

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

    def _sync_session_controls(self) -> None:
        t = QCoreApplication.translate
        has_qr = self._session_info is not None
        self.qr_frame.setVisible(has_qr)
        self.qr_label.setVisible(has_qr)
        self.idle_illustration.setVisible(False)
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
