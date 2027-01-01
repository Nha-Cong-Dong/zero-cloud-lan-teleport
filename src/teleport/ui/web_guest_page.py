"""Trang Chế độ khách qua trình duyệt (Page.WEB_GUEST) cho PySide6/Qt.

Bố cục 3 cột không chặn: danh sách từng trình duyệt bên trái, khung trò chuyện
tách riêng từng thiết bị ở giữa và bảng mã QR / địa chỉ ngắn kèm PIN 6 số bên phải.
"""

from __future__ import annotations

import contextlib
import functools
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QMimeData,
    QObject,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QBoxLayout,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QMenu,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.app.web_guest import GuestSessionInfo
from teleport.net.web_guest import GuestScope
from teleport.ui import sounds, theme
from teleport.ui.chat import save_clipboard_image
from teleport.ui.drop_overlay import DropOverlay
from teleport.ui.file_preview import DocumentPreviewDialog
from teleport.ui.sounds import SoundCue
from teleport.ui.thumbnails import QuickPreviewDialog, ThumbnailLoader
from teleport.ui.web_guest_panel import _WebGuestPanelMixin
from teleport.ui.web_guest_session import _WebGuestSessionMixin
from teleport.ui.web_guest_timeline import _WebGuestTimelineMixin
from teleport.ui.web_guest_widgets import (
    _PEER_FLASH_TICK_MS,
    _WebGuestCardBubble,
)
from teleport.ui.web_guest_widgets import (
    _load_web_font_bytes as _load_web_font_bytes,
)
from teleport.ui.web_guest_widgets import (
    qr_matrix_to_pixmap as qr_matrix_to_pixmap,
)
from teleport.ui.widgets import BadgeTone, Direction, PageHeader

if TYPE_CHECKING:
    from teleport.app.node import Node
    from teleport.ui.bridge import NodeHost

file_dialog_factory: Callable[[QWidget | None], QFileDialog] = QFileDialog


class WebGuestPage(_WebGuestPanelMixin, _WebGuestSessionMixin, _WebGuestTimelineMixin, QWidget):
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

        self._init_state()

        self.header = PageHeader("", self)
        body = QWidget(self)
        body.setObjectName("webGuestTwoColBody")
        two_col = QHBoxLayout(body)
        two_col.setContentsMargins(0, 0, 0, 0)
        two_col.setSpacing(0)
        two_col.addWidget(self._build_left_panel(body))
        two_col.addWidget(self._build_chat_pane(body), 1)
        two_col.addWidget(self._build_right_panel(body))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.header)
        root.addWidget(body, 1)
        self._chat_pane.installEventFilter(self)
        self.composer.installEventFilter(self)

        self._drop_overlay = DropOverlay(self)
        self.setFocusProxy(self.header.back_button)
        self._connect_page_signals()
        self.retranslate()
        self._apply_responsive_layout()

    def _init_state(self) -> None:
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

    def _connect_page_signals(self) -> None:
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

    # ---- Thuộc tính công khai & hộp chọn tệp ---------------------------------------------------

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

    # ---- Drag & Drop, khay đính kèm & clipboard ------------------------------------------------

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

    # ---- Bố cục đáp ứng, kiểu khung & dịch chuỗi -----------------------------------------------

    def _chat_bubble_max_width(self) -> int:
        vp_w = self.chat_scroll.viewport().width()
        if vp_w <= 120:
            vp_w = max(360, self.width() - self.left_panel.maximumWidth() - self.right_panel.maximumWidth())
        return min(580, max(260, round((vp_w - 2 * theme.SPACING[3]) * 0.62)))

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
