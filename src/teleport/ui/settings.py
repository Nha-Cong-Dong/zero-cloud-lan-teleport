"""Trang “Cài đặt” (`Page.SETTINGS`, mvp F10, mục 7.4, N9, N12; spec D2).

Hai phần, theo mẫu `ui.discover`:

- **`SettingsPage`** (view, objectName `settingsPage`): không bao giờ gọi node; người dùng đổi gì thì
  phát signal, còn `set_*` đặt giá trị mà **không** phát signal. Bố cục: `PageHeader("Cài đặt")`; cột
  trái `nav` (`_NavList`, một `QListWidget` objectName `settingsNav`, rộng `NAV_WIDTH`, icon cỡ 20 +
  chữ) chọn mục; bên phải một `info_bar` cho cả trang rồi `sections` (`QStackedWidget`, mỗi
  `Section` một `QScrollArea` không viền, lề `SECTION_MARGIN`, khoảng hàng `ROW_SPACING`). Mỗi
  hàng là một `SettingsRow`.
- **`SettingsController`** (`GuiApp.settings`): nối signal của trang với node qua `NodeHost.call`
  (thread node), registry tự khởi động (`app.autostart`, thread Qt), hộp xác nhận và hộp lưu file
  (mở bằng `open()`, không `exec()`), việc xuất log (thread riêng).

**Các mục** (`Section`, thứ tự cố định): Chung (tên thiết bị, thư mục nhận, tự tạo thư mục con, khởi động
cùng Windows) · Giao diện (`ui.appearance.AppearanceSection`, spec D6: chế độ màu, màu nhấn, ngôn
ngữ) · Quyền riêng tư (cho máy chưa ghép đôi thấy máy này, chế độ ẩn hoàn toàn `stealth`, xóa toàn
bộ lịch sử) · Thiết bị tin cậy (mỗi máy đã ghép đôi một `TrustedDeviceRow`: “Hỏi trước khi nhận”,
“Đồng bộ clipboard” (objectName `syncClipboard`, mặc định tắt; clip chỉ đi khi cả hai máy cùng bật,
mvp F8), “Hủy ghép đôi…”; không máy nào thì `EmptyState` + “Tìm máy mới”) · Truyền file (giới hạn tốc
độ gửi, ngưỡng dọn phần nhận dở, quản lý các lượt nhận đang chờ hoặc dở dang) · Nâng cao (xuất log,
bảng “Phím tắt” chỉ để xem, phiên bản, kiểm tra cập nhật thủ công chỉ khi bấm nút theo mvp N9, giấy
phép, “Thông báo bên thứ ba” khi có file `THIRD-PARTY-NOTICES.txt` cạnh `sys.executable`). Hàng thư mục
nhận: chữ theo ba trạng thái của `ui.receive_dir` (đang đổi sang / thư mục nhận / thư mục đã lưu hỏng),
“Mở” (chỉ khi có thư mục nhận) và “Đổi…” (ẩn tới `set_change_available(True)`; `ui.app` bật và nối vào
`ReceiveDirController.choose`).

**Hàng** (`widgets.SettingsRow`, `QFrame[surface="raised"]`, bo `RADIUS_CARD`): nhãn đậm vừa, gợi ý
màu dịu xuống dòng, control bên phải; hàng hẹp tới mức cột chữ còn dưới `widgets.LABEL_MIN_WIDTH` thì control
xuống hàng dưới (cửa sổ `MIN_SIZE` không cuộn ngang). Control mang tên trợ năng = nhãn hàng và mô tả =
gợi ý. Hàng thiết bị tin cậy có bố cục riêng (xem **Danh sách thiết bị**).

**Số** (spec D2 mục 9.1, không viết cứng): ngưỡng dọn tạm mặc định = `storage.TEMP_RETENTION / 86400`
(đọc lúc dùng), khoảng `settings.MIN_RETENTION_DAYS`–`MAX_RETENTION_DAYS`; tốc độ hiện theo MB/s
(MB = `MB` = 1 048 576 byte, một số lẻ, 0,1–100 000; dấu thập phân theo ngôn ngữ giao diện), gửi
`round(MB/s × MB)` kẹp trong `app.transfers.MIN_RATE_LIMIT`–`settings.MAX_RATE_LIMIT`. Giá trị bằng
mặc định → gửi None. Hậu tố của ô ngày theo số (English “1 day” / “2 days”). Hai ô số chỉ phát khi
**chốt** (spec D2 mục 9.4): Enter hay rời ô (`editingFinished`), hoặc `SPIN_COMMIT_MS`
không đổi sau khi bấm mũi tên; không phát khi bằng giá trị đã biết.

**Ô tên** (`_NameField`): Enter / rời ô thì kiểm (`core.messages.validate_device_name` sau `strip`);
sai thì hiện lỗi ngay dưới ô (`name_error`, màu `danger` kèm chữ), giữ chữ, không phát; đúng và khác tên
đã lưu thì phát `name_submitted`. Esc khi chữ khác tên đã lưu: ô nhận `ShortcutOverride` rồi trả tên
cũ; trùng tên đã lưu thì Esc tới cửa sổ (Quay lại).

**Danh sách thiết bị**: đọc `radar.DeviceListModel` dùng chung (`MainWindow.devices`), theo signal
của model như `DiscoverPage._sync`; chỉ máy `paired`, sắp NFC(tên).casefold() rồi `device_id`; máy
ngoại tuyến vẫn hiện; hàng dùng lại theo `device_id`. Hàng đang có tiêu điểm bị bỏ → tiêu điểm sang
hàng kế, không có thì hàng trước, không còn thì nút của màn rỗng. Tên qua `texts.peer_label`,
chữ thuần, tooltip qua `widgets.safe_tooltip`; tên trợ năng của hàng “{tên}, {HĐH}, {trạng thái}”.
Bố cục hàng (`TrustedDeviceRow`) chọn kiểu đầu tiên vừa bề ngang thật, không theo ngưỡng cứng: một dòng
`[avatar tên/chi tiết | Hỏi… | Đồng bộ… | Hủy ghép đôi…]` khi cột tên còn ≥ `widgets.LABEL_MIN_WIDTH`;
ô và nút xuống một dòng dưới tên, thụt thẳng cột chữ, khi tổng `sizeHint` của chúng vừa; không thì xếp
dọc dưới tên, mỗi control một dòng, căn trái. Nhờ vậy chữ dài của ngôn ngữ khác (English) không làm
cửa sổ `MIN_SIZE` cuộn ngang hay cắt chữ; thứ tự Tab không đổi theo kiểu.

**Bàn phím** (mvp N12): Tab: Quay lại → `nav` → thanh thông báo (khi hiện) → control của mục đang mở
(mục Giao diện: trong mỗi nhóm chỉ phần tử đang chọn nhận Tab, mũi tên đi giữa các phần tử) → hàng
thiết bị → nút màn rỗng; mục Nâng cao: “Xuất log…” → bảng Phím tắt → “Thông báo bên thứ ba”. Lên/Xuống
trong `nav` đổi mục; trang hiện thì tiêu điểm vào `nav` (`setFocusProxy`). Chuyển động (spec G3): chỉ
vạch nhấn của `nav` (`_NavList`: pill `accent_strong` rộng 3 px, cao 16 px ở mép trái mục được chọn,
`motion.SlidingRect`) trượt tới mục mới khi đổi mục lúc cột đang hiện; vùng `sections` đổi tức thì.
Hộp xác nhận xóa lịch sử mờ dần khi hiện (`motion.fade_in_on_show`).
`show_section(section, device_id, focus=…)`: mục Thiết bị tin cậy với `device_id` → tiêu điểm vào ô
“Hỏi trước khi nhận” của máy đó, hay ô “Đồng bộ clipboard” khi `focus="clipboard"` và trang đã có ảnh
chụp cài đặt (gợi ý khi dán không phải file ở luồng chat, qua `ui.app`).

**Bảng Phím tắt** (`shortcuts_table`, `_ShortcutTable`, `QTableWidget` objectName `shortcutsTable`,
nằm dưới gợi ý của hàng `shortcutsRow`): hai cột “Thao tác” | “Phím” từ `ui.shortcuts.table_rows()`
(không chép danh sách phím ra đây), không sửa được, chọn một hàng, không tô xen kẽ, không tiêu đề
dọc, không thanh cuộn: cột 0 giãn và xuống dòng (không cắt chữ), cột 1 vừa nội dung, cao vừa đúng số
hàng (tính lại khi đổi bề ngang, font, kiểu, ngôn ngữ). Bánh xe chuột trên bảng cuộn mục chứa nó.
Tab không đi giữa các ô (`tabKeyNavigation` tắt): một điểm dừng Tab, mũi tên đổi hàng. Trợ năng: tên
“Phím tắt”, mô tả là gợi ý của hàng; ô cột 0 đọc “{mô tả}: {phím}”, ô cột 1 đọc phím. Đổi ngôn ngữ thì
dựng lại chữ, giữ hàng đang chọn.

**Controller** (bảng ở spec D2 mục 1.6, 9): lưu trước, áp sau; lỗi thì trả control về giá trị đã xác
nhận gần nhất của trường đó, nhưng chỉ khi đó là lời gọi mới nhất của trường (`_seq`); kết quả của host
cũ hay về sau `close_all` bị bỏ (`_generation`). `SettingsSaveError` → câu SETTINGS; `MessageError` của
tên → lỗi ngay dưới ô (không trả chữ về); `KeyError` của “Hỏi trước khi nhận” và “Đồng bộ clipboard”
(`node.set_clipboard`) → im lặng, đọc lại;
`RuntimeError` (node không chạy) / `CancelledError` → im lặng (DEBUG); lỗi khác → câu OTHER, log ERROR chỉ
tên loại lỗi (mvp N9). Ẩn/hiện: `node.set_visible(v)` và `host.apply_pairing_policy(node)` trong **cùng
một** `call` (hợp đồng ở docstring `ui.bridge`). Ngôn ngữ: lưu xong mới `i18n.apply_preference`; chế độ
màu và màu nhấn: lưu xong (`set_ui_preferences(theme=…)` / `(accent=…)` trên thread node) mới
`theme.set_preference` trên thread Qt. Mỗi ảnh chụp cài đặt khác lựa chọn đang áp thì cũng áp theo ảnh
chụp.

**Tự khởi động** (registry thắng, spec D2 mục 1.2): lúc `started` và mỗi lần trang hiện, đọc
`autostart.state` trên thread Qt; khác `settings.autostart` thì chỉ ghi `set_ui_preferences(autostart=…)`
(không bao giờ tự ghi registry). Bấm công tắc: ghi registry trước (lỗi → trả công tắc, báo, không lưu),
rồi lưu cài đặt (lỗi chỉ WARNING), rồi đọc lại trạng thái.

**Xuất log**: hộp lưu (`dialog_factory`, seam cấp module đọc lúc gọi) mặc định
`teleport-log-YYYYMMDD-HHMMSS.zip` trong thư mục Tài liệu; chọn xong thì `export_fn` (seam, mặc định
`app.logexport.export_logs`) chạy trong `ThreadPoolExecutor(1, "teleport-logexport")`, ngoài thread Qt
và loop node; kết quả về qua signal `QueuedConnection` của một `QObject` sống cùng controller. Worker chỉ
giữ `Path`/`str`. Rủi ro chấp nhận: xuất đúng lúc file log xoay vòng có thể thiếu vài dòng.

**Xóa toàn bộ lịch sử**: hộp xác nhận (mặc định và Esc là “Không”) → `node.transfers.clear_history()`;
báo “Đã xóa…” khi lời gọi trả về (việc ghi `history.json` lỗi chỉ WARNING ở `app`), phát
`history_cleared(None)`.

Câu chữ ở ngữ cảnh `"Settings"`, gọi `QCoreApplication.translate` lúc dùng; `retranslate()` khi nhận
`LanguageChange` (giữ lựa chọn đang có).
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import (
    QEvent,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtCore import (
    QStandardPaths as QStandardPaths,
)
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from teleport.app import autostart, logexport, updater
from teleport.app.settings import DeviceSettings
from teleport.app.updater import UpdateInfo
from teleport.core.messages import MessageError, validate_device_name
from teleport.core.routing import RoutingRule
from teleport.core.watch import WatchPortalRule
from teleport.ui import i18n, texts, theme
from teleport.ui import settings_rules as _rules
from teleport.ui import settings_sections as _sections
from teleport.ui import settings_sync as _sync
from teleport.ui.radar import DeviceListModel

if TYPE_CHECKING:
    from PySide6.QtWidgets import QSpinBox

    from teleport.ui.appearance import AppearanceSection
    from teleport.ui.widgets import EmptyState, SettingsRow, ToggleSwitch
from teleport.ui.settings_controller import (
    SettingsController as SettingsController,
)
from teleport.ui.settings_controller import (
    _apply_theme as _apply_theme,
)
from teleport.ui.settings_controller import (
    _deliver_check as _deliver_check,
)
from teleport.ui.settings_controller import (
    _deliver_download as _deliver_download,
)
from teleport.ui.settings_controller import (
    _deliver_export as _deliver_export,
)
from teleport.ui.settings_controller import (
    _download_worker as _download_worker,
)
from teleport.ui.settings_controller import (
    _ExportRelay as _ExportRelay,
)
from teleport.ui.settings_controller import (
    _retry_text as _retry_text,
)
from teleport.ui.settings_controller import (
    _translate_cancel_pending_box as _translate_cancel_pending_box,
)
from teleport.ui.settings_controller import (
    _translate_clear_history_box as _translate_clear_history_box,
)
from teleport.ui.settings_controller import (
    _translate_install_update_box as _translate_install_update_box,
)
from teleport.ui.settings_controller import (
    _UpdateRelay as _UpdateRelay,
)
from teleport.ui.settings_controller import (
    _warn as _warn,
)
from teleport.ui.settings_widgets import (
    _ACTIONS_INDENT as _ACTIONS_INDENT,
)
from teleport.ui.settings_widgets import (
    _AVATAR as _AVATAR,
)
from teleport.ui.settings_widgets import (
    _FIT_PASSES as _FIT_PASSES,
)
from teleport.ui.settings_widgets import (
    _NAV_ICON as _NAV_ICON,
)
from teleport.ui.settings_widgets import (
    _NAV_PILL_HEIGHT as _NAV_PILL_HEIGHT,
)
from teleport.ui.settings_widgets import (
    _NAV_PILL_INSET as _NAV_PILL_INSET,
)
from teleport.ui.settings_widgets import (
    _NAV_PILL_RADIUS as _NAV_PILL_RADIUS,
)
from teleport.ui.settings_widgets import (
    _NAV_PILL_WIDTH as _NAV_PILL_WIDTH,
)
from teleport.ui.settings_widgets import (
    _NAV_ROW_HEIGHT as _NAV_ROW_HEIGHT,
)
from teleport.ui.settings_widgets import (
    _PALETTE_EVENTS as _PALETTE_EVENTS,
)
from teleport.ui.settings_widgets import (
    _TABLE_CELL_PADDING as _TABLE_CELL_PADDING,
)
from teleport.ui.settings_widgets import (
    _TABLE_ROW_PADDING as _TABLE_ROW_PADDING,
)
from teleport.ui.settings_widgets import (
    CONTENT_MAX_WIDTH as CONTENT_MAX_WIDTH,
)
from teleport.ui.settings_widgets import (
    EXPORT_THREAD as EXPORT_THREAD,
)
from teleport.ui.settings_widgets import (
    FILE_TYPE_PRESETS as FILE_TYPE_PRESETS,
)
from teleport.ui.settings_widgets import (
    MB as MB,
)
from teleport.ui.settings_widgets import (
    NAME_MAX_INPUT as NAME_MAX_INPUT,
)
from teleport.ui.settings_widgets import (
    NAV_SECTIONS as NAV_SECTIONS,
)
from teleport.ui.settings_widgets import (
    NAV_WIDTH as NAV_WIDTH,
)
from teleport.ui.settings_widgets import (
    NOTICES_FILE as NOTICES_FILE,
)
from teleport.ui.settings_widgets import (
    RATE_DEFAULT_MB as RATE_DEFAULT_MB,
)
from teleport.ui.settings_widgets import (
    RATE_MAX_MB as RATE_MAX_MB,
)
from teleport.ui.settings_widgets import (
    RATE_MIN_MB as RATE_MIN_MB,
)
from teleport.ui.settings_widgets import (
    ROW_SPACING as ROW_SPACING,
)
from teleport.ui.settings_widgets import (
    SECTION_ICONS as SECTION_ICONS,
)
from teleport.ui.settings_widgets import (
    SECTION_MARGIN as SECTION_MARGIN,
)
from teleport.ui.settings_widgets import (
    SPIN_COMMIT_MS as SPIN_COMMIT_MS,
)
from teleport.ui.settings_widgets import (
    UPDATE_THREAD as UPDATE_THREAD,
)
from teleport.ui.settings_widgets import (
    PendingReceiveItem as PendingReceiveItem,
)
from teleport.ui.settings_widgets import (
    Section as Section,
)
from teleport.ui.settings_widgets import (
    SettingsSnapshot as SettingsSnapshot,
)
from teleport.ui.settings_widgets import (
    TrustedDeviceRow as TrustedDeviceRow,
)
from teleport.ui.settings_widgets import (
    UpdateUiState as UpdateUiState,
)
from teleport.ui.settings_widgets import (
    _blocked as _blocked,
)
from teleport.ui.settings_widgets import (
    _CommitSpin as _CommitSpin,
)
from teleport.ui.settings_widgets import (
    _DecimalSpin as _DecimalSpin,
)
from teleport.ui.settings_widgets import (
    _ElidedLabel as _ElidedLabel,
)
from teleport.ui.settings_widgets import (
    _NameField as _NameField,
)
from teleport.ui.settings_widgets import (
    _NavList as _NavList,
)
from teleport.ui.settings_widgets import (
    _nfc_key as _nfc_key,
)
from teleport.ui.settings_widgets import (
    _plain as _plain,
)
from teleport.ui.settings_widgets import (
    _preset_label as _preset_label,
)
from teleport.ui.settings_widgets import (
    _read_device_names as _read_device_names,
)
from teleport.ui.settings_widgets import (
    _read_device_settings as _read_device_settings,
)
from teleport.ui.settings_widgets import (
    _repolish as _repolish,
)
from teleport.ui.settings_widgets import (
    _RowShape as _RowShape,
)
from teleport.ui.settings_widgets import (
    _ShortcutTable as _ShortcutTable,
)
from teleport.ui.settings_widgets import (
    autostart_state_hint as autostart_state_hint,
)
from teleport.ui.settings_widgets import (
    autostart_write_error_text as autostart_write_error_text,
)
from teleport.ui.settings_widgets import (
    bytes_to_rate as bytes_to_rate,
)
from teleport.ui.settings_widgets import (
    cancel_all_pending_question as cancel_all_pending_question,
)
from teleport.ui.settings_widgets import (
    cancel_all_pending_title as cancel_all_pending_title,
)
from teleport.ui.settings_widgets import (
    cancel_pending_question as cancel_pending_question,
)
from teleport.ui.settings_widgets import (
    cancel_pending_title as cancel_pending_title,
)
from teleport.ui.settings_widgets import (
    canonical_section as canonical_section,
)
from teleport.ui.settings_widgets import (
    clear_history_question as clear_history_question,
)
from teleport.ui.settings_widgets import (
    clear_history_title as clear_history_title,
)
from teleport.ui.settings_widgets import (
    default_export_dir as default_export_dir,
)
from teleport.ui.settings_widgets import (
    default_export_name as default_export_name,
)
from teleport.ui.settings_widgets import (
    default_retention_days as default_retention_days,
)
from teleport.ui.settings_widgets import (
    device_status_text as device_status_text,
)
from teleport.ui.settings_widgets import (
    export_other_error_text as export_other_error_text,
)
from teleport.ui.settings_widgets import (
    export_saved_text as export_saved_text,
)
from teleport.ui.settings_widgets import (
    export_write_error_text as export_write_error_text,
)
from teleport.ui.settings_widgets import (
    hidden_text as hidden_text,
)
from teleport.ui.settings_widgets import (
    history_clear_failed_text as history_clear_failed_text,
)
from teleport.ui.settings_widgets import (
    history_cleared_text as history_cleared_text,
)
from teleport.ui.settings_widgets import (
    install_update_question as install_update_question,
)
from teleport.ui.settings_widgets import (
    install_update_title as install_update_title,
)
from teleport.ui.settings_widgets import (
    name_empty_text as name_empty_text,
)
from teleport.ui.settings_widgets import (
    name_hint as name_hint,
)
from teleport.ui.settings_widgets import (
    name_invalid_text as name_invalid_text,
)
from teleport.ui.settings_widgets import (
    notices_path as notices_path,
)
from teleport.ui.settings_widgets import (
    other_error_text as other_error_text,
)
from teleport.ui.settings_widgets import (
    page_title as page_title,
)
from teleport.ui.settings_widgets import (
    pending_all_cancelled_text as pending_all_cancelled_text,
)
from teleport.ui.settings_widgets import (
    pending_cancel_failed_text as pending_cancel_failed_text,
)
from teleport.ui.settings_widgets import (
    pending_cancelled_text as pending_cancelled_text,
)
from teleport.ui.settings_widgets import (
    pending_status_text as pending_status_text,
)
from teleport.ui.settings_widgets import (
    rate_to_bytes as rate_to_bytes,
)
from teleport.ui.settings_widgets import (
    read_snapshot as read_snapshot,
)
from teleport.ui.settings_widgets import (
    section_title as section_title,
)
from teleport.ui.settings_widgets import (
    settings_error_text as settings_error_text,
)
from teleport.ui.settings_widgets import (
    snapshot_error_text as snapshot_error_text,
)
from teleport.ui.settings_widgets import (
    trusted_devices as trusted_devices,
)
from teleport.ui.settings_widgets import (
    update_launch_failed_text as update_launch_failed_text,
)
from teleport.ui.widgets import (
    InfoBar,
    InfoLevel,
    PageHeader,
    SettingsRow,
)

log = logging.getLogger(__name__)


def _default_auto_install_supported() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


# Seam (đọc lúc gọi): hộp chọn file lưu log, hàm xuất log và cập nhật thủ công.
dialog_factory: Callable[[QWidget | None], QFileDialog] = QFileDialog
export_fn: Callable[[Sequence[Path], Path], Path] = logexport.export_logs
check_update_fn: Callable[..., UpdateInfo | None] = updater.check_for_update
download_update_fn: Callable[..., Path] = updater.download_update_installer
apply_update_fn: Callable[..., bool] = updater.apply_update_installer
auto_install_supported: Callable[[], bool] = _default_auto_install_supported


class SettingsPage(QWidget):
    """Trang “Cài đặt” (xem docstring module). Không gọi node; `set_*` không phát signal."""

    name_submitted = Signal(str)
    visible_toggled = Signal(bool)
    stealth_toggled = Signal(bool)
    language_selected = Signal(object)  # mã ngôn ngữ hay None (theo hệ điều hành)
    theme_selected = Signal(object)  # None (theo hệ điều hành) | "light" | "dark"
    accent_selected = Signal(object)  # None (mặc định) | mã màu nhấn
    sound_mode_selected = Signal(object)  # None (mặc định full) | "notify" | "off"
    sound_volume_selected = Signal(object)  # None (mặc định 70) | int 0..100
    auto_dismiss_notices_toggled = Signal(bool)
    tray_notifications_toggled = Signal(bool)
    autostart_toggled = Signal(bool)
    create_subfolder_toggled = Signal(bool)
    rate_limit_changed = Signal(object)  # byte/giây hay None
    retention_changed = Signal(object)  # ngày hay None (= mặc định)
    delta_sync_toggled = Signal(bool)
    routing_rules_changed = Signal(object)  # tuple[RoutingRule, ...]
    watch_portals_changed = Signal(object)  # tuple[WatchPortalRule, ...]
    watch_portals_paused_toggled = Signal(bool)
    cancel_pending_requested = Signal(str, str)  # device_id, transfer_id
    cancel_all_pending_requested = Signal()
    open_pending_chat_requested = Signal(str)  # device_id
    ask_toggled = Signal(str, bool)
    clipboard_toggled = Signal(str, bool)  # device_id, bật “Đồng bộ clipboard”
    unpair_requested = Signal(str)
    clear_history_requested = Signal()
    export_logs_requested = Signal()
    open_issues_requested = Signal()
    verify_receipt_requested = Signal()
    check_update_requested = Signal()
    download_update_requested = Signal()
    cancel_update_requested = Signal()
    open_release_notes_requested = Signal()
    open_receive_dir_requested = Signal(object)  # Path
    change_receive_dir_requested = Signal()
    discover_requested = Signal()
    open_notices_requested = Signal(object)  # Path
    notice_action = Signal()

    if TYPE_CHECKING:
        adv_transfer_heading: QLabel
        adv_automation_heading: QLabel
        adv_diag_heading: QLabel
        name_row: SettingsRow
        name_edit: _NameField
        name_error: QLabel
        receive_row: SettingsRow
        receive_dir_label: _ElidedLabel
        open_dir_button: QPushButton
        change_dir_button: QPushButton
        create_subfolder_row: SettingsRow
        create_subfolder_switch: ToggleSwitch
        autostart_row: SettingsRow
        autostart_switch: ToggleSwitch
        autostart_state_label: QLabel
        appearance: AppearanceSection
        visible_row: SettingsRow
        visible_switch: ToggleSwitch
        hidden_label: QLabel
        stealth_row: SettingsRow
        stealth_switch: ToggleSwitch
        history_row: SettingsRow
        clear_history_button: QPushButton
        _clipboard_background_limited: bool
        devices_intro: QLabel
        clipboard_limit_hint: QLabel
        device_list: QWidget
        _device_layout: QVBoxLayout
        devices_empty: EmptyState
        rate_row: SettingsRow
        rate_checkbox: ToggleSwitch
        rate_spin: _DecimalSpin
        _rate_commit: _CommitSpin
        retention_row: SettingsRow
        retention_spin: QSpinBox
        _retention_commit: _CommitSpin
        pending_row: SettingsRow
        cancel_all_pending_button: QPushButton
        pending_list: QWidget
        _pending_layout: QVBoxLayout
        delta_row: SettingsRow
        delta_switch: ToggleSwitch
        routing_row: SettingsRow
        add_routing_button: QPushButton
        routing_list: QWidget
        _routing_layout: QVBoxLayout
        routing_test_bar: QFrame
        routing_test_input: QLineEdit
        routing_test_result: QLabel
        watch_row: SettingsRow
        watch_pause_button: QPushButton
        add_watch_button: QPushButton
        watch_list: QWidget
        _watch_layout: QVBoxLayout
        export_row: SettingsRow
        export_button: QPushButton
        issues_row: SettingsRow
        issues_button: QPushButton
        shortcuts_row: SettingsRow
        shortcuts_toggle_button: QPushButton
        shortcuts_table: _ShortcutTable
        version_row: SettingsRow
        license_label: QLabel
        notices_button: QPushButton
        update_row: SettingsRow
        check_update_button: QPushButton
        download_update_button: QPushButton
        cancel_update_button: QPushButton
        open_release_button: QPushButton
        update_status_label: QLabel
        update_notes_label: QLabel
        verify_receipt_row: SettingsRow
        verify_receipt_button: QPushButton

    def __init__(self, model: DeviceListModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsPage")
        self.model = model
        self._loaded = False
        self._visible = True
        self._stealth = False
        self._name = ""
        self._autostart: autostart.AutostartState | None = autostart.AutostartState.OFF
        self._rate: int | None = None  # giá trị đã biết (đặt từ ngoài hay vừa phát)
        self._retention: int | None = None
        self._pending_receives: tuple[PendingReceiveItem, ...] = ()
        self._promised_bytes = 0
        self._pending_rows: list[QFrame] = []
        self._pending_cancel_buttons: list[QPushButton] = []
        self._delta_sync = True
        self._routing_rules: tuple[RoutingRule, ...] = ()
        self._watch_portals: tuple[WatchPortalRule, ...] = ()
        self._watch_portals_paused = False
        self._device_names: dict[str, str] = {}
        self._routing_rows: list[QFrame] = []
        self._routing_controls: list[QWidget] = []
        self._watch_rows: list[QFrame] = []
        self._watch_controls: list[QWidget] = []
        self._rule_dialog: QDialog | None = None
        self._dir_picker: QFileDialog | None = None
        self._device_settings: dict[str, DeviceSettings] = {}
        self._rows: dict[str, TrustedDeviceRow] = {}
        self._order: list[str] = []
        self._receive_dir: Path | None = None
        self._unavailable: Path | None = None
        self._pending: Path | None = None
        self._export_running = False
        self._update_state = UpdateUiState.IDLE
        self._update_info: UpdateInfo | None = None
        self._update_progress: tuple[int, int] | None = None
        self._notices = notices_path()
        self._name_error: str | None = None

        self.header = PageHeader(page_title(), self)
        self.nav = _NavList(self)
        self.nav.setObjectName("settingsNav")
        self.nav.setFixedWidth(NAV_WIDTH)
        self.nav.setFrameShape(QFrame.Shape.NoFrame)
        self.nav.setIconSize(QSize(_NAV_ICON, _NAV_ICON))
        self.nav.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setUniformItemSizes(True)
        for section in NAV_SECTIONS:
            item = QListWidgetItem(self.nav)
            item.setData(Qt.ItemDataRole.UserRole, section.value)
            item.setSizeHint(QSize(0, _NAV_ROW_HEIGHT))
        self.info_bar = InfoBar(self)
        self.info_bar.setObjectName("settingsInfo")
        self.info_bar.action_triggered.connect(self.notice_action)
        self.sections = QStackedWidget(self)
        self.sections.setObjectName("settingsSections")
        self._section_widgets: dict[Section, QScrollArea] = {}
        self._section_contents: dict[Section, QWidget] = {}
        self._section_titles: dict[Section, QLabel] = {}
        self._section_layouts: dict[Section, QVBoxLayout] = {}
        for section in NAV_SECTIONS:
            self._add_section(section)

        self._build_general()
        self._build_appearance()
        self._build_devices()
        self._build_advanced()

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.info_bar.setMaximumWidth(CONTENT_MAX_WIDTH)
        self.info_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar_row = QHBoxLayout()
        bar_row.setContentsMargins(0, 0, 0, 0)
        bar_row.setSpacing(0)
        bar_row.addStretch(1)
        bar_row.addWidget(self.info_bar, 1000)
        bar_row.addStretch(1)
        bar_box = QVBoxLayout()
        bar_box.setContentsMargins(SECTION_MARGIN, theme.SPACING[2], SECTION_MARGIN, 0)
        bar_box.addLayout(bar_row)
        right.addLayout(bar_box)
        right.addWidget(self.sections, 1)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.nav)
        body.addLayout(right, 1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.header)
        outer.addLayout(body, 1)

        self.nav.currentRowChanged.connect(self._on_nav_row)
        self.nav.setCurrentRow(0)
        self.setFocusProxy(self.nav)
        for signal in (
            model.modelReset,
            model.rowsInserted,
            model.rowsRemoved,
            model.rowsMoved,
            model.dataChanged,
            model.layoutChanged,
        ):
            signal.connect(self._sync_devices)

        self._restyle()
        self.retranslate()
        self._sync_devices()
        self.set_loaded(False)

    # ---- Dựng các mục --------------------------------------------------------------------------

    @property
    def language_row(self) -> SettingsRow:
        return self.appearance.language_row

    @property
    def language_combo(self) -> QComboBox:
        return self.appearance.language_combo

    # ---- API -----------------------------------------------------------------------------------

    @property
    def loaded(self) -> bool:
        return self._loaded

    @property
    def current_section(self) -> Section:
        item = self.nav.currentItem()
        value = item.data(Qt.ItemDataRole.UserRole) if item is not None else Section.GENERAL.value
        return Section(value)

    def device_rows(self) -> list[TrustedDeviceRow]:
        """Hàng thiết bị theo thứ tự đang hiện."""
        return [self._rows[i] for i in self._order]

    def device_row(self, device_id: str) -> TrustedDeviceRow | None:
        return self._rows.get(device_id)

    def device_ids(self) -> list[str]:
        return list(self._order)

    def _ask_of(self, device_id: str) -> bool:
        return self._device_settings.get(device_id, DeviceSettings()).ask_before_receive

    def _clipboard_of(self, device_id: str) -> bool:
        return self._device_settings.get(device_id, DeviceSettings()).clipboard

    def _receive_dir_of(self, device_id: str) -> str | None:
        return self._device_settings.get(device_id, DeviceSettings()).receive_dir

    def set_clipboard_background_limited(self, limited: bool) -> None:
        """Hiện/ẩn ghi chú khi hệ thống hiển thị giới hạn đọc clipboard ở nền."""
        self._clipboard_background_limited = bool(limited)
        self.clipboard_limit_hint.setVisible(self._clipboard_background_limited and bool(self._order))

    def set_loaded(self, loaded: bool) -> None:
        """Đã có ảnh chụp cài đặt: bật các control đọc/ghi node.

        Mục Nâng cao và hàng Thư mục nhận (theo `ReceiveDirController`, không theo ảnh chụp) luôn dùng
        được."""
        self._loaded = bool(loaded)
        self._section_contents[Section.DEVICES].setEnabled(self._loaded)
        for widget in (
            self.name_row,
            self.create_subfolder_row,
            self.autostart_row,
            self.stealth_row,
            self.rate_row,
            self.retention_row,
            self.pending_row,
            self.pending_list,
            self.delta_row,
            self.routing_row,
            self.routing_list,
            self.routing_test_bar,
            self.watch_row,
            self.watch_list,
        ):
            widget.setEnabled(self._loaded)
        self.appearance.set_loaded(self._loaded)

    def set_values(self, s: SettingsSnapshot) -> None:
        """Đặt mọi giá trị từ ảnh chụp (không phát signal)."""
        self.set_name(s.name)
        self.set_visible(s.visible)
        self.set_stealth(s.stealth)
        self.set_rate_limit(s.rate_limit)
        self.set_retention(s.temp_retention_days)
        self.set_pending_receives(s.pending_receives, s.promised_bytes)
        self._device_names = dict(s.device_names)
        self.set_delta_sync(s.delta_sync)
        self.set_routing_rules(s.routing_rules)
        self.set_watch_portals(s.watch_portals)
        self.set_watch_portals_paused(s.watch_portals_paused)
        self.set_language(s.language, i18n.available_languages())
        self.appearance.set_theme(s.theme)
        self.appearance.set_accent(s.accent)
        self.appearance.set_sound_mode(s.sound_mode)
        self.appearance.set_sound_volume(s.sound_volume)
        self.appearance.set_auto_dismiss_notices(s.auto_dismiss_notices)
        self.appearance.set_tray_notifications(s.tray_notifications)
        with _blocked(self.create_subfolder_switch):
            self.create_subfolder_switch.setChecked(bool(s.create_subfolder))
        with _blocked(self.autostart_switch):
            self.autostart_switch.setChecked(bool(s.autostart))
        self.set_device_settings(s.devices)

    def set_name(self, name: str) -> None:
        self._name = name
        self.name_edit.saved = name
        self.name_edit.setText(name)
        self.set_name_error(None)

    def set_name_error(self, text: str | None) -> None:
        self._name_error = text
        self.name_error.setText(text or "")
        self.name_error.setVisible(bool(text))
        description = self.hint_for_name()
        self.name_edit.setAccessibleDescription(f"{text} {description}" if text else description)

    def reject_name(self, confirmed: str, error: str) -> None:
        """Node từ chối tên vừa gửi: tên đã lưu trở về `confirmed`, giữ chữ trong ô, hiện lỗi.

        Enter lần nữa gửi lại (chữ trong ô khác tên đã lưu)."""
        self._name = confirmed
        self.name_edit.saved = confirmed
        self.set_name_error(error)

    def hint_for_name(self) -> str:
        return name_hint(self._visible)

    def set_visible(self, visible: bool) -> None:
        self._visible = bool(visible)
        with _blocked(self.visible_switch):
            self.visible_switch.setChecked(self._visible)
        self._update_visibility_texts()

    def set_stealth(self, enabled: bool) -> None:
        self._stealth = bool(enabled)
        with _blocked(self.stealth_switch):
            self.stealth_switch.setChecked(self._stealth)

    def set_pending_receives(self, items: Sequence[PendingReceiveItem], promised_bytes: int = 0) -> None:
        self._pending_receives = tuple(items)
        self._promised_bytes = max(0, int(promised_bytes))
        self._rebuild_pending_receives()
        self._update_tab_order()

    def set_delta_sync(self, enabled: bool) -> None:
        self._delta_sync = bool(enabled)
        with _blocked(self.delta_switch):
            self.delta_switch.setChecked(self._delta_sync)

    def set_routing_rules(self, rules: Sequence[RoutingRule]) -> None:
        self._routing_rules = tuple(rules)
        self._rebuild_routing_rules()
        self._update_tab_order()

    def set_watch_portals(self, rules: Sequence[WatchPortalRule]) -> None:
        self._watch_portals = tuple(rules)
        self._rebuild_watch_portals()
        self._update_tab_order()

    def set_watch_portals_paused(self, paused: bool) -> None:
        """Đặt trạng thái tạm dừng mọi cổng đẩy (không phát signal)."""
        self._watch_portals_paused = bool(paused)
        with _blocked(self.watch_pause_button):
            self.watch_pause_button.setChecked(self._watch_portals_paused)
        self._rebuild_watch_portals()
        self._update_tab_order()

    def close_dialogs(self) -> None:
        """Đóng hộp thoại tạo quy tắc / chọn thư mục đang mở."""
        picker, self._dir_picker = self._dir_picker, None
        if picker is not None and isValid(picker):
            picker.close()
            picker.deleteLater()
        dlg, self._rule_dialog = self._rule_dialog, None
        if dlg is not None and isValid(dlg):
            dlg.close()
            dlg.deleteLater()

    def set_update_state(
        self,
        state: UpdateUiState,
        *,
        info: UpdateInfo | None = None,
        progress: tuple[int, int] | None = None,
    ) -> None:
        state_changed = state != self._update_state
        self._update_state = UpdateUiState(state)
        self._update_info = info
        self._update_progress = progress
        self._update_update_ui()
        if state_changed:
            self._update_tab_order()

    def set_language(self, code: str | None, available: Sequence[str]) -> None:
        self.appearance.set_language(code, available)

    def set_theme(self, value: str | None) -> None:
        self.appearance.set_theme(value)

    def set_accent(self, value: str | None) -> None:
        self.appearance.set_accent(value)

    def set_sound_mode(self, value: str | None) -> None:
        self.appearance.set_sound_mode(value)

    def set_sound_volume(self, value: int | None, *, force: bool = False) -> None:
        self.appearance.set_sound_volume(value, force=force)

    def set_auto_dismiss_notices(self, enabled: bool) -> None:
        self.appearance.set_auto_dismiss_notices(enabled)

    def set_tray_notifications(self, enabled: bool) -> None:
        self.appearance.set_tray_notifications(enabled)

    def set_autostart(self, state: autostart.AutostartState | None) -> None:
        """Trạng thái registry (None: đọc lỗi); UNSUPPORTED hay `autostart.supported()` False → ẩn hàng."""
        self._autostart = None if state is None else autostart.AutostartState(state)
        with _blocked(self.autostart_switch):
            self.autostart_switch.setChecked(self._autostart is autostart.AutostartState.ON)
        self._update_autostart()

    def set_rate_limit(self, value: int | None) -> None:
        self._rate_commit.stop()
        self._rate = value
        with _blocked(self.rate_checkbox), _blocked(self.rate_spin):
            self.rate_checkbox.setChecked(value is not None)
            if value is not None:
                self.rate_spin.setValue(bytes_to_rate(value))
            self.rate_spin.setEnabled(value is not None)

    def set_retention(self, days: int | None) -> None:
        self._retention_commit.stop()
        self._retention = days
        with _blocked(self.retention_spin):
            self.retention_spin.setValue(default_retention_days() if days is None else days)
        self._update_retention_suffix()

    def set_device_settings(self, mapping: Mapping[str, DeviceSettings]) -> None:
        self._device_settings = dict(mapping)
        for device_id, row in self._rows.items():
            row.set_ask(self._ask_of(device_id))
            row.set_clipboard(self._clipboard_of(device_id))
            row.set_receive_dir(self._receive_dir_of(device_id))

    def set_receive_dir(
        self, path: Path | None, unavailable: Path | None = None, pending: Path | None = None
    ) -> None:
        self._receive_dir, self._unavailable, self._pending = path, unavailable, pending
        self._update_receive_dir()

    def set_change_available(self, available: bool) -> None:
        """Hiện nút “Đổi…” (sau B1b, khi đã nối `ReceiveDirController`)."""
        self.change_dir_button.setVisible(bool(available))
        self._update_tab_order()

    def set_export_running(self, running: bool) -> None:
        self._export_running = bool(running)
        self.export_button.setEnabled(not self._export_running)
        self._update_export_text()

    def show_section(
        self,
        section: Section,
        device_id: str | None = None,
        *,
        focus: Literal["ask", "clipboard"] = "ask",
    ) -> None:
        """Mở mục `section`; `device_id` (mục Thiết bị tin cậy) → tiêu điểm vào ô “Hỏi trước khi nhận”
        của máy đó, hay ô “Đồng bộ clipboard” khi `focus="clipboard"` và trang đã có ảnh chụp."""
        target_section = canonical_section(section)
        self.nav.setCurrentRow(NAV_SECTIONS.index(target_section))
        if device_id is not None:
            row = self._rows.get(device_id)
            if row is not None:
                use_clipboard = focus == "clipboard" and self._loaded
                target = row.clipboard_checkbox if use_clipboard else row.ask_checkbox
                target.setFocus(Qt.FocusReason.OtherFocusReason)
                self._section_widgets[Section.DEVICES].ensureWidgetVisible(row)

    def show_notice(self, level: InfoLevel, text: texts.Text, *, action: texts.Text | None = None) -> None:
        self.info_bar.show_message(InfoLevel(level), text, action=action)

    def clear_notice(self) -> None:
        self.info_bar.clear()

    # ---- Bên trong: slot -----------------------------------------------------------------------

    def _on_nav_row(self, row: int) -> None:
        if 0 <= row < self.sections.count():
            self.sections.setCurrentIndex(row)

    def _on_name_finished(self) -> None:
        text = self.name_edit.text().strip()
        if text == self._name:
            if self.name_edit.text() != text:
                self.name_edit.setText(text)
            self.set_name_error(None)
            return
        if not text:
            self.set_name_error(name_empty_text())
            return
        try:
            validate_device_name(text)
        except (MessageError, ValueError, TypeError):
            self.set_name_error(name_invalid_text())
            return
        self.set_name_error(None)
        self.name_edit.saved = text  # Esc lúc đang lưu không trả về tên cũ
        self._name = text
        self.name_edit.setText(text)
        self.name_submitted.emit(text)

    def _on_visible_clicked(self, checked: bool) -> None:
        self._visible = bool(checked)
        self._update_visibility_texts()
        self.visible_toggled.emit(self._visible)

    def _on_stealth_clicked(self, checked: bool) -> None:
        self._stealth = bool(checked)
        self.stealth_toggled.emit(self._stealth)

    def _on_delta_clicked(self, checked: bool) -> None:
        self._delta_sync = bool(checked)
        self.delta_sync_toggled.emit(self._delta_sync)

    def _on_rate_checkbox(self, checked: bool) -> None:
        self.rate_spin.setEnabled(bool(checked))
        self._commit_rate()

    def _current_rate(self) -> int | None:
        if not self.rate_checkbox.isChecked():
            return None
        return rate_to_bytes(self.rate_spin.value())

    def _commit_rate(self) -> None:
        self._rate_commit.stop()
        if (
            self._rate is not None
            and self.rate_checkbox.isChecked()
            and self.rate_spin.value() == bytes_to_rate(self._rate)
        ):
            return  # ô vẫn hiện đúng giá trị đã lưu (có thể lệch lưới 0,1 MB/s): không đổi gì
        value = self._current_rate()
        if value == self._rate:
            return
        self._rate = value
        self.rate_limit_changed.emit(value)

    def _commit_retention(self) -> None:
        self._retention_commit.stop()
        days = self.retention_spin.value()
        shown = default_retention_days() if self._retention is None else self._retention
        if days == shown:
            return  # ô vẫn hiện đúng giá trị đã lưu (kể cả số bằng mặc định lưu tường minh)
        value = None if days == default_retention_days() else days
        if value == self._retention:
            return
        self._retention = value
        self.retention_changed.emit(value)

    def _on_open_dir(self) -> None:
        if self._receive_dir is not None:
            self.open_receive_dir_requested.emit(self._receive_dir)

    def _on_notices(self) -> None:
        if self._notices is not None:
            self.open_notices_requested.emit(self._notices)

    # ---- Bên trong: giao diện ------------------------------------------------------------------

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if not event.spontaneous():  # đổi trang, xuống khay: câu báo cũ không còn đúng
            self.info_bar.clear()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate()
        elif event.type() in _PALETTE_EVENTS and "nav" in self.__dict__:
            self._restyle()

    _add_section = _sections._add_section
    _row = _sections._row
    _build_general = _sections._build_general
    _build_appearance = _sections._build_appearance
    _build_devices = _sections._build_devices
    _build_advanced = _sections._build_advanced

    _rebuild_pending_receives = _rules._rebuild_pending_receives
    _device_label = _rules._device_label
    _paired_choices = _rules._paired_choices
    _clear_rule_cards = _rules._clear_rule_cards
    _add_rule_card = _rules._add_rule_card
    _rebuild_routing_rules = _rules._rebuild_routing_rules
    _update_routing_dry_run = _rules._update_routing_dry_run
    _rebuild_watch_portals = _rules._rebuild_watch_portals
    _toggle_routing_rule = _rules._toggle_routing_rule
    _remove_routing_rule = _rules._remove_routing_rule
    _toggle_watch_portal = _rules._toggle_watch_portal
    _remove_watch_portal = _rules._remove_watch_portal
    _open_dir_picker = _rules._open_dir_picker
    _on_watch_pause_clicked = _rules._on_watch_pause_clicked
    _open_add_routing_dialog = _rules._open_add_routing_dialog
    _open_edit_routing_dialog = _rules._open_edit_routing_dialog
    _open_add_watch_dialog = _rules._open_add_watch_dialog
    _open_edit_watch_dialog = _rules._open_edit_watch_dialog
    _open_rule_dialog = _rules._open_rule_dialog

    _update_retention_suffix = _sync._update_retention_suffix
    retranslate = _sync.retranslate
    _update_update_ui = _sync._update_update_ui
    _update_visibility_texts = _sync._update_visibility_texts
    _update_autostart = _sync._update_autostart
    _update_receive_dir = _sync._update_receive_dir
    _update_shortcuts_table = _sync._update_shortcuts_table
    _update_export_text = _sync._update_export_text
    _sync_devices = _sync._sync_devices
    _update_tab_order = _sync._update_tab_order
    _restyle = _sync._restyle
