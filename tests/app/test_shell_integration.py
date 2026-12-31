"""Kiểm thử tích hợp menu chuột phải Linux (Dolphin/Nautilus), macOS Quick Action và MSIX manifest."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from teleport.app.shell_integration import (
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


def test_macos_quick_action_install_and_uninstall(tmp_path: Path):
    services_dir = tmp_path / "Services"
    res = install_macos_quick_action(
        executable="/Applications/Teleport.app/Contents/MacOS/Teleport", services_dir=services_dir
    )
    assert res.installed is True
    wf_dir = services_dir / "Send with ZCL Teleport.workflow"
    assert (wf_dir / "Contents" / "Info.plist").is_file()
    wflow = (wf_dir / "Contents" / "document.wflow").read_text(encoding="utf-8")
    assert "/Applications/Teleport.app/Contents/MacOS/Teleport" in wflow
    assert "--send" in wflow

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
