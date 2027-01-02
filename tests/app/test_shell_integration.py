"""Kiểm thử tích hợp menu chuột phải Linux (Dolphin/Nautilus), macOS Quick Action và MSIX manifest."""

from __future__ import annotations

import importlib.util
import plistlib
import xml.etree.ElementTree as ET
from pathlib import Path

from teleport.app.shell_integration import (
    _quote_desktop_exec_arg,
    install_linux_context_menus,
    install_macos_quick_action,
    linux_context_menus_installed,
    uninstall_linux_context_menus,
    uninstall_macos_quick_action,
)


def test_linux_context_menus_install_and_uninstall(tmp_path: Path):
    data_home = tmp_path / "share"
    assert linux_context_menus_installed(data_home) is False

    res = install_linux_context_menus(executable="/opt/Teleport.AppImage", data_home=data_home)
    assert res.installed is True
    assert len(res.paths) == 3
    assert linux_context_menus_installed(data_home) is True

    dolphin = data_home / "kio" / "servicemenus" / "zcl-teleport-send.desktop"
    nautilus_ext = data_home / "nautilus-python" / "extensions" / "zcl_teleport_nautilus.py"
    nautilus_script = data_home / "nautilus" / "scripts" / "Gửi bằng ZCL Teleport"
    assert dolphin.is_file()
    assert "/opt/Teleport.AppImage --send %F" in dolphin.read_text(encoding="utf-8")
    assert nautilus_ext.is_file()
    assert "/opt/Teleport.AppImage" in nautilus_ext.read_text(encoding="utf-8")
    assert nautilus_script.is_file()

    removed = uninstall_linux_context_menus(data_home=data_home)
    assert removed.installed is False
    assert len(removed.paths) == 3
    assert linux_context_menus_installed(data_home) is False


def test_linux_dolphin_exec_uses_freedesktop_double_quote_escaping(tmp_path: Path):
    """Đường dẫn chứa ký tự đặc biệt dùng ngoặc kép chuẩn Freedesktop, không dùng nháy đơn."""
    data_home = tmp_path / "share"
    tricky_exe = '/opt/My Apps/Teleport $1 "test" `v` \\path\\100%.AppImage'
    install_linux_context_menus(executable=tricky_exe, data_home=data_home)

    dolphin = data_home / "kio" / "servicemenus" / "zcl-teleport-send.desktop"
    exec_line = next(
        line for line in dolphin.read_text(encoding="utf-8").splitlines() if line.startswith("Exec=")
    )
    assert exec_line.startswith('Exec="')
    assert exec_line.endswith('" --send %F')
    assert not exec_line.startswith("Exec='")
    # Kiểm các ký tự đặc biệt được thoát 2 lớp chuẩn Freedesktop (.desktop string + Exec quotes)
    assert r"\\$" in exec_line
    assert r'\\"' in exec_line
    assert r"\\`" in exec_line
    assert r"\\\\" in exec_line
    assert "100%%" in exec_line

    assert _quote_desktop_exec_arg("/opt/My Apps/Teleport.AppImage") == '"/opt/My Apps/Teleport.AppImage"'
    assert _quote_desktop_exec_arg("/opt/Teleport.AppImage") == "/opt/Teleport.AppImage"


def test_macos_quick_action_install_and_uninstall(tmp_path: Path):
    services_dir = tmp_path / "Services"
    exe = "/Applications/ZCL & Teleport <1>/Contents/MacOS/Teleport"
    res = install_macos_quick_action(executable=exe, services_dir=services_dir)
    assert res.installed is True
    wf_dir = services_dir / "Send with ZCL Teleport.workflow"
    info_plist_bytes = (wf_dir / "Contents" / "Info.plist").read_bytes()
    wflow_bytes = (wf_dir / "Contents" / "document.wflow").read_bytes()

    # Cả hai tệp plist phải là XML hợp lệ, nạp được bằng cả ElementTree lẫn plistlib.
    ET.fromstring(info_plist_bytes)
    ET.fromstring(wflow_bytes)
    info_data = plistlib.loads(info_plist_bytes)
    wflow_data = plistlib.loads(wflow_bytes)
    assert info_data["NSServices"][0]["NSMessage"] == "runWorkflowAsService"

    cmd_string = wflow_data["actions"][0]["action"]["ActionParameters"]["COMMAND_STRING"]
    assert exe in cmd_string
    assert "--send" in cmd_string
    assert ">/dev/null 2>&1 &" in cmd_string

    wflow_text = wflow_bytes.decode("utf-8")
    assert "&gt;/dev/null 2&gt;&amp;1 &amp;" in wflow_text

    removed = uninstall_macos_quick_action(services_dir=services_dir)
    assert removed.installed is False
    assert not wf_dir.exists()


def test_msix_manifest_renders_shell_and_share_extensions():
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "packaging" / "msix" / "build_msix.py"
    spec = importlib.util.spec_from_file_location("_test_build_msix", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    plain = mod.render_manifest("1.2.3.0", has_shell_ext=False, has_share_host=False)
    assert 'Version="1.2.3.0"' in plain
    assert "fileExplorerContextMenus" not in plain
    assert "windows.shareTarget" not in plain

    full = mod.render_manifest("1.2.3.0", has_shell_ext=True, has_share_host=True)
    assert "fileExplorerContextMenus" in full
    assert "TeleportShellExt.dll" in full
    assert "windows.shareTarget" in full
    assert "TeleportShareHost.exe" in full
