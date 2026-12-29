"""Bong bóng của luồng chat theo máy (spec B3 mục 4; mvp F4, F5, mục 8, N12).

Mỗi lượt truyền của phiên là một `TransferBubble`, mỗi mục lịch sử (`history()`) một `HistoryBubble`,
mỗi lần gửi đang chờ `transfers.send` trả về một `PendingBubble` (“Đang chuẩn bị…”, spec B3 mục
9b.22). Dòng mốc thời gian giữa hai bong bóng là `TimeSeparator`. Ba hàm thuần `file_icon`,
`needs_separator`, `separator_text` không chạm widget. `ui.chat` dựng, xếp và định tuyến sự kiện tới
các bong bóng; mọi luật **theo từng lượt** (tiến độ, chữ trạng thái, bỏ sự kiện tới muộn) nằm ở đây.

**Chiều**: lượt `SEND` là `Side.OUT` (bên phải, nền `bubble_out`), `RECEIVE` là `Side.IN` (bên trái,
nền `bubble_in`, viền `border`). `widgets.Direction` trùng tên `app.transfers.Direction` nên được
import thành `Side`.

**Bố cục của `TransferBubble`**: dòng 1 icon loại file (`icon_label`, `text_muted`, chỉ trang trí),
tên file hay “n file” (`title_label`, cắt giữa theo bề ngang, tên đầy đủ ở accessibleName), cỡ
(`size_label`) và nút ✕ “Hủy” (`cancel_button`) khi chưa xong; **không có ⏸** (giao thức không có
tạm dừng). Dòng 2 thanh tiến độ mảnh `BubbleBar` (rãnh `track`, phần đã chạy `accent_strong`, thang
`BAR_MAX`), chỉ khi lượt chưa kết thúc. Dòng 3 icon trạng thái (`status_icon`, chỉ khi đã kết thúc:
`checkmark` màu `success` khi xong, `warning` màu `danger` khi lỗi, `dismiss` màu `text_muted` khi hủy
hay từ chối) và nhãn trạng thái ngắn (`status_label`); dưới đó dòng phụ (`detail_label`, xuống
dòng). Dòng 4 các nút “Hiện trong thư mục” (bên nhận đã xong; `ui.chat` gọi `ui.shell.show_in_folder`
với `saved_paths`: mọi `FileDone.path` bên nhận, tối đa `shell.REVEAL_MAX_ITEMS` cuối), “Gửi lại” và
“Đổi thư mục nhận” (bên dưới). Cuối cùng là `extension_slot`: lời mời nhận file đang chờ
(spec B4 mục 3.5) cắm ở đây một `OfferPanel`.


**Lời mời nhận file** (`TransferBubble.set_offer(entry, receive_dir, pending)`, `ui.chat` gọi theo
`ui.offer.OfferBook`): entry PENDING → dựng `OfferPanel` một lần trong `extension_slot`, **ẩn ✕
“Hủy”** (lời mời chỉ trả lời bằng Nhận / Từ chối) và viền `BubbleEmphasis.ATTENTION`; entry None hay
ANSWERED → gỡ panel, ✕ theo luật B3 (`setVisible(not finished)`). Emphasis luôn do `render_status` tự
tính (ATTENTION khi có panel, DANGER khi lỗi, còn lại NONE), vì `render_status` được gọi lại từ đổi
tên, đổi kết nối và đổi ngôn ngữ. `_on_cancel` bỏ qua khi có panel. Panel từ trên xuống: tên file
(chỉ khi > 1 file; tối đa `offer.LIST_MAX` tên nối bằng “ · ”, rồi “… và k file khác”), dòng mất
kết nối, “Lưu vào” / “Đang đổi sang …” kèm “Đổi…”, dòng “Chờ đổi thư mục nhận xong” khi đang đổi, ô
“Luôn nhận từ thiết bị này”, [Từ chối] [Nhận] (Nhận là nút chính; tắt khi đang đổi thư mục). Bấm
Nhận / Từ chối: tiêu điểm về bong bóng, tắt hai nút ngay rồi phát `offer_answer(accept)`; panel bị
gỡ khi book báo ANSWERED. Chữ dùng chung với hộp hỏi (`ui.offer`, ngữ cảnh `"Offer"`); panel tự dịch
lại khi `LanguageChange` (bẫy dưới chỉ áp cho lớp con `ChatBubble`).

Chữ trạng thái giữ nguyên chữ của `ui.transfers_view` (ví dụ “Đang gửi” + “42,0% · 85,2 MB/s · còn 1
phút”), trừ lượt đã xong: nhận “Đã lưu”, gửi “Đã gửi” (dòng phụ vẫn “Đã kiểm tra toàn vẹn” hay “Đã
lưu thành …”). Lỗi (`Kind.ERROR`): viền `BubbleEmphasis.DANGER` và câu mvp mục 8 đầy đủ
(`result_message`) màu `text`. Hủy / từ chối: không viền nhấn. Tiêu đề không còn “· tới X / · từ X”
(luồng đã thuộc một máy); tên máy vẫn có trong accessibleName.

**Tiến độ nói đúng sự thật** (spec-hackathon PR-1, dời nguyên từ `TransfersView`): mỗi bong bóng giữ
`shown_bytes`, chỉ tăng, ≤ tổng: `TransferProgress.shown_bytes`, còn ảnh chụp /
`TransferStatusChanged` / `TransferResumed` góp `done_bytes + unsynced_bytes`. Thanh và % đều theo
nó, nên bong bóng chưa kết thúc không bao giờ lùi. % làm tròn xuống và chặn ở 99,9% tới khi xong.
Dòng phụ theo trạng thái: TRANSFERRING “x% · tốc độ · còn …” (tốc độ 0 thì bỏ phần “/s”), nhưng
`idle_seconds` ≥ `STALL_TEXT_AFTER` thì câu đứng yên (bên nhận “x% · Đang chờ dữ liệu…”, bên gửi “x% ·
Đang chờ X phản hồi…”); RECONNECTING “x% · Đang chờ X nối lại…”; VERIFYING “Đang kiểm tra video.mp4…”.
Mỗi nhịp tiến độ chỉ `setValue` khi giá trị thang đổi và `setText` dòng phụ; lúc đổi loại câu (đứng
yên ↔ tốc độ) mới vẽ lại cả trạng thái. Câu tường lửa (`DataUnreachable`) và câu lượt nhận được khôi
phục (`TransferResumed`) giữ tới khi dữ liệu thật sự chảy (`shown_bytes` tăng hay về TRANSFERRING);
`TransferStatusChanged(RECONNECTING)` giữ câu tường lửa (engine báo `DataUnreachable` trước), câu
lượt khôi phục chỉ mất khi trạng thái mới là TRANSFERRING / VERIFYING. Bong bóng đã kết thúc không
đổi nữa (bỏ sự kiện tới muộn); `TransferFinished(SUSPENDED)` bị bỏ qua. Bên nhận xong mà file được
lưu khác tên gốc (`FileDone.path.name` ≠ tên trong `TransferInfo.names`): “Đã lưu thành video (1).mp4 ·
Đã kiểm tra toàn vẹn” hay “Đã lưu n file với tên mới · …”.

**“Gửi lại”** (spec B3 mục 5, 9.1): chỉ hiện khi đủ bốn điều kiện: chiều `SEND`, đã kết thúc, kết
quả khác `DONE` và `UNPAIRED`, và bên điều phối đã nhớ đường dẫn nguồn (`set_resendable(True)`). Xét
cả lúc `set_resendable` lẫn lúc kết thúc, nên thứ tự nào cũng đúng. Bấm được một lần (`resend_clicked`
rồi ẩn).

**“Đổi thư mục nhận”** (`change_dir_button`, spec D4 mục 5.2, 14.5, 14.13; mvp mục 8): chỉ hiện khi
chiều `RECEIVE`, đã kết thúc với `REJECTED_NO_SPACE`, `REJECTED_FILE_TOO_LARGE`, `DISK_FAILED` hay
`RECEIVE_DIR_MISSING`, và thư mục nhận hiện tại (`set_current_receive_dir`, `ui.chat` gọi cho mọi bong
bóng mỗi khi thư mục nhận đổi) vẫn là thư mục lúc lượt kết thúc (`finished_receive_dir`, lấy từ
`BubbleContext.receive_dir` lúc `finish`; None thì không hiện). Đổi sang thư mục khác thì nút ẩn.
Câu kết quả của bong bóng đã kết thúc nêu `finished_receive_dir`, không nêu thư mục hiện tại. Bấm →
`change_dir_clicked` (không giới hạn số lần; bên điều phối chỉ mở một hộp chọn). `HistoryBubble` không
có nút này.

**Trình đọc màn hình**: câu tóm tắt qua `ChatBubble.set_summary` (accessibleName): “Gửi tới X” /
“Nhận từ X”, tên file, cỡ, trạng thái, % nguyên (đang chạy) hay dòng phụ (chờ, kết thúc), giờ. Chỉ
đặt lại khi loại trạng thái, nhãn, % nguyên hay câu phụ không phải tiến độ đổi, không theo từng nhịp
tốc độ. Có panel lời mời thì câu tóm tắt thêm “Lời mời nhận file. Dùng Tab để tới nút Nhận hay Từ
chối.” Mọi trạng thái là icon + chữ, không chỉ màu (mvp N12). Bong bóng nhận tiêu điểm bằng chuột hay
bằng code (`ClickFocus`; Tab do `ui.chat` lo, roving tabindex: bong bóng rồi các nút của nó theo
`focus_buttons()`, với panel lời mời là Đổi…, ô tick, Từ chối, Nhận) và vẽ vòng tiêu điểm 2 px
`theme.focus_ring_color` thụt vào 3 px, sau nền và viền của `ChatBubble`.

**Bẫy**: `ChatBubble.__init__` gọi `self.retranslate()` trước khi lớp con dựng xong, nên lớp con
**không ghi đè `retranslate`**; chữ dựng trong `_render()`, gọi từ `changeEvent` sau
`super().changeEvent` (LanguageChange). Icon chỉ có cỡ 20 (`icons.SIZES`): icon trạng thái 16 px là
pixmap 20 thu vào nhãn 16×16.

**`HistoryBubble`**: chiều theo `entry.direction`; tên `file_label(names[0])` khi một file, không thì
“n file”; dòng phụ “cỡ · HH:mm”; trạng thái “Đã lưu” / “Đã gửi” khi xong, còn lại `result_status`,
giá trị `result` lạ → “Lỗi” và viền DANGER (`Kind.ERROR`). Không có “Gửi lại”. “Hiện trong thư mục” chỉ khi
`saved_path` tuyệt đối, và đường dẫn UNC chỉ khi thư mục nhận hiện tại nằm cùng `\\server\\share`
(`can_open_saved`, so chuỗi sau `normcase`, không chạm đĩa).

**`ClipboardNote`** (mvp F8): dòng mảnh báo clipboard vừa nhận từ máy kia, **không** phải
`ChatBubble` (không nền bong bóng, không hướng gửi/nhận), căn trái: icon `clipboard_paste`, dòng 1
“Clipboard · đã chép vào máy này” hay “Clipboard · chưa chép được vào máy này” (kèm nút “Thử lại”,
`retry_clicked`), dòng 2: văn bản → dòng không trắng đầu tiên của `preview` (ký tự điều khiển, vô
hình, đổi hướng chữ → U+FFFD qua `send.printable`, tối đa `NOTE_PREVIEW_CHARS`, cắt cuối “…” theo bề
ngang), ảnh → “Ảnh {w} × {h} · {cỡ}”; không có `preview` / `image_size` (ghi lỗi) → “Văn bản · {cỡ}” /
“Ảnh · {cỡ}”. `set_unavailable()` (“Thử lại” trả `NOTHING_TO_RETRY`): dòng 2 “Clipboard này không
còn để chép lại.”, ẩn nút. Tên trợ năng “Clipboard từ {tên}: {dòng 1}. {dòng 2}”. Nhận tiêu điểm như
bong bóng (`ClickFocus`, vòng tiêu điểm 2 px, `focus_buttons()`). Nội dung chỉ ở RAM của widget, không
ghi đĩa, không tooltip.

**Chuyển động** (spec G4, `ui.chat_motion`): `ui.chat` gán `_Bubble.motion` (`ThreadMotion` của luồng)
khi chèn bong bóng, gỡ khi bỏ. Phần vẽ đọc trạng thái lúc vẽ qua ba móc: `ChatBubble.motion_paint` (nền
phủ `success` khi vừa xong, viền nhấn nháy khi có lời mời), `_IconLabel.sweep` (dấu tích quét lộ, chỉ
`status_icon`) và `BubbleBar.display_fraction` (giá trị vẽ của tween; `value()` vẫn là số thật). Hết
trạng thái thì vẽ y như không có chuyển động. Kích hoạt: `raise_shown(…, animate=True)` khi thanh tăng
(`load_snapshot` truyền False); `finish` bỏ tween thanh rồi DONE → `done`, ERROR → `fail` (hủy hay từ chối
không có); `set_offer` khi vừa dựng panel lần đầu → `offer` (cờ `_offer_flashed`, đặt cả khi không được
hoạt ảnh, nên mỗi bong bóng nháy tối đa một lần). `render_status` không bao giờ kích hoạt (nó được gọi
lại khi đổi tên, kết nối, ngôn ngữ).

Chữ máy kia (tên máy, tên file) qua `texts.peer_label` / `texts.file_label`, mọi nhãn
`Qt.PlainText`, không tooltip chứa chữ máy kia. Chuỗi mới ở ngữ cảnh `"Chat"`, gọi lúc dùng; câu mvp
mục 8 lấy từ `ui.transfers_view` (ngữ cảnh `"Transfers"`, không chép lại).
"""

from __future__ import annotations

from teleport.ui.chat_bubbles_base import (
    _ARCHIVE as _ARCHIVE,
)
from teleport.ui.chat_bubbles_base import (
    _AUDIO as _AUDIO,
)
from teleport.ui.chat_bubbles_base import (
    _CHANGE_DIR_RESULTS as _CHANGE_DIR_RESULTS,
)
from teleport.ui.chat_bubbles_base import (
    _FOCUS_INSET as _FOCUS_INSET,
)
from teleport.ui.chat_bubbles_base import (
    _ICON as _ICON,
)
from teleport.ui.chat_bubbles_base import (
    _IMAGE as _IMAGE,
)
from teleport.ui.chat_bubbles_base import (
    _MAX_EXPANDED_FILES as _MAX_EXPANDED_FILES,
)
from teleport.ui.chat_bubbles_base import (
    _PALETTE_EVENTS as _PALETTE_EVENTS,
)
from teleport.ui.chat_bubbles_base import (
    _STATUS_ICON as _STATUS_ICON,
)
from teleport.ui.chat_bubbles_base import (
    _VIDEO as _VIDEO,
)
from teleport.ui.chat_bubbles_base import (
    BUBBLE_MIN_WIDTH as BUBBLE_MIN_WIDTH,
)
from teleport.ui.chat_bubbles_base import (
    CLUSTER_GAP_SECONDS as CLUSTER_GAP_SECONDS,
)
from teleport.ui.chat_bubbles_base import (
    MESSAGE_GAP_NORMAL as MESSAGE_GAP_NORMAL,
)
from teleport.ui.chat_bubbles_base import (
    MESSAGE_GAP_SEPARATOR as MESSAGE_GAP_SEPARATOR,
)
from teleport.ui.chat_bubbles_base import (
    MESSAGE_GAP_TIGHT as MESSAGE_GAP_TIGHT,
)
from teleport.ui.chat_bubbles_base import (
    MESSAGE_GAP_WIDE as MESSAGE_GAP_WIDE,
)
from teleport.ui.chat_bubbles_base import (
    NOTE_PREVIEW_CHARS as NOTE_PREVIEW_CHARS,
)
from teleport.ui.chat_bubbles_base import (
    SEPARATOR_GAP as SEPARATOR_GAP,
)
from teleport.ui.chat_bubbles_base import (
    WIDE_GAP_SECONDS as WIDE_GAP_SECONDS,
)
from teleport.ui.chat_bubbles_base import (
    BubbleBar as BubbleBar,
)
from teleport.ui.chat_bubbles_base import (
    BubbleContext as BubbleContext,
)
from teleport.ui.chat_bubbles_base import (
    TimeSeparator as TimeSeparator,
)
from teleport.ui.chat_bubbles_base import (
    _Bubble as _Bubble,
)
from teleport.ui.chat_bubbles_base import (
    _button as _button,
)
from teleport.ui.chat_bubbles_base import (
    _ElidedLabel as _ElidedLabel,
)
from teleport.ui.chat_bubbles_base import (
    _format_file_list as _format_file_list,
)
from teleport.ui.chat_bubbles_base import (
    _IconLabel as _IconLabel,
)
from teleport.ui.chat_bubbles_base import (
    _label as _label,
)
from teleport.ui.chat_bubbles_base import (
    _peer_text as _peer_text,
)
from teleport.ui.chat_bubbles_base import (
    _routed_subfolder as _routed_subfolder,
)
from teleport.ui.chat_bubbles_base import (
    _SpeedSparkline as _SpeedSparkline,
)
from teleport.ui.chat_bubbles_base import (
    _ThumbLabel as _ThumbLabel,
)
from teleport.ui.chat_bubbles_base import (
    _unc_share as _unc_share,
)
from teleport.ui.chat_bubbles_base import (
    _weak_call as _weak_call,
)
from teleport.ui.chat_bubbles_base import (
    can_open_saved as can_open_saved,
)
from teleport.ui.chat_bubbles_base import (
    change_dir_text as change_dir_text,
)
from teleport.ui.chat_bubbles_base import (
    clock_text as clock_text,
)
from teleport.ui.chat_bubbles_base import (
    file_icon as file_icon,
)
from teleport.ui.chat_bubbles_base import (
    files_text as files_text,
)
from teleport.ui.chat_bubbles_base import (
    message_gap as message_gap,
)
from teleport.ui.chat_bubbles_base import (
    needs_separator as needs_separator,
)
from teleport.ui.chat_bubbles_base import (
    paint_thin_bar as paint_thin_bar,
)
from teleport.ui.chat_bubbles_base import (
    separator_text as separator_text,
)
from teleport.ui.chat_bubbles_base import (
    set_tone as set_tone,
)
from teleport.ui.chat_bubbles_items import (
    ClipboardNote as ClipboardNote,
)
from teleport.ui.chat_bubbles_items import (
    HistoryBubble as HistoryBubble,
)
from teleport.ui.chat_bubbles_items import (
    PendingBubble as PendingBubble,
)
from teleport.ui.chat_bubbles_items import (
    TextBubble as TextBubble,
)
from teleport.ui.chat_bubbles_items import (
    _result_of as _result_of,
)
from teleport.ui.chat_bubbles_items import (
    clipboard_detail as clipboard_detail,
)
from teleport.ui.chat_bubbles_items import (
    clipboard_title as clipboard_title,
)
from teleport.ui.chat_bubbles_items import (
    clipboard_unavailable_text as clipboard_unavailable_text,
)
from teleport.ui.chat_bubbles_items import (
    preview_line as preview_line,
)
from teleport.ui.chat_bubbles_transfer import (
    OfferPanel as OfferPanel,
)
from teleport.ui.chat_bubbles_transfer import (
    TransferBubble as TransferBubble,
)
from teleport.ui.widgets import ChatBubble as ChatBubble
