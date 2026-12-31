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
ANDROID_WEB_DIR = ROOT / "android" / "net" / "src" / "main" / "resources" / "web_guest"
_SVG_NS = "{http://www.w3.org/2000/svg}"

# Tập biểu tượng Fluent dùng trong Web Guest / Web Hub (tên gốc bỏ `_20_regular.svg`).
WEB_ICON_NAMES: tuple[str, ...] = (
    "add",
    "arrow_clockwise",
    "arrow_down",
    "arrow_download",
    "arrow_upload",
    "attach",
    "checkmark",
    "checkmark_circle",
    "chevron_left",
    "clipboard_paste",
    "cloud_off",
    "copy",
    "delete",
    "desktop",
    "dismiss",
    "document",
    "document_pdf",
    "error_circle",
    "folder",
    "folder_open",
    "folder_zip",
    "globe",
    "image",
    "info",
    "laptop",
    "link_dismiss",
    "lock_closed",
    "more_horizontal",
    "music_note_2",
    "pause",
    "phone",
    "play",
    "search",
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
        pairs = [(css, tokens[key][idx]) for key, css in _NEUTRAL_CSS_NAMES.items()]
        pairs.extend(
            [
                ("--msg-in-border", tokens["border"][0] if idx == 0 else "transparent"),
                ("--scroll-thumb", "rgba(102,91,78,0.28)" if idx == 0 else "rgba(212,207,195,0.22)"),
                ("--scroll-thumb-hover", "rgba(102,91,78,0.52)" if idx == 0 else "rgba(212,207,195,0.44)"),
            ]
        )
        return pairs

    def accent_mode(name: str, idx: int) -> list[tuple[str, str]]:
        data = accents[name]
        pairs = [(css, data[key][idx]) for key, css in _ACCENT_CSS_NAMES.items()]
        warm_mono_dark = idx == 1 and name == "graphite"
        pairs.extend(
            [
                ("--msg-out-bg", tokens["text"][1] if warm_mono_dark else data["bubble_out"][idx]),
                ("--msg-out-text", tokens["surface"][1] if warm_mono_dark else tokens["text"][idx]),
                ("--msg-out-link", "rgba(27,26,20,0.78)" if warm_mono_dark else data["accent_text"][idx]),
            ]
        )
        return pairs

    light_tokens = _css_decls([*dimens, *neutral_mode(0), *accent_mode(default_accent, 0)])
    lines: list[str] = [f":root{{color-scheme:light;{light_tokens}}}"]
    dark_default = f"color-scheme:dark;{_css_decls([*neutral_mode(1), *accent_mode(default_accent, 1)])}"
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


def render_android_web_bundle() -> dict[str, bytes]:
    """Thu thập gói tài nguyên Web tĩnh dùng chung cho máy chủ Android `:net`."""
    src_dir = str(ROOT / "src")
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
    import importlib

    import teleport.net.web_design_tokens as tok_mod
    import teleport.net.web_guest_assets as guest_mod
    import teleport.net.web_hub_assets as hub_mod

    importlib.reload(tok_mod)
    importlib.reload(guest_mod)
    importlib.reload(hub_mod)

    return {
        "guest.html": guest_mod.WEB_GUEST_HTML.encode("utf-8"),
        "pin.html": guest_mod.WEB_GUEST_PIN_HTML.encode("utf-8"),
        "theme.css": tok_mod.WEB_THEME_CSS.encode("utf-8"),
        "hub.css": hub_mod.WEB_HUB_CSS.encode("utf-8"),
        "hub.js": hub_mod.WEB_HUB_JS.encode("utf-8"),
        "logo.svg": guest_mod.WEB_GUEST_LOGO_SVG,
        "manifest.webmanifest": hub_mod.WEB_MANIFEST_JSON,
        "icon-192.png": hub_mod.WEB_ICON_192_PNG,
        "icon-512.png": hub_mod.WEB_ICON_512_PNG,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="chỉ kiểm tra, không ghi")
    args = parser.parse_args(argv)
    content = render_module()
    current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else None
    tokens_ok = current == content

    if not tokens_ok:
        if args.check:
            print(
                "web_design_tokens.py lệch nguồn thiết kế desktop; chạy tools/web_design_sync.py",
                file=sys.stderr,
            )
            return 1
        TARGET.write_text(content, encoding="utf-8", newline="\n")
        print(f"Đã ghi {TARGET.relative_to(ROOT)} ({len(content)} byte).")

    bundle = render_android_web_bundle()
    text_exts = {".html", ".css", ".js", ".svg", ".webmanifest"}
    mismatched: list[str] = []
    for name, expected in bundle.items():
        dest = ANDROID_WEB_DIR / name
        if not dest.exists():
            mismatched.append(name)
            continue
        actual = dest.read_bytes()
        if Path(name).suffix.lower() in text_exts:
            actual = actual.replace(b"\r\n", b"\n")
            expected = expected.replace(b"\r\n", b"\n")
        if actual != expected:
            mismatched.append(name)

    if not mismatched:
        return 0
    if args.check:
        print(
            "Tài nguyên Web Android lệch bản Desktop "
            f"({', '.join(mismatched)}); chạy tools/web_design_sync.py",
            file=sys.stderr,
        )
        return 1

    ANDROID_WEB_DIR.mkdir(parents=True, exist_ok=True)
    for name in mismatched:
        dest = ANDROID_WEB_DIR / name
        dest.write_bytes(bundle[name])
    print(f"Đã đồng bộ {len(mismatched)} tệp Web sang {ANDROID_WEB_DIR.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
