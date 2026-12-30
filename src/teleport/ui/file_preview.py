"""Biểu tượng loại tệp, trình đọc nhanh tài liệu và hộp thoại danh sách tệp dùng chung cho Desktop.

Dùng chung giữa luồng chat P2P (`ChatView`) và phòng Web khách (`WebGuestPage`) để bảo đảm:
1. Mọi tệp (Word, Excel, PowerPoint, PDF, mã nguồn, văn bản, nén, video, âm thanh, ảnh, thư mục)
   đều có biểu tượng nét đơn dễ nhận diện, không dựa hoàn toàn vào màu sắc.
2. Bấm xem tệp Word (`.docx`), Excel (`.xlsx`/`.csv`), PowerPoint (`.pptx`), văn bản/mã nguồn sẽ
   mở `DocumentPreviewDialog` đọc ngay trong app (giải mã nền qua `QThreadPool`, không chặn UI).
3. Bấm nút `...` trên bong bóng nhiều ảnh/video/file ở cả Peer Chat lẫn Web Guest đều mở cùng một
   hộp thoại `GroupFilesDialog` đồng nhất với bản Web.
"""

from __future__ import annotations

import contextlib
import functools
import html
import weakref
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QObject,
    QPoint,
    QPointF,
    QRectF,
    QRunnable,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.core.doc_preview import (
    MAX_PREVIEW_FILE_BYTES,
    MAX_TEXT_PREVIEW_BYTES,
    DocumentPreview,
    FileKind,
    TableSheet,
    classify_file_kind,
    is_readable_document,
    parse_document_preview,
)
from teleport.ui import icons, motion, shell, texts, theme
from teleport.ui.thumbnails import (
    ThumbnailLoader,
    copy_image_to_clipboard,
    is_thumbnailable,
    is_video_thumbnailable,
    is_visual_media,
    paint_video_play_badge,
)
from teleport.ui.widgets import safe_tooltip

_FILE_BADGE_TAGS: dict[FileKind, str] = {
    "word": "W",
    "excel": "X",
    "ppt": "P",
    "pdf": "PDF",
    "code": "</>",
    "text": "TXT",
}

_FILE_KIND_FALLBACK_ICON: dict[FileKind, str] = {
    "folder": "folder",
    "image": "image",
    "video": "video",
    "audio": "music_note_2",
    "archive": "folder_zip",
    "pdf": "document_pdf",
    "file": "document",
}


def file_type_pixmap(
    name: str,
    *,
    is_dir: bool = False,
    size: int = 24,
    tokens: theme.Tokens | None = None,
    dpr: float = 1.0,
    inverted: bool = False,
    dark: bool = False,
) -> QPixmap:
    """Vẽ biểu tượng nét đơn đúng loại tệp (Word/Excel/PowerPoint/PDF/Code/Text/Media/Folder).

    Giữ nét đơn gọn (`stroke-width` 1.5–1.8), nhận diện bằng hình khối + ký hiệu chữ (`W`, `X`, `P`,
    `PDF`, `</>`) chứ không phụ thuộc riêng màu sắc.
    """
    tok = tokens if tokens is not None else theme.tokens(dark=dark)
    kind = classify_file_kind(name, is_dir=is_dir)
    if kind in _FILE_KIND_FALLBACK_ICON and kind != "pdf":
        fg = tok.surface if inverted else tok.text_muted
        ico_name = _FILE_KIND_FALLBACK_ICON[kind]
        ico_size = 20 if size <= 24 else 24
        resolved_size = ico_size if ico_size in icons.SIZES[ico_name] else 20
        return icons.pixmap(ico_name, resolved_size, fg, dpr=dpr)

    side = max(18, int(size))
    scale = max(1.0, float(dpr))
    pm = QPixmap(max(1, round(side * scale)), max(1, round(side * scale)))
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.GlobalColor.transparent)

    stroke_col = QColor(tok.surface if inverted else tok.text)
    stroke_col.setAlpha(230 if inverted else 210)
    fill_col = QColor(tok.surface if inverted else tok.surface_raised)
    fill_col.setAlpha(36 if inverted else 255)
    tag_text = _FILE_BADGE_TAGS.get(kind, "")

    painter = QPainter(pm)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        pad = max(1.5, side * 0.08)
        w = side - pad * 2.0
        h = side - pad * 2.0
        page_w = w * 0.82
        left = pad + (w - page_w) / 2.0
        top = pad
        right = left + page_w
        bottom = top + h
        fold = max(4.0, page_w * 0.30)
        r = max(2.0, side * 0.10)

        page = QPainterPath()
        page.moveTo(QPointF(left + r, top))
        page.lineTo(QPointF(right - fold, top))
        page.lineTo(QPointF(right, top + fold))
        page.lineTo(QPointF(right, bottom - r))
        page.quadTo(QPointF(right, bottom), QPointF(right - r, bottom))
        page.lineTo(QPointF(left + r, bottom))
        page.quadTo(QPointF(left, bottom), QPointF(left, bottom - r))
        page.lineTo(QPointF(left, top + r))
        page.quadTo(QPointF(left, top), QPointF(left + r, top))
        page.closeSubpath()

        painter.setBrush(fill_col)
        stroke_w = max(1.8, min(2.0, side * 0.075))
        pen = QPen(
            stroke_col,
            stroke_w,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.drawPath(page)

        # Nếp gấp góc phải trên
        fold_path = QPainterPath()
        fold_path.moveTo(QPointF(right - fold, top))
        fold_path.lineTo(QPointF(right - fold, top + fold))
        fold_path.lineTo(QPointF(right, top + fold))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(fold_path)

        # Vẽ ký hiệu chữ bên trong tờ giấy (W / X / P / PDF / </> / TXT)
        if tag_text:
            tag_top = top + fold * 0.72
            tag_rect = QRectF(left + 1.0, tag_top, page_w - 2.0, bottom - tag_top - 1.5)
            font = QFont(QApplication.font())
            font.setBold(True)
            px_size = max(8, round(side * 0.42)) if len(tag_text) == 1 else max(6, round(side * 0.25))
            font.setPixelSize(px_size)
            painter.setFont(font)
            painter.setPen(stroke_col)
            painter.drawText(tag_rect, int(Qt.AlignmentFlag.AlignCenter), tag_text)
    finally:
        painter.end()
    return pm


class _DocLoadBridge(QObject):
    loaded = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.closing = False


class _DocLoadTask(QRunnable):
    def __init__(self, bridge: _DocLoadBridge, path: Path) -> None:
        super().__init__()
        self._bridge_ref = weakref.ref(bridge)
        self._path = path

    def run(self) -> None:
        bridge = self._bridge_ref()
        if bridge is None or not isValid(bridge) or bridge.closing:
            return
        preview: DocumentPreview
        try:
            st = self._path.stat()
            ext = self._path.suffix.lower()
            is_ooxml = ext in (".docx", ".xlsx", ".xlsm", ".pptx")
            limit = MAX_PREVIEW_FILE_BYTES if is_ooxml else MAX_TEXT_PREVIEW_BYTES + 1
            if st.st_size > MAX_PREVIEW_FILE_BYTES and is_ooxml:
                preview = DocumentPreview(
                    "unsupported",
                    self._path.name,
                    classify_file_kind(self._path.name),
                    error="too_large",
                )
            else:
                with self._path.open("rb") as fh:
                    raw = fh.read(limit)
                preview = parse_document_preview(self._path.name, raw)
        except OSError:
            preview = DocumentPreview(
                "unsupported",
                self._path.name,
                classify_file_kind(self._path.name),
                error="read_failed",
            )
        bridge = self._bridge_ref()
        if bridge is None or not isValid(bridge) or bridge.closing:
            return
        with contextlib.suppress(RuntimeError):
            bridge.loaded.emit(preview)


class DocumentPreviewDialog(QDialog):
    """Hộp thoại đọc nhanh tài liệu `.docx`, `.xlsx`/`.csv`, `.pptx` và văn bản ngay trong app."""

    def __init__(
        self,
        path: Path,
        parent: QWidget | None = None,
        *,
        on_open: Callable[[Path], None] | None = None,
        on_reveal: Callable[[Path], None] | None = None,
    ) -> None:
        super().__init__(parent)
        motion.dim_parent_on_show(self)
        self.setObjectName("documentPreviewDialog")
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowFlags(
            (self.windowFlags() & ~Qt.WindowType.WindowMinimizeButtonHint)
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        self.resize(780, 580)
        self.setMinimumSize(460, 340)

        self._path = path
        self._on_open = on_open
        self._on_reveal = on_reveal
        self._copyable_text = ""

        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        self.setWindowTitle(texts.file_label(path.name))

        root = QVBoxLayout(self)
        root.setContentsMargins(theme.SPACING[3], theme.SPACING[2], theme.SPACING[3], theme.SPACING[3])
        root.setSpacing(theme.SPACING[2])

        # ---- Thanh đầu -------------------------------------------------------------------------
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(theme.SPACING[1])

        ico_lbl = QLabel(self)
        ico_lbl.setFixedSize(28, 28)
        ico_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dpr_val = float(self.devicePixelRatioF() or 1.0)
        ico_lbl.setPixmap(file_type_pixmap(path.name, size=26, tokens=tok, dpr=dpr_val))
        head.addWidget(ico_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)
        self.title_label = QLabel(texts.file_label(path.name), self)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        tf = theme.font_for(theme.TextStyle.SECTION, self.title_label.font())
        tf.setWeight(QFont.Weight.DemiBold)
        self.title_label.setFont(tf)
        self.title_label.setToolTip(safe_tooltip(str(path)))
        size_text = ""
        with contextlib.suppress(OSError):
            size_text = texts.format_size(path.stat().st_size)
        self.meta_label = QLabel(size_text, self)
        self.meta_label.setTextFormat(Qt.TextFormat.PlainText)
        self.meta_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.meta_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.meta_label.font()))
        title_col.addWidget(self.title_label)
        title_col.addWidget(self.meta_label)
        head.addLayout(title_col, 1)

        self.copy_button = QPushButton(t("Chat", "Sao chép"), self)
        self.copy_button.setObjectName("docPreviewCopyBtn")
        self.copy_button.setVisible(False)
        self.copy_button.clicked.connect(self._copy_text)
        head.addWidget(self.copy_button)

        self.open_button: QPushButton | None = None
        if on_open is not None and shell.is_safe_to_open(path):
            open_btn = QPushButton(t("Chat", "Mở bằng ứng dụng"), self)
            open_btn.setObjectName("docPreviewOpenBtn")
            open_btn.clicked.connect(lambda: on_open(path))
            head.addWidget(open_btn)
            self.open_button = open_btn

        self.reveal_button: QPushButton | None = None
        if on_reveal is not None:
            reveal_btn = QPushButton(t("Chat", "Hiện trong thư mục"), self)
            reveal_btn.setObjectName("docPreviewRevealBtn")
            reveal_btn.clicked.connect(lambda: on_reveal(path))
            head.addWidget(reveal_btn)
            self.reveal_button = reveal_btn

        close_btn = QPushButton(t("Chat", "Đóng"), self)
        close_btn.setObjectName("docPreviewCloseBtn")
        close_btn.clicked.connect(self.close)
        head.addWidget(close_btn)
        root.addLayout(head)

        # ---- Vùng nội dung ---------------------------------------------------------------------
        self._body_host = QWidget(self)
        self._body_layout = QVBoxLayout(self._body_host)
        self._body_layout.setContentsMargins(0, 0, 0, 0)
        self._body_layout.setSpacing(theme.SPACING[1])

        self._loading_label = QLabel(t("Chat", "Đang đọc nội dung tệp…"), self._body_host)
        self._loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._loading_label.setProperty(theme.TONE_PROPERTY, "muted")
        self._body_layout.addWidget(self._loading_label, 1)
        root.addWidget(self._body_host, 1)

        self._bridge = _DocLoadBridge(self)
        self._bridge.loaded.connect(self._on_loaded)
        bridge_ref = weakref.ref(self._bridge)
        self.destroyed.connect(lambda _obj=None, b=bridge_ref: self._mark_closing(b))
        QThreadPool.globalInstance().start(_DocLoadTask(self._bridge, path))

    @staticmethod
    def _mark_closing(ref: weakref.ref[_DocLoadBridge]) -> None:
        b = ref()
        if b is not None and isValid(b):
            b.closing = True

    def _copy_text(self) -> None:
        if not self._copyable_text:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._copyable_text)
        t = QCoreApplication.translate
        self.copy_button.setText(t("Chat", "Đã chép"))

    def _clear_body(self) -> None:
        while self._body_layout.count():
            item = self._body_layout.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _make_table_widget(self, sheet: TableSheet) -> QTableWidget:
        rows = sheet.rows
        row_cnt = len(rows)
        col_cnt = max((len(r) for r in rows), default=0)
        table = QTableWidget(row_cnt, col_cnt, self._body_host)
        table.setObjectName("docPreviewTable")
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setWordWrap(False)
        for r_idx, row in enumerate(rows):
            for c_idx, val in enumerate(row):
                item = QTableWidgetItem(val)
                if r_idx == 0:
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                table.setItem(r_idx, c_idx, item)
        hdr = table.horizontalHeader()
        if hdr is not None:
            hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            table.resizeColumnsToContents()
            for c_idx in range(col_cnt):
                if table.columnWidth(c_idx) > 260:
                    table.setColumnWidth(c_idx, 260)
        return table

    def _on_loaded(self, preview_obj: object) -> None:
        if not isinstance(preview_obj, DocumentPreview):
            return
        self._clear_body()
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)

        if preview_obj.kind in ("text", "code"):
            editor = QPlainTextEdit(self._body_host)
            editor.setObjectName("docPreviewText")
            editor.setReadOnly(True)
            editor.setPlainText(preview_obj.text)
            if preview_obj.kind == "code":
                f = QFont("Consolas")
                f.setStyleHint(QFont.StyleHint.Monospace)
                f.setPointSizeF(max(9.5, self.font().pointSizeF()))
                editor.setFont(f)
            self._body_layout.addWidget(editor, 1)
            self._copyable_text = preview_obj.text
            self.copy_button.setVisible(bool(preview_obj.text))
        elif preview_obj.kind == "document":
            browser = QTextBrowser(self._body_host)
            browser.setObjectName("docPreviewDocBrowser")
            browser.setOpenExternalLinks(False)
            browser.setOpenLinks(False)
            border_hex = tok.border.name()
            head_bg = tok.selected.name()
            parts: list[str] = [
                f"<style>body{{line-height:1.55;margin:8px;}} h2{{margin:14px 0 6px;font-size:15px;}} "
                f"p{{margin:0 0 8px;}} table{{border-collapse:collapse;width:100%;margin:8px 0;}} "
                f"td,th{{border:1px solid {border_hex};padding:5px 8px;text-align:left;}} "
                f"tr:first-child td{{background:{head_bg};font-weight:600;}}</style>"
            ]
            plain_chunks: list[str] = []
            for blk in preview_obj.blocks:
                if blk.kind == "heading":
                    parts.append(f"<h2>{html.escape(blk.text)}</h2>")
                    plain_chunks.append(blk.text)
                elif blk.kind == "paragraph":
                    parts.append(f"<p>{html.escape(blk.text).replace(chr(10), '<br>')}</p>")
                    plain_chunks.append(blk.text)
                elif blk.kind == "table" and blk.rows:
                    t_rows = []
                    for r in blk.rows:
                        tds = "".join(f"<td>{html.escape(c).replace(chr(10), '<br>')}</td>" for c in r)
                        t_rows.append(f"<tr>{tds}</tr>")
                        plain_chunks.append("\t".join(r))
                    parts.append(f"<table>{''.join(t_rows)}</table>")
            if len(parts) == 1:
                parts.append(f"<p>{html.escape(t('Chat', 'Tài liệu trống.'))}</p>")
            browser.setHtml("".join(parts))
            self._body_layout.addWidget(browser, 1)
            self._copyable_text = "\n\n".join(plain_chunks)
            self.copy_button.setVisible(bool(self._copyable_text))
        elif preview_obj.kind == "table":
            if not preview_obj.sheets:
                empty = QLabel(t("Chat", "Bảng tính trống."), self._body_host)
                empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
                empty.setProperty(theme.TONE_PROPERTY, "muted")
                self._body_layout.addWidget(empty, 1)
            elif len(preview_obj.sheets) == 1:
                self._body_layout.addWidget(self._make_table_widget(preview_obj.sheets[0]), 1)
            else:
                tabs = QTabWidget(self._body_host)
                tabs.setObjectName("docPreviewSheetTabs")
                for sh in preview_obj.sheets:
                    tabs.addTab(self._make_table_widget(sh), texts.file_label(sh.name))
                self._body_layout.addWidget(tabs, 1)
        elif preview_obj.kind == "slides":
            browser = QTextBrowser(self._body_host)
            browser.setObjectName("docPreviewSlidesBrowser")
            browser.setOpenExternalLinks(False)
            browser.setOpenLinks(False)
            border_hex = tok.border.name()
            card_bg = tok.surface_raised.name()
            muted_hex = tok.text_muted.name()
            parts = [
                f"<style>body{{line-height:1.5;margin:6px;}} .slide{{border:1px solid {border_hex};"
                f"background:{card_bg};border-radius:8px;padding:12px 14px;margin-bottom:10px;}} "
                f".snum{{font-size:11px;color:{muted_hex};font-weight:600;margin-bottom:6px;}}</style>"
            ]
            plain_chunks = []
            for sl in preview_obj.slides:
                hdr = texts.fill(t("Chat", "Trang chiếu {index}"), index=str(sl.index))
                body_lines = "".join(f"<p style='margin:3px 0;'>{html.escape(line)}</p>" for line in sl.lines)
                if not body_lines:
                    body_lines = (
                        f"<p style='color:{muted_hex};'>{html.escape(t('Chat', '(Không có chữ)'))}</p>"
                    )
                parts.append(
                    f"<div class='slide'><div class='snum'>{html.escape(hdr)}</div>{body_lines}</div>"
                )
                plain_chunks.append("\n".join([hdr, *sl.lines]))
            browser.setHtml("".join(parts))
            self._body_layout.addWidget(browser, 1)
            self._copyable_text = "\n\n".join(plain_chunks)
            self.copy_button.setVisible(bool(self._copyable_text))
        else:
            msg_box = QVBoxLayout()
            msg_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            msg_box.setSpacing(theme.SPACING[2])
            lbl = QLabel(
                t("Chat", "Không xem trước trực tiếp được định dạng tệp này."),
                self._body_host,
            )
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setProperty(theme.TONE_PROPERTY, "muted")
            msg_box.addWidget(lbl)
            open_cb = self._on_open
            if open_cb is not None and shell.is_safe_to_open(self._path):
                btn = QPushButton(t("Chat", "Mở bằng ứng dụng mặc định"), self._body_host)
                btn.setProperty(theme.PRIMARY_PROPERTY, True)
                btn.clicked.connect(functools.partial(open_cb, self._path))
                msg_box.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)
            wrap = QWidget(self._body_host)
            wrap.setLayout(msg_box)
            self._body_layout.addWidget(wrap, 1)

        if preview_obj.truncated:
            note = QLabel(
                t("Chat", "Chỉ hiển thị phần đầu của tệp lớn. Bấm “Mở bằng ứng dụng” để xem đầy đủ."),
                self._body_host,
            )
            note.setProperty(theme.TONE_PROPERTY, "muted")
            note.setFont(theme.font_for(theme.TextStyle.CAPTION, note.font()))
            self._body_layout.addWidget(note)

        # Widget mới thêm sau khi hộp thoại đã `show()` cần hiện tường minh để không bị ẩn ở nền.
        for i in range(self._body_layout.count()):
            item = self._body_layout.itemAt(i)
            w = item.widget() if item is not None else None
            if w is not None:
                w.show()
        self._body_layout.activate()
        self._body_host.updateGeometry()


# ---- Hộp thoại danh sách tệp thống nhất (dùng chung cho Peer Chat & Web Guest) ----------------


@dataclass(slots=True)
class GroupFileItem:
    """Một dòng tệp trong hộp thoại `GroupFilesDialog`."""

    name: str
    meta: str
    path: Path | None = None
    size_bytes: int = 0
    is_dir: bool = False
    key: str = ""
    can_open: bool = True
    can_reveal: bool = True
    can_delete: bool = False


class _GroupElidedLabel(QLabel):
    def __init__(self, text: str, parent: QWidget | None = None, *, muted: bool = False) -> None:
        super().__init__(parent)
        self._full = text
        self.setTextFormat(Qt.TextFormat.PlainText)
        if muted:
            self.setProperty(theme.TONE_PROPERTY, "muted")
        self.setMinimumWidth(0)
        self._sync()

    def _sync(self) -> None:
        avail = max(40, self.width() if self.width() > 24 else 290)
        fm = QFontMetrics(self.font())
        self.setText(fm.elidedText(self._full, Qt.TextElideMode.ElideMiddle, avail))

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)  # type: ignore[arg-type]
        self._sync()


class _ClickableThumbBox(QLabel):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None, *, is_video: bool = False) -> None:
        super().__init__(parent)
        self.setFixedSize(36, 36)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._is_video = is_video
        self._clickable = False

    def set_clickable(self, enabled: bool) -> None:
        self._clickable = enabled
        self.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event: object) -> None:
        from PySide6.QtGui import QMouseEvent

        if (
            self._clickable
            and isinstance(event, QMouseEvent)
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)  # type: ignore[arg-type]


class _RowCircleButton(QPushButton):
    """Nút tròn 28×28 đồng nhất với nút cạnh bong bóng chat và hộp thoại Web."""

    def __init__(
        self,
        icon_name: str,
        tooltip: str,
        parent: QWidget | None = None,
        *,
        danger: bool = False,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._danger = danger
        self._hovered = False
        self.setAutoDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(28, 28)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName(tooltip)
        self.setToolTip(safe_tooltip(tooltip))

    def event(self, event: object) -> bool:
        from PySide6.QtCore import QEvent

        if isinstance(event, QEvent):
            et = event.type()
            if et == QEvent.Type.HoverEnter:
                self._hovered = True
                self.update()
            elif et == QEvent.Type.HoverLeave:
                self._hovered = False
                self.update()
        return super().event(event)  # type: ignore[arg-type]

    def paintEvent(self, _event: object) -> None:
        tok = theme.tokens_for(self)
        dpr = float(self.devicePixelRatioF() or 1.0)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
            if self._hovered:
                bg = tok.danger_bg if self._danger else tok.selected
                border = tok.danger if self._danger else tok.border_strong
                fg = tok.danger if self._danger else tok.accent_text
            else:
                bg = tok.surface_raised
                border = tok.border
                fg = tok.text_muted
            painter.setBrush(bg)
            painter.setPen(QPen(border, 1.0))
            painter.drawEllipse(rect)
            pix = icons.pixmap(self._icon_name, 20, fg, dpr=dpr)
            ico_sz = 15.0
            x = (self.width() - ico_sz) / 2.0
            y = (self.height() - ico_sz) / 2.0
            painter.drawPixmap(QRectF(x, y, ico_sz, ico_sz), pix, QRectF(pix.rect()))
        finally:
            painter.end()


def _make_round_list_thumb(pix: QPixmap, *, is_video: bool = False, size: int = 36) -> QPixmap:
    dpr = max(1.0, float(pix.devicePixelRatio()))
    side = max(1, round(size * dpr))
    out = QPixmap(side, side)
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(0.0, 0.0, float(size), float(size))
        clip = QPainterPath()
        clip.addRoundedRect(rect, 7.0, 7.0)
        painter.setClipPath(clip)
        pw = float(pix.width()) / dpr
        ph = float(pix.height()) / dpr
        if pw > 0.0 and ph > 0.0:
            sc = max(size / pw, size / ph)
            dw, dh = pw * sc, ph * sc
            dx, dy = (size - dw) / 2.0, (size - dh) / 2.0
            painter.drawPixmap(QRectF(dx, dy, dw, dh), pix, QRectF(pix.rect()))
        if is_video:
            paint_video_play_badge(painter, rect, compact=True)
    finally:
        painter.end()
    return out


class GroupFilesDialog(QDialog):
    """Hộp thoại hiển thị danh sách tệp của một nhóm gửi/nhận, đồng nhất giữa Peer Chat, Web Guest và Web."""

    def __init__(
        self,
        *,
        items: Sequence[GroupFileItem],
        title_builder: Callable[[int], str],
        thumbs: ThumbnailLoader | None = None,
        parent: QWidget | None = None,
        on_preview_media: Callable[[Path, list[Path]], None] | None = None,
        on_preview_doc: Callable[[Path], None] | None = None,
        on_open_file: Callable[[Path], None] | None = None,
        on_reveal_file: Callable[[Path], None] | None = None,
        on_delete_item: Callable[[GroupFileItem], bool] | None = None,
        footer_action_label: str = "",
        footer_action_danger: bool = False,
        on_footer_action: Callable[[list[GroupFileItem]], None] | None = None,
        object_name: str = "groupFilesDialog",
    ) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        init_h = 250 if len(items) <= 1 else (330 if len(items) == 2 else 480)
        self.resize(520, init_h)
        self.setMinimumSize(380, 220)
        motion.dim_parent_on_show(self)

        self._items: list[GroupFileItem] = list(items)
        self._title_builder = title_builder
        self._thumbs = thumbs

        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        dpr = float(self.devicePixelRatioF() or 1.0)

        root = QVBoxLayout(self)
        root.setContentsMargins(theme.SPACING[3], theme.SPACING[3], theme.SPACING[3], theme.SPACING[3])
        root.setSpacing(theme.SPACING[2])

        self.title_label = QLabel("", self)
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        tf = theme.font_for(theme.TextStyle.SECTION, self.title_label.font())
        tf.setWeight(QFont.Weight.DemiBold)
        self.title_label.setFont(tf)

        self.sub_label = QLabel("", self)
        self.sub_label.setTextFormat(Qt.TextFormat.PlainText)
        self.sub_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.sub_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.sub_label.font()))

        head_col = QVBoxLayout()
        head_col.setContentsMargins(0, 0, 0, 0)
        head_col.setSpacing(2)
        head_col.addWidget(self.title_label)
        head_col.addWidget(self.sub_label)
        root.addLayout(head_col)

        scroll = QScrollArea(self)
        scroll.setObjectName("groupFilesScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        list_host = QWidget(scroll)
        list_host.setObjectName("groupFilesList")
        list_host.setAutoFillBackground(False)
        list_lay = QVBoxLayout(list_host)
        list_lay.setContentsMargins(0, 2, 6, 2)
        list_lay.setSpacing(6)

        def _current_media_batch() -> list[Path]:
            return [
                it.path
                for it in self._items
                if it.path is not None and not it.is_dir and is_visual_media(it.path) and it.path.is_file()
            ]

        for item in self._items:
            card = QFrame(list_host)
            card.setObjectName("groupFileRow")
            card.setProperty(theme.SURFACE_PROPERTY, "raised")
            card_lay = QHBoxLayout(card)
            card_lay.setContentsMargins(10, 8, 10, 8)
            card_lay.setSpacing(10)

            p = item.path
            exists_file = p is not None and not item.is_dir and p.is_file()
            is_vid = exists_file and is_video_thumbnailable(p)
            is_img = exists_file and is_thumbnailable(p)
            is_doc = exists_file and is_readable_document(item.name)

            thumb_lbl = _ClickableThumbBox(card, is_video=is_vid)
            thumb_lbl.setPixmap(file_type_pixmap(item.name, is_dir=item.is_dir, size=28, tokens=tok, dpr=dpr))
            if (is_img or is_vid) and p is not None and self._thumbs is not None:
                req = p if p.is_absolute() else p.resolve()

                def _apply(
                    pix: QPixmap | None, lbl: _ClickableThumbBox = thumb_lbl, vid: bool = is_vid
                ) -> None:
                    if pix is not None and not pix.isNull() and isValid(lbl):
                        lbl.setPixmap(_make_round_list_thumb(pix, is_video=vid, size=36))

                self._thumbs.request(req, _apply, size=72, dpr=dpr)

            def _make_btn(
                ico_name: str,
                tip: str,
                *,
                danger: bool = False,
                parent_w: QWidget = card,
            ) -> _RowCircleButton:
                return _RowCircleButton(ico_name, tip, parent_w, danger=danger)

            def _open_media_item(path: Path) -> None:
                if on_preview_media is not None:
                    on_preview_media(path, _current_media_batch())

            primary_action: Callable[[], None] | None = None
            if is_img and p is not None and on_preview_media is not None:
                primary_action = functools.partial(_open_media_item, p)
            elif is_vid and p is not None:
                if on_open_file is not None and item.can_open and shell.is_safe_to_open(p):
                    primary_action = functools.partial(on_open_file, p)
                elif on_preview_media is not None:
                    primary_action = functools.partial(_open_media_item, p)
            elif is_doc and p is not None and on_preview_doc is not None:
                primary_action = functools.partial(on_preview_doc, p)
            elif (
                exists_file
                and p is not None
                and item.can_open
                and on_open_file is not None
                and shell.is_safe_to_open(p)
            ):
                primary_action = functools.partial(on_open_file, p)

            if primary_action is not None:
                thumb_lbl.set_clickable(True)
                thumb_lbl.clicked.connect(primary_action)
            card_lay.addWidget(thumb_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

            info_col = QVBoxLayout()
            info_col.setContentsMargins(0, 0, 0, 0)
            info_col.setSpacing(1)
            name_lbl = _GroupElidedLabel(item.name, card)
            nf = theme.font_for(theme.TextStyle.BODY, name_lbl.font())
            nf.setWeight(QFont.Weight.DemiBold)
            name_lbl.setFont(nf)
            name_lbl.setToolTip(safe_tooltip(str(p) if p is not None else item.name))
            meta_lbl = _GroupElidedLabel(item.meta, card, muted=True)
            meta_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, meta_lbl.font()))
            info_col.addWidget(name_lbl)
            info_col.addWidget(meta_lbl)
            card_lay.addLayout(info_col, 1)

            if is_img and p is not None and on_preview_media is not None:
                btn = _make_btn("image", t("Chat", "Xem ảnh"))
                btn.clicked.connect(lambda _c=False, path=p: on_preview_media(path, _current_media_batch()))
                card_lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
            if is_img and p is not None:
                copy_btn = _make_btn("copy", t("Chat", "Sao chép ảnh"))
                copy_btn.setObjectName("groupFileCopyImageBtn")
                copy_btn.clicked.connect(functools.partial(copy_image_to_clipboard, p))
                card_lay.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignVCenter)
            elif is_vid and p is not None and primary_action is not None:
                btn = _make_btn("play", t("Chat", "Phát video"))
                btn.clicked.connect(primary_action)
                card_lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
            elif is_doc and p is not None and on_preview_doc is not None:
                btn = _make_btn("document", t("Chat", "Đọc tệp"))
                btn.clicked.connect(functools.partial(on_preview_doc, p))
                card_lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
            elif (
                exists_file
                and p is not None
                and item.can_open
                and on_open_file is not None
                and shell.is_safe_to_open(p)
            ):
                btn = _make_btn("document", t("Chat", "Mở file"))
                btn.clicked.connect(functools.partial(on_open_file, p))
                card_lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)

            if item.can_reveal and p is not None and on_reveal_file is not None and p.exists():
                rev = _make_btn("folder_open", t("Chat", "Hiện trong thư mục"))
                rev.clicked.connect(functools.partial(on_reveal_file, p))
                card_lay.addWidget(rev, 0, Qt.AlignmentFlag.AlignVCenter)

            if item.can_delete and on_delete_item is not None:
                rm = _make_btn("dismiss", t("Chat", "Bỏ"), danger=True)

                def _remove_one(
                    _checked: bool = False,
                    row_w: QFrame = card,
                    target: GroupFileItem = item,
                ) -> None:
                    if not on_delete_item(target):
                        return
                    with contextlib.suppress(ValueError):
                        self._items.remove(target)
                    row_w.hide()
                    row_w.deleteLater()
                    if not self._items:
                        self.close()
                    else:
                        self._sync_header()

                rm.clicked.connect(_remove_one)
                card_lay.addWidget(rm, 0, Qt.AlignmentFlag.AlignVCenter)

            if is_img and p is not None:
                card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

                def _show_row_menu(
                    pos: QPoint,
                    row_w: QFrame = card,
                    target: GroupFileItem = item,
                    path: Path = p,
                ) -> None:
                    menu = QMenu(row_w)
                    menu.setObjectName("groupFileRowContextMenu")
                    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
                    theme.style_menu(menu)
                    cur_tok = theme.tokens_for(row_w)
                    if on_preview_media is not None:
                        view_act = QAction(
                            icons.icon("image", 20, cur_tok.text, cur_tok.text_muted),
                            t("Chat", "Xem ảnh"),
                            menu,
                        )
                        view_act.triggered.connect(
                            lambda _c=False, img_p=path: on_preview_media(img_p, _current_media_batch())
                        )
                        menu.addAction(view_act)
                    copy_act = QAction(
                        icons.icon("copy", 20, cur_tok.text, cur_tok.text_muted),
                        t("Chat", "Sao chép ảnh"),
                        menu,
                    )
                    copy_act.triggered.connect(functools.partial(copy_image_to_clipboard, path))
                    menu.addAction(copy_act)
                    if target.can_reveal and on_reveal_file is not None and path.exists():
                        rev_act = QAction(
                            icons.icon("folder_open", 20, cur_tok.text, cur_tok.text_muted),
                            t("Chat", "Hiện trong thư mục"),
                            menu,
                        )
                        rev_act.triggered.connect(functools.partial(on_reveal_file, path))
                        menu.addAction(rev_act)
                    if target.can_delete and on_delete_item is not None:
                        menu.addSeparator()
                        del_act = QAction(
                            icons.icon("delete", 20, cur_tok.danger, cur_tok.text_muted),
                            t("Chat", "Bỏ"),
                            menu,
                        )

                        def _del_from_menu(
                            _c: bool = False,
                            w: QFrame = row_w,
                            it: GroupFileItem = target,
                        ) -> None:
                            if not on_delete_item(it):
                                return
                            with contextlib.suppress(ValueError):
                                self._items.remove(it)
                            w.hide()
                            w.deleteLater()
                            if not self._items:
                                self.close()
                            else:
                                self._sync_header()

                        del_act.triggered.connect(_del_from_menu)
                        menu.addAction(del_act)
                    menu.popup(row_w.mapToGlobal(pos))

                card.customContextMenuRequested.connect(_show_row_menu)

            list_lay.addWidget(card)

        list_lay.addStretch(1)
        scroll.setWidget(list_host)
        root.addWidget(scroll, 1)

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(theme.SPACING[1])
        if footer_action_label and on_footer_action is not None:
            act_btn = QPushButton(footer_action_label, self)
            if footer_action_danger:
                act_btn.setProperty(theme.DANGER_PROPERTY, True)
            act_btn.clicked.connect(lambda: on_footer_action(list(self._items)))
            foot.addWidget(act_btn)
        foot.addStretch(1)
        close_btn = QPushButton(t("Chat", "Đóng"), self)
        close_btn.clicked.connect(self.close)
        foot.addWidget(close_btn)
        root.addLayout(foot)

        self._sync_header()

    def _sync_header(self) -> None:
        t = QCoreApplication.translate
        n = len(self._items)
        heading = self._title_builder(n)
        self.setWindowTitle(heading)
        self.title_label.setText(heading)
        tot = sum(max(0, it.size_bytes) for it in self._items)
        self.sub_label.setText(texts.format_size(tot) if tot > 0 else t("Chat", "%n mục", None, n))
