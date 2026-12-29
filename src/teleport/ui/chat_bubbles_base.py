"""Hằng số, hàm thuần, thành phần phụ và lớp nền `_Bubble` cho `teleport.ui.chat_bubbles`."""

from __future__ import annotations

import datetime
import math
import ntpath
import os
import weakref
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath

from PySide6.QtCore import (
    QCoreApplication,
    QDate,
    QEvent,
    QMimeData,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTime,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QContextMenuEvent,
    QDrag,
    QFocusEvent,
    QFont,
    QFontMetrics,
    QImage,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QShowEvent,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from teleport.app.transfers import TransferResult
from teleport.core.doc_preview import classify_file_kind
from teleport.ui import chat_motion, icons, offer, shell, texts, theme
from teleport.ui.chat_motion import ThreadMotion, check_fraction, flash_extra, tint_alpha
from teleport.ui.file_preview import file_type_pixmap
from teleport.ui.thumbnails import (
    is_video_thumbnailable,
    is_visual_media,
    paint_file_card_tile,
    paint_video_play_badge,
)
from teleport.ui.transfers_view import BAR_MAX
from teleport.ui.widgets import BubbleEmphasis, ChatBubble, IconButton, bubble_path, safe_tooltip
from teleport.ui.widgets import Direction as Side

SEPARATOR_GAP = 3600.0  # giây; cách bong bóng trước ≥ mức này thì có dòng mốc
CLUSTER_GAP_SECONDS = 120.0  # giây; cùng phía gửi/nhận cách ≤ 2 phút thì dính gần nhau
WIDE_GAP_SECONDS = 900.0  # giây; cách ≥ 15 phút thì tách xa rõ ràng trước mốc 1 giờ
MESSAGE_GAP_TIGHT = 3  # px: hai tin liên tiếp cùng phía gửi gần nhau
MESSAGE_GAP_NORMAL = 12  # px: đổi người gửi hoặc cách 2–15 phút
MESSAGE_GAP_WIDE = 20  # px: cách nhau ≥ 15 phút
MESSAGE_GAP_SEPARATOR = 16  # px: khoảng đệm phía trên dòng mốc thời gian
BUBBLE_MIN_WIDTH = 216  # px
_ICON = 20  # px, icon loại file
_STATUS_ICON = 16  # px, icon trạng thái (pixmap 20 thu vào)
_FOCUS_INSET = 3  # px, vòng tiêu điểm thụt vào trong bong bóng
_MAX_EXPANDED_FILES = 20  # số dòng tên file tối đa khi mở rộng danh sách nhiều file
NOTE_PREVIEW_CHARS = 200  # code point tối đa của dòng xem trước clipboard
_PALETTE_EVENTS = (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange)

_VIDEO = frozenset({"mp4", "mkv", "mov", "avi", "webm", "wmv", "m4v", "flv", "mpg", "mpeg", "3gp", "ts"})
_IMAGE = frozenset(
    {"jpg", "jpeg", "png", "gif", "bmp", "webp", "heic", "heif", "tif", "tiff", "svg", "ico", "raw", "avif"}
)
_AUDIO = frozenset({"mp3", "m4a", "wav", "flac", "aac", "ogg", "opus", "wma", "aiff"})
_ARCHIVE = frozenset({"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "tgz", "zst", "cab"})
# Kết quả bên nhận có nút “Đổi thư mục nhận” (mvp mục 8; spec D4 mục 5.2, 14.13).
_CHANGE_DIR_RESULTS = frozenset(
    {
        TransferResult.REJECTED_NO_SPACE,
        TransferResult.REJECTED_FILE_TOO_LARGE,
        TransferResult.DISK_FAILED,
        TransferResult.RECEIVE_DIR_MISSING,
    }
)


# ---- Hàm thuần --------------------------------------------------------------------------------


def _routed_subfolder(path: Path | None, receive_dir: Path | None, first_name: str | None) -> str | None:
    """Tên thư mục con được phân loại tự động (nếu file đơn lẻ lưu vào thư mục con trong `receive_dir`)."""
    if path is None or receive_dir is None or first_name is None:
        return None
    if "/" in first_name or "\\" in first_name:
        return None
    parent = path.parent
    if not shell.is_within(parent, receive_dir):
        return None
    return os.path.relpath(os.fspath(parent), os.fspath(receive_dir))


def _format_file_list(names: Sequence[str], total_count: int) -> str:
    """Danh sách tên file gọn tối đa `_MAX_EXPANDED_FILES` dòng, phần dư tóm thành câu “… và k file khác”."""
    shown = [texts.file_label(n) for n in names[:_MAX_EXPANDED_FILES]]
    rest = max(0, total_count - len(shown))
    if rest > 0:
        shown.append(QCoreApplication.translate("Chat", "… và %n file khác", None, rest))
    return "\n".join(shown)


def file_icon(names: Sequence[str], file_count: int) -> str:
    """Tên icon theo loại file (chỉ trang trí): nhiều file hay không biết tên → “document”."""
    if file_count > 1 or not names:
        return "document"
    _, dot, ext = names[0].rpartition(".")
    ext = ext.casefold() if dot else ""
    if ext in _VIDEO:
        return "video"
    if ext in _IMAGE:
        return "image"
    if ext in _AUDIO:
        return "music_note_2"
    if ext == "pdf":
        return "document_pdf"
    if ext in _ARCHIVE:
        return "folder_zip"
    return "document"


def needs_separator(prev_at: float | None, at: float) -> bool:
    """Có dòng mốc trước bong bóng ở `at` không: không có bong bóng trước, khác ngày (giờ địa phương),
    hay cách bong bóng trước ≥ `SEPARATOR_GAP` giây. Giờ không đổi được → có mốc."""
    if prev_at is None:
        return True
    try:
        if datetime.datetime.fromtimestamp(prev_at).date() != datetime.datetime.fromtimestamp(at).date():
            return True
    except (OverflowError, OSError, ValueError):
        return True
    return at - prev_at >= SEPARATOR_GAP


def message_gap(
    prev_at: float | None,
    prev_side: Side | None,
    at: float,
    side: Side | None,
) -> int:
    """Khoảng cách dọc (px) phía trên tin nhắn hiện tại dựa vào thời gian gửi và chiều gửi/nhận.

    - Tin đầu tiên trong luồng → 0.
    - Có dòng mốc thời gian (`needs_separator`) → `MESSAGE_GAP_SEPARATOR` (16 px).
    - Cùng phía và gửi sát nhau (≤ `CLUSTER_GAP_SECONDS`) → `MESSAGE_GAP_TIGHT` (3 px).
    - Cách nhau xa (≥ `WIDE_GAP_SECONDS`, hoặc thời gian lùi) → `MESSAGE_GAP_WIDE` (20 px).
    - Còn lại (đổi phía gửi/nhận hoặc cùng phía cách 2–15 phút) → `MESSAGE_GAP_NORMAL` (12 px).
    """
    if prev_at is None:
        return 0
    if needs_separator(prev_at, at):
        return MESSAGE_GAP_SEPARATOR
    dt = at - prev_at
    if dt < 0 or dt >= WIDE_GAP_SECONDS:
        return MESSAGE_GAP_WIDE
    if prev_side is not None and prev_side is side and dt <= CLUSTER_GAP_SECONDS:
        return MESSAGE_GAP_TIGHT
    return MESSAGE_GAP_NORMAL


def separator_text(at: float, now: float) -> str:
    """Chữ dòng mốc (giờ địa phương): “Hôm nay 10:40”, “Hôm qua 21:03”, “28/10 21:03” (cùng năm),
    “28/10/2025 21:03”; ngày sau hôm nay theo hai dạng ngày. Giờ không đổi được → chuỗi rỗng."""
    t = QCoreApplication.translate
    try:
        moment = datetime.datetime.fromtimestamp(at)
        today = datetime.datetime.fromtimestamp(now).date()
        day = moment.date()
        clock = QTime(moment.hour, moment.minute).toString(t("Chat", "HH:mm"))
        if day == today:
            return texts.fill(t("Chat", "Hôm nay {time}"), time=clock)
        if day < today and day == today - datetime.timedelta(days=1):
            return texts.fill(t("Chat", "Hôm qua {time}"), time=clock)
    except (OverflowError, OSError, ValueError):
        return ""
    date = QDate(day.year, day.month, day.day)
    shown = date.toString(t("Chat", "dd/MM") if day.year == today.year else t("Chat", "dd/MM/yyyy"))
    return texts.fill(t("Chat", "{date} {time}"), date=shown, time=clock)


def clock_text(at: float) -> str:
    """Giờ địa phương “HH:mm” của `at`; giờ không đổi được → chuỗi rỗng."""
    try:
        moment = datetime.datetime.fromtimestamp(at)
    except (OverflowError, OSError, ValueError):
        return ""
    return QTime(moment.hour, moment.minute).toString(QCoreApplication.translate("Chat", "HH:mm"))


def full_timestamp_text(at: float) -> str:
    """Mốc thời gian đầy đủ cho tooltip khi di chuột: “07:59 · 20 Tháng 9, 2026”."""
    if at <= 0:
        return ""
    try:
        moment = datetime.datetime.fromtimestamp(at)
    except (OverflowError, OSError, ValueError):
        return ""
    t = QCoreApplication.translate
    clock = QTime(moment.hour, moment.minute).toString(t("Chat", "HH:mm"))
    return texts.fill(
        t("Chat", "{time} · {day} Tháng {month}, {year}"),
        time=clock,
        day=str(moment.day),
        month=str(moment.month),
        year=str(moment.year),
    )


def change_dir_text() -> str:
    """Nút “Đổi thư mục nhận” của bong bóng nhận bị từ chối / lỗi vì ổ đĩa (spec D4 mục 5.2)."""
    return QCoreApplication.translate("Chat", "Đổi thư mục nhận")


def files_text(file_count: int) -> str:
    """“n file” (tiêu đề khi nhiều file hay không biết tên)."""
    return QCoreApplication.translate("Chat", "%n file", None, max(0, file_count))


def _unc_share(path: str) -> str | None:
    r"""Ổ mạng hay thiết bị (đã `normcase`) của `path`; ổ chữ cái `X:` hay không bắt đầu bằng `\\` → None.

    Bỏ tiền tố `\\?\UNC\` (không phân biệt hoa thường) như `transfers_view._drive_label`, và `\\?\`
    khi phía sau là ổ chữ cái; `\\?\` với phần sau khác (`GLOBALROOT\…`, `Volume{…}`) → "" (không bao
    giờ trùng, kể cả khi thư mục nhận cùng dạng). Mọi dạng còn bắt đầu bằng `\\` hay `//` sau chuẩn
    hóa (UNC, `\\.\`) coi là mạng/thiết bị: trả ổ của nó, hay "" khi không tách được ổ (không bao giờ
    trùng thư mục nhận). Chỉ xử lý chuỗi.
    """
    text = path
    if text[:8].lower() in ("\\\\?\\unc\\", "//?/unc/"):
        text = "\\\\" + text[8:]
    elif text[:4] in ("\\\\?\\", "//?/"):
        rest = text[4:]
        if len(rest) >= 2 and rest[1] == ":" and rest[0].isascii() and rest[0].isalpha():
            text = rest
        else:
            # `\\?\GLOBALROOT\…`, `\\?\Volume{…}\…`: không tách được ổ đáng tin → không bao giờ trùng.
            return ""
    if not text.startswith(("\\\\", "//")):
        return None
    return ntpath.normcase(ntpath.splitdrive(text)[0])


def can_open_saved(saved_path: str | None, receive_dir: Path | None) -> bool:
    """“Hiện trong thư mục” của mục lịch sử được không (spec B3 mục 5, 9.12): `saved_path` tuyệt đối; ổ mạng
    hay thiết bị (`_unc_share`) chỉ khi thư mục nhận hiện tại nằm trên cùng ổ đó. Không chạm đĩa."""
    if not saved_path:
        return False
    share = _unc_share(saved_path)
    if share is not None:
        return bool(share) and receive_dir is not None and _unc_share(str(receive_dir)) == share
    if os.name == "nt":
        return ntpath.isabs(saved_path) and bool(ntpath.splitdrive(saved_path)[0])
    return PurePath(saved_path).is_absolute()


# ---- Widget nhỏ -------------------------------------------------------------------------------


def _weak_call(method: Callable[[], float | None]) -> Callable[[], float | None]:
    """Gọi `method` (phương thức gắn đối tượng) qua tham chiếu yếu: đối tượng đã mất → None. Móc vẽ của
    widget con không giữ chặt bong bóng cha."""
    ref = weakref.WeakMethod(method)

    def call() -> float | None:
        bound = ref()
        return None if bound is None else bound()

    return call


def _label(*, wrap: bool = False, caption: bool = False, tone: str | None = None) -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    if wrap:
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    if caption:
        label.setFont(theme.font_for(theme.TextStyle.CAPTION, label.font()))
    if tone is not None:
        label.setProperty(theme.TONE_PROPERTY, tone)
    return label


def _peer_text(object_name: str) -> offer.PeerTextLabel:
    """Nhãn phụ xuống dòng (CAPTION, `tone=muted`) cho chữ máy kia trong panel lời mời."""
    label = offer.PeerTextLabel(wrap=True, object_name=object_name)
    label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    label.setFont(theme.font_for(theme.TextStyle.CAPTION, label.font()))
    label.setProperty(theme.TONE_PROPERTY, "muted")
    return label


def set_tone(label: QLabel, tone: str | None) -> None:
    """Đổi `TONE_PROPERTY` của nhãn (chỉ khi khác) và áp lại stylesheet (dùng chung với `ui.pairing`)."""
    if label.property(theme.TONE_PROPERTY) == tone:
        return
    label.setProperty(theme.TONE_PROPERTY, tone)
    style = label.style()
    style.unpolish(label)
    style.polish(label)


class _ElidedLabel(QLabel):
    """Nhãn một dòng cắt theo bề ngang (mặc định cắt giữa); `full_text()` là chữ đầy đủ (cũng ở
    accessibleName)."""

    def __init__(self, mode: Qt.TextElideMode = Qt.TextElideMode.ElideMiddle) -> None:
        super().__init__()
        self._full = ""
        self._mode = mode
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    def full_text(self) -> str:
        return self._full

    def set_full_text(self, text: str) -> None:
        if text == self._full and self.text():
            return
        self._full = text
        self.setAccessibleName(text)
        self._elide()
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        metrics = QFontMetrics(self.font())
        return QSize(metrics.horizontalAdvance(self._full) + 2, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(40, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        width = max(0, self.width())
        metrics = QFontMetrics(self.font())
        shown = (
            self._full
            if metrics.horizontalAdvance(self._full) <= width
            else (metrics.elidedText(self._full, self._mode, width))
        )
        if shown != self.text():
            self.setText(shown)


class _IconLabel(QLabel):
    """Icon tô màu token (`icons.pixmap`), vẽ lại khi đổi sáng/tối; chỉ trang trí (NoFocus).

    `sweep` (móc vẽ, None mặc định): trả phần đã lộ (0…1); < 1 thì chỉ vẽ phần trái tương ứng của pixmap
    (dấu tích quét lộ, `ui.chat_motion`), None hay ≥ 1 thì vẽ như `QLabel`.
    """

    def __init__(self, size: int) -> None:
        super().__init__()
        self.sweep: Callable[[], float | None] | None = None
        self._size = size
        self._name: str | None = None
        self._file_name: str | None = None
        self._token = "text_muted"
        self.setFixedSize(size, size)
        self.setScaledContents(size != _ICON)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    @property
    def icon_name(self) -> str | None:
        return self._name

    @property
    def file_name(self) -> str | None:
        return self._file_name

    @property
    def token(self) -> str:
        return self._token

    def set_icon(
        self,
        name: str | None,
        token: str = "text_muted",
        *,
        preserve_visibility: bool = False,
        file_name: str | None = None,
    ) -> None:
        if (
            name == self._name
            and file_name == self._file_name
            and token == self._token
            and (name is None or not self.pixmap().isNull())
        ):
            return
        self._name, self._file_name, self._token = name, file_name, token
        self.refresh(preserve_visibility=preserve_visibility)

    def refresh(self, *, preserve_visibility: bool = False) -> None:
        if self._name is None:
            self.clear()
            self.setVisible(False)
            return
        was_hidden = self.isHidden()
        tok = theme.tokens_for(self)
        dpr = float(self.devicePixelRatioF() or 1.0)
        if self._file_name and classify_file_kind(self._file_name) in (
            "word",
            "excel",
            "ppt",
            "pdf",
            "code",
            "text",
        ):
            self.setPixmap(
                file_type_pixmap(
                    self._file_name,
                    size=max(22, self._size),
                    tokens=tok,
                    dpr=dpr,
                    inverted=(self._token == "surface"),
                )
            )
        else:
            color = getattr(tok, self._token)
            self.setPixmap(icons.pixmap(self._name, _ICON, color, dpr))
        if not preserve_visibility or not was_hidden:
            self.setVisible(True)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (*_PALETTE_EVENTS, QEvent.Type.StyleChange, QEvent.Type.DevicePixelRatioChange):
            self.refresh(preserve_visibility=True)

    def paintEvent(self, event: QPaintEvent) -> None:
        fraction = self.sweep() if self.sweep is not None else None
        pixmap = self.pixmap()
        if fraction is None or fraction >= 1.0 or pixmap.isNull():
            super().paintEvent(event)
            return
        rect = self.contentsRect()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.setClipRect(QRectF(0, 0, rect.width() * max(0.0, fraction), rect.height()))
            painter.drawPixmap(rect, pixmap)
        finally:
            painter.end()


class BubbleBar(QProgressBar):
    """Thanh tiến độ mảnh 6 px của bong bóng: rãnh `track`, phần đã chạy `accent_strong`, thang
    `BAR_MAX`; vẫn là `QProgressBar` nên giữ vai trò trợ năng ProgressBar.

    `display_fraction` (móc vẽ, None mặc định): phần vẽ (0…1) của tween tiến độ (`ui.chat_motion`),
    không bao giờ quá `value()`; None thì vẽ theo `value()`.
    """

    HEIGHT = 6

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.display_fraction: Callable[[], float | None] | None = None
        self.shimmer_phase: Callable[[], float | None] | None = None
        self.setRange(0, BAR_MAX)
        self.setValue(0)
        self.setTextVisible(False)
        self.setFixedHeight(self.HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, event: QPaintEvent) -> None:
        span = max(1, self.maximum() - self.minimum())
        real = max(0, self.value() - self.minimum()) / span
        shown = self.display_fraction() if self.display_fraction is not None else None
        shimmer = self.shimmer_phase() if self.shimmer_phase is not None else None
        paint_thin_bar(self, real if shown is None else min(real, shown), shimmer=shimmer)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in _PALETTE_EVENTS:
            self.update()


def paint_thin_bar(
    widget: QWidget,
    fraction: float,
    color: QColor | None = None,
    shimmer: float | None = None,
) -> None:
    """Vẽ thanh mảnh bo tròn trên cả `widget`: rãnh `track`, phần `fraction` (0…1) màu nhấn.

    Dùng chung cho `BubbleBar` và thanh đếm ngược của hộp ghép đôi (`ui.pairing`)."""
    t = theme.tokens_for(widget)
    rect = QRectF(widget.rect())
    radius = rect.height() / 2
    done = rect.width() * min(1.0, max(0.0, fraction))
    fill = color if color is not None else t.accent_strong
    painter = QPainter(widget)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(t.track)
        painter.drawRoundedRect(rect, radius, radius)
        if done > 0:
            filled = QRectF(rect.left(), rect.top(), max(done, rect.height()), rect.height())
            painter.setBrush(fill)
            painter.drawRoundedRect(filled, radius, radius)
            if shimmer is not None and filled.width() > rect.height() * 2:
                clip = QPainterPath()
                clip.addRoundedRect(filled, radius, radius)
                painter.save()
                painter.setClipPath(clip)
                band = max(24.0, rect.width() * 0.25)
                cx = filled.left() - band + (filled.width() + 2 * band) * (shimmer % 1.0)
                grad = QLinearGradient(cx - band / 2, 0.0, cx + band / 2, 0.0)
                edge = QColor(t.surface_raised)
                edge.setAlpha(0)
                mid = QColor(t.surface_raised)
                mid.setAlpha(72)
                grad.setColorAt(0.0, edge)
                grad.setColorAt(0.5, mid)
                grad.setColorAt(1.0, edge)
                painter.setBrush(grad)
                painter.drawRect(filled)
                painter.restore()
    finally:
        painter.end()


THUMB_SINGLE_SIZE = 56
THUMB_SINGLE_WIDTH = 264
THUMB_SINGLE_HEIGHT = 176
THUMB_GRID_SIZE = 120
THUMB_GRID_GAP = 4
THUMB_GRID_MAX_TILES = 8
THUMB_GRID_DEFAULT_MAX_WIDTH = 640


class WrapAnywhereLabel(QLabel):
    """Nhãn `QLabel` giữ `WrapAtWordBoundaryOrAnywhere` kể cả chuỗi dài không dấu cách (URL, mã dài).

    Tự tính `heightForWidth` / `sizeHint` / `minimumSizeHint` theo `QTextDocument` có
    `WrapAtWordBoundaryOrAnywhere` để bong bóng không bị khoảng trắng dọc dư thừa khi xuống dòng.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._hfw_cache: dict[tuple[str, str, int, int], int] = {}
        self._hint_cache: tuple[tuple[str, str, int], QSize] | None = None

    def setText(self, text: str) -> None:
        if text != self.text():
            self._hfw_cache.clear()
            self._hint_cache = None
        super().setText(text)
        self._enforce_wrap()

    def _enforce_wrap(self) -> None:
        for doc in self.findChildren(QTextDocument):
            opt = doc.defaultTextOption()
            if opt.wrapMode() != QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere:
                opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
                doc.setDefaultTextOption(opt)

    def _measure_doc(self, text_width: float) -> QTextDocument:
        doc = QTextDocument()
        doc.setDocumentMargin(0.0)
        doc.setDefaultFont(self.font())
        opt = doc.defaultTextOption()
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(opt)
        if self.textFormat() == Qt.TextFormat.RichText:
            doc.setHtml(self.text())
        else:
            doc.setPlainText(self.text())
        doc.setTextWidth(text_width)
        return doc

    def hasHeightForWidth(self) -> bool:
        return self.wordWrap()

    def heightForWidth(self, width: int) -> int:
        if not self.wordWrap():
            return super().heightForWidth(width)
        m = self.contentsMargins()
        margin = self.margin()
        pad_x = m.left() + m.right() + 2 * margin
        pad_y = m.top() + m.bottom() + 2 * margin
        avail = max(1, width - pad_x)
        key = (self.text(), self.font().key(), int(self.textFormat().value), avail)
        cached = self._hfw_cache.get(key)
        if cached is not None:
            return cached + pad_y
        h = math.ceil(self._measure_doc(float(avail)).size().height())
        res = max(self.fontMetrics().height(), h)
        if len(self._hfw_cache) >= 8:
            self._hfw_cache.clear()
        self._hfw_cache[key] = res
        return res + pad_y

    def sizeHint(self) -> QSize:
        if not self.wordWrap():
            return super().sizeHint()
        m = self.contentsMargins()
        margin = self.margin()
        pad_x = m.left() + m.right() + 2 * margin
        pad_y = m.top() + m.bottom() + 2 * margin
        key = (self.text(), self.font().key(), int(self.textFormat().value))
        if self._hint_cache is not None and self._hint_cache[0] == key:
            sz = self._hint_cache[1]
            return QSize(sz.width() + pad_x, sz.height() + pad_y)
        doc = self._measure_doc(-1.0)
        w = math.ceil(doc.idealWidth())
        h = max(self.fontMetrics().height(), math.ceil(doc.size().height()))
        self._hint_cache = (key, QSize(w, h))
        return QSize(w + pad_x, h + pad_y)

    def minimumSizeHint(self) -> QSize:
        if not self.wordWrap():
            return super().minimumSizeHint()
        m = self.contentsMargins()
        margin = self.margin()
        pad_y = m.top() + m.bottom() + 2 * margin
        return QSize(0, self.fontMetrics().height() + pad_y)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._enforce_wrap()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._hfw_cache.clear()
            self._hint_cache = None
            self._enforce_wrap()


def paint_cover_thumb(
    painter: QPainter,
    rect: QRectF,
    pixmap: QPixmap | None,
    tokens: theme.Tokens,
    *,
    radius: float = 8.0,
    extra_count: int = 0,
    fallback_icon: str = "image",
    fallback_label: str = "",
    is_video: bool = False,
) -> None:
    """Vẽ ảnh thu nhỏ bo góc cắt giữa lấp đầy khung vuông, kèm nút phát video hoặc lớp phủ `+N`."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    painter.fillPath(clip, theme.VIDEO_SURFACE_BG if is_video else tokens.surface)
    if pixmap is not None and not pixmap.isNull():
        painter.save()
        painter.setClipPath(clip)
        dpr = max(1.0, float(pixmap.devicePixelRatioF()))
        pw = float(pixmap.width()) / dpr
        ph = float(pixmap.height()) / dpr
        if pw > 0.0 and ph > 0.0:
            scale = max(rect.width() / pw, rect.height() / ph)
            dw, dh = pw * scale, ph * scale
            dx = rect.x() + (rect.width() - dw) / 2.0
            dy = rect.y() + (rect.height() - dh) / 2.0
            painter.drawPixmap(QRectF(dx, dy, dw, dh), pixmap, QRectF(pixmap.rect()))
        painter.restore()
    elif not is_video:
        ico_sz = 20
        ico_pix = icons.pixmap(fallback_icon, ico_sz, tokens.text_muted)
        ix = rect.x() + (rect.width() - ico_sz) / 2.0
        if fallback_label and rect.height() >= 56.0:
            iy = rect.y() + (rect.height() - ico_sz) / 2.0 - 9.0
            painter.drawPixmap(int(ix), int(iy), ico_pix)
            painter.save()
            painter.setClipPath(clip)
            font = theme.font_for(theme.TextStyle.CAPTION, painter.font())
            painter.setFont(font)
            painter.setPen(tokens.text_muted)
            label_rect = QRectF(rect.x() + 6.0, iy + ico_sz + 4.0, max(8.0, rect.width() - 12.0), 18.0)
            elided = painter.fontMetrics().elidedText(
                fallback_label, Qt.TextElideMode.ElideMiddle, int(label_rect.width())
            )
            painter.drawText(label_rect, int(Qt.AlignmentFlag.AlignCenter), elided)
            painter.restore()
        else:
            iy = rect.y() + (rect.height() - ico_sz) / 2.0
            painter.drawPixmap(int(ix), int(iy), ico_pix)
    if extra_count > 0:
        painter.save()
        painter.setClipPath(clip)
        overlay = theme.tokens(dark=True)
        scrim = QColor(overlay.surface)
        scrim.setAlpha(172)
        painter.fillRect(rect, scrim)
        painter.setPen(overlay.text)
        font = painter.font()
        font.setBold(True)
        font.setPointSizeF(max(11.0, font.pointSizeF() + 2.0))
        painter.setFont(font)
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), f"+{extra_count}")
        painter.restore()
    elif is_video:
        painter.save()
        painter.setClipPath(clip)
        paint_video_play_badge(painter, rect, compact=rect.width() < 150.0)
        painter.restore()
    hairline = QColor(tokens.border)
    hairline.setAlpha(105)
    painter.setPen(QPen(hairline, 1.0))
    painter.drawPath(clip)


def _render_file_card_cache(
    widget: QWidget,
    file_name: str,
    *,
    radius: float,
    extra_count: int = 0,
    subtitle: str = "",
) -> QPixmap:
    w = max(1, widget.width())
    h = max(1, widget.height())
    dpr = max(1.0, float(widget.devicePixelRatioF()))
    out = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    try:
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        paint_file_card_tile(
            painter,
            rect,
            file_name,
            theme.tokens_for(widget),
            radius=radius,
            extra_count=extra_count,
            dpr=dpr,
            subtitle=subtitle,
        )
    finally:
        painter.end()
    return out


def _render_cover_cache(
    widget: QWidget,
    pixmap: QPixmap | None,
    *,
    radius: float,
    extra_count: int = 0,
    is_video: bool = False,
    fallback_label: str = "",
) -> QPixmap:
    """Dựng sẵn pixmap bo góc cắt giữa một lần theo DPR hiện tại để cuộn chat mượt 60 FPS."""
    w = max(1, widget.width())
    h = max(1, widget.height())
    dpr = max(1.0, float(widget.devicePixelRatioF()))
    out = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    try:
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        paint_cover_thumb(
            painter,
            rect,
            pixmap,
            theme.tokens_for(widget),
            radius=radius,
            extra_count=extra_count,
            fallback_label=fallback_label,
            is_video=is_video,
        )
    finally:
        painter.end()
    return out


THUMB_FILE_CARD_WIDTH = 168
THUMB_FILE_CARD_HEIGHT = 132


class _ThumbLabel(QLabel):
    """Nhãn ảnh/video thu nhỏ hoặc thẻ tệp bo góc trong bong bóng; bấm chuột trái để xem/mở nhanh."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cover_pixmap: QPixmap | None = None
        self._is_video = False
        self._fallback_label = ""
        self._file_card_name = ""
        self._file_card_subtitle = ""
        self._rendered_key: tuple[int, int, int, float, int, bool, str, str, str] | None = None
        self._rendered_cache: QPixmap | None = None
        self.setFixedSize(THUMB_SINGLE_WIDTH, THUMB_SINGLE_HEIGHT)

    def is_file_card(self) -> bool:
        return bool(self._file_card_name)

    def set_file_card(self, file_name: str, subtitle: str = "") -> None:
        if file_name != self._file_card_name or subtitle != self._file_card_subtitle:
            self._file_card_name = file_name
            self._file_card_subtitle = subtitle
            if file_name:
                self._cover_pixmap = None
                self._is_video = False
                self._fallback_label = ""
                self.setAccessibleName(f"{file_name} ({subtitle})" if subtitle else file_name)
            else:
                self.setAccessibleName("")
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def set_video(self, is_video: bool) -> None:
        flag = bool(is_video)
        if flag != self._is_video:
            self._is_video = flag
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def set_fallback_label(self, label: str) -> None:
        if label != self._fallback_label:
            self._fallback_label = label
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def setPixmap(self, pixmap: QPixmap | QImage) -> None:
        pix = QPixmap.fromImage(pixmap) if isinstance(pixmap, QImage) else pixmap
        self._cover_pixmap = pix if not pix.isNull() else None
        if self._cover_pixmap is not None:
            self._fallback_label = ""
        self._rendered_key = None
        self._rendered_cache = None
        super().setPixmap(pix)
        self.update()

    def clear(self) -> None:
        self._cover_pixmap = None
        self._is_video = False
        self._fallback_label = ""
        self._file_card_name = ""
        self._file_card_subtitle = ""
        self._rendered_key = None
        self._rendered_cache = None
        super().clear()
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        pix_key = int(self._cover_pixmap.cacheKey()) if self._cover_pixmap is not None else 0
        key = (
            pix_key,
            self.width(),
            self.height(),
            round(float(self.devicePixelRatioF()), 2),
            t.surface.rgb(),
            self._is_video,
            self._fallback_label,
            self._file_card_name,
            self._file_card_subtitle,
        )
        if self._rendered_key != key or self._rendered_cache is None:
            if self._file_card_name and self._cover_pixmap is None:
                self._rendered_cache = _render_file_card_cache(
                    self,
                    self._file_card_name,
                    radius=14.0,
                    subtitle=self._file_card_subtitle,
                )
            else:
                self._rendered_cache = _render_cover_cache(
                    self,
                    self._cover_pixmap,
                    radius=14.0,
                    is_video=self._is_video,
                    fallback_label=self._fallback_label,
                )
            self._rendered_key = key
        painter = QPainter(self)
        try:
            painter.drawPixmap(0, 0, self._rendered_cache)
        finally:
            painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.cursor().shape() == Qt.CursorShape.PointingHandCursor
        ):
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.cursor().shape() == Qt.CursorShape.PointingHandCursor
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class _SpeedSparkline(QWidget):
    """Đồ thị tốc độ nhỏ gọn (24 mẫu gần nhất) trong bong bóng đang truyền."""

    HEIGHT = 24

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("transferSpeedSparkline")
        self.setFixedHeight(self.HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._samples: deque[float] = deque(maxlen=24)
        self.setVisible(False)

    def samples(self) -> tuple[float, ...]:
        return tuple(self._samples)

    def push(self, bytes_per_second: float) -> None:
        self._samples.append(max(0.0, float(bytes_per_second)))
        if len(self._samples) >= 2 and self.isHidden():
            self.setVisible(True)
        if self.isVisible():
            self.update()

    def clear(self) -> None:
        self._samples.clear()
        self.setVisible(False)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if len(self._samples) < 2 or self.width() <= 4 or self.height() <= 4:
            return
        t = theme.tokens_for(self)
        peak = max(self._samples)
        top = 3.0
        bottom = float(self.height() - 2)
        span_y = max(1.0, bottom - top)
        w = float(self.width() - 2)
        n = len(self._samples)
        pts = [
            QPointF(
                1.0 + w * idx / max(1, n - 1),
                bottom - (s / peak) * span_y if peak > 0 else bottom,
            )
            for idx, s in enumerate(self._samples)
        ]
        line = QPainterPath(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(QPointF(pts[-1].x(), bottom))
        area.lineTo(QPointF(pts[0].x(), bottom))
        area.closeSubpath()

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            fill = QColor(t.accent_strong)
            fill.setAlphaF(0.14)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawPath(area)
            painter.setPen(QPen(t.accent_strong, 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(line)
        finally:
            painter.end()


class TimeSeparator(QLabel):
    """Dòng mốc thời gian giữa hai bong bóng: căn giữa, CAPTION, `tone=muted`, không nhận tiêu điểm."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        self.setFont(theme.font_for(theme.TextStyle.CAPTION, self.font()))
        self.setProperty(theme.TONE_PROPERTY, "muted")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWordWrap(True)


# ---- Nền chung của bong bóng ------------------------------------------------------------------


class _ThumbTile(QLabel):
    """Một ô ảnh nhỏ vuông bo góc cắt giữa trong dải ảnh; hỗ trợ lớp phủ `+N` ở ô thứ tư."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedSize(THUMB_GRID_SIZE, THUMB_GRID_SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cover_pixmap: QPixmap | None = None
        self._extra_count = 0
        self._is_video = False
        self._fallback_label = ""
        self._file_card_name = ""
        self._rendered_key: tuple[int, int, int, float, int, int, bool, str, str] | None = None
        self._rendered_cache: QPixmap | None = None

    def has_pixmap(self) -> bool:
        return self._cover_pixmap is not None and not self._cover_pixmap.isNull()

    def is_file_card(self) -> bool:
        return bool(self._file_card_name)

    def has_extra(self) -> bool:
        return self._extra_count > 0

    def set_file_card(self, file_name: str) -> None:
        if file_name != self._file_card_name:
            self._file_card_name = file_name
            self._rendered_key = None
            self._rendered_cache = None
            if file_name:
                self.setToolTip(safe_tooltip(file_name))
            self.update()

    def set_video(self, is_video: bool) -> None:
        flag = bool(is_video)
        if flag != self._is_video:
            self._is_video = flag
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def set_fallback_label(self, label: str) -> None:
        if label != self._fallback_label:
            self._fallback_label = label
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def setPixmap(self, pixmap: QPixmap | QImage) -> None:
        pix = QPixmap.fromImage(pixmap) if isinstance(pixmap, QImage) else pixmap
        new_pix = pix if not pix.isNull() else None
        if (
            new_pix is not None
            and self._cover_pixmap is not None
            and int(new_pix.cacheKey()) == int(self._cover_pixmap.cacheKey())
        ):
            return
        self._cover_pixmap = new_pix
        if self._cover_pixmap is not None:
            self._fallback_label = ""
        self._rendered_key = None
        self._rendered_cache = None
        super().setPixmap(pix)
        self.update()

    def set_extra_count(self, count: int) -> None:
        new_count = max(0, count)
        if new_count != self._extra_count:
            self._extra_count = new_count
            self._rendered_key = None
            self._rendered_cache = None
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        pix_key = int(self._cover_pixmap.cacheKey()) if self._cover_pixmap is not None else 0
        key = (
            pix_key,
            self.width(),
            self.height(),
            round(float(self.devicePixelRatioF()), 2),
            self._extra_count,
            t.surface.rgb(),
            self._is_video,
            self._fallback_label,
            self._file_card_name,
        )
        if self._rendered_key != key or self._rendered_cache is None:
            if self._file_card_name and self._cover_pixmap is None:
                self._rendered_cache = _render_file_card_cache(
                    self,
                    self._file_card_name,
                    radius=12.0,
                    extra_count=self._extra_count,
                )
            else:
                self._rendered_cache = _render_cover_cache(
                    self,
                    self._cover_pixmap,
                    radius=12.0,
                    extra_count=self._extra_count,
                    is_video=self._is_video,
                    fallback_label=self._fallback_label,
                )
            self._rendered_key = key
        painter = QPainter(self)
        try:
            painter.drawPixmap(0, 0, self._rendered_cache)
        finally:
            painter.end()


class _ThumbGrid(QWidget):
    """Dải ghép ảnh theo chiều ngang (tối đa 8 ô, 1–2 hàng cân đối không để trống góc, ô cuối `+N`)."""

    tile_clicked = Signal(Path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("bubbleThumbGrid")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._vbox = QVBoxLayout(self)
        self._vbox.setContentsMargins(0, 0, 0, 0)
        self._vbox.setSpacing(THUMB_GRID_GAP)
        self._row_layouts: list[QHBoxLayout] = []
        self._row_counts_cache: tuple[int, ...] = ()
        self._tiles: list[_ThumbTile] = []
        self._paths: list[Path] = []
        self._path_keys: set[str] = set()
        self._slots: set[int] = set()
        self._total = 0
        self._max_width = THUMB_GRID_DEFAULT_MAX_WIDTH

    def _clear_row_layouts(self) -> None:
        for row in self._row_layouts:
            while row.count():
                row.takeAt(0)
            self._vbox.removeItem(row)
            row.deleteLater()
        self._row_layouts.clear()

    def clear_grid(self) -> None:
        self._clear_row_layouts()
        for tile in self._tiles:
            tile.deleteLater()
        self._tiles.clear()
        self._paths.clear()
        self._path_keys.clear()
        self._slots.clear()
        self._row_counts_cache = ()
        self._total = 0
        self.setVisible(False)

    def has_path(self, path: Path) -> bool:
        return os.path.normcase(os.fspath(path)) in self._path_keys

    def has_slot(self, slot: int) -> bool:
        return slot in self._slots

    def paths(self) -> tuple[Path, ...]:
        return tuple(self._paths)

    def row_counts(self) -> tuple[int, ...]:
        return self._row_counts_cache

    def tile_at_global(self, global_pos: QPoint) -> tuple[Path, int] | None:
        """Trả về `(đường_dẫn, chỉ_số)` của ô ảnh dưới vị trí chuột toàn cục, hoặc None."""
        for idx, tile in enumerate(self._tiles):
            if (
                tile.isVisible()
                and tile.rect().contains(tile.mapFromGlobal(global_pos))
                and idx < len(self._paths)
            ):
                return (self._paths[idx], idx)
        return None

    def set_max_width(self, max_width: int) -> None:
        clamped = max(180, int(max_width))
        if abs(clamped - self._max_width) < 4:
            return
        self._max_width = clamped
        if self._tiles:
            self._relayout_tiles()

    def set_total(self, total: int) -> None:
        self._total = max(0, total)
        self._sync_extra()

    @staticmethod
    def _layout_spec(count: int, cap: int) -> tuple[tuple[int, ...], int, int]:
        """Trả về `(số_ảnh_mỗi_hàng, bề_rộng_lý_tưởng, chiều_cao_mỗi_hàng)` ưu tiên trải ngang."""
        if count <= 1:
            return ((1,), 164, 136)
        if count == 2:
            return ((2,), 332, 136)
        if count == 3:
            return ((3,), 470, 126)
        if count == 4:
            return ((4,), 580, 118)
        if count == 5:
            return ((5,), 626, 108) if cap >= 480 else ((3, 2), 450, 112)
        if count == 6:
            return ((6,), 668, 102) if cap >= 620 else ((3, 3), 470, 116)
        if count == 7:
            return ((4, 3), 580, 114)
        return ((4, 4), 580, 114)

    def _relayout_tiles(self) -> None:
        self._clear_row_layouts()
        count = len(self._tiles)
        if count == 0:
            self._row_counts_cache = ()
            return
        counts, ideal_w, ideal_h = self._layout_spec(count, self._max_width)
        self._row_counts_cache = counts
        total_w = min(ideal_w, max(180, self._max_width))
        scale = (total_w / ideal_w) if ideal_w > 0 else 1.0
        row_h = max(72, round(ideal_h * scale))
        cursor = 0
        for row_len in counts:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(THUMB_GRID_GAP)
            avail = max(row_len * 48, total_w - (row_len - 1) * THUMB_GRID_GAP)
            base_w, rem = divmod(avail, row_len)
            for j in range(row_len):
                tile = self._tiles[cursor]
                cursor += 1
                tile.setFixedSize(base_w + (1 if j < rem else 0), row_h)
                row.addWidget(tile)
            self._row_layouts.append(row)
            self._vbox.addLayout(row)
        self.updateGeometry()
        parent = self.parentWidget()
        if parent is not None:
            parent.updateGeometry()

    def add_placeholder_tile(
        self, path: Path, *, slot: int | None = None, relayout: bool = True
    ) -> _ThumbTile | None:
        """Tạo sẵn ô ảnh chờ theo đúng thứ tự (dùng khi ảnh được nạp bất đồng bộ từ `ThumbnailLoader`)."""
        if len(self._tiles) >= THUMB_GRID_MAX_TILES:
            return None
        key = os.path.normcase(os.fspath(path))
        if slot is not None:
            if slot in self._slots:
                return None
            self._slots.add(slot)
        elif key in self._path_keys:
            return None
        tile = _ThumbTile(self)
        if is_visual_media(path):
            tile.set_video(is_video_thumbnailable(path))
        else:
            tile.set_file_card(path.name)
        tile.clicked.connect(lambda p=path: self.tile_clicked.emit(p))
        self._tiles.append(tile)
        self._paths.append(path)
        self._path_keys.add(key)
        if relayout:
            self._relayout_tiles()
            self._sync_extra()
            self.setVisible(len(self._tiles) >= 2)
        return tile

    def reserve_placeholders(self, paths: Sequence[Path], total: int) -> list[tuple[int, _ThumbTile, Path]]:
        """Dựng hàng loạt toàn bộ ô chờ trong một lần relayout duy nhất để tránh giật khung."""
        self._total = max(0, total)
        created: list[tuple[int, _ThumbTile, Path]] = []
        for idx, img_path in enumerate(paths[:THUMB_GRID_MAX_TILES]):
            if idx in self._slots:
                continue
            tile = self.add_placeholder_tile(img_path, slot=idx, relayout=False)
            if tile is not None:
                created.append((idx, tile, img_path))
        if created:
            self._relayout_tiles()
            self._sync_extra()
            self.setVisible(len(self._tiles) >= 2)
        else:
            self._sync_extra()
        return created

    def slot_has_pixmap(self, slot: int) -> bool:
        return 0 <= slot < len(self._tiles) and (
            self._tiles[slot].has_pixmap() or self._tiles[slot].is_file_card()
        )

    def has_file_cards(self) -> bool:
        return any(tile.is_file_card() for tile in self._tiles)

    def tile_has_extra(self, path: Path) -> bool:
        key = os.path.normcase(os.fspath(path))
        for idx, p in enumerate(self._paths):
            if os.path.normcase(os.fspath(p)) == key and idx < len(self._tiles):
                return self._tiles[idx].has_extra()
        return False

    def mark_slot_failed(self, path: Path, *, slot: int | None = None) -> None:
        if slot is not None and 0 <= slot < len(self._tiles):
            if not self._tiles[slot].has_pixmap():
                self._tiles[slot].set_fallback_label(path.name)
            return
        key = os.path.normcase(os.fspath(path))
        for idx, p in enumerate(self._paths):
            if os.path.normcase(os.fspath(p)) == key and idx < len(self._tiles):
                if not self._tiles[idx].has_pixmap():
                    self._tiles[idx].set_fallback_label(path.name)
                return

    def set_tile_pixmap(self, pixmap: QPixmap, path: Path, *, slot: int | None = None) -> bool:
        """Gán ảnh vào ô đã dựng sẵn (không relayout, không làm nhảy chiều cao bong bóng)."""
        if pixmap.isNull():
            return False
        if slot is not None and 0 <= slot < len(self._tiles):
            self._tiles[slot].setPixmap(pixmap)
            return True
        key = os.path.normcase(os.fspath(path))
        for idx, p in enumerate(self._paths):
            if os.path.normcase(os.fspath(p)) == key and idx < len(self._tiles):
                self._tiles[idx].setPixmap(pixmap)
                return True
        return False

    def add_tile(self, pixmap: QPixmap, path: Path, *, slot: int | None = None) -> None:
        if pixmap.isNull():
            return
        if slot is not None and slot in self._slots:
            self.set_tile_pixmap(pixmap, path, slot=slot)
            return
        if len(self._tiles) >= THUMB_GRID_MAX_TILES:
            return
        tile = self.add_placeholder_tile(path, slot=slot)
        if tile is not None:
            tile.setPixmap(pixmap)

    def _sync_extra(self) -> None:
        shown = len(self._tiles)
        if shown <= 0:
            return
        last_idx = shown - 1
        extra = max(0, self._total - shown)
        for i, tile in enumerate(self._tiles):
            tile.set_extra_count(extra if i == last_idx else 0)


class _Bubble(ChatBubble):
    """Phần chung: dòng 1 (icon, tên, cỡ, chỗ nút), vòng tiêu điểm, vẽ lại chữ khi đổi ngôn ngữ, móc
    vẽ chuyển động (`motion`: `ThreadMotion` của luồng, `ui.chat` gán)."""

    focus_entered = Signal()
    thumbnail_clicked = Signal(Path)
    delete_clicked = Signal()
    delete_item_clicked = Signal(Path, int)
    motion: ThreadMotion | None = None

    def __init__(self, side: Side, parent: QWidget | None, *, at: float) -> None:
        super().__init__(side, parent)
        self.at = at
        self._thumb_path: Path | None = None
        self._has_thumb = False
        self._has_grid_thumb = False
        self._hovered = False
        self._menu_open = False
        self._drag_origin: QPoint | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumWidth(0)
        self.icon_label = _IconLabel(_ICON)
        self.thumb_label = _ThumbLabel(self)
        self.thumb_label.setObjectName("bubbleThumb")
        self.thumb_label.setVisible(False)
        self.thumb_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.clicked.connect(self._on_thumb_clicked)
        self.thumb_grid = _ThumbGrid(self)
        self.thumb_grid.setVisible(False)
        self.thumb_grid.tile_clicked.connect(self.thumbnail_clicked)
        self.title_label = _ElidedLabel()
        title_font = self.title_label.font()
        title_font.setWeight(QFont.Weight.DemiBold)
        self.title_label.setFont(title_font)
        self.size_label = _label(caption=True, tone="muted")
        self.status_icon = _IconLabel(_STATUS_ICON)
        self.status_icon.setVisible(False)
        self.status_icon.sweep = _weak_call(self._check_fraction)
        self.status_label = _label(caption=True)
        status_font = self.status_label.font()
        status_font.setWeight(QFont.Weight.DemiBold)
        self.status_label.setFont(status_font)
        self.detail_label = _label(wrap=True, caption=True, tone="muted")

        self._names_col = QVBoxLayout()
        self._names_col.setContentsMargins(0, 0, 0, 0)
        self._names_col.setSpacing(1)
        self._names_col.addWidget(self.title_label)
        self._names_col.addWidget(self.size_label)
        self._size_inline = False
        self._head_bar = QWidget(self)
        self._head_bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.head = QHBoxLayout(self._head_bar)
        self.head.setContentsMargins(0, 0, 0, 0)
        self.head.setSpacing(theme.SPACING[1])
        self.head.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.head.addLayout(self._names_col, 1)
        self._status_bar = QWidget(self)
        self._status_bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.status_row = QHBoxLayout(self._status_bar)
        self.status_row.setContentsMargins(0, 0, 0, 0)
        self.status_row.setSpacing(theme.SPACING[0])
        self.status_row.addWidget(self.status_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.status_row.addWidget(self.status_label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.status_row.addStretch(1)
        self.body().addWidget(self.thumb_label, 0, Qt.AlignmentFlag.AlignLeft)
        self.body().addWidget(self._head_bar)
        self.body().addWidget(self.thumb_grid, 0, Qt.AlignmentFlag.AlignLeft)

    def _bubble_file_count(self) -> int:
        entry = getattr(self, "entry", None)
        if entry is not None:
            return int(entry.file_count)
        return int(getattr(self, "file_count", 1))

    def _is_single_media_bubble(self) -> bool:
        """True khi bong bóng 1 tệp hiển thị ảnh/video thu nhỏ."""
        return self._has_thumb and self._bubble_file_count() == 1

    def _is_photo_grid_only(self) -> bool:
        """True khi bong bóng nhiều mục hiển thị dạng lưới không viền (thuần ảnh hoặc hỗn hợp có ô tệp)."""
        return self._has_grid_thumb and not self.thumb_grid.isHidden()

    def _is_clean_photo_bubble(self) -> bool:
        """True khi bong bóng chỉ hiển thị ảnh đơn/lưới ảnh thuần (không vẽ khung thẻ bên ngoài)."""
        if not (self._is_single_media_bubble() or self._is_photo_grid_only()):
            return False
        if self.emphasis is not BubbleEmphasis.NONE:
            return False
        if not self._status_bar.isHidden() or not self.detail_label.isHidden():
            return False
        if getattr(self, "_files_expanded", False):
            return False
        if getattr(self, "offer_panel", None) is not None:
            return False
        pbar = getattr(self, "progress_bar", None)
        return not (pbar is not None and not pbar.isHidden())

    def _reset_size_inline(self) -> None:
        """Đưa `size_label` về cột tên và khôi phục lề chuẩn khi bong bóng đổi bố cục (vd. xóa mục)."""
        if self._size_inline:
            self.head.removeWidget(self.size_label)
            self._names_col.addWidget(self.size_label)
            self._size_inline = False
        self.body().setContentsMargins(10, 8, 10, 8)
        self.body().setSpacing(6)

    def _draws_card_frame(self) -> bool:
        return not self._is_clean_photo_bubble()

    def set_available_card_width(self, card_width: int) -> None:
        """Cập nhật bề ngang tối đa cho dải ảnh theo bề rộng thật của hàng chat (không bị cắt)."""
        margins = self.body().contentsMargins()
        inner_w = max(180, int(card_width) - margins.left() - margins.right())
        self.thumb_grid.set_max_width(inner_w)
        if self._has_thumb:
            if self.thumb_label.is_file_card():
                w = min(THUMB_FILE_CARD_WIDTH, inner_w)
                h = THUMB_FILE_CARD_HEIGHT
            else:
                w = min(THUMB_SINGLE_WIDTH, inner_w)
                h = max(100, round(w * THUMB_SINGLE_HEIGHT / THUMB_SINGLE_WIDTH))
            if self.thumb_label.width() != w or self.thumb_label.height() != h:
                self.thumb_label.setFixedSize(w, h)

    def reserve_grid_thumbnails(self, paths: Sequence[Path], total: int) -> None:
        """Dựng sẵn các ô ảnh chờ theo đúng bố cục để không nhảy chiều cao khi ảnh nạp bất đồng bộ."""
        if len(paths) < 2:
            return
        created = self.thumb_grid.reserve_placeholders(paths, total)
        if created or self.thumb_grid.paths():
            self._has_grid_thumb = True
            if self._is_photo_grid_only():
                self._sync_thumb_header()
            elif not self._size_inline and not self.thumb_grid.isHidden():
                self._size_inline = True
                self._names_col.removeWidget(self.size_label)
                self.head.addWidget(
                    self.size_label, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self.body().setContentsMargins(8, 8, 8, 8)

    def add_grid_thumbnail(
        self, pixmap: QPixmap | None, path: Path, total: int, *, slot: int | None = None
    ) -> None:
        """Thêm một ô ảnh vào lưới ghép ảnh; ẩn tiêu đề & khung nếu là nhóm ảnh thuần như 1 ảnh."""
        if pixmap is None or pixmap.isNull():
            self.thumb_grid.mark_slot_failed(path, slot=slot)
            return
        if slot is not None and self.thumb_grid.has_slot(slot):
            self.thumb_grid.set_tile_pixmap(pixmap, path, slot=slot)
            return
        self.thumb_grid.set_total(total)
        self.thumb_grid.add_tile(pixmap, path, slot=slot)
        self._has_grid_thumb = True
        if self._is_photo_grid_only():
            self._sync_thumb_header()
        elif not self._size_inline and not self.thumb_grid.isHidden():
            self._size_inline = True
            self._names_col.removeWidget(self.size_label)
            self.head.addWidget(
                self.size_label, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.body().setContentsMargins(8, 8, 8, 8)

    def _drag_paths(self) -> Sequence[Path]:
        """Danh sách file cục bộ có thể kéo ra ngoài từ bong bóng này (lớp con ghi đè)."""
        return ()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._drag_origin is not None
            and event.buttons() & Qt.MouseButton.LeftButton
            and (event.position().toPoint() - self._drag_origin).manhattanLength()
            >= QApplication.startDragDistance()
        ):
            paths = [p for p in self._drag_paths() if p.exists()]
            self._drag_origin = None
            if paths:
                mime = QMimeData()
                mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
                drag = QDrag(self)
                drag.setMimeData(mime)
                drag.exec(Qt.DropAction.CopyAction)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def _populate_context_menu(self, menu: object) -> None:
        """Lớp con ghi đè để thêm hành động nhanh (Mở file, Hiện trong thư mục, …) vào menu chuột phải."""

    def _can_delete(self) -> bool:
        """Lớp con trả True khi bong bóng đã kết thúc và có thể xóa khỏi lịch sử."""
        return False

    def _delete_label(self) -> str:
        t = QCoreApplication.translate
        if self._has_thumb:
            if self.thumb_label.is_file_card():
                return t("Chat", "Xóa file")
            return t("Chat", "Xóa ảnh")
        if self._is_photo_grid_only() and any(not tile.is_file_card() for tile in self.thumb_grid._tiles):
            return t("Chat", "Xóa nhóm ảnh")
        return t("Chat", "Xóa file")

    def _on_hover_changed(self) -> None:
        """Lớp con ghi đè để bật/tắt nút thao tác khi di chuột vào bong bóng."""

    def enterEvent(self, event: object) -> None:
        if not self._hovered:
            self._hovered = True
            self._on_hover_changed()
        super().enterEvent(event)  # type: ignore[arg-type]

    def leaveEvent(self, event: QEvent) -> None:
        if not self._menu_open and self._hovered:
            self._hovered = False
            self._on_hover_changed()
        super().leaveEvent(event)

    def _on_context_menu_closed(self) -> None:
        self._menu_open = False
        hovered = self.underMouse()
        if hovered != self._hovered:
            self._hovered = hovered
            self._on_hover_changed()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """Menu chuột phải trên bong bóng: xem ảnh, mở/hiện file, Thông số file và Xóa gọn gàng."""
        from PySide6.QtWidgets import QMenu

        t = QCoreApplication.translate
        tok = theme.tokens_for(self)
        menu = QMenu(self)
        menu.setObjectName("transferBubbleContextMenu")
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        theme.style_menu(menu)
        hit_tile = (
            self.thumb_grid.tile_at_global(event.globalPos())
            if self._has_grid_thumb and not self.thumb_grid.isHidden()
            else None
        )
        if hit_tile is not None:
            tile_path, _tile_idx = hit_tile

            def _open_tile(_c: bool = False, p: Path = tile_path) -> None:
                self.thumbnail_clicked.emit(p)

            if is_visual_media(tile_path):
                act_text = t("Chat", "Xem ảnh")
            elif shell.is_safe_to_open(tile_path):
                act_text = t("Chat", "Mở file")
            else:
                act_text = t("Chat", "Hiện trong thư mục")
            menu.addAction(act_text, _open_tile)
        elif self._thumb_path is not None and not self.thumb_label.is_file_card():
            menu.addAction(t("Chat", "Xem ảnh"), self._on_thumb_clicked)
        self._populate_context_menu(menu)
        if menu.actions():
            menu.addSeparator()
        info_act = menu.addAction(t("Chat", "Thông số file…"))
        info_act.triggered.connect(self._show_file_specs)
        if self._can_delete():
            menu.addSeparator()
            if hit_tile is not None and len(self.thumb_grid.paths()) >= 2:
                tile_path, _tile_idx = hit_tile
                del_one = QAction(
                    icons.icon("delete", 20, tok.danger, tok.text_muted),
                    t("Chat", "Xóa ảnh này"),
                    menu,
                )

                def _emit_item(_c: bool = False, p: Path = tile_path) -> None:
                    # Truyền index = -1 để luôn khớp theo đường dẫn thật trong lô (tránh lệch chỉ số lô trộn).
                    self.delete_item_clicked.emit(p, -1)

                del_one.triggered.connect(_emit_item)
                menu.addAction(del_one)
            del_act = QAction(
                icons.icon("delete", 20, tok.danger, tok.text_muted),
                self._delete_label(),
                menu,
            )
            del_act.triggered.connect(self.delete_clicked)
            menu.addAction(del_act)
        self._menu_open = True
        menu.aboutToHide.connect(self._on_context_menu_closed)
        menu.popup(event.globalPos())
        event.accept()

    def _show_file_specs(self) -> None:
        from PySide6.QtWidgets import QDialog, QPushButton

        t = QCoreApplication.translate
        dlg = QDialog(self.window())
        dlg.setObjectName("bubbleSpecsDialog")
        dlg.setWindowTitle(t("Chat", "Thông số file"))
        dlg.setModal(False)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(theme.SPACING[3], theme.SPACING[3], theme.SPACING[3], theme.SPACING[3])
        lay.setSpacing(theme.SPACING[2])
        lines = [f"{t('Chat', 'Tên')}: {self.title_label.full_text()}"]
        if self.size_label.text():
            lines.append(f"{t('Chat', 'Cỡ & giờ')}: {self.size_label.text()}")
        if self._thumb_path is not None:
            lines.append(f"{t('Chat', 'Đường dẫn')}: {self._thumb_path}")
        body = _label(wrap=True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setText("\n".join(lines))
        lay.addWidget(body)
        close_btn = QPushButton(t("Chat", "Đóng"), dlg)
        close_btn.clicked.connect(dlg.close)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)
        dlg.resize(420, 160)
        dlg.show()

    def _sync_media_controls(self, *, in_status_row: bool) -> None:
        """Lớp con (`TransferBubble`) có thể dời nút tạm dừng/hủy vào dòng trạng thái khi ẩn tiêu đề."""
        del in_status_row

    def _sync_thumb_header(self) -> None:
        """Ẩn icon, tên file, cỡ và thu viền sát ảnh cho bong bóng ảnh đơn hoặc nhóm ảnh thuần."""
        if self._is_single_media_bubble() or self._is_photo_grid_only():
            self._head_bar.setVisible(False)
            self.icon_label.setVisible(False)
            self.title_label.setVisible(False)
            self.size_label.setVisible(False)
            self._sync_media_controls(in_status_row=True)
            # Khi lượt truyền ảnh đã xong không lỗi, ẩn luôn dòng phụ (đổi tên / tiết kiệm delta)
            # để giữ khung ảnh sạch không viền; thông tin đầy đủ vẫn ở tooltip & Thông số file.
            if self._status_bar.isHidden() and self.emphasis is BubbleEmphasis.NONE:
                self.detail_label.setVisible(False)
            if self._is_clean_photo_bubble():
                self.body().setContentsMargins(0, 0, 0, 0)
                self.body().setSpacing(0)
                self.detail_label.setMaximumWidth(16777215)
            else:
                self.body().setContentsMargins(6, 6, 6, 6)
                self.body().setSpacing(4)
                media_w = (
                    self.thumb_grid.width()
                    if self._is_photo_grid_only() and self.thumb_grid.width() > 0
                    else self.thumb_label.width()
                )
                self.detail_label.setMaximumWidth(max(THUMB_SINGLE_WIDTH, media_w))
        else:
            self._head_bar.setVisible(True)
            self.icon_label.setVisible(True)
            self.title_label.setVisible(True)
            self.size_label.setVisible(True)
            self._sync_media_controls(in_status_row=False)
            self.detail_label.setMaximumWidth(16777215)
            if self._size_inline:
                self.body().setContentsMargins(8, 8, 8, 8)
            else:
                self.body().setContentsMargins(10, 8, 10, 8)
            self.body().setSpacing(6)
        self.update()

    def set_file_card(self, path: Path | None, file_name: str, subtitle: str = "") -> None:
        """Hiển thị thẻ tệp đơn lẻ bo góc đồng bộ với ô tệp trong lưới hỗn hợp."""
        self._thumb_path = path
        self._has_thumb = True
        self.thumb_label.set_file_card(file_name, subtitle)
        if (
            self.thumb_label.width() != THUMB_FILE_CARD_WIDTH
            or self.thumb_label.height() != THUMB_FILE_CARD_HEIGHT
        ):
            self.thumb_label.setFixedSize(THUMB_FILE_CARD_WIDTH, THUMB_FILE_CARD_HEIGHT)
        self.thumb_label.setCursor(
            Qt.CursorShape.PointingHandCursor if path is not None else Qt.CursorShape.ArrowCursor
        )
        self.thumb_label.setVisible(True)
        self._sync_thumb_header()

    def reserve_thumbnail(self, path: Path) -> None:
        """Giữ sẵn khung ảnh/video chờ trước khi nạp bất đồng bộ để tránh nhảy chiều cao tin nhắn."""
        if self._has_thumb and not self.thumb_label.is_file_card():
            return
        self._thumb_path = path
        self._has_thumb = True
        self.thumb_label.set_file_card("")
        self.thumb_label.setFixedSize(THUMB_SINGLE_WIDTH, THUMB_SINGLE_HEIGHT)
        self.thumb_label.set_video(is_video_thumbnailable(path))
        self.thumb_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.thumb_label.setVisible(True)
        self._sync_thumb_header()

    def set_thumbnail(self, pixmap: QPixmap | None, path: Path | None = None) -> None:
        """Hiện ảnh/video thu nhỏ ở đầu bong bóng khi có pixmap hợp lệ, ngược lại giữ icon loại file."""
        valid = pixmap is not None and not pixmap.isNull()
        if valid and pixmap is not None:
            self._thumb_path = path
            self._has_thumb = True
            self.thumb_label.set_file_card("")
            self.thumb_label.setFixedSize(THUMB_SINGLE_WIDTH, THUMB_SINGLE_HEIGHT)
            self.thumb_label.set_video(is_video_thumbnailable(path))
            self.thumb_label.setPixmap(pixmap)
            self.thumb_label.setCursor(
                Qt.CursorShape.PointingHandCursor if path is not None else Qt.CursorShape.ArrowCursor
            )
            self.thumb_label.setVisible(True)
            self._sync_thumb_header()
        else:
            self._thumb_path = None
            self._has_thumb = False
            self.thumb_label.clear()
            self.thumb_label.setCursor(Qt.CursorShape.ArrowCursor)
            self.thumb_label.setVisible(False)
            self.icon_label.setVisible(True)
            self._sync_thumb_header()

    def _on_thumb_clicked(self) -> None:
        if self._thumb_path is not None:
            self.thumbnail_clicked.emit(self._thumb_path)

    def searchable_text(self) -> str:
        """Chuỗi chữ thường để lọc tìm nhanh trong luồng chat."""
        parts = (self.title_label.full_text(), self.status_label.text(), self.detail_label.text())
        return " ".join(p for p in parts if p).casefold()

    def focus_buttons(self) -> list[QWidget]:
        """Các nút của bong bóng đang hiện và bật, theo thứ tự Tab."""
        return []

    def _render(self) -> None:
        """Dựng lại mọi chữ (lớp con)."""

    # -- Móc vẽ chuyển động (đọc `motion.state(self)` lúc vẽ) ------------------------------------

    def motion_paint(self) -> tuple[QColor | None, float]:
        motion = self.motion
        st = None if motion is None else motion.state(self)
        if st is None:
            return None, 0.0
        now = chat_motion._now()
        tint: QColor | None = None
        if st.done_at is not None:
            alpha = chat_motion.TINT_MAX * tint_alpha(now - st.done_at)
            if alpha > 0:
                tint = QColor(theme.tokens_for(self).success)
                tint.setAlphaF(min(1.0, alpha))
        extra = 0.0 if st.flash_at is None else flash_extra(now - st.flash_at)
        return tint, extra

    def _check_fraction(self) -> float | None:
        motion = self.motion
        st = None if motion is None else motion.state(self)
        if st is None or st.done_at is None:
            return None
        return check_fraction(chat_motion._now() - st.done_at)

    def _is_warm_mono_out(self) -> bool:
        return (
            self.direction is Side.OUT
            and self.emphasis is not BubbleEmphasis.DANGER
            and theme.is_dark_palette(QApplication.palette())
            and theme.current_accent() == "graphite"
        )

    def _bubble_fill(self, t: theme.Tokens) -> QColor:
        if self._is_warm_mono_out():
            return t.text
        return super()._bubble_fill(t)

    def _sync_warm_mono_palette(self) -> None:
        warm = self._is_warm_mono_out()
        labels: list[QLabel] = [self.title_label, self.size_label, self.status_label, self.detail_label]
        files_lbl = getattr(self, "files_list_label", None)
        if isinstance(files_lbl, QLabel):
            labels.append(files_lbl)
        if warm:
            self.title_label.setProperty("onLightOut", "true")
            self.size_label.setProperty("onLightOut", "muted")
            for lbl in labels[2:]:
                tone = lbl.property(theme.TONE_PROPERTY)
                if tone in ("danger", "success", "accent"):
                    lbl.setProperty("onLightOut", str(tone))
                elif tone == "muted":
                    lbl.setProperty("onLightOut", "muted")
                else:
                    lbl.setProperty("onLightOut", "true")
            if self.icon_label.icon_name is not None:
                self.icon_label.set_icon(
                    self.icon_label.icon_name,
                    "surface",
                    preserve_visibility=True,
                    file_name=self.icon_label.file_name,
                )
        else:
            for lbl in labels:
                lbl.setProperty("onLightOut", None)
            if self.icon_label.icon_name is not None and self.icon_label.token == "surface":
                self.icon_label.set_icon(
                    self.icon_label.icon_name,
                    "text_muted",
                    preserve_visibility=True,
                    file_name=self.icon_label.file_name,
                )
        if self._is_single_media_bubble() or self._is_photo_grid_only():
            self.icon_label.setVisible(False)
        t = theme.tokens_for(self)
        icon_fg = t.surface if warm else None
        for btn_name in ("pause_button", "cancel_button"):
            btn = getattr(self, btn_name, None)
            if isinstance(btn, IconButton):
                btn.set_icon_color(icon_fg)
        for lbl in labels:
            st = lbl.style()
            st.unpolish(lbl)
            st.polish(lbl)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self._render()
        elif event.type() in (*_PALETTE_EVENTS, QEvent.Type.StyleChange) and hasattr(self, "title_label"):
            self._sync_warm_mono_palette()
            self.update()

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.update()
        self.focus_entered.emit()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if not self._draws_card_frame() or not theme.shows_focus_ring(self):
            return
        dark = theme.is_dark_palette(QApplication.palette())
        inset = _FOCUS_INSET
        path = bubble_path(self.bubble_rect().adjusted(inset, inset, -inset, -inset), self.direction)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.focus_ring_color(dark), 2))
            painter.drawPath(path)
        finally:
            painter.end()


class _BubbleIconAction(QPushButton):
    """Nút thao tác hình tròn (`28×28`) đặt gọn bên cạnh bong bóng trong `BubbleRow`.

    Vẫn là `QPushButton` giữ nguyên `.text()` và `accessibleName()` cho trình đọc màn hình;
    di chuột hiện chú giải đầy đủ để không chiếm diện tích bên trong bong bóng.
    """

    def __init__(self, icon_name: str, parent: QWidget | None = None, *, danger: bool = False) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._danger = danger
        self._hovered = False
        self.setAutoDefault(False)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(28, 28)
        self.setVisible(False)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_icon_name(self, icon_name: str) -> None:
        if icon_name != self._icon_name:
            self._icon_name = icon_name
            self.update()

    def setText(self, text: str) -> None:
        super().setText(text)
        from teleport.ui.widgets import safe_tooltip

        self.setToolTip(safe_tooltip(text) if text else "")

    def sizeHint(self) -> QSize:
        return QSize(28, 28)

    def minimumSizeHint(self) -> QSize:
        return QSize(28, 28)

    def enterEvent(self, event: object) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)  # type: ignore[arg-type]

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        t = theme.tokens_for(self)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.isDown():
                bg, border_col = t.border, t.border_strong
            elif self._hovered:
                bg, border_col = t.selected, t.border_strong
            else:
                bg, border_col = t.surface_raised, t.border
            painter.setBrush(bg)
            painter.setPen(QPen(border_col, 1.0))
            painter.drawEllipse(rect)
            if theme.shows_focus_ring(self):
                dark = theme.is_dark_palette(QApplication.palette())
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(theme.focus_ring_color(dark), 1.5))
                painter.drawEllipse(rect.adjusted(1.0, 1.0, -1.0, -1.0))
            active_color = t.danger if self._danger else t.accent_text
            color = active_color if (self._hovered or self.isDown()) else t.text_muted
            pix = icons.pixmap(self._icon_name, _ICON, color, self.devicePixelRatioF())
            target = QRectF((self.width() - 16) / 2.0, (self.height() - 16) / 2.0, 16.0, 16.0)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(target, pix, QRectF(pix.rect()))
        finally:
            painter.end()


def _icon_action(icon_name: str, parent: QWidget, *, danger: bool = False) -> _BubbleIconAction:
    return _BubbleIconAction(icon_name, parent, danger=danger)


def _button(parent: QWidget, *, accent: bool = False) -> QPushButton:
    button = QPushButton(parent)
    button.setAutoDefault(False)
    button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # Tab do `ui.chat` (roving tabindex)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFont(theme.font_for(theme.TextStyle.CAPTION, button.font()))
    button.setVisible(False)
    button.setProperty("bubbleLink", True)
    if accent:
        button.setProperty("bubbleLinkAccent", True)
    return button


@dataclass(frozen=True)
class BubbleContext:
    """Những gì bong bóng cần từ luồng để dựng chữ: tên máy kia (đã qua `peer_label`), có kết nối điều
    khiển không, thư mục nhận (câu lỗi ghi đĩa)."""

    peer: str
    connected: bool = True
    receive_dir: Path | None = None
