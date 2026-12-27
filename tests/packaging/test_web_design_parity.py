"""Web UI dùng đúng token thiết kế và biểu tượng Fluent của bản máy tính.

Bản máy tính (`src/teleport/ui/theme.py`, `src/teleport/ui/assets/icons`) là nguồn duy nhất.
Test đọc `theme.py` bằng `ast` (không import PySide6), kiểm tra `tools/web_design_sync.py --check`
và đối chiếu trực tiếp với `WEB_GUEST_HTML`, `WEB_GUEST_PIN_HTML` và `WEB_HUB_CSS`.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

from teleport.net.web_design_tokens import WEB_ACCENTS, WEB_DEFAULT_ACCENT, WEB_THEME_CSS
from teleport.net.web_guest_assets import WEB_GUEST_HTML, WEB_GUEST_PIN_HTML
from teleport.net.web_guest_types import _PUBLIC_STATIC
from teleport.net.web_hub_assets import WEB_HUB_CSS, WEB_HUB_JS

ROOT = Path(__file__).resolve().parents[2]


def _sync_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("web_design_sync", ROOT / "tools" / "web_design_sync.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_web_design_tokens_are_up_to_date() -> None:
    tool = _sync_tool()
    assert tool.main(["--check"]) == 0


def test_web_tokens_and_accents_match_desktop() -> None:
    tool = _sync_tool()
    literals = tool.load_theme_literals()
    assert literals["DEFAULT_ACCENT"] == WEB_DEFAULT_ACCENT
    assert list(WEB_ACCENTS) == list(literals["_ACCENTS"])

    for token_key, css_name in tool._NEUTRAL_CSS_NAMES.items():
        light, dark = literals["_TOKENS"][token_key]
        assert f"{css_name}:{light}" in WEB_THEME_CSS, (token_key, light)
        assert f"{css_name}:{dark}" in WEB_THEME_CSS, (token_key, dark)

    for accent_name, accent_map in literals["_ACCENTS"].items():
        for token_key, css_name in tool._ACCENT_CSS_NAMES.items():
            light, dark = accent_map[token_key]
            assert f"{css_name}:{light}" in WEB_THEME_CSS, (accent_name, token_key, light)
            assert f"{css_name}:{dark}" in WEB_THEME_CSS, (accent_name, token_key, dark)

    assert f"--radius-control:{literals['RADIUS_CONTROL']}px" in WEB_THEME_CSS
    assert f"--radius-card:{literals['RADIUS_CARD']}px" in WEB_THEME_CSS
    assert f"--radius-block:{literals['RADIUS_BLOCK']}px" in WEB_THEME_CSS
    assert f"--radius-bubble:{literals['RADIUS_BUBBLE']}px" in WEB_THEME_CSS
    assert f"--radius-tail:{literals['RADIUS_BUBBLE_TAIL']}px" in WEB_THEME_CSS


def test_web_pages_link_and_serve_generated_theme_css() -> None:
    assert 'href="/theme.css"' in WEB_GUEST_HTML
    assert 'href="/theme.css"' in WEB_GUEST_PIN_HTML
    mime, payload = _PUBLIC_STATIC["/theme.css"]
    assert mime.startswith("text/css")
    assert payload.decode("utf-8") == WEB_THEME_CSS


def test_web_svg_stroke_widths_within_guideline() -> None:
    """Mọi biểu tượng SVG nét đơn thủ công trên Web đều nằm trong 1.8–2.0 (GEMINI.md 1.4)."""
    for label, blob in (
        ("WEB_GUEST_HTML", WEB_GUEST_HTML),
        ("WEB_GUEST_PIN_HTML", WEB_GUEST_PIN_HTML),
        ("WEB_HUB_JS", WEB_HUB_JS),
    ):
        for match in re.finditer(r'stroke-width="([0-9.]+)"', blob):
            width = float(match.group(1))
            assert 1.8 <= width <= 2.0, f"{label}: stroke-width={width} ngoài khoảng 1.8–2.0"


def test_web_dark_mode_contrast_and_no_hardcoded_red_pulse() -> None:
    """Badge chưa đọc phải dùng chữ `--danger-bg` và không còn đỏ cứng rgba(220,38,38)."""
    assert "rgba(220,38,38" not in WEB_HUB_CSS
    assert "rgba(220, 38, 38" not in WEB_HUB_CSS
    unread = re.search(r"\.hub-pill\.unread\{([^}]*)\}", WEB_HUB_CSS)
    assert unread is not None
    assert "color:var(--danger-bg)" in unread.group(1) or "color: var(--danger-bg)" in unread.group(1)


def test_web_css_vars_modal_classes_and_a11y_are_valid() -> None:
    """Không dùng biến CSS hoặc class modal sai tên; mọi modal đều có role=dialog và reduced-motion."""
    for blob in (WEB_HUB_CSS, WEB_GUEST_HTML):
        assert "--surface-raised" not in blob
        assert "--text-muted" not in blob
    assert "hub-modal-box" not in WEB_HUB_JS
    assert "hub-folder-row" not in WEB_HUB_JS
    assert "hub-folder-name" not in WEB_HUB_JS
    assert "prefers-reduced-motion" in WEB_HUB_CSS
    assert WEB_HUB_JS.count("'dialog'") >= 3
    assert WEB_HUB_JS.count("'aria-modal'") >= 3


def test_android_web_resources_match_desktop_bundle() -> None:
    """Gói tài nguyên Web trong Android `:net` khớp bản Desktop (chuẩn hóa LF cho tệp chữ)."""
    tool = _sync_tool()
    bundle = tool.render_android_web_bundle()
    android_dir = ROOT / "android" / "net" / "src" / "main" / "resources" / "web_guest"
    text_exts = {".html", ".css", ".js", ".svg", ".webmanifest"}
    assert android_dir.is_dir()
    for name, expected in bundle.items():
        target = android_dir / name
        assert target.is_file(), f"Thiếu tài nguyên Web Android: {name}"
        actual = target.read_bytes()
        if Path(name).suffix.lower() in text_exts:
            actual = actual.replace(b"\r\n", b"\n")
            expected = expected.replace(b"\r\n", b"\n")
        assert actual == expected, f"Lệch tài nguyên Web Android: {name}"
