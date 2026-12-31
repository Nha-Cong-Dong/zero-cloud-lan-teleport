"""Kiểm tra tự động chống lệch phiên bản giữa mã nguồn, bộ cài, trang web và F-Droid.

Bắt sớm các vị trí hay quên khi nâng bản Desktop (`src/teleport/__init__.py`) hoặc Android
(`android/ui/build.gradle.kts`):
- `packaging/linux/io.github.nhacongdong.teleport.metainfo.xml`
- `site/index.html` và `site/assets/app.js` (cả bản tiếng Anh lẫn tiếng Việt)
- `android/fastlane/metadata/android/{en-US,vi}/changelogs/<versionCode>.txt`
- `android/fastlane/metadata/android/{en-US,vi}/images/icon.png` (PNG 512×512)
"""

from __future__ import annotations

import ast
import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INIT_PY = REPO / "src" / "teleport" / "__init__.py"
METAINFO_XML = REPO / "packaging" / "linux" / "io.github.nhacongdong.teleport.metainfo.xml"
DESKTOP_ENTRY = REPO / "packaging" / "linux" / "io.github.nhacongdong.teleport.desktop"
FLATPAK_MANIFEST = REPO / "packaging" / "flatpak" / "io.github.nhacongdong.teleport.yml"
ANDROID_GRADLE = REPO / "android" / "ui" / "build.gradle.kts"
FDROID_RECIPE = REPO / "packaging" / "fdroid" / "io.github.tungkernel.teleport.yml"
OBTAINIUM_JSON = REPO / "packaging" / "fdroid" / "obtainium.json"
IOS_PROJECT_YML = REPO / "ios" / "project.yml"
ALTSTORE_JSON = REPO / "site" / "altstore-source.json"
SITE_INDEX = REPO / "site" / "index.html"
SITE_APP_JS = REPO / "site" / "assets" / "app.js"
FASTLANE_DIR = REPO / "android" / "fastlane" / "metadata" / "android"

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANGELOG_MAX_CHARS = 500


def _desktop_version() -> str:
    tree = ast.parse(INIT_PY.read_text(encoding="utf-8"), filename=str(INIT_PY))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            return node.value.value
    raise AssertionError(f"Không tìm thấy __version__ trong {INIT_PY}")


def _android_version() -> tuple[int, str]:
    text = ANDROID_GRADLE.read_text(encoding="utf-8")
    code_match = re.search(r"versionCode\s*=\s*(\d+)", text)
    name_match = re.search(r'versionName\s*=\s*"([^"]+)"', text)
    assert code_match is not None, "Thiếu versionCode trong android/ui/build.gradle.kts"
    assert name_match is not None, "Thiếu versionName trong android/ui/build.gradle.kts"
    return int(code_match.group(1)), name_match.group(1)


def test_metainfo_latest_release_matches_desktop_version() -> None:
    desktop_ver = _desktop_version()
    root = ET.fromstring(METAINFO_XML.read_text(encoding="utf-8"))
    releases = root.find("releases")
    assert releases is not None
    first = releases.find("release")
    assert first is not None
    assert first.attrib.get("version") == desktop_ver
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", first.attrib.get("date", ""))


def test_site_index_matches_desktop_and_android_versions() -> None:
    desktop_ver = _desktop_version()
    _, android_ver = _android_version()
    site_content = SITE_INDEX.read_text(encoding="utf-8") + "\n" + SITE_APP_JS.read_text(encoding="utf-8")

    expected_snippets = [
        f"Desktop v{desktop_ver} · Android v{android_ver}",
        f"Máy tính v{desktop_ver} · Android v{android_ver}",
        f"teleport-setup-{desktop_ver}-x64.exe",
        f"teleport-gui-{desktop_ver}-windows-x64.zip",
        f"teleport-cli-{desktop_ver}-windows-x64.zip",
        f"Teleport-{desktop_ver}-macOS.dmg",
        f"Teleport-{desktop_ver}-x86_64.AppImage",
        f"zcl-teleport-android-{android_ver}.apk",
        f"releases/tag/android-v{android_ver}",
        f"ZCL Teleport · Desktop v{desktop_ver}",
        f"ZCL Teleport · Máy tính v{desktop_ver}",
    ]
    for snippet in expected_snippets:
        assert snippet in site_content, (
            f"Thiếu chuỗi đồng bộ phiên bản {snippet!r} trong site/index.html hoặc site/assets/app.js"
        )


def test_android_fastlane_changelogs_and_icons_match_version() -> None:
    version_code, version_name = _android_version()
    for locale in ("en-US", "vi"):
        changelog = FASTLANE_DIR / locale / "changelogs" / f"{version_code}.txt"
        assert changelog.is_file(), f"Thiếu fastlane changelog: {changelog}"
        content = changelog.read_text(encoding="utf-8").strip()
        assert content, f"Fastlane changelog rỗng: {changelog}"
        assert version_name in content, f"{changelog} không nhắc tới phiên bản {version_name}"
        assert len(content) <= _CHANGELOG_MAX_CHARS, (
            f"{changelog} dài {len(content)} ký tự, vượt giới hạn {_CHANGELOG_MAX_CHARS}"
        )

        icon = FASTLANE_DIR / locale / "images" / "icon.png"
        assert icon.is_file(), f"Thiếu icon F-Droid: {icon}"
        raw = icon.read_bytes()
        assert raw.startswith(_PNG_SIGNATURE), f"{icon} không phải tệp PNG hợp lệ"
        width, height = struct.unpack(">II", raw[16:24])
        assert (width, height) == (512, 512), f"{icon} phải có kích thước 512x512 (đang là {width}x{height})"


def test_flatpak_and_desktop_entry_app_id_parity() -> None:
    app_id = "io.github.nhacongdong.teleport"
    assert FLATPAK_MANIFEST.is_file(), "Thiếu manifest Flatpak"
    manifest = FLATPAK_MANIFEST.read_text(encoding="utf-8")
    assert f"app-id: {app_id}" in manifest
    desktop = DESKTOP_ENTRY.read_text(encoding="utf-8")
    assert f"Icon={app_id}" in desktop
    root = ET.fromstring(METAINFO_XML.read_text(encoding="utf-8"))
    assert root.findtext("id") == app_id
    assert root.find("content_rating") is not None


def test_fdroid_and_obtainium_configs_match_android_version() -> None:
    version_code, version_name = _android_version()
    recipe = FDROID_RECIPE.read_text(encoding="utf-8")
    assert f"CurrentVersion: {version_name}" in recipe
    assert f"CurrentVersionCode: {version_code}" in recipe
    assert re.search(r"commit:\s+[0-9a-f]{40}\b", recipe) is not None

    obtainium = json.loads(OBTAINIUM_JSON.read_text(encoding="utf-8"))
    assert obtainium["id"] == "io.github.tungkernel.teleport"
    assert "zero-cloud-lan-teleport" in obtainium["url"]


def test_altstore_source_matches_ios_marketing_version() -> None:
    ios_yml = IOS_PROJECT_YML.read_text(encoding="utf-8")
    match = re.search(r'MARKETING_VERSION:\s*"([^"]+)"', ios_yml)
    assert match is not None, "Thiếu MARKETING_VERSION trong ios/project.yml"
    ios_ver = match.group(1)

    source = json.loads(ALTSTORE_JSON.read_text(encoding="utf-8"))
    assert source["apps"], "altstore-source.json thiếu danh sách apps"
    latest = source["apps"][0]["versions"][0]
    assert latest["version"] == ios_ver
    assert f"ios-v{ios_ver}/zcl-teleport-ios-{ios_ver}-unsigned.ipa" in latest["downloadURL"]
