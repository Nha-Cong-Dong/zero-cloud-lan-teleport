"""Nạp và ghép mã JavaScript giao diện Web LAN Hub (`/hub.js`) từ `web_hub_static/*.js`.

Các tệp nguồn `.js` nằm trong `src/teleport/net/web_hub_static/` (không có `__init__.py`,
đọc qua `importlib.resources`) để IDE và công cụ kiểm tra cú pháp (`node --check`)
làm việc trực tiếp trên tệp JavaScript thuần mà vẫn phục vụ 1 payload `/hub.js` duy nhất.
"""

from __future__ import annotations

from importlib import resources

from teleport.net.web_design_tokens import WEB_SVG_ICONS_JSON

WEB_HUB_JS_PARTS: tuple[str, ...] = (
    "01_state_i18n.js",
    "02_modals_toasts.js",
    "03_sidebar_bubbles.js",
    "04_staging_cards.js",
    "05_feeds.js",
    "06_composer_search.js",
    "07_relay_transfers.js",
    "08_events_uploads.js",
)


def _load_web_hub_js() -> str:
    static_dir = resources.files("teleport.net") / "web_hub_static"
    body = "".join((static_dir / name).read_text(encoding="utf-8") for name in WEB_HUB_JS_PARTS)
    return ("(function(){\n" + body + "})();\n").replace("__WEB_SVG_ICONS_JSON__", WEB_SVG_ICONS_JSON)


WEB_HUB_JS: str = _load_web_hub_js()

__all__ = ["WEB_HUB_JS", "WEB_HUB_JS_PARTS"]
