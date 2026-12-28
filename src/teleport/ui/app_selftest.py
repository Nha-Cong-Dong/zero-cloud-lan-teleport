"""Tiện ích khởi động, nhật ký, định danh Windows, lần chạy đầu và `--selftest`."""

from __future__ import annotations

import contextlib
import functools
import logging.handlers
import os
import signal
import sys
import threading
import unicodedata
from collections.abc import Callable
from pathlib import Path
from types import FrameType
from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QBuffer, QIODevice, QObject, QTimer
from PySide6.QtGui import QFontInfo, QImageReader
from PySide6.QtWidgets import QApplication, QWidget

from teleport import paths
from teleport.app import autostart
from teleport.app import node as app_node
from teleport.app.clipboard import ClipboardBackend, ClipOutcome, ClipPushResult
from teleport.app.devices import DeviceView
from teleport.app.settings import Settings
from teleport.app.transfers import Direction, FileEntry, OfferReceived, TransferKey
from teleport.atomic import write_atomic
from teleport.trust.identity import Identity
from teleport.ui import errorlog, fonts, icons, ipc, logo, receive_dir, texts
from teleport.ui.appearance import AppearanceSection
from teleport.ui.bridge import NodeOptions, StartError
from teleport.ui.chat_bubbles import OfferPanel
from teleport.ui.clipboard_qt import QtClipboardBackend
from teleport.ui.first_run import TextSource
from teleport.ui.floating_bubble import FloatingBubble
from teleport.ui.main_window import MainWindow, Page
from teleport.ui.offer import OfferBook, OfferPrompts
from teleport.ui.receive_dir import ReceiveDirController
from teleport.ui.send_picker import SendPickerDialog
from teleport.ui.settings import SettingsPage, autostart_state_hint
from teleport.ui.transfers import TransfersController
from teleport.ui.tray import ClipNotice, ClipNoticeKind, SendTarget, Tray, TrayBadge, make_icon

if TYPE_CHECKING:
    from teleport.ui.app import GuiApp

log = logging.getLogger("teleport.ui.app")


def log_files(config_dir: Path) -> list[Path]:
    """File log để xuất, bản cũ (đã xoay) trước: `teleport.log.1`, `teleport.log`."""
    import teleport.ui.app as _app

    directory = config_dir / _app.LOG_DIR
    return [directory / f"{_app.LOG_FILE}.{n}" for n in range(_app.LOG_BACKUPS, 0, -1)] + [
        directory / _app.LOG_FILE
    ]


def _saved_settings(config_dir: Path) -> Settings:
    """`settings.json` đọc một lần lúc khởi động, chỉ đọc; lỗi gì cũng `Settings()` (mặc định)."""
    try:
        return Settings.load(config_dir)
    except Exception as e:
        log.debug("không đọc được cài đặt đã lưu: %s", type(e).__name__)
        return Settings()


def _default_options(config_dir: Path) -> NodeOptions:
    """Mặc định: thư mục nhận đã lưu (`ReceiveDirChoice.SAVED`), mọi địa chỉ, mDNS quảng bá."""
    return NodeOptions(config_dir=config_dir)


class _NoIdentityYet:
    """Đứng thay `Identity` khi chưa có danh tính: mã máy chưa biết."""

    device_id = "????"


_FALLBACK_NAME = f"Teleport-{_NoIdentityYet.device_id[:4]}"


def planned_device_name() -> str:
    """Tên node sẽ dùng khi `Node.start` tạo danh tính: `app.node.default_device_name`.

    Hostname dùng được (gần như luôn vậy) thì đúng là tên đó; không thì app dùng `Teleport-<4 ký tự
    đầu mã máy>`, mà mã máy chưa có nên hiện `Teleport-????`. Không I/O đĩa hay mạng.

    Chạy trên thread Qt, nên hostname lấy bằng `socket.gethostname()` (`app.node._hostname`), không qua
    `platform.uname()` (truy vấn WMI qua COM trên Windows, docstring của `_hostname`).
    """
    return app_node.default_device_name(cast(Identity, _NoIdentityYet()))


def suggested_device_name(config_dir: Path) -> str:
    """Tên gợi ý ở màn lần chạy đầu: tên đã lưu (`settings.json`, chỉ đọc), không thì
    `planned_device_name()`; tên dự phòng `Teleport-????` thì "" (người dùng phải gõ tên)."""
    try:
        saved = Settings.load(config_dir).name
    except Exception as e:
        log.debug("không đọc được tên đã lưu: %s", type(e).__name__)
        saved = None
    if saved:
        return saved
    name = planned_device_name()
    return "" if name == _FALLBACK_NAME else name


def _suggested_receive_dir(config_dir: Path) -> Path:
    """Thư mục nhận gợi ý: thư mục đã lưu (chỉ đọc), không thì `paths.default_receive_dir()` (không tạo)."""
    try:
        saved = Settings.load(config_dir).receive_dir
    except Exception as e:
        log.debug("không đọc được thư mục nhận đã lưu: %s", type(e).__name__)
        saved = None
    return Path(saved) if saved else paths.default_receive_dir()


def _first_run_autostart(config_dir: Path) -> tuple[bool | None, TextSource]:
    """(trạng thái ban đầu của công tắc, câu trạng thái) ở màn lần chạy đầu; None: ẩn hàng (spec D1 Q7)."""
    try:
        if not autostart.supported():
            return None, ""
        state = autostart.state(config_dir)
    except autostart.AutostartUnsupported:
        return None, ""
    except Exception as e:  # đọc lỗi: bật sẵn, không câu thêm (Cài đặt sẽ báo)
        log.debug(
            "không đọc được trạng thái khởi động cùng %s: %s",
            autostart.os_display_name(),
            type(e).__name__,
        )
        return True, ""
    if state is autostart.AutostartState.UNSUPPORTED:
        return None, ""
    if state in (autostart.AutostartState.OTHER, autostart.AutostartState.BLOCKED):
        return False, functools.partial(autostart_state_hint, state)
    return True, ""


def _set_receiving_paused(node: app_node.Node, paused: bool) -> bool:
    """Thread node: tạm dừng (True) hay nhận lại (False) `offer` mới; trả giá trị node đang giữ."""
    node.transfers.pause_receiving(paused)
    return node.transfers.receiving_paused


def _peer_name_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).strip().casefold()


def _qt_clipboard(parent: QObject) -> ClipboardBackend:
    """Backend clipboard của GUI thật (thread Qt)."""
    return QtClipboardBackend(parent)


async def _retry_clipboard(node: app_node.Node, *, device_id: str) -> ClipOutcome:
    """Thread node: “Thử lại” ghi clipboard; node không đồng bộ clipboard → `NOTHING_TO_RETRY`."""
    sync = node.clipboard
    if sync is None:
        return ClipOutcome.NOTHING_TO_RETRY
    return await sync.retry_write(device_id)


async def _push_clipboard(node: app_node.Node, *, device_id: str) -> ClipPushResult:
    """Thread node: “Gửi clipboard” thủ công tới `device_id`."""
    sync = node.clipboard
    if sync is None:
        return ClipPushResult.FAILED
    return await sync.push_now(device_id)


async def _send_chat_text(node: app_node.Node, *, device_id: str, text: str) -> tuple[str, str] | None:
    """Thread node: gửi tin nhắn văn bản trực tiếp (hoặc xếp hàng khi ngoại tuyến)."""
    msg_id = await node.send_chat_text(device_id, text, queue_if_offline=True)
    if msg_id is None:
        return None
    status = "sent"
    for entry in node.chat_history(device_id):
        if entry.msg_id == msg_id:
            status = entry.status.value
            break
    return (msg_id, status)


async def _retry_chat_text(node: app_node.Node, *, device_id: str, msg_id: str) -> bool:
    """Thread node: thử gửi lại tin nhắn đang chờ / lỗi."""
    return await node.retry_chat_text(device_id, msg_id)


def _mark_first_run_done(node: app_node.Node) -> bool:
    """Thread node: ghi `first_run_done=True` khi còn False; True nếu vừa ghi."""
    if node.settings.first_run_done:
        return False
    node.set_ui_preferences(first_run_done=True)
    return True


_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def _setup_logging() -> None:
    if sys.stderr is not None and not logging.getLogger().handlers:
        logging.basicConfig(level=logging.WARNING, format=_LOG_FORMAT)


def _attach_file_log(config_dir: Path) -> logging.Handler | None:
    """Gắn log ra `<config_dir>/logs/teleport.log` (xoay 2 file) vào logger gốc; lỗi → None.

    Chỉ gọi khi đã là bản duy nhất của `config_dir` (giữ `gui.lock`). Mở file lúc ghi dòng đầu tiên
    (`delay=True`), nên chạy bình thường không có lỗi thì không tạo file.
    """
    import teleport.ui.app as _app

    try:
        directory = config_dir / _app.LOG_DIR
        directory.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            directory / _app.LOG_FILE,
            maxBytes=_app.LOG_MAX_BYTES,
            backupCount=_app.LOG_BACKUPS,
            encoding="utf-8",
            delay=True,
        )
    except OSError as e:
        log.warning("không mở được file log (%s)", type(e).__name__)
        return None
    handler.setLevel(logging.WARNING)
    handler.setFormatter(errorlog.RedactingFormatter(_LOG_FORMAT))
    logging.getLogger().addHandler(handler)
    return handler


def _detach_file_log(handler: logging.Handler | None) -> None:
    if handler is not None:
        logging.getLogger().removeHandler(handler)
        handler.close()


def _set_app_user_model_id() -> None:
    """Đặt `APP_USER_MODEL_ID` (Windows, không phải bản exe; xem docstring module). Không ném lỗi."""
    import teleport.ui.app as _app

    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return
    import ctypes

    try:
        result = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_app.APP_USER_MODEL_ID)
    except Exception as e:  # thiếu hàm (Windows quá cũ) hay ctypes lỗi
        log.debug("không đặt được AppUserModelID: %s", type(e).__name__)
        return
    if result != 0:  # HRESULT khác S_OK
        log.debug("SetCurrentProcessExplicitAppUserModelID trả 0x%08x", result & 0xFFFFFFFF)


def _register_app_user_model_id(config_dir: Path) -> None:
    """Đăng ký tên hiển thị và icon cho `APP_USER_MODEL_ID` ở HKCU (docstring module). Không ném lỗi."""
    import teleport.ui.app as _app

    if sys.platform != "win32":
        return
    if getattr(sys, "frozen", False):
        return
    import winreg

    icon = config_dir / _app.AUMID_ICON_FILE
    try:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not logo.pixmap(_app.AUMID_ICON_SIZE).save(buffer, "PNG"):
            raise OSError(f"không vẽ được {_app.AUMID_ICON_FILE}")
        png = bytes(buffer.data().data())
        try:
            same = icon.read_bytes() == png
        except FileNotFoundError:
            same = False
        if not same:
            write_atomic(icon, png)  # Windows có thể đọc icon bất cứ lúc nào
        access = winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _app.AUMID_REGISTRY_KEY, 0, access) as key:
            for name, value in (("DisplayName", texts.APP_NAME), ("IconUri", str(icon))):
                try:
                    current = winreg.QueryValueEx(key, name)
                except FileNotFoundError:
                    current = None
                if current != (value, winreg.REG_SZ):
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
    except OSError as e:
        log.debug("không đăng ký được tên cho AppUserModelID: %s", type(e).__name__)


def _assets_ok() -> bool:
    """Phần tài sản của `--selftest`: font điểm nhấn và một icon (xem docstring module)."""
    import teleport.ui.app as _app

    fonts.install()
    error = fonts.last_error()
    if error in (fonts.MISSING, fonts.REJECTED):
        log.error("selftest: font điểm nhấn lỗi (%s)", error)
        return False
    if getattr(sys, "frozen", False):
        weights = {_app.theme.TextStyle.SECTION: "Medium", _app.theme.TextStyle.TITLE: "Bold"}
        for style, expected in weights.items():
            actual = QFontInfo(_app.theme.font_for(style)).styleName()
            if actual != expected:
                log.error("selftest: %s là %r, cần %r", style.name, actual, expected)
                return False
    if icons.pixmap("checkmark_circle", 20, _app.theme.tokens(False).success).isNull():
        log.error("selftest: không vẽ được icon")
        return False
    supported = {
        bytes(fmt.data()).decode("ascii", "ignore").lower() for fmt in QImageReader.supportedImageFormats()
    }
    missing_formats = sorted({"png", "jpeg", "webp", "gif", "ico"} - supported)
    if missing_formats:
        log.error("selftest: thiếu codec giải mã ảnh %s", ", ".join(missing_formats))
        return False
    for code in _app.i18n.available_languages():
        if code != _app.i18n.SOURCE_LANGUAGE and not _app.i18n.loadable(code):
            log.error("selftest: không nạp được bản dịch %s", code)
            return False
    return True


def _offer_selftest() -> bool:
    """Phần lời mời nhận file của `--selftest`: `OfferBook`, `OfferPanel`, một hộp hỏi có ô “Luôn
    nhận”; đóng hết, không quyết định."""
    key = TransferKey("0" * 64, Direction.RECEIVE, "0" * 32)
    item = OfferReceived(key, "Teleport", (FileEntry("a.txt", 1, 0),), ("a.txt",), 1, False)
    book = OfferBook()
    prompts = OfferPrompts(book, Path("Teleport"))
    answered: list[object] = []
    book.answered.connect(lambda *args: answered.append(args))
    if not book.add(item):
        return False
    entry = book.entry(key)
    panel = OfferPanel()
    if entry is None:
        return False
    panel.set_entry(entry, Path("Teleport"), None)
    box = prompts.preview(key)  # dựng, không hiện
    ok = box is not None and box.findChild(QWidget, "offerAlways") is not None
    ok = ok and len(panel.focus_widgets()) == 4
    book.clear()
    if box is not None:
        box.deleteLater()
    panel.deleteLater()
    prompts.deleteLater()
    book.deleteLater()
    return ok and not answered and not prompts.keys()


def _send_picker_ok(window: MainWindow) -> bool:
    """Phần “Gửi từ File Explorer” của `--selftest`: một vòng `encode_send` → `IpcReader`, rồi dựng
    `SendPickerDialog` với hai file giả và một máy giả (không hiện; Gửi chưa bật), đóng."""
    root = "C:\\Teleport" if os.name == "nt" else "/Teleport"
    files = ipc.prepare_send(["a.txt", "b.txt"], cwd=root)
    decision = ipc.IpcReader().feed(ipc.encode_send(files))
    if not isinstance(decision, ipc.SendCommand) or tuple(Path(p) for p in decision.paths) != files:
        log.error("selftest: lệnh send không đọc lại được")
        return False
    view = DeviceView(
        "0" * 64, "Teleport", None, paired=True, online=True, connected=False, addresses=(), port=None
    )
    window.devices.reset((view,))
    dialog = SendPickerDialog(files, window.conversations.model, window)
    ok = (
        dialog.files_view.count() == len(files)
        and dialog.device_ids() == [view.device_id]
        and dialog.selected_device() is None
        and not dialog.send_button.isEnabled()
    )
    dialog.reject()
    dialog.deleteLater()
    window.devices.reset(())
    if not ok:
        log.error("selftest: hộp gửi file sai")
    return ok


def _tray_ok(tray: Tray) -> bool:
    """Phần khay của `--selftest` (spec D4 mục 14.17): một vòng setter, mỗi dấu vẽ ra được, menu con."""
    tray.set_running(True)
    tray.set_activity(2)
    tray.set_receiving_paused(True)
    tray.set_receiving_unavailable(True)
    tray.set_receiving_unavailable(False)
    tray.set_receiving_paused(False)
    tray.set_activity(0)
    tray.flash_clipboard(ClipNotice(ClipNoticeKind.RECEIVED, "Teleport"))
    if tray.badge is not TrayBadge.CLIPBOARD:
        log.error("selftest: khay không hiện dấu clipboard")
        return False
    tray.set_running(False)
    for badge in TrayBadge:
        if make_icon(badge).pixmap(32).isNull():
            log.error("selftest: không vẽ được biểu tượng khay %s", badge.value)
            return False
    tray.set_send_targets_provider(lambda: [SendTarget("selftest", "Teleport", False)])
    tray.menu.aboutToShow.emit()
    if len(tray.send_menu.actions()) != 1 or len(tray.actions()) != 7:
        log.error("selftest: menu khay sai")
        return False
    return True


def _selftest(app: QApplication) -> int:
    """Kiểm tài sản, dựng i18n, theme, cửa sổ, khay, luồng chat mà không hiện; không khóa, không mạng."""
    import teleport.ui.app as _app

    try:
        _app.i18n.install(app)
        if not _assets_ok():
            return _app.EXIT_ERROR
        _app.theme.apply(app)
        AppearanceSection().deleteLater()
        bubble = FloatingBubble()
        bubble.set_progress(42)
        bubble.retranslate()
        bubble.dispose()
        bubble.deleteLater()
        _app.theme.set_preference(app, _app.theme.Mode.DARK, None)
        _app.theme.set_preference(app, _app.theme.Mode.SYSTEM, None)
        window = MainWindow()
        tray = Tray()
        window.show_welcome(planned_device_name())
        window.show_welcome("Teleport", Path("Teleport"), autostart=True)  # form có công tắc
        window.show_starting()
        window.show_running("Teleport", Path("Teleport"))
        window.show_running("Teleport", None, Path("Teleport"))
        window.devices.reset(())
        for code in StartError:
            window.show_error(code.value, "")
        settings_page = SettingsPage(window.devices, window.pages)
        window.add_page(Page.SETTINGS, settings_page)
        settings_page.set_receive_dir(Path("Teleport"))
        transfers = TransfersController(window, tray)
        transfers.attach(None)
        controller = ReceiveDirController()
        controller.attach(None)
        transfers.view.show_notice(receive_dir.unavailable_text(Path("Teleport")))
        transfers.view.hide_notice()
        if not _tray_ok(tray):
            return _app.EXIT_ERROR
        if (
            len(tray.actions()) != 7
            or transfers.offers.keys()
            or transfers.view.rows()
            or controller.choose(window)
            or not _offer_selftest()
            or not _send_picker_ok(window)
        ):
            return _app.EXIT_ERROR
        app.processEvents()
        tray.dispose()
        window.deleteLater()
        app.processEvents()
        return _app.EXIT_OK
    except Exception:
        log.exception("selftest lỗi")
        return _app.EXIT_ERROR


def _install_sigint(controller: GuiApp) -> Callable[[], None]:
    """Ctrl+C → luồng Thoát. Trả hàm khôi phục handler cũ."""
    import teleport.ui.app as _app

    if threading.current_thread() is not threading.main_thread():
        return lambda: None
    previous = signal.getsignal(signal.SIGINT)

    def handler(signum: int, frame: FrameType | None) -> None:
        QTimer.singleShot(0, functools.partial(controller.request_quit, confirm=False))

    try:
        signal.signal(signal.SIGINT, handler)
    except (ValueError, OSError):
        return lambda: None
    poll = QTimer(controller)
    poll.timeout.connect(lambda: None)  # cho Python có dịp chạy handler tín hiệu
    poll.start(_app._SIGNAL_POLL_MS)

    def restore() -> None:
        poll.stop()
        with contextlib.suppress(ValueError, OSError, TypeError):
            signal.signal(signal.SIGINT, previous)

    return restore
