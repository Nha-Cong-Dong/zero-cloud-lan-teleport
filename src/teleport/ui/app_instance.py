"""Cơ chế một bản chạy mỗi thư mục cấu hình (`SingleInstance`) và kiểm tra `--send`."""

from __future__ import annotations

import functools
import getpass
import hashlib
import logging.handlers
import os
import secrets
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from teleport.atomic import write_atomic
from teleport.lock import NodeLock, NodeLockedError
from teleport.ui import ipc, send, texts

log = logging.getLogger("teleport.ui.app")


def server_name(config_dir: Path, key: bytes | None = None) -> str:
    """Tên `QLocalServer` của thư mục cấu hình: ổn định, không lộ đường dẫn, riêng mỗi người dùng,
    không đoán được khi không đọc được `gui.key`.

    `"teleport-" + sha256(user \\0 norm \\0 key)[:24]` (hex), `user` và `norm` mã hóa UTF-8
    (`surrogatepass`), `norm = normcase(realpath(config_dir))` (Windows: không phân biệt hoa thường, bỏ
    `\\` cuối). `getpass.getuser()` lỗi thì `user = ""`. `key` None: đọc `gui.key` của `config_dir`
    (`read_key`); chưa có hay hỏng thì tính với khóa rỗng — tên đó không bản nào lắng nghe (bản giữ
    `gui.lock` luôn có khóa `GUI_KEY_BYTES` byte), chỉ để công cụ và test tính tên không cần khóa.
    """
    if key is None:
        key = read_key(config_dir) or b""
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    norm = os.path.normcase(os.path.realpath(os.fspath(config_dir)))
    material = f"{user}\0{norm}\0".encode("utf-8", "surrogatepass") + key
    return "teleport-" + hashlib.sha256(material).hexdigest()[:24]


def read_key(config_dir: Path) -> bytes | None:
    """Khóa trong `<config_dir>/gui.key`; chưa có, không đọc được hay sai độ dài → None."""
    import teleport.ui.app as _app

    try:
        data = (Path(config_dir) / _app.GUI_KEY_FILE).read_bytes()
    except OSError:
        return None
    return data if len(data) == _app.GUI_KEY_BYTES else None


def _new_key(config_dir: Path) -> bytes:
    """Bản giữ `gui.lock`: khóa mới mỗi lần (ghi nguyên tử, 0o600). Không ghi được → OSError."""
    import teleport.ui.app as _app

    key = secrets.token_bytes(_app.GUI_KEY_BYTES)
    write_atomic(Path(config_dir) / _app.GUI_KEY_FILE, key)
    return key


def _name_taken(name: str) -> bool:
    """Đã có server lắng nghe tên `name` (kẻ chiếm chỗ): nối thử rồi ngắt ngay, không gửi gì."""
    import teleport.ui.app as _app

    sock = QLocalSocket()
    try:
        sock.connectToServer(name)
        return bool(sock.waitForConnected(_app._CONNECT_TIMEOUT_MS))
    finally:
        sock.abort()
        sock.deleteLater()


def _allow_foreground() -> None:
    """Windows: cho bản đang chạy giành tiêu điểm khi nhận lệnh (`AllowSetForegroundWindow`). Lỗi → DEBUG."""
    import teleport.ui.app as _app

    if sys.platform != "win32":
        return
    import ctypes

    try:
        if not ctypes.windll.user32.AllowSetForegroundWindow(_app._ASFW_ANY):
            log.debug("AllowSetForegroundWindow lỗi %d", ctypes.GetLastError())
    except Exception as e:
        log.debug("không gọi được AllowSetForegroundWindow: %s", type(e).__name__)


def _send_command(name: str, data: bytes) -> bool:
    """Nối tới bản đang chạy và gửi một lệnh (`ui.ipc`); True chỉ khi lệnh đã tới.

    “Đã tới” là server **đóng** kết nối trong `IPC_ACK_TIMEOUT_MS` (server luôn đóng sau khi quyết
    định); nối được mà server không đóng (hàng chờ bị chiếm, server treo) → False, `acquire` thử lại.
    Chờ trong một vòng sự kiện con, không tự ngắt ngay: đóng ống trước khi server kịp đọc thì Windows
    bỏ mất dữ liệu. Chờ bằng vòng sự kiện (không `waitForDisconnected`) để server cùng tiến trình
    (test) vẫn chạy được, và để Qt ghi nốt phần lệnh chưa ghi hết.
    """
    import teleport.ui.app as _app

    sock = QLocalSocket()
    closed: list[bool] = []
    try:
        sock.connectToServer(name)
        if not sock.waitForConnected(_app._CONNECT_TIMEOUT_MS):
            return False
        _allow_foreground()
        loop = QEventLoop()

        def on_closed() -> None:
            closed.append(True)
            loop.quit()

        def on_error(error: QLocalSocket.LocalSocketError) -> None:
            if (
                error == QLocalSocket.LocalSocketError.PeerClosedError
            ):  # server đóng (có thể trước `disconnected`)
                closed.append(True)
            loop.quit()

        sock.disconnected.connect(on_closed)
        sock.errorOccurred.connect(on_error)
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(_app.IPC_ACK_TIMEOUT_MS)
        sock.write(data)
        sock.flush()
        if sock.state() == QLocalSocket.LocalSocketState.ConnectedState:
            loop.exec()
        else:
            closed.append(True)
        timer.stop()
        return bool(closed)
    finally:
        sock.abort()
        sock.deleteLater()


def _send_show(name: str) -> bool:
    """Gửi lệnh `show` (`_send_command`)."""
    import teleport.ui.app as _app

    return _send_command(name, _app.SHOW_COMMAND)


def _pause(milliseconds: int) -> None:
    """Chờ mà vẫn xử lý sự kiện Qt (không `time.sleep` trên thread Qt)."""
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


class SingleInstance(QObject):
    """Giữ `gui.lock` và server nhận lệnh `show` / `send` của bản GUI đang chạy cho một thư mục cấu hình."""

    show_requested = Signal()
    send_requested = Signal(object)  # tuple[Path, ...] đã qua luật của `ui.ipc`

    def __init__(self, lock: NodeLock, name: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = lock
        self._name = name
        self._server: QLocalServer | None = None
        self._clients: dict[QLocalSocket, ipc.IpcReader] = {}

    @classmethod
    def acquire(
        cls, config_dir: Path, wait: float = 3.0, *, message: bytes = ipc.SHOW_COMMAND
    ) -> SingleInstance | None:
        """Thành bản duy nhất của `config_dir`, hoặc gửi `message` cho bản đang chạy (trả None).

        Mỗi vòng thử lấy `gui.lock` **trước**: được thì tạo `gui.key` mới (tên chưa ai lắng nghe,
        `_fresh_name`), `removeServer` + `listen` và trả bản này; chỉ khi khóa đang bị giữ mới đọc
        `gui.key` và nối tới server để gửi `message` (tới khi server đóng kết nối, `_send_command`).
        Làm ngược lại thì một người dùng khác dựng trước pipe/socket cùng tên là đủ làm GUI tưởng đã
        có bản khác rồi thoát (từ chối dịch vụ cục bộ); `gui.lock` nằm trong thư mục cấu hình của chính
        người dùng nên không giả được. Hết `wait` giây mà không được gì → TimeoutError (lần thử cuối bắt
        đầu trước hạn có thể chờ thêm tới một lần nối và một `IPC_ACK_TIMEOUT_MS`).
        Không tạo/khóa được `gui.lock` hay không ghi được `gui.key` → OSError (đã nhả khóa).
        """
        import teleport.ui.app as _app

        config_dir = Path(config_dir)
        deadline = time.monotonic() + max(0.0, wait)
        while True:
            lock = NodeLock(config_dir, _app.GUI_LOCK_FILE)
            try:
                lock.acquire()
            except NodeLockedError:
                pass
            else:
                try:
                    name = cls._fresh_name(config_dir)  # khóa mới, trước `listen`
                except OSError:
                    lock.release()
                    raise
                if name is None:  # mọi tên thử đều đã bị chiếm
                    log.warning("không mở được kênh nhận lệnh từ bản Teleport khác: tên đã bị chiếm")
                    try:  # để bản thứ hai không gửi lệnh tới kẻ đang chiếm tên của khóa cuối
                        (config_dir / _app.GUI_KEY_FILE).unlink(missing_ok=True)
                    except OSError:
                        log.debug("không xóa được gui.key", exc_info=True)
                    return cls(lock, "")
                instance = cls(lock, name)
                instance._listen()
                return instance
            peer_key = read_key(config_dir)
            if peer_key is not None and _send_command(server_name(config_dir, peer_key), message):
                return None
            if time.monotonic() >= deadline:
                raise TimeoutError("một bản Teleport khác giữ gui.lock nhưng không trả lời")
            _pause(_app._ACQUIRE_RETRY_MS)

    @staticmethod
    def _fresh_name(config_dir: Path) -> str | None:
        """Tên server với một khóa mới chưa ai lắng nghe; `_LISTEN_ATTEMPTS` lần đều bị chiếm → None."""
        import teleport.ui.app as _app

        for _ in range(_app._LISTEN_ATTEMPTS):
            name = server_name(config_dir, _new_key(config_dir))
            if not _name_taken(name):
                return name
        return None

    @property
    def name(self) -> str:
        """Tên server (rỗng khi không mở được vì tên bị chiếm)."""
        return self._name

    @property
    def listening(self) -> bool:
        return self._server is not None and self._server.isListening()

    def stop_listening(self) -> None:
        """Đóng server và ngắt các kết nối, vẫn giữ `gui.lock` (đang thoát). Gọi nhiều lần không sao."""
        server, self._server = self._server, None
        if server is not None:
            server.close()
            server.deleteLater()
        for sock in list(self._clients):
            self._drop(sock)

    def close(self) -> None:
        """`stop_listening()` rồi nhả `gui.lock`. Gọi nhiều lần không sao."""
        self.stop_listening()
        self._lock.release()

    def _listen(self) -> None:
        import teleport.ui.app as _app

        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self._name)  # an toàn: đang giữ gui.lock
        if not server.listen(self._name):
            log.warning("không mở được kênh nhận lệnh từ bản Teleport khác: %s", server.errorString())
            server.deleteLater()
            return
        server.setMaxPendingConnections(_app.IPC_MAX_CONNECTIONS)
        server.newConnection.connect(self._on_new_connection)
        self._server = server

    def _on_new_connection(self) -> None:
        """Nhận kết nối chờ tới khi đủ `IPC_MAX_CONNECTIONS`; còn lại chờ trong hàng của server.

        Hàng chờ của `QLocalServer` cũng giới hạn ở `IPC_MAX_CONNECTIONS` (`setMaxPendingConnections`):
        đầy thì bên nối tới không nối được và thử lại sau, nên kết nối im lặng không chiếm chỗ mãi
        (mỗi kết nối đã nhận bị ngắt sau `IPC_READ_TIMEOUT_MS`, tính cho cả lệnh).
        """
        import teleport.ui.app as _app

        server = self._server
        while (
            server is not None
            and len(self._clients) < _app.IPC_MAX_CONNECTIONS
            and server.hasPendingConnections()
        ):
            sock = server.nextPendingConnection()
            if sock is None:
                break
            sock.setReadBufferSize(_app.IPC_MAX_BYTES + 1)
            self._clients[sock] = ipc.IpcReader()
            timer = QTimer(sock)
            timer.setSingleShot(True)
            timer.timeout.connect(functools.partial(self._expire, sock))
            timer.start(_app.IPC_READ_TIMEOUT_MS)
            sock.readyRead.connect(functools.partial(self._on_ready_read, sock, False))
            sock.disconnected.connect(functools.partial(self._on_ready_read, sock, True))
            sock.errorOccurred.connect(functools.partial(self._on_socket_error, sock))
            # Đã đóng hay lỗi lúc nhận (`disconnected` đã phát trước khi nối): quyết định ngay, không giữ
            # chỗ trọn `IPC_READ_TIMEOUT_MS` (tan-cong F5: mở/đóng liên tục làm kênh bận cả phút).
            alive = sock.state() == QLocalSocket.LocalSocketState.ConnectedState and sock.isValid()
            self._on_ready_read(sock, not alive)

    def _on_ready_read(self, sock: QLocalSocket, final: bool) -> None:
        import teleport.ui.app as _app

        reader = self._clients.get(sock)
        if reader is None:
            return
        decision: ipc.Decision | None = None
        while decision is None and sock.bytesAvailable() > 0:
            data = bytes(sock.read(_app.IPC_MAX_BYTES + 1).data())
            if not data:
                break
            decision = reader.feed(data)
        if decision is None and final:
            decision = reader.close()
        if decision is None:
            return
        self._drop(sock)  # đóng kết nối trước khi phát signal
        if isinstance(decision, ipc.Dropped):
            log.debug("bỏ một lệnh từ bản Teleport khác: %s", decision.reason.value)
        elif isinstance(decision, ipc.SendCommand):
            log.debug("nhận lệnh gửi %d file từ bản Teleport khác", len(decision.paths))
            self.send_requested.emit(tuple(Path(p) for p in decision.paths))
        else:
            self.show_requested.emit()

    def _on_socket_error(self, sock: QLocalSocket, *_error: object) -> None:
        """Lỗi socket (thường là máy kia đã đóng): đọc nốt bộ đệm rồi quyết định ngay."""
        self._on_ready_read(sock, True)

    def _expire(self, sock: QLocalSocket) -> None:
        """Hết `IPC_READ_TIMEOUT_MS` mà chưa có quyết định: bỏ lệnh."""
        if sock in self._clients:
            log.debug("bỏ một lệnh từ bản Teleport khác: %s", ipc.DropReason.TIMEOUT.value)
            self._drop(sock)

    def _drop(self, sock: QLocalSocket) -> None:
        if self._clients.pop(sock, None) is None:
            return
        sock.abort()
        sock.deleteLater()
        if self._server is not None:
            QTimer.singleShot(0, self._on_new_connection)  # nhận kết nối đang chờ trong hàng


def send_args_head() -> str:
    """Câu chính của hộp lỗi khi tham số `--send` không dùng được."""
    return QCoreApplication.translate("GuiApp", "Không mở được hộp gửi file.")


def _middle_cut(text: str, limit: int) -> str:
    """`text` dài quá `limit` ký tự thì cắt ở giữa, chèn “…” (kết quả đúng `limit` ký tự)."""
    if len(text) <= limit:
        return text
    keep = max(0, limit - 1)
    head = keep // 2
    return text[:head] + "…" + text[len(text) - (keep - head) :]


def send_args_hint(kind: ipc.SendArgsErrorKind, path: str | None = None) -> str:
    """Câu gợi ý của hộp lỗi `--send`. `path` (BAD_PATH) qua `send.printable`, cắt giữa còn
    ≤ `SEND_PATH_HINT_MAX` ký tự."""
    import teleport.ui.app as _app

    t = QCoreApplication.translate
    if kind is ipc.SendArgsErrorKind.TOO_MANY:
        return send.too_many_text()
    if kind is ipc.SendArgsErrorKind.TOO_LARGE:
        return t("GuiApp", "Bạn chọn quá nhiều file một lần. Hãy chọn ít file hơn rồi gửi lại.")
    shown = _middle_cut(send.printable(path or ""), _app.SEND_PATH_HINT_MAX)
    return texts.fill(
        t(
            "GuiApp",
            "{path} không phải đường dẫn đầy đủ tới một file. Hãy chọn file trong File Explorer rồi gửi lại.",
        ),
        path=shown,
    )


def _current_dir() -> str:
    """Thư mục hiện hành để nối đường dẫn tương đối của `--send`; lỗi (thư mục đã bị xóa) → ""."""
    try:
        return os.getcwd()
    except OSError:
        return ""
