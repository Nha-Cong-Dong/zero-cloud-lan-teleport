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
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from teleport.app.transfers import TransferResult
from teleport.ui import chat_motion, icons, offer, shell, texts, theme
from teleport.ui.chat_motion import ThreadMotion, check_fraction, flash_extra, tint_alpha
from teleport.ui.transfers_view import BAR_MAX
from teleport.ui.widgets import BubbleEmphasis, ChatBubble, IconButton, bubble_path
from teleport.ui.widgets import Direction as Side

SEPARATOR_GAP = 3600.0  # giây; cách bong bóng trước ≥ mức này thì có dòng mốc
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
        self._token = "text_muted"
        self.setFixedSize(size, size)
        self.setScaledContents(size != _ICON)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    @property
    def icon_name(self) -> str | None:
        return self._name

    @property
    def token(self) -> str:
        return self._token

    def set_icon(
        self,
        name: str | None,
        token: str = "text_muted",
        *,
        preserve_visibility: bool = False,
    ) -> None:
        if name == self._name and token == self._token and (name is None or not self.pixmap().isNull()):
            return
        self._name, self._token = name, token
        self.refresh(preserve_visibility=preserve_visibility)

    def refresh(self, *, preserve_visibility: bool = False) -> None:
        if self._name is None:
            self.clear()
            self.setVisible(False)
            return
        was_hidden = self.isHidden()
        color = getattr(theme.tokens_for(self), self._token)
        self.setPixmap(icons.pixmap(self._name, _ICON, color, self.devicePixelRatioF()))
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
THUMB_SINGLE_WIDTH = 196
THUMB_SINGLE_HEIGHT = 136
THUMB_GRID_SIZE = 94


class WrapAnywhereLabel(QLabel):
    """Nhãn `QLabel` giữ `WrapAtWordBoundaryOrAnywhere` kể cả chuỗi dài không dấu cách (URL, mã dài).

    Tự tính `heightForWidth` / `sizeHint` / `minimumSizeHint` theo `QTextDocument` có
    `WrapAtWordBoundaryOrAnywhere` để bong bóng không bị khoảng trắng dọc dư thừa khi xuống dòng.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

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
        self._enforce_wrap()
        if not self.wordWrap():
            return super().heightForWidth(width)
        m = self.contentsMargins()
        margin = self.margin()
        pad_x = m.left() + m.right() + 2 * margin
        pad_y = m.top() + m.bottom() + 2 * margin
        avail = max(1, width - pad_x)
        h = math.ceil(self._measure_doc(float(avail)).size().height())
        return max(self.fontMetrics().height(), h) + pad_y

    def sizeHint(self) -> QSize:
        self._enforce_wrap()
        if not self.wordWrap():
            return super().sizeHint()
        m = self.contentsMargins()
        margin = self.margin()
        pad_x = m.left() + m.right() + 2 * margin
        pad_y = m.top() + m.bottom() + 2 * margin
        doc = self._measure_doc(-1.0)
        w = math.ceil(doc.idealWidth()) + pad_x
        h = max(self.fontMetrics().height(), math.ceil(doc.size().height())) + pad_y
        return QSize(w, h)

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

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._enforce_wrap()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        self._enforce_wrap()

    def paintEvent(self, event: QPaintEvent) -> None:
        self._enforce_wrap()
        super().paintEvent(event)


def paint_cover_thumb(
    painter: QPainter,
    rect: QRectF,
    pixmap: QPixmap | None,
    tokens: theme.Tokens,
    *,
    radius: float = 8.0,
    extra_count: int = 0,
    fallback_icon: str = "document",
) -> None:
    """Vẽ ảnh thu nhỏ bo góc cắt giữa lấp đầy khung vuông, kèm lớp phủ `+N` khi cần."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    painter.fillPath(clip, tokens.surface)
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
    else:
        ico_sz = 20
        ico_pix = icons.pixmap(fallback_icon, ico_sz, tokens.text_muted)
        ix = rect.x() + (rect.width() - ico_sz) / 2.0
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
    painter.setPen(QPen(tokens.border, 1.0))
    painter.drawPath(clip)


class _ThumbLabel(QLabel):
    """Nhãn ảnh thu nhỏ vuông bo góc cắt giữa trong bong bóng; bấm chuột trái để xem nhanh."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cover_pixmap: QPixmap | None = None
        self.setFixedSize(THUMB_SINGLE_WIDTH, THUMB_SINGLE_HEIGHT)

    def setPixmap(self, pixmap: QPixmap | QImage) -> None:
        pix = QPixmap.fromImage(pixmap) if isinstance(pixmap, QImage) else pixmap
        self._cover_pixmap = pix if not pix.isNull() else None
        super().setPixmap(pix)
        self.update()

    def clear(self) -> None:
        self._cover_pixmap = None
        super().clear()
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            paint_cover_thumb(painter, rect, self._cover_pixmap, theme.tokens_for(self), radius=10.0)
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

    def setPixmap(self, pixmap: QPixmap | QImage) -> None:
        pix = QPixmap.fromImage(pixmap) if isinstance(pixmap, QImage) else pixmap
        self._cover_pixmap = pix if not pix.isNull() else None
        super().setPixmap(pix)
        self.update()

    def set_extra_count(self, count: int) -> None:
        self._extra_count = max(0, count)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            paint_cover_thumb(
                painter,
                rect,
                self._cover_pixmap,
                theme.tokens_for(self),
                radius=8.0,
                extra_count=self._extra_count,
            )
        finally:
            painter.end()


class _ThumbGrid(QWidget):
    """Lưới ảnh thu nhỏ 2×2 (`84×84` mỗi ô, tối đa 4 ô, ô thứ 4 phủ `+N`) cho lượt nhiều ảnh."""

    tile_clicked = Signal(Path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("bubbleThumbGrid")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 2, 0, 0)
        self._grid.setSpacing(6)
        self._tiles: list[_ThumbTile] = []
        self._paths: list[Path] = []
        self._path_keys: set[str] = set()
        self._total = 0

    def clear_grid(self) -> None:
        for tile in self._tiles:
            self._grid.removeWidget(tile)
            tile.deleteLater()
        self._tiles.clear()
        self._paths.clear()
        self._path_keys.clear()
        self._total = 0
        self.setVisible(False)

    def has_path(self, path: Path) -> bool:
        return os.path.normcase(os.fspath(path)) in self._path_keys

    def set_total(self, total: int) -> None:
        self._total = max(0, total)
        self._sync_extra()

    def add_tile(self, pixmap: QPixmap, path: Path) -> None:
        key = os.path.normcase(os.fspath(path))
        if key in self._path_keys or len(self._tiles) >= 4 or pixmap.isNull():
            return
        idx = len(self._tiles)
        tile = _ThumbTile(self)
        tile.setPixmap(pixmap)
        tile.clicked.connect(lambda p=path: self.tile_clicked.emit(p))
        self._grid.addWidget(tile, idx // 2, idx % 2)
        self._tiles.append(tile)
        self._paths.append(path)
        self._path_keys.add(key)
        self._sync_extra()
        self.setVisible(len(self._tiles) >= 2)

    def _sync_extra(self) -> None:
        for i, tile in enumerate(self._tiles):
            tile.set_extra_count(max(0, self._total - 4) if i == 3 else 0)


class _Bubble(ChatBubble):
    """Phần chung: dòng 1 (icon, tên, cỡ, chỗ nút), vòng tiêu điểm, vẽ lại chữ khi đổi ngôn ngữ, móc
    vẽ chuyển động (`motion`: `ThreadMotion` của luồng, `ui.chat` gán)."""

    focus_entered = Signal()
    thumbnail_clicked = Signal(Path)
    motion: ThreadMotion | None = None

    def __init__(self, side: Side, parent: QWidget | None, *, at: float) -> None:
        super().__init__(side, parent)
        self.at = at
        self._thumb_path: Path | None = None
        self._has_thumb = False
        self._drag_origin: QPoint | None = None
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
        self.head = QHBoxLayout()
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
        self.body().addLayout(self.head)
        self.body().addWidget(self.thumb_grid, 0, Qt.AlignmentFlag.AlignLeft)

    def add_grid_thumbnail(self, pixmap: QPixmap | None, path: Path, total: int) -> None:
        """Thêm một ô ảnh vào lưới 2×2 (lượt nhiều ảnh) và gom cỡ lên cùng dòng đầu cho gọn."""
        if pixmap is None or pixmap.isNull():
            return
        self.thumb_grid.set_total(total)
        self.thumb_grid.add_tile(pixmap, path)
        if not self._size_inline and not self.thumb_grid.isHidden():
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

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """Menu chuột phải trên bong bóng: xem ảnh, mở/hiện file và Thông số file gọn gàng."""
        from PySide6.QtWidgets import QMenu

        t = QCoreApplication.translate
        menu = QMenu(self)
        theme.style_menu(menu)
        if self._thumb_path is not None:
            menu.addAction(t("Chat", "Xem ảnh"), self._on_thumb_clicked)
        self._populate_context_menu(menu)
        if menu.actions():
            menu.addSeparator()
        info_act = menu.addAction(t("Chat", "Thông số file…"))
        info_act.triggered.connect(self._show_file_specs)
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

    def _sync_thumb_header(self) -> None:
        """Khi bong bóng ảnh đơn có xem trước: ẩn icon, tên file, cỡ và thu viền sát khung ảnh."""
        if self._has_thumb:
            self.icon_label.setVisible(False)
            self.title_label.setVisible(False)
            self.size_label.setVisible(False)
            self.body().setContentsMargins(4, 4, 4, 4)
            self.body().setSpacing(0)
        else:
            self.title_label.setVisible(True)
            self.size_label.setVisible(True)
            self.body().setContentsMargins(10, 8, 10, 8)
            self.body().setSpacing(6)

    def set_thumbnail(self, pixmap: QPixmap | None, path: Path | None = None) -> None:
        """Hiện ảnh thu nhỏ ở đầu bong bóng khi có pixmap hợp lệ, ngược lại giữ icon loại file."""
        valid = pixmap is not None and not pixmap.isNull()
        if valid and pixmap is not None:
            self._thumb_path = path
            self._has_thumb = True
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
                self.icon_label.set_icon(self.icon_label.icon_name, "surface", preserve_visibility=True)
        else:
            for lbl in labels:
                lbl.setProperty("onLightOut", None)
            if self.icon_label.icon_name is not None and self.icon_label.token == "surface":
                self.icon_label.set_icon(self.icon_label.icon_name, "text_muted", preserve_visibility=True)
        if self._has_thumb:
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
        if not theme.shows_focus_ring(self):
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

    def __init__(self, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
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
            color = t.accent_text if (self._hovered or self.isDown()) else t.text_muted
            pix = icons.pixmap(self._icon_name, _ICON, color, self.devicePixelRatioF())
            target = QRectF((self.width() - 16) / 2.0, (self.height() - 16) / 2.0, 16.0, 16.0)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(target, pix, QRectF(pix.rect()))
        finally:
            painter.end()


def _icon_action(icon_name: str, parent: QWidget) -> _BubbleIconAction:
    return _BubbleIconAction(icon_name, parent)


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
