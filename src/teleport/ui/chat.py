"""Luồng chat theo máy ở khung phải cửa sổ chính (spec B3; mvp F4, F5, mục 7.1, mục 8, N12).

`ChatView` (objectName `chatView`) thay danh sách lượt truyền cũ: `ui.transfers.TransfersController`
dựng nó, đặt vào `MainWindow.transfers_area`. Từ trên xuống: `info_bar` (thông báo chung:
`widgets.InfoBar`, ẩn khi không có), `header` (`ChatHeader`: avatar, tên máy font điểm nhấn, dòng
“Trực tuyến · Windows · 192.168.1.20” / “Ngoại tuyến · Windows” / nhãn lỗi kết nối ngắn của B2; theo
model thiết bị dùng chung `devices`), `threads` (`QStackedWidget`: `placeholder` khi chưa chọn máy,
`empty_state` khi luồng rỗng, hay `ChatThread` của máy đang chọn), nút “↓ Mới” (`new_button`), và
`composer` (`ChatComposer`: nút “Gửi file”, câu “hoặc kéo file vào đây” hay câu máy ngoại tuyến).

**Luồng** (`ChatThread`, mỗi máy một luồng, dựng lười khi có bong bóng đầu tiên hay khi được mở):
`QScrollArea` không thanh cuộn ngang; mỗi bong bóng (`ui.chat_bubbles`) nằm trong một `BubbleRow`
(gửi đi sát phải, nhận vào sát trái), xếp theo `at` (lượt của phiên: `max(_wall_now(), at của bong
bóng phiên cuối)` lúc thấy lần đầu, nên đồng hồ lùi không chèn vào giữa; lịch sử:
`finished_at.timestamp()`), tìm nhị phân, bằng nhau đứng sau. Dòng mốc `TimeSeparator` trước bong bóng
i khi `needs_separator(at[i-1], at[i])`; chèn/gỡ ở giữa thì tính lại mốc của i và i+1; chữ mốc tính lại
khi luồng hiện và khi thêm bong bóng (không hẹn giờ qua nửa đêm). Không có mốc sự kiện. Trần
`MAX_THREAD_BUBBLES` bong bóng mỗi luồng: vượt thì gỡ bong bóng **đã kết thúc** cũ nhất, không bao giờ
gỡ lượt đang chạy.

**Cuộn**: `pinned` = thanh cuộn ở cuối (trong `PIN_SLACK` px), cập nhật ở `valueChanged`; khoảng cuộn
đổi mà đang `pinned` thì kéo xuống cuối. Bong bóng **mới của phiên** (và bong bóng tạm) chèn cuối:
không `pinned` thì đếm “lượt mới” và hiện `new_button` (“↓ Mới”, tên trợ năng “Có n lượt mới. Bấm để
cuộn xuống cuối”); bấm hay tự cuộn tới cuối thì ẩn. Bong bóng đang được đếm mà bị gỡ thì bớt đếm, nên
bong bóng tạm rồi bong bóng thật của một lần gửi chỉ là một lượt mới. Nhịp tiến độ và nạp lịch sử
không bật nút. Mở luồng thì `pinned`.

**Định tuyến**: `handle(update)` theo `key.device_id` tới luồng của máy đó (luồng không được chọn vẫn
cập nhật widget); luật theo từng lượt nằm ở `chat_bubbles.TransferBubble`, luật theo máy
(`DataUnreachable`, `set_connected`) chạy trên các bong bóng của máy đó. Mỗi `TransferProgress` tra
dict O(1), không dựng widget, không phát `content_changed`. API cũ của danh sách lượt truyền giữ
nguyên: `handle`, `load_snapshot`, `remove`, `clear`, `rows` (bong bóng của phiên ở mọi luồng, cũ
trước), `row` (chỉ bong bóng của phiên: `ui.transfers` dựa vào `row(key) is None`), `has_content`
(thông báo đang hiện hay đang chọn một máy), `active_count` (mọi luồng), `show_notice` (kèm `level`),
`hide_notice`, `notice_text` (“” khi không có), `notice_action_text`, `set_device_names`,
`set_connected`, `set_receive_dir`, `cancel_requested`, `change_receive_dir_requested` (nút “Đổi thư
mục nhận” của bong bóng nhận, spec D4 mục 5.2; `ui.app` mở hộp chọn như “Đổi…”), `content_changed`
(gộp: phát một lần mỗi lời gọi ngoài cùng có thay đổi cấu trúc: thêm/gỡ bong bóng kể cả lịch sử và
bong bóng tạm, lượt kết thúc, thông báo, đổi máy). Chữ của `show_notice` là `texts.Text`: đổi ngôn ngữ
thì câu dựng bằng hàm được dịch lại, câu dịch sẵn thì thông báo bị ẩn (không còn câu của ngôn ngữ cũ).

**Lời mời nhận file** (spec B4 mục 3.5): `set_offer_book(book)` nối `ui.offer.OfferBook`. `added` →
`_ensure` bong bóng của key rồi `TransferBubble.set_offer` (panel Nhận / Từ chối, viền ATTENTION, ẩn
✕); `changed` / `removed` chỉ cập nhật bong bóng đã có (không có thì bỏ qua, nên `book.clear()` trước
`clear()` không dựng lại bong bóng). Thêm/gỡ panel phát `content_changed`. Panel phát ý định qua
`offer_answer_requested(key, accept)`, `offer_always_toggled(key, on)` và
`change_receive_dir_requested()`; quyết định do book chốt. `cancel_requested` không bao giờ phát cho
bong bóng đang có panel. Lời mời mới ở luồng đang mở (khi `ChatView` đang hiện) phát `QAccessible`
Alert trên bong bóng, không cướp tiêu điểm. Luồng không được mở vẫn có panel. `set_receive_dir` /
`set_receive_dir_pending` cập nhật dòng “Lưu vào” của các panel. `is_pinned(id)`: luồng của máy đó
đang ở cuối (chưa dựng → True), cho `ui.transfers` quyết định có bật hộp hỏi không.

**Gửi**: nút “Gửi file” và phím Chọn file (`_pick_action`, `QAction` `WindowShortcut` trên `ChatView`
từ `ui.shortcuts`, chỉ bật khi có máy được chọn; widget ẩn thì không chạy) phát
`pick_files_requested(id)`. Thả file vào bất cứ đâu trong `ChatView` (luồng, màn rỗng, thanh dưới):
chỉ URL file cục bộ (`send.local_paths`, không `stat`), đang kéo thì `ui.drop_overlay.DropOverlay`
(viền nét đứt 2 px `accent_strong`, “Thả để gửi n file tới X”, mờ dần, spec G5); thả → `drop_paths`:
`send_files_requested(id, paths)`, chưa chọn máy → `drop_hint_requested(radar.drop_hint_text())`;
phòng hờ: máy có trong model mà `radar.can_receive_files` sai thì bỏ qua (trả False). `preview_drop(n)`
đi cùng đường (ảnh chụp, test). Máy ngoại tuyến vẫn gửi được (lượt chờ kết nối, mvp mục 8); thanh
dưới đổi câu gợi ý thành câu ngoại tuyến kèm icon `cloud_off`. Bong bóng tạm “Đang chuẩn bị…”
(`add_pending` / `remove_pending`) hiện từ lúc chọn xong tới khi `transfers.send` trả về; không nằm
trong `rows`, `row`, `active_count`.

**Dán file** (mvp F4): phím Dán (`_paste_action`, phím Dán chuẩn của hệ điều hành, StandardKey Paste;
`WindowShortcut`, không tự lặp) → `paste_from_clipboard()`: `ChatView` không hiện → None (không làm
gì; kể cả khi chưa ghép máy nào và khung phải là màn rỗng của cửa sổ: phím Dán im lặng), còn lại
`paste_mime(_clipboard_mime())` trả `PasteOutcome`: chưa chọn máy → `drop_hint_requested` với
`paste_no_device_text()`, NO_DEVICE (bất kể clipboard có gì); clipboard không phải toàn file cục bộ
(`send.clipboard_paths`: chữ, ảnh, URL web, rỗng, None, hay lẫn URL web) → thông báo INFO
`paste_not_files_text` kèm nút “Mở Cài đặt” phát `clipboard_settings_requested(id)` (`ui.app` mở Cài
đặt ▸ Thiết bị tin cậy, tiêu điểm vào “Đồng bộ clipboard” của máy đó), NOT_FILES; còn lại
`drop_paths` như thả file: SENT, hay BLOCKED khi máy không gửi tới được. Gửi ngay, không hỏi. Chỉ đọc
URL của clipboard trên luồng Qt (không đọc chữ, ảnh, không `stat`). File “Cắt” trong File Explorer
cũng chỉ được gửi một bản sao: Teleport không xóa hay di chuyển file nguồn. Ô nhập sửa được trong
cửa sổ tự nhận `ShortcutOverride` cho Paste nên phím Dán ở đó vẫn dán chữ.

**Clipboard** (mvp F8): `show_clipboard(device_id, ok=…, kind=…, size=…, preview=…,
image_size=…)` (từ `ui.app`, sự kiện `RECEIVED` / `WRITE_FAILED` của `app.clipboard`) đặt một
`chat_bubbles.ClipboardNote` vào luồng của máy đó (dựng luồng nếu chưa có). Mỗi luồng tối đa **một**
note, mới nhất: note cũ bị gỡ, note mới chèn cuối (`at` = `session_at()`); có tính “↓ Mới” và
`content_changed`, nhưng không nằm trong `rows`, `row`, `active_count`, lịch sử (`keys`, `bubble_for`
bỏ qua nó), không bị `MAX_THREAD_BUBBLES` gỡ. “Thử lại” của note → `retry_clipboard_requested(id)`
(note tắt nút tới khi `finish_clipboard_retry(id, available=…)`; False → câu “không còn để chép
lại”; kết quả áp cho note của lần bấm cũ nhất còn chờ, note đó đã bị thay thì bỏ). Nội dung chỉ ở RAM
của widget, chỉ trong phiên; `clear()` (host mới) gỡ hết.

**Lịch sử theo máy** (F5): mở luồng mà `history_state` là NONE thì sau `HISTORY_DEBOUNCE_MS` (đổi máy
liên tiếp chỉ gọi một lần) đặt LOADING và phát `history_needed(id)`; chưa ai nối signal thì coi như
không có lịch sử (LOADED). `load_history(id, entries)` chỉ áp khi luồng đó đang mở và đang LOADING;
mục trùng khóa với bất kỳ bong bóng nào bị bỏ; còn lại dựng `HistoryBubble` theo `at`, không bật “↓
Mới”, chèn hàng loạt (`ChatThread.add_many`: nội dung ẩn trong lúc chèn, chữ mốc tính một lần). Sự
kiện của phiên tới cho khóa đang có `HistoryBubble` thì bong bóng của phiên thay nó.
`history_failed(id)` → dòng mờ “Không đọc được lịch sử với máy này.” Rời luồng thì gỡ mọi
`HistoryBubble` của nó (tối đa một luồng giữ widget lịch sử, mvp N3), bong bóng của phiên giữ.
`invalidate_history(id | None)` gỡ lịch sử của một hay mọi máy rồi nạp lại luồng đang mở;
`showEvent` của `ChatView` nạp lại lịch sử của luồng đang mở (bong bóng đã có giữ nguyên).
“Hiện trong thư mục” của bong bóng nhận xong và của mục lịch sử đi qua `ui.shell.show_in_folder`
(bong bóng: `saved_paths`, không có thì `last_path`, với `finished_receive_dir` làm `root`; mục lịch
sử: `saved_path` với thư mục nhận hiện tại làm `root`, nên mục nhận trước khi đổi thư mục nhận chỉ mở
thư mục cha); không mở được (kể cả dự phòng `open_url`) → `info_bar` WARNING với thư mục cha.

**Màn rỗng** (spec B3 mục 9b.21): máy đang chọn chưa có bong bóng nào và không đang nạp lịch sử →
`empty_state` (icon `attach`, “Kéo file vào đây để gửi cho X”, “Hoặc bấm Gửi file ở dưới, hay nhấn
{phím Dán} để dán file đã chép.” (tên phím từ `ui.shortcuts`), không nút). Đang nạp (kể cả trong
lúc chờ debounce) thì luồng trống, không chớp màn rỗng; lịch sử lỗi thì hiện luồng với dòng lỗi.

**Thanh theo máy** (spec F3b): `set_device_banner(bar, focus_chain)` đặt một thanh (một lần) giữa
`header` và `threads`, lề như `info_bar`; `ui.transfers` đặt thanh chẩn đoán kết nối của
`ui.diagnose` (module này không import `ui.diagnose`). Thanh ẩn thì không chiếm chỗ.

**Bàn phím** (N12; spec B3 mục 9.10): widget nhận Tab của `ChatView` dựng trong `__init__` theo thứ tự
các ô của `info_bar` → (các ô của thanh theo máy) → nhãn của `empty_state` → `threads` (điểm dừng Tab
duy nhất của luồng, `TabFocus`, tắt khi luồng không có bong bóng) → `new_button` →
`composer.send_button`. `threads` không có `ClickFocus`: bấm thanh cuộn hay chỗ trống trong luồng
không kéo tiêu điểm về đó (nhận tiêu điểm sẽ cuộn tới bong bóng hiện hành, giật khung cuộn khỏi chỗ
đang đọc). Mọi widget dựng lười (luồng, bong bóng, nút trong bong bóng, mốc) là `ClickFocus` /
`NoFocus`. `threads` nhận tiêu điểm (từ bàn phím) thì chuyển sang bong bóng hiện hành (mặc định mới
nhất); ↑/↓/Home/End/PageUp/PageDown đổi bong bóng hiện hành và cuộn tới nó; Tab từ bong bóng đi qua
các nút của chính nó rồi sang `new_button` (nếu hiện) hay `send_button`; Shift+Tab từ bong bóng ra
widget trước `threads` (`ChatThread.focusNextPrevChild`). `scroll_area` có tên trợ năng “Các lượt
gửi nhận với X”.

**Chuyển động** (spec G4, `ui.chat_motion`): mỗi `ChatThread` có một `motion` (`ThreadMotion`, hàng
nhận hiệu ứng là `_Item.wrapper`); `add` / `add_many` gán `motion` cho bong bóng (`_Bubble`), `remove`
gọi `forget` rồi gỡ. Mờ dần chỉ khi `add(…, reveal=True)` **và** bong bóng ở cuối **và** luồng đang ghim
(và đang hiện, cửa sổ không thu nhỏ, được hoạt ảnh: cổng của `FrameDriver`): bong bóng **nhận** mới tới
(`_add_bubble(key, arrive=True)`, kể cả qua `_ensure` và lời mời mới) và note clipboard; không bao giờ
cho bong bóng gửi đi, bong bóng tạm, lịch sử (`add_many`) hay ảnh chụp (`load_snapshot`: `arrive=False`,
`raise_shown(…, animate=False)`). Bong bóng đầu tiên của luồng đang mở mà trang còn là màn rỗng: đổi
sang luồng trước khi chèn để nó cũng mờ dần. Luồng bị ẩn (đổi máy, `ChatView` hay cửa sổ ẩn/thu nhỏ)
thì driver tự `finish()`: mọi trạng thái về cuối; đổi máy cũng gọi `motion.finish()` của luồng cũ.

**Chữ máy kia** qua `texts.peer_label` / `texts.file_label`, nhãn `Qt.PlainText`; hệ điều hành (từ
mDNS) chỉ hiện khi là giá trị đã biết (`texts.os_label`). Màu tự vẽ lấy từ `theme.tokens_for`. Chuỗi
mới ở ngữ cảnh `"Chat"`, gọi lúc dùng, dựng lại khi `LanguageChange`. Không chạm đĩa trên luồng Qt.

Seam cho test (biến cấp module, đọc lúc gọi): `open_url`, `_wall_now`, `_clipboard_mime`.
"""

from __future__ import annotations

import contextlib
import datetime
import secrets
import tempfile
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from itertools import pairwise
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QMimeData,
    QObject,
    QSignalBlocker,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QDesktopServices,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QKeySequence,
    QPixmap,
    QResizeEvent,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from teleport.app.transfers import (
    TransferKey,
)
from teleport.ui import chat_actions as _chat_actions
from teleport.ui import chat_offers_history as _chat_oh
from teleport.ui import shortcuts, texts, theme
from teleport.ui.chat_bubbles import (
    ClipboardNote,
    PendingBubble,
    TextBubble,
    TransferBubble,
)
from teleport.ui.chat_chrome import (
    _AVATAR as _AVATAR,
)
from teleport.ui.chat_chrome import (
    _ICON as _ICON,
)
from teleport.ui.chat_chrome import (
    ChatComposer as ChatComposer,
)
from teleport.ui.chat_chrome import (
    ChatHeader as ChatHeader,
)
from teleport.ui.chat_chrome import (
    ChatSearchBar as ChatSearchBar,
)
from teleport.ui.chat_chrome import (
    PasteOutcome as PasteOutcome,
)
from teleport.ui.chat_chrome import (
    paste_no_device_text as paste_no_device_text,
)
from teleport.ui.chat_chrome import (
    paste_not_files_text as paste_not_files_text,
)
from teleport.ui.chat_chrome import (
    paste_settings_text as paste_settings_text,
)
from teleport.ui.chat_thread import (
    _MARGIN as _MARGIN,
)
from teleport.ui.chat_thread import (
    _NAV_KEYS as _NAV_KEYS,
)
from teleport.ui.chat_thread import (
    _PAGE_STEP as _PAGE_STEP,
)
from teleport.ui.chat_thread import (
    _PALETTE_EVENTS as _PALETTE_EVENTS,
)
from teleport.ui.chat_thread import (
    _SCROLL_FOCUS_REASONS as _SCROLL_FOCUS_REASONS,
)
from teleport.ui.chat_thread import (
    Bubble as Bubble,
)
from teleport.ui.chat_thread import (
    ChatThread as ChatThread,
)
from teleport.ui.chat_thread import (
    HistoryState as HistoryState,
)
from teleport.ui.chat_thread import (
    _event_paths as _event_paths,
)
from teleport.ui.chat_thread import (
    _Item as _Item,
)
from teleport.ui.chat_thread import (
    _key_of as _key_of,
)
from teleport.ui.chat_thread import (
    _ThreadStack as _ThreadStack,
)
from teleport.ui.device_panel import DeviceInfoPanel
from teleport.ui.drop_overlay import DropOverlay
from teleport.ui.file_preview import DocumentPreviewDialog, GroupFilesDialog
from teleport.ui.offer import OfferBook
from teleport.ui.radar import DeviceListModel
from teleport.ui.shortcuts import Shortcut
from teleport.ui.thumbnails import (
    QuickPreviewDialog,
    ThumbnailLoader,
    is_visual_media,
)
from teleport.ui.widgets import (
    EmptyState,
    IconButton,
    InfoBar,
)

# Seam: mở thư mục bằng ứng dụng mặc định của hệ điều hành (test thay bằng hàm ghi lại URL).
open_url = QDesktopServices.openUrl
# Seam: giờ tường (giây epoch) cho `at` của lượt phiên và chữ dòng mốc; đọc lúc gọi.
_wall_now: Callable[[], float] = time.time


def _system_clipboard_mime() -> QMimeData | None:
    clipboard = QGuiApplication.clipboard()
    return None if clipboard is None else clipboard.mimeData()


_TEMP_CLIPBOARD_IMAGES: list[Path] = []
_MAX_TEMP_CLIPBOARD_IMAGES = 32


def cleanup_clipboard_images() -> None:
    """Xóa toàn bộ tệp PNG tạm sinh từ thao tác dán ảnh `Ctrl+V`."""
    files = list(_TEMP_CLIPBOARD_IMAGES)
    _TEMP_CLIPBOARD_IMAGES.clear()
    for p in files:
        with contextlib.suppress(OSError):
            p.unlink(missing_ok=True)


def save_png_bytes_to_temp(data: bytes) -> Path | None:
    """Lưu dữ liệu ảnh PNG tạm (từ lịch sử clipboard) để xếp chờ gửi qua luồng file."""
    if not data:
        return None
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(tempfile.gettempdir()) / f"clipboard-{stamp}-{secrets.token_hex(3)}.png"
    try:
        out.write_bytes(data)
    except OSError:
        return None
    _TEMP_CLIPBOARD_IMAGES.append(out)
    while len(_TEMP_CLIPBOARD_IMAGES) > _MAX_TEMP_CLIPBOARD_IMAGES:
        old = _TEMP_CLIPBOARD_IMAGES.pop(0)
        with contextlib.suppress(OSError):
            old.unlink(missing_ok=True)
    return out


def save_clipboard_image(mime: QMimeData) -> Path | None:
    """Lưu ảnh bitmap trong clipboard sang tệp PNG tạm để gửi qua luồng truyền file."""
    if not mime.hasImage():
        return None
    raw = mime.imageData()
    img: QImage | None = None
    if isinstance(raw, QImage) and not raw.isNull():
        img = raw
    elif isinstance(raw, QPixmap) and not raw.isNull():
        img = raw.toImage()
    if img is None or img.isNull():
        cb = QGuiApplication.clipboard()
        if cb is not None:
            fallback = cb.image()
            if not fallback.isNull():
                img = fallback
    if img is None or img.isNull():
        return None
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(tempfile.gettempdir()) / f"clipboard-{stamp}-{secrets.token_hex(3)}.png"
    # PySide6 chấp nhận chuỗi `"PNG"` lúc chạy (stub `.pyi` khai báo `bytes` gây ValueError nếu truyền bytes).
    if not img.save(str(out), "PNG"):  # type: ignore[call-overload]
        return None
    _TEMP_CLIPBOARD_IMAGES.append(out)
    while len(_TEMP_CLIPBOARD_IMAGES) > _MAX_TEMP_CLIPBOARD_IMAGES:
        old = _TEMP_CLIPBOARD_IMAGES.pop(0)
        with contextlib.suppress(OSError):
            old.unlink(missing_ok=True)
    return out


# Seam: nội dung clipboard khi dán file (test thay bằng hàm trả `QMimeData` tự dựng); đọc lúc gọi.
_clipboard_mime: Callable[[], QMimeData | None] = _system_clipboard_mime

HISTORY_DEBOUNCE_MS = 120
MAX_THREAD_BUBBLES = 200
MAX_CACHED_HISTORY_THREADS = 4
PIN_SLACK = 24  # px


class ChatView(QWidget):
    """Khung phải: thông báo, đầu luồng, luồng của máy đang chọn, thanh dưới (xem docstring module)."""

    cancel_requested = Signal(object)  # TransferKey
    pause_requested = Signal(object)  # TransferKey
    resume_requested = Signal(object)  # TransferKey
    prioritize_requested = Signal(object)  # TransferKey
    resend_requested = Signal(object)  # TransferKey
    pick_files_requested = Signal(str)  # nút “Gửi file”, phím Chọn file
    pick_folder_requested = Signal(str)  # nút “Gửi thư mục”
    send_multi_requested = Signal()  # nút “Gửi tới nhiều máy”
    push_clipboard_requested = Signal(str)  # nút “Gửi clipboard”: device_id
    clipboard_picker_requested = Signal()  # mở hộp chọn nội dung từ clipboard vào luồng chat
    send_text_requested = Signal(str, str)  # gửi tin nhắn văn bản: device_id, text
    retry_text_requested = Signal(str, str)  # thử gửi lại tin nhắn lỗi: device_id, msg_id
    delete_text_requested = Signal(str, str, bool)  # xóa từng tin nhắn: device_id, msg_id, outgoing
    delete_transfer_requested = Signal(str, str, str)  # xóa ảnh/file: device_id, direction, transfer_id
    delete_transfer_item_requested = Signal(str, str, str, str, int)  # device_id, dir, tid, path, index
    send_files_requested = Signal(str, list)  # thả hay dán vào luồng: device_id, list[Path]
    drop_hint_requested = Signal(str)  # thả hay dán khi chưa chọn máy
    clipboard_settings_requested = Signal(str)  # “Mở Cài đặt” của gợi ý khi dán không phải file
    history_needed = Signal(str)  # mở luồng mà chưa có lịch sử (sau HISTORY_DEBOUNCE_MS)
    change_receive_dir_requested = Signal()  # nút “Đổi thư mục nhận” của bong bóng nhận (spec D4)
    retry_clipboard_requested = Signal(str)  # “Thử lại” của note clipboard: device_id (mvp F8)
    content_changed = Signal()
    notice_dismissed = Signal(str)  # tiêu đề của dải thông báo vừa bị người dùng bấm đóng (`✕`)
    offer_answer_requested = Signal(object, bool)  # TransferKey, accept: Nhận / Từ chối ở panel
    offer_always_toggled = Signal(object, bool)  # TransferKey, on: ô “Luôn nhận” ở panel
    change_receive_dir_requested = Signal()  # “Đổi…” ở panel
    header_clipboard_toggled = Signal(str, bool)
    header_auto_accept_toggled = Signal(str, bool)
    header_connect_ip_requested = Signal(str)
    header_retry_connect_requested = Signal(str)
    header_send_clipboard_image_requested = Signal(str)
    header_device_settings_requested = Signal(str)
    header_clear_history_requested = Signal(str)
    header_floating_bubble_toggled = Signal(str, bool)
    header_receive_dir_changed = Signal(str, object)  # device_id, str | None
    unpair_requested = Signal(str)
    export_receipt_requested = Signal(object)  # TransferKey

    _AUTO_PANEL_MIN_WIDTH = 780
    _MANUAL_PANEL_MIN_WIDTH = 660
    _UNSET: object = object()

    def __init__(self, devices: DeviceListModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chatView")
        self.setAcceptDrops(True)
        self._devices = devices
        self._device_id: str | None = None
        self._threads: dict[str, ChatThread] = {}
        self._history_lru: OrderedDict[str, None] = OrderedDict()
        self._bubbles: dict[TransferKey, TransferBubble] = {}
        self._pending: dict[int, tuple[str, PendingBubble]] = {}
        self._clip_notes: dict[str, ClipboardNote] = {}  # device_id → note clipboard mới nhất
        # device_id → các note đã bấm “Thử lại”, đang chờ kết quả, theo thứ tự bấm
        self._clip_retrying: dict[str, list[ClipboardNote]] = {}
        self._next_token = 1
        self._seq = 0
        self._names: dict[str, str | None] = {}
        self._connected: dict[str, bool] = {}
        self._receive_dir: Path | None = None
        self._receive_dir_pending: Path | None = None
        self._offer_book: OfferBook | None = None
        self._notice_callback: Callable[[], None] | None = None
        self._notice_sources: tuple[texts.Text, texts.Text | None] = ("", None)  # câu đang hiện
        self._notice_language = ""  # ngôn ngữ lúc hiện câu đang có
        self._change_depth = 0
        self._changed = False
        self._device_banner: QWidget | None = None  # thanh theo máy (`set_device_banner`)
        self._quick_actions_available = False
        self._info_user_pref: bool | None = None
        self._receipt_export_available = False
        self._device_clip_enabled: dict[str, bool] = {}
        self._device_auto_accept: dict[str, bool] = {}
        self._device_receive_dirs: dict[str, str | None] = {}
        self._drafts: dict[str, str] = {}
        self._staged: dict[str, list[Path]] = {}
        self._floating_bubble_device: str | None = None
        self._thumbs = ThumbnailLoader(self)
        self._preview_dialog: QuickPreviewDialog | None = None
        self._doc_preview_dialog: DocumentPreviewDialog | None = None
        self._group_files_dialog: GroupFilesDialog | None = None
        self._device_dir_dialog: QFileDialog | None = None

        self._main_pane = QWidget(self)
        self._main_pane.setObjectName("chatMainPane")
        self._main_pane.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        # Dựng theo thứ tự Tab (spec B3 mục 9.10): info_bar → empty_state → threads → new_button → nút gửi.
        self.info_bar = InfoBar(self._main_pane, floating=True)
        self.info_bar.setObjectName("chatInfoBar")
        self.info_bar.set_reposition_callback(self._position_info_bar)
        self.info_bar.action_triggered.connect(self._on_notice_action)
        self.info_bar.dismissed.connect(self._on_notice_dismissed)
        self.header = ChatHeader(self._main_pane)
        self.header.clipboard_toggled.connect(self._on_header_clipboard_toggled)
        self.header.auto_accept_toggled.connect(self._on_header_auto_accept_toggled)
        self.header.search_toggled.connect(self._on_header_search_toggled)
        self.header.info_toggled.connect(self._on_header_info_toggled)
        self.header.connect_ip_requested.connect(self._on_header_connect_ip)
        self.header.retry_connect_requested.connect(self._on_header_retry_connect)
        self.header.send_clipboard_image_requested.connect(self._on_header_send_clip_image)
        self.header.device_settings_requested.connect(self._on_header_device_settings)
        self.header.clear_history_requested.connect(self._on_header_clear_history)
        self.search_bar = ChatSearchBar(self._main_pane)
        self.search_bar.query_changed.connect(self._on_search_query)
        self.search_bar.close_requested.connect(self.close_search)
        self.threads = _ThreadStack(self._main_pane)
        self.placeholder = QLabel(self.threads)
        self.placeholder.setObjectName("chatPlaceholder")
        self.placeholder.setTextFormat(Qt.TextFormat.PlainText)
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setWordWrap(True)
        self.placeholder.setProperty(theme.TONE_PROPERTY, "muted")
        self.placeholder.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.placeholder.setContentsMargins(_MARGIN, _MARGIN, _MARGIN, _MARGIN)
        self.empty_state = EmptyState(self.threads)
        self.empty_state.setObjectName("chatEmpty")
        self.threads.addWidget(self.placeholder)
        self.threads.addWidget(self.empty_state)
        self.new_button = IconButton(
            "arrow_down", QCoreApplication.translate("Chat", "Mới"), self._main_pane, show_text=True
        )
        self.new_button.setObjectName("chatNewButton")
        self.new_button.setVisible(False)
        self.new_button.clicked.connect(self._on_new_clicked)
        self.composer = ChatComposer(self._main_pane)
        self.composer.staging_tray.set_thumbnail_loader(self._thumbs)
        self.composer.staging_tray.add_clicked.connect(self._request_pick)
        self.composer.staging_tray.remove_clicked.connect(self._remove_staged_current)
        self.composer.send_button.clicked.connect(self._request_pick)
        self.composer.send_folder_button.clicked.connect(self._request_pick_folder)
        self.composer.send_multi_button.clicked.connect(self.send_multi_requested)
        self.composer.push_clipboard_button.clicked.connect(self._request_push_clipboard)
        self.composer.paste_clipboard_requested.connect(self.paste_clipboard_into_composer)
        self.composer.clipboard_picker_requested.connect(self.clipboard_picker_requested)
        self.composer.text_input.set_paste_handler(self._handle_text_input_paste)
        self.composer.text_input.returnPressed.connect(self._request_send_text)
        self.composer.send_text_button.clicked.connect(self._request_send_text)
        self._drop_overlay = DropOverlay(self._main_pane)

        self.info_panel = DeviceInfoPanel(self)
        self.info_panel.set_thumbnail_loader(self._thumbs)
        self.info_panel.setVisible(False)
        self.info_panel.search_requested.connect(self.open_search)
        self.info_panel.connect_ip_requested.connect(self._on_header_connect_ip)
        self.info_panel.retry_connect_requested.connect(self._on_header_retry_connect)
        self.info_panel.device_settings_requested.connect(self._on_header_device_settings)
        self.info_panel.clear_history_requested.connect(self._on_header_clear_history)
        self.info_panel.unpair_requested.connect(self._on_panel_unpair)
        self.info_panel.clipboard_toggled.connect(self._on_header_clipboard_toggled)
        self.info_panel.auto_accept_toggled.connect(self._on_header_auto_accept_toggled)
        self.info_panel.floating_bubble_toggled.connect(self._on_header_floating_bubble_toggled)
        self.info_panel.device_receive_dir_requested.connect(self._on_header_receive_dir_requested)
        self.info_panel.device_receive_dir_reset_requested.connect(self._on_header_receive_dir_reset)
        self.info_panel.shared_photo_clicked.connect(self._open_thumb_preview)
        self.info_panel.shared_file_clicked.connect(self._on_shared_file_clicked)
        self.info_panel.shared_link_clicked.connect(self._on_shared_link_clicked)
        self.info_panel.delete_shared_photo_requested.connect(self._on_delete_shared_photo)
        self.info_panel.delete_shared_file_requested.connect(self._on_delete_shared_file)

        self.scroll_bottom_button = IconButton(
            "arrow_down",
            QCoreApplication.translate("Chat", "Xuống cuối"),
            self._main_pane,
            show_text=False,
        )
        self.scroll_bottom_button.setObjectName("chatScrollBottomButton")
        self.scroll_bottom_button.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.scroll_bottom_button.setVisible(False)
        self.scroll_bottom_button.clicked.connect(self._on_new_clicked)

        new_row = QHBoxLayout()
        new_row.setContentsMargins(0, theme.SPACING[0], 0, theme.SPACING[0])
        new_row.addStretch(1)
        new_row.addWidget(self.new_button)
        new_row.addWidget(self.scroll_bottom_button)
        new_row.addStretch(1)
        pane_layout = QVBoxLayout(self._main_pane)
        self._layout = pane_layout
        pane_layout.setContentsMargins(0, 0, 0, 0)
        pane_layout.setSpacing(0)
        pane_layout.addWidget(self.header)
        pane_layout.addWidget(self.search_bar)
        pane_layout.addWidget(self.threads, 1)
        pane_layout.addLayout(new_row)
        pane_layout.addWidget(self.composer)
        self._main_pane.installEventFilter(self)
        self.composer.installEventFilter(self)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._main_pane, 1)
        outer.addWidget(self.info_panel)

        info = self.info_bar
        chain: list[QWidget] = [
            info.title_label,
            info.text_label,
            info.action_button,
            info.close_button,
            self.empty_state.title_label,
            self.empty_state.text_label,
            self.threads,
            self.new_button,
            self.composer.send_button,
            self.composer.more_send_button,
            self.composer.send_folder_button,
            self.composer.send_multi_button,
            self.composer.push_clipboard_button,
            self.composer.text_input,
            self.composer.send_text_button,
        ]
        for first, second in pairwise(chain):
            QWidget.setTabOrder(first, second)

        self._pick_action = shortcuts.make_action(self, Shortcut.PICK_FILES, self._on_pick_shortcut)
        self._paste_action = shortcuts.make_action(self, Shortcut.PASTE_FILES, self._on_paste_shortcut)
        self.composer.text_input.installEventFilter(self)
        self._find_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
        self._find_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._find_shortcut.setAutoRepeat(False)
        self._find_shortcut.activated.connect(self.open_search)
        self._push_clip_shortcut = QShortcut(QKeySequence("Ctrl+Shift+V"), self)
        self._push_clip_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._push_clip_shortcut.setAutoRepeat(False)
        self._push_clip_shortcut.activated.connect(self._request_push_clipboard)

        self._history_timer = QTimer(self)
        self._history_timer.setSingleShot(True)
        self._history_timer.setInterval(HISTORY_DEBOUNCE_MS)
        self._history_timer.timeout.connect(self._request_history)

        for signal in (
            devices.dataChanged,
            devices.rowsInserted,
            devices.rowsRemoved,
            devices.rowsMoved,
            devices.modelReset,
            devices.layoutChanged,
        ):
            signal.connect(self._on_devices_changed)
        self.retranslate()
        self._update_page()

    # ---- Máy đang chọn --------------------------------------------------------------------------

    def device_id(self) -> str | None:
        return self._device_id

    def set_device(self, device_id: str | None) -> None:
        """Mở luồng của `device_id` (None: không máy nào); giữ cache LRU lịch sử để đổi tab tức thì."""
        self.threads.setUpdatesEnabled(False)
        try:
            with self._changes():
                old = self._device_id
                if old is not None and old != device_id:
                    draft = self.composer.text_input.toPlainText()
                    if draft:
                        self._drafts[old] = draft
                    else:
                        self._drafts.pop(old, None)
                    thread = self._threads.get(old)
                    if thread is not None:
                        thread.motion.finish()  # rời luồng: chuyển động về cuối ngay
                        if thread.history_state is HistoryState.LOADING:
                            thread.history_state = HistoryState.NONE
                self._device_id = device_id
                if old != device_id:
                    restored = self._drafts.get(device_id, "") if device_id is not None else ""
                    if self.composer.text_input.toPlainText() != restored:
                        self.composer.text_input.setPlainText(restored)
                    self._sync_staging_tray()
                self._mark_changed()
                if not self.search_bar.isHidden():
                    self.close_search()
                if device_id is not None:
                    thread = self._thread(device_id)
                    thread.scroll_to_bottom()
                    clip = self._device_clip_enabled.get(device_id, False)
                    auto = self._device_auto_accept.get(device_id, False)
                    recv_dir = self._device_receive_dirs.get(device_id)
                    self.header.set_quick_state(clipboard=clip, auto_accept=auto)
                    self.info_panel.set_quick_state(clipboard=clip, auto_accept=auto)
                    self.info_panel.set_receive_dir(recv_dir)
                    if thread.history_state is HistoryState.LOADED:
                        self._history_timer.stop()
                        self._history_lru[device_id] = None
                        self._history_lru.move_to_end(device_id)
                    else:
                        self._schedule_history()
                else:
                    self._history_timer.stop()
                    self.info_panel.set_receive_dir(None)
                self._update_header()
                self._update_page()
                self._sync_info_panel()
        finally:
            self.threads.setUpdatesEnabled(True)

    def set_quick_actions_available(self, available: bool) -> None:
        self._quick_actions_available = bool(available)
        self.header.set_quick_actions_available(available)
        self._sync_info_panel()

    def set_receipt_export_available(self, available: bool) -> None:
        self._receipt_export_available = bool(available)
        for bubble in self._bubbles.values():
            bubble.set_receipt_available(self._receipt_export_available)
        for thread in self._threads.values():
            for history in thread.history_bubbles():
                history.set_receipt_available(self._receipt_export_available)

    def set_device_quick_state(
        self,
        device_id: str,
        *,
        clipboard: bool,
        auto_accept: bool,
        receive_dir: object = _UNSET,
    ) -> None:
        self._device_clip_enabled[device_id] = bool(clipboard)
        self._device_auto_accept[device_id] = bool(auto_accept)
        if receive_dir is not self._UNSET:
            self._device_receive_dirs[device_id] = (
                str(receive_dir) if isinstance(receive_dir, str) and receive_dir else None
            )
        if device_id == self._device_id:
            self.header.set_quick_state(clipboard=bool(clipboard), auto_accept=bool(auto_accept))
            self.info_panel.set_quick_state(clipboard=bool(clipboard), auto_accept=bool(auto_accept))
            if receive_dir is not self._UNSET:
                self.info_panel.set_receive_dir(self._device_receive_dirs.get(device_id))

    def set_floating_bubble_device(self, device_id: str | None) -> None:
        self._floating_bubble_device = device_id
        self.info_panel.set_floating_bubble(device_id is not None and device_id == self._device_id)

    def open_search(self) -> None:
        if self._device_id is None:
            return
        self.search_bar.setVisible(True)
        self.header.set_search_active(True)
        self._on_search_query(self.search_bar.edit.text())
        self.search_bar.focus_edit()

    def close_search(self) -> None:
        if self.search_bar.edit.text():
            with QSignalBlocker(self.search_bar.edit):
                self.search_bar.edit.clear()
        self.search_bar.set_count(-1)
        self.search_bar.setVisible(False)
        self.header.set_search_active(False)
        thread = self._current_thread()
        if thread is not None:
            thread.set_search_filter("")

    def request_thumbnail_for(self, key: TransferKey, path: Path) -> None:
        bubble = self._bubbles.get(key)
        if bubble is None:
            return
        bubble.set_source_paths((path,))
        if bubble.file_count == 1 and is_visual_media(path):
            self._request_bubble_thumb(bubble, path)

    def request_thumbnails_for(self, key: TransferKey, paths: Sequence[Path]) -> None:
        bubble = self._bubbles.get(key)
        if bubble is None or not paths:
            return
        resolved = tuple(paths)
        if (
            bubble.file_count > 1
            and len(resolved) == 1
            and bubble.info is not None
            and bubble.info.names
            and resolved[0].is_dir()
        ):
            root = resolved[0]
            resolved = tuple(root / name for name in bubble.info.names)
        bubble.set_source_paths(resolved)
        if bubble.file_count == 1 and len(resolved) == 1 and is_visual_media(resolved[0]):
            self._request_bubble_thumb(bubble, resolved[0])
        elif bubble.file_count > 1:
            if len(resolved) >= 2:
                self._request_bubble_grid_thumbs(
                    bubble,
                    resolved,
                    total_hint=bubble.file_count,
                )
            else:
                img_paths = [p for p in resolved if is_visual_media(p)]
                if len(img_paths) == 1:
                    self._request_bubble_thumb(bubble, img_paths[0])
        if bubble.finished and key.device_id == self._device_id and not self.info_panel.isHidden():
            self._refresh_shared_media()

    def stage_paths(self, device_id: str, paths: Sequence[Path]) -> int:
        """Xếp chờ danh sách đường dẫn vào khay đính kèm của `device_id` để gửi gộp 1 lượt."""
        if not paths:
            return 0
        bucket = self._staged.setdefault(device_id, [])
        existing = {str(p) for p in bucket}
        added = 0
        for p in paths:
            key = str(p)
            if key not in existing:
                bucket.append(p)
                existing.add(key)
                added += 1
        if added > 0 and device_id == self._device_id:
            self._sync_staging_tray()
        return added

    def staged_paths(self, device_id: str | None = None) -> tuple[Path, ...]:
        target = self._device_id if device_id is None else device_id
        if target is None:
            return ()
        return tuple(self._staged.get(target, ()))

    def remove_staged_path(self, device_id: str, path: Path) -> None:
        bucket = self._staged.get(device_id)
        if not bucket:
            return
        self._staged[device_id] = [p for p in bucket if p != path]
        if not self._staged[device_id]:
            self._staged.pop(device_id, None)
        if device_id == self._device_id:
            self._sync_staging_tray()

    def clear_staged(self, device_id: str | None = None) -> None:
        target = self._device_id if device_id is None else device_id
        if target is not None and target in self._staged:
            self._staged.pop(target, None)
            if target == self._device_id:
                self._sync_staging_tray()

    def _remove_staged_current(self, path: Path) -> None:
        if self._device_id is not None:
            self.remove_staged_path(self._device_id, path)

    def _sync_staging_tray(self) -> None:
        items = self._staged.get(self._device_id, []) if self._device_id is not None else []
        self.composer.staging_tray.set_paths(items)

    def clear_thumbnail_cache(self) -> None:
        self._thumbs.clear_cache()

    def shutdown_thumbnails(self) -> None:
        self._thumbs.shutdown()

    def set_device_banner(self, bar: QWidget, focus_chain: Sequence[QWidget]) -> None:
        """Đặt thanh theo máy giữa `header` và `threads` (một lần; gọi lần hai → RuntimeError) và nối
        `focus_chain` vào chuỗi Tab sau `info_bar`, trước `empty_state`."""
        if self._device_banner is not None:
            raise RuntimeError("ChatView đã có thanh theo máy")
        self._device_banner = bar
        wrap = QVBoxLayout()
        # Lề như `info_wrap`; thanh ẩn thì layout rỗng, không chiếm chỗ.
        wrap.setContentsMargins(_MARGIN, theme.SPACING[2], _MARGIN, 0)
        wrap.addWidget(bar)
        self._layout.insertLayout(self._layout.indexOf(self.header) + 1, wrap)
        chain = [self.info_bar.close_button, *focus_chain, self.empty_state.title_label]
        for first, second in pairwise(chain):
            QWidget.setTabOrder(first, second)

    def focus_composer(self) -> None:
        """Tiêu điểm vào nút “Gửi file” (Enter / bấm đúp ở cột trái)."""
        self.composer.send_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def thread_for(self, device_id: str) -> ChatThread | None:
        return self._threads.get(device_id)

    # ---- Lượt truyền (API cũ) -------------------------------------------------------------------

    def rows(self) -> list[TransferBubble]:
        """Bong bóng của phiên ở mọi luồng, cũ trước (theo `at`, rồi thứ tự tạo)."""
        return sorted(self._bubbles.values(), key=lambda b: (b.at, self._bubble_seq(b)))

    def row(self, key: TransferKey) -> TransferBubble | None:
        """Bong bóng **của phiên** cho `key` (không tính `HistoryBubble`)."""
        return self._bubbles.get(key)

    def has_content(self) -> bool:
        """Thông báo đang hiện hay đang chọn một máy (đúng cả khi cửa sổ đang ẩn xuống khay)."""
        return self.info_bar.is_open or self._device_id is not None

    def active_count(self) -> int:
        """Số bong bóng của phiên chưa kết thúc, ở mọi luồng."""
        return sum(1 for bubble in self._bubbles.values() if not bubble.finished)

    def set_resendable(self, key: TransferKey, on: bool) -> None:
        bubble = self._bubbles.get(key)
        if bubble is not None:
            bubble.set_resendable(on)

    def set_device_names(self, names: Mapping[str, str | None]) -> None:
        """Bảng tên máy (device_id → tên từ `devices()`); vẽ lại chữ các bong bóng và đầu luồng."""
        self._names = dict(names)
        for bubble in self._bubbles.values():
            bubble.render_status()
        for thread in self._threads.values():
            peer = self._peer(thread.device_id, None)
            for history in thread.history_bubbles():
                history.set_peer(peer)
            for item_bubble in thread.bubbles():
                if isinstance(item_bubble, TextBubble):
                    item_bubble.set_peer(peer)
        for device_id, note in self._clip_notes.items():
            note.set_peer(self._peer(device_id, None))
        self._update_header()

    def set_connected(self, device_id: str, connected: bool) -> None:
        """Máy có kết nối điều khiển hay không (câu chờ của lượt gửi)."""
        self._connected[device_id] = connected
        for bubble in self._bubbles.values():
            if bubble.key.device_id == device_id and not bubble.finished:
                bubble.render_status()

    def set_receive_dir(self, receive_dir: Path | None) -> None:
        """Thư mục nhận: câu lỗi của bên nhận đang chạy, nút “Đổi thư mục nhận” của bong bóng đã kết
        thúc, luật “Mở thư mục” UNC của mục lịch sử, dòng “Lưu vào” của panel lời mời."""
        self._receive_dir = receive_dir
        for transfer in self._bubbles.values():
            transfer.set_current_receive_dir(receive_dir)
        for thread in self._threads.values():
            for bubble in thread.history_bubbles():
                bubble.set_receive_dir(receive_dir)
        self._update_offer_dirs()

    def set_receive_dir_pending(self, path: Path | None) -> None:
        """Thư mục nhận đang đổi sang (None: không đổi): panel lời mời tắt “Nhận” và “Đổi…”."""
        self._receive_dir_pending = path
        self._update_offer_dirs()

    def _update_offer_dirs(self) -> None:
        for bubble in self._bubbles.values():
            bubble.set_offer_dir(self._receive_dir, self._receive_dir_pending)

    def is_pinned(self, device_id: str) -> bool:
        """Luồng của `device_id` đang ở cuối (chưa dựng → True)."""
        thread = self._threads.get(device_id)
        return True if thread is None else thread.is_pinned()

    @property
    def notice_action(self) -> QWidget:
        return self.info_bar.action_button

    @property
    def notice_label(self) -> QLabel:
        return self.info_bar.title_label

    @property
    def drop_overlay(self) -> DropOverlay:
        return self._drop_overlay

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        paths = _event_paths(event)
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        self.preview_drop(len(paths))

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if _event_paths(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.preview_drop(None)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self.preview_drop(None)
        paths = _event_paths(event)
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        self.stage_drop_paths(paths)

    def retranslate(self) -> None:
        t = QCoreApplication.translate
        self.setAccessibleName(t("Chat", "Lượt gửi nhận"))
        self.placeholder.setText(t("Chat", "Chọn một máy ở cột trái để xem file đã gửi và nhận."))
        self.composer.send_button.set_label(t("Chat", "Gửi file"))
        self.composer.more_send_button.set_label(t("Chat", "Tùy chọn gửi khác"))
        self.composer.send_folder_button.set_label(t("Chat", "Gửi thư mục"))
        self.composer.send_multi_button.set_label(t("Chat", "Gửi tới nhiều máy"))
        self.composer.push_clipboard_button.set_label(t("Chat", "Gửi clipboard"))
        self.composer.text_input.setPlaceholderText(t("Chat", "Nhập tin nhắn…"))
        self.composer.text_input.setAccessibleName(t("Chat", "Nhập tin nhắn"))
        self.composer.send_text_button.setText(t("Chat", "Gửi"))
        self.composer.send_text_button.setAccessibleName(t("Chat", "Gửi tin nhắn"))
        shortcuts.retranslate_actions(self)
        self.threads.setAccessibleName(t("Chat", "Lượt gửi nhận"))
        self.header.retranslate()
        self.search_bar.retranslate()
        self.scroll_bottom_button.set_label(t("Chat", "Xuống cuối"))
        self._set_new_count(self._new_count(), force=True)
        self._update_header()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()
            self._retranslate_notice()

    def _position_info_bar(self) -> None:
        if not self.info_bar.is_open:
            return
        anchor = self.composer if not self.composer.isHidden() else None
        self.info_bar.position_floating(bottom_anchor=anchor, margin_bottom=12, margin_x=_MARGIN)

    def set_chrome_insets(self, *, right: int, top: int) -> None:
        """Nhận lề chừa cụm nút cửa sổ từ `MainWindow` và phân bổ theo trạng thái `info_panel`."""
        self._chrome_right_inset = max(0, int(right))
        self._chrome_top_inset = max(0, int(top))
        self._apply_chrome_insets()

    def _apply_chrome_insets(self) -> None:
        right = getattr(self, "_chrome_right_inset", 0)
        top = getattr(self, "_chrome_top_inset", 0)
        panel_open = not self.info_panel.isHidden()
        self.header.set_chrome_right_inset(0 if panel_open else right)
        self.info_panel.set_chrome_top_inset(top if panel_open else 0)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        win = self.window()
        chrome = getattr(win, "window_chrome", None)
        if chrome is not None:
            self.set_chrome_insets(right=chrome.right_inset(), top=chrome.top_inset())
        self._position_info_bar()
        # Chỉ nạp lại khi luồng đang mở chưa có lịch sử hoặc lần trước đọc lỗi
        # (tránh nạp thừa khi khôi phục cửa sổ từ khay hệ thống).
        thread = self._current_thread()
        if thread is not None and thread.history_state in (HistoryState.NONE, HistoryState.FAILED):
            thread.history_state = HistoryState.NONE
            thread.history_note.setVisible(False)
            self._schedule_history()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._sync_info_panel(refresh_media=False)
        self._position_info_bar()
        if not self._drop_overlay.isHidden():
            self._drop_overlay.setGeometry(self.threads.geometry())

    # ---- Bên trong ------------------------------------------------------------------------------

    @contextmanager
    def _changes(self) -> Iterator[None]:
        """Gộp thay đổi: `content_changed` phát đúng một lần khi lời gọi ngoài cùng xong, nếu có đổi."""
        self._change_depth += 1
        try:
            yield
        finally:
            self._change_depth -= 1
            if self._change_depth == 0 and self._changed:
                self._changed = False
                self.content_changed.emit()

    def _mark_changed(self) -> None:
        if self._change_depth:
            self._changed = True
        else:
            self.content_changed.emit()

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def _bubble_seq(self, bubble: TransferBubble) -> int:
        return int(bubble.property("teleport_seq") or 0)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched in (self._main_pane, self.composer) and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.LayoutRequest,
        ):
            self._position_info_bar()
        if (
            watched is self.composer.text_input
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.matches(QKeySequence.StandardKey.Paste)
        ):
            return self._paste_media_or_files(stage=True)
        return super().eventFilter(watched, event)

    # ---- Đề nghị, truyền, lịch sử, đếm chưa xem (`chat_offers_history.py`) ----
    set_offer_book = _chat_oh.set_offer_book
    _apply_offer = _chat_oh._apply_offer
    _on_offer_added = _chat_oh._on_offer_added
    _on_offer_changed = _chat_oh._on_offer_changed
    _on_offer_removed = _chat_oh._on_offer_removed
    _offer_answer = _chat_oh._offer_answer
    _offer_always = _chat_oh._offer_always
    load_snapshot = _chat_oh.load_snapshot
    remove = _chat_oh.remove
    clear = _chat_oh.clear
    handle = _chat_oh.handle
    _handle = _chat_oh._handle
    add_pending = _chat_oh.add_pending
    remove_pending = _chat_oh.remove_pending
    pending_bubbles = _chat_oh.pending_bubbles
    show_clipboard = _chat_oh.show_clipboard
    clipboard_note = _chat_oh.clipboard_note
    finish_clipboard_retry = _chat_oh.finish_clipboard_retry
    _clipboard_retry_clicked = _chat_oh._clipboard_retry_clicked
    add_text_message = _chat_oh.add_text_message
    update_text_status = _chat_oh.update_text_status
    remove_text_message = _chat_oh.remove_text_message
    _delete_text_bubble = _chat_oh._delete_text_bubble
    remove_transfer_bubble = _chat_oh.remove_transfer_bubble
    _delete_transfer_bubble = _chat_oh._delete_transfer_bubble
    _delete_transfer_item = _chat_oh._delete_transfer_item
    load_history = _chat_oh.load_history
    history_failed = _chat_oh.history_failed
    invalidate_history = _chat_oh.invalidate_history
    _thread = _chat_oh._thread
    _current_thread = _chat_oh._current_thread
    _ensure = _chat_oh._ensure
    _add_bubble = _chat_oh._add_bubble
    _show_thread_page = _chat_oh._show_thread_page
    _trim = _chat_oh._trim
    _context = _chat_oh._context
    _peer = _chat_oh._peer
    _new_count = _chat_oh._new_count
    _set_new_count = _chat_oh._set_new_count
    _on_unseen = _chat_oh._on_unseen
    _on_scrolled_up = _chat_oh._on_scrolled_up
    _on_new_clicked = _chat_oh._on_new_clicked

    # ---- Thông báo, kéo thả/dán, thao tác và tiêu điểm (`chat_actions.py`) ----
    show_notice = _chat_actions.show_notice
    _apply_notice_accessibility = _chat_actions._apply_notice_accessibility
    _retranslate_notice = _chat_actions._retranslate_notice
    hide_notice = _chat_actions.hide_notice
    notice_text = _chat_actions.notice_text
    notice_action_text = _chat_actions.notice_action_text
    preview_drop = _chat_actions.preview_drop
    drop_paths = _chat_actions.drop_paths
    stage_drop_paths = _chat_actions.stage_drop_paths
    paste_from_clipboard = _chat_actions.paste_from_clipboard
    paste_mime = _chat_actions.paste_mime
    paste_clipboard_into_composer = _chat_actions.paste_clipboard_into_composer
    insert_text_into_composer = _chat_actions.insert_text_into_composer
    _handle_text_input_paste = _chat_actions._handle_text_input_paste
    _cancel_clicked = _chat_actions._cancel_clicked
    _pause_clicked = _chat_actions._pause_clicked
    _resume_clicked = _chat_actions._resume_clicked
    _prioritize_clicked = _chat_actions._prioritize_clicked
    _resend_clicked = _chat_actions._resend_clicked
    _resend_history_clicked = _chat_actions._resend_history_clicked
    _open_transfer = _chat_actions._open_transfer
    _open_transfer_file = _chat_actions._open_transfer_file
    _open_history = _chat_actions._open_history
    _open_history_file = _chat_actions._open_history_file
    _open_single_file = _chat_actions._open_single_file
    _request_bubble_thumb = _chat_actions._request_bubble_thumb
    _request_bubble_grid_thumbs = _chat_actions._request_bubble_grid_thumbs
    _open_thumb_preview = _chat_actions._open_thumb_preview
    _clear_preview = _chat_actions._clear_preview
    _open_document_preview = _chat_actions._open_document_preview
    _clear_doc_preview = _chat_actions._clear_doc_preview
    _open_bubble_files_dialog = _chat_actions._open_bubble_files_dialog
    _clear_group_files_dialog = _chat_actions._clear_group_files_dialog
    _refresh_shared_media = _chat_actions._refresh_shared_media
    _on_shared_file_clicked = _chat_actions._on_shared_file_clicked
    _on_shared_link_clicked = _chat_actions._on_shared_link_clicked
    _on_delete_shared_photo = _chat_actions._on_delete_shared_photo
    _on_delete_shared_file = _chat_actions._on_delete_shared_file
    _on_header_clipboard_toggled = _chat_actions._on_header_clipboard_toggled
    _on_header_auto_accept_toggled = _chat_actions._on_header_auto_accept_toggled
    _on_header_search_toggled = _chat_actions._on_header_search_toggled
    _on_header_info_toggled = _chat_actions._on_header_info_toggled
    _on_panel_unpair = _chat_actions._on_panel_unpair
    _sync_info_panel = _chat_actions._sync_info_panel
    _on_header_connect_ip = _chat_actions._on_header_connect_ip
    _on_header_retry_connect = _chat_actions._on_header_retry_connect
    _on_header_send_clip_image = _chat_actions._on_header_send_clip_image
    _on_header_device_settings = _chat_actions._on_header_device_settings
    _on_header_clear_history = _chat_actions._on_header_clear_history
    _on_header_floating_bubble_toggled = _chat_actions._on_header_floating_bubble_toggled
    _on_header_receive_dir_requested = _chat_actions._on_header_receive_dir_requested
    _on_header_receive_dir_reset = _chat_actions._on_header_receive_dir_reset
    _clear_device_dir_dialog = _chat_actions._clear_device_dir_dialog
    _on_search_query = _chat_actions._on_search_query
    _reveal = _chat_actions._reveal
    _folder_warning = _chat_actions._folder_warning
    _on_notice_action = _chat_actions._on_notice_action
    _on_notice_dismissed = _chat_actions._on_notice_dismissed
    _schedule_history = _chat_actions._schedule_history
    _history_pending = _chat_actions._history_pending
    _request_history = _chat_actions._request_history
    _update_page = _chat_actions._update_page
    _apply_thread_names = _chat_actions._apply_thread_names
    _on_devices_changed = _chat_actions._on_devices_changed
    _update_header = _chat_actions._update_header
    _header_status = _chat_actions._header_status
    _request_pick = _chat_actions._request_pick
    _request_pick_folder = _chat_actions._request_pick_folder
    _request_push_clipboard = _chat_actions._request_push_clipboard
    _request_send_text = _chat_actions._request_send_text
    _on_pick_shortcut = _chat_actions._on_pick_shortcut
    _paste_media_or_files = _chat_actions._paste_media_or_files
    _on_paste_shortcut = _chat_actions._on_paste_shortcut
    _focus_after_thread = _chat_actions._focus_after_thread
    _focus_before_thread = _chat_actions._focus_before_thread
