"""Đóng gói ZCL Teleport thành file `.msix` để phát hành lên Microsoft Store.

Script đọc bản build `--onedir` từ PyInstaller (mặc định `dist/teleport-gui`), gắn
`AppxManifest.xml` cùng bộ ảnh trong `packaging/msix/assets/`, rồi gọi `makeappx.exe`
từ Windows SDK để tạo file `.msix` chưa ký (Microsoft Store sẽ tự ký khi nộp bản).
"""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

from packaging.version import Version

MSIX_DIR = Path(__file__).resolve().parent
REPO_DIR = MSIX_DIR.parents[1]
SRC_DIR = REPO_DIR / "src"
ASSETS_DIR = MSIX_DIR / "assets"
MANIFEST_TEMPLATE = MSIX_DIR / "AppxManifest.xml.in"
STAGE_DIR = REPO_DIR / "build" / "msix-stage"
KITS_BIN_DIR = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")

REQUIRED_ASSETS = (
    "StoreLogo.png",
    "Square44x44Logo.png",
    "SmallTile.png",
    "Square150x150Logo.png",
    "LargeTile.png",
    "Wide310x150Logo.png",
)


def _read_app_version() -> str:
    """Đọc `teleport.__version__` trực tiếp từ mã nguồn trong `src/`."""
    init_path = SRC_DIR / "teleport" / "__init__.py"
    spec = importlib.util.spec_from_file_location("_teleport_version", init_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"không nạp được {init_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return str(module.__version__)


def _to_msix_version(app_version: str) -> str:
    """Chuyển phiên bản PEP 440 thành 4 số `a.b.c.0` theo yêu cầu Microsoft Store."""
    parts = (*Version(app_version).release, 0, 0, 0)[:3]
    return f"{parts[0]}.{parts[1]}.{parts[2]}.0"


def _find_makeappx(explicit: Path | None) -> Path:
    """Tìm `makeappx.exe` từ tham số chỉ định hoặc Windows SDK mới nhất."""
    if explicit is not None:
        if not explicit.is_file():
            raise FileNotFoundError(f"không thấy makeappx.exe tại {explicit}")
        return explicit

    candidates = list(KITS_BIN_DIR.glob("*/x64/makeappx.exe")) if KITS_BIN_DIR.is_dir() else []
    if candidates:
        candidates.sort(key=lambda path: Version(path.parents[1].name), reverse=True)
        return candidates[0]

    on_path = shutil.which("makeappx.exe")
    if on_path:
        return Path(on_path)

    raise FileNotFoundError("không tìm thấy makeappx.exe của Windows 10/11 SDK")


def _copy_payload(source_dir: Path, stage_dir: Path) -> None:
    """Chép toàn bộ bản build `--onedir` vào thư mục tạm, bỏ `DOC-TRUOC.txt`."""

    def _ignore(directory: str, names: list[str]) -> set[str]:
        if Path(directory).resolve() == source_dir.resolve() and "DOC-TRUOC.txt" in names:
            return {"DOC-TRUOC.txt"}
        return set()

    shutil.copytree(source_dir, stage_dir, ignore=_ignore, dirs_exist_ok=True)


SHELL_EXT_XML = """
        <desktop4:Extension Category="windows.fileExplorerContextMenus">
          <desktop4:FileExplorerContextMenus>
            <desktop5:ItemType Type="*">
              <desktop5:Verb Id="SendWithZCLTeleport" Clsid="7E4A6D21-9C3B-4F82-B105-6F8E2A1D4C90" />
            </desktop5:ItemType>
            <desktop5:ItemType Type="Directory">
              <desktop5:Verb Id="SendDirWithZCLTeleport" Clsid="7E4A6D21-9C3B-4F82-B105-6F8E2A1D4C90" />
            </desktop5:ItemType>
          </desktop4:FileExplorerContextMenus>
        </desktop4:Extension>
        <com:Extension Category="windows.comServer">
          <com:ComServer>
            <com:SurrogateServer DisplayName="ZCL Teleport Shell Extension">
              <com:Class
                Id="7E4A6D21-9C3B-4F82-B105-6F8E2A1D4C90"
                Path="TeleportShellExt.dll"
                ThreadingModel="STA" />
            </com:SurrogateServer>
          </com:ComServer>
        </com:Extension>"""

SHARE_TARGET_XML = """
        <uap:Extension
          Category="windows.shareTarget"
          Executable="TeleportShareHost.exe"
          EntryPoint="Windows.FullTrustApplication">
          <uap:ShareTarget>
            <uap:SupportedFileTypes>
              <uap:SupportsAnyFileType />
            </uap:SupportedFileTypes>
            <uap:DataFormat>StorageItems</uap:DataFormat>
            <uap:DataFormat>Text</uap:DataFormat>
            <uap:DataFormat>WebLink</uap:DataFormat>
          </uap:ShareTarget>
        </uap:Extension>"""


def render_manifest(msix_version: str, *, has_shell_ext: bool, has_share_host: bool) -> str:
    """Sinh nội dung `AppxManifest.xml` khớp các thành phần Windows 11 có mặt trong staging."""
    return (
        MANIFEST_TEMPLATE.read_text(encoding="utf-8")
        .replace("@VERSION@", msix_version)
        .replace("@SHELL_EXT_XML@", SHELL_EXT_XML if has_shell_ext else "")
        .replace("@SHARE_TARGET_XML@", SHARE_TARGET_XML if has_share_host else "")
    )


def build_msix(
    *,
    source_dir: Path,
    output_path: Path,
    makeappx_path: Path | None,
    keep_stage: bool,
) -> Path:
    """Dựng thư mục staging và gọi `makeappx.exe pack` tạo file `.msix`."""
    exe_path = source_dir / "Teleport.exe"
    if not exe_path.is_file():
        raise FileNotFoundError(
            f"thiếu {exe_path}. Hãy chạy: "
            "python -m PyInstaller --noconfirm packaging/pyinstaller/teleport-gui.spec"
        )

    missing_assets = [name for name in REQUIRED_ASSETS if not (ASSETS_DIR / name).is_file()]
    if missing_assets:
        raise FileNotFoundError(
            f"thiếu ảnh MSIX ({', '.join(missing_assets)}). Hãy chạy: python packaging/msix/make_assets.py"
        )

    makeappx = _find_makeappx(makeappx_path)
    app_version = _read_app_version()
    msix_version = _to_msix_version(app_version)

    if STAGE_DIR.exists():
        shutil.rmtree(STAGE_DIR)
    STAGE_DIR.mkdir(parents=True, exist_ok=True)

    try:
        _copy_payload(source_dir, STAGE_DIR)

        target_assets = STAGE_DIR / "Assets"
        target_assets.mkdir(parents=True, exist_ok=True)
        for name in REQUIRED_ASSETS:
            shutil.copy2(ASSETS_DIR / name, target_assets / name)

        manifest_text = render_manifest(
            msix_version,
            has_shell_ext=(STAGE_DIR / "TeleportShellExt.dll").is_file(),
            has_share_host=(STAGE_DIR / "TeleportShareHost.exe").is_file(),
        )
        (STAGE_DIR / "AppxManifest.xml").write_text(manifest_text, encoding="utf-8")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [str(makeappx), "pack", "/d", str(STAGE_DIR), "/p", str(output_path), "/o"]
        subprocess.run(cmd, check=True)
    finally:
        if not keep_stage and STAGE_DIR.exists():
            shutil.rmtree(STAGE_DIR, ignore_errors=True)

    return output_path


def main(argv: list[str] | None = None) -> int:
    app_version = _read_app_version()
    default_output = REPO_DIR / "dist" / f"ZCLTeleport-{app_version}-x64.msix"

    parser = argparse.ArgumentParser(description="Đóng gói ZCL Teleport thành file MSIX.")
    parser.add_argument(
        "--source",
        type=Path,
        default=REPO_DIR / "dist" / "teleport-gui",
        help="thư mục build PyInstaller --onedir (mặc định: dist/teleport-gui)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=default_output,
        help=f"đường dẫn file .msix đầu ra (mặc định: {default_output})",
    )
    parser.add_argument(
        "--makeappx",
        type=Path,
        default=None,
        help="đường dẫn tùy chọn tới makeappx.exe",
    )
    parser.add_argument(
        "--keep-stage",
        action="store_true",
        help="giữ lại thư mục build/msix-stage sau khi đóng gói",
    )
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    try:
        result = build_msix(
            source_dir=args.source,
            output_path=args.output,
            makeappx_path=args.makeappx,
            keep_stage=args.keep_stage,
        )
    except (FileNotFoundError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Lỗi đóng gói MSIX: {exc}", file=sys.stderr)
        return 1

    size_mib = result.stat().st_size / (1024 * 1024)
    print(f"Đã tạo gói MSIX: {result} ({size_mib:.2f} MiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
