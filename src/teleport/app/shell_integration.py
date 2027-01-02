"""Tích hợp menu chuột phải trình quản lý tệp trên Linux (Dolphin/Nautilus) và macOS (Quick Action).

Giúp bản Linux AppImage và macOS DMG (không có bước cài đặt hệ thống) bật/tắt tích hợp
chia sẻ tầng 1 bằng một thao tác mà không cần quyền quản trị.
"""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from teleport.atomic import write_atomic

_DOLPHIN_FILENAME = "zcl-teleport-send.desktop"
_NAUTILUS_EXT_FILENAME = "zcl_teleport_nautilus.py"
_NAUTILUS_SCRIPT_FILENAME = "Gửi bằng ZCL Teleport"
_MACOS_WORKFLOW_NAME = "Send with ZCL Teleport.workflow"
_DESKTOP_EXEC_RESERVED = frozenset(" \t\n\r\"'\\><~|&;$*?#()`")


@dataclass(frozen=True, slots=True)
class ShellIntegrationResult:
    """Danh sách tệp đã cài đặt hoặc gỡ bỏ."""

    installed: bool
    paths: tuple[Path, ...]


def detect_gui_executable() -> str:
    """Xác định đường dẫn thực thi cho menu chuột phải (ưu tiên `$APPIMAGE` trên Linux)."""
    appimage = os.environ.get("APPIMAGE")
    if appimage:
        return appimage
    if getattr(sys, "frozen", False):
        return sys.executable
    found = shutil.which("teleport-gui")
    return found or sys.executable


def _xdg_data_home(data_home: Path | None = None) -> Path:
    if data_home is not None:
        return Path(data_home)
    env = os.environ.get("XDG_DATA_HOME")
    if env:
        return Path(env)
    return Path.home() / ".local" / "share"


def _quote_desktop_exec_arg(arg: str) -> str:
    """Thoát đối số cho khóa `Exec=` theo đặc tả Freedesktop Desktop Entry (ngoặc kép `"..."`)."""
    escaped = arg.replace("%", "%%")
    if not escaped or any(ch in _DESKTOP_EXEC_RESERVED for ch in escaped):
        # Lớp 1 (giá trị chuỗi .desktop) giải mã `\\`, `\n`, `\r`, `\t`; lớp 2 (ngoặc kép Exec)
        # giải mã `\"`, `` \` ``, `\$`, `\\`. Vì vậy ký tự đặc biệt bên trong `"..."` cần 2 lớp thoát.
        escaped = (
            escaped.replace("\\", "\\\\\\\\")
            .replace("\n", "\\n")
            .replace("\r", "\\r")
            .replace("\t", "\\t")
            .replace('"', '\\\\"')
            .replace("`", "\\\\`")
            .replace("$", "\\\\$")
        )
        return f'"{escaped}"'
    return escaped


def _dolphin_service_content(executable: str) -> str:
    quoted = _quote_desktop_exec_arg(executable)
    return (
        "[Desktop Entry]\n"
        "Type=Service\n"
        "X-KDE-ServiceTypes=KonqPopupMenu/Plugin\n"
        "MimeType=all/all;\n"
        "Actions=SendWithZCLTeleport;\n"
        "X-KDE-Priority=TopLevel\n\n"
        "[Desktop Action SendWithZCLTeleport]\n"
        "Name=Send with ZCL Teleport\n"
        "Name[vi]=Gửi bằng ZCL Teleport\n"
        "Icon=teleport\n"
        f"Exec={quoted} --send %F\n"
    )


def _nautilus_extension_content(executable: str) -> str:
    return (
        '"""Nautilus context menu extension cho ZCL Teleport (sinh tự động)."""\n'
        "from __future__ import annotations\n"
        "import locale, os, subprocess\n"
        "from urllib.parse import unquote, urlparse\n"
        "from gi.repository import GObject, Nautilus\n\n"
        f"_EXEC = {executable!r}\n\n"
        "def _label() -> str:\n"
        "    lang = (locale.getlocale()[0] or os.environ.get('LANG', '')).lower()\n"
        "    return 'Gửi bằng ZCL Teleport' if lang.startswith('vi') else 'Send with ZCL Teleport'\n\n"
        "class ZclTeleportMenuProvider(GObject.GObject, Nautilus.MenuProvider):\n"
        "    def _activate(self, _menu, paths):\n"
        "        if paths:\n"
        "            subprocess.Popen([_EXEC, '--send', *paths], start_new_session=True)\n\n"
        "    def get_file_items(self, *args):\n"
        "        files = args[-1] if args else []\n"
        "        paths = [\n"
        "            unquote(urlparse(f.get_uri()).path)\n"
        "            for f in files\n"
        "            if urlparse(f.get_uri()).scheme == 'file'\n"
        "        ]\n"
        "        paths = [p for p in paths if p]\n"
        "        if not paths:\n"
        "            return []\n"
        "        item = Nautilus.MenuItem(\n"
        "            name='ZclTeleport::SendFiles', label=_label(), tip='ZCL Teleport', icon='teleport'\n"
        "        )\n"
        "        item.connect('activate', self._activate, paths)\n"
        "        return [item]\n"
    )


def _nautilus_script_content(executable: str) -> str:
    quoted = shlex.quote(executable)
    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'if [ -z "${NAUTILUS_SCRIPT_SELECTED_FILE_PATHS:-}" ]; then exit 0; fi\n'
        'mapfile -t PATHS <<< "${NAUTILUS_SCRIPT_SELECTED_FILE_PATHS}"\n'
        "NON_EMPTY=()\n"
        'for p in "${PATHS[@]}"; do [ -n "$p" ] && NON_EMPTY+=("$p"); done\n'
        'if [ "${#NON_EMPTY[@]}" -gt 0 ]; then\n'
        f'    nohup {quoted} --send "${{NON_EMPTY[@]}}" >/dev/null 2>&1 &\n'
        "fi\n"
    )


def linux_context_menu_paths(data_home: Path | None = None) -> tuple[Path, Path, Path]:
    base = _xdg_data_home(data_home)
    return (
        base / "kio" / "servicemenus" / _DOLPHIN_FILENAME,
        base / "nautilus-python" / "extensions" / _NAUTILUS_EXT_FILENAME,
        base / "nautilus" / "scripts" / _NAUTILUS_SCRIPT_FILENAME,
    )


def linux_context_menus_installed(data_home: Path | None = None) -> bool:
    return any(p.is_file() for p in linux_context_menu_paths(data_home))


def install_linux_context_menus(
    *,
    executable: str | None = None,
    data_home: Path | None = None,
) -> ShellIntegrationResult:
    """Cài menu chuột phải cho Dolphin (KIO) và Nautilus (extension + script) trong thư mục người dùng."""
    exe = executable or detect_gui_executable()
    dolphin_path, nautilus_ext_path, nautilus_script_path = linux_context_menu_paths(data_home)
    for target in (dolphin_path, nautilus_ext_path, nautilus_script_path):
        target.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(dolphin_path, _dolphin_service_content(exe).encode("utf-8"))
    write_atomic(nautilus_ext_path, _nautilus_extension_content(exe).encode("utf-8"))
    write_atomic(nautilus_script_path, _nautilus_script_content(exe).encode("utf-8"))
    if os.name != "nt":
        os.chmod(dolphin_path, 0o755)
        os.chmod(nautilus_ext_path, 0o644)
        os.chmod(nautilus_script_path, 0o755)
    return ShellIntegrationResult(
        installed=True,
        paths=(dolphin_path, nautilus_ext_path, nautilus_script_path),
    )


def uninstall_linux_context_menus(*, data_home: Path | None = None) -> ShellIntegrationResult:
    """Gỡ toàn bộ tệp menu chuột phải Linux đã cài."""
    removed: list[Path] = []
    for path in linux_context_menu_paths(data_home):
        if path.is_file():
            path.unlink()
            removed.append(path)
    return ShellIntegrationResult(installed=False, paths=tuple(removed))


def macos_quick_action_path(services_dir: Path | None = None) -> Path:
    base = Path(services_dir) if services_dir is not None else (Path.home() / "Library" / "Services")
    return base / _MACOS_WORKFLOW_NAME


def _macos_workflow_info_plist() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n<dict>\n'
        "  <key>NSServices</key>\n  <array>\n    <dict>\n"
        "      <key>NSMenuItem</key>\n      <dict>\n"
        "        <key>default</key>\n        <string>Gửi bằng ZCL Teleport</string>\n"
        "      </dict>\n"
        "      <key>NSMessage</key>\n      <string>runWorkflowAsService</string>\n"
        "      <key>NSSendFileTypes</key>\n      <array>\n"
        "        <string>public.item</string>\n"
        "      </array>\n"
        "    </dict>\n  </array>\n"
        "</dict>\n</plist>\n"
    )


def _macos_workflow_document_wflow(executable: str) -> str:
    quoted = shlex.quote(executable)
    cmd = xml_escape(f'nohup {quoted} --send "$@" >/dev/null 2>&1 &')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n<dict>\n'
        "  <key>AMApplicationBuild</key><string>523</string>\n"
        "  <key>AMApplicationVersion</key><string>2.10</string>\n"
        "  <key>AMDocumentVersion</key><string>2</string>\n"
        "  <key>actions</key>\n  <array>\n    <dict>\n"
        "      <key>action</key>\n      <dict>\n"
        "        <key>ActionParameters</key>\n        <dict>\n"
        "          <key>COMMAND_STRING</key>\n"
        f"          <string>{cmd}</string>\n"
        "          <key>CheckedForUserDefaultShell</key><true/>\n"
        "          <key>inputMethod</key><integer>1</integer>\n"
        "          <key>shell</key><string>/bin/zsh</string>\n"
        "        </dict>\n"
        "        <key>BundleIdentifier</key><string>com.apple.RunShellScript</string>\n"
        "      </dict>\n"
        "    </dict>\n  </array>\n"
        "  <key>workflowMetaData</key>\n  <dict>\n"
        "    <key>serviceApplicationBundleID</key><string>com.apple.finder</string>\n"
        "    <key>serviceInputTypeIdentifier</key><string>com.apple.Automator.fileSystemObject</string>\n"
        "    <key>workflowTypeIdentifier</key><string>com.apple.Automator.servicesMenu</string>\n"
        "  </dict>\n"
        "</dict>\n</plist>\n"
    )


def install_macos_quick_action(
    *,
    executable: str | None = None,
    services_dir: Path | None = None,
) -> ShellIntegrationResult:
    """Cài Finder Quick Action `.workflow` vào `~/Library/Services/` (không cần chứng chỉ trả phí)."""
    exe = executable or detect_gui_executable()
    wf_dir = macos_quick_action_path(services_dir)
    contents = wf_dir / "Contents"
    contents.mkdir(parents=True, exist_ok=True)
    info_plist = contents / "Info.plist"
    doc_wflow = contents / "document.wflow"
    write_atomic(info_plist, _macos_workflow_info_plist().encode("utf-8"))
    write_atomic(doc_wflow, _macos_workflow_document_wflow(exe).encode("utf-8"))
    if os.name != "nt":
        os.chmod(info_plist, 0o644)
        os.chmod(doc_wflow, 0o644)
    return ShellIntegrationResult(installed=True, paths=(wf_dir,))


def uninstall_macos_quick_action(*, services_dir: Path | None = None) -> ShellIntegrationResult:
    wf_dir = macos_quick_action_path(services_dir)
    if wf_dir.exists():
        shutil.rmtree(wf_dir)
        return ShellIntegrationResult(installed=False, paths=(wf_dir,))
    return ShellIntegrationResult(installed=False, paths=())
