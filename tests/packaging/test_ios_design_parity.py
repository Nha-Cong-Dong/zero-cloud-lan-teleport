"""Bản iOS dùng đúng token thiết kế, khoảng cách, bo góc và biểu tượng của bản máy tính.

Bản máy tính (`src/teleport/ui/theme.py`, `src/teleport/ui/assets/icons`) là nguồn duy nhất. Test đọc
`theme.py` bằng `ast` (không import PySide6) rồi so với `TeleportTokens.swift`, `TeleportDimens.swift`,
`SettingsStore.swift`, `TeleportIcon.swift` và các imageset do `tools/ios_icons.py` sinh ra.
"""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
THEME_PY = ROOT / "src" / "teleport" / "ui" / "theme.py"
IOS_APP = ROOT / "ios" / "App"
TOKENS_SWIFT = IOS_APP / "Theme" / "TeleportTokens.swift"
DIMENS_SWIFT = IOS_APP / "Theme" / "TeleportDimens.swift"
ICON_SWIFT = IOS_APP / "Theme" / "TeleportIcon.swift"
SETTINGS_SWIFT = ROOT / "ios" / "Packages" / "TeleportKit" / "Sources" / "TeleportApp" / "SettingsStore.swift"
ICONS_XCASSETS = IOS_APP / "Assets.xcassets" / "Icons"
FONT_IOS = IOS_APP / "Resources" / "Fonts" / "BricolageGrotesque.ttf"
FONT_SRC = ROOT / "src" / "teleport" / "ui" / "assets" / "fonts" / "BricolageGrotesque.ttf"


def _theme_literals() -> dict[str, object]:
    """Các hằng gán literal ở cấp module của theme.py."""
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


def _swift_neutral_tokens() -> dict[str, tuple[str, str]]:
    text = TOKENS_SWIFT.read_text(encoding="utf-8")
    out: dict[str, tuple[str, str]] = {}
    for m in re.finditer(
        r'\("([a-z_]+)",\s*HexPair\(0x([0-9A-Fa-f]{6}),\s*0x([0-9A-Fa-f]{6})\)\)',
        text,
    ):
        out[m.group(1)] = (m.group(2).upper(), m.group(3).upper())
    return out


def _swift_accent_tokens() -> dict[str, dict[str, tuple[str, str]]]:
    text = TOKENS_SWIFT.read_text(encoding="utf-8")
    out: dict[str, dict[str, tuple[str, str]]] = {}
    block_re = re.compile(
        r"\(\s*\.([a-z]+),\s*AccentTokenSet\((.*?)\)\s*\),",
        re.S,
    )
    field_re = re.compile(r"([a-zA-Z]+):\s*HexPair\(0x([0-9A-Fa-f]{6}),\s*0x([0-9A-Fa-f]{6})\)")
    key_map = {
        "accent": "accent",
        "accentHover": "accent_hover",
        "accentPressed": "accent_pressed",
        "accentText": "accent_text",
        "accentStrong": "accent_strong",
        "accentSubtle": "accent_subtle",
        "bubbleOut": "bubble_out",
    }
    for bm in block_re.finditer(text):
        accent_name = bm.group(1)
        fields: dict[str, tuple[str, str]] = {}
        for fm in field_re.finditer(bm.group(2)):
            fields[key_map[fm.group(1)]] = (fm.group(2).upper(), fm.group(3).upper())
        out[accent_name] = fields
    return out


def _load_ios_icons_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ios_icons", ROOT / "tools" / "ios_icons.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ios_neutral_tokens_match_desktop() -> None:
    literals = _theme_literals()
    expected = {k: _hex(v) for k, v in literals["_TOKENS"].items()}  # type: ignore[union-attr]
    actual = _swift_neutral_tokens()
    assert actual == expected


def test_ios_accent_tokens_and_default_match_desktop() -> None:
    literals = _theme_literals()
    raw_accents: dict[str, dict[str, tuple[str, str]]] = literals["_ACCENTS"]  # type: ignore[assignment]
    expected = {name: {k: _hex(v) for k, v in vals.items()} for name, vals in raw_accents.items()}
    actual = _swift_accent_tokens()
    assert list(actual.keys()) == list(expected.keys())
    assert actual == expected

    default_accent = literals["DEFAULT_ACCENT"]
    settings_text = SETTINGS_SWIFT.read_text(encoding="utf-8")
    m = re.search(r"public static let defaultAccent: AppAccent = \.([a-z]+)", settings_text)
    assert m is not None
    assert m.group(1) == default_accent


def test_ios_spacing_and_radii_match_desktop() -> None:
    literals = _theme_literals()
    dimens = DIMENS_SWIFT.read_text(encoding="utf-8")
    for val in literals["SPACING"]:  # type: ignore[union-attr]
        assert re.search(rf"public static let spacing{val}: CGFloat = {val}\b", dimens), f"thiếu spacing{val}"

    radius_pairs = [
        ("radiusControl", literals["RADIUS_CONTROL"]),
        ("radiusCard", literals["RADIUS_CARD"]),
        ("radiusBlock", literals["RADIUS_BLOCK"]),
        ("radiusBubble", literals["RADIUS_BUBBLE"]),
        ("radiusBubbleTail", literals["RADIUS_BUBBLE_TAIL"]),
    ]
    for swift_name, py_val in radius_pairs:
        assert re.search(rf"public static let {swift_name}: CGFloat = {py_val}\b", dimens), (
            f"lệch {swift_name}"
        )


def test_ios_icons_and_font_in_sync_with_desktop() -> None:
    mod = _load_ios_icons_module()
    assert mod.main(["--check"]) == 0

    expected_names = sorted(mod.icon_name(svg) for svg in mod.source_icons())
    icon_swift_text = ICON_SWIFT.read_text(encoding="utf-8")
    swift_names = sorted(re.findall(r'=\s*"(ic_[a-z0-9_]+)"', icon_swift_text))
    assert swift_names == expected_names

    asset_names = sorted(p.name.removesuffix(".imageset") for p in ICONS_XCASSETS.glob("*.imageset"))
    assert asset_names == expected_names

    assert FONT_IOS.exists()
    assert FONT_IOS.read_bytes() == FONT_SRC.read_bytes()
