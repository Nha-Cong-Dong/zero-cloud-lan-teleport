"""Hộp thoại duyệt toàn bộ ảnh, file và liên kết đã chia sẻ dùng danh sách ảo hóa (`QListView`).

Thiết kế cho hàng nghìn mục (ảnh, video, file, liên kết): không tạo QWidget con cho từng mục,
chỉ vẽ các ô nằm trong vùng nhìn thấy và nạp ảnh thu nhỏ nền theo yêu cầu qua `ThumbnailLoader`.
"""

from __future__ import annotations

import datetime
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QAbstractListModel,
    QCoreApplication,
    QEvent,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QGuiApplication,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMenu,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.ui import icons, texts, theme
from teleport.ui.chat_bubbles_base import paint_cover_thumb
from teleport.ui.file_preview import file_type_pixmap
from teleport.ui.thumbnails import (
    ThumbnailLoader,
    copy_image_to_clipboard,
    is_thumbnailable,
    is_video_thumbnailable,
)

_Index = QModelIndex | QPersistentModelIndex
_PHOTO_TILE_PX = 96
_PHOTO_GRID_PX = 104
_ROW_HEIGHT_PX = 42
_MIN_VALID_TS = 31_536_000.0  # 1971-01-01 UTC

_ROLE_PATH = int(Qt.ItemDataRole.UserRole) + 1
_ROLE_NAME = int(Qt.ItemDataRole.UserRole) + 2
_ROLE_URL = int(Qt.ItemDataRole.UserRole) + 3


def photo_month_key(shared_at: float) -> tuple[int, int] | None:
    """Trả về `(year, month)` hợp lệ từ mốc `shared_at` (không gọi `os.stat`)."""
    if shared_at >= _MIN_VALID_TS:
        try:
            dt = datetime.datetime.fromtimestamp(shared_at)
            return (dt.year, dt.month)
        except (OSError, OverflowError, ValueError):
            pass
    return None


def collect_month_counts(photos: Sequence[tuple[Path, float]]) -> list[tuple[tuple[int, int], int]]:
    """Thống kê số lượng ảnh theo từng tháng, giữ thứ tự xuất hiện (mới nhất trước)."""
    counts: dict[tuple[int, int], int] = {}
    for _p, ts in photos:
        ym = photo_month_key(ts)
        if ym is not None:
            counts[ym] = counts.get(ym, 0) + 1
    return list(counts.items())


def format_count(n: int) -> str:
    """Định dạng số nguyên có dấu ngăn cách hàng nghìn dễ đọc."""
    return f"{max(0, int(n)):,}".replace(",", ".")


class _SharedPhotoModel(QAbstractListModel):
    """Mô hình ảo hóa cho hàng nghìn ảnh/video (0 widget con)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[tuple[Path, float]] = []

    def set_items(self, items: Sequence[tuple[Path, float]]) -> None:
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()

    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008 - chữ ký Qt
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        path, _ts = self._items[index.row()]
        if role == _ROLE_PATH:
            return path
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return texts.file_label(path.name)
        return None


class _SharedPhotoDelegate(QStyledItemDelegate):
    """Vẽ ô ảnh thu nhỏ chỉ khi nằm trong viewport và nạp nền qua `ThumbnailLoader`."""

    def __init__(
        self,
        view: QListView,
        thumbs: ThumbnailLoader | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._view = view
        self._thumbs = thumbs
        self._requested: set[str] = set()
        self._generation = 0

    def set_thumbnail_loader(self, thumbs: ThumbnailLoader | None) -> None:
        self._thumbs = thumbs
        self.reset_requests()

    def reset_requests(self) -> None:
        self._generation += 1
        self._requested.clear()

    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        del option, index
        return QSize(_PHOTO_TILE_PX, _PHOTO_TILE_PX)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        path = index.data(_ROLE_PATH)
        if not isinstance(path, Path):
            return
        t = theme.tokens_for(self._view)
        dpr = float(self._view.devicePixelRatioF() or 1.0)
        pix: QPixmap | None = None
        if self._thumbs is not None:
            pix = self._thumbs.cached(path, size=_PHOTO_TILE_PX, dpr=dpr)
            if pix is None:
                key = str(path).casefold()
                if key not in self._requested:
                    self._requested.add(key)
                    gen = self._generation
                    row = index.row()

                    def _on_ready(
                        _pix: QPixmap | None,
                        g: int = gen,
                        r: int = row,
                    ) -> None:
                        if g != self._generation or not isValid(self._view):
                            return
                        model = self._view.model()
                        if model is not None and 0 <= r < model.rowCount():
                            idx = model.index(r, 0)
                            model.dataChanged.emit(idx, idx)

                    self._thumbs.request(path, _on_ready, size=_PHOTO_TILE_PX, dpr=dpr)

        rect = QRectF(option.rect).adjusted(2.0, 2.0, -2.0, -2.0)
        painter.save()
        try:
            paint_cover_thumb(
                painter,
                rect,
                pix,
                t,
                radius=10.0,
                fallback_icon="image",
                is_video=is_video_thumbnailable(path),
            )
            hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
            selected = bool(option.state & QStyle.StateFlag.State_Selected)
            focused = bool(option.state & QStyle.StateFlag.State_HasFocus)
            if hovered or selected or focused:
                dark = theme.is_dark_palette(QApplication.palette())
                pen_col = theme.focus_ring_color(dark) if (focused or selected) else t.accent_strong
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(pen_col, 1.8))
                painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 10.0, 10.0)
        finally:
            painter.restore()


class _SharedRowModel(QAbstractListModel):
    """Mô hình ảo hóa cho danh sách file hoặc liên kết."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._mode = "files"
        self._files: list[tuple[str, Path | None]] = []
        self._links: list[str] = []

    def set_files(self, files: Sequence[tuple[str, Path | None]]) -> None:
        self.beginResetModel()
        self._mode = "files"
        self._files = list(files)
        self._links = []
        self.endResetModel()

    def set_links(self, links: Sequence[str]) -> None:
        self.beginResetModel()
        self._mode = "links"
        self._files = []
        self._links = list(links)
        self.endResetModel()

    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008 - chữ ký Qt
        if parent.isValid():
            return 0
        return len(self._files) if self._mode == "files" else len(self._links)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if self._mode == "files":
            if not 0 <= row < len(self._files):
                return None
            name, path = self._files[row]
            if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
                return texts.file_label(name)
            if role == _ROLE_NAME:
                return name
            if role == _ROLE_PATH:
                return path
            return None
        if not 0 <= row < len(self._links):
            return None
        url = self._links[row]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole, _ROLE_URL):
            return url
        return None


class _SharedRowDelegate(QStyledItemDelegate):
    """Vẽ dòng file/liên kết gọn không tạo widget con, hỗ trợ hàng nghìn dòng mượt 60fps."""

    def __init__(self, view: QListView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._view = view

    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        del option, index
        return QSize(0, _ROW_HEIGHT_PX)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        t = theme.tokens_for(self._view)
        rect = option.rect.adjusted(2, 2, -2, -2)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            if selected or hovered:
                painter.setPen(Qt.PenStyle.NoPen)
                bg = t.selected if selected else theme.blend(t.surface_raised, t.selected, 0.5)
                painter.setBrush(bg)
                painter.drawRoundedRect(QRectF(rect), 8.0, 8.0)

            url = index.data(_ROLE_URL)
            icon_rect = QRect(rect.left() + 10, rect.top() + (rect.height() - 20) // 2, 20, 20)
            if isinstance(url, str):
                icons.icon("globe", 20, t.text_muted).paint(painter, icon_rect)
                label = url
            else:
                raw_name = index.data(_ROLE_NAME)
                name_str = raw_name if isinstance(raw_name, str) else ""
                pm = file_type_pixmap(
                    name_str,
                    size=20,
                    tokens=t,
                    dpr=float(self._view.devicePixelRatioF() or 1.0),
                )
                if not pm.isNull():
                    painter.drawPixmap(icon_rect, pm)
                else:
                    icons.icon("document", 20, t.text_muted).paint(painter, icon_rect)
                label = str(index.data(Qt.ItemDataRole.DisplayRole) or "")

            text_rect = QRect(
                icon_rect.right() + 10,
                rect.top(),
                max(20, rect.right() - icon_rect.right() - 18),
                rect.height(),
            )
            elided = option.fontMetrics.elidedText(label, Qt.TextElideMode.ElideMiddle, text_rect.width())
            painter.setPen(t.text)
            painter.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                elided,
            )
        finally:
            painter.restore()


class SharedMediaDialog(QDialog):
    """Hộp thoại ảo hóa duyệt hàng nghìn ảnh, file và liên kết đã chia sẻ."""

    photo_clicked = Signal(Path)
    file_clicked = Signal(Path)
    link_clicked = Signal(str)
    delete_photo_requested = Signal(Path)
    delete_file_requested = Signal(str, object)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        thumbs: ThumbnailLoader | None = None,
        initial_tab: str = "photos",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("sharedMediaDialog")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(620, 560)
        self.setMinimumSize(460, 400)

        self._photos: list[tuple[Path, float]] = []
        self._files: list[tuple[str, Path | None]] = []
        self._links: list[str] = []
        self._tab = initial_tab if initial_tab in ("photos", "files", "links") else "photos"
        self._selected_month: tuple[int, int] | None = None
        self._thumbs = thumbs

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Hàng tab
        tabs_row = QHBoxLayout()
        tabs_row.setSpacing(6)
        self.photos_tab_btn = QPushButton("", self)
        self.files_tab_btn = QPushButton("", self)
        self.links_tab_btn = QPushButton("", self)
        for btn, key in (
            (self.photos_tab_btn, "photos"),
            (self.files_tab_btn, "files"),
            (self.links_tab_btn, "links"),
        ):
            btn.setCheckable(True)
            btn.setProperty("bubbleAction", "true")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=key: self.select_tab(k))
            tabs_row.addWidget(btn)
        tabs_row.addStretch(1)
        self.count_label = QLabel("", self)
        self.count_label.setTextFormat(Qt.TextFormat.PlainText)
        self.count_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.count_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.count_label.font()))
        tabs_row.addWidget(self.count_label)
        root.addLayout(tabs_row)

        # Hàng lọc (tháng cho Ảnh, ô tìm kiếm cho File / Liên kết)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.month_combo = QComboBox(self)
        self.month_combo.setObjectName("sharedMediaMonthCombo")
        self.month_combo.currentIndexChanged.connect(self._on_month_changed)
        filter_row.addWidget(self.month_combo)

        self.filter_edit = QLineEdit(self)
        self.filter_edit.setObjectName("sharedMediaFilterEdit")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._apply_filter)
        filter_row.addWidget(self.filter_edit, 1)
        root.addLayout(filter_row)

        # Danh sách ảnh ảo hóa
        self.photo_model = _SharedPhotoModel(self)
        self.photo_view = QListView(self)
        self.photo_view.setObjectName("sharedMediaPhotoList")
        self.photo_view.setModel(self.photo_model)
        self.photo_delegate = _SharedPhotoDelegate(self.photo_view, thumbs, self.photo_view)
        self.photo_view.setItemDelegate(self.photo_delegate)
        self.photo_view.setViewMode(QListView.ViewMode.IconMode)
        self.photo_view.setResizeMode(QListView.ResizeMode.Adjust)
        self.photo_view.setMovement(QListView.Movement.Static)
        self.photo_view.setUniformItemSizes(True)
        self.photo_view.setGridSize(QSize(_PHOTO_GRID_PX, _PHOTO_GRID_PX))
        self.photo_view.setSpacing(4)
        self.photo_view.setMouseTracking(True)
        self.photo_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.photo_view.clicked.connect(self._on_photo_activated)
        self.photo_view.activated.connect(self._on_photo_activated)
        self.photo_view.customContextMenuRequested.connect(self._on_photo_context_menu)
        root.addWidget(self.photo_view, 1)

        # Danh sách file / liên kết ảo hóa
        self.row_model = _SharedRowModel(self)
        self.row_view = QListView(self)
        self.row_view.setObjectName("sharedMediaRowList")
        self.row_view.setModel(self.row_model)
        self.row_delegate = _SharedRowDelegate(self.row_view, self.row_view)
        self.row_view.setItemDelegate(self.row_delegate)
        self.row_view.setUniformItemSizes(True)
        self.row_view.setMouseTracking(True)
        self.row_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.row_view.clicked.connect(self._on_row_activated)
        self.row_view.activated.connect(self._on_row_activated)
        self.row_view.customContextMenuRequested.connect(self._on_row_context_menu)
        root.addWidget(self.row_view, 1)

        # Nhãn rỗng
        self.empty_label = QLabel("", self)
        self.empty_label.setTextFormat(Qt.TextFormat.PlainText)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setProperty(theme.TONE_PROPERTY, "muted")
        self.empty_label.setVisible(False)
        root.addWidget(self.empty_label, 1)

        self.retranslate()
        self.select_tab(self._tab)

    def set_thumbnail_loader(self, thumbs: ThumbnailLoader | None) -> None:
        self._thumbs = thumbs
        self.photo_delegate.set_thumbnail_loader(thumbs)

    def set_items(
        self,
        *,
        photos: Sequence[tuple[Path, float]],
        files: Sequence[tuple[str, Path | None]],
        links: Sequence[str],
    ) -> None:
        self._photos = list(photos)
        self._files = list(files)
        self._links = list(links)
        self._rebuild_month_combo()
        self._update_tab_labels()
        self._apply_filter()

    def select_tab(self, tab_key: str) -> None:
        if tab_key not in ("photos", "files", "links"):
            return
        self._tab = tab_key
        for btn, key in (
            (self.photos_tab_btn, "photos"),
            (self.files_tab_btn, "files"),
            (self.links_tab_btn, "links"),
        ):
            btn.blockSignals(True)
            btn.setChecked(key == tab_key)
            btn.blockSignals(False)
        self._sync_filter_visibility()
        self._apply_filter()

    def _sync_filter_visibility(self) -> None:
        is_photos = self._tab == "photos"
        self.month_combo.setVisible(is_photos and self.month_combo.count() > 1)
        self.filter_edit.setVisible(not is_photos)
        t = QCoreApplication.translate
        if self._tab == "files":
            self.filter_edit.setPlaceholderText(t("DevicePanel", "Tìm theo tên file…"))
        elif self._tab == "links":
            self.filter_edit.setPlaceholderText(t("DevicePanel", "Tìm liên kết…"))

    def _rebuild_month_combo(self) -> None:
        t = QCoreApplication.translate
        months = collect_month_counts(self._photos)
        prev = self._selected_month
        self.month_combo.blockSignals(True)
        self.month_combo.clear()
        self.month_combo.addItem(
            texts.fill(
                t("DevicePanel", "Tất cả tháng ({count})"),
                count=format_count(len(self._photos)),
            ),
            None,
        )
        restored_idx = 0
        for idx, ((yr, mo), cnt) in enumerate(months, start=1):
            label = texts.fill(
                t("DevicePanel", "Tháng {month}/{year} ({count})"),
                month=str(mo),
                year=str(yr),
                count=format_count(cnt),
            )
            self.month_combo.addItem(label, (yr, mo))
            if prev == (yr, mo):
                restored_idx = idx
        self.month_combo.setCurrentIndex(restored_idx)
        self._selected_month = self.month_combo.currentData()
        self.month_combo.blockSignals(False)
        self._sync_filter_visibility()

    def _on_month_changed(self, _index: int) -> None:
        data = self.month_combo.currentData()
        self._selected_month = data if isinstance(data, tuple) else None
        if self._tab == "photos":
            self._apply_filter()

    def _apply_filter(self) -> None:
        t = QCoreApplication.translate
        if self._tab == "photos":
            if self._selected_month is None:
                shown = self._photos
            else:
                target = self._selected_month
                shown = [(p, ts) for p, ts in self._photos if photo_month_key(ts) == target]
            self.photo_delegate.reset_requests()
            self.photo_model.set_items(shown)
            empty = not shown
            self.photo_view.setVisible(not empty)
            self.row_view.setVisible(False)
            self.empty_label.setVisible(empty)
            self.empty_label.setText(t("DevicePanel", "Chưa có ảnh nào."))
            self.count_label.setText(
                texts.fill(t("DevicePanel", "{count} ảnh"), count=format_count(len(shown)))
            )
        elif self._tab == "files":
            needle = self.filter_edit.text().strip().casefold()
            shown_files = [it for it in self._files if needle in it[0].casefold()] if needle else self._files
            self.row_model.set_files(shown_files)
            empty = not shown_files
            self.photo_view.setVisible(False)
            self.row_view.setVisible(not empty)
            self.empty_label.setVisible(empty)
            self.empty_label.setText(
                t("DevicePanel", "Không tìm thấy file phù hợp.")
                if needle
                else t("DevicePanel", "Chưa có file nào.")
            )
            self.count_label.setText(
                texts.fill(t("DevicePanel", "{count} file"), count=format_count(len(shown_files)))
            )
        else:
            needle = self.filter_edit.text().strip().casefold()
            shown_links = [u for u in self._links if needle in u.casefold()] if needle else self._links
            self.row_model.set_links(shown_links)
            empty = not shown_links
            self.photo_view.setVisible(False)
            self.row_view.setVisible(not empty)
            self.empty_label.setVisible(empty)
            self.empty_label.setText(
                t("DevicePanel", "Không tìm thấy liên kết phù hợp.")
                if needle
                else t("DevicePanel", "Chưa có liên kết nào.")
            )
            self.count_label.setText(
                texts.fill(t("DevicePanel", "{count} liên kết"), count=format_count(len(shown_links)))
            )

    def _on_photo_activated(self, index: QModelIndex) -> None:
        path = index.data(_ROLE_PATH)
        if isinstance(path, Path):
            self.photo_clicked.emit(path)

    def _on_row_activated(self, index: QModelIndex) -> None:
        if self._tab == "files":
            path = index.data(_ROLE_PATH)
            if isinstance(path, Path):
                self.file_clicked.emit(path)
        else:
            url = index.data(_ROLE_URL)
            if isinstance(url, str):
                self.link_clicked.emit(url)

    def _on_photo_context_menu(self, pos: QPoint) -> None:
        index = self.photo_view.indexAt(pos)
        if not index.isValid():
            return
        path = index.data(_ROLE_PATH)
        if not isinstance(path, Path):
            return
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        menu = QMenu(self)
        menu.setObjectName("sharedMediaPhotoContextMenu")
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        theme.style_menu(menu)

        def _open_photo(_c: bool = False, p: Path = path) -> None:
            self.photo_clicked.emit(p)

        menu.addAction(t("Chat", "Xem ảnh"), _open_photo)
        if is_thumbnailable(path):

            def _copy_photo(_c: bool = False, p: Path = path) -> None:
                copy_image_to_clipboard(p)

            menu.addAction(
                icons.icon("copy", 18, tok.text, tok.text_muted),
                t("Chat", "Sao chép ảnh"),
                _copy_photo,
            )
        menu.addSeparator()
        del_act = QAction(
            icons.icon("delete", 20, tok.danger, tok.text_muted),
            t("Chat", "Xóa ảnh"),
            menu,
        )

        def _del_photo(_c: bool = False, p: Path = path) -> None:
            self.delete_photo_requested.emit(p)

        del_act.triggered.connect(_del_photo)
        menu.addAction(del_act)
        menu.popup(self.photo_view.viewport().mapToGlobal(pos))

    def _on_row_context_menu(self, pos: QPoint) -> None:
        index = self.row_view.indexAt(pos)
        if not index.isValid():
            return
        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        menu = QMenu(self)
        menu.setObjectName("sharedMediaRowContextMenu")
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        theme.style_menu(menu)
        if self._tab == "files":
            raw_name = index.data(_ROLE_NAME)
            name = raw_name if isinstance(raw_name, str) else ""
            path = index.data(_ROLE_PATH)
            fpath = path if isinstance(path, Path) else None
            if fpath is not None:

                def _open_file(_c: bool = False, p: Path = fpath) -> None:
                    self.file_clicked.emit(p)

                menu.addAction(t("Chat", "Hiện trong thư mục"), _open_file)
                menu.addSeparator()
            del_act = QAction(
                icons.icon("delete", 20, tok.danger, tok.text_muted),
                t("Chat", "Xóa file"),
                menu,
            )

            def _del_file(_c: bool = False, n: str = name, p: Path | None = fpath) -> None:
                self.delete_file_requested.emit(n, p)

            del_act.triggered.connect(_del_file)
            menu.addAction(del_act)
        else:
            url = index.data(_ROLE_URL)
            if not isinstance(url, str):
                return

            def _open_link(_c: bool = False, u: str = url) -> None:
                self.link_clicked.emit(u)

            def _copy_link(_c: bool = False, u: str = url) -> None:
                QGuiApplication.clipboard().setText(u)

            menu.addAction(t("DevicePanel", "Mở liên kết"), _open_link)
            menu.addAction(
                icons.icon("copy", 18, tok.text, tok.text_muted),
                t("Chat", "Sao chép"),
                _copy_link,
            )
        menu.popup(self.row_view.viewport().mapToGlobal(pos))

    def _update_tab_labels(self) -> None:
        t = QCoreApplication.translate
        self.photos_tab_btn.setText(
            f"{t('DevicePanel', 'Ảnh')} ({format_count(len(self._photos))})"
            if self._photos
            else t("DevicePanel", "Ảnh")
        )
        self.files_tab_btn.setText(
            f"{t('DevicePanel', 'File')} ({format_count(len(self._files))})"
            if self._files
            else t("DevicePanel", "File")
        )
        self.links_tab_btn.setText(
            f"{t('DevicePanel', 'Liên kết')} ({format_count(len(self._links))})"
            if self._links
            else t("DevicePanel", "Liên kết")
        )

    def retranslate(self) -> None:
        t = QCoreApplication.translate
        self.setWindowTitle(t("DevicePanel", "Ảnh & file đã chia sẻ"))
        self._update_tab_labels()
        self._rebuild_month_combo()
        self._apply_filter()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()
