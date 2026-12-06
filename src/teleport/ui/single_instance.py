"""Khóa một bản GUI mỗi thư mục cấu hình (`gui.lock`) và server IPC cục bộ (`SingleInstance`)."""

from __future__ import annotations

import functools
import getpass
import hashlib
import logging
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEventLoop, QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from teleport.atomic import write_atomic
from teleport.lock import NodeLock, NodeLockedError
from teleport.ui import ipc

GUI_LOCK_FILE = "gui.lock"
GUI_KEY_FILE = "gui.key"
GUI_KEY_BYTES = 32
SHOW_COMMAND = ipc.SHOW_COMMAND
IPC_MAX_BYTES = ipc.MAX_BYTES
IPC_READ_TIMEOUT_MS = 1000
IPC_ACK_TIMEOUT_MS = 2500
IPC_MAX_CONNECTIONS = 4

_CONNECT_TIMEOUT_MS = 200
_LISTEN_ATTEMPTS = 3
_ACQUIRE_RETRY_MS = 100
_ASFW_ANY = -1

log = logging.getLogger("teleport.ui.app")


def _seam(name: str, default: Any) -> Any:
    """Đọc seam/hằng từ `teleport.ui.app` nếu đã nạp để mọi `monkeypatch` trên `ui.app` có hiệu lực."""
    mod = sys.modules.get("teleport.ui.app")
    if mod is not None:
        return getattr(mod, name, default)
    return default


def server_name(config_dir: Path, key: bytes | None = None) -> str:
    """Tên `QLocalServer` của thư mục cấu hình: ổn định, không lộ đường dẫn, riêng mỗi người dùng."""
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
    try:
        data = (Path(config_dir) / GUI_KEY_FILE).read_bytes()
    except OSError:
        return None
    return data if len(data) == GUI_KEY_BYTES else None


def _new_key(config_dir: Path) -> bytes:
    """Bản giữ `gui.lock`: khóa mới mỗi lần (ghi nguyên tử, 0o600). Không ghi được → OSError."""
    key = secrets.token_bytes(GUI_KEY_BYTES)
    write_atomic(Path(config_dir) / GUI_KEY_FILE, key)
    return key


def _name_taken(name: str) -> bool:
    """Đã có server lắng nghe tên `name` (kẻ chiếm chỗ): nối thử rồi ngắt ngay, không gửi gì."""
    sock = QLocalSocket()
    try:
        sock.connectToServer(name)
        return bool(sock.waitForConnected(_CONNECT_TIMEOUT_MS))
    finally:
        sock.abort()
        sock.deleteLater()


def _allow_foreground() -> None:
    """Windows: cho bản đang chạy giành tiêu điểm khi nhận lệnh (`AllowSetForegroundWindow`)."""
    if sys.platform != "win32":
        return
    import ctypes

    try:
        if not ctypes.windll.user32.AllowSetForegroundWindow(_ASFW_ANY):
            log.debug("AllowSetForegroundWindow lỗi %d", ctypes.GetLastError())
    except Exception as e:
        log.debug("không gọi được AllowSetForegroundWindow: %s", type(e).__name__)


def _send_command(name: str, data: bytes) -> bool:
    """Nối tới bản đang chạy và gửi một lệnh (`ui.ipc`); True chỉ khi lệnh đã tới."""
    sock = QLocalSocket()
    closed: list[bool] = []
    try:
        sock.connectToServer(name)
        if not sock.waitForConnected(_CONNECT_TIMEOUT_MS):
            return False
        _allow_foreground()
        loop = QEventLoop()

        def on_closed() -> None:
            closed.append(True)
            loop.quit()

        def on_error(error: QLocalSocket.LocalSocketError) -> None:
            if error == QLocalSocket.LocalSocketError.PeerClosedError:
                closed.append(True)
            loop.quit()

        sock.disconnected.connect(on_closed)
        sock.errorOccurred.connect(on_error)
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(_seam("IPC_ACK_TIMEOUT_MS", IPC_ACK_TIMEOUT_MS))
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
    return _send_command(name, SHOW_COMMAND)


def _pause(milliseconds: int) -> None:
    """Chờ mà vẫn xử lý sự kiện Qt (không `time.sleep` trên thread Qt)."""
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


class SingleInstance(QObject):
    """Giữ `gui.lock` và server nhận lệnh `show` / `send` của bản GUI đang chạy cho một thư mục cấu hình."""

    show_requested = Signal()
    send_requested = Signal(object)

    def __init__(self, lock: NodeLock, name: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = lock
        self._name = name
        self._server: QLocalServer | None = None
        self._clients: dict[QLocalSocket, ipc.IpcReader] = {}

    @classmethod
    def acquire(
        cls, config_dir: Path, wait: float = 3.0, *, message: bytes = SHOW_COMMAND
    ) -> SingleInstance | None:
        """Thành bản duy nhất của `config_dir`, hoặc gửi `message` cho bản đang chạy (trả None)."""
        config_dir = Path(config_dir)
        deadline = time.monotonic() + max(0.0, wait)
        while True:
            lock = NodeLock(config_dir, GUI_LOCK_FILE)
            try:
                lock.acquire()
            except NodeLockedError:
                pass
            else:
                try:
                    name = cls._fresh_name(config_dir)
                except OSError:
                    lock.release()
                    raise
                if name is None:
                    log.warning("không mở được kênh nhận lệnh từ bản Teleport khác: tên đã bị chiếm")
                    try:
                        (config_dir / GUI_KEY_FILE).unlink(missing_ok=True)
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
            _pause(_seam("_ACQUIRE_RETRY_MS", _ACQUIRE_RETRY_MS))

    @staticmethod
    def _fresh_name(config_dir: Path) -> str | None:
        """Tên server với một khóa mới chưa ai lắng nghe; `_LISTEN_ATTEMPTS` lần đều bị chiếm → None."""
        attempts = _seam("_LISTEN_ATTEMPTS", _LISTEN_ATTEMPTS)
        for _ in range(attempts):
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
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self._name)
        if not server.listen(self._name):
            log.warning("không mở được kênh nhận lệnh từ bản Teleport khác: %s", server.errorString())
            server.deleteLater()
            return
        server.setMaxPendingConnections(_seam("IPC_MAX_CONNECTIONS", IPC_MAX_CONNECTIONS))
        server.newConnection.connect(self._on_new_connection)
        self._server = server

    def _on_new_connection(self) -> None:
        """Nhận kết nối chờ tới khi đủ `IPC_MAX_CONNECTIONS`; còn lại chờ trong hàng của server."""
        server = self._server
        max_conns = _seam("IPC_MAX_CONNECTIONS", IPC_MAX_CONNECTIONS)
        max_bytes = _seam("IPC_MAX_BYTES", IPC_MAX_BYTES)
        read_timeout = _seam("IPC_READ_TIMEOUT_MS", IPC_READ_TIMEOUT_MS)
        while server is not None and len(self._clients) < max_conns and server.hasPendingConnections():
            sock = server.nextPendingConnection()
            if sock is None:
                break
            sock.setReadBufferSize(max_bytes + 1)
            self._clients[sock] = ipc.IpcReader()
            timer = QTimer(sock)
            timer.setSingleShot(True)
            timer.timeout.connect(functools.partial(self._expire, sock))
            timer.start(read_timeout)
            sock.readyRead.connect(functools.partial(self._on_ready_read, sock, False))
            sock.disconnected.connect(functools.partial(self._on_ready_read, sock, True))
            sock.errorOccurred.connect(functools.partial(self._on_socket_error, sock))
            alive = sock.state() == QLocalSocket.LocalSocketState.ConnectedState and sock.isValid()
            self._on_ready_read(sock, not alive)

    def _on_ready_read(self, sock: QLocalSocket, final: bool) -> None:
        reader = self._clients.get(sock)
        if reader is None:
            return
        max_bytes = _seam("IPC_MAX_BYTES", IPC_MAX_BYTES)
        decision: ipc.Decision | None = None
        while decision is None and sock.bytesAvailable() > 0:
            data = bytes(sock.read(max_bytes + 1).data())
            if not data:
                break
            decision = reader.feed(data)
        if decision is None and final:
            decision = reader.close()
        if decision is None:
            return
        self._drop(sock)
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
            QTimer.singleShot(0, self._on_new_connection)
