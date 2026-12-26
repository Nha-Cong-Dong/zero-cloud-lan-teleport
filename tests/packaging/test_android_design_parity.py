"""Bản Android dùng đúng token thiết kế và biểu tượng của bản máy tính.

Bản máy tính (`src/teleport/ui/theme.py`, `src/teleport/ui/assets/icons`) là nguồn duy nhất. Test đọc
`theme.py` bằng `ast` (không import PySide6) rồi so với `TeleportTokens.kt`, `TeleportDimens.kt`,
`AppSettings.kt` và các drawable do `tools/android_icons.py` sinh ra.
"""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
THEME_PY = ROOT / "src" / "teleport" / "ui" / "theme.py"
ANDROID_UI = ROOT / "android" / "ui" / "src" / "main"
TOKENS_KT = (
    ANDROID_UI / "kotlin" / "io" / "github" / "tungkernel" / "teleport" / "ui" / "theme" / "TeleportTokens.kt"
)
DIMENS_KT = (
    ANDROID_UI / "kotlin" / "io" / "github" / "tungkernel" / "teleport" / "ui" / "theme" / "TeleportDimens.kt"
)
SETTINGS_KT = (
    ROOT
    / "android"
    / "app"
    / "src"
    / "main"
    / "kotlin"
    / "io"
    / "github"
    / "tungkernel"
    / "teleport"
    / "app"
    / "AppSettings.kt"
)

_PAIR = re.compile(r"0xFF([0-9A-Fa-f]{6})\s+to\s+0xFF([0-9A-Fa-f]{6})")


def _theme_literals() -> dict[str, object]:
    """Các hằng gán literal ở cấp module của theme.py (`_TOKENS`, `_ACCENTS`, `SPACING`, `RADIUS_*`, ...)."""
    tree = ast.parse(THEME_PY.read_text(encoding="utf-8"))
    out: dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            targets, value = [node.target], node.value
        elif isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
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


def _hex(pair: tuple[str, str]) -> tuple[str, str]:
    return (pair[0].lstrip("#").upper(), pair[1].lstrip("#").upper())


def _kotlin_block(text: str, start_marker: str) -> str:
    start = text.index(start_marker)
    end = re.compile(r"\r?\n {4}\)\r?\n").search(text, start)
    assert end is not None, start_marker
    return text[start : end.start()]


def _neutral_kotlin() -> dict[str, tuple[str, str]]:
    block = _kotlin_block(TOKENS_KT.read_text(encoding="utf-8"), "val NEUTRAL_TOKENS")
    out: dict[str, tuple[str, str]] = {}
    for m in re.finditer(r'"([a-z_]+)"\s+to\s+\(0xFF([0-9A-Fa-f]{6})\s+to\s+0xFF([0-9A-Fa-f]{6})\)', block):
        out[m.group(1)] = (m.group(2).upper(), m.group(3).upper())
    return out


def _accents_kotlin() -> dict[str, list[tuple[str, str]]]:
    text = TOKENS_KT.read_text(encoding="utf-8")
    block = _kotlin_block(text, "val ACCENT_TOKENS")
    ids = _accent_ids_kotlin()
    out: dict[str, list[tuple[str, str]]] = {}
    for m in re.finditer(r"AppSettings\.(ACCENT_[A-Z]+)\s+to\s+accentSet\((.*?)\)", block, re.S):
        out[ids[m.group(1)]] = [(a.upper(), b.upper()) for a, b in _PAIR.findall(m.group(2))]
    return out


def _accent_ids_kotlin() -> dict[str, str]:
    text = SETTINGS_KT.read_text(encoding="utf-8")
    return dict(re.findall(r'const val (ACCENT_[A-Z]+): String = "([a-z]+)"', text))


def test_neutral_tokens_match_desktop() -> None:
    desktop = {k: _hex(v) for k, v in _theme_literals()["_TOKENS"].items()}  # type: ignore[attr-defined]
    assert _neutral_kotlin() == desktop


def test_accent_sets_match_desktop_in_order() -> None:
    accents = _theme_literals()["_ACCENTS"]
    assert isinstance(accents, dict)
    kotlin = _accents_kotlin()
    assert list(kotlin) == list(accents), "thứ tự hoặc mã màu nhấn lệch bản máy tính"
    order = ("accent", "accent_hover", "accent_pressed", "accent_text", "accent_strong", "accent_subtle")
    for name, tokens in accents.items():
        assert tokens["bubble_out"] == tokens["accent_subtle"]
        assert kotlin[name] == [_hex(tokens[key]) for key in order], name


def test_default_accent_and_order_match_desktop() -> None:
    literals = _theme_literals()
    settings = SETTINGS_KT.read_text(encoding="utf-8")
    assert "DEFAULT_ACCENT: String = ACCENT_GRAPHITE" in settings
    assert literals["DEFAULT_ACCENT"] == "graphite"
    ids = _accent_ids_kotlin()
    listed = re.search(r"val ACCENTS: List<String> =\s*listOf\((.*?)\)", settings, re.S)
    assert listed is not None
    names = [ids[n.strip()] for n in listed.group(1).split(",") if n.strip()]
    assert names == list(literals["_ACCENTS"])  # type: ignore[arg-type]


def test_spacing_and_radii_match_desktop() -> None:
    literals = _theme_literals()
    dimens = DIMENS_KT.read_text(encoding="utf-8")

    def dp(name: str) -> int:
        m = re.search(rf"val {name} = (\d+)\.dp", dimens)
        assert m is not None, name
        return int(m.group(1))

    spacing = tuple(dp(n) for n in ("SpaceXs", "SpaceS", "SpaceM", "SpaceL", "SpaceXl", "SpaceXxl"))
    assert spacing == literals["SPACING"]
    assert dp("RadiusControl") == literals["RADIUS_CONTROL"]
    assert dp("RadiusCard") == literals["RADIUS_CARD"]
    assert dp("RadiusBlock") == literals["RADIUS_BLOCK"]
    assert dp("RadiusBubble") == literals["RADIUS_BUBBLE"]
    assert dp("RadiusBubbleTail") == literals["RADIUS_BUBBLE_TAIL"]
    assert dp("PrimaryBorder") == literals["PRIMARY_BORDER_WIDTH"]


def _icons_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("android_icons", ROOT / "tools" / "android_icons.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_android_drawables_are_generated_from_desktop_icons() -> None:
    tool = _icons_tool()
    assert tool.main(["--check"]) == 0
    sources = {tool.drawable_name(svg) for svg in tool.source_icons()}
    drawables = {p.stem for p in (ANDROID_UI / "res" / "drawable").glob("ic_*.xml")}
    launcher = {"ic_launcher_background", "ic_launcher_foreground"}
    assert drawables - launcher <= sources, (
        f"drawable không có SVG nguồn: {sorted(drawables - launcher - sources)}"
    )


def test_bundled_font_and_licenses_match_desktop() -> None:
    font = ROOT / "src" / "teleport" / "ui" / "assets" / "fonts" / "BricolageGrotesque.ttf"
    assert (ANDROID_UI / "res" / "font" / "bricolage_grotesque.ttf").read_bytes() == font.read_bytes()
    assert (ANDROID_UI / "assets" / "licenses" / "BricolageGrotesque-OFL.txt").is_file()
    assert (ANDROID_UI / "assets" / "licenses" / "FluentUI-System-Icons-LICENSE.txt").is_file()
