"""Khởi động cùng hệ thống (mvp F10): Windows Registry, Linux XDG autostart, macOS LaunchAgents.

Không Qt, không node: các hàm đều đồng bộ, gọi thẳng trên thread giao diện hoặc CLI.
Hợp đồng Windows giữ tại `docs/technical/architecture.md` mục 4:

- **Windows (`win32`):** giá trị `Teleport` trong `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`
  và cờ tắt tại `StartupApproved\\Run`.
- **Linux (`linux*`):** tệp `$XDG_CONFIG_HOME/autostart/io.github.nhacongdong.teleport.desktop`
  (mặc định `~/.config/autostart/...`). Khi chạy bản AppImage (`_frozen()`), ưu tiên `$APPIMAGE` tuyệt
  đối thay vì đường dẫn gắn tạm `/tmp/.mount_*`.
- **macOS (`darwin`):** tệp `~/Library/LaunchAgents/io.github.nhacongdong.teleport.plist` theo định dạng
  LaunchAgent XML (`RunAtLoad = true`, `ProcessType = "Interactive"`).

Seam cấp module, đọc lúc gọi: `registry`, `_frozen`, `_executable`, `_platform`, `_env`, `_home`,
`_autostart_dir_override`. Lỗi đọc/ghi (`OSError`) đều chuyển thành `AutostartError` với `__cause__`
là lỗi gốc; log chỉ ghi tên loại lỗi (mvp N9), không lộ đường dẫn hay nội dung.
"""

from __future__ import annotations

import logging
import ntpath
import os
import plistlib
import shlex
import subprocess
import sys
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from typing import Literal, Protocol

from teleport.atomic import write_atomic

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
VALUE_NAME = "Teleport"

APP_ID = "io.github.nhacongdong.teleport"
LINUX_DESKTOP_NAME = f"{APP_ID}.desktop"
MACOS_PLIST_NAME = f"{APP_ID}.plist"
MACOS_LABEL = APP_ID

# Mã kiểu giá trị của registry (trùng `winreg.REG_*`, khai lại để chạy được ngoài Windows).
REG_SZ = 1
REG_EXPAND_SZ = 2
REG_BINARY = 3

PYTHONW = "pythonw.exe"

log = logging.getLogger(__name__)

registry: Registry | None  # seam, đọc lúc gọi; gán ở dưới theo hệ điều hành
_autostart_dir_override: Path | None = None  # seam cho test cách ly khỏi ~/.config và ~/Library


class AutostartState(StrEnum):
    ON = "on"  # đã đặt tự khởi động cho bản này và đang bật
    OFF = "off"  # chưa đặt tự khởi động
    BLOCKED = "blocked"  # của bản này nhưng đang bị người dùng/hệ điều hành tắt
    OTHER = "other"  # thuộc bản cài khác hoặc thư mục cấu hình khác
    UNSUPPORTED = "unsupported"  # hệ điều hành không hỗ trợ hoặc thiếu điều kiện dựng lệnh


class AutostartError(Exception):
    """Đọc/ghi cấu hình tự khởi động lỗi; `__cause__` là `OSError` gốc."""


class AutostartUnsupported(AutostartError):
    """Máy/bản này không tự khởi động được (`supported()` False)."""


class Registry(Protocol):
    """Giá trị trong HKCU. Mọi lỗi là `OSError`."""

    def get(self, key: str, name: str) -> tuple[object, int] | None:
        """(dữ liệu, kiểu) của giá trị `name` trong `key`; không có khóa hay giá trị → None."""
        ...

    def set(self, key: str, name: str, value: str, kind: int) -> None:
        """Ghi giá trị (tạo khóa nếu chưa có)."""
        ...

    def delete(self, key: str, name: str) -> bool:
        """Xóa giá trị; False nếu không có."""
        ...


if sys.platform == "win32":
    import ctypes
    import winreg
    from ctypes import wintypes

    class WinRegistry:
        """`Registry` thật trên `HKEY_CURRENT_USER`."""

        def get(self, key: str, name: str) -> tuple[object, int] | None:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_QUERY_VALUE) as k:
                    value, kind = winreg.QueryValueEx(k, name)
            except FileNotFoundError:
                return None
            return value, kind

        def set(self, key: str, name: str, value: str, kind: int) -> None:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, name, 0, kind, value)

        def delete(self, key: str, name: str) -> bool:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, name)
            except FileNotFoundError:
                return False
            return True

    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _shell32.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    _shell32.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    _kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    _kernel32.LocalFree.restype = wintypes.HLOCAL

    def _split_command(text: str) -> list[str]:
        """Tách dòng lệnh đúng như Windows (`CommandLineToArgvW`); lỗi → []."""
        if not text.strip():
            return []  # chuỗi rỗng: hàm của Windows trả đường dẫn exe đang chạy
        count = ctypes.c_int(0)
        argv = _shell32.CommandLineToArgvW(text, ctypes.byref(count))
        if not argv:
            return []
        try:
            return [argv[i] for i in range(count.value)]
        finally:
            _kernel32.LocalFree(ctypes.cast(argv, wintypes.HLOCAL))

    def _expand(text: str) -> str:
        return winreg.ExpandEnvironmentStrings(text)

    registry = WinRegistry()
else:

    def _split_command(text: str) -> list[str]:
        """Tách dòng lệnh theo luật của `CommandLineToArgvW` (dùng khi test chạy ngoài Windows)."""
        return _split_windows(text)

    def _expand(text: str) -> str:
        return ntpath.expandvars(text)

    registry = None


def _frozen() -> bool:
    """Seam: đang chạy bản đóng gói."""
    return bool(getattr(sys, "frozen", False))


def _executable() -> str:
    """Seam: `sys.executable`."""
    return sys.executable


def _platform() -> str:
    """Seam: `sys.platform`."""
    return sys.platform


def _env() -> Mapping[str, str]:
    """Seam: biến môi trường của tiến trình."""
    return os.environ


def _home() -> Path:
    """Seam: thư mục gốc của người dùng."""
    return Path.home()


def _platform_kind() -> Literal["windows", "linux", "macos", "other"]:
    plat = _platform()
    if plat == "win32":
        return "windows"
    if plat == "darwin":
        return "macos"
    if plat.startswith("linux"):
        return "linux"
    return "other"


def os_display_name() -> str:
    """Tên hệ điều hành dùng cho chuỗi hiển thị giao diện."""
    kind = _platform_kind()
    if kind == "windows":
        return "Windows"
    if kind == "macos":
        return "macOS"
    if kind == "linux":
        return "Linux"
    return "hệ thống"


def supported() -> bool:
    """Có cơ chế tự khởi động trên nền tảng này và dựng được lệnh khởi động."""
    kind = _platform_kind()
    if kind == "windows":
        return registry is not None and _program() is not None
    if kind == "linux":
        return _linux_autostart_dir() is not None and _program() is not None
    if kind == "macos":
        return _macos_autostart_dir() is not None and _program() is not None
    return False


def launch_command(config_dir: Path) -> str | None:
    """Dòng lệnh đại diện ghi vào cấu hình tự khởi động cho `config_dir`; None nếu không hỗ trợ."""
    args = _launch_args(config_dir)
    if args is None:
        return None
    kind = _platform_kind()
    if kind == "windows":
        return subprocess.list2cmdline(args)
    if kind == "linux":
        return _escape_desktop_string(_format_desktop_exec(args))
    if kind == "macos":
        return shlex.join(args)
    return None


def state(config_dir: Path) -> AutostartState:
    """Trạng thái tự khởi động so với bản này và `config_dir`. Đọc lỗi → `AutostartError`."""
    kind = _platform_kind()
    if kind == "windows":
        return _windows_state(config_dir)
    if kind == "linux":
        return _linux_state(config_dir)
    if kind == "macos":
        return _macos_state(config_dir)
    return AutostartState.UNSUPPORTED


def enable(config_dir: Path) -> None:
    """Bật tự khởi động cho bản này với `config_dir` (gỡ dấu tắt trước đó nếu có).

    Không hỗ trợ → `AutostartUnsupported`; lỗi đọc/ghi → `AutostartError`.
    """
    kind = _platform_kind()
    if kind == "windows":
        _windows_enable(config_dir)
        return
    if kind == "linux":
        _linux_enable(config_dir)
        return
    if kind == "macos":
        _macos_enable(config_dir)
        return
    raise AutostartUnsupported("máy này không hỗ trợ khởi động cùng hệ thống")


def disable(config_dir: Path) -> None:
    """Tắt tự khởi động nếu mục đang cấu hình đúng là của bản này; của bản khác thì giữ nguyên.

    Không hỗ trợ → `AutostartUnsupported`; lỗi đọc/ghi → `AutostartError`.
    """
    kind = _platform_kind()
    if kind == "windows":
        _windows_disable(config_dir)
        return
    if kind == "linux":
        _linux_disable(config_dir)
        return
    if kind == "macos":
        _macos_disable(config_dir)
        return
    raise AutostartUnsupported("máy này không hỗ trợ khởi động cùng hệ thống")


# ---- Windows --------------------------------------------------------------------------------


def _windows_state(config_dir: Path) -> AutostartState:
    reg = registry
    args = _launch_args(config_dir)
    if reg is None or args is None:
        return AutostartState.UNSUPPORTED
    try:
        current = reg.get(RUN_KEY, VALUE_NAME)
        if current is None:
            return AutostartState.OFF
        if not _is_ours(current, args):
            return AutostartState.OTHER
        approved = reg.get(STARTUP_APPROVED_KEY, VALUE_NAME)
    except OSError as e:
        raise _error("đọc", e) from e
    return AutostartState.BLOCKED if _disabled(approved) else AutostartState.ON


def _windows_enable(config_dir: Path) -> None:
    reg = registry
    command = launch_command(config_dir)
    if reg is None or command is None:
        raise AutostartUnsupported("máy này không hỗ trợ khởi động cùng Windows")
    try:
        reg.set(RUN_KEY, VALUE_NAME, command, REG_SZ)
        if _disabled(reg.get(STARTUP_APPROVED_KEY, VALUE_NAME)):
            reg.delete(STARTUP_APPROVED_KEY, VALUE_NAME)
    except OSError as e:
        raise _error("ghi", e) from e


def _windows_disable(config_dir: Path) -> None:
    reg = registry
    args = _launch_args(config_dir)
    if reg is None or args is None:
        raise AutostartUnsupported("máy này không hỗ trợ khởi động cùng Windows")
    try:
        current = reg.get(RUN_KEY, VALUE_NAME)
        if current is None or not _is_ours(current, args):
            return
        reg.delete(RUN_KEY, VALUE_NAME)
        reg.delete(STARTUP_APPROVED_KEY, VALUE_NAME)
    except OSError as e:
        raise _error("xóa", e) from e


# ---- Linux (XDG Desktop Autostart) ---------------------------------------------------------


def _is_abs_path(value: str) -> bool:
    return bool(value) and "\x00" not in value and (os.path.isabs(value) or value.startswith("/"))


def _linux_autostart_dir() -> Path | None:
    if _autostart_dir_override is not None:
        return _autostart_dir_override
    xdg = _env().get("XDG_CONFIG_HOME", "").strip()
    if xdg and _is_abs_path(xdg):
        return Path(xdg) / "autostart"
    return _home() / ".config" / "autostart"


def _linux_desktop_path() -> Path | None:
    directory = _linux_autostart_dir()
    return None if directory is None else directory / LINUX_DESKTOP_NAME


def _linux_state(config_dir: Path) -> AutostartState:
    path = _linux_desktop_path()
    args = _launch_args(config_dir)
    if path is None or args is None:
        return AutostartState.UNSUPPORTED
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return AutostartState.OFF
    except (OSError, UnicodeDecodeError) as e:
        if isinstance(e, UnicodeDecodeError):
            return AutostartState.OTHER
        raise _error("đọc", e, target="cấu hình khởi động cùng Linux") from e
    return _evaluate_desktop_text(raw, args)


def _linux_enable(config_dir: Path) -> None:
    path = _linux_desktop_path()
    command = launch_command(config_dir)
    if path is None or command is None:
        raise AutostartUnsupported("máy này không hỗ trợ khởi động cùng Linux")
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=ZCL Teleport\n"
        "Comment=Chuyển file dung lượng lớn trong mạng nội bộ\n"
        f"Exec={command}\n"
        "Icon=teleport\n"
        "Terminal=false\n"
        "Categories=Network;FileTransfer;Utility;\n"
        "StartupNotify=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )
    try:
        write_atomic(path, content.encode("utf-8"))
    except OSError as e:
        raise _error("ghi", e, target="cấu hình khởi động cùng Linux") from e


def _linux_disable(config_dir: Path) -> None:
    path = _linux_desktop_path()
    args = _launch_args(config_dir)
    if path is None or args is None:
        raise AutostartUnsupported("máy này không hỗ trợ khởi động cùng Linux")
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    except UnicodeDecodeError:
        return
    except OSError as e:
        raise _error("đọc", e, target="cấu hình khởi động cùng Linux") from e
    if _evaluate_desktop_text(raw, args) not in (AutostartState.ON, AutostartState.BLOCKED):
        return
    try:
        path.unlink(missing_ok=True)
    except OSError as e:
        raise _error("xóa", e, target="cấu hình khởi động cùng Linux") from e


def _evaluate_desktop_text(text: str, args: list[str]) -> AutostartState:
    entry = _parse_desktop_entry(text)
    if entry is None:
        return AutostartState.OTHER
    exec_value = entry.get("Exec")
    if not exec_value:
        return AutostartState.OTHER
    parsed_args = _parse_desktop_exec(exec_value)
    if parsed_args is None or [_posix_key(p) for p in parsed_args] != [_posix_key(a) for a in args]:
        return AutostartState.OTHER
    hidden = entry.get("Hidden", "").strip().lower() == "true"
    gnome_disabled = entry.get("X-GNOME-Autostart-enabled", "").strip().lower() == "false"
    if hidden or gnome_disabled:
        return AutostartState.BLOCKED
    return AutostartState.ON


def _parse_desktop_entry(text: str) -> dict[str, str] | None:
    in_entry = False
    found_entry = False
    fields: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            if found_entry:
                break
            in_entry = line == "[Desktop Entry]"
            found_entry = found_entry or in_entry
            continue
        if not in_entry or "=" not in raw_line:
            continue
        key, val = raw_line.split("=", 1)
        fields[key.strip()] = val.lstrip()
    return fields if found_entry else None


def _escape_desktop_string(text: str) -> str:
    """Escape chuỗi giá trị khóa `Exec=` theo chuẩn XDG Desktop Entry."""
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")


_DESKTOP_QUOTE_CHARS = set(" \t\n\"'\\><~|&;$*?()`")


def _format_desktop_exec(args: list[str]) -> str:
    """Format danh sách tham số cho khóa `Exec=` theo chuẩn XDG Desktop Entry."""
    parts: list[str] = []
    for arg in args:
        safe = arg.replace("%", "%%")
        needs_quote = not safe or any(ch in _DESKTOP_QUOTE_CHARS for ch in safe)
        if needs_quote:
            escaped = safe.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
            parts.append(f'"{escaped}"')
        else:
            parts.append(safe)
    return " ".join(parts)


def _unescape_desktop_string(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    escapes = {"s": " ", "n": "\n", "t": "\t", "r": "\r", "\\": "\\"}
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] in escapes:
            out.append(escapes[text[i + 1]])
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _parse_desktop_exec(value: str) -> list[str] | None:
    text = _unescape_desktop_string(value)
    args: list[str] = []
    cur: list[str] = []
    in_token = False
    quoted = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if quoted:
            if ch == "\\" and i + 1 < n and text[i + 1] in ('"', "`", "$", "\\"):
                cur.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                quoted = False
                i += 1
                continue
            cur.append(ch)
            i += 1
            continue
        if ch in (" ", "\t"):
            if in_token:
                args.append("".join(cur).replace("%%", "%"))
                cur.clear()
                in_token = False
            i += 1
            continue
        in_token = True
        if ch == '"':
            quoted = True
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            cur.append(text[i + 1])
            i += 2
            continue
        cur.append(ch)
        i += 1
    if quoted:
        return None
    if in_token:
        args.append("".join(cur).replace("%%", "%"))
    return args


# ---- macOS (LaunchAgents plist) -------------------------------------------------------------


def _macos_autostart_dir() -> Path | None:
    if _autostart_dir_override is not None:
        return _autostart_dir_override
    return _home() / "Library" / "LaunchAgents"


def _macos_plist_path() -> Path | None:
    directory = _macos_autostart_dir()
    return None if directory is None else directory / MACOS_PLIST_NAME


def _macos_state(config_dir: Path) -> AutostartState:
    path = _macos_plist_path()
    args = _launch_args(config_dir)
    if path is None or args is None:
        return AutostartState.UNSUPPORTED
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return AutostartState.OFF
    except OSError as e:
        raise _error("đọc", e, target="cấu hình khởi động cùng macOS") from e
    return _evaluate_plist_bytes(raw, args)


def _macos_enable(config_dir: Path) -> None:
    path = _macos_plist_path()
    args = _launch_args(config_dir)
    if path is None or args is None:
        raise AutostartUnsupported("máy này không hỗ trợ khởi động cùng macOS")
    payload = {
        "Label": MACOS_LABEL,
        "ProgramArguments": args,
        "RunAtLoad": True,
        "ProcessType": "Interactive",
    }
    try:
        data = plistlib.dumps(payload, fmt=plistlib.FMT_XML, sort_keys=False)
        write_atomic(path, data)
    except OSError as e:
        raise _error("ghi", e, target="cấu hình khởi động cùng macOS") from e


def _macos_disable(config_dir: Path) -> None:
    path = _macos_plist_path()
    args = _launch_args(config_dir)
    if path is None or args is None:
        raise AutostartUnsupported("máy này không hỗ trợ khởi động cùng macOS")
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return
    except OSError as e:
        raise _error("đọc", e, target="cấu hình khởi động cùng macOS") from e
    if _evaluate_plist_bytes(raw, args) not in (AutostartState.ON, AutostartState.BLOCKED):
        return
    try:
        path.unlink(missing_ok=True)
    except OSError as e:
        raise _error("xóa", e, target="cấu hình khởi động cùng macOS") from e


def _evaluate_plist_bytes(raw: bytes, args: list[str]) -> AutostartState:
    try:
        doc = plistlib.loads(raw)
    except Exception:
        return AutostartState.OTHER
    if not isinstance(doc, dict):
        return AutostartState.OTHER
    if doc.get("Label") != MACOS_LABEL:
        return AutostartState.OTHER
    prog = doc.get("ProgramArguments")
    if not isinstance(prog, list) or not all(isinstance(p, str) for p in prog):
        return AutostartState.OTHER
    if [_posix_key(p) for p in prog] != [_posix_key(a) for a in args]:
        return AutostartState.OTHER
    if doc.get("Disabled") is True or doc.get("RunAtLoad") is False:
        return AutostartState.BLOCKED
    return AutostartState.ON


# ---- Chung ----------------------------------------------------------------------------------


def _program() -> list[str] | None:
    """Phần đầu của lệnh (chương trình và tham số chạy giao diện), chưa có cờ; None nếu không dựng được."""
    executable = _executable()
    if not executable:
        return None
    kind = _platform_kind()
    if kind == "windows":
        if _frozen():
            return [os.path.abspath(executable)]
        pythonw = os.path.join(os.path.dirname(os.path.abspath(executable)), PYTHONW)
        if not os.path.isfile(pythonw):
            return None
        return [pythonw, "-m", "teleport.ui"]
    if kind == "linux":
        if _frozen():
            appimage = _env().get("APPIMAGE", "").strip()
            if _is_abs_path(appimage):
                return [os.path.normpath(appimage)]
            return [os.path.abspath(executable)]
        return [os.path.abspath(executable), "-m", "teleport.ui"]
    if kind == "macos":
        if _frozen():
            return [os.path.abspath(executable)]
        return [os.path.abspath(executable), "-m", "teleport.ui"]
    return None


def _launch_args(config_dir: Path) -> list[str] | None:
    program = _program()
    if program is None:
        return None
    return [*program, "--background", "--config-dir", os.path.abspath(config_dir)]


def _part_key(text: str) -> str:
    """Khóa so một tham số trên Windows: `normpath` + `normcase` (cờ không đổi trừ chữ hoa/thường)."""
    return ntpath.normcase(ntpath.normpath(text))


def _posix_key(text: str) -> str:
    return os.path.normpath(text)


def _is_ours(current: tuple[object, int], args: list[str]) -> bool:
    """Giá trị Run `current` có đúng là lệnh `args` của bản này không (so từng tham số)."""
    value, kind = current
    if kind not in (REG_SZ, REG_EXPAND_SZ) or not isinstance(value, str):
        return False
    text = _expand(value) if kind == REG_EXPAND_SZ else value
    parts = _split_command(text.strip())
    if len(parts) != len(args):
        return False
    return [_part_key(p) for p in parts] == [_part_key(a) for a in args]


def _disabled(approved: tuple[object, int] | None) -> bool:
    """Giá trị `StartupApproved` đánh dấu tắt (byte đầu lẻ)."""
    if approved is None:
        return False
    value = approved[0]
    return isinstance(value, bytes | bytearray) and len(value) > 0 and value[0] % 2 == 1


def _error(
    action: str,
    e: OSError,
    *,
    target: str = "registry khởi động cùng Windows",
) -> AutostartError:
    log.warning("không %s được %s: %s", action, target, type(e).__name__)
    return AutostartError(f"không {action} được {target}")


def _split_windows(text: str) -> list[str]:
    """Tách dòng lệnh theo luật của `CommandLineToArgvW`.

    Tham số đầu (chương trình): trong ngoặc kép thì tới ngoặc kép kế, không thì tới khoảng trắng;
    không có thoát. Các tham số sau: `2n` gạch chéo ngược trước `"` → `n` gạch và `"` đóng/mở
    ngoặc; `2n+1` → `n` gạch và `"` thường; `""` trong ngoặc → `"` thường và đóng ngoặc; gạch không đứng trước
    `"` giữ nguyên.
    """
    args: list[str] = []
    i, n = 0, len(text)
    if n == 0:
        return args
    if text[0] == '"':
        end = text.find('"', 1)
        end = n if end < 0 else end
        args.append(text[1:end])
        i = end + 1
    else:
        while i < n and text[i] not in " \t":
            i += 1
        args.append(text[:i])
    while True:
        while i < n and text[i] in " \t":
            i += 1
        if i >= n:
            return args
        current: list[str] = []
        quoted = False
        while i < n and (quoted or text[i] not in " \t"):
            ch = text[i]
            if ch == "\\":
                start = i
                while i < n and text[i] == "\\":
                    i += 1
                slashes = i - start
                if i < n and text[i] == '"':
                    current.append("\\" * (slashes // 2))
                    if slashes % 2:
                        current.append('"')
                        i += 1
                else:
                    current.append("\\" * slashes)
                continue
            if ch == '"':
                if quoted and i + 1 < n and text[i + 1] == '"':
                    current.append('"')
                    quoted = False
                    i += 2
                    continue
                quoted = not quoted
                i += 1
                continue
            current.append(ch)
            i += 1
        args.append("".join(current))
