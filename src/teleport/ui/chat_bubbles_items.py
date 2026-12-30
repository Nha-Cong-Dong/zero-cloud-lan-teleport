"""Bong bóng lịch sử (`HistoryBubble`), tạm (`PendingBubble`), clipboard và văn bản."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QMetaMethod, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QContextMenuEvent,
    QFocusEvent,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from teleport.app.transfers import Direction, TransferKey, TransferResult
from teleport.core.history import HistoryEntry
from teleport.core.messages import ClipKind
from teleport.ui import chat_motion, icons, shell, texts, theme
from teleport.ui.buttons import CopiedFeedback
from teleport.ui.chat_bubbles_base import (
    _ICON,
    NOTE_PREVIEW_CHARS,
    WrapAnywhereLabel,
    _Bubble,
    _button,
    _ElidedLabel,
    _format_file_list,
    _icon_action,
    _IconLabel,
    _label,
    _unc_share,
    can_open_saved,
    clock_text,
    file_icon,
    files_text,
    full_timestamp_text,
    set_tone,
)
from teleport.ui.chat_motion import ThreadMotion, clipboard_glow_alpha
from teleport.ui.send import printable
from teleport.ui.thumbnails import is_visual_media
from teleport.ui.transfers_view import Kind, result_kind, result_status
from teleport.ui.widgets import BubbleEmphasis, IconButton
from teleport.ui.widgets import Direction as Side


def _result_of(value: str) -> TransferResult | None:
    try:
        return TransferResult(value)
    except ValueError:
        return None


class HistoryBubble(_Bubble):
    """Bong bóng của một mục lịch sử (xem docstring module); hỗ trợ “Gửi lại” khi nguồn còn."""

    open_clicked = Signal()
    open_file_clicked = Signal()
    export_receipt_clicked = Signal()
    resend_clicked = Signal(list)  # list[Path]
    files_list_requested = Signal()

    def __init__(
        self,
        entry: HistoryEntry,
        parent: QWidget | None = None,
        *,
        peer: str | None = None,
        receive_dir: Path | None = None,
    ) -> None:
        direction = Direction(entry.direction)
        try:
            at = entry.finished_at.timestamp()
        except (OverflowError, OSError, ValueError):
            at = 0.0
        super().__init__(Side.OUT if direction is Direction.SEND else Side.IN, parent, at=at)
        self.entry = entry
        self.key = TransferKey(entry.device_id, direction, entry.transfer_id)
        self.finished = True
        result = _result_of(entry.result)
        self.kind = Kind.ERROR if result is None else result_kind(result)
        self._peer = peer
        self._receive_dir = receive_dir
        self._receipt_available = False
        self._can_open_folder = False
        self._can_open_file = False
        self._can_toggle_files = False
        self._can_export_receipt = False
        self._files_expanded = False
        self._source_exists_cache: bool | None = None
        self._single_source_file_cache: bool | None = None
        self.files_list_label = _label(wrap=True, caption=True, tone="muted")
        self.files_list_label.setObjectName("bubbleFilesList")
        self.files_list_label.setVisible(False)
        self.resend_button = _button(self, accent=True)
        self.resend_button.setObjectName("resendHistoryBubbleButton")
        self.resend_button.clicked.connect(self._on_resend)
        self.resend_button.setVisible(False)
        self.status_row.addWidget(self.resend_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.more_button = _icon_action("more_horizontal", self)
        self.more_button.setObjectName("moreHistoryBubbleButton")
        self.more_button.setVisible(True)
        self.more_button.clicked.connect(self._open_more_menu)
        self.more_button.focus_changed.connect(lambda _on: self._on_hover_changed())
        self._actions_bar = QWidget(self)
        self._actions_bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        buttons = QHBoxLayout(self._actions_bar)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        buttons.addWidget(self.more_button)
        self._actions_bar.setVisible(False)
        self.body().addWidget(self._status_bar)
        self.body().addWidget(self.detail_label)
        self.body().addWidget(self.files_list_label)
        self.set_side_actions(self._actions_bar)
        self.set_emphasis(BubbleEmphasis.DANGER if self.kind is Kind.ERROR else BubbleEmphasis.NONE)
        self.set_receive_dir(receive_dir)
        self._render()

    def _can_delete(self) -> bool:
        return True

    def _on_hover_changed(self) -> None:
        show = self._hovered or self._row_hovered or self._menu_open or self._has_focus_within()
        self.set_side_actions_visible(show)

    def _open_more_menu(self) -> None:
        pos = self.more_button.mapToGlobal(self.more_button.rect().bottomLeft())
        self._popup_actions_menu(pos)

    def apply_updated_entry(self, entry: HistoryEntry) -> None:
        """Cập nhật lại mục lịch sử sau khi xóa bớt một ảnh/file bên trong nhóm."""
        self.entry = entry
        self._source_exists_cache = None
        self._single_source_file_cache = None
        self._has_thumb = False
        self._thumb_path = None
        self._has_grid_thumb = False
        self.thumb_label.clear()
        self.thumb_label.setVisible(False)
        self.thumb_grid.clear_grid()
        self._reset_size_inline()
        self.set_receive_dir(self._receive_dir)
        self._render()

    def _sync_actions_bar(self) -> None:
        self._on_hover_changed()

    def can_open_folder(self) -> bool:
        return self._can_open_folder

    def can_open_file(self) -> bool:
        return self._can_open_file

    def can_resend(self) -> bool:
        return self._has_existing_source()

    def can_toggle_files(self) -> bool:
        return self._can_toggle_files

    def can_export_receipt(self) -> bool:
        return self._can_export_receipt

    def folder(self) -> Path | None:
        """Thư mục cha của `saved_path` (để mở), hay None."""
        saved = self.entry.saved_path
        return Path(saved).parent if saved else None

    def set_receive_dir(self, receive_dir: Path | None) -> None:
        """Thư mục nhận hiện tại: quyết định “Hiện trong thư mục” của đường dẫn UNC (`can_open_saved`)."""
        self._receive_dir = receive_dir
        can_open = can_open_saved(self.entry.saved_path, receive_dir)
        self._can_open_folder = can_open
        saved = self.entry.saved_path
        if self.key.direction is Direction.RECEIVE:
            can_open_file = (
                can_open
                and self.entry.file_count == 1
                and saved is not None
                and bool(saved)
                and shell.is_safe_to_open(Path(saved))
            )
        else:
            src_raw = (
                self.entry.source_paths[0]
                if self.entry.file_count == 1 and len(self.entry.source_paths) == 1
                else ""
            )
            if not src_raw or _unc_share(src_raw) is not None:
                can_open_file = False
            else:
                if self._single_source_file_cache is None:
                    src_p = Path(src_raw)
                    self._single_source_file_cache = src_p.is_file() and shell.is_safe_to_open(src_p)
                can_open_file = self._single_source_file_cache
        self._can_open_file = can_open_file
        self._sync_actions_bar()

    def set_receipt_available(self, available: bool) -> None:
        self._receipt_available = bool(available)
        self._update_receipt()

    def _update_receipt(self) -> None:
        result = _result_of(self.entry.result)
        self._can_export_receipt = self._receipt_available and result is TransferResult.DONE
        self._sync_actions_bar()

    def _toggle_file_list(self) -> None:
        if self.isSignalConnected(QMetaMethod.fromSignal(self.files_list_requested)):
            self.files_list_requested.emit()
            return
        self._files_expanded = not self._files_expanded
        self._update_file_list()

    def _files_toggle_text(self) -> str:
        t = QCoreApplication.translate
        if self.entry.file_count == 1:
            return t("Chat", "Xem chi tiết tệp")
        return (
            t("Chat", "Ẩn danh sách")
            if self._files_expanded
            else t("Chat", "Xem %n file", None, self.entry.file_count)
        )

    def _update_file_list(self) -> None:
        has_items = (
            bool(self.entry.names)
            or bool(self.entry.saved_path)
            or bool(self.entry.saved_paths)
            or bool(self.entry.source_paths)
        )
        can_toggle = self.entry.file_count >= 1 and has_items
        self._can_toggle_files = can_toggle
        if not can_toggle:
            self.files_list_label.setVisible(False)
            self._sync_actions_bar()
            return
        if self._files_expanded and self.entry.file_count > 1:
            self.files_list_label.setText(_format_file_list(self.entry.names, self.entry.file_count))
        self.files_list_label.setVisible(self._files_expanded and self.entry.file_count > 1)
        self._sync_actions_bar()
        self._sync_thumb_header()

    def set_peer(self, peer: str | None) -> None:
        self._peer = peer
        self._render()

    def _drag_paths(self) -> Sequence[Path]:
        if self.key.direction is Direction.RECEIVE:
            if self.entry.saved_paths:
                return tuple(Path(p) for p in self.entry.saved_paths)
            return (Path(self.entry.saved_path),) if self.entry.saved_path else ()
        return tuple(Path(p) for p in self.entry.source_paths)

    def _has_existing_source(self) -> bool:
        if self.key.direction is not Direction.SEND or not self.entry.source_paths:
            return False
        if _result_of(self.entry.result) is TransferResult.UNPAIRED:
            return False
        if self._source_exists_cache is None:
            self._source_exists_cache = any(
                _unc_share(p) is None and Path(p).exists() for p in self.entry.source_paths
            )
        return self._source_exists_cache

    def _existing_source_paths(self) -> list[Path]:
        if self.key.direction is not Direction.SEND or not self.entry.source_paths:
            return []
        result = _result_of(self.entry.result)
        if result is TransferResult.UNPAIRED:
            return []
        paths = [Path(p) for p in self.entry.source_paths if _unc_share(p) is None and Path(p).exists()]
        self._source_exists_cache = bool(paths)
        return paths

    def _update_resend(self) -> None:
        result = _result_of(self.entry.result)
        show_inline = (
            result not in (TransferResult.DONE, TransferResult.UNPAIRED) and self._has_existing_source()
        )
        self.resend_button.setVisible(show_inline)
        self._sync_actions_bar()

    def _on_resend(self) -> None:
        paths = self._existing_source_paths()
        if paths:
            self.resend_clicked.emit(paths)
        else:
            self.resend_button.setVisible(False)
            self._sync_actions_bar()

    def focus_buttons(self) -> list[QWidget]:
        out: list[QWidget] = []
        if not self.resend_button.isHidden() and self.resend_button.isEnabled():
            out.append(self.resend_button)
        if not self._actions_bar.isHidden() and self.more_button.isEnabled():
            out.append(self.more_button)
        return out

    def searchable_text(self) -> str:
        return " ".join(
            p for p in (self.title_label.full_text(), *self.entry.names, self.status_label.text()) if p
        ).casefold()

    def _populate_context_menu(self, menu: object) -> None:
        if not isinstance(menu, QMenu):
            return
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        if self._can_open_file:
            act = QAction(icons.icon("document", 20, tok.text, tok.text_muted), t("Chat", "Mở file"), menu)
            act.triggered.connect(self.open_file_clicked.emit)
            menu.addAction(act)
        if self._can_open_folder:
            act = QAction(
                icons.icon("folder_open", 20, tok.text, tok.text_muted),
                t("Chat", "Hiện trong thư mục"),
                menu,
            )
            act.triggered.connect(self.open_clicked.emit)
            menu.addAction(act)
        if self._can_toggle_files:
            act = QAction(
                icons.icon("document", 20, tok.text, tok.text_muted), self._files_toggle_text(), menu
            )
            act.triggered.connect(self._toggle_file_list)
            menu.addAction(act)
        if self._has_existing_source():
            act = QAction(
                icons.icon("arrow_clockwise", 20, tok.text, tok.text_muted),
                t("Chat", "Gửi lại"),
                menu,
            )
            act.triggered.connect(self._on_resend)
            menu.addAction(act)
        if self._can_export_receipt:
            act = QAction(
                icons.icon("document_pdf", 20, tok.text, tok.text_muted),
                t("Chat", "Xuất biên lai…"),
                menu,
            )
            act.triggered.connect(self.export_receipt_clicked.emit)
            menu.addAction(act)

    def _render(self) -> None:
        if not hasattr(self, "entry"):
            return
        t = QCoreApplication.translate
        entry = self.entry
        if entry.file_count == 1 and entry.names:
            title = texts.file_label(entry.names[0])
        else:
            title = files_text(entry.file_count)
        self.title_label.set_full_text(title)
        when = clock_text(self.at)
        size = texts.format_size(max(0, entry.total_bytes))
        self.size_label.setText(size)
        hover_ts = full_timestamp_text(self.at)
        tip_parts = [p for p in (size if self._has_thumb else "", hover_ts) if p]
        self.setToolTip(" · ".join(tip_parts))
        single_name = entry.names[0] if entry.file_count == 1 and entry.names else None
        self.icon_label.set_icon(file_icon(entry.names, entry.file_count), file_name=single_name)
        result = _result_of(entry.result)
        if result is TransferResult.DONE:
            status = t("Chat", "Đã lưu") if self.key.direction is Direction.RECEIVE else t("Chat", "Đã gửi")
            self.status_icon.set_icon("checkmark", "success")
            set_tone(self.status_label, "success")
            # Ẩn dòng “Đã lưu / Đã gửi” khi hoàn tất để giao diện gọn đồng bộ với bản Web.
            self._status_bar.setVisible(False)
            self.status_icon.setVisible(False)
            self.status_label.setVisible(False)
        else:
            status = t("Transfers", "Lỗi") if result is None else result_status(result)
            if self.kind is Kind.ERROR:
                self.status_icon.set_icon("warning", "danger")
                set_tone(self.status_label, "danger")
            else:
                self.status_icon.set_icon("dismiss", "danger")
                set_tone(self.status_label, "danger")
            self._status_bar.setVisible(True)
            self.status_label.setVisible(True)
        self.status_label.setText(status)
        self.detail_label.setVisible(False)
        for button, text in (
            (self.resend_button, t("Chat", "Gửi lại")),
            (self.more_button, t("Chat", "Thao tác khác")),
        ):
            button.setText(text)
            button.setAccessibleName(text)
            button.setAccessibleDescription(title)
        self._update_resend()
        self._update_file_list()
        self._update_receipt()
        if entry.file_count == 1 and (not self._has_thumb or self.thumb_label.is_file_card()):
            raw_single = entry.saved_path or (entry.source_paths[0] if entry.source_paths else None)
            single_path = Path(raw_single) if raw_single else None
            card_name = single_name or (single_path.name if single_path is not None else title)
            if card_name and not is_visual_media(single_path or Path(card_name)):
                self.set_file_card(single_path, card_name, size)
        self._sync_thumb_header()
        self._sync_warm_mono_palette()
        peer = self._peer if self._peer is not None else texts.peer_label(entry.device_name, entry.device_id)
        if self.key.direction is Direction.SEND:
            who = texts.fill(t("Chat", "Gửi tới {name}"), name=peer)
        else:
            who = texts.fill(t("Chat", "Nhận từ {name}"), name=peer)
        parts = [who, f"{title}, {size}", status, when]
        self.set_summary(". ".join(p for p in parts if p) + ".")


# ---- PendingBubble ----------------------------------------------------------------------------


class PendingBubble(_Bubble):
    """Bong bóng tạm “Đang chuẩn bị…” của một lần gửi chưa có lượt (spec B3 mục 9b.22): OUT, icon
    theo loại file, tên hay “n file”, không cỡ (chưa `stat`), không thanh, không nút."""

    def __init__(
        self, token: int, names: Sequence[str], parent: QWidget | None = None, *, at: float = 0.0
    ) -> None:
        super().__init__(Side.OUT, parent, at=at)
        self.token = token
        self.names = tuple(names)
        self.finished = False
        self.size_label.setVisible(False)
        self.body().addWidget(self._status_bar)
        self.body().addWidget(self.detail_label)
        set_tone(self.status_label, "muted")
        self.detail_label.setVisible(False)
        self._render()

    def _render(self) -> None:
        if not hasattr(self, "token"):
            return
        t = QCoreApplication.translate
        count = len(self.names)
        title = texts.file_label(self.names[0]) if count == 1 else files_text(count)
        self.title_label.set_full_text(title)
        single_name = self.names[0] if count == 1 and self.names else None
        self.icon_label.set_icon(file_icon(self.names, count), file_name=single_name)
        status = t("Chat", "Đang chuẩn bị…")
        self.status_label.setText(status)
        self.set_summary(f"{title}. {status}")


# ---- ClipboardNote ----------------------------------------------------------------------------


def clipboard_title(ok: bool) -> str:
    """Dòng 1 của `ClipboardNote`."""
    t = QCoreApplication.translate
    if ok:
        return t("Chat", "Clipboard · đã chép vào máy này")
    return t("Chat", "Clipboard · chưa chép được vào máy này")


def clipboard_unavailable_text() -> str:
    """Dòng 2 sau khi “Thử lại” không còn clip để chép (`NOTHING_TO_RETRY`)."""
    return QCoreApplication.translate("Chat", "Clipboard này không còn để chép lại.")


def preview_line(preview: str | None) -> str:
    """Dòng không trắng đầu tiên của `preview`, ký tự lạ thành U+FFFD, tối đa `NOTE_PREVIEW_CHARS`
    code point; không có → ""."""
    if not preview:
        return ""
    for line in preview[:NOTE_PREVIEW_CHARS].splitlines():
        shown = printable(line.strip())
        if shown:
            return shown
    return ""


def clipboard_detail(
    kind: ClipKind | str | None, size: int, preview: str | None, image_size: tuple[int, int] | None
) -> str:
    """Dòng 2 của `ClipboardNote` (xem docstring module)."""
    t = QCoreApplication.translate
    shown_size = texts.format_size(max(0, int(size)))
    if kind == ClipKind.PNG:
        if image_size is not None:
            width, height = image_size
            return texts.fill(
                t("Chat", "Ảnh {width} × {height} · {size}"),
                width=str(int(width)),
                height=str(int(height)),
                size=shown_size,
            )
        return texts.fill(t("Chat", "Ảnh · {size}"), size=shown_size)
    line = preview_line(preview)
    if line:
        return line
    return texts.fill(t("Chat", "Văn bản · {size}"), size=shown_size)


class ClipboardNote(QFrame):
    """Dòng mảnh báo clipboard vừa nhận trong luồng chat (xem docstring module)."""

    retry_clicked = Signal()
    focus_entered = Signal()

    def __init__(
        self,
        device_id: str,
        *,
        ok: bool,
        kind: ClipKind | str | None,
        size: int,
        preview: str | None = None,
        image_size: tuple[int, int] | None = None,
        copy_text: str | None = None,
        image_png: bytes | None = None,
        peer: str = "",
        at: float = 0.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("clipboardNote")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # Tab do `ui.chat` (roving tabindex)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.device_id = device_id
        self.motion: ThreadMotion | None = None
        self.at = at
        self.ok = bool(ok)
        self.kind = kind
        self.byte_size = max(0, int(size))
        self._preview = preview[:NOTE_PREVIEW_CHARS] if isinstance(preview, str) else None
        self._copy_text = copy_text if isinstance(copy_text, str) and copy_text else None
        self._image_png = bytes(image_png) if isinstance(image_png, bytes | bytearray) and image_png else None
        self._copied = False
        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.setInterval(1500)
        self._copied_timer.timeout.connect(self._clear_copied)
        self.image_size = image_size
        self._peer = peer
        self._unavailable = False

        self.icon_label = _IconLabel(_ICON)
        self.thumb_label: QLabel | None = None
        if self.ok and self.kind in (ClipKind.PNG, ClipKind.PNG.value) and self._image_png:
            img = QImage.fromData(self._image_png)
            if not img.isNull():
                pix = QPixmap.fromImage(img).scaled(
                    44,
                    44,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                lbl = QLabel(self)
                lbl.setObjectName("clipboardImageThumb")
                lbl.setFixedSize(44, 44)
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl.setPixmap(pix)
                self.thumb_label = lbl
        self.title_label = _label(caption=True)
        title_font = self.title_label.font()
        title_font.setWeight(QFont.Weight.DemiBold)
        self.title_label.setFont(title_font)
        self.title_label.setObjectName("clipboardNoteTitle")
        self.detail_label = _ElidedLabel(Qt.TextElideMode.ElideRight)
        self.detail_label.setObjectName("clipboardNoteDetail")
        self.detail_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.detail_label.font()))
        self.detail_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.copy_button = _button(self)
        self.copy_button.setObjectName("clipboardCopyButton")
        self.copy_button.clicked.connect(self._on_copy)
        self.retry_button = _button(self)
        self.retry_button.setObjectName("clipboardRetryButton")
        self.retry_button.clicked.connect(self.retry_clicked)

        lines = QVBoxLayout()
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(0)
        lines.addWidget(self.title_label)
        lines.addWidget(self.detail_label)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(theme.SPACING[1], theme.SPACING[0], theme.SPACING[1], theme.SPACING[0])
        layout.setSpacing(theme.SPACING[1])
        if self.thumb_label is not None:
            layout.addWidget(self.thumb_label, 0, Qt.AlignmentFlag.AlignVCenter)
            self.icon_label.setVisible(False)
        else:
            layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(lines, 1)
        layout.addWidget(self.copy_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.retry_button, 0, Qt.AlignmentFlag.AlignVCenter)
        can_copy_text = (
            self.ok and self.kind in (ClipKind.TEXT, ClipKind.TEXT.value) and self._copy_text is not None
        )
        can_copy_image = (
            self.ok and self.kind in (ClipKind.PNG, ClipKind.PNG.value) and self._image_png is not None
        )
        self.copy_button.setVisible(can_copy_text or can_copy_image)
        self.retry_button.setVisible(not self.ok)
        self.icon_label.set_icon("clipboard_paste", "text_muted")
        self._render()

    @property
    def unavailable(self) -> bool:
        """“Thử lại” đã báo không còn clip để chép lại."""
        return self._unavailable

    def title(self) -> str:
        return self.title_label.text()

    def detail(self) -> str:
        return self.detail_label.full_text()

    def focus_buttons(self) -> list[QWidget]:
        return [
            button
            for button in (self.copy_button, self.retry_button)
            if not button.isHidden() and button.isEnabled()
        ]

    def searchable_text(self) -> str:
        return f"{self.title()} {self.detail()}".casefold()

    def _on_copy(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return
        if self._copy_text:
            clipboard.setText(self._copy_text)
        elif self._image_png:
            img = QImage.fromData(self._image_png)
            if img.isNull():
                return
            clipboard.setImage(img)
        else:
            return
        self._copied = True
        self._copied_timer.start()
        self._render()

    def _clear_copied(self) -> None:
        self._copied = False
        self._render()

    def set_peer(self, peer: str) -> None:
        if peer != self._peer:
            self._peer = peer
            self._render()

    def set_busy(self, busy: bool) -> None:
        """Đang chờ kết quả “Thử lại”: tắt nút (bấm thêm không gửi yêu cầu nữa)."""
        self.retry_button.setEnabled(not busy)

    def set_unavailable(self) -> None:
        """“Thử lại” trả `NOTHING_TO_RETRY`: câu “không còn để chép lại”, ẩn nút."""
        self._unavailable = True
        if self.retry_button.hasFocus():
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        self.retry_button.setVisible(False)
        self._render()

    def _render(self) -> None:
        title = clipboard_title(self.ok)
        detail = (
            clipboard_unavailable_text()
            if self._unavailable
            else clipboard_detail(self.kind, self.byte_size, self._preview, self.image_size)
        )
        self.title_label.setText(title)
        self.detail_label.set_full_text(detail)
        t = QCoreApplication.translate
        copy_label = t("Chat", "Đã chép") if self._copied else t("Chat", "Chép lại")
        self.copy_button.setText(copy_label)
        self.copy_button.setAccessibleName(copy_label)
        self.copy_button.setAccessibleDescription(detail)
        self.retry_button.setText(texts.retry())
        self.retry_button.setAccessibleName(texts.retry())
        self.retry_button.setAccessibleDescription(title)
        summary = t("Chat", "Clipboard từ {name}: {title}. {detail}")
        self.setAccessibleName(texts.fill(summary, name=self._peer, title=title, detail=detail))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self._render()

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.update()
        self.focus_entered.emit()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        st = None if self.motion is None else self.motion.state(self)
        glow = 0.0
        if st is not None and st.clip_glow_at is not None:
            glow = clipboard_glow_alpha(chat_motion._now() - st.clip_glow_at)
        show_ring = theme.shows_focus_ring(self)
        if glow <= 0.0 and not show_ring:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            radius = theme.RADIUS_CONTROL
            rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            if glow > 0.0:
                t = theme.tokens_for(self)
                fill = QColor(t.accent)
                fill.setAlphaF(min(1.0, 0.08 * glow))
                border = QColor(t.accent_strong)
                border.setAlphaF(min(1.0, 0.85 * glow))
                painter.setBrush(fill)
                painter.setPen(QPen(border, 1.5))
                painter.drawRoundedRect(rect, radius, radius)
            if show_ring:
                dark = theme.is_dark_palette(QApplication.palette())
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(theme.focus_ring_color(dark), 2))
                painter.drawRoundedRect(rect, radius, radius)
        finally:
            painter.end()


# ---- TextBubble -------------------------------------------------------------------------------


_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_URL_TRAILING_PUNCT = ".,;:!?)]}"


def _strip_url_trailing(url: str) -> tuple[str, str]:
    core = url
    tail = ""
    while core and core[-1] in _URL_TRAILING_PUNCT:
        ch = core[-1]
        if ch == ")" and core.count("(") >= core.count(")"):
            break
        if ch == "]" and core.count("[") >= core.count("]"):
            break
        if ch == "}" and core.count("{") >= core.count("}"):
            break
        tail = ch + tail
        core = core[:-1]
    return core, tail


def _linkify_text(text: str, *, link_color: str | None = None) -> str | None:
    """Chuyển URL `http(s)://` thành thẻ `<a>` an toàn (escape HTML); không có URL → None."""
    if not _URL_RE.search(text):
        return None
    parts: list[str] = []
    pos = 0
    found = False
    style_attr = f' style="color:{link_color};"' if link_color else ""
    for match in _URL_RE.finditer(text):
        start, end = match.span()
        if start > pos:
            parts.append(html.escape(text[pos:start]))
        core, tail = _strip_url_trailing(match.group(0))
        if core.lower().startswith(("http://", "https://")) and len(core) > 8:
            esc = html.escape(core, quote=True)
            parts.append(f'<a href="{esc}"{style_attr}>{html.escape(core)}</a>')
            found = True
        else:
            parts.append(html.escape(core))
        if tail:
            parts.append(html.escape(tail))
        pos = end
    if not found:
        return None
    if pos < len(text):
        parts.append(html.escape(text[pos:]))
    return "".join(parts).replace("\n", "<br>")


class TextBubble(_Bubble):
    """Bong bóng tin nhắn văn bản trực tiếp giữa hai máy đã ghép đôi."""

    retry_clicked = Signal()
    delete_clicked = Signal()

    def __init__(
        self,
        device_id: str,
        *,
        text: str,
        outgoing: bool,
        at: float = 0.0,
        msg_id: str = "",
        peer: str = "",
        status: str = "sent",
        from_history: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        side = Side.OUT if outgoing else Side.IN
        super().__init__(side, parent, at=at)
        self.setObjectName("textBubble")
        self.device_id = device_id
        self.outgoing = bool(outgoing)
        self.msg_id = msg_id
        self.from_history = bool(from_history)
        self._text = text
        self._peer = peer
        self._status = status
        self.finished = True

        self.icon_label.setVisible(False)
        self.title_label.setVisible(False)
        self.size_label.setVisible(False)
        self.setMinimumWidth(0)
        if self.body().count() > 0:
            self.body().takeAt(0)

        self.body().setContentsMargins(15, 9, 15, 9)
        self.body().setSpacing(2)

        self.message_label = WrapAnywhereLabel(parent=self)
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.message_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.message_label.setObjectName("textBubbleBody")
        rich = _linkify_text(text)
        self._has_links = rich is not None
        if rich is not None:
            self.message_label.setTextFormat(Qt.TextFormat.RichText)
            self.message_label.setOpenExternalLinks(True)
            self.message_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            self.message_label.setText(rich)
        else:
            self.message_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.message_label.setText(text)
        self.message_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.body().addWidget(self.message_label)

        self._meta_bar = QWidget(self)
        self._meta_bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        meta = QHBoxLayout(self._meta_bar)
        meta.setContentsMargins(0, 2, 0, 0)
        meta.setSpacing(theme.SPACING[1])
        self.time_label = _label(caption=True, tone="muted")
        self.time_label.setObjectName("textBubbleTime")
        self.time_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.time_label.setVisible(False)
        meta.addWidget(self.time_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.status_label = _label(caption=True, tone="muted")
        self.status_label.setObjectName("textBubbleStatus")
        self.status_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.status_label.setVisible(False)
        meta.addWidget(self.status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.retry_button = _button(self, accent=True)
        self.retry_button.setText(QCoreApplication.translate("Chat", "Thử lại"))
        self.retry_button.setObjectName("textBubbleRetryButton")
        self.retry_button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.retry_button.clicked.connect(self.retry_clicked)
        self.retry_button.setVisible(False)
        meta.addWidget(self.retry_button, 0, Qt.AlignmentFlag.AlignVCenter)
        meta.addStretch(1)
        self._meta_bar.setVisible(False)
        self.body().addWidget(self._meta_bar)

        self._actions_bar = QWidget(self)
        self._actions_bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        side_row = QHBoxLayout(self._actions_bar)
        side_row.setContentsMargins(0, 0, 0, 0)
        side_row.setSpacing(6)
        self.copy_button = IconButton(
            "copy",
            QCoreApplication.translate("Chat", "Sao chép"),
            self._actions_bar,
            show_text=False,
        )
        self.copy_button.setObjectName("textBubbleCopyButton")
        self.copy_button.setProperty("sideCircleAction", "true")
        self.copy_button.setFixedSize(28, 28)
        self.copy_button.setIconSize(QSize(15, 15))
        self.copy_button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._copy_feedback = CopiedFeedback(self.copy_button)
        self._copy_feedback.active_changed.connect(self._on_copy_feedback)
        self.copy_button.clicked.connect(self._on_copy_clicked)
        self.delete_button = IconButton(
            "delete",
            QCoreApplication.translate("Chat", "Xóa tin nhắn"),
            self._actions_bar,
            show_text=False,
        )
        self.delete_button.setObjectName("textBubbleDeleteButton")
        self.delete_button.setProperty("sideCircleAction", "true")
        self.delete_button.setFixedSize(28, 28)
        self.delete_button.setIconSize(QSize(15, 15))
        self.delete_button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.delete_button.clicked.connect(self.delete_clicked)
        # Thùng rác luôn nằm ngoài cùng: bên trái khi mình gửi, bên phải khi máy kia gửi.
        if outgoing:
            side_row.addWidget(self.delete_button, 0, Qt.AlignmentFlag.AlignVCenter)
            side_row.addWidget(self.copy_button, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            side_row.addWidget(self.copy_button, 0, Qt.AlignmentFlag.AlignVCenter)
            side_row.addWidget(self.delete_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self._actions_bar.setVisible(False)
        self._hovered = False
        self._row_hovered = False
        self._menu_open = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.set_side_actions(self._actions_bar)
        self._render()

    def _sync_text_side_actions(self) -> None:
        self.set_side_actions_visible(self._hovered or self._row_hovered or self._menu_open)

    def set_row_hovered(self, hovered: bool) -> None:
        if self._row_hovered == hovered:
            return
        self._row_hovered = hovered
        self._sync_text_side_actions()

    def enterEvent(self, event: object) -> None:
        self._hovered = True
        self._sync_text_side_actions()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._sync_text_side_actions()
        super().leaveEvent(event)

    def _on_context_menu_closed(self) -> None:
        self._menu_open = False
        self._hovered = self.underMouse()
        parent = self.parentWidget()
        self._row_hovered = parent.underMouse() if parent is not None else False
        self._sync_text_side_actions()

    @property
    def text(self) -> str:
        return self._text

    @property
    def status(self) -> str:
        return self._status

    def set_status(self, status: str) -> None:
        if status == self._status:
            return
        self._status = status
        self._render()

    def focus_buttons(self) -> list[QWidget]:
        out: list[QWidget] = []
        if self.copy_button.isEnabled() and not self.copy_button.isHidden():
            out.append(self.copy_button)
        if self.delete_button.isEnabled() and not self.delete_button.isHidden():
            out.append(self.delete_button)
        if self.retry_button.isEnabled() and not self.retry_button.isHidden():
            out.append(self.retry_button)
        return out

    def searchable_text(self) -> str:
        return self._text.casefold()

    def set_peer(self, peer: str | None) -> None:
        self._peer = peer or ""
        self._render()

    def retranslate(self) -> None:
        super().retranslate()
        if hasattr(self, "message_label"):
            self._render()

    def _on_copy_clicked(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._text)
        self._copy_feedback.trigger()

    def _on_copy_feedback(self, active: bool) -> None:
        self._render_copy_button(active)

    def extend_text_context_menu(self, menu: QMenu) -> None:
        """Gắn mục “Xóa tin nhắn” (icon đỏ đồng bộ Android) vào menu chuột phải của `message_label`."""
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        menu.addSeparator()
        act = QAction(icons.icon("delete", 20, tok.danger, tok.text_muted), t("Chat", "Xóa tin nhắn"), menu)
        act.triggered.connect(self.delete_clicked)
        menu.addAction(act)
        self._menu_open = True
        menu.aboutToHide.connect(self._on_context_menu_closed)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        menu = QMenu(self)
        menu.setObjectName("textBubbleContextMenu")
        theme.style_menu(menu)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        copy_act = QAction(icons.icon("copy", 20, tok.text, tok.text_muted), t("Chat", "Sao chép"), menu)
        copy_act.triggered.connect(self._on_copy_clicked)
        menu.addAction(copy_act)
        menu.addSeparator()
        del_act = QAction(
            icons.icon("delete", 20, tok.danger, tok.text_muted), t("Chat", "Xóa tin nhắn"), menu
        )
        del_act.triggered.connect(self.delete_clicked)
        menu.addAction(del_act)
        self._menu_open = True
        menu.aboutToHide.connect(self._on_context_menu_closed)
        menu.popup(event.globalPos())
        event.accept()

    def _render_copy_button(self, copied: bool) -> None:
        t = QCoreApplication.translate
        self.copy_button.set_icon_name("checkmark" if copied else "copy")
        self.copy_button.set_label(t("Chat", "Đã chép") if copied else t("Chat", "Sao chép"))

    def _is_warm_mono_out(self) -> bool:
        return (
            self.outgoing
            and theme.is_dark_palette(QApplication.palette())
            and theme.current_accent() == "graphite"
        )

    def _sync_text_palette(self) -> None:
        if not hasattr(self, "message_label"):
            return
        t = theme.tokens_for(self)
        warm = self._is_warm_mono_out()
        if warm:
            self.message_label.setProperty("onLightOut", "true")
            self.time_label.setProperty(theme.TONE_PROPERTY, None)
            self.time_label.setProperty("onLightOut", "muted")
            status_tone = self.status_label.property(theme.TONE_PROPERTY)
            self.status_label.setProperty("onLightOut", "danger" if status_tone == "danger" else "muted")
            if self._has_links:
                rich = _linkify_text(self._text, link_color=t.surface.name())
                if rich is not None:
                    self.message_label.setText(rich)
        else:
            self.message_label.setProperty("onLightOut", None)
            self.time_label.setProperty("onLightOut", None)
            self.time_label.setProperty(theme.TONE_PROPERTY, "muted")
            self.status_label.setProperty("onLightOut", None)
            if self._has_links:
                rich = _linkify_text(self._text, link_color=t.accent_text.name())
                if rich is not None:
                    self.message_label.setText(rich)
        self.copy_button.set_icon_color(None)
        self.delete_button.set_icon_color(None)
        for lbl in (self.message_label, self.time_label, self.status_label):
            style = lbl.style()
            style.unpolish(lbl)
            style.polish(lbl)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ApplicationPaletteChange,
            QEvent.Type.StyleChange,
        ):
            self._sync_text_palette()
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        dark = theme.is_dark_palette(QApplication.palette())
        base_rect = self.bubble_rect()
        rect = base_rect.adjusted(0.5, 0.5, -0.5, -0.5)
        radius = min(18.0, rect.height() / 2.0)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        if self._is_warm_mono_out():
            fill = t.text
            pen_color: QColor | None = None
        elif self.outgoing:
            fill = t.bubble_out
            pen_color = None
        else:
            fill = t.bubble_in
            pen_color = None if dark else t.border
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(fill)
            painter.setPen(QPen(pen_color, 1.0) if pen_color is not None else Qt.PenStyle.NoPen)
            painter.drawPath(path)
            if theme.shows_focus_ring(self):
                inset = 3.0
                focus_rect = base_rect.adjusted(inset, inset, -inset, -inset)
                focus_path = QPainterPath()
                focus_path.addRoundedRect(focus_rect, max(4.0, radius - inset), max(4.0, radius - inset))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(theme.focus_ring_color(dark), 2))
                painter.drawPath(focus_path)
        finally:
            painter.end()

    def _render(self) -> None:
        if not hasattr(self, "message_label"):
            return
        self._sync_text_palette()
        t = QCoreApplication.translate
        when = clock_text(self.at)
        self.time_label.setText(when)
        self.time_label.setVisible(False)
        self.setToolTip(full_timestamp_text(self.at))
        status_note = ""
        if self.outgoing and self._status == "queued":
            status_note = t("Chat", "Đang chờ gửi khi kết nối lại")
            set_tone(self.status_label, "muted")
        elif self.outgoing and self._status == "failed":
            status_note = t("Chat", "Gửi thất bại")
            set_tone(self.status_label, "danger")
        self._sync_text_palette()
        self.status_label.setText(status_note)
        self.status_label.setVisible(bool(status_note))
        self.retry_button.setText(t("Chat", "Thử lại"))
        show_retry = self.outgoing and self._status == "failed"
        self.retry_button.setVisible(show_retry)
        self._meta_bar.setVisible(bool(status_note) or show_retry)
        self.delete_button.set_label(t("Chat", "Xóa tin nhắn"))
        self._render_copy_button(self._copy_feedback.active)
        peer = texts.peer_label(self._peer, self.device_id)
        who = (
            texts.fill(t("Chat", "Tin nhắn tới {name}"), name=peer)
            if self.outgoing
            else texts.fill(t("Chat", "Tin nhắn từ {name}"), name=peer)
        )
        parts = [who, self._text, status_note, when]
        self.set_summary(". ".join(p for p in parts if p) + ".")
