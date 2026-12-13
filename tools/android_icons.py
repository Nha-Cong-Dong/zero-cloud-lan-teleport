"""Sinh VectorDrawable cho bản Android từ bộ biểu tượng Fluent của bản máy tính.

Nguồn: `src/teleport/ui/assets/icons/*_20_regular.svg` (Fluent UI System Icons, MIT, xem `LICENSE`).
Đích: `android/ui/src/main/res/drawable/ic_<tên>.xml` (bỏ hậu tố `_20_regular`). Giữ nguyên `pathData` và
`fillType`, viewport 20×20, màu tô trắng để `Icon(tint = ...)` của Compose phủ màu theo token.

Chạy lại sau khi thêm/sửa SVG:

    .\\.venv\\Scripts\\python.exe tools/android_icons.py          # ghi tệp
    .\\.venv\\Scripts\\python.exe tools/android_icons.py --check  # chỉ kiểm tra, lệch thì thoát mã 1
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "src" / "teleport" / "ui" / "assets" / "icons"
TARGET_DIR = ROOT / "android" / "ui" / "src" / "main" / "res" / "drawable"
SUFFIX = "_20_regular.svg"
HEADER = "<!-- Sinh tự động bởi tools/android_icons.py từ src/teleport/ui/assets/icons; không sửa tay. -->"
_SVG_NS = "{http://www.w3.org/2000/svg}"


def drawable_name(svg: Path) -> str:
    """Tên drawable của một SVG nguồn: `chevron_left_20_regular.svg` → `ic_chevron_left`."""
    return "ic_" + svg.name[: -len(SUFFIX)]


def source_icons() -> list[Path]:
    """Các SVG nguồn cỡ 20 nét thường, xếp theo tên."""
    return sorted(SOURCE_DIR.glob("*" + SUFFIX))


def svg_paths(svg: Path) -> list[tuple[str, str | None]]:
    """Danh sách (`d`, `fill-rule`) của mọi `<path>` trong SVG."""
    tree = ET.parse(svg)
    out: list[tuple[str, str | None]] = []
    for node in tree.iter(_SVG_NS + "path"):
        d = node.get("d")
        if d:
            out.append((d, node.get("fill-rule")))
    if not out:
        raise ValueError(f"{svg.name}: không có <path>")
    return out


def render(svg: Path) -> str:
    """Nội dung VectorDrawable tương ứng với [svg]."""
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        HEADER,
        '<vector xmlns:android="http://schemas.android.com/apk/res/android"',
        '    android:width="20dp"',
        '    android:height="20dp"',
        '    android:viewportWidth="20"',
        '    android:viewportHeight="20">',
    ]
    for d, rule in svg_paths(svg):
        lines.append("    <path")
        lines.append('        android:fillColor="#FFFFFFFF"')
        if rule == "evenodd":
            lines.append('        android:fillType="evenOdd"')
        lines.append(f'        android:pathData="{d}" />')
    lines.append("</vector>")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="chỉ kiểm tra, không ghi")
    args = parser.parse_args(argv)
    stale: list[str] = []
    for svg in source_icons():
        target = TARGET_DIR / (drawable_name(svg) + ".xml")
        content = render(svg)
        current = target.read_text(encoding="utf-8") if target.exists() else None
        if current == content:
            continue
        stale.append(target.name)
        if not args.check:
            target.write_text(content, encoding="utf-8", newline="\n")
    if args.check and stale:
        print("Drawable lệch nguồn SVG: " + ", ".join(stale), file=sys.stderr)
        return 1
    if not args.check:
        print(f"Đã ghi {len(stale)} drawable.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
