"""Ghép đôi và hủy ghép đôi trên giao diện (mvp F3, mục 7.2, mục 8; spec hackathon PR2).

Ba phần:

- **Hàm chữ** (`prompt_header`, `code_text`, `code_warning`, `peer_lines`, `outcome_text`, …):
  thuần, gọi lúc dùng, mọi chuỗi qua `QCoreApplication.translate("Pairing", …)` (chuỗi nguồn
  tiếng Việt), chèn giá trị một lượt bằng `texts.fill`. Chữ do máy kia đặt (tên) luôn qua
  `texts.peer_label` (`display_name`: ≤ 32 cột, ký tự trống thành `·`, ký tự điều khiển thành
  U+FFFD) và nằm trong “…”.
- **`PairingDialog`**: hộp mvp mục 7.2, theo đúng bố cục chống giả mã: tiêu đề cửa sổ chỉ
  “Ghép đôi”; dòng đầu cố định theo vai; một nhãn chữ lớn CHỈ có mã; cảnh báo nhiều mã ngay dưới
  mã; rồi mới tới tên máy kia; rồi đếm ngược hạn xác nhận; cuối cùng là nút. Mã là `CodeLabel`
  (objectName `pairingCode`, `text()` vẫn là `format_code`, ví dụ `382 104`) vẽ thành hai nhóm ba ô bo
  góc (khoảng giữa hai nhóm gấp đôi), màu từ `theme.tokens_for`; chữ không đúng 6 chữ số thì vẽ như
  `QLabel` thường. Đếm ngược (spec B4 mục 3.7): thanh mảnh `pairingCountdown` (`CountdownBar` vẽ
  tay, thang 0…1000, không chữ, không lộ giá trị cho trợ năng, tên trợ năng “Thời gian còn lại để xác
  nhận”) và nhãn `pairingCountdownText` “Còn n giây để xác
  nhận”; `QTimer` con của hộp mỗi `COUNTDOWN_TICK_MS`, đọc `clock` tiêm được (cùng đồng hồ với
  `expires_at`), chỉ `setText` / `setValue` khi số giây / giá trị thang đổi; thang là
  `max(CONFIRM_TIMEOUT, thời gian còn lại lúc mở)`. Còn ≤ `COUNTDOWN_WARN_SECONDS` giây thì nhãn
  `tone=warning` (thanh vẫn ngắn dần, không chỉ dựa vào màu). Mô tả trợ năng của thanh chỉ cập nhật
  ở các mốc `COUNTDOWN_ANNOUNCE`, không theo từng giây. Hết hạn vẫn do `PairingController` đóng hộp.
  Không cha, `NonModal`, `WA_DeleteOnClose`, mở bằng `show()` +
  `raise_()` + `activateWindow()`, không bao giờ `exec()`. Rộng tối thiểu `theme.DIALOG_MIN_WIDTH`
  như hộp nhận file; nút căn phải (“Không trùng”, rồi “Trùng khớp” là nút chính tô màu nhấn; cả hai
  là `buttons.AnimatedButton`). Nút mặc định (Enter) và Esc là “Không trùng” (nút được tô màu không phải
  nút mặc định); **trước khi bấm “Trùng khớp”** đóng bằng nút X cũng là “Không trùng”. Mỗi hộp phát
  `decided` tối đa một lần; `dismiss()` đóng hộp mà không phát (hết hạn, đã có kết quả, thoát).
  **Chờ máy kia sau “Trùng khớp”** (spec G2): bấm “Trùng khớp” (`_confirm`) phát `decided(sid, True)`
  một lần rồi hộp **ở lại**: nút thành “Đang ghép đôi…” kèm vòng quay (`set_running`, mô tả trợ năng
  `pairing_wait_description()`), tiêu điểm ở lại nút đó; “Không trùng” thành “Đóng” (chữ và tên trợ
  năng), vẫn là nút mặc định. Lúc này Enter, Esc, nút X hay “Đóng” chỉ đóng hộp: `done()` không phát
  gì nữa (quyết định đã gửi, không hủy được). Bấm lại (chuột, Space, hay `click()` C++ của trình đọc màn
  hình) bị bỏ qua nhờ cờ `_resolved`. Đếm ngược chạy tiếp; hộp tự đóng khi có kết quả
  (`pairing_finished` → `dismiss()`), hết hạn, `set_host` / `close_all`. Đổi ngôn ngữ thì chữ chờ và
  “Đóng” dịch lại. `accept()` gọi từ code giữ hành vi cũ (phát rồi đóng). Mã thật to, căn giữa;
  dòng hướng dẫn và tên máy kia màu dịu theo vai `PlaceholderText` của bảng màu (`ui.theme`, đủ
  tương phản mvp N12); cảnh báo nhiều mã có biểu tượng cảnh báo, chữ đậm và nền riêng (không chỉ
  dựa vào màu). Chữ chỉ cho trình đọc màn hình nằm ở accessibleName/Description.
- **`PairingProgressDialog`**: hộp “Đang ghép đôi với …” có thanh bận và nút “Hủy”, rộng tối thiểu
  `theme.DIALOG_MIN_WIDTH`.
- Mọi hộp của module (`PairingDialog`, `PairingProgressDialog`, hộp dựng bằng `_new_box`) mờ dần khi
  hiện (`motion.fade_in_on_show`, spec G3); đóng tức thì. Tiêu điểm và trình đọc màn hình không chờ.
- **`PairingController`**: điều phối trên thread Qt. Host là bất cứ gì có signal
  `pairing_prompt`, `pairing_finished` và `call` / `submit` như `bridge.NodeHost` (test dùng host
  giả). `Node` chỉ được chạm bên trong hàm đưa cho `call` / `submit`, chạy trên thread node.

Hành vi chính của `PairingController`:

- `pairing_finished` là nguồn kết quả duy nhất ở cả hai vai (spec D4). Kết quả `on_done` của
  `submit(pair_with)` chỉ dùng để xóa trạng thái việc đang chạy, bắt lỗi tham số / host dừng, và
  phát `job_done(device_id, paired)` đúng một lần khi việc chủ động kết thúc (trừ khi đổi host);
  `paired` chỉ đúng khi PAIRED với chính thiết bị được nhắm (`ui.app` dùng cho “ghép rồi gửi”).
- Hết `expires_at` chỉ đóng hộp, KHÔNG `decide(False)`: lõi tự kết thúc phiên (TIMEOUT) và báo
  qua `pairing_finished`. Sau “Trùng khớp” hộp vẫn đóng đúng ở `expires_at` (mvp mục 7.2) dù lõi còn
  gia hạn `CONFIRM_GRACE` chờ máy kia; kết quả tới sau đó báo như mọi kết quả (dải thông báo hay hộp
  kết quả). Hộp đang chờ sau “Trùng khớp” mà người dùng đóng thì không gửi thêm quyết định nào.
  `expires_at` tính theo `loop.time()` của asyncio, tức `time.monotonic()`; đồng hồ tiêm được qua
  `clock`.
- Ghép bằng IP (`pair_address`) khớp kết quả theo `result.address == ip` hoặc mã máy, không theo
  `session_id`: khi hai bên cùng chủ động, `pair_with` trả kết quả của phiên thay thế ở vai trả
  lời (`port` None). PAIRED thì MỘT `call` vừa `connect_hint(device_id, [ip], port)` vừa đọc lại
  `devices()` (không có NodeEvent khi kho tin cậy đổi).
- Kết quả **thành công** (PAIRED ở cả hai vai, hủy ghép đôi xong) không mở hộp nào: phát
  `notice(câu)` (`ui.app` nối vào thanh thông báo của luồng chat) và `message(câu)`;
  không có cửa sổ Teleport nào đang được dùng (`window_visible` trả False) thì thêm bóng thoại khay
  (`notify`). Máy vừa được ghép đôi rồi nhận file ngay thì chỉ còn hộp nhận file. Hộp kết quả lỗi
  đang mở khi đó bị đóng (câu cũ không còn đúng).
- Kết quả **lỗi**: một hộp kết quả dùng lại, câu mới thay câu cũ (`setText`), không mở hộp thứ hai,
  nên máy lạ dội yêu cầu không làm dội hộp. Phiên ở vai trả lời dừng trước khi hiện mã thì không báo
  gì.
- **Thử lại** (spec D4 mục 5.1, 14.4, 14.9; mvp mục 8): hộp kết quả có [Thử lại] (objectName
  `pairingRetryButton`, `AcceptRole`, nút chính tô màu nhấn) và [Đóng] (`pairingCloseButton`,
  `RejectRole`, Esc) khi câu
  thuộc **việc ghép do máy này chủ động** và outcome là “chưa xong” (`_UNFINISHED`), PEER_BUSY,
  REJECTED, UNREACHABLE hay PROMPT_FAILED. Việc ghép chủ động là: câu hiện từ kết quả `pair_with`
  (`_on_pair_done`, nhánh phiên thay thế), hay `pairing_finished` khớp việc đang chạy (`matched`), hay
  `pairing_finished` ở vai INITIATOR. Vai trả lời không qua hai đường đầu, IDENTITY_*, VERSION_MISMATCH,
  SELF, BUSY, SAVE_FAILED, CANCELLED, “không thấy … nữa” và tham số sai (`ValueError`) thì chỉ có OK.
  Đích thử lại (`_RetryTarget`) lấy từ việc đang chạy nếu khớp, không thì `result.address` /
  `result.port`. Nút mặc định là “Thử lại”, riêng khi đã hiện mã (`code_shown`) là “Đóng” (lần thử mới
  lại hiện mã, người dùng phải so lại). Hai nút là `buttons.AnimatedButton` (chính / phụ), tạo với
  cha là hộp rồi `addButton(nút, vai)`. Hộp dùng lại thì hàng nút dựng lại theo câu mới nhất
  (`result_retry_available`). Bấm “Thử lại” chỉ ghi lại nút đã bấm; việc thử lại chạy trong
  `_result_finished` sau khi `_result_box` đã về None, chỉ khi hộp đó là hộp hiện tại lúc bấm và còn
  host, luôn với host hiện tại: có `ip`/`port` → `pair_address`; không thì `device_lookup(device_id)`
  (`ui.app` truyền `MainWindow.devices.device`) rồi `pair_device`; không thấy máy hay `pair_device`
  không bắt đầu được mà không vì bận → `device_gone_text` (không nút); đang bận → câu “đang bận” sẵn
  có. Lần thử mới vẫn so mã đầy đủ và vẫn chịu giới hạn bắt tay của node.
- `set_host` / `close_all`: đóng mọi hộp mà không quyết định; sự kiện và `on_done` của host cũ
  tới sau bị bỏ (mỗi lần đổi host tăng một số thế hệ, các callback mang theo số thế hệ cũ).

Bẫy:

- `QLabel` và `QMessageBox` mặc định `AutoText`: chữ có thẻ HTML sẽ bị hiểu là rich text. Mọi
  nhãn, hộp ở đây đặt `Qt.PlainText`. Tooltip và whatsThis luôn là rich text: không bao giờ đặt
  chữ do máy kia đặt vào đó.
- `QDialog.closeEvent` gọi `reject()`, nên đóng hộp bằng code cũng đi qua `done()`: `dismiss()`
  đánh dấu đã xử lý TRƯỚC khi `close()`, không thì đóng vì hết hạn thành `decide(False)`.
- Không `exec()` / `open()` hộp nào: `open()` đổi sang `WindowModal`; mọi hộp ở đây `NonModal`
  và mở bằng `show()`.
- Lời hỏi tới khi cửa sổ chính đang ẩn: Windows chặn cửa sổ giành focus, nên báo thêm bằng bóng
  thoại khay (`notify`).
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QFont,
    QFontMetrics,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from teleport.app.devices import DeviceView
from teleport.app.node import Node
from teleport.app.pairing import PairingFinished, PairingOutcome, PairingPrompt
from teleport.core import pairing as core_pairing  # WARN_RECENT_CODES đọc lúc dùng
from teleport.core.pairing import Role
from teleport.core.pairing_code import format_code
from teleport.ui import motion, sounds, texts, theme
from teleport.ui.buttons import AnimatedButton
from teleport.ui.chat_bubbles import paint_thin_bar, set_tone
from teleport.ui.sounds import SoundCue
from teleport.ui.widgets import style_confirm_box

log = logging.getLogger(__name__)

_CODE_FONT_SCALE = 2.6  # cỡ chữ của mã so với cỡ chữ thường
_MAX_TIMER_MS = 24 * 3600 * 1000  # QTimer nhận int32 mili giây; hạn thật chỉ vài chục giây
COUNTDOWN_TICK_MS = 250  # nhịp đếm ngược của hộp mã
COUNTDOWN_MAX = 1000  # thang của thanh đếm ngược
COUNTDOWN_WARN_SECONDS = 10  # còn từng này giây trở xuống: chữ màu cảnh báo
COUNTDOWN_ANNOUNCE = (30, 10, 5)  # mốc (giây) cập nhật mô tả trợ năng của thanh
_CODE_DIGITS = 6

# Phiên chưa xong vì người dùng hay máy kia (mvp mục 8, hai dòng “chưa xong”).
_UNFINISHED = frozenset(
    {
        PairingOutcome.USER_REJECTED,
        PairingOutcome.TIMEOUT,
        PairingOutcome.PEER_REJECTED,
        PairingOutcome.PEER_TIMEOUT,
        PairingOutcome.PROTOCOL_ERROR,
        PairingOutcome.PEER_INVALID,
        PairingOutcome.PEER_ABORTED,
        PairingOutcome.CONNECTION_LOST,
    }
)
# Outcome có nút “Thử lại” khi thuộc việc ghép do máy này chủ động (spec D4 mục 5.1).
_RETRYABLE = _UNFINISHED | {
    PairingOutcome.PEER_BUSY,
    PairingOutcome.REJECTED,
    PairingOutcome.UNREACHABLE,
    PairingOutcome.PROMPT_FAILED,
}
RETRY_BUTTON_NAME = "pairingRetryButton"
_CLOSE_BUTTON_NAME = "pairingCloseButton"


# =================================================================================================
# Hàm chữ
# =================================================================================================


def _quoted(name: str) -> str:
    """Tên đã qua `peer_label`, trong ngoặc “…” (một lượt `fill`, tên chứa `{x}` không bị thay)."""
    return texts.fill(QCoreApplication.translate("Pairing", "“{name}”"), name=name)


def title() -> str:
    """Tiêu đề hộp mã và hộp kết quả: chỉ “Ghép đôi”, không chứa tên máy kia (mvp mục 7.2)."""
    return QCoreApplication.translate("Pairing", "Ghép đôi")


def prompt_header(role: Role) -> str:
    """Dòng 1 của hộp mã, theo vai (bên trả lời là máy nhận yêu cầu)."""
    if role is Role.RESPONDER:
        return QCoreApplication.translate(
            "Pairing", "Có yêu cầu ghép đôi. Hãy so mã dưới đây với mã trên màn hình máy kia."
        )
    return QCoreApplication.translate("Pairing", "Hãy so mã dưới đây với mã trên màn hình máy kia.")


def code_text(prompt: PairingPrompt) -> str:
    """Chữ của nhãn mã: chỉ có mã, ví dụ `382 104`."""
    return format_code(prompt.code)


def countdown_text(seconds: int) -> str:
    """Nhãn đếm ngược dưới tên máy kia: “Còn n giây để xác nhận”."""
    return QCoreApplication.translate("Pairing", "Còn %n giây để xác nhận", None, max(0, seconds))


def countdown_name() -> str:
    """Tên trợ năng của thanh đếm ngược."""
    return QCoreApplication.translate("Pairing", "Thời gian còn lại để xác nhận")


def code_label_name() -> str:
    """Tên cho trình đọc màn hình của nhãn mã (nhãn cố định của dòng mã ở mvp mục 7.2)."""
    return QCoreApplication.translate("Pairing", "Mã ghép đôi")


def code_warning(prompt: PairingPrompt) -> str | None:
    """Cảnh báo nhiều mã (mvp mục 8, bản giao diện); chỉ ở vai trả lời, từ `WARN_RECENT_CODES` mã."""
    if prompt.role is not Role.RESPONDER or prompt.recent_codes < core_pairing.WARN_RECENT_CODES:
        return None
    return QCoreApplication.translate(
        "Pairing",
        "Cảnh báo: máy này đã hiện %n mã ghép đôi trong 1 phút qua. Nếu bạn không tự ghép đôi nhiều "
        "lần như vậy, có thể có người đang thử giả mạo: hãy bấm “Không trùng”.",
        None,
        prompt.recent_codes,
    )


def peer_lines(prompt: PairingPrompt) -> list[str]:
    """Dòng 4–6 của bảng mvp mục 7.2: tên máy kia tự xưng, tên đã lưu, tên mới."""
    short_id = prompt.peer_device_id[:8]
    name = texts.peer_label(prompt.peer_name, prompt.peer_device_id)
    lines = [
        texts.fill(
            QCoreApplication.translate("Pairing", "Máy kia tự xưng là “{name}” (mã máy {id}, {address})."),
            name=name,
            id=short_id,
            address=prompt.address,
        )
    ]
    if prompt.known_name is not None:
        known = texts.peer_label(prompt.known_name, prompt.peer_device_id)
        lines.append(
            texts.fill(
                QCoreApplication.translate(
                    "Pairing", "Máy này đã ghép đôi với mã máy {id} trước đây, tên đã lưu: “{known}”."
                ),
                id=short_id,
                known=known,
            )
        )
        # Ghép đôi lại cập nhật tên theo hello ở cả hai vai (protocol mục 5.5).
        if prompt.known_name != prompt.peer_name:
            lines.append(
                texts.fill(
                    QCoreApplication.translate("Pairing", "Ghép đôi xong, tên sẽ đổi thành “{name}”."),
                    name=name,
                )
            )
    return lines


def _result_target(result: PairingFinished, target: str | None) -> str:
    """`ip:port` khi biết cổng (của kết quả, hay cái UI tự giữ), không thì địa chỉ."""
    if result.port is not None:
        return f"{result.address}:{result.port}"
    if target is not None:
        return target
    return result.address


def _result_name(result: PairingFinished, target: str | None) -> str:
    """X của mvp mục 8: tên máy kia tự xưng → tên đã lưu → `target` → địa chỉ (chưa có ngoặc)."""
    device_id = result.peer_device_id or ""
    if result.peer_name:
        return texts.peer_label(result.peer_name, device_id)
    if result.known_name:
        return texts.peer_label(result.known_name, device_id)
    if target is not None:
        return target
    return result.address


def outcome_text(result: PairingFinished, *, target: str | None = None) -> str | None:
    """Câu mvp mục 8 cho kết quả ghép đôi; None khi không cần báo.

    `target`: “ip:port” giao diện tự giữ khi ghép bằng IP (dùng khi `result.port` là None, ví dụ
    phiên thay thế ở vai trả lời). Không báo: CANCELLED (người dùng tự hủy hay app đang thoát), và
    phiên ở vai trả lời dừng trước khi hiện mã (mvp: máy nhận “không cần làm gì”; máy lạ không
    dội được hộp).
    """
    outcome = result.outcome
    where = _result_target(result, target)
    x = _quoted(_result_name(result, target))
    responder = result.role is Role.RESPONDER
    tr = QCoreApplication.translate
    if outcome is PairingOutcome.PAIRED:
        if result.device is not None:
            x = _quoted(texts.peer_label(result.device.name, result.device.device_id))
        return texts.fill(tr("Pairing", "Đã ghép đôi với {name}."), name=x)
    if outcome in _UNFINISHED:
        if result.code_shown:
            return texts.fill(
                tr(
                    "Pairing",
                    "Ghép đôi với {name} chưa xong. Nếu mã trên hai máy khác nhau, "
                    "có thể có người đang giả mạo.",
                ),
                name=x,
            )
        if responder:
            return None
        return texts.fill(
            tr("Pairing", "Ghép đôi với {name} chưa xong vì phiên dừng trước khi hiện mã. Hãy thử lại."),
            name=x,
        )
    if outcome is PairingOutcome.IDENTITY_CONFLICT:
        known = (
            _quoted(texts.peer_label(result.known_name, result.peer_device_id or ""))
            if result.known_name
            else x
        )
        if responder:
            return texts.fill(
                tr(
                    "Pairing",
                    "Một máy chưa xác minh tự xưng là {known} nhưng dùng danh tính khác với lúc ghép đôi. "
                    "Có thể có người đang giả mạo máy đó. Yêu cầu ghép đôi đã bị chặn.",
                ),
                known=known,
            )
        return "\n".join(
            [
                texts.fill(
                    tr(
                        "Pairing",
                        "{known} đang dùng một danh tính khác với lúc ghép đôi. "
                        "Có thể có người đang giả mạo máy này. Kết nối đã bị chặn.",
                    ),
                    known=known,
                ),
                tr(
                    "Pairing",
                    "Muốn ghép đôi lại thì hãy hủy ghép đôi mục cũ trước "
                    "(chuột phải vào thiết bị → Hủy ghép đôi…).",
                ),
            ]
        )
    if outcome in (PairingOutcome.PEER_BUSY, PairingOutcome.REJECTED):
        return texts.fill(
            tr(
                "Pairing",
                "{name} đang bận hoặc vừa có một lần ghép đôi không thành. Hãy chờ một lát rồi thử lại.",
            ),
            name=x,
        )
    if outcome is PairingOutcome.UNREACHABLE:
        return unreachable_text(where)
    if outcome is PairingOutcome.IDENTITY_MISMATCH:
        return texts.fill(
            tr(
                "Pairing",
                "Thiết bị ở {target} gửi danh tính không hợp lệ nên kết nối đã bị chặn. "
                "Có thể có người đang giả mạo.",
            ),
            target=where,
        )
    if outcome is PairingOutcome.VERSION_MISMATCH:
        return texts.fill(
            tr(
                "Pairing",
                "{name} đang dùng phiên bản Teleport khác. Hãy cập nhật cả hai máy lên cùng phiên bản.",
            ),
            name=x,
        )
    if outcome is PairingOutcome.SELF:
        return tr("Pairing", "Đó là chính máy này. Hãy nhập địa chỉ của máy kia.")
    if outcome is PairingOutcome.BUSY:
        return busy_text()
    if outcome is PairingOutcome.SAVE_FAILED:
        return texts.fill(
            tr(
                "Pairing",
                "Đã xác nhận ghép đôi với {name} nhưng không lưu được danh sách thiết bị đã ghép đôi. "
                "Hãy kiểm tra quyền ghi thư mục cấu hình rồi ghép đôi lại.",
            ),
            name=x,
        )
    if outcome is PairingOutcome.PROMPT_FAILED:
        return tr("Pairing", "Không hiện được mã ghép đôi trên máy này nên đã hủy ghép đôi. Hãy thử lại.")
    return None  # CANCELLED


def unreachable_text(target: str) -> str:
    """Câu UNREACHABLE (mvp mục 8) tới `target` (“ip:cổng” hay tên đã qua `peer_label`); dùng cả ở
    hộp “Kết nối bằng IP…” của `ui.diagnose`."""
    return texts.fill(
        QCoreApplication.translate(
            "Pairing",
            "Không kết nối được tới {target}. Hãy kiểm tra Teleport đang chạy trên máy đó, "
            "hai máy dùng chung một mạng, và tường lửa cho phép Teleport.",
        ),
        target=target,
    )


def busy_text() -> str:
    """Câu BUSY (mvp mục 8): máy này đang có một phiên ghép đôi khác."""
    return QCoreApplication.translate("Pairing", "Máy này đang có một phiên ghép đôi khác. Hãy thử lại sau.")


def pairing_progress_text(name: str) -> str:
    """Hộp tiến độ khi máy này chủ động ghép đôi; `name` đã qua `peer_label` hoặc là “ip:port”."""
    return texts.fill(QCoreApplication.translate("Pairing", "Đang ghép đôi với {name}…"), name=_quoted(name))


def cancel_button_text() -> str:
    """Nút “Hủy” của hộp tiến độ."""
    return QCoreApplication.translate("Pairing", "Hủy")


def device_gone_text(name: str) -> str:
    """Thiết bị không còn online lúc bắt đầu ghép đôi (radar có thể giữ IP cũ)."""
    return texts.fill(
        QCoreApplication.translate("Pairing", "Không thấy {name} trong mạng nữa. Hãy thử lại."),
        name=_quoted(name),
    )


def repair_offline_text(name: str) -> str:
    """“Ghép đôi lại” khi radar không thấy thiết bị (mDNS bị chặn): mời nhập IP; `name` qua `peer_label`."""
    return texts.fill(
        QCoreApplication.translate(
            "Pairing",
            "Không thấy {name} trong mạng. Nếu mạng chặn việc tìm thiết bị, "
            "hãy nhập địa chỉ IP của máy đó để ghép đôi lại.",
        ),
        name=_quoted(name),
    )


def close_button_text() -> str:
    """Nút “Đóng” của hộp kết quả khi có “Thử lại”."""
    return QCoreApplication.translate("Pairing", "Đóng")


def reject_button_text() -> str:
    return QCoreApplication.translate("Pairing", "Không trùng")


def pairing_wait_text() -> str:
    """Chữ (và tên trợ năng) của nút “Trùng khớp” khi đang chờ máy kia."""
    return QCoreApplication.translate("Pairing", "Đang ghép đôi…")


def pairing_wait_description() -> str:
    """Mô tả trợ năng của nút “Trùng khớp” khi đang chờ máy kia."""
    return QCoreApplication.translate("Pairing", "Đã xác nhận mã. Đang chờ máy kia xác nhận.")


def accept_button_text() -> str:
    return QCoreApplication.translate("Pairing", "Trùng khớp")


def unpair_title() -> str:
    """Tiêu đề hộp xác nhận hủy ghép đôi."""
    return QCoreApplication.translate("Pairing", "Hủy ghép đôi")


def unpair_confirm_text(name: str) -> str:
    """Câu hỏi xác nhận hủy ghép đôi; `name` đã qua `peer_label`."""
    return texts.fill(
        QCoreApplication.translate(
            "Pairing",
            "Hủy ghép đôi với {name}? Hai máy sẽ không gửi file cho nhau được nữa cho tới khi ghép đôi lại.",
        ),
        name=_quoted(name),
    )


def unpair_clear_history_text() -> str:
    """Ô trong hộp hủy ghép đôi (bật sẵn): xóa luôn lịch sử truyền file với máy đó (mvp F5)."""
    return QCoreApplication.translate("Pairing", "Xóa cả lịch sử truyền file với máy này")


def unpair_accept_text() -> str:
    """Nút đồng ý hủy ghép đôi."""
    return QCoreApplication.translate("Pairing", "Hủy ghép đôi")


def unpair_decline_text() -> str:
    """Nút không hủy (mặc định)."""
    return QCoreApplication.translate("Pairing", "Không")


def unpaired_text(name: str) -> str:
    return texts.fill(
        QCoreApplication.translate("Pairing", "Đã hủy ghép đôi với {name}."), name=_quoted(name)
    )


def unpair_failed_text(name: str) -> str:
    return texts.fill(
        QCoreApplication.translate("Pairing", "Không hủy ghép đôi được với {name}. Hãy thử lại."),
        name=_quoted(name),
    )


def prompt_notification() -> tuple[str, str]:
    """(tiêu đề, chữ) bóng thoại khay khi có lời hỏi ghép đôi mà cửa sổ chính đang ẩn."""
    return (
        texts.APP_NAME,
        QCoreApplication.translate("Pairing", "Có yêu cầu ghép đôi"),
    )


# =================================================================================================
# Hộp mã (mvp mục 7.2)
# =================================================================================================


def _plain_label(object_name: str) -> QLabel:
    label = QLabel()
    label.setObjectName(object_name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class CountdownBar(QWidget):
    """Thanh đếm ngược mảnh 6 px, vẽ tay (`chat_bubbles.paint_thin_bar`); thang `minimum()…maximum()`.

    Cố ý KHÔNG phải `QProgressBar`: thanh đó lộ giá trị cho trình đọc màn hình và phát sự kiện đổi giá
    trị mỗi lần `setValue` (mỗi nhịp `COUNTDOWN_TICK_MS`), nên NVDA bíp liên tục (mvp N12). Trợ năng
    chỉ thấy tên và mô tả (`setAccessibleDescription` ở các mốc `COUNTDOWN_ANNOUNCE`) cùng nhãn chữ
    đếm ngược ngay dưới."""

    HEIGHT = 6

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._minimum = 0
        self._maximum = COUNTDOWN_MAX
        self._value = COUNTDOWN_MAX
        self.setFixedHeight(self.HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def minimum(self) -> int:
        return self._minimum

    def maximum(self) -> int:
        return self._maximum

    def value(self) -> int:
        return self._value

    def setRange(self, minimum: int, maximum: int) -> None:
        self._minimum, self._maximum = int(minimum), max(int(minimum), int(maximum))
        self.setValue(self._value)

    def setValue(self, value: int) -> None:
        value = max(self._minimum, min(self._maximum, int(value)))
        if value != self._value:
            self._value = value
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        span = max(1, self._maximum - self._minimum)
        frac = (self._value - self._minimum) / span
        t = theme.tokens_for(self)
        color = t.accent_strong
        if frac <= 0.3:
            color = theme.blend(t.accent_strong, t.warning, min(1.0, (0.3 - frac) / 0.3))
        paint_thin_bar(self, frac, color=color)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self.update()


class CodeLabel(QLabel):
    """Nhãn mã ghép đôi vẽ thành 6 ô (2 nhóm × 3); `text()` vẫn là chữ thuần `format_code`."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._reveal = 1.0
        self._revealed_digits = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(False)

    def setText(self, text: str) -> None:
        super().setText(text)
        d = self.digits()
        if d is not None and d != self._revealed_digits:
            if self.isVisible() and motion.should_animate():
                self._revealed_digits = d
                self._start_reveal()
            else:
                self._reveal = 1.0
        elif d is None:
            self._revealed_digits = ""
            self._reveal = 1.0

    def _start_reveal(self) -> None:
        self._reveal = 0.0
        motion.animate_value(self, 0.0, 1.0, motion.NORMAL, self._set_reveal, key="code_reveal")

    def _set_reveal(self, value: object) -> None:
        self._reveal = max(0.0, min(1.0, float(value) if isinstance(value, (int, float)) else 1.0))
        self.update()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        d = self.digits()
        if d is not None and d != self._revealed_digits and motion.should_animate():
            self._revealed_digits = d
            self._start_reveal()

    def digits(self) -> str | None:
        """6 chữ số ASCII của mã, hay None khi chữ không đúng dạng (vẽ như `QLabel` thường)."""
        raw = self.text().replace(" ", "")
        if len(raw) == _CODE_DIGITS and raw.isascii() and raw.isdigit():
            return raw
        return None

    def _digit_font(self) -> QFont:
        font = QFont(self.font())
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0)
        return font

    def _metrics(self) -> tuple[int, int, int]:
        """(rộng ô, cao ô, khoảng giữa hai ô) theo font hiện tại."""
        metrics = QFontMetrics(self._digit_font())
        digit = max(metrics.horizontalAdvance(c) for c in "0123456789")
        pad = max(4, round(metrics.height() * 0.22))
        gap = max(6, round(digit * 0.4))
        return digit + 2 * pad, metrics.height() + pad, gap

    def sizeHint(self) -> QSize:
        if self.digits() is None:
            return super().sizeHint()
        box_w, box_h, gap = self._metrics()
        # 6 ô, 4 khoảng thường, 1 khoảng giữa hai nhóm gấp đôi; thêm 2 px cho viền.
        return QSize(6 * box_w + 6 * gap + 2, box_h + 2)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint() if self.digits() is not None else super().minimumSizeHint()

    def paintEvent(self, event: QPaintEvent) -> None:
        digits = self.digits()
        if digits is None:
            super().paintEvent(event)
            return
        t = theme.tokens_for(self)
        box_w, box_h, gap = self._metrics()
        total = 6 * box_w + 6 * gap
        left = (self.width() - total) / 2
        top = (self.height() - box_h) / 2
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(self._digit_font())
            x = left
            for index, digit in enumerate(digits):
                if index == 3:
                    x += gap  # khoảng giữa hai nhóm gấp đôi
                rect = QRectF(x + 0.5, top + 0.5, box_w - 1, box_h - 1)
                if self._reveal < 1.0:
                    local = max(0.0, min(1.0, (self._reveal - index * 0.08) / 0.52))
                else:
                    local = 1.0
                painter.save()
                if local < 1.0:
                    painter.setOpacity(painter.opacity() * local)
                    painter.translate(0.0, (1.0 - local) * motion.MAX_SHIFT_PX)
                painter.setPen(QPen(t.border_strong, 1))
                painter.setBrush(t.surface_raised)
                painter.drawRoundedRect(rect, theme.RADIUS_CARD, theme.RADIUS_CARD)
                painter.setPen(t.text)
                painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), digit)
                painter.restore()
                x += box_w + gap
        finally:
            painter.end()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self.update()


class PairingDialog(QDialog):
    """Hộp so mã của một phiên ghép đôi; `decided(session_id, accepted)` phát tối đa một lần."""

    decided = Signal(int, bool)

    def __init__(self, prompt: PairingPrompt, *, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(None)
        motion.fade_in_on_show(self)  # mờ dần khi hiện (spec G3); đóng tức thì
        motion.dim_parent_on_show(self)
        self._prompt = prompt
        self._clock = clock
        self._resolved = False  # đã quyết định hoặc đã đóng không quyết định
        self._confirmed = False  # đã bấm “Trùng khớp”, đang chờ máy kia
        self._shown_seconds: int | None = None
        self._announced: int | None = None  # mốc `COUNTDOWN_ANNOUNCE` đã báo cho trình đọc màn hình
        self._announce_set = False  # đã đặt mô tả trợ năng lần đầu
        remaining = max(0.0, prompt.expires_at - clock())
        self._scale = max(float(core_pairing.CONFIRM_TIMEOUT), remaining, 1e-3)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        # Dòng hướng dẫn và dòng tên máy kia: màu dịu (vai PlaceholderText của theme, vẫn đủ tương
        # phản mvp N12), căn giữa như mã.
        self._header = _plain_label("pairingHeader")
        self._header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._header.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self._code = CodeLabel()
        self._code.setObjectName("pairingCode")
        self._code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = self._code.font()
        base = font.pointSizeF() if font.pointSizeF() > 0 else 10.0
        font.setPointSizeF(base * _CODE_FONT_SCALE)
        font.setBold(True)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, base * 0.3)
        self._code.setFont(font)
        # Cảnh báo nhiều mã: biểu tượng cảnh báo + chữ đậm trên nền khác màu (vai của theme),
        # không chỉ dựa vào màu; luôn ngay dưới mã.
        self._warning_box = QFrame()
        self._warning_box.setObjectName("pairingWarningBox")
        self._warning_box.setFrameShape(QFrame.Shape.StyledPanel)
        self._warning_box.setBackgroundRole(QPalette.ColorRole.AlternateBase)
        self._warning_box.setAutoFillBackground(True)
        icon = _plain_label("pairingWarningIcon")
        icon.setPixmap(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning).pixmap(QSize(24, 24))
        )
        icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._warning = _plain_label("pairingWarning")
        warning_font = self._warning.font()
        warning_font.setBold(True)
        self._warning.setFont(warning_font)
        warning_row = QHBoxLayout(self._warning_box)
        warning_row.addWidget(icon)
        warning_row.addWidget(self._warning, 1)
        self._peer = _plain_label("pairingPeer")
        self._peer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._peer.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        # Đếm ngược hạn xác nhận: thanh ngắn dần và chữ (không chỉ dựa vào màu).
        self.countdown_bar = CountdownBar()
        self.countdown_bar.setObjectName("pairingCountdown")
        self.countdown_bar.setRange(0, COUNTDOWN_MAX)
        self.countdown_bar.setValue(COUNTDOWN_MAX)
        self.countdown_label = _plain_label("pairingCountdownText")
        self.countdown_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.countdown_label.setFont(theme.font_for(theme.TextStyle.CAPTION, self.countdown_label.font()))
        self.countdown_label.setProperty(theme.TONE_PROPERTY, "muted")
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(COUNTDOWN_TICK_MS)
        self._countdown_timer.timeout.connect(self._tick)
        self.reject_button = AnimatedButton()
        self.reject_button.setObjectName("pairingReject")
        self.accept_button = AnimatedButton(primary=True)
        self.accept_button.setObjectName("pairingAccept")
        # Enter là “Không trùng”: đồng ý phải là một lựa chọn có chủ ý.
        self.reject_button.setAutoDefault(True)
        self.reject_button.setDefault(True)
        self.accept_button.setAutoDefault(False)
        self.accept_button.setDefault(False)
        self.accept_button.setProperty(theme.PRIMARY_PROPERTY, True)  # tô màu nhấn, không phải mặc định
        self.reject_button.clicked.connect(self.reject)
        self.accept_button.clicked.connect(self._confirm)
        self.setMinimumWidth(theme.DIALOG_MIN_WIDTH)

        # Căn phải như hộp nhận file: “Không trùng” rồi “Trùng khớp”.
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.reject_button)
        buttons.addWidget(self.accept_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self._header)
        layout.addSpacing(8)
        layout.addWidget(self._code)
        layout.addWidget(self._warning_box)
        layout.addSpacing(8)
        layout.addWidget(self._peer)
        layout.addSpacing(8)
        layout.addWidget(self.countdown_bar)
        layout.addWidget(self.countdown_label)
        layout.addSpacing(8)
        layout.addLayout(buttons)
        self.setTabOrder(self.reject_button, self.accept_button)
        self.reject_button.setFocus()
        self.retranslate()
        self._countdown_timer.start()

    @property
    def session_id(self) -> int:
        return self._prompt.session_id

    @property
    def prompt(self) -> PairingPrompt:
        return self._prompt

    @property
    def resolved(self) -> bool:
        return self._resolved

    @property
    def confirmed(self) -> bool:
        """Đã bấm “Trùng khớp”, hộp đang chờ máy kia."""
        return self._confirmed

    def _confirm(self) -> None:
        """“Trùng khớp”: phát quyết định một lần rồi ở lại chờ máy kia (xem docstring module)."""
        if self._resolved:
            return  # bấm lần hai (kể cả `click()` C++ của trình đọc màn hình khi nút đang chạy)
        self._resolved = True
        self._confirmed = True
        self.decided.emit(self.session_id, True)
        self._show_waiting()

    def _show_waiting(self) -> None:
        self.accept_button.set_running(True, pairing_wait_text(), pairing_wait_description())
        text = close_button_text()
        self.reject_button.setText(text)
        self.reject_button.setAccessibleName(text)

    def retranslate(self) -> None:
        """Đặt lại mọi chữ (lúc dựng và khi đổi ngôn ngữ)."""
        prompt = self._prompt
        self.setWindowTitle(title())
        self.setAccessibleName(title())
        self._header.setText(prompt_header(prompt.role))
        self._code.setText(code_text(prompt))
        self._code.setAccessibleName(code_label_name())
        self._code.setAccessibleDescription(code_text(prompt))
        warning = code_warning(prompt)
        self._warning.setText(warning or "")
        self._warning.setVisible(warning is not None)
        self._warning_box.setVisible(warning is not None)
        self._peer.setText("\n".join(peer_lines(prompt)))
        self.reject_button.setText(reject_button_text())
        self.accept_button.setText(accept_button_text())
        if self._confirmed:
            self._show_waiting()
        self.countdown_bar.setAccessibleName(countdown_name())
        self._shown_seconds = None  # dựng lại chữ đếm ngược theo ngôn ngữ mới
        self._announce_set = False
        self._tick()

    def remaining(self) -> float:
        """Số giây còn lại để xác nhận (≥ 0), theo `clock`."""
        return max(0.0, self._prompt.expires_at - self._clock())

    def _tick(self) -> None:
        """Một nhịp đếm ngược: chỉ đổi chữ / thanh khi giá trị hiện ra đổi."""
        remaining = self.remaining()
        seconds = math.ceil(remaining)
        value = max(0, min(COUNTDOWN_MAX, round(COUNTDOWN_MAX * remaining / self._scale)))
        if value != self.countdown_bar.value():
            self.countdown_bar.setValue(value)
        if seconds == self._shown_seconds:
            return
        self._shown_seconds = seconds
        text = countdown_text(seconds)
        self.countdown_label.setText(text)
        set_tone(self.countdown_label, "warning" if seconds <= COUNTDOWN_WARN_SECONDS else "muted")
        # Trình đọc màn hình: mô tả của thanh chỉ đổi ở vài mốc, không theo từng giây.
        mark = next((m for m in sorted(COUNTDOWN_ANNOUNCE) if seconds <= m), None)
        if not self._announce_set or mark != self._announced:
            self._announce_set = True
            self._announced = mark
            self.countdown_bar.setAccessibleDescription(text)

    def dismiss(self) -> None:
        """Đóng hộp mà không quyết định (hết hạn, đã có kết quả, thoát)."""
        self._resolved = True
        self._countdown_timer.stop()
        self.close()

    def done(self, result: int) -> None:
        self._countdown_timer.stop()
        if not self._resolved:
            self._resolved = True
            accepted = result in (QDialog.DialogCode.Accepted, QDialog.DialogCode.Accepted.value)
            self.decided.emit(self.session_id, accepted)
        super().done(result)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._countdown_timer.stop()
        super().closeEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DeferredDelete:
            self._countdown_timer.stop()
        return super().event(event)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


class PairingProgressDialog(QDialog):
    """Hộp “Đang ghép đôi với …”: chữ thuần, thanh bận (chỉ báo sống) và nút “Hủy”.

    Không cha, `NonModal`, tự xóa khi đóng. Esc, nút X và “Hủy” đều là `reject()`.
    """

    def __init__(self, name: str) -> None:
        super().__init__(None)
        motion.fade_in_on_show(self)
        motion.dim_parent_on_show(self)
        self._name = name
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.label = _plain_label("pairingProgressText")
        self.bar = QProgressBar()
        self.bar.setObjectName("pairingProgressBar")
        self.bar.setRange(0, 0)  # dạng bận: chưa biết còn bao lâu
        self.bar.setTextVisible(False)
        self.cancel_button = QPushButton()
        self.cancel_button.setObjectName("pairingCancel")
        self.cancel_button.setDefault(True)
        self.cancel_button.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.label)
        layout.addWidget(self.bar)
        layout.addLayout(row)
        self.setMinimumWidth(theme.DIALOG_MIN_WIDTH)
        self.retranslate()

    def text(self) -> str:
        """Câu đang hiện (giống `QMessageBox.text()`, cho test)."""
        return self.label.text()

    def retranslate(self) -> None:
        self.setWindowTitle(title())
        self.setAccessibleName(title())
        text = pairing_progress_text(self._name)
        self.label.setText(text)
        self.bar.setAccessibleName(text)
        self.cancel_button.setText(cancel_button_text())

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()


# =================================================================================================
# Điều phối
# =================================================================================================


class _Job(Protocol):
    """Phần `bridge.SubmitJob` mà controller dùng."""

    @property
    def done(self) -> bool: ...

    def cancel(self) -> None: ...


@dataclass
class _Pairing:
    """Một lần “ghép đôi chủ động” đang chạy (máy này khởi xướng)."""

    generation: int
    label: str  # tên đã qua peer_label, hoặc “ip:port”
    device_id: str | None  # ghép từ radar
    addresses: tuple[str, ...]  # địa chỉ radar đang giữ (để khớp kết quả)
    ip: str | None = None  # ghép bằng IP
    port: int | None = None
    job: _Job | None = None
    cancelled: bool = False
    hinted: bool = False  # đã gọi `connect_hint` tới `ip:port` sau PAIRED

    @property
    def target(self) -> str | None:
        return None if self.ip is None else f"{self.ip}:{self.port}"

    def matches(self, result: PairingFinished) -> bool:
        if self.ip is not None and result.address == self.ip:
            return True
        if self.device_id is not None and result.peer_device_id == self.device_id:
            return True
        return result.address in self.addresses


@dataclass(frozen=True)
class _RetryTarget:
    """Đích của nút “Thử lại”: ghép lại theo IP (`ip`, `port`) hay theo máy (`device_id`)."""

    device_id: str | None
    label: str  # tên đã qua peer_label, hoặc “ip:port”
    ip: str | None
    port: int | None
    code_shown: bool  # lần trước đã hiện mã: nút mặc định là “Đóng”


def _retry_from_pairing(pairing: _Pairing, code_shown: bool) -> _RetryTarget:
    return _RetryTarget(pairing.device_id, pairing.label, pairing.ip, pairing.port, code_shown)


def _retry_button(box: QMessageBox) -> QAbstractButton | None:
    for button in box.buttons():
        if button.objectName() == RETRY_BUTTON_NAME:
            return button
    return None


def _translate_result_buttons(box: QMessageBox) -> None:
    """Chữ (và tên trợ năng) của [Thử lại] [Đóng] theo ngôn ngữ hiện tại."""
    for button in box.buttons():
        name = button.objectName()
        if name == RETRY_BUTTON_NAME:
            text = texts.retry()
        elif name == _CLOSE_BUTTON_NAME:
            text = close_button_text()
        else:
            continue
        button.setText(text)
        button.setAccessibleName(text)


def _translate_result_box(box: QMessageBox, text: str) -> None:
    """Tiêu đề, tên trợ năng và câu của hộp kết quả theo ngôn ngữ hiện tại."""
    box.setWindowTitle(title())
    box.setAccessibleName(title())
    box.setText(text)


def _translate_unpair_box(box: QMessageBox, label: str) -> None:
    """Chữ của hộp xác nhận hủy ghép đôi theo ngôn ngữ hiện tại; `label` đã qua `texts.peer_label`."""
    box.setWindowTitle(unpair_title())
    box.setAccessibleName(unpair_title())
    box.setText(unpair_confirm_text(label))
    check = box.checkBox()
    if check is not None:
        check.setText(unpair_clear_history_text())
        check.setAccessibleName(unpair_clear_history_text())
    for button in box.buttons():
        role = box.buttonRole(button)
        if role == QMessageBox.ButtonRole.DestructiveRole:
            button.setText(unpair_accept_text())
        elif role == QMessageBox.ButtonRole.RejectRole:
            button.setText(unpair_decline_text())


def _outcome_fn(result: PairingFinished, target: str | None) -> Callable[[], str]:
    """Câu kết quả dựng lúc gọi (theo ngôn ngữ hiện tại); chỉ dùng khi `outcome_text` có câu."""
    return lambda: outcome_text(result, target=target) or ""


def _set_result_buttons(box: QMessageBox, retry: _RetryTarget | None) -> None:
    """Dựng lại hàng nút của hộp kết quả: [Thử lại] [Đóng] khi có `retry`, không thì OK."""
    for button in box.buttons():
        if button.objectName() in (RETRY_BUTTON_NAME, _CLOSE_BUTTON_NAME):
            box.removeButton(button)
            button.deleteLater()
    if retry is None:
        if box.button(QMessageBox.StandardButton.Ok) is not None:
            return  # đã là OK: giữ nguyên nút (không giật tiêu điểm)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.setDefaultButton(QMessageBox.StandardButton.Ok)
        box.setEscapeButton(QMessageBox.StandardButton.Ok)
        return
    box.setStandardButtons(QMessageBox.StandardButton.NoButton)
    retry_button = AnimatedButton(texts.retry(), box, primary=True)
    retry_button.setObjectName(RETRY_BUTTON_NAME)
    box.addButton(retry_button, QMessageBox.ButtonRole.AcceptRole)
    close_button = AnimatedButton(close_button_text(), box)
    close_button.setObjectName(_CLOSE_BUTTON_NAME)
    box.addButton(close_button, QMessageBox.ButtonRole.RejectRole)
    _translate_result_buttons(box)
    box.setDefaultButton(close_button if retry.code_shown else retry_button)
    box.setEscapeButton(close_button)


def _new_box(parent: QWidget | None, on_finished: Callable[[QMessageBox], None]) -> QMessageBox:
    """`QMessageBox` không chặn, chữ thuần, tự xóa khi đóng, mờ dần khi hiện."""
    box = QMessageBox(parent)
    motion.fade_in_on_show(box)
    box.setWindowModality(Qt.WindowModality.NonModal)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.finished.connect(lambda _result: on_finished(box))
    return box


def _show(widget: QWidget) -> None:
    widget.show()
    widget.raise_()
    widget.activateWindow()


class PairingController(QObject):
    """Ghép đôi / hủy ghép đôi trên thread Qt: hộp mã, hộp tiến độ, hộp kết quả, hộp xác nhận."""

    devices_changed = Signal(object)  # tuple[DeviceView, ...] đọc lại sau PAIRED / unpair
    message = Signal(str)  # mọi câu kết quả vừa hiện (hộp hay dải thông báo)
    notice = Signal(str)  # câu kết quả thành công (PAIRED, hủy ghép đôi xong): hiện ở dải thông báo
    paired = Signal(str)  # device_id, sau PAIRED (cả hai vai)
    finished = Signal(object)  # PairingFinished, mọi kết quả (cả hai vai)
    prompt_opened = Signal(int)  # session_id vừa mở hộp
    # Việc ghép chủ động (`pair_device` / `pair_address`) kết thúc, mọi đường (kể cả lỗi, hủy):
    # device_id của thiết bị trên radar (None nếu ghép bằng IP), PAIRED hay không.
    job_done = Signal(object, bool)
    # Hủy ghép đôi xong mà có xóa lịch sử (`unpair(..., clear_history=True)`): device_id của máy đó.
    # Trang Cài đặt phát signal cùng tên với None (= toàn bộ). B2/B3 nối để dọn luồng chat.
    history_cleared = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        notify: Callable[[str, str], None] | None = None,
        window_visible: Callable[[], bool] = lambda: True,
        message_parent: Callable[[], QWidget | None] = lambda: None,
        device_lookup: Callable[[str], DeviceView | None] = lambda _id: None,
    ) -> None:
        """`device_lookup`: tra máy theo `device_id` cho nút “Thử lại” khi ghép theo máy."""
        super().__init__(parent)
        self._clock = clock
        self._device_lookup = device_lookup
        self._notify = notify
        self._window_visible = window_visible
        self._message_parent = message_parent
        self._host: Any = None
        self._generation = 0
        self._connections: list[tuple[Any, Callable[..., None]]] = []
        self._dialogs: dict[int, PairingDialog] = {}
        self._pairing: _Pairing | None = None
        self._progress_box: PairingProgressDialog | None = None
        self._progress_closing = False  # đóng hộp tiến độ bằng code, không phải người dùng hủy
        self._result_box: QMessageBox | None = None
        self._result_retry: _RetryTarget | None = None  # đích “Thử lại” của câu đang ở hộp kết quả
        self._result_text: Callable[[], str] = str  # dựng lại câu của hộp kết quả khi đổi ngôn ngữ
        self._unpair_label = ""  # tên máy (đã qua peer_label) của hộp xác nhận hủy ghép đôi
        self._retry_clicked: tuple[QMessageBox, _RetryTarget] | None = None  # đã bấm, chờ hộp đóng
        self._unpair_box: QMessageBox | None = None
        self._unpair_names: dict[str, str] = {}  # device_id → tên đã qua peer_label

    # ---- Thuộc tính --------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """Có một lần ghép đôi chủ động đang chạy."""
        return self._pairing is not None

    @property
    def progress_box(self) -> PairingProgressDialog | None:
        return self._progress_box

    @property
    def result_box(self) -> QMessageBox | None:
        return self._result_box

    @property
    def result_retry_available(self) -> bool:
        """Hộp kết quả đang mở có nút “Thử lại”."""
        box = self._result_box
        return box is not None and self._result_retry is not None and _retry_button(box) is not None

    @property
    def unpair_box(self) -> QMessageBox | None:
        return self._unpair_box

    def dialog(self, session_id: int) -> PairingDialog | None:
        return self._dialogs.get(session_id)

    def dialogs(self) -> list[PairingDialog]:
        return list(self._dialogs.values())

    # ---- Host --------------------------------------------------------------------------------

    def set_host(self, host: Any) -> None:
        """Đổi host: ngắt host cũ, đóng mọi hộp, quên việc đang chạy; sự kiện host cũ bị bỏ."""
        for signal, slot in self._connections:
            with contextlib.suppress(RuntimeError, TypeError):  # host cũ đã bị xóa hay đã ngắt
                signal.disconnect(slot)
        self._connections = []
        self._generation += 1
        self._pairing = None
        self._close_boxes(include_result=False)
        self._host = host
        if host is None:
            return
        generation = self._generation
        on_prompt = functools.partial(self._on_prompt, generation)
        on_finished = functools.partial(self._on_finished, generation)
        host.pairing_prompt.connect(on_prompt)
        host.pairing_finished.connect(on_finished)
        self._connections = [(host.pairing_prompt, on_prompt), (host.pairing_finished, on_finished)]

    def close_all(self) -> None:
        """Thoát: đóng mọi hộp, không quyết định; bỏ host, nên sự kiện và `on_done` tới sau bị bỏ."""
        self.set_host(None)
        self._retry_clicked = None
        if self._result_box is not None:
            box, self._result_box = self._result_box, None
            self._result_retry = None
            box.close()

    def _current(self, generation: int) -> bool:
        return generation == self._generation and self._host is not None

    # ---- Ghép đôi chủ động -------------------------------------------------------------------

    def pair_device(self, view: DeviceView) -> bool:
        """Ghép đôi với thiết bị trên radar; False nếu không ghép (offline, đang bận, không có host).

        Đang bận thì luôn báo câu “đang bận”, kể cả khi thiết bị offline: `ui.app` dựa vào điều đó.
        """
        if self._host is None:
            return False
        if self._pairing is not None:
            self._show_result(busy_text)
            return False
        if not view.online or not view.addresses or view.port is None:
            return False
        label = texts.peer_label(view.name, view.device_id)
        pairing = _Pairing(self._generation, label, view.device_id, tuple(view.addresses))
        device_id = view.device_id

        async def run(node: Node) -> PairingFinished | None:
            # Radar có thể giữ địa chỉ cũ: đọc lại bản mới nhất trên thread node.
            fresh = next((v for v in node.devices() if v.device_id == device_id), None)
            if fresh is None or not fresh.online or not fresh.addresses or fresh.port is None:
                return None
            return await node.pairing.pair_with(list(fresh.addresses), fresh.port)

        self._start(pairing, run)
        return True

    def pair_address(self, ip: str, port: int) -> bool:
        """Ghép đôi với `ip:port` người dùng nhập; False nếu đang bận hay không có host."""
        if self._host is None:
            return False
        if self._pairing is not None:
            self._show_result(busy_text)
            return False
        pairing = _Pairing(self._generation, f"{ip}:{port}", None, (), ip=ip, port=port)
        self._start(pairing, lambda node: node.pairing.pair_with([ip], port))
        return True

    def cancel_pairing(self) -> None:
        """Nút “Hủy” của hộp tiến độ: hủy việc đang chạy (kết quả CANCELLED không báo)."""
        pairing = self._pairing
        if pairing is not None and not pairing.cancelled:
            pairing.cancelled = True
            if pairing.job is not None:
                pairing.job.cancel()
        self._close_progress()

    def _start(self, pairing: _Pairing, fn: Callable[[Node], Any]) -> None:
        self._pairing = pairing
        self._open_progress(pairing.label)
        pairing.job = self._host.submit(fn, functools.partial(self._on_pair_done, pairing))

    def _on_pair_done(self, pairing: _Pairing, result: object) -> None:
        if pairing is not self._pairing or not self._current(pairing.generation):
            return
        self._pairing = None
        self._close_progress()
        self.job_done.emit(
            pairing.device_id,
            isinstance(result, PairingFinished)
            and result.outcome is PairingOutcome.PAIRED
            # Địa chỉ cũ của radar có thể là của máy khác: chỉ tính khi ghép đúng thiết bị được nhắm.
            and (pairing.device_id is None or result.peer_device_id == pairing.device_id),
        )
        if result is None:
            self._show_result(functools.partial(device_gone_text, pairing.label))
        elif isinstance(result, ValueError):
            log.warning("ghép đôi: tham số không hợp lệ (%s)", type(result).__name__)
            self._show_result(functools.partial(unreachable_text, pairing.target or pairing.label))
        elif isinstance(result, RuntimeError):
            log.info("ghép đôi: node chưa chạy hoặc đang đóng")
        elif isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
            log.error("ghép đôi lỗi: %s", type(result).__name__)
        elif (
            isinstance(result, PairingFinished)
            and result.outcome is PairingOutcome.PAIRED
            and pairing.ip is not None
            and pairing.port is not None
            and not pairing.hinted
            and result.peer_device_id is not None
        ):
            # Phiên thay thế từ một địa chỉ khác `ip` (máy kia nhiều card mạng): `pairing_finished`
            # không khớp được theo địa chỉ, nhưng kết quả của `pair_with` là của job này (9.2).
            self._connect_hint(pairing.generation, result.peer_device_id, (pairing.ip, pairing.port))
        elif (
            isinstance(result, PairingFinished)
            and result.role is Role.RESPONDER
            and outcome_text(result) is None
            and result.outcome is not PairingOutcome.CANCELLED
        ):
            # `pair_with` trả kết quả của phiên thay thế (hai bên cùng chủ động) mà phiên đó dừng
            # trước khi hiện mã: người dùng đã bấm ghép đôi nên vẫn báo, bằng câu của vai khởi xướng.
            replaced = dataclasses.replace(result, role=Role.INITIATOR)
            retry = _retry_from_pairing(pairing, result.code_shown) if result.outcome in _RETRYABLE else None
            self._show_result(_outcome_fn(replaced, pairing.target), retry=retry)
        # Còn lại (PairingFinished): đã báo qua `pairing_finished` (tới trước on_done).

    def _connect_hint(self, generation: int, device_id: str, hint: tuple[str, int]) -> None:
        def run(node: Node) -> None:
            node.connect_hint(device_id, [hint[0]], hint[1])

        if self._current(generation):
            self._host.call(run, self._log_error("connect_hint"))

    def _open_progress(self, label: str) -> None:
        self._close_progress()
        box = PairingProgressDialog(label)
        motion.dim_parent_on_show(box, self._message_parent())
        box.finished.connect(lambda _result: self._progress_finished(box))
        self._progress_box = box
        _show(box)

    def _close_progress(self) -> None:
        box = self._progress_box
        if box is None:
            return
        self._progress_box = None
        self._progress_closing = True
        try:
            box.close()
        finally:
            self._progress_closing = False

    def _progress_finished(self, box: PairingProgressDialog) -> None:
        if box is not self._progress_box:
            return  # đóng bằng code (đã gỡ trước khi close)
        self._progress_box = None
        if not self._progress_closing:
            self.cancel_pairing()  # người dùng bấm “Hủy”, Esc hay nút X

    # ---- Sự kiện từ node ---------------------------------------------------------------------

    def _on_prompt(self, generation: int, prompt: PairingPrompt) -> None:
        if not self._current(generation) or prompt.session_id in self._dialogs:
            return
        try:
            dialog = PairingDialog(prompt, clock=self._clock)
        except Exception:
            # Lõi tự kết thúc phiên khi hết hạn; không có gì để quyết định ở đây.
            log.exception("không mở được hộp ghép đôi của phiên %d", prompt.session_id)
            return
        motion.dim_parent_on_show(dialog, self._message_parent())
        host = self._host
        sid = prompt.session_id
        self._dialogs[sid] = dialog
        dialog.decided.connect(lambda session_id, ok: self._decide(generation, host, session_id, ok))
        dialog.finished.connect(lambda _result: self._dialog_closed(sid, dialog))
        timer = QTimer(dialog)
        timer.setSingleShot(True)
        timer.timeout.connect(dialog.dismiss)  # hết hạn: chỉ đóng, lõi tự báo TIMEOUT
        remaining = prompt.expires_at - self._clock()
        timer.start(int(min(max(remaining, 0.0) * 1000, _MAX_TIMER_MS)))
        self._close_progress()
        if not self._window_visible() and self._notify is not None:
            try:
                self._notify(*prompt_notification())
            except Exception:
                log.exception("không hiện được bóng thoại ghép đôi")
        _show(dialog)
        sounds.play(SoundCue.OFFER_INCOMING)
        self.prompt_opened.emit(sid)

    def _decide(self, generation: int, host: Any, session_id: int, accepted: bool) -> None:
        if not self._current(generation) or host is not self._host:
            return
        host.call(lambda node: node.pairing.decide(session_id, accepted), self._log_error("decide"))

    def _dialog_closed(self, session_id: int, dialog: PairingDialog) -> None:
        if self._dialogs.get(session_id) is dialog:
            del self._dialogs[session_id]

    def _on_finished(self, generation: int, result: PairingFinished) -> None:
        if not self._current(generation):
            return
        if result.session_id is not None:
            dialog = self._dialogs.pop(result.session_id, None)
            if dialog is not None:
                dialog.dismiss()
        pairing = self._pairing
        # Phiên trả lời dừng trước khi hiện mã: `peer_device_id` do máy kia tự khai, chưa kiểm, nên
        # không coi là của job; nếu đúng là job bị nhường thì `_on_pair_done` báo thay.
        early_responder = (
            result.role is Role.RESPONDER
            and not result.code_shown
            and result.outcome is not PairingOutcome.PAIRED  # PAIRED: máy kia đã chứng minh giữ khóa
        )
        matched = pairing is not None and not early_responder and pairing.matches(result)
        if matched:
            self._close_progress()
        self.finished.emit(result)
        target = pairing.target if (pairing is not None and matched) else None
        if outcome_text(result, target=target) is not None:
            if result.outcome is PairingOutcome.PAIRED:
                sounds.play(SoundCue.PAIR_SUCCESS)
            else:
                sounds.play(SoundCue.ERROR_SOFT)
            self._show_result(
                _outcome_fn(result, target),
                ok=result.outcome is PairingOutcome.PAIRED,
                retry=self._retry_for(result, pairing if matched else None),
            )
        elif result.outcome is PairingOutcome.PAIRED:
            sounds.play(SoundCue.PAIR_SUCCESS)
        if result.outcome is PairingOutcome.PAIRED:
            device_id = result.device.device_id if result.device is not None else result.peer_device_id
            if device_id is not None:
                hint: tuple[str, int] | None = None
                if pairing is not None and matched and pairing.ip is not None and pairing.port is not None:
                    hint = (pairing.ip, pairing.port)
                    pairing.hinted = True
                self._after_paired(generation, device_id, hint)

    @staticmethod
    def _retry_for(result: PairingFinished, pairing: _Pairing | None) -> _RetryTarget | None:
        """Đích “Thử lại” cho một kết quả của `pairing_finished` (spec D4 mục 14.4); None: không nút.

        `pairing`: việc chủ động đang chạy khi nó khớp kết quả, không thì None."""
        if result.outcome not in _RETRYABLE:
            return None
        if pairing is not None:
            return _retry_from_pairing(pairing, result.code_shown)
        if result.role is not Role.INITIATOR:
            return None
        device_id = result.peer_device_id
        if result.port is not None:
            label = f"{result.address}:{result.port}"
            return _RetryTarget(device_id, label, result.address, result.port, result.code_shown)
        if device_id is None:
            return None
        label = texts.peer_label(result.peer_name or result.known_name, device_id)
        return _RetryTarget(device_id, label, None, None, result.code_shown)

    def _after_paired(self, generation: int, device_id: str, hint: tuple[str, int] | None) -> None:
        """MỘT `call`: `connect_hint` (ghép bằng IP) rồi đọc lại `devices()`; xong phát `paired`."""

        def refresh(node: Node) -> object:
            if hint is not None:
                try:
                    node.connect_hint(device_id, [hint[0]], hint[1])
                except (KeyError, ValueError) as e:
                    log.warning("ghép đôi: không gợi ý được địa chỉ (%s)", type(e).__name__)
            return node.devices()

        def done(result: object) -> None:
            if not self._current(generation):
                return
            if isinstance(result, tuple):
                self.devices_changed.emit(result)
            elif isinstance(result, BaseException):
                log.warning("ghép đôi: không đọc lại được danh sách thiết bị (%s)", type(result).__name__)
            self.paired.emit(device_id)

        self._host.call(refresh, done)

    # ---- Hủy ghép đôi ------------------------------------------------------------------------

    def request_unpair(self, device_id: str, name: str | None) -> None:
        """Mở hộp xác nhận hủy ghép đôi (nút mặc định là “Không”).

        Hộp có ô “Xóa cả lịch sử truyền file với máy này” bật sẵn (`QMessageBox.setCheckBox`); trạng
        thái ô lúc bấm “Hủy ghép đôi” đi vào `unpair(..., clear_history=...)`.
        """
        label = texts.peer_label(name, device_id)
        self._unpair_names[device_id] = label
        self._close_unpair_box()
        box = _new_box(self._message_parent(), self._unpair_finished)
        check = QCheckBox()
        check.setObjectName("unpairClearHistory")
        check.setChecked(True)
        box.setCheckBox(check)
        accept = box.addButton("", QMessageBox.ButtonRole.DestructiveRole)
        decline = box.addButton("", QMessageBox.ButtonRole.RejectRole)
        style_confirm_box(box, self._message_parent(), action_button=accept, danger=True)
        self._unpair_label = label
        _translate_unpair_box(box, label)
        box.installEventFilter(self)  # đổi ngôn ngữ lúc hộp đang mở
        box.setDefaultButton(decline)
        box.setEscapeButton(decline)
        generation = self._generation

        def clicked(button: object) -> None:
            if button is accept and self._current(generation):
                self.unpair(device_id, clear_history=check.isChecked())

        box.buttonClicked.connect(clicked)
        self._unpair_box = box
        _show(box)

    def unpair(self, device_id: str, *, clear_history: bool = False) -> None:
        """Hủy ghép đôi ngay, không hỏi; xong thì đọc lại danh sách thiết bị.

        `clear_history`: xóa luôn lịch sử với máy đó (`Node.unpair(clear_history=True)`); xong thì
        phát `history_cleared(device_id)`.
        """
        host = self._host
        if host is None:
            return
        generation = self._generation
        label = self._unpair_names.get(device_id) or texts.peer_label(None, device_id)

        async def run(node: Node) -> object:
            await node.unpair(device_id, clear_history=clear_history)
            return node.devices()

        def done(result: object) -> None:
            if not self._current(generation):
                return
            if isinstance(result, tuple):
                self.devices_changed.emit(result)
                if clear_history:
                    self.history_cleared.emit(device_id)
                self._show_result(functools.partial(unpaired_text, label), ok=True)
            elif isinstance(result, KeyError):
                # Đã bị hủy trước đó: vẫn đọc lại danh sách để radar đúng.
                self._host.call(lambda node: node.devices(), self._devices_done(generation))
                self._show_result(functools.partial(unpaired_text, label), ok=True)
            elif isinstance(result, Exception):
                log.error("hủy ghép đôi lỗi: %s", type(result).__name__)
                self._show_result(functools.partial(unpair_failed_text, label))
            # CancelledError: host đang dừng, không báo.

        host.submit(run, done)

    def _devices_done(self, generation: int) -> Callable[[object], None]:
        def done(result: object) -> None:
            if self._current(generation) and isinstance(result, tuple):
                self.devices_changed.emit(result)

        return done

    def _unpair_finished(self, box: QMessageBox) -> None:
        if box is self._unpair_box:
            self._unpair_box = None

    def _close_unpair_box(self) -> None:
        box = self._unpair_box
        if box is not None:
            self._unpair_box = None
            box.close()

    # ---- Hộp kết quả và dọn dẹp --------------------------------------------------------------

    def _show_result(
        self, text_fn: Callable[[], str], *, ok: bool = False, retry: _RetryTarget | None = None
    ) -> None:
        """Báo một câu kết quả và phát `message`.

        `text_fn` dựng câu theo ngôn ngữ hiện tại: hộp kết quả gọi lại nó khi đổi ngôn ngữ lúc đang
        mở (`eventFilter`), cùng tiêu đề và tên trợ năng.

        `ok` (thành công): không mở hộp; đóng hộp lỗi đang mở (câu cũ không còn đúng) rồi phát
        `notice`; không có cửa sổ Teleport nào đang được dùng (`window_visible`) thì báo thêm bằng
        bóng thoại khay (`notify`), vì dải thông báo nằm trong cửa sổ. Lỗi: hiện trong hộp kết quả
        dùng lại (câu mới thay câu cũ; hàng nút dựng lại theo `retry`: có thì [Thử lại] [Đóng], không
        thì OK).
        """
        text = text_fn()
        if ok:
            old, self._result_box = self._result_box, None
            self._result_retry = None
            if old is not None:
                old.close()
            if self._notify is not None and not self._window_visible():
                try:
                    self._notify(title(), text)
                except Exception:
                    log.exception("không hiện được bóng thoại kết quả ghép đôi")
            self.message.emit(text)
            self.notice.emit(text)
            return
        box = self._result_box
        fresh = box is None or not box.isVisible()
        if box is None:
            box = _new_box(self._message_parent(), self._result_finished)
            box.buttonClicked.connect(functools.partial(self._result_clicked, box))
            box.installEventFilter(self)
            self._result_box = box
        box.setIcon(QMessageBox.Icon.Warning)
        self._result_text = text_fn
        _translate_result_box(box, text)
        self._result_retry = retry
        _set_result_buttons(box, retry)
        if fresh:
            _show(box)  # hộp đang mở thì chỉ thay chữ, không giành focus lại (máy lạ dội kết quả)
        self.message.emit(text)

    def _result_clicked(self, box: QMessageBox, button: object) -> None:
        """Một nút của hộp kết quả được bấm: chỉ ghi lại “Thử lại” của hộp hiện tại (chạy khi hộp đóng)."""
        retry = self._result_retry
        if (
            box is self._result_box
            and retry is not None
            and isinstance(button, QAbstractButton)
            and button.objectName() == RETRY_BUTTON_NAME
        ):
            self._retry_clicked = (box, retry)

    def _result_finished(self, box: QMessageBox) -> None:
        clicked, self._retry_clicked = self._retry_clicked, None
        if box is self._result_box:
            self._result_box = None
            self._result_retry = None
        if clicked is not None and clicked[0] is box:
            self._retry(clicked[1])

    def _retry(self, target: _RetryTarget) -> None:
        """Chạy lại việc ghép của `target` với host hiện tại (docstring module, “Thử lại”)."""
        if self._host is None or not self._host.running:
            return  # host mới còn đang khởi động (hộp của host cũ): bỏ qua, như bấm “Đóng”
        if target.ip is not None and target.port is not None:
            self.pair_address(target.ip, target.port)  # bận thì tự báo câu “đang bận”
            return
        busy = self.busy
        if busy:
            self._show_result(busy_text)
            return
        view = None if target.device_id is None else self._device_lookup(target.device_id)
        if view is None or not self.pair_device(view):
            self._show_result(functools.partial(device_gone_text, target.label))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Đổi ngôn ngữ lúc hộp đang mở: dịch lại hộp kết quả (tiêu đề, câu, nút “Thử lại” / “Đóng”)
        và hộp xác nhận hủy ghép đôi (tiêu đề, câu, ô, nút)."""
        if event.type() == QEvent.Type.LanguageChange and isinstance(watched, QMessageBox):
            if watched is self._result_box:
                _translate_result_box(watched, self._result_text())
                _translate_result_buttons(watched)
            elif watched is self._unpair_box:
                _translate_unpair_box(watched, self._unpair_label)
        return super().eventFilter(watched, event)

    def _close_boxes(self, *, include_result: bool) -> None:
        for dialog in list(self._dialogs.values()):
            dialog.dismiss()
        self._dialogs.clear()
        self._close_progress()
        self._close_unpair_box()
        if include_result and self._result_box is not None:
            box, self._result_box = self._result_box, None
            self._result_retry = None
            box.close()

    @staticmethod
    def _log_error(what: str) -> Callable[[object], None]:
        def done(result: object) -> None:
            if isinstance(result, BaseException):
                log.info("ghép đôi: %s không chạy được (%s)", what, type(result).__name__)

        return done
