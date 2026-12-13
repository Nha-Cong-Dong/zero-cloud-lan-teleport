"""Thành phần khung trên/dưới của khung trò chuyện: đầu luồng, tìm kiếm, thanh nhập."""

from __future__ import annotations

import contextlib
from enum import StrEnum

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    QSignalBlocker,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QCursor,
    QKeyEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from teleport.ui import icons, shortcuts, texts, theme
from teleport.ui.buttons import AnimatedButton
from teleport.ui.shortcuts import Shortcut
from teleport.ui.widgets import (
    ChatInputEdit,
    DeviceAvatar,
    IconButton,
    Presence,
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
        self.retranslate()

    def _sync_action_visibility(self) -> None:
        for btn, shown in (
            (self.clipboard_button, False),
            (self.auto_accept_button, False),
            (self.search_button, self._quick_available),
            (self.info_button, self._quick_available),
            (self.more_button, False),
        ):
            if shown:
                if self.action_row.indexOf(btn) < 0:
                    self.action_row.addWidget(btn)
                btn.setVisible(True)
            else:
                btn.setVisible(False)
                if self.action_row.indexOf(btn) >= 0:
                    self.action_row.removeWidget(btn)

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

    def set_device(self, name: str, status: str, presence: Presence, *, key: str | None = None) -> None:
        """Đổi máy hiện ở đầu luồng; chấm chỉ chuyển màu dần khi `key` trùng lần trước (cùng máy)."""
        same = key is not None and key == self._key
        self._key = key
        self.name_label.setText(name)
        self.status_label.setText(status)
        self.status_label.setVisible(bool(status))
        self.avatar.set_presence(presence, animate=same)
        self.setAccessibleName(f"{name}. {status}" if status else name)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.fillRect(0, self.height() - 1, self.width(), 1, theme.tokens_for(self).border)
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


class ChatComposer(QWidget):
    """Thanh dưới luồng: các nút gửi (file, thư mục, nhiều máy) và câu gợi ý; đường kẻ trên 1 px
    `border`."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chatComposer")
        t = QCoreApplication.translate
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
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 12, 20, 12)
        layout.setSpacing(10)
        layout.addWidget(self.send_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.more_send_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.text_input, 1, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.send_text_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.hint_icon, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.hint_label, 0, Qt.AlignmentFlag.AlignBottom)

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
        for text, btn in (
            (t("Chat", "Gửi thư mục…"), self.send_folder_button),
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
        painter = QPainter(self)
        try:
            painter.fillRect(0, 0, self.width(), 1, theme.tokens_for(self).border)
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (*_PALETTE_EVENTS, QEvent.Type.DevicePixelRatioChange):
            self._refresh_icon()
            self.update()
