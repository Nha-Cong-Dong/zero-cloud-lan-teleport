"""Sinh tài nguyên Asset Catalog (46 biểu tượng Fluent SVG, AppIcon) và font cho bản iOS.

Nguồn duy nhất:
- Biểu tượng: `src/teleport/ui/assets/icons/*_20_regular.svg` (Fluent UI System Icons, MIT).
- AppIcon: `docs/assets/logo.png` (1024×1024).
- Font tiêu đề: `src/teleport/ui/assets/fonts/BricolageGrotesque.ttf` (SIL OFL 1.1).

Đích:
- `ios/App/Assets.xcassets/Icons/ic_<tên>.imageset/` (SVG vector template, iOS 16+).
- `ios/App/Assets.xcassets/AppIcon.appiconset/AppIcon.png` + `Contents.json`.
- `ios/App/Resources/Fonts/BricolageGrotesque.ttf`.

Chạy lại sau khi thêm/sửa SVG, logo hoặc font:

    .\\.venv\\Scripts\\python.exe tools/ios_icons.py          # ghi tệp
    .\\.venv\\Scripts\\python.exe tools/ios_icons.py --check  # chỉ kiểm tra, lệch thì thoát mã 1
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_ICON_DIR = ROOT / "src" / "teleport" / "ui" / "assets" / "icons"
SOURCE_LOGO = ROOT / "docs" / "assets" / "logo.png"
SOURCE_FONT = ROOT / "src" / "teleport" / "ui" / "assets" / "fonts" / "BricolageGrotesque.ttf"

TARGET_ICONS_DIR = ROOT / "ios" / "App" / "Assets.xcassets" / "Icons"
TARGET_APPICON_DIR = ROOT / "ios" / "App" / "Assets.xcassets" / "AppIcon.appiconset"
TARGET_FONT = ROOT / "ios" / "App" / "Resources" / "Fonts" / "BricolageGrotesque.ttf"

SUFFIX = "_20_regular.svg"


def icon_name(svg: Path) -> str:
    """Tên imageset của một SVG nguồn: `chevron_left_20_regular.svg` → `ic_chevron_left`."""
    return "ic_" + svg.name[: -len(SUFFIX)]


def source_icons() -> list[Path]:
    """Các SVG nguồn cỡ 20 nét thường, xếp theo tên."""
    return sorted(SOURCE_ICON_DIR.glob("*" + SUFFIX))


def _json_text(obj: dict[str, object]) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def _icons_folder_contents() -> str:
    return _json_text(
        {
            "info": {"author": "xcode", "version": 1},
            "properties": {"provides-namespace": False},
        }
    )


def _imageset_contents(filename: str) -> str:
    return _json_text(
        {
            "images": [
                {
                    "filename": filename,
                    "idiom": "universal",
                }
            ],
            "info": {"author": "xcode", "version": 1},
            "properties": {
                "preserves-vector-representation": True,
                "template-rendering-intent": "template",
            },
        }
    )


def _appicon_contents() -> str:
    return _json_text(
        {
            "images": [
                {
                    "filename": "AppIcon.png",
                    "idiom": "universal",
                    "platform": "ios",
                    "size": "1024x1024",
                }
            ],
            "info": {"author": "xcode", "version": 1},
        }
    )


def _png_dimensions(path: Path) -> tuple[int, int] | None:
    if not path.exists():
        return None
    header = path.read_bytes()[:24]
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", header[16:24])
    return (int(w), int(h))


def _ensure_appicon_1024(target: Path, *, check: bool, stale: list[str]) -> None:
    if _png_dimensions(target) == (1024, 1024):
        return
    stale.append(str(target.relative_to(ROOT)))
    if check:
        return
    if not SOURCE_LOGO.exists():
        raise FileNotFoundError(f"Không tìm thấy logo nguồn: {SOURCE_LOGO}")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    img = QImage(str(SOURCE_LOGO))
    if img.isNull():
        raise ValueError(f"Không đọc được ảnh nguồn: {SOURCE_LOGO}")
    scaled = img.scaled(
        1024,
        1024,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    if not scaled.save(str(target), "PNG"):
        raise OSError(f"Không lưu được AppIcon 1024x1024: {target}")


def _sync_bytes(target: Path, data: bytes, *, check: bool, stale: list[str]) -> None:
    current = target.read_bytes() if target.exists() else None
    if current == data:
        return
    stale.append(str(target.relative_to(ROOT)))
    if not check:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def _sync_text(target: Path, text: str, *, check: bool, stale: list[str]) -> None:
    current = target.read_text(encoding="utf-8") if target.exists() else None
    if current == text:
        return
    stale.append(str(target.relative_to(ROOT)))
    if not check:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="chỉ kiểm tra, không ghi")
    args = parser.parse_args(argv)

    stale: list[str] = []

    # 1. Thư mục Icons + 46 imageset SVG template
    _sync_text(TARGET_ICONS_DIR / "Contents.json", _icons_folder_contents(), check=args.check, stale=stale)
    expected_imagesets: set[str] = set()
    for svg in source_icons():
        name = icon_name(svg)
        imageset_name = f"{name}.imageset"
        expected_imagesets.add(imageset_name)
        imageset_dir = TARGET_ICONS_DIR / imageset_name
        svg_filename = f"{name}.svg"
        _sync_text(
            imageset_dir / svg_filename, svg.read_text(encoding="utf-8"), check=args.check, stale=stale
        )
        _sync_text(
            imageset_dir / "Contents.json", _imageset_contents(svg_filename), check=args.check, stale=stale
        )

    # Phát hiện imageset thừa không còn trong nguồn
    if TARGET_ICONS_DIR.exists():
        for child in sorted(TARGET_ICONS_DIR.glob("*.imageset")):
            if child.name not in expected_imagesets:
                stale.append(str(child.relative_to(ROOT)))
                if not args.check:
                    for sub in child.iterdir():
                        sub.unlink()
                    child.rmdir()

    # 2. AppIcon 1024x1024 từ docs/assets/logo.png
    _ensure_appicon_1024(TARGET_APPICON_DIR / "AppIcon.png", check=args.check, stale=stale)
    _sync_text(TARGET_APPICON_DIR / "Contents.json", _appicon_contents(), check=args.check, stale=stale)

    # 3. Font Bricolage Grotesque
    if SOURCE_FONT.exists():
        _sync_bytes(TARGET_FONT, SOURCE_FONT.read_bytes(), check=args.check, stale=stale)

    if args.check and stale:
        print("Tài nguyên iOS lệch nguồn: " + ", ".join(stale), file=sys.stderr)
        return 1
    if not args.check:
        print(f"Đã đồng bộ {len(stale)} tệp tài nguyên iOS ({len(expected_imagesets)} biểu tượng).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
