"""Thành phần khung trên/dưới của khung trò chuyện: đầu luồng, tìm kiếm, thanh nhập."""

from __future__ import annotations

import contextlib
import functools
from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    QRectF,
    QSignalBlocker,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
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

from teleport.core.messages import MAX_CHAT_TEXT_BYTES
from teleport.ui import icons, shortcuts, texts, theme
from teleport.ui.buttons import AnimatedButton
from teleport.ui.chat_bubbles_base import paint_cover_thumb
from teleport.ui.file_preview import file_type_pixmap
from teleport.ui.shortcuts import Shortcut
from teleport.ui.thumbnails import (
    ThumbnailLoader,
    is_video_thumbnailable,
    is_visual_media,
)
from teleport.ui.widgets import (
    AvatarKind,
    ChatInputEdit,
    DeviceAvatar,
    IconButton,
    Presence,
    safe_tooltip,
)

_AVATAR = 40  # px, avatar ở đầu luồng
_ICON = 20  # px
_PAGE_STEP = 5  # bong bóng mỗi lần PageUp / PageDown
_MARGIN = theme.SPACING[3]
_PALETTE_EVENTS = (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange)


class PasteOutcome(StrEnum):
    """Kết quả của `ChatView.paste_mime` (dán file đã chép)."""

    SENT = "sent"  # đã phát `send_files_requested`
    NO_DEVICE = "no_device"  # chưa chọn máy: gợi ý ghép đôi
    NOT_FILES = "not_files"  # clipboard không phải file cục bộ: gợi ý “Đồng bộ clipboard”
    BLOCKED = "blocked"  # máy đang chọn không gửi tới được


def paste_no_device_text() -> str:
    """Gợi ý khi dán file mà chưa chọn máy nào (mvp mục 8)."""
    return texts.fill(
        QCoreApplication.translate(
            "Chat", "Ghép đôi một máy trước ({discover_key}), rồi nhấn {key} để gửi file đã chép."
        ),
        discover_key=shortcuts.key_text(Shortcut.DISCOVER),
        key=shortcuts.key_text(Shortcut.PASTE_FILES),
    )


def paste_not_files_text(name: str) -> str:
    """Gợi ý khi dán mà clipboard không phải file (mvp mục 8); `name` đã qua `texts.peer_label`."""
    return texts.fill(
        QCoreApplication.translate(
            "Chat",
            "{key} ở đây chỉ gửi file đã chép trong {file_manager}. Chữ và ảnh đi qua “Đồng bộ clipboard” "
            "với {name} (Cài đặt ▸ Thiết bị tin cậy, cần bật ở cả hai máy): chép ở máy này rồi dán thẳng "
            "ở máy kia.",
        ),
        key=shortcuts.key_text(Shortcut.PASTE_FILES),
        file_manager=texts.file_manager_name(),
        name=name,
    )


def paste_settings_text() -> str:
    """Nút của gợi ý khi dán không phải file."""
    return QCoreApplication.translate("Chat", "Mở Cài đặt")


class ChatHeader(QWidget):
    """Đầu luồng: avatar, tên máy, dòng trạng thái và các nút thao tác nhanh; đường kẻ dưới 1 px `border`."""

    clipboard_toggled = Signal(bool)
    auto_accept_toggled = Signal(bool)
    search_toggled = Signal(bool)
    info_toggled = Signal(bool)
    connect_ip_requested = Signal()
    retry_connect_requested = Signal()
    send_clipboard_image_requested = Signal()
    device_settings_requested = Signal()
    clear_history_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chatHeader")
        self._key: str | None = None
        self._quick_available = False
        self._panel_open = False
        self._menu: QMenu | None = None
        self.avatar = DeviceAvatar(self, diameter=_AVATAR, presence=Presence.OFFLINE, ring="surface")
        self.name_label = QLabel(self)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.name_label.setFont(theme.font_for(theme.TextStyle.SECTION, self.name_label.font()))
        self.status_label = QLabel(self)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.status_label.font()))
        self.status_label.setProperty(theme.TONE_PROPERTY, "muted")
        for label in (self.name_label, self.status_label):
            label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        column.addWidget(self.name_label)
        column.addWidget(self.status_label)
        self.action_row = QHBoxLayout()  # chỗ cho nút đầu luồng (B3c)
        self.action_row.setContentsMargins(0, 0, 0, 0)
        self.action_row.setSpacing(theme.SPACING[0])

        t = QCoreApplication.translate
        self.clipboard_button = IconButton("clipboard_paste", t("Chat", "Đồng bộ clipboard"), self)
        self.clipboard_button.setObjectName("chatHeaderClipboardButton")
        self.clipboard_button.setCheckable(True)
        self.clipboard_button.toggled.connect(self.clipboard_toggled)
        self.auto_accept_button = IconButton("checkmark_circle", t("Chat", "Luôn tự động nhận file"), self)
        self.auto_accept_button.setObjectName("chatHeaderAutoAcceptButton")
        self.auto_accept_button.setCheckable(True)
        self.auto_accept_button.toggled.connect(self.auto_accept_toggled)
        self.search_button = IconButton("search", t("Chat", "Tìm trong luồng"), self)
        self.search_button.setObjectName("chatHeaderSearchButton")
        self.search_button.setCheckable(True)
        self.search_button.toggled.connect(self.search_toggled)
        self.info_button = IconButton("info", t("Chat", "Thông tin máy"), self)
        self.info_button.setObjectName("chatHeaderInfoButton")
        self.info_button.setCheckable(True)
        self.info_button.toggled.connect(self.info_toggled)
        self.more_button = IconButton("more_horizontal", t("Chat", "Thao tác khác"), self)
        self.more_button.setObjectName("chatHeaderMoreButton")
        self.more_button.clicked.connect(self._open_more_menu)
        for btn in (
            self.clipboard_button,
            self.auto_accept_button,
            self.search_button,
            self.info_button,
            self.more_button,
        ):
            btn.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(theme.SPACING[2])
        layout.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(column, 1)
        layout.addLayout(self.action_row)
        self._layout = layout
        self._chrome_right_inset = 0
        self._narrow_more = False
        self.retranslate()

    def set_chrome_right_inset(self, inset: int) -> None:
        """Chừa khoảng trống bên phải cho cụm nút cửa sổ khi tích hợp thanh tiêu đề."""
        value = max(0, int(inset))
        if self._chrome_right_inset != value:
            self._chrome_right_inset = value
            self._layout.setContentsMargins(20, 14, 20 + value, 14)

    def _sync_action_visibility(self) -> None:
        for btn, shown in (
            (self.clipboard_button, False),
            (self.auto_accept_button, False),
            (self.search_button, self._quick_available),
            (self.info_button, self._quick_available and not self._narrow_more),
            (self.more_button, self._quick_available and self._narrow_more),
        ):
            if shown:
                if self.action_row.indexOf(btn) < 0:
                    self.action_row.addWidget(btn)
                btn.setVisible(True)
            else:
                btn.setVisible(False)
                if self.action_row.indexOf(btn) >= 0:
                    self.action_row.removeWidget(btn)

    def set_narrow_more_visible(self, narrow: bool) -> None:
        flag = bool(narrow)
        if self._narrow_more != flag:
            self._narrow_more = flag
            self._sync_action_visibility()

    def set_quick_actions_available(self, available: bool) -> None:
        self._quick_available = bool(available)
        self._sync_action_visibility()

    def set_quick_state(self, *, clipboard: bool, auto_accept: bool) -> None:
        with QSignalBlocker(self.clipboard_button):
            self.clipboard_button.setChecked(bool(clipboard))
        with QSignalBlocker(self.auto_accept_button):
            self.auto_accept_button.setChecked(bool(auto_accept))

    def set_search_active(self, active: bool) -> None:
        with QSignalBlocker(self.search_button):
            self.search_button.setChecked(bool(active))

    def set_info_active(self, active: bool) -> None:
        self._panel_open = bool(active)
        with QSignalBlocker(self.info_button):
            self.info_button.setChecked(self._panel_open)
        self._sync_action_visibility()

    def retranslate(self) -> None:
        t = QCoreApplication.translate
        self.clipboard_button.set_label(t("Chat", "Đồng bộ clipboard"))
        self.auto_accept_button.set_label(t("Chat", "Luôn tự động nhận file"))
        self.search_button.set_label(t("Chat", "Tìm trong luồng"))
        self.info_button.set_label(t("Chat", "Thông tin máy"))
        self.more_button.set_label(t("Chat", "Thao tác khác"))

    def _open_more_menu(self) -> None:
        old, self._menu = self._menu, None
        if old is not None:
            with contextlib.suppress(RuntimeError):
                old.close()
                old.deleteLater()
        t = QCoreApplication.translate
        menu = QMenu(self)
        menu.setObjectName("chatHeaderMoreMenu")
        theme.style_menu(menu)
        menu.setAccessibleName(t("Chat", "Thao tác với thiết bị"))
        items = (
            (t("Chat", "Kết nối bằng IP…"), self.connect_ip_requested),
            (t("Chat", "Thử kết nối lại"), self.retry_connect_requested),
            (t("Chat", "Cài đặt cho thiết bị này…"), self.device_settings_requested),
            (t("Chat", "Xóa lịch sử với máy này…"), self.clear_history_requested),
        )
        for text, signal in items:
            action = QAction(text, menu)
            action.triggered.connect(lambda _=False, s=signal: s.emit())
            menu.addAction(action)
        self._menu = menu
        pos = (
            self.more_button.mapToGlobal(self.more_button.rect().bottomLeft())
            if self.more_button.isVisible()
            else QCursor.pos()
        )
        menu.popup(pos)

    def set_device(
        self,
        name: str,
        status: str,
        presence: Presence,
        *,
        key: str | None = None,
        os_name: str | None = None,
    ) -> None:
        """Đổi máy hiện ở đầu luồng; chấm chỉ chuyển màu dần khi `key` trùng lần trước (cùng máy)."""
        same = key is not None and key == self._key
        self._key = key
        self.name_label.setText(name)
        self.status_label.setText(status)
        self.status_label.setVisible(bool(status))
        self.avatar.set_kind(
            AvatarKind.PHONE if (os_name or "").lower() in ("android", "ios") else AvatarKind.DESKTOP
        )
        self.avatar.set_presence(presence, animate=same)
        self.setAccessibleName(f"{name}. {status}" if status else name)

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        try:
            inset = 16
            if self.width() > inset * 2:
                edge = QColor(theme.tokens_for(self).border)
                edge.setAlpha(155)
                pen = QPen(edge, 1.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                y = self.height() - 1
                painter.drawLine(inset, y, self.width() - inset, y)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in _PALETTE_EVENTS:
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


class ChatSearchBar(QWidget):
    """Thanh tìm nhanh trong luồng chat hiện tại (`Ctrl+F` hoặc nút Kính lúp)."""

    query_changed = Signal(str)
    close_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chatSearchBar")
        t = QCoreApplication.translate
        self.edit = QLineEdit(self)
        self.edit.setObjectName("chatSearchEdit")
        self.edit.setClearButtonEnabled(True)
        self.edit.textChanged.connect(self.query_changed)
        self.edit.installEventFilter(self)
        self.count_label = QLabel(self)
        self.count_label.setObjectName("chatSearchCount")
        self.count_label.setTextFormat(Qt.TextFormat.PlainText)
        self.count_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.count_label.font()))
        self.count_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.close_button = IconButton("dismiss", t("Chat", "Đóng tìm kiếm"), self)
        self.close_button.setObjectName("chatSearchClose")
        self.close_button.clicked.connect(self.close_requested)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(_MARGIN, theme.SPACING[1], _MARGIN, theme.SPACING[1])
        layout.setSpacing(theme.SPACING[1])
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.count_label)
        layout.addWidget(self.close_button)
        self.setVisible(False)
        self.retranslate()

    def set_count(self, matches: int) -> None:
        if matches < 0:
            self.count_label.setText("")
            self.count_label.setVisible(False)
        else:
            self.count_label.setText(QCoreApplication.translate("Chat", "%n kết quả", None, matches))
            self.count_label.setVisible(True)

    def focus_edit(self) -> None:
        self.edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self.edit.selectAll()

    def retranslate(self) -> None:
        t = QCoreApplication.translate
        hint = t("Chat", "Tìm file hoặc nội dung trong luồng…")
        self.edit.setPlaceholderText(hint)
        self.edit.setAccessibleName(hint)
        self.close_button.set_label(t("Chat", "Đóng tìm kiếm"))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched is self.edit
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Escape
        ):
            self.close_requested.emit()
            return True
        return super().eventFilter(watched, event)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


_STAGING_BOX = 60  # px tổng ô (gồm nút xóa góc trên phải)
_STAGING_CARD = 52  # px khung ảnh/file bo góc
_STAGING_REMOVE = 20  # px nút xóa tròn


class _StagingAddTile(QPushButton):
    """Ô `+` ở đầu khay đính kèm để chọn thêm ảnh hoặc file vào cùng lượt gửi."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.setObjectName("stagingAddButton")
        self.setFixedSize(_STAGING_BOX, _STAGING_BOX)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)

    def paintEvent(self, _event: QPaintEvent) -> None:
        tok = theme.tokens_for(self)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            card = QRectF(
                0.5, float(_STAGING_BOX - _STAGING_CARD) - 0.5, float(_STAGING_CARD), float(_STAGING_CARD)
            )
            path = QPainterPath()
            path.addRoundedRect(card, 10.0, 10.0)
            fill = tok.selected if self.underMouse() else tok.surface_raised
            painter.fillPath(path, fill)
            painter.setPen(QPen(tok.border_strong if self.underMouse() else tok.border, 1.0))
            painter.drawPath(path)
            ico_sz = 20
            pix = icons.pixmap("add", ico_sz, tok.text, self.devicePixelRatioF())
            ix = card.x() + (card.width() - ico_sz) / 2.0
            iy = card.y() + (card.height() - ico_sz) / 2.0
            painter.drawPixmap(int(ix), int(iy), pix)
        finally:
            painter.end()


class _StagingRemoveBadge(QPushButton):
    """Nút tròn `×` ở góc trên phải mỗi ô đính kèm chờ gửi."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.setObjectName("stagingRemoveButton")
        self.setFixedSize(_STAGING_REMOVE, _STAGING_REMOVE)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setToolTip(safe_tooltip(label))
        self.setAccessibleName(label)

    def paintEvent(self, _event: QPaintEvent) -> None:
        tok = theme.tokens_for(self)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            bg = tok.danger if self.underMouse() else tok.surface_raised
            fg = tok.surface_raised if self.underMouse() else tok.text
            painter.setBrush(bg)
            painter.setPen(QPen(tok.border_strong, 1.0))
            painter.drawEllipse(rect)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            pix = icons.pixmap("dismiss", 20, fg, self.devicePixelRatioF())
            target = QRectF((self.width() - 10.0) / 2.0, (self.height() - 10.0) / 2.0, 10.0, 10.0)
            painter.drawPixmap(target, pix, QRectF(pix.rect()))
        finally:
            painter.end()


class _StagingItemTile(QWidget):
    """Một ô ảnh/file đang xếp chờ trong khay đính kèm của thanh nhập."""

    remove_clicked = Signal(Path)

    def __init__(self, path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("stagingItemTile")
        self.path = path
        self._pixmap: QPixmap | None = None
        self._is_image = is_visual_media(path)
        self._is_video = is_video_thumbnailable(path)
        # D4: không gọi stat()/is_dir() trên thread Qt khi kéo-thả để tránh treo UI với ổ mạng.
        self._is_dir = not self._is_image and not path.suffix
        self.setFixedSize(_STAGING_BOX, _STAGING_BOX)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(safe_tooltip(path.name or str(path)))
        rm_label = texts.fill(
            QCoreApplication.translate("Chat", "Bỏ {name} khỏi lượt gửi"),
            name=path.name or str(path),
        )
        self.remove_button = _StagingRemoveBadge(rm_label, self)
        self.remove_button.move(_STAGING_BOX - _STAGING_REMOVE, 0)
        self.remove_button.clicked.connect(lambda: self.remove_clicked.emit(self.path))

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap if (pixmap is not None and not pixmap.isNull()) else None
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        tok = theme.tokens_for(self)
        painter = QPainter(self)
        try:
            card = QRectF(
                0.5, float(_STAGING_BOX - _STAGING_CARD) - 0.5, float(_STAGING_CARD), float(_STAGING_CARD)
            )
            if self._is_image:
                paint_cover_thumb(painter, card, self._pixmap, tok, radius=10.0, is_video=self._is_video)
                return
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            clip = QPainterPath()
            clip.addRoundedRect(card, 10.0, 10.0)
            painter.fillPath(clip, tok.surface_raised)
            ico_sz = 20.0
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            pix = file_type_pixmap(
                self.path.name or str(self.path),
                is_dir=self._is_dir,
                size=20,
                tokens=tok,
                dpr=float(self.devicePixelRatioF() or 1.0),
            )
            ix = card.x() + (card.width() - ico_sz) / 2.0
            iy = card.y() + 7.0
            painter.drawPixmap(QRectF(ix, iy, ico_sz, ico_sz), pix, QRectF(pix.rect()))
            font = theme.font_for(theme.TextStyle.CAPTION, self.font())
            font.setPointSizeF(max(7.5, font.pointSizeF() - 1.5))
            painter.setFont(font)
            painter.setPen(tok.text)
            text_rect = QRectF(card.x() + 4.0, card.y() + 28.0, card.width() - 8.0, 18.0)
            elided = painter.fontMetrics().elidedText(
                self.path.name or str(self.path),
                Qt.TextElideMode.ElideMiddle,
                int(text_rect.width()),
            )
            painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignCenter), elided)
            painter.setPen(QPen(tok.border, 1.0))
            painter.drawPath(clip)
        finally:
            painter.end()


class AttachmentStagingTray(QWidget):
    """Khay xếp chờ ảnh/file ngay phía trên ô nhập tin nhắn để gửi gộp trong một lượt."""

    add_clicked = Signal()
    remove_clicked = Signal(Path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("attachmentStagingTray")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._thumbs: ThumbnailLoader | None = None
        self._paths: list[Path] = []
        self._tiles: list[_StagingItemTile] = []

        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("attachmentStagingScroll")
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._scroll.viewport().setStyleSheet("background: transparent;")

        self._body = QWidget(self._scroll)
        self._body.setStyleSheet("background: transparent;")
        self._row = QHBoxLayout(self._body)
        self._row.setContentsMargins(0, 2, 0, 2)
        self._row.setSpacing(8)
        self.add_button = _StagingAddTile(self._body)
        self.add_button.clicked.connect(self.add_clicked)
        self._row.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignBottom)
        self._row.addStretch(1)
        self._scroll.setWidget(self._body)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._scroll)
        self.setFixedHeight(_STAGING_BOX + 8)
        self.setVisible(False)
        self.retranslate()

    def set_thumbnail_loader(self, loader: ThumbnailLoader | None) -> None:
        self._thumbs = loader

    def paths(self) -> tuple[Path, ...]:
        return tuple(self._paths)

    def has_items(self) -> bool:
        return bool(self._paths)

    def set_paths(self, paths: Sequence[Path]) -> None:
        new_paths = list(paths)
        if new_paths == self._paths:
            self.setVisible(bool(new_paths))
            return
        self._paths = new_paths
        for tile in self._tiles:
            self._row.removeWidget(tile)
            tile.deleteLater()
        self._tiles.clear()
        for idx, p in enumerate(self._paths):
            tile = _StagingItemTile(p, self._body)
            tile.remove_clicked.connect(self.remove_clicked)
            self._row.insertWidget(idx + 1, tile, 0, Qt.AlignmentFlag.AlignBottom)
            self._tiles.append(tile)
            if self._thumbs is not None and tile._is_image:
                req = p if p.is_absolute() else p.resolve()
                self._thumbs.request(
                    req,
                    functools.partial(self._apply_tile_pixmap, tile),
                    size=_STAGING_CARD,
                    dpr=self.devicePixelRatioF(),
                )
        self.setVisible(bool(self._paths))

    @staticmethod
    def _apply_tile_pixmap(tile: _StagingItemTile, pixmap: QPixmap | None) -> None:
        if isValid(tile):
            tile.set_pixmap(pixmap)

    def retranslate(self) -> None:
        tip = QCoreApplication.translate("Chat", "Thêm ảnh hoặc file vào lượt gửi")
        self.add_button.setToolTip(safe_tooltip(tip))
        self.add_button.setAccessibleName(tip)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in _PALETTE_EVENTS:
            self.update()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


class ChatComposer(QWidget):
    """Thanh dưới luồng: khay xếp chờ ảnh/file, các nút gửi và ô nhập tin nhắn; đường kẻ trên 1 px
    `border`."""

    paste_clipboard_requested = Signal()
    clipboard_picker_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chatComposer")
        t = QCoreApplication.translate
        self.staging_tray = AttachmentStagingTray(self)
        self.send_button = IconButton(
            "attach",
            t("Chat", "Gửi file"),
            self,
            shortcut=shortcuts.sequence(Shortcut.PICK_FILES),
            show_text=False,
        )
        self.send_button.setObjectName("chatSendButton")
        self.send_folder_button = IconButton(
            "folder",
            t("Chat", "Gửi thư mục"),
            self,
            show_text=False,
        )
        self.send_folder_button.setObjectName("chatSendFolderButton")
        self.send_multi_button = IconButton(
            "arrow_upload",
            t("Chat", "Gửi tới nhiều máy"),
            self,
            show_text=False,
        )
        self.send_multi_button.setObjectName("chatSendMultiButton")
        self.push_clipboard_button = IconButton(
            "clipboard_paste",
            t("Chat", "Gửi clipboard"),
            self,
            show_text=False,
        )
        self.push_clipboard_button.setObjectName("chatPushClipboardButton")
        # Gom 3 thao tác gửi phụ vào 1 nút menu “Thêm” để thanh nhập gọn thoáng, đồng bộ với Web/Android.
        for aux_btn in (self.send_folder_button, self.send_multi_button, self.push_clipboard_button):
            aux_btn.setVisible(False)
        self.more_send_button = IconButton(
            "add",
            t("Chat", "Tùy chọn gửi khác"),
            self,
            show_text=False,
        )
        self.more_send_button.setObjectName("chatMoreSendButton")
        self.more_send_button.clicked.connect(self._open_send_menu)
        self._send_menu: QMenu | None = None
        self.text_input = ChatInputEdit(self)
        self.text_input.setObjectName("chatTextInput")
        self.text_input.setMinimumWidth(100)
        self.text_input.setPlaceholderText(t("Chat", "Nhập tin nhắn…"))
        self.text_input.setAccessibleName(t("Chat", "Nhập tin nhắn"))
        self.send_text_button = AnimatedButton(t("Chat", "Gửi"), self, primary=True)
        self.send_text_button.setObjectName("chatSendTextButton")
        self.send_text_button.setAccessibleName(t("Chat", "Gửi tin nhắn"))
        self.byte_counter = QLabel(self)
        self.byte_counter.setObjectName("chatByteCounter")
        self.byte_counter.setTextFormat(Qt.TextFormat.PlainText)
        self.byte_counter.setProperty(theme.TONE_PROPERTY, "muted")
        self.byte_counter.setFont(theme.font_for(theme.TextStyle.CAPTION, self.byte_counter.font()))
        self.byte_counter.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.byte_counter.setVisible(False)
        self.text_input.textChanged.connect(self._update_byte_counter)
        self.hint_icon = QLabel(self)
        self.hint_icon.setFixedSize(_ICON, _ICON)
        self.hint_icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hint_icon.setVisible(False)
        self.hint_label = QLabel(self)
        self.hint_label.setTextFormat(Qt.TextFormat.PlainText)
        self.hint_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.hint_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.hint_label.font()))
        self.hint_label.setWordWrap(True)
        self.hint_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hint_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._offline = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 10, 20, 12)
        outer.setSpacing(6)
        outer.addWidget(self.staging_tray)
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.send_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.more_send_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.text_input, 1, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.byte_counter, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.send_text_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.hint_icon, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.hint_label, 0, Qt.AlignmentFlag.AlignBottom)
        outer.addLayout(layout)

    def _open_send_menu(self) -> None:
        old, self._send_menu = self._send_menu, None
        if old is not None:
            with contextlib.suppress(RuntimeError):
                old.close()
                old.deleteLater()
        t = QCoreApplication.translate
        menu = QMenu(self)
        menu.setObjectName("chatMoreSendMenu")
        theme.style_menu(menu)
        paste_act = QAction(t("Chat", "Dán từ clipboard"), menu)
        paste_act.setEnabled(self.send_button.isEnabled())
        paste_act.triggered.connect(self.paste_clipboard_requested.emit)
        menu.addAction(paste_act)
        pick_clip_act = QAction(t("Chat", "Chọn từ clipboard…"), menu)
        pick_clip_act.setEnabled(self.send_button.isEnabled())
        pick_clip_act.triggered.connect(self.clipboard_picker_requested.emit)
        menu.addAction(pick_clip_act)
        menu.addSeparator()
        for text, btn in (
            (t("Chat", "Chọn thư mục…"), self.send_folder_button),
            (t("Chat", "Gửi tới nhiều máy…"), self.send_multi_button),
            (t("Chat", "Gửi nội dung clipboard"), self.push_clipboard_button),
        ):
            act = QAction(text, menu)
            act.setEnabled(btn.isEnabled())
            act.triggered.connect(lambda _=False, b=btn: b.click())
            menu.addAction(act)
        self._send_menu = menu
        pos = self.more_send_button.mapToGlobal(self.more_send_button.rect().topLeft())
        menu.popup(pos)

    def _update_byte_counter(self) -> None:
        raw = self.text_input.toPlainText().strip()
        used = len(raw.encode("utf-8")) if raw else 0
        warn_at = int(MAX_CHAT_TEXT_BYTES * 0.8)
        if used < warn_at:
            self.byte_counter.setVisible(False)
            return
        over = used > MAX_CHAT_TEXT_BYTES
        self.byte_counter.setText(f"{used / 1024:.1f} / {MAX_CHAT_TEXT_BYTES // 1024} KiB")
        self.byte_counter.setProperty(theme.TONE_PROPERTY, "danger" if over else "muted")
        self.byte_counter.style().unpolish(self.byte_counter)
        self.byte_counter.style().polish(self.byte_counter)
        self.byte_counter.setVisible(True)

    @property
    def offline(self) -> bool:
        return self._offline

    def set_hint(self, text: str, *, offline: bool) -> None:
        self._offline = offline
        has_text = bool(text)
        self.hint_label.setText(text)
        self.hint_label.setAccessibleName(text)
        self.hint_label.setVisible(has_text)
        align = Qt.AlignmentFlag.AlignLeft if offline else Qt.AlignmentFlag.AlignRight
        self.hint_label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
        self.hint_icon.setVisible(offline and has_text)
        self._refresh_icon()
        # Trình đọc màn hình: các nút gửi nói luôn máy kia đang ngoại tuyến.
        desc = text or (
            QCoreApplication.translate("Chat", "Ngoại tuyến — file sẽ tự gửi khi máy kia mở lại")
            if offline
            else ""
        )
        self.send_button.setAccessibleDescription(desc)
        self.more_send_button.setAccessibleDescription(desc)
        self.send_folder_button.setAccessibleDescription(desc)
        self.send_multi_button.setAccessibleDescription(desc)
        self.push_clipboard_button.setAccessibleDescription(desc)
        self.text_input.setAccessibleDescription(desc)
        self.send_text_button.setAccessibleDescription(desc)

    def _refresh_icon(self) -> None:
        if self._offline:
            color = theme.tokens_for(self).text_muted
            self.hint_icon.setPixmap(icons.pixmap("cloud_off", _ICON, color, self.devicePixelRatioF()))

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        try:
            inset = 16
            if self.width() > inset * 2:
                edge = QColor(theme.tokens_for(self).border)
                edge.setAlpha(155)
                pen = QPen(edge, 1.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawLine(inset, 0, self.width() - inset, 0)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (*_PALETTE_EVENTS, QEvent.Type.DevicePixelRatioChange):
            self._refresh_icon()
            self.update()
