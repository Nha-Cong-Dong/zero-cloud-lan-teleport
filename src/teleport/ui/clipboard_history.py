"""Hộp thoại lịch sử clipboard cục bộ trong RAM (không chặn, tuyệt đối không ghi đĩa, mvp N9)."""

from __future__ import annotations

import datetime
import functools
from pathlib import Path

from PySide6.QtCore import QBuffer, QCoreApplication, QIODevice, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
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

from teleport.app.clipboard import ClipboardHistoryEntry, LocalClipboardHistory
from teleport.core.messages import ClipKind
from teleport.ui import send, texts, theme
from teleport.ui.buttons import CopiedFeedback


def _plain_label(text: str, parent: QWidget | None = None, *, muted: bool = False) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    lbl.setWordWrap(True)
    lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    if muted:
        lbl.setProperty(theme.TONE_PROPERTY, "muted")
    return lbl


class ClipboardHistoryDialog(QDialog):
    """Hiển thị clipboard hiện tại và tối đa 25 mục gần nhất trong RAM để chép lại hoặc đưa vào chat."""

    insert_text_requested = Signal(str)
    insert_image_requested = Signal(bytes)
    insert_paths_requested = Signal(list)  # list[Path]

    def __init__(
        self,
        history: LocalClipboardHistory,
        parent: QWidget | None = None,
        *,
        allow_insert: bool = False,
    ) -> None:
        super().__init__(parent)
        self._history = history
        self._allow_insert = allow_insert
        self.setObjectName("clipboardHistoryDialog")
        self.setModal(False)
        self.resize(520, 560)

        root = QVBoxLayout(self)
        root.setContentsMargins(theme.SPACING[4], theme.SPACING[3], theme.SPACING[4], theme.SPACING[3])
        root.setSpacing(theme.SPACING[2])

        self.notice_label = _plain_label("", self, muted=True)
        self.notice_label.setObjectName("clipboardHistoryNotice")
        root.addWidget(self.notice_label)

        top_row = QHBoxLayout()
        top_row.setSpacing(theme.SPACING[2])
        self.search_edit = QLineEdit(self)
        self.search_edit.setObjectName("clipboardHistorySearch")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self.refresh)
        self.clear_button = QPushButton(self)
        self.clear_button.setObjectName("clipboardHistoryClearButton")
        self.clear_button.clicked.connect(self._on_clear)
        top_row.addWidget(self.search_edit, 1)
        top_row.addWidget(self.clear_button, 0)
        root.addLayout(top_row)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("clipboardHistoryScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget(self.scroll_area)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(theme.SPACING[2])
        self.empty_label = _plain_label("", self.body, muted=True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body_layout.addWidget(self.empty_label)
        self.body_layout.addStretch(1)
        self.scroll_area.setWidget(self.body)
        root.addWidget(self.scroll_area, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.close_button = QPushButton(self)
        self.close_button.setObjectName("clipboardHistoryCloseButton")
        self.close_button.clicked.connect(self.close)
        footer.addWidget(self.close_button)
        root.addLayout(footer)

        self._rows: list[QWidget] = []
        self._retranslate()
        self.refresh()

    def _retranslate(self) -> None:
        t = QCoreApplication.translate
        self.setWindowTitle(t("ClipboardHistory", "Lịch sử clipboard"))
        self.notice_label.setText(
            t("ClipboardHistory", "Chỉ giữ tạm trong RAM (tối đa 25 mục / 32 MiB), tự xóa khi tắt ứng dụng.")
        )
        self.search_edit.setPlaceholderText(t("ClipboardHistory", "Tìm theo nội dung hoặc tên máy…"))
        self.clear_button.setText(t("ClipboardHistory", "Xóa tất cả"))
        self.close_button.setText(t("ClipboardHistory", "Đóng"))

    def set_allow_insert(self, allow: bool) -> None:
        self._allow_insert = bool(allow)

    def refresh(self) -> None:
        t = QCoreApplication.translate
        for row in self._rows:
            self.body_layout.removeWidget(row)
            row.hide()
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()

        query = self.search_edit.text().strip()
        items = self._history.search(query)
        self.clear_button.setEnabled(bool(self._history.entries()))
        live_card = self._build_current_clipboard_card() if (self._allow_insert and not query) else None
        if live_card is None and not items:
            self.empty_label.setText(
                t("ClipboardHistory", "Không tìm thấy mục nào khớp.")
                if query
                else t("ClipboardHistory", "Chưa có mục clipboard nào trong phiên này.")
            )
            self.empty_label.setVisible(True)
            return
        self.empty_label.setVisible(False)
        insert_idx = 0
        if live_card is not None:
            self.body_layout.insertWidget(insert_idx, live_card)
            self._rows.append(live_card)
            insert_idx += 1
        for entry in items:
            card = self._build_card(entry)
            self.body_layout.insertWidget(insert_idx, card)
            self._rows.append(card)
            insert_idx += 1

    def _build_current_clipboard_card(self) -> QFrame | None:
        cb = QApplication.clipboard()
        if cb is None:
            return None
        mime = cb.mimeData()
        if mime is None:
            return None
        t = QCoreApplication.translate
        paths = send.clipboard_paths(mime)
        img: QImage | None = None
        if not paths and mime.hasImage():
            cand = cb.image()
            if not cand.isNull():
                img = cand
        text_val = ""
        if not paths and img is None and mime.hasText():
            text_val = mime.text().strip()
        if not paths and img is None and not text_val:
            return None

        card = QFrame(self.body)
        card.setObjectName("clipboardCurrentItem")
        card.setProperty(theme.SURFACE_PROPERTY, "raised")
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        row = QHBoxLayout(card)
        row.setContentsMargins(theme.SPACING[3], theme.SPACING[2], theme.SPACING[3], theme.SPACING[2])
        row.setSpacing(theme.SPACING[2])

        png_bytes: bytes | None = None
        if img is not None:
            pix = QPixmap.fromImage(img).scaled(
                56,
                56,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            thumb = QLabel(card)
            thumb.setFixedSize(56, 56)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setPixmap(pix)
            row.addWidget(thumb, 0, Qt.AlignmentFlag.AlignTop)
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            if img.save(buf, "PNG"):  # type: ignore[call-overload]
                png_bytes = bytes(buf.data().data())

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        meta_lbl = _plain_label(t("ClipboardHistory", "Clipboard hiện tại"), card, muted=True)
        meta_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, meta_lbl.font()))
        col.addWidget(meta_lbl)
        if paths:
            summary = (
                paths[0].name
                if len(paths) == 1
                else t("ClipboardHistory", "%n file đã chép", None, len(paths))
            )
            col.addWidget(_plain_label(summary, card))
        elif img is not None:
            col.addWidget(_plain_label(f"{img.width()}×{img.height()} px", card))
        else:
            preview = text_val.replace("\r\n", "\n")
            if len(preview) > 220:
                preview = preview[:220] + "…"
            col.addWidget(_plain_label(preview, card))
        row.addLayout(col, 1)

        insert_btn = QPushButton(t("ClipboardHistory", "Đưa vào chat"), card)
        insert_btn.setObjectName("clipboardCurrentInsertButton")
        if paths:
            insert_btn.clicked.connect(functools.partial(self._emit_insert_paths, list(paths)))
        elif png_bytes is not None:
            insert_btn.clicked.connect(functools.partial(self._emit_insert_image, png_bytes))
        else:
            insert_btn.clicked.connect(functools.partial(self._emit_insert_text, text_val))
        row.addWidget(insert_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        return card

    def _emit_insert_paths(self, paths: list[Path]) -> None:
        self.insert_paths_requested.emit(paths)
        self.close()

    def _emit_insert_image(self, data: bytes) -> None:
        self.insert_image_requested.emit(data)
        self.close()

    def _emit_insert_text(self, text: str) -> None:
        self.insert_text_requested.emit(text)
        self.close()

    def _build_card(self, entry: ClipboardHistoryEntry) -> QFrame:
        t = QCoreApplication.translate
        card = QFrame(self.body)
        card.setObjectName("clipboardHistoryItem")
        card.setProperty(theme.SURFACE_PROPERTY, "raised")
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        row = QHBoxLayout(card)
        row.setContentsMargins(theme.SPACING[3], theme.SPACING[2], theme.SPACING[3], theme.SPACING[2])
        row.setSpacing(theme.SPACING[2])

        if entry.kind is ClipKind.PNG and entry.image_png:
            img = QImage.fromData(entry.image_png)
            if not img.isNull():
                pix = QPixmap.fromImage(img).scaled(
                    56,
                    56,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                thumb = QLabel(card)
                thumb.setFixedSize(56, 56)
                thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
                thumb.setPixmap(pix)
                row.addWidget(thumb, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        clock = datetime.datetime.fromtimestamp(entry.created_at).strftime("%H:%M:%S")
        dir_text = (
            texts.fill(t("ClipboardHistory", "Nhận từ {name}"), name=entry.peer_name)
            if entry.direction == "in"
            else texts.fill(t("ClipboardHistory", "Gửi tới {name}"), name=entry.peer_name)
        )
        meta_text = f"{dir_text} · {clock} · {texts.format_size(entry.size)}"
        meta_lbl = _plain_label(meta_text, card, muted=True)
        meta_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, meta_lbl.font()))
        col.addWidget(meta_lbl)

        if entry.kind is ClipKind.TEXT and entry.text is not None:
            preview = entry.text.replace("\r\n", "\n").strip()
            if len(preview) > 220:
                preview = preview[:220] + "…"
            body_lbl = _plain_label(preview, card)
        else:
            dims = (
                f"{entry.image_size[0]}×{entry.image_size[1]} px"
                if entry.image_size is not None
                else t("ClipboardHistory", "Ảnh PNG")
            )
            body_lbl = _plain_label(dims, card)
        col.addWidget(body_lbl)
        row.addLayout(col, 1)

        if self._allow_insert and (
            (entry.kind is ClipKind.TEXT and entry.text) or (entry.kind is ClipKind.PNG and entry.image_png)
        ):
            insert_btn = QPushButton(t("ClipboardHistory", "Đưa vào chat"), card)
            insert_btn.setObjectName("clipboardHistoryInsertButton")
            if entry.kind is ClipKind.TEXT and entry.text is not None:
                insert_btn.clicked.connect(functools.partial(self._emit_insert_text, entry.text))
            elif entry.image_png:
                insert_btn.clicked.connect(functools.partial(self._emit_insert_image, entry.image_png))
            row.addWidget(insert_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        copy_btn = QPushButton(t("ClipboardHistory", "Chép lại"), card)
        copy_btn.setObjectName("clipboardHistoryCopyButton")
        fb = CopiedFeedback(copy_btn)
        fb.active_changed.connect(
            lambda active, btn=copy_btn: btn.setText(
                t("ClipboardHistory", "Đã chép") if active else t("ClipboardHistory", "Chép lại")
            )
        )
        copy_btn.clicked.connect(functools.partial(self._copy_entry, entry, fb))
        row.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        return card

    @staticmethod
    def _copy_entry(entry: ClipboardHistoryEntry, fb: CopiedFeedback) -> None:
        cb = QApplication.clipboard()
        if cb is None:
            return
        if entry.kind is ClipKind.TEXT and entry.text is not None:
            cb.setText(entry.text)
            fb.trigger()
        elif entry.kind is ClipKind.PNG and entry.image_png:
            img = QImage.fromData(entry.image_png)
            if not img.isNull():
                cb.setImage(img)
                fb.trigger()

    def _on_clear(self) -> None:
        self._history.clear()
        self.refresh()
