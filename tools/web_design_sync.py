"""Sinh token CSS và biểu tượng Fluent SVG cho Web UI từ nguồn chuẩn của bản máy tính.

Nguồn duy nhất:
- `src/teleport/ui/theme.py` (24 token màu trung tính, 6 bộ màu nhấn, `SPACING`, `RADIUS_*`).
- `src/teleport/ui/assets/icons/*_20_regular.svg` (Fluent UI System Icons, MIT).

Đích: `src/teleport/net/web_design_tokens.py` (thuần hằng số trong tầng `net`, không import `ui`).

Chạy lại sau khi sửa `theme.py` hoặc thêm/sửa SVG:

    .\\.venv\\Scripts\\python.exe tools/web_design_sync.py          # ghi tệp
    .\\.venv\\Scripts\\python.exe tools/web_design_sync.py --check  # chỉ kiểm tra
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
THEME_PY = ROOT / "src" / "teleport" / "ui" / "theme.py"
ICONS_DIR = ROOT / "src" / "teleport" / "ui" / "assets" / "icons"
TARGET = ROOT / "src" / "teleport" / "net" / "web_design_tokens.py"
_SVG_NS = "{http://www.w3.org/2000/svg}"

# Tập biểu tượng Fluent dùng trong Web Guest / Web Hub (tên gốc bỏ `_20_regular.svg`).
WEB_ICON_NAMES: tuple[str, ...] = (
    "add",
    "arrow_clockwise",
    "arrow_download",
    "arrow_upload",
    "attach",
    "checkmark",
    "chevron_left",
    "copy",
    "desktop",
    "dismiss",
    "document",
    "document_pdf",
    "error_circle",
    "folder",
    "folder_zip",
    "globe",
    "image",
    "laptop",
    "link_dismiss",
    "lock_closed",
    "more_horizontal",
    "music_note_2",
    "phone",
    "share_android",
    "video",
    "warning",
)

# Ánh xạ tên token Python -> tên biến CSS trong Web UI.
_NEUTRAL_CSS_NAMES: dict[str, str] = {
    "surface": "--surface",
    "surface_raised": "--raised",
    "sidebar": "--sidebar",
    "selected": "--selected",
    "border": "--border",
    "border_strong": "--border-strong",
    "text": "--text",
    "text_muted": "--muted",
    "bubble_in": "--bubble-in",
    "track": "--track",
    "offline": "--offline",
    "success": "--success",
    "success_bg": "--success-bg",
    "warning": "--warning",
    "warning_bg": "--warning-bg",
    "danger": "--danger",
    "danger_bg": "--danger-bg",
}

_ACCENT_CSS_NAMES: dict[str, str] = {
    "accent": "--accent",
    "accent_hover": "--accent-hover",
    "accent_pressed": "--accent-pressed",
    "accent_text": "--accent-text",
    "accent_strong": "--accent-strong",
    "accent_subtle": "--accent-subtle",
    "bubble_out": "--bubble-out",
}


def load_theme_literals() -> dict[str, Any]:
    """Đọc các hằng literal ở cấp module của `src/teleport/ui/theme.py` bằng `ast`."""
    tree = ast.parse(THEME_PY.read_text(encoding="utf-8"))
    out: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            targets: list[ast.expr] = [node.target]
            value = node.value
        elif isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        else:
            continue
        try:
            literal = ast.literal_eval(value)
        except ValueError:
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                out[target.id] = literal
            elif isinstance(target, ast.Tuple) and isinstance(literal, tuple):
                for elt, item in zip(target.elts, literal, strict=True):
                    if isinstance(elt, ast.Name):
                        out[elt.id] = item
    return out


def _css_decls(pairs: list[tuple[str, str]]) -> str:
    return ";".join(f"{name}:{val}" for name, val in pairs)


def build_theme_css(literals: dict[str, Any]) -> str:
    """Sinh khối CSS biến màu, bán kính, khoảng cách cho cả Light/Dark và 6 màu nhấn."""
    tokens: dict[str, tuple[str, str]] = literals["_TOKENS"]
    accents: dict[str, dict[str, tuple[str, str]]] = literals["_ACCENTS"]
    default_accent: str = literals["DEFAULT_ACCENT"]
    spacing: tuple[int, ...] = literals["SPACING"]

    space_names = ("--space-xs", "--space-s", "--space-m", "--space-l", "--space-xl", "--space-xxl")
    dimens = [
        *(zip(space_names, (f"{v}px" for v in spacing), strict=True)),
        ("--radius-control", f"{literals['RADIUS_CONTROL']}px"),
        ("--radius-card", f"{literals['RADIUS_CARD']}px"),
        ("--radius-block", f"{literals['RADIUS_BLOCK']}px"),
        ("--radius-bubble", f"{literals['RADIUS_BUBBLE']}px"),
        ("--radius-tail", f"{literals['RADIUS_BUBBLE_TAIL']}px"),
        ("--primary-border", f"{literals['PRIMARY_BORDER_WIDTH']}px"),
    ]

    def neutral_mode(idx: int) -> list[tuple[str, str]]:
        return [(css, tokens[key][idx]) for key, css in _NEUTRAL_CSS_NAMES.items()]

    def accent_mode(name: str, idx: int) -> list[tuple[str, str]]:
        data = accents[name]
        return [(css, data[key][idx]) for key, css in _ACCENT_CSS_NAMES.items()]

    lines: list[str] = [
        f":root{{{_css_decls([*dimens, *neutral_mode(0), *accent_mode(default_accent, 0)])}}}",
    ]
    dark_default = _css_decls([*neutral_mode(1), *accent_mode(default_accent, 1)])
    lines.append(f'@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{{dark_default}}}}}')
    lines.append(f':root[data-theme="dark"]{{{dark_default}}}')

    for name in accents:
        if name == default_accent:
            continue
        light_acc = _css_decls(accent_mode(name, 0))
        dark_acc = _css_decls(accent_mode(name, 1))
        lines.append(f':root[data-accent="{name}"]{{{light_acc}}}')
        lines.append(
            f"@media (prefers-color-scheme:dark){{"
            f':root[data-accent="{name}"]:not([data-theme="light"]){{{dark_acc}}}}}'
        )
        lines.append(f':root[data-theme="dark"][data-accent="{name}"]{{{dark_acc}}}')
    return "\n".join(lines)


def build_svg_icon(name: str) -> str:
    """Chuyển một tệp `<name>_20_regular.svg` thành `<svg>` nội tuyến gọn cho Web."""
    svg_path = ICONS_DIR / f"{name}_20_regular.svg"
    tree = ET.parse(svg_path)
    parts: list[str] = []
    for node in tree.iter(_SVG_NS + "path"):
        d = node.get("d")
        if not d:
            continue
        rule = node.get("fill-rule")
        rule_attr = f' fill-rule="{rule}"' if rule else ""
        parts.append(f'<path d="{d}"{rule_attr}/>')
    if not parts:
        raise ValueError(f"{svg_path.name}: không có <path>")
    return (
        '<svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true" class="zcl-ico">'
        f"{''.join(parts)}</svg>"
    )


def build_icons() -> dict[str, str]:
    return {name: build_svg_icon(name) for name in WEB_ICON_NAMES}


def render_module() -> str:
    """Sinh nội dung `src/teleport/net/web_design_tokens.py`."""
    literals = load_theme_literals()
    tokens: dict[str, tuple[str, str]] = literals["_TOKENS"]
    accents: dict[str, dict[str, tuple[str, str]]] = literals["_ACCENTS"]
    theme_css = build_theme_css(literals)
    icons = build_icons()
    icons_json = json.dumps(icons, ensure_ascii=False, separators=(",", ":"))
    accent_tuple = ", ".join(json.dumps(name) for name in accents)

    icon_lines = "\n".join(f'    "{name}": {svg!r},' for name, svg in icons.items())
    return (
        '"""Token thiết kế và biểu tượng Fluent cho Web UI.\n'
        "\n"
        "Sinh tự động bởi `tools/web_design_sync.py` từ `src/teleport/ui/theme.py` và\n"
        "`src/teleport/ui/assets/icons/*_20_regular.svg`. Không sửa tay.\n"
        '"""\n'
        "\n"
        "from __future__ import annotations\n"
        "\n"
        "# ruff: noqa: E501\n"
        "\n"
        f"WEB_DEFAULT_ACCENT: str = {json.dumps(literals['DEFAULT_ACCENT'])}\n"
        f"WEB_ACCENTS: tuple[str, ...] = ({accent_tuple})\n"
        f"WEB_SURFACE_LIGHT: str = {json.dumps(tokens['surface'][0])}\n"
        f"WEB_SURFACE_DARK: str = {json.dumps(tokens['surface'][1])}\n"
        "\n"
        f'WEB_THEME_CSS: str = """\\\n{theme_css}"""\n'
        "\n"
        "WEB_SVG_ICONS: dict[str, str] = {\n"
        f"{icon_lines}\n"
        "}\n"
        "\n"
        f"WEB_SVG_ICONS_JSON: str = {icons_json!r}\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="chỉ kiểm tra, không ghi")
    args = parser.parse_args(argv)
    content = render_module()
    current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else None
    if current == content:
        return 0
    if args.check:
        print(
            "web_design_tokens.py lệch nguồn thiết kế desktop; chạy tools/web_design_sync.py",
            file=sys.stderr,
        )
        return 1
    TARGET.write_text(content, encoding="utf-8", newline="\n")
    print(f"Đã ghi {TARGET.relative_to(ROOT)} ({len(content)} byte).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
