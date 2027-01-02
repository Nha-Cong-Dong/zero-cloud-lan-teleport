"""Mixin dựng bố cục 3 cột và điều khiển bảng kết nối QR/PIN/Wi-Fi cho `WebGuestPage`."""

from __future__ import annotations

import contextlib
import time
from typing import TYPE_CHECKING, Any, cast

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QFont, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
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

from teleport.app.web_guest import GuestSessionInfo
from teleport.core.qr import encode_wifi_qr
from teleport.net.web_guest import GuestScope
from teleport.ui import motion, texts, theme
from teleport.ui.buttons import AnimatedButton, CopiedFeedback
from teleport.ui.chat_bubbles import BubbleBar
from teleport.ui.chat_chrome import AttachmentStagingTray
from teleport.ui.illustrations import Illustration, Scene
from teleport.ui.web_guest_widgets import (
    _format_pin,
    _plain_label,
    _SidebarFrame,
    qr_matrix_to_pixmap,
)
from teleport.ui.widgets import (
    AvatarKind,
    ChatInputEdit,
    DeviceAvatar,
    IconButton,
    InfoBar,
    InfoLevel,
    Presence,
    StatusBadge,
    ToggleSwitch,
)

if TYPE_CHECKING:
    from teleport.app.node import Node


class _WebGuestPanelMixin:
    """Dựng các vùng giao diện và xử lý tương tác của bảng kết nối bên phải."""

    _session_info: GuestSessionInfo | None
    _raw_qr_pixmap: QPixmap | None
    _qr_zoom_dialog: QDialog | None
    _preferred_ip: str | None
    _session_expires_mono: float | None

    def __getattr__(self, name: str) -> Any:  # pragma: no cover - chỉ phục vụ kiểm tra kiểu tĩnh mypy
        raise AttributeError(name)

    def _build_left_panel(self, body: QWidget) -> QWidget:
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
        return self.left_panel

    def _build_chat_pane(self, body: QWidget) -> QFrame:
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

        self._build_chat_header(chat_pane, chat_col)
        self._build_chat_scroll(chat_pane, chat_col)
        self._build_progress_strip(chat_pane, chat_col)
        self._build_composer(chat_pane, chat_col)
        return chat_pane

    def _build_chat_header(self, chat_pane: QFrame, chat_col: QVBoxLayout) -> None:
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

    def _build_chat_scroll(self, chat_pane: QFrame, chat_col: QVBoxLayout) -> None:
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

    def _build_progress_strip(self, chat_pane: QFrame, chat_col: QVBoxLayout) -> None:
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

    def _build_composer(self, chat_pane: QFrame, chat_col: QVBoxLayout) -> None:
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
        self.text_input.installEventFilter(cast(QWidget, self))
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

    def _build_right_panel(self, body: QWidget) -> QFrame:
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

        self._build_qr_and_access_block(sess_layout)
        self._build_session_action_buttons(sess_layout)
        self._build_options_panel(sess_layout)

        col.addWidget(self.session_card)
        col.addStretch(1)
        self.scroll_area.setWidget(content)
        right_vbox.addWidget(self.scroll_area, 1)
        return self.right_panel

    def _build_qr_and_access_block(self, sess_layout: QVBoxLayout) -> None:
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
        self.qr_label.installEventFilter(cast(QWidget, self))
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

    def _build_session_action_buttons(self, sess_layout: QVBoxLayout) -> None:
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

    def _build_options_panel(self, sess_layout: QVBoxLayout) -> None:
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

        self._build_wifi_panel(opts_layout)

        self.options_panel.setVisible(False)
        self._options_anim = motion.HeightAnimator(self.options_panel)
        sess_layout.addWidget(self.options_panel)

    def _build_wifi_panel(self, opts_layout: QVBoxLayout) -> None:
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

    # ---- Điều khiển bảng phải: tùy chọn, QR, đếm ngược, Wi-Fi ---------------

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
        dlg = QDialog(cast(QWidget, self))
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
