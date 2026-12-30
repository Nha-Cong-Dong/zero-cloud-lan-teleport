"""Mixin dựng luồng tin nhắn, nhóm media/tệp và xem trước cho `WebGuestPage`."""

from __future__ import annotations

import functools
import os
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from PySide6.QtCore import QCoreApplication, QEvent, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QDesktopServices, QFont, QGuiApplication, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.core.display import format_size
from teleport.core.doc_preview import is_readable_document
from teleport.ui import icons, shell, theme
from teleport.ui.buttons import AnimatedButton, CopiedFeedback
from teleport.ui.chat_bubbles_base import (
    THUMB_FILE_CARD_HEIGHT,
    THUMB_FILE_CARD_WIDTH,
    THUMB_GRID_MAX_TILES,
    THUMB_SINGLE_WIDTH,
    TimeSeparator,
    WrapAnywhereLabel,
    _BubbleIconAction,
    _ThumbGrid,
    _ThumbLabel,
    _ThumbTile,
    full_timestamp_text,
    message_gap,
    needs_separator,
    separator_text,
)
from teleport.ui.chat_bubbles_items import _linkify_text
from teleport.ui.file_preview import (
    DocumentPreviewDialog,
    GroupFileItem,
    GroupFilesDialog,
    file_type_pixmap,
)
from teleport.ui.thumbnails import (
    QuickPreviewDialog,
    copy_image_to_clipboard,
    is_thumbnailable,
    is_video_thumbnailable,
    is_visual_media,
)
from teleport.ui.web_guest_widgets import (
    _GROUP_MIN_ITEMS,
    _RECEIVED_GROUP_WINDOW,
    _SHARED_GROUP_WINDOW,
    _ElidedLabel,
    _HoverActionRow,
    _PeerItemButton,
    _plain_label,
    _safe_path_size,
    _WebGuestCardBubble,
)
from teleport.ui.widgets import (
    BubbleEmphasis,
    BubbleRow,
    Direction,
    IconButton,
    Presence,
    safe_tooltip,
)

if TYPE_CHECKING:
    from teleport.app.node import Node


class _WebGuestTimelineMixin:
    """Các phương thức dựng bong bóng, nhóm timeline, danh sách peer và xem trước cho `WebGuestPage`."""

    _group_list_dialog: QDialog | None
    _preview_dialog: QuickPreviewDialog | None
    _doc_preview_dialog: DocumentPreviewDialog | None
    _rendered_chat_items: list[tuple[str, Any, float]]

    def __getattr__(self, name: str) -> Any:  # pragma: no cover - chỉ phục vụ kiểm tra kiểu tĩnh mypy
        raise AttributeError(name)

    def _make_bubble_row(
        self,
        *,
        outgoing: bool,
        obj_name: str,
        borderless: bool = False,
        emphasis: BubbleEmphasis = BubbleEmphasis.NONE,
    ) -> tuple[BubbleRow, _WebGuestCardBubble, QVBoxLayout]:
        bubble = _WebGuestCardBubble(
            Direction.OUT if outgoing else Direction.IN,
            self.chat_list_widget,
            borderless=borderless,
            emphasis=emphasis,
        )
        bubble.setObjectName(obj_name)
        row = BubbleRow(bubble, self.chat_list_widget)
        return row, bubble, bubble.body()

    @staticmethod
    def _make_side_btn(
        icon_name: str,
        label: str,
        parent: QWidget,
        *,
        obj_name: str = "",
        accessible_name: str = "",
        danger: bool = False,
    ) -> _BubbleIconAction:
        btn = _BubbleIconAction(icon_name, parent, danger=danger)
        if obj_name:
            btn.setObjectName(obj_name)
        btn.setText(label)
        btn.setAccessibleName(accessible_name or label)
        return btn

    @staticmethod
    def _apply_thumb_pixmap(
        widget: _ThumbLabel | _ThumbTile, pix: QPixmap | None, *, fallback_name: str = ""
    ) -> None:
        if not isValid(widget):
            return
        if pix is not None and not pix.isNull():
            widget.setPixmap(pix)
        elif fallback_name:
            widget.set_fallback_label(fallback_name)

    def _populate_thumb_grid(
        self,
        grid: _ThumbGrid,
        item_paths: Sequence[Path],
        total_count: int,
    ) -> None:
        grid.set_max_width(self._chat_bubble_max_width())
        show_paths = item_paths[:THUMB_GRID_MAX_TILES]
        created = grid.reserve_placeholders(show_paths, total_count)
        dpr = self.devicePixelRatioF()
        for _idx, tile, item_path in created:
            tile.setToolTip(safe_tooltip(item_path.name))
            is_dir = item_path.is_dir()
            if not is_dir and is_visual_media(item_path):
                req_path = item_path if item_path.is_absolute() else item_path.resolve()
                self._thumbs.request(
                    req_path,
                    functools.partial(self._apply_thumb_pixmap, tile, fallback_name=item_path.name),
                    size=180,
                    dpr=dpr,
                )
            else:
                tile.set_file_card(item_path.name)

    def _make_shared_delete_callback(self, entries: Sequence[tuple[Path, str]]) -> Callable[[Path], bool]:
        key_queues: dict[str, list[str]] = {}
        for p, k in entries:
            if k:
                key_queues.setdefault(os.path.normcase(os.fspath(p)), []).append(k)

        def _delete(target: Path) -> bool:
            q = key_queues.get(os.path.normcase(os.fspath(target)))
            if not q:
                return False
            return self.remove_shared_keys([q.pop(0)])

        return _delete

    def _build_shared_bubble(self, entry: tuple[Path, str], tok: theme.Tokens) -> QWidget:
        p, share_key = entry
        t = QCoreApplication.translate
        is_dir = p.is_dir()
        is_media = not is_dir and is_visual_media(p)
        is_video = not is_dir and is_video_thumbnailable(p)

        if is_dir:
            stats = self._folder_stats.get(p)
            if stats is not None:
                fcount, fbytes = stats
                suffix = "+" if fcount >= 5000 else ""
                meta = f"{t('WebGuest', 'Thư mục')} · {fcount}{suffix} file · {format_size(fbytes)}"
            else:
                self._scan_folder_async(p)
                meta = t("WebGuest", "Thư mục")
        else:
            meta = format_size(_safe_path_size(p))
        dl_cnt = self._download_counts.get(share_key, 0) if share_key else 0
        if dl_cnt > 0:
            meta = f"{meta} · {t('WebGuest', 'Đã tải %n lượt', None, dl_cnt)}"

        row, bubble, inner = self._make_bubble_row(
            outgoing=True, obj_name="webGuestSharedRow", borderless=True
        )
        del_cb = self._make_shared_delete_callback([(p, share_key)]) if share_key else None

        def _build_shared_menu(
            menu: QMenu,
            _hit: tuple[Path, int] | None,
            path: Path = p,
            skey: str = share_key,
            is_d: bool = is_dir,
            is_m: bool = is_media,
            is_v: bool = is_video,
            dcb: Callable[[Path], bool] | None = del_cb,
        ) -> None:
            cur_tok = theme.tokens_for(menu)
            if not is_d and is_thumbnailable(path):
                view_act = QAction(
                    icons.icon("image", 20, cur_tok.text, cur_tok.text_muted), t("Chat", "Xem ảnh"), menu
                )
                view_act.triggered.connect(functools.partial(self._open_thumb_preview, path, on_delete=dcb))
                menu.addAction(view_act)
                copy_act = QAction(
                    icons.icon("copy", 20, cur_tok.text, cur_tok.text_muted), t("Chat", "Sao chép ảnh"), menu
                )
                copy_act.triggered.connect(functools.partial(copy_image_to_clipboard, path))
                menu.addAction(copy_act)
            elif not is_d and is_v and shell.is_safe_to_open(path):
                play_act = QAction(
                    icons.icon("play", 20, cur_tok.text, cur_tok.text_muted),
                    t("WebGuest", "Phát video"),
                    menu,
                )
                play_act.triggered.connect(functools.partial(self._open_received, path))
                menu.addAction(play_act)
            elif not is_d and not is_m and is_readable_document(path.name) and path.is_file():
                read_act = QAction(
                    icons.icon("document", 20, cur_tok.text, cur_tok.text_muted),
                    t("WebGuest", "Đọc tệp"),
                    menu,
                )
                read_act.triggered.connect(functools.partial(self._open_document_preview, path))
                menu.addAction(read_act)
            detail_act = QAction(
                icons.icon("document", 20, cur_tok.text, cur_tok.text_muted),
                t("WebGuest", "Xem chi tiết tệp"),
                menu,
            )
            detail_act.triggered.connect(functools.partial(self._open_shared_group_dialog, [(path, skey)]))
            menu.addAction(detail_act)
            menu.addSeparator()
            rm_act = QAction(
                icons.icon("delete", 20, cur_tok.danger, cur_tok.text_muted), t("WebGuest", "Bỏ"), menu
            )
            if skey:
                rm_act.triggered.connect(functools.partial(self.remove_shared_keys, [skey]))
            else:
                rm_act.triggered.connect(functools.partial(self.remove_shared_path, path))
            menu.addAction(rm_act)

        bubble.set_actions_menu_builder(_build_shared_menu, more_obj_name="webGuestSingleMoreBtn")

        if is_media:
            thumb = _ThumbLabel(bubble)
            thumb.setObjectName("webGuestSinglePhoto")
            thumb.set_video(is_video)
            thumb.setCursor(Qt.CursorShape.PointingHandCursor)
            thumb.setToolTip(safe_tooltip(f"{p.name} · {meta}"))
            thumb.setAccessibleName(p.name)
            if is_video and shell.is_safe_to_open(p):
                thumb.clicked.connect(functools.partial(self._open_received, p))
            else:
                thumb.clicked.connect(functools.partial(self._open_thumb_preview, p, on_delete=del_cb))
            inner.addWidget(thumb, 0, Qt.AlignmentFlag.AlignLeft)
            bubble.bind_media(photo_label=thumb)
            bubble.set_available_card_width(self._chat_bubble_max_width())
            req_path = p if p.is_absolute() else p.resolve()
            self._thumbs.request(
                req_path,
                functools.partial(self._apply_thumb_pixmap, thumb, fallback_name=p.name),
                size=THUMB_SINGLE_WIDTH,
                dpr=self.devicePixelRatioF(),
            )
            return row

        card = _ThumbLabel(bubble)
        card.setObjectName("webGuestSingleFile")
        card.set_file_card(p.name, subtitle=meta)
        card.setFixedSize(THUMB_FILE_CARD_WIDTH, THUMB_FILE_CARD_HEIGHT)
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setToolTip(safe_tooltip(f"{p.name} · {meta}"))
        if not is_dir and is_readable_document(p.name) and p.is_file():
            on_click = functools.partial(self._open_document_preview, p)
        else:
            on_click = functools.partial(self._open_shared_group_dialog, [(p, share_key)])
        card.clicked.connect(on_click)
        inner.addWidget(card, 0, Qt.AlignmentFlag.AlignLeft)
        bubble.bind_media(photo_label=card)
        bubble.set_available_card_width(self._chat_bubble_max_width())
        bubble.set_clickable(True)
        bubble.clicked.connect(on_click)
        del tok
        return row

    def _build_received_bubble(self, name: str, size: int, path: Path, tok: theme.Tokens) -> QWidget:
        t = QCoreApplication.translate
        is_media = is_visual_media(path)
        is_video = is_video_thumbnailable(path)
        meta = format_size(size)
        row, bubble, inner = self._make_bubble_row(
            outgoing=False, obj_name="webGuestReceivedRow", borderless=True
        )

        def _build_received_menu(
            menu: QMenu,
            _hit: tuple[Path, int] | None,
            fname: str = name,
            fsize: int = size,
            fpath: Path = path,
            is_v: bool = is_video,
        ) -> None:
            cur_tok = theme.tokens_for(menu)
            if is_thumbnailable(fpath):
                view_act = QAction(
                    icons.icon("image", 20, cur_tok.text, cur_tok.text_muted), t("Chat", "Xem ảnh"), menu
                )
                view_act.triggered.connect(functools.partial(self._open_thumb_preview, fpath))
                menu.addAction(view_act)
                copy_act = QAction(
                    icons.icon("copy", 20, cur_tok.text, cur_tok.text_muted), t("Chat", "Sao chép ảnh"), menu
                )
                copy_act.triggered.connect(functools.partial(copy_image_to_clipboard, fpath))
                menu.addAction(copy_act)
            elif is_readable_document(fname) and fpath.is_file():
                read_act = QAction(
                    icons.icon("document", 20, cur_tok.text, cur_tok.text_muted),
                    t("WebGuest", "Đọc tệp"),
                    menu,
                )
                read_act.triggered.connect(functools.partial(self._open_document_preview, fpath))
                menu.addAction(read_act)
            elif shell.is_safe_to_open(fpath):
                open_act = QAction(
                    icons.icon("play" if is_v else "document", 20, cur_tok.text, cur_tok.text_muted),
                    t("WebGuest", "Phát video") if is_v else t("WebGuest", "Mở file"),
                    menu,
                )
                open_act.triggered.connect(functools.partial(self._open_received, fpath))
                menu.addAction(open_act)
            reveal_act = QAction(
                icons.icon("folder_open", 20, cur_tok.text, cur_tok.text_muted),
                t("WebGuest", "Hiện trong thư mục"),
                menu,
            )
            reveal_act.triggered.connect(functools.partial(self._reveal_received, fpath))
            menu.addAction(reveal_act)
            detail_act = QAction(
                icons.icon("document", 20, cur_tok.text, cur_tok.text_muted),
                t("WebGuest", "Xem chi tiết tệp"),
                menu,
            )
            detail_act.triggered.connect(
                functools.partial(self._open_received_group_dialog, [(fname, fsize, fpath)])
            )
            menu.addAction(detail_act)

        bubble.set_actions_menu_builder(_build_received_menu, more_obj_name="webGuestSingleMoreBtn")

        if is_media:
            thumb = _ThumbLabel(bubble)
            thumb.setObjectName("webGuestSinglePhoto")
            thumb.set_video(is_video)
            thumb.setCursor(Qt.CursorShape.PointingHandCursor)
            thumb.setToolTip(safe_tooltip(f"{name} · {meta}"))
            thumb.setAccessibleName(name)
            if is_video and shell.is_safe_to_open(path):
                thumb.clicked.connect(functools.partial(self._open_received, path))
            else:
                thumb.clicked.connect(functools.partial(self._open_thumb_preview, path))
            inner.addWidget(thumb, 0, Qt.AlignmentFlag.AlignLeft)
            bubble.bind_media(photo_label=thumb)
            bubble.set_available_card_width(self._chat_bubble_max_width())
            req_path = path if path.is_absolute() else path.resolve()
            self._thumbs.request(
                req_path,
                functools.partial(self._apply_thumb_pixmap, thumb, fallback_name=name),
                size=THUMB_SINGLE_WIDTH,
                dpr=self.devicePixelRatioF(),
            )
            return row

        card = _ThumbLabel(bubble)
        card.setObjectName("webGuestSingleFile")
        card.set_file_card(name, subtitle=meta)
        card.setFixedSize(THUMB_FILE_CARD_WIDTH, THUMB_FILE_CARD_HEIGHT)
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setToolTip(safe_tooltip(f"{name} · {meta}"))
        if is_readable_document(name) and path.is_file():
            on_click = functools.partial(self._open_document_preview, path)
        else:
            on_click = functools.partial(self._open_received_group_dialog, [(name, size, path)])
        card.clicked.connect(on_click)
        inner.addWidget(card, 0, Qt.AlignmentFlag.AlignLeft)
        bubble.bind_media(photo_label=card)
        bubble.set_available_card_width(self._chat_bubble_max_width())
        bubble.set_clickable(True)
        bubble.clicked.connect(on_click)
        del tok
        return row

    def _build_received_group_bubble(
        self,
        group_key: str,
        entries: Sequence[tuple[str, int, Path]],
        tok: theme.Tokens,
    ) -> QWidget:
        del group_key, tok
        t = QCoreApplication.translate
        count = len(entries)
        total_size = sum(max(0, sz) for _, sz, _ in entries)
        all_paths = [p for _, _, p in entries]
        all_images = all(is_visual_media(p) for p in all_paths)

        row, bubble, inner = self._make_bubble_row(
            outgoing=False,
            obj_name="webGuestReceivedGroupRow",
            borderless=True,
        )

        list_lbl = t("WebGuest", "Xem danh sách (%n)", None, count)
        entries_list = list(entries)

        def _build_received_group_menu(
            menu: QMenu,
            hit: tuple[Path, int] | None,
            paths_all: list[Path] = all_paths,
            ent_list: list[tuple[str, int, Path]] = entries_list,
            lbl: str = list_lbl,
        ) -> None:
            cur_tok = theme.tokens_for(menu)
            if hit is not None:
                tile_p, _idx = hit
                if is_visual_media(tile_p):
                    view_act = QAction(
                        icons.icon("image", 20, cur_tok.text, cur_tok.text_muted), t("Chat", "Xem ảnh"), menu
                    )
                    view_act.triggered.connect(
                        functools.partial(self._open_thumb_preview, tile_p, batch=paths_all)
                    )
                    menu.addAction(view_act)
                    if is_thumbnailable(tile_p):
                        copy_act = QAction(
                            icons.icon("copy", 20, cur_tok.text, cur_tok.text_muted),
                            t("Chat", "Sao chép ảnh"),
                            menu,
                        )
                        copy_act.triggered.connect(functools.partial(copy_image_to_clipboard, tile_p))
                        menu.addAction(copy_act)
                elif shell.is_safe_to_open(tile_p):
                    open_act = QAction(
                        icons.icon("document", 20, cur_tok.text, cur_tok.text_muted),
                        t("Chat", "Mở file"),
                        menu,
                    )
                    open_act.triggered.connect(functools.partial(self._open_received, tile_p))
                    menu.addAction(open_act)
            reveal_act = QAction(
                icons.icon("folder_open", 20, cur_tok.text, cur_tok.text_muted),
                t("WebGuest", "Hiện trong thư mục"),
                menu,
            )
            reveal_act.triggered.connect(functools.partial(self._reveal_received_group, paths_all))
            menu.addAction(reveal_act)
            list_act = QAction(icons.icon("document", 20, cur_tok.text, cur_tok.text_muted), lbl, menu)
            list_act.triggered.connect(functools.partial(self._open_received_group_dialog, ent_list))
            menu.addAction(list_act)

        bubble.set_actions_menu_builder(_build_received_group_menu, more_obj_name="webGuestToggleGroupBtn")

        grid = _ThumbGrid(bubble)
        grid.tile_clicked.connect(functools.partial(self._open_thumb_preview, batch=all_paths))
        self._populate_thumb_grid(grid, all_paths, count)
        inner.addWidget(grid, 0, Qt.AlignmentFlag.AlignLeft)
        bubble.bind_media(photo_grid=grid)
        bubble.set_available_card_width(self._chat_bubble_max_width())
        title_text = (
            t("WebGuest", "Đã nhận %n ảnh", None, count)
            if all_images
            else t("WebGuest", "Đã nhận %n file", None, count)
        )
        bubble.setToolTip(safe_tooltip(f"{title_text} · {format_size(total_size)}"))
        return row

    def _build_shared_group_bubble(
        self,
        group_key: str,
        entries: Sequence[tuple[Path, str]],
        tok: theme.Tokens,
    ) -> QWidget:
        del group_key, tok
        t = QCoreApplication.translate
        paths = [p for p, _ in entries]
        keys = [k for _, k in entries if k]
        count = len(paths)
        total_size = sum(_safe_path_size(p) for p in paths if not p.is_dir())
        all_images = all(not p.is_dir() and is_visual_media(p) for p in paths)

        row, bubble, inner = self._make_bubble_row(
            outgoing=True,
            obj_name="webGuestSharedGroupRow",
            borderless=True,
        )

        del_cb = self._make_shared_delete_callback(entries) if keys else None
        list_lbl = t("WebGuest", "Xem danh sách (%n)", None, count)
        entries_list = list(entries)

        def _build_shared_group_menu(
            menu: QMenu,
            hit: tuple[Path, int] | None,
            paths_all: list[Path] = paths,
            keys_all: list[str] = keys,
            ent_list: list[tuple[Path, str]] = entries_list,
            lbl: str = list_lbl,
            dcb: Callable[[Path], bool] | None = del_cb,
        ) -> None:
            cur_tok = theme.tokens_for(menu)
            if hit is not None:
                tile_p, _idx = hit
                if not tile_p.is_dir() and is_visual_media(tile_p):
                    view_act = QAction(
                        icons.icon("image", 20, cur_tok.text, cur_tok.text_muted), t("Chat", "Xem ảnh"), menu
                    )
                    view_act.triggered.connect(
                        functools.partial(self._open_thumb_preview, tile_p, batch=paths_all, on_delete=dcb)
                    )
                    menu.addAction(view_act)
                    if is_thumbnailable(tile_p):
                        copy_act = QAction(
                            icons.icon("copy", 20, cur_tok.text, cur_tok.text_muted),
                            t("Chat", "Sao chép ảnh"),
                            menu,
                        )
                        copy_act.triggered.connect(functools.partial(copy_image_to_clipboard, tile_p))
                        menu.addAction(copy_act)
            list_act = QAction(icons.icon("document", 20, cur_tok.text, cur_tok.text_muted), lbl, menu)
            list_act.triggered.connect(functools.partial(self._open_shared_group_dialog, ent_list))
            menu.addAction(list_act)
            menu.addSeparator()
            rm_act = QAction(
                icons.icon("delete", 20, cur_tok.danger, cur_tok.text_muted),
                t("WebGuest", "Bỏ tất cả"),
                menu,
            )
            if keys_all:
                rm_act.triggered.connect(functools.partial(self.remove_shared_keys, keys_all))
            else:
                rm_act.triggered.connect(functools.partial(self.remove_shared_paths, list(paths_all)))
            menu.addAction(rm_act)

        bubble.set_actions_menu_builder(
            _build_shared_group_menu, more_obj_name="webGuestToggleSharedGroupBtn"
        )

        grid = _ThumbGrid(bubble)
        grid.tile_clicked.connect(functools.partial(self._open_thumb_preview, batch=paths, on_delete=del_cb))
        self._populate_thumb_grid(grid, paths, count)
        inner.addWidget(grid, 0, Qt.AlignmentFlag.AlignLeft)
        bubble.bind_media(photo_grid=grid)
        bubble.set_available_card_width(self._chat_bubble_max_width())
        title_text = (
            t("WebGuest", "Đã chia sẻ %n ảnh", None, count)
            if all_images
            else t("WebGuest", "Đã chia sẻ %n file", None, count)
        )
        meta_tip = format_size(total_size) if total_size > 0 else t("WebGuest", "%n mục", None, count)
        bubble.setToolTip(safe_tooltip(f"{title_text} · {meta_tip}"))
        return row

    def _build_pending_upload_bubble(self, upload_id: str, tok: theme.Tokens) -> QWidget:
        t = QCoreApplication.translate
        rec = self._pending_uploads.get(upload_id, {})
        name = str(rec.get("filename") or "")
        size = int(rec.get("size") or 0)
        status = str(rec.get("status") or "pending")

        row, bubble, inner = self._make_bubble_row(
            outgoing=False,
            obj_name="webGuestPendingUploadRow",
            emphasis=BubbleEmphasis.ATTENTION if status == "pending" else BubbleEmphasis.NONE,
        )
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(theme.SPACING[1])
        ico = QLabel(bubble)
        ico.setPixmap(file_type_pixmap(name, size=24, tokens=tok, dpr=float(self.devicePixelRatioF() or 1.0)))
        ico.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(ico, 0, Qt.AlignmentFlag.AlignVCenter)

        max_name_w = max(140, self._chat_bubble_max_width() - 60)
        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)
        name_lbl = _ElidedLabel(name, bubble, max_hint_width=max_name_w)
        name_font = theme.font_for(theme.TextStyle.BODY, name_lbl.font())
        name_font.setWeight(QFont.Weight.DemiBold)
        name_lbl.setFont(name_font)
        name_lbl.setToolTip(safe_tooltip(name))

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
        meta_lbl.setFont(theme.font_for(theme.TextStyle.CAPTION, meta_lbl.font()))
        info_col.addWidget(name_lbl)
        info_col.addWidget(meta_lbl)
        top.addLayout(info_col, 1)
        inner.addLayout(top)

        if status == "pending":
            actions = QHBoxLayout()
            actions.setSpacing(theme.SPACING[1])
            actions.addStretch(1)
            reject_btn = AnimatedButton(t("WebGuest", "Từ chối"), bubble)
            reject_btn.setObjectName("webGuestRejectUploadBtn")
            reject_btn.clicked.connect(functools.partial(self._respond_upload_request, upload_id, False))
            actions.addWidget(reject_btn)
            accept_btn = AnimatedButton(t("WebGuest", "Chấp nhận"), bubble, primary=True)
            accept_btn.setObjectName("webGuestAcceptUploadBtn")
            accept_btn.clicked.connect(functools.partial(self._respond_upload_request, upload_id, True))
            actions.addWidget(accept_btn)
            inner.addLayout(actions)
        return row

    def _build_text_bubble(
        self, is_host: bool, text: str, tok: theme.Tokens, *, sent_at: float = 0.0
    ) -> QWidget:
        t = QCoreApplication.translate
        row = _HoverActionRow(self.chat_list_widget)
        outer = QHBoxLayout(row)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        bubble = QFrame(row)
        bubble.setObjectName("webGuestTextRow")
        bubble.setMinimumWidth(0)
        bubble.setMaximumWidth(self._chat_bubble_max_width())
        bubble.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        inner = QVBoxLayout(bubble)
        inner.setContentsMargins(15, 9, 15, 9)
        inner.setSpacing(2)

        dark = theme.is_dark_palette(self.palette())
        warm_mono_out = is_host and dark and theme.current_accent() == "graphite"
        base_bg = tok.bubble_out.name() if is_host else tok.bubble_in.name()
        bg = tok.text.name() if warm_mono_out else base_bg
        fg = tok.surface.name() if warm_mono_out else tok.text.name()
        border_rule = f"1px solid {tok.border.name()}" if (not is_host and not dark) else "none"
        bubble.setStyleSheet(
            f"QFrame#webGuestTextRow {{ background-color: {bg}; border: {border_rule}; border-radius: 18px;}}"
        )
        if sent_at > 0.0:
            bubble.setToolTip(full_timestamp_text(sent_at))

        body_lbl = WrapAnywhereLabel(text, bubble)
        body_lbl.setTextFormat(Qt.TextFormat.PlainText)
        body_lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        if warm_mono_out:
            body_lbl.setStyleSheet(f"color: {fg};")
        rich = _linkify_text(text)
        if rich is not None:
            body_lbl.setTextFormat(Qt.TextFormat.RichText)
            body_lbl.setOpenExternalLinks(True)
            body_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            body_lbl.setText(rich)
        else:
            body_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        max_text_w = max(140, self._chat_bubble_max_width() - 30)
        fm = body_lbl.fontMetrics()
        natural_w = max((fm.horizontalAdvance(line) for line in text.splitlines()), default=0)
        if natural_w <= max_text_w:
            body_lbl.setWordWrap(False)
        else:
            body_lbl.setWordWrap(True)
            vp_w = self.chat_scroll.viewport().width()
            min_w = min(max_text_w, max(140, vp_w - 84)) if vp_w > 120 else max_text_w
            body_lbl.setMinimumWidth(min_w)
        inner.addWidget(body_lbl)

        copy_tip = t("WebGuest", "Sao chép")
        copy_btn = IconButton("copy", copy_tip, row, show_text=False)
        copy_btn.setObjectName("webGuestCopyTextItemBtn")
        copy_btn.setProperty("sideCircleAction", "true")
        copy_btn.setFixedSize(28, 28)
        copy_btn.setIconSize(QSize(15, 15))
        copy_btn.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        row.bind_action(copy_btn)
        fb = CopiedFeedback(copy_btn)

        def _sync_copy_btn(active: bool, btn: IconButton = copy_btn, holder: _HoverActionRow = row) -> None:
            lbl = t("WebGuest", "Đã chép") if active else t("WebGuest", "Sao chép")
            btn.set_icon_name("checkmark" if active else "copy")
            btn.set_label(lbl)
            holder.set_pinned(active)

        fb.active_changed.connect(_sync_copy_btn)
        copy_btn.clicked.connect(functools.partial(self._copy_text_entry, text, fb))

        if is_host:
            outer.addStretch(1)
            outer.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignVCenter)
            outer.addWidget(bubble)
        else:
            outer.addWidget(bubble)
            outer.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignVCenter)
            outer.addStretch(1)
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
        self.peers_scroll.setUpdatesEnabled(False)
        try:
            self._clear_layout(self.peer_items_layout)
            peers = self._known_peers_for_sidebar()
            self.peers_title_label.setText(t("WebGuest", "Thiết bị (%n)", None, len(peers)))
            if not peers:
                self.peers_empty_label.setVisible(True)
                self.peer_list_widget.setVisible(False)
                self.left_panel.setVisible(False)
                return
            self.left_panel.setVisible(True)
            self.peers_empty_label.setVisible(False)
            self.peer_list_widget.setVisible(True)
            all_btn = _PeerItemButton(
                title=t("WebGuest", "Tất cả trình duyệt"),
                subtitle=t("WebGuest", "Chia sẻ chung"),
                online=any(bool(p.get("online")) for p in peers),
                selected=self._selected_peer_id is None,
                unread=0,
                flash_level=0.0,
                parent=self.peer_list_widget,
            )
            all_btn.setProperty("peerId", "")
            all_btn.clicked.connect(functools.partial(self._select_peer, None))
            self.peer_items_layout.addWidget(all_btn)
            for p in peers:
                pid = str(p.get("id", ""))
                name = str(p.get("name") or pid[:8])
                ip = str(p.get("ip") or "")
                online = bool(p.get("online"))
                unread = self._peer_unread.get(pid, 0)
                status_lbl = t("WebGuest", "Trực tuyến") if online else t("WebGuest", "Ngoại tuyến")
                sub = f"{ip} · {status_lbl}" if ip else status_lbl
                is_sel = pid == self._selected_peer_id
                btn = _PeerItemButton(
                    title=name,
                    subtitle=sub,
                    online=online,
                    selected=is_sel,
                    unread=unread,
                    flash_level=self._peer_flash_level(pid),
                    parent=self.peer_list_widget,
                )
                btn.setAccessibleName(f"{name} - {sub}")
                btn.setProperty("peerId", pid)
                btn.clicked.connect(functools.partial(self._select_peer, pid))
                self.peer_items_layout.addWidget(btn)
        finally:
            self.peers_scroll.setUpdatesEnabled(True)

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
            self.chat_peer_title.setText(t("WebGuest", "Tất cả trình duyệt"))
            self.chat_peer_sub.setText(t("WebGuest", "Chia sẻ file và tin nhắn chung cho mọi máy khách"))
            self.chat_peer_sub.setVisible(True)
        self._sync_peer_receive_dir()

    def set_peer_receive_dir(self, peer_id: str, path: Path | None) -> None:
        """Đặt hoặc xóa (`None`) thư mục nhận riêng cho thiết bị Web Guest `peer_id`."""
        if not peer_id:
            return
        if path is None:
            self._peer_receive_dirs.pop(peer_id, None)
        else:
            self._peer_receive_dirs[peer_id] = Path(path)
        if self._host is not None and self._session_active:
            target = self._peer_receive_dirs.get(peer_id)

            def _apply(node: Node, pid: str = peer_id, folder: Path | None = target) -> None:
                if node._guest_manager is not None:
                    node._guest_manager.set_peer_upload_dir(pid, folder)

            self._host.call(_apply)
        self._sync_peer_receive_dir()

    def _choose_peer_receive_dir(self) -> None:
        peer_id = self._selected_peer_id
        if not peer_id:
            return
        from teleport.ui import web_guest_page as _wgp

        dialog = _wgp.file_dialog_factory(cast(QWidget, self))
        dialog.setObjectName("webGuestPickPeerDirDialog")
        dialog.setWindowTitle(QCoreApplication.translate("WebGuest", "Chọn thư mục nhận cho máy này"))
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        cur = self._peer_receive_dirs.get(peer_id)
        if cur is not None:
            dialog.setDirectory(str(cur))
        dialog.fileSelected.connect(
            lambda p, pid=peer_id: self.set_peer_receive_dir(pid, Path(p)) if p else None
        )
        dialog.finished.connect(functools.partial(self._on_dialog_finished, dialog))
        self._dialogs.append(dialog)
        dialog.open()

    def _reset_peer_receive_dir(self) -> None:
        if self._selected_peer_id:
            self.set_peer_receive_dir(self._selected_peer_id, None)

    def _sync_peer_receive_dir(self) -> None:
        t = QCoreApplication.translate
        pid = self._selected_peer_id
        if not pid:
            self.peer_recv_dir_value.setText(t("WebGuest", "Chọn thiết bị để đặt riêng"))
            self.peer_recv_dir_value.setToolTip("")
            self.peer_recv_dir_change_btn.setEnabled(False)
            self.peer_recv_dir_reset_btn.setVisible(False)
            return
        self.peer_recv_dir_change_btn.setEnabled(True)
        custom = self._peer_receive_dirs.get(pid)
        if custom is not None:
            path_str = str(custom)
            self.peer_recv_dir_value.setText(path_str)
            self.peer_recv_dir_value.setToolTip(safe_tooltip(path_str))
            self.peer_recv_dir_reset_btn.setVisible(True)
        else:
            self.peer_recv_dir_value.setText(t("WebGuest", "Theo mặc định chung"))
            self.peer_recv_dir_value.setToolTip("")
            self.peer_recv_dir_reset_btn.setVisible(False)

    @staticmethod
    def _unwrap_received(payload: Any) -> tuple[str, int, Path, float]:
        if len(payload) >= 4:
            return str(payload[0]), int(payload[1]), Path(payload[2]), float(payload[3])
        return str(payload[0]), int(payload[1]), Path(payload[2]), 0.0

    @staticmethod
    def _unwrap_shared(payload: Any) -> tuple[Path, float]:
        if isinstance(payload, tuple) and len(payload) >= 2:
            return Path(payload[0]), float(payload[1])
        return Path(payload), 0.0

    @staticmethod
    def _within_group_window(ts_a: float, ts_b: float, window: float) -> bool:
        if ts_a <= 0.0 and ts_b <= 0.0:
            return True
        if ts_a <= 0.0 or ts_b <= 0.0:
            return False
        return abs(ts_b - ts_a) <= window

    @staticmethod
    def _received_wall_ts(payload: Any) -> float:
        return float(payload[4]) if len(payload) >= 5 else 0.0

    @staticmethod
    def _shared_wall_ts(payload: Any) -> float:
        return float(payload[2]) if isinstance(payload, tuple) and len(payload) >= 3 else 0.0

    @staticmethod
    def _shared_key(payload: Any) -> str:
        return str(payload[3]) if isinstance(payload, tuple) and len(payload) >= 4 else ""

    @staticmethod
    def _shared_batch(payload: Any) -> str:
        return str(payload[4]) if isinstance(payload, tuple) and len(payload) >= 5 else ""

    def _group_timeline_items(
        self, bucket: str, items: Sequence[tuple[str, Any]]
    ) -> list[tuple[str, Any, float]]:
        grouped: list[tuple[str, Any, float]] = []
        idx = 0
        n = len(items)
        while idx < n:
            kind, payload = items[idx]
            if kind == "received":
                name0, size0, path0, ts0 = self._unwrap_received(payload)
                wall0 = self._received_wall_ts(payload)
                run: list[tuple[str, int, Path]] = [(name0, size0, path0)]
                prev_ts = ts0
                j = idx + 1
                while j < n and items[j][0] == "received":
                    nj, sj, pj, tsj = self._unwrap_received(items[j][1])
                    if not self._within_group_window(prev_ts, tsj, _RECEIVED_GROUP_WINDOW):
                        break
                    run.append((nj, sj, pj))
                    prev_ts = tsj
                    j += 1
                if len(run) >= _GROUP_MIN_ITEMS:
                    grouped.append(("received_group", (f"rg:{bucket}:{idx}:{path0}", run), wall0))
                else:
                    for item in run:
                        grouped.append(("received", item, wall0))
                idx = j
            elif kind == "shared":
                p0, ts0 = self._unwrap_shared(payload)
                wall0 = self._shared_wall_ts(payload)
                k0 = self._shared_key(payload)
                b0 = self._shared_batch(payload)
                srun: list[tuple[Path, str]] = [(p0, k0)]
                prev_ts = ts0
                j = idx + 1
                while j < n and items[j][0] == "shared":
                    pj, tsj = self._unwrap_shared(items[j][1])
                    bj = self._shared_batch(items[j][1])
                    if b0 or bj:
                        if b0 != bj:
                            break
                    elif not self._within_group_window(prev_ts, tsj, _SHARED_GROUP_WINDOW):
                        break
                    srun.append((pj, self._shared_key(items[j][1])))
                    prev_ts = tsj
                    j += 1
                if len(srun) >= _GROUP_MIN_ITEMS:
                    gkey = f"sg:{bucket}:{k0}" if k0 else f"sg:{bucket}:{idx}:{p0}"
                    grouped.append(("shared_group", (gkey, srun), wall0))
                else:
                    for item_s in srun:
                        grouped.append(("shared", item_s, wall0))
                idx = j
            elif kind == "pending_upload":
                rec = self._pending_uploads.get(str(payload))
                wall_ts = float(rec.get("created_at", 0.0)) if rec else 0.0
                grouped.append((kind, payload, wall_ts))
                idx += 1
            else:
                wall_ts = float(payload[2]) if isinstance(payload, tuple) and len(payload) >= 3 else 0.0
                grouped.append((kind, payload, wall_ts))
                idx += 1
        return grouped

    def _close_group_list_dialog(self) -> None:
        old = self._group_list_dialog
        if old is not None and isValid(old):
            old.close()
        self._group_list_dialog = None

    def _clear_group_list_dialog(self, dlg: QDialog) -> None:
        if self._group_list_dialog is dlg:
            self._group_list_dialog = None

    def _apply_list_thumb(self, label: QLabel, pix: QPixmap | None) -> None:
        if not isValid(label) or pix is None or pix.isNull():
            return
        size = 36
        scaled = pix.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        out = QPixmap(size, size)
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, size, size), 8.0, 8.0)
        painter.setClipPath(clip)
        sx = max(0, (scaled.width() - size) // 2)
        sy = max(0, (scaled.height() - size) // 2)
        painter.drawPixmap(0, 0, scaled, sx, sy, size, size)
        painter.end()
        label.setPixmap(out)

    def _open_shared_group_dialog(self, entries: list[tuple[Path, str]]) -> None:
        t = QCoreApplication.translate
        self._open_group_files_dialog(
            entries=[
                (
                    p.name,
                    t("WebGuest", "Thư mục") if p.is_dir() else format_size(_safe_path_size(p)),
                    p,
                    k,
                    0 if p.is_dir() else _safe_path_size(p),
                )
                for p, k in entries
            ],
            shared_mode=True,
        )

    def _open_received_group_dialog(self, entries: list[tuple[str, int, Path]]) -> None:
        self._open_group_files_dialog(
            entries=[(name, format_size(size), path, "", max(0, size)) for name, size, path in entries],
            shared_mode=False,
        )

    def _open_group_files_dialog(
        self,
        *,
        entries: list[tuple[str, str, Path, str, int]],
        shared_mode: bool,
    ) -> None:
        """Hộp thoại danh sách tệp thống nhất (dùng chung `GroupFilesDialog` với Peer Chat)."""
        self._close_group_list_dialog()
        t = QCoreApplication.translate
        items = [
            GroupFileItem(
                name=item_name,
                meta=item_meta,
                path=item_path,
                size_bytes=max(0, item_bytes),
                is_dir=item_path.is_dir(),
                key=share_key,
                can_open=not item_path.is_dir() and shell.is_safe_to_open(item_path),
                can_reveal=item_path.exists(),
                can_delete=shared_mode,
            )
            for item_name, item_meta, item_path, share_key, item_bytes in entries
        ]

        def _title(n: int) -> str:
            if n == 1:
                return (
                    t("WebGuest", "Chi tiết tệp chia sẻ")
                    if shared_mode
                    else t("WebGuest", "Chi tiết tệp đã nhận")
                )
            return (
                t("WebGuest", "Danh sách tệp chia sẻ (%n)", None, n)
                if shared_mode
                else t("WebGuest", "Danh sách tệp đã nhận (%n)", None, n)
            )

        def _on_del(it: GroupFileItem) -> bool:
            if it.key:
                return self.remove_shared_keys([it.key])
            if it.path is not None:
                self.remove_shared_path(it.path)
                return True
            return False

        def _on_footer(cur_items: list[GroupFileItem]) -> None:
            if shared_mode:
                rem_keys = [it.key for it in cur_items if it.key]
                if rem_keys:
                    self.remove_shared_keys(rem_keys)
                else:
                    self.remove_shared_paths([it.path for it in cur_items if it.path is not None])
                self._close_group_list_dialog()
            else:
                self._reveal_received_group([it.path for it in cur_items if it.path is not None])

        dlg = GroupFilesDialog(
            items=items,
            title_builder=_title,
            thumbs=self._thumbs,
            parent=self.window(),
            on_preview_media=lambda p, batch: self._open_thumb_preview(
                p,
                batch=batch if len(batch) >= 2 else None,
                start_in_grid=False,
            ),
            on_preview_doc=self._open_document_preview,
            on_open_file=self._open_received,
            on_reveal_file=self._reveal_received,
            on_delete_item=_on_del if shared_mode else None,
            footer_action_label=(
                (t("WebGuest", "Bỏ tệp") if len(items) == 1 else t("WebGuest", "Bỏ tất cả"))
                if shared_mode
                else t("WebGuest", "Hiện trong thư mục")
            ),
            footer_action_danger=shared_mode,
            on_footer_action=_on_footer,
            object_name="webGuestGroupFilesDialog",
        )
        self._group_list_dialog = dlg
        dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_group_list_dialog(target))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _collect_preview_gallery(self) -> list[Path]:
        bucket = self._selected_peer_id or ""
        gallery: list[Path] = []
        for kind, payload in self._peer_timelines.get(bucket, []):
            if kind == "received":
                p = payload[2]
            elif kind == "shared":
                p = self._unwrap_shared(payload)[0]
            else:
                continue
            if isinstance(p, Path) and is_visual_media(p) and p.is_file():
                gallery.append(p)
        return gallery

    def _open_preview_file(self, path: Path) -> None:
        if path.is_dir():
            self._reveal_received(path)
        elif is_readable_document(path.name) and path.is_file():
            self._open_document_preview(path)
        elif shell.is_safe_to_open(path):
            self._open_received(path)
        else:
            self._reveal_received(path)

    def _open_thumb_preview(
        self,
        path: Path,
        *,
        batch: Sequence[Path] | None = None,
        on_delete: Callable[[Path], bool] | None = None,
        start_in_grid: bool | None = None,
    ) -> None:
        batch_list = [p for p in (batch or ()) if p.exists()]
        if is_video_thumbnailable(path) and len(batch_list) < 2 and shell.is_safe_to_open(path):
            self._open_received(path)
            return
        old = self._preview_dialog
        if old is not None and isValid(old):
            old.close()
        open_grid = (len(batch_list) >= 2) if start_in_grid is None else bool(start_in_grid)
        gallery = batch_list if len(batch_list) >= 2 else self._collect_preview_gallery()
        dlg = QuickPreviewDialog(
            path,
            cast(QWidget, self),
            paths=gallery,
            on_open=self._open_received,
            on_open_file=self._open_preview_file,
            on_reveal=self._reveal_received,
            on_delete=on_delete,
            thumbs=self._thumbs,
            start_in_grid=open_grid,
        )
        self._preview_dialog = dlg
        dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_preview(target))
        dlg.showMaximized()
        dlg.raise_()
        dlg.activateWindow()

    def _clear_preview(self, dlg: QuickPreviewDialog) -> None:
        if self._preview_dialog is dlg:
            self._preview_dialog = None

    def _open_document_preview(self, path: Path) -> None:
        old = self._doc_preview_dialog
        if old is not None and isValid(old):
            old.close()
        dlg = DocumentPreviewDialog(
            path,
            self.window(),
            on_open=self._open_received,
            on_reveal=self._reveal_received,
        )
        self._doc_preview_dialog = dlg
        dlg.destroyed.connect(lambda _obj=None, target=dlg: self._clear_doc_preview(target))
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _clear_doc_preview(self, dlg: DocumentPreviewDialog) -> None:
        if self._doc_preview_dialog is dlg:
            self._doc_preview_dialog = None

    def _rebuild_chat_list(self, *, scroll_to_bottom: bool = False) -> None:
        self.chat_scroll.setUpdatesEnabled(False)
        self.chat_list_widget.setUpdatesEnabled(False)
        try:
            bucket = self._selected_peer_id or ""
            items = self._peer_timelines.get(bucket, [])
            if len(items) > 500:
                del items[:-500]
            if not items:
                self._clear_layout(self.chat_items_layout)
                self._rendered_chat_bucket = bucket
                self._rendered_chat_items = []
                self._rendered_chat_theme = None
                self._rendered_prev_ts = None
                self._rendered_prev_side = None
                self.chat_empty_container.setVisible(True)
                self.chat_empty_label.setVisible(True)
                self.chat_list_widget.setVisible(False)
                self._chat_bottom_spacer.setVisible(False)
                return
            self.chat_empty_container.setVisible(False)
            self.chat_empty_label.setVisible(False)
            self.chat_list_widget.setVisible(True)
            self._chat_bottom_spacer.setVisible(True)
            tok = theme.tokens_for(cast(QWidget, self))
            grouped = list(self._group_timeline_items(bucket, items))
            prev_len = len(self._rendered_chat_items)
            can_append = (
                prev_len > 0
                and self._rendered_chat_bucket == bucket
                and self._rendered_chat_theme == tok
                and len(grouped) >= prev_len
                and grouped[:prev_len] == self._rendered_chat_items
            )
            if can_append:
                to_render = grouped[prev_len:]
                prev_ts = self._rendered_prev_ts
                prev_side = self._rendered_prev_side
            else:
                self._clear_layout(self.chat_items_layout)
                to_render = grouped
                prev_ts = None
                prev_side = None
            now = time.time()
            for kind, payload, wall_ts in to_render:
                if kind in ("shared", "shared_group"):
                    cur_side = Direction.OUT
                elif kind in ("received", "received_group", "pending_upload"):
                    cur_side = Direction.IN
                else:
                    cur_side = Direction.OUT if bool(payload[0]) else Direction.IN
                gap = (
                    message_gap(prev_ts, prev_side, wall_ts, cur_side) if wall_ts > 0.0 else theme.SPACING[1]
                )
                if prev_ts is not None and gap > 0:
                    self.chat_items_layout.addSpacing(gap)
                if wall_ts > 0.0 and needs_separator(prev_ts, wall_ts):
                    sep_lbl = separator_text(wall_ts, now)
                    if sep_lbl:
                        sep = TimeSeparator(self.chat_list_widget)
                        sep.setObjectName("webGuestTimeSeparator")
                        sep.setText(sep_lbl)
                        sep.setContentsMargins(0, 0, 0, 4)
                        self.chat_items_layout.addWidget(sep)
                if wall_ts > 0.0:
                    prev_ts = wall_ts
                    prev_side = cur_side
                if kind == "shared":
                    widget = self._build_shared_bubble(payload, tok)
                elif kind == "shared_group":
                    group_key, paths = payload
                    widget = self._build_shared_group_bubble(group_key, paths, tok)
                elif kind == "received":
                    name, size, path = payload
                    widget = self._build_received_bubble(name, size, path, tok)
                elif kind == "received_group":
                    group_key, entries = payload
                    widget = self._build_received_group_bubble(group_key, entries, tok)
                elif kind == "pending_upload":
                    widget = self._build_pending_upload_bubble(payload, tok)
                else:
                    is_host, text, *rest = payload
                    sent_at = float(rest[0]) if rest else 0.0
                    widget = self._build_text_bubble(is_host, text, tok, sent_at=sent_at)
                self.chat_items_layout.addWidget(widget)
            self._rendered_chat_bucket = bucket
            self._rendered_chat_items = grouped
            self._rendered_chat_theme = tok
            self._rendered_prev_ts = prev_ts
            self._rendered_prev_side = prev_side
            if scroll_to_bottom:
                self.chat_items_layout.activate()
                QCoreApplication.sendPostedEvents(self.chat_list_widget, QEvent.Type.LayoutRequest)
                bar = self.chat_scroll.verticalScrollBar()
                if bar is not None:
                    bar.setValue(bar.maximum())
        finally:
            self.chat_list_widget.setUpdatesEnabled(True)
            self.chat_scroll.setUpdatesEnabled(True)
        if scroll_to_bottom:
            self._scroll_chat_to_bottom()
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
    def _reveal_received_group(paths: Sequence[Path]) -> None:
        resolved = [p if p.is_absolute() else p.resolve() for p in paths]
        if not resolved:
            return
        shell.show_in_folder(
            resolved,
            resolved[0].parent,
            open_url=QDesktopServices.openUrl,
            folder=resolved[0].parent,
        )

    @staticmethod
    def _copy_text_entry(text: str, fb: CopiedFeedback) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        fb.trigger()
